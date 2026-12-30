"""The tables, on Qt."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

from qtpy.QtCore import QPoint, QRect, Qt
from qtpy.QtGui import QBrush, QContextMenuEvent, QIcon, QPainter, QPixmap
from qtpy.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QLineEdit,
    QMenu,
    QStyle,
    QStyleOptionButton,
    QStyleOptionViewItem,
    QTableView,
)

from composeui.qtcore.widgets.qfiltertable import EDIT, QFilterTable
from composeui.qtcore.widgets.qsourcetable import QDataFilterTable
from composeui.qtcore.widgets.qtexttable import QCheckHeader, QDetailHeader
from tests.contracts.qtdriver.base import QtBase, _drawn, _widget
from tests.qtcore.support import _widget as _any_widget

if TYPE_CHECKING:
    from qtpy.QtCore import QModelIndex
    from qtpy.QtGui import QImage

    from composeui.core.view import View
    from composeui.qtcore.widgets.qfiltertable import QFilterChip, QTableFilterBar

#: whether the box drawn in each state is checked, None for partly
_STATES = {
    QStyle.StateFlag.State_On: True,
    QStyle.StateFlag.State_Off: False,
    QStyle.StateFlag.State_NoChange: None,
}


class QtTables(QtBase):
    def cell_look(
        self, view: View, position: int, column: int
    ) -> tuple[Optional[str], Optional[str]]:
        table = _table(view)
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
        place = widget.table.visualRect(model.index(position, 0))
        assert widget.table.viewport().rect().intersects(place), "a row out of the view"
        number = [model.headerData(position, Qt.Orientation.Vertical)] if header.isVisible() else []
        columns = range(model.columnCount())
        return number + [model.index(position, column).data() for column in columns]

    async def scroll_to(self, view: View, position: int) -> None:
        # the scroll bar's steps are rows
        _table(view).verticalScrollBar().setValue(position)
        QApplication.processEvents()

    def column_texts(self, view: View, column: int) -> list[str]:
        model = _table(view).model()
        return [model.index(row, column).data() or "" for row in range(model.rowCount())]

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
            *(_drawn(chip.open_button.text()) for chip in bar.chips),
            bar.count.text(),
        ]

    async def open_row_menu(self, view: View, position: int) -> None:
        table = _table(view)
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
            (_drawn(action.text()), menu.isEnabled() and action.isEnabled())
            for action in menu.actions()
            if action.isVisible() and not action.isSeparator()
        ]

    async def pick_menu_entry(self, view: View, text: str) -> None:
        menu = _shown_menu(view)
        assert menu is not None
        (action,) = [action for action in menu.actions() if _drawn(action.text()) == text]
        place = menu.actionGeometry(action).center()
        self._qtbot.mouseClick(menu, Qt.MouseButton.LeftButton, pos=place)
        self._qtbot.waitUntil(lambda: not menu.isVisible())

    async def click_row(self, view: View, position: int, *, extends: bool = False) -> None:
        table = _table(view)
        held = Qt.KeyboardModifier.ShiftModifier if extends else Qt.KeyboardModifier.NoModifier
        place = table.visualRect(table.model().index(position, 0)).center()
        self._qtbot.mouseClick(table.viewport(), Qt.MouseButton.LeftButton, held, place)

    async def click_cell(self, view: View, position: int, column: int) -> None:
        table = _table(view)
        cell = table.visualRect(table.model().index(position, column))
        # a button is at its cell's end, and a link takes a click anywhere on its cell
        place = QPoint(cell.right() - 4, cell.center().y())
        self._qtbot.mouseClick(table.viewport(), Qt.MouseButton.LeftButton, pos=place)

    async def open_row(self, view: View, position: int) -> None:
        table = _table(view)
        self._double_click(table, table.model().index(position, 0))

    async def selected_positions(self, view: View) -> list[int]:
        table = _table(view)
        if isinstance(_widget(view), QFilterTable):
            return sorted(index.row() for index in table.selectionModel().selectedRows())
        # a large table draws its selection itself, in the palette's color
        model, highlight = table.model(), QApplication.palette().highlight().color()
        colors = [
            model.index(row, 0).data(Qt.ItemDataRole.BackgroundRole)
            for row in range(model.rowCount())
        ]
        return [
            row
            for row, color in enumerate(colors)
            if color is not None and QBrush(color).color() == highlight
        ]

    async def click_header(self, view: View, column: int) -> None:
        header = _table(view).horizontalHeader()
        # past the check box that starts some
        left = header.box_width() if isinstance(header, QCheckHeader) else 0
        place = QPoint(header.sectionViewportPosition(column) + left + 5, header.height() // 2)
        self._qtbot.mouseClick(header.viewport(), Qt.MouseButton.LeftButton, pos=place)

    def shown_order(self, view: View) -> Optional[tuple[int, bool]]:
        header = _table(view).horizontalHeader()
        if not header.isSortIndicatorShown():
            return None
        is_descending = header.sortIndicatorOrder() == Qt.SortOrder.DescendingOrder
        return header.sortIndicatorSection(), is_descending

    async def search_rows(self, view: View, text: str) -> None:
        search = self._focus(_bar(view).search)
        search.selectAll()
        self._qtbot.keyClick(search, Qt.Key.Key_Backspace)
        self._qtbot.keyClicks(search, text)
        self._qtbot.keyClick(search, Qt.Key.Key_Return)

    def row_search(self, view: View) -> str:
        return str(_bar(view).search.text())

    def shown_count(self, view: View) -> str:
        count = _bar(view).count
        return str(count.text()) if count.isVisible() else ""

    def no_row_text(self, view: View) -> str:
        box = _widget(view)
        assert isinstance(box, (QFilterTable, QDataFilterTable))
        return str(box.empty.text()) if box.empty.isVisible() else ""

    async def add_filter(
        self, view: View, header: str, text: str, *, is_pattern: bool = False
    ) -> str:
        bar = _bar(view)
        if not bar.is_editing():
            self._qtbot.mouseClick(bar.add_filter, Qt.MouseButton.LeftButton)
        place = bar.column.findText(header)
        assert place >= 0
        self._focus(bar.column)
        while bar.column.currentIndex() != place:
            is_after = bar.column.currentIndex() < place
            self._qtbot.keyClick(bar.column, Qt.Key.Key_Down if is_after else Qt.Key.Key_Up)
        if bar.pattern.isVisible() and bar.pattern.isChecked() != is_pattern:
            self._qtbot.mouseClick(bar.pattern, Qt.MouseButton.LeftButton)
        assert (bar.pattern.isVisible() and bar.pattern.isChecked()) == is_pattern
        self._focus(bar.value).selectAll()
        self._qtbot.keyClicks(bar.value, text)
        self._qtbot.keyClick(bar.value, Qt.Key.Key_Return)
        return str(bar.value.toolTip()) if bar.is_editing() else ""

    def filter_chips(self, view: View) -> list[str]:
        return [_chip_text(chip) for chip in _bar(view).chips]

    async def open_filter(self, view: View, chip: str) -> tuple[str, bool]:
        bar = _bar(view)
        self._qtbot.mouseClick(self._chip(bar, chip).open_button, Qt.MouseButton.LeftButton)
        assert bar.is_editing()
        return str(bar.value.text()), bar.pattern.isVisible() and bar.pattern.isChecked()

    async def remove_filter(self, view: View, chip: str) -> None:
        button = self._chip(_bar(view), chip).remove_button
        self._qtbot.mouseClick(button, Qt.MouseButton.LeftButton)

    async def clear_filters(self, view: View) -> None:
        clear = _bar(view).clear
        assert clear.isVisible()
        self._qtbot.mouseClick(clear, Qt.MouseButton.LeftButton)

    def _chip(self, bar: QTableFilterBar, text: str) -> QFilterChip:
        (chip,) = [chip for chip in bar.chips if _chip_text(chip) == text]
        self._qtbot.waitUntil(chip.isVisible)  # the layout shows it on its next pass
        return chip

    async def edit_opens(self, view: View, position: int, column: int) -> bool:
        table = _table(view)
        self._double_click(table, table.model().index(position, column))
        if table.state() is not QAbstractItemView.State.EditingState:
            return False
        editor = table.focusWidget()
        assert isinstance(editor, QLineEdit)
        self._qtbot.keyClick(editor, Qt.Key.Key_Escape)
        self._qtbot.waitUntil(lambda: table.state() is not QAbstractItemView.State.EditingState)
        return True

    def _double_click(self, table: QTableView, index: QModelIndex) -> None:
        place = table.visualRect(index).center()
        self._qtbot.mouseClick(table.viewport(), Qt.MouseButton.LeftButton, pos=place)
        self._qtbot.mouseDClick(table.viewport(), Qt.MouseButton.LeftButton, pos=place)

    async def check_cell(self, view: View, position: int, column: int) -> None:
        table = _table(view)
        option: Any = QStyleOptionViewItem()  # PySide types its fields as `...`
        option.rect = table.visualRect(table.model().index(position, column))
        option.features = QStyleOptionViewItem.ViewItemFeature.HasCheckIndicator
        part = QStyle.SubElement.SE_ItemViewItemCheckIndicator
        place = table.style().subElementRect(part, option, table).center()
        self._qtbot.mouseClick(table.viewport(), Qt.MouseButton.LeftButton, pos=place)

    def checked_cells(self, view: View, column: int) -> list[bool]:
        model = _table(view).model()
        return [
            model.index(row, column).data(Qt.ItemDataRole.CheckStateRole) == Qt.CheckState.Checked
            for row in range(model.rowCount())
        ]

    async def check_column(self, view: View, column: int) -> None:
        header = _table(view).horizontalHeader()
        assert isinstance(header, QCheckHeader)
        left = header.sectionViewportPosition(column) + header.box_width() // 2
        place = QPoint(left, header.height() // 2)
        self._qtbot.mouseClick(header.viewport(), Qt.MouseButton.LeftButton, pos=place)

    def checked_column(self, view: View, column: int) -> Optional[bool]:
        table = _table(view)
        icon = table.model().headerData(
            column, Qt.Orientation.Horizontal, Qt.ItemDataRole.DecorationRole
        )
        assert isinstance(icon, QIcon)
        (size,) = icon.availableSizes()
        image = icon.pixmap(size).toImage()
        # the header only holds a picture: the state is the one whose box the style draws so
        (state,) = [state for state in _STATES if _box_image(table, image, state) == image]
        return _STATES[state]

    async def pick_cell(self, view: View, position: int, column: int, text: str) -> None:
        table = _table(view)
        place = table.visualRect(table.model().index(position, column)).center()
        self._qtbot.mouseClick(table.viewport(), Qt.MouseButton.LeftButton, pos=place)
        # the list opens in a queued call
        self._qtbot.waitUntil(lambda: table.viewport().findChild(QComboBox) is not None)
        editor = table.viewport().findChild(QComboBox)
        assert isinstance(editor, QComboBox)
        popup = editor.view()
        self._qtbot.waitUntil(popup.isVisible)
        option = popup.visualRect(popup.model().index(editor.findText(text), 0)).center()
        self._qtbot.mouseClick(popup.viewport(), Qt.MouseButton.LeftButton, pos=option)
        # Qt deletes the list later: the next pick would find it
        self._qtbot.waitUntil(lambda: table.viewport().findChild(QComboBox) is None)

    async def expand_row(self, view: View, position: int) -> None:
        header = _table(view).verticalHeader()
        place = QPoint(4, header.sectionViewportPosition(position) + 4)
        self._qtbot.mouseClick(header.viewport(), Qt.MouseButton.LeftButton, pos=place)

    def expanded_arrows(self, view: View) -> list[Optional[bool]]:
        table = _table(view)
        header = table.verticalHeader()
        assert isinstance(header, QDetailHeader)
        # what the header paints: Qt gives no text of an arrow to read
        return [
            row in header.expanded if row in header.detail_rows else None
            for row in range(table.model().rowCount())
        ]

    def is_detail_shown(self, view: View, detail: View) -> bool:
        table = _table(view)
        widget = _any_widget(detail)
        return table.isAncestorOf(widget) and widget.isVisible()

    async def copy_rows(self, view: View) -> str:
        QApplication.clipboard().clear()
        table = self._focus(_table(view))
        self._qtbot.keyClick(table, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
        return str(QApplication.clipboard().text())

    async def type_cell(self, view: View, position: int, column: int, text: str) -> None:
        table = _table(view)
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


def _table(view: View) -> QTableView:
    table = _widget(view).findChild(QTableView)
    assert isinstance(table, QTableView)
    return table


def _box_image(table: QTableView, image: QImage, state: QStyle.StateFlag) -> QImage:
    """Draw the box of a check box in `state`, enabled, as large as `image`."""
    drawn = QPixmap(image.size())
    drawn.setDevicePixelRatio(image.devicePixelRatio())
    drawn.fill(Qt.GlobalColor.transparent)
    option: Any = QStyleOptionButton()  # PySide types its fields as `...`
    option.rect = QRect(QPoint(), image.deviceIndependentSize().toSize())
    option.palette = table.palette()
    option.state = state | QStyle.StateFlag.State_Enabled
    painter = QPainter(drawn)
    table.style().drawPrimitive(
        QStyle.PrimitiveElement.PE_IndicatorCheckBox, option, painter, table
    )
    painter.end()
    return drawn.toImage()


def _bar(view: View) -> QTableFilterBar:
    box = _widget(view)
    assert isinstance(box, (QFilterTable, QDataFilterTable))
    assert box.bar.isVisible()
    return box.bar


def _chip_text(chip: QFilterChip) -> str:
    return _drawn(chip.open_button.text()).removesuffix(f" {EDIT}")


def _shown_menu(view: View) -> Optional[QMenu]:
    """Find the row menu that `view`'s table shows, None while none shows."""
    shown = [menu for menu in _widget(view).findChildren(QMenu) if menu.isVisible()]
    return shown[0] if shown else None
