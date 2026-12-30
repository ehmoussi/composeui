"""The tables, on the web."""

from __future__ import annotations

import json
from html.parser import HTMLParser
from typing import TYPE_CHECKING, NamedTuple, Optional

from typing_extensions import override

from tests.contracts.webdriver.base import WebBase, _Control, _ControlFinder, _view_id
from tests.webcore.support import _element, _find, _widget_id

if TYPE_CHECKING:
    from collections.abc import Mapping

    from composeui.core.view import View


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

    async def scroll_to(self, view: View, position: int) -> None:
        frame = _element(self._page(), f"{_view_id(view)}-frame")
        (field,) = [
            attributes
            for _tag, attributes in frame.descendants
            if "data-scroll-start" in attributes
        ]
        # the first row under the headers, that many rows' heights down the frame
        place = {"start": str(position), "offset": str(position)}
        self._send(view, {**json.loads(field["hx-vals"] or ""), **place})

    def column_texts(self, view: View, column: int) -> list[str]:
        return [row.cells[column].text for row in self._table(view).rows]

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
        table = self._table(view)
        self._select_row(view, table, position, extends=extends)
        row = table.rows[position].attributes
        # what `tables.js` posts after the click that selects the row, as the row's marks say
        if extends:
            return
        if "data-activate-on-click" in row:
            self._act_on_row(view, table, position, "activate_row")
        elif "data-expand-on-click" in row and table.rows[position].arrow is not None:
            self._act_on_row(view, table, position, "toggle_detail")

    async def open_row(self, view: View, position: int) -> None:
        table = self._table(view)
        await self.click_row(view, position)
        # the second click selects nothing: `tables.js` stops it
        row = table.rows[position].attributes
        # with an option, the first click acted, and the double click posts nothing; without, it
        # posts the rows' version that the first click saw
        if "data-activate-on-click" not in row and "data-expand-on-click" not in row:
            self._act_on_row(view, table, position, "activate_row")

    def _select_row(self, view: View, table: _Table, position: int, *, extends: bool) -> None:
        form = {**_posted(table.rows[position].attributes), "version": table.version}
        self._send(view, {**form, "extended": "true"} if extends else form)

    def _act_on_row(self, view: View, table: _Table, position: int, event: str) -> None:
        row = table.rows[position].attributes["data-activate"]
        assert row is not None
        self._send(view, {"event": event, "row": row, "version": table.version})

    def _table(self, view: View) -> _Table:
        """Read the table that the page shows: its headers and its rows, without their details."""
        finder = _TableFinder(_view_id(view))
        finder.feed(self._page())
        return _Table(finder.headers, finder.rows, finder.version, finder.note)

    async def selected_positions(self, view: View) -> list[int]:
        rows = [row.attributes for row in self._table(view).rows]
        return [
            position
            for position, row in enumerate(rows)
            if "true" in (row.get("aria-current"), row.get("aria-selected"))
        ]

    async def click_header(self, view: View, column: int) -> None:
        header = self._table(view).headers[column]
        if len(header.buttons) > 0:  # else a plain header, which takes no click
            self._send(view, _posted(header.buttons[0]))

    def shown_order(self, view: View) -> Optional[tuple[int, bool]]:
        orders = [
            (column, header.attributes["aria-sort"] == "descending")
            for column, header in enumerate(self._table(view).headers)
            if header.attributes.get("aria-sort", "none") != "none"
        ]
        assert len(orders) <= 1
        return orders[0] if len(orders) == 1 else None

    async def search_rows(self, view: View, text: str) -> None:
        (field,) = [
            control.attributes
            for control in self._bar(view)
            if control.attributes.get("name") == "search"
        ]
        self._send(view, {**_posted(field), "search": text})

    def row_search(self, view: View) -> str:
        return _element(self._page(), f"{_view_id(view)}-search").attributes["value"] or ""

    def shown_count(self, view: View) -> str:
        count = _find(self._page(), f"{_view_id(view)}-count")
        return "" if count is None or "hidden" in count.attributes else count.text

    def no_row_text(self, view: View) -> str:
        return self._table(view).note

    def _bar(self, view: View) -> list[_Control]:
        finder = _ControlFinder(f"{_view_id(view)}-bar")
        finder.feed(self._page())
        return finder.controls

    def _click_in_bar(self, view: View, event: str, column: Optional[str] = None) -> None:
        """Click the button of the bar that posts `event`, on the filter of `column` if given."""
        posts = [
            _posted(control.attributes)
            for control in self._bar(view)
            if control.tag == "button" and "hx-vals" in control.attributes
        ]
        (post,) = [post for post in posts if (post["event"], post.get("column")) == (event, column)]
        self._send(view, post)

    async def add_filter(
        self, view: View, header: str, text: str, *, is_pattern: bool = False
    ) -> str:
        widget_id = _view_id(view)
        if _find(self._page(), f"{widget_id}-editor") is None:
            self._click_in_bar(view, "open_editor")
        form = _element(self._page(), f"{widget_id}-editor")
        (option,) = [
            control.attributes
            for control in self._bar(view)
            if control.tag == "option" and control.text == header
        ]
        posted = {**_posted(form.attributes), "column": option["value"] or "", "value": text}
        if is_pattern:
            assert option["data-pattern-placeholder"] != ""  # else the page hides the toggle
            posted["pattern"] = "1"
        self._send(view, posted)
        error = _find(self._page(), f"{widget_id}-value-error")
        return "" if error is None else error.text

    def filter_chips(self, view: View) -> list[str]:
        return list(self._chips(view))

    def _chips(self, view: View) -> dict[str, str]:
        """Get the column that each filter's buttons post, by its text."""
        start = f"{_view_id(view)}-chip-"
        return {
            control.text: str(control.attributes["id"]).removeprefix(start)
            for control in self._bar(view)
            if (control.attributes.get("id") or "").startswith(start)
        }

    async def open_filter(self, view: View, chip: str) -> tuple[str, bool]:
        self._click_in_bar(view, "open_editor", self._chips(view)[chip])
        fields = {
            control.attributes.get("name"): control.attributes
            for control in self._bar(view)
            if control.tag == "input"
        }
        return fields["value"]["value"] or "", "checked" in fields["pattern"]

    async def remove_filter(self, view: View, chip: str) -> None:
        self._click_in_bar(view, "remove_filter", self._chips(view)[chip])

    async def clear_filters(self, view: View) -> None:
        self._click_in_bar(view, "clear_filters")

    async def edit_opens(self, view: View, position: int, column: int) -> bool:
        table = self._table(view)
        cell = table.rows[position].cells[column]
        if "data-edit" not in cell.attributes:
            await self.open_row(view, position)
            return False
        self._select_row(view, table, position, extends=False)
        self._start_edit(view, table, position, cell)
        fields = [field for row in self._table(view).rows for field in row.cells[column].fields]
        if len(fields) == 0:
            return False
        (field,) = fields
        # Escape puts the text back before it leaves the field, which posts it
        self._send(view, {**_posted(field), "text": field["value"] or ""})
        return True

    def _start_edit(self, view: View, table: _Table, position: int, cell: _Cell) -> None:
        """Send a double click on a cell, with its row as `table` shows it, as `tables.js` does."""
        cells = table.rows[position].attributes["data-cells"]
        assert cells is not None
        form = {**_posted(cell.attributes), "version": table.version, "cells": cells}
        self._send(view, form)

    async def check_cell(self, view: View, position: int, column: int) -> None:
        (box,) = self._table(view).rows[position].cells[column].fields
        self._click_box(view, box)

    def _click_box(self, view: View, box: _Attributes) -> None:
        """Click a check box: a disabled one takes no click; the form leaves out one unchecked."""
        if "disabled" not in box:
            self._send(view, {**_posted(box), **({} if "checked" in box else {"checked": "on"})})

    def checked_cells(self, view: View, column: int) -> list[bool]:
        return ["checked" in row.cells[column].fields[0] for row in self._table(view).rows]

    async def check_column(self, view: View, column: int) -> None:
        (box,) = self._table(view).headers[column].fields
        self._click_box(view, box)

    def checked_column(self, view: View, column: int) -> Optional[bool]:
        (box,) = self._table(view).headers[column].fields
        return None if "data-indeterminate" in box else "checked" in box

    async def pick_cell(self, view: View, position: int, column: int, text: str) -> None:
        (field,) = self._table(view).rows[position].cells[column].fields
        assert "disabled" not in field
        self._send(view, {**_posted(field), "text": text})

    async def expand_row(self, view: View, position: int) -> None:
        arrow = self._table(view).rows[position].arrow
        assert arrow is not None
        self._send(view, _posted(arrow))

    def expanded_arrows(self, view: View) -> list[Optional[bool]]:
        arrows = [row.arrow for row in self._table(view).rows]
        return [None if arrow is None else arrow["aria-expanded"] == "true" for arrow in arrows]

    def is_detail_shown(self, view: View, detail: View) -> bool:
        table = _element(self._page(), _view_id(view))
        detail_id = _widget_id(detail.renderer)
        return any(attributes.get("id") == detail_id for _tag, attributes in table.descendants)

    async def copy_rows(self, view: View) -> str:
        assert self._client is not None
        copied_id = f"{_view_id(view)}-copied"
        form = _posted(_element(self._page(), copied_id).attributes)
        answer = self._client.post(f"/_composeui/widget/{_view_id(view)}", data=form)
        return _element(answer.text, copied_id).text

    async def click_cell(self, view: View, position: int, column: int) -> None:
        cell = self._table(view).rows[position].cells[column]
        (widget,) = cell.buttons or cell.fields
        if "disabled" not in widget:
            self._send(view, _posted(widget))

    async def type_cell(self, view: View, position: int, column: int, text: str) -> None:
        table = self._table(view)
        # the first click selects the row; the double click shows the cell's field
        self._select_row(view, table, position, extends=False)
        cell = table.rows[position].cells[column]
        self._start_edit(view, table, position, cell)
        (field,) = self._table(view).rows[position].cells[column].fields
        self._send(view, {**_posted(field), "text": text})  # Enter


_Attributes = dict[str, Optional[str]]


def _posted(attributes: Mapping[str, Optional[str]]) -> dict[str, str]:
    """Get what an element posts, from its `hx-vals`."""
    posted: dict[str, str] = json.loads(attributes["hx-vals"] or "")
    return {name: str(value) for name, value in posted.items()}


class _Cell(NamedTuple):
    """A cell or a header: its text, and the fields, buttons and links in it."""

    attributes: _Attributes
    text: str
    fields: list[_Attributes]
    buttons: list[_Attributes]


class _Row(NamedTuple):
    """A row: the cells of the view's columns, and the button of its detail, if it has one."""

    attributes: _Attributes
    cells: list[_Cell]
    arrow: Optional[_Attributes]


class _Table(NamedTuple):
    headers: list[_Cell]
    rows: list[_Row]
    version: str
    note: str  # what it says when no row shows, else ""


class _TableFinder(HTMLParser):
    """Read the table of the view whose element has an id, the tables in its rows left out."""

    def __init__(self, element_id: str) -> None:
        super().__init__()
        self.headers: list[_Cell] = []
        self.rows: list[_Row] = []
        self.version = ""
        self.note = ""
        self._element_id = element_id
        self._is_found = False  # in the element, or past it
        self._tables = 0  # the tables open
        self._is_read = False  # its table is closed
        self._cell: Optional[_Cell] = None
        self._is_note = False
        #: whether the text shows: in a list, only the option picked
        self._shows_text = True

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        attributes = dict(attrs)
        self._is_found = self._is_found or attributes.get("id") == self._element_id
        if not self._is_found or self._is_read:
            return
        if tag == "table":
            self._tables += 1
        if self._tables == 1:
            self._read_tag(tag, attributes)

    def _read_tag(self, tag: str, attributes: _Attributes) -> None:
        if tag == "tbody":
            self.version = attributes["data-version"] or ""
        elif tag == "tr":
            if self.version != "" and "data-activate" in attributes:
                self.rows.append(_Row(attributes, [], None))
        elif tag in {"td", "th"}:
            self._open_cell(tag, attributes)
        elif tag in {"input", "select"} and self._cell is not None:
            self._cell.fields.append(attributes)
        elif tag == "option":
            self._shows_text = "selected" in attributes
        elif tag in {"button", "a"}:
            if self._cell is not None:
                self._cell.buttons.append(attributes)
            elif "aria-expanded" in attributes:
                self.rows[-1] = self.rows[-1]._replace(arrow=attributes)

    def _open_cell(self, tag: str, attributes: _Attributes) -> None:
        if self.version == "":
            self._cell = _Cell(attributes, "", [], []) if tag == "th" else None
        elif "colspan" in attributes:  # across the columns: a detail, a filler or the note
            self._is_note = len(self.rows) == 0
        elif tag == "td" and "w-0" not in (attributes.get("class") or "").split():
            self._cell = _Cell(attributes, "", [], [])

    @override
    def handle_endtag(self, tag: str) -> None:
        if tag == "table" and self._tables > 0:
            self._tables -= 1
            self._is_read = self._tables == 0
        elif self._tables == 1 and tag in {"td", "th"}:
            if self._cell is not None:
                cells = self.headers if self.version == "" else self.rows[-1].cells
                cells.append(self._cell)
            self._cell, self._is_note = None, False
        elif tag == "select":
            self._shows_text = True

    @override
    def handle_data(self, data: str) -> None:
        if self._is_note:
            self.note += data
        elif self._cell is not None and self._tables == 1 and self._shows_text:
            self._cell = self._cell._replace(text=self._cell.text + data)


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
        #: by position in the table: a large one draws those around the ones on screen
        self.rows: dict[int, list[str]] = {}
        self._body_id = body_id
        self._in_body = False
        self._row: list[str] = []
        self._is_shown = False  # in a cell that shows

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        attributes = dict(attrs)
        if tag == "tbody":
            self._in_body = attributes.get("id") == self._body_id
        elif self._in_body and tag == "tr" and "data-window-row" in attributes:
            self._row = []
            # its place among the table's lines, from 1, the headers' first
            self.rows[int(attributes["aria-rowindex"] or "") - 2] = self._row
        elif self._in_body and tag in {"th", "td"} and len(self.rows) > 0:
            self._is_shown = "sr-only" not in (attributes.get("class") or "").split()
            if self._is_shown:
                self._row.append("")

    @override
    def handle_endtag(self, tag: str) -> None:
        if tag == "tbody":
            self._in_body = False
        elif tag in {"th", "td"}:
            self._is_shown = False

    @override
    def handle_data(self, data: str) -> None:
        if self._in_body and self._is_shown:
            self._row[-1] += data
