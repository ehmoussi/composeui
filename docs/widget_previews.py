"""Build sample apps for the widget catalog screenshots."""

from __future__ import annotations

import datetime as dt
import functools
from pathlib import Path
from typing import TYPE_CHECKING, Any

import attrs
from typing_extensions import override

from composeui.core import view as v
from examples.beam import beam

if TYPE_CHECKING:
    from collections.abc import Callable


@v.define_view
class Preview(v.MainView):
    app_title = "Widget preview"
    has_file_menu = False

    sample: v.View

    @property
    @override
    def languages(self) -> list[str]:
        return ["en", "fr"]


@v.define_view
class SampleForm(v.FormView):
    field: v.FormRowView


@v.define_view
class SampleGroup(v.GroupFormView):
    field: v.FormRowView


@v.define_view
class SampleMenu(v.Menu):
    reset_dimensions: v.ActionView = v.child(
        v.ActionView, text="Reset Dimensions", shortcut="Ctrl+R"
    )


@v.define_view
class SampleToolbar(v.ToolBar):
    first: v.ActionView
    separator: v.SeparatorAction = attrs.Factory(v.SeparatorAction)
    last: v.ActionView = v.child(v.ActionView, text="Reset")


@v.define_view
class SampleInspectGroup(v.RibbonGroup):
    check: v.ActionView = v.child(v.ActionView, text="Check")
    report: v.ActionView = v.child(v.ActionView, text="Report")


@v.define_view
class SampleShareGroup(v.RibbonGroup):
    export: v.ActionView = v.child(v.ActionView, text="Export", shortcut="Ctrl+E")


@v.define_view
class SampleRibbonTab(v.RibbonTab):
    inspect: SampleInspectGroup = v.child(SampleInspectGroup, title="Inspect")
    share: SampleShareGroup = v.child(SampleShareGroup, title="Share")


@v.define_view
class SampleRibbon(v.Ribbon):
    rooms: SampleRibbonTab = v.child(SampleRibbonTab, title="Rooms")
    floors: v.RibbonTab = v.child(v.RibbonTab, title="Floors")


@v.define_view
class SampleMenuButton(v.MenuButtonView):
    first: v.ActionView = v.child(v.ActionView, text="Export")
    last: v.ActionView = v.child(v.ActionView, text="Reset")


@v.define_view
class SampleSidebar(v.SidebarView):
    filter: v.InputView = v.child(v.InputView, text="North wing")


@v.define_view
class SamplePage(v.PageView):
    route = "overview"
    page_title = "Overview"

    heading: v.LabelView = v.child(v.LabelView, text="North wing", role=v.TextRole.TITLE)
    description: v.LabelView = v.child(v.LabelView, text="3 rooms ready for inspection")


@v.define_view
class ResultsPage(v.PageView):
    route = "results"
    page_title = "Results"

    result: v.LabelView = v.child(v.LabelView, text="Inspection complete")


@v.define_view
class SampleRouter(v.Router):
    overview: SamplePage = attrs.Factory(SamplePage)
    results: ResultsPage = attrs.Factory(ResultsPage)


def badged_pages() -> SampleRouter:
    router = SampleRouter()
    router.results.badge = "2"
    return router


@v.define_view
class SampleStatusZones(v.StatusZones):
    state: v.LabelView = v.child(v.LabelView, text="● Ready", role=v.TextRole.SUCCESS)
    last_inspection: v.LabelView = v.child(v.LabelView, text="Checked: 12:03")


@v.define_view
class SampleTab(v.TabPage):
    status: v.LabelView = v.child(v.LabelView, text="North wing ready for inspection")


@v.define_view
class SampleTabs(v.TabView):
    overview: SampleTab = v.child(SampleTab, title="Overview")
    results: SampleTab = v.child(SampleTab, title="Results")


@v.define_view
class SampleRow(v.HorizontalView):
    first: v.ButtonView = v.child(v.ButtonView, text="Apply")
    second: v.ButtonView = v.child(v.ButtonView, text="Reset", variant=v.ButtonVariant.SECONDARY)


@v.define_view
class SampleColumn(v.VerticalView):
    first: v.LabelView = v.child(v.LabelView, text="North wing")
    second: v.ButtonView = v.child(v.ButtonView, text="Inspect")


@v.define_view
class SampleGrid(v.GridView):
    room: v.LabelView = v.grid_cell((0, 0), v.LabelView, text="Room")
    name: v.InputView = v.grid_cell((0, 1), v.InputView, text="Meeting room")
    capacity: v.LabelView = v.grid_cell((1, 0), v.LabelView, text="Capacity")
    count: v.IntInputView = v.grid_cell((1, 1), v.IntInputView, value=12)


@v.define_view
class SampleSplitter(v.SplitterView):
    rooms: SampleColumn = v.child(SampleColumn, frame=v.Frame(title="Rooms"))
    details: SampleColumn = v.child(SampleColumn, frame=v.Frame(title="Details"))


@v.define_view
class SampleExpander(v.ExpanderView):
    message: v.LabelView = v.child(v.LabelView, text="Windows face the courtyard")


@v.define_view
class ToolsDialog(v.ContentDialogView[v.LabelView]):
    preview: v.DialogButtonView = v.child(v.DialogButtonView, text="Preview")


@v.define_view
class SampleList(v.ListView[str]):
    @override
    def build_item(self, item: str) -> v.View:
        return v.LabelView(text=item)


@attrs.frozen
class Room:
    name: str
    capacity: int


def _form() -> SampleForm:
    return SampleForm(field=v.FormInputView(label="Room name", text="Meeting room"))


def _table(view_type: type[v.View]) -> v.View:
    data = [Room("Meeting room", 12), Room("Studio", 8), Room("Workshop", 20)]
    if view_type is v.RecordTableView:
        return v.RecordTableView(
            columns=[v.Column("name", "Room"), v.Column("capacity", "Capacity")], records=data
        )
    if view_type is v.SourceTableView:
        return v.SourceTableView(
            source=v.ListSource(Room, {"name": "Room", "capacity": "Capacity"}, data)
        )
    return v.TableView(
        headers=["Room", "Capacity"], rows=[[room.name, str(room.capacity)] for room in data]
    )


def _console() -> v.ConsoleView:
    view = v.ConsoleView()
    view.append("Checking rooms...\n3 rooms found\nInspection complete")
    return view


def _log() -> v.LogView:
    return v.LogView(log_message="Enter a room name", log_type=v.LogType.ERROR)


def _list() -> SampleList:
    view = SampleList()
    view.items = ["Meeting room", "Studio", "Workshop"]
    return view


_DATE = dt.date(2026, 5, 14)
_VALUES = {"North": "north", "South": "south"}
_FIELD_OPTIONS: dict[str, dict[str, Any]] = {
    "input": {"text": "Meeting room"},
    "text_area": {"text": "Windows face the courtyard.\nOpen weekdays from 9 to 5."},
    "float_input": {"value": 21.5, "unit": "°C"},
    "int_input": {"value": 12, "unit": "h"},
    "date_input": {"value": _DATE},
    "date_range_input": {"value": (_DATE, dt.date(2026, 5, 18))},
    "file_path_input": {"text": "rooms.csv"},
    "save_path_input": {"text": "inspection.csv"},
    "folder_path_input": {"text": "reports"},
    "file_upload": {},
    "slider": {"value": 40},
    "float_slider": {"value": 0.4},
    "range_slider": {"value": (25, 75)},
    "float_range_slider": {"value": (0.2, 0.8)},
    "checkbox": {"text": "Include archived rooms", "is_checked": True},
    "radio_group": {"values": _VALUES, "value": "north"},
    "combobox": {"values": _VALUES, "value": "north"},
    "check_list": {"values": _VALUES, "selected": ["north"]},
    "multi_combobox": {"values": _VALUES, "selected": ["north"]},
}


def _field(view_type: type[v.View], key: str) -> v.View:
    options = dict(_FIELD_OPTIONS[key])
    if view_type in (v.ParsedInputView, v.FormParsedInputView):
        options = {"parse": int, "format": str, "value": 12}
    if issubclass(view_type, v.FormRowView):
        options["label"] = "Room details"
    return view_type(**options)


def _samples() -> dict[str, Callable[[], v.View]]:
    logo = Path(v.__file__).parents[1] / "images" / "composeui.svg"
    return {
        "ActionView": lambda: SampleToolbar(first=v.ActionView(text="Export", shortcut="Ctrl+E")),
        "PickFileAction": lambda: SampleToolbar(first=v.PickFileAction(text="Import rooms")),
        "SeparatorAction": lambda: SampleToolbar(first=v.ActionView(text="Export")),
        "Menu": lambda: SampleMenu(title="Pipe"),
        "FileMenu": v.FileMenu,
        "LanguageMenu": v.LanguageMenu,
        "ThemeMenu": v.ThemeMenu,
        "MenuButtonView": lambda: SampleMenuButton(text="More"),
        "ToolBar": lambda: SampleToolbar(first=v.ActionView(text="Export"), title="Rooms"),
        "Ribbon": SampleRibbon,
        "RibbonTab": SampleRibbon,
        "RibbonGroup": SampleRibbon,
        "ChartView": lambda: v.ChartView(
            title="Room temperature",
            series=[v.Series.line("Studio", [9, 10, 11, 12, 13], [19, 20, 22, 21, 21])],
            height=225,
        ),
        "PieChartView": lambda: v.PieChartView(
            title="Rooms by floor",
            slices=[v.Slice("Ground", 12), v.Slice("First", 8)],
            hole=0.4,
            height=235,
        ),
        "ColorLegendView": lambda: v.ColorLegendView(title="Temperature (°C)", low=16, high=28),
        "HeatmapView": lambda: v.HeatmapView(
            title="Occupancy",
            grid=v.HeatmapGrid(
                ((2, 6, 4), (5, 3, 8), (2, 4, 7)), ("Mon", "Tue", "Wed"), ("AM", "Noon", "PM")
            ),
            show_values=True,
            height=225,
        ),
        "TreeView": lambda: v.TreeView(
            nodes=[
                v.TreeNode("North wing", children=[v.TreeNode("Studio"), v.TreeNode("Workshop")]),
                v.TreeNode("South wing"),
            ],
            expanded=[("North wing",)],
        ),
        "HorizontalView": lambda: SampleRow(frame=v.Frame(title="Actions")),
        "VerticalView": lambda: SampleColumn(frame=v.Frame(title="Room")),
        "SplitterView": SampleSplitter,
        "ExpanderView": lambda: SampleExpander(title="Room details", is_expanded=True),
        "TabPage": SampleTabs,
        "TabView": SampleTabs,
        "GridView": lambda: SampleGrid(frame=v.Frame(title="Room details")),
        "PageAction": badged_pages,
        "PageView": SamplePage,
        "ListView": _list,
        "StatusBar": lambda: v.StatusBar(message="Inspection saved", timeout=0),
        "StatusZones": SampleStatusZones,
        "NotificationBar": lambda: v.NotificationBar(message="Inspection saved"),
        "LogView": _log,
        "LabelView": lambda: v.LabelView(text="North wing", role=v.TextRole.TITLE),
        "MarkdownView": lambda: v.MarkdownView(text="## Inspection\n\n- Meeting room\n- Studio"),
        "ImageView": lambda: v.ImageView(image=logo, description="ComposeUI logo", height=96),
        "ConsoleView": _console,
        "MetricView": lambda: v.MetricView(label="Rooms inspected", value="24", delta=3),
        "SwitchView": lambda: v.SwitchView(text="Include archived rooms", is_checked=True),
        "ButtonView": lambda: v.ButtonView(text="Apply filters"),
        "DownloadView": lambda: v.DownloadView(
            text="Download report", filename="report.txt", content=lambda: b"Inspection saved"
        ),
        "ProgressBarView": lambda: v.ProgressBarView(value=65),
        "DialogButtonView": lambda: ToolsDialog(
            title="Inspection", content=v.LabelView(text="3 rooms selected")
        ),
        "DialogView": lambda: v.DialogView(title="Inspection", text="Inspection saved."),
        "OkCancelDialogView": lambda: v.OkCancelDialogView(
            title="Inspection", text="Save the inspection?"
        ),
        "ContentDialogView": lambda: v.ContentDialogView(
            title="Inspection", content=v.LabelView(text="3 rooms selected")
        ),
        "FormDialogView": lambda: v.FormDialogView(title="Edit room", form=_form()),
        "TypedFormDialogView": lambda: v.TypedFormDialogView(title="Edit room", form=_form()),
        "FormView": _form,
        "GroupFormView": lambda: SampleGroup(
            title="Room details", field=v.FormInputView(label="Room name", text="Meeting room")
        ),
        "MapView": lambda: v.MapView(
            title="Sites in Paris",
            center=v.MapPoint(latitude=48.86, longitude=2.34),
            zoom=11,
            points=[
                v.MapMarker(latitude=lat, longitude=lon, value=value, radius=8)
                for lat, lon, value in [(48.86, 2.34, 12), (48.88, 2.38, 4), (48.84, 2.31, 7)]
            ],
            legend_title="Visitors (millions)",
            tiles=False,
            height=230,
        ),
        "DrawingView": lambda: v.DrawingView(
            shapes=[
                v.PolygonShape([(0, 0), (5, 0), (5, 3), (0, 3)], color="#4477aa"),
                v.DimensionShape((0, 0), (5, 0), "5 m"),
            ],
            height=200,
        ),
        "TextEditorView": lambda: v.TextEditorView(
            text="def capacity(rooms):\n    return sum(room.capacity for room in rooms)",
            language="python",
        ),
        "MainView": SampleRouter,
        "MeshView": lambda: v.MeshView(title="Cantilever beam", mesh=beam(10), height=250),
        "Router": SampleRouter,
        "LinkView": lambda: v.LinkView(text="North wing", route="wing"),
        "BreadcrumbView": lambda: v.BreadcrumbView(
            crumbs=(
                v.Crumb("Rooms", route="rooms"),
                v.Crumb("North wing", route="wing"),
                v.Crumb("Studio"),
            )
        ),
        "SidebarView": lambda: SampleSidebar(title="Filter rooms"),
        "TableView": functools.partial(_table, v.TableView),
        "RecordTableView": functools.partial(_table, v.RecordTableView),
        "SourceTableView": functools.partial(_table, v.SourceTableView),
    }


_SAMPLES = _samples()


def preview_factory(name: str, view_type: type[v.View], key: str) -> Callable[[], v.MainView]:
    make_sample = _SAMPLES.get(name) or functools.partial(_field, view_type, key)

    def build() -> v.MainView:
        sample = make_sample()
        if isinstance(sample, v.FormRowView):
            sample = SampleForm(field=sample)
        content = v.LabelView(text="North wing inspection")
        if isinstance(sample, v.StatusBar):
            return Preview(sample=content, status_bar=sample, minimum_width=0, minimum_height=0)
        if isinstance(sample, v.NotificationBar):
            return Preview(sample=content, notification=sample, minimum_width=0, minimum_height=0)
        return Preview(sample=sample, minimum_width=0, minimum_height=0)

    return build


def open_dialog(app: v.MainView, _model: object) -> None:
    if isinstance(app, Preview) and isinstance(app.sample, v.DialogView):
        app.sample.open()
