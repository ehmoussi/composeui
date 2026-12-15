"""A session's view tree, which its renderers register into as they render."""

from __future__ import annotations

import contextlib
import itertools
import secrets
import threading
from collections import deque
from contextvars import ContextVar
from typing import TYPE_CHECKING, Any, Callable, NamedTuple

from composeui.core._views.base import View, view_fields
from composeui.core._views.navigation import TAB_QUERY as _TAB_QUERY
from composeui.webcore.changes import collect_dirty

if TYPE_CHECKING:
    from collections.abc import Generator

    from composeui.webcore.webrenderer import WebRenderer

#: The query parameter of an address that names the tab's session (`RenderTarget.tab`).
TAB_QUERY = _TAB_QUERY
#: The query parameter of an address that names the session that served its page
#: (`RenderTarget.page_tag`), for a request that the page can't give a header, such as a link's.
SESSION_QUERY = "session"
#: The numbers of the views that no session renders, such as a test's (see `widget_key`).
_PROCESS_COUNT = itertools.count(1)
#: The session whose view tree is being rendered (see `rendering_into`).
_RENDER_TARGET: ContextVar[RenderTarget | None] = ContextVar(
    "composeui_web_render_target", default=None
)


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
    next number. The numbers never start with 0: the counter's do (see `widget_key`).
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

    A view's id is never another view's in the session (see `widget_key`): a page left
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

    def widget_key(self, view: object) -> str:
        """Get the number of `view`'s widget ids: its field's, else the next of the counter.

        A field's number starts with a digit from 1 to 9, the counter's with 0: the two
        never meet, even where a letter's case doesn't count, such as an upload's folder on
        Windows. The counter never gives a number twice.
        """
        numbering = self._numbering
        if numbering is not None:
            # the map holds its views: an `id()` in it is its view's
            found = numbering.get(id(view))
            if found is not None:
                return found.number
        return self.next_number()

    def next_number(self) -> str:
        """Get the next number of the counter (`widget_key`)."""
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
        widget_id = renderer.widget_id
        # no other view took it: a field's is held, a counter's never given twice
        assert self.renderers.get(widget_id, renderer) is renderer
        self.renderers[widget_id] = renderer

    def take_pending(self) -> dict[str, WebRenderer[Any]]:
        """Get the renderers changed outside any request, sending them is then the caller's."""
        pending, self.pending = self.pending, {}
        return pending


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
        callback()
        target.pending.update(dirty)


def widget_key(view: object, target: RenderTarget | None) -> str:
    """Get the number of `view`'s widget ids in `target`, or outside any session's."""
    if target is None:
        return f"0{next(_PROCESS_COUNT)}"
    return target.widget_key(view)


@contextlib.contextmanager
def rendering_into(target: RenderTarget) -> Generator[None]:
    """Register every renderer rendered while the block runs into `target`."""
    token = _RENDER_TARGET.set(target)
    try:
        yield
    finally:
        _RENDER_TARGET.reset(token)
