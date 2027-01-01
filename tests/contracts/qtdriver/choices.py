"""The radio groups, drop-down lists, check lists and trees, on Qt."""

from __future__ import annotations

from contextlib import contextmanager
from typing import TYPE_CHECKING, Optional

from qtpy.QtCore import QPoint, Qt
from qtpy.QtWidgets import (
    QComboBox,
    QRadioButton,
    QTreeWidget,
    QTreeWidgetItem,
)

from composeui.qtcore.widgets.qchecklist import QCheckList, QMultiComboBox
from composeui.qtcore.widgets.qsearchtree import QSearchTree
from composeui.qtcore.widgets.qvaluecombobox import QValueComboBox, _SearchPopup
from tests.contracts.qtdriver.base import QtBase, _drawn, _widget

if TYPE_CHECKING:
    from collections.abc import Generator

    from composeui.core.view import View


class QtChoices(QtBase):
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
            (button,) = [b for b in field.findChildren(QRadioButton) if _drawn(b.text()) == label]
            self._qtbot.mouseClick(button, Qt.MouseButton.LeftButton)

    def chosen(self, view: View) -> Optional[str]:
        field = _widget(view)
        if isinstance(field, QComboBox):
            return None if field.currentIndex() == -1 else field.currentText()
        checked = [_drawn(b.text()) for b in field.findChildren(QRadioButton) if b.isChecked()]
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
        with self._shown_list(view) as check_list:
            (box,) = [box for box in check_list.boxes if _drawn(box.text()) == label]
            # on its row, past its text, which checks it too
            place = QPoint(box.width() - 4, box.height() // 2)
            self._qtbot.mouseClick(box, Qt.MouseButton.LeftButton, pos=place)

    async def check_all(self, view: View) -> None:
        with self._shown_list(view) as check_list:
            box = check_list.check_all
            place = QPoint(box.height() // 2, box.height() // 2)
            self._qtbot.mouseClick(box, Qt.MouseButton.LeftButton, pos=place)

    @contextmanager
    def _shown_list(self, view: View) -> Generator[QCheckList]:
        """Get the list of `view`: a drop-down one's is open during the block."""
        field = _widget(view)
        menu = field.menu() if isinstance(field, QMultiComboBox) else None
        if menu is not None:
            menu.popup(field.mapToGlobal(field.rect().bottomLeft()))  # as a click does
            self._qtbot.waitUntil(menu.isVisible)
        yield _check_list(view)
        if menu is not None:
            menu.close()

    def checks(self, view: View) -> list[tuple[str, bool]]:
        return [(_drawn(box.text()), box.isChecked()) for box in _check_list(view).boxes]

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

    def _open_search(self, field: QValueComboBox[object]) -> _SearchPopup:
        """Open the list with a search of `field` by a click, unless it's open."""
        popup = field.search_popup
        assert popup is not None
        if not popup.isVisible():
            self._qtbot.mouseClick(field, Qt.MouseButton.LeftButton)
            self._qtbot.waitUntil(popup.isVisible)
        return popup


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
