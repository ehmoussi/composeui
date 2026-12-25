"""A session's view tree, which its renderers register into as they render."""

from __future__ import annotations

import contextlib
import itertools
import logging
import re
import secrets
import threading
import time
import weakref
from collections import deque
from contextvars import ContextVar
from queue import Empty, SimpleQueue
from typing import TYPE_CHECKING, Any, Callable, NamedTuple

from composeui.core._views.base import View, view_fields
from composeui.core._views.navigation import TAB_QUERY as _TAB_QUERY
from composeui.webcore.changes import collect_dirty

if TYPE_CHECKING:
    from collections.abc import Generator, Sequence

    from composeui.webcore._renderers.containers import WebPageRenderer
    from composeui.webcore._renderers.navigation import WebRouterRenderer
    from composeui.webcore.webrenderer import WebRenderer

LOGGER = logging.getLogger("COMPOSEUI")

#: seconds that the thread calling what the jobs handed over waits for more before it ends: a job
#: that reports often starts no thread for each report
_NEXT_POST_WAIT = 0.05
#: seconds of callbacks one after the other before the session's requests get their turn, and the
#: pause that gives it: a lock taken again at once leaves the requests waiting for it asleep
_DELIVERY_TURN = 0.02
_DELIVERY_PAUSE = 0.0005

#: The query parameter of an address that names the tab's session (`RenderTarget.tab`).
TAB_QUERY = _TAB_QUERY
#: The query parameter of an address that names the session that served its page
#: (`RenderTarget.page_tag`), for a request that the page can't give a header, such as a link's.
SESSION_QUERY = "session"
#: The numbers of the views that no session renders, such as a test's (see `process_number`).
_PROCESS_COUNT = itertools.count(1)
#: The session whose view tree is being rendered (see `rendering_into`).
_RENDER_TARGET: ContextVar[RenderTarget | None] = ContextVar(
    "composeui_web_render_target", default=None
)


#: The attribute of a view that keeps the number of its widget ids (`RenderTarget.widget_id`).
#: Set past attrs, which would tell the view's renderer, and never through the view's
#: ``__dict__``, which Python 3.12 would then make an object of its own for each view.
WEB_KEY = "_composeui_web_key"
#: The start of a widget's id, with its number: a field's, or the counter's, which starts with
#: 0. Not its role, which a renderer of another package chooses.
_NUMBERED_ID = re.compile(r"cui-([1-9][0-9]{0,17}|0[0-9]{1,18})-")


#: The path of a view from the main view: the names of the fields that lead to it.
FieldPath = tuple[str, ...]


class Numbered(NamedTuple):
    """A view in a field, its field's number and its path (`FieldIds.numbers`)."""

    view: View
    number: str
    path: FieldPath


class FieldIds:
    """The number of each view in a field of an app's main view, by the field's path.

    Numbered in the order of a breadth-first walk of the app's main view, from 1: a view in
    a field takes the same number in each session of the app, and after a wake. A path
    that no session had yet, such as a field that a session's own code filled, takes the
    next number. The numbers never start with 0: the counter's do (see
    `RenderTarget.widget_id`).
    """

    def __init__(self, main_view: View) -> None:
        self._numbers: dict[FieldPath, str] = {}
        #: guards a new path; the others are only read
        self._lock = threading.Lock()
        self.numbers(main_view)

    def numbers(self, view: View, path: FieldPath = ()) -> dict[int, Numbered]:
        """Get the number of each view in a field of `view`, it included, by `id()`.

        `view` is at `path` from the main view: the main view itself by default. With the
        view, which it keeps alive: no other object takes its `id()` meanwhile, and its
        path. A view in two fields takes the number of the first one in the walk's order.
        """
        found: dict[int, Numbered] = {}
        views: deque[tuple[View, FieldPath]] = deque([(view, path)])
        while len(views) > 0:
            view, path = views.popleft()
            number = self._numbers.get(path)
            if number is None:
                with self._lock:
                    number = self._numbers.setdefault(path, str(len(self._numbers) + 1))
            # a view in two fields keeps the first one's, as the views under it do
            found.setdefault(id(view), Numbered(view, number, path))
            for field in view_fields(type(view)):
                child = getattr(view, field.name)
                if isinstance(child, View):
                    views.append((child, (*path, field.name)))
        return found


class RenderTarget:
    """One session's view tree: its renderers by fragment id, and the lock guarding it.

    Renderers register here as they render (see `rendering_into`). So a widget id only
    resolves within the session that rendered it: the ids are guessable, and equal in
    each session of an app, and must not reach another session's views.

    A view's id is never another view's in the session (see `RenderTarget.widget_id`): a page left
    open, or a post that arrives late, names a view that is gone, and is refused, never
    taken by the view that came after it.
    """

    def __init__(self, field_ids: FieldIds, main_view: View) -> None:
        """Make the tree of `main_view`, whose views in fields `field_ids` numbers."""
        self.renderers: dict[str, WebRenderer[Any]] = {}
        #: serializes requests against the tree, and the `StatusBar` timer thread with
        #: them (see `WebRenderer.call_on_main_thread`)
        self.lock = threading.RLock()
        #: the renderers changed outside any request (`call_on_main_thread` from another
        #: thread), to send with the next response: no response was there to carry them
        self.pending: dict[str, WebRenderer[Any]] = {}
        #: what the jobs handed over (`post`), not called yet, in order
        self._posted: SimpleQueue[Callable[[], None]] = SimpleQueue()
        #: the thread that runs `_deliver`: it calls what is posted meanwhile too. None if none
        #: does, or while one about to end looks at the queue once more. Set under `_delivery`
        self._deliverer: threading.Thread | None = None
        self._delivery = threading.Lock()
        #: the session closed: nothing runs in it anymore, a job's outcome included
        self.has_ended = False
        #: the session's id, which its tab's addresses hold, with a session per tab
        #: (`SessionStore.per_tab`); None when the cookie alone names the session
        self.tab: str | None = None
        #: names the session in its pages, which send it back with their requests: a page
        #: that another session served (e.g. one before the server restarted, whose tab is
        #: still open) then reloads, rather than act on views it doesn't show
        self.page_tag = secrets.token_hex(16)
        #: what numbers the views in the main view's fields, and that main view
        self._fields = (field_ids, main_view)
        #: the number of each view in a field, by its `id()`, while a render pass runs
        #: (`numbering_fields`); None outside one
        self._numbering: dict[int, Numbered] | None = None
        #: the numbers of the other views, such as a list's records', never given twice
        self._count = itertools.count(1)
        #: the ids of views in fields that a list or a table dropped (`drop`), which no other
        #: view takes, even once back: at most one per widget of a field
        self._dropped_fields: set[str] = set()
        #: the routers rendered, whose pages left the session frees (`WebSettings.kept_pages`)
        self.routers: weakref.WeakSet[WebRouterRenderer] = weakref.WeakSet()
        #: the renderers that a second renderer adopted, such as of a view on two pages: a
        #: page freed leaves them to the other. Few: the search for it is for them alone
        self.shared: weakref.WeakSet[WebRenderer[Any]] = weakref.WeakSet()
        #: a bit per number whose view's renderer was freed (`free`), until the view's next one
        #: takes it back (`claiming`): no other view ever does
        self._freed_numbers = bytearray()
        #: while a page freed is built again, the views freed with it, by `id()`, each with
        #: the page that keeps them, and those whose number was taken back; None outside one
        self._claims: dict[int, WebPageRenderer] | None = None
        self._claimed: list[str] = []

    @property
    def root_view(self) -> View:
        """The main view, which every view of the session is in."""
        return self._fields[1]

    @contextlib.contextmanager
    def numbering_fields(self, part: tuple[View, FieldPath] | None = None) -> Generator[None]:
        """Give the views in fields their numbers as the block renders them.

        A walk of the main view, or of `part`'s view alone at its field's path, at each render
        pass of views in fields: the session's first, of the main view, and a page's or a
        tab's first build, of its own view (`field_path`). Their views are alive while it
        runs, so an `id()` names one view. A pass within another keeps the outer one's walk.
        """
        with self.lock:
            if self._numbering is not None:  # an outer pass's
                yield
                return
            field_ids, main_view = self._fields
            self._numbering = (
                field_ids.numbers(main_view) if part is None else field_ids.numbers(*part)
            )
            try:
                yield
            finally:
                self._numbering = None

    def field_path(self, view: View) -> FieldPath | None:
        """Get the path of `view`'s field in a render pass, for a later one; None if it has none.

        Such as a page's, which its first build walks alone (`numbering_fields`).
        """
        found = None if self._numbering is None else self._numbering.get(id(view))
        return None if found is None else found.path

    def widget_id(self, view: object, role: str, *, is_row_number: Callable[[str], bool]) -> str:
        """Get the id of `view`'s widget of `role`, whose number the view keeps (`WEB_KEY`).

        Its field's number, else the next of the counter. A field's number starts with a digit
        from 1 to 9, the counter's with 0: the two never meet, even where a letter's case
        doesn't count, such as an upload's folder on Windows. The counter never gives a number
        twice.

        A view freed with its page (`free`) takes back the number that it keeps, as its page is
        built again (`claiming`), and no other view does: a copy of the view keeps the number
        too. `is_row_number` tells whether another widget of the view, a form row's, has a
        number already, which its other widgets then take.
        """
        number: str | None = getattr(view, WEB_KEY, None)
        if number is not None and f"cui-{number}-{role}" not in self.renderers:
            if self._claims is not None and id(view) in self._claims:
                self._claimed.append(number)
                return f"cui-{number}-{role}"
            if is_row_number(number):
                return f"cui-{number}-{role}"
        number = self.new_number(view, role)
        object.__setattr__(view, WEB_KEY, number)
        return f"cui-{number}-{role}"

    def new_number(self, view: object, role: str) -> str:
        """Get a number for `view`'s widgets: its field's, if it's free, else the counter's."""
        # the map holds its views: an `id()` in it is its view's
        found = None if self._numbering is None else self._numbering.get(id(view))
        if found is not None:
            widget_id = f"cui-{found.number}-{role}"
            # else another view took the field's number: a dialog that an app replaced in a page
            # not built yet, which its session rendered at start, a view that a list dropped,
            # which may come back, or a view replaced while its page was freed
            if not self.is_taken(widget_id) and not self._is_number_freed(found.number):
                return found.number
        return self.next_number()

    @contextlib.contextmanager
    def claiming(self, pages: Sequence[WebPageRenderer]) -> Generator[None]:
        """Give their numbers back to the views that `pages` keep, freed, as the block renders them.

        Once it ends: a build that raises leaves them freed. A build within another, such as a
        tab's in its page's, keeps the outer one's.
        """
        if self._claims is not None or len(pages) == 0:
            yield
            return
        self._claims = {id(view): page for page in pages for view in page.freed_views}
        try:
            yield
            for number in self._claimed:
                index, bit = _freed_place(number)
                self._freed_numbers[index] &= ~bit
        finally:
            self._claims = None
            self._claimed = []

    def kept_state(self, renderer: WebRenderer[Any], view: object) -> object | None:
        """Get what the freed renderer of `view` before `renderer` kept for it, if anything."""
        page = None if self._claims is None else self._claims.get(id(view))
        return None if page is None else page.kept_states.get((id(view), renderer.role))

    def free(self, renderer: WebRenderer[Any]) -> None:
        """Take `renderer`, of a page freed, out of the session: a post to its id reloads."""
        widget_id = renderer.widget_id
        self.renderers.pop(widget_id, None)  # gone already when a copy of its view holds it too
        index, bit = _freed_place(widget_id.split("-", 2)[1])  # as `widget_id` made it
        self._freed_numbers.extend(bytes(max(index + 1 - len(self._freed_numbers), 0)))
        self._freed_numbers[index] |= bit

    def is_freed(self, widget_id: str) -> bool:
        """Tell whether `widget_id`, which a post may name, is of a view freed with its page."""
        match = _NUMBERED_ID.match(widget_id)
        return match is not None and self._is_number_freed(match[1])

    def _is_number_freed(self, number: str) -> bool:
        index, bit = _freed_place(number)
        return index < len(self._freed_numbers) and self._freed_numbers[index] & bit != 0

    def next_number(self) -> str:
        """Get the next number of the counter (`widget_id`)."""
        return f"0{next(self._count)}"

    def resource_url(self, path: str) -> str:
        """Get `path`, an address of the backend, naming this session's page and tab.

        For a link that only reads, such as a download's: a page of another session (one
        before a wake, or before the server restarted) gets a 404, never another view's
        file.
        """
        return self.url(f"{path}{'&' if '?' in path else '?'}{SESSION_QUERY}={self.page_tag}")

    def url(self, path: str) -> str:
        """Get `path`, an address of the backend, naming this session's tab if it has one.

        For a request that the page can't give a header, such as an image's or a link's.
        """
        if self.tab is None:
            return path
        return f"{path}{'&' if '?' in path else '?'}{TAB_QUERY}={self.tab}"

    def is_taken(self, widget_id: str) -> bool:
        """Tell whether a renderer holds `widget_id`, dropped since or not (`drop`)."""
        return widget_id in self.renderers or widget_id in self._dropped_fields

    def is_taken_from(self, renderer: WebRenderer[Any]) -> bool:
        """Tell whether another renderer holds the id of `renderer`."""
        return self.renderers.get(renderer.widget_id, renderer) is not renderer

    def drop(self, renderer: WebRenderer[Any]) -> None:
        """Take `renderer` out of the session: a list or a table dropped its view.

        A view in a field keeps its id, which no other view takes, for when it comes back
        (`take_back`). A counter's number is never given twice anyway, and the ids that it
        made aren't kept: a list's records come and go without end.
        """
        widget_id = renderer.widget_id
        self.renderers.pop(widget_id, None)  # out already if a view around it was dropped
        if not widget_id.startswith("cui-0"):  # a field's number never starts with 0
            self._dropped_fields.add(widget_id)

    def take_back(self, renderer: WebRenderer[Any]) -> None:
        """Put `renderer`, dropped (`drop`) or made inside a view dropped, back with its id."""
        # no other view took it: a field's is held, a counter's never given twice
        assert not self.is_taken_from(renderer)
        self.renderers[renderer.widget_id] = renderer

    def post(self, callback: Callable[[], None]) -> None:
        """Have `callback` run in the session (`call_in_session`), in order, without waiting.

        For a job's thread, which may hold what the request that holds the session's lock waits
        for, such as a database's turn. A thread that holds nothing else waits for that lock:
        neither the job's thread, nor the one that gives the lock back, which can be another
        job's, in the middle of its own transaction.
        """
        self._posted.put(callback)
        # no lock while a thread delivers, the usual case: the thread that `put` wakes would
        # wait for it. One that ends clears `_deliverer`, then looks at the queue again
        if self._deliverer is None:
            self._start_delivering()

    def _start_delivering(self) -> None:
        """Start the thread that calls what is posted, if none runs.

        When no thread can start, what is posted waits for the next post or request to try again
        (`take_pending`), and the page asks while a job's outcome is to come. The job doesn't call
        it: it may hold what the request that holds the session's lock waits for.
        """
        with self._delivery:
            if self._deliverer is not None:
                return
            # a daemon, as a job's: the server's end doesn't wait for it
            thread = threading.Thread(target=self._deliver, name="composeui-web-post", daemon=True)
            self._deliverer = thread  # before it runs: it can end at once
            try:
                thread.start()
            except (RuntimeError, MemoryError):  # no thread left
                self._deliverer = None

    def _deliver(self) -> None:
        """Call what was posted, in order, until nothing more comes for `_NEXT_POST_WAIT`.

        The session's requests go on meanwhile: they wait for one callback, or for those of a
        `_DELIVERY_TURN`.
        """
        try:
            self._call_posted()
        except BaseException:  # e.g. no memory left: the next post starts another thread
            with contextlib.suppress(BaseException):  # an app's log handler that fails
                LOGGER.exception("The delivery of the jobs' callbacks failed")
            self._deliverer = None

    def _call_posted(self) -> None:
        """Call what was posted, as `_deliver` says."""
        turn_end: float | None = None
        while True:
            if self._posted.empty():
                turn_end = None  # the lock is free while this waits: a new turn
            try:
                callback = self._posted.get(timeout=_NEXT_POST_WAIT)
            except Empty:
                if self._ends_delivery():
                    return
                continue
            if turn_end is None:
                turn_end = time.monotonic() + _DELIVERY_TURN
            elif time.monotonic() >= turn_end:
                time.sleep(_DELIVERY_PAUSE)
                turn_end = time.monotonic() + _DELIVERY_TURN
            self._call(callback)

    def _ends_delivery(self) -> bool:
        """Tell whether nothing was posted as the thread that delivers ends: it goes on if not."""
        with self._delivery:
            self._deliverer = None  # first: a post that comes too late for the look sees it
            if self._posted.empty():
                return True
            self._deliverer = threading.current_thread()
            return False

    def _call(self, callback: Callable[[], None]) -> None:
        """Call a job's `callback` in the session, and log its error: those after it still run."""
        try:
            call_in_session(self, callback)
        except BaseException:  # `SystemExit` too
            with contextlib.suppress(BaseException):  # an app's log handler that fails
                LOGGER.exception("A job's callback failed")

    def take_pending(self) -> dict[str, WebRenderer[Any]]:
        """Get the renderers changed outside any request, sending them is then the caller's."""
        if not self._posted.empty() and self._deliverer is None:
            self._start_delivering()  # none could start before
        pending, self.pending = self.pending, {}
        return pending


def _freed_place(number: str) -> tuple[int, int]:
    """Get the byte and the bit of `number` in `RenderTarget`'s map of the freed ones."""
    # a field's number is even there, and the counter's odd
    place = 2 * int(number) + number.startswith("0")
    return place // 8, 1 << place % 8


def call_in_session(target: RenderTarget | None, callback: Callable[[], None]) -> None:
    """Run `callback` under `target`'s lock, keeping what it changes in its `pending`.

    The `call_on_main_thread` of every web renderer: a request alone touches a session's
    tree otherwise, and its response sends what it changed.
    """
    if target is None:
        callback()  # rendered outside any session: nothing else touches the tree
        return
    with target.lock, collect_dirty() as dirty:
        if target.has_ended:
            return
        try:
            callback()
        finally:  # what it changed before an error too: the views hold it
            target.pending.update(dirty)


def process_number() -> str:
    """Get a number for the widget ids of a view outside any session, such as a test's."""
    return f"0{next(_PROCESS_COUNT)}"


@contextlib.contextmanager
def rendering_into(target: RenderTarget) -> Generator[None]:
    """Register every renderer rendered while the block runs into `target`."""
    token = _RENDER_TARGET.set(target)
    try:
        yield
    finally:
        _RENDER_TARGET.reset(token)
