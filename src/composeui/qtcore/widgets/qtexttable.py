from __future__ import annotations

from contextlib import contextmanager
from typing import TYPE_CHECKING, Any, Callable, Final, Optional, Union

from qtpy.QtCore import (
    QAbstractTableModel,
    QEvent,
    QItemSelection,
    QItemSelectionModel,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    QPoint,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from qtpy.QtGui import (
    QColor,
    QContextMenuEvent,
    QHelpEvent,
    QIcon,
    QMouseEvent,
    QPainter,
    QPalette,
    QPixmap,
)
from qtpy.QtWidgets import (
    QAbstractItemDelegate,
    QAbstractItemView,
    QAbstractScrollArea,
    QApplication,
    QComboBox,
    QHeaderView,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionButton,
    QStyleOptionComboBox,
    QStyleOptionHeader,
    QStyleOptionViewItem,
    QTableView,
    QToolTip,
    QWidget,
)
from typing_extensions import assert_never, override

from composeui.core._views.tables import reports_click
from composeui.core.backend import PLAIN_CELL, ClickAction
from composeui.core.view import (
    CHECKED_TEXTS,
    CellKind,
    CellStyle,
    CellWidget,
    HeaderGroup,
    NodeMark,
    Tone,
    replace_cell,
)
from composeui.qtcore.theme import theme_color
from composeui.qtcore.widgets.qmarkicon import QMarkAnimation, mark_icon, running_frame
from composeui.qtcore.widgets.qplaintext import plain_title, plain_tool_tip
from composeui.qtcore.widgets.qrowhover import QRowHover

if TYPE_CHECKING:
    from collections.abc import Iterator

    from qtpy.QtCore import QAbstractItemModel
    from qtpy.QtGui import QKeyEvent, QPaintEvent

_Index = Union[QModelIndex, QPersistentModelIndex]
#: the roles a cell's `CellStyle` answers
_STYLE_ROLES = (
    Qt.ItemDataRole.BackgroundRole,
    Qt.ItemDataRole.ForegroundRole,
    Qt.ItemDataRole.DecorationRole,
    Qt.ItemDataRole.ToolTipRole,
    Qt.ItemDataRole.AccessibleTextRole,
)
#: a badge's color by its role, in the theme and without one: None for the palette's neutral one
#: the space around a row's detail, in its band, and its indent on the left
DETAIL_MARGIN: Final = 8
DETAIL_INDENT: Final = 24

_BADGE_COLORS: Final = {
    Tone.NEUTRAL: None,
    Tone.INFO: ("info", "#2563eb"),
    Tone.SUCCESS: ("success", "#16a34a"),
    Tone.WARNING: ("warning", "#d97706"),
    Tone.ERROR: ("error", "#dc2626"),
}
#: the cells `QCellDelegate` draws a widget in, rather than Qt
_DRAWN_KINDS = (
    CellKind.BUTTON,
    CellKind.COMBOBOX,
    CellKind.FILE_PATH,
    CellKind.FOLDER_PATH,
    CellKind.SAVE_PATH,
)


class QTextTableModel(QAbstractTableModel):
    """A table of text over the view's own lists, without a copy per cell.

    Qt asks only for the cells it draws, so a long table costs no more than a short one.
    The cells of `editable_columns` are editable: an edit changing a cell replaces its
    row (the view's lists aren't changed in place), then `cell_edited` emits it.

    A check box column of `cell_widgets` holds checkable cells without text, toggled when
    editable; a link column's text looks like a link. Neither is typed in, nor is a
    button column; a combobox column is, through `QCellDelegate`'s editor, and a path
    column is, as a plain one. A `CellWidget.path_by` column's widget is that of each
    row's kind: an edit changing the kind redraws the whole row. With `widget_of`, each
    cell's widget is the one it gives instead, by row and column.

    A cell of `styles` has its background, its text black or white on it, and its mark
    before its text, named by its tooltip; a disabled one is never edited. The rows have
    `row_headers`, if any.
    """

    cell_edited = Signal(int, int, str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._headers: list[str] = []
        self._rows: list[list[str]] = []
        #: changes with the rows' cells: a row a gesture pressed may be elsewhere since
        self.version = 0
        self.editable_columns: list[int] = []
        self.cell_widgets: dict[int, CellWidget] = {}
        #: the widget of each cell, by its row and column, instead of `cell_widgets`'
        self.widget_of: Callable[[int, int], CellWidget | None] | None = None
        #: a check box drawn before a header, by column
        self.header_icons: dict[int, QIcon] = {}
        #: how the cells look, by row and column
        self.styles: dict[tuple[int, int], CellStyle] = {}
        self._row_headers: list[str] = []
        #: each mark's name, its tooltip
        self.mark_texts: dict[NodeMark, str] = {}
        #: the height of each expanded row's detail, under its cells, by row
        self.detail_heights: dict[int, int] = {}

    def widget(self, row: int, column: int) -> CellWidget | None:
        """Get a cell's widget: for `CellWidget.path_by`, that of its row's kind."""
        if self.widget_of is not None:
            return self.widget_of(row, column)
        widget = self.cell_widgets.get(column)
        return None if widget is None else widget.for_row(self._rows[row])

    def kind(self, row: int, column: int) -> CellKind | None:
        widget = self.widget(row, column)
        return None if widget is None else widget.kind

    def set_header_icons(self, icons: dict[int, QIcon]) -> None:
        self.header_icons = icons
        if len(self._headers) > 0:
            self.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, len(self._headers) - 1)

    def set_table(
        self,
        headers: list[str],
        rows: list[list[str]],
        styles: dict[tuple[int, int], CellStyle],
        row_headers: list[str],
    ) -> None:
        self.beginResetModel()
        self._headers = headers
        if rows != self._rows:
            self.version += 1
        self._rows = rows
        self.styles = styles
        self._row_headers = row_headers
        self.endResetModel()

    def style(self, row: int, column: int) -> CellStyle:
        return self.styles.get((row, column), PLAIN_CELL)

    @override
    def rowCount(self, parent: _Index = QModelIndex()) -> int:  # noqa: B008 (Qt's default parent)
        return 0 if parent.isValid() else len(self._rows)

    @override
    def columnCount(self, parent: _Index = QModelIndex()) -> int:  # noqa: B008 (Qt's default parent)
        return 0 if parent.isValid() else len(self._headers)

    def text(self, row: int, column: int) -> str:
        cells = self._rows[row]
        # a row short of a cell shows it empty
        return cells[column] if column < len(cells) else ""

    @override
    def data(self, index: _Index, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None
        kind = self.kind(index.row(), index.column())
        if kind is CellKind.LINK and role in (
            Qt.ItemDataRole.FontRole,
            Qt.ItemDataRole.ForegroundRole,
        ):
            return self._link_look(role)
        if role in _STYLE_ROLES:
            return self._style_data(index, role)
        text = self.text(index.row(), index.column())
        if kind is CellKind.CHECK_BOX:
            is_checked = text.casefold() == "true"
            state = Qt.CheckState.Checked if is_checked else Qt.CheckState.Unchecked
            return state if role == Qt.ItemDataRole.CheckStateRole else None
        if role not in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole):
            return None
        return text if index.column() < len(self._rows[index.row()]) else None

    def _style_data(self, index: _Index, role: int) -> Any:
        """Get a role of the cell's look: its colors, its mark, or the mark's name.

        A screen reader reads a marked cell's mark, then its text; another cell by its text.
        """
        style = self.style(index.row(), index.column())
        if role in (Qt.ItemDataRole.BackgroundRole, Qt.ItemDataRole.ForegroundRole):
            return self._color_data(style, role)
        if style.mark is None:
            return None
        if role == Qt.ItemDataRole.DecorationRole:
            frame = running_frame() if style.mark is NodeMark.RUNNING else 0
            return mark_icon(style.mark, frame)
        name = self.mark_texts.get(style.mark)
        if role == Qt.ItemDataRole.AccessibleTextRole:
            text = self.text(index.row(), index.column())
            return None if name is None else f"{name}, {text}"
        return None if name is None else plain_tool_tip(name)

    @staticmethod
    def _color_data(style: CellStyle, role: int) -> QColor | None:
        """Get a cell's background, or its text's color."""
        if role == Qt.ItemDataRole.BackgroundRole:
            return None if style.background is None else QColor(style.background)
        # grayed by `QCellDelegate` when disabled, unless on a background
        return None if style.text_color is None else QColor(style.text_color)

    @staticmethod
    def _link_look(role: int) -> Any:
        """Get a link's font, underlined, or its color."""
        if role == Qt.ItemDataRole.ForegroundRole:
            return QApplication.palette().link()
        font = QApplication.font()
        font.setUnderline(True)
        return font

    @override
    def flags(self, index: _Index) -> Qt.ItemFlag:
        flags = super().flags(index)
        if (
            not index.isValid()
            or index.column() not in self.editable_columns
            or not self.style(index.row(), index.column()).is_enabled
        ):
            return flags
        kind = self.kind(index.row(), index.column())
        if kind is CellKind.CHECK_BOX:
            flags |= Qt.ItemFlag.ItemIsUserCheckable
        elif kind is None or kind is CellKind.COMBOBOX or kind.is_path:
            flags |= Qt.ItemFlag.ItemIsEditable
        return flags

    @override
    def setData(self, index: _Index, value: Any, role: int = Qt.ItemDataRole.EditRole) -> bool:
        if role == Qt.ItemDataRole.CheckStateRole and index.isValid():
            is_checked = value in (Qt.CheckState.Checked, Qt.CheckState.Checked.value)
            value, role = CHECKED_TEXTS[is_checked], Qt.ItemDataRole.EditRole
        if role != Qt.ItemDataRole.EditRole or not index.isValid():
            return False
        row, column, text = index.row(), index.column(), str(value)
        if text == self.text(row, column):
            return False
        self._rows = replace_cell(self._rows, row, column, text)
        # the whole row: a path cell's widget may follow the kind this cell gives
        self.dataChanged.emit(self.index(row, 0), self.index(row, len(self._headers) - 1))
        self.cell_edited.emit(row, column, text)
        return True

    @override
    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if orientation != Qt.Orientation.Horizontal:
            is_shown = role == Qt.ItemDataRole.DisplayRole and section < len(self._row_headers)
            return self._row_headers[section] if is_shown else None
        if role == Qt.ItemDataRole.DisplayRole:
            return self._headers[section]
        if role == Qt.ItemDataRole.DecorationRole:
            return self.header_icons.get(section)
        return None


class QCellDelegate(QStyledItemDelegate):
    """Draws a button or a combobox cell, and reports a click on a button or a link.

    A button cell shows its text, then the button, a square as tall as the cell unless
    its text is wider. `cell_clicked` emits a click on it, or anywhere on a link cell.
    A path cell shows its path, then a "…" button, enabled in an editable column, whose
    click `browse_clicked` emits. A combobox cell is a combobox's frame around its
    text: a click on it, or editing it, opens a combobox of its options, the cell taking
    the one picked. A disabled cell is drawn grayed, its button or link not clicked.
    """

    cell_clicked = Signal(int, int)
    browse_clicked = Signal(int, int)
    editor_created = Signal()

    def __init__(self, model: QTextTableModel, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._model = model
        self._pressed: tuple[int, int] | None = None
        self._closed: set[QWidget] = set()

    def _widget(self, index: _Index) -> CellWidget | None:
        return self._model.widget(index.row(), index.column())

    @staticmethod
    def button_text(widget: CellWidget) -> str:
        """Get the text a button shows: a path's is "…", its `text` naming it."""
        return "\u2026" if widget.kind.is_path else widget.text

    @staticmethod
    def button_rect(rect: QRect, option: QStyleOptionViewItem, text: str) -> QRect:
        width = max(rect.height(), option.fontMetrics.horizontalAdvance(text) + 12)
        return QRect(rect.right() - width + 1, rect.top(), width, rect.height()).adjusted(
            1, 1, -1, -1
        )

    def _is_disabled(self, index: _Index) -> bool:
        return not self._model.style(index.row(), index.column()).is_enabled

    def takes_click(self, option: QStyleOptionViewItem, index: _Index, point: QPoint) -> bool:
        """Tell whether a click at `point` acts on the cell's widget, not on its row."""
        widget = self._widget(index)
        if widget is None or self._is_disabled(index):
            return False
        if not reports_click(widget.kind) and index.column() not in self._model.editable_columns:
            return False
        return self._widget_rect(self._over_cell(option, index), index, widget).contains(point)

    def _widget_rect(
        self, option: QStyleOptionViewItem, index: _Index, widget: CellWidget
    ) -> QRect:
        """Get where a cell's widget takes the clicks, `option` being over the cell alone."""
        kind = widget.kind
        if kind is CellKind.LINK or kind is CellKind.COMBOBOX:
            return option.rect
        if kind is CellKind.CHECK_BOX:
            item = QStyleOptionViewItem(option)
            self.initStyleOption(item, index)
            view: Optional[QWidget] = option.widget
            style = view.style() if view is not None else QApplication.style()
            return style.subElementRect(QStyle.SubElement.SE_ItemViewItemCheckIndicator, item, view)
        if (
            kind is CellKind.BUTTON
            or kind is CellKind.FILE_PATH
            or kind is CellKind.FOLDER_PATH
            or kind is CellKind.SAVE_PATH
            or kind is CellKind.PATH_BY_KIND
        ):
            return self.button_rect(option.rect, option, self.button_text(widget))
        assert_never(kind)

    def _over_cell(self, option: QStyleOptionViewItem, index: _Index) -> QStyleOptionViewItem:
        """Get `option` over the cell alone: not over the detail under its (last) row."""
        view = self.parent()
        span = view.rowSpan(index.row(), index.column()) if isinstance(view, QTableView) else 1
        height = self._model.detail_heights.get(index.row() + span - 1, 0)
        if height == 0:
            return option
        cell = QStyleOptionViewItem(option)
        cell.rect = option.rect.adjusted(0, 0, 0, -height)
        return cell

    @override
    def updateEditorGeometry(
        self, editor: QWidget, option: QStyleOptionViewItem, index: _Index
    ) -> None:
        super().updateEditorGeometry(editor, self._over_cell(option, index), index)

    @override
    def initStyleOption(self, option: QStyleOptionViewItem, index: _Index) -> None:
        super().initStyleOption(option, index)
        if self._is_disabled(index):
            option.state &= ~QStyle.StateFlag.State_Enabled
        widget = self._widget(index)
        if (
            widget is not None
            and widget.kind is CellKind.LINK
            and option.state & QStyle.StateFlag.State_Selected
        ):
            # the link's color would be lost on the selection's
            option.palette.setBrush(QPalette.ColorRole.Text, option.palette.highlightedText())

    @override
    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: _Index) -> None:
        option = self._over_cell(option, index)
        widget = self._widget(index)
        badge = self._model.style(index.row(), index.column()).badge
        if widget is None and badge is not None:
            self._paint_badge(painter, option, index, badge)
            return
        if widget is None or widget.kind not in _DRAWN_KINDS:
            super().paint(painter, option, index)
            return
        view: Optional[QWidget] = option.widget  # None when painted outside a view
        style = view.style() if view is not None else QApplication.style()
        item = QStyleOptionViewItem(option)
        self.initStyleOption(item, index)
        text, item.text = item.text, ""
        # the row's background and selection, then the widget over it
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, item, painter, view)
        is_enabled = bool(item.state & QStyle.StateFlag.State_Enabled)
        if widget.kind is CellKind.COMBOBOX:
            combobox = QStyleOptionComboBox()
            combobox.rect = option.rect.adjusted(2, 2, -2, -2)
            combobox.currentText = text
            combobox.palette = option.palette
            combobox.fontMetrics = option.fontMetrics
            is_editable = index.column() in self._model.editable_columns
            if is_enabled and is_editable:  # a disabled cell isn't
                combobox.state = QStyle.StateFlag.State_Enabled
            style.drawComplexControl(QStyle.ComplexControl.CC_ComboBox, combobox, painter, view)
            style.drawControl(QStyle.ControlElement.CE_ComboBoxLabel, combobox, painter, view)
            return
        button_text = self.button_text(widget)
        button_rect = self.button_rect(option.rect, option, button_text)
        item.text = text
        item.rect = option.rect.adjusted(0, 0, -button_rect.width() - 2, 0)
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, item, painter, view)
        button = QStyleOptionButton()
        button.rect = button_rect
        button.text = plain_title(button_text)
        button.palette = option.palette
        button.fontMetrics = option.fontMetrics
        button.state = QStyle.StateFlag.State_Raised
        if widget.kind.is_path:
            # it edits the cell: enabled only where the cell is
            is_enabled = is_enabled and index.column() in self._model.editable_columns
        if is_enabled:
            button.state |= QStyle.StateFlag.State_Enabled
        style.drawControl(QStyle.ControlElement.CE_PushButton, button, painter, view)

    def _paint_badge(
        self, painter: QPainter, option: QStyleOptionViewItem, index: _Index, badge: Tone
    ) -> None:
        """Draw the cell's background and mark, then its text in a pill of the role's color.

        The pill is the role's color, light over the cell, so the cell's text color reads
        on it, in a light and a dark theme.
        """
        view: Optional[QWidget] = option.widget  # None when painted outside a view
        style = view.style() if view is not None else QApplication.style()
        item = QStyleOptionViewItem(option)
        self.initStyleOption(item, index)
        area = style.subElementRect(QStyle.SubElement.SE_ItemViewItemText, item, view)
        text, item.text = item.text, ""
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, item, painter, view)
        metrics = item.fontMetrics
        padding = metrics.averageCharWidth()
        shown = metrics.elidedText(
            text, Qt.TextElideMode.ElideRight, max(area.width() - 2 * padding, 0)
        )
        height = metrics.height() + 4
        pill = QRect(
            area.left(),
            area.center().y() - height // 2,
            min(metrics.horizontalAdvance(shown) + 2 * padding, area.width()),
            height,
        )
        name = _BADGE_COLORS[badge]
        color = (
            QColor(theme_color(*name))
            if name is not None
            else item.palette.color(QPalette.ColorRole.Mid)
        )
        fill = QColor(color)
        fill.setAlpha(56)
        is_enabled = bool(item.state & QStyle.StateFlag.State_Enabled)
        group = QPalette.ColorGroup.Normal if is_enabled else QPalette.ColorGroup.Disabled
        is_selected = bool(item.state & QStyle.StateFlag.State_Selected)
        role = QPalette.ColorRole.HighlightedText if is_selected else QPalette.ColorRole.Text
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(color)
        painter.setBrush(fill)
        radius = height / 2
        painter.drawRoundedRect(QRectF(pill).adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
        painter.setPen(item.palette.color(group, role))
        painter.setFont(item.font)
        painter.drawText(pill, Qt.AlignmentFlag.AlignCenter, shown)
        painter.restore()

    @override
    def editorEvent(
        self,
        event: QEvent,
        model: QAbstractItemModel,
        option: QStyleOptionViewItem,
        index: _Index,
    ) -> bool:
        widget = self._widget(index)
        if event.type() == QEvent.Type.MouseButtonPress:
            self._pressed = (index.row(), index.column())
        if (
            widget is not None
            and isinstance(event, QMouseEvent)
            and event.type() == QEvent.Type.MouseButtonRelease
            and event.button() == Qt.MouseButton.LeftButton
            and self.takes_click(option, index, event.position().toPoint())
        ):
            if reports_click(widget.kind):
                self.cell_clicked.emit(index.row(), index.column())
            elif widget.kind.is_path:
                self.browse_clicked.emit(index.row(), index.column())
                return True
            elif (
                widget.kind is CellKind.COMBOBOX
                # not the release of a click that closed the popup
                and self._pressed == (index.row(), index.column())
                and isinstance(view := self.parent(), QAbstractItemView)
            ):
                # like a check box, a combobox answers one click, not Qt's double click
                # (opened once the release is done: the view then resets its state, which
                # must say the editor is open when the edit is answered)
                handled = super().editorEvent(event, model, self._over_cell(option, index), index)
                cell = QPersistentModelIndex(index)
                QTimer.singleShot(
                    0, lambda: view.edit(self._model.index(cell.row(), cell.column()))
                )
                return handled
        return super().editorEvent(event, model, self._over_cell(option, index), index)

    @override
    def createEditor(self, parent: QWidget, option: QStyleOptionViewItem, index: _Index) -> QWidget:
        self.editor_created.emit()
        widget = self._widget(index)
        if widget is None or widget.kind is not CellKind.COMBOBOX:
            return super().createEditor(parent, option, index)
        editor = QComboBox(parent)
        text = self._model.text(index.row(), index.column())
        # a text the options lack still shows, picked
        editor.addItems([*widget.options, *([] if text in widget.options else [text])])
        editor.setCurrentText(text)

        def commit() -> None:
            self._closed.add(editor)
            self.commitData.emit(editor)
            self.closeEditor.emit(editor)

        editor.activated.connect(commit)
        editor.destroyed.connect(lambda: self._closed.discard(editor))
        QTimer.singleShot(0, editor.showPopup)
        return editor

    @override
    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        # the focus lost by an editor already committed would commit it again, to a view
        # that no longer has it
        if isinstance(obj, QWidget) and obj in self._closed:
            # Qt sends it on some runs only, as the focus moves: no test can count on it
            return False  # pragma: no cover
        return super().eventFilter(obj, event)

    @override
    def setEditorData(self, editor: QWidget, index: _Index) -> None:
        if not isinstance(editor, QComboBox):
            super().setEditorData(editor, index)

    @override
    def setModelData(self, editor: QWidget, model: QAbstractItemModel, index: _Index) -> None:
        if isinstance(editor, QComboBox):
            model.setData(index, editor.currentText())
        else:
            super().setModelData(editor, model, index)


class QCheckHeader(QHeaderView):
    """A horizontal header whose check-all columns start with a check box.

    A click on a column's box emits `check_clicked` instead of `sectionClicked`.

    With `groups`, it is twice as tall: a group's text over its columns' headers, and
    the header of a column without a group the whole height. A click on a group does
    nothing.
    """

    check_clicked = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.checkable_columns: list[int] = []
        self._groups: list[HeaderGroup] = []

    def set_groups(self, groups: list[HeaderGroup]) -> None:
        self._groups = groups
        self.updateGeometry()
        self.viewport().update()

    def _group(self, column: int) -> HeaderGroup | None:
        return next((group for group in self._groups if group.covers(column)), None)

    @override
    def sizeHint(self) -> QSize:
        size = super().sizeHint()
        if len(self._groups) > 0:
            size.setHeight(2 * size.height())
        return size

    @override
    def paintSection(self, painter: QPainter, rect: QRect, logicalIndex: int) -> None:
        group = self._group(logicalIndex)
        if group is None:
            super().paintSection(painter, rect, logicalIndex)
            return
        half = rect.height() // 2
        # the group over its columns, drawn again with each, then the column's own header
        last = min(group.column + group.column_count, self.count()) - 1
        left = self.sectionViewportPosition(group.column)
        right = self.sectionViewportPosition(last) + self.sectionSize(last)
        option = QStyleOptionHeader()
        self.initStyleOption(option)
        option.rect = QRect(left, rect.top(), right - left, half)
        option.text = group.text
        option.textAlignment = Qt.AlignmentFlag.AlignCenter
        option.position = QStyleOptionHeader.SectionPosition.OnlyOneSection
        painter.save()
        painter.setClipRect(option.rect)
        self.style().drawControl(QStyle.ControlElement.CE_Header, option, painter, self)
        painter.restore()
        super().paintSection(painter, rect.adjusted(0, half, 0, 0), logicalIndex)

    def _is_on_group(self, event: QMouseEvent) -> bool:
        point = event.position().toPoint()
        return (
            self._group(self.logicalIndexAt(point.x())) is not None
            and point.y() < self.height() // 2
        )

    def box_width(self) -> int:
        """Get the width at a section's start a click checks in: its margins and box."""
        margin = self.style().pixelMetric(QStyle.PixelMetric.PM_HeaderMargin, None, self)
        indicator = self.style().pixelMetric(QStyle.PixelMetric.PM_IndicatorWidth, None, self)
        return 2 * margin + indicator

    def _checked_column(self, event: QMouseEvent) -> int | None:
        x = event.position().toPoint().x()
        column = self.logicalIndexAt(x)
        if column not in self.checkable_columns or self._is_on_group(event):
            return None
        return column if x - self.sectionViewportPosition(column) <= self.box_width() else None

    @override
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self._checked_column(event) is None and not self._is_on_group(event):
            super().mousePressEvent(event)

    @override
    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        column = self._checked_column(event)
        if self._is_on_group(event):
            return
        if column is None:
            super().mouseReleaseEvent(event)
        elif event.button() == Qt.MouseButton.LeftButton:
            self.check_clicked.emit(column)


class QDetailHeader(QHeaderView):
    """The rows' header: each row's header text, after its detail's button if it has one.

    The button is an arrow, right while the detail is collapsed, down while expanded, at
    the top of its row, whose detail makes it taller. A press on it emits `detail_clicked`
    instead of selecting the row, as a tree's arrow expands on the press; its tooltip says
    what it does. Shown only while a row has a header or a detail.
    """

    detail_clicked = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(Qt.Orientation.Vertical, parent)
        # as QTableView's own header: a click on a row's header selects the row
        self.setSectionsClickable(True)
        self.setHighlightSections(True)
        #: the rows with a detail, and those whose detail shows
        self.detail_rows: frozenset[int] = frozenset()
        self.expanded: frozenset[int] = frozenset()
        #: the button's tooltip while collapsed, and while expanded
        self.texts = ("", "")

    def button_width(self) -> int:
        return self.defaultSectionSize() if len(self.detail_rows) > 0 else 0

    @override
    def sizeHint(self) -> QSize:
        size = super().sizeHint()
        size.setWidth(size.width() + self.button_width())
        return size

    def _button_rect(self, row: int) -> QRect:
        top = self.sectionViewportPosition(row)
        side = self.button_width()
        return QRect(0, top, side, min(side, self.sectionSize(row)))

    @override
    def paintSection(self, painter: QPainter, rect: QRect, logicalIndex: int) -> None:
        if len(self.detail_rows) == 0:
            super().paintSection(painter, rect, logicalIndex)
            return
        # the section over its cells' height, and under them its detail's band, as in the table
        side = self.button_width()
        option = QStyleOptionHeader()
        self.initStyleOption(option)
        option.rect = QRect(rect.left(), rect.top(), rect.width(), min(side, rect.height()))
        option.section = logicalIndex
        painter.save()
        self.style().drawControl(QStyle.ControlElement.CE_HeaderSection, option, painter, self)
        if logicalIndex in self.expanded:
            band = QRect(rect.left(), option.rect.bottom() + 1, rect.width(), rect.height() - side)
            painter.fillRect(band, self.palette().color(QPalette.ColorRole.Window))
            painter.setPen(self.palette().color(QPalette.ColorRole.Mid))
            painter.drawLine(band.bottomLeft(), band.bottomRight())
        if logicalIndex in self.detail_rows:
            arrow = QStyleOptionHeader()
            arrow.palette = self.palette()
            arrow.rect = QRect(rect.left(), rect.top(), side, side).adjusted(5, 5, -5, -5)
            arrow.state = (
                QStyle.StateFlag.State_Enabled if self.isEnabled() else QStyle.StateFlag.State_None
            )
            primitive = (
                QStyle.PrimitiveElement.PE_IndicatorArrowDown
                if logicalIndex in self.expanded
                else QStyle.PrimitiveElement.PE_IndicatorArrowRight
            )
            self.style().drawPrimitive(primitive, arrow, painter, self)
        text = self.model().headerData(logicalIndex, self.orientation())
        option.rect = QRect(rect.left() + side, rect.top(), rect.width() - side, side)
        option.text = "" if text is None else str(text)
        self.style().drawControl(QStyle.ControlElement.CE_HeaderLabel, option, painter, self)
        painter.restore()

    def _button_at(self, point: QPoint) -> int:
        """Get the row whose button is at `point`, or -1."""
        row = self.logicalIndexAt(point.y())
        is_on = row in self.detail_rows and self._button_rect(row).contains(point)
        return row if is_on else -1

    @override
    def mousePressEvent(self, event: QMouseEvent) -> None:
        row = self._button_at(event.position().toPoint())
        is_left = event.button() == Qt.MouseButton.LeftButton
        if row >= 0 and is_left:
            self.detail_clicked.emit(row)
            return
        table = self.parent()
        assert isinstance(table, QTextTableView)
        row = self.logicalIndexAt(event.position().toPoint())
        if row >= 0 and is_left and table.extends(event.modifiers()):
            table.range_requested.emit(row)
            return
        with table.toggling():  # the press selects the row, as one on its cells
            super().mousePressEvent(event)

    @override
    def viewportEvent(self, event: QEvent) -> bool:
        if (
            event.type() == QEvent.Type.ToolTip
            and isinstance(event, QHelpEvent)
            and (row := self._button_at(event.pos())) >= 0
        ):
            QToolTip.showText(event.globalPos(), self.texts[row in self.expanded], self)
            return True
        return super().viewportEvent(event)


class QTextTableView(QTableView):
    """A table of text, with no row numbers, where the user selects rows.

    `set_table` gives the rows how their cells look (see `QTextTableModel`), a cell
    spanning the rows under it by its `row_span`, and the rows' headers, shown on the
    left unless there are none. `set_header_groups` puts headers over the columns'.

    One row at most by default; with `set_multiple_selection`, each click adds or removes
    a row, as Qt's `MultiSelection`, and a drag the rows that it crosses. `row_toggled` emits
    the row that a press or Space adds (True) or removes, before `selected_rows_changed`.
    Shift+click or Shift+Space emits `range_requested` with the row instead: the renderer
    selects the range. `selected_rows_changed` emits the selected rows'
    indexes, in order, only when the user changes them: setting them or the table from
    code stays silent. The user edits a cell of `set_editable_columns` with a double click
    or F2, and `cell_edited` emits its row, column and new text once the editor has closed.
    `row_activated` emits a row on Enter, also on macOS, whose Enter would edit the cell
    instead, and on a double click that edits nothing. `set_click_action` makes a click
    without Ctrl or Shift on a cell that edits or clicks nothing emit it, or else
    `detail_toggled` if the row has a detail, after the click has selected the row; the
    double click then doesn't emit it again, nor `row_activated`. The row under the pointer
    is then tinted, if the click acts on it (see `QRowHover`).
    `header_clicked` emits the column whose header the user clicked; the header shows the
    order `set_sort_indicator` gives, the table never sorting its rows itself.

    The columns share the width, except the check box columns of `set_cell_widgets`, each as
    wide as its box or its header.

    The columns of `set_cell_widgets` show widgets (see `QCellDelegate`), whose click doesn't
    select the row. A click or Space toggles an editable check box at once, `cell_edited`
    emitting it. A click on a button or a link, or Space on its cell, emits `cell_clicked`. A
    click on an editable path's button, or Space on its cell, emits `browse_clicked`, and
    `set_text` gives the cell the path picked, as the user's edit. A check-all column's header
    starts with the box `set_checked_columns` shows, whose click emits `check_all_clicked`.

    The rows of `set_details` start with a button (see `QDetailHeader`), whose click, or
    + and - on the row, emits `detail_toggled`. An expanded row is taller: its detail's
    widget shows under its cells, across the table, as tall as the widget asks.

    A right click on a row emits `row_menu_requested` with the row and the point under the
    pointer, and the keyboard's menu key (or Shift+F10) with the current row and the
    bottom left corner of its cell, where a menu shows.
    """

    selected_rows_changed = Signal(list)
    row_toggled = Signal(int, bool)
    range_requested = Signal(int)
    row_activated = Signal(int)
    #: the user's gesture opened its row, which new rows moved: the selection says where
    selected_activated = Signal()
    #: the user's click expanded or collapsed its row, which new rows moved: as above
    selected_toggled = Signal()
    cell_edited = Signal(int, int, str)
    header_clicked = Signal(int)
    cell_clicked = Signal(int, int)
    browse_clicked = Signal(int, int)
    check_all_clicked = Signal(int)
    detail_toggled = Signal(int)
    row_menu_requested = Signal(int, QPoint)

    def __init__(self) -> None:
        super().__init__()
        self._model = QTextTableModel(self)
        self.setModel(self._model)
        rows_header = QDetailHeader(self)
        self.setVerticalHeader(rows_header)
        rows_header.detail_clicked.connect(self.detail_toggled)
        #: the details shown, by row, and the rows made taller for them
        self._details: dict[int, QWidget] = {}
        #: the widgets of the details built, shown or not
        self._held: list[QWidget] = []
        self._tall: set[int] = set()
        self._has_row_headers = False
        header = QCheckHeader(self)
        self.setHorizontalHeader(header)
        header.check_clicked.connect(self.check_all_clicked)
        delegate = QCellDelegate(self._model, self)
        self.setItemDelegate(delegate)
        delegate.cell_clicked.connect(self.cell_clicked)
        delegate.browse_clicked.connect(self.browse_clicked)
        # the view's state can't say it: Qt resets it after some of the ways to open an editor
        self._has_editor = False
        delegate.editor_created.connect(self._note_editor)
        self._is_setting = False
        #: a press or Space is handled: the row it changes starts a range, not a drag's rows
        self._is_toggling = False
        self.verticalHeader().setVisible(False)
        # as tall as its rows, not Qt's default height, which leaves an empty block
        self.setSizeAdjustPolicy(QAbstractScrollArea.SizeAdjustPolicy.AdjustToContents)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        # the columns share the width, but the check box ones (see `_fit_check_boxes`); light
        # rows instead of a box around each cell
        self.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        # a column of boxes is measured on the rows in sight, not on Qt's 1,000 rows
        self.horizontalHeader().setResizeContentsPrecision(0)
        self.horizontalHeader().setDefaultAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self.verticalHeader().setDefaultSectionSize(self.fontMetrics().height() + 10)
        self.setShowGrid(False)
        self.setAlternatingRowColors(True)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.selectionModel().selectionChanged.connect(self._emit_selected_rows_changed)
        self._edits: list[tuple[int, int, str]] = []
        self._model.cell_edited.connect(self._hold_edit)
        self._sort: tuple[int, bool] | None = None
        self.horizontalHeader().sectionClicked.connect(self._header_clicked)
        #: the cells with a running mark, which `_animation` turns
        self._running_marks: list[tuple[int, int]] = []
        self._animation = QMarkAnimation(self)
        self._click_action = ClickAction.NONE
        self._hover = QRowHover(self)
        self._hover.tints = self._click_acts
        # Qt's double click activates: not again once its first click has
        self._is_double_click = False
        #: the rows' version at the press, and whether a click there opens its row: new
        #: rows from the press's selection make Qt drop the click, and its double click
        self._press_version = 0
        self._press_row = -1
        #: the cell pressed, invalid once Qt's model is reset, also with the same rows
        self._press_cell = QPersistentModelIndex()
        #: the current cell before a press on a widget, given back at the release
        self._cell_before: QPersistentModelIndex | None = None
        #: the last press, or a double click's first one, was on a cell's widget: its click acts on
        #: it alone, and neither selects the row nor opens it
        self._is_on_widget = False
        self.activated.connect(self._activate)
        self.clicked.connect(self._activate_clicked)

    def set_click_action(self, action: ClickAction) -> None:
        self._click_action = action
        self._hover.set_active(is_active=action is not ClickAction.NONE)
        self._hover.follow()

    def _click_acts(self, row: int) -> bool:
        """Tell whether a click on `row` does more than select it."""
        if self._click_action is ClickAction.EXPAND:
            header = self.verticalHeader()
            assert isinstance(header, QDetailHeader)
            return row in header.detail_rows
        return self._click_action is ClickAction.ACTIVATE

    @override
    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        self._paint_detail_bands()
        self._hover.paint()

    def _paint_detail_bands(self) -> None:
        """Tint the band under each expanded row's cells, where its detail shows."""
        if len(self._details) == 0:
            return
        viewport = self.viewport()
        assert viewport is not None
        cells = self.verticalHeader().defaultSectionSize()
        painter = QPainter(viewport)
        palette = self.palette()
        for row in self._details:
            top = self.rowViewportPosition(row) + cells
            band = QRect(0, top, viewport.width(), self._model.detail_heights.get(row, 0))
            painter.fillRect(band, palette.color(QPalette.ColorRole.Window))
            painter.setPen(palette.color(QPalette.ColorRole.Mid))
            painter.drawLine(band.bottomLeft(), band.bottomRight())
        painter.end()

    def _activate(self, index: QModelIndex) -> None:
        # Enter opens its row always, a double click as `_opens` says, unless its first click did
        if not self._is_double_click or (
            self._click_action is ClickAction.NONE and not self._is_on_widget
        ):
            self.row_activated.emit(index.row())

    def _opens(self, index: QModelIndex) -> bool:
        """Tell whether a click (with the option) or a double click on a cell opens its row."""
        if not index.isValid():  # under the rows, or in a table that shows none
            return False
        row, column = index.row(), index.column()
        edits = Qt.ItemFlag.ItemIsEditable | Qt.ItemFlag.ItemIsUserCheckable
        kind = self._model.kind(row, column)
        clicks = kind is not None and reports_click(kind)
        return not self._model.flags(index) & edits and not (
            clicks and self._model.style(row, column).is_enabled
        )

    def _presses_widget(self, event: QMouseEvent) -> bool:
        """Tell whether the left button goes down on a cell's widget."""
        place = event.position().toPoint()
        index = self.indexAt(place)
        if event.button() != Qt.MouseButton.LeftButton or not index.isValid():
            return False
        option = QStyleOptionViewItem()
        self.initViewItemOption(option)
        option.rect = self.visualRect(index)
        delegate = self.itemDelegate()
        assert isinstance(delegate, QCellDelegate)
        return delegate.takes_click(option, index, place)

    def _activate_clicked(self, index: QModelIndex) -> None:
        if _is_held() or not self._opens(index) or not self._click_acts(index.row()):
            return
        if self._click_action is ClickAction.ACTIVATE:
            self.row_activated.emit(index.row())
        else:
            self.detail_toggled.emit(index.row())

    @override
    def mousePressEvent(self, event: QMouseEvent) -> None:
        self._press_version = self._model.version
        place = event.position().toPoint()
        pressed = self.indexAt(place)
        self._press_row = pressed.row() if self._opens(pressed) else -1
        self._press_cell = QPersistentModelIndex(pressed)
        self._is_on_widget = self._presses_widget(event)
        if (
            self._is_on_widget
            and self.selectionMode() is QAbstractItemView.SelectionMode.SingleSelection
        ):
            self._cell_before = QPersistentModelIndex(self.currentIndex())
        with self.toggling():
            super().mousePressEvent(event)
        index = self.indexAt(place)  # after the press: it can close an editor, which changes rows
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self.extends(event.modifiers())
            and not self._is_on_widget
            and index.isValid()
        ):
            self.range_requested.emit(index.row())

    @override
    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._give_back_current()  # before the widget acts: its callback can change the rows
        # the same rows given by the selection's callback: Qt, its model reset, won't emit
        # `clicked`, though the row is still under the pointer
        has_new_rows = self._model.version != self._press_version
        is_reset = not has_new_rows and not self._press_cell.isValid()
        super().mouseReleaseEvent(event)
        if self._press_row < 0 or event.button() != Qt.MouseButton.LeftButton or _is_held():
            pass
        elif is_reset:
            index = self.indexAt(event.position().toPoint())
            if index.row() == self._press_row:
                self._activate_clicked(index)
        elif has_new_rows:
            if self._click_action is ClickAction.ACTIVATE:
                self.selected_activated.emit()
            elif self._click_action is ClickAction.EXPAND:
                self.selected_toggled.emit()
        self._press_row = -1  # once: not again at a double click's release

    def _give_back_current(self) -> None:
        """Make the cell from before a press on a widget current again: the keys act on its row.

        Qt makes the cell pressed current, though its row is not selected: Enter would open it.
        """
        before, self._cell_before = self._cell_before, None
        if before is None:
            return
        scrolls = self.hasAutoScroll()
        self.setAutoScroll(False)  # else the table scrolls away from the widget clicked
        self.selectionModel().setCurrentIndex(
            self._model.index(before.row(), before.column()),
            QItemSelectionModel.SelectionFlag.NoUpdate,
        )
        self.setAutoScroll(scrolls)

    @override
    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if self._model.version != self._press_version:
            # new rows since its first click: Qt's press would select the row now under
            # the pointer. The first click opened the row with the option, else this does,
            # unless it was on a widget, and selected no row
            if (
                self._click_action is ClickAction.NONE
                and not self._is_on_widget
                and self._opens(self.indexAt(event.position().toPoint()))
            ):
                self.selected_activated.emit()
            return
        index = self.indexAt(event.position().toPoint())
        # the widget may be gone since the first click, or the pointer have moved onto it
        self._is_on_widget = self._is_on_widget or self._presses_widget(event)
        # the same rows given since the first click, or other styles: Qt, its model reset, would
        # take this click as a first one
        is_reset = (
            not self._press_cell.isValid()
            and index.isValid()
            and event.button() == Qt.MouseButton.LeftButton
        )
        if is_reset and self._is_on_widget:
            return  # the widget has taken the first click
        self._is_double_click = True
        try:
            if not is_reset:
                super().mouseDoubleClickEvent(event)
            elif not self.edit(index, QAbstractItemView.EditTrigger.DoubleClicked, event):
                self._activate(index)
        finally:
            self._is_double_click = False

    @override
    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        viewport = self.viewport()
        assert viewport is not None
        if event.reason() is QContextMenuEvent.Reason.Keyboard:
            index = self.currentIndex()
            point = viewport.mapToGlobal(self.visualRect(index).bottomLeft())
        else:
            point = event.globalPos()
            index = self.indexAt(viewport.mapFromGlobal(point))
        if index.isValid():
            self.row_menu_requested.emit(index.row(), point)

    def _hold_edit(self, row: int, column: int, text: str) -> None:
        # Qt commits the editor's text before closing it: a callback answering the edit with
        # new rows would reset the model under the open editor, which Qt then commits again
        # ("commitData called with an editor that does not belong to this view")
        if self._has_editor or self.state() is QAbstractItemView.State.EditingState:
            self._edits.append((row, column, text))
        else:  # a check box toggled, no editor open
            self.cell_edited.emit(row, column, text)

    def _note_editor(self) -> None:
        self._has_editor = True

    @override
    def reset(self) -> None:
        super().reset()
        # new rows drop the open editor without closing it: a later edit isn't held for it
        self._has_editor = False

    @override
    def keyPressEvent(self, event: QKeyEvent) -> None:
        index = self.currentIndex()
        header = self.verticalHeader()
        assert isinstance(header, QDetailHeader)
        if (
            event.key() in (Qt.Key.Key_Plus, Qt.Key.Key_Minus)
            and index.isValid()
            and index.row() in header.detail_rows
            and (index.row() in header.expanded) == (event.key() == Qt.Key.Key_Minus)
        ):
            self.detail_toggled.emit(index.row())
            return
        is_enter = event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
        if is_enter and self._has_editor:
            # passed on by the editor, whose text Qt commits later, in a queued call: a
            # dialog would answer first, without it
            event.accept()
            return
        if is_enter and index.isValid():
            # as Qt does on the other platforms: activated, then passed on (e.g. to a dialog)
            self.activated.emit(index)
            event.ignore()
            return
        is_space = event.key() == Qt.Key.Key_Space
        if is_space and index.isValid() and self.extends(event.modifiers()):
            self.range_requested.emit(index.row())
            return
        kind = self._model.kind(index.row(), index.column()) if index.isValid() else None
        if is_space and (
            index.isValid() and self._model.style(index.row(), index.column()).is_enabled
        ):
            if kind is not None and reports_click(kind):
                self.cell_clicked.emit(index.row(), index.column())
                return
            if kind is not None and kind.is_path and index.column() in self._model.editable_columns:
                self.browse_clicked.emit(index.row(), index.column())
                return
        with self.toggling(is_toggling=is_space):  # not the other keys, such as Ctrl+A
            super().keyPressEvent(event)

    @contextmanager
    def toggling(self, *, is_toggling: bool = True) -> Iterator[None]:
        """Take the row whose selection the block's event changes as the one a range starts at."""
        previous, self._is_toggling = self._is_toggling, is_toggling
        try:
            yield
        finally:
            self._is_toggling = previous

    def extends(self, modifiers: Qt.KeyboardModifier) -> bool:
        """Tell whether a gesture with `modifiers` down selects a range of rows."""
        return self.selectionMode() is QAbstractItemView.SelectionMode.MultiSelection and bool(
            modifiers & Qt.KeyboardModifier.ShiftModifier
        )

    @override
    def selectionCommand(
        self, index: QModelIndex | QPersistentModelIndex, event: QEvent | None = None
    ) -> QItemSelectionModel.SelectionFlag:
        if isinstance(event, QMouseEvent) and (
            self._is_on_widget or self.extends(event.modifiers())
        ):
            # the click is the widget's, a move before the release included; or the range is the
            # renderer's to select: the press would toggle its row alone, and a move the rows
            # from the press
            return QItemSelectionModel.SelectionFlag.NoUpdate
        return super().selectionCommand(index, event)

    def set_text(self, row: int, column: int, text: str) -> None:
        """Give a cell the text the user picked, emitted by `cell_edited` if it changed."""
        self._model.setData(self._model.index(row, column), text)

    def set_widget_of(self, widget_of: Callable[[int, int], CellWidget | None]) -> None:
        """Give each cell the widget `widget_of` gives, by its row and column."""
        self._model.widget_of = widget_of

    def set_cell_widgets(self, widgets: dict[int, CellWidget]) -> None:
        self._model.cell_widgets = widgets
        header = self.horizontalHeader()
        assert isinstance(header, QCheckHeader)
        header.checkable_columns = [
            column
            for column, widget in widgets.items()
            if widget.kind is CellKind.CHECK_BOX and widget.check_all
        ]
        self._fit_check_boxes()
        self.viewport().update()

    def _fit_check_boxes(self) -> None:
        """Make each check box column as wide as its box or its header, the others sharing the rest.

        Columns that are all check boxes share the width. Qt forgets a column's mode when the
        column goes, so new columns are set again.
        """
        header = self.horizontalHeader()
        count = header.count()
        fitted = {
            column
            for column, widget in self._model.cell_widgets.items()
            if widget.kind is CellKind.CHECK_BOX and column < count
        }
        if len(fitted) == count:
            fitted = set()
        for column in range(count):
            mode = (
                QHeaderView.ResizeMode.ResizeToContents
                if column in fitted
                else QHeaderView.ResizeMode.Stretch
            )
            if header.sectionResizeMode(column) != mode:
                header.setSectionResizeMode(column, mode)

    def set_checked_columns(self, states: dict[int, tuple[Optional[bool], bool]]) -> None:
        """Show each check-all column's box: checked, unchecked or partly (None), enabled."""
        self._model.set_header_icons(
            {
                column: self._check_icon(is_checked, is_enabled=is_enabled)
                for column, (is_checked, is_enabled) in states.items()
            }
        )

    def _check_icon(self, is_checked: Optional[bool], *, is_enabled: bool) -> QIcon:
        style = self.style()
        width = style.pixelMetric(QStyle.PixelMetric.PM_IndicatorWidth, None, self)
        height = style.pixelMetric(QStyle.PixelMetric.PM_IndicatorHeight, None, self)
        ratio = self.devicePixelRatio()
        pixmap = QPixmap(round(width * ratio), round(height * ratio))
        pixmap.setDevicePixelRatio(ratio)
        pixmap.fill(Qt.GlobalColor.transparent)
        option = QStyleOptionButton()
        option.rect = QRect(0, 0, width, height)
        option.palette = self.palette()
        states = {
            True: QStyle.StateFlag.State_On,
            False: QStyle.StateFlag.State_Off,
            None: QStyle.StateFlag.State_NoChange,
        }
        option.state = states[is_checked]
        if is_enabled:
            option.state |= QStyle.StateFlag.State_Enabled
        else:
            # Fusion draws the box in the palette's colors, whatever its state
            option.palette.setCurrentColorGroup(QPalette.ColorGroup.Disabled)
        painter = QPainter(pixmap)
        try:
            style.drawPrimitive(QStyle.PrimitiveElement.PE_IndicatorCheckBox, option, painter, self)
        finally:
            painter.end()
        return QIcon(pixmap)

    @override
    def closeEditor(self, editor: QWidget, hint: QAbstractItemDelegate.EndEditHint) -> None:
        if len(self._edits) > 0:
            # the cell to edit next may not stay where it is once the edit is answered
            hint = QAbstractItemDelegate.EndEditHint.NoHint
        super().closeEditor(editor, hint)
        self._has_editor = False
        edits, self._edits = self._edits, []
        for edit in edits:
            self.cell_edited.emit(*edit)

    def set_sort_indicator(self, sort: tuple[int, bool] | None, *, is_shown: bool) -> None:
        """Show the order: by a column, descending or not; None for the rows' own."""
        self._sort = sort
        header = self.horizontalHeader()
        header.setSortIndicatorShown(is_shown and sort is not None)
        header.setSectionsClickable(is_shown)
        if sort is not None:
            column, is_descending = sort
            order = Qt.SortOrder.DescendingOrder if is_descending else Qt.SortOrder.AscendingOrder
            header.setSortIndicator(column, order)

    def _header_clicked(self, column: int) -> None:
        # the header flips its indicator on a click: the order is the view's to say
        self.set_sort_indicator(self._sort, is_shown=self.horizontalHeader().sectionsClickable())
        self.header_clicked.emit(column)

    def set_table(
        self,
        headers: list[str],
        rows: list[list[str]],
        styles: dict[tuple[int, int], CellStyle] | None = None,
        row_headers: list[str] | None = None,
    ) -> None:
        styles, row_headers = styles or {}, row_headers or []
        self._is_setting = True
        try:
            self._model.set_table(headers, rows, styles, row_headers)
            self.clearSpans()
            for (row, column), style in styles.items():
                if style.row_span > 1:
                    self.setSpan(row, column, style.row_span, 1)
            self._fit_check_boxes()
        finally:
            self._is_setting = False
        self._has_row_headers = len(row_headers) > 0
        self._show_rows_header()
        self._running_marks = [
            position for position, style in styles.items() if style.mark is NodeMark.RUNNING
        ]
        self._animation.set_running(self._turn_running_marks if self._running_marks else None)

    def _turn_running_marks(self) -> None:
        """Redraw the cells of the running marks, the others left alone.

        Qt paints only those in sight.
        """
        viewport = self.viewport()
        assert viewport is not None
        for row, column in self._running_marks:
            viewport.update(self.visualRect(self._model.index(row, column)))

    def _show_rows_header(self) -> None:
        header = self.verticalHeader()
        assert isinstance(header, QDetailHeader)
        header.setVisible(self._has_row_headers or len(header.detail_rows) > 0)

    def set_details(
        self,
        rows: frozenset[int],
        details: dict[int, QWidget],
        texts: tuple[str, str],
        built: list[QWidget],
    ) -> None:
        """Give `rows` a detail's button, and show each widget of `details` under its row.

        `texts` are the button's tooltips, while collapsed and while expanded. A widget
        no longer shown is hidden, its parent kept: its row may expand again, unless it
        isn't one of the details `built` since, which is deleted.
        """
        header = self.verticalHeader()
        assert isinstance(header, QDetailHeader)
        header.detail_rows, header.expanded, header.texts = rows, frozenset(details), texts
        self._hover.follow()  # the rows a click expands
        viewport = self.viewport()
        assert viewport is not None
        for widget in self._details.values():
            if widget not in details.values():
                widget.removeEventFilter(self)
                widget.hide()
        for widget in self._held:
            if widget not in built:  # its record is gone
                widget.setParent(None)
                widget.deleteLater()
        self._held = [*built]
        self._details = details
        for widget in details.values():
            if widget.parentWidget() is not viewport:
                widget.setParent(viewport)
            # it asks for another height as its content changes
            widget.installEventFilter(self)
            widget.setAutoFillBackground(True)
            widget.show()
        # a row as tall as its detail scrolls by pixels, not past the detail at once
        self.setVerticalScrollMode(
            QAbstractItemView.ScrollMode.ScrollPerPixel
            if len(rows) > 0
            else QAbstractItemView.ScrollMode.ScrollPerItem
        )
        self._show_rows_header()
        header.updateGeometry()
        header.viewport().update()
        self._place_details()

    def _place_details(self) -> None:
        """Make each expanded row as tall as its cells and its detail, and lay the detail out."""
        cells = self.verticalHeader().defaultSectionSize()
        # each band: its detail, inset as a card
        heights = {
            row: max(widget.sizeHint().height(), widget.minimumSizeHint().height(), 0)
            + DETAIL_MARGIN * 2
            for row, widget in self._details.items()
        }
        self._model.detail_heights = heights
        for row in self._tall - set(heights):
            self.setRowHeight(row, cells)  # Qt ignores a row gone
        for row, height in heights.items():
            self.setRowHeight(row, cells + height)
        self._tall = set(heights)
        self._move_details()
        self.updateGeometry()

    def _move_details(self) -> None:
        cells = self.verticalHeader().defaultSectionSize()
        viewport = self.viewport()
        assert viewport is not None
        for row, widget in self._details.items():
            top = self.rowViewportPosition(row) + cells + DETAIL_MARGIN
            widget.setGeometry(
                DETAIL_INDENT,
                top,
                max(viewport.width() - DETAIL_INDENT - DETAIL_MARGIN, 0),
                max(self._model.detail_heights.get(row, 0) - DETAIL_MARGIN * 2, 0),
            )

    @override
    def updateGeometries(self) -> None:
        super().updateGeometries()
        self._move_details()

    @override
    def scrollContentsBy(self, dx: int, dy: int) -> None:
        super().scrollContentsBy(dx, dy)
        self._move_details()

    @override
    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.LayoutRequest and obj in self._details.values():
            self._place_details()
        return super().eventFilter(obj, event)

    def set_header_groups(self, groups: list[HeaderGroup]) -> None:
        header = self.horizontalHeader()
        assert isinstance(header, QCheckHeader)
        header.set_groups(groups)

    def set_mark_text(self, mark: NodeMark, text: str) -> None:
        """Name `mark` in its cells' tooltips."""
        self._model.mark_texts[mark] = text

    def set_editable_columns(self, columns: list[int]) -> None:
        self._model.editable_columns = columns

    def set_multiple_selection(self, *, is_multiple: bool) -> None:
        self.setSelectionMode(
            QAbstractItemView.SelectionMode.MultiSelection
            if is_multiple
            else QAbstractItemView.SelectionMode.SingleSelection
        )

    def selected_rows(self) -> list[int]:
        return sorted(index.row() for index in self.selectionModel().selectedRows())

    def set_selected_rows(self, rows: list[int]) -> None:
        self._is_setting = True
        try:
            selection = QItemSelection()
            count = self._model.rowCount()
            # a range for each run of rows that follow each other, rather than one per row:
            # Qt compares each range with the others
            for first, last in _runs(sorted({row for row in rows if 0 <= row < count})):
                selection.select(self._model.index(first, 0), self._model.index(last, 0))
            self.selectionModel().select(
                selection,
                QItemSelectionModel.SelectionFlag.ClearAndSelect
                | QItemSelectionModel.SelectionFlag.Rows,
            )
            if self.selectionMode() is QAbstractItemView.SelectionMode.SingleSelection and (
                not selection.isEmpty()
            ):
                # the keys go on from the row selected, as on Textual: new rows leave no
                # current row, and Enter would open nothing
                row = selection.first().top()
                column = max(self.currentIndex().column(), 0)
                self.selectionModel().setCurrentIndex(
                    self._model.index(row, column), QItemSelectionModel.SelectionFlag.NoUpdate
                )
        finally:
            self._is_setting = False

    def _emit_selected_rows_changed(
        self, selected: QItemSelection, deselected: QItemSelection
    ) -> None:
        if not self._is_setting:
            if self._is_toggling:
                adds = not selected.isEmpty()
                self.row_toggled.emit((selected if adds else deselected).first().top(), adds)
            self.selected_rows_changed.emit(self.selected_rows())


def _runs(rows: list[int]) -> list[tuple[int, int]]:
    """Get the first and the last row of each run of `rows`, in order, that follow each other."""
    runs: list[tuple[int, int]] = []
    for row in rows:
        if len(runs) > 0 and runs[-1][1] == row - 1:
            runs[-1] = (runs[-1][0], row)
        else:
            runs.append((row, row))
    return runs


def _is_held() -> bool:
    """Tell whether Ctrl or Shift is down: a click then only selects."""
    held = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
    return bool(QApplication.keyboardModifiers() & held)
