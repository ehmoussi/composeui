"""The window, its sidebar, the links and the pages' entries, on the web."""

from __future__ import annotations

import html
import json
import re
from html.parser import HTMLParser
from typing import TYPE_CHECKING, Optional

from typing_extensions import override

from composeui.core._views.navigation import inner_routers
from tests.contracts.driver import check_worked
from tests.contracts.support import main_router
from tests.contracts.webdriver.base import WebBase, _view_id
from tests.webcore.support import _element, _find, _widget_id

if TYPE_CHECKING:
    from composeui.core.view import Router, View


class WebNavigation(WebBase):
    def window_title(self) -> str:
        assert self._main_view is not None
        check_worked(self._main_view)
        found = re.search(r"<title>(.*?)</title>", self._page())
        assert found is not None
        return html.unescape(found[1])

    def sidebar_button_text(self, view: View) -> str:
        return self._sidebar_button(view)["title"] or ""

    async def click_sidebar_button(self, view: View) -> None:
        # as `page.js` does: the browser retracts the sidebar, then posts how it is now
        is_expanded = self._sidebar_button(view)["aria-expanded"] == "true"
        values = json.loads(self._sidebar_button(view)["hx-vals"] or "{}")
        self._send(view, {**values, "expanded": "false" if is_expanded else "true"})

    async def click_link(self, view: View) -> None:
        assert self._client is not None
        link = _element(self._page(), _view_id(view))
        self._send(view, json.loads(link.attributes["hx-vals"] or "{}"))

    def crumbs(self, view: View) -> list[tuple[str, bool]]:
        return [(text, values is not None) for text, values in self._crumbs(view)]

    async def click_crumb(self, view: View, text: str) -> None:
        (values,) = [values for crumb, values in self._crumbs(view) if crumb == text]
        assert values is not None
        self._send(view, values)

    def page_entries(self, router: Router) -> list[str]:
        check_worked(router)
        finder = _PageEntryFinder()
        finder.feed(self._page())
        return finder.entries

    async def click_page_entry(self, router: Router, title: str) -> None:
        check_worked(router)
        (page,) = [page for page in router.pages if page.title == title]
        descendants = _element(self._page(), _widget_id(page.action.renderer)).descendants
        link = [attributes for tag, attributes in descendants if tag == "a"]
        # the entry is its link, in a toolbar, or holds it, in a side list
        attributes = (
            link[0] if link else _element(self._page(), _widget_id(page.action.renderer)).attributes
        )
        self._send(page.action, json.loads(attributes["hx-vals"] or "{}"))

    def inner_rows(self) -> list[list[str]]:
        check_worked(main_router(self._main_view))
        page = self._page()
        rows = _PageEntryFinder("inner_page_tabs")
        rows.feed(page)
        steps = self._steps(page)
        titles = [title + ("" if values is not None else " ▾") for title, values, _ in steps]
        return [*rows.rows, *([titles] if titles else [])]

    def step_separators(self) -> int:
        check_worked(main_router(self._main_view))
        page = self._page()
        return _element(page, _bars_id(page)).text.count("\u203a")

    async def click_step(self, title: str) -> list[str]:
        check_worked(main_router(self._main_view))
        ((_, values, entries),) = [step for step in self._steps(self._page()) if step[0] == title]
        if values:
            assert self._client is not None
            bars = _bars_id(self._page())
            answer = self._client.post(f"/_composeui/widget/{bars}", data=values)
            assert answer.status_code == 200
        return entries

    async def pick_step_page(self, title: str) -> None:
        shown = self._page()
        entries = [
            (page.action, _find(shown, _widget_id(page.action.renderer)))
            for inner in inner_routers(main_router(self._main_view))
            for page in inner.pages
            if page.title == title
        ]
        ((action, entry),) = [each for each in entries if each[1] is not None]
        assert entry is not None
        self._send(action, json.loads(entry.descendants[0][1]["hx-vals"] or "{}"))

    def _sidebar_button(self, view: View) -> dict[str, Optional[str]]:
        """Read the attributes of the header's button of a sidebar."""
        return _element(self._page(), f"{_view_id(view)}-toggle").attributes

    @staticmethod
    def _steps(page: str) -> list[tuple[str, Optional[dict[str, str]], list[str]]]:
        """Read the breadcrumb: each title, with the post of its link, or its list's pages.

        An empty post for the title of the page shown, without a list.
        """
        finder = _StepFinder()
        finder.feed(page)
        return finder.steps

    def _crumbs(self, view: View) -> list[tuple[str, Optional[dict[str, str]]]]:
        """Find the crumbs of `view`'s breadcrumb: each one's text, and its link's post."""
        assert self._client is not None
        finder = _CrumbFinder(_view_id(view))
        finder.feed(self._page())
        return finder.crumbs


class _CrumbFinder(HTMLParser):
    """Find the crumbs of a breadcrumb, by its id: each one's text, and its link's post."""

    def __init__(self, element_id: str) -> None:
        super().__init__()
        self._element_id = element_id
        self._depth = 0  # the tags open in the breadcrumb, from it
        self.crumbs: list[tuple[str, Optional[dict[str, str]]]] = []

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        attributes = dict(attrs)
        if self._depth == 0 and attributes.get("id") != self._element_id:
            return
        self._depth += 1
        if tag == "li":
            self.crumbs.append(("", None))
        elif tag in ("a", "button"):
            text, _ = self.crumbs[-1]
            self.crumbs[-1] = (text, json.loads(attributes.get("hx-vals") or "{}"))

    @override
    def handle_endtag(self, tag: str) -> None:
        if self._depth > 0:
            self._depth -= 1

    @override
    def handle_data(self, data: str) -> None:
        if self._depth > 2 and self.crumbs:
            text, values = self.crumbs[-1]
            self.crumbs[-1] = (text + data, values)


class _PageEntryFinder(HTMLParser):
    """Find the entries of the pages, in the header's toolbar or the sidebar's side list.

    `entries` writes them as `Driver.page_entries` does: a section's heading shows while
    one of its list's entries does (`app.css`).
    """

    def __init__(self, *places: str) -> None:
        super().__init__()
        self._places = places or ("page_tabs", "page_list")
        #: the index of the first item of each toolbar found
        self._starts: list[int] = []
        self._depth = 0  # the tags open in the toolbar or the list, from it
        self._group = 0  # the list of a section, in the side list
        #: each heading's or entry's group, whether it's a heading, its text's parts,
        #: whether it's hidden, and whether it's the page shown
        self._items: list[tuple[int, bool, list[str], bool, list[bool]]] = []

    @property
    def rows(self) -> list[list[str]]:
        """The entries of each toolbar found: they have no heading, nor here a hidden entry."""
        ends = [*self._starts[1:], len(self._items)]
        return [self.entries[start:end] for start, end in zip(self._starts, ends)]

    @property
    def entries(self) -> list[str]:
        shown_groups = {
            group
            for group, is_heading, _, hidden, _ in self._items
            if not is_heading and not hidden
        }
        return [
            f"[{' '.join(text)}]" if is_heading else ("> " if current[0] else "") + " ".join(text)
            for group, is_heading, text, hidden, current in self._items
            if not hidden and (not is_heading or group in shown_groups)
        ]

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        attributes = dict(attrs)
        if self._depth == 0 and attributes.get("data-cui") not in self._places:
            return
        if self._depth == 0:
            self._starts.append(len(self._items))
        self._depth += 1
        if tag == "ul":
            self._group += 1
        elif "menu-title" in (attributes.get("class") or ""):
            self._items.append((self._group, True, [], False, [False]))
        elif attributes.get("data-cui") == "action":
            self._items.append((self._group, False, [], "hidden" in attributes, [False]))
        if attributes.get("aria-current") == "page":
            self._items[-1][4][0] = True

    @override
    def handle_endtag(self, tag: str) -> None:
        if self._depth > 0:
            self._depth -= 1

    @override
    def handle_data(self, data: str) -> None:
        if self._depth > 0 and self._items and data.strip():
            self._items[-1][2].append(data.strip())


def _bars_id(page: str) -> str:
    found = re.search(r'<div id="([^"]+)" data-cui="page_bars"', page)
    assert found is not None
    return found[1]


class _StepFinder(HTMLParser):
    """Find the steps of the breadcrumb of the routers inside the page shown (`_steps`)."""

    def __init__(self) -> None:
        super().__init__()
        self._is_inside = False
        self._list_depth = 0  # the lists open in the step
        self._is_hidden = False  # the page that the list is at
        self.steps: list[tuple[str, Optional[dict[str, str]], list[str]]] = []

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        attributes = dict(attrs)
        if attributes.get("data-cui") == "page_trail":
            self._is_inside = True
        elif not self._is_inside:
            return
        elif tag == "ul":
            self._list_depth += 1
            title, _, entries = self.steps[-1]
            self.steps[-1] = (title, None, entries)
        elif tag == "li" and self._list_depth == 0:
            self.steps.append(("", {}, []))
        elif tag == "li":
            is_off = "menu-disabled" in (attributes.get("class") or "")
            self._is_hidden = "hidden" in attributes
            if not self._is_hidden:
                self.steps[-1][2].append(" (off)" if is_off else "")
        elif tag == "a" and self._list_depth > 0 and attributes.get("aria-current") == "page":
            self.steps[-1][2][-1] = "> "
        elif tag == "a" and self._list_depth == 0:
            self.steps[-1] = ("", json.loads(attributes["hx-vals"] or "{}"), [])

    @override
    def handle_endtag(self, tag: str) -> None:
        if tag == "ul" and self._is_inside:
            self._list_depth -= 1
        elif tag == "nav":
            self._is_inside = False

    @override
    def handle_data(self, data: str) -> None:
        text = data.strip()
        if not self._is_inside or text in ("", "\u203a"):
            return
        title, values, entries = self.steps[-1]
        if self._list_depth == 0:
            self.steps[-1] = (title + text, values, entries)
            return
        if self._is_hidden:
            return
        entry = entries[-1]
        is_off = entry.endswith(" (off)")
        entry = entry.removesuffix(" (off)")
        entry += (" " if entry not in ("", "> ") else "") + text
        entries[-1] = entry + (" (off)" if is_off else "")
