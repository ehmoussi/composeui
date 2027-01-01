"""Take screenshots of interactive states shown in the user guide and the widget pages."""

from __future__ import annotations

import argparse
import io
import random
from functools import partial
from typing import TYPE_CHECKING, Any, cast

import guide_examples as guide
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright
from qtpy.QtCore import QPoint
from qtpy.QtWidgets import QApplication, QComboBox, QLineEdit, QPushButton
from screenshots import (
    BACKENDS,
    IMAGES,
    ROOT,
    Example,
    capture,
    configure_offscreen,
    prepare_pickups,
    prepare_velib,
    qt_screenshot,
    serve,
    setup_pickups,
    setup_velib,
)
from textual.containers import ScrollableContainer
from widget_previews import (
    Preview,
    SampleForm,
    SamplePage,
    SampleSplitter,
    open_dialog,
)

from composeui.core import view as views
from composeui.qtcore.widgets.qmap import QMap
from composeui.webcore.webapplication import WebApplication
from examples import uberpickups, velib

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from playwright.sync_api import FloatRect, Locator, Page
    from qtpy.QtWidgets import QMainWindow, QWidget
    from textual.pilot import Pilot


@views.define_view
class WidePage(SamplePage):
    web = views.WebPage(width=views.PageWidth.WIDE)


@views.define_view
class FullPage(SamplePage):
    web = views.WebPage(width=views.PageWidth.FULL)


@views.define_view
class RunTable(views.RecordTableView[guide.Run]):
    pass


@views.define_view
class PressurePage(views.PageView):
    route = "pressure"
    page_title = "Pressure"


@views.define_view
class FlowPage(views.PageView):
    route = "flow"
    page_title = "Flow"

    summary: views.TableView = views.child(
        views.TableView,
        headers=["Pipe", "Flow"],
        rows=[["Main pipe", "12.4"], ["Branch pipe", "3.1"]],
    )


@views.define_view
class ChartPages(views.Router):
    pressure: PressurePage = views.child(PressurePage)
    flow: FlowPage = views.child(FlowPage)


@views.define_view
class ChartsPage(views.PageView):
    route = "charts"
    page_title = "Charts"

    pages: ChartPages = views.child(ChartPages)


@views.define_view
class ResultPages(views.Router):
    charts: ChartsPage = views.child(ChartsPage)


@views.define_view
class ResultsPage(views.PageView):
    route = "results"
    page_title = "Results"

    pages: ResultPages = views.child(ResultPages)


@views.define_view
class HomePage(views.PageView):
    route = "home"
    page_title = "Home"


@views.define_view
class MainPages(views.Router):
    home: HomePage = views.child(HomePage)
    results: ResultsPage = views.child(ResultsPage)


@views.define_view
class TrailMainView(views.MainView):
    """Pages on three layers, whose inner ones show in a breadcrumb."""

    app_title = "Pipes"
    has_file_menu = False

    pages: MainPages = views.child(MainPages)


def _trail() -> TrailMainView:
    main_view = TrailMainView()
    main_view.pages.navigate("results/charts/flow")
    return main_view


def _preview(make_view: Callable[[], views.View]) -> views.MainView:
    return Preview(sample=make_view())


def _room_name() -> SampleForm:
    return SampleForm(
        field=views.FormInputView(
            label=views.FormLabel("Room name", help="Use the name on the room's door."),
            log_message="Enter a room name.",
        )
    )


def _show_help(page: Page) -> None:
    page.get_by_role("button", name="Help").click()
    page.get_by_text("Use the name on the room's door.", exact=True).wait_for()


def _open_choices(page: Page) -> None:
    page.locator('[aria-haspopup="listbox"]').click()
    page.get_by_role("searchbox", name="Search").fill("0012")
    page.get_by_role("option", name="GROUP_00012", exact=True).wait_for()
    page.get_by_role("option", name="GROUP_00001", exact=True).wait_for(state="hidden")


def _open_menu(window: QMainWindow) -> None:
    menus = [button.menu() for button in window.findChildren(QPushButton)]
    menu = next(menu for menu in menus if menu is not None)
    menu.popup(window.mapToGlobal(QPoint(10, 40)))


def _search_group(window: QMainWindow) -> None:
    choices = cast("QComboBox", window.findChild(QComboBox))
    choices.showPopup()
    popup = cast("QWidget", QApplication.activePopupWidget())
    search = cast("QLineEdit", popup.findChild(QLineEdit))
    search.setText("0012")
    search.textEdited.emit("0012")


async def _press_first(pilot: Pilot[Any]) -> None:
    """Press the first control of the page."""
    shown = [
        widget
        for widget in pilot.app.screen.query("*")
        # not the hidden button of the notifications, nor a container, which takes the focus too
        if widget.focusable and widget.region and not isinstance(widget, ScrollableContainer)
    ]
    shown[0].focus()
    await pilot.press("enter")


async def _search_in_terminal(pilot: Pilot[Any]) -> None:
    await _press_first(pilot)
    await pilot.pause()
    await pilot.press(*"0012")


def _map_of(window: QMainWindow) -> QWidget:
    return cast("QWidget", window.findChild(QMap))


def _open_sidebar(page: Page) -> None:
    page.locator("[data-sidebar-toggle]").click()
    page.get_by_role("heading", name="New record").wait_for()


def _show_results(page: Page) -> None:
    page.get_by_role("navigation", name="Pages").get_by_role("link", name="Results").click()
    page.get_by_role("cell", name="Main pipe", exact=True).wait_for()


def _show_inner_results(page: Page) -> None:
    page.get_by_role("link", name="Results", exact=True).click()
    page.get_by_role("cell", name="Main pipe", exact=True).wait_for()


def _open_trail_list(page: Page) -> None:
    page.goto(page.url.split("/home")[0].rstrip("/") + "/results/charts/flow")
    page.get_by_role("navigation", name="Breadcrumb").get_by_role("button", name="Flow").click()
    page.get_by_role("link", name="Pressure").wait_for()


def _focus_splitter(page: Page) -> None:
    divider = page.get_by_role("separator", name="Resize the panes")
    divider.press("ArrowUp")


def _focus_order_detail(page: Page) -> None:
    page.get_by_role("button", name="Hide the details").focus()


def _turn_dial(page: Page) -> None:
    dial = page.get_by_role("slider", name="Dial")
    dial.fill("7")
    dial.blur()
    page.get_by_text("You picked 7", exact=True).wait_for()


def _click_bar_twice(page: Page) -> None:
    bar = page.get_by_role("button", name="2:00")
    for _ in range(2):
        bar.click()
    page.get_by_text("2:00: 3.0 °C. 2:00: 3.0 °C.").wait_for()


#: an arrow whose tip is at (0, 0), drawn on each frame: a screenshot has no mouse pointer
_POINTER = ((0, 0), (0, 21), (5, 16), (9, 24), (12, 23), (9, 15), (15, 15))


class _Animation:
    """Screenshots of an area of a page while the mouse moves and clicks on it."""

    def __init__(self, page: Page, area: Locator) -> None:
        self._page = page
        box = area.bounding_box()
        assert box is not None
        margin = 8
        self._clip: FloatRect = {
            "x": box["x"] - margin,
            "y": box["y"] - margin,
            "width": box["width"] + 2 * margin,
            "height": box["height"] + 2 * margin,
        }
        self._mouse = (box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        self._frames: list[Image.Image] = []
        self._durations: list[int] = []

    def show(self, milliseconds: int) -> None:
        """Add what the page shows now, for a time."""
        frame = Image.open(io.BytesIO(self._page.screenshot(clip=self._clip))).convert("RGB")
        left, top = self._mouse[0] - self._clip["x"], self._mouse[1] - self._clip["y"]
        arrow = [(left + x, top + y) for x, y in _POINTER]
        ImageDraw.Draw(frame).polygon(arrow, fill="black", outline="white", width=2)
        self._frames.append(frame.quantize(128, dither=Image.Dither.NONE))
        self._durations.append(milliseconds)

    def click(self, target: Locator) -> None:
        """Move the mouse to `target`, click it, and show what it changed."""
        box = target.bounding_box()
        assert box is not None
        start = self._mouse
        end = (box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        steps = 12 if start != end else 0
        for step in range(1, steps + 1):
            part = step / steps
            part = part * part * (3 - 2 * part)  # slow at both ends, as a hand moves
            self._mouse = tuple(a + (b - a) * part for a, b in zip(start, end))  # type: ignore[assignment]
            self._page.mouse.move(*self._mouse)
            self.show(40)
        self.show(300)
        target.click()
        self._page.wait_for_timeout(500)
        self.show(900)

    def save(self, path: Path) -> None:
        first, *others = self._frames
        first.save(path, save_all=True, append_images=others, duration=self._durations, loop=0)


def _board_animation(path: Path) -> None:
    """Record the user guide's board: a still image doesn't show that a card moves."""
    random.seed(4)  # the example's measurements
    build = partial(
        guide.sample, "javascript-widgets", "Put views of ComposeUI in the widget", "BoardMainView"
    )
    app = WebApplication(build_main_view=build).create_starlette_app()
    with serve(app) as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 600, "height": 900}, color_scheme="light")
        page.goto(url)
        page.locator(".board [data-chart] canvas").first.wait_for()
        measure = page.get_by_role("button", name="Measure")
        lower_card = page.get_by_role("button", name="Move to top").nth(1)
        animation = _Animation(page, page.locator(".board"))
        animation.show(1200)
        for target in (measure, measure, lower_card, measure, measure, lower_card):
            animation.click(target)
        animation.show(1200)
        animation.save(path)
        browser.close()


def _turn_needle_too_far(page: Page) -> None:
    angle = page.get_by_role("slider", name="Degrees")
    angle.fill("120")
    angle.blur()
    page.get_by_text("At most 90 degrees", exact=True).wait_for()


def _table_filters() -> views.RecordTableView[guide.Run]:
    table = RunTable(
        columns=[
            views.Column("id", "Run"),
            views.Column("radius", "Radius", sortable=True, filterable=True),
        ],
        records=[guide.Run("A", 18.0), guide.Run("B", 24.0), guide.Run("C", 16.0)],
    )
    table.filters = {1: "18..24"}
    return table


def _table_cell_widgets() -> views.TableView:
    return views.TableView(
        headers=["Keep", "Variable", "Role", "Distribution", "Help", "Data"],
        rows=[
            ["True", "Radius", "Input", "Normal", "Units", "radius.csv"],
            ["False", "Mass", "Output", "Fixed", "Units", "mass.csv"],
        ],
        editable_columns=[0, 2, 5],
        cell_widgets={
            0: views.CellWidget.check_box(check_all=True),
            2: views.CellWidget.combobox(["Input", "Output"]),
            3: views.CellWidget.button(),
            4: views.CellWidget.link(),
            5: views.CellWidget.file_path({"CSV": (".csv",)}),
        },
    )


def _table_header_styles() -> views.TableView:
    return views.TableView(
        headers=["Group", "Point", "Standard space", "Physical space"],
        header_groups=[views.HeaderGroup("Coordinates", column=2, column_count=2)],
        rows=[["A", "P1", "0.5", "12.0"], ["", "P2", "nan", "nan"]],
        cell_styles={
            (0, 0): views.CellStyle(row_span=2),
            (1, 1): views.CellStyle(is_enabled=False),
            (1, 2): views.CellStyle(background="#dc2626"),
            (1, 3): views.CellStyle(background="#fde68a", mark=views.NodeMark.WARNING),
        },
    )


def _table_job_states() -> views.TableView:
    return views.TableView(
        headers=["Run", "State"],
        rows=[["Mesh", "Since 10:02"], ["Load", "2nd in line"]],
        cell_styles={
            (0, 1): views.CellStyle(mark=views.NodeMark.RUNNING, badge=views.Tone.INFO),
            (1, 1): views.CellStyle(mark=views.NodeMark.QUEUED, badge=views.Tone.NEUTRAL),
        },
    )


def _replace_file() -> views.DialogView:
    return views.DialogView(
        title="Replace file?",
        text="report.txt already exists. Replace it?",
        kind=views.DialogKind.CONFIRM,
        is_destructive=True,
        accept_text="Replace",
    )


def _study_tree() -> views.TreeView:
    return views.TreeView(
        nodes=[
            views.TreeNode(
                "Study 1",
                [
                    views.TreeNode("Monte Carlo", mark=views.NodeMark.DONE),
                    views.TreeNode("Sobol", mark=views.NodeMark.ERROR),
                ],
                is_bold=True,
            ),
        ],
        expanded=[("Study 1",)],
    )


def _map_examples(card: str) -> list[Example]:
    figure = "figure:has([data-map])"  # the map alone, in its app
    return [
        Example(
            "map-hexagons",
            uberpickups.UberPickupsMainView,
            prepare_pickups,
            uberpickups.UberPickupsModel,
            setup_pickups,
            window=(1200, 1000),
            web_window=(1200, 1300),
            has_map=True,
            web_target=figure,
            backends=("qt", "web"),
            qt_target=_map_of,
        ),
        Example(
            "map-values",
            partial(guide.sample, "maps", "Points that carry data", "TurbinesMainView"),
            window=(750, 800),
            has_map=True,
            web_target=card,
            backends=("qt", "web"),
            fits_height=("qt",),
        ),
        Example(
            "map-selection",
            partial(
                guide.sample,
                "maps",
                "Select points",
                "StationsMainView",
                setup=guide.select_station,
            ),
            window=(750, 900),
            has_map=True,
            web_target=card,
            backends=("qt", "web"),
            fits_height=("qt",),
        ),
        Example(
            "map-countries",
            partial(
                guide.sample, "maps", "The countries, without a network", "EarthquakesMainView"
            ),
            window=(750, 800),
            has_map=True,
            web_target=card,
            backends=("qt", "web"),
            fits_height=("qt",),
        ),
        Example(
            "map-areas",
            velib.VelibView,
            prepare_velib,
            services=(velib.velib,),
            setup=setup_velib,
            window=(1500, 1300),
            has_map=True,
            web_target=figure,
            backends=("qt", "web"),
            qt_target=_map_of,
        ),
    ]


def _documented_examples(card: str) -> list[Example]:
    direct = {
        "form-feedback": ("building-views", "Building views", "PipeMainView"),
        "label": ("basic-widgets", "Label", "summary"),
        "file-drop-area": ("file-upload", "Files dropped on an area", "NewStudyView"),
        "download": ("download", "Download", "ResultsView"),
        "parsed-input": ("text-number-and-date-fields", "Text read by the app", "LimitsForm"),
        "date-range": ("text-number-and-date-fields", "Date range", "days"),
        "multiple-choices": ("choices", "Choices of several values", "filters"),
        "file-path": ("file-and-folder-paths", "File path input", "DataForm"),
        "folder-path": ("file-and-folder-paths", "Folder path input", "OutputForm"),
        "save-path": ("file-and-folder-paths", "Save path input", "ReportForm"),
        "decimal-slider": ("text-number-and-date-fields", "Decimal slider", "opacity"),
        "integer-range": ("text-number-and-date-fields", "Range slider", "hours"),
        "decimal-range": ("text-number-and-date-fields", "Range slider", "distance"),
        "metric": ("showing-results", "Metric", "metric"),
        "grouped-bars": ("charts", "Kinds of chart", "orders"),
        "stacked-bars": ("charts", "Stacked bars", "energy"),
        "horizontal-bars": ("charts", "Horizontal bars", "languages"),
        "histogram": ("charts", "Histograms", "durations"),
        "dual-axis": ("chart-axes", "A second y axis", "sales"),
        "table-colors": ("color-scales", "Colored columns", "SamplesView"),
        "widget-per-row": ("table-cells", "A widget per row", "StudyInputsMainView"),
    }
    compared = {
        "frame": ("laying-out-views", "Frame a layout", "ReportView"),
        "pie": ("pie-charts-and-heatmaps", "Pie charts", "expenses"),
        "heatmap": ("pie-charts-and-heatmaps", "Heatmaps", "pickups"),
        "toolbar": ("menus-and-toolbars", "Toolbars", "AppMainView"),
        "drawing": ("showing-results", "Drawing", "BeamMainView"),
        "console": ("text-editor-and-console", "Console", "main_view"),
        "image": ("showing-results", "Image", "ReportMainView"),
        "color-legend": ("color-scales", "A color legend", "ResultsView"),
        "color-form": ("color-scales", "Let the user choose the colors", "VisitorsView"),
    }
    dialog_target = "dialog[open] .modal-box"
    sidebar = partial(
        guide.sample,
        "organizing-the-window",
        "Sidebar",
        "AppMainView",
    )
    return [
        *[
            Example(
                name,
                partial(guide.sample, *case),
                window=(750, 650),
                terminal=(62, 24),
                web_target=card,
                fits_height=("qt", "textual"),
            )
            for name, case in direct.items()
        ],
        *[
            Example(
                name,
                partial(guide.sample, *case, setup=guide.show_curve if name == "image" else None),
                window=(680, 650),
                # a form over a heatmap, whole
                terminal=(62, 36 if name == "color-form" else 27),
                web_window=(680, 1000) if name == "color-form" else None,
                web_target='[role="toolbar"]' if name == "toolbar" else card,
                toolbar=name == "toolbar",
                fits_height=("qt",) if name != "toolbar" else (),
            )
            for name, case in compared.items()
        ],
        Example(
            "status",
            guide.status,
            window=(550, 160),
            terminal=(52, 9),
            web_target='[data-cui="status_bar"]',
        ),
        Example(
            "status-zones",
            guide.status_zones,
            window=(680, 160),
            terminal=(76, 9),
            web_target='[data-cui="status_line"]',
        ),
        Example(
            "notification",
            guide.notification,
            web_target='[data-cui="notification_bar"]',
            window=(680, 300),
            terminal=(62, 24),
            fits_height=("qt", "textual"),
        ),
        Example(
            "log-message",
            guide.log_message,
            web_target=card,
            window=(680, 300),
            terminal=(62, 24),
            fits_height=("qt", "textual"),
        ),
        Example(
            "switch",
            partial(guide.sample, "choices", "Switch", "main_view"),
            web_target=card,
            window=(680, 300),
            terminal=(62, 24),
            fits_height=("qt", "textual"),
        ),
        Example(
            "checkbox",
            partial(_preview, partial(views.CheckBoxView, text="Live updates", is_checked=True)),
            web_target=card,
            window=(680, 300),
            terminal=(62, 24),
            fits_height=("qt", "textual"),
        ),
        Example(
            "tree",
            partial(_preview, _study_tree),
            window=(700, 300),
            terminal=(52, 14),
            web_target=card,
        ),
        Example(
            "menu-button",
            partial(guide.sample, "menus-and-toolbars", "A button with a menu", "MoreButton"),
            window=(620, 120),
            web_window=(620, 320),
            menu_label="More",
            terminal=(52, 9),
            qt_action=_open_menu,
            textual_action=_press_first,
        ),
        Example(
            "ribbon",
            partial(guide.sample, "menus-and-toolbars", "Ribbon", "AppMainView"),
            backends=("textual",),
            terminal=(62, 10),
            textual_action=_press_first,
        ),
        Example(
            "text-editor",
            partial(
                guide.sample,
                "text-editor-and-console",
                "Text editor",
                "StudyView",
                setup=guide.editor_contents,
            ),
            window=(700, 580),
            web_target=card,
            terminal=(84, 20),
        ),
        Example(
            "relative-path",
            partial(
                guide.sample,
                "file-and-folder-paths",
                "Relative paths",
                "MeshForm",
                setup=guide.relative_path,
            ),
            web_target=card,
            window=(680, 300),
            terminal=(62, 24),
            fits_height=("qt", "textual"),
        ),
        Example(
            "pipe-list",
            partial(
                guide.sample,
                "tabs-and-panes",
                "A list of views",
                "PipesMainView",
                setup=guide.expand_pipe,
            ),
            web_target=card,
            window=(680, 300),
            terminal=(62, 24),
            fits_height=("qt", "textual"),
        ),
        Example(
            "paths-by-kind",
            partial(guide.sample, "table-cells", "Paths by the row's kind", "StudyFilesMainView"),
            web_target=card,
            window=(620, 110),
            terminal=(62, 8),
            fits_height=("qt",),
        ),
        Example(
            "file-upload",
            partial(guide.sample, "file-upload", "File upload", "ExplorerView"),
            terminal=(52, 8),
            web_target=card,
            window=(680, 300),
            fits_height=("qt",),
        ),
        Example(
            "table-records",
            partial(guide.sample, "tables", "A table of records", "RunsMainView"),
            window=(680, 300),
            terminal=(60, 16),
            web_target=card,
        ),
        Example(
            "source-readings",
            partial(guide.sample, "large-tables", "A large table", "ReadingsMainView"),
            web_target=card,
            window=(620, 210),
            terminal=(62, 10),
            fits_height=("qt",),
        ),
        Example(
            "table-details",
            partial(
                guide.sample,
                "table-rows",
                "Details under a row",
                "OrdersMainView",
                setup=guide.expand_order,
            ),
            web_window=(620, 560),
            web_target=card,
            web_action=_focus_order_detail,
            window=(620, 240),
            terminal=(62, 16),
            fits_height=("qt",),
        ),
        Example(
            "pages",
            partial(
                guide.sample,
                "organizing-the-window",
                "Pages",
                "Pages",
                setup=guide.results_page,
            ),
            window=(680, 260),
            terminal=(62, 14),
            fits_height=("web",),
            web_action=_show_results,
        ),
        Example(
            "inner-pages",
            partial(
                guide.sample,
                "organizing-the-window",
                "Pages inside a page",
                "AppMainView",
                setup=guide.inner_results_page,
            ),
            window=(680, 260),
            terminal=(62, 10),
            fits_height=("web",),
            web_action=_show_inner_results,
        ),
        Example(
            "page-trail",
            _trail,
            window=(680, 260),
            terminal=(62, 10),
            web_action=_open_trail_list,
        ),
        Example(
            "tabs",
            partial(guide.sample, "tabs-and-panes", "Tabs", "PipeTabs"),
            window=(680, 260),
            terminal=(62, 13),
            web_target=card,
            fits_height=("qt",),
        ),
        Example(
            "pipe-menu",
            partial(guide.sample, "menus-and-toolbars", "Menus", "AppMainView"),
            menu_label="Pipe",
            window=(550, 160),
            terminal=(52, 7),
            fits_height=("web",),
        ),
        Example("sidebar", sidebar, window=(1060, 270), terminal=(57, 14)),
        Example(
            "side-list",
            partial(
                guide.sample,
                "organizing-the-window",
                "Pages in a side list",
                "AppMainView",
                setup=guide.badge_results,
            ),
            window=(1060, 300),
            terminal=(70, 14),
            web_action=_show_results,
        ),
        Example(
            "mobile-sidebar",
            sidebar,
            backends=("web",),
            window=(390, 350),
            web_action=_open_sidebar,
        ),
        Example(
            "dialog",
            partial(guide.sample, "dialogs", "Dialogs", "ClearDialog"),
            open_dialog,
            window=(570, 300),
            terminal=(52, 15),
            dialog=True,
            web_target=dialog_target,
        ),
        Example(
            "form-dialog",
            partial(guide.sample, "dialogs", "Form dialogs", "dialog"),
            open_dialog,
            window=(570, 350),
            web_target=dialog_target,
            dialog=True,
            terminal=(62, 17),
        ),
        Example(
            "content-dialog",
            partial(
                guide.sample,
                "dialogs",
                "Content dialogs",
                "OpenStudyDialog",
                setup=guide.pick_folder_entries,
            ),
            open_dialog,
            window=(600, 400),
            web_target=dialog_target,
            dialog=True,
            terminal=(62, 18),
        ),
        Example(
            "dialog-buttons",
            partial(guide.sample, "dialogs", "Buttons and checks of a dialog", "dialog"),
            open_dialog,
            window=(600, 350),
            web_target=dialog_target,
            dialog=True,
            terminal=(62, 17),
        ),
        Example(
            "javascript-dial",
            partial(
                guide.sample, "javascript-widgets", "Draw a view with your script", "DialMainView"
            ),
            backends=("web",),
            window=(400, 300),
            web_target=card,
            web_ready='[data-web-widget][aria-busy="false"]',
            web_action=_turn_dial,
        ),
        Example(
            "javascript-day",
            partial(
                guide.sample, "javascript-widgets", "Tell the app what the user did", "DayMainView"
            ),
            backends=("web",),
            window=(400, 400),
            web_target=card,
            web_ready='[data-web-widget][aria-busy="false"]',
            web_action=_click_bar_twice,
        ),
        Example(
            "javascript-form-row",
            partial(
                guide.sample, "javascript-widgets", "Draw the field of a form row", "PipeMainView"
            ),
            backends=("web",),
            window=(400, 400),
            web_target=card,
            web_ready='[data-web-widget][aria-busy="false"]',
            web_action=_turn_needle_too_far,
        ),
        Example(
            "javascript-cells",
            partial(
                guide.sample, "javascript-widgets", "Draw the cells of a table", "SensorsMainView"
            ),
            backends=("web",),
            window=(400, 300),
            web_target=card,
            web_ready="[data-web-cell] svg >> nth=1",
        ),
        Example(
            "javascript-cells-set",
            partial(
                guide.sample, "javascript-widgets", "Change the value of a cell", "ScoresMainView"
            ),
            backends=("web",),
            window=(400, 300),
            web_target=card,
            web_ready="[data-web-cell] button >> nth=9",
        ),
        Example(
            "mesh-field",
            partial(guide.sample, "meshes", "Fields", "view"),
            window=(700, 520),
            web_window=(700, 690),
            web_target=card,
            web_ready='[data-mesh][aria-busy="false"]',
            backends=("qt", "web"),
            on_display=True,
        ),
        Example(
            "mesh-corner-field",
            partial(guide.sample, "meshes", "Values at the corners of each cell", "view"),
            backends=("qt", "web"),
            window=(700, 520),
            web_window=(700, 690),
            web_target=card,
            web_ready='[data-mesh][aria-busy="false"]',
            on_display=True,
        ),
        Example(
            "mesh-deformation",
            partial(guide.sample, "meshes", "Deformation", "view"),
            window=(700, 520),
            web_window=(700, 690),
            web_target=card,
            web_ready='[data-mesh][aria-busy="false"]',
            backends=("qt", "web"),
            on_display=True,
        ),
    ]


def _examples() -> list[Example]:
    card = '[data-cui="card"]'
    cases = {
        # with the height of its table on Qt and Textual
        "table-filters": (_table_filters, 180, 10),
        "table-cell-widgets": (_table_cell_widgets, 120, 8),
        "table-header-styles": (_table_header_styles, 140, 9),
        "table-job-states": (_table_job_states, 120, 8),
    }
    return [
        *_documented_examples(card),
        *_map_examples(card),
        *[
            Example(
                name,
                partial(_preview, make_view),
                window=(750, height),
                terminal=(84, rows),
                web_window=(750, 540),
                web_target=card,
            )
            for name, (make_view, height, rows) in cases.items()
        ],
        Example(
            "form-help",
            partial(_preview, _room_name),
            window=(600, 300),
            web_action=_show_help,
            terminal=(52, 24),
            fits_height=("qt", "textual"),
        ),
        Example(
            "searchable-choice",
            partial(guide.sample, "choices", "Drop-down list with a search", "GroupForm"),
            window=(650, 400),
            web_action=_open_choices,
            terminal=(62, 20),
            qt_action=_search_group,
            textual_action=_search_in_terminal,
        ),
        Example(
            "narrow-splitter",
            partial(_preview, SampleSplitter),
            window=(390, 550),
            web_target=card,
            backends=("web",),
        ),
        Example(
            "vertical-splitter",
            partial(
                guide.sample,
                "tabs-and-panes",
                "Panes one above the other",
                "ResultMainView",
            ),
            window=(700, 520),
            web_window=(700, 690),
            web_target=card,
            web_action=_focus_splitter,
            terminal=(62, 28),
        ),
        Example(
            "narrow-page", partial(_preview, SamplePage), window=(1360, 290), backends=("web",)
        ),
        Example("wide-page", partial(_preview, WidePage), window=(1360, 290), backends=("web",)),
        Example("full-page", partial(_preview, FullPage), window=(1360, 290), backends=("web",)),
        Example(
            "replace-file",
            partial(_preview, _replace_file),
            open_dialog,
            window=(600, 330),
            web_target="dialog[open] .modal-box",
            dialog=True,
            terminal=(62, 17),
        ),
    ]


def main() -> None:
    examples = _examples()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("names", nargs="*", help="guide previews to capture")
    parser.add_argument("--backend", choices=BACKENDS)
    parser.add_argument("--qt-on-display", action="store_true", help=argparse.SUPPRESS)
    arguments = parser.parse_args()
    names = set(arguments.names)
    if unknown := names.difference(["javascript-board"], (example.name for example in examples)):
        parser.error(f"unknown previews: {', '.join(sorted(unknown))}")
    images = IMAGES / "guide"
    images.mkdir(parents=True, exist_ok=True)
    if arguments.qt_on_display:
        (example,) = (example for example in examples if example.name in names)
        qt_screenshot(example, images / f"{example.name}-qt.png")
        return
    configure_offscreen()
    selected = [example for example in examples if not names or example.name in names]
    capture(selected, images, widgets=False, backend=arguments.backend)
    if (not names or "javascript-board" in names) and arguments.backend in (None, "web"):
        path = images / "javascript-board-web.gif"
        _board_animation(path)
        print(path.relative_to(ROOT))  # noqa: T201 (the command's output)


if __name__ == "__main__":
    main()
