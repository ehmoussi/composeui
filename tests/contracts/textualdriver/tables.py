"""The tables, on Textual."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional, Union, cast

from rich.style import Style
from rich.text import Text
from textual.geometry import Region
from textual.widgets import (
    Button,
    Input,
    OptionList,
)
from textual.widgets._select import SelectOverlay

from composeui.textualcore.widgets.composefiltertable import (
    EDIT,
    ComposeFilterBar,
    ComposeFilterChip,
    ComposeFilterTable,
)
from composeui.textualcore.widgets.composemenubutton import ComposeMenuPopup
from composeui.textualcore.widgets.composesourcetable import ComposeDataFilterTable
from composeui.textualcore.widgets.composetable import ComposeOptionPicker, ComposeRowEditor
from tests.contracts.textualdriver.base import TextualBase, _widget
from tests.textualcore.support import _widget as _any_widget

if TYPE_CHECKING:
    from textual.widgets import DataTable

    from composeui.core.view import SourceTableView, TableMixin, View

#: the boxes of check box cells and of check-all headers, as the table draws them
_BOXES = {"\u2611": True, "\u2610": False, "\u25a3": None}
#: the end of the header that shows the rows' order: descending or not
_ORDERS = {" \u25b2": False, " \u25bc": True}


class TextualTables(TextualBase):
    def cell_look(
        self, view: View, position: int, column: int
    ) -> tuple[Optional[str], Optional[str]]:
        widget = _widget(view)
        if isinstance(widget, ComposeDataFilterTable):
            # a line of segments: the row's position, then each cell's, when one is colored
            segments = list(widget.table.render_line(position + 1))
            if len(segments) == 1 or segments[1 + column].style == segments[0].style:
                return None, None
            style = segments[1 + column].style
        else:
            assert isinstance(widget, ComposeFilterTable)
            cell = widget.table.get_row_at(position)[column]
            assert isinstance(cell, Text)
            if len(cell.spans) == 0:
                return None, None
            style = Style.parse(str(cell.spans[0].style))
        assert style is not None
        assert style.bgcolor is not None
        assert style.color is not None
        return style.bgcolor.get_truecolor().hex, style.color.get_truecolor().hex

    def row_texts(self, view: View, position: int) -> list[str]:
        widget = _widget(view)
        assert isinstance(widget, ComposeDataFilterTable)
        # as last drawn, under the headers' line
        lines = widget.table.render_lines(Region(0, 0, *widget.table.size))
        place = position - round(widget.table.scroll_offset.y)
        assert place >= 0, "a row out of the view"
        return lines[place + 1].text.split()

    async def scroll_to(self, view: View, position: int) -> None:
        async with self.by_code():
            _box(view).table.scroll_to(y=position, animate=False)

    def column_texts(self, view: View, column: int) -> list[str]:
        box = _box(view)
        if isinstance(box, ComposeDataFilterTable):
            columns = _large_columns(view)
            lines = [box.table.render_line(y).text for y in range(1, box.table.virtual_size.height)]
            return [line[columns[column] : columns[column + 1]].strip() for line in lines]
        cells = [str(cell) for cell in _cells(box, column)]
        return [cell.removesuffix(" \u25be") for cell in cells]  # a drop-down list's arrow

    def table_texts(self, view: View) -> list[str]:
        widget = _widget(view)
        assert isinstance(widget, (ComposeDataFilterTable, ComposeFilterTable))
        # the lines as last drawn, which Textual keeps until the widget asks to draw again
        lines = widget.table.render_lines(Region(0, 0, *widget.table.size))
        return [
            *(text for line in lines if (text := line.text.strip()) != ""),
            *(str(option.prompt) for option in widget.bar.column.query_one(SelectOverlay).options),
            *(
                str(chip.query(Button).first().label)
                for chip in widget.bar.query(ComposeFilterChip)
            ),
            str(widget.bar.count.render()),
        ]

    async def open_row_menu(self, view: View, position: int) -> None:
        assert self._pilot is not None
        table = cast("TableMixin", view)
        async with self.by_code():
            table.selected_rows = [table.shown_rows[position]]
        widget = _widget(view)
        assert isinstance(widget, ComposeFilterTable)
        await self._focus(widget.table)
        await self._press("shift+f10")

    def menu_entries(self, view: View) -> list[tuple[str, bool]]:
        assert self._pilot is not None
        popup = self._pilot.app.screen
        if not isinstance(popup, ComposeMenuPopup):
            return []
        options = popup.query_one(OptionList).options
        return [(str(option.prompt), not option.disabled) for option in options]

    async def pick_menu_entry(self, view: View, text: str) -> None:
        await self._pick_listed(text)

    async def click_row(self, view: View, position: int, *, extends: bool = False) -> None:
        assert self._pilot is not None
        widget = _widget(view)
        assert isinstance(widget, (ComposeFilterTable, ComposeDataFilterTable))
        # the header's line, then a line per row; past the check marks' column
        await self._pilot.click(widget.table, offset=(6, position + 1), shift=extends)
        await self._pilot.pause()

    async def click_cell(self, view: View, position: int, column: int) -> None:
        assert self._pilot is not None
        # the header's line, then a line per row
        x = _column_x(view, column)
        await self._pilot.click(_box(view).table, offset=(x, position + 1))
        await self._pilot.pause()

    async def open_row(self, view: View, position: int) -> None:
        assert self._pilot is not None
        await self._pilot.double_click(_box(view).table, offset=(6, position + 1))
        await self._pilot.pause()

    async def selected_positions(self, view: View) -> list[int]:
        assert self._pilot is not None
        box = _box(view)
        if isinstance(box, ComposeDataFilterTable):
            async with self.by_code():
                self._pilot.app.set_focus(None)
            selected = box.table.get_component_rich_style("data-table--selected").bgcolor
            lines = [
                list(box.table.render_line(y)) for y in range(1, box.table.virtual_size.height)
            ]
            styles = [line[0].style for line in lines]
            return [
                row
                for row, style in enumerate(styles)
                if style is not None and style.bgcolor == selected
            ]
        if _first_column(box.table) == 1:  # a column of check marks: the cursor selects nothing
            marks = [str(box.table.get_row_at(row)[0]) for row in range(box.table.row_count)]
            return [row for row, mark in enumerate(marks) if mark != ""]
        return [box.table.cursor_row] if box.table.show_cursor else []

    async def click_header(self, view: View, column: int) -> None:
        assert self._pilot is not None
        await self._pilot.click(_box(view).table, offset=(_column_x(view, column), 0))
        await self._pilot.pause()

    def shown_order(self, view: View) -> Optional[tuple[int, bool]]:
        orders = [
            (column, _ORDERS[label[-2:]])
            for column, label in enumerate(_labels(view))
            if label[-2:] in _ORDERS
        ]
        assert len(orders) <= 1
        return orders[0] if len(orders) == 1 else None

    async def search_rows(self, view: View, text: str) -> None:
        await self._type_over(_bar(view).search, text)

    def row_search(self, view: View) -> str:
        return _bar(view).search.value

    def shown_count(self, view: View) -> str:
        count = _bar(view).count
        return str(count.render()) if count.display else ""

    def no_row_text(self, view: View) -> str:
        empty = _box(view).empty
        return str(empty.render()) if empty.display else ""

    async def add_filter(
        self, view: View, header: str, text: str, *, is_pattern: bool = False
    ) -> str:
        bar = _bar(view)
        if not bar.is_editing():
            await self._press_button(bar.add_filter)
        await self._focus(bar.column)
        await self._press("enter")
        await self._pick_in(bar.column.query_one(SelectOverlay), header)
        if bar.pattern.display and bar.is_pattern() != is_pattern:
            await self._press_button(bar.pattern)
        assert (bar.pattern.display and bar.is_pattern()) == is_pattern
        async with self.by_code():  # the new chip takes the focus after a refresh
            await self._type_over(bar.value, text)
        return str(bar.value.tooltip) if bar.is_editing() else ""

    def filter_chips(self, view: View) -> list[str]:
        return [_chip_text(chip) for chip in _chips(_bar(view))]

    async def open_filter(self, view: View, chip: str) -> tuple[str, bool]:
        bar = _bar(view)
        await self._press_button(_chip(bar, chip).open_button)
        assert bar.is_editing()
        return bar.value.value, bar.pattern.display and bar.is_pattern()

    async def remove_filter(self, view: View, chip: str) -> None:
        await self._press_button(_chip(_bar(view), chip).remove_button)

    async def clear_filters(self, view: View) -> None:
        await self._press_button(_bar(view).clear)

    async def _press_button(self, button: Button) -> None:
        """Press a button of the bar by key: on a narrow terminal, a click may not reach it."""
        assert button.display
        await self._focus(button)
        await self._press("enter")

    async def _type_over(self, field: Input, text: str) -> None:
        await self._focus(field)
        keys = [{" ": "space"}.get(key, key) for key in text]
        await self._press("ctrl+shift+a", "backspace", *keys, "enter")

    async def edit_opens(self, view: View, position: int, column: int) -> bool:
        assert self._pilot is not None
        x = _column_x(view, column)
        await self._pilot.double_click(_box(view).table, offset=(x, position + 1))
        await self._pilot.pause()
        if not isinstance(self._pilot.app.screen, ComposeRowEditor):
            return False
        await self._press("escape")
        assert not isinstance(self._pilot.app.screen, ComposeRowEditor)
        return True

    async def check_cell(self, view: View, position: int, column: int) -> None:
        await self.click_cell(view, position, column)

    def checked_cells(self, view: View, column: int) -> list[bool]:
        return [_BOXES[str(cell)] is True for cell in _cells(_box(view), column)]

    async def check_column(self, view: View, column: int) -> None:
        await self.click_header(view, column)

    def checked_column(self, view: View, column: int) -> Optional[bool]:
        return _BOXES[_labels(view)[column][0]]

    async def pick_cell(self, view: View, position: int, column: int, text: str) -> None:
        assert self._pilot is not None
        await self.click_cell(view, position, column)
        assert isinstance(self._pilot.app.screen, ComposeOptionPicker)
        await self._pick_listed(text)

    async def expand_row(self, view: View, position: int) -> None:
        assert self._pilot is not None
        await self._pilot.click(_box(view).table, offset=(1, position + 1))
        await self._pilot.pause()

    def expanded_arrows(self, view: View) -> list[Optional[bool]]:
        table = _box(view).table
        lines = [table.render_line(y).text for y in range(1, table.virtual_size.height)]
        return [{"\u25be": True, "\u25b8": False}.get(line.strip()[0]) for line in lines]

    def is_detail_shown(self, view: View, detail: View) -> bool:
        widget = _any_widget(detail)
        return _box(view) in widget.ancestors and all(
            node.display for node in widget.ancestors_with_self
        )

    async def copy_rows(self, view: View) -> str:
        assert self._pilot is not None
        await self._focus(_box(view).table)
        await self._press("ctrl+c")
        return self._pilot.app.clipboard

    async def type_cell(self, view: View, position: int, column: int, text: str) -> None:
        assert self._pilot is not None
        widget = _widget(view)
        assert isinstance(widget, ComposeFilterTable)
        # the row's cursor shown, by a click on its first cell, which edits nothing
        await self.click_cell(view, position, 0)
        await self._press("f2")  # the row's editor, a box per typed cell
        editor = self._pilot.app.screen
        assert isinstance(editor, ComposeRowEditor)
        await self._focus(editor.inputs[column])
        keys = [{" ": "space"}.get(key, key) for key in text]
        await self._press("ctrl+shift+a", *keys, "enter")


def _box(view: View) -> Union[ComposeFilterTable, ComposeDataFilterTable]:
    box = _widget(view)
    assert isinstance(box, (ComposeFilterTable, ComposeDataFilterTable))
    return box


def _bar(view: View) -> ComposeFilterBar:
    bar = _box(view).bar
    assert bar.display
    return bar


def _chips(bar: ComposeFilterBar) -> list[ComposeFilterChip]:
    """Get the chips that show: one removed no longer does, but it can take time to go."""
    return [chip for chip in bar.chips.query(ComposeFilterChip) if chip.display]


def _chip(bar: ComposeFilterBar, text: str) -> ComposeFilterChip:
    (chip,) = [chip for chip in _chips(bar) if _chip_text(chip) == text]
    return chip


def _chip_text(chip: ComposeFilterChip) -> str:
    return str(chip.open_button.label).removesuffix(f" {EDIT}")


def _first_column(table: DataTable[Any]) -> int:
    """Get the place of the view's first column: 1 after the check marks of the rows selected."""
    columns = list(table.columns.values())
    return 1 if len(columns) > 0 and str(columns[0].label) == "" else 0


def _cells(box: Union[ComposeFilterTable, ComposeDataFilterTable], column: int) -> list[Any]:
    assert isinstance(box, ComposeFilterTable)
    place = _first_column(box.table) + column
    return [box.table.get_row_at(row)[place] for row in range(box.table.row_count)]


def _labels(view: View) -> list[str]:
    """Read the headers of `view`'s table, with their box and the mark of the order."""
    box = _box(view)
    if isinstance(box, ComposeFilterTable):
        columns = list(box.table.columns.values())[_first_column(box.table) :]
        return [str(column.label) for column in columns]
    places, line = _large_columns(view), box.table.render_line(0).text
    return [line[start:end].strip() for start, end in zip(places, places[1:])]


def _large_columns(view: View) -> list[int]:
    """Get where each column of a large table starts on its lines, then where the last one ends."""
    line = _box(view).table.render_line(0).text
    return [*(line.index(header) for header in cast("SourceTableView", view).headers), len(line)]


def _column_x(view: View, column: int) -> int:
    """Get where the text of a column starts on the lines of `view`'s table."""
    return _box(view).table.render_line(0).text.index(_labels(view)[column])
