"""A large table's widget: a `QTableView` that asks its view for the rows it draws."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional, Protocol, Union

from qtpy.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    QSize,
    Qt,
    Signal,
)
from qtpy.QtGui import QAction, QColor, QKeySequence, QPalette
from qtpy.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QHeaderView,
    QSizePolicy,
    QTableView,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from typing_extensions import override

from composeui.core.colorscale import text_color
from composeui.qtcore.widgets.qcapped import capped_hint
from composeui.qtcore.widgets.qfiltertable import QTableFilterBar
from composeui.qtcore.widgets.qplaintext import plain_label
from composeui.qtcore.widgets.qrowhover import QRowHover

if TYPE_CHECKING:
    from qtpy.QtGui import QKeyEvent, QMouseEvent, QPaintEvent

_Index = Union[QModelIndex, QPersistentModelIndex]


class SourceTableLike(Protocol):
    """What the model reads from a `SourceTableView`."""

    @property
    def headers(self) -> list[str]: ...
    @property
    def row_count(self) -> int: ...
    def rows(self, start: int, stop: int) -> list[tuple[Any, list[str]]]: ...
    def cell_colors(self, row_id: Any) -> list[str | None]: ...
    def _is_selected_at(self, position: int) -> bool: ...


class QSourceTableModel(QAbstractTableModel):
    """The rows of a large table, read from its view as Qt draws them, never all at once.

    Qt asks for the cells it draws, and the view reads them from its source a window at
    a time. `reset` shows a new order of the rows; `repaint` the same rows, formatted or
    selected again; `relabel` new headers over the same rows. The rows' headers are their
    positions, from 1. A selected row has the palette's highlight colors; else a cell of a
    colored column has its color, its text black or white on it.

    Qt asks for each cell's text and colors apart: the model keeps the row it read last.
    So the view formats each row drawn once, not once a cell and a role.
    """

    def __init__(self, table: SourceTableLike, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._table = table
        #: the row read last: its position, its id, its cells and their colors
        self._row: Optional[tuple[int, Any, list[str], list[str | None]]] = None
        #: changes with the rows' order: a row a gesture pressed may be elsewhere since
        self.version = 0

    def reset(self) -> None:
        self.beginResetModel()
        self._row = None
        self.version += 1
        self.endResetModel()

    def repaint(self) -> None:
        self._row = None
        if self.rowCount() > 0 and self.columnCount() > 0:
            last = self.index(self.rowCount() - 1, self.columnCount() - 1)
            self.dataChanged.emit(self.index(0, 0), last)

    def relabel(self) -> None:
        """Show new headers over the same columns, and the same rows read again."""
        if self.columnCount() > 0:
            self.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, self.columnCount() - 1)
        self.repaint()

    @override
    def rowCount(self, parent: _Index = QModelIndex()) -> int:  # noqa: B008 (Qt's default parent)
        return 0 if parent.isValid() else self._table.row_count

    @override
    def columnCount(self, parent: _Index = QModelIndex()) -> int:  # noqa: B008 (Qt's default parent)
        return 0 if parent.isValid() else len(self._table.headers)

    @override
    def data(self, index: _Index, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        looks: dict[int, QPalette.ColorRole] = {
            Qt.ItemDataRole.BackgroundRole: QPalette.ColorRole.Highlight,
            Qt.ItemDataRole.ForegroundRole: QPalette.ColorRole.HighlightedText,
        }
        if not index.isValid() or (role != Qt.ItemDataRole.DisplayRole and role not in looks):
            return None
        if self._row is None or self._row[0] != index.row():
            rows = self._table.rows(index.row(), index.row() + 1)
            if len(rows) == 0:  # rows not shown any longer, the model not reset yet
                # a paint between the source's change and the model's reset: no test
                # reaches that moment
                return None  # pragma: no cover
            row_id, cells = rows[0]
            self._row = (index.row(), row_id, cells, self._table.cell_colors(row_id))
        position, _row_id, cells, colors = self._row
        column = index.column()
        if role in looks:
            if self._table._is_selected_at(position):  # noqa: SLF001 (its renderer's widget)
                return QApplication.palette().brush(looks[role])
            background = colors[column] if column < len(colors) else None
            if background is None:
                return None
            is_text = role == Qt.ItemDataRole.ForegroundRole
            return QColor(text_color(background) if is_text else background)
        return cells[column] if column < len(cells) else None

    @override
    def headerData(
        self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole
    ) -> Any:
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            headers = self._table.headers
            return headers[section] if section < len(headers) else None
        return f"{section + 1:,}"


class QSourceTableView(QTableView):
    """A large table: as tall as its place, its rows scrolled, each row of the same height.

    The rows all have the height of a line of text, so the scroll bar's place gives the
    rows shown with no row measured. The columns share the width. `header_clicked` emits
    the column whose header the user clicked; the header shows the order
    `set_sort_indicator` gives, the table never sorting its rows itself.

    The table selects no row itself: `row_clicked` emits the position the user clicked,
    or the current one on Space, and whether Shift extends the selection to it.
    `row_activated` emits it on a double click, Enter or Return; with
    `set_activates_on_click`, on a click without Ctrl or Shift instead of a double click,
    after `row_clicked`, the row under the pointer tinted (see `QRowHover`). `copy_requested` emits
    on the platform's Copy shortcut (Ctrl+C), `export_requested` on `export_action`, in
    the table's context menu.
    """

    header_clicked = Signal(int)
    row_clicked = Signal(int, bool)
    row_activated = Signal(int)
    #: the user's gesture opened its row, which a new order moved: the selection says where
    selected_activated = Signal()
    copy_requested = Signal()
    export_requested = Signal()

    def __init__(self, table: SourceTableLike) -> None:
        super().__init__()
        self._sort: Optional[tuple[int, bool]] = None
        self.data_model = QSourceTableModel(table, self)
        self.setModel(self.data_model)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        rows = self.verticalHeader()
        rows.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        rows.setDefaultSectionSize(self.fontMetrics().height() + 10)
        rows.setDefaultAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        columns = self.horizontalHeader()
        columns.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        columns.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.setShowGrid(False)
        self.setAlternatingRowColors(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        columns.setSectionsClickable(True)
        columns.sectionClicked.connect(self._header_clicked)
        self._activates_on_click = False
        self._hover = QRowHover(self)
        #: the order's version at the press: a new order since makes Qt drop a double click
        self._press_version = 0
        self.clicked.connect(self._row_clicked)
        self.doubleClicked.connect(self._row_double_clicked)
        self.export_action = QAction(self)
        self.export_action.triggered.connect(self.export_requested.emit)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.ActionsContextMenu)
        self.addAction(self.export_action)

    @override
    def keyPressEvent(self, event: QKeyEvent) -> None:
        current = self.currentIndex()
        if event.matches(QKeySequence.StandardKey.Copy):
            self.copy_requested.emit()
        elif current.isValid() and event.key() == Qt.Key.Key_Space:
            is_extended = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            self.row_clicked.emit(current.row(), is_extended)
        elif current.isValid() and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.row_activated.emit(current.row())
        else:
            super().keyPressEvent(event)

    def reset_rows(self) -> None:
        """Show the rows read again, the current one at the same position, or the last one.

        Qt's reset of the model forgets the current row, which the keyboard moves.
        """
        current = self.currentIndex()
        self.data_model.reset()
        row = min(current.row(), self.data_model.rowCount() - 1)
        column = min(current.column(), self.data_model.columnCount() - 1)
        if row < 0 or column < 0:
            return
        # else the rows would scroll to it, away from where the user scrolled them
        scrolls = self.hasAutoScroll()
        self.setAutoScroll(False)
        self.setCurrentIndex(self.data_model.index(row, column))
        self.setAutoScroll(scrolls)

    def set_activates_on_click(self, *, activates: bool) -> None:
        self._activates_on_click = activates
        self._hover.set_active(is_active=activates)

    @override
    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        self._hover.paint()

    def _row_clicked(self, index: QModelIndex) -> None:
        modifiers = QApplication.keyboardModifiers()
        version = self.data_model.version
        self.row_clicked.emit(index.row(), bool(modifiers & Qt.KeyboardModifier.ShiftModifier))
        held = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
        if self._activates_on_click and not modifiers & held:
            if self.data_model.version == version:
                self.row_activated.emit(index.row())
            else:  # the selection gave the rows a new order
                self.selected_activated.emit()

    def _row_double_clicked(self, index: QModelIndex) -> None:
        if not self._activates_on_click:  # else its first click has
            self.row_activated.emit(index.row())

    @override
    def mousePressEvent(self, event: QMouseEvent) -> None:
        self._press_version = self.data_model.version
        super().mousePressEvent(event)

    @override
    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if self.data_model.version != self._press_version:
            # a new order since its first click: Qt's press would select the row now under
            # the pointer. The first click opened the row with the option, else this does
            if not self._activates_on_click:
                self.selected_activated.emit()
            return
        super().mouseDoubleClickEvent(event)

    def set_sort_indicator(self, sort: Optional[tuple[int, bool]]) -> None:
        """Show the order: by a column, descending or not; None for the source's own."""
        self._sort = sort
        header = self.horizontalHeader()
        header.setSortIndicatorShown(sort is not None)
        if sort is not None:
            column, is_descending = sort
            order = Qt.SortOrder.DescendingOrder if is_descending else Qt.SortOrder.AscendingOrder
            header.setSortIndicator(column, order)

    def _header_clicked(self, column: int) -> None:
        # the header flips its indicator on a click: the order is the view's to say
        self.set_sort_indicator(self._sort)
        self.header_clicked.emit(column)


class QDataFilterTable(QWidget):
    """A large table under its filter bar, which shows only while a column filters.

    `export` shows the table's `export_action` above the rows, at their right, as the
    web's link: the context menu alone hides it. When the search or the filters hide
    every row, `empty` says so under the headers.
    """

    def __init__(self, table: SourceTableLike) -> None:
        super().__init__()
        self.bar = QTableFilterBar()
        self.table = QSourceTableView(table)
        self.export = QToolButton()
        self.export.setDefaultAction(self.table.export_action)
        self.export.setAutoRaise(True)
        self.empty = plain_label()
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setVisible(False)
        # its own line, also under a cap: shown, it doesn't lift the box's most height
        self.empty.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.bar)
        layout.addWidget(self.export, 0, Qt.AlignmentFlag.AlignRight)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.empty)
        self.bar.setVisible(False)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    @override
    def sizeHint(self) -> QSize:
        return capped_hint(self, super().sizeHint())
