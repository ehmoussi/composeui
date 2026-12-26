"""A page's posts, handled in the order the page sent them, and its answers, numbered.

A page sends each request as the user acts, from the control the user used: a field's
value as it loses the focus, then the click on the button that took the focus. Both may
reach the server in the other order, and the click would see the old value. The page
numbers its posts (`page.js`), and each one waits here for the one before it.

The answers may cross on their way back too: the session numbers those of each page, and
the page shows them in that order. One can be lost: the page's next requests name it, and
the session sends again the widgets that it brought.
"""

from __future__ import annotations

import asyncio
import contextlib
import re
import sys
from collections import OrderedDict
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, NamedTuple

import attrs

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable

#: the headers of a post: its page's id, made as the page loads, and its number there, from 1
PAGE_HEADER = "X-ComposeUI-Page"
POST_HEADER = "X-ComposeUI-Post"
#: the same, as the fields of a form the page submits itself, such as Save's: no headers
PAGE_FIELD = "page"
POST_FIELD = "post"
#: seconds a post waits for the one before it, which may never come: e.g. aborted
ORDER_TIMEOUT = 2.0
#: the pages a session keeps the order of; past them, the one used least recently is
#: forgotten, e.g. a page reloaded since: one of its posts would wait for nothing
MAX_PAGES = 32
#: the pages a session numbers the answers of; one forgotten, the least recently answered,
#: gets numbers from 1 again, which it follows. Many more than the tabs of a browser: a number each,
#: and the ids of the widgets of its answers on their way
MAX_ANSWERED_PAGES = 256
#: the headers of a request that say which answers its page got (`AnswerReport`)
SHOWN_HEADER = "X-ComposeUI-Shown"
LOST_HEADER = "X-ComposeUI-Lost"
#: how many answers of a page are kept until it reports them: many more than those on their way at
#: once. Past it, the oldest is forgotten
_MAX_SENT = 256
_PAGE_PATTERN = re.compile(r"[0-9a-f]{32}")
_POST_PATTERN = re.compile(r"[1-9][0-9]{0,8}")
#: how many numbers not come yet, below a page's highest, are kept, e.g. that of a post
#: overtaken by the next one: past it, the lowest are taken as sent, and a post with one is
#: refused. The limit is on their count, not on how far below they are: a large upload takes
#: its turn once received, when the user may have typed hundreds of keys, a post each
_MAX_HOLES = 64


class DuplicatePostError(Exception):
    """A post with a number already handled, or being handled: it has no effect to repeat."""


class _Page:
    """What a session knows of one page's posts: the next to handle, and those admitted.

    The posts admitted are those up to `highest`, but for `holes`: none, in the usual
    order, rather than a number per post.
    """

    __slots__ = ("handled", "highest", "holes", "next", "waiting")

    def __init__(self) -> None:
        #: the number of the post whose turn it is
        self.next = 1
        #: the highest number admitted
        self.highest = 0
        #: the numbers below `highest` not admitted yet, the lowest first: None for none
        self.holes: dict[int, None] | None = None
        #: the posts admitted that wait for their turn, each woken by its future
        self.waiting: dict[int, asyncio.Future[None]] = {}
        #: the numbers of those being handled
        self.handled: set[int] = set()

    def admit(self, number: int) -> None:
        """Admit the post with `number`; raise `DuplicatePostError` for one admitted before."""
        if number > self.highest:
            holes = self.holes if self.holes is not None else {}
            # the numbers skipped may still come: e.g. a field's post, overtaken by a click's
            lowest = max(self.highest + 1, number - _MAX_HOLES)
            holes.update(dict.fromkeys(range(lowest, number)))
            while len(holes) > _MAX_HOLES:
                del holes[next(iter(holes))]  # the first: numbers come in order
            self.holes = holes or None
            self.highest = number
        elif self.holes is not None and number in self.holes:
            del self.holes[number]
            if not self.holes:
                self.holes = None
        else:
            raise DuplicatePostError

    def wake(self) -> None:
        """Have the lowest post that waits look at its turn again, after a change.

        It alone: no later one goes before it, and it wakes the next one as it goes. To wake
        them all at each change would cost the square of their number.
        """
        if self.waiting:
            future = self.waiting[min(self.waiting)]
            if not future.done():
                future.set_result(None)


class PostOrder:
    """The order of a session's posts: the next number to handle, for each of its pages."""

    def __init__(self) -> None:
        #: each page's posts, the page used least recently first
        self._pages: OrderedDict[str, _Page] = OrderedDict()

    @contextlib.asynccontextmanager
    async def turn(self, headers: Mapping[str, str]) -> AsyncIterator[None]:
        """Wait for the turn of the post with `headers`, then let the block handle it.

        At most `ORDER_TIMEOUT` for a post that never comes, then as long again for each
        post before it, while one being handled takes long: then the post is handled anyway,
        never before one that came and waits too. A post without the headers, or with invalid
        ones, has no turn to wait for. Raises `DuplicatePostError` for a number seen before:
        it neither waits, nor moves the later posts' turns.

        The event loop runs all of it but the block, and no `await` splits a change of a
        page's posts: they need no lock.
        """
        post = post_of(headers)
        if post is None:
            yield
            return
        page, number = post
        arrived = self._page(page)
        arrived.admit(number)
        try:
            await self._wait(arrived, number)
            arrived.handled.add(number)
        finally:
            # also when its request is canceled: the later ones don't wait for it
            arrived.waiting.pop(number, None)
            arrived.wake()
        try:
            yield
        finally:
            arrived.handled.discard(number)
            # one handled after its turn timed out leaves the later ones' turns
            kept = self._pages.get(page)
            if kept is None:
                # forgotten meanwhile: known again from this post
                kept = self._page(page)
                kept.admit(number)
            kept.next = max(kept.next, number + 1)
            kept.wake()

    def take_over(self, headers: Mapping[str, str], lost: str) -> bool:
        """Tell whether the page's post numbered `lost` never came, to handle its repeat instead.

        The page got no answer to it, so it can't tell. If it comes later, it is a duplicate.
        For the post with `headers`, during its turn: an earlier post that came is handled.
        """
        post = post_of(headers)
        if post is None or _POST_PATTERN.fullmatch(lost) is None or int(lost) >= post[1]:
            return True
        try:
            self._page(post[0]).admit(int(lost))
        except DuplicatePostError:
            return False
        return True

    async def _wait(self, posts: _Page, number: int) -> None:
        """Wait until the post with `number` can be handled."""

        def is_turn() -> bool:
            return posts.next >= number

        if await self._until(is_turn, posts, number, ORDER_TIMEOUT):
            return

        # A post before it never came. Those that came wait for it too, and their waits end at
        # about the same time: each still goes before the later ones, e.g. a text before a
        # click. No limit: each of them ends its own wait.
        def is_first() -> bool:
            return is_turn() or min(posts.waiting) == number

        while True:
            await self._until(is_first, posts, number, None)
            # those being handled, which can take long
            await self._until(
                lambda: is_turn() or min(posts.handled, default=number) >= number,
                posts,
                number,
                ORDER_TIMEOUT,
            )
            if is_first():  # else one before it came meanwhile
                return

    async def _until(
        self, is_ready: Callable[[], bool], posts: _Page, number: int, timeout: float | None
    ) -> bool:
        """Wait at most `timeout` seconds until `is_ready`; get whether it is."""
        loop = asyncio.get_running_loop()
        end = None if timeout is None else loop.time() + timeout
        # among those that wait before the first look, which can need the lowest
        future = posts.waiting[number] = loop.create_future()
        while not is_ready():
            left = None if end is None else max(0.0, end - loop.time())
            woken, _ = await asyncio.wait({future}, timeout=left)
            if not woken:
                return is_ready()
            future = posts.waiting[number] = loop.create_future()
        return True

    def _page(self, page: str) -> _Page:
        """Get `page`'s posts, now its most recently used; past `MAX_PAGES`, forget one."""
        kept = self._pages.get(page)
        if kept is None:
            kept = self._pages[page] = _Page()
            if len(self._pages) > MAX_PAGES:
                _, forgotten = self._pages.popitem(last=False)
                # its posts that wait have no turn to wait for
                forgotten.next = sys.maxsize
                forgotten.wake()
        else:
            self._pages.move_to_end(page)
        return kept


class AnswerReport(NamedTuple):
    """What a request says of the answers that its page got before."""

    #: the page waits for none up to this number: it showed them, but for those `lost`
    shown: int
    #: the numbers of those that never came, or too late to show in their order
    lost: frozenset[int]


@attrs.frozen
class SentChanges:
    """What an answer brought: enough to send it again as it now is, without its text."""

    #: the widgets that changed, by id, each with the parts of it that did (`changed_parts`)
    widgets: Mapping[str, Mapping[str, Any]] = attrs.field(factory=dict)
    #: the ids, of `widgets`, drawn at the end of the page: nothing else removes one
    drawn_apart: frozenset[str] = frozenset()
    #: whether the page's address that it gave replaced the one before; None without one
    replaces: bool | None = None
    #: where it sent the page instead, e.g. the logout address; None to stay
    leaves_to: str | None = None


class _Answers:
    """A page's answers: the last one's number, and what each brought until the page reports it."""

    __slots__ = ("last", "sent")

    def __init__(self) -> None:
        self.last = 0
        self.sent: dict[int, SentChanges] = {}


class AnswerOrder:
    """The numbers of a session's answers, from 1 for each of its pages.

    An answer can be lost on its way. So each page's next request says which came
    (`AnswerReport`), and until then the order keeps which widgets each one brought.
    """

    def __init__(self) -> None:
        #: each page's answers, the page answered least recently first
        self._pages: OrderedDict[str, _Answers] = OrderedDict()

    def number(self, page: str, sent: SentChanges, report: AnswerReport | None = None) -> int:
        """Get the number of the next answer to `page`, which brings `sent`.

        `sent` includes what the page lost (`lost`). So the answers up to the number that its
        `report` gives are forgotten: the page showed them, or this one brings them again.
        """
        answers = self._pages.setdefault(page, _Answers())
        self._pages.move_to_end(page)
        # a report of more answers than there are is of those before the page was forgotten
        if report is not None and report.shown <= answers.last:
            for number in [number for number in answers.sent if number <= report.shown]:
                del answers.sent[number]
        answers.last += 1
        # one without a widget too: it may have brought the page's title, or its address
        answers.sent[answers.last] = sent
        if len(answers.sent) > _MAX_SENT:
            del answers.sent[next(iter(answers.sent))]
        if len(self._pages) > MAX_ANSWERED_PAGES:
            self._pages.popitem(last=False)
        return answers.last

    def forget_departures(self) -> None:
        """Send no page where a lost answer did: the user logs out again, and may log in since."""
        for answers in self._pages.values():
            for number, sent in answers.sent.items():
                if sent.leaves_to is not None:
                    answers.sent[number] = attrs.evolve(sent, leaves_to=None)

    def is_departing(self, page: str, report: AnswerReport | None) -> bool:
        """Tell whether an answer sent `page` away, which may not have got it."""
        return any(
            sent.leaves_to is not None
            and (report is None or number > report.shown or number in report.lost)
            for number, sent in self._pages.get(page, _Answers()).sent.items()
        )

    def lost_address(self, page: str, report: AnswerReport) -> bool:
        """Tell whether `page` lost the last address that an answer gave it."""
        answers = self._pages.get(page, _Answers())
        given = [number for number, sent in answers.sent.items() if sent.replaces is not None]
        return len(given) > 0 and given[-1] in report.lost

    def lost(self, page: str, report: AnswerReport) -> list[SentChanges] | None:
        """Get what the answers that `page` lost brought, until an answer brings it (`number`).

        None for a page forgotten (`MAX_ANSWERED_PAGES`), which can have lost anything.
        """
        answers = self._pages.get(page)
        if answers is None:
            return None
        if report.shown > answers.last:  # sent before the page was forgotten (`number`)
            return []
        return [sent for number, sent in answers.sent.items() if number in report.lost]


def form_order(form: Mapping[str, object]) -> dict[str, str]:
    """Get the headers of a post submitted as a form, from its fields (see `PAGE_FIELD`)."""
    fields = {PAGE_HEADER: form.get(PAGE_FIELD), POST_HEADER: form.get(POST_FIELD)}
    return {name: value for name, value in fields.items() if isinstance(value, str)}


def post_of(headers: Mapping[str, str]) -> tuple[str, int] | None:
    """Get a post's page and number from its `headers`; None without both, or invalid."""
    page = page_of(headers)
    number = headers.get(POST_HEADER, "")
    if page is None or _POST_PATTERN.fullmatch(number) is None:
        return None
    return page, int(number)


def page_of(headers: Mapping[str, str]) -> str | None:
    """Get the id of the page that sent `headers`; None without one, or invalid."""
    page = headers.get(PAGE_HEADER, "")
    return page if _PAGE_PATTERN.fullmatch(page) is not None else None


def report_of(headers: Mapping[str, str]) -> AnswerReport | None:
    """Get what the page that sent `headers` says of its answers.

    None without a valid `SHOWN_HEADER`. An invalid number of a lost answer is left out.
    """
    shown = headers.get(SHOWN_HEADER, "")
    if _POST_PATTERN.fullmatch(shown) is None:
        return None
    lost = headers.get(LOST_HEADER, "").split(",")
    numbers = {int(number) for number in lost if _POST_PATTERN.fullmatch(number) is not None}
    # none above `shown`: the order would keep it, brought again, however often it is named
    return AnswerReport(int(shown), frozenset(n for n in numbers if n <= int(shown)))
