"""Views that the user enlarges to the window (`EnlargeMixin`), shared by the backend tests.

`EnlargeMainView`'s Results page holds a heading, a table, a row of a label, a taller note and a
chart, and a label under them; the chart and the table can enlarge. The table's rows make the
page taller than the window, and its search filters them. The Other page holds tabs, the first
with a chart that enlarges too, and a chart per record of its list. The menu's Redraw gives the
Results chart new points, its Lock takes that chart's button away, and its Hide Row hides the
chart's row, or shows it again.

`EveryViewMainView` holds a view of each kind that enlarges, each at a height of its own but
the text editor, which has none.
"""

from __future__ import annotations

from typing_extensions import override

from composeui.core.view import (
    ActionView,
    AnySeries,
    ChartView,
    ConsoleView,
    HeatmapView,
    HorizontalView,
    ImageView,
    LabelView,
    ListView,
    MainView,
    MapView,
    Menu,
    PageView,
    PieChartView,
    Router,
    Series,
    SourceTableView,
    TableView,
    TabPage,
    TabView,
    TextEditorView,
    View,
    child,
    define_view,
)

#: the chart's height in its place, in pixels
CHART_HEIGHT = 160
#: the table's rows: enough to make the page taller than the window
ROW_COUNT = 40
#: the height of each view of `EveryViewMainView`, in pixels
VIEW_HEIGHT = 100
#: a PNG image of one red pixel
PIXEL = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06"
    b"\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\xcf\xc0\xf0\x1f\x00\x05"
    b"\x00\x01\xff\x89\x99=\x1d\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _series(points: int, name: str = "Pressure") -> list[AnySeries]:
    return [Series.line(name, list(range(points)), [1.0] * points)]


@define_view
class ChartRow(HorizontalView):
    left: LabelView = child(LabelView, text="Left")
    #: taller than the chart, which sits at the row's top
    notes: LabelView = child(LabelView, text="\n".join(f"Note {index}" for index in range(12)))
    chart: ChartView = child(
        ChartView, title="Pressure", can_enlarge=True, height=CHART_HEIGHT, series=_series(3)
    )


@define_view
class ResultsPage(PageView):
    route = "results"
    page_title = "Results"

    heading: LabelView = child(LabelView, text="Results")
    table: TableView = child(
        TableView,
        can_enlarge=True,
        headers=["Run", "Status"],
        rows=[[f"Run {index}", "done"] for index in range(ROW_COUNT)],
        filterable_columns=[0],
    )
    row: ChartRow = child(ChartRow)
    after: LabelView = child(LabelView, text="After")


@define_view
class PlotTab(TabPage):
    title: str = "Plot"
    chart: ChartView = child(ChartView, title="Flow", can_enlarge=True, height=CHART_HEIGHT)


@define_view
class NotesTab(TabPage):
    title: str = "Notes"
    note: LabelView = child(LabelView, text="No notes")


@define_view
class PlotTabs(TabView):
    plot: PlotTab = child(PlotTab)
    notes: NotesTab = child(NotesTab)


@define_view
class ChartList(ListView[str]):
    @override
    def build_item(self, item: str) -> View:
        return ChartView(title=item, can_enlarge=True, height=CHART_HEIGHT)


@define_view
class OtherPage(PageView):
    route = "other"
    page_title = "Other"

    text: LabelView = child(LabelView, text="Other page")
    tabs: PlotTabs = child(PlotTabs)
    charts: ChartList = child(ChartList)


@define_view
class EnlargeRouter(Router):
    results: ResultsPage = child(ResultsPage)
    other: OtherPage = child(OtherPage)


@define_view
class ChartMenu(Menu):
    redraw: ActionView = child(ActionView, text="Redraw", shortcut="Ctrl+r")
    lock: ActionView = child(ActionView, text="Lock", shortcut="Ctrl+l")
    hide_row: ActionView = child(ActionView, text="Hide Row", shortcut="Ctrl+h")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.title = "Chart"


@define_view
class EnlargeMainView(MainView):
    has_file_menu = False

    chart_menu: ChartMenu = child(ChartMenu)
    router: EnlargeRouter = child(EnlargeRouter)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.chart_menu.redraw.triggered.connect(self._redraw)
        self.chart_menu.lock.triggered.connect(self._lock)
        self.chart_menu.hide_row.triggered.connect(self._hide_row)

    def _redraw(self) -> None:
        # its name too: with new points alone, the web keeps the figure
        self.router.results.row.chart.series = _series(5, "Pressure again")

    def _lock(self) -> None:
        self.router.results.row.chart.can_enlarge = False

    def _hide_row(self) -> None:
        row = self.router.results.row
        row.is_visible = not row.is_visible


@define_view
class EveryViewMainView(MainView):
    has_file_menu = False

    chart: ChartView = child(ChartView, can_enlarge=True, height=VIEW_HEIGHT)
    pie: PieChartView = child(PieChartView, can_enlarge=True, height=VIEW_HEIGHT)
    heatmap: HeatmapView = child(HeatmapView, can_enlarge=True, height=VIEW_HEIGHT)
    image: ImageView = child(ImageView, can_enlarge=True, height=VIEW_HEIGHT, image=PIXEL)
    map: MapView = child(MapView, can_enlarge=True, height=VIEW_HEIGHT, background=None)
    table: TableView = child(TableView, can_enlarge=True, headers=["Run"], rows=[["Run 1"]])
    source_table: SourceTableView = child(SourceTableView, can_enlarge=True)
    console: ConsoleView = child(ConsoleView, can_enlarge=True, height=VIEW_HEIGHT)
    editor: TextEditorView = child(TextEditorView, can_enlarge=True)
