"""The tables, on Textual."""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional, cast

from rich.style import Style
from rich.text import Text
from textual.geometry import Region
from textual.widgets import (
    Button,
    OptionList,
)
from textual.widgets._select import SelectOverlay

from composeui.textualcore.widgets.composefiltertable import ComposeFilterChip, ComposeFilterTable
from composeui.textualcore.widgets.composemenubutton import ComposeMenuPopup
from composeui.textualcore.widgets.composesourcetable import ComposeDataFilterTable
from composeui.textualcore.widgets.composetable import ComposeRowEditor
from tests.contracts.textualdriver.base import TextualBase, _widget

if TYPE_CHECKING:
    from composeui.core.view import TableMixin, View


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
        return lines[position + 1].text.split()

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
        widget = _widget(view)
        assert isinstance(widget, ComposeFilterTable)
        table = widget.table
        x = sum(each.get_render_width(table) for each in list(table.columns.values())[:column])
        # the header's line, then a line per row
        await self._pilot.click(table, offset=(x + 1, position + 1))
        await self._pilot.pause()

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
