"""The web driver: the posts the page sends, through the Starlette test client.

The page posts a field's text on `input`, as the user types, and again on `change`, when the field
loses the focus after a change, with the values of its box (`hx-vals`, a date range's end),
and a text area's line breaks as the form encodes them, CRLF. A check box posts on
`change`, and a slider its value, or a range its two positions, on `input` and `change`.
A radio button or a drop-down list posts its choice's key on `change`, a choice's box
its key and its state, the search field its text, a tree's button its node's path. What the
page's scripts do is for `tests/test_browser.py`.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from contextlib import asynccontextmanager
from html.parser import HTMLParser
from typing import TYPE_CHECKING, Literal, NamedTuple, Optional, cast

from typing_extensions import override

from composeui.core._views.navigation import address_of, inner_routers
from composeui.core.renderer import RendererContainer
from composeui.core.view import Router, StatusZones, TableView
from composeui.webcore.webapplication import WebApplication
from tests.contracts.support import main_router
from tests.webcore.support import _Browser, _element, _find, _widget_id

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Callable, Mapping

    from starlette.testclient import TestClient

    from composeui.core.view import MainView, TableMixin, View


class WebDriver:
    def __init__(self) -> None:
        self._client: Optional[TestClient] = None
        self._main_view: Optional[MainView] = None
        self._part = 0  # the text box typed in, which posts `change` once left
        #: what it posted, until the page is read again, which shows the values instead
        self._typed: Optional[dict[str, str]] = None
        self._is_edited = False  # typed in since the last `change`, as `page.js` notes
        #: whether a row's menu is open: its list, while the focus is in it; its entry's
        #: click takes the focus away
        self._is_menu_open = False

    @asynccontextmanager
    async def open(self, main_view: MainView) -> AsyncGenerator[None, None]:
        app = WebApplication(build_main_view=lambda: main_view)
        with _Browser(app.create_starlette_app()) as client:
            client.get("/")  # starts the session, which renders the view
            self._client = client
            self._main_view = main_view
            yield

    @asynccontextmanager
    async def by_code(self) -> AsyncGenerator[None, None]:
        yield  # a post is handled before its response: nothing waits

    async def wait_until(self, condition: Callable[[], bool]) -> None:
        assert self._client is not None
        deadline = time.monotonic() + 10
        # a thread changes the session under its lock: read it after a request, which waits
        # for the lock, as the page's poller does
        self._client.get("/_composeui/jobs")
        while not condition() and time.monotonic() < deadline:
            await asyncio.sleep(0.01)
            self._client.get("/_composeui/jobs")
        assert condition()

    async def type(self, view: View, text: str, *, part: int = 0) -> None:
        _, attributes, _ = self._text_boxes(view)[part]  # before the post: it loads the page
        typed = self._post(view, part, "input", text)
        self._part = part
        self._typed = typed
        self._is_edited = typed is not None
        if typed is not None and attributes.get("data-finished-text") == "decimal":
            # as `page.js` does once the field is left, before it posts the text
            self._typed = {**typed, "value": typed["value"].replace(",", ".")}

    async def visit(self, view: View) -> None:
        self._part = 0

    async def enter(self, view: View) -> None:
        self._finish_edit(view)

    async def leave(self, view: View) -> None:
        self._finish_edit(view)

    def _finish_edit(self, view: View) -> None:
        """Post `change` after an edit, as `page.js` does: `tests/test_browser.py` checks it."""
        if not self._is_edited:
            return
        self._is_edited = False
        if self._typed is not None:  # the text typed, as the field still shows it
            self._send(view, {**self._typed, "event": "change"})
        else:
            self._post(view, self._part, "change", self.shown_text(view, part=self._part))

    def shown_text(self, view: View, *, part: int = 0) -> str:
        return _shown_text(self._text_boxes(view)[part])

    def edits(self, text: str) -> list[str]:
        return [text]  # posted once, as a page whose answers are slow does

    async def toggle(self, view: View) -> None:
        # an unchecked box posts no value
        self._send(
            view,
            {"event": "change"} if self.is_checked(view) else {"event": "change", "checked": "on"},
        )

    def is_checked(self, view: View) -> bool:
        (box,) = self._inputs(view)
        return "checked" in box

    async def slide(self, view: View, end: Literal["start", "end"]) -> None:
        inputs = self._inputs(view)
        # a range's inputs post both positions: the low one moves to the start, the high one
        # to the end
        moved = inputs[0] if end == "start" else inputs[-1]
        form = {str(attributes["name"]): str(attributes["value"]) for attributes in inputs}
        form[str(moved["name"])] = str(moved["min" if end == "start" else "max"])
        for event in ("input", "change"):
            self._send(view, {"event": event, **form})

    def slider_text(self, view: View) -> str:
        assert self._client is not None
        return _element(self._page(), _widget_id(view.renderer)).text

    def status_message(self, view: View) -> str:
        assert self._client is not None
        return _element(self._page(), _widget_id(view.renderer)).text

    def status_zones(self, view: MainView) -> list[str]:
        page = self._page()
        # the status bar's line, after the page's content: what it doesn't hold isn't found
        line = page[page.index('data-cui="status_line"') :]
        zones = [
            zone
            for group in view.children_views
            if isinstance(group, StatusZones)
            and "hidden" not in _element(line, _widget_id(group.renderer)).attributes
            for zone in group.children_views
        ]
        ids = sorted((_widget_id(zone.renderer) for zone in zones), key=line.index)
        shown = [_element(line, zone_id) for zone_id in ids]
        return [
            element.attributes.get("value") or element.text
            for element in shown
            if "hidden" not in element.attributes
        ]

    def log_text(self, view: View) -> str:
        assert self._client is not None
        return _element(self._page(), _widget_id(view.renderer)).text

    async def pick(self, view: View, label: str) -> None:
        (control,) = [c for c in self._choices(view) if c.text == label]
        self._send(
            view, {_widget_id(view.renderer): str(control.attributes["value"]), "event": "change"}
        )

    def chosen(self, view: View) -> Optional[str]:
        summary = self._summary(view)
        if summary is not None:  # a list with a search: the choice's label, or nothing
            return None if summary == "" else summary
        picked = [
            control
            for control in self._choices(view)
            if "checked" in control.attributes or "selected" in control.attributes
        ]
        assert len(picked) <= 1
        # a drop-down list's empty choice, while none is picked
        return picked[0].text if picked and picked[0].attributes["value"] != "" else None

    async def search(self, view: View, text: str) -> None:
        self._send(view, {"event": "search", "search": text})

    async def check(self, view: View, label: str) -> None:
        (box,) = [box for box in self._boxes(view) if box.text == label]
        values: dict[str, str] = json.loads(str(box.attributes["hx-vals"]))
        # an unchecked box posts no value
        self._send(view, values if "checked" in box.attributes else {**values, "checked": "on"})

    async def open_list(self, view: View) -> None:
        # what the page posts as the focus comes into the list (`page.js`)
        self._send(view, {"event": "opened"})

    def listed(self, view: View) -> list[str]:
        assert self._client is not None
        finder = _LineFinder(f"{_widget_id(view.renderer)}-list")
        finder.feed(self._page())
        return finder.lines

    def checks(self, view: View) -> list[tuple[str, bool]]:
        return [(box.text, "checked" in box.attributes) for box in self._boxes(view)]

    def check_all_state(self, view: View) -> Optional[bool]:
        (box,) = [
            control
            for control in self._controls(view)
            if control.attributes.get("id") == f"{_widget_id(view.renderer)}-all-box"
        ]
        # partly checked, as the page's script shows it
        return None if "data-indeterminate" in box.attributes else "checked" in box.attributes

    def shown_nodes(self, view: View) -> list[tuple[str, ...]]:
        return list(self._tree_buttons(view, "node"))

    def tree_note(self, view: View) -> Optional[str]:
        note = _find(self._page(), f"{_widget_id(view.renderer)}-list")
        return note.text.strip() if note is not None and note.tag == "p" else None

    async def select_node(self, view: View, labels: tuple[str, ...]) -> None:
        self._send(view, json.loads(str(self._tree_buttons(view, "node")[labels]["hx-vals"])))

    async def toggle_node(self, view: View, labels: tuple[str, ...]) -> None:
        self._send(view, json.loads(str(self._tree_buttons(view, "toggle")[labels]["hx-vals"])))

    def selected_node(self, view: View) -> Optional[tuple[str, ...]]:
        selected = [
            labels
            for labels, attributes in self._tree_buttons(view, "node").items()
            if attributes.get("aria-current") == "true"
        ]
        assert len(selected) <= 1
        return selected[0] if selected else None

    def expanded_nodes(self, view: View) -> list[tuple[str, ...]]:
        return [
            labels
            for labels, attributes in self._tree_buttons(view, "toggle").items()
            if attributes.get("aria-expanded") == "true"
        ]

    def cell_look(
        self, view: View, position: int, column: int
    ) -> tuple[Optional[str], Optional[str]]:
        assert self._client is not None
        widget_id = _widget_id(view.renderer)
        finder = _CellFinder()
        finder.feed(self._client.get(f"/_composeui/widget/{widget_id}").text)
        style = finder.rows[position][column]
        if style is None:
            return None, None
        looks = dict(part.split(": ") for part in style.split("; "))
        return looks["background-color"], looks["color"]

    def row_texts(self, view: View, position: int) -> list[str]:
        finder = _RowFinder(f"{_widget_id(view.renderer)}-rows")
        finder.feed(self._page())
        return finder.rows[position]

    def table_texts(self, view: View) -> list[str]:
        # as swapped in the page, not asked again: what the language changed must be sent
        table = _find(self._page(), _widget_id(view.renderer))
        assert table is not None
        return [table.text]

    async def open_row_menu(self, view: View, position: int) -> None:
        assert self._client is not None
        widget_id = _widget_id(view.renderer)
        finder = _ControlFinder(f"{widget_id}-body")
        finder.feed(self._client.get(f"/_composeui/widget/{widget_id}").text)
        buttons = [
            control.attributes
            for control in finder.controls
            if '"open_menu"' in str(control.attributes.get("hx-vals"))
        ]
        self._send(view, json.loads(buttons[position]["hx-vals"] or ""))
        self._is_menu_open = True

    def menu_entries(self, view: View) -> list[tuple[str, bool]]:
        if not self._is_menu_open:
            return []
        return [
            (control.text, "disabled" not in control.attributes)
            for control in self._menu_buttons(view)
        ]

    async def pick_menu_entry(self, view: View, text: str) -> None:
        (entry,) = [control for control in self._menu_buttons(view) if control.text == text]
        self._send(view, json.loads(entry.attributes.get("hx-vals") or ""))
        self._is_menu_open = False

    def _menu_buttons(self, view: View) -> list[_Control]:
        """Find the entries of the row's list that holds them: the menu's row's."""
        assert self._client is not None
        finder = _ControlFinder(f"{_widget_id(view.renderer)}-body")
        finder.feed(self._client.get(f"/_composeui/widget/{_widget_id(view.renderer)}").text)
        return [
            control for control in finder.controls if control.attributes.get("role") == "menuitem"
        ]

    def _controls(self, view: View) -> list[_Control]:
        assert self._client is not None
        finder = _ControlFinder(_widget_id(view.renderer))
        finder.feed(self._page())
        return finder.controls

    def _choices(self, view: View) -> list[_Control]:
        """Find the radio buttons or the options of `view`, each with its label."""
        return [
            control
            for control in self._controls(view)
            if control.tag == "option"
            or control.attributes.get("type") == "radio"
            or control.attributes.get("role") == "option"
        ]

    def _summary(self, view: View) -> Optional[str]:
        """Read what a drop-down list with a search shows closed; None for another view."""
        assert self._client is not None
        summary = _find(self._page(), f"{_widget_id(view.renderer)}-summary")
        return None if summary is None else summary.text.strip()

    def _boxes(self, view: View) -> list[_Control]:
        """Find the boxes of `view`'s choices shown, each with its label: not the check-all box."""
        return [
            control
            for control in self._controls(view)
            if control.attributes.get("type") == "checkbox"
            and '"toggle"' in str(control.attributes.get("hx-vals"))
        ]

    def _tree_buttons(
        self, view: View, kind: Literal["node", "toggle"]
    ) -> dict[tuple[str, ...], Mapping[str, Optional[str]]]:
        """Find the buttons of `view`'s tree shown, by the labels down to their node.

        A node's button holds its label; its arrow, before it, is named after it.
        """
        buttons: dict[tuple[str, ...], Mapping[str, Optional[str]]] = {}
        above: list[str] = []
        nodes = [
            control
            for control in self._controls(view)
            if control.tag == "button" and "data-clear-search" not in control.attributes
        ]
        # the top-level nodes' depth: 1 in the lists under a search
        top = min((control.depth for control in nodes), default=0)
        for control in nodes:
            depth = control.depth - top
            label = control.attributes.get("aria-label") or control.text
            labels = (*above[:depth], label)
            above[depth:] = [label]
            is_toggle = "aria-expanded" in control.attributes
            if is_toggle == (kind == "toggle"):
                buttons[labels] = control.attributes
        return buttons

    async def click_row(self, view: View, position: int, *, extends: bool = False) -> None:
        shown = view.shown_rows[position] if isinstance(view, TableView) else position
        row = _element(self._page(), f"{_widget_id(view.renderer)}-row-{shown}")
        form = json.loads(row.attributes["hx-vals"] or "")
        self._send(view, {**form, "extended": "true"} if extends else form)

    async def click_cell(self, view: View, position: int, column: int) -> None:
        assert self._client is not None
        row = cast("TableMixin", view).shown_rows[position]
        page = self._page()
        cell = _element(page, f"{_widget_id(view.renderer)}-cell-{row}-{column}")
        self._send(view, json.loads(cell.attributes["hx-vals"] or "{}"))

    async def type_cell(self, view: View, position: int, column: int, text: str) -> None:
        cell = {"row": str(cast("TableMixin", view).shown_rows[position]), "column": str(column)}
        # the cell's double click shows its field; Enter posts its text
        self._send(view, {"event": "start_edit", **cell})
        self._send(view, {"event": "edit", **cell, "text": text})

    async def click_link(self, view: View) -> None:
        assert self._client is not None
        link = _element(self._page(), _widget_id(view.renderer))
        self._send(view, json.loads(link.attributes["hx-vals"] or "{}"))

    def crumbs(self, view: View) -> list[tuple[str, bool]]:
        return [(text, values is not None) for text, values in self._crumbs(view)]

    async def click_crumb(self, view: View, text: str) -> None:
        (values,) = [values for crumb, values in self._crumbs(view) if crumb == text]
        assert values is not None
        self._send(view, values)

    def page_entries(self, router: Router) -> list[str]:
        finder = _PageEntryFinder()
        finder.feed(self._page())
        return finder.entries

    async def click_page_entry(self, router: Router, title: str) -> None:
        (page,) = [page for page in router.pages if page.title == title]
        descendants = _element(self._page(), _widget_id(page.action.renderer)).descendants
        link = [attributes for tag, attributes in descendants if tag == "a"]
        # the entry is its link, in a toolbar, or holds it, in a side list
        attributes = (
            link[0] if link else _element(self._page(), _widget_id(page.action.renderer)).attributes
        )
        self._send(page.action, json.loads(attributes["hx-vals"] or "{}"))

    def inner_rows(self) -> list[list[str]]:
        page = self._page()
        rows = _PageEntryFinder("inner_page_tabs")
        rows.feed(page)
        steps = self._steps(page)
        titles = [title + ("" if values is not None else " ▾") for title, values, _ in steps]
        return [*rows.rows, *([titles] if titles else [])]

    def step_separators(self) -> int:
        page = self._page()
        return _element(page, _bars_id(page)).text.count("\u203a")

    async def click_step(self, title: str) -> list[str]:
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

    @staticmethod
    def _steps(page: str) -> list[tuple[str, Optional[dict[str, str]], list[str]]]:
        """Read the breadcrumb: each title, with the post of its link, or its list's pages.

        An empty post for the title of the page shown, without a list.
        """
        finder = _StepFinder()
        finder.feed(page)
        return finder.steps

    def tooltip(self, view: View, *, part: Literal["field", "label", "log"] = "field") -> str:
        renderer = view.renderer
        if isinstance(renderer, RendererContainer):
            renderer = renderer.get_renderer(part)
        return _element(self._page(), _widget_id(renderer)).attributes.get("title") or ""

    def is_invalid(self, view: View) -> bool:
        field = _element(self._page(), _widget_id(view.renderer))
        marks = [field.attributes, *(attributes for _, attributes in field.descendants)]
        return any(attributes.get("aria-invalid") == "true" for attributes in marks)

    def row_label(self, view: View) -> Optional[str]:
        renderer = view.renderer
        assert isinstance(renderer, RendererContainer)  # a form row's
        label_id = _widget_id(renderer.get_renderer("label"))
        if "hidden" in _element(self._page(), label_id).attributes:
            return None
        return _element(self._page(), f"{label_id}-text").text

    def dialog_buttons(self, view: View) -> list[str]:
        finder = _AnswerFinder(_widget_id(view.renderer))
        finder.feed(self._page())
        return finder.answers

    async def press_escape(self, view: View) -> None:
        # the browser closes the dialog, and htmx posts the `cancel` it triggers on
        dialog = _element(self._page(), _widget_id(view.renderer)).attributes
        if dialog.get("hx-trigger") == "cancel":
            self._send(view, json.loads(dialog["hx-vals"] or "{}"))

    def _crumbs(self, view: View) -> list[tuple[str, Optional[dict[str, str]]]]:
        """Find the crumbs of `view`'s breadcrumb: each one's text, and its link's post."""
        assert self._client is not None
        finder = _CrumbFinder(_widget_id(view.renderer))
        finder.feed(self._page())
        return finder.crumbs

    def _page(self) -> str:
        """Get the page at the address of the page it shows, as a reload does.

        An app with pages: at `/`, it would show the first page.
        """
        assert self._client is not None
        assert self._main_view is not None
        self._typed = None
        router = next(
            (view for view in self._main_view.children_views if isinstance(view, Router)), None
        )
        address = "/" if router is None else address_of(router.current_path, router.current_query)
        return str(self._client.get(address).text)

    def _inputs(self, view: View) -> list[Mapping[str, Optional[str]]]:
        assert self._client is not None
        field = _element(self._page(), _widget_id(view.renderer))
        return [attributes for tag, attributes in field.descendants if tag == "input"]

    def _text_boxes(self, view: View) -> list[tuple[str, dict[str, Optional[str]], str]]:
        """Find the boxes that the user types in, in order: each one's tag, attributes, text.

        The field, or its own: a date's, a file path's, a date range's two, a text editor's
        text area.
        """
        assert self._client is not None
        page = self._page()
        field = _element(page, _widget_id(view.renderer))
        if any(tag == "textarea" for tag, _ in field.descendants):
            field = _element(page, f"{_widget_id(view.renderer)}-text")
        if field.tag == "textarea":  # the field itself, its text the area's
            return [(field.tag, field.attributes, field.text)]
        boxes = [
            (tag, attributes, "")
            for tag, attributes in [(field.tag, field.attributes), *field.descendants]
            if tag == "input" and attributes.get("name") == "value"
        ]
        assert boxes
        return boxes

    def _post(self, view: View, part: int, event: str, text: str) -> Optional[dict[str, str]]:
        """Post `text` as the field's, and get what it posted, None for a read-only field."""
        _, attributes, _ = self._text_boxes(view)[part]
        if "readonly" in attributes:  # a browser neither types in it nor posts it
            return None
        box_values: dict[str, str] = json.loads(attributes.get("hx-vals") or "{}")
        value = text.replace("\n", "\r\n")
        form = {**box_values, "value": value, "event": event}
        self._send(view, form)
        return form

    def _send(self, view: View, form: Mapping[str, str]) -> None:
        assert self._client is not None
        response = self._client.post(f"/_composeui/widget/{_widget_id(view.renderer)}", data=form)
        assert response.status_code == 200


def _shown_text(box: tuple[str, dict[str, Optional[str]], str]) -> str:
    tag, attributes, text = box
    if tag == "textarea":
        # a browser drops a new line just after `<textarea>`
        return text.removeprefix("\n")
    value = attributes["value"]
    assert value is not None
    return value


class _Control(NamedTuple):
    tag: str
    attributes: dict[str, Optional[str]]
    text: str  # its label: the text after it in its label, or in it
    depth: int  # the lists it is in, in the element: a tree node's depth


class _ControlFinder(HTMLParser):
    """Find the inputs, options and buttons in an element, each with its label."""

    _VOID = frozenset({"input", "img", "br", "hr", "meta", "link", "source"})

    def __init__(self, element_id: str) -> None:
        super().__init__()
        self._element_id = element_id
        self._open: list[str] = []  # the tags open in the element, from it
        self.controls: list[_Control] = []
        self._labeled: Optional[int] = None  # the control whose label the text is
        self._text: list[str] = []

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        attributes = dict(attrs)
        if not self._open and attributes.get("id") != self._element_id:
            return
        if tag in ("input", "option", "button"):
            self._finish()
            depth = self._open[1:].count("ul")  # the element's own list left out
            self.controls.append(_Control(tag, attributes, "", depth))
            self._labeled = len(self.controls) - 1
        if tag not in self._VOID:
            self._open.append(tag)

    @override
    def handle_endtag(self, tag: str) -> None:
        if not self._open:
            return
        if tag in ("label", "option", "button"):  # the end of a control's label
            self._finish()
        self._open.pop()

    @override
    def handle_data(self, data: str) -> None:
        if self._labeled is not None:
            self._text.append(data)

    def _finish(self) -> None:
        if self._labeled is not None:
            control = self.controls[self._labeled]
            self.controls[self._labeled] = control._replace(text="".join(self._text).strip())
        self._labeled, self._text = None, []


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


class _AnswerFinder(HTMLParser):
    """Find the texts of the answering buttons of a dialog, by its id, in order."""

    def __init__(self, element_id: str) -> None:
        super().__init__()
        self._element_id = element_id
        self._depth = 0  # the tags open in the dialog, from it
        self._answer_depth = 0  # the tags open in an answering button, from it
        self.answers: list[str] = []

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        attributes = dict(attrs)
        if self._depth == 0 and attributes.get("id") != self._element_id:
            return
        self._depth += 1
        if self._answer_depth > 0:
            self._answer_depth += 1
        elif tag == "button":
            event = json.loads(attributes.get("hx-vals") or "{}").get("event")
            if event in ("accept", "reject"):
                self._answer_depth = 1
                self.answers.append("")

    @override
    def handle_endtag(self, tag: str) -> None:
        if self._depth > 0:
            self._depth -= 1
        if self._answer_depth > 0:
            self._answer_depth -= 1

    @override
    def handle_data(self, data: str) -> None:
        if self._answer_depth > 0:
            self.answers[-1] += data


class _LineFinder(HTMLParser):
    """Find the text of each line of a list, by its id."""

    def __init__(self, list_id: str) -> None:
        super().__init__()
        self._list_id = list_id
        self._depth = 0  # the tags open in the list, from it
        self.lines: list[str] = []

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        if self._depth == 0 and dict(attrs).get("id") != self._list_id:
            return
        self._depth += 1
        if tag == "li":
            self.lines.append("")

    @override
    def handle_endtag(self, tag: str) -> None:
        if self._depth > 0:
            self._depth -= 1

    @override
    def handle_data(self, data: str) -> None:
        if self._depth > 1:
            self.lines[-1] += data.strip()


class _CellFinder(HTMLParser):
    """Find the style of each cell of a table's body, row by row, the fillers left out."""

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[Optional[str]]] = []
        self._in_body = False

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        attributes = dict(attrs)
        if tag == "tbody":
            self._in_body = True
        elif self._in_body and tag == "tr" and attributes.get("aria-hidden") != "true":
            self.rows.append([])
        elif self._in_body and tag == "td" and len(self.rows) > 0:
            self.rows[-1].append(attributes.get("style"))

    @override
    def handle_endtag(self, tag: str) -> None:
        if tag == "tbody":
            self._in_body = False


class _RowFinder(HTMLParser):
    """Find the text of each cell that shows in the `<tbody>` of an id, row by row."""

    def __init__(self, body_id: str) -> None:
        super().__init__()
        self.rows: list[list[str]] = []
        self._body_id = body_id
        self._in_body = False
        self._is_shown = False  # in a cell that shows

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        attributes = dict(attrs)
        if tag == "tbody":
            self._in_body = attributes.get("id") == self._body_id
        elif self._in_body and tag == "tr" and "data-window-row" in attributes:
            self.rows.append([])
        elif self._in_body and tag in {"th", "td"} and len(self.rows) > 0:
            self._is_shown = "sr-only" not in (attributes.get("class") or "").split()
            if self._is_shown:
                self.rows[-1].append("")

    @override
    def handle_endtag(self, tag: str) -> None:
        if tag == "tbody":
            self._in_body = False
        elif tag in {"th", "td"}:
            self._is_shown = False

    @override
    def handle_data(self, data: str) -> None:
        if self._in_body and self._is_shown:
            self.rows[-1][-1] += data
