"""The tables, on the web."""

from __future__ import annotations

import json
from html.parser import HTMLParser
from typing import TYPE_CHECKING, Optional, cast

from typing_extensions import override

from composeui.core.view import TableView
from tests.contracts.driver import check_worked
from tests.contracts.webdriver.base import WebBase, _Control, _ControlFinder, _view_id
from tests.webcore.support import _element, _find

if TYPE_CHECKING:
    from composeui.core.view import TableMixin, View


class WebTables(WebBase):
    #: whether a row's menu is open: its list, while the focus is in it; its entry's
    #: click takes the focus away
    _is_menu_open = False

    def cell_look(
        self, view: View, position: int, column: int
    ) -> tuple[Optional[str], Optional[str]]:
        assert self._client is not None
        widget_id = _view_id(view)
        finder = _CellFinder()
        finder.feed(self._client.get(f"/_composeui/widget/{widget_id}").text)
        style = finder.rows[position][column]
        if style is None:
            return None, None
        looks = dict(part.split(": ") for part in style.split("; "))
        return looks["background-color"], looks["color"]

    def row_texts(self, view: View, position: int) -> list[str]:
        finder = _RowFinder(f"{_view_id(view)}-rows")
        finder.feed(self._page())
        return finder.rows[position]

    def table_texts(self, view: View) -> list[str]:
        # as swapped in the page, not asked again: what the language changed must be sent
        table = _find(self._page(), _view_id(view))
        assert table is not None
        return [table.text]

    async def open_row_menu(self, view: View, position: int) -> None:
        assert self._client is not None
        widget_id = _view_id(view)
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
        finder = _ControlFinder(f"{_view_id(view)}-body")
        finder.feed(self._client.get(f"/_composeui/widget/{_view_id(view)}").text)
        return [
            control for control in finder.controls if control.attributes.get("role") == "menuitem"
        ]

    async def click_row(self, view: View, position: int, *, extends: bool = False) -> None:
        shown = view.shown_rows[position] if isinstance(view, TableView) else position
        row = _element(self._page(), f"{_view_id(view)}-row-{shown}")
        form = json.loads(row.attributes["hx-vals"] or "")
        self._send(view, {**form, "extended": "true"} if extends else form)

    async def click_cell(self, view: View, position: int, column: int) -> None:
        assert self._client is not None
        row = cast("TableMixin", view).shown_rows[position]
        page = self._page()
        cell = _element(page, f"{_view_id(view)}-cell-{row}-{column}")
        self._send(view, json.loads(cell.attributes["hx-vals"] or "{}"))

    async def type_cell(self, view: View, position: int, column: int, text: str) -> None:
        check_worked(view)
        cell = {"row": str(cast("TableMixin", view).shown_rows[position]), "column": str(column)}
        # the cell's double click shows its field; Enter posts its text
        self._send(view, {"event": "start_edit", **cell})
        self._send(view, {"event": "edit", **cell, "text": text})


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
