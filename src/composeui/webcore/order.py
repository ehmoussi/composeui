"""A page's posts, handled in the order the page sent them.

A page sends each request as the user acts, from the control the user used: a field's
value as it loses the focus, then the click on the button that took the focus. Both may
reach the server in the other order, and the click would see the old value. The page
numbers its posts (`page.js`), and each one waits here for the one before it.
"""

from __future__ import annotations

import asyncio
import contextlib
import re
from collections import OrderedDict
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Mapping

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
_PAGE_PATTERN = re.compile(r"[0-9a-f]{32}")
_POST_PATTERN = re.compile(r"[1-9][0-9]{0,8}")
#: the numbers below a page's highest that it may still send, e.g. a post overtaken by the
#: next one: a number lower still is taken as sent, and a post with it refused. A page posts
#: once per gesture, and a late post holds the next ones only `ORDER_TIMEOUT`: 64 later posts
#: never overtake one
_MAX_HOLES = 64


class DuplicatePostError(Exception):
    """A post with a number already handled, or being handled: it has no effect to repeat."""


class _Page:
    """What a session knows of one page's posts: the next to handle, and those admitted.

    The posts admitted are those up to `highest`, but for `holes`: none, in the usual
    order, rather than a number per post.
    """

    __slots__ = ("highest", "holes", "next")

    def __init__(self) -> None:
        #: the number of the post whose turn it is
        self.next = 1
        #: the highest number admitted
        self.highest = 0
        #: the numbers below `highest` not admitted yet, the lowest first: None for none
        self.holes: dict[int, None] | None = None

    def admit(self, number: int) -> None:
        """Admit the post with `number`; raise `DuplicatePostError` for one admitted before."""
        if number > self.highest:
            # kept: the holes among the `_MAX_HOLES` numbers below this one
            lowest = number - _MAX_HOLES
            holes = self.holes if self.holes is not None and self.highest > lowest else {}
            while holes:
                # numbers come in order: the first holes are the lowest
                first = next(iter(holes))
                if first >= lowest:
                    break
                del holes[first]
            # the numbers skipped may still come: e.g. a field's post, overtaken by a click's
            holes.update(dict.fromkeys(range(max(self.highest + 1, lowest), number)))
            self.holes = holes or None
            self.highest = number
        elif self.holes is not None and number in self.holes:
            del self.holes[number]
            if not self.holes:
                self.holes = None
        else:
            raise DuplicatePostError


class PostOrder:
    """The order of a session's posts: the next number to handle, for each of its pages."""

    def __init__(self) -> None:
        #: each page's posts, the page used least recently first
        self._pages: OrderedDict[str, _Page] = OrderedDict()
        # made in the event loop, by the first post that waits its turn
        self._turn: asyncio.Condition | None = None

    @contextlib.asynccontextmanager
    async def turn(self, headers: Mapping[str, str]) -> AsyncIterator[None]:
        """Wait for the turn of the post with `headers`, then let the block handle it.

        At most `ORDER_TIMEOUT`: then the post is handled anyway. A post without the
        headers, or with invalid ones, has no turn to wait for. Raises `DuplicatePostError`
        for a number seen before: it neither waits, nor moves the later posts' turns.
        """
        post = post_of(headers)
        if post is None:
            yield
            return
        page, number = post
        if self._turn is None:
            self._turn = asyncio.Condition()
        turn = self._turn
        # no `await` since the check: two arrivals can't both pass it
        self._page(page).admit(number)
        async with turn:
            # a page forgotten meanwhile has no turn to wait for
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(
                    turn.wait_for(lambda: self._is_turn(page, number)), ORDER_TIMEOUT
                )
        try:
            yield
        finally:
            async with turn:
                # one handled after its turn timed out leaves the later ones' turns
                kept = self._pages.get(page)
                if kept is None:
                    # forgotten meanwhile: known again from this post
                    kept = self._page(page)
                    kept.admit(number)
                kept.next = max(kept.next, number + 1)
                turn.notify_all()

    def _page(self, page: str) -> _Page:
        """Get `page`'s posts, now its most recently used; past `MAX_PAGES`, forget one."""
        kept = self._pages.get(page)
        if kept is None:
            kept = self._pages[page] = _Page()
            if len(self._pages) > MAX_PAGES:
                self._pages.popitem(last=False)
        else:
            self._pages.move_to_end(page)
        return kept

    def _is_turn(self, page: str, number: int) -> bool:
        kept = self._pages.get(page)
        return kept is None or kept.next >= number


def form_order(form: Mapping[str, object]) -> dict[str, str]:
    """Get the headers of a post submitted as a form, from its fields (see `PAGE_FIELD`)."""
    fields = {PAGE_HEADER: form.get(PAGE_FIELD), POST_HEADER: form.get(POST_FIELD)}
    return {name: value for name, value in fields.items() if isinstance(value, str)}


def post_of(headers: Mapping[str, str]) -> tuple[str, int] | None:
    """Get a post's page and number from its `headers`; None without both, or invalid."""
    page = headers.get(PAGE_HEADER, "")
    number = headers.get(POST_HEADER, "")
    if _PAGE_PATTERN.fullmatch(page) is None or _POST_PATTERN.fullmatch(number) is None:
        return None
    return page, int(number)
