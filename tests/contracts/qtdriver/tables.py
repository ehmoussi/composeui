"""The tables, on Qt."""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from qtpy.QtCore import QPoint, Qt
from qtpy.QtGui import QBrush, QContextMenuEvent
from qtpy.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QLineEdit,
    QMenu,
    QTableView,
)

from composeui.qtcore.widgets.qfiltertable import QFilterTable
from composeui.qtcore.widgets.qsourcetable import QDataFilterTable
from tests.contracts.qtdriver.base import QtBase, _widget

if TYPE_CHECKING:
    from composeui.core.view import View


class QtTables(QtBase):
    def cell_look(
        self, view: View, position: int, column: int
    ) -> tuple[Optional[str], Optional[str]]:
        table = _widget(view).findChild(QTableView)
        assert isinstance(table, QTableView)
        model = table.model()
        index = model.index(position, column)
        looks = (Qt.ItemDataRole.BackgroundRole, Qt.ItemDataRole.ForegroundRole)
        colors = [model.data(index, role) for role in looks]
        background, text = (
            None if color is None else QBrush(color).color().name() for color in colors
        )
        return background, text

    def row_texts(self, view: View, position: int) -> list[str]:
        widget = _widget(view)
        assert isinstance(widget, QDataFilterTable)
        model, header = widget.table.model(), widget.table.verticalHeader()
        number = [model.headerData(position, Qt.Orientation.Vertical)] if header.isVisible() else []
        columns = range(model.columnCount())
        return number + [model.index(position, column).data() for column in columns]

    def table_texts(self, view: View) -> list[str]:
        widget = _widget(view)
        assert isinstance(widget, (QDataFilterTable, QFilterTable))
        model, bar = widget.table.model(), widget.bar
        columns = range(model.columnCount())
        headers = [model.headerData(column, Qt.Orientation.Horizontal) for column in columns]
        rows = [
            " ".join(model.index(row, column).data() for column in columns)
            for row in range(model.rowCount())
        ]
        return [
            " ".join(headers),
            *rows,
            *(bar.column.itemText(index) for index in range(bar.column.count())),
            *(chip.open_button.text() for chip in bar.chips),
            bar.count.text(),
        ]

    async def open_row_menu(self, view: View, position: int) -> None:
        table = _widget(view).findChild(QTableView)
        assert isinstance(table, QTableView)
        table.selectRow(position)
        self._focus(table)
        # the menu key's event, which the system's plugin (xcb, Windows) makes, not offscreen's
        QApplication.sendEvent(
            table, QContextMenuEvent(QContextMenuEvent.Reason.Keyboard, QPoint(), QPoint())
        )  # the menu pops up at once, if it does

    def menu_entries(self, view: View) -> list[tuple[str, bool]]:
        menu = _shown_menu(view)
        if menu is None:
            return []
        return [
            (action.text(), action.isEnabled())
            for action in menu.actions()
            if action.isVisible() and not action.isSeparator()
        ]

    async def pick_menu_entry(self, view: View, text: str) -> None:
        menu = _shown_menu(view)
        assert menu is not None
        (action,) = [action for action in menu.actions() if action.text() == text]
        place = menu.actionGeometry(action).center()
        self._qtbot.mouseClick(menu, Qt.MouseButton.LeftButton, pos=place)
        self._qtbot.waitUntil(lambda: not menu.isVisible())

    async def click_row(self, view: View, position: int, *, extends: bool = False) -> None:
        table = _widget(view).findChild(QTableView)
        assert isinstance(table, QTableView)
        held = Qt.KeyboardModifier.ShiftModifier if extends else Qt.KeyboardModifier.NoModifier
        place = table.visualRect(table.model().index(position, 0)).center()
        self._qtbot.mouseClick(table.viewport(), Qt.MouseButton.LeftButton, held, place)

    async def click_cell(self, view: View, position: int, column: int) -> None:
        table = _widget(view).findChild(QTableView)
        assert isinstance(table, QTableView)
        place = table.visualRect(table.model().index(position, column)).center()
        self._qtbot.mouseClick(table.viewport(), Qt.MouseButton.LeftButton, pos=place)

    async def type_cell(self, view: View, position: int, column: int, text: str) -> None:
        table = _widget(view).findChild(QTableView)
        assert isinstance(table, QTableView)
        cell = table.visualRect(table.model().index(position, column))
        # on its text: a path cell's button is at its end
        place = QPoint(cell.left() + 4, cell.center().y())
        self._qtbot.mouseClick(table.viewport(), Qt.MouseButton.LeftButton, pos=place)
        self._qtbot.mouseDClick(table.viewport(), Qt.MouseButton.LeftButton, pos=place)
        editor = table.focusWidget()
        assert isinstance(editor, QLineEdit)
        editor.selectAll()
        self._qtbot.keyClicks(editor, text)
        self._qtbot.keyClick(editor, Qt.Key.Key_Return)
        # Qt commits the text and closes the editor in a queued call
        self._qtbot.waitUntil(lambda: table.state() is not QAbstractItemView.State.EditingState)


def _shown_menu(view: View) -> Optional[QMenu]:
    """Find the row menu that `view`'s table shows, None while none shows."""
    shown = [menu for menu in _widget(view).findChildren(QMenu) if menu.isVisible()]
    return shown[0] if shown else None
