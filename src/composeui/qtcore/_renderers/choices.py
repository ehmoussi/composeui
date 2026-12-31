"""Qt renderers for choices and trees."""

from __future__ import annotations

import functools
from typing import TYPE_CHECKING, Any, ClassVar, Generic, TypeVar, cast

from qtpy.QtCore import QItemSelectionModel, QModelIndex, QSignalBlocker, Qt
from qtpy.QtGui import QIcon
from qtpy.QtWidgets import QHeaderView, QTreeWidget, QTreeWidgetItem, QWidget
from typing_extensions import Protocol, assert_never, override

from composeui.core._views.base import emit_if_made
from composeui.core._views.choices import walk_tree
from composeui.core.renderer import ViewLike
from composeui.core.view import NodeMark, Orientation, TreeView
from composeui.qtcore._renderers.containers import _cap_part
from composeui.qtcore.qtrenderer import QtWidgetRenderer
from composeui.qtcore.widgets.qchecklist import QCheckList, QMultiComboBox
from composeui.qtcore.widgets.qmarkicon import QMarkAnimation, mark_icon, running_frame
from composeui.qtcore.widgets.qplaintext import plain_title, plain_tool_tip
from composeui.qtcore.widgets.qradiogroup import QRadioGroup
from composeui.qtcore.widgets.qsearchtree import QSearchTree
from composeui.qtcore.widgets.qvaluecombobox import QValueComboBox

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping

    from composeui.core._views.choices import ChoicesShown, OptionsShown, TreeFound
    from composeui.core.signal import Signal
    from composeui.core.view import TreeNode, TreePath, View


TValue = TypeVar("TValue")


class ValuesViewLike(ViewLike, Protocol, Generic[TValue]):
    value: TValue | None
    values: dict[str, TValue]
    value_changed: Signal[TValue | None]


def _is_vertical(orientation: Orientation) -> bool:
    if orientation is Orientation.HORIZONTAL:
        return False
    if orientation is Orientation.VERTICAL:
        return True
    assert_never(orientation)


class RadioGroupViewLike(ValuesViewLike[TValue], Protocol):
    orientation: Orientation


class QtRadioGroupRenderer(
    QtWidgetRenderer[RadioGroupViewLike[TValue], QRadioGroup], Generic[TValue]
):
    _invalid_style = "QRadioButton {{ color: {text}; }}"

    def __init__(self, view: RadioGroupViewLike[TValue]) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "value": self._refresh_value,
                "values": self._refresh_values,
                "orientation": self._refresh_orientation,
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = QRadioGroup(self._view.values)
            self._connect(self._rendered_object.value_changed, self._update_value)
            self.refresh()

    @staticmethod
    def _refresh_value(
        _view: RadioGroupViewLike[TValue], rendered_object: QRadioGroup, value: Any
    ) -> None:
        rendered_object.set_value(value)

    @staticmethod
    def _refresh_values(
        view: RadioGroupViewLike[TValue], rendered_object: QRadioGroup, values: dict[str, Any]
    ) -> None:
        # rebuilding leaves nothing checked, even if `view.value` didn't itself change
        # (and so wouldn't otherwise trigger its own refresh) - reapply it explicitly
        rendered_object.set_values(values)
        rendered_object.set_value(view.value)

    @staticmethod
    def _refresh_orientation(
        _view: RadioGroupViewLike[TValue], rendered_object: QRadioGroup, value: Orientation
    ) -> None:
        rendered_object.set_vertical(_is_vertical(value))

    def _update_value(self, value: TValue | None) -> None:
        before = self._view.value
        with self.stop_refresh():
            self._view.value = value
        if self._view.value != before:  # else the field's converter took it back
            self._view.value_changed.call_callbacks(self._view.value)


class ComboBoxViewLike(ValuesViewLike[TValue], Protocol):
    has_search: bool
    search: str
    search_text: str

    @property
    def shown(self) -> OptionsShown: ...

    def shown_once(self, name: str, value: Any) -> OptionsShown: ...


class QtComboBoxRenderer(
    QtWidgetRenderer[ComboBoxViewLike[TValue], QValueComboBox[TValue]], Generic[TValue]
):
    _invalid_style = "QComboBox {{ border: 1px solid {error}; }}"

    def __init__(self, view: ComboBoxViewLike[TValue]) -> None:
        super().__init__(view)
        self._is_search_connected = False
        self._refresh_dispatcher.update(
            {
                "value": self._refresh_value,
                "values": self._shown_refresher("values"),
                "has_search": self._refresh_has_search,
                "search": self._shown_refresher("search"),
                "max_shown": self._shown_refresher("max_shown"),
                "search_text": self._refresh_search_text,
                "more_text": self._shown_refresher("more_text"),
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = QValueComboBox(self._view.values)
            self._connect(self._rendered_object.current_value_changed, self._update_value)
            self.refresh()

    @staticmethod
    def _refresh_value(
        _view: ComboBoxViewLike[TValue], rendered_object: QValueComboBox[TValue], value: TValue
    ) -> None:
        rendered_object.set_current_value(value)

    @staticmethod
    def _show(widget: QValueComboBox[TValue], shown: OptionsShown) -> None:
        widget.show_choices([label for _key, label in shown.options], shown.more)

    def _shown_refresher(
        self, name: str
    ) -> Callable[[ComboBoxViewLike[TValue], QValueComboBox[TValue], Any], None]:
        def refresh(
            view: ComboBoxViewLike[TValue], widget: QValueComboBox[TValue], value: Any
        ) -> None:
            if name == "values":
                widget.set_values(value)
                widget.set_current_value(view.value)
            elif name == "search":
                widget.set_search(value)
            self._show(widget, view.shown_once(name, value))

        return refresh

    def _refresh_has_search(
        self, view: ComboBoxViewLike[TValue], widget: QValueComboBox[TValue], value: bool
    ) -> None:
        if value and not self._is_search_connected:
            # only a list with a search: each slot takes time to make, and most have none
            self._connect(widget.searched, self._search)
            self._connect(widget.opened, self._opened)
            self._is_search_connected = True
        widget.set_has_search(has_search=value)
        widget.set_search(view.search)
        widget.set_search_text(view.search_text)
        self._show(widget, view.shown_once("has_search", value))

    @staticmethod
    def _refresh_search_text(
        _view: ComboBoxViewLike[TValue], widget: QValueComboBox[TValue], value: str
    ) -> None:
        widget.set_search_text(value)

    def _update_value(self, value: TValue | None) -> None:
        before = self._view.value
        with self.stop_refresh():
            self._view.value = value
        if self._view.value != before:  # else the field's converter took it back
            self._view.value_changed.call_callbacks(self._view.value)

    def _search(self, text: str) -> None:
        with self.stop_refresh():
            self._view.search = text
        self._show(cast("QValueComboBox[TValue]", self._rendered_object), self._view.shown)

    def _opened(self) -> None:
        emit_if_made(cast("View", self._view), "opened")


class MultiValuesViewLike(ViewLike, Protocol):
    selected: list[Any]
    has_search: bool
    search: str
    has_check_all: bool
    check_all_text: str
    search_text: str
    selected_changed: Signal[list[Any]]

    @property
    def shown(self) -> ChoicesShown: ...

    def shown_once(self, name: str, value: Any) -> ChoicesShown: ...

    def select_keys(self, keys: Mapping[str, bool]) -> bool: ...

    def check_all(self, *, is_checked: bool) -> bool: ...


TChoicesWidget = TypeVar("TChoicesWidget", bound=QWidget)


class _QtChoicesRenderer(
    QtWidgetRenderer[MultiValuesViewLike, TChoicesWidget], Generic[TChoicesWidget]
):
    """A choice of several values: a `QCheckList`, alone or in a drop-down list."""

    #: the attributes that change what `_show` shows
    _shown_attributes: ClassVar[tuple[str, ...]] = (
        "values",
        "selected",
        "search",
        "check_all_text",
    )

    def __init__(self, view: MultiValuesViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                **{name: self._shown_refresher(name) for name in self._shown_attributes},
                "has_search": self._refresh_has_search,
                "has_check_all": self._refresh_has_check_all,
                "search_text": self._refresh_search_text,
            }
        )

    @staticmethod
    def _check_list(widget: TChoicesWidget) -> QCheckList:
        return cast("QCheckList", widget)

    def _make_widget(self) -> TChoicesWidget:
        return cast("TChoicesWidget", QCheckList())

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = self._make_widget()
            check_list = self._check_list(self._rendered_object)
            self._connect(check_list.toggled, self._toggle)
            self._connect(check_list.all_clicked, self._check_all)
            self._connect(check_list.searched, self._search)
            self.refresh()

    def _show(self, widget: TChoicesWidget, shown: ChoicesShown) -> None:
        self._check_list(widget).show_choices(shown)

    def _shown_refresher(
        self, name: str
    ) -> Callable[[MultiValuesViewLike, TChoicesWidget, Any], None]:
        def refresh(view: MultiValuesViewLike, widget: TChoicesWidget, value: Any) -> None:
            if name == "search":
                self._check_list(widget).set_search(value)
            elif name == "check_all_text":
                self._check_list(widget).check_all.setText(plain_title(value))
            self._show(widget, view.shown_once(name, value))

        return refresh

    def _refresh_has_search(
        self, _view: MultiValuesViewLike, widget: TChoicesWidget, value: bool
    ) -> None:
        self._check_list(widget).search_field.setVisible(value)

    def _refresh_has_check_all(
        self, _view: MultiValuesViewLike, widget: TChoicesWidget, value: bool
    ) -> None:
        self._check_list(widget).check_all.setVisible(value)

    def _refresh_search_text(
        self, _view: MultiValuesViewLike, widget: TChoicesWidget, value: str
    ) -> None:
        self._check_list(widget).search_field.setPlaceholderText(value)

    def _after_user_change(self, *, is_changed: bool) -> None:
        """Show the view as the user left it, and tell if the choice changed."""
        # only the widget's own signals call it
        self._show(cast("TChoicesWidget", self._rendered_object), self._view.shown)
        if is_changed:
            self._view.selected_changed.emit(self._view.selected)

    def _toggle(self, key: str, is_checked: bool) -> None:
        with self.stop_refresh():
            is_changed = self._view.select_keys({key: is_checked})
        self._after_user_change(is_changed=is_changed)

    def _check_all(self, is_checked: bool) -> None:
        # the box's state as the user saw it change, partly checked to checked
        with self.stop_refresh():
            is_changed = self._view.check_all(is_checked=is_checked)
        self._after_user_change(is_changed=is_changed)

    def _search(self, text: str) -> None:
        with self.stop_refresh():
            self._view.search = text
        self._after_user_change(is_changed=False)


class QtCheckListRenderer(_QtChoicesRenderer[QCheckList]):
    """A list of check boxes, with a search field and a check-all box."""

    _invalid_style = "QListWidget {{ border: 1px solid {error}; }}"

    def __init__(self, view: MultiValuesViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher["orientation"] = self._refresh_orientation

    @staticmethod
    def _refresh_orientation(
        _view: MultiValuesViewLike, widget: QCheckList, value: Orientation
    ) -> None:
        widget.set_vertical(_is_vertical(value))


class QtMultiComboBoxRenderer(_QtChoicesRenderer[QMultiComboBox]):
    """A drop-down list of check boxes: a button showing the choice, its menu the list."""

    _invalid_style = "QPushButton {{ border: 1px solid {error}; }}"
    _shown_attributes = (*_QtChoicesRenderer._shown_attributes, "empty_text", "count_text")  # noqa: SLF001 (the base renderer's attributes)

    @override
    @staticmethod
    def _check_list(widget: QMultiComboBox) -> QCheckList:
        return widget.check_list

    @override
    def _make_widget(self) -> QMultiComboBox:
        return QMultiComboBox()

    @override
    def _show(self, widget: QMultiComboBox, shown: ChoicesShown) -> None:
        widget.check_list.show_choices(shown)
        widget.setText(plain_title(shown.summary))


class QtTreeRenderer(QtWidgetRenderer[TreeView, QSearchTree]):
    """A tree widget without a header, each item holding its node's path, under a search.

    Its first column shows a node's icon and label, its second the node's mark, hidden
    while no node has one. The user selects one item at most: a Ctrl+click deselecting
    it selects it again, as the view always keeps the node the user selected. The search
    hides the items it doesn't find, and expands those above the ones it finds, which a
    collapse expands again. The tree is a child of the rendered widget, whose
    signals alone a refresh blocks: the methods that change the tree block its own.
    """

    def __init__(self, view: TreeView) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "nodes": self._refresh_nodes,
                "expanded": self._refresh_expanded,
                "selected": self._refresh_selected,
                "has_search": self._refresh_has_search,
                "search": self._refresh_search,
                "search_text": self._refresh_search_text,
                "clear_search_text": self._refresh_clear_search_text,
                "no_match_text": self._refresh_no_match_text,
                "max_height": lambda _view, widget, value: _cap_part(widget, widget.tree, value),
                "done_text": functools.partial(self._refresh_mark_text, NodeMark.DONE),
                "warning_text": functools.partial(self._refresh_mark_text, NodeMark.WARNING),
                "error_text": functools.partial(self._refresh_mark_text, NodeMark.ERROR),
                "running_text": functools.partial(self._refresh_mark_text, NodeMark.RUNNING),
                "queued_text": functools.partial(self._refresh_mark_text, NodeMark.QUEUED),
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = QSearchTree()
            tree = self._rendered_object.tree
            tree.setHeaderHidden(True)
            tree.setColumnCount(2)
            header = tree.header()
            assert header is not None
            # the marks as narrow as their icon, at the right
            header.setStretchLastSection(False)
            header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
            header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
            tree.setSelectionMode(QTreeWidget.SelectionMode.SingleSelection)
            QMarkAnimation(tree)
            self._connect(tree.itemSelectionChanged, self._update_selected)
            self._connect(tree.itemExpanded, self._expand)
            self._connect(tree.itemCollapsed, self._collapse)
            self._connect(self._rendered_object.search.search_edited, self._update_search)
            self.refresh()

    @classmethod
    def _refresh_nodes(cls, view: TreeView, widget: QSearchTree, value: list[TreeNode]) -> None:
        tree = widget.tree
        with QSignalBlocker(tree):
            tree.clear()
        running: list[QTreeWidgetItem] = []

        def add(
            parent: QTreeWidget | QTreeWidgetItem, nodes: Iterable[TreeNode], path: TreePath
        ) -> None:
            for node in nodes:
                item = QTreeWidgetItem(parent, [node.label])
                item.setData(0, Qt.ItemDataRole.UserRole, [*path, node.key])
                if node.icon is not None:
                    item.setIcon(0, QIcon(node.icon))
                font = item.font(0)
                font.setBold(node.is_bold)
                font.setUnderline(node.is_underlined)
                item.setFont(0, font)
                if node.mark is not None:
                    item.setIcon(1, mark_icon(node.mark))
                    item.setToolTip(1, plain_tool_tip(view.mark_text(node.mark)))
                    _name_mark(item, view.mark_text(node.mark))
                    if node.mark is NodeMark.RUNNING:
                        running.append(item)
                add(item, node.children, (*path, node.key))

        add(tree, value, ())
        animation = tree.findChild(QMarkAnimation)
        assert animation is not None
        turn = functools.partial(_turn_running_marks, running)
        animation.set_running(turn if running else None)
        tree.setColumnHidden(1, all(node.mark is None for _, node in walk_tree(value)))
        # the view's, already kept to those still in the nodes
        cls._show_found(widget, view.expanded, view.found_once("nodes", value))
        cls._refresh_selected(view, widget, view.selected)

    @classmethod
    def _refresh_expanded(cls, view: TreeView, widget: QSearchTree, value: list[TreePath]) -> None:
        cls._show_found(widget, value, view.found)

    @staticmethod
    def _show_found(widget: QSearchTree, expanded: list[TreePath], found: TreeFound | None) -> None:
        """Show the items that the search finds, if any, and expand them as it says."""
        tree = widget.tree
        is_expanded = set(expanded)
        with QSignalBlocker(tree):
            for path, item in _tree_items(tree):
                is_opened = found is not None and path in found.opened
                item.setHidden(found is not None and path not in found.shown)
                item.setExpanded(is_opened or path in is_expanded)
            current, selection = tree.currentIndex(), tree.selectionModel()
            assert selection is not None
            selected = selection.selectedIndexes()
            if current.isValid():
                if tree.isRowHidden(current.row(), current.parent()):
                    # no current item, the selection kept: the arrow keys start from the
                    # first item shown, not from the hidden one
                    selection.setCurrentIndex(
                        QModelIndex(), QItemSelectionModel.SelectionFlag.NoUpdate
                    )
            elif len(selected) > 0:
                # back on the item selected once it shows again
                selection.setCurrentIndex(selected[0], QItemSelectionModel.SelectionFlag.NoUpdate)
        widget.no_match.setHidden(found is None or len(found.shown) > 0)

    @staticmethod
    def _refresh_selected(_view: TreeView, widget: QSearchTree, value: TreePath | None) -> None:
        tree = widget.tree
        with QSignalBlocker(tree):
            tree.clearSelection()
            for path, item in _tree_items(tree):
                if path == value:
                    tree.setCurrentItem(item)
                    item.setSelected(True)

    @classmethod
    def _refresh_has_search(cls, view: TreeView, widget: QSearchTree, value: bool) -> None:
        widget.search.setHidden(not value)
        if not value:
            widget.search.set_search(view.search)  # not a text typed that waits for its delay
        cls._show_found(widget, view.expanded, view.found_once("has_search", value))

    @classmethod
    def _refresh_search(cls, view: TreeView, widget: QSearchTree, value: str) -> None:
        widget.search.set_search(value)
        cls._show_found(widget, view.expanded, view.found_once("search", value))

    @staticmethod
    def _refresh_search_text(_view: TreeView, widget: QSearchTree, value: str) -> None:
        widget.search.setPlaceholderText(value)
        widget.search.setAccessibleName(value)

    @staticmethod
    def _refresh_clear_search_text(_view: TreeView, widget: QSearchTree, value: str) -> None:
        widget.search.set_clear_text(value)

    @staticmethod
    def _refresh_no_match_text(_view: TreeView, widget: QSearchTree, value: str) -> None:
        widget.no_match.setText(value)

    @staticmethod
    def _refresh_mark_text(mark: NodeMark, view: TreeView, widget: QSearchTree, value: str) -> None:
        for path, item in _tree_items(widget.tree):
            if view.node(path).mark is mark:
                item.setToolTip(1, plain_tool_tip(value))
                _name_mark(item, value)

    def _update_selected(self) -> None:
        assert self._rendered_object is not None
        selected = self._rendered_object.tree.selectedItems()
        if len(selected) == 0:
            self.refresh_attribute("selected", self._view.selected)
            return
        path = _tree_path(selected[0])
        if path == self._view.selected:
            # Qt reports a change only: kept against a second `selection_changed`
            return  # pragma: no cover
        with self.stop_refresh():
            self._view.selected = path
        self._view.selection_changed.emit(path)

    def _expand(self, item: QTreeWidgetItem) -> None:
        self._update_expanded(item, is_expanded=True)

    def _collapse(self, item: QTreeWidgetItem) -> None:
        self._update_expanded(item, is_expanded=False)

    def _update_expanded(self, item: QTreeWidgetItem, *, is_expanded: bool) -> None:
        path = _tree_path(item)
        found = self._view.found
        if found is not None and path in found.opened:
            # the search shows what it finds: expanded again
            self.refresh_attribute("expanded", self._view.expanded)
            return
        with self.stop_refresh():
            self._view.expanded = self._view.expanded_with(path, is_expanded=is_expanded)
        self._view.toggled.emit(path, is_expanded)

    def _update_search(self, text: str) -> None:
        with self.stop_refresh():
            self._view.search = text
        # the nodes it finds, the field holding it already
        self.refresh_attribute("search", text)


def _tree_path(item: QTreeWidgetItem) -> TreePath:
    return tuple(item.data(0, Qt.ItemDataRole.UserRole))


def _name_mark(item: QTreeWidgetItem, name: str) -> None:
    """Have a screen reader read a node's label, then its mark's name."""
    item.setData(0, Qt.ItemDataRole.AccessibleTextRole, f"{item.text(0)}, {name}")


def _turn_running_marks(items: list[QTreeWidgetItem]) -> None:
    """Turn the running marks of `items`: Qt paints only those in sight."""
    icon = mark_icon(NodeMark.RUNNING, running_frame())
    for item in items:
        item.setIcon(1, icon)


def _tree_items(tree: QTreeWidget) -> list[tuple[TreePath, QTreeWidgetItem]]:
    """Get the tree's items with their nodes' paths, depth first."""
    items: list[tuple[TreePath, QTreeWidgetItem]] = []

    def add(item: QTreeWidgetItem) -> None:
        items.append((_tree_path(item), item))
        for index in range(item.childCount()):
            child = item.child(index)
            assert child is not None
            add(child)

    for index in range(tree.topLevelItemCount()):
        item = tree.topLevelItem(index)
        assert item is not None
        add(item)
    return items
