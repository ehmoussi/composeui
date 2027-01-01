"""Qt layout renderers and their shared content and dialog-parent helpers."""

from __future__ import annotations

import itertools
from typing import TYPE_CHECKING, Any, Optional, TypeVar, cast

from qtpy.QtCore import QObject, Qt
from qtpy.QtGui import QColor, QPalette
from qtpy.QtWidgets import (
    QApplication,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLayout,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStyle,
    QTabBar,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)
from typing_extensions import assert_never, override

from composeui.core._views.base import may_fill
from composeui.core._views.dialogs import dialogs_in
from composeui.core.backend import (
    FilledView,
    filled_view,
    filled_views,
    outer_router,
    take_expanded,
    take_lengths,
    take_tab,
)
from composeui.core.registry import RendererType
from composeui.core.renderer import RendererContainer
from composeui.core.view import (
    Align,
    DialogView,
    ExpanderView,
    FormView,
    GridView,
    GroupFormView,
    HorizontalView,
    ListView,
    Orientation,
    PageView,
    Router,
    SplitterView,
    TabPage,
    TabView,
    Tone,
    VerticalView,
    View,
)
from composeui.qtcore._renderers.forms import _widget_of
from composeui.qtcore.qtrenderer import _QWIDGETSIZE_MAX, QtWidgetRenderer
from composeui.qtcore.theme import add_own_rules, set_theme_style, theme_color
from composeui.qtcore.widgets.qcapped import (
    CAPPED,
    ROW_ALIGNMENT,
    place_in_row,
    row_alignment,
)
from composeui.qtcore.widgets.qcolumnlayout import QColumnLayout
from composeui.qtcore.widgets.qconsole import QConsoleBox
from composeui.qtcore.widgets.qexpander import QExpander
from composeui.qtcore.widgets.qflowlayout import QFlowLayout
from composeui.qtcore.widgets.qpagearea import QPageArea
from composeui.qtcore.widgets.qpageentry import BADGE_STYLE
from composeui.qtcore.widgets.qplaintext import plain_label, plain_title
from composeui.qtcore.widgets.qsearchtree import QSearchTree
from composeui.qtcore.widgets.qsourcetable import QDataFilterTable
from composeui.qtcore.widgets.qsplitter import QComposeSplitter, QSplitterBorder

if TYPE_CHECKING:
    from composeui.core.view import Frame

TLayout = TypeVar("TLayout", bound="HorizontalView | VerticalView | GridView")

#: widgets scrolling within themselves: as tall as the room they're given, rather than
#: their content, so they take a column's spare height, and a row's whole height; a
#: splitter too, its panes as tall as it
_SCROLLING_WIDGETS = (
    QTextBrowser,
    QConsoleBox,
    QScrollArea,
    QSearchTree,
    QSplitter,
    QDataFilterTable,
)
_VERTICAL_ALIGNMENTS = {
    Align.START: Qt.AlignmentFlag.AlignTop,
    Align.CENTER: Qt.AlignmentFlag.AlignVCenter,
    Align.END: Qt.AlignmentFlag.AlignBottom,
}


def _adopt_dialogs(view: View, parent: QWidget | None) -> None:
    """Make `parent` the parent of the dialogs under `view` with none: they open over its window.

    The layouts and forms leave their dialogs out, at any depth: the column holding them
    adopts them all. A dialog with a parent already keeps it: another one would hide it,
    maybe open. The dialogs inside a dialog open over it.
    """
    for dialog in dialogs_in(view):
        widget = _widget_of(dialog)
        assert widget is not None  # Qt renders every dialog of the core
        if widget.parentWidget() is None:
            _set_dialog_parent(dialog, widget, parent)
        _adopt_dialogs(dialog, widget)


def _set_dialog_parent(dialog: View, widget: QWidget, parent: QWidget | None) -> None:
    """Make `parent` the parent of a dialog's window, which then opens over `parent`'s."""
    widget.setParent(parent, widget.windowFlags())
    # `setParent` hides it: a dialog opened before the window was built shows now
    widget.setVisible(dialog.is_visible)


def _add_content_widget(
    layout: QColumnLayout, view: View, filled: FilledView | None = None
) -> None:
    """Add `view`'s widget to a column of content: a window's, a page's, a tab's or a sidebar's.

    A view that grows taller, such as one scrolling within itself or a row or a column
    holding one, takes the column's height to spare (see `QColumnLayout`). When `view` is
    the column's `filled` one (`FILL`), it takes all of it.
    """
    widget = _widget_of(view)
    if widget is None:
        return
    stretch = 0
    if filled is not None and view is filled.view and isinstance(view.renderer, QtWidgetRenderer):
        view.renderer.fill(filled.minimum_height)
        stretch = 1  # the other views keep their own heights
    if isinstance(view, DialogView):
        # a window of its own, over the column's window; a page's built late already has
        # its router's, maybe while open, which another parent would hide
        if widget.parentWidget() is None:
            _set_dialog_parent(view, widget, layout.parentWidget())
        _adopt_dialogs(view, widget)
        return
    _adopt_dialogs(view, layout.parentWidget())
    is_inner_router = isinstance(view, Router) and outer_router(view) is not None
    is_plain_form = isinstance(view, FormView) and not isinstance(view, GroupFormView)
    if isinstance(view, PageView) or is_plain_form or is_inner_router:
        # a page insets its own views, a plain form its rows, with its layout's margins, and the
        # pages of a router inside a page their views, in line with those around the router
        layout.addWidget(widget, stretch)
    else:
        # inset like a plain form's rows
        inset = QVBoxLayout()
        style = widget.style()
        left = style.pixelMetric(QStyle.PixelMetric.PM_LayoutLeftMargin)
        right = style.pixelMetric(QStyle.PixelMetric.PM_LayoutRightMargin)
        inset.setContentsMargins(left, 0, right, 0)
        if isinstance(widget, QPushButton):
            # as wide as its text, like a form's own buttons, not the whole column
            inset.addWidget(widget, alignment=Qt.AlignmentFlag.AlignLeft)
        else:
            inset.addWidget(widget)
        layout.addLayout(inset, stretch)


class QtPageRenderer(QtWidgetRenderer[PageView, QPageArea]):
    """A page's views in a column, laid out like the window's own, scrolling if too big."""

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            column = QWidget()
            layout = QColumnLayout(column)
            # the window's layout already insets the page
            layout.setContentsMargins(0, 0, 0, 0)
            filled = filled_view(self._view)
            for view in self._view.content_views:
                _add_content_widget(layout, view, filled)
            layout.add_spare_space()
            self._rendered_object = QPageArea(column)
            self.refresh()


class _QtLayoutRenderer(QtWidgetRenderer[TLayout, QWidget]):
    def __init__(self, view: TLayout) -> None:
        super().__init__(view)
        if view.frame is not None:
            self._refresh_dispatcher["frame"] = self._refresh_frame

    def _layout_widget(self) -> QWidget:
        return QWidget() if self._view.frame is None else QGroupBox()

    def _set_layout_margins(self, layout: QLayout) -> None:
        # A plain layout needs no inset of its own. In a group box, use the Qt style's inset.
        margin = 0 if self._view.frame is None else -1
        layout.setContentsMargins(margin, margin, margin, margin)

    @staticmethod
    def _refresh_frame(_view: TLayout, widget: QWidget, frame: Frame) -> None:
        assert isinstance(widget, QGroupBox)
        widget.setTitle(plain_title(frame.title))
        if frame.tone is not None:
            # The rules name the frame by properties, not by its type alone: a frame inside it
            # keeps its own look.
            widget.setProperty("cuiTone", frame.tone.name.lower())
            widget.setProperty("cuiTitled", "true" if frame.title else "false")
            # In the app's stylesheet, if it has one, before the app's own rules, which can
            # change a tone: Qt prefers a widget's own rules to any of the app's.
            if not add_own_rules(cast("QApplication", QApplication.instance()), _tone_rules):
                set_theme_style(widget, _tone_rules)


def _tone_rules() -> str:
    """Get the rules of the frames of a tone, in the current theme's colors."""
    # Once a stylesheet draws a group box, Qt leaves the title's place to it: above the
    # border, as the style draws a plain frame's.
    rules = [
        'QGroupBox[cuiTitled="true"] { margin-top: 1.4em; }',
        'QGroupBox[cuiTitled="true"]::title { subcontrol-origin: margin; left: 0; }',
    ]
    for tone in Tone:
        border, background = _tone_colors(tone)
        rules.append(
            f'QGroupBox[cuiTone="{tone.name.lower()}"] {{ border: 1px solid {border};'
            f" border-radius: 4px; background-color: {background}; }}"
        )
    return "".join(rules)


def _tone_colors(tone: Tone) -> tuple[str, str]:
    """Get the colors of a frame's border and background, in the current theme."""
    if tone is Tone.NEUTRAL:
        # the text's color, faint: gray over the window, light or dark
        text = QApplication.palette().color(QPalette.ColorRole.Text)
        return _tint(text.name(), border=90, background=16)
    if tone is Tone.INFO:
        return _tint(theme_color("info", "#2563eb"))
    if tone is Tone.SUCCESS:
        return _tint(theme_color("success", "#16a34a"))
    if tone is Tone.WARNING:
        return _tint(theme_color("warning", "#d97706"))
    if tone is Tone.ERROR:
        return _tint(theme_color("error", "#dc2626"))
    assert_never(tone)


def _tint(color: str, *, border: int = 255, background: int = 26) -> tuple[str, str]:
    """Get `color` at the opacities of a border and a background, out of 255.

    A tenth of the color by default, as on the web: Qt reads an alpha out of 255, not a
    percentage.
    """
    red, green, blue = QColor(color).red(), QColor(color).green(), QColor(color).blue()
    return f"rgba({red}, {green}, {blue}, {border})", f"rgba({red}, {green}, {blue}, {background})"


class QtHorizontalRenderer(_QtLayoutRenderer[HorizontalView]):
    """Views side by side, each as wide as its share of the row.

    When none has a share (e.g. buttons), each keeps its own width, and the views that
    don't fit the row's width go on the next line.
    """

    #: its views that take its height when it fills (`FILL`)
    _filled: list[FilledView]

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = self._layout_widget()
            widgets = [
                (widget, stretch)
                for view, stretch in self._view.stretched_views
                if (widget := _widget_of(view)) is not None
            ]
            if any(stretch > 0 for _, stretch in widgets):
                layout = QHBoxLayout(self._rendered_object)
                self._set_layout_margins(layout)
                # spacers with no share: they take the free width only while the views
                # with a share are hidden, around views (e.g. buttons) that would grow
                if self._view.align is not Align.START:
                    layout.addStretch(0)
                # Qt centres a view shorter than the row (e.g. a table as tall as its rows,
                # beside a taller one) unless told; one scrolling within itself, as tall as
                # the row
                alignment = _VERTICAL_ALIGNMENTS[self._view.vertical_align]
                for widget, stretch in widgets:
                    if isinstance(widget, _SCROLLING_WIDGETS):
                        widget.setProperty(ROW_ALIGNMENT, alignment.value)
                        layout.addWidget(widget, stretch, row_alignment(widget, alignment))
                    else:
                        layout.addWidget(widget, stretch, alignment)
                if self._view.align is not Align.END:
                    layout.addStretch(0)
            else:
                # as wide as all its views on one line: the window opens wide enough for them
                flow = QFlowLayout(
                    self._rendered_object,
                    align=self._view.align,
                    vertical_align=self._view.vertical_align,
                    one_line_hint=True,
                )
                self._set_layout_margins(flow)
                for widget, _ in widgets:
                    flow.addWidget(widget)
            # a view that can't fill raises here, even in a row that doesn't fill
            self._filled = filled_views(self._view)
            self.refresh()

    @override
    def fill(self, minimum_height: int | None = None) -> None:
        super().fill(minimum_height)
        assert self._rendered_object is not None  # a row fills once rendered
        layout = self._rendered_object.layout()
        assert layout is not None
        for view, least_height in self._filled:
            widget = _widget_of(view)
            assert widget is not None  # a view that can fill has a widget
            assert isinstance(view.renderer, QtWidgetRenderer)
            view.renderer.fill(least_height)
            # as tall as the row, rather than at its top
            layout.setAlignment(widget, Qt.AlignmentFlag(0))


class QtVerticalRenderer(_QtLayoutRenderer[VerticalView]):
    """Views one above the other, at the top of the column."""

    #: its view that takes its spare height when it fills (`FILL`), if any
    _filled: list[FilledView]

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = self._layout_widget()
            layout = QColumnLayout(self._rendered_object)
            self._set_layout_margins(layout)
            for view in self._view.children_views:
                widget = _widget_of(view)
                # a dialog opens over the window (see `_adopt_dialogs`)
                if widget is not None and not isinstance(view, DialogView):
                    layout.addWidget(widget)
            # height to spare, next to a taller view, goes below the views, not between them
            layout.add_spare_space()
            # a view that can't fill, or a second one, raises here, even in a column that
            # doesn't fill
            filled = filled_view(self._view)
            self._filled = [] if filled is None else [filled]
            self.refresh()

    @override
    def fill(self, minimum_height: int | None = None) -> None:
        super().fill(minimum_height)
        assert self._rendered_object is not None  # a column fills once rendered
        layout = self._rendered_object.layout()
        assert isinstance(layout, QColumnLayout)
        for view, least_height in self._filled:
            widget = _widget_of(view)
            assert widget is not None  # a view that can fill has a widget
            assert isinstance(view.renderer, QtWidgetRenderer)
            view.renderer.fill(least_height)
            # the other views keep their own heights
            layout.setStretchFactor(widget, 1)


class QtSplitterRenderer(QtWidgetRenderer[SplitterView, QComposeSplitter]):
    """A splitter: the panes in a row or a column, a handle between two the user drags."""

    def __init__(self, view: SplitterView) -> None:
        super().__init__(view)
        self._refresh_dispatcher["sizes"] = self._refresh_sizes
        # names a border on the web only
        self._refresh_dispatcher["border_text"] = lambda _view, _splitter, _value: None

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = QComposeSplitter(
                Qt.Orientation.Vertical
                if self._view.orientation is Orientation.VERTICAL
                else Qt.Orientation.Horizontal
            )
            # a pane dragged to nothing would be lost to the user
            self._rendered_object.setChildrenCollapsible(False)
            for view in self._view.panes:
                widget = _widget_of(view)
                if widget is not None:
                    self._rendered_object.addWidget(widget)
            self._connect(self._rendered_object.moved_by_user, self._update_sizes)
            self._connect(self._rendered_object.moved_by_key, self._move_by_key)
            self.refresh()

    @override
    def fill(self, minimum_height: int | None = None) -> None:
        super().fill(minimum_height)
        # a view that can fill takes its pane's height, past a height of its own
        for view in self._view.panes:
            if may_fill(view) and isinstance(view.renderer, QtWidgetRenderer):
                view.renderer.fill()

    @staticmethod
    def _refresh_sizes(
        _view: SplitterView, rendered_object: QComposeSplitter, value: list[int]
    ) -> None:
        # in pixels, but Qt shares any width more or less than theirs in their proportions:
        # well over any screen's, the panes' minimum widths don't skew those
        rendered_object.setSizes([size * 10_000 for size in value])

    def _update_sizes(self) -> None:
        assert self._rendered_object is not None
        take_lengths(self, self._view, self._rendered_object.sizes())

    def _move_by_key(self, border: QSplitterBorder, step: int) -> None:
        assert self._rendered_object is not None
        sizes = self._rendered_object.sizes()
        take_lengths(self, self._view, sizes, lambda: border.furthest_sizes(step))


class QtExpanderRenderer(QtWidgetRenderer[ExpanderView, QExpander]):
    """A header button with an arrow, then the views one above the other while expanded."""

    def __init__(self, view: ExpanderView) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {"title": self._refresh_title, "is_expanded": self._refresh_is_expanded}
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = QExpander()
            for view in self._view.children_views:
                widget = _widget_of(view)
                # a dialog opens over the window (see `_adopt_dialogs`)
                if widget is not None and not isinstance(view, DialogView):
                    # a button as wide as its text, as in a window's column, not the section
                    alignment = (
                        Qt.AlignmentFlag.AlignLeft
                        if isinstance(widget, QPushButton)
                        else Qt.AlignmentFlag(0)
                    )
                    self._rendered_object.content_layout.addWidget(widget, 0, alignment)
            self._connect(self._rendered_object.expanded_changed, self._update_expanded)
            self.refresh()

    @staticmethod
    def _refresh_title(_view: ExpanderView, rendered_object: QExpander, value: str) -> None:
        rendered_object.header.setText(plain_title(value))

    @staticmethod
    def _refresh_is_expanded(_view: ExpanderView, rendered_object: QExpander, value: bool) -> None:
        rendered_object.set_expanded(value)

    def _update_expanded(self, is_expanded: bool) -> None:
        take_expanded(self, self._view, is_expanded=is_expanded)


class QtListRenderer(QtWidgetRenderer["ListView[Any]", QScrollArea]):
    """The records' views one above the other, added, moved and removed as they change.

    In a scroll area taking the column's spare height (see `QColumnLayout`): the
    window keeps its height however many records there are.
    """

    def __init__(self, view: ListView[Any]) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update({"item_views": self._refresh_item_views})

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = QScrollArea()
            self._rendered_object.setWidgetResizable(True)
            self._rendered_object.setFrameShape(QScrollArea.Shape.NoFrame)
            column = QWidget()
            layout = QVBoxLayout(column)
            # the column holding the list already insets it
            layout.setContentsMargins(0, 0, 0, 0)
            # height to spare goes below the views, not between them
            layout.addStretch()
            self._rendered_object.setWidget(column)
            self.refresh()

    @staticmethod
    def _refresh_item_views(
        view: ListView[Any], rendered_object: QScrollArea, value: list[View]
    ) -> None:
        column = rendered_object.widget()
        widgets: list[QWidget] = []
        removed: set[QWidget] = set()
        for item_view in value:
            if item_view.renderer is None:
                item_view.render(RendererType.QT)  # a record's view built since
            widget = _widget_of(item_view)
            if widget is not None:
                if widget.parentWidget() is not column:  # not in the list yet
                    # its dialogs open over the window, not in the list, and go with its record
                    _adopt_dialogs(item_view, widget)
                widgets.append(widget)
        layout = None if column is None else column.layout()
        assert isinstance(layout, QVBoxLayout)
        # the views, ahead of the stretch under them
        while layout.count() > 1:
            item = layout.takeAt(0)
            widget = None if item is None else item.widget()
            if widget is not None and widget not in widgets:
                # its record is gone. It stays the column's until Qt deletes it: PyQt gives a
                # widget without a parent back to Python, which deletes it with its renderer
                widget.hide()
                widget.deleteLater()
                removed.add(widget)
        for index, widget in enumerate(widgets):
            layout.insertWidget(index, widget)
        _put_in_tab_order(rendered_object, widgets)
        if len(removed) > 0:
            shown = {id(item_view) for item_view in value}
            gone = [each for each in view.item_views if id(each) not in shown]
            _forget_removed(gone, removed)


def _put_in_tab_order(area: QScrollArea, widgets: list[QWidget]) -> None:
    """Make Tab reach the `widgets` of a list in their order, from `area`, which shows them.

    Qt puts a new widget after all those of the window, whatever its place in the layout: a
    record's, or a field of a tab that opens later.
    """
    stops: dict[QWidget, list[QWidget]] = {widget: [] for widget in widgets}
    ahead: dict[QWidget, QWidget] = {}  # what Tab leaves to reach each one
    column = area.widget()
    assert column is not None
    last: QWidget = area
    # the whole window: the fields of one widget need not follow each other in Tab's order, as
    # `setTabOrder` moves one field, not the widget around it
    each = area.nextInFocusChain()
    while each is not None and each is not area:
        # Qt ignores the others, such as a label, in `setTabOrder`
        if each.focusPolicy() != Qt.FocusPolicy.NoFocus:
            if column.isAncestorOf(each):
                around = each
                while (parent := around.parentWidget()) is not None and parent is not column:
                    around = parent
                if around in stops:  # not one removed, which Qt deletes later
                    stops[around].append(each)
                    ahead[each] = last
            last = each
        each = each.nextInFocusChain()
    last = area
    is_out_of_place = False
    for stop in itertools.chain.from_iterable(stops.values()):
        # all those after the first one out of place: a move changes what Tab leaves to reach them
        is_out_of_place = is_out_of_place or ahead[stop] is not last
        if is_out_of_place:
            QWidget.setTabOrder(last, stop)
        last = stop


def _forget_removed(views: list[View], removed: set[QWidget]) -> None:
    """Drop the renderers of `views` and of those under them that go with the `removed` widgets.

    The app can still hold one, and set its fields. A view that another record's view took
    stays: its widget is no longer under a removed one.
    """
    for view in views:
        _forget_removed(view.children_views, removed)
        parent: QObject | None = _object_of(view)
        while parent is not None and parent not in removed:
            parent = parent.parent()
        if parent is not None:
            view._drop_renderer()  # noqa: SLF001 (View's hook for this)


def _object_of(view: View) -> QObject | None:
    """Get the Qt object that shows `view`, such as an action's; None without one."""
    renderer = view.renderer
    if isinstance(renderer, RendererContainer):  # a form row's
        renderer = renderer.renderers[0]
    return renderer.qt_object if isinstance(renderer, QtWidgetRenderer) else None


def _tab_of(widget: QWidget) -> tuple[QTabWidget, int] | None:
    """Get the tab widget showing `widget` as a tab, and its tab's index; None outside one."""
    parent = widget.parentWidget()
    while parent is not None and not isinstance(parent, QTabWidget):
        parent = parent.parentWidget()
    if parent is None:
        return None
    index = parent.indexOf(widget)
    return None if index < 0 else (parent, index)


def _show_tab_badge(tab_widget: QTabWidget, index: int, title: str, badge: str) -> None:
    """Show the tab's badge after its title, and give screen readers both."""
    bar = tab_widget.tabBar()
    position = QTabBar.ButtonPosition.RightSide
    # None without a button, which PySide's stubs don't say
    label = cast("Optional[QWidget]", bar.tabButton(index, position))
    if badge == "":
        if label is not None:
            bar.setTabButton(index, position, None)
            label.deleteLater()
        bar.setAccessibleTabName(index, title)
        return
    # a new label each time: the tab bar sizes a button only when it is put on the tab, and
    # putting the same one again hides it
    new_label = plain_label()
    new_label.setText(badge)
    new_label.setStyleSheet(BADGE_STYLE.format(radius=new_label.fontMetrics().height() // 2))
    bar.setTabButton(index, position, new_label)
    if label is not None:
        label.deleteLater()
    bar.setAccessibleTabName(index, f"{title} {badge}")


class QtTabPageRenderer(QtWidgetRenderer[TabPage, QWidget]):
    """A tab's views in a column; its title, badge, visibility and enabled state are its tab's."""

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
            self._rendered_object = QWidget()
            QVBoxLayout(self._rendered_object).setContentsMargins(0, 0, 0, 0)
            # its dialogs, rendered already, open over the window before its views are built
            _adopt_dialogs(self._view, self._rendered_object)
            self.refresh()

    def build(self) -> None:
        """Build the tab's views, once: the first time the tab is shown."""
        assert self._rendered_object is not None
        layout = self._rendered_object.layout()
        assert isinstance(layout, QVBoxLayout)
        if layout.count() > 0:
            return
        # built apart, then shown with the tab: added to the tab, maybe on screen already,
        # each view would only show at the event loop's next turn
        content = QWidget()
        content_layout = QColumnLayout(content)
        filled = filled_view(self._view)
        for view in self._view.children_views:
            view.render(RendererType.QT)
            _add_content_widget(content_layout, view, filled)
        # height to spare goes below the views, not between them
        content_layout.add_spare_space()
        layout.addWidget(content)
        content.show()

    @staticmethod
    def _refresh_title(view: TabPage, rendered_object: QWidget, value: str) -> None:
        tab = _tab_of(rendered_object)
        if tab is not None:
            tab[0].setTabText(tab[1], plain_title(value))
            # the view holds the value once this returns
            _show_tab_badge(*tab, value, view.badge)  # screen readers read the title too

    @staticmethod
    def _refresh_badge(view: TabPage, rendered_object: QWidget, value: str) -> None:
        tab = _tab_of(rendered_object)
        if tab is not None:
            _show_tab_badge(*tab, view.title, value)

    @staticmethod
    def _refresh_tab_visible(_view: TabPage, rendered_object: QWidget, value: bool) -> None:
        # not the widget's own: only the current tab's shows
        tab = _tab_of(rendered_object)
        if tab is not None:
            tab[0].setTabVisible(tab[1], value)

    @staticmethod
    def _refresh_tab_enabled(_view: TabPage, rendered_object: QWidget, value: bool) -> None:
        rendered_object.setEnabled(value)
        tab = _tab_of(rendered_object)
        if tab is not None:
            tab[0].setTabEnabled(tab[1], value)


class QtTabsRenderer(QtWidgetRenderer[TabView, QTabWidget]):
    """A tab widget: the tabs in a row, the current one's views under them.

    A tab's views are built the first time it's shown, so many tabs don't slow the start.
    """

    #: read by `TabView`: it renders only the tab shown, and this renderer the others' views
    renders_on_demand = True

    def __init__(self, view: TabView) -> None:
        super().__init__(view)
        self._refresh_dispatcher["current_index"] = self._refresh_current_index

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = QTabWidget()
            for tab in self._view.tabs:
                assert isinstance(tab.renderer, QtTabPageRenderer)
                assert tab.renderer.qt_object is not None
                self._rendered_object.addTab(tab.renderer.qt_object, plain_title(tab.title))
                tab.renderer.refresh()  # its tab's state, now that it has one
            # once the tabs are in: adding the first one makes it current
            self._connect(self._rendered_object.currentChanged, self._update_current_index)
            self.refresh()

    def _refresh_current_index(
        self, _view: TabView, rendered_object: QTabWidget, value: int
    ) -> None:
        self._build_tab(value)
        rendered_object.setCurrentIndex(value)

    def _update_current_index(self, index: int) -> None:
        self._build_tab(index)
        take_tab(self, self._view, index)

    def _build_tab(self, index: int) -> None:
        tabs = self._view.tabs
        if 0 <= index < len(tabs):
            renderer = tabs[index].renderer
            assert isinstance(renderer, QtTabPageRenderer)
            renderer.build()


class QtGridRenderer(_QtLayoutRenderer[GridView]):
    """Views in a grid's cells: equally wide columns, rows as tall as their views."""

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = self._layout_widget()
            layout = QGridLayout(self._rendered_object)
            self._set_layout_margins(layout)
            for view, position in self._view.positioned_views:
                widget = _widget_of(view)
                if widget is not None:
                    # at the top, as in a row; with no share of a row, as wide as its content
                    alignment = Qt.AlignmentFlag.AlignTop
                    if view.default_stretch == 0:
                        alignment |= Qt.AlignmentFlag.AlignLeft
                    layout.addWidget(widget, *position, alignment)
            for column in range(self._view.column_count):
                layout.setColumnStretch(column, 1)
            # height to spare, next to a taller view, goes below the rows, not between them
            layout.setRowStretch(self._view.row_count, 1)
            self.refresh()


def _place_capped(widget: QWidget, height: int | None) -> None:
    """Keep whether `widget`, which scrolls within itself, is capped, and place it in its row."""
    widget.setProperty(CAPPED, height is not None)
    widget.updateGeometry()  # its size hint changes (`capped_hint`)
    place_in_row(widget)


def _cap_part(box: QWidget, part: QWidget, height: int | None) -> None:
    """Give `part` of `box`, such as a tree under its search, the most height `height`.

    None: the column's spare height. Capped, the box is no taller than its parts, rather
    than the column's spare height with a gap under them.
    """
    part.setMaximumHeight(_QWIDGETSIZE_MAX if height is None else height)
    layout = box.layout()
    assert layout is not None  # made with its widget
    layout.setSizeConstraint(
        QLayout.SizeConstraint.SetDefaultConstraint
        if height is None
        else QLayout.SizeConstraint.SetMinAndMaxSize
    )
    if height is None:
        box.setMaximumHeight(_QWIDGETSIZE_MAX)
    _place_capped(box, height)
    part.updateGeometry()
