"""Textual layouts, lists and tabs."""

from __future__ import annotations

from collections import deque
from typing import TYPE_CHECKING, Any, TypeVar, cast

from textual.containers import Container, Grid, Vertical
from textual.content import Content
from textual.widget import Widget
from textual.widgets import TabPane
from typing_extensions import override

from composeui.core.backend import (
    FilledView,
    filled_view,
    filled_views,
    take_expanded,
    take_lengths,
    take_tab,
)
from composeui.core.registry import RendererType
from composeui.core.view import (
    Align,
    ExpanderView,
    GridPosition,
    GridView,
    HorizontalView,
    ListView,
    Orientation,
    PageView,
    SplitterView,
    TabPage,
    TabView,
    VerticalView,
    View,
)
from composeui.textualcore._renderers.dialogs import TextualDialogRenderer
from composeui.textualcore._renderers.forms import _widget_of
from composeui.textualcore.textualrenderer import (
    TextualWidgetRenderer,
    refresh_once_mounted,
)
from composeui.textualcore.widgets.composecollapsible import ComposeCollapsible
from composeui.textualcore.widgets.composeenlarge import put_back_inside
from composeui.textualcore.widgets.composeflow import ComposeFlow
from composeui.textualcore.widgets.composelist import ComposeList
from composeui.textualcore.widgets.composerow import ComposeRow
from composeui.textualcore.widgets.composesplitter import ComposeSplitter, SplitterHandle
from composeui.textualcore.widgets.composetabbedcontent import ComposeTabbedContent

if TYPE_CHECKING:
    from collections.abc import Sequence

    from textual.css.types import AlignHorizontal

    from composeui.core.view import Frame
    from composeui.textualcore._renderers.actions import _ComposeUIApp

TLayout = TypeVar("TLayout", bound="HorizontalView | VerticalView | GridView")
_HORIZONTAL_ALIGNMENTS: dict[Align, AlignHorizontal] = {
    Align.START: "left",
    Align.CENTER: "center",
    Align.END: "right",
}
TWidget = TypeVar("TWidget", bound=Widget)


def _fill(column: View) -> None:
    """Give the view of `column` that takes its spare height (`FILL`) all of it, if any."""
    filled = filled_view(column)
    if filled is not None and isinstance(filled.view.renderer, TextualWidgetRenderer):
        filled.view.renderer.fill(filled.minimum_height)


def _scroll_to_least_heights(container: Widget | None, filled: Sequence[FilledView]) -> None:
    """Make a row, a column or tabs scroll when a `filled` view has a least height (`Fill`).

    They are as tall as their own column's spare height: they would cut a taller view.
    """
    assert container is not None  # it fills once rendered
    if any(minimum_height is not None for _, minimum_height in filled):
        container.styles.overflow_y = "auto"
        container.styles.scrollbar_size_vertical = 1  # as the other scroll bars


class TextualPageRenderer(TextualWidgetRenderer[PageView, Vertical]):
    """A page's views in a column, like the screen's own."""

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            widgets = [
                widget
                for view in self._view.content_views
                if (widget := _widget_of(view)) is not None
            ]
            _fill(self._view)
            self._rendered_object = Vertical(*widgets)
            self._rendered_object.styles.height = "auto"


class _TextualLayoutRenderer(TextualWidgetRenderer[TLayout, TWidget]):
    def __init__(self, view: TLayout) -> None:
        super().__init__(view)
        if view.frame is not None:
            self._refresh_dispatcher["frame"] = self._refresh_frame

    @staticmethod
    def _refresh_frame(_view: TLayout, widget: TWidget, frame: Frame) -> None:
        if frame.tone is None:
            widget.styles.border = ("round", "gray")
        else:
            # in the theme's colors, which a style set here can't name
            widget.add_class(f"-tone-{frame.tone.name.lower()}")
        widget.styles.padding = (0, 1)
        widget.border_title = Content(frame.title)


class TextualHorizontalRenderer(_TextualLayoutRenderer[HorizontalView, Widget]):
    """Views side by side, each as wide as its share of the row.

    When none has a share (e.g. buttons), each keeps its own width, and the views that
    don't fit the row's width go on the next line.
    """

    #: its views that take its height when it fills (`FILL`)
    _filled: list[FilledView]

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            widgets: list[Widget] = []
            stretched_views = self._view.stretched_views
            for view, stretch in stretched_views:
                widget = _widget_of(view)
                if widget is not None:
                    # no share: as wide as its content
                    widget.styles.width = f"{stretch}fr" if stretch > 0 else "auto"
                    widgets.append(widget)
            align, vertical_align = self._view.align, self._view.vertical_align
            if any(stretch > 0 for _, stretch in stretched_views):
                self._rendered_object = ComposeRow(*widgets, vertical_align=vertical_align)
                # for the views without a share while those with one are hidden
                self._rendered_object.styles.align_horizontal = _HORIZONTAL_ALIGNMENTS[align]
            else:
                self._rendered_object = ComposeFlow(
                    *widgets, align=align, vertical_align=vertical_align
                )
            # a view that can't fill raises here, even in a row that doesn't fill
            self._filled = filled_views(self._view)

    @override
    def fill(self, minimum_height: int | None = None) -> None:
        super().fill(minimum_height)
        for view, least_height in self._filled:
            assert isinstance(view.renderer, TextualWidgetRenderer)  # it rendered the widget
            view.renderer.fill(least_height)
        _scroll_to_least_heights(self._rendered_object, self._filled)


class TextualVerticalRenderer(_TextualLayoutRenderer[VerticalView, Vertical]):
    """Views one above the other, at the top of the column."""

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            widgets = [
                widget
                for view in self._view.children_views
                if (widget := _widget_of(view)) is not None
            ]
            self._rendered_object = Vertical(*widgets)
            self._rendered_object.styles.height = "auto"
            # a view that can't fill, or a second one, raises here, even in a column that
            # doesn't fill
            filled_view(self._view)

    @override
    def fill(self, minimum_height: int | None = None) -> None:
        super().fill(minimum_height)
        _fill(self._view)
        filled = filled_view(self._view)
        _scroll_to_least_heights(self._rendered_object, [] if filled is None else [filled])


class TextualSplitterRenderer(TextualWidgetRenderer[SplitterView, ComposeSplitter]):
    """The panes in a row or a column, a handle between two the user drags or moves by keys."""

    def __init__(self, view: SplitterView) -> None:
        super().__init__(view)
        self._refresh_dispatcher["sizes"] = self._refresh_sizes
        # names a border on the web only
        self._refresh_dispatcher["border_text"] = lambda _view, _splitter, _value: None

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            panes = [
                widget for view in self._view.panes if (widget := _widget_of(view)) is not None
            ]
            self._rendered_object = ComposeSplitter(
                *panes, is_vertical=self._view.orientation is Orientation.VERTICAL
            )
            self._rendered_object.resized.connect(self._update_sizes)
            self._rendered_object.moved_by_key.connect(self._move_by_key)

    @staticmethod
    def _refresh_sizes(
        _view: SplitterView, rendered_object: ComposeSplitter, value: list[int]
    ) -> None:
        rendered_object.set_sizes(value)

    def _update_sizes(self, lengths: list[int]) -> None:
        take_lengths(self, self._view, lengths)

    def _move_by_key(self, border: SplitterHandle, lengths: list[int], cells: int) -> None:
        splitter = self._rendered_object
        assert splitter is not None
        all_cells = sum(lengths) if cells > 0 else -sum(lengths)
        take_lengths(
            self, self._view, lengths, lambda: splitter.move_border(border, lengths, all_cells)
        )


class TextualExpanderRenderer(TextualWidgetRenderer[ExpanderView, ComposeCollapsible]):
    """Textual's collapsible: its title, then the views one above the other while expanded."""

    def __init__(self, view: ExpanderView) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {"title": self._refresh_title, "is_expanded": self._refresh_is_expanded}
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            widgets = [
                widget
                for view in self._view.children_views
                if (widget := _widget_of(view)) is not None
            ]
            self._rendered_object = ComposeCollapsible(*widgets)
            self._rendered_object.toggled.connect(self._update_expanded)

    @staticmethod
    def _refresh_title(
        _view: ExpanderView, rendered_object: ComposeCollapsible, value: str
    ) -> None:
        rendered_object.title = value

    @staticmethod
    def _refresh_is_expanded(
        _view: ExpanderView, rendered_object: ComposeCollapsible, value: bool
    ) -> None:
        rendered_object.set_expanded(value)

    def _update_expanded(self, is_expanded: bool) -> None:
        take_expanded(self, self._view, is_expanded=is_expanded)


class TextualListRenderer(TextualWidgetRenderer["ListView[Any]", ComposeList]):
    """The records' views one above the other, added, moved and removed as they change.

    Widgets only mount in a running app. The column is put in step with the records once
    it is mounted (`_refresh_tree` refreshes it then too), a record's widget built since
    mounted next to its neighbours, then given its view's state.
    """

    def __init__(self, view: ListView[Any]) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update({"item_views": self._refresh_item_views})

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = ComposeList(*self._widgets(self._view.item_views))

    @staticmethod
    def _widgets(views: list[View]) -> dict[Widget, View]:
        """Get the widgets, each with its view, rendering the views built since the list was.

        A view that Textual doesn't show has none.
        """
        widgets: dict[Widget, View] = {}
        for view in views:
            if view.renderer is None:
                view.render(RendererType.TEXTUAL)
            widget = _widget_of(view)
            if widget is not None:
                widgets[widget] = view
        return widgets

    @staticmethod
    def _refresh_item_views(view: ListView[Any], column: ComposeList, value: list[View]) -> None:
        # still the records before: the dialogs of those gone close, as their widgets go. By
        # identity: `==` reads every field of both views, which is slow for a long list
        kept = {id(record) for record in value}
        for dialog in _dialogs_of([each for each in view.item_views if id(each) not in kept]):
            dialog.close_screen()
        records = TextualListRenderer._widgets(value)
        shown: list[Widget] = []  # the widgets that stay, in the order of the column
        for child in list(column.children):
            if child in records:
                shown.append(child)
            else:
                child.remove()  # its record is gone
        previous: Widget | None = None
        for index, (widget, record) in enumerate(records.items()):
            if widget.parent is not column:
                TextualListRenderer._mount(column, record, widget, previous)
                shown.insert(index, widget)
            elif shown[index] is not widget:  # else in its place: a move takes time
                if previous is not None:
                    column.move_child(widget, after=previous)
                else:
                    column.move_child(widget, before=0)
                shown.remove(widget)
                shown.insert(index, widget)
            previous = widget

    @staticmethod
    def _mount(column: ComposeList, record: View, widget: Widget, previous: Widget | None) -> None:
        """Mount the widget of a record built since, after `previous`, or first."""
        # its dialogs, built since the app was, get it
        for dialog in _dialogs_of([record]):
            dialog.app = cast("_ComposeUIApp", column.app)
            dialog.refresh()  # shown if open, e.g. opened with its record
        if previous is not None:
            mounting = column.mount(widget, after=previous)
        elif len(column.children) > 0:
            mounting = column.mount(widget, before=0)
        else:
            mounting = column.mount(widget)
        column.call_next(refresh_once_mounted, mounting, record)


def _dialogs_of(records: list[View]) -> list[TextualDialogRenderer]:
    """Get the renderers of the dialogs in `records`, at any depth."""
    dialogs: list[TextualDialogRenderer] = []
    views = deque(records)
    while len(views) > 0:
        view = views.popleft()
        views.extend(view.children_views)
        if isinstance(view.renderer, TextualDialogRenderer):
            dialogs.append(view.renderer)
    return dialogs


def _tab_label(title: str, badge: str) -> Content:
    """Get a tab's label: its title, then its badge in reverse colors, which read in any theme."""
    if badge == "":
        return Content(title)
    return Content.assemble(title, " ", (f" {badge} ", "reverse"))


class TextualTabPageRenderer(TextualWidgetRenderer[TabPage, TabPane]):
    """A tab's views in a pane; its title, badge, visibility and enabled state are its tab's."""

    def __init__(self, view: TabPage) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "title": self._refresh_title,
                "badge": self._refresh_badge,
                "is_visible": self._refresh_tab_visible,
                "is_enabled": self._refresh_tab_enabled,
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            widgets = [
                widget
                for view in self._view.children_views
                if (widget := _widget_of(view)) is not None
            ]
            _fill(self._view)
            # an id: the tabs tell their panes by it
            self._rendered_object = TabPane(
                _tab_label(self._view.title, self._view.badge),
                *widgets,
                id=f"cui-{id(self._view)}-tab",
            )

    @staticmethod
    def _tabs(pane: TabPane) -> ComposeTabbedContent:
        """Get the tabs `pane` is a tab of: it is mounted, as a pane takes no state before."""
        return next(a for a in pane.ancestors if isinstance(a, ComposeTabbedContent))

    @staticmethod
    def _refresh_title(view: TabPage, rendered_object: TabPane, value: str) -> None:
        # the view holds the value once this returns
        TextualTabPageRenderer._show_label(rendered_object, _tab_label(value, view.badge))

    @staticmethod
    def _refresh_badge(view: TabPage, rendered_object: TabPane, value: str) -> None:
        TextualTabPageRenderer._show_label(rendered_object, _tab_label(view.title, value))

    @staticmethod
    def _show_label(pane: TabPane, label: Content) -> None:
        TextualTabPageRenderer._tabs(pane).get_tab(pane).label = label

    @staticmethod
    def _refresh_tab_visible(_view: TabPage, rendered_object: TabPane, value: bool) -> None:
        # not the pane's own display: only the current tab's pane shows
        tabs = TextualTabPageRenderer._tabs(rendered_object)
        assert rendered_object.id is not None  # given by `render`
        if value:
            tabs.show_tab(rendered_object.id)
        else:
            tabs.hide_tab(rendered_object.id)

    @staticmethod
    def _refresh_tab_enabled(_view: TabPage, rendered_object: TabPane, value: bool) -> None:
        rendered_object.disabled = not value  # its tab follows


class TextualTabsRenderer(TextualWidgetRenderer[TabView, ComposeTabbedContent]):
    """Textual's tabbed content: the tabs in a row, the current one's pane under them."""

    def __init__(self, view: TabView) -> None:
        super().__init__(view)
        self._refresh_dispatcher["current_index"] = self._refresh_current_index

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            panes = [
                tab.renderer.widget
                for tab in self._view.tabs
                if isinstance(tab.renderer, TextualTabPageRenderer)
                and tab.renderer.widget is not None
            ]
            # on the view's tab: Textual reports the first tab shown as picked
            tabs = self._view.tabs
            initial = self._pane_id(tabs[self._view.current_index]) if len(tabs) > 0 else ""
            self._rendered_object = ComposeTabbedContent(*panes, initial=initial)
            self._rendered_object.picked.connect(self._update_current_index)

    @override
    def fill(self, minimum_height: int | None = None) -> None:
        super().fill(minimum_height)
        tabs = [filled for tab in self._view.tabs if (filled := filled_view(tab)) is not None]
        # under the tab bar, docked at the top
        _scroll_to_least_heights(self._rendered_object, tabs)

    @override
    def _is_waiting_to_mount(self) -> bool:
        # never: the tabs keep the tab to show until they mount (`set_active`), else they
        # would mount on the first and report it as the user's pick, e.g. on a dialog's
        # screen not pushed yet
        return False

    @staticmethod
    def _pane_id(tab: TabPage) -> str:
        """Get the id of `tab`'s pane, which the tabs tell it by."""
        renderer = tab.renderer
        assert isinstance(renderer, TextualTabPageRenderer)
        assert renderer.widget is not None
        assert renderer.widget.id is not None  # given by the tab page's renderer
        return renderer.widget.id

    @staticmethod
    def _refresh_current_index(
        view: TabView, rendered_object: ComposeTabbedContent, value: int
    ) -> None:
        put_back_inside(rendered_object)  # a view enlarged in the tab shown
        rendered_object.set_active(TextualTabsRenderer._pane_id(view.tabs[value]))

    @staticmethod
    def _index(view: TabView, pane_id: str) -> int | None:
        """Get the index of the tab whose pane is `pane_id`."""
        ids = [TextualTabsRenderer._pane_id(tab) for tab in view.tabs]
        return ids.index(pane_id) if pane_id in ids else None

    def _update_current_index(self, pane: TabPane) -> None:
        index = self._index(self._view, pane.id or "")
        if index is None or index == self._view.current_index:
            return
        take_tab(self, self._view, index)


class TextualGridRenderer(_TextualLayoutRenderer[GridView, Grid]):
    """Views in a grid's cells: equally wide columns, rows as tall as their views.

    Textual's grid flows its widgets into the next free cell: each view sits in a cell
    widget, empty for cells no view takes. So a hidden view leaves its cell in place.
    """

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            at_cell = {
                (position.row, position.column): (view, position)
                for view, position in self._view.positioned_views
            }
            taken: set[tuple[int, int]] = set()
            cells: list[Widget] = []
            for row in range(self._view.row_count):
                for column in range(self._view.column_count):
                    if (row, column) in taken:
                        continue
                    view, position = at_cell.get((row, column), (None, GridPosition(row, column)))
                    taken.update(position.cells)
                    cell = Container()
                    widget = None if view is None else _widget_of(view)
                    if view is not None and widget is not None:
                        # with no share of a row, as wide as its content
                        widget.styles.width = "1fr" if view.default_stretch > 0 else "auto"
                        cell = Container(widget)
                    cell.styles.row_span = position.row_span
                    cell.styles.column_span = position.column_span
                    cell.styles.height = "auto"
                    cells.append(cell)
            self._rendered_object = Grid(*cells)
            self._rendered_object.styles.grid_size_columns = self._view.column_count
            self._rendered_object.styles.grid_columns = "1fr"
            self._rendered_object.styles.grid_rows = "auto"
            self._rendered_object.styles.height = "auto"
