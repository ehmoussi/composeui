"""The Qt driver: keys and clicks on the real widgets, in an active window."""

from __future__ import annotations

import html
import re
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Literal, Optional, TypeVar

from qtpy.QtCore import QCoreApplication, QPoint, Qt
from qtpy.QtGui import QBrush, QColor, QContextMenuEvent
from qtpy.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QApplication,
    QComboBox,
    QLabel,
    QLineEdit,
    QMenu,
    QPlainTextEdit,
    QProgressBar,
    QRadioButton,
    QStatusBar,
    QTableView,
    QToolBar,
    QTreeWidget,
    QTreeWidgetItem,
    QWidget,
)

from composeui.core.application import _add_reference_to_signals
from composeui.core.registry import RendererType
from composeui.core.renderer import RendererContainer
from composeui.qtcore._renderers.actions import QtActionRenderer
from composeui.qtcore._renderers.navigation import QtRouterRenderer
from composeui.qtcore.qtrenderer import QtWidgetRenderer
from composeui.qtcore.widgets.qchecklist import QCheckList, QMultiComboBox
from composeui.qtcore.widgets.qconsole import QSearchField
from composeui.qtcore.widgets.qdatefield import QDateField, QDateRangeField
from composeui.qtcore.widgets.qfiltertable import QFilterTable
from composeui.qtcore.widgets.qformdialog import QFormDialog
from composeui.qtcore.widgets.qformlabel import QFormLabel
from composeui.qtcore.widgets.qpageentry import QPageEntry, QPageToolBar
from composeui.qtcore.widgets.qpagetrail import QPageCrumb, QPageTrail
from composeui.qtcore.widgets.qrangeslider import QRangeSlider
from composeui.qtcore.widgets.qsearchtree import QSearchTree
from composeui.qtcore.widgets.qsourcetable import QDataFilterTable
from composeui.qtcore.widgets.qtexteditor import QTextEditor
from composeui.qtcore.widgets.qvaluecombobox import QValueComboBox, _SearchPopup
from composeui.qtcore.widgets.qvalueslider import QValueSlider
from tests.contracts.support import main_rows
from tests.qtcore.support import _widget

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Callable

    from pytestqt.qtbot import QtBot

    from composeui.core.view import MainView, Router, View

TWidget = TypeVar("TWidget", bound=QWidget)


class QtDriver:
    def __init__(self, qtbot: QtBot) -> None:
        self._qtbot = qtbot
        self._window: Optional[QWidget] = None
        self._main_view: Optional[MainView] = None
        self._step_menu: Optional[QMenu] = None

    @asynccontextmanager
    async def open(self, main_view: MainView) -> AsyncGenerator[None, None]:
        _add_reference_to_signals(main_view, None)  # as an app does
        main_view.render(RendererType.QT)
        self._main_view = main_view
        self._window = window = _widget(main_view)
        self._qtbot.addWidget(window)
        window.show()
        # active, for a field to take the focus and lose it
        with self._qtbot.waitActive(window):
            window.activateWindow()
        yield

    @asynccontextmanager
    async def by_code(self) -> AsyncGenerator[None, None]:
        yield
        QCoreApplication.processEvents()

    async def wait_until(self, condition: Callable[[], bool]) -> None:
        self._qtbot.waitUntil(condition, timeout=10_000)

    async def type(self, view: View, text: str, *, part: int = 0) -> None:
        box = self._focus(_text_boxes(view)[part])
        box.selectAll()
        if text == "":
            self._qtbot.keyClick(box, Qt.Key.Key_Backspace)
        for index, line in enumerate(text.split("\n")):
            if index > 0:
                self._qtbot.keyClick(box, Qt.Key.Key_Return)
            self._qtbot.keyClicks(box, line)

    async def visit(self, view: View) -> None:
        self._focus(_text_boxes(view)[0])

    async def enter(self, view: View) -> None:
        self._qtbot.keyClick(_text_boxes(view)[0], Qt.Key.Key_Return)

    async def leave(self, view: View) -> None:
        box = next(box for box in _text_boxes(view) if box.hasFocus())
        # a text area's Tab too goes to the next field; a text editor's indents, Escape leaves
        # a read-only one's Tab leaves, as it types nothing
        is_indenting = isinstance(box, QTextEditor) and not box.isReadOnly()
        key = Qt.Key.Key_Escape if is_indenting else Qt.Key.Key_Tab
        self._qtbot.keyClick(box, key)
        assert not box.hasFocus()

    def shown_text(self, view: View, *, part: int = 0) -> str:
        box = _text_boxes(view)[part]
        return box.toPlainText() if isinstance(box, QPlainTextEdit) else box.text()

    def edits(self, text: str) -> list[str]:
        return [text[:end] for end in range(1, len(text) + 1)]  # a report per key

    async def toggle(self, view: View) -> None:
        button = _button(view)
        button.setFocus()
        self._qtbot.waitUntil(button.hasFocus)
        self._qtbot.keyClick(button, Qt.Key.Key_Space)

    def is_checked(self, view: View) -> bool:
        return _button(view).isChecked()

    async def slide(self, view: View, end: Literal["start", "end"]) -> None:
        slider = _slider(view)
        slider.setFocus()
        self._qtbot.waitUntil(slider.hasFocus)
        self._qtbot.keyClick(slider, Qt.Key.Key_Home if end == "start" else Qt.Key.Key_End)

    def slider_text(self, view: View) -> str:
        return _slider(view).shown_text()

    def status_message(self, view: View) -> str:
        bar = _widget(view)
        assert isinstance(bar, QStatusBar)
        return bar.currentMessage()

    def status_zones(self, view: MainView) -> list[str]:
        bar = _widget(view.status_bar)
        zones = [
            (label.x(), label.text()) for label in bar.findChildren(QLabel) if label.isVisible()
        ]
        zones += [
            (progress.x(), str(progress.value()))
            for progress in bar.findChildren(QProgressBar)
            if progress.isVisible()
        ]
        return [shown for _x, shown in sorted(zones)]

    def log_text(self, view: View) -> str:
        return _label(view).text()

    async def pick(self, view: View, label: str) -> None:
        field = _widget(view)
        if isinstance(field, QValueComboBox) and field.search_popup is not None:
            choices = self._open_search(field).choices
            (item,) = choices.findItems(label, Qt.MatchFlag.MatchExactly)
            center = choices.visualItemRect(item).center()
            self._qtbot.mouseClick(choices.viewport(), Qt.MouseButton.LeftButton, pos=center)
        elif isinstance(field, QComboBox):
            # by the arrow keys from the choice shown, its list closed
            moves = field.findText(label) - field.currentIndex()
            key = Qt.Key.Key_Down if moves > 0 else Qt.Key.Key_Up
            box = self._focus(field)
            for _ in range(abs(moves)):
                self._qtbot.keyClick(box, key)
        else:
            (button,) = [b for b in field.findChildren(QRadioButton) if b.text() == label]
            self._qtbot.mouseClick(button, Qt.MouseButton.LeftButton)

    def chosen(self, view: View) -> Optional[str]:
        field = _widget(view)
        if isinstance(field, QComboBox):
            return None if field.currentIndex() == -1 else field.currentText()
        checked = [b.text() for b in field.findChildren(QRadioButton) if b.isChecked()]
        assert len(checked) <= 1
        return checked[0] if checked else None

    async def search(self, view: View, text: str) -> None:
        field = _widget(view)
        if isinstance(field, QSearchTree):
            self._focus(field.search).selectAll()
            if text == "":
                self._qtbot.keyClick(field.search, Qt.Key.Key_Backspace)
            self._qtbot.keyClicks(field.search, text)
            self._qtbot.keyClick(field.search, Qt.Key.Key_Return)
            return
        search_field = self._focus(
            self._open_search(field).search_field
            if isinstance(field, QValueComboBox)
            else _check_list(view).search_field
        )
        search_field.selectAll()
        if text == "":
            self._qtbot.keyClick(search_field, Qt.Key.Key_Backspace)
        self._qtbot.keyClicks(search_field, text)

    async def check(self, view: View, label: str) -> None:
        field = _widget(view)
        menu = field.menu() if isinstance(field, QMultiComboBox) else None
        if menu is not None:
            menu.popup(field.mapToGlobal(field.rect().bottomLeft()))  # as a click does
            self._qtbot.waitUntil(menu.isVisible)
        (box,) = [box for box in _check_list(view).boxes if box.text() == label]
        # on its row, past its text, which checks it too
        self._qtbot.mouseClick(
            box, Qt.MouseButton.LeftButton, pos=QPoint(box.width() - 4, box.height() // 2)
        )
        if menu is not None:
            menu.close()

    def checks(self, view: View) -> list[tuple[str, bool]]:
        return [(box.text(), box.isChecked()) for box in _check_list(view).boxes]

    async def open_list(self, view: View) -> None:
        field = _widget(view)
        assert isinstance(field, QValueComboBox)
        self._open_search(field)

    def listed(self, view: View) -> list[str]:
        field = _widget(view)
        assert isinstance(field, QValueComboBox)
        assert field.search_popup is not None
        choices = field.search_popup.choices
        return [choices.item(row).text() for row in range(choices.count())]

    def check_all_state(self, view: View) -> Optional[bool]:
        return _CHECK_STATES[_check_list(view).check_all.checkState()]

    async def select_node(self, view: View, labels: tuple[str, ...]) -> None:
        tree = _tree(view)
        center = tree.visualItemRect(_tree_item(tree, labels)).center()
        self._qtbot.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton, pos=center)

    async def toggle_node(self, view: View, labels: tuple[str, ...]) -> None:
        tree = _tree(view)
        rect = tree.visualItemRect(_tree_item(tree, labels))
        # its arrow, in the indentation before it
        arrow = QPoint(rect.left() - tree.indentation() // 2, rect.center().y())
        self._qtbot.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton, pos=arrow)

    def selected_node(self, view: View) -> Optional[tuple[str, ...]]:
        selected = [_labels(item) for item in _tree(view).selectedItems()]
        assert len(selected) <= 1
        return selected[0] if selected else None

    def expanded_nodes(self, view: View) -> list[tuple[str, ...]]:
        return [
            _labels(item)
            for item in _tree_items(_tree(view))
            if item.isExpanded() and not item.isHidden()
        ]

    def shown_nodes(self, view: View) -> list[tuple[str, ...]]:
        return [_labels(item) for item in _tree_items(_tree(view)) if _is_shown(item)]

    def tree_note(self, view: View) -> Optional[str]:
        note = _search_tree(view).no_match
        return None if note.isHidden() else note.text()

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

    async def click_link(self, view: View) -> None:
        label = _label(view)
        # on its text, the link: the label's start
        self._qtbot.mouseClick(label, Qt.MouseButton.LeftButton, pos=QPoint(2, label.height() // 2))

    def crumbs(self, view: View) -> list[tuple[str, bool]]:
        parts = _label(view).text().split(" \u203a ")
        links = [re.fullmatch(r'<a href="\d+">(.*)</a>', part) for part in parts]
        return [
            (html.unescape(part if link is None else link.group(1)), link is not None)
            for part, link in zip(parts, links)
        ]

    async def click_crumb(self, view: View, text: str) -> None:
        links = [crumb for crumb, is_link in self.crumbs(view) if is_link]
        label = self._focus(_label(view))
        # Tab moves from link to link in the label, Enter follows the one it's on
        for _ in range(links.index(text) + 1):
            self._qtbot.keyClick(label, Qt.Key.Key_Tab)
        self._qtbot.keyClick(label, Qt.Key.Key_Return)

    def page_entries(self, router: Router) -> list[str]:
        renderer = router.renderer
        assert isinstance(renderer, QtRouterRenderer)
        holder = renderer.entries
        assert holder is not None
        widgets: list[Optional[QWidget]]
        if isinstance(holder, QPageToolBar):
            widgets = [_page_entry(page.action) for page in router.pages]
        else:
            layout = holder.layout()
            assert layout is not None
            items = (layout.itemAt(index) for index in range(layout.count()))
            widgets = [item.widget() for item in items if item is not None]
        entries: list[str] = []
        for widget in widgets:
            if widget is None or not widget.isVisibleTo(holder):
                continue
            if isinstance(widget, QPageEntry):
                entries.append(_entry_text(widget))
            else:
                assert isinstance(widget, QLabel)
                entries.append(f"[{widget.text()}]")
        return entries

    async def click_page_entry(self, router: Router, title: str) -> None:
        (page,) = [page for page in router.pages if page.title == title]
        self._qtbot.mouseClick(_page_entry(page.action).button, Qt.MouseButton.LeftButton)

    def inner_rows(self) -> list[list[str]]:
        assert self._window is not None
        QCoreApplication.processEvents()  # the window places a row docked just now
        rows: list[tuple[int, list[str]]] = []
        for bar in self._window.findChildren(QToolBar):
            if not bar.isVisible():
                continue
            if isinstance(bar, QPageToolBar):
                texts = [_entry_text(entry) for entry in bar.findChildren(QPageEntry)]
            else:
                texts = [
                    crumb.text() + ("" if crumb.list_menu is None else " ▾")
                    for crumb in _steps(bar)
                ]
            rows.append((bar.y(), texts))
        return [texts for _, texts in sorted(rows)][main_rows(self._main_view) :]

    def step_separators(self) -> int:
        assert self._window is not None
        (trail,) = self._window.findChildren(QPageTrail)
        return sum(label.isVisible() for label in trail.findChildren(QLabel))

    async def click_step(self, title: str) -> list[str]:
        assert self._window is not None
        (crumb,) = [
            crumb
            for bar in self._window.findChildren(QPageTrail)
            for crumb in _steps(bar)
            if crumb.text() == title
        ]
        self._step_menu = menu = crumb.list_menu
        if menu is None:
            self._qtbot.mouseClick(crumb, Qt.MouseButton.LeftButton)
            return []
        # the click waits until its list closes: another list, as the user opens it
        menu.popup(crumb.mapToGlobal(crumb.rect().bottomLeft()))
        return [
            ("> " if action.isChecked() else "")
            + action.text().replace("\t", " ")
            + ("" if action.isEnabled() else " (off)")
            for action in menu.actions()
        ]

    async def pick_step_page(self, title: str) -> None:
        menu = self._step_menu
        assert menu is not None
        (action,) = [action for action in menu.actions() if action.text().split("\t")[0] == title]
        place = menu.actionGeometry(action).center()
        self._qtbot.mouseClick(menu, Qt.MouseButton.LeftButton, pos=place)
        self._qtbot.waitUntil(lambda: not menu.isVisible())

    def tooltip(self, view: View, *, part: Literal["field", "label", "log"] = "field") -> str:
        renderer = view.renderer
        if isinstance(renderer, RendererContainer):
            renderer = renderer.get_renderer(part)
        assert isinstance(renderer, QtWidgetRenderer)
        widget = renderer.qt_object  # an action's `QAction`, which its toolbar button shows
        assert widget is not None
        return str(widget.toolTip())

    def is_invalid(self, view: View) -> bool:
        widget = _widget(view)
        if isinstance(widget, (QDateField, QDateRangeField)):
            # the border of its text field, which a style can draw lower than the button beside it
            text_field = widget.findChild(QLineEdit)
            assert text_field is not None
            widget = text_field
        color = QColor("red").rgb()
        widget.repaint()
        image = widget.grab().toImage()
        return bool(image.pixelColor(image.width() // 3, 0).rgb() == color)

    def row_label(self, view: View) -> Optional[str]:
        renderer = view.renderer
        assert isinstance(renderer, RendererContainer)  # a form row's
        label = renderer.get_renderer("label")
        assert isinstance(label, QtWidgetRenderer)
        widget = label.qt_object
        assert isinstance(widget, QFormLabel)
        return None if widget.isHidden() else str(widget.text_label.text())

    def dialog_buttons(self, view: View) -> list[str]:
        dialog = _widget(view)
        assert isinstance(dialog, QFormDialog)
        buttons = (dialog.cancel_button, dialog.ok_button)
        return [button.text() for button in buttons if button.isVisible()]

    async def press_escape(self, view: View) -> None:
        self._qtbot.keyClick(_widget(view), Qt.Key.Key_Escape)

    def _open_search(self, field: QValueComboBox[object]) -> _SearchPopup:
        """Open the list with a search of `field` by a click, unless it's open."""
        popup = field.search_popup
        assert popup is not None
        if not popup.isVisible():
            self._qtbot.mouseClick(field, Qt.MouseButton.LeftButton)
            self._qtbot.waitUntil(popup.isVisible)
        return popup

    def _focus(self, widget: TWidget) -> TWidget:
        # offscreen, a pop-up's activation can come once it's closed, and leaves it active
        window = widget.window()
        if QApplication.activeWindow() is not window:
            with self._qtbot.waitActive(window):
                window.activateWindow()
        widget.setFocus()
        self._qtbot.waitUntil(widget.hasFocus)
        return widget


def _entry_text(entry: QPageEntry) -> str:
    current = "> " if entry.button.isChecked() else ""
    return f"{current}{entry.button.text()} {entry.badge}".rstrip()


def _steps(trail: QToolBar) -> list[QPageCrumb]:
    """Get the titles that the breadcrumb shows, from left to right."""
    crumbs = [crumb for crumb in trail.findChildren(QPageCrumb) if crumb.isVisible()]
    return sorted(crumbs, key=lambda crumb: crumb.x())


def _page_entry(action: View) -> QPageEntry:
    renderer = action.renderer
    assert isinstance(renderer, QtActionRenderer)
    assert renderer.entry is not None
    return renderer.entry


def _shown_menu(view: View) -> Optional[QMenu]:
    """Find the row menu that `view`'s table shows, None while none shows."""
    shown = [menu for menu in _widget(view).findChildren(QMenu) if menu.isVisible()]
    return shown[0] if shown else None


def _text_boxes(view: View) -> list[QLineEdit | QPlainTextEdit]:
    """Find the boxes that the user types in, in order.

    The field, or its own: a spin box's, a date's, a date range's two; not a search's.
    """
    boxes = _boxes_in(_widget(view))
    assert boxes
    return boxes


def _boxes_in(widget: QWidget) -> list[QLineEdit | QPlainTextEdit]:
    if isinstance(widget, QSearchField):
        return []
    if isinstance(widget, (QLineEdit, QPlainTextEdit)):
        return [widget]
    children = widget.findChildren(QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly)
    # not a popup's, such as a calendar's year
    return [box for child in children if not child.isWindow() for box in _boxes_in(child)]


def _label(view: View) -> QLabel:
    label = _widget(view)
    assert isinstance(label, QLabel)
    return label


def _button(view: View) -> QAbstractButton:
    button = _widget(view)
    assert isinstance(button, QAbstractButton)
    return button


def _slider(view: View) -> QValueSlider | QRangeSlider:
    slider = _widget(view)
    assert isinstance(slider, (QValueSlider, QRangeSlider))
    return slider


_CHECK_STATES = {
    Qt.CheckState.Checked: True,
    Qt.CheckState.Unchecked: False,
    Qt.CheckState.PartiallyChecked: None,
}


def _check_list(view: View) -> QCheckList:
    """Find the list of `view`'s boxes: the field, or a drop-down list's."""
    field = _widget(view)
    if isinstance(field, QMultiComboBox):
        return field.check_list
    assert isinstance(field, QCheckList)
    return field


def _tree(view: View) -> QTreeWidget:
    return _search_tree(view).tree


def _search_tree(view: View) -> QSearchTree:
    widget = _widget(view)
    assert isinstance(widget, QSearchTree)
    return widget


def _tree_items(tree: QTreeWidget) -> list[QTreeWidgetItem]:
    """Get the tree's items, depth first."""
    items: list[QTreeWidgetItem] = []

    def add(item: Optional[QTreeWidgetItem]) -> None:
        assert item is not None
        items.append(item)
        for index in range(item.childCount()):
            add(item.child(index))

    for index in range(tree.topLevelItemCount()):
        add(tree.topLevelItem(index))
    return items


def _tree_item(tree: QTreeWidget, labels: tuple[str, ...]) -> QTreeWidgetItem:
    (item,) = [item for item in _tree_items(tree) if _labels(item) == labels]
    return item


def _is_shown(item: QTreeWidgetItem) -> bool:
    """Tell whether `item` shows: not hidden, under items not hidden and expanded."""
    parent = item.parent()
    if parent is None:
        return not item.isHidden()
    return not item.isHidden() and parent.isExpanded() and _is_shown(parent)


def _labels(item: QTreeWidgetItem) -> tuple[str, ...]:
    """Get the labels down to `item`, from its top-level item."""
    parent: Optional[QTreeWidgetItem] = item.parent()
    return (*(() if parent is None else _labels(parent)), item.text(0))
