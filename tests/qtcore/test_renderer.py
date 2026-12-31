"""Tests of what every Qt renderer shares."""

from __future__ import annotations

import gc
import weakref
from typing import TYPE_CHECKING

import pytest
from qtpy.QtCore import QEvent, QPoint, Qt
from qtpy.QtGui import (
    QTextDocument,
)
from qtpy.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QGroupBox,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QScrollArea,
    QTabBar,
    QTextBrowser,
    QToolButton,
    QWidget,
)

from composeui.core.application import _add_reference_to_signals
from composeui.core.registry import RendererType, create_renderer
from composeui.core.renderer import NoRenderedObjectError, RendererContainer
from composeui.core.view import (
    FormLabel,
    InputView,
    LabelView,
    Router,
    TabView,
)
from composeui.qtcore.qtrenderer import QtWidgetRenderer
from composeui.qtcore.widgets.qexpander import QExpander
from composeui.qtcore.widgets.qfiltertable import QFilterTable
from composeui.qtcore.widgets.qformlabel import QFormLabel
from examples.pipecatalogue import PipeCatalogueMainView
from tests.bookings import BookingMainView
from tests.charts import ChartPagesMainView
from tests.choices import ChoicesMainView
from tests.colorscales import ColorsMainView
from tests.console import RunMainView
from tests.datafiles import DataFileMainView
from tests.deck import DeckMainView
from tests.dialogs import DialogsMainView
from tests.enlarging import PIXEL, EnlargeMainView, EveryViewMainView
from tests.expander import RecordMainView
from tests.filling import (
    IMAGE_HEIGHT,
    LEAST_HEIGHT,
    LeastColumnMainView,
    LeastImageMainView,
    LeastNestedTabsMainView,
    PanesMainView,
)
from tests.formdialog import PipeMainView as EditedPipeMainView
from tests.grid import GridMainView
from tests.heatmaps import HeatmapsMainView
from tests.hours import HoursMainView
from tests.links import LinksMainView
from tests.listview import PIPES, PipeExpander, PipesMainView
from tests.markdown import HelpMainView
from tests.markup import MARKUP, MarkupMainView
from tests.menubutton import MenuButtonMainView
from tests.metrics import JobsMainView
from tests.passwords import ServerMainView
from tests.piecharts import PiesMainView
from tests.pipeform import PipeMainView
from tests.ranges import RangesMainView
from tests.ribbon import RibbonMainView
from tests.sidebar import SidebarMainView
from tests.splitter import SplitterMainView
from tests.statuszones import ZonesMainView
from tests.tables import (
    CellWidgetsMainView,
    RoomsDataMainView,
)
from tests.tabs import TabsMainView
from tests.toolbar import ToolBarMainView
from tests.translated import Size, TranslatedMainView
from tests.workers import WorkersMainView

if TYPE_CHECKING:
    from pytestqt.qtbot import QtBot

    from composeui.core.view import MainView, View

from tests.qtcore.support import _field_widget, _qt_widget, _widget


def test_a_failed_refresh_leaves_the_widget_s_signals_as_they_were(qtbot: QtBot) -> None:
    view = InputView(text="before")
    view.render(RendererType.QT)
    assert isinstance(view.renderer, QtWidgetRenderer)
    widget = view.renderer.qt_object
    assert isinstance(widget, QLineEdit)
    qtbot.addWidget(widget)
    with pytest.raises(AttributeError):
        view.renderer.refresh_attribute("no_such_attribute", 1)
    qtbot.keyClicks(widget, "!")
    assert view.text == "before!"
    widget.blockSignals(True)  # noqa: FBT003 (Qt's API)
    with pytest.raises(AttributeError):
        view.renderer.refresh_attribute("no_such_attribute", 1)
    assert widget.signalsBlocked()
    view.renderer.refresh()
    assert widget.signalsBlocked()


def test_a_view_rendered_alone_shows_and_hides_as_the_view_says(qtbot: QtBot) -> None:
    view = LabelView(text="Alone")
    view.render(RendererType.QT)
    label = _widget(view)
    qtbot.addWidget(label)
    assert not label.isVisible()  # no window of its own until the app shows it
    label.show()

    view.is_visible = False
    assert not label.isVisible()
    view.is_visible = True
    assert label.isVisible()


def _rendered_pipes_holding_their_main_view() -> tuple[PipesMainView, QWidget]:
    """Render pipes whose widgets' callbacks hold the main view, as an app's closures do.

    Built here, so the closures keep the main view: a `del` in the test would empty them.
    """
    view = PipesMainView()
    view.status_bar.timeout = 0  # no timer to clear the message
    _add_reference_to_signals(view, None)
    view.pipes.items = PIPES[:1]
    view.render(RendererType.QT)
    view.pipes.items = PIPES  # a record's view built after the render too
    for pipe in view.pipes.item_views:
        assert isinstance(pipe, PipeExpander)
        # fewer arguments than `toggled` emits, so the signal wraps it
        pipe.toggled.connect(lambda: view.status_bar.show_message("Toggled"))
    return view, _widget(view)


@pytest.mark.usefixtures("qtbot")  # its QApplication; not `addWidget`, which keeps the window
def test_a_window_s_widgets_run_the_callbacks_and_keep_none_of_its_views() -> None:
    view, window = _rendered_pipes_holding_their_main_view()
    expander = _widget(view.pipes.item_views[-1])
    assert isinstance(expander, QExpander)
    expander.header.click()
    assert view.status_bar.message == "Toggled"
    reference = weakref.ref(view)

    del view
    gc.collect()

    # the window lives on, but its slots hold the views weakly: it can't keep the app alive
    assert reference() is None
    window.deleteLater()


def test_a_callback_s_error_on_a_widget_s_signal_is_reported_and_the_next_ones_run(
    qtbot: QtBot,
) -> None:
    view = PipeMainView()
    view.render(RendererType.QT)
    insulated = view.pages.inputs.pipe_form.insulated
    checkbox = _field_widget(insulated)
    assert isinstance(checkbox, QCheckBox)
    toggled: list[bool] = []

    def fail() -> None:
        msg = "No insulation"
        raise ValueError(msg)

    insulated.toggled.connect(fail)
    insulated.toggled.connect(toggled.append)

    with qtbot.capture_exceptions() as exceptions:
        checkbox.click()

    # as when each callback was a slot of its own
    assert [str(error) for _, error, _ in exceptions] == ["No insulation"]
    assert toggled == [True]


@pytest.mark.usefixtures("qtbot")
def test_a_call_for_the_main_thread_is_dropped_once_its_renderer_is_collected() -> None:
    called: list[str] = []
    gone = LabelView()
    gone.render(RendererType.QT)
    kept = LabelView()
    kept.render(RendererType.QT)
    assert gone.renderer is not None
    assert kept.renderer is not None
    gone.renderer.call_on_main_thread(lambda: called.append("gone"))
    kept.renderer.call_on_main_thread(lambda: called.append("kept"))

    del gone  # e.g. the main view a reload replaced
    gc.collect()
    QApplication.processEvents()

    assert called == ["kept"]


def test_a_language_set_once_rendered_relabels_the_widgets(qtbot: QtBot) -> None:
    view = TranslatedMainView()
    view.render(RendererType.QT)
    size = view.shape.size
    seen: list[object] = []
    size.value_changed.connect(seen.append)

    view.set_language("fr")

    group = view.shape.renderer
    assert isinstance(group, QtWidgetRenderer)
    assert isinstance(group.qt_object, QGroupBox)
    assert group.qt_object.title() == "Forme"
    combobox = _field_widget(size)
    assert isinstance(combobox, QComboBox)
    assert [combobox.itemText(i) for i in range(combobox.count())] == ["Petite", "Grande"]
    assert combobox.currentText() == "Grande"
    assert size.value is Size.LARGE
    assert seen == []
    assert isinstance(view.renderer, QtWidgetRenderer)
    window = view.renderer.qt_object
    assert isinstance(window, QMainWindow)
    assert [action.text() for action in window.menuBar().actions()] == ["Fichier"]


def _shown_tool_tip(widget: QWidget) -> str:
    """Get the text a tooltip shows: Qt reads one with a tag as HTML."""
    document = QTextDocument()
    document.setHtml(widget.toolTip())
    return document.toPlainText()


def test_a_text_like_html_shows_as_it_is(qtbot: QtBot) -> None:
    """A label or a tooltip reads a text with a tag as HTML; a `<none>` there shows nothing."""
    view = MarkupMainView()
    view.render(RendererType.QT)
    qtbot.addWidget(_qt_widget(view))

    note = _qt_widget(view.note)
    assert isinstance(note, QLabel)
    assert note.textFormat() == Qt.TextFormat.PlainText
    assert isinstance(view.form.name.renderer, RendererContainer)
    label_renderer = view.form.name.renderer.get_renderer("label")
    assert isinstance(label_renderer, QtWidgetRenderer)
    label = label_renderer.qt_object
    assert isinstance(label, QFormLabel)
    assert label.text_label.textFormat() == Qt.TextFormat.PlainText
    assert _shown_tool_tip(label.help_button) == MARKUP
    assert view.form.name.label == FormLabel(MARKUP, MARKUP)  # read back as set, not escaped
    help_browser = _qt_widget(view.help)
    assert isinstance(help_browser, QTextBrowser)
    assert help_browser.toPlainText().strip() == MARKUP  # raw HTML is text, as on the web
    box = _qt_widget(view.notes)
    assert isinstance(box, QFilterTable)
    (chip,) = box.bar.chips
    assert _shown_tool_tip(chip.open_button) == f"Edit the filter on {MARKUP}"

    view.warning.open()
    dialog = _qt_widget(view.warning)
    assert isinstance(dialog, QMessageBox)
    assert dialog.textFormat() == Qt.TextFormat.PlainText
    view.warning.reject()


def _show_every_page_and_tab(view: View) -> None:
    """Show each page of `view`'s routers and each tab of its tab views: Qt builds them."""
    for child_view in view.children_views:
        if isinstance(child_view, Router):
            for page in child_view.pages:
                child_view.navigate(page.route)
        elif isinstance(child_view, TabView):
            for index in range(len(child_view.tabs)):
                child_view.current_index = index
        _show_every_page_and_tab(child_view)


def _widgets_of(view: View) -> list[object]:
    """Get the widgets of `view` and of its children, depth first."""
    renderer = view.renderer
    if isinstance(renderer, RendererContainer):
        widgets: list[object] = []
        for part in renderer.renderers:
            assert isinstance(part, QtWidgetRenderer)
            widgets.append(part.qt_object)
    else:
        widgets = [getattr(renderer, "qt_object", None)]
    for child_view in view.children_views:
        widgets.extend(_widgets_of(child_view))
    return widgets


@pytest.mark.parametrize(
    "main_view_type",
    [
        PipeMainView,
        PipeCatalogueMainView,
        ChartPagesMainView,
        DialogsMainView,
        GridMainView,
        PipesMainView,
        RecordMainView,
        SidebarMainView,
        SplitterMainView,
        TabsMainView,
        ToolBarMainView,
        RibbonMainView,
        MenuButtonMainView,
        CellWidgetsMainView,
        RoomsDataMainView,
        HelpMainView,
        RunMainView,
        JobsMainView,
        ColorsMainView,
        PiesMainView,
        BookingMainView,
        DataFileMainView,
        EditedPipeMainView,
        HoursMainView,
        WorkersMainView,
        ChoicesMainView,
        RangesMainView,
        DeckMainView,
        LinksMainView,
        HeatmapsMainView,
        ZonesMainView,
        ServerMainView,
    ],
)
def test_a_main_view_rendered_again_keeps_every_widget(
    qtbot: QtBot, main_view_type: type[MainView]
) -> None:
    view = main_view_type()
    view.render(RendererType.QT)
    qtbot.addWidget(_widget(view))
    _show_every_page_and_tab(view)  # built once shown: all of them, to keep them all
    before = _widgets_of(view)

    view.render(RendererType.QT)

    after = _widgets_of(view)
    assert [id(widget) for widget in after] == [id(widget) for widget in before]


def test_a_view_shown_before_its_widget_is_built_raises(qtbot: QtBot) -> None:
    view = LabelView()
    renderer = create_renderer(RendererType.QT, "label", view)
    assert renderer is not None
    view.renderer = renderer

    with pytest.raises(NoRenderedObjectError):
        view.text = "Too early"
    with pytest.raises(NoRenderedObjectError):
        renderer.refresh()


def test_a_signal_disconnected_hears_its_widget_no_more(qtbot: QtBot) -> None:
    view = InputView()
    view.render(RendererType.QT)
    field = _widget(view)
    qtbot.addWidget(field)
    edits: list[str] = []
    view.text_edited.connect(edits.append)
    field.show()
    field.setFocus()

    view.text_edited.disconnect()
    qtbot.keyClicks(field, "a")

    assert edits == []
    assert view.text == "a"  # the field still gives the view its text


def _shown_window(qtbot: QtBot, view: MainView) -> QWidget:
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.resize(800, 600)
    window.show()
    qtbot.waitExposed(window)
    # Escape is a shortcut of the window: Qt runs it only in the active one
    window.activateWindow()
    qtbot.waitUntil(lambda: QApplication.activeWindow() is window)
    return window


def _enlarge_button(
    widget: QWidget, texts: tuple[str, str] = ("Enlarge", "Restore")
) -> QToolButton:
    """Get the button enlarging the view of `widget`, saying one of its `texts`."""
    (button,) = [
        button for button in widget.findChildren(QToolButton) if button.accessibleName() in texts
    ]
    return button


def _fills_window(widget: QWidget, window: QWidget) -> bool:
    """Tell whether `widget` takes the height of `window`'s central area, but its margins."""
    assert isinstance(window, QMainWindow)
    central = window.centralWidget()
    assert central is not None
    return widget.height() > central.height() * 9 // 10


_ENLARGED_VIEWS = [
    "chart",
    "pie",
    "heatmap",
    "image",
    "map",
    "table",
    "source_table",
    "console",
    "editor",
]


@pytest.mark.parametrize("name", _ENLARGED_VIEWS)
def test_a_view_enlarged_takes_the_window_s_height_then_its_own_again(
    qtbot: QtBot, name: str
) -> None:
    view = EveryViewMainView()
    window = _shown_window(qtbot, view)
    widget = _widget(getattr(view, name))
    others = [_widget(getattr(view, other)) for other in _ENLARGED_VIEWS if other != name]
    own = widget.height()

    qtbot.mouseClick(_enlarge_button(widget), Qt.MouseButton.LeftButton)

    qtbot.waitUntil(lambda: _fills_window(widget, window))
    assert not any(other.isVisible() for other in others)
    assert _enlarge_button(widget).accessibleName() == "Restore"

    qtbot.mouseClick(_enlarge_button(widget), Qt.MouseButton.LeftButton)

    qtbot.waitUntil(lambda: widget.height() == own)
    assert all(other.isVisible() for other in others)
    assert _enlarge_button(widget).accessibleName() == "Enlarge"


def _page_area(widget: QWidget) -> QScrollArea:
    """Get the scroll area of the page that shows `widget`."""
    area: QWidget | None = widget
    while not isinstance(area, QScrollArea):
        assert area is not None
        area = area.parentWidget()
    return area


def _places(window: QWidget, view: EnlargeMainView) -> list[object]:
    """Get where the chart and its neighbours are in the window, and how far the page scrolled."""
    page = view.router.results
    widgets = [_widget(page.table), _widget(page.row.left), _widget(page.after)]
    widgets.append(_widget(page.row.chart))  # back at its row's top, at its own height
    area = _page_area(_widget(page.row.chart))
    return [
        *((widget.mapTo(window, QPoint()), widget.size()) for widget in widgets),
        area.verticalScrollBar().value(),
    ]


def test_an_enlarged_chart_goes_back_where_it_was_on_its_page_scrolled_as_it_was(
    qtbot: QtBot,
) -> None:
    view = EnlargeMainView()
    window = _shown_window(qtbot, view)
    # taller than the chart asks for once enlarged (480 pixels): only filling the window fits
    window.resize(800, 900)
    page = view.router.results
    chart = _widget(page.row.chart)
    bar = _page_area(chart).verticalScrollBar()
    qtbot.waitUntil(lambda: bar.maximum() > 0)
    bar.setValue(bar.maximum())  # at its end: a page laid out shorter would scroll back
    places = _places(window, view)

    qtbot.mouseClick(_enlarge_button(chart), Qt.MouseButton.LeftButton)
    # in its row, at the row's top: as tall as the window all the same
    qtbot.waitUntil(lambda: _fills_window(chart, window))
    assert not _widget(page.table).isVisible()
    qtbot.keyClick(chart, Qt.Key.Key_Escape)

    qtbot.waitUntil(lambda: _places(window, view) == places)
    assert _enlarge_button(chart).accessibleName() == "Enlarge"


def test_an_enlarged_view_goes_back_as_its_page_changes_or_its_button_goes(qtbot: QtBot) -> None:
    view = EnlargeMainView()
    window = _shown_window(qtbot, view)
    page = view.router.results
    chart = _widget(page.row.chart)
    places = _places(window, view)

    qtbot.mouseClick(_enlarge_button(chart), Qt.MouseButton.LeftButton)
    view.router.navigate("other")
    view.router.navigate("results")
    qtbot.waitUntil(lambda: _places(window, view) == places)
    assert _widget(page.after).isVisible()
    assert _enlarge_button(chart).accessibleName() == "Enlarge"

    qtbot.mouseClick(_enlarge_button(chart), Qt.MouseButton.LeftButton)
    page.row.chart.can_enlarge = False
    qtbot.waitUntil(lambda: _places(window, view) == places)
    assert _widget(page.after).isVisible()
    assert not _enlarge_button(chart).isVisible()


@pytest.mark.parametrize("disabled", ["chart", "row"])
def test_an_enlarged_view_goes_back_once_it_or_a_view_around_it_is_disabled(
    qtbot: QtBot, disabled: str
) -> None:
    view = EnlargeMainView()
    window = _shown_window(qtbot, view)
    page = view.router.results
    chart = _widget(page.row.chart)
    places = _places(window, view)
    qtbot.mouseClick(_enlarge_button(chart), Qt.MouseButton.LeftButton)
    assert _enlarge_button(chart).accessibleName() == "Restore"

    # disabled, its button and Escape could no longer put it back
    (page.row.chart if disabled == "chart" else page.row).is_enabled = False

    qtbot.waitUntil(lambda: _places(window, view) == places)
    assert _widget(page.after).isVisible()
    assert _enlarge_button(chart).accessibleName() == "Enlarge"


def test_a_view_hidden_while_another_is_enlarged_stays_hidden_once_it_is_back(
    qtbot: QtBot,
) -> None:
    view = EnlargeMainView()
    _shown_window(qtbot, view)
    page = view.router.results
    chart = _widget(page.row.chart)
    qtbot.mouseClick(_enlarge_button(chart), Qt.MouseButton.LeftButton)

    page.after.is_visible = False
    qtbot.keyClick(chart, Qt.Key.Key_Escape)

    qtbot.waitUntil(lambda: _widget(page.row.left).isVisible())
    assert not _widget(page.after).isVisible()


def test_escape_in_an_enlarged_table_s_search_empties_it_first(qtbot: QtBot) -> None:
    view = EnlargeMainView()
    _shown_window(qtbot, view)
    table = _widget(view.router.results.table)
    assert isinstance(table, QFilterTable)
    qtbot.mouseClick(_enlarge_button(table), Qt.MouseButton.LeftButton)
    search = table.bar.search
    search.setFocus()
    qtbot.keyClicks(search, "Run 3")

    qtbot.keyClick(search, Qt.Key.Key_Escape)
    assert search.text() == ""
    assert _enlarge_button(table).accessibleName() == "Restore"

    qtbot.keyClick(search, Qt.Key.Key_Escape)
    assert _enlarge_button(table).accessibleName() == "Enlarge"


def test_the_enlarge_button_says_the_view_s_texts_of_each_state(qtbot: QtBot) -> None:
    view = EnlargeMainView()
    _shown_window(qtbot, view)
    chart = view.router.results.row.chart
    widget = _widget(chart)

    texts = ("Agrandir", "Réduire")

    chart.enlarge_text, chart.restore_text = texts
    assert _enlarge_button(widget, texts).accessibleName() == "Agrandir"

    qtbot.mouseClick(_enlarge_button(widget, texts), Qt.MouseButton.LeftButton)
    assert _enlarge_button(widget, texts).accessibleName() == "Réduire"


@pytest.mark.parametrize("deleted", [False, True], ids=["removed", "deleted"])
def test_a_record_removed_while_another_s_chart_is_enlarged_shows_no_more(
    qtbot: QtBot, deleted: bool
) -> None:
    view = EnlargeMainView()
    window = _shown_window(qtbot, view)
    view.router.navigate("other")
    charts = view.router.other.charts
    charts.items = ["First", "Second"]
    first, second = (_widget(record) for record in charts.item_views)
    qtbot.waitUntil(lambda: first.isVisible() and second.isVisible())
    qtbot.mouseClick(_enlarge_button(first), Qt.MouseButton.LeftButton)
    assert not second.isVisible()

    charts.items = ["First"]
    # Qt deletes the removed record's widget later: put the chart back before, or after
    if deleted:
        gone: list[bool] = []
        second.destroyed.connect(lambda: gone.append(True))
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        assert gone
    qtbot.mouseClick(_enlarge_button(first), Qt.MouseButton.LeftButton)

    assert _enlarge_button(first).accessibleName() == "Enlarge"
    assert [widget for widget in QApplication.topLevelWidgets() if widget.isVisible()] == [window]


def test_an_enlarged_image_that_fills_its_pane_fills_it_again_once_back(qtbot: QtBot) -> None:
    view = PanesMainView()
    picture = view.router.panes.panes.picture
    picture.image = PIXEL
    picture.can_enlarge = True
    _shown_window(qtbot, view)
    label = _widget(picture)
    qtbot.waitUntil(lambda: label.height() > 3 * IMAGE_HEIGHT)
    filled = label.height()

    qtbot.mouseClick(_enlarge_button(label), Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: label.height() > filled)
    qtbot.mouseClick(_enlarge_button(label), Qt.MouseButton.LeftButton)

    qtbot.waitUntil(lambda: label.height() == filled)
    # drawn as large as its pane again, not at its own height: a square at the pane's top left,
    # as wide or as tall as the pane
    drawn = label.grab().toImage()
    side = min(label.width(), filled)
    assert drawn.pixelColor(side // 2, side // 2).name() == "#ff0000"


def test_an_image_enlarged_in_a_window_under_its_least_height_fits_the_window(
    qtbot: QtBot,
) -> None:
    view = LeastImageMainView()
    window = _shown_window(qtbot, view)
    window.resize(800, 500)
    label = _widget(view.picture)
    qtbot.waitUntil(lambda: label.height() == LEAST_HEIGHT)

    qtbot.mouseClick(_enlarge_button(label), Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: label.height() < 500)
    qtbot.mouseClick(_enlarge_button(label), Qt.MouseButton.LeftButton)

    qtbot.waitUntil(lambda: label.height() == LEAST_HEIGHT)


def test_a_console_enlarged_in_nested_tabs_that_scroll_gives_back_their_tab_bars(
    qtbot: QtBot,
) -> None:
    view = LeastNestedTabsMainView()
    window = _shown_window(qtbot, view)
    window.resize(800, 500)  # shorter than the console: the content scrolls
    console = view.tabs.run.tabs.log.log
    console.can_enlarge = True
    box = _widget(console)
    qtbot.waitUntil(lambda: box.height() >= LEAST_HEIGHT)
    own = box.height()

    qtbot.mouseClick(_enlarge_button(box), Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: box.height() < LEAST_HEIGHT)
    assert [bar.isVisible() for bar in window.findChildren(QTabBar)] == [False, False]
    qtbot.mouseClick(_enlarge_button(box), Qt.MouseButton.LeftButton)

    qtbot.waitUntil(lambda: box.height() == own)
    assert [bar.isVisible() for bar in window.findChildren(QTabBar)] == [True, True]


def test_a_view_enlarged_in_a_column_of_a_least_height_fits_a_shorter_window(
    qtbot: QtBot,
) -> None:
    view = LeastColumnMainView()
    window = _shown_window(qtbot, view)
    window.resize(800, 500)
    column, label = _widget(view.column), _widget(view.column.picture)
    qtbot.waitUntil(lambda: column.height() == LEAST_HEIGHT)

    qtbot.mouseClick(_enlarge_button(label), Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: 400 < label.height() < 500)
    qtbot.mouseClick(_enlarge_button(label), Qt.MouseButton.LeftButton)

    qtbot.waitUntil(lambda: (column.height(), label.height()) == (LEAST_HEIGHT, IMAGE_HEIGHT))
