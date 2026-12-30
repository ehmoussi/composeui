"""The window, its sidebar, the links and the pages' entries: what a driver does to them."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from composeui.core.view import Router, View


#: the keys of the views that these actions work
VIEWS = frozenset({"breadcrumb", "link", "main", "router", "sidebar"})


class NavigationDriver(Protocol):
    def window_title(self) -> str:
        """Read the title of the app, on its window, its browser's tab or its terminal's app."""
        ...

    def sidebar_button_text(self, view: View) -> str:
        """Read the tooltip of the button that retracts `view`, a sidebar, and expands it."""
        ...

    async def click_sidebar_button(self, view: View) -> None:
        """Click the button that retracts `view`, a sidebar, or expands it."""
        ...

    async def click_link(self, view: View) -> None:
        """Click `view`'s link, as a plain click: no key held."""
        ...

    def crumbs(self, view: View) -> list[tuple[str, bool]]:
        """Read the crumbs that `view`'s breadcrumb shows: each one's text, and if it's a link."""
        ...

    async def click_crumb(self, view: View, text: str) -> None:
        """Click the link of the crumb `text` of `view`'s breadcrumb."""
        ...

    def page_entries(self, router: Router) -> list[str]:
        """Read the entries of `router`'s pages that show, in order, in its toolbar or side list.

        A section's heading is ``"[Section]"``; a page's entry is its title, then its badge,
        if any, after ``"> "`` for the page shown, e.g. ``"> Results 3"``.
        """
        ...

    async def click_page_entry(self, router: Router, title: str) -> None:
        """Click the entry of `router`'s page `title`, as a plain click."""
        ...

    def inner_rows(self) -> list[list[str]]:
        """Read the rows below the main router's entries, of the routers inside the page shown.

        A toolbar's entries, as `page_entries` writes them, or the titles of the breadcrumb,
        each one that opens a list of pages followed by ``" ▾"``.
        """
        ...

    def step_separators(self) -> int:
        """Count the angle quotes between the titles that the inner pages' breadcrumb shows."""
        ...

    async def click_step(self, title: str) -> list[str]:
        """Click the `title` of a page in the breadcrumb.

        Returns the pages of the list that it opens, as `page_entries` writes them, with
        ``" (off)"`` after a disabled one; none for a title without a list.
        """
        ...

    async def pick_step_page(self, title: str) -> None:
        """Pick the page `title` in the list that `click_step` opened."""
        ...
