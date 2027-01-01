"""Tests of the Qt containers: pages, rows, grids, splitters, expanders, tabs and lists."""

from __future__ import annotations

import io
from typing import TYPE_CHECKING, Any

import attrs
import pytest
from PIL import Image
from qtpy.QtCore import QEvent, QPoint, QRect, Qt
from qtpy.QtGui import QColor
from qtpy.QtWidgets import (
    QApplication,
    QGridLayout,
    QGroupBox,
    QLabel,
    QMainWindow,
    QScrollArea,
    QSplitter,
    QTabBar,
    QTabWidget,
    QTextBrowser,
    QToolButton,
    QWidget,
)
from typing_extensions import override

from composeui.core.registry import RendererType
from composeui.core.theme import Palette, Theme
from composeui.core.view import (
    FormInputView,
    FormView,
    Frame,
    LabelView,
    ListView,
    MainView,
    SplitterView,
    TabView,
    Tone,
    VerticalView,
    child,
    define_view,
)
from composeui.qtcore._renderers.actions import QtActionRenderer
from composeui.qtcore.qtrenderer import QtWidgetRenderer
from composeui.qtcore.style import AppStylesheet
from composeui.qtcore.widgets.qconsole import QConsoleBox
from composeui.qtcore.widgets.qexpander import QExpander
from composeui.qtcore.widgets.qpagearea import QPageArea
from composeui.qtcore.widgets.qsearchtree import QSearchTree
from composeui.qtcore.widgets.qsourcetable import QDataFilterTable
from composeui.qtcore.widgets.qtexteditor import QTextEditorBox
from examples.pipecatalogue import PipeCatalogueMainView
from tests.filling import (
    CONSOLE_HEIGHT,
    IMAGE_HEIGHT,
    LEAST_HEIGHT,
    LEAST_ROUTES,
    FilledNotesMainView,
    LeastLogMainView,
    LeastMainView,
    LeastTabsMainView,
    LogMainView,
    PanesMainView,
)
from tests.frames import FramedMainView, ToneColumn, TonedFramesMainView
from tests.grid import GridMainView
from tests.horizontal import (
    ROW_CAP,
    AlignedMainView,
    ButtonsMainView,
    CappedRowMainView,
    HorizontalMainView,
    ManyButtonsMainView,
    ManyStartButtons,
)
from tests.listview import PIPES, Pipe, PipesMainView
from tests.markdown import HelpMainView
from tests.pages import (
    ColumnsMainView,
    DocumentSidebarMainView,
    DocumentTabMainView,
    NotesMainView,
    PagesMainView,
)
from tests.partial import PartialMainView, UnregisteredView
from tests.pipeform import PipeMainView
from tests.splitter import SplitterMainView, VerticalSplitterMainView
from tests.tabs import TabsMainView
from tests.vertical import VerticalMainView

if TYPE_CHECKING:
    from collections.abc import Callable

    from pytestqt.qtbot import QtBot

    from composeui.core.view import View
    from composeui.qtcore.theme import AppTheme

from tests.qtcore.support import _field_widget, _widget


def test_a_layout_s_frame_encloses_its_contents_also_once_its_title_is_translated(
    qtbot: QtBot,
) -> None:
    view = FramedMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.show()

    row, grid, column = (_widget(layout) for layout in (view.row, view.grid, view.column))
    table = _widget(view.row.narrow)
    assert row.isAncestorOf(table)
    assert table.isVisible()
    assert grid.isAncestorOf(_widget(view.grid.button))
    assert column.isAncestorOf(_widget(view.column.button))
    first_children = (table, _widget(view.grid.first), _widget(view.column.table))
    for box, first in zip((row, grid, column), first_children):
        assert isinstance(box, QGroupBox)
        assert first.geometry().left() > box.contentsRect().left()
        assert first.geometry().top() > box.contentsRect().top()
    view.set_language("fr")
    assert _widget(view.row) is row
    assert row.isAncestorOf(table)
    assert table.isVisible()


def _left_edge(window: QWidget, box: QWidget) -> list[QColor]:
    """Get the colors from 2 pixels left of the box to 3 inside, at its middle height."""
    corner = box.mapTo(window, QPoint(-2, 0))
    image = window.grab(QRect(corner, box.size())).toImage()
    return [image.pixelColor(x, image.height() // 2) for x in range(5)]


def _shown_frames(qtbot: QtBot, view: TonedFramesMainView) -> QWidget:
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.resize(500, 300)
    window.show()
    qtbot.waitExposed(window)
    return window


@pytest.mark.parametrize(
    ("tone", "color", "alphas"),
    [
        (Tone.NEUTRAL, "base_content", (90, 16)),  # the text's color, faint
        (Tone.INFO, "info", (255, 26)),
        (Tone.SUCCESS, "success", (255, 26)),
        (Tone.WARNING, "warning", (255, 26)),
        (Tone.ERROR, "error", (255, 26)),
    ],
)
def test_a_frame_of_a_tone_takes_its_color_in_each_scheme_and_a_frame_inside_keeps_its_own(
    qtbot: QtBot,
    themed: Callable[..., AppTheme],
    tone: Tone,
    color: str,
    alphas: tuple[int, int],
) -> None:
    """`alphas`: the opacities of the color in the border and in the background, out of 255."""
    border_alpha, background_alpha = alphas
    light = {"base_content": "#1f2937", "info": "#1d4ed8", "success": "#15803d"}
    light.update({"warning": "#b45309", "error": "#b91c1c"})
    dark = {"base_content": "#e5e7eb", "info": "#93c5fd", "success": "#86efac"}
    dark.update({"warning": "#fcd34d", "error": "#fca5a5"})
    # the texts on the colors, as the theme checks that they read
    on_light = {f"{name}_content": "#ffffff" for name in ("info", "success", "warning", "error")}
    on_dark = {f"{name}_content": "#000000" for name in ("info", "success", "warning", "error")}
    themed(Theme(light=Palette(**light, **on_light), dark=Palette(**dark, **on_dark)))
    view = TonedFramesMainView(toned=ToneColumn(frame=Frame(title="State", tone=tone)))
    window = _shown_frames(qtbot, view)
    frame, inside = _widget(view.toned), _widget(view.toned.details)

    def rgb(color: QColor) -> tuple[int, int, int]:
        return color.red(), color.green(), color.blue()

    def is_under(shown: QColor, base: QColor, tone_color: str, alpha: int) -> bool:
        """Tell whether `shown` is `base` under `tone_color` of opacity `alpha` out of 255."""
        top = rgb(QColor(tone_color))
        expected = [under + (over - under) * alpha / 255 for under, over in zip(rgb(base), top)]
        # within 5: a faint border's pixel lies half over the background, half out of it
        return all(abs(a - b) <= 5 for a, b in zip(rgb(shown), expected))

    def shows(colors: dict[str, str]) -> bool:
        outside, _, border, _, background = _left_edge(window, frame)
        return is_under(background, outside, colors[color], background_alpha) and is_under(
            border, background, colors[color], border_alpha
        )

    assert shows(light)
    # a plain frame inside: not of the tone's color
    assert all(pixel.name() != light[color] for pixel in _left_edge(window, inside))

    app = QApplication.instance()
    assert isinstance(app, QApplication)
    app.styleHints().colorSchemeChanged.emit(Qt.ColorScheme.Dark)
    assert shows(dark)


@pytest.mark.parametrize("style", ["theme", "stylesheet", "none"])
def test_an_app_s_stylesheet_changes_the_colors_of_a_tone(
    qtbot: QtBot, themed: Callable[..., AppTheme], style: str
) -> None:
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    stylesheet = 'QGroupBox[cuiTone="error"] { border: 1px solid #0000ff; }'
    if style == "theme":
        themed(Theme(), stylesheet)
    elif style == "stylesheet":
        AppStylesheet(app, stylesheet)
    view = TonedFramesMainView()
    window = _shown_frames(qtbot, view)

    # the app's own, else the tone's color without a theme
    border = _left_edge(window, _widget(view.toned))[2].name()
    assert border == ("#dc2626" if style == "none" else "#0000ff")
    # the other tones as they were
    assert _left_edge(window, _widget(view.neutral))[2].name() != "#0000ff"


def test_markdown_takes_the_spare_height_of_the_window(qtbot: QtBot) -> None:
    view = HelpMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    assert isinstance(window, QMainWindow)
    qtbot.addWidget(window)
    window.resize(800, 600)
    window.show()
    qtbot.waitExposed(window)
    renderer = view.help.renderer
    assert isinstance(renderer, QtWidgetRenderer)
    browser = renderer.qt_object
    assert isinstance(browser, QTextBrowser)
    # it scrolls within itself: down to the status bar, no empty space under it
    browser_bottom = browser.mapTo(window, browser.rect().bottomLeft()).y()
    assert window.statusBar().geometry().top() - browser_bottom < 30


def test_a_page_s_markdown_takes_the_spare_height_of_the_window(qtbot: QtBot) -> None:
    view = PipeMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    assert isinstance(window, QMainWindow)
    qtbot.addWidget(window)
    window.resize(800, 600)
    window.show()
    qtbot.waitExposed(window)
    view.pages.navigate("help")
    browser = _widget(view.pages.help.help)
    # its page, under the pages' toolbar, down to the status bar: no empty space under it
    qtbot.waitUntil(
        lambda: (
            window.statusBar().geometry().top()
            - browser.mapTo(window, browser.rect().bottomLeft()).y()
            < 30
        )
    )


def test_a_window_asks_for_its_page_s_size_and_scrolls_a_wider_page(qtbot: QtBot) -> None:
    view = PipeMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)
    page = _widget(view.pages.inputs)
    assert isinstance(page, QScrollArea)
    column = page.widget()
    assert column is not None

    # room for the whole page, as without scrolling: Qt opens a window at its size hint, up
    # to a share of the screen
    assert window.sizeHint().height() > column.sizeHint().height()
    # narrower than its fields: they scroll sideways, rather than being cut on the right
    window.setMinimumWidth(100)
    window.resize(100, window.height())
    qtbot.waitUntil(page.horizontalScrollBar().isVisible)


def test_a_page_taller_than_the_window_scrolls_rather_than_squeezing_its_views(
    qtbot: QtBot,
) -> None:
    view = NotesMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.resize(800, 480)
    window.show()
    qtbot.waitExposed(window)
    expander = _widget(view.router.notes.notes)
    assert isinstance(expander, QExpander)
    notes = _widget(view.router.notes.notes.notes)

    expander.header.click()

    # every line shown, as on the web: the page grows past the window, and scrolls
    qtbot.waitUntil(lambda: notes.height() == notes.sizeHint().height())
    page = _widget(view.router.notes)
    assert isinstance(page, QScrollArea)
    assert page.verticalScrollBar().isVisible()


def test_a_long_label_wraps_to_its_page_s_width_rather_than_widening_it(qtbot: QtBot) -> None:
    view = PagesMainView()
    view.router.results.total.text = " ".join(["A sentence longer than the window is wide."] * 8)
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.resize(800, 480)
    window.show()
    qtbot.waitExposed(window)
    view.router.navigate("results")
    page = _widget(view.router.results)
    assert isinstance(page, QScrollArea)
    label = _widget(view.router.results.total)
    assert isinstance(label, QLabel)

    # every word in view, on several lines: no sideways scroll to read the end of the text
    qtbot.waitUntil(lambda: label.height() >= 2 * label.fontMetrics().height())
    assert page.horizontalScrollBar().maximum() == 0
    assert label.mapTo(page, label.rect().topRight()).x() <= page.viewport().width()


def test_a_column_on_a_short_page_is_as_tall_as_its_views(qtbot: QtBot) -> None:
    view = ColumnsMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.resize(1100, 800)
    window.show()
    qtbot.waitExposed(window)
    page = view.router.header
    header, name = _widget(page.header), _widget(page.name)
    # the page's spare height goes under its views, not between its header and the field
    assert header.height() == header.sizeHint().height()
    header_bottom = header.mapTo(window, header.rect().bottomLeft()).y()
    assert name.mapTo(window, name.rect().topLeft()).y() - header_bottom < 20


@pytest.mark.parametrize(
    ("main_view_type", "document_of"),
    [
        (DocumentTabMainView, lambda view: view.tabs.document.help),
        (DocumentSidebarMainView, lambda view: view.side.help),
    ],
    ids=["tab", "sidebar"],
)
def test_a_document_takes_the_spare_height_of_its_tab_or_sidebar(
    qtbot: QtBot, main_view_type: type[MainView], document_of: Callable[[Any], View]
) -> None:
    view = main_view_type()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.resize(1100, 800)
    window.show()
    qtbot.waitExposed(window)
    browser = _widget(document_of(view))
    # it scrolls within itself: down to the bottom of the column holding it
    column = browser.parentWidget()
    assert column is not None
    qtbot.waitUntil(lambda: column.height() - browser.geometry().bottom() < 15)


def test_a_column_s_document_takes_the_spare_height_while_shown(qtbot: QtBot) -> None:
    view = ColumnsMainView()
    document = view.router.help.help.help
    document.is_visible = False
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.resize(1100, 800)
    window.show()
    qtbot.waitExposed(window)
    view.router.navigate("help")
    column, browser = _widget(view.router.help.help), _widget(document)

    # hidden when the page was built: the column is as tall as its title
    qtbot.waitUntil(lambda: column.height() == column.sizeHint().height())
    # shown: it scrolls within itself, down to the window's bottom
    document.is_visible = True
    qtbot.waitUntil(
        lambda: window.height() - browser.mapTo(window, browser.rect().bottomLeft()).y() < 40
    )
    # hidden again: the column gives the height back
    document.is_visible = False
    qtbot.waitUntil(lambda: column.height() == column.sizeHint().height())


def test_a_row_holding_a_list_and_a_tree_takes_the_spare_height_of_the_window(
    qtbot: QtBot,
) -> None:
    view = PipeCatalogueMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    assert isinstance(window, QMainWindow)
    qtbot.addWidget(window)
    window.resize(1100, 700)
    window.show()
    qtbot.waitExposed(window)
    browser = view.catalogue.browser
    tree, pipes = _widget(browser.tree), _widget(browser.pipes)
    # both scroll within themselves: as tall as the row, down to the window's bottom
    assert tree.height() == pipes.height()
    assert window.height() - pipes.mapTo(window, pipes.rect().bottomLeft()).y() < 40


def test_a_horizontal_view_shares_the_row_by_stretch(qtbot: QtBot) -> None:
    view = HorizontalMainView()
    view.render(RendererType.QT)
    assert isinstance(view.renderer, QtWidgetRenderer)
    window = view.renderer.qt_object
    assert isinstance(window, QMainWindow)
    qtbot.addWidget(window)
    window.resize(800, 600)
    window.show()
    qtbot.waitExposed(window)
    narrow, wide, row = (
        _widget(table).geometry() for table in (view.tables.narrow, view.tables.wide, view.tables)
    )

    assert narrow.top() == wide.top()
    assert narrow.right() < wide.left()
    assert wide.width() == pytest.approx(3 * narrow.width(), rel=0.02)
    # the hidden table takes no share: the two shown span the row
    assert narrow.left() == 0
    assert wide.right() == row.width() - 1


def test_a_vertical_view_stacks_its_views_at_its_top(qtbot: QtBot) -> None:
    view = VerticalMainView()
    view.render(RendererType.QT)
    assert isinstance(view.renderer, QtWidgetRenderer)
    window = view.renderer.qt_object
    assert isinstance(window, QMainWindow)
    qtbot.addWidget(window)
    window.resize(800, 600)
    window.show()
    qtbot.waitExposed(window)
    column = view.tables.column
    table, button = (_widget(child).geometry() for child in (column.table, column.button))
    layout = _widget(column).layout()
    assert layout is not None

    assert table.top() == 0
    assert button.top() == table.bottom() + 1 + layout.spacing()
    # next to a taller table, the row's spare height is left below the column's views
    assert _widget(column).geometry().top() == _widget(view.tables.tall).geometry().top()
    assert button.bottom() < _widget(view.tables.tall).geometry().bottom()


def test_a_view_shorter_than_its_row_stays_at_the_row_s_top(qtbot: QtBot) -> None:
    view = VerticalMainView()
    # the table beside the column now the shorter of the two
    view.tables.tall.rows = [["Short"]]
    view.tables.column.table.rows = [[str(i)] for i in range(10)]
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.resize(800, 600)
    window.show()
    qtbot.waitExposed(window)

    for height in (600, 900):
        window.resize(800, height)

        def resized(height: int = height) -> bool:
            return window.height() == height

        qtbot.waitUntil(resized)
        assert _widget(view.tables.tall).geometry().top() == 0


def test_a_grid_view_places_its_views_in_equally_wide_columns(qtbot: QtBot) -> None:
    view = GridMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.resize(900, 600)
    window.show()
    qtbot.waitExposed(window)
    grid = view.tables
    first, button, spanning = (
        _widget(child).geometry() for child in (grid.first, grid.button, grid.spanning)
    )
    layout = _widget(grid).layout()
    assert isinstance(layout, QGridLayout)
    gap = layout.horizontalSpacing()

    assert (first.left(), first.top(), button.top()) == (0, 0, 0)
    # the hidden table's column is kept: the button is in the third one
    assert button.left() == pytest.approx(2 * (first.width() + gap), abs=2)
    # as wide as its text, unlike the table filling its column
    assert button.width() < first.width() // 2
    # the next row starts below the taller of the views above it, spanning the columns
    assert spanning.top() == first.bottom() + 1 + layout.verticalSpacing()
    assert spanning.width() == pytest.approx(3 * first.width() + 2 * gap, abs=2)
    assert spanning.right() == _widget(grid).width() - 1


def test_buttons_with_no_share_pack_at_their_row_s_start_or_end(qtbot: QtBot) -> None:
    view = ButtonsMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.resize(800, 600)
    window.show()
    qtbot.waitExposed(window)

    for row, packed_at_end in (
        (view.start, False),
        (view.end, True),
        # the table with a share hidden: the free width still goes before the buttons
        (view.beside_hidden, True),
    ):
        first, second = (_widget(button).geometry() for button in (row.first, row.second))
        width = _widget(row).width()
        # as wide as their text, side by side
        assert first.width() == _widget(row.first).sizeHint().width()
        assert 0 < second.left() - first.right() < 20
        if packed_at_end:
            assert second.right() == width - 1
        else:
            assert first.left() == 0


def test_buttons_with_no_share_wrap_onto_lines_as_wide_as_their_row(qtbot: QtBot) -> None:
    view = ManyButtonsMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.resize(400, 600)
    window.show()
    qtbot.waitExposed(window)
    # the rows don't widen the window
    assert window.width() == 400

    top = 0
    for row, packed_at_end in (
        (view.start, False),
        (view.end, True),
        (view.beside.buttons, False),
    ):
        first, last = (_widget(button) for button in (row.buttons[0], row.buttons[-1]))
        width = _widget(row).width()
        assert width < window.width()
        boxes = [_widget(button).geometry() for button in row.buttons]
        # each as wide as its text, within the row: none cut off or squeezed
        assert all(
            box.width() == _widget(button).sizeHint().width()
            for box, button in zip(boxes, row.buttons)
        )
        assert all(box.left() >= 0 and box.right() <= width - 1 for box in boxes)
        # side by side, the last ones on another line, and the row as tall as its lines
        assert boxes[1].top() == boxes[0].top()
        assert last.geometry().top() > first.geometry().bottom()
        assert _widget(row).mapTo(window, QPoint(0, 0)).y() >= top
        top = last.mapTo(window, last.rect().bottomLeft()).y()
        if packed_at_end:
            assert last.geometry().right() == width - 1
        else:
            assert first.geometry().left() == 0
    # a note longer than the row wraps within it, its button beside or below it
    note, retry = _widget(view.noted.note), _widget(view.noted.retry)
    width = _widget(view.noted).width()
    assert note.geometry().right() <= width - 1
    assert note.height() >= 2 * note.fontMetrics().height()
    assert retry.geometry().right() <= width - 1
    top = max(widget.mapTo(window, widget.rect().bottomLeft()).y() for widget in (note, retry))
    assert _widget(view.below).mapTo(window, QPoint(0, 0)).y() > top


def test_a_framed_button_row_wraps_inside_its_padding(qtbot: QtBot) -> None:
    view = ManyButtonsMainView(start=ManyStartButtons(frame=Frame(title="Actions")))
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.resize(400, 600)
    window.show()
    qtbot.waitExposed(window)

    area = _widget(view.start).contentsRect()
    buttons = [_widget(button).geometry() for button in view.start.buttons]
    assert buttons[-1].top() > buttons[0].bottom()
    assert all(area.adjusted(1, 1, -1, -1).contains(button) for button in buttons)


def test_a_row_puts_a_view_shorter_than_it_at_its_middle_or_bottom(qtbot: QtBot) -> None:
    view = AlignedMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.resize(800, 600)
    window.show()
    qtbot.waitExposed(window)

    for row, centered in (
        (view.centered, True),
        (view.end, False),
        (view.shared, True),
        # the table with a share hidden: the views are in the middle of its free width
        (view.beside_hidden, True),
    ):
        row_widget = _widget(row)
        note, save = (
            QRect(_widget(of).mapTo(row_widget, QPoint(0, 0)), _widget(of).size())
            for of in (row.note, row.save)
        )
        assert note.height() < save.height()
        if centered:
            assert note.center().y() == pytest.approx(save.center().y(), abs=1)
        else:
            assert note.bottom() == save.bottom()
        if row is view.shared:
            # the note takes the row's free width
            assert note.left() == 0
            assert save.right() == row_widget.width() - 1
        elif centered:
            assert note.left() == pytest.approx(row_widget.width() - 1 - save.right(), abs=1)
        else:
            assert note.left() == 0


def test_a_list_view_keeps_its_records_widgets_and_the_window_s_height(
    qtbot: QtBot,
) -> None:
    view = PipesMainView()
    view.pipes.items = PIPES
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.show()

    height = window.minimumSizeHint().height()
    first = _widget(view.pipes.item_views[0])
    view.pipes.items = [*PIPES, *(Pipe(f"Pipe {number}", 1) for number in range(40))]
    assert _widget(view.pipes.item_views[0]) is first  # kept, not built again
    assert window.minimumSizeHint().height() == height


def test_a_tab_s_views_are_built_once_when_the_tab_first_shows(qtbot: QtBot) -> None:
    view = TabsMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.show()
    tabs = view.tabs
    tab_widget = _widget(tabs)
    assert isinstance(tab_widget, QTabWidget)
    bar = tab_widget.tabBar()
    assert tabs.history.created.renderer is None

    qtbot.mouseClick(bar, Qt.MouseButton.LeftButton, pos=bar.tabRect(1).center())
    created = _widget(tabs.history.created)
    assert created.isVisible()  # at once, not at the event loop's next turn

    tabs.current_index = 0
    tabs.current_index = 1
    assert _widget(tabs.history.created) is created
    assert tabs.notes.note.renderer is None


def test_a_tab_s_badge_fits_on_its_tab_and_screen_readers_read_it_after_the_title(
    qtbot: QtBot,
) -> None:
    view = TabsMainView()
    view.tabs.history.badge = "3"  # before the tabs exist
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.show()
    tabs = view.tabs
    tab_widget = _widget(tabs)
    assert isinstance(tab_widget, QTabWidget)
    bar = tab_widget.tabBar()

    def fits(index: int) -> bool:
        label = bar.tabButton(index, QTabBar.ButtonPosition.RightSide)
        assert label is not None
        # on its own tab, its whole text, also set after the window shows
        on_its_tab = bar.tabRect(index).contains(label.geometry())
        return label.isVisible() and on_its_tab and label.size() == label.sizeHint()

    assert fits(1)
    assert bar.accessibleTabName(1) == "History 3"

    tabs.history.badge = "12"
    tabs.history.title = "R&D"  # its shortcut's mark is for the tab's text only
    tabs.notes.badge = "1"  # a tab not built yet
    assert fits(1)
    assert fits(2)
    assert bar.accessibleTabName(1) == "R&D 12"

    tabs.history.badge = ""
    assert bar.accessibleTabName(1) == "R&D"


def test_a_tab_view_without_tabs_shows_an_empty_tab_widget(qtbot: QtBot) -> None:
    view = TabView()
    view.render(RendererType.QT)
    tab_widget = _widget(view)
    assert isinstance(tab_widget, QTabWidget)
    qtbot.addWidget(tab_widget)
    assert tab_widget.count() == 0


def test_a_vertical_splitter_takes_the_window_s_spare_height_and_moves_by_the_down_arrow(
    qtbot: QtBot,
) -> None:
    view = VerticalSplitterMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.resize(600, 700)
    window.show()
    qtbot.waitExposed(window)
    widget = _widget(view.splitter)
    assert isinstance(widget, QSplitter)
    heights = widget.sizes()
    assert sum(heights) > 500  # not its labels' height

    handle = widget.handle(1)
    handle.setFocus()
    qtbot.keyClick(handle, Qt.Key.Key_Down)
    assert widget.sizes()[0] == heights[0] + 16


def test_a_view_qt_doesn_t_render_is_left_out_of_its_container(qtbot: QtBot) -> None:
    view = PartialMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    item = LabelView()
    view.items.item_views = [UnregisteredView(), item]

    for container in (view.row, view.column, view.grid, view.splitter, view.expander, view.page):
        assert container.skipped.renderer is None
        assert _widget(container).isAncestorOf(_widget(container.shown))
    assert window.isAncestorOf(_widget(view.shown))
    assert _widget(view.items).isAncestorOf(_widget(item))
    assert isinstance(view.action.renderer, QtActionRenderer)
    assert view.action.renderer.qt_object is None
    assert view.form.skipped.renderer is None  # a row whose field Qt doesn't register
    assert _widget(view.form).isAncestorOf(_field_widget(view.form.shown))
    for bar in (view.menu, view.toolbar):
        assert isinstance(bar.renderer, QtWidgetRenderer)
        assert isinstance(bar.renderer.qt_object, QWidget)
        assert len(bar.renderer.qt_object.actions()) == 1  # its action only


def test_a_splitter_s_handle_moves_by_its_own_arrows_and_the_left_button_only(
    qtbot: QtBot,
) -> None:
    view = SplitterMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)
    widget = _widget(view.splitter)
    assert isinstance(widget, QSplitter)
    sizes = widget.sizes()
    resizes: list[list[int]] = []
    view.splitter.resized.connect(resizes.append)
    handle = widget.handle(1)

    handle.setFocus()
    qtbot.keyClick(handle, Qt.Key.Key_Up)  # across a row of panes
    qtbot.mouseClick(handle, Qt.MouseButton.RightButton)
    assert (widget.sizes(), resizes) == (sizes, [])

    qtbot.keyClick(handle, Qt.Key.Key_Left)
    assert widget.sizes()[0] == sizes[0] - 16
    assert resizes == [view.splitter.sizes]


@define_view
class _QuarterSplitter(SplitterView):
    """Its app rounds the sizes to quarters of the width, more than a key moves."""

    sizes: list[int] = attrs.field(
        factory=lambda: [1, 1],
        converter=lambda sizes: [round(4 * size / sum(sizes)) for size in sizes],
    )
    first: LabelView = child(LabelView, text="First")
    second: LabelView = child(LabelView, text="Second")


@define_view
class _QuarterMainView(MainView):
    splitter: _QuarterSplitter = child(_QuarterSplitter)


def test_a_key_moves_a_rounded_border_its_own_way_from_right_to_left(qtbot: QtBot) -> None:
    view = _QuarterMainView()
    window = _shown_window(qtbot, view)
    window.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
    widget = _widget(view.splitter)
    assert isinstance(widget, QSplitter)
    handle = widget.handle(1)
    handle.setFocus()

    for key, sizes in ((Qt.Key.Key_Right, [1, 3]), (Qt.Key.Key_Left, [2, 2])):
        before = handle.x()
        qtbot.keyClick(handle, key)
        assert view.splitter.sizes == sizes  # the first pane is on the right
        assert (handle.x() > before) == (key == Qt.Key.Key_Right)


def test_a_splitter_shows_no_handle_beside_a_hidden_pane(qtbot: QtBot) -> None:
    view = SplitterMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)
    widget = _widget(view.splitter)
    assert isinstance(widget, QSplitter)
    assert not widget.handle(1).isHidden()

    view.splitter.settings.is_visible = False
    qtbot.waitUntil(widget.handle(1).isHidden)


def _shown_window(qtbot: QtBot, view: MainView) -> QWidget:
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.resize(800, 600)
    window.show()
    qtbot.waitExposed(window)
    return window


def test_a_console_that_fills_takes_the_window_s_spare_height_past_its_own(
    qtbot: QtBot,
) -> None:
    view = LogMainView()
    _shown_window(qtbot, view)
    box = _widget(view.log)
    assert isinstance(box, QConsoleBox)
    button = _widget(view.run)

    qtbot.waitUntil(lambda: box.text.height() > 3 * CONSOLE_HEIGHT)
    assert button.height() == button.sizeHint().height()

    view.log.height = CONSOLE_HEIGHT // 2
    assert box.text.height() > 3 * CONSOLE_HEIGHT


def test_a_text_editor_that_fills_takes_the_window_s_spare_height_past_its_own(
    qtbot: QtBot,
) -> None:
    view = FilledNotesMainView()
    _shown_window(qtbot, view)
    box = _widget(view.notes)
    assert isinstance(box, QTextEditorBox)

    qtbot.waitUntil(lambda: box.text.height() > 3 * CONSOLE_HEIGHT)

    view.notes.height = CONSOLE_HEIGHT // 2
    assert box.text.height() > 3 * CONSOLE_HEIGHT


def _bottom(widget: QWidget, window: QWidget) -> int:
    return widget.mapTo(window, QPoint(0, widget.height())).y()


def _check_least_height(qtbot: QtBot, window: QWidget, box: QWidget) -> None:
    """Check that `box` keeps `LEAST_HEIGHT` in a short window, which scrolls, and grows past it."""
    window.resize(800, 500)
    qtbot.waitUntil(lambda: window.height() == 500 and LEAST_HEIGHT <= box.height() < 610)
    # its bottom is under the window's: scrolling shows it
    assert _bottom(box, window) > window.height()

    def shows_the_bottom() -> bool:
        for area in window.findChildren(QPageArea):
            area.verticalScrollBar().setValue(area.verticalScrollBar().maximum())
        return _bottom(box, window) <= window.height()

    # once Qt has laid out each level around it: the area's range follows
    qtbot.waitUntil(shows_the_bottom)

    window.resize(800, 1500)
    qtbot.waitUntil(lambda: box.height() > 2 * LEAST_HEIGHT)
    assert _bottom(box, window) <= window.height()


def test_a_window_without_pages_scrolls_to_the_least_height_of_its_console(qtbot: QtBot) -> None:
    view = LeastLogMainView()
    window = _shown_window(qtbot, view)

    _check_least_height(qtbot, window, _widget(view.log))


def test_a_window_without_pages_scrolls_to_the_least_height_of_a_tab_s_console(
    qtbot: QtBot,
) -> None:
    view = LeastTabsMainView()
    window = _shown_window(qtbot, view)

    _check_least_height(qtbot, window, _widget(view.tabs.log.log))


@pytest.mark.parametrize("route", LEAST_ROUTES)
def test_a_page_scrolls_to_the_least_height_of_a_view_that_fills(qtbot: QtBot, route: str) -> None:
    view = LeastMainView()
    log = view.open_log(route)
    window = _shown_window(qtbot, view)

    _check_least_height(qtbot, window, _widget(log))


def test_a_splitter_that_fills_gives_the_page_s_height_to_the_views_of_its_panes(
    qtbot: QtBot,
) -> None:
    view = PanesMainView()
    picture = view.router.panes.panes.picture
    content = io.BytesIO()
    Image.new("RGB", (40, 20), "red").save(content, format="PNG")
    picture.image = content.getvalue()
    _shown_window(qtbot, view)
    label = _widget(picture)
    box = _widget(view.router.panes.panes.log)
    assert isinstance(box, QConsoleBox)

    qtbot.waitUntil(lambda: box.text.height() > 3 * CONSOLE_HEIGHT)
    # the image grows past its own height and its file's 20 pixels, in its proportions
    assert label.height() > 3 * CONSOLE_HEIGHT
    drawn = label.grab().toImage()
    assert drawn.pixelColor(label.width() - 2, label.width() // 2 - 2).name() == "#ff0000"

    picture.height = IMAGE_HEIGHT // 2
    assert label.maximumHeight() > 3 * CONSOLE_HEIGHT


def test_a_tab_s_console_fills_the_tabs_that_fill_the_page(qtbot: QtBot) -> None:
    view = PanesMainView()
    view.router.navigate("tabs")
    _shown_window(qtbot, view)
    box = _widget(view.router.tabs.tabs.log.log)
    assert isinstance(box, QConsoleBox)

    qtbot.waitUntil(lambda: box.text.height() > 3 * CONSOLE_HEIGHT)


def test_a_row_and_a_column_that_fill_give_the_page_s_height_to_their_views_that_fill(
    qtbot: QtBot,
) -> None:
    view = PanesMainView()
    view.router.navigate("runs")
    window = _shown_window(qtbot, view)
    window.resize(800, 900)  # room for the log under the outcome and the steps
    row = view.router.runs.row
    history = _widget(row.history.log)
    log = _widget(row.run.tabs.log.log)
    count = _widget(row.count)
    outcome = _widget(row.run.outcome)
    steps = _widget(row.run.steps)
    assert isinstance(history, QConsoleBox)
    assert isinstance(log, QConsoleBox)

    # the history beside the chosen run, the log under its outcome: each down to the window's
    # bottom, past its own height
    qtbot.waitUntil(lambda: log.text.height() > 3 * CONSOLE_HEIGHT)
    bottom = window.mapFromGlobal(log.mapToGlobal(QPoint(0, log.height()))).y()
    assert bottom > window.height() - 100
    assert history.text.height() > 3 * CONSOLE_HEIGHT

    # only the views that fill take the spare height, a tree's that grows too: in a shorter
    # window, the others keep theirs
    kept = [widget.height() for widget in (count, outcome, steps)]
    tall = log.text.height()
    window.resize(800, 750)
    qtbot.waitUntil(lambda: log.text.height() < tall - 100)
    assert [widget.height() for widget in (count, outcome, steps)] == kept

    # on a page that the same row doesn't fill, nor do its views
    view.router.navigate("rows")
    other = _widget(view.router.rows.row.history.log)
    assert isinstance(other, QConsoleBox)
    qtbot.waitUntil(other.isVisible)
    assert other.text.height() == CONSOLE_HEIGHT


def test_a_capped_view_that_scrolls_stays_at_the_top_of_its_row(qtbot: QtBot) -> None:
    view = CappedRowMainView()
    _shown_window(qtbot, view)
    row = view.row
    tall = _widget(row.tall)
    rooms, site, help_ = _widget(row.rooms), _widget(row.site), _widget(row.help)
    assert isinstance(rooms, QDataFilterTable)
    assert isinstance(site, QSearchTree)
    capped = [rooms, site, help_]
    parts = [rooms.table, site.tree, help_]
    qtbot.waitUntil(lambda: tall.height() > ROW_CAP + 100)

    # as tall as their cap, where the row puts its other views: not centred, not shorter
    assert [part.height() for part in parts] == [ROW_CAP] * 3
    assert [widget.y() for widget in capped] == [tall.y()] * 3

    row.rooms.max_height = row.site.max_height = row.help.max_height = None

    # as tall as the row
    qtbot.waitUntil(lambda: all(widget.height() >= tall.height() for widget in capped))

    row.rooms.max_height = row.site.max_height = row.help.max_height = ROW_CAP

    qtbot.waitUntil(lambda: [part.height() for part in parts] == [ROW_CAP] * 3)
    assert [widget.y() for widget in capped] == [tall.y()] * 3


def test_a_capped_tree_stays_capped_in_its_row_when_its_search_finds_nothing(
    qtbot: QtBot,
) -> None:
    view = CappedRowMainView()
    _shown_window(qtbot, view)
    tall, site = _widget(view.row.tall), _widget(view.row.site)
    assert isinstance(site, QSearchTree)
    qtbot.waitUntil(lambda: tall.height() > ROW_CAP + 100)

    view.row.site.search = "Nothing"

    # its line for no match is its own: the box is no taller than its parts
    qtbot.waitUntil(site.no_match.isVisible)
    assert site.tree.height() <= ROW_CAP
    assert site.height() < tall.height()
    assert site.y() == tall.y()


def test_a_view_uncapped_while_enlarged_takes_its_row_s_height_once_back(qtbot: QtBot) -> None:
    view = CappedRowMainView()
    _shown_window(qtbot, view)
    tall, rooms = _widget(view.row.tall), _widget(view.row.rooms)
    assert isinstance(rooms, QDataFilterTable)
    qtbot.waitUntil(lambda: rooms.table.height() == ROW_CAP)
    (button,) = [b for b in rooms.findChildren(QToolButton) if b.accessibleName() == "Enlarge"]
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: not tall.isVisible())

    view.row.rooms.max_height = None
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(tall.isVisible)
    QApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)

    # back, as tall as the row, not the cap that it had before
    assert rooms.height() >= tall.height()


@define_view
class _HolderView(VerticalView):
    """A record's view, holding the one view that all the records share."""

    shared: LabelView = child(LabelView)


@define_view
class _HoldersView(ListView[str]):
    shared: LabelView = child(LabelView)

    @override
    def build_item(self, item: str) -> _HolderView:
        return _HolderView(shared=self.shared)


def test_a_view_that_a_new_record_takes_from_a_removed_one_still_shows_its_changes(
    qtbot: QtBot,
) -> None:
    view = _HoldersView()
    view.items = ["a"]
    view.render(RendererType.QT)
    qtbot.addWidget(_widget(view))
    view.items = ["b"]
    view.shared.text = "Still shown"
    label = _widget(view.shared)
    assert isinstance(label, QLabel)
    assert label.text() == "Still shown"


@define_view
class _OrderView(FormView):
    """A record's form: its rows show a label and a field each."""

    client: FormInputView = child(FormInputView)
    note: FormInputView = child(FormInputView)


@define_view
class _OrdersView(ListView[str]):
    @override
    def build_item(self, item: str) -> _OrderView:
        order = _OrderView()
        order.client.label = "Client"  # the note has none
        order.client.text = item
        return order


def test_the_app_can_change_the_form_of_a_record_taken_off_the_list(qtbot: QtBot) -> None:
    orders = _OrdersView()
    orders.items = ["Ada", "Bob"]
    orders.render(RendererType.QT)
    qtbot.addWidget(_widget(orders))
    order = orders.item_views[0]
    assert isinstance(order, _OrderView)
    orders.items = ["Bob"]
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    order.client.text = order.note.text = "Eve"  # e.g. from a job that ends later
    order.client.label = order.note.label = "Name"
