"""Textual choices and trees."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar, Generic, TypeVar, cast

from textual.content import Content
from typing_extensions import Protocol, assert_never, override

from composeui.core._views.base import emit_if_made
from composeui.core.renderer import ViewLike
from composeui.core.view import Orientation, TreeView
from composeui.textualcore.textualrenderer import PIXELS_PER_ROW, TextualWidgetRenderer
from composeui.textualcore.widgets.composechecklist import ComposeCheckList, ComposeMultiComboBox
from composeui.textualcore.widgets.composecombobox import ComposeComboBox
from composeui.textualcore.widgets.composeradioset import ComposeRadioSet
from composeui.textualcore.widgets.composetree import ComposeSearchTree

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from textual.widget import Widget

    from composeui.core._views.choices import ChoicesShown, OptionsShown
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


class TextualRadioGroupRenderer(
    TextualWidgetRenderer[RadioGroupViewLike[TValue], ComposeRadioSet[TValue]], Generic[TValue]
):
    _marks_invalid = True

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
            self._rendered_object = ComposeRadioSet(self._view.values)
            self._rendered_object.value_changed.connect(self._update_value)

    @staticmethod
    def _refresh_value(
        _view: RadioGroupViewLike[TValue], rendered_object: ComposeRadioSet[TValue], value: Any
    ) -> None:
        # `set_values`'s rebuild (remove_children/mount) is asynchronous; selecting
        # synchronously right after races with it and corrupts RadioSet's own
        # bookkeeping (see `_refresh_values`) - defer until the rebuild has landed.
        rendered_object.call_after_refresh(rendered_object.set_value, value)

    @staticmethod
    def _refresh_values(
        view: RadioGroupViewLike[TValue],
        rendered_object: ComposeRadioSet[TValue],
        values: dict[str, Any],
    ) -> None:
        # rebuilding leaves nothing selected, even if `view.value` didn't itself change
        # (and so wouldn't otherwise trigger its own refresh) - reapply it explicitly
        rendered_object.set_values(values)
        rendered_object.call_after_refresh(rendered_object.set_value, view.value)

    @staticmethod
    def _refresh_orientation(
        _view: RadioGroupViewLike[TValue],
        rendered_object: ComposeRadioSet[TValue],
        value: Orientation,
    ) -> None:
        rendered_object.set_vertical(_is_vertical(value))

    def _update_value(self, value: TValue | None) -> None:
        before = self._view.value
        with self.stop_refresh():
            self._view.value = value
        if self._view.value != before:  # else the field's converter took it back
            self._view.value_changed.emit(self._view.value)


class ComboBoxViewLike(ValuesViewLike[TValue], Protocol):
    has_search: bool
    search: str
    search_text: str

    @property
    def shown(self) -> OptionsShown: ...

    def shown_once(self, name: str, value: Any) -> OptionsShown: ...


class TextualComboBoxRenderer(
    TextualWidgetRenderer[ComboBoxViewLike[TValue], ComposeComboBox[TValue]], Generic[TValue]
):
    _marks_invalid = True

    def __init__(self, view: ComboBoxViewLike[TValue]) -> None:
        super().__init__(view)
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
            self._rendered_object = ComposeComboBox(self._view.values)
            self._rendered_object.value_changed.connect(self._update_value)
            self._rendered_object.searched.connect(self._search)
            self._rendered_object.opened.connect(self._opened)

    @staticmethod
    def _refresh_value(
        _view: ComboBoxViewLike[TValue], rendered_object: ComposeComboBox[TValue], value: Any
    ) -> None:
        rendered_object.call_after_refresh(rendered_object.set_value, value)

    @staticmethod
    def _show(widget: ComposeComboBox[TValue], shown: OptionsShown) -> None:
        widget.show_choices([label for _key, label in shown.options], shown.more)

    def _shown_refresher(
        self, name: str
    ) -> Callable[[ComboBoxViewLike[TValue], ComposeComboBox[TValue], Any], None]:
        def refresh(
            view: ComboBoxViewLike[TValue], widget: ComposeComboBox[TValue], value: Any
        ) -> None:
            if name == "values":
                widget.set_values(value)
                widget.call_after_refresh(widget.set_value, view.value)
            elif name == "search":
                widget.set_search(value)
            self._show(widget, view.shown_once(name, value))

        return refresh

    def _refresh_has_search(
        self, view: ComboBoxViewLike[TValue], widget: ComposeComboBox[TValue], value: bool
    ) -> None:
        self._show(widget, view.shown_once("has_search", value))
        widget.set_has_search(has_search=value)

    @staticmethod
    def _refresh_search_text(
        _view: ComboBoxViewLike[TValue], widget: ComposeComboBox[TValue], value: str
    ) -> None:
        widget.set_search_text(value)

    def _update_value(self, value: TValue | None) -> None:
        before = self._view.value
        with self.stop_refresh():
            self._view.value = value
        if self._view.value != before:  # else the field's converter took it back
            self._view.value_changed.emit(self._view.value)

    def _search(self, text: str) -> None:
        with self.stop_refresh():
            self._view.search = text
        self._show(cast("ComposeComboBox[TValue]", self._rendered_object), self._view.shown)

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


TChoicesWidget = TypeVar("TChoicesWidget", bound="Widget")


class _TextualChoicesRenderer(
    TextualWidgetRenderer[MultiValuesViewLike, TChoicesWidget], Generic[TChoicesWidget]
):
    """A choice of several values: a `ComposeCheckList`, alone or in a drop-down list."""

    _marks_invalid = True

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

    #: the attributes that change what `_show` shows
    _shown_attributes: ClassVar[tuple[str, ...]] = (
        "values",
        "selected",
        "search",
        "check_all_text",
    )

    @staticmethod
    def _check_list(widget: TChoicesWidget) -> ComposeCheckList:
        return cast("ComposeCheckList", widget)

    def _make_widget(self) -> TChoicesWidget:
        return cast("TChoicesWidget", ComposeCheckList())

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = self._make_widget()
            check_list = self._check_list(self._rendered_object)
            check_list.toggled.connect(self._toggle)
            check_list.all_clicked.connect(self._check_all)
            check_list.searched.connect(self._search)

    def _show(self, widget: TChoicesWidget, shown: ChoicesShown) -> None:
        self._check_list(widget).show(shown)

    def _shown_refresher(
        self, name: str
    ) -> Callable[[MultiValuesViewLike, TChoicesWidget, Any], None]:
        def refresh(view: MultiValuesViewLike, widget: TChoicesWidget, value: Any) -> None:
            if name == "search":
                self._check_list(widget).set_search(value)
            elif name == "check_all_text":
                self._check_list(widget).check_all.label = Content(value)
            self._show(widget, view.shown_once(name, value))

        return refresh

    def _refresh_has_search(
        self, _view: MultiValuesViewLike, widget: TChoicesWidget, value: bool
    ) -> None:
        self._check_list(widget).search_input.display = value

    def _refresh_has_check_all(
        self, _view: MultiValuesViewLike, widget: TChoicesWidget, value: bool
    ) -> None:
        self._check_list(widget).check_all.display = value

    def _refresh_search_text(
        self, _view: MultiValuesViewLike, widget: TChoicesWidget, value: str
    ) -> None:
        self._check_list(widget).search_input.placeholder = value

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
        # the box's state as the user saw it change, partly checked (unchecked) to checked
        with self.stop_refresh():
            is_changed = self._view.check_all(is_checked=is_checked)
        self._after_user_change(is_changed=is_changed)

    def _search(self, text: str) -> None:
        with self.stop_refresh():
            self._view.search = text
        self._after_user_change(is_changed=False)


class TextualCheckListRenderer(_TextualChoicesRenderer[ComposeCheckList]):
    """A list of check boxes, with a search field and a check-all box."""

    def __init__(self, view: MultiValuesViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher["orientation"] = self._refresh_orientation

    @staticmethod
    def _refresh_orientation(
        _view: MultiValuesViewLike, widget: ComposeCheckList, value: Orientation
    ) -> None:
        widget.set_vertical(_is_vertical(value))


class TextualMultiComboBoxRenderer(_TextualChoicesRenderer[ComposeMultiComboBox]):
    """A drop-down list of check boxes: a collapsible titled with the choice's summary."""

    _shown_attributes = (
        *_TextualChoicesRenderer._shown_attributes,  # noqa: SLF001 (the base renderer's attributes)
        "empty_text",
        "count_text",
    )

    @override
    @staticmethod
    def _check_list(widget: ComposeMultiComboBox) -> ComposeCheckList:
        return widget.check_list

    @override
    def _make_widget(self) -> ComposeMultiComboBox:
        return ComposeMultiComboBox()

    @override
    def _show(self, widget: ComposeMultiComboBox, shown: ChoicesShown) -> None:
        widget.check_list.show(shown)
        widget.title = shown.summary


class TextualTreeRenderer(TextualWidgetRenderer[TreeView, ComposeSearchTree]):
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
                "max_height": self._refresh_max_height,
                # a terminal shows the marks' glyphs, not their names
                "done_text": lambda _view, _rendered_object, _value: None,
                "warning_text": lambda _view, _rendered_object, _value: None,
                "error_text": lambda _view, _rendered_object, _value: None,
                "running_text": lambda _view, _rendered_object, _value: None,
                "queued_text": lambda _view, _rendered_object, _value: None,
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = ComposeSearchTree()
            self._rendered_object.node_tree.selected.connect(self._update_selected)
            self._rendered_object.node_tree.toggled.connect(self._update_expanded)
            self._rendered_object.search.search_edited.connect(self._update_search)

    @staticmethod
    def _refresh_max_height(_view: TreeView, widget: ComposeSearchTree, value: int | None) -> None:
        # None: its CSS's 20 lines
        widget.node_tree.styles.max_height = (
            None if value is None else max(1, round(value / PIXELS_PER_ROW))
        )

    @staticmethod
    def _refresh_nodes(view: TreeView, widget: ComposeSearchTree, value: list[TreeNode]) -> None:
        # the view's, already kept to those still in the nodes
        widget.show_nodes(value, view.expanded, view.selected, view.found_once("nodes", value))

    @staticmethod
    def _refresh_expanded(
        _view: TreeView, widget: ComposeSearchTree, value: list[TreePath]
    ) -> None:
        widget.node_tree.set_expanded(value)

    @staticmethod
    def _refresh_selected(
        _view: TreeView, widget: ComposeSearchTree, value: TreePath | None
    ) -> None:
        widget.node_tree.set_selected(value)

    @staticmethod
    def _refresh_has_search(view: TreeView, widget: ComposeSearchTree, value: bool) -> None:
        widget.set_has_search(has_search=value)
        if not value:
            widget.set_search(view.search)  # not a text typed that waits for its delay
        found = view.found_once("has_search", value)
        widget.show_found(view.nodes, view.expanded, view.selected, found)

    @staticmethod
    def _refresh_search(view: TreeView, widget: ComposeSearchTree, value: str) -> None:
        widget.set_search(value)
        found = view.found_once("search", value)
        widget.show_found(view.nodes, view.expanded, view.selected, found)

    @staticmethod
    def _refresh_search_text(_view: TreeView, widget: ComposeSearchTree, value: str) -> None:
        widget.search.placeholder = value

    @staticmethod
    def _refresh_clear_search_text(_view: TreeView, widget: ComposeSearchTree, value: str) -> None:
        widget.clear_search.tooltip = Content(value)

    @staticmethod
    def _refresh_no_match_text(_view: TreeView, widget: ComposeSearchTree, value: str) -> None:
        widget.no_match.update(value)

    def _update_selected(self, path: TreePath) -> None:
        with self.stop_refresh():
            self._view.selected = path
        self._view.selection_changed.emit(path)

    def _update_expanded(self, path: TreePath, is_expanded: bool) -> None:
        with self.stop_refresh():
            self._view.expanded = self._view.expanded_with(path, is_expanded=is_expanded)
        self._view.toggled.emit(path, is_expanded)

    def _update_search(self, text: str) -> None:
        with self.stop_refresh():
            self._view.search = text
        # the nodes it finds, the field holding it already
        self.refresh_attribute("search", text)
