"""The web backend in a real browser: what only a browser can show.

The HTTP tests in `tests/webcore/` check the markup; these check what the page's
scripts and htmx do with it. Opt in with `make browser-test`, which needs the `browser`
dependency group and a Chromium from `uv run --group browser playwright install chromium`;
without them, these tests are skipped. The last ones check the script of the docs' images
(`docs/_static/images.js`), without an app.
"""

from __future__ import annotations

import contextlib
import datetime
import functools
import importlib
import io
import itertools
import json
import math
import re
import secrets
import socket
import struct
import sys
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import TYPE_CHECKING, Any, Union, cast
from urllib.parse import parse_qs, urlsplit

import attrs
import pytest
from typing_extensions import override

import composeui

pytest.importorskip("starlette")
pytest.importorskip("playwright.sync_api")

import uvicorn
from playwright.sync_api import Browser, Error, expect, sync_playwright
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.responses import FileResponse, HTMLResponse, PlainTextResponse, Response
from starlette.routing import Route as StarletteRoute

from composeui.core import chartimage
from composeui.core._views.files import DOWNLOAD_CHUNK_SIZE
from composeui.core._views.meshes import MESH_REST_DELAY, MeshDisplacements, mesh_fit
from composeui.core.application import WebSettings
from composeui.core.chartcolors import series_color
from composeui.core.client import ClientCapabilities
from composeui.core.colorscale import ColorScale
from composeui.core.jobs import DisplayDelay, Jobs
from composeui.core.signal import Signal
from composeui.core.sqlitemodel import DatabaseModel, SqliteDatabase, SqliteTable, shared, table
from composeui.core.view import (
    FILL,
    OPEN_STREET_MAP,
    STRETCH,
    ActionView,
    Axis,
    BarMode,
    ButtonView,
    CameraPreset,
    CameraSide,
    CellStyle,
    CellType,
    ChartRegion,
    ChartView,
    CheckBoxView,
    Column,
    ComboBoxView,
    ConsoleView,
    ContentDialogView,
    CountryOutlines,
    DateInputView,
    DateRangeInputView,
    DialogKind,
    DialogView,
    ExpanderView,
    FieldLocation,
    FloatInputView,
    FloatSliderView,
    FormCheckBoxView,
    FormCheckListView,
    FormComboBoxView,
    FormDateRangeInputView,
    FormFilePathInputView,
    FormFileUploadView,
    FormFloatInputView,
    FormInputView,
    FormLabel,
    FormRadioGroupView,
    FormRangeSliderView,
    FormRowView,
    FormSliderView,
    FormView,
    GridPosition,
    GridView,
    GroupFormView,
    HeatmapGrid,
    HeatmapView,
    HorizontalView,
    ImageView,
    InputView,
    IntInputView,
    LabelView,
    LineStyle,
    ListSource,
    ListView,
    LogType,
    MainView,
    MapMarker,
    MapPoint,
    MapView,
    Menu,
    Mesh,
    MeshCamera,
    MeshField,
    MeshPick,
    MeshView,
    MultiComboBoxView,
    OtherCells,
    PageView,
    PageWidth,
    PasswordInputView,
    ProgressDialogView,
    RadioGroupView,
    RangeSliderView,
    RecordTableView,
    ReferenceLine,
    Router,
    SavePathInputView,
    Scale,
    SelectionMode,
    Series,
    SidebarView,
    SliderView,
    SourceTableView,
    SplitterView,
    StatusBar,
    StreamContent,
    TableView,
    TabPage,
    TabView,
    TextAreaView,
    TileServer,
    ToolBar,
    TreeNode,
    TypedFormDialogView,
    UndeformedEdges,
    UndeformedSurface,
    VerticalView,
    View,
    WebDialog,
    WebPage,
    child,
    define_view,
    grid_cell,
)
from composeui.core.webstyle import Palette, Theme, WebStyle
from composeui.core.webwidget import JS_TWO_WAY, PageNeeds, WebCell, WebWidget
from composeui.webcore import headers, order
from composeui.webcore.markup import Html
from composeui.webcore.order import ORDER_TIMEOUT
from composeui.webcore.page import ANSWER_HEADER, PAGE_VERSION
from composeui.webcore.webapplication import WebApplication, WebModelApplication
from tests.addressed import EventsMainView
from tests.batman import BatmanMainView
from tests.bookings import BookingMainView
from tests.buildings import (
    CAPPED_TREE_HEIGHT,
    SearchedSiteMainView,
    SiteMainView,
    SitePlanMainView,
    TallSiteMainView,
)
from tests.charts import ChartPagesMainView
from tests.choices import (
    CheckedGroupMainView,
    CompactMainView,
    GroupMainView,
    OneBaseMainView,
)
from tests.colorscales import ColoredTablesMainView, ColorsMainView
from tests.console import (
    MAX_LINES,
    ColoredRunMainView,
    DialogRunMainView,
    EnlargeRunMainView,
    FilteredRunMainView,
    RunMainView,
)
from tests.containeddialogs import HolderMainView
from tests.datafiles import DataFileMainView
from tests.deck import (
    COMM,
    DECK_HEIGHT,
    EXPORT,
    CommMainView,
    DeckMainView,
    DialogDeckMainView,
    EnlargeDeckMainView,
    ListDeckMainView,
    ReadOnlyEnlargeDeckMainView,
    ScriptMainView,
    SizedDeckMainView,
)
from tests.dialogs import DialogsMainView, LongButtonsMainView
from tests.downloading import ReportMainView
from tests.drawings import GROUND, DrawingMainView
from tests.enlarging import CHART_HEIGHT, EnlargeMainView
from tests.expander import RecordMainView
from tests.filling import (
    LEAST_HEIGHT,
    LEAST_ROUTES,
    HiddenFillMainView,
    LeastMainView,
    PanesMainView,
)
from tests.formdialog import PipeMainView as EditedPipeMainView
from tests.frames import FramedMainView
from tests.grid import GridMainView
from tests.growth import growth
from tests.heatmaps import PICKUPS, SWEEP, HeatmapsMainView
from tests.hello import HelloApp, HelloMainView, NameRowView
from tests.horizontal import (
    AlignedMainView,
    ButtonsMainView,
    HorizontalMainView,
    ImportMainView,
    ManyButtonsMainView,
)
from tests.innerpages import InnerPagesMainView
from tests.knob import KnobFormMainView, KnobMainView, KnobView
from tests.leftpages import LeftPagesMainView
from tests.links import LinksMainView
from tests.listview import PIPES, PipesMainView
from tests.maps import (
    PIXELS_PER_DEGREE,
    AreasMapMainView,
    AutoMapMainView,
    ChangingMapMainView,
    ColoredMapMainView,
    HexagonsMapMainView,
    MapMainView,
    SelectingMapMainView,
)
from tests.markdown import CAPPED_HELP_HEIGHT, HelpMainView, LongHelpMainView
from tests.menubutton import MenuButtonMainView
from tests.meshlight import iso_shares
from tests.meshpicks import PICK_CASES, TEXT_CASES, PickCase, on_screen
from tests.notifications import runs_main_view
from tests.opening import OpeningMainView
from tests.pages import PagesMainView, SectionsMainView, WidePageMainView
from tests.passwords import ServerMainView
from tests.piecharts import PiesMainView
from tests.pipechart import PipeChartMainView
from tests.pipeform import PipeMainView
from tests.ranges import FIRST_DAY, RangesMainView
from tests.ribbon import RibbonMainView
from tests.runningtasks import TASK_COUNT, RunningTasksMainView
from tests.sidebar import SidebarMainView, SideListMainView
from tests.splitter import SplitterMainView, VerticalSplitterMainView
from tests.statuszones import ZonesMainView
from tests.studyfiles import StudyFileMainView, StudyFilesTableMainView
from tests.tables import (
    CAPPED_HEIGHT,
    LONG_FOLDER,
    LONG_NOTE,
    CappedSourceTableMainView,
    CappedTableMainView,
    CellWidgetsMainView,
    DataFilesTableMainView,
    EditableTableMainView,
    LongCellsMainView,
    MeasuresMainView,
    MeasuresSource,
    MillionRowsMainView,
    MillionRowsPageMainView,
    MillionSource,
    OrderMenusMainView,
    OrdersMainView,
    RoomsDataMainView,
    SortedRoomsMainView,
    StyledTablesMainView,
)
from tests.tabs import TabsMainView
from tests.turn import FILES as TURN_FILES
from tests.turn import TurnRenderer, TurnView, install_turn_package
from tests.vertical import VerticalMainView
from tests.workers import OpacityMainView, WorkersMainView

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterable, Iterator, Sequence, Sized
    from typing import BinaryIO

    from markupsafe import Markup
    from PIL.Image import Image
    from playwright.sync_api import (
        APIResponse,
        BrowserContext,
        CDPSession,
        ConsoleMessage,
        ElementHandle,
        FileChooser,
        FilePayload,
        FloatRect,
        Locator,
        Page,
        Position,
        Route,
    )
    from playwright.sync_api import Request as PageRequest
    from playwright.sync_api import Response as PageResponse
    from starlette.requests import Request
    from starlette.types import ASGIApp, Message, Receive, Scope, Send

    from composeui.core.jobs import Job

pytestmark = pytest.mark.browser

#: how long the status bar of `_ClearingHelloApp` shows a message, short to see it clear soon
_MESSAGE_TIMEOUT = 0.5


#: the help of the hello app's name
_NAME_HELP = "As you'd like to be greeted"


class _BrowserHelloApp(HelloApp):
    #: how long the status bar shows a message: always, as a slow runner can read it late
    message_timeout = 0.0

    @override
    def setup_session(self, main_view: HelloMainView) -> None:
        main_view.status_bar.timeout = self.message_timeout
        # the name's field then described by its help and its log, its name still "Name"
        main_view.form.name.label = FormLabel("Name", _NAME_HELP)


@contextlib.contextmanager
def _serve(app: Starlette, port: int | None = None) -> Generator[str, None, None]:
    """Serve `app` on `port`, else a free one, while the block runs; yield its base url."""
    if port is None:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = int(sock.getsockname()[1])
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        if time.monotonic() > deadline:
            # ty misbinds pytest's decorated helpers; the public exception keeps the outcome.
            reason = "the server didn't start"
            raise pytest.fail.Exception(reason)
        time.sleep(0.01)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join()


@pytest.fixture(scope="module")
def base_url() -> Iterator[str]:
    """Serve the hello app for the whole module."""
    with _serve(_BrowserHelloApp().create_starlette_app()) as url:
        yield url


@pytest.fixture(scope="module")
def runs_base_url() -> Iterator[str]:
    """Serve an app that tells the system when a run ends, for the whole module."""
    with _serve(WebApplication(build_main_view=runs_main_view).create_starlette_app()) as url:
        yield url


@pytest.fixture(scope="module")
def pipe_base_url() -> Iterator[str]:
    """Serve the pipe form, whose checks span several fields, for the whole module."""
    with _serve(WebApplication(build_main_view=PipeMainView).create_starlette_app()) as url:
        yield url


@pytest.fixture(scope="module")
def pages_base_url() -> Iterator[str]:
    """Serve an app with two pages, for the whole module."""
    with _serve(WebApplication(build_main_view=PagesMainView).create_starlette_app()) as url:
        yield url


@pytest.fixture(scope="module")
def dialogs_base_url() -> Iterator[str]:
    """Serve an app asking to confirm an edit, for the whole module."""
    with _serve(WebApplication(build_main_view=DialogsMainView).create_starlette_app()) as url:
        yield url


@pytest.fixture(scope="module")
def horizontal_base_url() -> Iterator[str]:
    """Serve an app with tables side by side, for the whole module."""
    app = WebApplication(build_main_view=HorizontalMainView).create_starlette_app()
    with _serve(app) as url:
        yield url


@pytest.fixture(scope="module")
def fill_base_url() -> Iterator[str]:
    """Serve an app whose pages' panes and tabs fill the window, for the whole module."""
    with _serve(WebApplication(build_main_view=PanesMainView).create_starlette_app()) as url:
        yield url


@pytest.fixture(scope="module")
def hidden_fill_base_url() -> Iterator[str]:
    """Serve an app whose views that would fill are hidden, for the whole module."""
    app = WebApplication(build_main_view=HiddenFillMainView).create_starlette_app()
    with _serve(app) as url:
        yield url


@pytest.fixture(scope="module")
def enlarge_base_url() -> Iterator[str]:
    """Serve an app whose chart and table enlarge to the window, for the whole module."""
    with _serve(WebApplication(build_main_view=EnlargeMainView).create_starlette_app()) as url:
        yield url


@pytest.fixture(scope="module")
def capped_table_base_url() -> Iterator[str]:
    """Serve an app with a long table capped by its `max_height`, for the whole module."""
    app = WebApplication(build_main_view=CappedTableMainView).create_starlette_app()
    with _serve(app) as url:
        yield url


@pytest.fixture(scope="module")
def capped_source_table_base_url() -> Iterator[str]:
    """Serve an app with a large table capped by its `max_height`, for the whole module."""
    app = WebApplication(build_main_view=CappedSourceTableMainView).create_starlette_app()
    with _serve(app) as url:
        yield url


@pytest.fixture(scope="module")
def long_help_base_url() -> Iterator[str]:
    """Serve an app with a long help text capped by its `max_height`, for the whole module."""
    with _serve(WebApplication(build_main_view=LongHelpMainView).create_starlette_app()) as url:
        yield url


@pytest.fixture(scope="module")
def buttons_base_url() -> Iterator[str]:
    """Serve an app with rows of buttons packed at either end, for the whole module."""
    with _serve(WebApplication(build_main_view=ButtonsMainView).create_starlette_app()) as url:
        yield url


@pytest.fixture(scope="module")
def wide_page_base_url() -> Iterator[str]:
    """Serve an app with a wide page and no router, for the whole module."""
    with _serve(WebApplication(build_main_view=WidePageMainView).create_starlette_app()) as url:
        yield url


@pytest.fixture(scope="module")
def vertical_base_url() -> Iterator[str]:
    """Serve an app with a table above its button, for the whole module."""
    app = WebApplication(build_main_view=VerticalMainView).create_starlette_app()
    with _serve(app) as url:
        yield url


class _MillionApp(WebApplication[MillionRowsMainView]):
    """A large table of a million rows; the status bar names each row the user opens."""

    def __init__(self) -> None:
        super().__init__(build_main_view=MillionRowsMainView)

    @override
    def setup_session(self, main_view: MillionRowsMainView) -> None:
        main_view.status_bar.timeout = 0

        def show_opened(row_id: object) -> None:
            main_view.status_bar.show_message(f"Opened row {row_id}")

        main_view.table.row_activated.connect(show_opened)


@pytest.fixture(scope="module")
def million_base_url() -> Iterator[str]:
    """Serve an app with a large table of a million rows, for the whole module."""
    with _serve(_MillionApp().create_starlette_app()) as url:
        yield url


@pytest.fixture
def million_page(browser: Browser, million_base_url: str) -> Iterator[Page]:
    """Open the app with a large table like `page`, in a session of its own."""
    context = browser.new_context(base_url=million_base_url)
    page = context.new_page()
    yield page
    context.close()


@pytest.fixture(scope="module")
def grid_base_url() -> Iterator[str]:
    """Serve an app with views in a grid, for the whole module."""
    with _serve(WebApplication(build_main_view=GridMainView).create_starlette_app()) as url:
        yield url


@attrs.frozen
class _Row:
    name: str


@define_view
class _RowsMainView(MainView):
    small: TableView = child(
        TableView,
        headers=["Name"],
        rows=[[f"Row {row}"] for row in range(60)],
        editable_columns=[0],  # a click on a cell that edits selects its row too
        selection_mode=SelectionMode.MULTIPLE,
    )
    large: SourceTableView = attrs.field(
        factory=lambda: SourceTableView(
            source=ListSource(_Row, {"name": "Name"}, [_Row(f"Row {row}") for row in range(60)]),
            selection_mode=SelectionMode.MULTIPLE,
        )
    )


class _PlacesApp(WebApplication[EditableTableMainView]):
    """Places whose notes are editable; the status bar counts the places the user opened.

    With `reverses`, a selection reverses the places, as a callback that sorts them does.
    """

    def __init__(
        self,
        *,
        activates_on_click: bool = False,
        selection_mode: SelectionMode = SelectionMode.SINGLE,
        reverses: bool = False,
    ) -> None:
        super().__init__(build_main_view=EditableTableMainView)
        self._activates_on_click = activates_on_click
        self._selection_mode = selection_mode
        self._reverses = reverses

    @override
    def setup_session(self, main_view: EditableTableMainView) -> None:
        main_view.status_bar.timeout = 0
        places = main_view.places
        places.activates_on_click = self._activates_on_click
        places.selection_mode = self._selection_mode
        opened: list[str] = []

        def show_opened(row: int) -> None:
            opened.append(places.rows[row][0])
            main_view.status_bar.show_message(f"Opened {opened[-1]} ({len(opened)})")

        places.row_activated.connect(show_opened)
        if self._reverses:
            places.rows = [["Lake", "Calm"], ["Harbour", "Busy"], ["Bay", "Windy"]]

            def reverse() -> None:
                places.rows = list(reversed(places.rows))

            places.selection_changed.connect(reverse)


@pytest.fixture(scope="module")
def colors_base_url() -> Iterator[str]:
    """Serve an app whose console shows its output's ANSI colors, for the whole module."""
    app = WebApplication(build_main_view=ColoredRunMainView).create_starlette_app()
    with _serve(app) as url:
        yield url


@pytest.fixture(scope="module")
def results_base_url() -> Iterator[str]:
    """Serve an app whose tables show marks, one of a running run, for the whole module."""
    app = WebApplication(build_main_view=StyledTablesMainView).create_starlette_app()
    with _serve(app) as url:
        yield url


@pytest.fixture(scope="module")
def long_cells_base_url() -> Iterator[str]:
    """Serve an app whose table has cells longer than their columns, for the whole module."""
    app = WebApplication(build_main_view=LongCellsMainView).create_starlette_app()
    with _serve(app) as url:
        yield url


@pytest.fixture(scope="module")
def run_base_url() -> Iterator[str]:
    """Serve an app writing a run's output to a console, for the whole module."""
    with _serve(WebApplication(build_main_view=RunMainView).create_starlette_app()) as url:
        yield url


@define_view
class _FilledRunMainView(RunMainView):
    """A run's output that keeps all its lines, as tall as the window's other views leave."""

    output: ConsoleView = attrs.field(
        factory=lambda: ConsoleView(max_lines=1000), metadata={FILL: True}
    )


@pytest.fixture(scope="module")
def filled_run_base_url() -> Iterator[str]:
    """Serve an app writing a run's output to a console as tall as the window lets it."""
    app = WebApplication(build_main_view=_FilledRunMainView).create_starlette_app()
    with _serve(app) as url:
        yield url


@pytest.fixture(scope="module")
def enlarge_run_base_url() -> Iterator[str]:
    """Serve an app writing a run's output to a console that the user can enlarge."""
    app = WebApplication(build_main_view=EnlargeRunMainView).create_starlette_app()
    with _serve(app) as url:
        yield url


@pytest.fixture(scope="module")
def filtered_run_base_url() -> Iterator[str]:
    """Serve an app writing a run's output to a console that shows its steps of five."""
    app = WebApplication(build_main_view=FilteredRunMainView).create_starlette_app()
    with _serve(app) as url:
        yield url


@pytest.fixture(scope="module")
def dialog_run_base_url() -> Iterator[str]:
    """Serve an app showing a run's output in a console, in a dialog closed at first."""
    app = WebApplication(build_main_view=DialogRunMainView).create_starlette_app()
    with _serve(app) as url:
        yield url


@pytest.fixture(scope="module")
def enlarge_deck_base_url() -> Iterator[str]:
    """Serve an app editing a run's `.export` file in an editor that enlarges."""
    app = WebApplication(build_main_view=EnlargeDeckMainView).create_starlette_app()
    with _serve(app) as url:
        yield url


@pytest.fixture(scope="module")
def sized_deck_base_url() -> Iterator[str]:
    """Serve an app editing a file in an editor of its own height, that enlarges."""
    with _serve(WebApplication(build_main_view=SizedDeckMainView).create_starlette_app()) as url:
        yield url


@pytest.fixture(scope="module")
def list_deck_base_url() -> Iterator[str]:
    """Serve an app editing a file in an editor that enlarges, over a drop-down list."""
    with _serve(WebApplication(build_main_view=ListDeckMainView).create_starlette_app()) as url:
        yield url


@pytest.fixture(scope="module")
def read_only_enlarge_deck_base_url() -> Iterator[str]:
    """Serve an app showing a run's `.export` file, read only, in an editor that enlarges."""
    app = WebApplication(build_main_view=ReadOnlyEnlargeDeckMainView).create_starlette_app()
    with _serve(app) as url:
        yield url


@pytest.fixture(scope="module")
def deck_base_url() -> Iterator[str]:
    """Serve an app editing a run's `.export` file, for the whole module."""
    with _serve(WebApplication(build_main_view=DeckMainView).create_starlette_app()) as url:
        yield url


@pytest.fixture(scope="module")
def comm_base_url() -> Iterator[str]:
    """Serve an app editing a command file in Python's colors, for the whole module."""
    with _serve(WebApplication(build_main_view=CommMainView).create_starlette_app()) as url:
        yield url


@pytest.fixture(scope="module")
def dialog_deck_base_url() -> Iterator[str]:
    """Serve an app with a text editor and a chart, both of which enlarge, in a dialog."""
    with _serve(WebApplication(build_main_view=DialogDeckMainView).create_starlette_app()) as url:
        yield url


@pytest.fixture(scope="module")
def script_base_url() -> Iterator[str]:
    """Serve an app showing a script, read only, in a dialog, for the whole module."""
    with _serve(WebApplication(build_main_view=ScriptMainView).create_starlette_app()) as url:
        yield url


@pytest.fixture(scope="module")
def places_base_url() -> Iterator[str]:
    """Serve an app with a table whose notes are editable, for the whole module."""
    with _serve(_PlacesApp().create_starlette_app()) as url:
        yield url


@pytest.fixture(scope="module")
def variables_base_url() -> Iterator[str]:
    """Serve an app with a table of cell widgets, for the whole module."""
    app = WebApplication(build_main_view=CellWidgetsMainView).create_starlette_app()
    with _serve(app) as url:
        yield url


@pytest.fixture(scope="module")
def rooms_base_url() -> Iterator[str]:
    """Serve an app with a table sorted and filtered by every column, for the whole module.

    The notes count the rooms selected: a change to one table brings the other along.
    """

    class RoomsApp(WebApplication[SortedRoomsMainView]):
        @override
        def setup_session(self, main_view: SortedRoomsMainView) -> None:
            def count(rows: list[int]) -> None:
                main_view.notes.rows = [[f"{len(rows)} selected"]]

            main_view.rooms.selection_changed.connect(count)

    app = RoomsApp(build_main_view=SortedRoomsMainView).create_starlette_app()
    with _serve(app) as url:
        yield url


@pytest.fixture(scope="module")
def chart_base_url() -> Iterator[str]:
    """Serve the pipe chart example, for the whole module."""
    app = WebApplication(build_main_view=PipeChartMainView).create_starlette_app()
    with _serve(app) as url:
        yield url


@pytest.fixture(scope="module")
def tab_sessions_base_url() -> Iterator[str]:
    """Serve the pipe chart example with a session per tab, for the whole module."""
    app = WebApplication(
        build_main_view=PipeChartMainView, settings=WebSettings(session_per_tab=True)
    ).create_starlette_app()
    with _serve(app) as url:
        yield url


@pytest.fixture(scope="module")
def chart_pages_base_url() -> Iterator[str]:
    """Serve an app with a chart on its second page, for the whole module."""
    app = WebApplication(build_main_view=ChartPagesMainView).create_starlette_app()
    with _serve(app) as url:
        yield url


class _ClickedHeatmapsApp(WebApplication[HeatmapsMainView]):
    """The heatmaps: the pickups' cell clicked named in its title, the sweep given a column more."""

    def __init__(self) -> None:
        super().__init__(build_main_view=HeatmapsMainView)

    @override
    def setup_session(self, main_view: HeatmapsMainView) -> None:
        heatmap = main_view.heatmaps.pickups

        def name_cell(column: int, row: int) -> None:
            heatmap.title = f"Pickups, cell {column}, {row}"

        def widen_sweep(_column: int, _row: int) -> None:
            main_view.heatmaps.sweep.grid = HeatmapGrid(
                [[*values, 3.0] for values in SWEEP.values],
                columns=[*SWEEP.columns, 8],
                rows=SWEEP.rows,
            )

        heatmap.clicked.connect(name_cell)
        main_view.heatmaps.sweep.clicked.connect(widen_sweep)


@pytest.fixture(scope="module")
def heatmaps_base_url() -> Iterator[str]:
    """Serve the heatmaps, for the whole module."""
    with _serve(_ClickedHeatmapsApp().create_starlette_app()) as url:
        yield url


@pytest.fixture(scope="module")
def workers_base_url() -> Iterator[str]:
    """Serve an app with a slider, for the whole module."""
    with _serve(WebApplication(build_main_view=WorkersMainView).create_starlette_app()) as url:
        yield url


def _french_booking() -> BookingMainView:
    view = BookingMainView()
    view.set_language("fr")
    return view


@pytest.fixture(scope="module")
def bookings_base_url() -> Iterator[str]:
    """Serve an app with a date input, in French, for the whole module."""
    with _serve(WebApplication(build_main_view=_french_booking).create_starlette_app()) as url:
        yield url


@pytest.fixture(scope="module")
def data_files_base_url() -> Iterator[str]:
    """Serve an app with a file path field, for the whole module."""
    with _serve(WebApplication(build_main_view=DataFileMainView).create_starlette_app()) as url:
        yield url


@pytest.fixture(scope="module")
def study_files_base_url() -> Iterator[str]:
    """Serve an app with a file path field listing the server's files, for the whole module."""
    with _serve(WebApplication(build_main_view=StudyFileMainView).create_starlette_app()) as url:
        yield url


@pytest.fixture(scope="module")
def study_files_table_base_url() -> Iterator[str]:
    """Serve an app whose table's path cells list the server's files, for the whole module."""
    app = WebApplication(build_main_view=StudyFilesTableMainView).create_starlette_app()
    with _serve(app) as url:
        yield url


@pytest.fixture(scope="module")
def data_files_table_base_url() -> Iterator[str]:
    """Serve an app with a table of file paths, for the whole module."""
    app = WebApplication(build_main_view=DataFilesTableMainView).create_starlette_app()
    with _serve(app) as url:
        yield url


@pytest.fixture(scope="module")
def site_base_url() -> Iterator[str]:
    """Serve an app with a tree, for the whole module."""
    with _serve(WebApplication(build_main_view=SiteMainView).create_starlette_app()) as url:
        yield url


@pytest.fixture(scope="module")
def tall_site_base_url() -> Iterator[str]:
    """Serve an app with a long tree capped by its `max_height`, for the whole module."""
    with _serve(WebApplication(build_main_view=TallSiteMainView).create_starlette_app()) as url:
        yield url


@pytest.fixture(scope="module")
def searched_site_base_url() -> Iterator[str]:
    """Serve an app with a tree under its search, for the whole module."""
    app = WebApplication(build_main_view=SearchedSiteMainView).create_starlette_app()
    with _serve(app) as url:
        yield url


@pytest.fixture(scope="module")
def site_plan_base_url() -> Iterator[str]:
    """Serve an app with a tree beside a plan in a splitter, for the whole module."""
    with _serve(WebApplication(build_main_view=SitePlanMainView).create_starlette_app()) as url:
        yield url


@pytest.fixture(scope="module")
def choices_base_url() -> Iterator[str]:
    """Serve an app with a check list and a multi-combobox, for the whole module."""
    with _serve(WebApplication(build_main_view=OneBaseMainView).create_starlette_app()) as url:
        yield url


@pytest.fixture(scope="module")
def records_base_url() -> Iterator[str]:
    """Serve an app with a record's details in an expander, for the whole module."""
    with _serve(WebApplication(build_main_view=RecordMainView).create_starlette_app()) as url:
        yield url


@pytest.fixture(scope="module")
def splitter_base_url() -> Iterator[str]:
    """Serve an app with a study beside its result in a splitter, for the whole module."""
    with _serve(WebApplication(build_main_view=SplitterMainView).create_starlette_app()) as url:
        yield url


@pytest.fixture(scope="module")
def vertical_splitter_base_url() -> Iterator[str]:
    """Serve an app with a chart above its table in a splitter, for the whole module."""
    app = WebApplication(build_main_view=VerticalSplitterMainView).create_starlette_app()
    with _serve(app) as url:
        yield url


@pytest.fixture(scope="module")
def sidebar_base_url() -> Iterator[str]:
    """Serve an app with a sidebar beside two pages, for the whole module."""
    with _serve(WebApplication(build_main_view=SidebarMainView).create_starlette_app()) as url:
        yield url


class _PipesApp(WebApplication[PipesMainView]):
    """Pipes listed an expander each, two to start with."""

    def __init__(self) -> None:
        super().__init__(build_main_view=PipesMainView)

    @override
    def setup_session(self, main_view: PipesMainView) -> None:
        main_view.pipes.items = PIPES


@pytest.fixture(scope="module")
def pipes_base_url() -> Iterator[str]:
    """Serve an app listing pipes, an expander each, for the whole module."""
    with _serve(_PipesApp().create_starlette_app()) as url:
        yield url


#: how many sensors' labels the smaller update changes: 4 times as many show
_FEW_SENSORS = 250


@define_view
class _Readings(ListView[int]):
    """A label per sensor, with its reading."""

    @override
    def build_item(self, item: int) -> View:
        return LabelView(text=f"Sensor {item}: 0")


@define_view
class _ReadingsMainView(MainView):
    """Readings of many sensors, of which a button updates the first few or all."""

    app_title = "Readings"
    extension = ".readings"

    update_few: ButtonView = child(ButtonView, text=f"Update {_FEW_SENSORS}")
    update_all: ButtonView = child(ButtonView, text=f"Update {4 * _FEW_SENSORS}")
    readings: _Readings = attrs.Factory(_Readings)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.readings.items = range(4 * _FEW_SENSORS)
        rounds = itertools.count(1)  # one count for both buttons, as the test counts its clicks
        self.update_few.clicked.connect(functools.partial(self._update, _FEW_SENSORS, rounds))
        self.update_all.clicked.connect(functools.partial(self._update, 4 * _FEW_SENSORS, rounds))

    def _update(self, count: int, rounds: Iterator[int]) -> None:
        """Give the first `count` sensors the next round's reading."""
        reading = next(rounds)
        for sensor, view in enumerate(self.readings.item_views[:count]):
            cast("LabelView", view).text = f"Sensor {sensor}: {reading}"


@pytest.fixture(scope="module")
def readings_base_url() -> Iterator[str]:
    """Serve an app of many sensors' readings, for the whole module."""
    with _serve(WebApplication(build_main_view=_ReadingsMainView).create_starlette_app()) as url:
        yield url


@pytest.fixture(scope="module")
def tabs_base_url() -> Iterator[str]:
    """Serve an app with a pipe's details in tabs, for the whole module."""
    with _serve(WebApplication(build_main_view=TabsMainView).create_starlette_app()) as url:
        yield url


@pytest.fixture(scope="module")
def edited_pipe_base_url() -> Iterator[str]:
    """Serve an app editing a pipe in a form dialog, for the whole module."""
    app = WebApplication(build_main_view=EditedPipeMainView).create_starlette_app()
    with _serve(app) as url:
        yield url


@pytest.fixture(scope="module")
def browser() -> Iterator[Browser]:
    with sync_playwright() as playwright:
        try:
            # the processor draws WebGL on every machine, also one with a graphics card:
            # `_NAME_A_CARD` stands for a card
            browser = playwright.chromium.launch(args=["--use-angle=swiftshader"])
        except Error as error:
            reason = f"no Chromium for Playwright: {error.message.splitlines()[0]}"
            raise pytest.skip.Exception(reason) from error
        yield browser
        browser.close()


@pytest.fixture(autouse=True)
def _no_browser_error(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Fail on a page's script error or content policy violation (`headers.py`).

    The browser only reports it, so a script or a style the policy blocks would otherwise
    just quietly not work. A frame refused to another site is the policy at work.
    """
    errors: list[Error] = []
    violations: list[str] = []
    new_context = Browser.new_context

    def record(message: ConsoleMessage) -> None:
        if "Content Security Policy" in message.text and "frame-ancestors" not in message.text:
            violations.append(message.text)

    def checked_context(browser: Browser, **kwargs: Any) -> BrowserContext:
        context = new_context(browser, **kwargs)
        context.on("weberror", lambda error: errors.append(error.error))
        context.on("console", record)
        return context

    monkeypatch.setattr(Browser, "new_context", checked_context)
    yield
    assert errors == []
    assert violations == []


#: the address of OpenStreetMap's tiles
_TILES = "https://tile.openstreetmap.org/**"


def test_map_draws_and_keeps_the_viewport_after_swaps(browser: Browser) -> None:
    app = WebApplication(build_main_view=MapMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        errors: list[str] = []
        requests: list[str] = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("request", lambda request: requests.append(request.url))
        page.goto("/")
        region = page.get_by_role("region", name="Pickup locations")
        expect(region.locator("canvas")).to_be_visible()
        expect(region).to_have_attribute("aria-busy", "false")
        image = pytest.importorskip("PIL.Image")
        pixels = image.open(io.BytesIO(region.locator("canvas").screenshot())).convert("RGB")
        red, green, blue = pixels.getpixel((pixels.width // 2, pixels.height // 2))
        assert blue > green > red
        _click_middle(region.locator("canvas"))
        expect(page.get_by_text("Clicked 40.73, -73.98")).to_be_visible()
        region.focus()
        region.press("+")
        expect(page.get_by_text("Zoom 12")).to_be_visible()
        _moved_map(page, region)
        _click_middle(region.locator("canvas"))
        expect(page.get_by_text("Clicked 48.86, 2.35")).to_be_visible()
        region.focus()
        region.press("+")
        expect(page.get_by_text("Zoom 13")).to_be_visible()
        page.get_by_role("button", name="Clear points").click()
        expect(page.get_by_text("Points cleared")).to_be_visible()
        region.focus()
        region.press("+")
        expect(page.get_by_text("Zoom 14")).to_be_visible()
        position = page.get_by_text(re.compile("^Zoom 14;"))
        previous = position.inner_text()
        bounds = region.bounding_box()
        assert bounds is not None
        x, y = bounds["x"] + bounds["width"] / 2, bounds["y"] + bounds["height"] / 2
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x + 60, y + 30, steps=5)
        page.mouse.up()
        expect(position).not_to_have_text(previous)
        assert errors == []
        assert all(request.startswith(url) for request in requests)
        assert sum("/_composeui/static/deckgl.min.js" in request for request in requests) == 1


def test_map_colors_and_sizes_its_points_and_shows_their_text(
    browser: Browser,
) -> None:
    image = pytest.importorskip("PIL.Image")
    app = WebApplication(build_main_view=ColoredMapMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        region = page.get_by_role("region", name="Depths")
        expect(region).to_have_attribute("aria-busy", "false")
        pixels = image.open(io.BytesIO(region.locator("canvas").screenshot())).convert("RGB")
        # opaque: the very color of the legend's first value
        assert pixels.getpixel((pixels.width // 2, pixels.height // 2)) == (255, 0, 0)
        # 12 pixels right of the center: inside the point of radius 16, outside one of 3
        for x in (pixels.width // 2, pixels.width // 2 + 12):
            red, green, blue = pixels.getpixel((x, pixels.height // 2))
            assert red > green + 50
            assert red > blue + 50
        bounds = region.bounding_box()
        assert bounds is not None
        center_x, center_y = bounds["x"] + bounds["width"] / 2, bounds["y"] + bounds["height"] / 2
        page.mouse.move(center_x + 10, center_y)
        expect(page.get_by_text("<b>Paris</b>", exact=True)).to_be_visible()
        page.mouse.move(center_x + 100, center_y + 100)
        expect(page.get_by_text("<b>Paris</b>", exact=True)).to_be_hidden()


def test_a_click_selects_a_map_s_point_on_the_map_shown(browser: Browser) -> None:
    app = WebApplication(build_main_view=SelectingMapMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        region = page.get_by_role("region", name="Stations")
        expect(region).to_have_attribute("aria-busy", "false")
        canvas = region.locator("canvas")
        drawn = canvas.element_handle()
        bounds = region.bounding_box()
        assert drawn is not None
        assert bounds is not None
        x, y = bounds["x"] + bounds["width"] / 2, bounds["y"] + bounds["height"] / 2

        def click(right: int, selected: str) -> None:
            page.mouse.click(x + right, y)
            expect(page.get_by_text(f"Selected: {selected}", exact=True)).to_be_visible()

        # deck.gl loses a click that comes before it follows the pointer, just after its first draw
        page.mouse.move(x, y)
        expect(page.get_by_text("Top", exact=True)).to_be_visible()
        click(0, "top")
        # each click away from the last one: two clicks at a place soon after each other zoom
        click(46, "top, far")  # beside a point of radius 3
        _wait_for_color(canvas, 46, (17, 24, 39))  # its ring
        click(8, "top, far, low")
        click(46, "top, low")
        click(0, "low")
        _wait_for_color(canvas, 0, (0, 255, 0))  # the selected one is over the other now
        page.mouse.move(x + 2, y)
        expect(page.get_by_text("Low", exact=True)).to_be_visible()
        click(46, "low, far")
        click(0, "far")
        _wait_for_color(canvas, 0, (255, 0, 0))
        with _posted(page):
            page.get_by_role("button", name="Select low").click()
        _wait_for_color(canvas, 0, (0, 255, 0))
        _wait_for_color(canvas, 46, (229, 231, 235))  # no ring: the map's background
        # the same map all along, with its tiles, not one built at each click
        assert drawn.evaluate("canvas => canvas.isConnected")


def test_a_map_draws_translucent_areas_in_a_paler_color(browser: Browser) -> None:
    def build_view() -> AreasMapMainView:
        view = AreasMapMainView()
        view.map.area_opacity = 0.4
        return view

    app = WebApplication(build_main_view=build_view).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        region = page.get_by_role("region", name="Districts")
        expect(region).to_have_attribute("aria-busy", "false")
        # 40% of green over the map's background
        _wait_for_color(region.locator("canvas"), 80, (137, 241, 141))


def test_a_map_draws_the_corners_of_its_hexagons_from_their_numbers(browser: Browser) -> None:
    app = WebApplication(build_main_view=HexagonsMapMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        region = page.get_by_role("region", name="Pickups")
        expect(region).to_have_attribute("aria-busy", "false")
        canvas = region.locator("canvas")
        green, red, background = (0, 255, 0), (255, 0, 0), (229, 231, 235)
        # 100 pixels across, side by side, and 115 from one corner to the opposite one
        for right, color in ((-54, background), (-46, green), (46, green), (54, red), (146, red)):
            _wait_for_color(canvas, right, color)
        _wait_for_color(canvas, 154, background)
        for down, color in ((-62, background), (-52, green), (52, green), (62, background)):
            _wait_for_color(canvas, 0, color, down)
        # narrow near the corner
        _wait_for_color(canvas, 25, background, -52)
        box = region.bounding_box()
        assert box is not None
        x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        page.mouse.move(x + 80, y)
        expect(region.locator(".deck-tooltip")).to_have_text("Pickups: 1")
        page.mouse.click(x, y)
        expect(page.get_by_text("Selected: 2000 pickups", exact=True)).to_be_visible()
        _wait_for_color(canvas, 50, (17, 24, 39))  # its outline


def test_a_map_draws_its_areas_under_its_points_and_a_click_selects_one(browser: Browser) -> None:
    app = WebApplication(build_main_view=AreasMapMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        posts: list[str] = []
        page.on("request", lambda request: posts.append(request.post_data or ""))
        page.goto("/")
        region = page.get_by_role("region", name="Districts")
        expect(region).to_have_attribute("aria-busy", "false")
        canvas = region.locator("canvas")
        drawn = canvas.element_handle()
        bounds = region.bounding_box()
        assert drawn is not None
        assert bounds is not None
        x, y = bounds["x"] + bounds["width"] / 2, bounds["y"] + bounds["height"] / 2
        _wait_for_color(canvas, 80, (0, 255, 0))
        _wait_for_color(canvas, -80, (255, 0, 0))
        _wait_for_color(canvas, 140, (255, 0, 0))  # its island
        _wait_for_color(canvas, -40, (229, 231, 235))  # its hole: the map's background
        _wait_for_color(canvas, -130, (156, 163, 175))  # no value
        _wait_for_color(canvas, 50, (37, 99, 235))  # a point without a value stays blue

        def hover(right: int, text: str) -> None:
            # a click on a button below the map scrolled the page
            box = region.bounding_box()
            assert box is not None
            page.mouse.move(box["x"] + box["width"] / 2 + right, box["y"] + box["height"] / 2)
            expect(region.locator(".deck-tooltip")).to_have_text(text)

        hover(50, "Station")
        hover(140, "<b>West</b>")  # as text, and not the text of the piece's index
        hover(80, "East")
        page.mouse.click(x + 80, y)
        expect(page.get_by_text("Selected: east", exact=True)).to_be_visible()
        _wait_for_color(canvas, 0, (17, 24, 39))  # its outline
        _wait_for_color(canvas, 50, (37, 99, 235))  # the point stays over the areas
        _wait_for_color(canvas, 80, (0, 255, 0))
        page.mouse.click(x - 80, y)
        expect(page.get_by_text("Selected: east, west", exact=True)).to_be_visible()
        page.mouse.click(x + 80, y)
        expect(page.get_by_text("Selected: west", exact=True)).to_be_visible()
        _wait_for_color(canvas, -60, (17, 24, 39))  # around its hole too
        # new values on the map shown, without the outlines; then other outlines, in another
        # order: the same area stays selected
        for change in ("Swap the values", "Turn the areas"):
            page.get_by_role("button", name=change).click()
            _wait_for_color(canvas, 80, (255, 0, 0))
            _wait_for_color(canvas, -80, (0, 255, 0))
            _wait_for_color(canvas, -60, (17, 24, 39))
            hover(-80, "<b>West</b>")
            hover(80, "East")
        page.get_by_role("button", name="Swap the values").click()
        # only on the outlines in their new order
        for right, color in ((80, (0, 255, 0)), (-80, (255, 0, 0)), (-130, (156, 163, 175))):
            _wait_for_color(canvas, right, color)
        hover(-80, "<b>West</b>")
        # the map kept its outlines: it asked for none
        assert not any("event=parts" in post for post in posts)
        assert drawn.evaluate("canvas => canvas.isConnected")


def test_a_click_held_on_a_map_still_acts(browser: Browser) -> None:
    app = WebApplication(build_main_view=AreasMapMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        region = page.get_by_role("region", name="Districts")
        expect(region).to_have_attribute("aria-busy", "false")
        bounds = region.bounding_box()
        assert bounds is not None
        x, y = bounds["x"] + bounds["width"] / 2, bounds["y"] + bounds["height"] / 2
        page.mouse.click(x + 80, y, delay=600)
        expect(page.get_by_text("Selected: east", exact=True)).to_be_visible()


def test_a_map_asks_for_the_outlines_that_another_tab_of_its_session_got(browser: Browser) -> None:
    app = WebApplication(build_main_view=AreasMapMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page, other = context.new_page(), context.new_page()
        for tab in (page, other):
            tab.goto("/")
            expect(tab.get_by_role("region", name="Districts")).to_have_attribute(
                "aria-busy", "false"
            )
        with _posted(page):
            page.get_by_role("button", name="Turn the areas").click()
        other.bring_to_front()
        canvas = other.get_by_role("region", name="Districts").locator("canvas")
        with other.expect_request(lambda request: "event=parts" in (request.post_data or "")):
            other.get_by_role("button", name="Swap the values").click()
        _wait_for_color(canvas, 80, (255, 0, 0))
        _wait_for_color(canvas, -80, (0, 255, 0))
        _wait_for_color(canvas, -130, (156, 163, 175))


def test_a_map_whose_values_go_on_changing_still_asks_for_its_outlines(browser: Browser) -> None:
    app = WebApplication(build_main_view=AreasMapMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page, other = context.new_page(), context.new_page()
        other.clock.install()
        for tab in (page, other):
            tab.goto("/")
        region = other.get_by_role("region", name="Districts")
        expect(region.locator("canvas")).to_be_visible()
        with _posted(page):
            page.get_by_role("button", name="Turn the areas").click()
        _pause_clock(other)

        def swap() -> None:
            shown = region.get_attribute("data-map") or ""
            other.get_by_role("button", name="Swap the values").click()
            expect(region).not_to_have_attribute("data-map", shown)

        swap()
        other.clock.run_for(600)
        swap()  # less than the wait since the first one
        with other.expect_request(lambda request: "event=parts" in (request.post_data or "")):
            other.clock.run_for(600)


def test_new_values_of_a_map_wait_for_the_answer_that_brings_its_outlines(browser: Browser) -> None:
    app = WebApplication(build_main_view=AreasMapMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        _open_counted(page)
        region = page.get_by_role("region", name="Districts")
        canvas = region.locator("canvas")
        _wait_for_color(canvas, 80, (0, 255, 0))
        shown = region.get_attribute("data-map") or ""
        held = _hold_the_first(page)
        page.get_by_role("button", name="Turn the areas").click()
        _wait_for_held(page, held, 1)
        with _received(page):
            page.get_by_role("button", name="Swap the values").click()
        page.evaluate("new Promise(requestAnimationFrame)")
        expect(region).to_have_attribute("data-map", shown)

        _let_go(page, held)
        _wait_for_color(canvas, 80, (255, 0, 0))
        _wait_for_color(canvas, -80, (0, 255, 0))


def _wait_for_color(
    canvas: Locator, right: int, color: tuple[int, int, int], down: int = 0
) -> None:
    """Wait until the map shows `color`, `right` pixels right of its center and `down` below."""
    image = pytest.importorskip("PIL.Image")
    shown = None
    canvas.page.mouse.move(0, 0)  # the box of a point's text is beside the pointer
    for _ in range(50):
        pixels = image.open(io.BytesIO(canvas.screenshot())).convert("RGB")
        shown = pixels.getpixel((pixels.width // 2 + right, pixels.height // 2 + down))
        if shown == color:
            return
    assert shown == color


def _is_red(canvas: Locator, x: int, y: int) -> bool:
    """Tell whether a map shows a red point at `x` from its left, or from its right, and `y`."""
    image = pytest.importorskip("PIL.Image")
    pixels = image.open(io.BytesIO(canvas.screenshot())).convert("RGB")
    red, green, blue = pixels.getpixel((x % pixels.width, y))
    return bool(red > green + 50 and red > blue + 50)


def test_map_shows_the_points_on_both_sides_of_the_date_line(browser: Browser) -> None:
    def build_view() -> ColoredMapMainView:
        view = ColoredMapMainView()
        view.map.center = view.map.zoom = None
        view.map.points = [
            MapMarker(latitude=0, longitude=170, value=0, radius=8, text="West"),
            MapMarker(latitude=0, longitude=-170, value=0, radius=8, text="East"),
        ]
        view.map.color_scale = ColorScale(("#ff0000", "#00ff00"), low=0, high=1)
        return view

    app = WebApplication(build_main_view=build_view).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        region = page.get_by_role("region", name="Depths")
        expect(region).to_have_attribute("aria-busy", "false")
        canvas = region.locator("canvas")
        # each point 32 pixels from its side, at half of the height of 400

        def assert_both_shown() -> None:
            assert _is_red(canvas, 32, 200)
            assert _is_red(canvas, -32, 200)

        _eventually(assert_both_shown)
        bounds = region.bounding_box()
        assert bounds is not None
        page.mouse.move(bounds["x"] + bounds["width"] - 32, bounds["y"] + 200)
        expect(page.get_by_text("East", exact=True)).to_be_visible()


def test_map_of_the_whole_world_keeps_its_zoom_and_stays_in_sight(browser: Browser) -> None:
    height = 900  # more than the world at the zoom of the fit

    def build_view() -> ColoredMapMainView:
        view = ColoredMapMainView()
        view.map.height = height
        view.map.center = view.map.zoom = None
        view.map.points = [
            MapMarker(latitude=0, longitude=longitude, value=0, radius=8)
            for longitude in (-160, -80, 0, 80, 160)
        ]
        view.map.color_scale = ColorScale(("#ff0000", "#00ff00"), low=0, high=1)
        return view

    app = WebApplication(build_main_view=build_view).create_starlette_app()
    with (
        _serve(app) as url,
        browser.new_context(base_url=url, viewport={"width": 500, "height": 1200}) as context,
    ):
        page = context.new_page()
        page.goto("/")
        region = page.get_by_role("region", name="Depths")
        expect(region).to_have_attribute("aria-busy", "false")
        canvas = region.locator("canvas")

        def assert_fitted() -> None:
            assert _is_red(canvas, 32, height // 2)
            assert _is_red(canvas, -32, height // 2)

        _eventually(assert_fitted)
        page.set_viewport_size({"width": 440, "height": 1200})
        _eventually(assert_fitted)
        bounds = region.bounding_box()
        assert bounds is not None
        x, y = bounds["x"] + 100, bounds["y"] + 100
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x + 20, y, steps=4)

        def assert_moved_only() -> None:
            assert _is_red(canvas, 52, height // 2)
            assert _is_red(canvas, -12, height // 2)

        _eventually(assert_moved_only)
        page.mouse.move(x + 20, y + 700, steps=10)
        page.mouse.up()
        # the center stops at the top of the world: the equator half of the world's height below
        # (the points span 280 degrees, as the fit leaves out one gap of 80 between two of them)
        world = (bounds["width"] - 64) * 360 / 280

        def assert_in_sight() -> None:
            assert _is_red(canvas, 52, round(height / 2 + world / 2))

        _eventually(assert_in_sight)


def test_a_double_click_zooms_a_map_across_the_date_line(browser: Browser) -> None:
    def build_view() -> MapMainView:
        view = MapMainView()
        view.map.center = MapPoint(latitude=0, longitude=179)
        view.map.zoom = 4
        return view

    app = WebApplication(build_main_view=build_view).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        region = page.get_by_role("region", name="Pickup locations")
        expect(region).to_have_attribute("aria-busy", "false")
        bounds = region.bounding_box()
        assert bounds is not None
        # 300 pixels east of the center: the zoom's animation passes the longitude 180
        x, y = bounds["x"] + bounds["width"] / 2 + 300, bounds["y"] + bounds["height"] / 2
        page.mouse.dblclick(x, y)
        expect(page.get_by_text(re.compile(r"Zoom 5; center -?0\.\d+, -167\."))).to_be_visible()


@pytest.fixture
def changing_map_page(browser: Browser) -> Iterator[Page]:
    """Open a map whose app changes it, its tiles green ones of the test's."""
    image = pytest.importorskip("PIL.Image")
    tile = io.BytesIO()
    image.new("RGB", (256, 256), (80, 160, 80)).save(tile, format="PNG")
    app = WebApplication(build_main_view=ChangingMapMainView).create_starlette_app()
    # tall enough for the map and the buttons: a click that scrolled would move the map
    with (
        _serve(app) as url,
        browser.new_context(base_url=url, viewport={"width": 1000, "height": 1100}) as context,
    ):
        context.route(
            _TILES,
            lambda route: route.fulfill(
                content_type="image/png",
                body=tile.getvalue(),
                headers={"Access-Control-Allow-Origin": "*"},
            ),
        )
        page = context.new_page()
        page.goto("/")
        expect(page.get_by_role("region", name="Depths")).to_have_attribute("aria-busy", "false")
        yield page


def _press_and_wait(page: Page, name: str) -> None:
    """Click a button of the app, until its answer reached the page."""
    with _posted(page):
        page.get_by_role("button", name=name, exact=True).click()


def _middle_of(region: Locator) -> tuple[float, float]:
    bounds = region.bounding_box()
    assert bounds is not None
    return bounds["x"] + bounds["width"] / 2, bounds["y"] + bounds["height"] / 2


def _drag_middle(page: Page, region: Locator) -> None:
    """Drag the middle of a map 100 pixels to the right."""
    x, y = _middle_of(region)
    page.mouse.move(x, y)
    page.mouse.down()
    # in small steps: the map follows from the first one on
    page.mouse.move(x + 100, y, steps=50)
    page.mouse.up()


def _click_middle(canvas: Locator) -> None:
    """Click the middle of a map, never as the second click of a double click, which zooms."""
    bounds = canvas.bounding_box()
    assert bounds is not None
    x, y = bounds["width"] / 2, bounds["height"] / 2
    canvas.click(position={"x": x + 40, "y": y})
    canvas.click(position={"x": x, "y": y})


def _shows_red(canvas: Locator, *, right: int = 0) -> Callable[[], None]:
    """Get a check that the map shows a red point `right` pixels from its middle."""

    def check() -> None:
        bounds = canvas.bounding_box()
        assert bounds is not None
        x, y = int(bounds["width"] / 2) + right, int(bounds["height"] / 2)
        assert _is_red(canvas, x, y)

    return check


def test_new_points_keep_the_map_and_its_tiles(changing_map_page: Page) -> None:
    page = changing_map_page
    region = page.get_by_role("region", name="Depths")
    canvas = region.locator("canvas")
    tiles: list[str] = []
    page.on(
        "request", lambda request: tiles.append(request.url) if "/tile." in request.url else None
    )
    _press_and_wait(page, "Go to London")
    _press_and_wait(page, "Streets")
    # the streets come on the map shown
    expect(page.get_by_role("link", name="© OpenStreetMap contributors")).to_be_visible()
    expect(region).to_have_attribute("aria-busy", "false")
    assert len(tiles) > 0
    asked, drawn = len(tiles), canvas.element_handle()
    _press_and_wait(page, "New points")
    _eventually(_shows_red(canvas))
    assert canvas.count() == 1
    assert drawn.evaluate("canvas => canvas.isConnected")
    assert len(tiles) == asked
    x, y = _middle_of(region)
    page.mouse.move(x + 5, y)
    expect(page.get_by_text("London", exact=True)).to_be_visible()
    page.mouse.click(x, y)
    expect(page.get_by_text("Clicked 51.50, 0.00")).to_be_visible()
    # the click gave the map the focus: it takes the keys, and is one stop of Tab
    expect(region).to_be_focused()
    region.press("ArrowRight")
    expect(page.get_by_text(re.compile(r"Center 51\.500, 0\.0[1-9]"))).to_be_visible()
    page.keyboard.press("Tab")
    expect(page.get_by_role("link", name="© OpenStreetMap contributors")).to_be_focused()


def test_new_points_keep_the_selected_one_in_its_ring(changing_map_page: Page) -> None:
    page = changing_map_page
    region = page.get_by_role("region", name="Depths")
    canvas = region.locator("canvas")
    image = pytest.importorskip("PIL.Image")

    def is_ringed() -> None:
        pixels = image.open(io.BytesIO(canvas.screenshot())).convert("RGB")
        # the dark ring, from 18 to 20 pixels from the middle of a point of radius 16
        assert max(pixels.getpixel((pixels.width // 2 + 19, pixels.height // 2))) < 100

    _press_and_wait(page, "New points")
    _press_and_wait(page, "Go to London")
    _eventually(_shows_red(canvas))
    page.mouse.click(*_middle_of(region))
    _eventually(is_ringed)
    _press_and_wait(page, "Add Paris first")
    places = page.locator("[data-map-part='places']")
    expect(places).to_have_attribute("data-content", re.compile(r"48\.86"))
    _eventually(is_ringed)
    _shows_red(canvas)()


def test_the_text_of_a_map_s_point_goes_with_the_point(changing_map_page: Page) -> None:
    page = changing_map_page
    page.get_by_role("button", name="New points").focus()
    page.mouse.move(*_middle_of(page.get_by_role("region", name="Depths")))
    text = page.get_by_text("<b>Paris</b>", exact=True)
    expect(text).to_be_visible()
    with _posted(page):
        page.keyboard.press("Enter")
    expect(text).to_be_hidden()


def test_new_values_and_opacity_of_a_map_keep_its_points_where_they_are(
    changing_map_page: Page,
) -> None:
    page = changing_map_page
    region = page.get_by_role("region", name="Depths")
    canvas = region.locator("canvas")
    posts: list[str] = []
    page.on("request", lambda request: posts.append(request.post_data or ""))
    places = page.locator("[data-map-part='places']").element_handle()
    _wait_for_color(canvas, 0, (255, 0, 0))
    _wait_for_color(canvas, 12, (255, 0, 0))

    _press_and_wait(page, "Invert the values")
    _wait_for_color(canvas, 0, (0, 255, 0))
    _wait_for_color(canvas, 12, (229, 231, 235))  # its radius is smaller too: the map's gray
    x, y = _middle_of(region)
    page.mouse.move(x, y)
    expect(region.locator(".deck-tooltip")).to_have_text("Inverted")
    _press_and_wait(page, "Faint points")
    _wait_for_color(canvas, 0, (114, 243, 117))  # half of the green over the gray

    # the page kept the element of the places, and asked for no part
    assert places.evaluate("part => part.isConnected")
    assert not any("event=parts" in post for post in posts)


@pytest.mark.parametrize(
    ("change", "right", "color"),
    [
        # half of each color over the map's gray
        ("Invert the values", 60, (114, 243, 117)),
        ("Shift the points", 160, (242, 115, 117)),
    ],
    ids=["marks", "places"],
)
def test_a_map_asks_for_the_part_of_its_points_that_another_tab_of_its_session_got(
    browser: Browser, change: str, right: int, color: tuple[int, int, int]
) -> None:
    view = ChangingMapMainView()
    view.map.center = MapPoint(latitude=0, longitude=0)
    view.map.points = [
        MapMarker(latitude=0, longitude=60 / PIXELS_PER_DEGREE, value=0, radius=16),
        MapMarker(latitude=0, longitude=-60 / PIXELS_PER_DEGREE, value=1, key="selected"),
    ]
    view.map.selected_keys = ["selected"]
    app = WebApplication(build_main_view=lambda: view).create_starlette_app()
    held: list[Route] = []

    def is_ask(request: PageRequest) -> bool:
        return "event=parts" in (request.post_data or "")

    def hold_the_ask(route: Route) -> None:
        if is_ask(route.request):
            held.append(route)
        else:
            route.continue_()

    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page, other = context.new_page(), context.new_page()
        for tab in (page, other):
            tab.goto("/")
            expect(tab.get_by_role("region", name="Depths")).to_have_attribute("aria-busy", "false")
        _press_and_wait(page, change)
        other.bring_to_front()
        canvas = other.get_by_role("region", name="Depths").locator("canvas")
        _wait_for_color(canvas, 60, (255, 0, 0))
        other.route("**/_composeui/widget/**", hold_the_ask)
        with other.expect_request(is_ask):
            other.get_by_role("button", name="Faint points").click()
        # until then, no point in another color, and no ring at the place that none has
        _wait_requested(other, lambda: len(held) == 1)
        _wait_for_color(canvas, 60, (229, 231, 235))
        _wait_for_color(canvas, 0, (229, 231, 235))
        held[0].continue_()
        _wait_for_color(canvas, right, color)


def test_a_new_opacity_waits_for_the_answer_that_brings_the_points(browser: Browser) -> None:
    app = WebApplication(build_main_view=ChangingMapMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        _open_counted(page)
        region = page.get_by_role("region", name="Depths")
        canvas = region.locator("canvas")
        _wait_for_color(canvas, 0, (255, 0, 0))
        shown = region.get_attribute("data-map") or ""
        held = _hold_the_first(page)
        page.get_by_role("button", name="Invert the values").click()
        _wait_for_held(page, held, 1)
        with _received(page):
            page.get_by_role("button", name="Faint points").click()
        page.evaluate("new Promise(requestAnimationFrame)")
        expect(region).to_have_attribute("data-map", shown)

        _let_go(page, held)
        _wait_for_color(canvas, 0, (114, 243, 117))


def test_new_points_leave_the_keys_to_the_map(changing_map_page: Page) -> None:
    page = changing_map_page
    region = page.get_by_role("region", name="Depths")
    held: list[Route] = []

    def hold(route: Route) -> None:
        held.append(route)

    page.route("**/_composeui/widget/**", hold, times=1)
    page.get_by_role("button", name="New points").click()
    region.focus()
    _wait_requested(page, lambda: len(held) == 1)
    with _posted(page):
        held[0].continue_()
    marks = page.locator("[data-map-part='marks']")
    expect(marks).to_have_attribute("data-content", re.compile("London"))
    page.keyboard.press("ArrowRight")
    expect(page.get_by_text(re.compile(r"^Center 48\.860, 2\.36"))).to_be_visible()


def test_new_points_let_the_user_finish_moving_the_map(changing_map_page: Page) -> None:
    page = changing_map_page
    region = page.get_by_role("region", name="Depths")
    canvas = region.locator("canvas")
    _press_and_wait(page, "Go to London")
    drawn = canvas.element_handle()
    held: list[Route] = []

    def hold(route: Route) -> None:
        held.append(route)

    page.route("**/_composeui/widget/**", hold, times=1)
    page.get_by_role("button", name="New points").click()
    x, y = _middle_of(region)
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 60, y, steps=30)

    def is_held() -> None:
        page.evaluate("0")  # Playwright gives the request to its handler during a call
        assert len(held) == 1

    _eventually(is_held)
    with _posted(page):
        held[0].continue_()
    # London's point, 60 pixels from the middle: the points are there, the user's move too
    _eventually(_shows_red(canvas, right=60))
    page.mouse.move(x + 140, y, steps=40)
    page.mouse.up()
    _eventually(_shows_red(canvas, right=140))
    # 140 pixels to the west at the zoom 12, 0.048 degrees, but for the drag's first step
    expect(page.get_by_text(re.compile("^Center 51.500, -0.04[78]$"))).to_be_visible()
    assert drawn.evaluate("canvas => canvas.isConnected")


def test_the_app_moves_a_map_that_the_user_moved(changing_map_page: Page) -> None:
    page = changing_map_page
    region = page.get_by_role("region", name="Depths")
    canvas = region.locator("canvas")
    _press_and_wait(page, "New points")
    _press_and_wait(page, "Go to London")
    _eventually(_shows_red(canvas))
    for name in ("Go to London", "Fit the points"):  # the same place, then the points'
        _drag_middle(page, region)
        expect(page.get_by_text(re.compile("^Center 51.500, -"))).to_be_visible()
        _eventually(_shows_red(canvas, right=100))
        _press_and_wait(page, name)
        _eventually(_shows_red(canvas))
        _click_middle(canvas)  # takes the text of the move away
        expect(page.get_by_text("Clicked 51.50, 0.00")).to_be_visible()


def test_the_app_s_viewport_takes_a_move_not_sent_yet_away(changing_map_page: Page) -> None:
    page = changing_map_page
    region = page.get_by_role("region", name="Depths")
    _press_and_wait(page, "New points")
    _press_and_wait(page, "Go to London")
    _eventually(_shows_red(region.locator("canvas")))
    page.clock.install()
    _pause_clock(page)
    moves: list[str] = []
    page.on("request", lambda request: moves.append(request.post_data or ""))
    _drag_middle(page, region)
    _press_and_wait(page, "Fit the points")
    expect(region).to_have_attribute("data-map", re.compile('"zoom":null'))
    page.clock.run_for(1000)
    _press_and_wait(page, "New points")
    assert [move for move in moves if "viewport" in move] == []


def test_a_map_locked_then_unlocked_takes_the_user_s_moves_again(changing_map_page: Page) -> None:
    page = changing_map_page
    region = page.get_by_role("region", name="Depths")
    canvas = region.locator("canvas")
    _press_and_wait(page, "New points")
    _press_and_wait(page, "Go to London")
    _press_and_wait(page, "Lock")
    expect(region).to_have_attribute("data-map", re.compile('"enabled":false'))
    _eventually(_shows_red(canvas))
    _drag_middle(page, region)
    # the point is still in the middle
    page.mouse.move(*_middle_of(region))
    expect(page.get_by_text("London", exact=True)).to_be_visible()
    _press_and_wait(page, "Lock")
    expect(region).to_have_attribute("data-map", re.compile('"enabled":true'))
    _eventually(_shows_red(canvas))
    _drag_middle(page, region)
    expect(page.get_by_text(re.compile("^Center 51.500, -"))).to_be_visible()
    _eventually(_shows_red(canvas, right=100))


def test_a_map_enlarged_takes_new_points(changing_map_page: Page) -> None:
    page = changing_map_page
    region = page.get_by_role("region", name="Depths")
    canvas = region.locator("canvas")
    _press_and_wait(page, "Fit the points")
    drawn = canvas.element_handle()
    button = page.get_by_role("button", name="New points")
    held: list[Route] = []

    def hold(route: Route) -> None:
        held.append(route)

    page.route("**/_composeui/widget/**", hold, times=1)
    button.click()
    page.get_by_role("button", name="Enlarge").click()

    def is_large() -> None:
        bounds = canvas.bounding_box()  # a call, during which Playwright gives the request
        assert len(held) == 1
        assert bounds is not None
        assert bounds["height"] > 500

    _eventually(is_large)
    with _posted(page):
        held[0].continue_()
    _eventually(_shows_red(canvas))
    is_large()
    page.keyboard.press("Escape")
    expect(region).to_have_css("height", "400px")
    _eventually(_shows_red(canvas))
    assert drawn.evaluate("canvas => canvas.isConnected")


def test_map_fits_loaded_points_and_resizes_without_pinning_the_viewport(browser: Browser) -> None:
    image = pytest.importorskip("PIL.Image")
    app = WebApplication(build_main_view=AutoMapMainView).create_starlette_app()
    with (
        _serve(app) as url,
        browser.new_context(base_url=url, viewport={"width": 1000, "height": 800}) as context,
    ):
        page = context.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto("/")
        region = page.get_by_role("region", name="Pickup locations")
        canvas = region.locator("canvas")
        expect(canvas).to_be_visible()
        _click_middle(canvas)
        expect(page.get_by_text(re.compile(r"Clicked -?0\.00, -?0\.00"))).to_be_visible()
        _moved_map(page, region)
        _click_middle(canvas)
        expect(page.get_by_text("Clicked 48.86, 2.35")).to_be_visible()

        def assert_fitted() -> None:
            pixels = image.open(io.BytesIO(canvas.screenshot())).convert("RGB")
            colors = pixels.load()
            dots = [
                (x, y)
                for y in range(pixels.height)
                for x in range(pixels.width)
                if colors[x, y][2] > colors[x, y][1] + 30 and colors[x, y][1] > colors[x, y][0] + 10
            ]
            assert dots
            left = min(x for x, _y in dots)
            right = pixels.width - 1 - max(x for x, _y in dots)
            top = min(y for _x, y in dots)
            bottom = pixels.height - 1 - max(y for _x, y in dots)
            assert min(left, right, top, bottom) >= 28
            assert min(left, right, top, bottom) <= 36

        _eventually(assert_fitted)
        page.set_viewport_size({"width": 420, "height": 800})
        _eventually(assert_fitted)  # once redrawn at its new size
        _click_middle(canvas)
        expect(page.get_by_text("Clicked 48.86, 2.35")).to_be_visible()
        region.focus()
        region.press("+")
        position = page.get_by_text(re.compile("^Zoom "))
        expect(position).to_be_visible()
        chosen_zoom = int(position.inner_text().split(";")[0].split()[1])
        page.get_by_role("button", name="Clear points").click()
        expect(page.get_by_text("Points cleared")).to_be_visible()
        _click_middle(canvas)
        expect(page.get_by_text("Clicked 48.86, 2.35")).to_be_visible()
        region.focus()
        region.press("+")
        expect(page.get_by_text(f"Zoom {chosen_zoom + 1};")).to_be_visible()
        assert errors == []


_LAND = (211, 217, 224)
_SEA = "rgb(238, 242, 246)"
_RED_TILE = (200, 80, 80)


def _middle_color(region: Locator) -> tuple[int, int, int]:
    image = pytest.importorskip("PIL.Image")
    pixels = image.open(io.BytesIO(region.locator("canvas").screenshot())).convert("RGB")
    color: tuple[int, int, int] = pixels.getpixel((pixels.width // 2, pixels.height // 2))
    return color


@pytest.mark.parametrize(
    ("latitude", "longitude", "color"),
    [
        pytest.param(47, 2, (211, 217, 224), id="land"),
        pytest.param(40, -40, (238, 242, 246), id="sea"),
        pytest.param(67.5, 180, (211, 217, 224), id="no-border-at-the-date-line"),
    ],
)
def test_a_map_shows_the_countries_without_asking_another_site(
    browser: Browser, latitude: float, longitude: float, color: tuple[int, int, int]
) -> None:
    def build_view() -> MapMainView:
        view = MapMainView()
        view.map.background = CountryOutlines()
        view.map.points = []
        view.map.center = MapPoint(latitude=latitude, longitude=longitude)
        view.map.zoom = 4
        return view

    app = WebApplication(build_main_view=build_view)
    with _serve(app.create_starlette_app()) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        asked: list[str] = []
        page.on("request", lambda request: asked.append(request.url))
        page.goto("/")
        region = page.get_by_role("region", name="Pickup locations")
        expect(region).to_have_attribute("aria-busy", "false")

        def shows_the_color() -> None:
            assert _middle_color(region) == color

        _eventually(shows_the_color)
        assert [address for address in asked if not address.startswith(url)] == []


def test_a_map_shows_the_tiles_of_a_server_that_the_app_agreed_to(browser: Browser) -> None:
    image = pytest.importorskip("PIL.Image")
    tile = io.BytesIO()
    image.new("RGB", (256, 256), _RED_TILE).save(tile, format="PNG")

    def build_view() -> MapMainView:
        view = MapMainView()
        view.map.background = TileServer(
            "https://tiles.example.org/maps/{z}/{x}/{y}.png", attribution="© Example"
        )
        view.map.points = []  # one would hide the tile in the middle
        return view

    settings = WebSettings(page_needs=PageNeeds(data_from=["https://tiles.example.org"]))
    app = WebApplication(build_main_view=build_view, settings=settings)
    with _serve(app.create_starlette_app()) as url, browser.new_context(base_url=url) as context:
        context.route(
            "https://tiles.example.org/maps/**",
            lambda route: route.fulfill(
                content_type="image/png",
                body=tile.getvalue(),
                headers={"Access-Control-Allow-Origin": "*"},
            ),
        )
        page = context.new_page()
        asked: list[str] = []
        page.on("request", lambda request: asked.append(request.url))
        page.goto("/")
        region = page.get_by_role("region", name="Pickup locations")
        expect(region).to_have_attribute("aria-busy", "false")
        expect(page.get_by_text("© Example")).to_be_visible()
        _eventually(lambda: _shows_color(region, _RED_TILE))
        assert [address for address in asked if "countries.json" in address] == []


def test_a_map_asks_again_for_the_countries_that_did_not_load(browser: Browser) -> None:
    def build_view() -> MapMainView:
        view = MapMainView()
        view.map.background = CountryOutlines()
        view.map.points = []
        view.map.center = MapPoint(latitude=47, longitude=2)
        view.map.zoom = 4
        return view

    app = WebApplication(build_main_view=build_view)
    with _serve(app.create_starlette_app()) as url, browser.new_context(base_url=url) as context:
        # the network fails once; the app answers the next request
        context.route("**/countries.json*", lambda route: route.abort(), times=1)
        page = context.new_page()
        page.goto("/")
        region = page.get_by_role("region", name="Pickup locations")
        _eventually(lambda: _shows_color(region, _LAND))


@contextlib.contextmanager
def _map_of_failing_tiles(
    browser: Browser, statuses: list[int], failing: str = ".png", absent: str = "none"
) -> Generator[tuple[Page, list[str]], None, None]:
    """Show France, whose `failing` tiles answer the last of `statuses`; give those asked for.

    The server has no `absent` tile. A click on the map shows the countries in place of the tiles.
    """
    image = pytest.importorskip("PIL.Image")
    tile = io.BytesIO()
    image.new("RGB", (256, 256), _RED_TILE).save(tile, format="PNG")
    asked: list[str] = []

    def build_view() -> MapMainView:
        view = MapMainView()
        view.map.background = OPEN_STREET_MAP
        view.map.points = []
        view.map.center = MapPoint(latitude=47, longitude=2)
        view.map.zoom = 4
        view.map.clicked.connect(lambda: setattr(view.map, "background", CountryOutlines()))
        return view

    def serve_tile(route: Route) -> None:
        asked.append(route.request.url)
        status = statuses[-1] if route.request.url.endswith(failing) else 200
        route.fulfill(
            status=404 if route.request.url.endswith(absent) else status,
            content_type="image/png",
            body=tile.getvalue(),
            headers={"Access-Control-Allow-Origin": "*"},
        )

    app = WebApplication(build_main_view=build_view)
    with _serve(app.create_starlette_app()) as url, browser.new_context(base_url=url) as context:
        context.route(_TILES, serve_tile)
        page = context.new_page()
        page.clock.install()
        page.goto("/")
        region = page.get_by_role("region", name="Pickup locations")
        expect(region).to_have_attribute("aria-busy", "false")
        _eventually(lambda: _shows_color(region, _LAND))
        yield page, asked


def _shows_color(region: Locator, color: tuple[int, int, int]) -> None:
    assert _middle_color(region) == color


@pytest.mark.parametrize("is_back_online", [True, False], ids=["back-online", "after-a-wait"])
def test_a_map_shows_the_countries_until_its_tile_server_answers(
    browser: Browser, is_back_online: bool
) -> None:
    statuses = [503]
    with _map_of_failing_tiles(browser, statuses) as (page, _asked):
        statuses.append(200)
        if is_back_online:
            page.context.set_offline(True)
            page.context.set_offline(False)
        else:
            page.clock.fast_forward(30_000)
        region = page.get_by_role("region", name="Pickup locations")
        _eventually(lambda: _shows_color(region, _RED_TILE))
        expect(region).not_to_have_css("background-color", _SEA)  # nor the countries over it


def test_a_map_asks_again_only_for_the_tile_that_failed(browser: Browser) -> None:
    statuses = [503]
    middle, absent = "/4/8/5.png", "/4/7/5.png"
    with _map_of_failing_tiles(browser, statuses, middle, absent) as (page, asked):
        assert [address for address in asked if address.endswith(absent)] != []
        statuses.append(200)
        page.context.set_offline(True)
        page.context.set_offline(False)
        region = page.get_by_role("region", name="Pickup locations")
        _eventually(lambda: _shows_color(region, _RED_TILE))
        expect(region).to_have_css("background-color", _SEA)  # a tile is still missing
        assert {address[-len(middle) :] for address in asked if asked.count(address) > 1} == {
            middle
        }


def test_a_map_whose_tiles_failed_is_ready_once_the_app_chooses_the_countries(
    browser: Browser,
) -> None:
    with _map_of_failing_tiles(browser, [404]) as (page, _asked):
        region = page.get_by_role("region", name="Pickup locations")
        with _posted(page):
            page.mouse.click(*_middle_of(region))
        expect(page.get_by_text("© OpenStreetMap contributors")).to_have_count(0)
        expect(region).to_have_attribute("aria-busy", "false")
        _eventually(lambda: _shows_color(region, _LAND))


def test_a_map_does_not_ask_again_for_tiles_that_its_server_does_not_have(
    browser: Browser,
) -> None:
    with _map_of_failing_tiles(browser, [404]) as (page, asked):
        count = len(asked)
        page.clock.fast_forward(300_000)
        page.context.set_offline(True)
        page.context.set_offline(False)
        # drawn again since: a new try would have asked by then
        with _posted(page):
            page.get_by_role("region", name="Pickup locations").press("ArrowUp")
        assert len(asked) == len(set(asked))
        assert count > 0


def test_map_renders_osm_tiles_with_attribution_and_an_origin_referrer(browser: Browser) -> None:
    image = pytest.importorskip("PIL.Image")
    tile = io.BytesIO()
    image.new("RGB", (256, 256), (80, 160, 80)).save(tile, format="PNG")

    def build_view() -> MapMainView:
        view = MapMainView()
        view.map.background = OPEN_STREET_MAP
        return view

    app = WebApplication(build_main_view=build_view)
    with _serve(app.create_starlette_app()) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        errors: list[str] = []
        referrers: list[str | None] = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on(
            "console",
            lambda message: errors.append(message.text) if message.type == "error" else None,
        )

        def serve_tile(route: Route) -> None:
            referrers.append(route.request.headers.get("referer"))
            assert "cookie" not in route.request.headers
            route.fulfill(
                content_type="image/png",
                body=tile.getvalue(),
                headers={"Access-Control-Allow-Origin": "*"},
            )

        page.route(_TILES, serve_tile)
        page.goto("/")
        region = page.get_by_role("region", name="Pickup locations")
        expect(region).to_have_attribute("aria-busy", "false")
        expect(page.get_by_role("link", name="© OpenStreetMap contributors")).to_be_visible()
        assert errors == []
        pixels = image.open(io.BytesIO(region.locator("canvas").screenshot())).convert("RGB")
        assert pixels.getpixel((10, 10)) == (80, 160, 80)
        assert len(referrers) > 0
        assert set(referrers) == {url + "/"}
        assert errors == []


def _pause_clock(page: Page) -> None:
    """Stop the page's timers (`page.clock.install()` first) until the test runs them.

    A move's post then waits for the test's `page.clock.run_for`, not for real time.
    """
    now = page.evaluate("() => Date.now()")
    page.clock.pause_at(datetime.datetime.fromtimestamp(now / 1000 + 1, tz=datetime.timezone.utc))


def _beam_page(context: BrowserContext) -> tuple[Page, Locator, list[str]]:
    """Open the beam example, drawn: its region, and each address of a geometry it fetched."""
    page = context.new_page()
    fetched: list[str] = []
    page.on(
        "request", lambda request: fetched.append(request.url) if "/mesh?" in request.url else None
    )
    page.goto("/")
    region = page.get_by_role("region", name="Cantilever beam")
    expect(region.locator("canvas")).to_be_visible()
    expect(region).to_have_attribute("aria-busy", "false")
    return page, region, fetched


def _beam_app() -> Starlette:
    pytest.importorskip("numpy")  # the mesh extra's
    from tests.beam import BeamMainView  # noqa: PLC0415 (NumPy's)

    return WebApplication(build_main_view=BeamMainView).create_starlette_app()


def test_a_mesh_draws_turns_with_the_user_and_keeps_its_canvas_across_swaps(
    browser: Browser,
) -> None:
    image = pytest.importorskip("PIL.Image")
    with _serve(_beam_app()) as url, browser.new_context(base_url=url) as context:
        page, region, fetched = _beam_page(context)
        canvas = region.locator("canvas")

        def colors() -> set[str]:
            """Get the hues drawn: the groups' blue and orange, the other cells' grey."""
            pixels = image.open(io.BytesIO(canvas.screenshot())).convert("RGB").getdata()
            hues = set()
            for red, _green, blue in pixels:
                if blue > red + 60:
                    hues.add("blue")
                elif red > blue + 60:
                    hues.add("orange")
            return hues

        def drawn_in_color() -> None:
            assert colors() == {"blue", "orange"}

        _eventually(drawn_in_color)
        camera = page.get_by_text(re.compile("^Camera at"))
        bounds = region.bounding_box()
        assert bounds is not None
        x, y = bounds["x"] + bounds["width"] / 2, bounds["y"] + bounds["height"] / 2
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x + 80, y + 40, steps=8)
        page.mouse.up()
        expect(camera).to_be_visible()
        turned = camera.inner_text()
        region.press("+")  # the click gave it the focus
        expect(camera).not_to_have_text(turned)
        # a swap of the view's fragment: the same canvas, the same surfaces
        shown = canvas.element_handle()
        with _posted(page):
            page.get_by_label("Cell edges").uncheck()
        expect(region).not_to_have_attribute("data-mesh", re.compile('"edges":true'))
        assert page.evaluate("canvas => canvas.closest('[data-mesh]') !== null", shown)
        assert len(fetched) == 1
        # other surfaces: fetched again, on the same canvas. The request leaves once the new
        # element is in the page: only then is `aria-busy` the new element's, not the old one's.
        # Playwright reports a request only during a call to it, never during a sleep
        with page.expect_request(lambda request: "/mesh?" in request.url):
            page.get_by_label("Other cells").select_option("Hidden")
        expect(region).to_have_attribute("aria-busy", "false")
        assert len(fetched) == 2
        assert page.evaluate("canvas => canvas.closest('[data-mesh]') !== null", shown)


def test_a_camera_that_the_app_sets_is_shown_and_not_posted_back(browser: Browser) -> None:
    with _serve(_beam_app()) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.clock.install()
        posts: list[str] = []

        def record(request: PageRequest) -> None:
            if request.method == "POST":
                posts.append(request.post_data or "")

        page.on("request", record)
        page.goto("/")
        region = page.get_by_role("region", name="Cantilever beam")
        expect(region).to_have_attribute("aria-busy", "false")
        _pause_clock(page)
        region.focus()
        region.press("+")
        with _posted(page):
            page.clock.run_for(1000)  # past the pause after a move
        expect(page.get_by_text(re.compile("^Camera at"))).to_be_visible()
        with _posted(page):
            page.get_by_role("button", name="Fit the beam").click()
        fitted = page.get_by_text("Fitted to the beam")
        expect(fitted).to_be_visible()
        page.clock.run_for(1000)
        with _posted(page):
            page.get_by_label("Cell edges").uncheck()
        expect(fitted).to_be_visible()
        assert sum("event=camera" in post for post in posts) == 1


_FROM_THE_SIDE = MeshCamera(position=(2, -9, 3), focal_point=(2, 0.5, 0.5), view_up=(0, 0, 1))


@define_view
class _FixedCameraMesh(MeshView):
    camera: Union[MeshCamera, CameraPreset, CameraSide, None] = attrs.field(
        default=_FROM_THE_SIDE, converter=lambda _camera: _FROM_THE_SIDE
    )


@define_view
class _FixedCameraMainView(MainView):
    mesh: MeshView = child(_FixedCameraMesh, title="Fixed beam", description="A beam")


@define_view
class _CameraPutBackMainView(MainView):
    mesh: MeshView = child(
        MeshView, title="Fixed beam", description="A beam", camera=_FROM_THE_SIDE
    )

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.mesh.camera_changed.connect(self._put_back)

    def _put_back(self) -> None:
        self.mesh.camera = _FROM_THE_SIDE


@pytest.mark.parametrize("view_class", [_FixedCameraMainView, _CameraPutBackMainView])
def test_a_mesh_shows_the_camera_that_the_app_gives_as_the_user_moves_it(
    browser: Browser, view_class: type[_FixedCameraMainView | _CameraPutBackMainView]
) -> None:
    pytest.importorskip("numpy")  # the mesh extra's
    from tests.beam import beam  # noqa: PLC0415 (NumPy's)

    def build() -> _FixedCameraMainView | _CameraPutBackMainView:
        main_view = view_class()
        main_view.mesh.mesh = beam(4)
        return main_view

    app = WebApplication(build_main_view=build).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        region = page.get_by_role("region", name="Fixed beam")
        expect(region).to_have_attribute("aria-busy", "false")
        region.focus()
        canvas = region.locator("canvas")
        fixed = canvas.screenshot()
        cameras: list[list[str]] = []
        for _move in range(2):
            with page.expect_response(_answers_a_widget_post) as answer:
                region.press("+")
            # drawn at the user's camera before it was posted
            _wait_for(page, lambda: canvas.screenshot() == fixed)
            posted = parse_qs(answer.value.request.post_data or "")
            cameras.append(posted["position"])
        assert cameras[0] == cameras[1]  # the second starts from the app's camera again


def test_a_mesh_shows_its_description_without_webgl(browser: Browser) -> None:
    with _serve(_beam_app()) as url, browser.new_context(base_url=url) as context:
        # a browser that has no WebGL: no context of either kind
        context.add_init_script(
            "const getContext = HTMLCanvasElement.prototype.getContext;"
            "HTMLCanvasElement.prototype.getContext = function (kind, ...rest) {"
            "  return kind.startsWith('webgl') ? null : getContext.call(this, kind, ...rest);"
            "};"
        )
        page = context.new_page()
        page.goto("/")
        description = page.get_by_text(
            "A beam of hexahedra, clamped at x = 0 and loaded at its free end"
        )
        expect(page.get_by_role("region", name="Cantilever beam")).to_be_hidden()
        # nothing drawn: no image to save
        expect(page.get_by_role("button", name="Save Image")).to_be_hidden()
        # shown, not only read out: a screen reader's text is a pixel wide
        expect(description).not_to_have_class(re.compile("sr-only"))
        box = description.bounding_box()
        assert box is not None
        assert box["width"] > 100


#: a browser that names a graphics card: the tests' own names SwiftShader, the processor's
_NAME_A_CARD = """
const getParameter = WebGL2RenderingContext.prototype.getParameter;
WebGL2RenderingContext.prototype.getParameter = function (name) {
  const isRenderer = name === this.RENDERER || name === 0x9246;  // UNMASKED_RENDERER_WEBGL
  return isRenderer ? "ANGLE (NVIDIA GeForce RTX 2080)" : getParameter.call(this, name);
};
"""


@define_view
class _EdgesMainView(MainView):
    thin: MeshView = child(MeshView, title="Thin edges", edge_color="#ff0000", edge_width=1)
    wide: MeshView = child(MeshView, title="Wide edges", edge_color="#ff0000", edge_width=6)


def test_a_mesh_draws_its_edges_as_wide_and_in_the_color_it_sets_but_not_its_lines(
    browser: Browser,
) -> None:
    pytest.importorskip("numpy")  # the mesh extra's
    image = pytest.importorskip("PIL.Image")

    def counts(canvas: Locator) -> tuple[int, int]:
        """Get the count of the red edges' pixels, and of the blue beam's on the right."""
        pixels = image.open(io.BytesIO(canvas.screenshot())).convert("RGB")
        middle = pixels.width // 2
        edges = beam = 0
        for index, (red, _green, blue) in enumerate(pixels.getdata()):
            edges += red > blue + 60
            beam += index % pixels.width > middle and blue > red + 60
        return edges, beam

    def build() -> _EdgesMainView:
        main_view = _EdgesMainView()
        # a square on the left, its edges drawn, and a beam on the right, a line cell
        points = [[0.0, 0, 0], [1.0, 0, 0], [1.0, 1, 0], [0.0, 1, 0], [2.0, 0.5, 0], [3.0, 0.5, 0]]
        # far from the origin: the last bits of the coordinates hold the shape
        points = [[1000.1 + x, y, z] for x, y, z in points]
        mesh = Mesh(points, {CellType.QUAD: [[0, 1, 2, 3]], CellType.LINE: [[4, 5]]})
        main_view.thin.mesh = main_view.wide.mesh = mesh
        return main_view

    app = WebApplication(build_main_view=build).create_starlette_app()
    drawn: dict[tuple[bool, str], tuple[int, int]] = {}
    with _serve(app) as url:
        for has_card in (True, False):
            with browser.new_context(base_url=url) as context:
                if has_card:
                    context.add_init_script(_NAME_A_CARD)
                page = context.new_page()
                page.goto("/")

                def both_drawn(page: Page = page, *, has_card: bool = has_card) -> None:
                    for name in ("Thin edges", "Wide edges"):
                        canvas = page.get_by_role("region", name=name).locator("canvas")
                        drawn[has_card, name] = counts(canvas)
                        assert min(drawn[has_card, name]) > 0

                _eventually(both_drawn)
    (thin_edges, thin_beam), (wide_edges, wide_beam) = (
        drawn[True, "Thin edges"],
        drawn[True, "Wide edges"],
    )
    assert wide_edges > 2 * thin_edges
    assert wide_beam == thin_beam > 0
    # as wide without a graphics card, on a canvas of twice the pixels
    assert drawn[False, "Wide edges"] == pytest.approx((wide_edges, wide_beam), rel=0.2)
    assert drawn[False, "Wide edges"][0] > 2 * drawn[False, "Thin edges"][0]


@define_view
class _BoxMainView(MainView):
    # no text at the mouse, which would be in the pictures of the box
    box: MeshView = child(MeshView, title="Box", edges=False, hover_texts={})
    camera: LabelView = child(LabelView, text="Not moved")
    top: ButtonView = child(ButtonView, text="Top")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.box.camera_changed.connect(self._show_camera)

    def _show_camera(self) -> None:
        self.camera.text = "Moved"


#: a box 4 long, 1 wide and 1 high, in VTK's order of a hexahedron's points
_BOX = Mesh(
    [[x, y, z] for z in (0, 1) for x, y in ((0, 0), (4, 0), (4, 1), (0, 1))],
    {CellType.HEXAHEDRON: [[0, 1, 2, 3, 4, 5, 6, 7]]},
)


def _box_app() -> Starlette:
    def build() -> _BoxMainView:
        main_view = _BoxMainView()
        main_view.box.mesh = _BOX
        return main_view

    return WebApplication(build_main_view=build).create_starlette_app()


def _drawn_box(canvas: Locator) -> tuple[int, int, int, int]:
    """Get the left, top, right and bottom of the pixels that the canvas draws on its background."""
    image = pytest.importorskip("PIL.Image")
    pixels = image.open(io.BytesIO(canvas.screenshot())).convert("RGB")
    background = pixels.getpixel((0, 0))
    columns, rows = [], []
    for index, color in enumerate(pixels.getdata()):
        if max(abs(a - b) for a, b in zip(color, background)) > 30:
            columns.append(index % pixels.width)
            rows.append(index // pixels.width)
    return min(columns), min(rows), max(columns), max(rows)


def _fitted_box(
    width: float, height: float, side: CameraPreset | None = None
) -> tuple[float, float, float, float]:
    """Get where the box's corners stand in a canvas of this size, its camera fitted in Python."""
    camera = mesh_fit(_BOX, [], OtherCells.TRANSPARENT, side).camera(width / height)
    position = [float(value) for value in camera.position]
    sight = [f - p for f, p in zip(camera.focal_point, position)]
    length = math.hypot(*sight)
    sight = [value / length for value in sight]
    up = list(camera.view_up)
    right = [
        sight[1] * up[2] - sight[2] * up[1],
        sight[2] * up[0] - sight[0] * up[2],
        sight[0] * up[1] - sight[1] * up[0],
    ]
    length = math.hypot(*right)
    right = [value / length for value in right]
    up = [
        right[1] * sight[2] - right[2] * sight[1],
        right[2] * sight[0] - right[0] * sight[2],
        right[0] * sight[1] - right[1] * sight[0],
    ]
    # VTK's 30 degrees, top to bottom: half the height at a slope of tan(15)
    scale = height / 2 / math.tan(math.radians(15))
    xs, ys = [], []
    for point in _BOX.points.tolist():
        ray = [p - c for p, c in zip(point, position)]
        depth = sum(r * s for r, s in zip(ray, sight))
        xs.append(width / 2 + sum(r * a for r, a in zip(ray, right)) / depth * scale)
        ys.append(height / 2 - sum(r * a for r, a in zip(ray, up)) / depth * scale)
    return min(xs), min(ys), max(xs), max(ys)


@pytest.mark.parametrize("move", ["drag", "key"])
def test_a_fitted_mesh_fills_its_canvas_at_each_width_until_the_user_moves_it(
    browser: Browser, move: str
) -> None:
    pytest.importorskip("numpy")  # the mesh extra's
    with _serve(_box_app()) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.set_viewport_size({"width": 900, "height": 700})
        page.goto("/")
        region = page.get_by_role("region", name="Box")
        expect(region).to_have_attribute("aria-busy", "false")
        canvas = region.locator("canvas")

        def fitted_at_its_width() -> None:
            # the camera that the page fits is the one that Python fits, at the canvas's size
            size = canvas.bounding_box()
            assert size is not None
            expected = _fitted_box(size["width"], size["height"])
            assert _drawn_box(canvas) == pytest.approx(expected, abs=2)

        _eventually(fitted_at_its_width)
        page.set_viewport_size({"width": 500, "height": 700})
        _eventually(fitted_at_its_width)

        # the user's camera stays at another width, also while a drag lasts: the box as high
        # as before
        bounds = region.bounding_box()
        assert bounds is not None
        x, y = bounds["x"] + bounds["width"] / 2, bounds["y"] + bounds["height"] / 2
        if move == "drag":
            page.mouse.move(x, y)
            page.mouse.down()
            page.mouse.move(x + 20, y, steps=4)
        else:
            region.focus()
            region.press("+")
        narrow = canvas.bounding_box()
        assert narrow is not None
        _left, top, _right, bottom = moved = _drawn_box(canvas)
        page.set_viewport_size({"width": 900, "height": 700})

        def drawn_wider() -> None:
            # the canvas drawn at its new width: the box at its new center
            box = canvas.bounding_box()
            assert box is not None
            assert box["width"] > narrow["width"] + 200
            assert _drawn_box(canvas)[0] > moved[0] + 50

        _eventually(drawn_wider)
        # zoomed in, the box can pass the narrow canvas's sides: its height alone
        _left, again_top, _right, again_bottom = _drawn_box(canvas)
        assert (again_top, again_bottom) == pytest.approx((top, bottom), abs=1)
        if move == "drag":
            page.mouse.up()
        expect(page.get_by_text("Moved")).to_be_visible()


def test_a_click_in_place_on_a_mesh_leaves_the_camera_to_the_app(browser: Browser) -> None:
    """The hand's tremble in a click turns nothing, and the app's fit still follows the width."""
    pytest.importorskip("numpy")  # the mesh extra's
    with _serve(_box_app()) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.set_viewport_size({"width": 900, "height": 700})
        page.goto("/")
        region = page.get_by_role("region", name="Box")
        expect(region).to_have_attribute("aria-busy", "false")
        canvas = region.locator("canvas")
        at_rest = _drawn_box(canvas)
        x, y = _press(page, region)
        page.mouse.move(x + 1, y + 1)
        page.mouse.up()
        assert _drawn_box(canvas) == at_rest
        page.set_viewport_size({"width": 500, "height": 700})

        def fitted() -> None:
            size = canvas.bounding_box()
            assert size is not None
            assert _drawn_box(canvas) == pytest.approx(
                _fitted_box(size["width"], size["height"]), abs=2
            )

        _eventually(fitted)
        # a later post, which the click's would precede
        with _posted(page):
            page.get_by_role("button", name="Top").click()
        expect(page.get_by_text("Not moved")).to_be_visible()


@define_view
class _PickMainView(MainView):
    mesh: MeshView
    picked: LabelView = child(LabelView, text="Nothing")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.mesh.clicked.connect(self._show)

    def _show(self, pick: MeshPick) -> None:
        self.picked.text = _pick_text(pick)


def _pick_text(pick: MeshPick) -> str:
    return f"Cell {pick.cell}, point {pick.point}, {pick.group}, {pick.groups}"


def _place_in(region: Locator, case: PickCase) -> tuple[float, float]:
    """Find where the page shows the place of `case`."""
    box = region.bounding_box()
    assert box is not None
    camera = case.options.get("camera")
    if not isinstance(camera, MeshCamera):
        move = MeshDisplacements().move(
            case.mesh,
            case.options.get("deformation"),
            case.options.get("deformation_scale", 1.0),
            fits_undeformed=False,
        )
        camera = mesh_fit(
            case.mesh,
            case.options.get("shown_groups", []),
            case.options.get("other_cells", OtherCells.TRANSPARENT),
            camera,
            move,
        ).camera(box["width"] / box["height"])
    x, y = on_screen(camera, box["width"], box["height"], case.target)
    return box["x"] + x + case.offset[0], box["y"] + y + case.offset[1]


@pytest.mark.parametrize("name", list(PICK_CASES))
def test_a_click_on_a_mesh_gives_its_cell_its_point_and_its_groups(
    browser: Browser, name: str
) -> None:
    pytest.importorskip("numpy")  # the mesh extra's
    case = PICK_CASES[name]
    app = WebApplication(build_main_view=lambda: _PickMainView(mesh=case.view()))
    with (
        _serve(app.create_starlette_app()) as url,
        browser.new_context(base_url=url) as context,
    ):
        page = context.new_page()
        page.goto("/")
        region = page.get_by_role("region", name="Mesh")
        expect(region).to_have_attribute("aria-busy", "false")
        place = _place_in(region, case)
        if case.expected is None:
            posts: list[str] = []
            page.on("request", lambda request: posts.append(request.method))
            page.mouse.click(*place)
            # what the click would post leaves before a later move's
            with _posted(page):
                region.press("+")
            assert posts == ["POST"]
        else:
            page.mouse.click(*place)
            expect(page.get_by_text(_pick_text(case.expected), exact=True)).to_be_visible()


def test_only_a_click_with_the_left_button_or_enter_picks_a_cell(browser: Browser) -> None:
    pytest.importorskip("numpy")  # the mesh extra's
    case = PICK_CASES["from-above"]
    app = WebApplication(build_main_view=lambda: _PickMainView(mesh=case.view()))
    with (
        _serve(app.create_starlette_app()) as url,
        browser.new_context(base_url=url) as context,
    ):
        page = context.new_page()
        page.goto("/")
        region = page.get_by_role("region", name="Mesh")
        expect(region).to_have_attribute("aria-busy", "false")
        x, y = _place_in(region, case)
        page.mouse.click(x, y, button="right")
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x + 20, y, steps=2)
        page.mouse.move(x, y, steps=2)
        with _posted(page):
            page.mouse.up()  # the camera's
        # pressed on the mesh, released beside it
        page.mouse.down()
        page.mouse.move(x, y - 400)
        with _posted(page):
            page.mouse.up()
        expect(page.get_by_text("Nothing", exact=True)).to_be_visible()

        posts: list[str] = []

        def record(request: PageRequest) -> None:
            if request.method == "POST":
                posts.append(request.post_data or "")

        page.on("request", record)
        region.focus()
        with _posted(page):
            page.keyboard.down("Enter")
        expect(page.get_by_text("Nothing", exact=True)).to_be_hidden()
        page.keyboard.down("Enter")  # held: the keyboard repeats it, which `page.js` stops
        page.keyboard.up("Enter")
        # what the repeat would post leaves before the camera's
        with _posted(page):
            page.keyboard.press("+")
        assert ["event=click" in post for post in posts] == [True, False]


def test_a_press_with_the_wheel_or_with_another_button_or_finger_picks_no_cell(
    browser: Browser,
) -> None:
    pytest.importorskip("numpy")  # the mesh extra's
    case = PICK_CASES["from-above"]
    picks: list[MeshPick] = []

    def build() -> _PickMainView:
        main_view = _PickMainView(mesh=case.view())
        main_view.mesh.clicked.connect(picks.append)
        return main_view

    app = WebApplication(build_main_view=build)
    with (
        _serve(app.create_starlette_app()) as url,
        browser.new_context(base_url=url, has_touch=True) as context,
    ):
        page = context.new_page()
        page.goto("/")
        region = page.get_by_role("region", name="Mesh")
        expect(region).to_have_attribute("aria-busy", "false")
        x, y = _place_in(region, case)
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.down(button="right")
        page.mouse.up(button="right")
        page.mouse.up()
        page.mouse.down()
        page.mouse.wheel(0, 100)
        page.mouse.up()
        # two fingers, which Playwright has no call for
        fingers = [{"x": x, "y": y, "id": 0}, {"x": x + 30, "y": y, "id": 1}]
        touch = context.new_cdp_session(page)
        for kind, points in [
            ("touchStart", fingers[:1]),
            ("touchStart", fingers),
            ("touchEnd", fingers[:1]),
            ("touchEnd", []),
        ]:
            touch.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": points})
        # a click of the user's, posted after what those would post
        region.press("Enter")
        expect(page.get_by_text("Nothing", exact=True)).to_be_hidden()
        assert len(picks) == 1


def test_the_axes_of_a_mesh_hide_the_text_of_what_is_behind_them(browser: Browser) -> None:
    pytest.importorskip("numpy")  # the mesh extra's
    mesh = TEXT_CASES["points"].pick().view()
    mesh.orientation_axes = True
    # the mesh all over the view, behind the axes too
    mesh.camera = MeshCamera(position=(1, -1.2, 0.5), focal_point=(1, 0, 0.5))
    app = WebApplication(build_main_view=lambda: _PickMainView(mesh=mesh))
    with (
        _serve(app.create_starlette_app()) as url,
        browser.new_context(base_url=url) as context,
    ):
        page = context.new_page()
        page.goto("/")
        region = page.get_by_role("region", name="Mesh")
        expect(region).to_have_attribute("aria-busy", "false")
        page.mouse.move(*_center(region.locator("svg")))
        _rest(page)
        expect(region.get_by_role("status")).to_be_hidden()
        page.mouse.move(*_center(region))
        expect(region.get_by_role("status")).to_be_visible()
        # Enter while the axes are held: nothing
        page.mouse.move(*_center(region.locator("svg")))
        page.mouse.down()
        region.press("Enter")
        _rest(page)
        expect(region.get_by_role("status")).to_be_hidden()
        page.mouse.up()


@pytest.mark.parametrize("name", [name for name, case in TEXT_CASES.items() if case.on_backends])
def test_a_text_names_the_cell_the_point_and_the_exact_value_where_the_mouse_rests(
    browser: Browser, name: str
) -> None:
    pytest.importorskip("numpy")  # the mesh extra's
    case = TEXT_CASES[name]
    app = WebApplication(build_main_view=lambda: _PickMainView(mesh=case.pick().view()))
    with (
        _serve(app.create_starlette_app()) as url,
        browser.new_context(base_url=url) as context,
    ):
        page = context.new_page()
        page.goto("/")
        region = page.get_by_role("region", name="Mesh")
        expect(region).to_have_attribute("aria-busy", "false")
        page.mouse.move(*_place_in(region, case.pick()))
        # a pattern: Playwright compares a text without its lines and its runs of spaces
        text = re.compile(f"^{re.escape(case.text)}$")
        expect(region.get_by_role("status")).to_have_text(text, use_inner_text=True)


def _rest(page: Page) -> None:
    """Wait longer than the mouse rests before a text shows, for one that must not."""
    page.evaluate("(ms) => new Promise((done) => setTimeout(done, ms))", 3000 * MESH_REST_DELAY)


@define_view
class _FieldsMainView(MainView):
    """A mesh whose user shows another field with a key, the mouse at rest on the mesh."""

    mesh: MeshView
    switch: ButtonView = child(ButtonView, text="Switch")
    off: ButtonView = child(ButtonView, text="Off")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.switch.clicked.connect(self._switch)
        self.off.clicked.connect(self._turn_off)

    def _switch(self) -> None:
        if self.mesh.shown_field == "Corner":
            self.mesh.hover_texts = {"cell": "No. {number}"}
        self.mesh.shown_field = "Corner"

    def _turn_off(self) -> None:
        self.mesh.is_enabled = False


def test_the_text_at_the_mouse_follows_the_image_and_never_shows_another_one_s_value(
    browser: Browser,
) -> None:
    pytest.importorskip("numpy")  # the mesh extra's
    case = TEXT_CASES["points"]
    app = WebApplication(build_main_view=lambda: _FieldsMainView(mesh=case.pick().view()))
    with (
        _serve(app.create_starlette_app()) as url,
        browser.new_context(base_url=url) as context,
    ):
        page = context.new_page()
        page.goto("/")
        region = page.get_by_role("region", name="Mesh")
        expect(region).to_have_attribute("aria-busy", "false")
        text = region.get_by_role("status")
        x, y = _place_in(region, case.pick())

        # the first answer held until the view shows another field: its request is canceled, so
        # that it takes no place among those that the browser sends at once
        held: list[Route] = []

        def hold_first(route: Route) -> None:
            if held:
                route.continue_()
            else:
                held.append(route)

        page.route("**/mesh-text*", hold_first)
        page.get_by_role("button", name="Switch").focus()
        with page.expect_request("**/mesh-text*"):
            page.mouse.move(x, y)

        def is_held() -> None:
            page.evaluate("0")  # Playwright gives the request to its handler during a call
            assert len(held) == 1

        _eventually(is_held)
        with (
            page.expect_response("**/mesh-text*"),
            page.expect_event("requestfailed", lambda request: "mesh-text" in request.url),
        ):
            page.keyboard.press("Enter")
        corner = re.compile("Cell: 1\nPoint: 9\nCorner: ")
        expect(text).to_have_text(corner, use_inner_text=True)
        page.keyboard.press("Enter")  # other words for the same image
        expect(text).to_have_text("No. 1", use_inner_text=True)

        # nothing is asked while the user holds the mesh, even at rest
        asked: list[str] = []
        page.on("request", lambda request: asked.append(request.url))
        page.mouse.down()
        expect(text).to_be_hidden()
        page.mouse.move(x + 30, y, steps=3)
        # longer than the wait of a rest: the timer of a page's own
        _rest(page)
        assert [url for url in asked if "mesh-text" in url] == []
        page.mouse.up()
        expect(text).to_be_visible()  # at rest again, where the drag ended
        # nor once the mouse left, or the view is disabled
        page.mouse.move(1, 1)
        expect(text).to_be_hidden()
        page.mouse.move(x, y)
        expect(text).to_be_visible()
        page.get_by_role("button", name="Off").focus()
        page.keyboard.press("Enter")
        expect(text).to_be_hidden()
        _rest(page)
        expect(text).to_be_hidden()


def test_a_text_read_as_the_mouse_leaves_does_not_show(browser: Browser) -> None:
    pytest.importorskip("numpy")  # the mesh extra's
    case = TEXT_CASES["points"]
    app = WebApplication(build_main_view=lambda: _PickMainView(mesh=case.pick().view()))
    with (
        _serve(app.create_starlette_app()) as url,
        browser.new_context(base_url=url) as context,
    ):
        page = context.new_page()
        # the text whole, but not yet given to the page's script: canceling comes too late
        page.add_init_script(
            """
            const read = Response.prototype.text;
            Response.prototype.text = async function () {
              const text = await read.call(this);
              if (this.url.includes("/mesh-text")) {
                await new Promise((resolve) => { window.giveText = resolve; });
              }
              return text;
            };
            """
        )
        page.goto("/")
        region = page.get_by_role("region", name="Mesh")
        expect(region).to_have_attribute("aria-busy", "false")
        text = region.get_by_role("status")
        x, y = _place_in(region, case.pick())

        def is_read() -> None:
            assert page.evaluate("window.giveText !== undefined")

        page.mouse.move(x, y)
        _eventually(is_read)
        page.mouse.move(1, 1)
        # a task later, the script has done what it does with the text
        give = "() => { window.giveText(); return new Promise((done) => setTimeout(done)); }"
        page.evaluate(give)
        expect(text).to_be_hidden()
        page.evaluate("window.giveText = undefined")
        page.mouse.move(x, y)
        _eventually(is_read)
        page.evaluate(give)
        expect(text).to_be_visible()


def test_a_tap_or_enter_shows_the_text_and_a_tap_elsewhere_hides_it(browser: Browser) -> None:
    pytest.importorskip("numpy")  # the mesh extra's
    case = PICK_CASES["from-above"]
    app = WebApplication(build_main_view=lambda: _PickMainView(mesh=case.view()))
    with (
        _serve(app.create_starlette_app()) as url,
        browser.new_context(base_url=url, has_touch=True) as context,
    ):
        page = context.new_page()
        page.goto("/")
        region = page.get_by_role("region", name="Mesh")
        expect(region).to_have_attribute("aria-busy", "false")
        text = region.get_by_role("status")
        page.touchscreen.tap(*_place_in(region, case))
        expect(text).to_have_text("Cell: 0\nPoint: 3", use_inner_text=True)
        expect(page.get_by_text("Cell 0, point 3")).to_be_visible()
        page.touchscreen.tap(2, 2)
        expect(text).to_be_hidden()
        region.press("Enter")
        expect(text).to_be_visible()


@define_view
class _AskedMainView(_PickMainView):
    """A mesh whose click opens a dialog."""

    question: DialogView = child(DialogView, text="Picked?")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.mesh.clicked.connect(self.question.open)


@define_view
class _WidthsMainView(MainView):
    """A content dialog that its button widens, from one width to the next."""

    show: ButtonView = child(ButtonView, text="Show")
    dialog: ContentDialogView[ButtonView] = attrs.Factory(
        lambda: ContentDialogView(title="Results", content=ButtonView(text="Widen"))
    )

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.show.clicked.connect(self.dialog.open)
        self.dialog.content.clicked.connect(self._widen)

    def _widen(self) -> None:
        is_narrow = self.dialog.web.width is PageWidth.NARROW
        width = PageWidth.WIDE if is_narrow else PageWidth.FULL
        self.dialog.web = WebDialog(width=width)


def test_a_dialog_takes_the_width_that_the_app_gives_it_within_the_window(
    browser: Browser,
) -> None:
    app = WebApplication(build_main_view=_WidthsMainView)
    with (
        _serve(app.create_starlette_app()) as url,
        browser.new_context(base_url=url, viewport={"width": 1600, "height": 800}) as context,
    ):
        page = context.new_page()
        page.goto("/")
        page.get_by_role("button", name="Show").click()
        # its text's parent: the box, not the dialog, which covers the window
        box = page.get_by_role("heading", name="Results").locator("..")
        widen = page.get_by_role("button", name="Widen")
        expect(box).to_have_css("width", "512px")  # 32rem
        widen.click()
        expect(box).to_have_css("width", "896px")  # 56rem
        widen.click()
        expect(box).to_have_css("width", re.compile(r"^14\d\d"))  # most of the window
        page.set_viewport_size({"width": 390, "height": 800})  # a phone: within it
        expect(box).to_have_css("width", re.compile(r"^3[56]\d"))


def test_no_text_shows_over_a_dialog_nor_on_a_mesh_that_lost_its_context(
    browser: Browser,
) -> None:
    pytest.importorskip("numpy")  # the mesh extra's
    case = PICK_CASES["from-above"]
    app = WebApplication(build_main_view=lambda: _AskedMainView(mesh=case.view()))
    with (
        _serve(app.create_starlette_app()) as url,
        browser.new_context(base_url=url) as context,
    ):
        page = context.new_page()
        page.goto("/")
        region = page.get_by_role("region", name="Mesh")
        expect(region).to_have_attribute("aria-busy", "false")
        text = region.get_by_role("status")
        place = _place_in(region, case)
        page.mouse.click(*place)
        expect(page.get_by_text("Picked?")).to_be_visible()
        _rest(page)
        expect(text).to_be_hidden()
        page.keyboard.press("Escape")
        expect(page.get_by_text("Picked?")).to_be_hidden()

        page.mouse.move(2, 2)
        page.mouse.move(*place)
        expect(text).to_be_visible()
        # Enter while a button is held: nothing
        page.mouse.down()
        region.press("Enter")
        _rest(page)
        expect(text).to_be_hidden()
        page.mouse.move(place[0] + 20, place[1], steps=2)
        page.mouse.up()
        expect(text).to_be_visible()
        expect(page.get_by_text("Picked?")).to_be_hidden()

        lost = region.locator("canvas").evaluate_handle(_LOSE_CONTEXT)
        expect(text).to_be_hidden()
        _rest(page)
        expect(text).to_be_hidden()
        lost.evaluate("extension => extension.restoreContext()")
        expect(text).to_be_visible()


def test_the_text_that_enter_brings_follows_what_its_click_changes(browser: Browser) -> None:
    pytest.importorskip("numpy")  # the mesh extra's

    def build() -> _PickMainView:
        main_view = _PickMainView(mesh=TEXT_CASES["points"].pick().view())
        mesh = main_view.mesh

        def change() -> None:
            # another field, then the view disabled
            mesh.is_enabled = mesh.shown_field == "Temperature"
            mesh.shown_field = "Corner"

        mesh.clicked.connect(change)
        return main_view

    app = WebApplication(build_main_view=build)
    with (
        _serve(app.create_starlette_app()) as url,
        browser.new_context(base_url=url) as context,
    ):
        page = context.new_page()
        page.goto("/")
        region = page.get_by_role("region", name="Mesh")
        expect(region).to_have_attribute("aria-busy", "false")
        text = region.get_by_role("status")
        region.press("Enter")
        expect(text).to_contain_text("Corner: ")
        with _posted(page):
            region.press("Enter")
        _rest(page)
        expect(text).to_be_hidden()


def test_a_click_just_after_the_wheel_keeps_the_user_s_zoom(browser: Browser) -> None:
    """vtk.js tells the end of a wheel's move 0.2 s later, which can come during the click."""
    pytest.importorskip("numpy")  # the mesh extra's
    with _serve(_box_app()) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.clock.install()
        page.goto("/")
        region = page.get_by_role("region", name="Box")
        expect(region).to_have_attribute("aria-busy", "false")
        _pause_clock(page)
        page.clock.run_for(500)
        canvas = region.locator("canvas")
        at_rest = _drawn_box(canvas)
        page.mouse.move(*_center(region))
        page.mouse.wheel(0, -100)

        def zoomed() -> None:
            page.clock.run_for(20)  # a frame, drawn once the browser has given the wheel's turn
            assert _drawn_box(canvas) != at_rest

        _eventually(zoomed)
        page.mouse.down()
        page.clock.run_for(1000)  # the wheel's move ends, the button still down
        page.mouse.up()
        page.clock.run_for(1000)
        expect(page.get_by_text("Moved", exact=True)).to_be_visible()


def test_a_fit_set_after_the_user_s_move_fits_the_next_width(browser: Browser) -> None:
    pytest.importorskip("numpy")  # the mesh extra's

    def build() -> _BoxMainView:
        main_view = _BoxMainView()
        main_view.box.mesh = _BOX

        def top() -> None:
            main_view.box.camera = CameraPreset.TOP

        main_view.top.clicked.connect(top)
        return main_view

    app = WebApplication(build_main_view=build).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.set_viewport_size({"width": 900, "height": 700})
        page.goto("/")
        region = page.get_by_role("region", name="Box")
        expect(region).to_have_attribute("aria-busy", "false")
        canvas = region.locator("canvas")
        with _posted(page):
            page.get_by_role("button", name="Top").click()

        def fitted_from_the_top() -> None:
            size = canvas.bounding_box()
            assert size is not None
            expected = _fitted_box(size["width"], size["height"], CameraPreset.TOP)
            assert _drawn_box(canvas) == pytest.approx(expected, abs=2)

        _eventually(fitted_from_the_top)
        x, y = _press(page, region)
        page.mouse.move(x + 20, y, steps=4)
        page.mouse.up()
        expect(page.get_by_text("Moved", exact=True)).to_be_visible()
        # the same fit again: it fits the next width. The page applies the swap before the
        # resize, else it would fit the new width anyway
        region.evaluate("element => { element.dataset.replaced = 'no'; }")
        page.get_by_role("button", name="Top").click()
        page.wait_for_function(
            "() => { const element = document.querySelector('[data-mesh]');"
            " return element.dataset.replaced === undefined"
            " && element.querySelector('canvas') !== null; }"
        )
        page.set_viewport_size({"width": 500, "height": 700})
        _eventually(fitted_from_the_top)


def _box_colors(content: bytes) -> int:
    """Count the colors of a drawn box: its 3 sides' and the background's, 4 without smoothing."""
    image = pytest.importorskip("PIL.Image")
    pixels = image.open(io.BytesIO(content)).convert("RGB")
    # without the border, where the focus shows, and the saved image's title
    inside = pixels.crop((10, 70, pixels.width - 10, pixels.height - 10))
    return len(set(inside.getdata()))


def _canvas_scale(canvas: Locator) -> float:
    """Get how many pixels the canvas draws across a pixel of the page."""
    scale: float = canvas.evaluate("canvas => canvas.width / canvas.clientWidth")
    return round(scale, 1)


def _press(page: Page, region: Locator) -> tuple[float, float]:
    """Press the mouse at the middle of the region, and get where."""
    x, y = _center(region)
    page.mouse.move(x, y)
    page.mouse.down()
    return x, y


def test_without_a_card_a_mesh_draws_steps_while_held_and_smooth_edges_at_rest(
    browser: Browser,
) -> None:
    pytest.importorskip("numpy")  # the mesh extra's
    with _serve(_box_app()) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.set_viewport_size({"width": 900, "height": 700})
        page.goto("/")
        region = page.get_by_role("region", name="Box")
        expect(region).to_have_attribute("aria-busy", "false")
        canvas = region.locator("canvas")

        def smooth() -> None:
            assert _box_colors(canvas.screenshot()) > 10

        _eventually(smooth)
        x, y = _press(page, region)
        page.mouse.move(x + 20, y, steps=4)
        assert _box_colors(canvas.screenshot()) == 4
        page.mouse.up()
        assert _box_colors(canvas.screenshot()) > 10
        page.set_viewport_size({"width": 700, "height": 700})

        def sized() -> None:
            assert _canvas_scale(canvas) == 2

        _eventually(sized)
        _eventually(smooth)
        # the image too
        with page.expect_download() as download_info:
            page.get_by_role("button", name="Save Image").click()
        assert _box_colors(download_info.value.path().read_bytes()) > 10


def test_a_card_smooths_a_mesh_while_it_turns_too_and_both_turn_and_save_it_alike(
    browser: Browser,
) -> None:
    pytest.importorskip("numpy")  # the mesh extra's
    image = pytest.importorskip("PIL.Image")
    turned, sizes = [], []
    with _serve(_box_app()) as url:
        for has_card in (True, False):
            with browser.new_context(base_url=url) as context:
                if has_card:
                    context.add_init_script(_NAME_A_CARD)
                page = context.new_page()
                page.goto("/")
                region = page.get_by_role("region", name="Box")
                expect(region).to_have_attribute("aria-busy", "false")
                canvas = region.locator("canvas")
                assert _canvas_scale(canvas) == (1 if has_card else 2)
                at_rest = _drawn_box(canvas)
                x, y = _press(page, region)
                # a single move: a jump at the press would add to it
                page.mouse.move(x + 60, y + 20)

                def has_turned(
                    canvas: Locator = canvas, at_rest: tuple[int, ...] = at_rest
                ) -> None:
                    box = _drawn_box(canvas)
                    assert max(abs(a - b) for a, b in zip(box, at_rest)) > 5

                _eventually(has_turned)  # vtk.js draws a move in a later frame
                if has_card:
                    assert _box_colors(canvas.screenshot()) > 10
                assert _canvas_scale(canvas) == 1
                turned.append(_drawn_box(canvas))
                page.mouse.up()
                with page.expect_download() as download_info:
                    page.get_by_role("button", name="Save Image").click()
                saved = download_info.value.path().read_bytes()
                assert _box_colors(saved) > 10
                sizes.append(image.open(io.BytesIO(saved)).size)
    assert turned[1] == pytest.approx(turned[0], abs=1)
    assert sizes[0] == sizes[1]


#: notes how opaque a mesh's canvas is once the page has handled its new size: 0 when it is empty,
#: which the browser would show
_NOTE_RESIZED = """
element => {
  const canvas = element.querySelector("canvas");
  const width = canvas.width;
  new ResizeObserver(() => {  // after the page's own, which came first
    if (canvas.width === width) return;
    const copy = document.createElement("canvas").getContext("2d");
    copy.drawImage(canvas, 0, 0);
    window.resizedAlpha ??= copy.getImageData(5, 5, 1, 1).data[3];
  }).observe(canvas.closest("[data-mesh] > div"));
}
"""


def test_a_mesh_resized_while_the_user_holds_it_shows_no_empty_frame(browser: Browser) -> None:
    pytest.importorskip("numpy")  # the mesh extra's
    with _serve(_box_app()) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.set_viewport_size({"width": 900, "height": 700})
        page.goto("/")
        region = page.get_by_role("region", name="Box")
        expect(region).to_have_attribute("aria-busy", "false")
        x, y = _press(page, region)
        page.mouse.move(x + 20, y)
        region.evaluate(_NOTE_RESIZED)
        page.set_viewport_size({"width": 700, "height": 700})
        page.wait_for_function("() => window.resizedAlpha !== undefined")
        assert page.evaluate("window.resizedAlpha") == 255
        page.mouse.up()


class _HeldTopApp(WebApplication[_BoxMainView]):
    """A box whose Top button starts a job, held by `release`, that turns its camera to the top.

    With `disables`, the job's end disables the box instead.
    """

    def __init__(self, release: threading.Event, *, disables: bool = False) -> None:
        def build() -> _BoxMainView:
            main_view = _BoxMainView()
            main_view.box.mesh = _BOX
            main_view.box.orientation_axes = disables
            return main_view

        super().__init__(build_main_view=build)
        self._release = release
        self._disables = disables

    @override
    def setup_session(self, main_view: _BoxMainView) -> None:
        task = main_view.jobs.task(lambda _job: self._release.wait(10))

        def top(_released: bool) -> None:
            if self._disables:
                main_view.box.is_enabled = False
            else:
                main_view.box.camera = CameraPreset.TOP
            main_view.camera.text = "Turned to the top"

        def start() -> None:
            task.start()

        task.finished.connect(top)
        main_view.top.clicked.connect(start)


@pytest.mark.parametrize("end", ["elsewhere", "missed", "disabled"])
def test_a_drag_that_loses_its_canvas_ends_and_leaves_its_canvas_as_at_rest(
    browser: Browser, end: str
) -> None:
    pytest.importorskip("numpy")  # the mesh extra's
    release = threading.Event()
    disables = end == "disabled"
    try:
        with (
            _serve(_HeldTopApp(release, disables=disables).create_starlette_app()) as url,
            browser.new_context(base_url=url) as context,
        ):
            page = context.new_page()
            page.goto("/")
            region = page.get_by_role("region", name="Box")
            expect(region).to_have_attribute("aria-busy", "false")
            canvas = region.locator("canvas")

            def scaled_as_at_rest() -> None:
                assert _canvas_scale(canvas) == 2

            with _posted(page):
                page.get_by_role("button", name="Top").click()  # the job starts, held
            x, y = _press(page, region)
            page.mouse.move(x + 20, y, steps=4)
            assert _canvas_scale(canvas) == 1
            release.set()
            # the swap moves the canvas into a new element: it loses the pointer
            expect(page.get_by_text("Turned to the top")).to_be_visible()
            if not disables:
                assert _canvas_scale(canvas) == 1  # the drag goes on
                if end == "elsewhere":
                    page.mouse.move(2, 2)
                    with _posted(page):  # the user's camera, at the release
                        page.mouse.up()
                else:  # the browser gives no release of its own, only a move without a button
                    context.new_cdp_session(page).send(
                        "Input.dispatchMouseEvent",
                        {"type": "mouseMoved", "x": x, "y": y, "buttons": 0},
                    )
                assert _canvas_scale(canvas) == 2
            _eventually(scaled_as_at_rest)  # also once disabled
    finally:
        release.set()


@pytest.mark.parametrize("part", ["canvas", "[data-axis='2'][data-sign='1']"])
def test_a_mesh_disabled_while_the_user_turns_it_stops_turning(browser: Browser, part: str) -> None:
    pytest.importorskip("numpy")  # the mesh extra's
    release = threading.Event()
    app = _HeldTopApp(release, disables=True).create_starlette_app()
    try:
        with _serve(app) as url, browser.new_context(base_url=url) as context:
            page = context.new_page()
            page.goto("/")
            region = page.get_by_role("region", name="Box")
            expect(region).to_have_attribute("aria-busy", "false")
            with _posted(page):
                page.get_by_role("button", name="Top").click()  # the job starts, held
            canvas = region.locator("canvas")
            at_rest = _drawn_box(canvas)
            x, y = _press(page, region.locator(part))
            page.mouse.move(x + 20, y + 10, steps=4)

            def turned() -> None:
                assert _drawn_box(canvas) != at_rest

            _eventually(turned)
            release.set()
            expect(page.get_by_text("Turned to the top")).to_be_visible()
            page.mouse.move(x - 30, y - 30, steps=8)
            # the server's camera, as before the drag, once the frames of the moves are drawn
            page.evaluate(
                "() => new Promise(done => requestAnimationFrame(() => "
                "requestAnimationFrame(done)))"
            )
            assert _drawn_box(canvas) == at_rest
            page.mouse.up()
    finally:
        release.set()


def test_a_mesh_disabled_just_after_the_wheel_shows_the_app_s_camera(browser: Browser) -> None:
    """vtk.js tells the end of a wheel's move 0.2 s later: the page's clock waits before it."""
    pytest.importorskip("numpy")  # the mesh extra's

    def build() -> _BoxMainView:
        main_view = _BoxMainView()
        main_view.box.mesh = _BOX

        def disable() -> None:
            main_view.box.is_enabled = False

        main_view.top.clicked.connect(disable)
        return main_view

    app = WebApplication(build_main_view=build).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.clock.install()
        page.goto("/")
        region = page.get_by_role("region", name="Box")
        expect(region).to_have_attribute("aria-busy", "false")
        _pause_clock(page)
        page.clock.run_for(500)
        canvas = region.locator("canvas")
        at_rest = _drawn_box(canvas)
        page.mouse.move(*_center(region))
        page.mouse.wheel(0, -100)

        def zoomed() -> None:
            page.clock.run_for(20)  # a frame, drawn once the browser has given the wheel's turn
            assert _drawn_box(canvas) != at_rest

        _eventually(zoomed)
        page.get_by_role("button", name="Top").press("Enter")
        expect(page.get_by_role("button", name="Save Image")).to_be_disabled()
        page.clock.run_for(2000)  # past the wheel's move, and the post that it would give
        assert _drawn_box(canvas) == at_rest
        expect(page.get_by_text("Not moved")).to_be_visible()
        # the app's fit: it follows the next width
        page.set_viewport_size({"width": 500, "height": 700})

        def fitted() -> None:
            size = canvas.bounding_box()
            assert size is not None
            assert size["width"] < 500
            expected = _fitted_box(size["width"], size["height"], CameraPreset.ISO)
            assert _drawn_box(canvas) == pytest.approx(expected, abs=2)

        _eventually(fitted)


def test_a_drag_keeps_the_user_s_camera_from_a_fit_that_code_sets_meanwhile(
    browser: Browser,
) -> None:
    pytest.importorskip("numpy")  # the mesh extra's
    release = threading.Event()
    try:
        with (
            _serve(_HeldTopApp(release).create_starlette_app()) as url,
            browser.new_context(base_url=url) as context,
        ):
            page = context.new_page()
            page.goto("/")
            region = page.get_by_role("region", name="Box")
            expect(region).to_have_attribute("aria-busy", "false")
            canvas = region.locator("canvas")
            with _posted(page):
                page.get_by_role("button", name="Top").click()  # the job starts, held
            bounds = region.bounding_box()
            assert bounds is not None
            x, y = bounds["x"] + bounds["width"] / 2, bounds["y"] + bounds["height"] / 2
            page.mouse.move(x, y)
            page.mouse.down()
            page.mouse.move(x + 20, y, steps=4)
            moved = _drawn_box(canvas)
            release.set()
            # the job's result swapped in: the box as the drag left it, not from the top
            expect(page.get_by_text("Turned to the top")).to_be_visible()
            assert _drawn_box(canvas) == pytest.approx(moved, abs=1)
            page.mouse.up()
            # the drag's end posts the user's camera, in place of the top
            expect(page.get_by_text("Moved")).to_be_visible()
            assert _drawn_box(canvas) == pytest.approx(moved, abs=1)
    finally:
        release.set()


def test_a_mesh_shades_each_side_of_a_box_by_its_angle_with_the_lamp(browser: Browser) -> None:
    pytest.importorskip("numpy")  # the mesh extra's
    image = pytest.importorskip("PIL.Image")
    blue = int(series_color(0, is_dark=False)[5:7], 16)
    with _serve(_box_app()) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        region = page.get_by_role("region", name="Box")
        expect(region).to_have_attribute("aria-busy", "false")
        canvas = region.locator("canvas")

        def shaded_as_on_qt() -> None:
            pixels = image.open(io.BytesIO(canvas.screenshot())).convert("RGB")
            counts: dict[tuple[int, int, int], int] = {}
            for color in pixels.getdata():
                if color[2] > color[0] + 40:  # the box's blue, not the background
                    counts[color] = counts.get(color, 0) + 1
            # the three sides seen from the iso side: the end the smallest, past 5% of the box
            shades = sorted(counts, key=counts.__getitem__, reverse=True)[:3]
            assert all(counts[shade] > sum(counts.values()) / 20 for shade in shades)
            shares = sorted(shade[2] / blue for shade in shades)
            assert shares == pytest.approx(iso_shares(), abs=0.02)

        _eventually(shaded_as_on_qt)


@define_view
class _HeldMeshMainView(MainView):
    # no text at the mouse, which would be in the pictures of the beam
    mesh: MeshView = child(MeshView, title="Held beam", description="A beam", hover_texts={})
    remove: ButtonView = child(ButtonView, text="Remove the mesh")
    describe: ButtonView = child(ButtonView, text="Describe the mesh")
    lengthen: ButtonView = child(ButtonView, text="Lengthen the mesh")
    camera: LabelView = child(LabelView, text="Not moved")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.remove.clicked.connect(self._remove)
        self.describe.clicked.connect(self._describe)
        self.lengthen.clicked.connect(self._lengthen)
        self.mesh.camera_changed.connect(self._show_camera)

    def _remove(self) -> None:
        self.mesh.mesh = None

    def _describe(self) -> None:
        self.mesh.description = "A beam described again"

    def _lengthen(self) -> None:
        from tests.beam import beam  # noqa: PLC0415 (NumPy's)

        self.mesh.mesh = beam(12)

    def _show_camera(self) -> None:
        assert isinstance(self.mesh.camera, MeshCamera)  # a user's move sets the camera it ends on
        self.camera.text = "Moved to {:.1f}, {:.1f}, {:.1f}".format(*self.mesh.camera.position)


def _held_mesh_app() -> Starlette:
    pytest.importorskip("numpy")  # the mesh extra's
    from tests.beam import beam  # noqa: PLC0415 (NumPy's)

    def build() -> _HeldMeshMainView:
        main_view = _HeldMeshMainView()
        main_view.mesh.mesh = beam(4)
        return main_view

    return WebApplication(build_main_view=build).create_starlette_app()


@define_view
class _AxesMeshMainView(MainView):
    mesh: MeshView = child(
        MeshView, title="Turned beam", description="A beam", orientation_axes=True
    )
    hide: ButtonView = child(ButtonView, text="Hide the axes")
    seen: LabelView = child(LabelView, text="Not turned")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.hide.clicked.connect(self._hide)
        self.mesh.camera_changed.connect(self._show_camera)

    def _hide(self) -> None:
        self.mesh.orientation_axes = False

    def _show_camera(self) -> None:
        camera = self.mesh.camera
        assert isinstance(camera, MeshCamera)
        sight = [p - f for p, f in zip(camera.position, camera.focal_point)]
        length = math.hypot(*sight)
        self.seen.text = "Seen from {:.2f}, {:.2f}, {:.2f} up {:.0f}, {:.0f}, {:.0f}".format(
            *(value / length for value in sight), *camera.view_up
        )


def _axes_mesh_app() -> Starlette:
    pytest.importorskip("numpy")  # the mesh extra's
    from tests.beam import beam  # noqa: PLC0415 (NumPy's)

    def build() -> _AxesMeshMainView:
        main_view = _AxesMeshMainView()
        main_view.mesh.mesh = beam(4)
        return main_view

    return WebApplication(build_main_view=build).create_starlette_app()


@define_view
class _FilledMeshMainView(MainView):
    mesh: MeshView = attrs.field(
        factory=lambda: MeshView(title="Filled beam", height=200), metadata={FILL: True}
    )


def test_a_mesh_that_fills_draws_on_the_window_s_spare_height_past_its_own(
    browser: Browser,
) -> None:
    pytest.importorskip("numpy")  # the mesh extra's
    from tests.beam import beam  # noqa: PLC0415 (NumPy's)

    def build() -> _FilledMeshMainView:
        main_view = _FilledMeshMainView()
        main_view.mesh.mesh = beam(4)
        return main_view

    app = WebApplication(build_main_view=build).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.set_viewport_size({"width": 1000, "height": 800})
        page.goto("/")
        region = page.get_by_role("region", name="Filled beam")
        expect(region).to_have_attribute("aria-busy", "false")

        canvas = region.locator("canvas")

        def drawn_past_its_own_height() -> None:
            box = canvas.bounding_box()
            assert box is not None
            assert box["height"] > 400  # its own: 200 pixels

        # vtk.js draws its canvas at the size of the room the page gives it
        _eventually(drawn_past_its_own_height)
        assert page.evaluate("document.documentElement.scrollHeight") == 800


#: counts the calls that draw with WebGL: a mesh takes the same number of them at each draw
_COUNT_DRAWS = """
window.drawCalls = 0;
for (const name of ["drawArrays", "drawElements"]) {
  const draw = WebGL2RenderingContext.prototype[name];
  WebGL2RenderingContext.prototype[name] = function (...values) {
    window.drawCalls += 1;
    return draw.apply(this, values);
  };
}
"""


def test_a_mesh_is_drawn_once_per_move_and_not_while_the_mouse_is_still(browser: Browser) -> None:
    """The page's clock runs its frames: 0.5 s of them while the user holds the mouse still."""
    image = pytest.importorskip("PIL.Image")
    with _serve(_held_mesh_app()) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.clock.install()
        # without a card, a press and a release draw too: the canvas changes its size
        page.add_init_script(_NAME_A_CARD + _COUNT_DRAWS)
        page.goto("/")
        region = page.get_by_role("region", name="Held beam")
        expect(region).to_have_attribute("aria-busy", "false")
        _pause_clock(page)
        page.clock.run_for(500)

        def calls(act: Callable[[], None]) -> int:
            before = int(page.evaluate("window.drawCalls"))
            act()
            return int(page.evaluate("window.drawCalls")) - before

        one_draw = calls(lambda: region.press("+"))
        assert one_draw > 0
        bounds = region.bounding_box()
        assert bounds is not None
        x, y = bounds["x"] + bounds["width"] / 2, bounds["y"] + bounds["height"] / 2

        def press() -> None:
            page.mouse.move(x, y)
            page.mouse.down()
            page.clock.run_for(500)

        def move(right: int) -> None:
            page.mouse.move(x + right, y)
            page.clock.run_for(500)

        assert calls(press) == 0
        assert calls(lambda: move(10)) == one_draw
        assert calls(lambda: move(20)) == one_draw

        # the theme changes under the held mouse: drawn too
        def background() -> int:
            pixels = image.open(io.BytesIO(region.locator("canvas").screenshot())).convert("L")
            return int(pixels.getpixel((5, 5)))

        def dark() -> None:
            page.clock.run_for(100)
            assert background() < 60

        assert background() > 200
        page.emulate_media(color_scheme="dark")
        _eventually(dark)

        # a release before the frame that would draw the last move: it draws the move
        def move_and_release() -> None:
            page.mouse.move(x + 40, y)
            page.mouse.up()
            page.clock.run_for(500)

        assert calls(move_and_release) == one_draw

        # the wheel, whose event comes after the call that turns it
        before = int(page.evaluate("window.drawCalls"))
        page.mouse.wheel(0, -100)

        def zoomed() -> None:
            page.clock.run_for(100)
            assert page.evaluate("window.drawCalls") > before

        _eventually(zoomed)
        page.clock.run_for(1000)  # past the time that vtk.js still animates after the wheel
        assert page.evaluate("window.drawCalls") == before + one_draw


@define_view
class _MeshPage(PageView):
    route = "mesh"
    page_title = "Mesh"

    mesh: MeshView = child(MeshView, title="Left beam", description="A beam")


@define_view
class _TextPage(PageView):
    route = "text"
    page_title = "Text"


@define_view
class _MeshRouter(Router):
    mesh: _MeshPage = child(_MeshPage)
    text: _TextPage = child(_TextPage)


@define_view
class _MeshPagesMainView(MainView):
    router: _MeshRouter = child(_MeshRouter)


def _mesh_pages_app() -> Starlette:
    pytest.importorskip("numpy")  # the mesh extra's
    from tests.beam import beam  # noqa: PLC0415 (NumPy's)

    def build() -> _MeshPagesMainView:
        main_view = _MeshPagesMainView()
        main_view.router.mesh.mesh.mesh = beam(4)
        return main_view

    return WebApplication(build_main_view=build).create_starlette_app()


#: counts the frames that the page's scripts ask for from now on
_COUNT_FRAMES = """() => {
  const ask = window.requestAnimationFrame;
  window.framesAsked = 0;
  window.requestAnimationFrame = (callback) => { window.framesAsked += 1; return ask(callback); };
}"""


@pytest.mark.parametrize("gesture", ["held", "wheel"])
def test_a_mesh_left_while_vtk_js_asks_for_frames_asks_for_no_more(
    browser: Browser, gesture: str
) -> None:
    with _serve(_mesh_pages_app()) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        errors: list[str] = []  # vtk.js logs a call of what it deleted, and throws nothing
        page.on(
            "console",
            lambda message: errors.append(message.text) if message.type == "error" else None,
        )
        page.clock.install()
        page.goto("/mesh")
        region = page.get_by_role("region", name="Left beam")
        expect(region).to_have_attribute("aria-busy", "false")
        _pause_clock(page)
        page.evaluate(_COUNT_FRAMES)

        def asked(duration: int) -> int:
            before = int(page.evaluate("window.framesAsked"))
            page.clock.run_for(duration)
            return int(page.evaluate("window.framesAsked")) - before

        def is_asking() -> None:
            assert asked(50) > 0

        region.locator("canvas").hover()
        if gesture == "held":
            page.mouse.down()
        else:
            page.mouse.wheel(0, 100)
        _eventually(is_asking)  # the wheel's event comes after the call that turns it
        # past the 0.2 s that vtk.js waits for another turn: its last frames, which end alone
        page.clock.run_for(300)
        is_asking()
        if gesture == "held":
            page.mouse.move(300, 300)  # a change whose draw waits for a frame
        page.get_by_role("link", name="Text").press("Enter")

        def left() -> None:
            page.clock.run_for(1)
            assert region.count() == 0

        _eventually(left)
        assert asked(500) == 0
        assert errors == []


def test_a_user_who_clicks_an_axis_in_the_corner_looks_along_it(browser: Browser) -> None:
    with _serve(_axes_mesh_app()) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        region = page.get_by_role("region", name="Turned beam")
        expect(region).to_have_attribute("aria-busy", "false")
        seen = page.get_by_text(re.compile("^Seen from"))
        top = region.locator('[data-axis="2"][data-sign="1"]')
        with _posted(page):
            top.click()
        # from +z, as far as before, +y up: posted as a move of the user's
        expect(seen).to_have_text("Seen from 0.00, 0.00, 1.00 up 0, 1, 0")
        # the axes follow the camera: z at their center, x to the right, y up
        z, x, y = (
            _center(region.locator(f'[data-axis="{axis}"][data-sign="1"]')) for axis in "201"
        )
        assert x[0] > z[0] + 20
        assert abs(x[1] - z[1]) < 1
        assert y[1] < z[1] - 20
        assert abs(y[0] - z[0]) < 1
        with _posted(page):
            region.locator('[data-axis="0"][data-sign="-1"]').click()
        expect(seen).to_have_text("Seen from -1.00, 0.00, 0.00 up 0, 0, 1")
        # a drag that starts on a dot turns the camera, as a drag on the canvas does, and
        # doesn't look along the dot's axis
        start = _center(top)
        with _posted(page):
            page.mouse.move(*start)
            page.mouse.down()
            page.mouse.move(start[0] + 30, start[1], steps=10)
            page.mouse.up()
        # 30 pixels to the right turn the mesh 60 degrees to the right, around +z
        expect(seen).to_have_text("Seen from -0.50, 0.87, 0.00 up 0, 0, 1")
        # the axes hidden while the user drags them: the turn stays, the user's
        start = _center(top)
        page.mouse.move(*start)
        page.mouse.down()
        page.mouse.move(start[0] + 30, start[1], steps=10)
        page.get_by_role("button", name="Hide the axes").focus()
        page.keyboard.press("Enter")
        expect(region.locator("[data-axis]")).to_have_count(0)
        expect(seen).to_have_text("Seen from 0.50, 0.87, 0.00 up 0, 0, 1")
        assert _canvas_scale(region.locator("canvas")) == 1  # the button is still down
        page.mouse.up()
        assert _canvas_scale(region.locator("canvas")) == 2


def test_without_a_card_a_click_on_an_axis_draws_a_mesh_once(browser: Browser) -> None:
    with _serve(_axes_mesh_app()) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.clock.install()
        page.add_init_script(_COUNT_DRAWS)
        page.goto("/")
        region = page.get_by_role("region", name="Turned beam")
        expect(region).to_have_attribute("aria-busy", "false")
        _pause_clock(page)
        page.clock.run_for(500)
        start = page.evaluate("window.drawCalls")
        region.press("+")
        one_draw = page.evaluate("window.drawCalls") - start
        assert one_draw > 0
        region.locator('[data-axis="2"][data-sign="1"]').click()
        assert page.evaluate("window.drawCalls") == start + 2 * one_draw


def _center(locator: Locator) -> tuple[float, float]:
    box = locator.bounding_box()
    assert box is not None
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


#: counts the bodies that the page's fetches read, before the script's own callback runs
_COUNT_BODIES = """
const arrayBuffer = Response.prototype.arrayBuffer;
window.bodiesRead = 0;
Response.prototype.arrayBuffer = function () {
  return arrayBuffer.call(this).then((buffer) => { window.bodiesRead += 1; return buffer; });
};
"""


def _drawn_pixels(region: Locator) -> int:
    """Count the pixels of the canvas that the mesh's blue colors."""
    image = pytest.importorskip("PIL.Image")
    pixels = image.open(io.BytesIO(region.locator("canvas").screenshot())).convert("RGB")
    return sum(blue > red + 60 for red, _green, blue in pixels.getdata())


def test_a_mesh_set_to_none_leaves_the_canvas(browser: Browser) -> None:
    with _serve(_held_mesh_app()) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        region = page.get_by_role("region", name="Held beam")
        expect(region).to_have_attribute("aria-busy", "false")
        assert _drawn_pixels(region) > 0
        with _posted(page):
            page.get_by_role("button", name="Remove the mesh").click()

        def emptied() -> None:
            assert _drawn_pixels(region) == 0

        _eventually(emptied)


#: takes a canvas's WebGL context back, and gives what restores it once the page is told
_LOSE_CONTEXT = """canvas => new Promise((resolve) => {
  const extension = canvas.getContext("webgl2").getExtension("WEBGL_lose_context");
  canvas.addEventListener("webglcontextlost", () => resolve(extension), {once: true});
  extension.loseContext();
})"""


#: runs `window.beforeFrame` just before each frame that the page's scripts ask for from now on
_HEAR_FRAMES = """() => {
  const ask = window.requestAnimationFrame;
  window.beforeFrame = () => {};
  window.requestAnimationFrame = (callback) => ask((time) => {
    window.beforeFrame();
    callback(time);
  });
}"""

#: takes the context back just before the next frame, which comes before the browser's event
_LOSE_CONTEXT_AT_FRAME = """canvas => {
  const extension = canvas.getContext("webgl2").getExtension("WEBGL_lose_context");
  window.beforeFrame = () => {
    window.beforeFrame = () => {};
    extension.loseContext();
  };
  return extension;
}"""


def _grouped_mesh_app(*, has_field: bool) -> Starlette:
    """Get an app of a mesh in its groups' colors, or in a field's, bent and see-through."""
    pytest.importorskip("numpy")  # the mesh extra's
    from tests.beam import beam  # noqa: PLC0415 (NumPy's)

    def build() -> _HeldMeshMainView:
        main_view = _HeldMeshMainView()
        view = main_view.mesh
        view.mesh = beam(8)
        view.shown_groups = ["load", "top"]  # they share faces: the last one drawn shows
        view.other_cells = OtherCells.TRANSPARENT if has_field else OtherCells.SHOWN
        if has_field:
            view.shown_field = view.deformation = "Displacement"
            view.deformation_scale = 50
            view.undeformed = UndeformedSurface()
        return main_view

    return WebApplication(build_main_view=build).create_starlette_app()


@pytest.mark.parametrize("has_field", [False, True], ids=["groups", "field"])
def test_a_mesh_shows_as_before_once_the_browser_gives_back_the_context_that_it_took(
    browser: Browser, *, has_field: bool
) -> None:
    """A browser takes a page's WebGL contexts back, such as while the computer sleeps."""
    image = pytest.importorskip("PIL.Image")
    with (
        _serve(_grouped_mesh_app(has_field=has_field)) as url,
        # high enough for the whole page: a scroll would put the app's bar over the canvas
        browser.new_context(base_url=url, viewport={"width": 1280, "height": 1200}) as context,
    ):
        page = context.new_page()
        page.goto("/", wait_until="networkidle")  # the field and the deformation are here too
        region = page.get_by_role("region", name="Held beam")
        expect(region).to_have_attribute("aria-busy", "false")
        with _posted(page):  # the user's camera, not the first one
            region.press("ArrowRight")
        canvas = region.locator("canvas")

        def drawn() -> bytes:
            return bytes(image.open(io.BytesIO(canvas.screenshot())).convert("RGB").tobytes())

        before = drawn()
        extension = canvas.evaluate_handle(_LOSE_CONTEXT)

        def lost() -> None:
            assert drawn() != before

        _eventually(lost)
        # what asks for a draw meanwhile: vtk.js would throw, and draw no more
        page.get_by_role("button", name="Save Image").click()
        for scheme in ("dark", "light"):
            page.emulate_media(color_scheme=scheme)
        with _posted(page):
            page.get_by_role("button", name="Describe the mesh").click()
        extension.evaluate("extension => extension.restoreContext()")

        def shown_as_before() -> None:
            assert drawn() == before, "not drawn as before"

        _eventually(shown_as_before)


def test_a_mesh_that_comes_while_the_context_is_lost_shows_once_it_is_back(
    browser: Browser,
) -> None:
    """Its surfaces, its field and its deformation take the place of those that the card lost."""
    image = pytest.importorskip("PIL.Image")
    pictures: list[bytes] = []
    with _serve(_grouped_mesh_app(has_field=True)) as url:
        for is_lost in (False, True):
            # a session each, high enough for the whole page
            with browser.new_context(
                base_url=url, viewport={"width": 1280, "height": 1200}
            ) as context:
                page = context.new_page()
                page.goto("/", wait_until="networkidle")
                region = page.get_by_role("region", name="Held beam")
                expect(region).to_have_attribute("aria-busy", "false")
                canvas = region.locator("canvas")

                def drawn(canvas: Locator = canvas) -> bytes:
                    shot = image.open(io.BytesIO(canvas.screenshot()))
                    return bytes(shot.convert("RGB").tobytes())

                first = drawn()
                extension = canvas.evaluate_handle(_LOSE_CONTEXT) if is_lost else None
                with (
                    page.expect_response("**/mesh?version=*"),
                    page.expect_response("**/mesh-field?version=*"),
                    page.expect_response("**/mesh-deformation?version=*"),
                ):
                    page.get_by_role("button", name="Lengthen the mesh").click()
                expect(region).to_have_attribute("aria-busy", "false")
                if extension is None:
                    pictures.append(drawn())
                    assert pictures != [first]
                    continue
                extension.evaluate("extension => extension.restoreContext()")

                def shown(drawn: Callable[[], bytes] = drawn) -> None:
                    assert drawn() == pictures[0], "not drawn as with its context"

                _eventually(shown)


@pytest.mark.parametrize("drawn_at", ["frame", "release"])
def test_a_mesh_changed_just_before_its_context_goes_shows_again_after(
    browser: Browser, drawn_at: str
) -> None:
    """While the user holds the mesh, the page's clock at rest, a change waits for its draw."""
    image = pytest.importorskip("PIL.Image")
    with (
        _serve(_grouped_mesh_app(has_field=True)) as url,
        browser.new_context(base_url=url, viewport={"width": 1280, "height": 1200}) as context,
    ):
        page = context.new_page()
        page.clock.install()
        page.goto("/", wait_until="networkidle")
        region = page.get_by_role("region", name="Held beam")
        expect(region).to_have_attribute("aria-busy", "false")
        _pause_clock(page)
        page.clock.run_for(500)
        canvas = region.locator("canvas")

        def drawn() -> bytes:
            return bytes(image.open(io.BytesIO(canvas.screenshot())).convert("RGB").tobytes())

        before = drawn()
        page.evaluate(_HEAR_FRAMES)
        canvas.hover()
        page.mouse.down()
        page.clock.run_for(100)
        if drawn_at == "frame":  # still held once restored: with steps, without a card
            before = drawn()
        with _posted(page):
            page.get_by_role("button", name="Describe the mesh").press("Enter")
        expect(region).to_have_accessible_description("A beam described again")
        if drawn_at == "frame":  # what would draw the change, without the context
            extension = canvas.evaluate_handle(_LOSE_CONTEXT_AT_FRAME)
            page.clock.run_for(100)
        else:
            extension = canvas.evaluate_handle(_LOSE_CONTEXT)
            page.mouse.up()
        extension.evaluate("extension => extension.restoreContext()")

        def shown_as_before() -> None:
            page.clock.run_for(100)
            assert drawn() == before, "not drawn as before"

        _eventually(shown_as_before)


def test_a_mesh_left_without_its_context_does_not_keep_the_one_given_back(
    browser: Browser,
) -> None:
    """The browser keeps few contexts: one kept by a mesh that is gone would take a place."""
    with _serve(_mesh_pages_app()) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/mesh")
        region = page.get_by_role("region", name="Left beam")
        expect(region).to_have_attribute("aria-busy", "false")
        canvas = region.locator("canvas").element_handle()
        extension = canvas.evaluate_handle(_LOSE_CONTEXT)
        _show_by_links(page, "Text")
        expect(region).to_have_count(0)
        events = canvas.evaluate_handle(
            """canvas => {
                const events = [];
                for (const name of ["webglcontextrestored", "webglcontextlost"]) {
                    canvas.addEventListener(name, () => events.push(name));
                }
                return events;
            }"""
        )
        extension.evaluate("extension => extension.restoreContext()")

        def let_go() -> None:
            assert events.json_value() == ["webglcontextrestored", "webglcontextlost"]

        _eventually(let_go)


def test_a_mesh_removed_while_its_surfaces_load_is_not_drawn_when_they_arrive(
    browser: Browser,
) -> None:
    with _serve(_held_mesh_app()) as url, browser.new_context(base_url=url) as context:
        context.add_init_script(_COUNT_BODIES)
        page = context.new_page()
        held: list[Route] = []

        def hold(route: Route) -> None:
            held.append(route)  # until the test lets it through

        page.route("**/mesh?*", hold)
        page.goto("/")
        region = page.get_by_role("region", name="Held beam")
        expect(region).to_have_attribute("aria-busy", "true")
        assert len(held) == 1
        # the server's answer, made before the removal, reaches the page after it
        answer = held[0].fetch()
        assert answer.status == 200
        with _posted(page):
            page.get_by_role("button", name="Remove the mesh").click()
        expect(region).to_have_attribute("data-mesh", re.compile('"version":null'))
        expect(region).to_have_attribute("aria-busy", "false")
        held[0].fulfill(response=answer)
        # the script's callback runs in the microtask after the count: done before the next call
        page.wait_for_function("() => window.bodiesRead === 1")
        assert _drawn_pixels(region) == 0


def test_a_mesh_whose_surfaces_fail_to_load_is_no_longer_busy(browser: Browser) -> None:
    with _serve(_held_mesh_app()) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        failed: list[str] = []

        def fail(route: Route) -> None:
            failed.append(route.request.url)
            route.abort()

        page.route("**/mesh?*", fail)
        page.goto("/")
        region = page.get_by_role("region", name="Held beam")
        expect(region).to_have_attribute("aria-busy", "false")
        assert len(failed) == 1


@define_view
class _FieldMeshMainView(MainView):
    mesh: MeshView = child(
        MeshView,
        title="Heated beam",
        description="A beam",
        color_scale=ColorScale(["#ff0000", "#00ff00"]),
    )
    show: ButtonView = child(ButtonView, text="Show the temperature")
    hide: ButtonView = child(ButtonView, text="Hide the temperature")
    rename: ButtonView = child(ButtonView, text="Rename the beam")
    recolor: ButtonView = child(ButtonView, text="Blue to red")
    untitle: ButtonView = child(ButtonView, text="Remove the title")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.show.clicked.connect(self._show)
        self.hide.clicked.connect(self._hide)
        self.rename.clicked.connect(self._rename)
        self.recolor.clicked.connect(self._recolor)
        self.untitle.clicked.connect(self._untitle)

    def _rename(self) -> None:
        self.mesh.description = "A beam renamed"

    def _untitle(self) -> None:
        self.mesh.title = ""

    def _recolor(self) -> None:
        self.mesh.color_scale = ColorScale(["#0000ff", "#ff0000"])

    def _show(self) -> None:
        self.mesh.shown_field = "Temperature"

    def _hide(self) -> None:
        self.mesh.shown_field = None


def _field_mesh_app() -> Starlette:
    pytest.importorskip("numpy")  # the mesh extra's
    from tests.beam import beam  # noqa: PLC0415 (NumPy's)

    def build() -> _FieldMeshMainView:
        main_view = _FieldMeshMainView()
        plain = beam(4)
        # from red at x = 0 to green at x = 4
        temperature = MeshField(plain.points[:, 0], on=FieldLocation.POINTS)
        main_view.mesh.mesh = Mesh(plain.points, plain.cells, fields={"Temperature": temperature})
        return main_view

    return WebApplication(build_main_view=build).create_starlette_app()


def _hues(region: Locator) -> set[str]:
    """Get the hues that the canvas draws: the scale's red and green, the group's blue."""
    image = pytest.importorskip("PIL.Image")
    pixels = image.open(io.BytesIO(region.locator("canvas").screenshot())).convert("RGB")
    hues = set()
    for red, green, blue in pixels.getdata():
        if blue > red + 60:  # the group's blue has much green: not above it
            hues.add("blue")
        elif red > max(green, blue) + 60:
            hues.add("red")
        elif green > max(red, blue) + 60:
            hues.add("green")
    return hues


def test_a_field_colors_the_mesh_by_its_scale_with_a_legend_and_without_new_surfaces(
    browser: Browser,
) -> None:
    with _serve(_field_mesh_app()) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        fetched: list[str] = []

        def record(request: PageRequest) -> None:
            if request.method == "GET" and "/widget/" in request.url:
                fetched.append(request.url)

        page.on("request", record)
        page.goto("/")
        region = page.get_by_role("region", name="Heated beam")
        expect(region).to_have_attribute("aria-busy", "false")

        def in_its_group_color() -> None:
            assert _hues(region) == {"blue"}

        _eventually(in_its_group_color)
        legend = page.get_by_role("img", name="Temperature, 0 to 4")
        expect(legend).to_have_count(0)
        with _posted(page):
            page.get_by_role("button", name="Show the temperature").click()
        expect(legend).to_be_visible()
        # as wide as its ticks need, in a card that centers what a figure holds
        box = legend.bounding_box()
        assert box is not None
        assert box["width"] > 200

        def by_its_field() -> None:
            assert _hues(region) == {"red", "green"}

        _eventually(by_its_field)
        assert [address.split("?")[0].rsplit("/", 1)[1] for address in fetched] == [
            "mesh",
            "mesh-field",
        ]
        # a swap of the view that changes none of its colors: the field's values aren't sent
        # to the GPU again, which takes a while for a large mesh
        page.evaluate(_COUNT_FIELD_ARRAYS)
        with _posted(page):
            page.get_by_role("button", name="Rename the beam").click()
        expect(page.get_by_text("A beam renamed")).to_be_attached()
        assert page.evaluate("() => window.fieldArrays") == 0
        # other colors at the same positions: drawn again, without a fetch
        with _posted(page):
            page.get_by_role("button", name="Blue to red").click()

        def by_the_new_scale() -> None:
            assert _hues(region) == {"blue", "red"}

        _eventually(by_the_new_scale)
        # the counter counts: the new table's values were set
        assert page.evaluate("() => window.fieldArrays") > 0
        assert len(fetched) == 2
        with _posted(page):
            page.get_by_role("button", name="Hide the temperature").click()
        expect(legend).to_have_count(0)
        _eventually(in_its_group_color)
        assert len(fetched) == 2


@pytest.mark.parametrize("on", ["points", "cells", "corners"])
def test_a_field_s_bands_have_their_sharp_edges_where_the_legend_says(
    browser: Browser, on: str
) -> None:
    pytest.importorskip("numpy")  # the mesh extra's
    image = pytest.importorskip("PIL.Image")
    from tests.beam import banded_square  # noqa: PLC0415 (NumPy's)

    def build() -> _FieldMeshMainView:
        view = _FieldMeshMainView()
        view.mesh.edges = False
        view.mesh.camera = CameraPreset.TOP
        view.mesh.mesh = banded_square(FieldLocation(on))
        view.mesh.color_scale = ColorScale(["#ff0000", "#00ff00", "#0000ff"], bands=3)
        view.mesh.shown_field = "Level"
        return view

    def bands(row: list[tuple[int, int, int]]) -> list[tuple[str, float]]:
        """Get the runs of one color in a row of pixels, with their shares, without the grey."""
        colored = [pixel for pixel in row if max(pixel) - min(pixel) > 60]
        names = [
            "mixed" if sorted(pixel)[1] > 40 else ("red", "green", "blue")[pixel.index(max(pixel))]
            for pixel in colored
        ]
        runs = [(name, len(list(run)) / len(names)) for name, run in itertools.groupby(names)]
        # not the pixel that the edge of the mesh or of the bar blends with the background
        return [(name, share) for name, share in runs if share > 0.01]

    thirds = [(name, pytest.approx(1 / 3, abs=0.01)) for name in ("red", "green", "blue")]
    with (
        _serve(WebApplication(build_main_view=build).create_starlette_app()) as url,
        browser.new_context(base_url=url) as context,
    ):
        page = context.new_page()
        page.goto("/")
        region = page.get_by_role("region", name="Heated beam")
        expect(region).to_have_attribute("aria-busy", "false")

        def by_bands() -> None:
            shown = image.open(io.BytesIO(region.locator("canvas").screenshot())).convert("RGB")
            row = [shown.getpixel((x, shown.height // 2)) for x in range(shown.width)]
            assert bands(row) == thirds

        _eventually(by_bands)
        with page.expect_download() as download_info:
            page.get_by_role("button", name="Save Image").click()
        saved = image.open(download_info.value.path()).convert("RGB")
        legend = [saved.getpixel((x, saved.height - 50)) for x in range(saved.width)]
        assert bands(legend) == thirds


#: notes the hues of each image that vtk.js draws: what a screenshot could miss
_RECORD_IMAGES = """
window.images = [];
let isNoted = false;
const small = document.createElement("canvas");
const pen = small.getContext("2d", {willReadFrequently: true});
for (const name of ["drawElements", "drawArrays"]) {
  const draw = WebGL2RenderingContext.prototype[name];
  WebGL2RenderingContext.prototype[name] = function (...values) {
    draw.apply(this, values);
    if (isNoted) return;
    isNoted = true;
    queueMicrotask(() => {
      isNoted = false;
      small.width = 90;
      small.height = 60;
      pen.drawImage(this.canvas, 0, 0, 90, 60);
      const {data} = pen.getImageData(0, 0, 90, 60);
      const hues = new Set();
      for (let at = 0; at < data.length; at += 4) {
        const [red, green, blue] = [data[at], data[at + 1], data[at + 2]];
        if (blue > red + 60) hues.add("blue");
        else if (red > Math.max(green, blue) + 60) hues.add("red");
        else if (green > Math.max(red, blue) + 60) hues.add("green");
      }
      window.images.push([...hues].sort().join(" "));
    });
  };
}
"""


@define_view
class _StepMeshMainView(MainView):
    #: all red with the low values, all green with the high ones, blue without a field
    mesh: MeshView = child(
        MeshView,
        title="Low image",
        description="A beam",
        edges=False,
        shown_field="Low",
        field_range=(0, 1),
        color_scale=ColorScale(["#ff0000", "#00ff00"]),
    )
    low: ButtonView = child(ButtonView, text="Low values")
    high: ButtonView = child(ButtonView, text="High values")
    bend: ButtonView = child(ButtonView, text="Bend the beam")
    lengthen: ButtonView = child(ButtonView, text="Longer beam")
    note: ButtonView = child(ButtonView, text="Take a note")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.low.clicked.connect(self._low)
        self.high.clicked.connect(self._high)
        self.bend.clicked.connect(self._bend)
        self.lengthen.clicked.connect(self._lengthen)
        self.note.clicked.connect(self._take_note)

    def _low(self) -> None:
        self.mesh.shown_field, self.mesh.title = "Low", "Low image"

    def _high(self) -> None:
        self.mesh.shown_field, self.mesh.title = "High", "High image"

    def _bend(self) -> None:
        self._high()
        self.mesh.deformation, self.mesh.deformation_scale = "Displacement", 10

    def _lengthen(self) -> None:
        self._high()
        self.mesh.mesh = _step_mesh(8)

    def _take_note(self) -> None:
        self.note.text = "Noted"


def _step_mesh(length: int) -> Mesh:
    """Get a beam whose field "Low" is 0 everywhere, and "High" 1 on each cell."""
    from tests.beam import beam  # noqa: PLC0415 (NumPy's)

    plain = beam(length)
    fields = {
        "Low": MeshField([0.0] * len(plain.points), on=FieldLocation.POINTS),
        "High": MeshField([1.0] * plain.cell_count, on=FieldLocation.CELLS),
        "Displacement": plain.fields["Displacement"],
    }
    return Mesh(plain.points, plain.cells, fields=fields)


@contextlib.contextmanager
def _step_page(browser: Browser) -> Generator[tuple[Page, Locator], None, None]:
    """Open the app of the steps, drawn in red by its low values, its images noted from then."""
    pytest.importorskip("numpy")  # the mesh extra's

    def build() -> _StepMeshMainView:
        main_view = _StepMeshMainView()
        main_view.mesh.mesh = _step_mesh(4)
        return main_view

    app = WebApplication(build_main_view=build).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        context.add_init_script(_COUNT_BODIES)
        context.add_init_script(_RECORD_IMAGES)
        page = context.new_page()
        page.goto("/")
        region = page.locator("[data-mesh]")
        expect(region).to_have_attribute("aria-busy", "false")
        # not in blue first, while the field was on its way
        assert set(_noted_images(page)) == {"red"}
        page.evaluate("() => { window.bodiesRead = 0; }")
        yield page, region


def _noted_images(page: Page) -> list[str]:
    """Get the hues of each image drawn since the last call."""
    images: list[str] = page.evaluate("() => window.images.splice(0)")
    return images


def _hold_values(page: Page, times: int | None = None) -> dict[str, Route]:
    """Hold the page's next requests for a mesh's values, by the last part of their address.

    The first `times` of them only, if given.
    """
    held: dict[str, Route] = {}

    def hold(route: Route) -> None:
        held[route.request.url.split("?")[0].rsplit("/", 1)[1]] = route

    page.route(_MESH_VALUES, hold, times=times)
    return held


_MESH_VALUES = re.compile(r"/mesh(-field|-deformation)?\?version=")


def _wait_requested(page: Page, requested: Callable[[], bool]) -> None:
    """Wait until the page sent the requests that `requested` looks for among those held."""

    def check() -> None:
        page.title()  # Playwright hands over a held request only during a call of its own
        assert requested()

    _eventually(check)


def _colored_width(region: Locator) -> int:
    """Get how many pixels of the mesh's middle row its beam covers, from what the page shows."""
    image = pytest.importorskip("PIL.Image")
    pixels = image.open(io.BytesIO(region.locator("canvas").screenshot())).convert("RGB")
    row = pixels.height // 2
    colors = [pixels.getpixel((column, row)) for column in range(pixels.width)]
    return sum(max(color) - min(color) > 60 for color in colors)


def _titles(region: Locator) -> tuple[str | None, str | None]:
    """Get the title over the mesh, and the name that assistive technology reads."""
    figure = region.locator("xpath=ancestor::figure")
    return figure.locator("figcaption").text_content(), region.get_attribute("aria-label")


def _legends(page: Page) -> list[str]:
    """Get the names of the legends that the page shows."""
    bars = page.locator("[data-color-bar]").filter(visible=True).all()
    return [str(bar.get_attribute("aria-label")) for bar in bars]


@pytest.mark.parametrize(
    ("button", "first", "last"),
    [
        ("Bend the beam", "mesh-field", "mesh-deformation"),
        ("Bend the beam", "mesh-deformation", "mesh-field"),
        ("Longer beam", "mesh-field", "mesh"),
        ("Longer beam", "mesh", "mesh-field"),
    ],
)
def test_a_mesh_keeps_its_last_image_until_all_of_the_next_one_is_here(
    browser: Browser, button: str, first: str, last: str
) -> None:
    with _step_page(browser) as (page, region):
        width = _colored_width(region)
        held = _hold_values(page)
        with _posted(page):
            page.get_by_role("button", name=button).click()
        expect(region).to_have_attribute("aria-busy", "true")
        _wait_requested(page, lambda: set(held) == {first, last})
        assert _hues(region) == {"red"}
        assert _legends(page) == ["Low, 0 to 1"]
        assert _titles(region) == ("Low image", "Low image")
        held[first].continue_()
        page.wait_for_function("() => window.bodiesRead === 1")
        expect(region).to_have_attribute("aria-busy", "true")
        assert _noted_images(page) == []
        # what draws the last image again meanwhile, the theme's change and the user's Save
        # Image, takes nothing of the next one: nor the camera that fits its longer beam
        page.emulate_media(color_scheme="dark")

        images: list[str] = []

        def drawn_dark() -> None:
            images.extend(_noted_images(page))
            assert set(images) == {"red"}

        _eventually(drawn_dark)
        assert abs(_colored_width(region) - width) <= 2
        with page.expect_download() as download_info:
            page.get_by_role("button", name="Save Image").click()
        assert download_info.value.suggested_filename == "Low image.png"
        assert set(_noted_images(page)) == {"red"}
        assert _legends(page) == ["Low, 0 to 1"]
        held[last].continue_()
        expect(region).to_have_attribute("aria-busy", "false")
        assert _noted_images(page) == ["green"]
        assert _legends(page) == ["High, 0 to 1"]
        assert _titles(region) == ("High image", "High image")


def test_a_mesh_back_to_its_last_field_drops_the_one_on_its_way(browser: Browser) -> None:
    with _step_page(browser) as (page, region):
        held = _hold_values(page)
        with _posted(page):
            page.get_by_role("button", name="High values").click()
        expect(region).to_have_attribute("aria-busy", "true")
        _wait_requested(page, lambda: set(held) == {"mesh-field"})
        # the server's answer, made before the user goes back, reaches the page after it
        answer = held["mesh-field"].fetch()
        assert answer.status == 200
        with _posted(page):
            page.get_by_role("button", name="Low values").click()
        expect(region).to_have_attribute("aria-busy", "false")
        held["mesh-field"].fulfill(response=answer)
        page.wait_for_function("() => window.bodiesRead === 1")
        assert set(_noted_images(page)) == {"red"}
        assert _legends(page) == ["Low, 0 to 1"]


def test_a_mesh_back_to_its_last_field_keeps_nothing_that_came_for_the_step_it_left(
    browser: Browser,
) -> None:
    with _step_page(browser) as (page, region):
        held = _hold_values(page)
        with _posted(page):
            page.get_by_role("button", name="Bend the beam").click()
        expect(region).to_have_attribute("aria-busy", "true")
        _wait_requested(page, lambda: set(held) == {"mesh-field", "mesh-deformation"})
        held["mesh-field"].continue_()
        page.wait_for_function("() => window.bodiesRead === 1")
        with _posted(page):  # the field's values, here, wait for the deformation's
            page.get_by_role("button", name="Low values").click()
        # the view's new JSON is here
        expect(region).to_have_attribute("data-mesh", re.compile('"title":"Low image"'))
        held["mesh-deformation"].continue_()
        expect(region).to_have_attribute("aria-busy", "false")
        assert _noted_images(page) == ["red"]
        assert _legends(page) == ["Low, 0 to 1"]


def test_a_mesh_back_to_a_field_asked_before_drops_the_first_answer(browser: Browser) -> None:
    with _step_page(browser) as (page, region):
        asked: list[Route] = []

        def hold(route: Route) -> None:
            asked.append(route)

        page.route(_MESH_VALUES, hold)
        for name, busy in (("High", "true"), ("Low", "false"), ("High", "true")):
            with _posted(page):
                page.get_by_role("button", name=f"{name} values").click()
            expect(region).to_have_attribute("aria-busy", busy)
        _wait_requested(page, lambda: len(asked) == 2)
        assert asked[0].request.url == asked[1].request.url
        _noted_images(page)
        with page.expect_event("requestfailed"):
            asked[0].abort()
        asked[1].continue_()
        expect(region).to_have_attribute("aria-busy", "false")
        assert _noted_images(page) == ["green"]


@pytest.mark.parametrize(
    ("button", "failing", "last", "is_cut"),
    [
        ("Bend the beam", "mesh-field", "mesh-deformation", False),
        ("Longer beam", "mesh", "mesh-field", False),
        ("Bend the beam", "mesh-field", "mesh-deformation", True),
        ("Longer beam", "mesh", "mesh-field", True),
    ],
)
def test_a_mesh_whose_values_fail_to_load_shows_no_other_s_colors_until_they_load(
    browser: Browser, button: str, failing: str, last: str, is_cut: bool
) -> None:
    """A request that fails, or whose answer is cut: it can't be read."""
    with _step_page(browser) as (page, region):
        held = _hold_values(page)
        failed: list[str] = []

        def fail(route: Route) -> None:
            if is_cut:
                answer = route.fetch()
                route.fulfill(response=answer, body=answer.body()[:-1])
            else:
                route.abort()
            failed.append(route.request.url)

        failing_values = re.compile(rf"/{failing}\?version=")
        page.route(failing_values, fail)
        with _posted(page):
            page.get_by_role("button", name=button).click()
        _wait_requested(page, lambda: bool(failed) and set(held) == {last})
        assert _legends(page) == ["Low, 0 to 1"]
        held[last].continue_()
        expect(region).to_have_attribute("aria-busy", "false")
        assert set(_noted_images(page)) == {"blue"}
        assert _legends(page) == ["High, 0 to 1"]
        assert _titles(region) == ("High image", "High image")
        page.unroute(failing_values)
        page.unroute(_MESH_VALUES)
        with _posted(page):  # any change of the page asks again: the tries are not used up
            page.get_by_role("button", name="Take a note").click()

        def in_its_colors() -> None:
            assert _hues(region) == {"green"}

        _eventually(in_its_colors)


def test_a_mesh_asked_at_a_version_already_left_keeps_its_image_and_asks_for_the_view(
    browser: Browser,
) -> None:
    with _step_page(browser) as (page, region):
        errors: list[str] = []
        page.on(
            "console",
            lambda message: errors.append(message.text) if message.type == "error" else None,
        )
        held = _hold_values(page, times=1)
        with _posted(page):
            page.get_by_role("button", name="High values").click()
        expect(region).to_have_attribute("aria-busy", "true")
        _wait_requested(page, lambda: set(held) == {"mesh-field"})
        # another tab of the session takes the view further, before the server reads the request
        other = page.context.new_page()
        other.goto("/")
        with _posted(other):
            other.get_by_role("button", name="Longer beam").click()
        # as a console that follows a log: the page changes more often than the wait lasts
        page.evaluate(
            "() => { setInterval(() => document.body.append(document.createElement('i')), 50); }"
        )
        outdated: list[str] = []

        def count_outdated(response: PageResponse) -> None:
            if response.status == 204:
                outdated.append(response.url)

        page.on("response", count_outdated)
        with page.expect_response(_MESH_VALUES) as answer:
            held["mesh-field"].continue_()
        assert answer.value.status == 204
        # `ASK_DELAY` of `meshes.js`, then the view, its surfaces and its field
        expect(region).to_have_attribute("aria-busy", "false", timeout=15_000)
        assert len(outdated) == 1  # not asked again at each change
        # from one whole image to the next, with no user's action in this tab
        assert _noted_images(page) == ["green"]
        assert _legends(page) == ["High, 0 to 1"]
        assert errors == []


_WIDGET = re.compile(r"/_composeui/widget/[^/?]+$")


def test_a_mesh_whose_view_never_comes_shows_no_other_s_colors(browser: Browser) -> None:
    with _step_page(browser) as (page, region):
        held = _hold_values(page, times=1)
        with _posted(page):
            page.get_by_role("button", name="High values").click()
        _wait_requested(page, lambda: set(held) == {"mesh-field"})
        other = page.context.new_page()
        other.goto("/")
        with _posted(other):
            other.get_by_role("button", name="Low values").click()
        asked: list[str] = []

        def fail(route: Route) -> None:
            asked.append(route.request.url)
            route.abort()

        page.route(_WIDGET, fail)
        page.evaluate(
            "() => { setInterval(() => document.body.append(document.createElement('i')), 50); }"
        )
        held["mesh-field"].continue_()  # answered 204
        # `ASK_DELAY` of `meshes.js` before each of the five requests, and after the last
        expect(region).to_have_attribute("aria-busy", "false", timeout=30_000)
        assert len(asked) == 5
        assert _noted_images(page) == ["blue"]
        assert _legends(page) == ["High, 0 to 1"]


def test_a_mesh_that_asks_for_its_view_asks_again_after_a_failure_and_keeps_the_user_s_move(
    browser: Browser,
) -> None:
    with _step_page(browser) as (page, region):
        fitted = _colored_width(region)
        held = _hold_values(page, times=1)
        views: list[Route] = []

        def hold_view(route: Route) -> None:
            if route.request.method == "GET":
                views.append(route)
            else:
                route.continue_()

        page.route(_WIDGET, hold_view)
        with _posted(page):
            page.get_by_role("button", name="High values").click()
        _wait_requested(page, lambda: set(held) == {"mesh-field"})
        other = page.context.new_page()
        other.goto("/")
        with _posted(other):
            other.get_by_role("button", name="Low values").click()
        held["mesh-field"].continue_()  # answered 204
        _wait_requested(page, lambda: len(views) == 1)
        views[0].abort()
        _wait_requested(page, lambda: len(views) == 2)
        region.focus()
        with _posted(page):  # not behind the page's own request
            region.press("-")
        moved = _colored_width(region)
        assert moved < fitted - 10
        views[1].continue_()
        expect(region).to_have_attribute("aria-busy", "false")
        assert abs(_colored_width(region) - moved) <= 2


def test_a_mesh_keeps_the_user_s_camera_moved_while_its_next_field_loads(
    browser: Browser,
) -> None:
    with _step_page(browser) as (page, region):
        fitted = _colored_width(region)
        held = _hold_values(page)
        with _posted(page):
            page.get_by_role("button", name="High values").click()
        expect(region).to_have_attribute("aria-busy", "true")
        region.focus()
        with _posted(page):  # the server has the user's camera, newer than the page's JSON
            region.press("-")
        _wait_requested(page, lambda: set(held) == {"mesh-field"})
        moved = _colored_width(region)
        assert moved < fitted - 10
        held["mesh-field"].continue_()
        expect(region).to_have_attribute("aria-busy", "false")
        assert _hues(region) == {"green"}
        assert abs(_colored_width(region) - moved) <= 2


def test_a_mesh_s_image_shows_it_light_and_twice_as_large_under_a_dark_page(
    browser: Browser,
) -> None:
    image = pytest.importorskip("PIL.Image")
    with (
        _serve(_field_mesh_app()) as url,
        browser.new_context(base_url=url, color_scheme="dark") as context,
    ):
        page = context.new_page()
        page.goto("/")
        region = page.get_by_role("region", name="Heated beam")
        with _posted(page):
            page.get_by_role("button", name="Show the temperature").click()
        expect(region).to_have_attribute("aria-busy", "false")

        def by_its_field() -> None:
            assert _hues(region) == {"red", "green"}

        _eventually(by_its_field)
        with page.expect_download() as download_info:
            page.get_by_role("button", name="Save Image").click()

        download = download_info.value
        assert download.suggested_filename == "Heated beam.png"
        saved = image.open(download.path()).convert("RGB")
        canvas = region.locator("canvas").bounding_box()
        assert canvas is not None
        assert saved.width == round(canvas["width"] * 2)
        # the title above the mesh, the legend under it
        assert saved.height > round(canvas["height"] * 2) + 100
        # the light theme's background, under the page's dark one
        assert saved.getpixel((saved.width - 2, saved.height // 2)) == (245, 246, 244)
        # the title in dark text above the mesh
        assert any(max(pixel) < 100 for pixel in saved.crop((0, 0, saved.width, 56)).getdata())
        mesh = saved.crop((0, 60, saved.width, saved.height - 150))
        assert {"red", "green"} <= {
            "red" if red > max(green, blue) + 60 else "green"
            for red, green, blue in mesh.getdata()
            if abs(red - green) > 60
        }
        # the legend's bar, across a row of its own: red on the left, green on the right
        bar = [
            (x, red, green)
            for x, (red, green, blue) in (
                (x, saved.getpixel((x, saved.height - 50))) for x in range(saved.width)
            )
            if max(red, green, blue) - min(red, green, blue) > 100
        ]
        assert len(bar) > saved.width // 2
        assert bar[0][1] > bar[0][2] + 100
        assert bar[-1][2] > bar[-1][1] + 100
        # under the mesh where the page shows it: narrower than the mesh, centered
        shown_bar = page.get_by_role("img", name="Temperature, 0 to 4").bounding_box()
        assert shown_bar is not None
        assert shown_bar["width"] < canvas["width"] - 100
        shown_center = shown_bar["x"] + shown_bar["width"] / 2 - canvas["x"]
        saved_center = (bar[0][0] + bar[-1][0]) / 2
        assert abs(saved_center / 2 - shown_center) < 2  # two image pixels per page pixel
        # the page's own view, back in the dark theme
        drawn = image.open(io.BytesIO(region.locator("canvas").screenshot())).convert("RGB")
        assert max(drawn.getpixel((2, 2))) < 80
        # without a title: a name of its own, and the image starts at the mesh
        with _posted(page):
            page.get_by_role("button", name="Remove the title").click()
        expect(page.get_by_role("region", name="Heated beam")).to_have_count(0)
        with page.expect_download() as download_info:
            page.get_by_role("button", name="Save Image").click()
        assert download_info.value.suggested_filename == "mesh.png"
        untitled = image.open(download_info.value.path()).convert("RGB")
        assert untitled.width == saved.width
        assert untitled.height < saved.height
        assert all(max(pixel) > 200 for pixel in untitled.crop((0, 0, saved.width, 56)).getdata())


@pytest.mark.parametrize("is_held", [False, True], ids=["idle", "held"])
def test_a_mesh_s_image_is_light_despite_a_repaint_in_its_click(
    browser: Browser, *, is_held: bool
) -> None:
    """While the user holds the mesh, vtk.js draws at the next frame: after the repaint."""
    image = pytest.importorskip("PIL.Image")
    with (
        _serve(_field_mesh_app()) as url,
        browser.new_context(base_url=url, color_scheme="dark") as context,
    ):
        page = context.new_page()
        page.goto("/")
        region = page.get_by_role("region", name="Heated beam")
        expect(region).to_have_attribute("aria-busy", "false")
        region.locator("canvas").hover()
        if is_held:
            page.mouse.down()
        # as a swap or a theme change makes: the page itself can't time it so close
        with page.expect_download() as download_info:
            page.get_by_role("button", name="Save Image").evaluate(
                "button => { button.click(); window.ComposeUI.meshes.repaint(); }"
            )
        saved = image.open(download_info.value.path()).convert("RGB")
        assert saved.getpixel((saved.width - 2, saved.height // 2)) == (245, 246, 244)


def test_a_mesh_s_image_is_the_same_on_a_hidpi_screen(browser: Browser) -> None:
    """Its size, its texts and its edges are in the page's pixels, not the screen's."""
    image = pytest.importorskip("PIL.Image")
    image_chops = pytest.importorskip("PIL.ImageChops")
    with _serve(_field_mesh_app()) as url:

        def save(pixel_ratio: float, *, has_card: bool) -> Image:
            with browser.new_context(base_url=url, device_scale_factor=pixel_ratio) as context:
                if has_card:
                    context.add_init_script(_NAME_A_CARD)
                page = context.new_page()
                page.goto("/")
                region = page.get_by_role("region", name="Heated beam")
                with _posted(page):
                    page.get_by_role("button", name="Show the temperature").click()
                expect(region).to_have_attribute("aria-busy", "false")

                def by_its_field() -> None:
                    assert _hues(region) == {"red", "green"}

                _eventually(by_its_field)
                # without a card, no more pixels to smooth the mesh than a HiDPI screen has
                scale = _canvas_scale(region.locator("canvas"))
                assert scale == (pixel_ratio if has_card else 2)
                with page.expect_download() as download_info:
                    page.get_by_role("button", name="Save Image").click()
                saved: Image = image.open(download_info.value.path()).convert("RGB")
                return saved

        for has_card in (True, False):
            low, middle, high = (save(ratio, has_card=has_card) for ratio in (1, 1.5, 2))
            # a canvas has whole pixels: at 1.5, the image can have one less
            assert low.size == high.size == pytest.approx(middle.size, abs=1)
            # the same picture but for a few pixels of the edges' antialiasing: edges as thin as
            # on the HiDPI screen differ on 0.5% of the pixels
            differences = image_chops.difference(low, high).convert("L").getdata()
            assert sum(value > 40 for value in differences) < 0.002 * low.width * low.height


def test_a_mesh_without_a_card_on_a_page_zoomed_out_draws_twice_the_screen_s_pixels(
    browser: Browser,
) -> None:
    pytest.importorskip("numpy")  # the mesh extra's
    with (
        _serve(_box_app()) as url,
        browser.new_context(base_url=url, device_scale_factor=0.5) as context,
    ):
        page = context.new_page()
        page.goto("/")
        region = page.get_by_role("region", name="Box")
        expect(region).to_have_attribute("aria-busy", "false")
        assert _canvas_scale(region.locator("canvas")) == 1  # 0.5 of the screen's, twice


def test_a_large_mesh_view_without_a_card_is_smoothed_within_the_limit_of_its_pixels(
    browser: Browser,
) -> None:
    pytest.importorskip("numpy")  # the mesh extra's
    image = pytest.importorskip("PIL.Image")

    def build() -> _BoxMainView:
        main_view = _BoxMainView()
        main_view.box.mesh = _BOX
        main_view.box.can_enlarge = True
        return main_view

    app = WebApplication(build_main_view=build).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.set_viewport_size({"width": 1400, "height": 1000})
        page.goto("/")
        region = page.get_by_role("region", name="Box")
        expect(region).to_have_attribute("aria-busy", "false")
        page.get_by_role("button", name="Enlarge").click()
        canvas = region.locator("canvas")

        def sizes() -> tuple[int, int, int, int]:
            """Get the canvas's pixels across and down, and the page's that it covers."""
            read = (
                "canvas => [canvas.width, canvas.height, canvas.clientWidth, canvas.clientHeight]"
            )
            width, height, shown_width, shown_height = canvas.evaluate(read)
            return width, height, shown_width, shown_height

        def doubled() -> None:
            width, _, shown_width, shown_height = sizes()
            assert shown_height > 700
            assert width == 2 * shown_width

        _eventually(doubled)
        # the capture is less than twice as large as the image, whose size stays
        with page.expect_download() as download_info:
            page.get_by_role("button", name="Save Image").click()
        content = download_info.value.path().read_bytes()
        assert _box_colors(content) > 10
        assert image.open(io.BytesIO(content)).width == pytest.approx(2 * sizes()[2], abs=1)
        page.set_viewport_size({"width": 2800, "height": 1900})

        def limited() -> None:
            width, height, shown_width, shown_height = sizes()
            assert 4 * shown_width * shown_height > 16e6
            assert 15.9e6 < width * height <= 16e6

        _eventually(limited)


#: counts the arrays of values that `meshes.js` gives vtk.js, once vtk.js is loaded
_COUNT_FIELD_ARRAYS = """() => {
  const arrays = vtk.Common.Core.vtkDataArray;
  const make = arrays.newInstance;
  window.fieldArrays = 0;
  arrays.newInstance = (...values) => { window.fieldArrays += 1; return make(...values); };
}"""


@define_view
class _CornerMeshMainView(MainView):
    mesh: MeshView = child(
        MeshView,
        title="Two blocks",
        description="Two blocks side by side",
        # from the front, still while the blocks stretch: a fit would move away
        camera=MeshCamera(position=(1.5, -8, 0.5), focal_point=(1.5, 0.5, 0.5)),
        edges=False,
        shown_field="Stress",
        color_scale=ColorScale(["#ff0000", "#00ff00"]),
    )
    group: ButtonView = child(ButtonView, text="Show each block")
    stretch: ButtonView = child(ButtonView, text="Stretch")
    along: ButtonView = child(ButtonView, text="Color along x")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.group.clicked.connect(self._group)
        self.stretch.clicked.connect(self._stretch)
        self.along.clicked.connect(self._along)

    def _along(self) -> None:
        self.mesh.shown_field = "Stretch"
        self.mesh.shown_component = 0

    def _group(self) -> None:
        self.mesh.shown_groups = ["left", "right"]

    def _stretch(self) -> None:
        self.mesh.deformation_scale = 0.5
        self.mesh.deformation = "Stretch"


def _corner_mesh_app() -> Starlette:
    """Get an app of two blocks along x: a stress of 0 at the left one's corners, 1 at the other's.

    Their shared points have both values: the left block red up to them, the right one green.
    """
    np = pytest.importorskip("numpy")  # the mesh extra's

    def build() -> _CornerMeshMainView:
        main_view = _CornerMeshMainView()
        points = np.array([(x, y, z) for x in range(3) for y in range(2) for z in range(2)], float)
        blocks = [[x * 4 + offset for offset in (0, 4, 6, 2, 1, 5, 7, 3)] for x in range(2)]
        main_view.mesh.mesh = Mesh(
            points,
            {CellType.HEXAHEDRON: blocks},
            {"left": [0], "right": [1]},
            {
                "Stress": MeshField([0.0] * 8 + [1.0] * 8, on=FieldLocation.CORNERS),
                "Stretch": MeshField(points * [1, 0, 0], on=FieldLocation.POINTS),
            },
        )
        return main_view

    return WebApplication(build_main_view=build).create_starlette_app()


def _middle_row_hues(region: Locator) -> list[str]:
    """Get the hue of each pixel of the canvas's middle row: red, green, mixed or none."""
    image = pytest.importorskip("PIL.Image")
    pixels = image.open(io.BytesIO(region.locator("canvas").screenshot())).convert("RGB")
    row = pixels.height // 2
    hues = []
    for column in range(pixels.width):
        red, green, blue = pixels.getpixel((column, row))
        if red > max(green, blue) + 60:
            hues.append("red")
        elif green > max(red, blue) + 60:
            hues.append("green")
        elif min(red, green) > blue + 40:  # red and green blended: yellow or olive
            hues.append("mixed")
        else:
            hues.append("none")
    return hues


def test_a_field_on_the_cells_corners_gives_each_cell_its_own_values_at_its_shared_points(
    browser: Browser,
) -> None:
    with _serve(_corner_mesh_app()) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        region = page.get_by_role("region", name="Two blocks")
        expect(region).to_have_attribute("aria-busy", "false")
        reds: list[int] = []

        def split_at_the_shared_face() -> None:
            hues = [hue for hue in _middle_row_hues(region) if hue != "none"]
            # the red block, then the green one: no blend across the face between them
            assert hues.count("mixed") <= 2, hues
            red, green = hues.count("red"), hues.count("green")
            assert red > 20, hues
            assert green > 20, hues
            assert hues.index("green") > len(hues) - hues[::-1].index("red") - 3, hues
            reds.append(red)

        # one part, the faces of both blocks
        _eventually(split_at_the_shared_face)
        # a part per block, each with its own values
        with _posted(page):
            page.get_by_role("button", name="Show each block").click()
        expect(region).to_have_attribute("aria-busy", "false")
        _eventually(split_at_the_shared_face)
        # stretched along x by half: the faces with points of their own move with the others,
        # the left block from x = 0 to 1.5, on the canvas still
        with _posted(page):
            page.get_by_role("button", name="Stretch").click()
        before = reds[-1]

        def wider() -> None:
            split_at_the_shared_face()
            assert reds[-1] > before * 1.3, (reds[-1], before)

        _eventually(wider)
        # a field on the points: the faces on the shared points again, red to green along x
        with _posted(page):
            page.get_by_role("button", name="Color along x").click()

        def blended() -> None:
            hues = [hue for hue in _middle_row_hues(region) if hue != "none"]
            assert hues[0] == "red", hues
            assert hues[-1] == "green", hues
            assert hues.count("mixed") > 20, hues

        _eventually(blended)


@define_view
class _BentMeshMainView(MainView):
    mesh: MeshView = child(
        MeshView,
        title="Bent beam",
        description="A beam under a load at its free end",
        # from the front, z up: the beam's sag goes down the canvas
        camera=MeshCamera(position=(4, -40, -2), focal_point=(4, 2, -2), view_up=(0, 0, 1)),
    )
    deform: ButtonView = child(ButtonView, text="Deform")
    magnify: ButtonView = child(ButtonView, text="Magnify")
    straighten: ButtonView = child(ButtonView, text="Straighten")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.deform.clicked.connect(self._deform)
        self.magnify.clicked.connect(self._magnify)
        self.straighten.clicked.connect(self._straighten)

    def _deform(self) -> None:
        self.mesh.deformation_scale = 50
        self.mesh.deformation = "Displacement"

    def _magnify(self) -> None:
        self.mesh.deformation_scale = 100

    def _straighten(self) -> None:
        self.mesh.deformation = None


def _bent_mesh_app(camera: CameraPreset | None = None) -> Starlette:
    """Get an app of a beam that bends, at a camera that stays, or fitted from a preset's side."""
    pytest.importorskip("numpy")  # the mesh extra's
    from tests.beam import beam  # noqa: PLC0415 (NumPy's)

    def build() -> _BentMeshMainView:
        main_view = _BentMeshMainView()
        main_view.mesh.mesh = beam(8)  # its tip goes 0.08 down
        if camera is not None:
            main_view.mesh.camera = camera
        return main_view

    return WebApplication(build_main_view=build).create_starlette_app()


def _lowest_drawn_row(region: Locator) -> int:
    """Get the lowest row of the canvas where the mesh's blue shows."""
    image = pytest.importorskip("PIL.Image")
    pixels = image.open(io.BytesIO(region.locator("canvas").screenshot())).convert("RGB")
    width = pixels.width
    rows = [
        index // width
        for index, (red, _green, blue) in enumerate(pixels.getdata())
        if blue > red + 60
    ]
    return max(rows, default=-1)


def test_a_deformation_moves_the_drawn_points_and_its_scale_moves_them_without_a_fetch(
    browser: Browser,
) -> None:
    with _serve(_bent_mesh_app()) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        fetched: list[str] = []

        def record(request: PageRequest) -> None:
            if request.method == "GET" and "/widget/" in request.url:
                fetched.append(request.url.split("?")[0].rsplit("/", 1)[1])

        page.on("request", record)
        page.goto("/")
        region = page.get_by_role("region", name="Bent beam")
        expect(region).to_have_attribute("aria-busy", "false")

        def drawn() -> None:
            assert _lowest_drawn_row(region) > 0

        _eventually(drawn)
        straight = _lowest_drawn_row(region)
        bent = magnified = straight

        def bends_down() -> None:
            nonlocal bent
            bent = _lowest_drawn_row(region)
            assert bent > straight + 10, (bent, straight)

        with _posted(page):
            page.get_by_role("button", name="Deform").click()
        _eventually(bends_down)
        assert fetched == ["mesh", "mesh-deformation"]

        def bends_further() -> None:
            nonlocal magnified
            magnified = _lowest_drawn_row(region)
            assert magnified > bent + 10, (magnified, bent)

        # twice the scale: twice the sag, from the values the page has
        with _posted(page):
            page.get_by_role("button", name="Magnify").click()
        _eventually(bends_further)
        assert fetched == ["mesh", "mesh-deformation"]

        def straight_again() -> None:
            assert _lowest_drawn_row(region) == straight

        with _posted(page):
            page.get_by_role("button", name="Straighten").click()
        _eventually(straight_again)
        assert fetched == ["mesh", "mesh-deformation"]


@define_view
class _BesideMeshMainView(_BentMeshMainView):
    edges: ButtonView = child(ButtonView, text="Edges before")
    surface: ButtonView = child(ButtonView, text="Surface before")
    rest: ButtonView = child(ButtonView, text="Scale of 0")
    clamped: ButtonView = child(ButtonView, text="Clamped end")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.edges.clicked.connect(self._show_edges)
        self.surface.clicked.connect(self._show_surface)
        self.rest.clicked.connect(self._rest)
        self.clamped.clicked.connect(self._show_clamped)

    def _show_edges(self) -> None:
        self.mesh.undeformed = UndeformedEdges()

    def _show_surface(self) -> None:
        self.mesh.undeformed = UndeformedSurface(opacity=0.5)

    def _rest(self) -> None:
        self.mesh.deformation_scale = 0

    def _show_clamped(self) -> None:
        self.mesh.other_cells = OtherCells.HIDDEN
        self.mesh.shown_groups = ["fixed"]


def _beside_mesh_app() -> Starlette:
    """Get an app of a beam that bends, whose user shows it before too: the only grey drawn."""
    pytest.importorskip("numpy")  # the mesh extra's
    from tests.beam import beam  # noqa: PLC0415 (NumPy's)

    def build() -> _BesideMeshMainView:
        main_view = _BesideMeshMainView()
        main_view.mesh.mesh = beam(8)
        main_view.mesh.edges = False  # grey too
        return main_view

    return WebApplication(build_main_view=build).create_starlette_app()


def _blue_and_grey(region: Locator) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    """Get the column and the row of each pixel of the mesh's blue, and of each grey one."""
    image = pytest.importorskip("PIL.Image")
    pixels = image.open(io.BytesIO(region.locator("canvas").screenshot())).convert("RGB")
    blue: list[tuple[int, int]] = []
    grey: list[tuple[int, int]] = []
    for index, color in enumerate(pixels.getdata()):
        place = (index % pixels.width, index // pixels.width)
        if color[2] > color[0] + 60:
            blue.append(place)
        elif max(color) - min(color) < 12 and max(color) < 225:  # the background is lighter
            grey.append(place)
    return blue, grey


def _top_right(places: list[tuple[int, int]]) -> tuple[int, int]:
    return max(column for column, _row in places), min(row for _column, row in places)


def _shows_grey_beside(region: Locator, straight: tuple[int, int], least: float) -> None:
    """Check the bent beam and `least` grey pixels, up to the top right of the `straight` one."""
    blue, grey = _blue_and_grey(region)
    # the free end goes down and to the right: the grey one stays
    assert _top_right(blue)[0] > straight[0] + 10
    assert len(grey) > least
    assert _top_right(grey) == pytest.approx(straight, abs=3)


def _shows_grey_surface(region: Locator, straight: tuple[int, int]) -> None:
    """Check that grey fills the faces too, near the top right of the `straight` beam."""
    _shows_grey_beside(region, straight, 500)
    _blue, grey = _blue_and_grey(region)
    column, row = straight
    block = itertools.product(range(column - 30, column - 10), range(row + 8, row + 20))
    assert set(block) <= set(grey)


def test_the_mesh_before_its_deformation_shows_in_grey_where_it_was_without_a_fetch(
    browser: Browser,
) -> None:
    with (
        _serve(_beside_mesh_app()) as url,
        # high enough for the whole page: a scroll would put the app's bar over the canvas
        browser.new_context(base_url=url, viewport={"width": 1280, "height": 1200}) as context,
    ):
        page = context.new_page()
        fetched: list[str] = []

        def record(request: PageRequest) -> None:
            if request.method == "GET" and "/widget/" in request.url:
                fetched.append(request.url.split("?")[0].rsplit("/", 1)[1])

        page.on("request", record)
        page.goto("/")
        region = page.get_by_role("region", name="Bent beam")
        expect(region).to_have_attribute("aria-busy", "false")

        def click(name: str) -> None:
            with _posted(page):
                page.get_by_role("button", name=name).click()

        def drawn() -> None:
            assert _lowest_drawn_row(region) > 0

        _eventually(drawn)
        blue, grey = _blue_and_grey(region)
        straight = _top_right(blue)
        few = len(grey)  # a few pixels where the dark face below ends
        assert few < 20
        click("Edges before")
        click("Deform")
        _eventually(functools.partial(_shows_grey_beside, region, straight, 500))
        click("Magnify")
        _eventually(functools.partial(_shows_grey_beside, region, straight, 500))

        def shows_the_mesh_alone() -> None:
            blue, grey = _blue_and_grey(region)
            assert _top_right(blue) == straight
            assert len(grey) == few

        click("Scale of 0")  # where the edges before would show on the mesh
        _eventually(shows_the_mesh_alone)
        click("Magnify")
        click("Surface before")
        _eventually(functools.partial(_shows_grey_surface, region, straight))
        click("Straighten")
        _eventually(shows_the_mesh_alone)
        assert fetched == ["mesh", "mesh-deformation"]
        # another geometry, of the group's cells: the grey of the free end goes
        click("Deform")
        _eventually(functools.partial(_shows_grey_beside, region, straight, 500))
        click("Clamped end")

        def shows_the_clamped_end() -> None:
            blue, grey = _blue_and_grey(region)
            assert blue
            assert max(blue + grey)[0] < straight[0] - 50

        _eventually(shows_the_clamped_end)


def test_a_fitted_mesh_stays_whole_and_centered_as_its_deformation_grows(
    browser: Browser,
) -> None:
    app = _bent_mesh_app(CameraPreset.FRONT)
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        region = page.get_by_role("region", name="Bent beam")
        expect(region).to_have_attribute("aria-busy", "false")
        canvas = region.locator("canvas")

        def fills_the_height() -> None:
            # the bent beam is higher than wide for the canvas: 90% of the height, in its middle
            size = canvas.bounding_box()
            assert size is not None
            _left, top, _right, bottom = _drawn_box(canvas)
            expected = (0.05 * size["height"], 0.95 * size["height"])
            assert (top, bottom) == pytest.approx(expected, abs=3)

        for button in ("Deform", "Magnify"):
            with _posted(page):
                page.get_by_role("button", name=button).click()
            _eventually(fills_the_height)


def test_a_swap_during_the_user_s_move_keeps_the_move_that_the_page_then_posts(
    browser: Browser,
) -> None:
    with _serve(_held_mesh_app()) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.clock.install()
        page.goto("/")
        region = page.get_by_role("region", name="Held beam")
        expect(region).to_have_attribute("aria-busy", "false")
        _pause_clock(page)
        region.focus()
        fitted = region.locator("canvas").screenshot()
        region.press("+")
        moved = region.locator("canvas").screenshot()
        assert moved != fitted
        # a swap of the view, its camera the server's, before the move is posted
        with _posted(page):
            page.get_by_role("button", name="Describe the mesh").click()
        expect(page.get_by_text("A beam described again")).to_be_attached()
        assert region.locator("canvas").screenshot() == moved
        with _posted(page):
            page.clock.run_for(1000)  # past the pause after a move
        expect(page.get_by_text(re.compile("^Moved to"))).to_be_visible()
        assert region.locator("canvas").screenshot() == moved


@pytest.fixture
def page(browser: Browser, base_url: str) -> Iterator[Page]:
    """Open a page in a fresh context: its own cookies, so its own session."""
    context = browser.new_context(base_url=base_url)
    page = context.new_page()
    yield page
    context.close()


@pytest.fixture
def choices_page(browser: Browser, choices_base_url: str) -> Iterator[Page]:
    """Open the choices app like `page`, in a session of its own."""
    context = browser.new_context(base_url=choices_base_url)
    page = context.new_page()
    yield page
    context.close()


@pytest.fixture
def pipe_page(browser: Browser, pipe_base_url: str) -> Iterator[Page]:
    """Open the pipe form like `page`, in a session of its own."""
    context = browser.new_context(base_url=pipe_base_url)
    page = context.new_page()
    yield page
    context.close()


@pytest.fixture
def pages_page(browser: Browser, pages_base_url: str) -> Iterator[Page]:
    """Open the app with two pages like `page`, in a session of its own."""
    context = browser.new_context(base_url=pages_base_url)
    page = context.new_page()
    yield page
    context.close()


@pytest.fixture
def dialogs_page(browser: Browser, dialogs_base_url: str) -> Iterator[Page]:
    """Open the app asking to confirm an edit like `page`, in a session of its own."""
    context = browser.new_context(base_url=dialogs_base_url)
    page = context.new_page()
    yield page
    context.close()


@pytest.fixture
def horizontal_page(browser: Browser, horizontal_base_url: str) -> Iterator[Page]:
    """Open the app with tables side by side like `page`, in a session of its own."""
    context = browser.new_context(base_url=horizontal_base_url)
    page = context.new_page()
    yield page
    context.close()


@pytest.fixture
def fill_page(browser: Browser, fill_base_url: str) -> Iterator[Page]:
    """Open the app whose views fill the window like `page`, in a session of its own."""
    context = browser.new_context(base_url=fill_base_url)
    page = context.new_page()
    yield page
    context.close()


@pytest.fixture
def rooms_page(browser: Browser, rooms_base_url: str) -> Iterator[Page]:
    """Open the app with a sorted, filtered table like `page`, in a session of its own."""
    context = browser.new_context(base_url=rooms_base_url)
    page = context.new_page()
    yield page
    context.close()


@pytest.fixture
def places_page(browser: Browser, places_base_url: str) -> Iterator[Page]:
    """Open the app with an editable table like `page`, in a session of its own."""
    context = browser.new_context(base_url=places_base_url)
    page = context.new_page()
    yield page
    context.close()


@pytest.fixture
def variables_page(browser: Browser, variables_base_url: str) -> Iterator[Page]:
    """Open the app with a table of cell widgets like `page`, in a session of its own."""
    context = browser.new_context(base_url=variables_base_url)
    page = context.new_page()
    yield page
    context.close()


@pytest.fixture
def buttons_page(browser: Browser, buttons_base_url: str) -> Iterator[Page]:
    """Open the app with rows of buttons like `page`, in a session of its own."""
    context = browser.new_context(base_url=buttons_base_url)
    page = context.new_page()
    yield page
    context.close()


@pytest.fixture(scope="module")
def aligned_base_url() -> Iterator[str]:
    """Serve an app with rows of a text beside a taller button, for the whole module."""
    with _serve(WebApplication(build_main_view=AlignedMainView).create_starlette_app()) as url:
        yield url


@pytest.fixture
def aligned_page(browser: Browser, aligned_base_url: str) -> Iterator[Page]:
    """Open the app with aligned rows like `page`, in a session of its own."""
    context = browser.new_context(base_url=aligned_base_url)
    page = context.new_page()
    yield page
    context.close()


@pytest.fixture(scope="module")
def menu_button_base_url() -> Iterator[str]:
    """Serve an app with a menu button beside a button, for the whole module."""
    app = WebApplication(build_main_view=MenuButtonMainView).create_starlette_app()
    with _serve(app) as url:
        yield url


@pytest.fixture
def menu_button_page(browser: Browser, menu_button_base_url: str) -> Iterator[Page]:
    """Open the app with a menu button like `page`, in a session of its own."""
    context = browser.new_context(base_url=menu_button_base_url)
    page = context.new_page()
    yield page
    context.close()


@pytest.fixture(scope="module")
def many_buttons_base_url() -> Iterator[str]:
    """Serve an app with rows of more buttons than its page holds, for the whole module."""
    app = WebApplication(build_main_view=ManyButtonsMainView).create_starlette_app()
    with _serve(app) as url:
        yield url


@pytest.fixture
def many_buttons_page(browser: Browser, many_buttons_base_url: str) -> Iterator[Page]:
    """Open the app with rows of many buttons like `page`, in a session of its own."""
    context = browser.new_context(base_url=many_buttons_base_url)
    page = context.new_page()
    yield page
    context.close()


@pytest.fixture
def wide_page(browser: Browser, wide_page_base_url: str) -> Iterator[Page]:
    """Open the app with a wide page like `page`, in a session of its own."""
    context = browser.new_context(base_url=wide_page_base_url)
    page = context.new_page()
    yield page
    context.close()


@pytest.fixture
def vertical_page(browser: Browser, vertical_base_url: str) -> Iterator[Page]:
    """Open the app with a table above its button like `page`, in a session of its own."""
    context = browser.new_context(base_url=vertical_base_url)
    page = context.new_page()
    yield page
    context.close()


@pytest.fixture
def grid_page(browser: Browser, grid_base_url: str) -> Iterator[Page]:
    """Open the app with views in a grid like `page`, in a session of its own."""
    context = browser.new_context(base_url=grid_base_url)
    page = context.new_page()
    yield page
    context.close()


@pytest.fixture
def chart_page(browser: Browser, chart_base_url: str) -> Iterator[Page]:
    """Open the pipe chart example like `page`, in a session of its own."""
    context = browser.new_context(base_url=chart_base_url)
    page = context.new_page()
    yield page
    context.close()


@pytest.fixture
def tab_sessions_page(browser: Browser, tab_sessions_base_url: str) -> Iterator[Page]:
    """Open the pipe chart example with a session per tab, in a browser of its own."""
    context = browser.new_context(base_url=tab_sessions_base_url)
    page = context.new_page()
    yield page
    context.close()


@pytest.fixture
def chart_pages_page(browser: Browser, chart_pages_base_url: str) -> Iterator[Page]:
    """Open the app with a chart on its second page like `page`, in a session of its own."""
    context = browser.new_context(base_url=chart_pages_base_url)
    page = context.new_page()
    yield page
    context.close()


@pytest.fixture
def heatmaps_page(browser: Browser, heatmaps_base_url: str) -> Iterator[Page]:
    """Open the heatmaps like `page`, in a session of its own."""
    context = browser.new_context(base_url=heatmaps_base_url)
    page = context.new_page()
    yield page
    context.close()


def _posted(page: Page) -> contextlib.AbstractContextManager[object]:
    """Wait for the page's next widget POST to be answered.

    Not the permission of notifications that the page reports by itself, as it loads.
    """
    return page.expect_response(_answers_a_widget_post)


def _answers_a_widget_post(response: PageResponse) -> bool:
    return (
        response.request.method == "POST"
        and "/_composeui/widget/" in response.url
        and not _reports_permission(response.request)
    )


def _reported(page: Page) -> contextlib.AbstractContextManager[object]:
    """Wait for the page's next report of the permission of notifications to be answered."""
    return page.expect_response(lambda response: _reports_permission(response.request))


def _reports_permission(request: PageRequest) -> bool:
    return request.method == "POST" and "event=permission" in (request.post_data or "")


def _intercept_file_choosers(page: Page) -> None:
    """Have Playwright catch the page's file pickers from now on, before one opens.

    `expect_file_chooser` asks for them without waiting for the browser's answer: a picker
    opened right after would be the browser's own, never reported.
    """
    page.on("filechooser", lambda _chooser: None)


def _passes(check: Callable[[], None]) -> bool:
    try:
        check()
    except AssertionError:
        return False
    return True


def _eventually(check: Callable[[], None]) -> None:
    """Run `check` until it passes, as `expect` does: e.g. a canvas once redrawn."""
    deadline = time.monotonic() + 5
    while not _passes(check):
        if time.monotonic() > deadline:
            check()  # its own error, telling what failed
        time.sleep(0.1)


def _moved_map(page: Page, region: Locator) -> None:
    """Move the map with its button, until the page draws it at its new center."""
    with _posted(page):
        page.get_by_role("button", name="Move map").click()
    # a click reads its point on the map as drawn: Paris, once the answer is swapped in
    expect(region).to_have_attribute("data-map", re.compile(r'"latitude":48\.8'))


def test_typing_keeps_the_caret_where_the_user_put_it(page: Page) -> None:
    page.goto("/")
    name = page.get_by_label("Name")
    with _posted(page):
        name.press_sequentially("Alce")
    name.press("ArrowLeft")
    name.press("ArrowLeft")
    with _posted(page):
        name.press("i")
    # the response updated the page (the greeting) but left the field alone
    expect(page.locator("footer")).to_have_text("Hello, Alice!")
    expect(name).to_have_value("Alice")
    expect(name).to_be_focused()
    expect(name).to_have_js_property("selectionStart", 3)


def test_alt_shift_runs_a_menu_shortcut(page: Page) -> None:
    page.goto("/")
    name = page.get_by_label("Name")
    with _posted(page):
        name.press_sequentially("Alice")
    # New is Ctrl+N on the desktop: browsers keep that one, so it's Alt+Shift+N here
    with _posted(page):
        page.keyboard.press("Alt+Shift+KeyN")
    # the name typed is unsaved: New asks first
    with _posted(page):
        page.get_by_role("button", name="Discard").click()
    expect(name).to_have_value("")


@pytest.mark.parametrize(
    "keys",
    [
        pytest.param([("A", "KeyQ")], id="letter-on-azerty"),
        pytest.param([("a", "KeyQ")], id="letter-with-caps-lock"),
        # Clear, Ctrl+L, stays out of it
        pytest.param([("W", "KeyL"), ("A", "KeyQ")], id="no-action-for-the-letter"),
        pytest.param([("\u00c5", "KeyA")], id="position-with-option-on-macos"),
    ],
)
def test_a_shortcut_follows_the_letter_typed_else_the_position_of_the_key(
    browser: Browser, keys: list[tuple[str, str]]
) -> None:
    app = WebApplication(build_main_view=MeasuresMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        table = page.get_by_role("table")
        expect(table).to_have_attribute("aria-rowcount", "10001")

        # Playwright's own keyboard has a US layout only
        alt_shift = 9
        keyboard = context.new_cdp_session(page)
        for typed, position in keys:
            keyboard.send(
                "Input.dispatchKeyEvent",
                {"type": "rawKeyDown", "key": typed, "code": position, "modifiers": alt_shift},
            )

        expect(table).to_have_attribute("aria-rowcount", "10501")  # Add rows, Ctrl+A


def test_a_menu_button_opens_by_click_or_key_and_closes_on_the_entry_picked(
    menu_button_page: Page,
) -> None:
    page = menu_button_page
    page.goto("/")
    more = page.get_by_role("button", name="More")
    reload = page.get_by_role("button", name="Reload")
    expect(reload).to_be_hidden()

    more.click()
    expect(reload).to_be_visible()
    with _posted(page):
        reload.click()

    expect(page.get_by_text("Reloaded")).to_be_visible()
    expect(reload).to_be_hidden()

    more.focus()
    expect(reload).to_be_visible()
    page.keyboard.press("Tab")
    page.keyboard.press("Tab")  # Preview, after Reload
    with _posted(page):
        page.keyboard.press("Enter")

    expect(page.get_by_text("Previewed")).to_be_visible()
    expect(reload).to_be_hidden()

    more.click()
    expect(reload).to_be_visible()
    page.keyboard.press("Escape")
    expect(reload).to_be_hidden()


def test_a_menu_button_at_a_row_s_end_opens_its_list_within_a_phone_s_window(
    menu_button_page: Page,
) -> None:
    page = menu_button_page
    width = 390
    page.set_viewport_size({"width": width, "height": 700})
    page.goto("/")

    page.get_by_role("button", name="More").click()

    reload = page.get_by_role("button", name="Reload")
    expect(reload).to_be_visible()
    box = reload.bounding_box()
    assert box is not None
    assert box["x"] >= 0
    assert box["x"] + box["width"] <= width
    assert page.evaluate("document.documentElement.scrollWidth") == width


def test_save_downloads_the_state_and_leaves_the_page(page: Page) -> None:
    page.goto("/")
    name = page.get_by_label("Name")
    with _posted(page):
        name.press_sequentially("Alice")

    # Save posts the page's form: the answer is a download, so the page stays
    with page.expect_download() as download_info:
        page.keyboard.press("Alt+Shift+KeyS")

    download = download_info.value
    assert download.suggested_filename.endswith(".hello")
    assert "Alice" in Path(download.path()).read_text()
    expect(name).to_have_value("Alice")


def test_open_over_unsaved_changes_asks_then_shows_the_study_opened(
    page: Page, tmp_path: Path
) -> None:
    _intercept_file_choosers(page)
    page.goto("/")
    name = page.get_by_label("Name")
    with _posted(page):
        name.press_sequentially("Alice")
    with page.expect_download() as download_info:
        page.keyboard.press("Alt+Shift+KeyS")
    saved = tmp_path / "alice.hello"
    download_info.value.save_as(saved)
    name.press("End")
    with _posted(page):
        name.press_sequentially(" and Bob")

    with page.expect_file_chooser() as chooser:
        page.keyboard.press("Alt+Shift+KeyO")
    # Open posts the study to /state, not to a widget: `_posted` would wait for another
    # post, such as the field's as it lost the focus, which may come before or not at all
    with page.expect_response(
        lambda response: (
            response.request.method == "POST" and response.url.endswith("/_composeui/state")
        )
    ):
        chooser.value.set_files(saved)
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text("The study has unsaved changes. Discard them?")
    expect(name).to_have_value("Alice and Bob")
    with _posted(page):
        dialog.get_by_role("button", name="Discard").click()

    expect(dialog).to_be_hidden()
    expect(name).to_have_value("Alice")
    # the greeting of the study replaced, cleared: a study holds no message
    expect(page.locator("footer")).to_have_text("")


def test_a_file_the_app_gives_downloads_once_and_the_page_stays(browser: Browser) -> None:
    app = WebApplication(build_main_view=ReportMainView).create_starlette_app()
    fetched: list[str] = []

    async def recording(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["path"].startswith("/_composeui/download/"):
            fetched.append(scope["path"])
        await app(scope, receive, send)

    with _serve(cast("Starlette", recording)) as url:
        context = browser.new_context(base_url=url)
        page = context.new_page()
        page.goto("/")
        export = page.get_by_role("button", name="Export", exact=True)
        downloads = []
        for _ in range(2):
            with page.expect_download() as download:
                export.click()
            downloads.append(download.value)
            # the fetched file's link stays in the page, which changes: never followed again
            with _posted(page):
                page.get_by_role("button", name="Note").click()
            expect(page.get_by_text("Noted.")).to_be_visible()

        # made in a job: the jobs poll names it
        with page.expect_download() as download:
            page.get_by_role("button", name="Export later").click()
        downloads.append(download.value)

        assert [download.suggested_filename for download in downloads] == [
            "report é.csv",
            "report é.csv",
            "later.csv",
        ]
        assert Path(downloads[0].path()).read_bytes() == b"a,b\n1,2\n"
        expect(export).to_be_visible()  # the page stays
        context.close()
    assert len(fetched) == len(set(fetched)) == 3


def test_a_url_the_app_opens_shows_in_a_new_tab_or_as_a_link_if_the_browser_refuses_it(
    browser: Browser,
) -> None:
    help_site = Starlette(routes=[StarletteRoute("/help", lambda _: HTMLResponse("<p>Help</p>"))])
    with _serve(help_site) as help_base:
        help_url = f"{help_base}/help?topic=runs&lang=en"

        class HelpApp(WebApplication[OpeningMainView]):
            @override
            def setup_session(self, main_view: OpeningMainView) -> None:
                main_view.help_url = help_url

        app = HelpApp(build_main_view=OpeningMainView).create_starlette_app()
        with _serve(app) as url, browser.new_context(base_url=url) as context:
            page = context.new_page()
            page.goto("/")
            with context.expect_page() as opened:
                page.get_by_role("button", name="Help").click()
            tab = opened.value
            tab.wait_for_url(help_url)
            expect(tab.get_by_text("Help")).to_be_visible()
            assert tab.evaluate("window.opener") is None  # its page can't reach the app's
            expect(page.get_by_role("link", name=help_url)).to_have_count(0)

            # a browser refuses a tab that no click opened, as after a job: the page then
            # shows the link, which a click opens
            refusing = context.new_page()
            refusing.add_init_script("window.open = function () { return null; };")
            refusing.goto("/")
            refusing.get_by_role("button", name="Help").click()
            link = refusing.get_by_role("link", name=help_url)
            expect(link).to_be_visible()
            with context.expect_page() as clicked:
                link.click()
            clicked.value.wait_for_url(help_url)
            expect(link).to_have_count(0)


def test_a_stream_downloads_as_it_s_written_and_one_cut_midway_fails(browser: Browser) -> None:
    cuts = [False, True]

    def write(sink: BinaryIO) -> None:
        is_cut = cuts.pop(0)
        sink.write(bytes(DOWNLOAD_CHUNK_SIZE))  # sent before the end
        if is_cut:
            msg = "source gone"
            raise ValueError(msg)
        sink.write(b"end")

    class StreamApp(WebApplication[ReportMainView]):
        @override
        def setup_session(self, main_view: ReportMainView) -> None:
            main_view.report = StreamContent(write)

    with _serve(StreamApp(build_main_view=ReportMainView).create_starlette_app()) as url:
        context = browser.new_context(base_url=url)
        page = context.new_page()
        page.goto("/")
        export = page.get_by_role("button", name="Export", exact=True)
        with page.expect_download() as whole:
            export.click()
        whole_file = Path(whole.value.path()).read_bytes()
        with page.expect_download() as cut:
            export.click()
        # the browser's download, not a short file that looks whole
        cut_failure = cut.value.failure()
        context.close()

    assert whole_file == bytes(DOWNLOAD_CHUNK_SIZE) + b"end"
    assert cut_failure is not None


def test_save_right_after_typing_saves_the_value_typed(page: Page) -> None:
    # the field's post, sent as Save takes the focus, held on its way to the server
    page.add_init_script(
        "const send = XMLHttpRequest.prototype.send;"
        "XMLHttpRequest.prototype.send = function (body) {"
        "  if (String(body).includes('Alice')) {"
        "    window.isDelayed = true;"
        "    setTimeout(() => send.call(this, body), 500);"
        "  } else {"
        "    send.call(this, body);"
        "  }"
        "};"
    )
    page.goto("/")

    page.get_by_label("Name").fill("Alice")
    with page.expect_download() as download_info:
        page.get_by_role("button", name="Save").click()

    assert page.evaluate("window.isDelayed")
    # saved after the field's post, which left first
    assert "Alice" in Path(download_info.value.path()).read_text()


def test_a_reload_server_s_page_reloads_on_its_session_once_the_server_restarts(
    browser: Browser, tmp_path: Path
) -> None:
    app = _BrowserHelloApp()
    key = secrets.token_urlsafe(32)

    def serve(port: int | None = None) -> contextlib.AbstractContextManager[str]:
        # a process of a `--reload` server
        return _serve(app.create_starlette_app(saved_sessions=tmp_path, secret_key=key), port)

    with serve() as base_url:
        context = browser.new_context(base_url=base_url)
        page = context.new_page()
        page.goto("/")
        page.get_by_label("Name").press_sequentially("Bob")
        # each key posts: the last one's answer, before the server stops
        expect(page.locator("footer")).to_have_text("Hello, Bob!")
    # stopped, e.g. for a change: the page's asks fail meanwhile, and are asked again
    with serve(urlsplit(base_url).port), page.expect_event("load"):
        pass  # the next process answers an ask: the page reloads by itself

    # the server's page, the session the previous process left
    expect(page.get_by_label("Name")).to_have_value("Bob")
    expect(page.locator("footer")).to_have_text("")  # a passing message: not kept
    context.close()


def test_a_page_of_a_restarted_server_reloads_once_another_tab_has_a_new_session(
    browser: Browser,
) -> None:
    with _serve(_BrowserHelloApp().create_starlette_app()) as base_url:
        context = browser.new_context(base_url=base_url)
        page = context.new_page()
        page.goto("/")
        page.get_by_label("Name").press_sequentially("Bob")
        # each key posts: the last one's answer, before the server stops
        expect(page.locator("footer")).to_have_text("Hello, Bob!")
    # restarted, e.g. for a change: its sessions are gone
    with _serve(_BrowserHelloApp().create_starlette_app(), urlsplit(base_url).port):
        other = context.new_page()
        other.goto("/")  # a new session, whose cookie the first tab now sends too
        with page.expect_event("load"):
            page.get_by_label("Name").press_sequentially("A")

        # the first tab shows the new session, rather than act on views it doesn't show
        expect(page.get_by_label("Name")).to_have_value("")
    context.close()


def test_a_page_whose_session_ended_says_in_a_dialog_once_reloaded_that_its_action_was_lost(
    browser: Browser,
) -> None:
    with _serve(_BrowserHelloApp().create_starlette_app()) as base_url:
        context = browser.new_context(base_url=base_url)
        page = context.new_page()
        page.goto("/")
    # restarted without a sessions folder: its sessions are gone
    with _serve(_BrowserHelloApp().create_starlette_app(), urlsplit(base_url).port):
        with page.expect_event("load"):
            page.get_by_label("Name").press_sequentially("B")  # the post that reloads
        notice = page.get_by_role("alertdialog", name="Your session ended")
        expect(notice).to_have_accessible_description("Your last action wasn't done: do it again.")
        expect(notice).to_have_js_property("open", value=True)
        assert notice.evaluate("dialog => dialog.matches(':modal')")
        expect(notice.get_by_role("button", name="Close")).to_be_focused()
        expect(page.get_by_label("Name")).to_have_value("")  # a new session, on its page

        notice.get_by_role("button", name="Close").click()
        expect(page.locator('[data-cui="reloaded"]')).to_have_count(0)
        page.reload()  # said once
        expect(page.get_by_label("Name")).to_be_visible()
        expect(page.locator('[data-cui="reloaded"]')).to_have_count(0)
    context.close()


class _DialogOpenApp(WebApplication[DialogsMainView]):
    """The dialogs app, each session showing its confirmation from the start."""

    def __init__(self) -> None:
        super().__init__(build_main_view=DialogsMainView)

    @override
    def setup_session(self, main_view: DialogsMainView) -> None:
        main_view.confirm_clear.open()


def test_the_dialog_of_a_lost_action_shows_above_an_app_s_dialog_and_leaves_it_open(
    browser: Browser,
) -> None:
    with _serve(WebApplication(build_main_view=DialogsMainView).create_starlette_app()) as url:
        context = browser.new_context(base_url=url)
        page = context.new_page()
        page.goto("/")
    # the new session, after the restart, opens its confirmation as the page loads
    with _serve(_DialogOpenApp().create_starlette_app(), urlsplit(url).port):
        with page.expect_event("load"):
            page.keyboard.press("Alt+Shift+KeyL")  # the Clear action's post
        notice = page.get_by_role("alertdialog", name="Your session ended")
        app_dialog = page.get_by_role("dialog", name="Clear the name")
        expect(notice.get_by_role("button", name="Close")).to_be_focused()
        expect(app_dialog).to_have_js_property("open", value=True)

        # Escape closes the notice alone, and posts nothing: the app's dialog lies under it
        page.keyboard.press("Escape")
        expect(page.locator('[data-cui="reloaded"]')).to_have_count(0)
        expect(app_dialog).to_have_js_property("open", value=True)
        # then the app's dialog takes its Escape, which posts its cancel
        with _posted(page):
            page.keyboard.press("Escape")
        expect(app_dialog).to_be_hidden()
    context.close()


def test_an_app_s_dialog_opened_above_the_dialog_of_a_lost_action_takes_its_own_escape(
    browser: Browser,
) -> None:
    with _serve(WebApplication(build_main_view=DialogsMainView).create_starlette_app()) as url:
        context = browser.new_context(base_url=url)
        page = context.new_page()
        page.goto("/")
    with _serve(
        WebApplication(build_main_view=DialogsMainView).create_starlette_app(),
        urlsplit(url).port,
    ):
        with page.expect_event("load"):
            page.keyboard.press("Alt+Shift+KeyL")  # the Clear action's post, lost
        notice = page.get_by_role("alertdialog", name="Your session ended")
        expect(notice.get_by_role("button", name="Close")).to_be_focused()
        # the app opens its dialog above the notice, e.g. from a shortcut or a job's result
        app_dialog = page.get_by_role("dialog", name="Clear the name")
        with _posted(page):
            page.keyboard.press("Alt+Shift+KeyL")
        expect(app_dialog).to_have_js_property("open", value=True)

        with _posted(page):
            page.keyboard.press("Escape")  # the app's dialog, on top, posts its cancel
        expect(app_dialog).to_be_hidden()
        expect(notice).to_be_visible()
        notice.get_by_role("button", name="Close").focus()
        page.keyboard.press("Escape")
        expect(page.locator('[data-cui="reloaded"]')).to_have_count(0)
    context.close()


def test_a_page_whose_poll_found_its_session_ended_says_so_without_a_lost_action(
    browser: Browser,
) -> None:
    with _serve(_BrowserHelloApp().create_starlette_app()) as base_url:
        context = browser.new_context(base_url=base_url)
        page = context.new_page()
        page.goto("/")
    with _serve(_BrowserHelloApp().create_starlette_app(), urlsplit(base_url).port):
        # a request that the user didn't make, such as the jobs' poller's
        with page.expect_event("load"):
            page.evaluate("htmx.ajax('GET', '/_composeui/jobs', {swap: 'none'})")

        expect(page.locator('[data-cui="reloaded"]').get_by_role("status")).to_have_text(
            re.compile("^Your session ended *Close$")
        )
        expect(page.get_by_role("alertdialog")).to_have_count(0)  # nothing lost: no dialog
    context.close()


def test_save_pressed_as_its_page_must_reload_says_that_the_study_wasn_t_saved(
    browser: Browser,
) -> None:
    with _serve(_BrowserHelloApp().create_starlette_app()) as base_url:
        context = browser.new_context(base_url=base_url)
        page = context.new_page()
        page.goto("/")
        page.get_by_label("Name").press_sequentially("Bob")  # changed, still focused
        expect(page.locator("footer")).to_have_text("Hello, Bob!")  # the last key's answer
    # restarted, e.g. for an upgrade: its sessions are gone
    with _serve(_BrowserHelloApp().create_starlette_app(), urlsplit(base_url).port):
        box = page.get_by_role("button", name="Save").bounding_box()
        assert box is not None
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        # set once the page's script had the answer of the field's next post
        page.evaluate(
            "() => { document.addEventListener('htmx:before:response',"
            " () => { window.cuiAnswered = true; }, {once: true}); }"
        )
        # pressing Save takes the focus from the field, whose post answers with a reload
        with page.expect_response(
            lambda response: (
                "/_composeui/widget/" in response.url and not _reports_permission(response.request)
            )
        ) as blur:
            page.mouse.down()
        page.wait_for_function("() => window.cuiAnswered")  # the page wasn't reloaded
        with page.expect_navigation():
            page.mouse.up()  # the click, which posts Save

        assert blur.value.headers["hx-refresh"] == "true"
        # never the app's page, which would look as if the study was saved
        expect(page.get_by_role("heading")).to_have_text("Your session ended")
        # the reload that Save put off kept no reason: the app's page says nothing more
        page.get_by_role("link", name="Back to the app").click()
        expect(page.get_by_label("Name")).to_be_visible()
        expect(page.locator('[data-cui="reloaded"]')).to_have_count(0)
    context.close()


def test_a_page_whose_save_downloaded_its_study_reloads_when_its_server_restarts(
    browser: Browser, tmp_path: Path
) -> None:
    with _serve(_BrowserHelloApp().create_starlette_app(saved_sessions=tmp_path)) as base_url:
        context = browser.new_context(base_url=base_url)
        page = context.new_page()
        page.goto("/")
        with page.expect_download():
            page.get_by_role("button", name="Save").click()
    # restarted, e.g. a `--reload` server after a change of the code
    with (
        _serve(
            _BrowserHelloApp().create_starlette_app(saved_sessions=tmp_path),
            urlsplit(base_url).port,
        ),
        page.expect_event("load"),
    ):
        # the reload poller's answer, with no key or click after Save: the page left in
        # place by its download no longer waits for Save's answer
        pass
    context.close()


def test_a_study_opened_while_save_is_pressed_shows_at_once_without_a_reload(
    page: Page,
) -> None:
    page.goto("/")  # no unsaved changes: Open doesn't ask to discard them
    page.evaluate("window.cuiKept = true")  # gone with the page, if it reloads
    study = json.dumps({"form": {"name": {"text": "Zoe"}}}).encode()
    box = page.get_by_role("button", name="Save").bounding_box()
    assert box is not None
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()

    # e.g. a large file, whose upload ends as the user presses Save: the answer swaps the
    # study's views, which no reload put off while Save is pressed would show
    page.get_by_label("Open").set_input_files(
        {"name": "zoe.hello", "mimeType": "application/json", "buffer": study}
    )

    expect(page.get_by_label("Name")).to_have_value("Zoe")
    assert page.evaluate("window.cuiKept") is True
    page.mouse.up()


def test_only_a_page_of_another_version_reloads_where_its_address_is_gone(page: Page) -> None:
    gone = "/_composeui/gone"
    page.goto("/")
    page.evaluate("window.cuiKept = true")  # gone with the page, if it reloads

    # this version's requests name it: a 404 of its own stays one, never a reload in a loop
    with page.expect_response(lambda response: response.url.endswith(gone)) as htmx_answer:
        page.evaluate("gone => htmx.ajax('POST', gone, {swap: 'none'})", gone)
    fetched = page.evaluate("gone => window.ComposeUI.fetch(gone).then(r => r.status)", gone)

    assert htmx_answer.value.status == 404
    assert fetched == 404
    assert page.evaluate("window.cuiKept") is True
    # a page of an older version, as after an upgrade: its scripts' fetches reload it too
    page.evaluate("document.body.dataset.version = 'older'")
    with page.expect_event("load"):
        page.evaluate("gone => window.ComposeUI.fetch(gone).catch(() => null)", gone)
    expect(page.locator("body")).to_have_attribute("data-version", PAGE_VERSION)


def test_a_form_posted_from_another_port_is_refused(page: Page, base_url: str) -> None:
    """Same site (the cookie goes along), not same origin: the server refuses it."""
    page.goto("/")
    post_url = f"{base_url}{page.get_by_label('Name').get_attribute('hx-post')}"
    parts = urlsplit(base_url)
    other = f"http://{parts.hostname}:{(parts.port or 80) + 1}/"
    # a page that only exists in the browser, on another port of the same host
    attack = (
        f'<form method="post" action="{post_url}">'
        '<input name="event" value="input"><input name="value" value="Mallory"></form>'
        "<script>document.forms[0].submit()</script>"
    )
    page.route(other, lambda route: route.fulfill(content_type="text/html", body=attack))

    with page.expect_response(post_url) as response_info:
        page.goto(other)

    assert response_info.value.status == 403
    page.goto(base_url)
    expect(page.get_by_label("Name")).to_have_value("")


def test_another_site_cannot_show_the_app_in_a_frame(page: Page, base_url: str) -> None:
    def framing(_request: Request) -> HTMLResponse:
        return HTMLResponse(f'<iframe src="{base_url}/"></iframe>')

    # a real server: Chromium blocks a frame of a local address in a page without one
    with _serve(Starlette(routes=[StarletteRoute("/", framing)])) as other:
        with page.expect_response(f"{base_url}/") as response_info:
            page.goto(other)

        assert response_info.value.status == 200  # sent, but not shown
        # the browser shows its own error page in the frame, not the app
        (frame,) = page.main_frame.child_frames
        expect(frame.locator("#app")).to_have_count(0)


def test_a_field_is_invalid_exactly_while_its_log_shows_an_error(page: Page) -> None:
    page.goto("/")
    name = page.get_by_label("Name")
    expect(name).to_have_attribute("aria-invalid", "true")  # "A name is mandatory"
    with _posted(page):
        name.press_sequentially("A")
    expect(name).not_to_have_attribute("aria-invalid", "true")
    with _posted(page):
        name.press("Backspace")
    expect(name).to_have_attribute("aria-invalid", "true")


def test_the_help_button_opens_the_help_beside_it_by_click_or_keyboard(page: Page) -> None:
    page.goto("/")
    name = page.get_by_label("Name")
    button = page.get_by_role("button", name="Help")
    help_text = page.get_by_text(_NAME_HELP)
    expect(help_text).to_be_hidden()
    # closed, it still describes the field, before its message
    expect(name).to_have_accessible_description(f"{_NAME_HELP} A name is mandatory")

    button.click()

    expect(help_text).to_be_visible()
    button_box, help_box = button.bounding_box(), help_text.bounding_box()
    assert button_box is not None
    assert help_box is not None
    # right beside it, on its right while there is room, never over it
    assert button_box["x"] + button_box["width"] <= help_box["x"]
    assert help_box["x"] < button_box["x"] + 3 * button_box["width"]
    assert help_box["y"] < button_box["y"] + button_box["height"] / 2
    assert button_box["y"] + button_box["height"] / 2 < help_box["y"] + help_box["height"]
    page.keyboard.press("Escape")
    expect(help_text).to_be_hidden()
    name.focus()
    page.keyboard.press("Shift+Tab")  # the button is just before the field
    expect(button).to_be_focused()
    page.keyboard.press("Enter")
    expect(help_text).to_be_visible()


def test_the_page_needs_nothing_from_another_host(page: Page, base_url: str) -> None:
    app_host = urlsplit(base_url).netloc
    elsewhere: list[str] = []

    def block_other_hosts(route: Route) -> None:
        if urlsplit(route.request.url).netloc == app_host:
            route.continue_()
        else:
            elsewhere.append(route.request.url)
            route.abort()

    page.route("**/*", block_other_hosts)
    page.goto("/")
    page.wait_for_load_state("networkidle")

    assert elsewhere == []
    assert page.evaluate("typeof htmx") == "object"
    # styled by the app's own stylesheet: the body has daisyUI's background, not none
    background = page.evaluate("getComputedStyle(document.body).backgroundColor")
    assert background not in ("", "rgba(0, 0, 0, 0)", "transparent")


class _ClearingHelloApp(_BrowserHelloApp):
    message_timeout = _MESSAGE_TIMEOUT


#: what the test sees of the browser's notifications, whether the tab is in front, and the
#: user's answer when the browser asks: headless Chromium has every tab in front, shows no
#: notification, and asks no one
_SEEN_NOTIFICATIONS = """
window.cuiTest = {inFront: true, permission: "default", notifications: []};
document.hasFocus = function () { return window.cuiTest.inFront; };
window.Notification = class extends window.Notification {
  static get permission() { return window.cuiTest.permission; }
  static requestPermission() {
    window.cuiTest.permission = "granted";
    return Promise.resolve(window.cuiTest.permission);
  }
  constructor(title, options) {
    super(title, options);
    window.cuiTest.notifications.push([title, options.body]);
  }
};
"""


@pytest.fixture
def runs_page(browser: Browser, runs_base_url: str) -> Iterator[Page]:
    """Open the runs app like `page`, its notifications seen (`_SEEN_NOTIFICATIONS`)."""
    context = browser.new_context(base_url=runs_base_url, permissions=["notifications"])
    context.add_init_script(_SEEN_NOTIFICATIONS)
    page = context.new_page()
    yield page
    context.close()


def test_the_browser_shows_a_system_notification_once_allowed_while_the_tab_is_behind(
    runs_page: Page,
) -> None:
    page = runs_page
    with _reported(page):
        page.goto("/")
    expect(page.get_by_text("ask", exact=True)).to_be_visible()
    with _posted(page), _reported(page):  # the click's, then the answer's
        page.get_by_role("button", name="Allow notifications").click()
    expect(page.get_by_text("granted", exact=True)).to_be_visible()

    with _posted(page):
        page.get_by_role("button", name="Run").click()  # in front: the bar shows it
    expect(page.get_by_role("status").filter(has_text="Run 1 ended")).to_be_visible()
    assert page.evaluate("window.cuiTest.notifications") == []
    page.evaluate("window.cuiTest.inFront = false")
    with _posted(page):
        page.get_by_role("button", name="Run").click()  # e.g. a job's answer, as it ends
    page.wait_for_function("window.cuiTest.notifications.length > 0")

    assert page.evaluate("window.cuiTest.notifications") == [["Runs", "Run 1 ended"]]


def test_status_bar_zones_share_the_bar_s_line_and_wrap_under_the_message_on_a_phone(
    browser: Browser,
) -> None:
    """The stylesheet alone places them: the bar is docked by itself without zones."""

    def build() -> ZonesMainView:
        view = ZonesMainView()
        view.status_bar.timeout = 0
        view.save.clicked.connect(lambda: view.status_bar.show_message("Saved the study"))
        view.run.clicked.connect(lambda: setattr(view.status_bar, "is_visible", False))
        return view

    app = WebApplication(build_main_view=build).create_starlette_app()
    # without the fade of a message, which moves it as it is measured
    with (
        _serve(app) as url,
        browser.new_context(base_url=url, reduced_motion="reduce") as context,
    ):
        page = context.new_page()
        page.goto("/")
        main = page.locator("main")
        main.get_by_role("button", name="Save").click()
        message, state = page.locator("footer"), page.get_by_text("Ready")
        expect(message).to_have_text("Saved the study")

        def boxes() -> tuple[FloatRect, FloatRect]:
            first, second = message.bounding_box(), state.bounding_box()
            assert first is not None
            assert second is not None
            return first, second

        bar, zone = boxes()
        assert zone["x"] >= bar["x"] + bar["width"]
        assert bar["y"] <= zone["y"] + zone["height"] / 2 <= bar["y"] + bar["height"]

        page.set_viewport_size({"width": 390, "height": 700})
        bar, zone = boxes()
        assert zone["y"] >= bar["y"] + bar["height"]

        main.get_by_role("button", name="Run").click()
        expect(state).to_be_hidden()  # with its bar


def test_the_status_bar_clears_itself_once_its_message_times_out(browser: Browser) -> None:
    app = _ClearingHelloApp().create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        status_bar = page.locator("footer")
        with page.expect_response(
            lambda response: (
                response.request.method == "POST"
                and "/_composeui/widget/" in response.url
                and not _reports_permission(response.request)
            )
        ) as posted:
            page.get_by_label("Name").press_sequentially("Alice")
        # in the answer: the page can clear it before a slow runner looks at it
        assert "Hello, A" in posted.value.text()
        # nothing else is sent: the bar asks for its own state once the message has expired
        expect(status_bar).to_have_text("", timeout=(_MESSAGE_TIMEOUT + 5) * 1000)


def test_log_out_in_the_user_menu_goes_to_the_login_proxy_s_address(browser: Browser) -> None:
    settings = WebSettings(user_header="Remote-User", logout_url="/signed-out")
    app = WebApplication(build_main_view=HelloMainView, settings=settings)
    with (
        _serve(app.create_starlette_app()) as url,
        # as a login proxy names the user on each request
        browser.new_context(base_url=url, extra_http_headers={"Remote-User": "ada"}) as context,
    ):
        page = context.new_page()
        page.goto("/")
        page.get_by_role("button", name="ada").click()
        page.get_by_role("button", name="Log out").click()

        expect(page).to_have_url(f"{url}/signed-out")


@define_view
class _LeavingMainView(MainView):
    leave: ButtonView = child(ButtonView, text="Leave")
    quit: ButtonView = child(ButtonView, text="Quit")
    rename: ButtonView = child(ButtonView, text="Rename")
    name: InputView = child(InputView, placeholder="Name")
    sign_out: ButtonView = child(ButtonView, text="Sign out")
    places: TableView = child(TableView, headers=["Place"], rows=[["Lake"]], filterable_columns=[0])

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.leave.clicked.connect(self._leave)
        self.sign_out.clicked.connect(self.log_out)
        self.quit.clicked.connect(self.close)
        self.rename.clicked.connect(self._rename)

    def _rename(self) -> None:
        self.leave.text = "Go away"
        self.status_bar.timeout = 11
        self.status_bar.show_message("Renamed")

    def _leave(self) -> None:
        self.log_out()
        self.close()


@contextlib.contextmanager
def _leaving_page(browser: Browser) -> Generator[Page, None, None]:
    """Open the page of an app whose user can log out."""
    settings = WebSettings(user_header="Remote-User", logout_url="/signed-out")
    app = WebApplication(build_main_view=_LeavingMainView, settings=settings)
    with (
        _serve(app.create_starlette_app()) as url,
        browser.new_context(base_url=url, extra_http_headers={"Remote-User": "ada"}) as context,
    ):
        yield _clocked_page(context)


def test_a_page_logs_out_without_waiting_for_an_earlier_answer(browser: Browser) -> None:
    with _leaving_page(browser) as page:
        page.route("**/signed-out", lambda route: route.fulfill(body="Signed out"))
        name = page.get_by_role("textbox")
        held = _hold_the_first(page)
        name.fill("Ada")
        name.press("Tab")
        _wait_for_held(page, held, 1)
        _pause_clock(page)  # the page's wait for a late answer never ends

        page.get_by_role("button", name="Sign out").click()

        expect(page.get_by_text("Signed out")).to_be_visible()


def test_a_page_that_logs_out_goes_there_once(browser: Browser) -> None:
    """The session goes on, and answers the page while the next one is slow to come."""
    with _leaving_page(browser) as page:
        waiting: list[Route] = []

        def hold(route: Route) -> None:
            waiting.append(route)

        page.route("**/signed-out", hold)
        with page.expect_request("**/signed-out"):
            # else the click can wait for the next page, which the test holds
            page.get_by_role("button", name="Sign out").click(no_wait_after=True)

        # by the keyboard: a locator would wait for the next page
        page.keyboard.press("Shift+Tab")
        for key in "Ada":
            with page.expect_response(_answers_a_widget_post):
                page.keyboard.type(key)
        assert len(waiting) == 1


def test_a_log_out_that_comes_after_the_page_asked_for_it_again_sends_it_once(
    browser: Browser,
) -> None:
    with _leaving_page(browser) as page:
        waiting: list[Route] = []

        def hold(route: Route) -> None:
            waiting.append(route)

        page.route("**/signed-out", hold)
        held = _hold_the_first(page)
        page.get_by_role("button", name="Sign out").click()
        _wait_for_held(page, held, 1)
        _pause_clock(page)
        with _received(page):
            page.get_by_role("textbox").fill("Ada")
            page.clock.run_for(1000)
        with page.expect_request("**/signed-out"):
            page.clock.run_for(5000)

        # Chromium runs no command on a page that leaves, whose scripts go on
        ((route, answer),) = held
        with page.expect_event("requestfinished", lambda request: request == route.request):
            route.fulfill(response=answer)
        with page.expect_response(_answers_a_widget_post):
            page.keyboard.press("Tab")  # the field's post: its answer follows the late one
        assert len(waiting) == 1


def test_a_field_changed_while_the_page_leaves_stops_no_log_out(browser: Browser) -> None:
    settings = WebSettings(user_header="Remote-User", logout_url="/signed-out")
    app = WebApplication(build_main_view=_LeavingMainView, settings=settings)
    with (
        _serve(app.create_starlette_app()) as url,
        browser.new_context(base_url=url, extra_http_headers={"Remote-User": "ada"}) as context,
    ):
        page = context.new_page()
        waiting: list[Route] = []

        def hold(route: Route) -> None:  # the next page is slow to come
            waiting.append(route)

        page.route("**/signed-out", hold)
        page.goto("/")
        with page.expect_request("**/signed-out"):
            # else the click can wait for the next page, which the test holds
            page.get_by_role("button", name="Leave").click(no_wait_after=True)

        _type_as_the_page_leaves(page, tabs=3)
        assert len(waiting) == 1  # asked for once
        waiting[0].fulfill(body="Signed out")

        expect(page).to_have_url(f"{url}/signed-out")
        expect(page.get_by_text("Signed out")).to_be_visible()


def _type_as_the_page_leaves(page: Page, tabs: int = 0) -> None:
    """Type in the field that many tabs after the focus, by the keyboard.

    A locator would wait for the next page. Each key leaves once the page took the answer to the
    one before, so it took all those that came before the last key's.
    """
    for _ in range(tabs):
        page.keyboard.press("Tab")
    for key in "Ada":
        with page.expect_response(_answers_a_widget_post):
            page.keyboard.type(key)


def test_a_page_whose_exit_s_answer_is_lost_goes_to_a_new_session_by_itself(
    browser: Browser,
) -> None:
    with _leaving_page(browser) as page:
        name = page.get_by_placeholder("Name")
        with _posted(page):
            name.fill("Ada")
        with _posted(page):  # the end of the edit, whose answer isn't the one to lose
            name.press("Tab")
        _pause_clock(page)
        _lose_the_next_answer(page)
        with page.expect_event("requestfailed"):
            page.get_by_role("button", name="Quit").click()
        page.clock.run_for(2000)  # the page asks by itself

        expect(name).to_have_value("")
        expect(page.locator('[data-cui="reloaded"]')).to_have_count(0)  # the user asked for it


def test_a_page_whose_exit_s_answer_is_lost_leaves_by_a_field_inside_a_form(
    browser: Browser,
) -> None:
    """Both ask the server: the form doesn't take the answer to its field for another one."""
    with _leaving_page(browser) as page:
        with _received(page):
            page.get_by_role("button", name="+ Filter", exact=True).click()
        field = page.get_by_role("search").get_by_role("textbox").last
        field.fill("/(/")
        with _received(page):  # refused: the form stays
            page.get_by_role("button", name="Add", exact=True).click()
        _pause_clock(page)
        _lose_the_next_answer(page)
        with page.expect_event("requestfailed"):
            page.get_by_role("button", name="Quit").click()

        field.press("Escape")

        expect(field).to_have_count(0)
        expect(page.get_by_role("button", name="+ Filter", exact=True)).to_be_visible()


@pytest.mark.parametrize("is_replaced", [True, False], ids=["replaced", "late"])
def test_a_log_out_answered_out_of_order_asks_for_the_next_page_once(
    browser: Browser, *, is_replaced: bool
) -> None:
    """Its answer comes to a button that another answer replaced, or after a later request's."""
    with _leaving_page(browser) as page:
        asked: list[Route] = []
        held: list[tuple[Route, APIResponse]] = []

        def hold(route: Route) -> None:
            asked.append(route)

        def hold_answer(route: Route) -> None:
            held.append((route, route.fetch()))

        page.route("**/signed-out", hold)
        page.route("**/_composeui/widget/**", hold_answer, times=2 if is_replaced else 1)
        name = page.get_by_placeholder("Name")
        if is_replaced:
            page.get_by_role("button", name="Rename").click()
            _wait_for_held(page, held, 1)
        page.get_by_role("button", name="Leave").click()
        _wait_for_held(page, held, 2 if is_replaced else 1)
        name.focus()
        if is_replaced:
            held[0][0].fulfill(response=held[0][1])
            expect(page.get_by_role("button", name="Go away")).to_be_visible()
        with page.expect_request("**/signed-out"):
            if is_replaced:
                held[1][0].fulfill(response=held[1][1])
            else:  # the answer to this key sends the page away first
                page.keyboard.type("A")
        if not is_replaced:
            held[0][0].fulfill(response=held[0][1])

        _type_as_the_page_leaves(page)
        assert len(asked) == 1
        asked[0].fulfill(body="Signed out")

        expect(page.get_by_text("Signed out")).to_be_visible()


def test_a_log_out_answered_after_the_page_left_for_another_one_still_logs_out(
    browser: Browser,
) -> None:
    with _leaving_page(browser) as page:
        held = _hold_the_first(page)
        page.get_by_role("button", name="Sign out").click()
        _wait_for_held(page, held, 1)
        asked: list[Route] = []

        def hold(route: Route) -> None:  # slow to come
            asked.append(route)

        page.route("/", hold)
        page.route("**/signed-out", lambda route: route.fulfill(body="Signed out"))
        with page.expect_request("/"):
            # else the click can wait for the next page, which the test holds
            page.get_by_role("button", name="Quit").click(no_wait_after=True)

        ((late, answer),) = held
        late.fulfill(response=answer)

        expect(page.get_by_text("Signed out")).to_be_visible()


@pytest.mark.parametrize("way", ["closed", "closed-lost", "lost-lost", "open"])
def test_the_user_can_leave_again_when_the_next_page_never_came(browser: Browser, way: str) -> None:
    """After a while when the session ended, at once when it goes on."""
    with _leaving_page(browser) as page:
        asked: list[Route] = []

        def stay(route: Route) -> None:
            asked.append(route)
            route.fulfill(status=204)

        page.route("**/signed-out", stay)
        _pause_clock(page)
        with _posted(page):  # its message goes by a request, after 11 s
            page.get_by_role("button", name="Rename").click()
        expect(page.get_by_text("Renamed")).to_be_visible()
        button = page.get_by_role("button", name="Sign out" if way == "open" else "Go away")
        if way == "lost-lost":  # the page leaves by its second ask
            _lose_the_next_answer(page)
            with page.expect_event("requestfailed"):
                button.click()
            _lose_the_next_answer(page)
            with page.expect_event("requestfailed"):
                page.clock.run_for(2000)
            with page.expect_event("requestfailed"):  # the navigation without a page
                page.clock.run_for(2000)
        else:
            with page.expect_event("requestfailed"):
                button.click()
        if way in ("closed", "closed-lost"):
            with _received(page):  # the next page could still come
                button.click()
            _lose_the_next_answer(page)
            with page.expect_event("requestfailed"):
                button.click()
            with _received(page):  # the page asks again
                page.clock.run_for(2000)
            with _received(page):  # and once more, as the server could have been late
                page.clock.run_for(2000)
        if way != "open":
            with _received(page):  # the message's request: only the user leaves again
                page.clock.run_for(10000)
            assert len(asked) == 1

        page.route("**/signed-out", lambda route: route.fulfill(body="Signed out"))
        if way in ("closed-lost", "lost-lost"):
            _lose_the_next_answer(page)
            with page.expect_event("requestfailed"):
                button.click()
            page.clock.run_for(2000)
        else:
            button.click()

        expect(page.get_by_text("Signed out")).to_be_visible()
        expect(page).to_have_url("/signed-out")


def test_save_while_the_page_leaves_stops_no_log_out_at_another_site(browser: Browser) -> None:
    """A form's post stops the page on its way, and its policy lets it go to no other site."""
    signed_out = "https://sso.example.org/signed-out"
    settings = WebSettings(user_header="Remote-User", logout_url=signed_out)
    app = WebApplication(build_main_view=_LeavingMainView, settings=settings)
    with (
        _serve(app.create_starlette_app()) as url,
        browser.new_context(base_url=url, extra_http_headers={"Remote-User": "ada"}) as context,
    ):
        page = context.new_page()
        asked: list[Route] = []

        def answer_the_second(route: Route) -> None:  # the first one is slow to come
            asked.append(route)
            if len(asked) > 1:
                route.fulfill(body="Signed out")

        page.route(signed_out, answer_the_second)
        page.goto("/")
        with page.expect_request(signed_out):
            # else the click can wait for the next page, which the test holds
            page.get_by_role("button", name="Leave").click(no_wait_after=True)

        page.keyboard.press("Alt+Shift+KeyS")

        expect(page.get_by_text("Signed out")).to_be_visible()
        expect(page).to_have_url(signed_out)


def test_the_theme_menu_overrides_the_browser_until_set_back_to_system(page: Page) -> None:
    def background() -> object:
        return page.evaluate("getComputedStyle(document.body).backgroundColor")

    def option(theme: str) -> Locator:
        """Open the Theme menu and return its `theme` item."""
        page.get_by_role("button", name="Theme").click()
        return page.get_by_role("button", name=theme)

    page.emulate_media(color_scheme="light")
    page.goto("/")
    light = background()
    expect(option("System")).to_have_attribute("aria-pressed", "true")

    page.get_by_role("button", name="Dark").click()  # from the menu still open
    # the menu closed: the focus it kept open left it
    assert page.evaluate("document.activeElement === document.body")
    dark = background()
    assert dark != light
    # the choice outlives a reload, and wins over the browser's light preference
    page.reload()
    assert background() == dark
    expect(option("Dark")).to_have_attribute("aria-pressed", "true")

    page.get_by_role("button", name="System").click()
    page.reload()
    assert background() == light
    # following the browser again: its switch to dark shows at once
    page.emulate_media(color_scheme="dark")
    assert background() == dark


def test_a_failing_form_check_marks_the_fields_it_names(pipe_page: Page) -> None:
    """The page marks a field from its row's log, as the field itself isn't swapped."""

    def border(field: Locator) -> object:
        return field.evaluate("field => getComputedStyle(field).borderColor")

    pipe_page.goto("/")
    main_radius, incident_radius = pipe_page.get_by_label("Radius").all()[:2]
    main_width = pipe_page.get_by_label("Width").first
    expect(main_radius).not_to_have_attribute("aria-invalid", "true")
    valid_border = border(main_radius)

    # below the incident radius, once left: the check naming both radii fails
    main_radius.press("Control+a")
    main_radius.press_sequentially("5")
    main_radius.press("Tab")
    for field in (main_radius, incident_radius):
        expect(field).to_have_attribute("aria-invalid", "true")
        assert border(field) != valid_border
    expect(main_width).not_to_have_attribute("aria-invalid", "true")  # not involved

    main_radius.press("Control+a")
    main_radius.press_sequentially("60")
    main_radius.press("Tab")
    for field in (main_radius, incident_radius):
        expect(field).not_to_have_attribute("aria-invalid", "true")
    assert border(main_radius) == valid_border


def test_a_focused_field_is_outlined_in_ink_and_an_invalid_one_in_its_error_color(
    pipe_page: Page,
) -> None:
    def outline(field: Locator) -> object:
        return field.evaluate(
            "field => ['outlineColor', 'outlineWidth', 'outlineOffset']"
            ".map(name => getComputedStyle(field)[name])"
        )

    pipe_page.goto("/")
    main_radius = pipe_page.get_by_label("Radius").first
    ink = pipe_page.evaluate("getComputedStyle(document.body).color")
    main_radius.focus()
    # at the field's edge, as the logo's empty slot
    assert outline(main_radius) == [ink, "2px", "0px"]

    # below the incident radius, once left: the form's check marks it invalid
    main_radius.press("Control+a")
    main_radius.press_sequentially("5")
    main_radius.press("Tab")
    expect(main_radius).to_have_attribute("aria-invalid", "true")
    main_radius.focus()
    error = main_radius.evaluate("field => getComputedStyle(field).borderColor")
    assert error != ink
    assert outline(main_radius) == [error, "2px", "0px"]


def test_a_focused_search_is_outlined_at_its_frame_only(rooms_page: Page) -> None:
    """The field after the icon has no outline of its own: it would draw two lines in the frame."""
    page = rooms_page
    page.goto("/")
    search = page.get_by_label("Search", exact=True)
    frame = search.locator("xpath=..")
    search.click()
    assert search.evaluate("field => getComputedStyle(field).outlineStyle") == "none"
    # at the frame's edge, as any focused field's, not daisyUI's 2px away from it
    assert frame.evaluate(
        "frame => ['outlineWidth', 'outlineOffset'].map(name => getComputedStyle(frame)[name])"
    ) == ["2px", "0px"]


def test_checking_and_unchecking_the_box_reaches_the_server(pipe_page: Page) -> None:
    """An unchecked box posts no value: htmx leaves it out, as a form would."""
    pipe_page.goto("/")
    insulated = pipe_page.get_by_role("checkbox", name="Insulated pipe")
    thickness = pipe_page.get_by_label("Insulation Thickness")
    expect(thickness).to_be_disabled()

    with _posted(pipe_page):
        insulated.check()
    expect(thickness).to_be_enabled()

    with _posted(pipe_page):
        insulated.uncheck()
    expect(thickness).to_be_disabled()
    expect(insulated).not_to_be_checked()


def test_back_and_forward_go_through_the_pages_shown(pages_page: Page, pages_base_url: str) -> None:
    page = pages_page
    page.goto("/")
    expect(page).to_have_url(f"{pages_base_url}/inputs")
    name = page.get_by_role("textbox")
    with _posted(page):
        name.press_sequentially("pipe")
    total = page.get_by_text("Total: 0")
    expect(total).to_be_hidden()

    with _posted(page):
        page.get_by_role("link", name="Results").click()
    expect(page).to_have_url(f"{pages_base_url}/results")
    expect(total).to_be_visible()
    expect(name).to_be_hidden()
    expect(page.get_by_role("link", name="Results")).to_have_attribute("aria-current", "page")

    page.go_back()
    expect(page).to_have_url(f"{pages_base_url}/inputs")
    expect(name).to_be_visible()
    expect(name).to_have_value("pipe")  # the server's state, not a stale copy
    expect(total).to_be_hidden()

    page.go_forward()
    expect(page).to_have_url(f"{pages_base_url}/results")
    expect(total).to_be_visible()


def test_a_list_of_the_breadcrumb_leads_to_the_pages_inside_a_page(browser: Browser) -> None:
    app = WebApplication(build_main_view=InnerPagesMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        page.get_by_role("link", name="Run 42").click()
        expect(page).to_have_url(f"{url}/results/charts/pressure?run=42")
        expect(page.get_by_text("The pressure")).to_be_visible()

        trail = page.get_by_role("navigation").filter(has_text="Charts")
        flow = trail.get_by_role("link", name="Flow")
        expect(flow).to_be_hidden()
        trail.get_by_role("button", name="Pressure").click()
        flow.click()
        expect(page).to_have_url(f"{url}/results/charts/flow?run=42")
        compute = page.get_by_role("button", name="Compute the flow")
        expect(compute).to_be_visible()
        expect(flow).to_be_hidden()  # its list closed with the page chosen

        trail.get_by_role("link", name="Results").click()
        expect(page).to_have_url(f"{url}/results/tables?run=42")
        expect(page.get_by_text("The tables")).to_be_visible()

        page.go_back()
        expect(page).to_have_url(f"{url}/results/charts/flow?run=42")
        expect(compute).to_be_visible()


class _HeldResultsApp(WebApplication[PagesMainView]):
    """Pages whose Submit starts a job, held by `release`, that goes to the results."""

    def __init__(self, release: threading.Event) -> None:
        super().__init__(build_main_view=PagesMainView)
        self._release = release

    @override
    def setup_session(self, main_view: PagesMainView) -> None:
        def start() -> None:
            main_view.jobs.start(lambda _job: self._release.wait(10)).finished.connect(
                lambda _released: main_view.router.navigate("results")
            )

        main_view.router.inputs.submit.clicked.connect(start)


def test_a_job_s_navigation_changes_the_address_and_back_goes_to_the_page_before(
    browser: Browser,
) -> None:
    release = threading.Event()
    try:
        with (
            _serve(_HeldResultsApp(release).create_starlette_app()) as url,
            browser.new_context(base_url=url) as context,
        ):
            page = context.new_page()
            page.goto("/")
            with _posted(page):
                page.get_by_role("button", name="Submit").click()  # the job starts, held
            expect(page).to_have_url(f"{url}/inputs")
            release.set()
            # the jobs' poll brings the results, and their address
            expect(page.get_by_text("Submitted:")).to_be_visible()
            expect(page).to_have_url(f"{url}/results")

            page.go_back()
            expect(page).to_have_url(f"{url}/inputs")
            expect(page.get_by_role("textbox")).to_be_visible()
    finally:
        release.set()


@define_view
class _StoppedRunMainView(MainView):
    """A run that reports once, then goes on until Stop."""

    run: ButtonView = child(ButtonView, text="Run")
    stop: ButtonView = child(ButtonView, text="Stop")
    status: LabelView = child(LabelView, text="Ready")
    done: LabelView = child(LabelView, text="Nothing done")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        # each wait the same, so that the tests tell this poller from Stop's
        delay = DisplayDelay(first=0.3, longest=0.3)
        self.solver = self.build_task(self._compute, display_delay=delay)
        self.solver.cancel_with(self.stop)
        self.solver.progress_reported.connect(self._show_progress)
        self.solver.failed.connect(self._show_stop)
        self.run.clicked.connect(self._start)

    @staticmethod
    def _compute(job: Job[None, str]) -> None:
        job.report_progress("Half done")
        job.sleep(30)
        job.raise_if_canceled()

    def _start(self) -> None:
        self.solver.start()

    def _show_progress(self, text: str) -> None:
        self.done.text = text

    def _show_stop(self, _error: Exception) -> None:
        self.status.text = "Stopped"


def _comes_true(page: Page, is_true: Callable[[], bool]) -> bool:
    """Wait, bounded, until `is_true`: Playwright calls a page's routes between calls."""
    deadline = time.monotonic() + 10
    while not is_true() and time.monotonic() < deadline:
        # a turn of the page's loop, not a frame, which a stopped clock never gives
        page.evaluate(
            """() => new Promise(done => {
              const channel = new MessageChannel();
              channel.port1.onmessage = () => { channel.port1.close(); done(); };
              channel.port2.postMessage(0);
            })"""
        )
    return is_true()


def _wait_for(page: Page, is_true: Callable[[], bool]) -> None:
    """Wait, bounded, until `is_true`; the test fails if it never is."""
    assert _comes_true(page, is_true)


def _wait_for_held(page: Page, held: Sized, count: int) -> None:
    """Wait until `count` answers are held."""
    assert _comes_true(page, lambda: len(held) == count), f"{len(held)} held, not {count}"


class _HeldPolls:
    """The answers to a page's polls of the jobs, held from the one that says "Half done"."""

    def __init__(self, page: Page) -> None:
        self._page = page
        self._held: list[tuple[Route, APIResponse]] = []
        page.route("**/_composeui/jobs", self._hold)

    def _hold(self, route: Route) -> None:
        answer = route.fetch()
        count = len(self._held)
        if count == 1 or (count == 0 and "Half done" in answer.text()):
            self._held.append((route, answer))  # until the test lets it through
        else:
            route.fulfill(response=answer)

    def wait_for(self, count: int) -> None:
        _wait_for_held(self._page, self._held, count)

    def let_go(self, number: int, *, fails: bool = False) -> None:
        (route, answer) = self._held[number]
        if fails:
            route.abort()
        else:
            route.fulfill(response=answer)

    def fail(self, number: int, status: int) -> None:
        _fail(self._held[number][0], status)


def _fail(route: Route, status: int) -> None:
    """Answer with an error `status`, or not at all for 0."""
    if status == 0:
        route.abort()
    else:
        route.fulfill(status=status)


@pytest.mark.parametrize("fails", [False, True])
def test_a_stop_during_a_poll_asks_again_soon_after_its_answer_not_before(
    browser: Browser, *, fails: bool
) -> None:
    app = WebApplication(build_main_view=_StoppedRunMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        polls = _HeldPolls(page)
        page.goto("/")
        stop = page.get_by_role("button", name="Stop")
        poller = page.locator("[hx-get='/_composeui/jobs']")
        page.get_by_role("button", name="Run").click()
        polls.wait_for(1)
        stop.click()
        expect(stop).to_be_disabled()  # its answer came, with a poller that asks sooner
        expect(poller).to_have_attribute("hx-trigger", "load delay:300ms")  # not swapped yet

        polls.let_go(0, fails=fails)
        if not fails:
            expect(page.get_by_text("Half done")).to_be_visible()
        polls.wait_for(2)
        # it asked from the poller of Stop's answer, not from the one of the older answer
        expect(poller).not_to_have_attribute("hx-trigger", "load delay:300ms")

        polls.let_go(1)
        expect(page.get_by_text("Stopped")).to_be_visible()


def test_a_save_during_a_poll_asks_for_its_changes_after_the_poll_s_answer(
    browser: Browser,
) -> None:
    app = WebApplication(build_main_view=_StoppedRunMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        polls = _HeldPolls(page)
        page.goto("/")
        stop = page.get_by_role("button", name="Stop")
        poller = page.locator("[hx-get='/_composeui/jobs']")
        page.get_by_role("button", name="Run").click()
        polls.wait_for(1)
        # Stop's answer, from before Save, comes after Save's file
        stops: list[tuple[Route, APIResponse]] = []
        page.route("**/_composeui/widget/**", lambda route: stops.append((route, route.fetch())))
        stop.click()
        _wait_for_held(page, stops, 1)
        with page.expect_download():
            page.get_by_role("button", name="Save").click()
        # the page saw that the file came: it drops the cookie that says so, then asks
        page.wait_for_function("() => !document.cookie.includes('cui-saved-')")
        expect(poller).to_have_attribute("hx-trigger", "load delay:300ms")  # not swapped yet
        (route, answer) = stops[0]
        route.fulfill(response=answer)
        expect(stop).to_be_disabled()

        polls.let_go(0)
        expect(page.get_by_text("Half done")).to_be_visible()
        polls.wait_for(2)
        expect(poller).to_have_attribute("hx-trigger", "load")  # Save's, which asks at once

        polls.let_go(1)
        expect(page.get_by_text("Stopped")).to_be_visible()


@pytest.mark.parametrize("status", [0, 403, 500])  # 0 for no answer
def test_a_page_asks_again_after_a_poll_that_failed(browser: Browser, status: int) -> None:
    app = WebApplication(build_main_view=_StoppedRunMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        polls = _HeldPolls(page)
        page.goto("/")
        page.get_by_role("button", name="Run").click()
        polls.wait_for(1)

        polls.fail(0, status)

        polls.wait_for(2)  # no click asked for it


@define_view
class _NextRunMainView(MainView):
    """A long run, shown each minute, that starts a short one."""

    run: ButtonView = child(ButtonView, text="Run")
    note: ButtonView = child(ButtonView, text="Note")
    status: LabelView = child(LabelView, text="Ready")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.first_ends, self.next_starts, self.next_ends = (threading.Event() for _ in range(3))
        minute = DisplayDelay(first=60.0, longest=60.0)
        self.long = self.build_task(self._report_once, display_delay=minute)
        self.long.progress_reported.connect(self._start_next)
        self.first = self.build_task(lambda _job: self.first_ends.wait(30))
        self.next = self.build_task(
            lambda _job: self.next_ends.wait(30), display_delay=DisplayDelay(first=2.0, longest=2.0)
        )
        self.next.finished.connect(self._show_end)
        self.run.clicked.connect(self._start)

    def _report_once(self, job: Job[None, str]) -> None:
        self.next_starts.wait(30)
        job.report_progress("ready")
        job.sleep(30)

    def _start(self) -> None:
        self.long.start()
        self.first.start()  # the page asks soon

    def _start_next(self, _text: str) -> None:
        self.next.start()

    def _show_end(self, _result: object) -> None:
        self.status.text = "Next run over"


@contextlib.contextmanager
def _long_wait_answered_during_a_poll(
    browser: Browser, *, comes_late: bool
) -> Generator[tuple[Page, list[Route], _NextRunMainView, Callable[[], None]]]:
    """Give a page whose first poll is held, once a click's answer said to wait for a minute.

    A short run started since. With `comes_late`, the answer comes to the page only at the
    call of the function given last. The polls after the first go on.
    """
    views: list[_NextRunMainView] = []

    def build() -> _NextRunMainView:
        views.append(_NextRunMainView())
        return views[-1]

    app = WebApplication(build_main_view=build).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        polls: list[Route] = []
        answers: list[tuple[Route, APIResponse]] = []

        def hold_first(route: Route) -> None:
            polls.append(route)
            if len(polls) > 1:
                route.continue_()

        def hold_answer(route: Route) -> None:
            answers.append((route, route.fetch()))

        def let_answer_go() -> None:
            ((route, answer),) = answers
            with page.expect_response("**/_composeui/widget/**"):
                route.fulfill(response=answer)

        page.route("**/_composeui/jobs", hold_first)
        page.goto("/")
        page.get_by_role("button", name="Run").click()
        _wait_for(page, lambda: len(polls) == 1)
        view = views[-1]
        view.first_ends.set()
        _wait_for(page, lambda: not view.first.is_running)
        # only the long run goes on: this answer's poller waits for a minute
        page.route("**/_composeui/widget/**", hold_answer)
        page.get_by_role("button", name="Note").click()
        _wait_for_held(page, answers, 1)
        assert "load delay:60000ms" in answers[0][1].text()
        if not comes_late:
            let_answer_go()
        view.next_starts.set()
        _wait_for(page, lambda: view.next.is_running)
        yield page, polls, view, let_answer_go


@pytest.mark.parametrize("comes_late", [False, True])
def test_an_older_answer_s_long_wait_doesn_t_replace_the_poll_s_shorter_one(
    browser: Browser, *, comes_late: bool
) -> None:
    held = _long_wait_answered_during_a_poll(browser, comes_late=comes_late)
    with held as (page, polls, view, let_answer_go):
        # its answer's poller asks in 2 s, for the run just started
        with page.expect_response("**/_composeui/jobs"):
            polls[0].continue_()
        if comes_late:  # the page shows the poll's answer after it
            let_answer_go()
        view.next_ends.set()

        expect(page.get_by_text("Next run over")).to_be_visible(timeout=10_000)


@pytest.mark.parametrize("status", [0, 500])
def test_a_page_asks_again_soon_after_a_failed_poll_whatever_an_older_answer_s_wait(
    browser: Browser, status: int
) -> None:
    held = _long_wait_answered_during_a_poll(browser, comes_late=False)
    with held as (page, polls, view, _let_answer_go):
        view.next_ends.set()
        _fail(polls[0], status)

        expect(page.get_by_text("Next run over")).to_be_visible(timeout=10_000)


@define_view
class _MessageRunsMainView(MainView):
    """A run with a message that fades, and a second run that another button starts."""

    run: ButtonView = child(ButtonView, text="Run")
    again: ButtonView = child(ButtonView, text="Run again")
    status: LabelView = child(LabelView, text="Ready")
    status_bar: StatusBar = child(StatusBar, timeout=3.0)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.first_ends = threading.Event()
        self.first = self.build_task(lambda _job: self.first_ends.wait(30))
        self.second = self.build_task(lambda _job: None)
        self.second.finished.connect(self._show_end)
        self.run.clicked.connect(self._start_first)
        self.again.clicked.connect(self._start_second)

    def _start_first(self) -> None:
        self.status_bar.show_message("Started")
        self.first.start()

    def _start_second(self) -> None:
        self.second.start()

    def _show_end(self, _result: object) -> None:
        self.status.text = "Second run over"


def test_the_page_asks_for_a_run_whose_click_answers_after_a_later_request(
    browser: Browser,
) -> None:
    views: list[_MessageRunsMainView] = []

    def build() -> _MessageRunsMainView:
        views.append(_MessageRunsMainView())
        return views[-1]

    app = WebApplication(build_main_view=build).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        polls: list[Route] = []
        sent: list[Route] = []

        def hold_first(route: Route) -> None:
            polls.append(route)
            if len(polls) > 1:
                route.continue_()

        def hold_click(route: Route) -> None:
            sent.append(route)
            if route.request.method == "GET":
                route.continue_()

        page.route("**/_composeui/jobs", hold_first)
        page.get_by_role("button", name="Run", exact=True).click()
        _wait_for(page, lambda: len(polls) == 1)
        views[-1].first_ends.set()
        _wait_for(page, lambda: not views[-1].first.is_running)

        page.route("**/_composeui/widget/**", hold_click)
        page.get_by_role("button", name="Run again").click()
        # the message fades: this later request says first that no job runs any more
        with page.expect_response("**/_composeui/widget/**"):
            _wait_for(page, lambda: len(sent) == 2)
        assert [route.request.method for route in sent] == ["POST", "GET"]
        with page.expect_response("**/_composeui/jobs"):
            polls[0].continue_()
        expect(page.locator("[hx-get='/_composeui/jobs']")).to_have_count(0)
        sent[0].continue_()

        expect(page.get_by_text("Second run over")).to_be_visible()


class _ChosenRunsApp(WebApplication[PagesMainView]):
    """Pages whose Submit chooses the next run, in the address it replaces."""

    def __init__(self) -> None:
        super().__init__(build_main_view=PagesMainView)

    @override
    def setup_session(self, main_view: PagesMainView) -> None:
        router = main_view.router

        def choose_the_next_run() -> None:
            run = int(router.current_query.get("run", "0")) + 1
            router.navigate("inputs", {"run": str(run)}, replace=True)

        router.inputs.submit.clicked.connect(choose_the_next_run)


def test_back_leaves_the_runs_chosen_with_replace_in_one_step(browser: Browser) -> None:
    with (
        _serve(_ChosenRunsApp().create_starlette_app()) as url,
        browser.new_context(base_url=url) as context,
    ):
        page = context.new_page()
        page.goto("/")
        with _posted(page):
            page.get_by_role("link", name="Results").click()
        with _posted(page):
            page.get_by_role("link", name="Inputs").click()
        for run in (1, 2, 3):
            with _posted(page):
                page.get_by_role("button", name="Submit").click()
            expect(page).to_have_url(f"{url}/inputs?run={run}")

        # Back and Forward change the address first, then reload the page from the server
        # (no copies of past pages): wait for the page, else the next step stops its reload
        page.go_back()
        expect(page).to_have_url(f"{url}/results")
        expect(page.get_by_text("Submitted:")).to_be_visible()
        expect(page.get_by_role("textbox")).to_be_hidden()
        page.go_forward()
        expect(page).to_have_url(f"{url}/inputs?run=3")
        expect(page.get_by_role("textbox")).to_be_visible()
        expect(page.get_by_text("Submitted:")).to_be_hidden()


class _EventsApp(WebApplication[EventsMainView]):
    """Pages whose filters are in their address."""

    def __init__(self) -> None:
        super().__init__(build_main_view=EventsMainView)


def test_a_copied_address_opens_the_filters_and_back_leaves_them_in_one_step(
    browser: Browser,
) -> None:
    with (
        _serve(_EventsApp().create_starlette_app()) as url,
        browser.new_context(base_url=url) as alice,
        browser.new_context(base_url=url) as bob,
    ):
        page = alice.new_page()
        page.goto("/help")
        with _posted(page):
            page.get_by_role("link", name="Events").click()
        expect(page).to_have_url(f"{url}/events")
        place = page.get_by_placeholder("Place")
        for text in ("Etna", "Lima"):
            place.fill(text)
            place.press("Tab")
            expect(page).to_have_url(f"{url}/events?place={text}")

        shared = bob.new_page()
        shared.goto(page.url)
        expect(shared.get_by_placeholder("Place")).to_have_value("Lima")

        # the choices replaced the address of their page
        page.go_back()
        expect(page.get_by_role("link", name="Volcanoes")).to_be_visible()
        expect(page).to_have_url(f"{url}/help")
        page.go_forward()
        expect(page.get_by_placeholder("Place")).to_have_value("Lima")


#: the browser refuses the first address with a place
_REFUSES_AN_ADDRESS = """(() => {
  const replace = history.replaceState;
  let refused = 0;
  history.replaceState = function (state, title, address) {
    if (String(address).includes("place=") && refused++ === 0) {
      console.info("address refused");
      throw new DOMException("Too many calls", "SecurityError");
    }
    return replace.apply(this, arguments);
  };
})()"""


@pytest.mark.parametrize("leaves", [False, True])
def test_an_address_that_the_browser_refuses_goes_in_later_on_its_page_only(
    browser: Browser, *, leaves: bool
) -> None:
    """As Safari refuses a change past a number of them in a short time."""
    with (
        _serve(_EventsApp().create_starlette_app()) as url,
        browser.new_context(base_url=url) as context,
    ):
        page = context.new_page()
        page.add_init_script(_REFUSES_AN_ADDRESS)
        page.clock.install()
        page.goto("/events")
        page.get_by_placeholder("Place").fill("Etna")
        with page.expect_console_message(lambda message: message.text == "address refused"):
            page.get_by_placeholder("Place").press("Tab")
        if leaves:
            page.get_by_role("link", name="Help").click()
            expect(page).to_have_url(f"{url}/help")
        page.clock.run_for(2000)  # past the second that the script waits
        expect(page).to_have_url(f"{url}/help" if leaves else f"{url}/events?place=Etna")


def test_an_answer_too_late_to_show_leaves_the_address_that_waits(browser: Browser) -> None:
    """The browser refused the address of a filter, which goes in a second later."""
    with (
        _serve(_EventsApp().create_starlette_app()) as url,
        browser.new_context(base_url=url) as context,
    ):
        page = context.new_page()
        page.add_init_script(_REFUSES_AN_ADDRESS)
        page.clock.install()
        _open_counted(page)
        held = _hold_the_first(page)
        page.get_by_role("link", name="Help").click()
        _wait_for_held(page, held, 1)
        _pause_clock(page)
        with _received(page):
            page.get_by_role("link", name="Events").click()
        page.clock.run_for(5000)  # the page goes on without the first answer
        place = page.get_by_placeholder("Place")
        place.fill("Etna")
        with page.expect_console_message(lambda message: message.text == "address refused"):
            place.press("Tab")
        _give_held(page, held)
        page.clock.run_for(2000)
        expect(page).to_have_url(f"{url}/events?place=Etna")


class _SaveShowsResultsApp(WebApplication[PagesMainView]):
    """Pages whose Save's own `triggered` goes to the results."""

    def __init__(self) -> None:
        super().__init__(build_main_view=PagesMainView)

    @override
    def setup_session(self, main_view: PagesMainView) -> None:
        main_view.file_menu.save.triggered.connect(lambda: main_view.router.navigate("results"))


def test_save_s_action_shows_what_it_changed_once_the_file_came(browser: Browser) -> None:
    with (
        _serve(_SaveShowsResultsApp().create_starlette_app()) as url,
        browser.new_context(base_url=url) as context,
    ):
        page = context.new_page()
        page.goto("/")

        with page.expect_download():
            page.get_by_role("button", name="Save").click()

        # the file carries none of it: the page asks once it came, with no other request
        expect(page.get_by_text("Total: 0")).to_be_visible()
        expect(page).to_have_url(f"{url}/results")


def test_save_s_ask_for_what_its_action_changed_may_fail_without_an_error(page: Page) -> None:
    # e.g. a server stopped right after Save: the next answer brings the changes
    page.route("**/_composeui/jobs*", lambda route: route.abort())
    page.goto("/")
    # once htmx says that the request failed, and its promise was settled
    page.evaluate(
        "() => { document.addEventListener('htmx:error',"
        " () => setTimeout(() => { window.cuiFailed = true; })); }"
    )

    with page.expect_download():
        page.get_by_role("button", name="Save").click()
    page.wait_for_function("() => window.cuiFailed")
    # `_no_browser_error` checks that no promise was left rejected


def test_a_label_breaks_a_word_longer_than_its_page_rather_than_widening_it(
    pages_page: Page,
) -> None:
    page = pages_page
    page.set_viewport_size({"width": 600, "height": 800})
    page.goto("/")
    path = "/home/user/studies/" + "/".join(["a_folder_name_without_any_space"] * 6)
    with _posted(page):
        page.get_by_role("textbox").press_sequentially(path)
    with _posted(page):
        page.get_by_role("button", name="Submit").click()
    with _posted(page):
        page.get_by_role("link", name="Results").click()
    total = page.get_by_text(f"Submitted: {path}")
    expect(total).to_be_visible()

    # every character in view, on several lines: no sideways scroll to read the end of the path
    main = page.get_by_role("main").bounding_box()
    box = total.bounding_box()
    assert main is not None
    assert box is not None
    assert box["x"] + box["width"] <= main["x"] + main["width"]
    line = total.evaluate("label => parseFloat(getComputedStyle(label).lineHeight)")
    assert box["height"] >= 2 * line
    assert page.evaluate("document.documentElement.scrollWidth") <= 600


def test_the_main_column_is_as_wide_as_the_shown_page_lets_it(pages_page: Page) -> None:
    page = pages_page
    page.set_viewport_size({"width": 1600, "height": 900})
    page.goto("/")
    main = page.get_by_role("main")
    narrow = main.bounding_box()
    assert narrow is not None

    with _posted(page):
        page.get_by_role("link", name="Results").click()
    expect(page.get_by_text("Total: 0")).to_be_visible()
    wide = main.bounding_box()
    assert wide is not None
    assert wide["width"] > narrow["width"]

    with _posted(page):
        page.get_by_role("link", name="Inputs").click()
    expect(page.get_by_role("textbox")).to_be_visible()
    assert main.bounding_box() == narrow


def test_a_wide_page_with_no_router_widens_the_main_column(
    wide_page: Page, pages_page: Page
) -> None:
    for page in (wide_page, pages_page):
        page.set_viewport_size({"width": 1600, "height": 900})
        page.goto("/")
    wide = wide_page.get_by_role("main").bounding_box()
    narrow = pages_page.get_by_role("main").bounding_box()  # on its narrow first page
    assert wide is not None
    assert narrow is not None
    assert wide["width"] > narrow["width"]


@pytest.fixture
def sections_page(browser: Browser) -> Iterator[Page]:
    """Open an app with a page in the main card and a page of cards without it."""
    app = WebApplication(build_main_view=SectionsMainView).create_starlette_app()
    with _serve(app) as url:
        context = browser.new_context(base_url=url)
        yield context.new_page()
        context.close()


def _padding(element: Locator) -> str:
    """Get the padding that the browser draws at the element's left."""
    padding: str = element.evaluate("e => getComputedStyle(e).paddingLeft")
    return padding


def test_the_main_card_goes_while_a_page_without_one_shows_and_comes_back_after(
    sections_page: Page,
) -> None:
    page = sections_page
    page.goto("/")
    expect(page.get_by_role("textbox")).to_be_visible()
    # on the page's surface, the card is its padding
    body = page.locator('[data-cui="card"] > div')
    in_card = _padding(body)
    assert in_card != "0px"

    with _posted(page):
        page.get_by_role("link", name="Sections").click()
    studies = page.get_by_role("group", name="My studies")
    expect(studies).to_be_visible()
    assert _padding(body) == "0px"

    with _posted(page):
        page.get_by_role("link", name="Inputs").click()
    expect(page.get_by_role("textbox")).to_be_visible()
    assert _padding(body) == in_card


@pytest.fixture
def help_page(browser: Browser) -> Iterator[Page]:
    """Open an app showing a picked Markdown file, in a session of its own."""
    app = WebApplication(build_main_view=HelpMainView).create_starlette_app()
    with _serve(app) as url:
        context = browser.new_context(base_url=url)
        yield context.new_page()
        context.close()


@define_view
class _PrintedHelpMainView(HelpMainView):
    print_help: ButtonView = child(ButtonView, text="Print")


def test_a_file_chosen_during_an_action_s_upload_is_sent_after_it(
    browser: Browser, tmp_path: Path
) -> None:
    app = WebApplication(build_main_view=_PrintedHelpMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        held = _hold_the_posts(page)
        picker = page.locator('input[type="file"][accept=".md,.markdown"]')
        for title in ("First", "Second"):
            notes = tmp_path / f"{title}.md"
            notes.write_text(f"# {title}\n", encoding="utf-8")
            picker.set_input_files(notes)
        page.get_by_role("button", name="Print").click()  # leaves after any other
        _wait_for_held(page, held, 2)
        # the second one waits: a small file would arrive before a large one
        assert [route.request.url.endswith("/file") for route in held] == [True, False]
        for route in held[:2]:
            route.continue_()
        _wait_for_held(page, held, 3)
        held[2].continue_()

        expect(page.get_by_role("heading", name="Second")).to_be_visible()


@define_view
class _RedrawnFieldMainView(DataFileMainView):
    """A study's files, whose buttons a first click draws again, then the texts beside them."""

    redraw: ButtonView = child(ButtonView, text="Redraw")
    rename: ButtonView = child(ButtonView, text="Rename")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.redraw.clicked.connect(self._redraw)
        self.rename.clicked.connect(self._rename)

    def _rename(self) -> None:
        self.form.measurements.browse_text = "Another"

    def _redraw(self) -> None:
        if self.redraw.tooltip:
            self.form.dataset.empty_text = "Nothing yet"
        self.redraw.tooltip += "Drawn "
        self.form.measurements.browse_text = "Pick"
        self.form.dataset.browse_text = "Pick"


@define_view
class _RedrawnCellMainView(DataFilesTableMainView):
    redraw: ButtonView = child(ButtonView, text="Redraw")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.redraw.clicked.connect(self._redraw)

    def _redraw(self) -> None:
        self.inputs.headers = ["Drawn again", "File"]
        self.inputs.rows = [*self.inputs.rows, ["Rain", ""]]


@pytest.mark.parametrize("place", ["field", "upload", "cell"])
def test_the_button_of_a_file_takes_no_click_while_its_file_goes(
    browser: Browser, tmp_path: Path, place: str
) -> None:
    app = WebApplication(
        build_main_view=_RedrawnCellMainView if place == "cell" else _RedrawnFieldMainView
    ).create_starlette_app()
    data = tmp_path / "flows.csv"
    data.write_text("1,2", encoding="utf-8")
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        choosers: list[FileChooser] = []

        def opened(chooser: FileChooser) -> None:
            choosers.append(chooser)

        page.on("filechooser", opened)
        page.goto("/")
        held = _hold_the_posts(page)
        button = page.locator("[data-file-browse]").nth(1 if place == "upload" else 0)
        picker = button.locator("xpath=following-sibling::input[@type='file']")
        picker.set_input_files(data)
        _wait_for_held(page, held, 1)
        expect(button).to_have_attribute("aria-disabled", "true")
        # another answer draws it again meanwhile
        page.get_by_role("button", name="Redraw").click()
        _wait_for_held(page, held, 2)
        held[1].continue_()
        if place == "cell":
            expect(page.get_by_role("cell", name="Rain")).to_be_visible()
        else:
            expect(button).to_have_text("Pick" if place == "upload" else "\u2026")
            expect(page.get_by_role("button", name="Pick").first).to_be_visible()
        expect(button).to_have_attribute("aria-disabled", "true")
        button.press("Enter")
        page.get_by_role("button", name="Redraw").click()  # its post leaves after the key acted
        _wait_for_held(page, held, 3)
        assert choosers == []
        held[2].continue_()
        if place == "upload":
            expect(page.locator("[title='Drawn Drawn ']")).to_be_visible()
            expect(page.get_by_role("group", name="Dataset")).to_contain_text("Uploading...")
        held[0].continue_()
        expect(button).not_to_have_attribute("aria-disabled", "true")
        if place == "field":
            expect(page.get_by_label("Measurements").first).to_have_value(re.compile("flows.csv$"))
        else:
            expect(page.get_by_text("flows.csv")).to_be_visible()


@pytest.mark.parametrize("place", ["field", "upload", "cell"])
def test_the_button_of_a_file_takes_clicks_again_after_a_file_refused_or_lost(
    browser: Browser, tmp_path: Path, place: str
) -> None:
    app = WebApplication(
        build_main_view=_RedrawnCellMainView if place == "cell" else _RedrawnFieldMainView
    ).create_starlette_app()
    refused = tmp_path / "notes.md"
    refused.write_text("not a dataset", encoding="utf-8")
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        held = _hold_the_posts(page)
        button = page.locator("[data-file-browse]").nth(1 if place == "upload" else 0)
        picker = button.locator("xpath=following-sibling::input[@type='file']")
        picker.set_input_files(refused)
        _wait_for_held(page, held, 1)
        expect(button).to_have_attribute("aria-disabled", "true")
        if place == "upload":  # the field above is drawn again meanwhile
            page.get_by_role("button", name="Rename").click()
            _wait_for_held(page, held, 2)
            held[1].continue_()
            expect(page.get_by_role("button", name="Another").first).to_be_visible()
        held[0].continue_()  # its answer draws nothing again
        expect(button).not_to_have_attribute("aria-disabled", "true")
        if place == "upload":
            group = page.get_by_role("group", name="Dataset")
            expect(group).to_contain_text("No file chosen")
        with page.expect_file_chooser():
            button.press("Enter")

        for status in (0, 999):  # no answer, then one that only a proxy can send
            sent = len(held)
            picker.set_input_files(refused)
            _wait_for_held(page, held, sent + 1)
            expect(button).to_have_attribute("aria-disabled", "true")
            _fail(held[-1], status)
            expect(button).not_to_have_attribute("aria-disabled", "true")


def test_a_file_upload_says_that_its_file_goes_until_its_answer_shows(
    browser: Browser, tmp_path: Path
) -> None:
    app = WebApplication(build_main_view=_RedrawnFieldMainView).create_starlette_app()
    data = tmp_path / "flows.csv"
    data.write_text("1,2", encoding="utf-8")
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        group = page.get_by_role("group", name="Dataset")
        held = _hold_the_posts(page)
        page.get_by_role("button", name="Redraw").click()
        _wait_for_held(page, held, 1)
        first = held[0].fetch()
        group.locator("input[type='file']").set_input_files(data)
        _wait_for_held(page, held, 2)
        with page.expect_event("requestfinished", lambda sent: sent.url.endswith("/file")):
            held[1].continue_()
        # come, it waits for the first click's answer, whose turn is before
        ends = "() => performance.getEntriesByType('resource').some(e => e.name.endsWith('/file'))"
        page.wait_for_function(ends)
        expect(group).to_contain_text("Uploading...")
        held[0].fulfill(response=first)
        expect(group).to_contain_text("flows.csv")


def test_a_file_upload_s_button_opens_the_picker_and_shows_the_file_s_name(
    browser: Browser, tmp_path: Path
) -> None:
    app = WebApplication(build_main_view=DataFileMainView).create_starlette_app()
    data = tmp_path / "flows.csv"
    data.write_text("1,2", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("not a dataset", encoding="utf-8")
    with _serve(app) as url:
        context = browser.new_context(base_url=url)
        page = context.new_page()
        _intercept_file_choosers(page)
        page.goto("/")
        group = page.get_by_role("group", name="Dataset")
        button = group.get_by_role("button", name="Choose a file")
        expect(group).to_contain_text("No file chosen")

        # held on its way, as a long upload is: what the page shows meanwhile
        held: list[Route] = []

        def hold(route: Route) -> None:
            held.append(route)

        page.route("**/file", hold)
        button.focus()
        with page.expect_file_chooser() as chooser:
            page.keyboard.press("Enter")
        chooser.value.set_files(data)
        expect(group).to_contain_text("Uploading...")
        expect(button).to_have_attribute("aria-disabled", "true")
        expect(button).to_be_focused()
        with _posted(page):
            held[0].continue_()

        expect(group).to_contain_text("flows.csv")
        expect(button).not_to_have_attribute("aria-disabled", "true")
        expect(button).to_be_focused()

        # a refused file brings no name: the last one shows again
        page.unroute("**/file")
        with _posted(page):
            group.locator('input[type="file"]').set_input_files(tmp_path / "notes.txt")
        expect(group).to_contain_text("flows.csv")
        expect(group).not_to_contain_text("Uploading...")
        context.close()


def test_files_chosen_together_are_uploaded_together_unless_too_large_together(
    browser: Browser, tmp_path: Path
) -> None:
    app = WebApplication(build_main_view=DataFileMainView).create_starlette_app()
    shapes = [tmp_path / "roads.shp", tmp_path / "roads.dbf"]
    for path in shapes:
        path.write_bytes(b"1")
    # each under the limit, 5 MiB, but not together: past the body's limit too, so only the
    # page can say why
    large = [tmp_path / "large.shp", tmp_path / "large.dbf"]
    for path in large:
        path.write_bytes(b"#" * (3 * 1024 * 1024))
    with _serve(app) as url:
        context = browser.new_context(base_url=url)
        page = context.new_page()
        page.goto("/")
        group = page.get_by_role("group", name="Shapes")
        picker = group.locator('input[type="file"]')

        with _posted(page):
            picker.set_input_files(shapes)
        expect(group).to_contain_text("2 files")

        with _posted(page):
            picker.set_input_files(large)
        expect(page.get_by_role("alert")).to_contain_text(
            "Can't open 'large.shp' and 1 other file: the files are larger than 5 MiB together."
        )
        expect(group).to_contain_text("2 files")
        context.close()


@define_view
class _UploadsMainView(MainView):
    area: FormFileUploadView = child(
        FormFileUploadView, label="Area", drop_area=True, drop_hint_text="A .csv file"
    )
    plain: FormFileUploadView = child(FormFileUploadView, label="Plain")


def test_a_long_file_name_stays_in_its_upload_on_a_phone(browser: Browser) -> None:
    name = "heat_sink_of_24_fins_refined_boundary_layer_final_version_2026.csv"
    app = WebApplication(build_main_view=_UploadsMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.set_viewport_size({"width": 320, "height": 800})
        page.goto("/")
        area, plain = (page.get_by_role("group", name=label) for label in ("Area", "Plain"))
        for upload in (area, plain):
            upload.locator("input[type=file]").set_input_files(
                {"name": name, "mimeType": "text/csv", "buffer": b"1"}
            )
            expect(upload).to_contain_text(name)

        assert page.evaluate("document.documentElement.scrollWidth") == 320
        for upload in (area, plain):
            shown = upload.get_by_text(name)
            assert _right_of(shown) <= _right_of(upload)
            # its text too, which can spill out of its box
            assert shown.evaluate("name => name.scrollWidth - name.clientWidth") <= 0
        assert _box(plain.get_by_text(name))["x"] >= _right_of(plain.get_by_role("button"))
        # too narrow for the texts beside the button: it goes under them, as wide as the area
        text, button = area.get_by_text("Drop files here"), area.get_by_role("button")
        long_name = _box(area.get_by_text(name))
        assert _box(button)["y"] >= long_name["y"] + long_name["height"]
        assert _box(button)["width"] > _box(area)["width"] * 0.8

        page.set_viewport_size({"width": 700, "height": 800})
        assert _box(button)["x"] >= _right_of(text)
        assert _box(button)["y"] < _box(text)["y"] + _box(area)["height"] / 2
        assert _box(button)["width"] < 200


class _DropAreasApp(WebApplication[DataFileMainView]):
    """The data files app, its dataset's upload too a drop area, which takes one file."""

    def __init__(self, settings: WebSettings | None = None) -> None:
        super().__init__(build_main_view=DataFileMainView, settings=settings)
        self.session_views: list[DataFileMainView] = []

    @override
    def setup_session(self, main_view: DataFileMainView) -> None:
        main_view.form.dataset.drop_area = True
        self.session_views.append(main_view)


def _drop(area: Locator, paths: list[Path], *, drop: bool = True) -> None:
    """Drag `paths`, files or folders of the computer, over `area`, and drop them unless `drop`.

    Through Chromium's own drag (`Input.dispatchDragEvent`), as from the system's file
    manager: a drag built in the page holds no folder to read.
    """
    page = area.page
    box = area.bounding_box()
    assert box is not None
    point = {"x": box["x"] + box["width"] / 2, "y": box["y"] + box["height"] / 2}
    data = {"items": [], "files": [str(path) for path in paths], "dragOperationsMask": 1}
    protocol = page.context.new_cdp_session(page)
    for kind in ("dragEnter", "dragOver", "drop") if drop else ("dragEnter", "dragOver"):
        protocol.send("Input.dispatchDragEvent", {"type": kind, **point, "data": data})
    protocol.detach()


def test_files_dropped_on_an_upload_s_area_go_as_files_chosen_and_are_refused_as_they_are(
    browser: Browser, tmp_path: Path
) -> None:
    for name in ("roads.shp", "roads.dbf", "rivers.shp", "notes.txt", "flows.csv", "rates.csv"):
        (tmp_path / name).write_bytes(b"1")
    with _serve(_DropAreasApp().create_starlette_app()) as url:
        context = browser.new_context(base_url=url)
        page = context.new_page()
        page.goto("/")
        shapes = page.get_by_role("group", name="Shapes")
        expect(shapes).to_contain_text("The .shp, .shx and .dbf files, or their folder")

        _drop(shapes, [tmp_path / "roads.shp"], drop=False)
        expect(shapes).to_have_attribute("data-drag-over", "")
        with _posted(page):
            _drop(shapes, [tmp_path / "roads.shp", tmp_path / "roads.dbf"])
        expect(shapes).to_contain_text("2 files")
        expect(shapes).not_to_have_attribute("data-drag-over", "")

        # refused together, as a choice is: the files kept stay
        with _posted(page):
            _drop(shapes, [tmp_path / "rivers.shp", tmp_path / "notes.txt"])
        # Chromium gives the files in an order of its own
        expect(page.get_by_role("alert")).to_contain_text(
            re.compile(
                r"Can't open '(rivers\.shp|notes\.txt)' and 1 other file: "
                r"expected a \.shp or \.shx or \.dbf file\."
            )
        )
        expect(shapes).to_contain_text("2 files")

        # an area without `multiple` takes one file: the page says so, which its picker can't
        dataset = page.get_by_role("group", name="Dataset")
        with _posted(page):
            _drop(dataset, [tmp_path / "flows.csv", tmp_path / "rates.csv"])
        expect(page.get_by_role("alert")).to_contain_text(
            re.compile(
                r"Can't open '(flows|rates)\.csv' and 1 other file: one file goes there at a time\."
            )
        )
        with _posted(page):
            _drop(dataset, [tmp_path / "flows.csv"])
        expect(dataset).to_contain_text("flows.csv")
        context.close()


def test_a_folder_dropped_on_an_upload_s_area_gives_its_files_of_its_types_then_its_folders(
    browser: Browser, tmp_path: Path
) -> None:
    survey = tmp_path / "survey"
    for name in ("roads.shx", "roads.shp", "notes.txt", ".draft.shp", "a parts/roads.dbf"):
        (survey / name).parent.mkdir(parents=True, exist_ok=True)
        (survey / name).write_bytes(b"1")
    # over the limit of a choice, 5 MiB: the reading stops there
    large = tmp_path / "large"
    large.mkdir()
    (large / "roads.shp").write_bytes(b"#" * (6 * 1024 * 1024))
    app = _DropAreasApp()
    with _serve(app.create_starlette_app()) as url:
        context = browser.new_context(base_url=url)
        page = context.new_page()
        page.goto("/")
        shapes = page.get_by_role("group", name="Shapes")

        with _posted(page):
            _drop(shapes, [survey])
        expect(shapes).to_contain_text("3 files")
        # its own files first, by their names, then its folders': as on Qt and Textual
        (main_view,) = app.session_views
        assert [file.path.name for file in main_view.form.shapes.files] == [
            "roads.shp",
            "roads.shx",
            "roads.dbf",
        ]

        with _posted(page):
            _drop(shapes, [large])
        expect(page.get_by_role("alert")).to_contain_text(
            "Can't open 'large': the folder's .shp or .shx or .dbf files are larger than 5 MiB"
            " together."
        )
        expect(shapes).to_contain_text("3 files")
        context.close()


def test_a_server_of_one_user_sends_a_choice_and_a_folder_of_any_size(
    browser: Browser, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Over the limit of a served app, 5 MiB, which the page refuses (the tests above)."""
    monkeypatch.setattr("composeui.core.client._Current.capabilities", None)  # restored after
    large = [tmp_path / "large.shp", tmp_path / "large.dbf"]
    for path in large:
        path.write_bytes(b"#" * (3 * 1024 * 1024))
    folder = tmp_path / "folder"
    folder.mkdir()
    (folder / "roads.shp").write_bytes(b"#" * (6 * 1024 * 1024))
    app = _DropAreasApp(WebSettings(client=ClientCapabilities.local()))
    with _serve(app.create_starlette_app()) as url:
        context = browser.new_context(base_url=url)
        page = context.new_page()
        page.goto("/")
        shapes = page.get_by_role("group", name="Shapes")
        (main_view,) = app.session_views

        with _posted(page):
            shapes.locator('input[type="file"]').set_input_files(large)
        expect(shapes).to_contain_text("2 files")
        assert [file.path.name for file in main_view.form.shapes.files] == [
            "large.shp",
            "large.dbf",
        ]

        with _posted(page):
            _drop(shapes, [folder])
        expect(shapes).not_to_contain_text("2 files")
        assert [file.path.name for file in main_view.form.shapes.files] == ["roads.shp"]
        expect(page.get_by_role("alert")).to_have_count(0)
        context.close()


def test_an_error_stays_in_view_as_the_page_scrolls_until_the_user_closes_it(
    pipe_page: Page, tmp_path: Path
) -> None:
    page = pipe_page
    page.set_viewport_size({"width": 800, "height": 400})
    page.goto("/")
    study = tmp_path / "broken.pipe"
    study.write_text("not a study", encoding="utf-8")

    with page.expect_response(lambda response: response.url.endswith("/_composeui/state")):
        page.locator('input[type="file"][accept=".pipe"]').set_input_files(study)
    alert = page.get_by_role("alert")
    expect(alert).to_contain_text("Can't open 'broken.pipe'")
    for _ in range(100):  # the wheel doesn't wait for the scroll
        if page.evaluate("window.scrollY") > 300:  # past where the alert first showed
            break
        page.mouse.wheel(0, 200)

    assert page.evaluate("window.scrollY") > 300
    expect(alert).to_be_in_viewport(ratio=1)
    with _posted(page):
        alert.get_by_role("button", name="Close").click()
    expect(alert).to_be_hidden()


@define_view
class _PicturesInColumnMainView(MainView):
    logo: ImageView = child(
        ImageView,
        image=Path(composeui.__file__).parent / "images" / "composeui.svg",
        description="ComposeUI's logo",
        height=48,
    )
    banner: ImageView = child(ImageView, description="A wide banner")


def test_images_from_files_keep_their_proportions_in_a_column(
    browser: Browser, tmp_path: Path
) -> None:
    banner = tmp_path / "banner.svg"
    banner.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="400">'
        '<rect width="1600" height="400" fill="gray"/></svg>',
        encoding="utf-8",
    )

    def build() -> _PicturesInColumnMainView:
        main_view = _PicturesInColumnMainView()
        main_view.banner.image = banner
        return main_view

    app = WebApplication(build_main_view=build).create_starlette_app()
    with _serve(app) as url:
        context = browser.new_context(base_url=url)
        page = context.new_page()
        page.goto("/")
        logo = page.get_by_role("img", name="ComposeUI's logo")
        wide = page.get_by_role("img", name="A wide banner")
        # drawn, so the policy and the session's cookie let them through
        expect(logo).not_to_have_js_property("naturalWidth", 0)
        expect(wide).not_to_have_js_property("naturalWidth", 0)
        # a column of the page stretches its views: the logo keeps to its height, at its
        # proportions, and the banner, wider than the column, shrinks in its own
        assert logo.evaluate("image => [image.clientWidth, image.clientHeight]") == [48, 48]
        assert wide.evaluate("image => image.clientWidth < image.naturalWidth")
        shrunk = wide.evaluate(
            "image => image.clientHeight / image.clientWidth"
            " - image.naturalHeight / image.naturalWidth"
        )
        assert abs(shrunk) < 0.01
        context.close()


def test_a_move_of_a_slider_brings_a_new_figure(browser: Browser) -> None:
    """The notebook's journey: the page's poller brings the task's image to the page."""
    # it needs Polars and Matplotlib
    analysis_app = pytest.importorskip("examples.earthquakes.analysis_app")
    app = WebApplication(build_main_view=analysis_app.AnalysisApp).create_starlette_app()
    with _serve(app) as url:
        context = browser.new_context(base_url=url)
        page = context.new_page()
        page.goto("/")
        figure = page.get_by_role("img", name="The b-value by magnitude of completeness")
        # drawn, so the policy and the session's cookie let it through
        expect(figure).not_to_have_js_property("naturalWidth", 0)
        first = figure.get_attribute("src")
        assert first is not None

        page.get_by_role("slider", name="Magnitude of completeness").press("ArrowRight")

        expect(figure).not_to_have_attribute("src", first)
        expect(figure).not_to_have_js_property("naturalWidth", 0)
        context.close()


def test_a_user_uploads_a_file_filters_its_rows_and_downloads_those_shown(
    browser: Browser, tmp_path: Path
) -> None:
    """The example's journey: the page's poller alone brings the job's result to the page."""
    explorer = pytest.importorskip("examples.dataexplorer")  # it needs Polars
    data = tmp_path / "trips.csv"
    data.write_text("base,count\nB02512,1\nB02764,2\nB02764,3\n", encoding="utf-8")
    app = WebApplication(build_main_view=explorer.DataExplorerMainView).create_starlette_app()
    with _serve(app) as url:
        context = browser.new_context(base_url=url)
        page = context.new_page()
        _intercept_file_choosers(page)
        page.goto("/")
        expect(
            page.get_by_text("Choose a CSV or Parquet file, or open the earthquake catalogue.")
        ).to_be_visible()
        export = page.get_by_role("link", name="Export CSV")
        expect(export).to_be_hidden()

        with page.expect_file_chooser() as chooser:
            page.get_by_role("button", name="Choose a data file").click()
        chooser.value.set_files(data)

        expect(page.get_by_role("cell", name="B02512")).to_be_visible()
        expect(page.get_by_role("cell", name="B02764")).to_have_count(2)
        expect(page.get_by_text("Filter the rows, then export those shown as CSV.")).to_be_visible()
        # a tab that the poller's answer filled while hidden shows its rows once clicked
        page.get_by_role("tab", name="Summary").click()
        expect(page.get_by_role("cell", name="Int64")).to_be_visible()  # the type of count
        page.get_by_role("tab", name="Rows").click()
        search = page.get_by_role("searchbox", name="Search")
        search.press_sequentially("B02764")
        expect(page.get_by_role("cell", name="B02512")).to_have_count(0)
        expect(search).to_have_value("B02764")

        with page.expect_download() as download:
            export.click()
        assert download.value.suggested_filename == "trips-filtered.csv"
        saved = Path(download.value.path()).read_text(encoding="utf-8").splitlines()
        assert saved == ["base,count", "B02764,2", "B02764,3"]
        context.close()


def test_a_picked_file_is_uploaded_and_shown(help_page: Page, tmp_path: Path) -> None:
    page = help_page
    _intercept_file_choosers(page)
    page.goto("/")
    markdown = page.locator(".cui-markdown")
    expect(markdown.get_by_role("heading", name="Help")).to_be_visible()
    notes = tmp_path / "notes.md"
    notes.write_text("# Notes\n\n- a picked file\n", encoding="utf-8")

    # its shortcut opens the browser's picker, which offers Markdown files
    with page.expect_file_chooser() as chooser:
        page.keyboard.press("Alt+Shift+KeyH")  # Ctrl+H, on the web
    with _posted(page):
        chooser.value.set_files(notes)
    expect(markdown.get_by_role("heading", name="Notes")).to_be_visible()
    expect(markdown.get_by_text("a picked file")).to_be_visible()
    # emptied once sent: picking the same file again uploads it again
    picker = page.locator('input[type="file"][accept=".md,.markdown"]')
    expect(picker).to_have_value("")
    notes.write_text("# Notes again\n", encoding="utf-8")
    with _posted(page):
        picker.set_input_files(notes)
    expect(markdown.get_by_role("heading", name="Notes again")).to_be_visible()
    # past the body's limit: the server would answer 413, which shows nothing
    huge = tmp_path / "huge.md"
    with huge.open("wb") as file:
        file.truncate(2 * WebSettings().max_upload_size)
    with _posted(page):
        picker.set_input_files(huge)
    expect(page.get_by_role("alert")).to_contain_text("'huge.md': the file is larger than 5 MiB.")
    expect(markdown.get_by_role("heading", name="Notes again")).to_be_visible()


def test_open_says_that_a_study_is_too_large_whatever_its_size(page: Page, tmp_path: Path) -> None:
    """Past the body's limit too: the server would answer 413, which shows nothing."""
    huge = tmp_path / "huge.hello"
    with huge.open("wb") as file:
        file.truncate(2 * WebSettings().max_study_size)
    page.goto("/")
    picker = page.get_by_label("Open")

    picker.set_input_files(huge)

    expect(page.get_by_role("alert")).to_contain_text(
        "'huge.hello': the file is larger than 5 MiB."
    )
    # emptied once sent: the browser tells of no change when the user picks the same file again
    expect(picker).to_have_value("")


def _main_view_sharing_a_shortcut() -> RibbonMainView:
    """Build a ribbon whose Run has the shortcut of Mesh, in a hidden group before it."""
    main_view = RibbonMainView()
    main_view.ribbon.project.geometry.is_visible = False
    main_view.ribbon.compute.run.run.shortcut = main_view.ribbon.project.geometry.mesh.shortcut
    return main_view


def test_a_shortcut_runs_the_action_shown_not_a_hidden_one_before_it(browser: Browser) -> None:
    app = WebApplication(build_main_view=_main_view_sharing_a_shortcut)
    with _serve(app.create_starlette_app()) as url:
        context = browser.new_context(base_url=url)
        page = context.new_page()
        page.goto("/")
        # the list of a ribbon's tab is closed: its shown action runs all the same
        expect(page.get_by_text("Run", exact=True).last).to_be_hidden()

        with _posted(page):
            page.keyboard.press("Alt+Shift+KeyM")
        expect(page.get_by_text("Ran")).to_be_visible()
        context.close()


def test_a_dialog_opens_as_a_modal_and_closes_on_its_answer(dialogs_page: Page) -> None:
    page = dialogs_page
    page.goto("/")
    name = page.get_by_text("Ada")
    dialog = page.get_by_role("dialog", name="Clear the name")
    expect(dialog).to_be_hidden()

    with _posted(page):
        page.keyboard.press("Alt+Shift+KeyL")  # the Clear action
    expect(dialog).to_be_visible()
    expect(dialog).to_have_js_property("open", value=True)
    clear = dialog.get_by_role("button", name="Clear")
    expect(clear).to_be_focused()

    with _posted(page):
        page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    expect(name).to_be_visible()

    # Escape as soon as it shows: it posts all the same
    with _posted(page):
        page.keyboard.press("Alt+Shift+KeyL")
    expect(dialog).to_be_visible()
    with _posted(page):
        page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    expect(name).to_be_visible()

    with _posted(page):
        page.keyboard.press("Alt+Shift+KeyL")
    with _posted(page):
        clear.click()
    expect(dialog).to_be_hidden()
    expect(name).to_be_hidden()


def test_a_dialog_keeps_a_hairline_on_the_dark_page(
    browser: Browser, dialogs_base_url: str
) -> None:
    # in the dark theme, the veil can't darken the black page: the hairline sets the box apart
    context = browser.new_context(base_url=dialogs_base_url, color_scheme="dark")
    page = context.new_page()
    page.goto("/")
    with _posted(page):
        page.keyboard.press("Alt+Shift+KeyL")  # the Clear action
    box = page.get_by_role("dialog", name="Clear the name").locator(".modal-box")
    expect(box).to_be_visible()
    border = box.evaluate(
        "box => [getComputedStyle(box).borderTopWidth, getComputedStyle(box).borderTopColor,"
        " getComputedStyle(box).backgroundColor]"
    )
    context.close()
    width, color, background = border
    assert width == "1px"
    assert color != background


def test_a_dialog_of_a_record_added_since_the_page_opens_and_goes_with_its_record(
    browser: Browser,
) -> None:
    with _serve(WebApplication(build_main_view=HolderMainView).create_starlette_app()) as url:
        context = browser.new_context(base_url=url)
        page = context.new_page()
        page.goto("/")

        # the record and its question arrive together, the question added to the page
        with _posted(page):
            page.get_by_role("button", name="Add a machine").click()
        dialog = page.get_by_role("dialog").filter(has_text="Delete the machine?")
        expect(dialog).to_be_visible()
        expect(dialog).to_have_js_property("open", value=True)
        expect(page.get_by_text("Machine 1")).to_be_attached()

        with _posted(page):
            dialog.get_by_role("button", name="OK").click()
        expect(page.get_by_text("Machine 1")).not_to_be_attached()
        expect(dialog).not_to_be_attached()
        context.close()


class _BusyDialogsApp(WebApplication[DialogsMainView]):
    """The dialogs app, its dialog disabled: its answer would be ignored."""

    def __init__(self) -> None:
        super().__init__(build_main_view=DialogsMainView)

    @override
    def setup_session(self, main_view: DialogsMainView) -> None:
        main_view.confirm_clear.is_enabled = False


def test_escape_leaves_a_disabled_dialog_open(browser: Browser) -> None:
    with _serve(_BusyDialogsApp().create_starlette_app()) as url:
        context = browser.new_context(base_url=url)
        page = context.new_page()
        page.goto("/")
        dialog = page.get_by_role("dialog", name="Clear the name")
        with _posted(page):
            page.keyboard.press("Alt+Shift+KeyL")
        expect(dialog).to_be_visible()

        # the browser refuses only the first `cancel`, then closes it all the same
        for _ in range(3):
            page.keyboard.press("Escape")
            expect(dialog).to_have_js_property("open", value=True)
        expect(dialog).to_be_visible()
        context.close()


class _LongButtonsApp(WebApplication[LongButtonsMainView]):
    """Dialogs whose buttons are too wide for one line, the one named open."""

    def __init__(self, dialog_name: str) -> None:
        super().__init__(build_main_view=LongButtonsMainView)
        self.dialog_name = dialog_name

    @override
    def setup_session(self, main_view: LongButtonsMainView) -> None:
        getattr(main_view, self.dialog_name).open()


@pytest.mark.parametrize("dialog_name", ["leave", "question"])
def test_a_dialog_s_buttons_too_wide_for_one_line_wrap_inside_it(
    browser: Browser, dialog_name: str
) -> None:
    with (
        _serve(_LongButtonsApp(dialog_name).create_starlette_app()) as url,
        browser.new_context(base_url=url, viewport={"width": 480, "height": 800}) as context,
    ):
        page = context.new_page()
        page.goto("/")
        dialog = page.get_by_role("dialog", name="Leave the study")
        expect(dialog).to_be_visible()
        box = _box(dialog.locator(".modal-box"))
        for button in dialog.get_by_role("button").all():
            inside = _box(button)
            assert box["x"] <= inside["x"]
            assert inside["x"] + inside["width"] <= box["x"] + box["width"]


def _box(locator: Locator) -> FloatRect:
    """Where `locator`'s element is on the page, now."""
    box = locator.bounding_box()
    assert box is not None
    return box


def test_views_that_fill_take_the_window_s_height_and_keep_some_in_a_short_one(
    fill_page: Page,
) -> None:
    page = fill_page
    page.set_viewport_size({"width": 1000, "height": 700})
    page.goto("/tabs")
    log = page.get_by_role("tabpanel").locator("pre")

    # the page is the window's height, the log down to the status bar's room
    expect(log).to_be_visible()
    assert page.evaluate("document.documentElement.scrollHeight") == 700
    log_box = _box(log)
    assert log_box["y"] + log_box["height"] > 700 - 150

    # a splitter's pane: the log in it as tall as the page leaves it
    page.goto("/panes")
    pane_box = _box(page.locator("pre"))
    assert pane_box["y"] + pane_box["height"] > 700 - 150

    # a short window: the log keeps its least height, and the page scrolls
    page.set_viewport_size({"width": 1000, "height": 300})
    page.goto("/tabs")
    assert _box(log)["height"] > 200
    assert page.evaluate("document.documentElement.scrollHeight") > 300


def test_tabs_and_a_splitter_that_fill_stay_in_their_card_when_the_window_is_too_small(
    fill_page: Page,
) -> None:
    page = fill_page
    card = page.locator('[data-cui="card"]')

    # a short window: the log keeps its least height under the tab bar, in the card
    page.set_viewport_size({"width": 1000, "height": 300})
    page.goto("/tabs")
    log = _box(page.get_by_role("tabpanel").locator("pre"))
    assert log["height"] > 200
    assert log["y"] + log["height"] <= _box(card)["y"] + _box(card)["height"]

    # a narrow window: the panes stack, each keeps its least height, in the card
    page.set_viewport_size({"width": 500, "height": 700})
    page.goto("/panes")
    panes = page.locator("[data-pane]")
    assert _box(panes.nth(0))["height"] > 200
    last = _box(panes.last)
    assert last["y"] + last["height"] <= _box(card)["y"] + _box(card)["height"]


def test_a_row_and_a_column_that_fill_take_the_window_s_height_and_stack_in_a_narrow_one(
    fill_page: Page,
) -> None:
    page = fill_page
    page.set_viewport_size({"width": 1000, "height": 700})
    page.goto("/runs")
    history = page.locator("pre").first
    log = page.get_by_role("tabpanel").locator("pre")
    count = page.get_by_text("2 runs")

    # the history beside the chosen run, the log under its outcome: each down to the status
    # bar's room, the page the window's height
    expect(log).to_be_visible()
    assert page.evaluate("document.documentElement.scrollHeight") == 700
    for pre in (history, log):
        box = _box(pre)
        assert box["y"] + box["height"] > 700 - 150
    # the count keeps its own height, at the row's top
    assert _box(count)["height"] < 50

    # stacked on a narrow window: each keeps its least height, in order, and the page scrolls
    page.set_viewport_size({"width": 500, "height": 700})
    history_box, count_box = _box(history), _box(count)
    assert history_box["height"] > 200
    assert _box(log)["height"] > 200
    assert history_box["y"] + history_box["height"] < count_box["y"]
    log_box, card_box = _box(log), _box(page.locator('[data-cui="card"]'))
    assert log_box["y"] + log_box["height"] <= card_box["y"] + card_box["height"]
    assert page.evaluate("document.documentElement.scrollHeight") > 700


@pytest.fixture(scope="module")
def least_base_url() -> Iterator[str]:
    """Serve an app whose views fill with a least height of its own, for the whole module."""
    with _serve(WebApplication(build_main_view=LeastMainView).create_starlette_app()) as url:
        yield url


@pytest.mark.parametrize("route", LEAST_ROUTES)
def test_a_view_that_fills_keeps_its_least_height_and_the_page_scrolls(
    browser: Browser, least_base_url: str, route: str
) -> None:
    with browser.new_context(base_url=least_base_url) as context:
        page = context.new_page()
        page.set_viewport_size({"width": 1366, "height": 768})
        page.goto(f"/{route}")
        log = page.locator('[data-cui="console"]:visible').first
        card = page.locator('[data-cui="card"]')

        # a short window: the log is as tall as asked, in the card, and the page scrolls
        assert _box(log)["height"] == pytest.approx(LEAST_HEIGHT, abs=1)
        assert page.evaluate("document.documentElement.scrollHeight") > 768
        log_box, card_box = _box(log), _box(card)
        assert log_box["y"] + log_box["height"] <= card_box["y"] + card_box["height"]

        # a narrow one, where a row and a splitter stack: the same
        page.set_viewport_size({"width": 500, "height": 768})
        assert _box(log)["height"] > LEAST_HEIGHT / 3
        last_box = _box(page.locator('[data-cui="console"]:visible').last)
        card_box = _box(card)
        assert last_box["y"] + last_box["height"] <= card_box["y"] + card_box["height"]

        # a tall one: the log grows past it, and the page is the window's height
        page.set_viewport_size({"width": 1366, "height": 1500})
        assert _box(log)["height"] > 2 * LEAST_HEIGHT
        assert page.evaluate("document.documentElement.scrollHeight") == 1500


@pytest.fixture
def hidden_fill_page(browser: Browser, hidden_fill_base_url: str) -> Iterator[Page]:
    """Open the app whose views that would fill are hidden like `page`, in a session of its own."""
    context = browser.new_context(base_url=hidden_fill_base_url)
    page = context.new_page()
    yield page
    context.close()


def test_a_hidden_view_that_fills_leaves_its_share_of_a_row_that_fills(
    hidden_fill_page: Page,
) -> None:
    page = hidden_fill_page
    page.set_viewport_size({"width": 1280, "height": 800})
    page.goto("/row")
    shown = page.locator("pre:visible")
    row = page.locator('[data-cui="horizontal"]')

    # the console shown spans the row, inset alike both sides, and fills its height
    expect(shown).to_have_count(1)
    row_box, shown_box = _box(row), _box(shown)
    assert shown_box["x"] - row_box["x"] < 50
    assert shown_box["x"] + shown_box["width"] == pytest.approx(
        row_box["x"] + row_box["width"] - (shown_box["x"] - row_box["x"]), abs=1
    )
    assert shown_box["height"] > 300


def test_a_hidden_view_that_fills_a_page_leaves_no_room_above_the_next_view(
    hidden_fill_page: Page,
) -> None:
    page = hidden_fill_page
    page.set_viewport_size({"width": 1280, "height": 800})
    page.goto("/alone")
    run = page.get_by_role("button", name="Run")

    # the button stands where the hidden console would: at the top of the page's card
    expect(run).to_be_visible()
    assert _box(run)["y"] - _box(page.locator('[data-cui="card"]'))["y"] < 100


def test_a_horizontal_view_shares_the_row_by_stretch(horizontal_page: Page) -> None:
    page = horizontal_page
    page.set_viewport_size({"width": 1000, "height": 600})
    page.goto("/")
    narrow = page.get_by_role("table").filter(has_text="Narrow").bounding_box()
    wide = page.get_by_role("table").filter(has_text="Wide").bounding_box()
    assert narrow is not None
    assert wide is not None

    assert narrow["y"] == wide["y"]
    assert narrow["x"] + narrow["width"] < wide["x"]
    assert wide["width"] == pytest.approx(3 * narrow["width"], rel=0.02)
    # the hidden table takes no share: the two shown span the row, inset alike both sides
    assert wide["x"] + wide["width"] == pytest.approx(1000 - narrow["x"], abs=1)


def test_a_file_upload_among_buttons_takes_only_its_button_s_width(
    browser: Browser, tmp_path: Path
) -> None:
    # an app's own rule for its inputs, which comes after ComposeUI's in no layer
    (tmp_path / "inputs.css").write_text("input { display: inline-block; }\n")
    style = WebStyle(folder=tmp_path, stylesheets=("inputs.css",))
    app = WebApplication(build_main_view=ImportMainView, style=style)
    with _serve(app.create_starlette_app()) as url:
        context = browser.new_context(base_url=url)
        page = context.new_page()
        page.goto("/")
        add = page.get_by_role("button", name="Add").bounding_box()
        browse = page.get_by_role("button", name="Import")
        edit = page.get_by_role("button", name="Edit").bounding_box()
        upload = page.get_by_role("group").filter(has=browse)
        group = upload.bounding_box()
        button = browse.bounding_box()
        assert add is not None
        assert edit is not None
        assert group is not None
        assert button is not None

        # the browser's own file input never shows, nor its "No file chosen"
        expect(upload.locator('input[type="file"]')).to_be_hidden()
        # no name, no room for it: as far from the next button as from the one before
        assert group["width"] == pytest.approx(button["width"], abs=0.5)
        assert edit["x"] - (group["x"] + group["width"]) == pytest.approx(
            group["x"] - (add["x"] + add["width"]), abs=0.5
        )
        context.close()


def test_a_narrow_horizontal_view_stacks_its_views(horizontal_page: Page) -> None:
    page = horizontal_page
    narrow = page.get_by_role("table").filter(has_text="Narrow")
    wide = page.get_by_role("table").filter(has_text="Wide")
    page.set_viewport_size({"width": 500, "height": 600})
    page.goto("/")

    narrow_box, wide_box = _box(narrow), _box(wide)
    # in order, one above the other, each as wide as the row
    assert wide_box["y"] > narrow_box["y"] + narrow_box["height"]
    assert (wide_box["x"], wide_box["width"]) == (narrow_box["x"], narrow_box["width"])

    page.set_viewport_size({"width": 1000, "height": 600})
    narrow_box, wide_box = _box(narrow), _box(wide)
    assert narrow_box["y"] == wide_box["y"]
    assert wide_box["width"] == pytest.approx(3 * narrow_box["width"], rel=0.02)


def test_buttons_with_no_share_pack_at_their_row_s_start_or_end(buttons_page: Page) -> None:
    page = buttons_page
    page.set_viewport_size({"width": 1000, "height": 600})
    page.goto("/")
    boxes = {}
    for name in ("Add", "Remove", "Cancel", "Save"):
        # the view's own: the header has a Save button too
        box = page.locator("main").get_by_role("button", name=name).bounding_box()
        assert box is not None
        boxes[name] = box
    add, remove, cancel, save = boxes.values()

    # as wide as their text, side by side
    assert add["width"] < 200
    assert 0 < remove["x"] - (add["x"] + add["width"]) < 40
    # each row spans the column: one starts where the other ends
    assert cancel["x"] > remove["x"] + remove["width"]
    assert save["x"] + save["width"] == pytest.approx(1000 - add["x"], abs=1)


def test_buttons_with_no_share_wrap_onto_lines_as_wide_as_their_row(
    many_buttons_page: Page,
) -> None:
    page = many_buttons_page
    # wider than 42rem: a row with a share stays a row, its buttons' cell beside the label
    page.set_viewport_size({"width": 800, "height": 900})
    page.goto("/")
    main = page.locator("main")
    texts = ("Run", "Stop", "Reload", "Preview", "Profiles", "Export", "Open folder", "Help")
    # the start row's buttons, the end row's, then those beside a label
    buttons = main.get_by_role("button").filter(has_text=re.compile("|".join(texts)))
    expect(buttons).to_have_count(3 * len(texts))
    boxes = [_box(buttons.nth(index)) for index in range(3 * len(texts))]
    below = _box(main.get_by_text("Below the buttons"))

    # no button out of the page: the page doesn't scroll sideways
    assert page.evaluate("document.documentElement.scrollWidth") == 800
    bottom = 0.0
    rows = [boxes[start : start + len(texts)] for start in range(0, len(boxes), len(texts))]
    for row, packed_at_end in zip(rows, (False, True, False)):
        first, last = row[0], row[-1]
        assert all(box["x"] >= 0 for box in row)
        # side by side, the last ones on another line, below the row above
        assert row[1]["y"] == first["y"]
        assert last["y"] > first["y"] + first["height"]
        assert first["y"] >= bottom
        bottom = last["y"] + last["height"]
        if packed_at_end:
            # the line ends as far from the page's edge as a start row's line starts
            assert last["x"] + last["width"] == pytest.approx(800 - boxes[0]["x"], abs=1)
    # a note longer than the row wraps within it, its button beside or below it
    note = _box(main.get_by_text("A status note longer than its row.", exact=False))
    retry = _box(main.get_by_role("button", name="Retry"))
    assert note["x"] + note["width"] <= 800 - boxes[0]["x"] + 1
    # on several lines: taller than the one-line label below
    assert note["height"] > below["height"]
    assert retry["x"] + retry["width"] <= 800 - boxes[0]["x"] + 1
    assert below["y"] >= max(box["y"] + box["height"] for box in (note, retry))


def test_a_row_puts_a_view_shorter_than_it_at_its_middle_or_bottom(aligned_page: Page) -> None:
    page = aligned_page
    page.set_viewport_size({"width": 1000, "height": 800})
    page.goto("/")
    main = page.locator("main")
    # the rows' own: the header has a Save button too. A note's cell, as tall as its line:
    # the text's own box is shorter, above the line's room for letters below the baseline
    notes = main.get_by_text("Unsaved changes", exact=True).locator("xpath=..")
    saves = main.get_by_role("button", name="Save", exact=True)
    expect(notes).to_have_count(4)
    centered, end, shared, beside_hidden = (
        (_box(notes.nth(index)), _box(saves.nth(index))) for index in range(4)
    )
    # the shared row's note takes its free width: the row spans from its left to the right
    left, right = shared[0]["x"], shared[1]["x"] + shared[1]["width"]

    for note, save in (centered, shared, beside_hidden):
        assert note["height"] < save["height"]
        assert note["y"] + note["height"] / 2 == pytest.approx(
            save["y"] + save["height"] / 2, abs=1
        )
    note, save = end
    assert note["y"] + note["height"] == pytest.approx(save["y"] + save["height"], abs=1)
    assert note["x"] == left
    for note, save in (centered, beside_hidden):
        assert note["x"] - left == pytest.approx(right - (save["x"] + save["width"]), abs=1)

    # narrower than 42rem, a row with a share stacks its views at the column's left
    page.set_viewport_size({"width": 500, "height": 800})
    note, save = (_box(locator.nth(2)) for locator in (notes, saves))
    assert save["y"] >= note["y"] + note["height"]
    assert save["x"] == note["x"]


def test_a_vertical_view_stacks_its_views_at_its_top(vertical_page: Page) -> None:
    page = vertical_page
    page.set_viewport_size({"width": 1000, "height": 600})
    page.goto("/")
    table = page.get_by_role("table").filter(has_text="Short").bounding_box()
    button = page.get_by_role("button", name="Add").bounding_box()
    tall = page.get_by_role("table").filter(has_text="Tall").bounding_box()
    assert table is not None
    assert button is not None
    assert tall is not None

    assert table["y"] == tall["y"]
    # the views are apart by the row's gap between its cells, nothing more
    assert button["y"] - (table["y"] + table["height"]) == pytest.approx(
        tall["x"] - (table["x"] + table["width"]), abs=1
    )
    # next to a taller table, the column's spare height is left below its views
    assert button["y"] + button["height"] < tall["y"] + tall["height"]


def test_a_grid_view_places_its_views_in_equally_wide_columns(grid_page: Page) -> None:
    page = grid_page
    page.set_viewport_size({"width": 1000, "height": 600})
    page.goto("/")
    first = page.get_by_role("table").filter(has_text="First").bounding_box()
    button = page.get_by_role("button", name="Add").bounding_box()
    spanning = page.get_by_role("table").filter(has_text="Spanning").bounding_box()
    assert first is not None
    assert button is not None
    assert spanning is not None
    # within 2px: a table is inset in its cell by its border, the button isn't
    gap = (spanning["width"] - 3 * first["width"]) / 2

    assert first["y"] == pytest.approx(button["y"], abs=1)
    assert gap > 0
    # the hidden table's column is kept: the button is in the third one
    assert button["x"] - first["x"] == pytest.approx(2 * (first["width"] + gap), abs=2)
    # as wide as its text, unlike the table filling its column
    assert button["width"] < first["width"] / 2
    # the next row starts below the taller of the views above it, spanning the columns
    assert spanning["y"] - (first["y"] + first["height"]) == pytest.approx(gap, abs=2)
    assert spanning["x"] + spanning["width"] == pytest.approx(1000 - first["x"], abs=1)


def test_a_narrow_grid_view_stacks_its_views_row_by_row(grid_page: Page) -> None:
    page = grid_page
    tables = page.get_by_role("table")
    views = (
        tables.filter(has_text="First"),
        page.get_by_role("button", name="Add"),
        tables.filter(has_text="Spanning"),
    )
    page.set_viewport_size({"width": 500, "height": 600})
    page.goto("/")

    first, button, spanning = (_box(view) for view in views)
    # in order, one above the other, at the column's start, the tables as wide as it
    assert first["y"] + first["height"] < button["y"]
    assert button["y"] + button["height"] < spanning["y"]
    assert button["x"] == pytest.approx(first["x"], abs=1)
    assert spanning["width"] == first["width"]

    page.set_viewport_size({"width": 1000, "height": 600})
    first, button, spanning = (_box(view) for view in views)
    # back in their cells
    assert first["y"] == pytest.approx(button["y"], abs=1)
    assert spanning["width"] > 2 * first["width"]


@define_view
class _FieldGrid(GridView):
    """Fields alone in four columns, a hidden one among them."""

    width: FormInputView = grid_cell((0, 0), FormInputView, label="Width")
    hidden: FormInputView = grid_cell((0, 1), FormInputView, label="Hidden", is_visible=False)
    depth: FormInputView = grid_cell((0, 2), FormInputView, label="Depth")
    height: FormInputView = grid_cell((0, 3), FormInputView, label="Height")
    power: FormInputView = grid_cell((1, 0), FormInputView, label="Power")


@define_view
class _LimitsGrid(GridView):
    """A column of least values and one of greatest: a field in the other one would mislead."""

    low_x: FormInputView = grid_cell((0, 0), FormInputView, label="Least x")
    high_x: FormInputView = grid_cell((0, 1), FormInputView, label="Most x", is_visible=False)
    low_y: FormInputView = grid_cell((1, 0), FormInputView, label="Least y")
    high_y: FormInputView = grid_cell((1, 1), FormInputView, label="Most y")
    # hidden, it needs no line of its own: the others keep their columns
    dates: FormDateRangeInputView = grid_cell(
        (2, 0), FormDateRangeInputView, label="Dates", is_visible=False
    )


@define_view
class _PointsGrid(GridView):
    """Three columns, with an empty cell and a hidden field."""

    x: FormInputView = grid_cell((0, 0), FormInputView, label="Point x")
    y: FormInputView = grid_cell((0, 1), FormInputView, label="Point y", is_visible=False)
    z: FormInputView = grid_cell((0, 2), FormInputView, label="Point z")
    size: FormInputView = grid_cell((1, 1), FormInputView, label="Point size")


@define_view
class _WideFieldsGrid(GridView):
    """Two columns, with fields too wide for one of 11rem."""

    first: FormInputView = grid_cell((0, 0), FormInputView, label="First")
    period: FormDateRangeInputView = grid_cell((0, 1), FormDateRangeInputView, label="Period")
    second: FormInputView = grid_cell((1, 0), FormInputView, label="Second")
    third: FormInputView = grid_cell((1, 1), FormInputView, label="Third")
    fourth: FormInputView = grid_cell((2, 0), FormInputView, label="Fourth")
    mesh: FormFileUploadView = grid_cell((2, 1), FormFileUploadView, label="Mesh")
    note: FormInputView = grid_cell(GridPosition(3, 0, column_span=2), FormInputView, label="Note")


@define_view
class _FieldRow(HorizontalView):
    """Fields alone, one twice as wide as another, a hidden one between them."""

    low: FormInputView = child(FormInputView, label="Low")
    unseen: FormInputView = child(FormInputView, label="Unseen", is_visible=False)
    high: FormInputView = attrs.field(
        default=child(FormInputView, label="High"), metadata={STRETCH: 2}
    )
    days: FormDateRangeInputView = child(FormDateRangeInputView, label="Days")


@define_view
class _FieldAndButton(GridView):
    name: FormInputView = grid_cell((0, 0), FormInputView, label="Name")
    find: ButtonView = grid_cell((0, 1), ButtonView, text="Find")


@define_view
class _FieldAndButtonRow(HorizontalView):
    place: FormInputView = child(FormInputView, label="Place")
    locate: ButtonView = child(ButtonView, text="Locate")


@define_view
class _FieldLayoutsMainView(MainView):
    web = WebPage(width=PageWidth.FULL)

    grid: _FieldGrid = child(_FieldGrid)
    limits: _LimitsGrid = child(_LimitsGrid)
    points: _PointsGrid = child(_PointsGrid)
    wide_fields: _WideFieldsGrid = child(_WideFieldsGrid)
    row: _FieldRow = child(_FieldRow)
    mixed_grid: _FieldAndButton = child(_FieldAndButton)
    mixed_row: _FieldAndButtonRow = child(_FieldAndButtonRow)


def _right_of(locator: Locator) -> float:
    box = _box(locator)
    return box["x"] + box["width"]


def _field_layouts_main_view() -> _FieldLayoutsMainView:
    main_view = _FieldLayoutsMainView()

    def drop_a_mesh() -> None:
        main_view.wide_fields.mesh.drop_area = True

    main_view.mixed_row.locate.clicked.connect(drop_a_mesh)
    return main_view


def test_a_narrow_grid_or_row_of_fields_alone_keeps_the_columns_that_fit(browser: Browser) -> None:
    app = WebApplication(build_main_view=_field_layouts_main_view).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        main = page.locator("main")

        def lines(*labels: str) -> list[list[str]]:
            """Get the fields of `labels` in the lines they are on, left to right."""
            found: dict[float, list[tuple[float, str]]] = {}
            for label in labels:
                box = _box(main.get_by_label(label, exact=True))
                found.setdefault(round(box["y"]), []).append((box["x"], label))
            return [[label for _, label in sorted(line)] for _, line in sorted(found.items())]

        def is_stacked(label: str, button: str) -> bool:
            field = _box(main.get_by_label(label, exact=True))
            below = _box(main.get_by_role("button", name=button))
            return below["y"] >= field["y"] + field["height"]

        def spans_the_line(field: Locator, page_width: int) -> bool:
            box = _box(field)
            left = _box(main.get_by_label("Width", exact=True))["x"]
            right = page_width - left
            return abs(box["x"] - left) <= 1 and abs(box["x"] + box["width"] - right) <= 1

        fields = ("Width", "Depth", "Height", "Power")
        limits = ("Least x", "Least y", "Most y")
        period, mesh, days = (
            main.get_by_role("group", name=name, exact=True) for name in ("Period", "Mesh", "Days")
        )
        note = main.get_by_label("Note", exact=True)

        # the wide field becomes a drop area after its grid is drawn
        main.get_by_role("button", name="Locate").click()
        expect(mesh).to_contain_text("Drop files here")

        # a phone, in the page's card: two columns would be narrower than 11rem
        page.set_viewport_size({"width": 430, "height": 900})
        assert lines(*fields) == [["Width"], ["Depth"], ["Height"], ["Power"]]
        assert lines("Low", "High") == [["Low"], ["High"]]

        # the hidden field leaves no hole
        page.set_viewport_size({"width": 500, "height": 900})
        assert lines(*fields) == [["Width", "Depth"], ["Height", "Power"]]
        assert lines("Low", "High") == [["Low", "High"]]
        # unless all the grid's own columns fit: each field then stays in its own
        assert lines(*limits) == [["Least x"], ["Least y", "Most y"]]
        # those too wide for a column, and one that spans them all
        assert all(spans_the_line(field, 500) for field in (period, mesh, note, days))

        # room for three columns: no more than the grid's own, and a row's line is full
        page.set_viewport_size({"width": 700, "height": 900})
        assert lines(*fields) == [["Width", "Depth", "Height"], ["Power"]]
        assert lines("Point x", "Point z", "Point size") == [["Point x", "Point z"], ["Point size"]]
        assert lines("First", "Second", "Third", "Fourth") == [
            ["First"],
            ["Second", "Third"],
            ["Fourth"],
        ]
        assert lines("Low", "High") == [["Low", "High"]]
        high = _box(main.get_by_label("High", exact=True))
        assert high["x"] + high["width"] == pytest.approx(_right_of(days), abs=1)
        # beside another view, a field stacks as before
        assert is_stacked("Name", "Find")
        assert is_stacked("Place", "Locate")

        # from 42rem, each in its cell, the hidden one's empty, and each with its share
        page.set_viewport_size({"width": 1000, "height": 900})
        assert lines(*fields) == [["Width", "Depth", "Height"], ["Power"]]
        width, depth = (_box(main.get_by_label(label, exact=True)) for label in ("Width", "Depth"))
        assert depth["x"] - width["x"] > 2 * width["width"]
        low, high = (_box(main.get_by_label(label, exact=True)) for label in ("Low", "High"))
        assert high["width"] == pytest.approx(2 * low["width"], abs=2)
        assert _box(days)["width"] == pytest.approx(low["width"], abs=2)
        assert high["x"] - (low["x"] + low["width"]) == pytest.approx(24, abs=1)
        assert not is_stacked("Name", "Find")


@define_view
class _FieldGroup(GroupFormView):
    start: FormInputView = child(FormInputView, label="Begin")
    skipped: FormInputView = child(FormInputView, label="Skipped", is_visible=False)
    stop: FormInputView = child(FormInputView, label="Finish")


@define_view
class _FieldForm(FormView):
    above: FormInputView = child(FormInputView, label="Above")
    absent: FormInputView = child(FormInputView, label="Absent", is_visible=False)
    below: FormInputView = child(FormInputView, label="Below")
    last: FormInputView = child(FormInputView, label="Last")


@define_view
class _HiddenFieldRow(HorizontalView):
    place: FormInputView = child(FormInputView, label="Place")
    gone: FormInputView = child(FormInputView, label="Gone", is_visible=False)
    locate: ButtonView = child(ButtonView, text="Locate")


@define_view
class _HiddenFieldsMainView(MainView):
    form: _FieldForm = child(_FieldForm)
    group: _FieldGroup = child(_FieldGroup)
    row: _HiddenFieldRow = child(_HiddenFieldRow)


def test_a_hidden_field_leaves_no_gap_until_it_is_shown(browser: Browser) -> None:
    def build() -> _HiddenFieldsMainView:
        main_view = _HiddenFieldsMainView()

        def show_absent() -> None:
            main_view.form.absent.is_visible = True

        main_view.row.locate.clicked.connect(show_absent)
        return main_view

    app = WebApplication(build_main_view=build).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.set_viewport_size({"width": 500, "height": 900})
        page.goto("/")
        main = page.get_by_role("main")

        def field(label: str) -> FloatRect:
            return _box(main.get_by_label(label, exact=True))

        locate = main.get_by_role("button", name="Locate")
        assert field("Below")["y"] - field("Above")["y"] == pytest.approx(
            field("Last")["y"] - field("Below")["y"], abs=1
        )
        assert field("Finish")["y"] == pytest.approx(field("Begin")["y"], abs=1)
        # stacked in a narrow row, with the row's gap alone between them
        place = field("Place")
        assert _box(locate)["y"] - (place["y"] + place["height"]) == pytest.approx(24, abs=1)

        # its fragment alone comes back: its row shows again
        locate.click()
        expect(main.get_by_label("Absent", exact=True)).to_be_visible()
        assert field("Above")["y"] < field("Absent")["y"] < field("Below")["y"]


def test_framed_rows_and_grids_reflow_with_the_space_inside_the_frame(browser: Browser) -> None:
    app = WebApplication(build_main_view=FramedMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.set_viewport_size({"width": 770, "height": 900})
        page.goto("/")
        row = page.get_by_role("group", name="Shape")
        expect(row).to_have_css("border-top-width", "1px")
        # The outside clears 42rem, but the space inside is still too narrow.
        assert _box(row)["width"] > 42 * 16
        narrow = row.get_by_role("table").filter(has_text="Narrow")
        wide = row.get_by_role("table").filter(has_text="Wide")
        first = page.get_by_role("table").filter(has_text="First")
        spanning = page.get_by_role("table").filter(has_text="Spanning")
        button = page.get_by_role("group").filter(has=first).get_by_role("button", name="Add")

        assert _box(narrow)["y"] < _box(wide)["y"]
        assert _box(first)["y"] < _box(button)["y"] < _box(spanning)["y"]
        assert _box(narrow)["width"] == _box(wide)["width"]
        assert _box(first)["width"] == _box(spanning)["width"]

        page.set_viewport_size({"width": 1000, "height": 900})
        narrow_box, wide_box = _box(narrow), _box(wide)
        assert narrow_box["y"] == wide_box["y"]
        assert wide_box["width"] == pytest.approx(3 * narrow_box["width"], rel=0.02)
        assert _box(first)["y"] == pytest.approx(_box(button)["y"], abs=1)
        assert _box(first)["width"] < _box(spanning)["width"]


def test_a_sidebar_retracts_beside_the_pages_and_is_a_drawer_on_a_phone(
    browser: Browser, sidebar_base_url: str
) -> None:
    context = browser.new_context(base_url=sidebar_base_url)
    page = context.new_page()
    create = page.get_by_role("button", name="Create")
    toggle = page.get_by_role("button", name="Sidebar")

    page.set_viewport_size({"width": 1200, "height": 600})
    page.goto("/")
    expect(create).to_be_visible()
    expect(toggle).to_have_attribute("aria-expanded", "true")
    submit = page.get_by_role("button", name="Submit")
    assert _box(create)["x"] + _box(create)["width"] < _box(submit)["x"]
    page.get_by_role("link", name="Results").click()
    expect(page.get_by_text("Total: 0")).to_be_visible()
    expect(create).to_be_visible()  # whatever the page

    # retracted by its button, as the server is told: a reload shows it retracted
    with _posted(page):
        toggle.click()
    expect(create).to_be_hidden()
    expect(toggle).to_have_attribute("aria-expanded", "false")
    page.reload()
    expect(create).to_be_hidden()
    with _posted(page):
        toggle.click()
    expect(create).to_be_visible()
    expect(toggle).to_have_attribute("aria-expanded", "true")

    page.set_viewport_size({"width": 400, "height": 700})
    expect(create).to_be_hidden()
    toggle.click()
    expect(create).to_be_visible()
    expect(toggle).to_have_attribute("aria-expanded", "true")
    page.keyboard.press("Escape")
    expect(create).to_be_hidden()
    expect(toggle).to_have_attribute("aria-expanded", "false")
    expect(toggle).to_be_focused()
    toggle.click()
    expect(create).to_be_visible()
    page.mouse.click(390, 400)  # beside the drawer, on the page it covers
    expect(create).to_be_hidden()
    expect(toggle).to_have_attribute("aria-expanded", "false")
    context.close()


class _SideListApp(WebApplication[SideListMainView]):
    """The pages in the sidebar's side list, the Inputs page's entry hidden."""

    def __init__(self) -> None:
        super().__init__(build_main_view=SideListMainView)

    @override
    def setup_session(self, main_view: SideListMainView) -> None:
        main_view.router.inputs.action.is_visible = False


def test_a_page_of_a_phone_s_side_list_shows_its_page_and_closes_the_drawer(
    browser: Browser,
) -> None:
    with _serve(_SideListApp().create_starlette_app()) as url:
        context = browser.new_context(base_url=url, viewport={"width": 400, "height": 700})
        page = context.new_page()
        page.goto("/")
        create = page.get_by_role("button", name="Create")
        page.get_by_role("button", name="Sidebar").click()
        expect(create).to_be_visible()
        pages = page.get_by_role("navigation", name="Pages")
        # the Study section has no page shown: its heading goes with it
        expect(pages.get_by_text("Study")).to_be_hidden()
        expect(pages.get_by_text("Analysis")).to_be_visible()

        with _posted(page):
            pages.get_by_role("link", name="Results").click()
        expect(page.get_by_text("Total: 0")).to_be_visible()
        expect(create).to_be_hidden()  # the page shows, not the drawer over it
        context.close()


def test_a_list_view_adds_and_deletes_items_leaving_the_others_alone(
    browser: Browser, pipes_base_url: str
) -> None:
    context = browser.new_context(base_url=pipes_base_url)
    page = context.new_page()
    page.goto("/")
    titles = page.locator("summary")
    expect(titles).to_have_text(["Main line", "Return"])
    with _posted(page):
        page.get_by_text("Main line").click()
    expect(page.get_by_text("Length: 12 m")).to_be_visible()

    with _posted(page):
        page.get_by_role("button", name="Add a pipe").click()
    # put in first, the others as the user left them (the response leaves them out)
    expect(titles).to_have_text(["Feed", "Main line", "Return"])
    expect(page.get_by_text("Length: 12 m")).to_be_visible()

    with _posted(page):
        page.get_by_text("Feed").click()
    expect(page.get_by_text("Length: 1 m")).to_be_visible()
    feed = page.locator("details").filter(has_text="Feed")
    with _posted(page):
        feed.get_by_role("button", name="Delete").click()  # the new item's own
    expect(titles).to_have_text(["Main line", "Return"])
    expect(page.locator("footer")).to_have_text("Deleted Feed")
    context.close()


def test_an_answer_swaps_its_labels_in_a_time_that_grows_as_their_count(
    browser: Browser, readings_base_url: str
) -> None:
    """The page swaps the labels of an answer, each out of band, in a time in proportion.

    htmx 2 fired an event, after each out-of-band swap, on every element that the answer swapped
    so far: 4 times the labels took 11 times as long.
    """
    context = browser.new_context(base_url=readings_base_url)
    page = context.new_page()
    page.goto("/")
    rounds = itertools.count(1)

    def make_update(count: int) -> Callable[[], object]:
        button = page.get_by_role("button", name=f"Update {count}")

        def update() -> None:
            button.click()
            # the last label of the answer, once swapped
            page.get_by_text(f"Sensor {count - 1}: {next(rounds)}", exact=True).wait_for()

        return update

    assert growth(make_update, _FEW_SENSORS) < 6
    context.close()


#: how many rows of the smaller page of `_ActionsMainView`: its larger page has 16 times as many
_FEW_OTHER_ROWS = 10


@define_view
class _OtherFields(GridView):
    """Fields that the page's rules name, for the look of one in error or disabled."""

    note: FormInputView = grid_cell((0, 0), FormInputView, label="Note")
    is_open: FormCheckBoxView = grid_cell((0, 1), FormCheckBoxView, text="Open")
    kind: FormComboBoxView[str] = grid_cell(
        (1, 0), FormComboBoxView[str], values={"Steel": "steel", "Copper": "copper"}
    )
    side: FormRadioGroupView[str] = grid_cell(
        (1, 1), FormRadioGroupView[str], values={"In": "in", "Out": "out"}
    )
    level: FormSliderView = grid_cell((2, 0), FormSliderView)
    file: FormFilePathInputView = grid_cell((2, 1), FormFilePathInputView)
    # drawn in a frame, for its unit
    weight: FormFloatInputView = grid_cell((3, 0), FormFloatInputView, unit="kg", is_enabled=False)


@define_view
class _OtherRow(HorizontalView):
    name: LabelView = child(LabelView)
    value: LabelView = child(LabelView)
    fields: _OtherFields = child(_OtherFields)


@define_view
class _OtherRows(ListView[int]):
    """What a page shows beside what the user acts on."""

    @override
    def build_item(self, item: int) -> View:
        row = _OtherRow()
        row.name.text = f"Row {item}"
        row.value.text = f"{item} bar"
        return row


@define_view
class _ActionsSidebar(SidebarView):
    help: LabelView = child(LabelView, text="Help")


@define_view
class _ActionsMainView(MainView):
    """What a user often acts on, each showing its change, above rows that never change.

    With a sidebar: the rule that hides its button is one of the few whose `:has()` Chromium
    looks at for the whole page, which a rule at fault needs to cost anything.
    """

    app_title = "Actions"
    extension = ".actions"

    box: CheckBoxView = child(CheckBoxView, text="Dry run")
    name: InputView = child(InputView, placeholder="Name")
    highest: SliderView = child(SliderView, maximum=50, value=50)
    shown: LabelView = child(LabelView, text="Ready")
    chart: ChartView = child(ChartView, title="Pressures")
    table: TableView = child(TableView, headers=["Pipe"], sortable_columns=[0])
    others: _OtherRows = child(_OtherRows)
    side: _ActionsSidebar = child(_ActionsSidebar)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.table.rows = [["b"], ["c"], ["a"]]
        self._show_up_to(50)
        self.box.toggled.connect(self._show_box)
        self.name.text_edited.connect(self._show_name)
        self.highest.value_changed.connect(self._show_highest)

    def _show_box(self, is_checked: bool) -> None:
        self.shown.text = f"Dry run: {is_checked}"

    def _show_name(self, text: str) -> None:
        self.shown.text = f"Name: {text}"

    def _show_highest(self, value: int) -> None:
        self.shown.text = f"Up to {value}"
        self._show_up_to(value)

    def _show_up_to(self, value: int) -> None:
        self.chart.series = [
            Series.line("Pressure", x=range(value), y=[x % 7 for x in range(value)])
        ]


def _restyled(page: Page, act: Callable[[], None]) -> int:
    """Count the elements whose style the browser computes while `act` runs.

    One computed twice counts twice: what the browser does, whatever its speed.
    """
    browser = page.context.browser
    assert browser is not None
    next_frames = "new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))"
    page.evaluate(next_frames)  # what came before `act` leaves them
    browser.start_tracing(page=page, categories=["devtools.timeline"])
    try:
        act()
        page.evaluate(next_frames)  # what the change left to them, such as a chart's drawing
    finally:
        recorded = browser.stop_tracing()
    trace = json.loads(recorded)
    count = sum(
        # a step that the recording's start or end cut has no count
        event["args"].get("elementCount", 0)
        for event in trace["traceEvents"]
        if event["name"] == "UpdateLayoutTree"
    )
    assert count  # else Chromium names its work otherwise, and nothing is counted
    return int(count)


def _restyled_by_action(browser: Browser, row_count: int) -> tuple[dict[str, int], int]:
    """Count what each common action restyles on a page of `row_count` rows, and its elements."""

    def build_main_view() -> _ActionsMainView:
        main_view = _ActionsMainView()
        main_view.others.items = range(row_count)
        return main_view

    app = WebApplication(build_main_view=build_main_view).create_starlette_app()
    with (
        _serve(app) as url,
        browser.new_context(base_url=url, reduced_motion="reduce") as context,
    ):
        page = context.new_page()
        page.goto("/")
        # the chart's first drawing isn't the first action's work
        expect(page.locator(".uplot")).to_have_count(1)

        def check() -> None:
            page.get_by_label("Dry run").click()
            expect(page.get_by_text("Dry run: True")).to_be_visible()

        def type_text() -> None:
            # one key: the posts of several depend on the time between them
            page.get_by_placeholder("Name").press("a")
            expect(page.get_by_text("Name: a")).to_be_visible()

        def sort() -> None:
            with _posted(page):
                page.locator("th").get_by_role("button").click()
            cells = page.get_by_role("cell", name=re.compile("^[abc]$"))
            expect(cells).to_have_text(["a", "b", "c"])

        def filter_chart() -> None:
            page.get_by_role("slider").first.press("ArrowLeft")
            expect(page.get_by_text("Up to 49")).to_be_visible()

        actions = {
            "check a box": check,
            "type in a field": type_text,
            "sort a table": sort,
            "filter a chart": filter_chart,
        }
        counts = {name: _restyled(page, act) for name, act in actions.items()}
        return counts, page.locator("*").count()


def test_an_action_restyles_what_it_changes_whatever_the_size_of_the_page(
    browser: Browser,
) -> None:
    """The browser computes the same styles again for the same change on a larger page.

    A style rule or a script can make it compute the whole page's at each change of any part: on
    a page of 1,900 elements, a filter took 280 ms rather than 90 ms. `test_stylesheet.py` names
    such a rule of `app.css`, and this test sees what the page does, for its scripts too.
    """
    few, few_elements = _restyled_by_action(browser, _FEW_OTHER_ROWS)
    many, many_elements = _restyled_by_action(browser, 16 * _FEW_OTHER_ROWS)

    # one element more restyled per row that the larger page adds is a cost that grows: 150 here
    grown = {name: (few[name], many[name]) for name in few if many[name] > few[name] + 75}
    assert many_elements > few_elements + 1000
    assert grown == {}


@define_view
class _RefusedForm(FormView):
    """A field of each look that shows its error."""

    note: FormInputView = child(FormInputView, label="Note")
    width: FormFloatInputView = child(FormFloatInputView, label="Width", unit="mm")
    is_open: FormCheckBoxView = child(FormCheckBoxView, label="Open")
    tags: FormCheckListView[str] = child(FormCheckListView[str], label="Tags", values={"New": "n"})
    side: FormRadioGroupView[str] = child(
        FormRadioGroupView[str], label="Side", values={"In": "in"}
    )
    kind: FormComboBoxView[str] = child(FormComboBoxView[str], label="Kind", values={"Steel": "s"})
    level: FormSliderView = child(FormSliderView, label="Level")
    span: FormRangeSliderView = child(FormRangeSliderView, label="Span")
    file: FormFilePathInputView = child(FormFilePathInputView, label="File")


@define_view
class _RefusedMainView(MainView):
    app_title = "Checks"
    extension = ".refused"

    refuse: ButtonView = child(ButtonView, text="Refuse")
    accept: ButtonView = child(ButtonView, text="Accept")
    form: _RefusedForm = child(_RefusedForm)
    off: FloatInputView = child(FloatInputView, unit="kg", placeholder="Weight", is_enabled=False)
    plain_off: FloatInputView = child(FloatInputView, placeholder="Plain", is_enabled=False)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.refuse.clicked.connect(self._refuse)
        self.accept.clicked.connect(self._accept)

    def _refuse(self) -> None:
        for row in self.form.field_rows:
            assert isinstance(row, FormRowView)  # the form holds no group
            row.log_type = LogType.ERROR
            row.log_message = "Refused"

    def _accept(self) -> None:
        for row in self.form.field_rows:
            assert isinstance(row, FormRowView)  # the form holds no group
            row.log_message = ""


def test_each_field_shows_its_error_and_a_disabled_one_its_state(browser: Browser) -> None:
    """The page's rules find each kind of field by its marks: a mark that changes loses the look.

    Only the row's message is swapped, not the field: the script marks the field.
    """

    def color(field: Locator, name: str = "borderTopColor") -> object:
        return field.evaluate("(field, name) => getComputedStyle(field)[name]", name)

    app = WebApplication(build_main_view=_RefusedMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        form = page.locator("fieldset")
        # the frame of a field drawn in one, such as a number's with its unit
        frame = form.locator("div", has=page.get_by_label("Width")).last
        bordered = {
            "text": page.get_by_label("Note"),
            "number": frame,
            "list": page.get_by_label("Kind"),
            "check box": page.get_by_role("group", name="Open").get_by_role("checkbox"),
            "check list": page.get_by_role("checkbox", name="New"),
            "radio": page.get_by_role("radio"),
            "file": page.get_by_label("File", exact=True),
        }
        # a slider's track takes the color of its text
        sliders = dict(enumerate(page.get_by_role("slider").all()))
        assert len(sliders) == 3

        def colors() -> dict[object, object]:
            return {
                **{name: color(field) for name, field in bordered.items()},
                **{name: color(field, "color") for name, field in sliders.items()},
            }

        valid = colors()
        page.get_by_role("button", name="Refuse").click()
        refusals = page.get_by_text("Refused")
        expect(refusals).to_have_count(len(bordered) + 2)
        error = color(refusals.first, "color")
        assert error not in valid.values()
        assert colors() == dict.fromkeys(valid, error)

        page.get_by_role("button", name="Accept").click()
        expect(page.get_by_text("Refused")).to_have_count(0)
        assert colors() == valid

        # one drawn in a frame looks as one that is its own frame
        framed, plain = page.get_by_placeholder("Weight"), page.get_by_placeholder("Plain")
        for name in ("color", "cursor"):
            assert color(framed, name) == color(plain, name)
        assert color(framed, "cursor") == "not-allowed"


_FEW_NOTES = 400


@define_view
class _Notes(ListView[int]):
    @override
    def build_item(self, item: int) -> View:
        return FormInputView()


@define_view
class _NotesMainView(MainView):
    app_title = "Notes"
    extension = ".notes"

    notes: _Notes = child(_Notes)


def test_a_change_of_the_page_finds_the_fields_in_error_in_a_time_that_grows_as_their_count(
    browser: Browser,
) -> None:
    """At each change, the script looks for the field of each message.

    A search of the page for each took 60 ms per change in a form of 990 fields, 0.8 ms once read
    in one pass.
    """

    def build(count: int) -> Starlette:
        def build_main_view() -> _NotesMainView:
            main_view = _NotesMainView()
            main_view.notes.items = range(count)
            return main_view

        return WebApplication(build_main_view=build_main_view).create_starlette_app()

    with (
        _serve(build(_FEW_NOTES)) as few_url,
        _serve(build(4 * _FEW_NOTES)) as many_url,
        browser.new_context() as context,
    ):

        def make_change(count: int) -> Callable[[], object]:
            page = context.new_page()
            page.goto(few_url if count == _FEW_NOTES else many_url)
            expect(page.locator("[data-log]")).to_have_count(count)
            # the script's work is over once the promise is: it follows the change at once
            return lambda: page.evaluate(
                "() => { document.body.append(''); return Promise.resolve(); }"
            )

        assert growth(make_change, _FEW_NOTES) < 8


#: counts what a swap does for each element of its fragment: the searches by id in the page, and
#: the changes of a row's look once it is in the page
_COUNT_SWAP_WORK = """
window.swapWork = {lookups: 0, restyledRows: 0};
const search = Element.prototype.querySelector;
Element.prototype.querySelector = function (selector) {
  if (selector.includes("#")) window.swapWork.lookups += 1;
  return search.call(this, selector);
};
document.addEventListener("DOMContentLoaded", function () {
  new MutationObserver(function (changes) {
    for (const change of changes) {
      if (change.target.matches("tr")) window.swapWork.restyledRows += 1;
    }
  }).observe(document.body, {subtree: true, attributeFilter: ["class", "style"]});
});
"""
_FEW_ROWS = 10


@define_view
class _TwoSizesMainView(MainView):
    """A table, and one of 4 times its rows."""

    few: TableView = child(
        TableView, headers=["Pipe"], rows=[[f"Short {row}"] for row in range(_FEW_ROWS)]
    )
    many: TableView = child(
        TableView, headers=["Pipe"], rows=[[f"Long {row}"] for row in range(4 * _FEW_ROWS)]
    )


def test_a_table_s_rows_are_swapped_in_as_they_stay_without_a_search_for_each(
    browser: Browser,
) -> None:
    """A swap gives no row the look of the one it replaces, nor looks for that one.

    htmx does both to animate the change, unless a swap settles at once. With htmx 2, which did
    them always, a click on a row of a table of 10,000 rows took 6 s, not 2.3 s.
    """
    app = WebApplication(build_main_view=_TwoSizesMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        context.add_init_script(_COUNT_SWAP_WORK)
        page = context.new_page()
        page.goto("/")

        def select(name: str) -> dict[str, int]:
            """Click a row, which swaps its whole table, and get the work that it took."""
            before: dict[str, int] = page.evaluate("({...window.swapWork})")
            row = page.get_by_role("row", name=name, exact=True)
            row.click()
            expect(row).to_have_attribute("aria-current", "true")
            # a swap that settles later than at once does its work before this timer
            after: dict[str, int] = page.evaluate(
                "new Promise(done => setTimeout(done, htmx.config.defaultSettleDelay))"
                ".then(() => window.swapWork)"
            )
            return {work: after[work] - before[work] for work in after}

        few, many = select("Short 1"), select("Long 1")

        # what a click does whatever the rows, such as marking the row that posts, is in both
        assert many["lookups"] - few["lookups"] < _FEW_ROWS
        assert many["restyledRows"] - few["restyledRows"] < _FEW_ROWS


def test_a_tab_view_shows_the_tab_picked_by_a_click_or_the_arrow_keys(
    browser: Browser, tabs_base_url: str
) -> None:
    context = browser.new_context(base_url=tabs_base_url)
    page = context.new_page()
    page.goto("/")
    details, history, notes = (
        page.get_by_role("tab", name=name) for name in ("Details", "History", "Notes")
    )
    length, created = page.get_by_text("Length: 12 m"), page.get_by_text("Created on Monday")
    expect(details).to_have_attribute("aria-selected", "true")
    expect(length).to_be_visible()
    expect(created).to_be_hidden()

    with _posted(page):
        history.click()
    expect(created).to_be_visible()
    expect(length).to_be_hidden()
    page.reload()  # the server's page: on the tab picked, as the server was told
    expect(history).to_have_attribute("aria-selected", "true")
    expect(created).to_be_visible()

    history.focus()
    with _posted(page):
        page.keyboard.press("ArrowRight")
    expect(notes).to_be_focused()
    expect(page.get_by_text("Insulated in 2024")).to_be_visible()
    with _posted(page):
        page.keyboard.press("ArrowRight")  # past the last tab, the first
    expect(details).to_be_focused()
    expect(details).to_have_attribute("aria-selected", "true")
    expect(length).to_be_visible()
    page.reload()
    expect(length).to_be_visible()
    context.close()


def test_the_tab_underline_follows_clicks_but_does_not_delay_selection(
    browser: Browser, tabs_base_url: str
) -> None:
    def center(element: Locator) -> float:
        box = element.bounding_box()
        assert box is not None
        return box["x"] + box["width"] / 2

    context = browser.new_context(base_url=tabs_base_url, reduced_motion="no-preference")
    page = context.new_page()
    page.goto("/")
    details, history, notes = (
        page.get_by_role("tab", name=name) for name in ("Details", "History", "Notes")
    )
    line = page.get_by_role("tab", selected=True).locator('[aria-hidden="true"]')
    start = center(line)
    clock = context.new_cdp_session(page)
    # Hold the motion in progress, even if the server takes longer to answer than the slide.
    clock.send("Animation.setPlaybackRate", {"playbackRate": 0})
    with _posted(page):
        history.click()
    expect(history).to_have_attribute("aria-selected", "true")
    expect(page.get_by_text("Created on Monday")).to_be_visible()
    assert center(line) == pytest.approx(start, abs=1)

    with _posted(page):
        notes.click()
    expect(notes).to_have_attribute("aria-selected", "true")
    assert center(line) == pytest.approx(start, abs=1)

    def check_landing() -> None:
        assert center(line) == pytest.approx(center(notes), abs=1)

    clock.send("Animation.setPlaybackRate", {"playbackRate": 1})
    _eventually(check_landing)
    clock.send("Animation.setPlaybackRate", {"playbackRate": 0})
    with _posted(page):
        notes.press("ArrowLeft")
    expect(history).to_be_focused()
    assert center(line) == pytest.approx(center(history), abs=1)

    page.emulate_media(reduced_motion="reduce")
    with _posted(page):
        details.click()
    assert center(line) == pytest.approx(center(details), abs=1)
    context.close()


def test_a_running_mark_turns_unless_the_user_asks_for_less_motion(
    browser: Browser, results_base_url: str
) -> None:
    context = browser.new_context(base_url=results_base_url, reduced_motion="no-preference")
    page = context.new_page()
    page.goto("/")
    running = page.get_by_role("img", name="Running")

    def animation() -> str:
        return str(running.evaluate("mark => getComputedStyle(mark).animationName"))

    assert animation() == "spin"
    page.emulate_media(reduced_motion="reduce")
    assert animation() == "none"
    context.close()


def test_a_cell_s_long_text_ends_with_an_ellipsis_and_shows_whole_on_hover(
    browser: Browser, long_cells_base_url: str
) -> None:
    context = browser.new_context(base_url=long_cells_base_url)
    page = context.new_page()
    page.goto("/")
    folder = page.get_by_role("cell", name=LONG_FOLDER)
    note = page.get_by_role("cell", name=LONG_NOTE)
    short = page.get_by_role("cell", name="short", exact=True)

    # the text cut, narrower than its column would be, shows whole on hover; a text whole has
    # no title to repeat it
    folder.hover()
    expect(folder).to_have_attribute("title", LONG_FOLDER)
    note.hover()  # cut after its mark
    expect(note).to_have_attribute("title", LONG_NOTE)
    short.hover()
    expect(short).not_to_have_attribute("title", re.compile(".*"))
    context.close()


def test_a_form_dialog_s_ok_follows_its_form_as_the_user_types(
    browser: Browser, edited_pipe_base_url: str
) -> None:
    context = browser.new_context(base_url=edited_pipe_base_url)
    page = context.new_page()
    page.goto("/")
    dialog = page.get_by_role("dialog", name="Edit the pipe")
    name = dialog.get_by_label("Name")
    ok = dialog.get_by_role("button", name="OK")

    with _posted(page):
        page.get_by_role("button", name="Edit").click()
    expect(dialog).to_be_visible()
    expect(name).to_have_value("Main line")
    expect(ok).to_be_enabled()

    with _posted(page):
        name.fill("")  # answered before the next edit, whose answer the next block waits for
    with _posted(page):
        name.press_sequentially("R")  # one post
    with _posted(page):
        name.press("Backspace")
    expect(ok).to_be_disabled()
    expect(dialog).to_be_visible()  # left open as the user has it
    with _posted(page):
        name.press_sequentially("Return")
    expect(ok).to_be_enabled()
    expect(name).to_have_value("Return")
    with _posted(page):
        ok.click()
    expect(dialog).to_be_hidden()
    expect(page.get_by_text("Return, 12 m")).to_be_visible()

    with _posted(page):
        page.get_by_role("button", name="Edit").click()
    expect(dialog).to_be_visible()
    with _posted(page):
        page.keyboard.press("Escape")  # Cancel
    expect(dialog).to_be_hidden()
    expect(page.get_by_text("Return, 12 m")).to_be_visible()
    context.close()


def test_an_expander_tells_the_server_it_was_opened_or_closed(
    browser: Browser, records_base_url: str
) -> None:
    context = browser.new_context(base_url=records_base_url)
    page = context.new_page()
    page.goto("/")
    title = page.get_by_text("Pipe A")
    edit = page.get_by_role("button", name="Edit")
    expect(edit).to_be_hidden()

    with _posted(page):
        title.click()
    expect(edit).to_be_visible()
    page.reload()  # the server's page: open, as the server was told
    expect(edit).to_be_visible()

    with _posted(page):
        title.press("Enter")
    expect(edit).to_be_hidden()
    page.reload()
    expect(edit).to_be_hidden()
    context.close()


def test_a_splitter_border_dragged_or_moved_by_keys_shares_the_width_beside_it(
    browser: Browser, splitter_base_url: str
) -> None:
    context = browser.new_context(base_url=splitter_base_url)
    page = context.new_page()
    page.set_viewport_size({"width": 1200, "height": 700})
    page.goto("/")
    panes = page.locator("[data-pane]")
    borders = page.get_by_role("separator", name="Resize the panes")
    expect(panes.nth(0)).to_contain_text("Study 1")
    study, settings, result = (_box(panes.nth(index)) for index in range(3))
    # their shares, 1:1:2, of a page too narrow: the small two held at 12rem, to be read
    assert study["width"] == pytest.approx(192, abs=1)
    assert settings["width"] == pytest.approx(192, abs=1)
    assert result["width"] > study["width"]

    border = _box(borders.last)
    middle = (border["x"] + border["width"] / 2, border["y"] + border["height"] / 2)
    page.mouse.move(*middle)
    page.mouse.down()
    page.mouse.move(middle[0] + 40, middle[1], steps=5)
    with _posted(page):
        page.mouse.up()
    dragged = _box(panes.nth(1))
    assert dragged["width"] == pytest.approx(settings["width"] + 40, abs=1)
    expect(borders.last).to_be_focused()
    with _posted(page):
        borders.last.press("ArrowLeft")
    page.reload()  # the server's page: shared as the server was told
    reloaded = _box(panes.nth(1))
    assert reloaded["width"] == pytest.approx(dragged["width"] - 16, abs=2)

    page.set_viewport_size({"width": 500, "height": 700})  # stacked, without borders
    expect(borders).to_have_count(0)
    expect(panes.nth(1)).to_be_visible()
    assert _box(panes.nth(1))["y"] > _box(panes.first)["y"]
    context.close()


@define_view
class _TenthsSplitter(SplitterView):
    """Its app rounds the sizes to tenths of the width, more than a key moves."""

    sizes: list[int] = attrs.field(
        factory=lambda: [1, 1],
        converter=lambda sizes: [round(10 * size / sum(sizes)) for size in sizes],
    )
    left: LabelView = child(LabelView, text="Left")
    right: LabelView = child(LabelView, text="Right")


@define_view
class _TenthsMainView(MainView):
    splitter: _TenthsSplitter = child(_TenthsSplitter)


def test_a_key_moves_a_splitter_border_to_the_app_s_next_sizes_up_to_a_pane_s_minimum(
    browser: Browser,
) -> None:
    app = WebApplication(build_main_view=_TenthsMainView).create_starlette_app()
    with _serve(app) as url:
        context = browser.new_context(base_url=url)
        page = context.new_page()
        page.set_viewport_size({"width": 1200, "height": 700})
        page.goto("/")
        border = page.get_by_role("separator", name="Resize the panes")
        border.focus()
        # the right pane keeps its 12rem, 29 % here: no key takes it to 20 %
        for key, share in (("Right", 60), ("Right", 70), ("Right", 70), ("Left", 60), ("Left", 50)):
            with _posted(page):
                page.keyboard.press(f"Arrow{key}")
            expect(border).to_have_attribute("aria-valuenow", str(share))
            expect(border).to_be_focused()
        context.close()


def test_a_vertical_splitter_border_dragged_or_moved_by_keys_shares_the_height(
    browser: Browser, vertical_splitter_base_url: str
) -> None:
    context = browser.new_context(base_url=vertical_splitter_base_url)
    page = context.new_page()
    page.set_viewport_size({"width": 500, "height": 900})  # narrow: still one above the other
    page.goto("/")
    panes = page.locator("[data-pane]")
    border = page.get_by_role("separator", name="Resize the panes")
    chart, table = _box(panes.first), _box(panes.last)
    assert chart["height"] == pytest.approx(2 * table["height"], abs=2)
    assert table["y"] > chart["y"]

    line = _box(border)
    middle = (line["x"] + line["width"] / 2, line["y"] + line["height"] / 2)
    page.mouse.move(*middle)
    page.mouse.down()
    page.mouse.move(middle[0], middle[1] - 80, steps=5)
    with _posted(page):
        page.mouse.up()
    dragged = _box(panes.first)
    assert dragged["height"] == pytest.approx(chart["height"] - 80, abs=1)
    with _posted(page):
        border.press("ArrowDown")
    page.reload()  # the server's page: shared as the server was told
    # the server keeps whole percents: within half of one, of 488px
    assert _box(panes.first)["height"] == pytest.approx(dragged["height"] + 16, abs=3)
    context.close()


@pytest.mark.parametrize(
    ("across", "touch"),
    [(False, False), (True, False), (True, True)],
    ids=["vertical-border", "horizontal-border", "touch"],
)
def test_a_splitter_grip_tracks_the_pointer_and_centers_without_one(
    browser: Browser,
    site_plan_base_url: str,
    vertical_splitter_base_url: str,
    *,
    across: bool,
    touch: bool,
) -> None:
    url = vertical_splitter_base_url if across else site_plan_base_url
    with browser.new_context(
        base_url=url,
        has_touch=touch,
        reduced_motion="reduce",
        viewport={"width": 1200, "height": 900},
    ) as context:
        page = context.new_page()
        page.goto("/")
        border = page.get_by_role("separator", name="Resize the panes")
        box = _box(border)
        length = box["width"] if across else box["height"]
        middle = (box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)

        def grip() -> tuple[float, float]:
            opacity, offset = border.evaluate(
                """(border, axis) => {
                    const style = getComputedStyle(border, "::after");
                    return [parseFloat(style.opacity), parseFloat(style[axis])];
                }""",
                "left" if across else "top",
            )
            return float(opacity), float(offset)

        if touch:
            assert grip() == (1, pytest.approx(length / 2, abs=1))
            return

        offset = length / 4
        start = (box["x"] + offset, middle[1]) if across else (middle[0], box["y"] + offset)
        page.mouse.move(*start)
        assert grip() == (1, pytest.approx(offset, abs=1))

        # Move both along the border and beyond its original hit area while holding it.
        page.mouse.down()
        end = (
            (box["x"] + 3 * offset, middle[1] + 24)
            if across
            else (middle[0] + 24, box["y"] + 3 * offset)
        )
        page.mouse.move(*end)
        assert grip() == (1, pytest.approx(3 * offset, abs=1))
        with _posted(page):
            page.mouse.up()
        page.get_by_text("Table" if across else "Plan", exact=True).click()
        assert grip()[0] == 0

        with _posted(page):
            border.press("ArrowDown" if across else "ArrowRight")
        assert grip() == (1, pytest.approx(length / 2, abs=1))


def test_a_slider_shows_its_value_beside_the_track_as_tall_as_a_text_field(
    browser: Browser, workers_base_url: str
) -> None:
    context = browser.new_context(base_url=workers_base_url)
    page = context.new_page()
    page.goto("/")
    slider = page.get_by_role("slider", name="Workers")
    value = page.locator("output")
    expect(value).to_have_text("5")
    field, track, shown = _box(page.get_by_label("Retries")), _box(slider), _box(value)
    # the slider's row as tall as the text field's: its track centered where the text is
    assert _box(slider.locator(".."))["height"] == field["height"]
    assert track["y"] + track["height"] / 2 == pytest.approx(
        shown["y"] + shown["height"] / 2, abs=1
    )
    assert shown["x"] >= track["x"] + track["width"]  # on the track's right

    with _posted(page):
        slider.press("End")
    expect(value).to_have_text("14")
    assert _box(value) == shown  # its slot as wide whatever the value: the track keeps its length
    expect(slider).to_be_focused()  # never swapped back
    context.close()


def test_a_slider_s_fill_follows_its_handle(browser: Browser, workers_base_url: str) -> None:
    context = browser.new_context(base_url=workers_base_url)
    page = context.new_page()
    page.goto("/")
    slider = page.get_by_role("slider", name="Workers")

    def fill() -> object:
        return slider.evaluate("slider => slider.style.getPropertyValue('--slider-fill')")

    assert fill() == "0.25"  # 5 of 2 to 14
    with _posted(page):
        slider.press("End")
    assert fill() == "1"
    with _posted(page):
        slider.press("Home")
    assert fill() == "0"
    context.close()


def test_a_decimal_slider_s_value_keeps_its_decimals_as_its_handle_moves(
    browser: Browser,
) -> None:
    with _serve(WebApplication(build_main_view=OpacityMainView).create_starlette_app()) as url:
        context = browser.new_context(base_url=url)
        page = context.new_page()
        page.goto("/")
        value = page.locator("output")
        expect(value).to_have_text("0.1")
        with _posted(page):
            page.get_by_role("slider", name="Opacity").press("Home")
        expect(value).to_have_text("0.0")  # the browser's own value is "0"
        context.close()


def test_a_console_keeps_its_last_lines_at_its_end_unless_the_user_scrolled_up(
    browser: Browser, run_base_url: str
) -> None:
    context = browser.new_context(base_url=run_base_url)
    page = context.new_page()
    page.goto("/")
    console = page.locator("pre")
    run = page.get_by_role("button", name="Run")

    def is_at_end() -> bool:
        return bool(
            console.evaluate("box => box.scrollTop + box.clientHeight >= box.scrollHeight - 1")
        )

    with _posted(page):
        run.click()
    expect(console).to_contain_text("Step 30")
    page.wait_for_function(
        "box => box.scrollTop + box.clientHeight >= box.scrollHeight - 1",
        arg=console.element_handle(),
    )
    # the user scrolls up to read: the next run, its oldest lines dropped, leaves it there
    console.hover()
    page.mouse.wheel(0, -10_000)
    expect(console).to_have_attribute("data-scrolled-up", "true")
    with _posted(page):
        run.click()
    # dropped in the pass that would have scrolled
    expect(console.locator("span")).to_have_count(MAX_LINES + 1)
    expect(console).to_contain_text("Step 60")
    expect(console).not_to_contain_text("Ready")
    assert not is_at_end()
    # back at the end: it follows the lines again
    console.hover()  # the click on Run moved the mouse
    page.mouse.wheel(0, 10_000)
    expect(console).to_have_attribute("data-scrolled-up", "false")
    with _posted(page):
        run.click()
    expect(console).to_contain_text("Step 90")
    assert is_at_end()
    context.close()


def test_a_console_resized_follows_its_end_only_if_it_did_before(
    browser: Browser, filled_run_base_url: str
) -> None:
    context = browser.new_context(base_url=filled_run_base_url)
    page = context.new_page()
    page.set_viewport_size({"width": 900, "height": 700})
    page.goto("/")
    console = page.locator("pre")
    run = page.get_by_role("button", name="Run")

    def above_end() -> float:
        """Get how many pixels the box is scrolled above its end."""
        return float(console.evaluate("box => box.scrollHeight - box.clientHeight - box.scrollTop"))

    def at_end() -> None:
        assert above_end() < 1

    def resize(height: int) -> None:
        before = console.evaluate("box => box.clientHeight")
        page.set_viewport_size({"width": 900, "height": height})
        # the frame of the resize over, then the one of the scroll it made
        page.evaluate("() => new Promise(r => requestAnimationFrame(() => setTimeout(r)))")
        page.evaluate("() => new Promise(r => requestAnimationFrame(() => setTimeout(r)))")
        assert console.evaluate("box => box.clientHeight") != before

    for step in (30, 60, 90):
        with _posted(page):
            run.click()
        expect(console).to_contain_text(f"Step {step}")
    _eventually(at_end)
    resize(400)
    _eventually(at_end)

    # the user reads a little above the end, which a taller console shows
    console.hover()
    page.mouse.wheel(0, -40)
    expect(console).to_have_attribute("data-scrolled-up", "true")
    resize(700)
    _eventually(at_end)
    with _posted(page):
        run.click()
    expect(console).to_contain_text("Step 120")
    assert above_end() > 100

    # back at the end by the user's own scroll: it follows it again
    console.hover()
    page.mouse.wheel(0, 10_000)
    expect(console).to_have_attribute("data-scrolled-up", "false")
    with _posted(page):
        run.click()
    expect(console).to_contain_text("Step 150")
    _eventually(at_end)
    context.close()


def test_an_enlarged_console_keeps_its_search_and_whether_it_follows_its_end(
    browser: Browser, enlarge_run_base_url: str
) -> None:
    context = browser.new_context(base_url=enlarge_run_base_url)
    page = context.new_page()
    page.set_viewport_size({"width": 900, "height": 700})
    page.goto("/")
    console = page.locator("pre")
    search = page.get_by_role("searchbox", name="Search")
    top = "box => box.scrollTop"

    def at_end() -> None:
        assert console.evaluate("box => box.scrollHeight - box.clientHeight - box.scrollTop") < 1

    def is_tall(tall: bool) -> None:
        assert (console.evaluate("box => box.clientHeight") > 500) == tall

    def add_lines() -> None:
        # by the Run menu's key: the enlarged console covers the button, and keeps the focus
        with _posted(page):
            page.keyboard.press("Alt+Shift+KeyU")

    for step in (30, 60, 90):
        add_lines()
        expect(console).to_contain_text(f"Step {step}")
    page.get_by_role("button", name="Enlarge").click()
    _eventually(lambda: is_tall(tall=True))
    _eventually(at_end)
    add_lines()
    expect(console).to_contain_text("Step 120")
    _eventually(at_end)
    page.get_by_role("button", name="Restore").click()
    _eventually(lambda: is_tall(tall=False))
    add_lines()
    expect(console).to_contain_text("Step 150")
    _eventually(at_end)

    # scrolled up to a match: the console stays there, enlarged then back
    search.fill("step 12")
    expect(page.locator("[data-console-matches]")).to_have_text("1 of 11")
    expect(console).to_have_attribute("data-scrolled-up", "true")
    scroll = console.evaluate(top)
    page.get_by_role("button", name="Enlarge").click()
    _eventually(lambda: is_tall(tall=True))
    add_lines()
    expect(console).to_contain_text("Step 180")
    assert console.evaluate(top) == scroll
    expect(search).to_have_value("step 12")
    page.get_by_role("button", name="Restore").press("Escape")
    _eventually(lambda: is_tall(tall=False))
    assert console.evaluate(top) == scroll
    context.close()


def test_a_console_marks_the_line_shown_and_keeps_it_shown_as_lines_come(
    browser: Browser, run_base_url: str
) -> None:
    context = browser.new_context(base_url=run_base_url)
    page = context.new_page()
    page.goto("/")
    console = page.locator("pre")
    run = page.get_by_role("button", name="Run")
    line = console.get_by_text("Step 25", exact=True)
    with _posted(page):
        run.click()  # Ready, then Step 1 to Step 30
    expect(console).to_contain_text("Step 30")
    console.hover()  # the user scrolls up: the box scrolls back down to the line
    page.mouse.wheel(0, -10_000)
    expect(console).to_have_attribute("data-scrolled-up", "true")

    # in the last screen, across the box, in the theme's color of an error
    with _posted(page):
        page.get_by_role("button", name="Show step 25").click()
    expect(line).to_have_attribute("data-mark", "error")
    expect(line).to_be_in_viewport()
    assert line.evaluate(
        "line => line.getBoundingClientRect().width === line.parentElement.clientWidth"
    )
    assert line.evaluate("line => getComputedStyle(line).backgroundColor") != "rgba(0, 0, 0, 0)"
    # the next run's lines don't scroll to the end: the line stays shown, marked
    with _posted(page):
        run.click()  # Ready to Step 10 dropped
    expect(console).to_contain_text("Step 60")
    expect(line).to_have_attribute("data-mark", "error")
    expect(line).to_be_in_viewport()
    expect(console).to_have_attribute("data-scrolled-up", "true")

    # the page loaded again scrolls to it
    page.reload()
    expect(line).to_have_attribute("data-mark", "error")
    expect(line).to_be_in_viewport()
    # back at the end: the console follows it again; Step 25 goes, its mark with it
    console.hover()
    page.mouse.wheel(0, 10_000)
    expect(console).to_have_attribute("data-scrolled-up", "false")
    with _posted(page):
        run.click()
    expect(console).to_contain_text("Step 90")
    expect(console.locator("[data-mark]")).to_have_count(0)
    context.close()


def test_a_console_hidden_scrolls_to_its_line_once_shown_and_marks_an_empty_line(
    browser: Browser, dialog_run_base_url: str
) -> None:
    context = browser.new_context(base_url=dialog_run_base_url)
    page = context.new_page()
    page.goto("/")
    line = page.locator("pre").get_by_text("Step 25", exact=True)

    # shown while its dialog is closed: the console scrolls to it as the dialog opens
    with _posted(page):
        page.get_by_role("button", name="Show step 25").click()
    with _posted(page):
        page.get_by_role("button", name="Open output").click()
    expect(line).to_have_attribute("data-mark", "error")
    expect(line).to_be_in_viewport()

    # the line being written, empty: marked a line high
    with _posted(page):
        page.keyboard.press("Escape")
    with _posted(page):
        page.get_by_role("button", name="Finish").click()
    with _posted(page):
        page.get_by_role("button", name="Open output").click()
    last = page.locator("pre > [data-mark]")
    expect(last).to_have_attribute("data-mark", "info")
    expect(last).to_have_text("")
    expect(last).to_be_in_viewport()
    assert last.evaluate("line => line.getBoundingClientRect().height") > 0
    context.close()


def test_a_console_s_search_highlights_its_matches_and_keeps_the_current_one(
    browser: Browser, run_base_url: str
) -> None:
    context = browser.new_context(base_url=run_base_url)
    page = context.new_page()
    page.goto("/")
    run = page.get_by_role("button", name="Run")
    with _posted(page):
        run.click()
    field = page.get_by_role("searchbox", name="Search")
    count = page.locator("[data-console-matches]")
    console = page.locator("pre")

    def highlighted() -> list[int]:
        """Get how many matches the page highlights, then how many as the current one."""
        return list(
            page.evaluate(
                "() => ['cui-match', 'cui-match-current'].map(n => CSS.highlights.get(n).size)"
            )
        )

    def current_line() -> str:
        return str(
            page.evaluate(
                "() => [...CSS.highlights.get('cui-match-current')][0]"
                ".startContainer.textContent.trim()"
            )
        )

    # pasted at once, one input: Step 1, then Step 10 to Step 19
    field.fill("step 1")
    expect(count).to_have_text("1 of 11")
    assert highlighted() == [10, 1]
    # scrolled to it, from the end the console followed
    expect(console.get_by_text("Step 1", exact=True)).to_be_in_viewport()
    field.press("Enter")
    expect(count).to_have_text("2 of 11")
    field.press("Shift+Enter")
    field.press("Shift+Enter")
    expect(count).to_have_text("11 of 11")
    # Enter held down goes on, as it posts nothing
    _hold_down(page, "Enter")
    page.keyboard.up("Enter")
    expect(count).to_have_text("3 of 11")
    for _ in range(3):
        page.keyboard.press("Shift+Enter")
    expect(count).to_have_text("11 of 11")
    assert current_line() == "Step 19"
    for _ in range(4):  # around the end, to Step 12
        field.press("Enter")
    expect(count).to_have_text("4 of 11")

    # the next run drops the oldest lines, Step 1 to Step 10 among them: Step 12 stays current
    with _posted(page):
        run.click()
    expect(count).to_have_text("2 of 9")
    assert current_line() == "Step 12"
    expect(field).to_have_value("step 1")

    field.fill("")
    expect(count).to_have_text("")
    assert highlighted() == [0, 0]
    context.close()


def test_a_console_s_colors_show_and_its_search_finds_across_them(
    browser: Browser, colors_base_url: str
) -> None:
    context = browser.new_context(base_url=colors_base_url)
    page = context.new_page()
    page.goto("/")
    console = page.locator("pre")
    # the page's policy lets the inline styles show (a refusal fails the test)
    expect(console.get_by_text("ERR", exact=True)).to_have_css("color", "rgb(205, 49, 49)")
    with _posted(page):
        page.get_by_role("button", name="More").click()
    expect(console.get_by_text("blue", exact=True)).to_have_css("color", "rgb(36, 114, 200)")

    page.get_by_role("searchbox", name="Search").fill("error")  # ERR in red, then OR
    expect(page.locator("[data-console-matches]")).to_have_text("1 of 2")
    current = "() => [...CSS.highlights.get('cui-match-current')].map(String)"
    assert page.evaluate(current) == ["ERROR"]
    context.close()


def test_a_console_keeps_the_lines_its_filter_shows_and_marks_them_once_shown(
    browser: Browser, filtered_run_base_url: str
) -> None:
    context = browser.new_context(
        base_url=filtered_run_base_url, permissions=["clipboard-read", "clipboard-write"]
    )
    page = context.new_page()
    page.goto("/")
    console = page.locator("pre")
    run = page.get_by_role("button", name="Run")
    for _ in range(2):
        with _posted(page):
            run.click()
    # Step 5 and Step 10 go with the oldest lines, Progress 100% hidden
    fives = [f"Step {step}" for step in range(15, 61, 5)]
    expect(console).to_have_text("".join(f"{line}\n" for line in fives))
    page.get_by_role("button", name="Copy all").click()
    assert _clipboard_becomes(page, "\n".join([*fives, ""]))

    with _posted(page):
        page.get_by_role("button", name="Show step 25").click()
    expect(console.get_by_text("Step 25", exact=True)).to_have_attribute("data-mark", "error")
    with _posted(page):
        page.get_by_role("button", name="Show step 24").click()  # hidden: no line marked
    expect(console.locator("[data-mark]")).to_have_count(0)
    with _posted(page):
        page.get_by_role("button", name="All lines").click()
    expect(console).to_contain_text("Step 11\nStep 12\n")
    expect(console.get_by_text("Step 24", exact=True)).to_have_attribute("data-mark", "error")
    context.close()


def test_a_console_s_copy_all_writes_its_whole_text_to_the_clipboard(
    browser: Browser, run_base_url: str
) -> None:
    context = browser.new_context(
        base_url=run_base_url, permissions=["clipboard-read", "clipboard-write"]
    )
    page = context.new_page()
    page.goto("/")
    with _posted(page):
        page.get_by_role("button", name="Run").click()
    console = page.locator("pre")
    expect(console).to_contain_text("Progress 100%")

    button = page.get_by_role("button", name="Copy all")
    width = _box(button)["width"]
    copied = button.get_by_text("Copied", exact=True)
    expect(copied).to_have_css("opacity", "0")
    button.click()

    lines = ["Ready <ok>", *(f"Step {step}" for step in range(1, 31)), "Progress 100%"]
    expect(page.get_by_role("status").filter(has_text="Copied")).to_have_text("Copied")
    expect(copied).to_have_css("opacity", "1")
    assert _box(button)["width"] == pytest.approx(width, abs=0.5)
    assert _clipboard_becomes(page, "\n".join(lines))

    # A denied write selects the output for manual copy but must not say it was copied.
    protocol = context.new_cdp_session(page)
    context.clear_permissions()
    context_id = protocol.send("Target.getTargetInfo")["targetInfo"]["browserContextId"]
    for unsanitized in (True, False):
        protocol.send(
            "Browser.setPermission",
            {
                "permission": {"name": "clipboard-write", "allowWithoutSanitization": unsanitized},
                "setting": "denied",
                "origin": run_base_url,
                "browserContextId": context_id,
            },
        )
    button.click()
    page.wait_for_function(
        "() => window.getSelection()?.toString().includes('Progress 100%')", timeout=5000
    )
    expect(copied).to_have_css("opacity", "0")
    expect(page.get_by_role("status").filter(has_text="Copied")).to_have_count(0)
    context.close()


def test_a_text_editor_numbers_its_lines_indents_with_tab_and_copies_and_saves_its_text(
    browser: Browser, deck_base_url: str
) -> None:
    context = browser.new_context(
        base_url=deck_base_url, permissions=["clipboard-read", "clipboard-write"]
    )
    page = context.new_page()
    page.goto("/")
    field = page.get_by_role("textbox")
    field.click()
    field.press("Escape")  # as if to leave with Tab, but the user clicks out instead
    page.get_by_text("study.export", exact=True).click()
    expect(field).not_to_be_focused()
    field.click(position={"x": 2, "y": 2})  # back in, before the first line's first letter
    field.press("Tab")
    expect(field).to_have_value(f"    {EXPORT}")  # the Escape before the click went with it
    field.press("Control+End")
    field.press("Enter")
    field.press("Tab")
    field.press_sequentially("P mpi_nbcpu 2")
    edited = f"    {EXPORT}\n    P mpi_nbcpu 2"
    expect(field).to_have_value(edited)
    expect(field).to_be_focused()  # Tab typed, it didn't leave
    # the numbers follow the new line, and the bar says where the caret is
    expect(page.locator(".cui-editor-lines > span")).to_have_text(["1", "2", "3", "4", "5"])
    expect(page.get_by_text("Line 5, column 18")).to_be_visible()
    field.press("Home")
    expect(page.get_by_text("Line 5, column 1", exact=True)).to_be_visible()
    field.press("Escape")
    field.press("Tab")
    expect(field).not_to_be_focused()

    # the text the field shows, the edit too: not the text the page came with
    page.get_by_role("button", name="Copy all").click()
    assert _clipboard_becomes(page, edited)
    with page.expect_download() as download:
        page.get_by_role("button", name="Save as").click()
    assert download.value.suggested_filename == "study.export"
    assert Path(download.value.path()).read_text(encoding="utf-8") == edited
    context.close()


def test_a_text_editor_colors_the_text_typed_never_older_text_and_searches_it(
    browser: Browser, comm_base_url: str
) -> None:
    context = browser.new_context(base_url=comm_base_url)
    page = context.new_page()
    held: list[Route] = []

    def hold(route: Route) -> None:
        held.append(route)  # each edit's answer, held until the test lets it go

    def held_count(count: int) -> None:
        """Wait, bounded, until `count` edits are held: Playwright calls `hold` between calls."""
        for _ in range(200):
            if len(held) == count:
                return
            page.evaluate("() => new Promise(requestAnimationFrame)")
        assert len(held) == count

    page.route("**/_composeui/widget/**", hold)
    page.goto("/")
    field = page.get_by_role("textbox", name="study.comm")
    shown = page.locator(".cui-editor-colors")
    field.click()
    field.press("Control+End")
    field.press_sequentially('\nx = "')
    held_count(1)
    field.press_sequentially('beam"')  # the next edit waits for its answer
    expect(shown).to_have_text(f'{COMM}\nx = "beam"')  # shown at once, plain

    # the colors of the older text come: the text typed since stays shown, plain
    with page.expect_response("**/_composeui/widget/**"):
        held.pop(0).continue_()
    held_count(1)
    assert shown.evaluate("pre => pre.textContent") == field.input_value()
    expect(shown.locator(".cui-hl-string")).to_have_count(0)
    with page.expect_response("**/_composeui/widget/**"):
        held.pop(0).continue_()
    expect(shown.locator(".cui-hl-string")).to_have_text('"beam"')  # its own colors
    page.unroute("**/_composeui/widget/**")

    search = page.get_by_role("searchbox", name="Search")
    search.fill("mesh")
    expect(page.get_by_text("1 of 2")).to_be_visible()
    search.press("Enter")
    expect(page.get_by_text("2 of 2")).to_be_visible()
    field.press("Control+Home")
    field.press_sequentially("mesh")  # a match before the current one
    expect(page.get_by_text("3 of 3")).to_be_visible()

    # the editor comes again, in French: its search too, the query kept
    page.get_by_role("button", name="Language").click()
    page.get_by_role("button", name="Français").click()
    search = page.get_by_role("searchbox", name="Rechercher")
    expect(search).to_have_value("mesh")
    expect(page.get_by_text("3 sur 3")).to_be_visible()
    context.close()


def _read_only_deck() -> DeckMainView:
    view = DeckMainView()
    view.deck.is_read_only = True
    return view


def _enlarged_editor(browser: Browser, base_url: str) -> tuple[BrowserContext, Locator]:
    """Open the app of `base_url` in a window of 1000 by 700, and get its editor, enlarged."""
    context = browser.new_context(base_url=base_url)
    page = context.new_page()
    page.set_viewport_size({"width": 1000, "height": 700})
    page.goto("/")
    editor = page.locator("[data-enlargeable]")
    editor.get_by_role("button", name="Enlarge").click()
    expect(editor.get_by_role("button", name="Restore")).to_be_visible()
    return context, editor


def test_an_enlarged_text_editor_fills_the_window_and_goes_back_at_a_second_escape(
    browser: Browser, enlarge_deck_base_url: str
) -> None:
    context = browser.new_context(base_url=enlarge_deck_base_url)
    page = context.new_page()
    page.set_viewport_size({"width": 1000, "height": 700})
    page.goto("/")
    editor = page.locator("[data-enlargeable]")
    field = editor.get_by_role("textbox")
    own = field.bounding_box()
    assert own is not None

    editor.get_by_role("button", name="Enlarge").click()

    expect(editor.get_by_role("button", name="Restore")).to_be_visible()
    box = editor.bounding_box()
    assert box is not None
    assert (box["x"], box["y"], box["width"], box["height"]) == (0, 0, 1000, 700)
    enlarged = field.bounding_box()
    assert enlarged is not None
    assert enlarged["height"] > own["height"] + 200  # its text takes the height left
    field.click()
    field.press("Control+End")
    with _posted(page):
        field.press_sequentially("\nP ncpus 4")
    expect(field).to_have_value(f"{EXPORT}\nP ncpus 4")
    expect(page.locator(".cui-editor-lines > span")).to_have_count(5)

    field.press("Escape")  # the field's, to leave it with Tab: it stays enlarged
    expect(editor.get_by_role("button", name="Restore")).to_be_visible()
    field.press("Escape")
    expect(editor.get_by_role("button", name="Enlarge")).to_be_visible()
    assert field.bounding_box() == own
    context.close()


def test_an_enlarged_text_editor_s_search_empties_then_puts_it_back_at_escape(
    browser: Browser, enlarge_deck_base_url: str
) -> None:
    context, editor = _enlarged_editor(browser, enlarge_deck_base_url)
    (page,) = context.pages
    search = editor.get_by_role("searchbox")
    search.fill("comm")
    expect(editor.locator("[data-editor-matches]")).to_have_text("1 of 2")
    # Enter held down goes on to each match, as it posts nothing: around, to the first one
    page.keyboard.down("Enter")
    expect(editor.locator("[data-editor-matches]")).to_have_text("2 of 2")
    page.keyboard.down("Enter")
    page.keyboard.up("Enter")
    expect(editor.locator("[data-editor-matches]")).to_have_text("1 of 2")

    search.press("Escape")  # the browser empties the search
    expect(search).to_have_value("")
    expect(editor.get_by_role("button", name="Restore")).to_be_visible()
    search.press("Escape")
    expect(editor.get_by_role("button", name="Enlarge")).to_be_visible()
    context.close()


def test_an_enlarged_read_only_text_editor_goes_back_at_the_first_escape(
    browser: Browser, read_only_enlarge_deck_base_url: str
) -> None:
    context, editor = _enlarged_editor(browser, read_only_enlarge_deck_base_url)
    field = editor.get_by_role("textbox")
    field.click()

    field.press("Escape")  # nothing in a text read only takes it

    expect(editor.get_by_role("button", name="Enlarge")).to_be_visible()
    context.close()


def _deck_dialog(browser: Browser, base_url: str) -> tuple[BrowserContext, Locator]:
    """Open the app of `base_url` in a window of 1000 by 700, then its dialog."""
    context = browser.new_context(base_url=base_url)
    page = context.new_page()
    page.set_viewport_size({"width": 1000, "height": 700})
    page.goto("/")
    with _posted(page):
        page.get_by_role("button", name="Edit").click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_be_visible()
    return context, dialog


def test_a_text_editor_s_first_escape_leaves_its_dialog_open_and_the_next_closes_it(
    browser: Browser, dialog_deck_base_url: str
) -> None:
    context, dialog = _deck_dialog(browser, dialog_deck_base_url)
    field = dialog.get_by_role("textbox", name="study.export")
    field.click()

    field.press("Escape")  # the field's, to leave it with Tab
    expect(dialog).to_be_visible()
    expect(field).to_be_focused()

    field.press("Escape")
    expect(dialog).to_be_hidden()
    context.close()


@pytest.mark.parametrize("name", ["chart", "editor"])
def test_escape_puts_an_enlarged_view_back_in_its_dialog_which_stays_open(
    browser: Browser, dialog_deck_base_url: str, name: str
) -> None:
    context, dialog = _deck_dialog(browser, dialog_deck_base_url)
    view = dialog.locator("[data-enlargeable]").nth(["editor", "chart"].index(name))
    view.get_by_role("button", name="Enlarge").click()
    expect(view.get_by_role("button", name="Restore")).to_be_visible()
    if name == "editor":
        field = view.get_by_role("textbox", name="study.export")
        field.click()
        field.press("Escape")  # the field's, to leave it with Tab
        expect(view.get_by_role("button", name="Restore")).to_be_visible()
        field.press("Escape")
    else:
        view.get_by_role("button", name="Restore").press("Escape")

    expect(view.get_by_role("button", name="Enlarge")).to_be_visible()
    expect(dialog).to_be_visible()
    context.close()


def test_a_dialog_holding_an_enlarged_table_leaves_escape_to_its_fields_and_stays_open(
    browser: Browser, dialog_deck_base_url: str
) -> None:
    context, dialog = _deck_dialog(browser, dialog_deck_base_url)
    table = dialog.locator("[data-enlargeable]").nth(2)
    table.get_by_role("button", name="Enlarge").click()
    restore = table.get_by_role("button", name="Restore")
    search = table.get_by_role("searchbox")
    page = search.page
    with _posted(page):
        search.press_sequentially("Run 1")

    search.press("Escape")  # the browser empties it
    expect(search).to_have_value("")
    search.press("Escape")  # empty: nothing to do, as on the page
    search.press("Escape")  # twice: the browser lets a dialog refuse it only once
    with _posted(page):
        table.get_by_role("button", name="+ Filter").click()
    value = table.get_by_role("textbox", name="Value")
    value.press("Escape")  # the filter's editor closes
    expect(value).to_have_count(0)
    expect(restore).to_be_visible()
    expect(dialog).to_be_visible()

    restore.press("Escape")
    expect(table.get_by_role("button", name="Enlarge")).to_be_visible()
    expect(dialog).to_be_visible()
    context.close()


def test_escape_in_a_dialog_over_an_enlarged_view_closes_the_dialog_alone(
    browser: Browser, dialog_deck_base_url: str
) -> None:
    context = browser.new_context(base_url=dialog_deck_base_url)
    page = context.new_page()
    page.goto("/")
    chart = page.locator("[data-enlargeable]").filter(has_text="Flow")
    chart.get_by_role("button", name="Enlarge").click()
    with _posted(page):
        page.keyboard.press("Alt+Shift+KeyE")  # Edit the run, from the Run menu
    dialog = page.get_by_role("dialog")
    expect(dialog).to_be_visible()
    script = dialog.get_by_role("textbox", name="run.sh")
    script.focus()

    script.press("Escape")  # read only, but the dialog's: not the chart's under it

    expect(dialog).to_be_hidden()
    expect(chart.get_by_role("button", name="Restore")).to_be_visible()
    context.close()


def test_tab_goes_around_an_enlarged_view_never_to_a_control_under_it(
    browser: Browser, list_deck_base_url: str
) -> None:
    context, editor = _enlarged_editor(browser, list_deck_base_url)
    page = editor.page
    posts: list[str] = []
    page.on(
        "request", lambda request: posts.append(request.url) if request.method == "POST" else None
    )
    field = editor.get_by_role("textbox", name="study.export")
    search = editor.get_by_role("searchbox")
    field.click()

    with _posted(page):
        field.press("Tab")  # the text's: it indents
    expect(field).to_be_focused()
    field.press("Escape")
    field.press("Tab")  # past the text, the drop-down list lies under the editor
    expect(search).to_be_focused()
    search.press("Shift+Tab")  # before the search, the header's buttons do
    expect(field).to_be_focused()

    with _posted(page):  # a last post, after any that the list would have sent as it opened
        field.press("x")
    editor_url = field.get_attribute("hx-post")
    assert editor_url is not None
    assert [url for url in posts if not url.endswith(editor_url)] == []
    context.close()


def test_an_enlarged_view_drawn_again_under_a_dialog_goes_back_under_it(
    browser: Browser, dialog_deck_base_url: str
) -> None:
    context = browser.new_context(base_url=dialog_deck_base_url)
    page = context.new_page()
    page.goto("/")
    chart = page.locator("[data-enlargeable]").filter(has_text="Flow")
    chart.get_by_role("button", name="Enlarge").click()
    with _posted(page):
        page.keyboard.press("Alt+Shift+KeyE")  # Edit the run, from the Run menu
    dialog = page.get_by_role("dialog")
    redraw = dialog.get_by_role("button", name="Redraw the flow")

    with _posted(page):
        redraw.click()  # the chart under the dialog, drawn again

    expect(chart.get_by_role("button", name="Enlarge")).to_be_visible()
    with _posted(page):
        redraw.click()  # still on top: Playwright clicks only a button that nothing covers
    expect(dialog).to_be_visible()
    context.close()


def test_a_read_only_text_editor_is_left_with_tab(browser: Browser) -> None:
    with _serve(WebApplication(build_main_view=_read_only_deck).create_starlette_app()) as url:
        context = browser.new_context(base_url=url)
        page = context.new_page()
        page.goto("/")
        field = page.get_by_role("textbox", name="study.export")
        field.click()
        field.press("Tab")  # nothing to indent: the browser moves the focus
        expect(field).not_to_be_focused()
        expect(field).to_have_value(EXPORT)
        context.close()


def test_a_text_editor_on_a_phone_wraps_its_long_lines_each_beside_its_number(
    browser: Browser, comm_base_url: str
) -> None:
    context = browser.new_context(base_url=comm_base_url, viewport={"width": 1000, "height": 760})
    page = context.new_page()
    page.goto("/")
    field = page.get_by_role("textbox", name="study.comm")
    numbers = page.locator(".cui-editor-lines > span")
    lines = page.locator(".cui-editor-colors > span")
    expect(numbers).to_have_count(2)
    page.set_viewport_size({"width": 375, "height": 760})  # a phone turned upright
    # the numbers follow the lines wrapped anew, without an edit
    expect(numbers.nth(0)).to_have_css("height", f"{_box(lines.nth(0))['height']:g}px")

    def beside(line: int) -> None:
        """Check that the number of `line`, from 0, stands beside its first row."""
        number, text = _box(numbers.nth(line)), _box(lines.nth(line))
        assert number["y"] == pytest.approx(text["y"], abs=0.5)

    row = field.evaluate("field => parseFloat(getComputedStyle(field).lineHeight)")
    assert _box(lines.nth(0))["height"] >= 2 * row  # wrapped, on several rows
    assert _box(numbers.nth(0))["height"] == pytest.approx(_box(lines.nth(0))["height"])
    beside(1)
    field.click()
    field.press("Control+End")
    with _posted(page):  # typed, shown plain, then in its colors: wrapped both times
        field.press_sequentially(f'\nnote = "{"long " * 12}"\nFIN()')
        beside(2)
        beside(3)
    expect(lines.nth(2).locator(".cui-hl-string")).to_have_count(1)
    beside(3)  # in the server's colors
    assert field.evaluate("field => field.scrollWidth - field.clientWidth") == 0
    context.close()


def test_a_text_editor_in_a_dialog_scrolls_its_long_lines_sideways_beside_their_numbers(
    browser: Browser, script_base_url: str
) -> None:
    context = browser.new_context(base_url=script_base_url)
    page = context.new_page()
    page.goto("/")
    with _posted(page):
        page.get_by_role("button", name="Show script").click()
    field = page.get_by_role("textbox", name="run.sh")
    expect(field).to_be_visible()
    numbers = page.locator(".cui-editor-lines > span")
    lines = page.locator(".cui-editor-colors > span")
    expect(numbers).to_have_count(4)

    # the long line on one row, as on a wide page: the dialog is narrower than 32rem
    row = field.evaluate("field => parseFloat(getComputedStyle(field).lineHeight)")
    assert _box(lines.nth(2))["height"] == pytest.approx(row)
    assert field.evaluate("field => field.scrollWidth - field.clientWidth") > 0
    for line in range(4):
        assert _box(numbers.nth(line))["y"] == pytest.approx(_box(lines.nth(line))["y"], abs=0.5)

    # the text under the field follows it sideways, scrolled with the wheel (a read-only
    # field's caret doesn't take End in Chromium)
    field.hover()
    page.mouse.wheel(200, 0)
    page.wait_for_function(
        "([field, shown]) => field.scrollLeft > 0 && shown.scrollLeft === field.scrollLeft",
        arg=[field.element_handle(), page.locator(".cui-editor-colors").element_handle()],
    )
    context.close()


def test_escape_closes_a_content_dialog_of_kind_message_once_accepted(
    browser: Browser, script_base_url: str
) -> None:
    context = browser.new_context(base_url=script_base_url)
    page = context.new_page()
    page.goto("/")
    dialog = page.get_by_role("dialog", name="Script")
    with _posted(page):
        page.get_by_role("button", name="Show script").click()
    expect(dialog).to_be_visible()
    expect(dialog.locator(".modal-action button")).to_have_text(["Close"])

    # the browser leaves it open: the server's answer closes it
    with _posted(page):
        page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()

    with _posted(page):
        page.get_by_role("button", name="Show script").click()
    with _posted(page):
        dialog.get_by_role("button", name="Close").click()
    expect(dialog).to_be_hidden()
    context.close()


class _UnreadScriptApp(WebApplication[ScriptMainView]):
    """The script's dialog, its Close disabled: its Escape accepts, which is refused."""

    def __init__(self) -> None:
        super().__init__(build_main_view=ScriptMainView)

    @override
    def setup_session(self, main_view: ScriptMainView) -> None:
        main_view.script.is_accept_enabled = False


def test_escape_leaves_a_content_dialog_of_kind_message_open_while_refused(
    browser: Browser,
) -> None:
    with _serve(_UnreadScriptApp().create_starlette_app()) as url:
        context = browser.new_context(base_url=url)
        page = context.new_page()
        page.goto("/")
        dialog = page.get_by_role("dialog", name="Script")
        with _posted(page):
            page.get_by_role("button", name="Show script").click()
        expect(dialog).to_be_visible()

        for _ in range(3):  # the browser refuses only the first `cancel` by itself
            with _posted(page):
                page.keyboard.press("Escape")
            expect(dialog).to_have_js_property("open", value=True)
        expect(dialog).to_be_visible()
        context.close()


@define_view
class _ImportMainView(MainView):
    name: InputView = child(InputView)
    importing: ProgressDialogView = child(ProgressDialogView, title="Import")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.release = threading.Event()
        self.task = self.jobs.task(lambda _job: self.release.wait(30))
        self.task.show_progress(self.importing, delay=0)
        self.name.text_changed.connect(self._start)

    def _start(self, _text: str) -> None:
        self.task.start()


def test_a_progress_dialog_stays_open_in_the_browser_until_the_work_asked_to_stop_ends(
    browser: Browser,
) -> None:
    built: list[_ImportMainView] = []

    def build() -> _ImportMainView:
        built.append(_ImportMainView())
        return built[-1]

    with _serve(WebApplication(build_main_view=build).create_starlette_app()) as url:
        context = browser.new_context(base_url=url)
        page = context.new_page()
        page.goto("/")
        main_view = built[-1]
        try:
            page.get_by_role("textbox").press_sequentially("Pump")
            page.keyboard.press("Tab")
            dialog = page.get_by_role("dialog", name="Import")
            expect(dialog).to_be_visible()

            page.keyboard.press("Enter")  # typed for the page, as the dialog opened by itself
            for _ in range(3):  # the browser refuses only the first `cancel` by itself
                page.keyboard.press("Escape")
            expect(dialog.get_by_role("button", name="Cancel")).to_be_disabled()
            expect(dialog).to_have_js_property("open", value=True)
        finally:
            main_view.release.set()
        expect(dialog).to_be_hidden()
        context.close()


@define_view
class _SlowStudyMainView(MainView):
    """Its Save, and its Open once the file is read, wait for the test."""

    extension = ".slow"

    name: InputView = child(InputView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.go_on = threading.Event()
        self.is_opened = threading.Event()
        self.file_menu.save.triggered.connect(self._wait)
        self.loaded.connect(self._wait_opened)

    def _wait(self) -> None:
        assert self.go_on.wait(30)

    def _wait_opened(self) -> None:
        if self.state_filepath is not None:  # not as the session starts
            self.is_opened.set()
            self._wait()


@pytest.fixture
def slow_study(browser: Browser) -> Iterator[tuple[Page, _SlowStudyMainView]]:
    built: list[_SlowStudyMainView] = []

    def build() -> _SlowStudyMainView:
        built.append(_SlowStudyMainView())
        return built[-1]

    with _serve(WebApplication(build_main_view=build).create_starlette_app()) as url:
        context = browser.new_context(base_url=url)
        page = context.new_page()
        page.goto("/")
        try:
            yield page, built[-1]
        finally:
            built[-1].go_on.set()
        context.close()


def _choose_study(page: Page, *, size: int = 0) -> None:
    study = json.dumps({"name": {"text": "Zoe"}}) + " " * size
    page.get_by_label("Open").set_input_files(
        {"name": "zoe.slow", "mimeType": "application/json", "buffer": study.encode()}
    )


@pytest.mark.parametrize("asks_first", [False, True])
def test_the_page_waits_in_a_dialog_while_a_study_takes_long_to_open(
    slow_study: tuple[Page, _SlowStudyMainView], *, asks_first: bool
) -> None:
    page, main_view = slow_study
    field = page.get_by_role("textbox")
    if asks_first:
        with _posted(page):
            field.press_sequentially("Ada")
    _choose_study(page)
    if asks_first:
        page.get_by_role("button", name="Discard").click()

    dialog = page.get_by_role("dialog", name="Opening zoe.slow…")
    expect(dialog).to_be_visible()
    for _ in range(3):  # the browser refuses only the first `cancel` by itself
        page.keyboard.press("Escape")
    expect(dialog).to_have_js_property("open", value=True)
    cancel = dialog.get_by_role("button", name="Cancel")
    if asks_first:  # the file is there already
        expect(cancel).to_be_hidden()
    else:
        expect(cancel).to_be_disabled()

    main_view.go_on.set()
    expect(dialog).to_be_hidden()
    expect(field).to_have_value("Zoe")


def test_cancel_stops_the_upload_of_a_study_and_the_next_change_goes_at_once(
    slow_study: tuple[Page, _SlowStudyMainView],
) -> None:
    page, main_view = slow_study
    network = page.context.new_cdp_session(page)
    slow = {"offline": False, "latency": 0, "downloadThroughput": -1, "uploadThroughput": 50_000}
    network.send("Network.enable")
    network.send("Network.emulateNetworkConditions", slow)
    page.evaluate(
        """() => {
          window.cuiToasts = 0;
          new MutationObserver(() => {
            if (document.querySelector("body > [data-cui=connection]")) window.cuiToasts += 1;
          }).observe(document.body, {childList: true});
        }"""
    )
    _choose_study(page, size=2_000_000)
    dialog = page.get_by_role("dialog", name="Opening zoe.slow…")
    with page.expect_response("**/_composeui/jobs") as poll:
        dialog.get_by_role("button", name="Cancel").click()
    expect(dialog).to_be_hidden()
    network.send("Network.emulateNetworkConditions", {**slow, "uploadThroughput": -1})

    with _posted(page):
        page.get_by_role("textbox").press_sequentially("Ada")
    assert main_view.name.text.startswith("A")
    # the later posts don't wait for the one that won't come, and nothing says that it is lost
    assert poll.value.request.header_value("x-composeui-failed") is not None
    assert page.evaluate("window.cuiToasts") == 0


def test_an_open_canceled_once_the_server_has_the_file_still_shows_the_study(
    slow_study: tuple[Page, _SlowStudyMainView],
) -> None:
    """The click can come before the page hears that the whole file left: the study is open."""
    page, main_view = slow_study
    page.evaluate(
        """() => {
          const listen = XMLHttpRequestUpload.prototype.addEventListener;
          XMLHttpRequestUpload.prototype.addEventListener = function (type, ...rest) {
            if (type !== "load") listen.call(this, type, ...rest);
          };
        }"""
    )
    _choose_study(page)
    dialog = page.get_by_role("dialog", name="Opening zoe.slow…")
    expect(dialog).to_be_visible()
    assert main_view.is_opened.wait(30)
    dialog.get_by_role("button", name="Cancel").click()
    expect(dialog).to_be_hidden()

    main_view.go_on.set()
    expect(page.get_by_role("textbox")).to_have_value("Zoe")


def test_the_page_waits_in_a_dialog_while_a_study_takes_long_to_save(
    slow_study: tuple[Page, _SlowStudyMainView],
) -> None:
    page, main_view = slow_study
    # Playwright's locators wait for Save's answer: the page tells what it shows
    page.evaluate(
        """() => {
          const show = HTMLDialogElement.prototype.showModal;
          HTMLDialogElement.prototype.showModal = function () {
            show.call(this);
            this.addEventListener("close", () => console.log("closed"));
            console.log("shown: " + this.ariaLabel);
          };
        }"""
    )
    save = page.get_by_role("button", name="Save", exact=True)

    def is_shown(message: ConsoleMessage) -> bool:
        return message.text == "shown: Saving the study…"

    def is_closed(message: ConsoleMessage) -> bool:
        return message.text == "closed"

    with page.expect_download():
        with page.expect_console_message(is_shown):
            save.click(no_wait_after=True)
        with page.expect_console_message(is_closed):
            main_view.go_on.set()

    main_view.go_on.clear()
    with page.expect_download():
        with page.expect_console_message(is_shown):
            save.click(no_wait_after=True)
        # the user can leave it, as an answer that the browser stopped never comes
        with page.expect_console_message(is_closed):
            page.keyboard.press("Tab")
            page.keyboard.press("Enter")  # Close, its only button
        main_view.go_on.set()


def test_a_new_study_after_an_open_canceled_doesn_t_say_that_the_study_opens(
    slow_study: tuple[Page, _SlowStudyMainView],
) -> None:
    """New asks its question in the dialog that asked Open's."""
    page, main_view = slow_study
    with _posted(page):
        page.get_by_role("textbox").press_sequentially("Ada")
    _choose_study(page)
    with _posted(page):
        page.get_by_role("button", name="Cancel").click()
    is_new = threading.Event()

    def hold() -> None:
        is_new.set()
        assert main_view.go_on.wait(30)

    main_view.loaded.connect(hold)
    # the page's time stands still, however slow the machine is
    page.clock.install()
    page.clock.pause_at(
        datetime.datetime.now(tz=datetime.timezone.utc) + datetime.timedelta(minutes=1)
    )
    page.get_by_role("button", name="New", exact=True).click()
    page.get_by_role("button", name="Discard").click()
    assert is_new.wait(30)
    page.clock.run_for(5000)
    expect(page.get_by_role("dialog", name="Opening zoe.slow…")).to_have_count(0)

    main_view.go_on.set()
    expect(page.get_by_role("textbox")).to_have_value("")


def test_a_study_quick_to_open_shows_no_dialog(
    slow_study: tuple[Page, _SlowStudyMainView],
) -> None:
    page, main_view = slow_study
    main_view.go_on.set()
    page.evaluate(
        """() => {
          window.cuiOpened = 0;
          const show = HTMLDialogElement.prototype.showModal;
          HTMLDialogElement.prototype.showModal = function () {
            window.cuiOpened += 1;
            show.call(this);
          };
        }"""
    )
    # the page's time stands still, however slow the machine is, until the study shows
    page.clock.install()
    page.clock.pause_at(
        datetime.datetime.now(tz=datetime.timezone.utc) + datetime.timedelta(minutes=1)
    )
    _choose_study(page)
    expect(page.get_by_role("textbox")).to_have_value("Zoe")
    page.clock.run_for(5000)
    assert page.evaluate("window.cuiOpened") == 0


def test_a_table_row_is_selected_by_click_or_enter_and_keeps_the_focus(
    horizontal_page: Page,
) -> None:
    page = horizontal_page
    page.goto("/")
    north, south = (page.get_by_role("row", name=name) for name in ("North", "South"))

    with _posted(page):
        north.click()
    expect(north).to_have_attribute("aria-current", "true")

    south.focus()
    with _posted(page):
        page.keyboard.press("Enter")
    expect(south).to_have_attribute("aria-current", "true")
    expect(north).not_to_have_attribute("aria-current", "true")
    # the table was swapped back, the row that had the focus keeps it
    expect(south).to_be_focused()


def test_a_date_input_s_calendar_names_its_days_in_the_page_s_language_and_picks_one(
    browser: Browser, bookings_base_url: str
) -> None:
    context = browser.new_context(base_url=bookings_base_url)
    page = context.new_page()
    page.goto("/")
    field = page.get_by_label("Arrival")
    expect(field).to_have_value("18/10/2026")
    button = page.get_by_role("button", name="Choisir une date")
    calendar = page.locator("calendar-date")

    button.click()
    expect(calendar).to_be_visible()
    with _posted(page):
        # its days named in the page's language, French, not the browser's
        calendar.get_by_role("button", name="25 octobre").click()
    expect(field).to_have_value("25/10/2026")
    expect(calendar).to_be_hidden()
    expect(button).to_be_focused()  # back where it was, through the field's swap

    button.press("Enter")
    # opened on the date, focused, so the arrows move from it
    expect(calendar.get_by_role("button", name="25 octobre")).to_be_focused()
    page.keyboard.press("ArrowRight")
    expect(calendar.get_by_role("button", name="26 octobre")).to_be_focused()
    with _posted(page):
        page.keyboard.press("Enter")
    expect(field).to_have_value("26/10/2026")
    button.press("Enter")
    expect(calendar.get_by_role("button", name="26 octobre")).to_be_focused()
    page.keyboard.press("ArrowRight")
    expect(calendar.get_by_role("button", name="27 octobre")).to_be_focused()
    page.keyboard.press("Escape")  # closed, nothing picked
    expect(calendar).to_be_hidden()
    expect(field).to_have_value("26/10/2026")
    context.close()


def test_a_date_input_s_calendar_opened_before_cally_loads_ends_up_focused_in_its_language(
    browser: Browser, bookings_base_url: str
) -> None:
    context = browser.new_context(base_url=bookings_base_url)
    page = context.new_page()
    held: list[Route] = []

    def hold(route: Route) -> None:
        held.append(route)  # answered only once the calendar is open

    # Cally held back, as on a slow network
    page.route("**/static/cally.js*", hold)
    page.goto("/", wait_until="domcontentloaded")  # not the load, which waits for Cally
    button = page.get_by_role("button", name="Choisir une date")
    button.click()
    calendar = page.locator("calendar-date")
    expect(calendar).to_be_visible()
    assert page.evaluate("customElements.get('calendar-date') === undefined")

    held[0].continue_()
    # once loaded, as a calendar opened then: on the date, focused, named in French
    expect(calendar.get_by_role("button", name="18 octobre")).to_be_focused()
    context.close()


def test_a_file_picked_in_the_browser_s_picker_is_uploaded_its_copy_s_path_shown(
    browser: Browser, data_files_base_url: str
) -> None:
    context = browser.new_context(base_url=data_files_base_url)
    page = context.new_page()
    _intercept_file_choosers(page)
    page.goto("/")
    field = page.get_by_label("Measurements")
    with page.expect_file_chooser() as chooser, _posted(page):
        # the field's: the file upload's own comes after it
        page.get_by_role("button", name="Choose a file").first.click()
        payload: FilePayload = {"name": "flows.csv", "mimeType": "text/csv", "buffer": b"1,2"}
        chooser.value.set_files(files=[payload])
    expect(field).to_have_value(re.compile(r"flows\.csv$"))
    context.close()


def test_a_file_of_the_server_is_picked_in_the_list_its_folders_open_in_place(
    browser: Browser, study_files_base_url: str
) -> None:
    context = browser.new_context(base_url=study_files_base_url)
    page = context.new_page()
    page.goto("/")
    field = page.get_by_label("Study")
    browse = page.get_by_role("button", name="Choose a file")
    with _posted(page):
        browse.click()
    files = page.get_by_role("dialog", name="Choose a file")
    expect(files).to_be_visible()

    # a folder shows its files in the dialog, swapped open again, the focus in it
    with _posted(page):
        files.get_by_role("button", name="locales").click()
    parent = files.get_by_role("button", name="Parent folder")
    expect(parent).to_be_visible()
    expect(files.locator(":focus")).to_have_count(1)
    with _posted(page):
        parent.click()
    with _posted(page):
        files.get_by_role("button", name="studyfiles.py").click()

    expect(files).to_have_count(0)
    expect(field).to_have_value(re.compile(r"studyfiles\.py$"))
    expect(browse).to_be_focused()  # back where it was
    with _posted(page):
        browse.click()
    expect(files).to_be_visible()
    with _posted(page):
        page.keyboard.press("Escape")
    expect(files).to_have_count(0)
    context.close()


def test_a_folder_of_the_server_is_chosen_in_the_list_its_button_focused_again(
    browser: Browser, study_files_base_url: str
) -> None:
    context = browser.new_context(base_url=study_files_base_url)
    page = context.new_page()
    page.goto("/")
    results = page.get_by_label("Results")
    browse = page.get_by_role("button", name="Choose a folder")
    expect(browse).to_have_count(1)  # Scratch, without roots, has none: it's typed
    with _posted(page):
        browse.click()
    folders = page.get_by_role("dialog", name="Choose a folder")
    with _posted(page):
        folders.get_by_role("button", name="locales").click()
    expect(folders.get_by_role("button", name="Parent folder")).to_be_focused()

    with _posted(page):
        folders.get_by_role("button", name="Choose this folder").click()

    expect(folders).to_have_count(0)
    expect(results).to_have_value(re.compile(r"locales$"))
    expect(browse).to_be_focused()
    context.close()


def test_a_path_to_save_to_is_picked_with_the_name_typed_a_file_replaced_once_agreed(
    browser: Browser, study_files_base_url: str
) -> None:
    context = browser.new_context(base_url=study_files_base_url)
    page = context.new_page()
    page.goto("/")
    report = page.get_by_label("Report")
    browse = page.get_by_role("button", name="Save as")
    with _posted(page):
        browse.click()
    files = page.get_by_role("dialog", name="Save as")
    name = files.get_by_label("File name")

    # a new file: Enter saves it, its extension added, the "…" button focused again
    name.fill("summary")
    with _posted(page):
        name.press("Enter")
    expect(files).to_have_count(0)
    expect(report).to_have_value(re.compile(r"summary\.py$"))
    expect(browse).to_be_focused()
    # a file that exists: replaced once the user agrees
    with _posted(page):
        browse.click()
    with _posted(page):
        files.get_by_role("button", name="studyfiles.py").click()
    expect(name).to_have_value("studyfiles.py")
    with _posted(page):
        files.get_by_role("button", name="Save", exact=True).click()
    expect(files.get_by_role("alert")).to_contain_text("studyfiles.py already exists")
    with _posted(page):
        files.get_by_role("button", name="Replace").click()
    expect(files).to_have_count(0)
    expect(report).to_have_value(re.compile(r"studyfiles\.py$"))
    context.close()


def test_a_file_of_the_server_is_picked_for_a_table_s_cell_its_button_focused_again(
    browser: Browser, study_files_table_base_url: str
) -> None:
    context = browser.new_context(base_url=study_files_table_base_url)
    page = context.new_page()
    page.goto("/")
    commands = page.get_by_role("row").filter(has_text="Commands")
    with _posted(page):
        commands.get_by_role("button", name="File: Choose a file").click()
    files = page.get_by_role("dialog", name="Choose a file")
    expect(files).to_be_visible()

    with _posted(page):
        files.get_by_role("button", name="studyfiles.py").click()

    expect(files).to_have_count(0)
    # the row picked for, not another, shows the path
    expect(commands).to_contain_text(re.compile(r"studyfiles\.py"))
    expect(page.get_by_role("row").filter(has_text="Mesh")).not_to_contain_text("studyfiles")
    expect(commands.get_by_role("button", name="File: Choose a file")).to_be_focused()
    context.close()


def test_a_file_picked_by_a_table_cell_s_button_is_uploaded_its_copy_s_path_shown(
    browser: Browser, data_files_table_base_url: str
) -> None:
    context = browser.new_context(base_url=data_files_table_base_url)
    page = context.new_page()
    _intercept_file_choosers(page)
    page.goto("/")
    levels = page.get_by_role("row").filter(has_text="Levels")
    with page.expect_file_chooser() as chooser, _posted(page):
        levels.get_by_role("button", name="File: Choose a file").click()
        payload: FilePayload = {"name": "levels.csv", "mimeType": "text/csv", "buffer": b"3"}
        chooser.value.set_files(files=[payload])
    # the row picked, not another, shows the copy's path
    expect(levels).to_contain_text(re.compile(r"levels\.csv"))
    expect(page.get_by_role("row").filter(has_text="Flows")).not_to_contain_text("levels")
    context.close()


def test_a_tree_node_keeps_the_focus_through_the_swap_its_toggle_or_selection_brings(
    browser: Browser, site_base_url: str
) -> None:
    context = browser.new_context(base_url=site_base_url)
    page = context.new_page()
    page.goto("/")
    toggle = page.get_by_role("button", name="Building B", expanded=False)
    lobby = page.get_by_role("button", name="Lobby")
    expect(lobby).to_have_count(0)  # collapsed

    toggle.focus()
    with _posted(page):
        page.keyboard.press("Enter")
    expanded = page.get_by_role("button", name="Building B", expanded=True)
    expect(expanded).to_be_focused()

    # past the node's own button and its child's arrow, onto its child, then selected
    for _ in range(3):
        page.keyboard.press("Tab")
    with _posted(page):
        page.keyboard.press("Enter")
    selected = page.locator("[aria-current=true]")
    expect(selected).to_have_text("Floor 1")
    expect(selected).to_be_focused()
    context.close()


def test_typing_in_a_tree_s_search_keeps_the_caret_and_its_button_empties_it(
    browser: Browser, searched_site_base_url: str
) -> None:
    context = browser.new_context(base_url=searched_site_base_url)
    page = context.new_page()
    page.goto("/")
    search = page.get_by_label("Search", exact=True)
    clear = page.get_by_role("button", name="Clear the search")
    parking = page.get_by_role("button", name="Parking")
    lobby = page.get_by_role("button", name="Lobby")
    expect(clear).to_be_hidden()
    with _posted(page):
        search.press_sequentially("Lbby")
    expect(page.get_by_text("No node matches the search")).to_be_visible()
    expect(clear).to_be_visible()
    search.press("Home")
    search.press("ArrowRight")
    with _posted(page):
        search.press("o")
    expect(lobby).to_be_visible()
    expect(parking).to_have_count(0)
    expect(search).to_have_value("Lobby")
    expect(search).to_be_focused()
    expect(search).to_have_js_property("selectionStart", 2)

    with _posted(page):
        clear.click()
    expect(parking).to_be_visible()
    expect(lobby).to_have_count(0)  # Building B collapsed, as the user left it
    expect(search).to_have_value("")
    expect(search).to_be_focused()
    expect(clear).to_be_hidden()
    context.close()


def test_a_splitter_keeps_each_pane_wide_enough_to_read_a_tree_cutting_its_labels_short(
    browser: Browser, site_plan_base_url: str
) -> None:
    context = browser.new_context(base_url=site_plan_base_url)
    page = context.new_page()
    page.set_viewport_size({"width": 1200, "height": 700})
    page.goto("/")
    tree, plan = page.locator("[data-pane]").first, page.locator("[data-pane]").last
    border = page.get_by_role("separator", name="Resize the panes")
    park = page.get_by_role("button", name="Underground car park, level 2")
    expect(park).to_be_visible()

    def drag_border_to(x: float) -> None:
        line = _box(border)
        middle = (line["x"] + line["width"] / 2, line["y"] + line["height"] / 2)
        page.mouse.move(*middle)
        page.mouse.down()
        page.mouse.move(x, middle[1], steps=5)
        with _posted(page):
            page.mouse.up()

    drag_border_to(0)  # as far as the tree's pane lets it: 12rem
    assert _box(tree)["width"] == pytest.approx(192, abs=1)
    # the label ends in an ellipsis, its mark whole inside the pane
    label = park.get_by_text("Underground car park, level 2")
    assert label.evaluate("label => label.scrollWidth > label.clientWidth")
    mark = _box(park.locator("svg"))
    assert mark["x"] + mark["width"] <= _box(tree)["x"] + _box(tree)["width"]

    drag_border_to(1200)  # and the plan's, on the other side
    assert _box(plan)["width"] == pytest.approx(192, abs=1)
    assert not label.evaluate("label => label.scrollWidth > label.clientWidth")
    context.close()


def test_a_table_s_cell_widgets_change_their_cells_without_selecting_their_row(
    variables_page: Page,
) -> None:
    page = variables_page
    page.goto("/")
    keep_all = page.get_by_role("columnheader").get_by_label("Keep")
    stress = page.get_by_role("row").filter(has_text="Stress")
    length = page.get_by_role("row").filter(has_text="Length")
    # some rows checked: the header's box is partly checked
    expect(keep_all).to_have_js_property("indeterminate", value=True)

    with _posted(page):
        stress.get_by_label("Keep").check()
    expect(keep_all).to_be_checked()
    expect(keep_all).to_have_js_property("indeterminate", value=False)
    expect(stress.get_by_label("Keep")).to_be_focused()
    # the box takes its next click, as the row's other widgets do: the page has its new cells
    with _posted(page):
        stress.get_by_label("Keep").uncheck()
    expect(keep_all).to_have_js_property("indeterminate", value=True)
    expect(stress.get_by_label("Keep")).not_to_be_checked()
    with _posted(page):
        stress.get_by_label("Keep").check()
    expect(keep_all).to_be_checked()
    length.get_by_label("Role").focus()  # as the keyboard picks
    with _posted(page):
        length.get_by_label("Role").select_option("Output")
    expect(length.get_by_label("Role")).to_be_focused()
    with _posted(page):
        stress.get_by_role("button", name="Distribution: \u2026").click()
    with _posted(page):
        length.get_by_role("button", name="doc").click()
    # the widgets took their clicks: no row is selected
    expect(page.locator("tr[aria-current]")).to_have_count(0)
    expect(length.get_by_label("Role")).to_have_value("Output")

    # the header's box unchecks every row, keeping the focus
    with _posted(page):
        keep_all.uncheck()
    boxes = page.get_by_role("cell").get_by_label("Keep")
    expect(boxes).to_have_count(2)
    for box in boxes.all():
        expect(box).not_to_be_checked()
    expect(keep_all).to_be_focused()


def test_a_double_click_or_f2_edits_a_cell_keeping_what_is_typed_through_a_swap(
    places_page: Page,
) -> None:
    page = places_page
    page.goto("/")
    lake = page.get_by_role("row").filter(has_text="Lake")
    note = lake.get_by_label("Note")
    # a slow network: the double click's own clicks, selecting the row, are answered
    # only once the user has started typing
    held: list[Route] = []

    def hold_selections(route: Route) -> None:
        if "event=select" in (route.request.post_data or ""):
            held.append(route)
        else:
            route.continue_()

    page.route("**/widget/*", hold_selections)
    with _posted(page):
        lake.get_by_text("Calm").dblclick()
    # the field comes focused, its text selected: typing replaces it
    expect(note).to_be_focused()
    note.press_sequentially("Windy")
    with _posted(page):
        for route in held:
            route.continue_()
    page.unroute("**/widget/*")

    # the table came back with the row selected, the field as the user left it
    expect(lake).to_have_attribute("aria-current", "true")
    expect(note).to_have_value("Windy")
    expect(note).to_be_focused()
    with _posted(page):
        note.press("Enter")
    expect(note).to_have_count(0)
    expect(lake).to_contain_text("Windy")

    # F2 on the row edits its note too; Escape leaves it as it was
    lake.focus()
    with _posted(page):
        page.keyboard.press("F2")
    expect(note).to_be_focused()
    note.press_sequentially("Foggy")
    with _posted(page):
        note.press("Escape")
    expect(note).to_have_count(0)
    expect(lake).to_contain_text("Windy")


@define_view
class _PlacesSidebar(SidebarView):
    places: TableView = child(
        TableView, headers=["Place", "Note"], rows=[["Lake", "Calm"]], editable_columns=[1]
    )


@define_view
class _SidebarPlacesMainView(MainView):
    sidebar: _PlacesSidebar = child(_PlacesSidebar)


def test_escape_in_a_cell_of_a_phone_s_sidebar_leaves_the_cell_as_it_was(
    browser: Browser,
) -> None:
    """The cell's Escape comes before the drawer's, whose focus would post the text typed."""
    views: list[_SidebarPlacesMainView] = []

    def build_view() -> _SidebarPlacesMainView:
        views.append(_SidebarPlacesMainView())
        return views[-1]

    app = WebApplication(build_main_view=build_view).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.set_viewport_size({"width": 400, "height": 700})
        page.goto("/")
        page.get_by_role("button", name="Sidebar").click()
        lake = page.get_by_role("row").filter(has_text="Lake")
        note = lake.get_by_label("Note")
        with _posted(page):
            lake.get_by_text("Calm").dblclick()
        expect(note).to_be_focused()
        note.press_sequentially("Foggy")

        with _posted(page):
            note.press("Escape")

        expect(note).to_have_count(0)
        expect(page.get_by_role("button", name="Sidebar")).to_be_focused()
        assert views[-1].sidebar.places.rows == [["Lake", "Calm"]]


def test_a_double_click_or_enter_opens_a_table_row_once_selected_unless_it_edits(
    places_page: Page,
) -> None:
    page = places_page
    page.goto("/")
    lake, harbour = (page.get_by_role("row").filter(has_text=name) for name in ("Lake", "Harbour"))
    status_bar = page.locator("footer")

    # a click only selects
    with _posted(page):
        harbour.get_by_text("Harbour").click()
    expect(harbour).to_have_attribute("aria-current", "true")
    with _posted(page):
        lake.get_by_text("Lake").dblclick()
    expect(status_bar).to_have_text("Opened Lake (1)")
    expect(lake).to_have_attribute("aria-current", "true")

    harbour.focus()
    with _posted(page):
        page.keyboard.press("Enter")
    expect(status_bar).to_have_text("Opened Harbour (2)")
    expect(harbour).to_have_attribute("aria-current", "true")

    # a double click on a note edits it, and Enter in its field opens nothing
    with _posted(page):
        lake.get_by_text("Calm").dblclick()
    note = lake.get_by_label("Note")
    expect(note).to_be_focused()
    with _posted(page):
        note.press("Enter")
    expect(note).to_have_count(0)
    expect(status_bar).to_have_text("Opened Harbour (2)")


@define_view
class _EmptyRowsMainView(MainView):
    """Tables whose first row has no text, such as one that the user just added."""

    shown: TableView = attrs.field(
        factory=lambda: TableView(
            headers=["Name", "Folder"], rows=[["", ""], ["stable", "/opt"], ["testing", "/srv"]]
        )
    )
    edited: TableView = attrs.field(
        factory=lambda: TableView(
            headers=["Variable", "Value"],
            rows=[["", ""], ["LANG", "C"], ["HOME", "/root"]],
            editable_columns=[0, 1],
        )
    )


def test_a_table_s_row_of_empty_cells_is_as_high_and_as_easy_to_edit_as_one_with_text(
    browser: Browser,
) -> None:
    app = WebApplication(build_main_view=_EmptyRowsMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        for name in ("stable", "LANG"):
            table = page.get_by_role("table").filter(has_text=name)
            empty, filled = (_box(table.locator("tbody tr").nth(row)) for row in (0, 1))
            assert empty["height"] == pytest.approx(filled["height"])

        # double-clicked where a filled cell's lower half is
        cell = page.get_by_role("table").filter(has_text="LANG").locator("tbody td").first
        cell.dblclick(position={"x": 10, "y": 25})
        expect(page.get_by_role("textbox", name="Variable")).to_be_focused()


def test_a_click_opens_a_table_row_once_selected_unless_it_edits(browser: Browser) -> None:
    app = _PlacesApp(activates_on_click=True).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        lake, harbour = (
            page.get_by_role("row").filter(has_text=name) for name in ("Lake", "Harbour")
        )
        status_bar = page.locator("footer")

        lake.get_by_text("Lake").click()
        expect(status_bar).to_have_text("Opened Lake (1)")
        expect(lake).to_have_attribute("aria-current", "true")
        # a double click opens it once, by its first click (the row selected stays, so the
        # browser sends the double click); Ctrl+click only selects
        lake.get_by_text("Lake").dblclick()
        expect(status_bar).to_have_text("Opened Lake (2)")
        with _posted(page):
            harbour.get_by_text("Harbour").click(modifiers=["Control"])
        expect(harbour).to_have_attribute("aria-current", "true")
        # a note's clicks open nothing: its double click edits it
        with _posted(page):
            lake.get_by_text("Calm").dblclick()
        note = lake.get_by_label("Note")
        expect(note).to_be_focused()
        with _posted(page):
            note.press("Escape")
        expect(note).to_have_count(0)
        # Enter opens a row too: the count shows that nothing else opened one
        harbour.focus()
        page.keyboard.press("Enter")
        expect(status_bar).to_have_text("Opened Harbour (3)")


def test_a_row_clicked_before_the_last_click_is_answered_shows_selected(
    horizontal_page: Page,
) -> None:
    page = horizontal_page
    page.goto("/")
    north, south = (page.get_by_role("row", name=name) for name in ("North", "South"))
    # a slow network: both clicks are posted before either is answered
    held: list[Route] = []

    def hold(route: Route) -> None:
        held.append(route)

    page.route("**/widget/*", hold)
    for row in (north, south):
        with page.expect_request("**/widget/*"):
            row.click()
    # the first answer swaps the table, replacing the row the second click came from
    for route in held:
        with _posted(page):
            route.continue_()
    page.unroute("**/widget/*")

    expect(south).to_have_attribute("aria-current", "true")
    expect(north).not_to_have_attribute("aria-current", "true")


def test_the_language_menu_sets_the_page_s_language_and_title(pipe_page: Page) -> None:
    pipe_page.goto("/")
    html = pipe_page.locator("html")
    expect(html).to_have_attribute("lang", "en")
    # each write of `lang`, even of the same value, lays out the page's whole text again
    pipe_page.evaluate(
        """() => {
          window.langWrites = 0;
          new MutationObserver((records) => { window.langWrites += records.length; })
            .observe(document.documentElement, {attributeFilter: ["lang"]});
        }"""
    )
    with _posted(pipe_page):
        pipe_page.get_by_role("checkbox", name="Insulated pipe").check()
    expect(pipe_page.get_by_label("Insulation Thickness")).to_be_enabled()
    assert pipe_page.evaluate("() => window.langWrites") == 0

    pipe_page.get_by_role("button", name="Theme").click()
    pipe_page.get_by_role("button", name="Dark").click()
    pipe_page.get_by_text("Language", exact=True).click()
    with _posted(pipe_page):
        pipe_page.get_by_text("Français", exact=True).click()

    expect(html).to_have_attribute("lang", "fr")
    expect(pipe_page).to_have_title("Formulaire de conduite")
    expect(pipe_page.get_by_role("heading", name="Formulaire de conduite")).to_be_visible()
    expect(pipe_page.get_by_label("Matériau")).to_be_visible()
    # the Theme menu in French, its choice still marked
    pipe_page.get_by_role("button", name="Thème").click()
    expect(pipe_page.get_by_role("button", name="Sombre")).to_have_attribute("aria-pressed", "true")


def test_the_page_follows_tasks_running_in_threads_until_they_end(browser: Browser) -> None:
    release = threading.Event()
    app = WebApplication(build_main_view=lambda: RunningTasksMainView(release=release))
    with _serve(app.create_starlette_app()) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        with _posted(page):
            page.get_by_role("button", name="Run").click()
        # as the click left them, the tasks held until the test has read them
        expect(page.get_by_role("cell", name="Running")).to_have_count(TASK_COUNT)
        release.set()
        # nothing else is sent: the page asks for what the jobs changed while they run
        expect(page.get_by_role("progressbar")).to_have_attribute(
            "value", str(TASK_COUNT), timeout=10_000
        )
        expect(page.get_by_role("button", name="Run")).to_be_enabled()


class _Signatures(SqliteTable):
    create = "CREATE TABLE signature(name TEXT NOT NULL);"

    def add(self, name: str) -> None:
        with self.connection() as db:
            db.execute("INSERT INTO signature VALUES (?)", (name,))

    def names(self) -> list[str]:
        return self.fetch_column("SELECT name FROM signature ORDER BY rowid")


class _GuestBook(SqliteDatabase):
    signatures = table(_Signatures)


class _GuestbookModel(DatabaseModel):
    """A guest book that every browser signs: a database shared by the sessions."""

    book = shared(_GuestBook)


def _guestbook_app() -> Starlette:
    """Serve the hello app, whose name signs the shared guest book that its summary shows."""

    def show_signatures(main_view: HelloMainView, model: _GuestbookModel) -> None:
        def show() -> None:
            main_view.summary.text = "Signed: " + ", ".join(model.book.signatures.names())

        model.book.signatures.changed.connect(show)

    app = WebModelApplication(
        build_main_view=HelloMainView, build_model=_GuestbookModel, setup_model=show_signatures
    )
    name = app.main_view.form.name

    @app.connect(view=name, signals=[name.editing_finished])
    def sign(*, view: NameRowView, model: _GuestbookModel) -> None:
        model.book.signatures.add(view.text)

    return app.create_starlette_app()


def test_another_browser_s_write_to_a_shared_database_shows_without_a_click(
    browser: Browser,
) -> None:
    with (
        _serve(_guestbook_app()) as url,
        browser.new_context(base_url=url) as alice_context,
        browser.new_context(base_url=url) as bob_context,
    ):
        alice, bob = alice_context.new_page(), bob_context.new_page()
        alice.goto("/")
        bob.goto("/")
        field = alice.get_by_label("Name")
        field.press_sequentially("Alice")
        with _posted(alice):
            field.press("Enter")

        # bob does nothing: his page asks for the other sessions' writes
        expect(bob.get_by_text("Signed: Alice")).to_be_visible()


def _x_range(page: Page) -> list[float]:
    """Get the x range of the page's one chart."""
    x_range: list[float] = page.evaluate(
        "(() => { const [chart] = ComposeUI.charts.drawn.values();"
        " return [chart.scales.x.min, chart.scales.x.max]; })()"
    )
    return x_range


def _x_range_of(figure: Locator) -> list[float]:
    """Get the x range of the chart of `figure`."""
    x_range: list[float] = figure.locator("[data-chart]").evaluate(
        "element => { const x = ComposeUI.charts.drawn.get(element).scales.x;"
        " return [x.min, x.max]; }"
    )
    return x_range


def _drag_x(figure: Locator, start: float, end: float) -> None:
    """Drag the mouse flat across the chart of `figure`, from the x axis' `start` to its `end`."""
    plot = figure.locator(".u-over")
    plot.scroll_into_view_if_needed()
    box = plot.bounding_box()
    assert box is not None
    first, last = (
        figure.locator("[data-chart]").evaluate(
            "(element, x) => ComposeUI.charts.drawn.get(element).valToPos(x, 'x')", value
        )
        for value in (start, end)
    )
    mouse, y = figure.page.mouse, box["y"] + box["height"] / 2
    mouse.move(box["x"] + first, y)
    mouse.down()
    mouse.move(box["x"] + last, y, steps=5)
    mouse.up()


@define_view
class _TypedMainView(MainView):
    """Two text fields, a button that uses their texts, and what the app hears of them."""

    name: InputView = child(InputView, placeholder="Name")
    note: TextAreaView = child(TextAreaView, placeholder="Note")
    use: ButtonView = child(ButtonView, text="Use")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.heard: list[tuple[str, str]] = []
        for field in (self.name, self.note):
            field.text_edited.connect(lambda text: self.heard.append(("edited", text)))
            field.editing_finished.connect(
                functools.partial(lambda field: self.heard.append(("finished", field.text)), field)
            )
        self.use.clicked.connect(
            lambda: self.heard.append(("used", self.name.text + self.note.text))
        )


@define_view
class _RunToolbar(ToolBar):
    run: ActionView = child(ActionView, text="Run", shortcut="Ctrl+r")


@define_view
class _TypedActionMainView(MainView):
    """A text field, and an action that uses its text."""

    toolbar: _RunToolbar = child(_RunToolbar)
    name: InputView = child(InputView, placeholder="Name")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.used: list[str] = []
        self.toolbar.run.triggered.connect(lambda: self.used.append(self.name.text))


@define_view
class _RewritingMainView(MainView):
    """A name that the app writes in capitals as the user types it."""

    name: InputView = child(InputView, placeholder="Name")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.finished: list[str] = []
        self.name.text_edited.connect(self._write_in_capitals)
        self.name.editing_finished.connect(lambda: self.finished.append(self.name.text))

    def _write_in_capitals(self, text: str) -> None:
        self.name.text = text.upper()


@define_view
class _NamedSection(ExpanderView):
    name: InputView = child(InputView, placeholder="Name")


@define_view
class _RenamedSectionMainView(MainView):
    """A name shown in the title of its section, which comes again whole at each change."""

    section: _NamedSection = child(_NamedSection, title="No name", is_expanded=True)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.section.name.text_edited.connect(lambda text: setattr(self.section, "title", text))


class _HeldPosts:
    """The posts of a page to its widgets, each held until the test lets it go.

    Not those that the page sends by itself: the permission of notifications as it loads, and
    a section's report that it is open, as it comes in expanded.
    """

    def __init__(self, page: Page) -> None:
        self._page = page
        self._held: list[Route] = []
        page.route("**/_composeui/widget/**", self._hold)

    def _hold(self, route: Route) -> None:
        if _reports_permission(route.request) or "event=toggle" in (route.request.post_data or ""):
            route.continue_()
        else:
            self._held.append(route)

    def expect_count(self, count: int) -> None:
        """Wait, bounded, until `count` posts are held."""
        for _ in range(600):  # frames: Playwright calls `_hold` between two calls of the test
            if len(self._held) >= count:
                break
            self._page.evaluate("new Promise(requestAnimationFrame)")
        assert len(self._held) == count

    def let_go(self, position: int = 0) -> None:
        """Let a post, the oldest by default, reach the server, and wait for its answer."""
        route = self._held.pop(position)
        # not the answer to one that isn't held
        with self._page.expect_response(lambda response: response.request == route.request):
            route.continue_()

    def let_go_and_answer_last(self) -> None:
        """Let the oldest post reach the server, and its answer the page after the others'."""
        route = self._held.pop(0)
        answer = route.fetch()
        while self._held:
            self.let_go()
        route.fulfill(response=answer)


@pytest.mark.parametrize("label", ["Name", "Note"])
def test_a_click_sees_the_text_typed_while_an_older_one_waits_for_its_answer(
    browser: Browser, label: str
) -> None:
    main_view = _TypedMainView()
    app = WebApplication(build_main_view=lambda: main_view).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        posts = _HeldPosts(page)
        field = page.get_by_placeholder(label)
        field.press_sequentially("a")
        posts.expect_count(1)

        field.press_sequentially("bcde")
        page.get_by_role("button", name="Use").click()
        posts.expect_count(3)  # the field left, then the click
        for _ in range(3):
            posts.let_go()

        assert main_view.heard == [
            ("edited", "a"),
            ("edited", "abcde"),
            ("finished", "abcde"),
            ("used", "abcde"),
        ]


def test_a_shortcut_right_after_typing_sees_the_text_typed(browser: Browser) -> None:
    main_view = _TypedActionMainView()
    app = WebApplication(build_main_view=lambda: main_view).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        posts = _HeldPosts(page)
        name = page.get_by_placeholder("Name")
        name.press_sequentially("a")
        posts.expect_count(1)
        name.press_sequentially("bc")
        page.keyboard.press("Alt+Shift+R")  # the action, then its menu closes: the field left
        posts.expect_count(4)
        for _ in range(4):
            posts.let_go()

        assert main_view.used == ["abc"]


def test_enter_then_more_keys_finish_the_edit_with_the_text_entered(browser: Browser) -> None:
    main_view = _TypedMainView()
    app = WebApplication(build_main_view=lambda: main_view).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        posts = _HeldPosts(page)
        field = page.get_by_placeholder("Name")
        field.press_sequentially("a")
        posts.expect_count(1)

        field.press_sequentially("bcde")
        field.press("Enter")
        field.press_sequentially("f")
        posts.expect_count(2)
        posts.let_go()
        field.press_sequentially("g")  # Enter's post still waits for its answer
        posts.let_go()
        posts.expect_count(1)  # one post for both keys, once the others are answered
        posts.let_go()

        assert main_view.heard == [
            ("edited", "a"),
            ("edited", "abcde"),
            ("finished", "abcde"),
            ("edited", "abcdefg"),
        ]


def test_a_field_finishes_an_edit_once_and_tells_nothing_when_only_visited(page: Page) -> None:
    main_view = _TypedMainView()
    app = WebApplication(build_main_view=lambda: main_view).create_starlette_app()
    with _serve(app) as url:
        page.goto(url)
        name, note = page.get_by_placeholder("Name"), page.get_by_placeholder("Note")

        def visit() -> None:
            name.focus()
            name.press("Enter")
            name.press("Tab")
            note.press("Tab")

        visit()
        name.press_sequentially("a")
        name.press("Enter")
        name.press("Enter")
        name.press("Tab")
        visit()
        page.get_by_role("button", name="Use").click()
        # handled after the posts of the visits, had they sent some
        _wait_for(page, lambda: ("used", "a") in main_view.heard)

        assert main_view.heard == [("edited", "a"), ("finished", "a"), ("used", "a")]


def test_a_field_that_the_app_rewrites_keeps_the_keys_typed_before_the_answer(
    browser: Browser,
) -> None:
    main_view = _RewritingMainView()
    app = WebApplication(build_main_view=lambda: main_view).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        posts = _HeldPosts(page)
        field = page.get_by_placeholder("Name")
        field.press_sequentially("b")
        posts.expect_count(1)

        field.press_sequentially("eam")
        posts.let_go()
        posts.expect_count(1)  # the keys typed since, in the field that came with the answer
        expect(field).to_have_value("beam")
        posts.let_go()

        expect(field).to_have_value("BEAM")
        field.press_sequentially("s")  # still focused, the caret at its place
        posts.expect_count(1)
        posts.let_go()
        expect(field).to_have_value("BEAMS")
        assert main_view.finished == []  # not at the swap, which sends a `change` too

        # the field swapped in has no `change` of its own
        field.press("Enter")
        posts.expect_count(1)
        posts.let_go()
        assert main_view.finished == ["BEAMS"]


def test_a_field_keeps_the_keys_typed_before_an_answer_that_swaps_the_view_around_it(
    browser: Browser,
) -> None:
    main_view = _RenamedSectionMainView()
    app = WebApplication(build_main_view=lambda: main_view).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        posts = _HeldPosts(page)
        field = page.get_by_placeholder("Name")
        field.press_sequentially("H")
        posts.expect_count(1)

        field.press_sequentially("all")
        posts.let_go()
        expect(page.get_by_text("H", exact=True)).to_be_visible()
        expect(field).to_have_value("Hall")
        posts.expect_count(1)
        posts.let_go()

        expect(page.get_by_text("Hall", exact=True)).to_be_visible()
        expect(field).to_be_focused()


@define_view
class _InitialSectionMainView(MainView):
    """A name whose first letter shows in the title of its section."""

    section: _NamedSection = child(_NamedSection, title="No name", is_expanded=True)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.section.name.text_edited.connect(
            lambda text: setattr(self.section, "title", f"Under {text[:1]}")
        )


def test_a_field_keeps_its_text_when_an_older_answer_arrives_after_the_last_one(
    browser: Browser,
) -> None:
    main_view = _InitialSectionMainView()
    app = WebApplication(build_main_view=lambda: main_view).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        posts = _HeldPosts(page)
        field = page.get_by_placeholder("Name")
        field.press_sequentially("H")
        posts.expect_count(1)
        field.press_sequentially("all")
        field.press("Enter")
        posts.expect_count(2)

        posts.let_go_and_answer_last()
        expect(page.get_by_text("Under H", exact=True)).to_be_visible()  # the older answer is in
        expect(field).to_have_value("Hall")
        assert main_view.section.name.text == "Hall"


def test_a_field_keeps_the_text_entered_when_the_answer_to_an_older_one_swaps_it(
    browser: Browser,
) -> None:
    app = WebApplication(build_main_view=_RenamedSectionMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        posts = _HeldPosts(page)
        field = page.get_by_placeholder("Name")
        field.press_sequentially("H")
        posts.expect_count(1)
        field.press_sequentially("all")
        field.press("Enter")
        posts.expect_count(2)

        posts.let_go()
        expect(page.get_by_text("H", exact=True)).to_be_visible()  # the older answer is in
        assert field.input_value() == "Hall"
        posts.let_go()
        expect(page.get_by_text("Hall", exact=True)).to_be_visible()


@define_view
class _ReplacedSection(ExpanderView):
    name: InputView = child(InputView, placeholder="Name")


@define_view
class _ReplacedFieldMainView(MainView):
    """A name that the app writes in capitals, in a section that a button renames."""

    section: _ReplacedSection = child(_ReplacedSection, title="Section", is_expanded=True)
    rename: ButtonView = child(ButtonView, text="Rename")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.section.name.text_edited.connect(self._write_in_capitals)
        self.rename.clicked.connect(lambda: setattr(self.section, "title", "Renamed"))

    def _write_in_capitals(self, text: str) -> None:
        self.section.name.text = text.upper()


def test_a_field_replaced_while_its_post_waits_shows_the_app_s_text_and_posts_the_next_keys(
    browser: Browser,
) -> None:
    app = WebApplication(build_main_view=_ReplacedFieldMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        posts = _HeldPosts(page)
        page.get_by_role("button", name="Rename").click()
        field = page.get_by_placeholder("Name")
        field.press_sequentially("a")
        posts.expect_count(2)

        posts.let_go()  # the click's answer brings the section, with a new field
        expect(page.get_by_text("Renamed")).to_be_visible()
        expect(field).to_have_value("a")
        posts.let_go()  # the answer to the field that is gone
        expect(field).to_have_value("A")
        field.press_sequentially("b")
        posts.expect_count(1)
        posts.let_go()
        expect(field).to_have_value("AB")


@define_view
class _SetFieldMainView(MainView):
    """A name that a button sets, and that the app disables once it is "off"."""

    name: InputView = child(InputView, placeholder="Name")
    set_name: ButtonView = child(ButtonView, text="Set")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.name.text_edited.connect(lambda text: setattr(self.name, "is_enabled", text != "off"))
        self.set_name.clicked.connect(lambda: setattr(self.name, "text", "Basel"))


def test_a_field_shows_the_text_that_the_app_set_after_a_post_whose_answer_is_late(
    browser: Browser,
) -> None:
    main_view = _SetFieldMainView()
    app = WebApplication(build_main_view=lambda: main_view).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = _clocked_page(context)
        held = _hold_the_first(page)
        field = page.get_by_placeholder("Name")
        field.press_sequentially("a")
        _wait_for_held(page, held, 1)
        _pause_clock(page)
        with _received(page):
            page.get_by_role("button", name="Set").click()
        page.clock.run_for(5000)
        expect(field).to_have_value("Basel")

        field.press("End")
        _let_go(page, held, is_paused=True)
        with _posted(page):
            field.press_sequentially("!")
            page.clock.run_for(1000)
        assert main_view.name.text == "Basel!"


def test_a_field_that_an_answer_disables_shows_the_app_s_text(browser: Browser) -> None:
    main_view = _SetFieldMainView()
    app = WebApplication(build_main_view=lambda: main_view).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        posts = _HeldPosts(page)
        field = page.get_by_placeholder("Name")
        with page.expect_request("**/_composeui/widget/**"):
            field.press_sequentially("o")
        posts.expect_count(1)
        field.press_sequentially("ff")
        posts.let_go()
        posts.expect_count(1)
        field.press_sequentially("line")
        posts.let_go()

        expect(field).to_be_disabled()
        expect(field).to_have_value("off")
        assert main_view.name.text == "off"


def test_an_action_sees_the_text_whose_own_post_failed(browser: Browser) -> None:
    main_view = _TypedActionMainView()
    app = WebApplication(build_main_view=lambda: main_view).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        page.route(
            "**/_composeui/widget/**",
            lambda route: (
                route.continue_()
                if "event=input" not in (route.request.post_data or "")
                else route.abort()
            ),
            times=1,
        )
        # Playwright can report the failure before the page hears of it: ask the page
        page.evaluate(
            "() => { document.addEventListener('htmx:error',"
            " () => setTimeout(() => { window.failed = true; })); }"
        )
        page.get_by_placeholder("Name").press_sequentially("a")
        page.wait_for_function("() => window.failed")
        with page.expect_response(
            lambda response: "event=triggered" in (response.request.post_data or "")
        ):
            page.keyboard.press("Alt+Shift+R")

        assert main_view.used == ["a"]


@define_view
class _NumbersMainView(MainView):
    ratio: FloatInputView = child(FloatInputView, placeholder="Ratio")
    count: IntInputView = child(IntInputView, placeholder="Count")
    day: DateInputView = child(DateInputView, placeholder="Day")
    name: InputView = child(InputView, placeholder="Name")
    use: ButtonView = child(ButtonView, text="Use")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.finished: list[float | None] = []
        self.ratio.editing_finished.connect(lambda: self.finished.append(self.ratio.value))


def _answers_text(text: str, response: PageResponse) -> bool:
    return parse_qs(response.request.post_data or "").get("value") == [text]


@pytest.mark.parametrize("arrives", [True, False])
def test_a_number_left_as_the_network_fails_stays_and_finishes_once(
    browser: Browser, *, arrives: bool
) -> None:
    main_view = _NumbersMainView()
    app = WebApplication(build_main_view=lambda: main_view).create_starlette_app()

    def lose(route: Route) -> None:
        if arrives:
            route.fetch()
        route.abort()

    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        field = page.get_by_placeholder("Ratio")
        for typed, left, value in [("1,5", "1.5", 1.5), ("7e", "7e", None)]:
            main_view.finished.clear()
            field.press("ControlOrMeta+a")
            for count in range(1, len(typed) + 1):  # each key reaches the server
                with page.expect_response(functools.partial(_answers_text, typed[:count])):
                    field.press(typed[count - 1])
            page.route(re.compile("/_composeui/widget/"), lose)
            with page.expect_event("requestfailed"):
                field.press("Tab")
            expect(field).to_have_value(left)  # the point, without the server's answer
            page.unroute(re.compile("/_composeui/widget/"))
            with page.expect_response(
                lambda response: "lost=" in (response.request.post_data or "")
            ):
                page.get_by_role("button", name="Use").click()
            expect(field).to_have_value(left)
            assert main_view.finished == [value]


def test_enter_shows_a_comma_as_a_point_and_keeps_the_caret(browser: Browser) -> None:
    main_view = _NumbersMainView()
    app = WebApplication(build_main_view=lambda: main_view).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        field = page.get_by_placeholder("Ratio")
        field.press_sequentially("1,25")
        field.press("ArrowLeft")
        with page.expect_response(lambda response: "=change" in (response.request.post_data or "")):
            field.press("Enter")
        expect(field).to_have_value("1.25")
        field.press("9")  # where the caret was
        expect(field).to_have_value("1.295")
        assert main_view.finished == [1.25]


class _WindowPage:
    """A page in a window that loses the focus as another one takes it.

    Playwright's own pages always have it: this one is opened through the browser's protocol.
    """

    def __init__(self, session: CDPSession, clock: Page, context: str, url: str) -> None:
        self._session = session
        self._clock = clock
        self._answers: dict[int, dict[str, Any]] = {}
        self._sent = 0
        #: its script errors and policy violations, which `_no_browser_error` doesn't hear
        self.errors: list[object] = []
        session.on("Target.receivedMessageFromTarget", self._keep)
        target = session.send("Target.createTarget", {"url": url, "browserContextId": context})
        attached = session.send(
            "Target.attachToTarget", {"targetId": target["targetId"], "flatten": False}
        )
        self._id = attached["sessionId"]
        self._send("Runtime.enable")
        self._send("Log.enable")

    def _keep(self, event: dict[str, Any]) -> None:
        if event["sessionId"] == self._id:
            message = json.loads(event["message"])
            method = message.get("method")
            is_violation = method == "Log.entryAdded" and "Content Security" in event["message"]
            if "id" in message:
                self._answers[message["id"]] = message
            elif method == "Runtime.exceptionThrown" or is_violation:
                self.errors.append(message)

    def _send(self, method: str, **parameters: object) -> dict[str, Any]:
        self._sent = number = self._sent + 1
        message = json.dumps({"id": number, "method": method, "params": parameters})
        self._session.send(
            "Target.sendMessageToTarget", {"sessionId": self._id, "message": message}
        )
        for _ in range(600):  # frames: Playwright calls `_keep` between two calls of the test
            if number in self._answers:
                break
            self._clock.evaluate("new Promise(requestAnimationFrame)")
        result: dict[str, Any] = self._answers[number]["result"]
        return result

    def read(self, expression: str) -> object:
        return self._send("Runtime.evaluate", expression=expression)["result"].get("value")

    def wait_for(self, expression: str) -> None:
        for _ in range(600):
            if self.read(expression) is True:
                return
        raise AssertionError(expression)

    def take_focus(self) -> None:
        self._send("Page.bringToFront")
        self.wait_for("document.hasFocus()")

    def type(self, text: str) -> None:
        for key in text:
            self._send("Input.dispatchKeyEvent", type="keyDown", text=key, key=key)

    def press_tab(self) -> None:
        self._send("Input.dispatchKeyEvent", type="rawKeyDown", key="Tab", windowsVirtualKeyCode=9)


@pytest.fixture
def windows(browser: Browser) -> Iterator[Callable[[str], _WindowPage]]:
    """Open pages in windows of which one alone has the focus, as a user's have."""
    try:
        # the whole browser: its light version for tests gives the focus to every window
        whole = browser.browser_type.launch(channel="chromium")
    except Error as error:
        reason = f"no whole Chromium for Playwright: {error.message.splitlines()[0]}"
        raise pytest.skip.Exception(reason) from error
    clock = whole.new_page()
    session = whole.new_browser_cdp_session()
    context = session.send("Target.createBrowserContext")["browserContextId"]
    pages: list[_WindowPage] = []

    def open_page(url: str) -> _WindowPage:
        pages.append(_WindowPage(session, clock, context, url))
        return pages[-1]

    yield open_page
    errors = [error for page in pages for error in page.errors]
    whole.close()
    assert errors == []


def _by_placeholder(text: str) -> str:
    return f"document.querySelector('[placeholder^={text}]')"


#: no text of a field waits for its answer
_ALL_ANSWERED = "document.querySelectorAll('[data-typed-copy]').length === 0"


def test_a_number_half_typed_stays_while_the_user_is_in_another_window(
    windows: Callable[[str], _WindowPage],
) -> None:
    main_view = _NumbersMainView()
    main_view.count.value = 4
    main_view.day.value = FIRST_DAY
    named: list[str] = []
    main_view.name.editing_finished.connect(lambda: named.append(main_view.name.text))
    app = WebApplication(build_main_view=lambda: main_view).create_starlette_app()
    ratio, name = _by_placeholder("Ratio"), _by_placeholder("Name")
    with _serve(app) as url:
        page = windows(url)
        page.wait_for(f"document.readyState === 'complete' && {ratio} !== null")
        other = windows("about:blank")

        def go_away() -> None:
            other.take_focus()
            page.wait_for("!document.hasFocus()")
            page.wait_for(_ALL_ANSWERED)

        page.take_focus()
        page.read(f"{ratio}.focus()")
        page.type("7e")
        for _ in range(2):
            go_away()
            assert (page.read(f"{ratio}.value"), main_view.finished) == ("7e", [])
            page.take_focus()
        page.type("1")
        page.press_tab()
        page.wait_for(_ALL_ANSWERED)
        assert (page.read(f"{ratio}.value"), main_view.finished) == ("7e1", [70.0])

        for field, typed in [(_by_placeholder("Count"), "-"), (_by_placeholder("Day"), "2026-1")]:
            page.read(f"{field}.select()")
            page.type(typed)
            go_away()
            assert page.read(f"{field}.value") == typed
            page.take_focus()
        page.read(f"{name}.focus()")
        page.type("Ada")
        go_away()  # a text shows as it is: its edit ends
        assert named == ["Ada"]
        page.take_focus()

        # the focus goes to another field meanwhile, as in a dialog that a job opens
        page.read(f"{ratio}.focus()")
        page.type("e")
        go_away()
        page.read(f"{name}.focus()")
        assert page.read(f"{ratio}.value") == "7e1e"
        page.take_focus()
        page.wait_for(f"{ratio}.getAttribute('aria-invalid') === 'true'")  # the edit is over
        assert (page.read(f"{ratio}.value"), main_view.ratio.value) == ("7e1e", None)


def test_a_number_field_hidden_as_the_user_types_posts_nothing_once_they_are_back(
    windows: Callable[[str], _WindowPage],
) -> None:
    main_view = _NumbersMainView()
    main_view.ratio.text_edited.connect(lambda _text: setattr(main_view.ratio, "is_visible", False))
    app = WebApplication(build_main_view=lambda: main_view).create_starlette_app()
    ratio = _by_placeholder("Ratio")
    with _serve(app) as url:
        page = windows(url)
        page.wait_for(f"document.readyState === 'complete' && {ratio} !== null")
        other = windows("about:blank")
        page.take_focus()
        page.read(
            "window.posts = 0;"
            "document.addEventListener('htmx:before:request', () => { posts += 1; })"
        )
        page.read(f"{ratio}.focus()")
        page.type("7")
        page.wait_for(f"{ratio}.hidden")
        posts = page.read("posts")
        other.take_focus()
        page.wait_for("!document.hasFocus()")
        page.take_focus()
        assert page.read("posts") == posts  # which the server would refuse


@define_view
class _RemovedReadingMainView(MainView):
    """A reading that a button removes, and a name."""

    readings: _Readings = child(_Readings)
    remove: ButtonView = child(ButtonView, text="Remove")
    name: InputView = child(InputView, placeholder="Name")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.readings.items = [1]
        self.finished: list[str] = []
        self.name.editing_finished.connect(lambda: self.finished.append(self.name.text))
        self.remove.clicked.connect(lambda: setattr(self.readings, "items", []))


def test_leaving_a_field_finishes_its_edit_after_an_answer_that_only_removed_a_view(
    browser: Browser,
) -> None:
    main_view = _RemovedReadingMainView()
    app = WebApplication(build_main_view=lambda: main_view).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        page.get_by_role("button", name="Remove").click()
        expect(page.get_by_text("Sensor 1")).to_have_count(0)
        page.get_by_placeholder("Name").press_sequentially("Hall")
        with page.expect_response(
            lambda response: "event=change" in (response.request.post_data or "")
        ):
            page.keyboard.press("Tab")

        assert main_view.finished == ["Hall"]


def test_leaving_the_end_of_a_date_range_sets_that_end(browser: Browser) -> None:
    main_view = RangesMainView()
    app = WebApplication(build_main_view=lambda: main_view).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        page.get_by_label("End", exact=True).press_sequentially("09/20/2014")
        with page.expect_response(
            lambda response: "event=change" in (response.request.post_data or "")
        ):
            page.keyboard.press("Tab")

        assert main_view.days.value == (FIRST_DAY, datetime.date(2014, 9, 20))


@define_view
class _NamePage(PageView):
    route = "name"
    page_title = "Name"

    name: InputView = child(InputView, placeholder="Name")


@define_view
class _OtherPage(PageView):
    route = "other"
    page_title = "Other"

    use: ButtonView = child(ButtonView, text="Use")


@define_view
class _NameRouter(Router):
    first: _NamePage = child(_NamePage)
    second: _OtherPage = child(_OtherPage)


@define_view
class _NamePagesMainView(MainView):
    """A page with a name, which the app changes from the other page."""

    router: _NameRouter = child(_NameRouter)
    other: ButtonView = child(ButtonView, text="Other page")
    back: ButtonView = child(ButtonView, text="Back to the name")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.other.clicked.connect(lambda: self.router.navigate("other"))
        self.back.clicked.connect(self._go_back)

    def _go_back(self) -> None:
        self.router.first.name.text = "Basel"
        self.router.navigate("name")


def test_a_page_shown_again_doesn_t_post_the_text_that_the_app_set_meanwhile(
    browser: Browser,
) -> None:
    app = WebApplication(build_main_view=_NamePagesMainView).create_starlette_app()
    with _serve(app) as url, _paused_page(browser, url) as (page, texts):
        name = page.get_by_placeholder("Name")
        name.press_sequentially("a")
        with _posted(page):
            page.clock.run_for(300)
        page.get_by_role("button", name="Other page").click()
        expect(name).to_have_count(0)
        page.clock.run_for(1_000)
        page.get_by_role("button", name="Back to the name").click()
        expect(name).to_have_value("Basel")
        page.clock.run_for(1_000)

        name.press("End")
        name.press_sequentially("!")
        with _posted(page):
            page.clock.run_for(300)
        assert texts == ["a", "a", "Basel!"]  # the key, the field left, the last key


@contextlib.contextmanager
def _paused_page(browser: Browser, url: str) -> Generator[tuple[Page, list[str]], None, None]:
    """Open the page at `url` with its clock stopped; yield it, and the texts that it posts.

    `page.clock.run_for` alone fires its timers: so a pause ends only when the test says so.
    """
    with browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.clock.install(time=datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc))
        page.goto("/")
        page.clock.pause_at(datetime.datetime(2026, 1, 1, 1, tzinfo=datetime.timezone.utc))
        texts: list[str] = []

        def keep(request: PageRequest) -> None:
            texts.extend(parse_qs(request.post_data or "").get("value", []))

        page.on("request", keep)
        yield page, texts


def test_a_field_of_one_line_posts_each_key_at_once_and_a_text_area_after_a_pause(
    browser: Browser,
) -> None:
    app = WebApplication(build_main_view=_TypedMainView).create_starlette_app()
    with _serve(app) as url, _paused_page(browser, url) as (page, texts):
        name = page.get_by_placeholder("Name")
        for key in "ab":
            name.press_sequentially(key)
            with _posted(page):
                page.clock.run_for(1)
        assert texts == ["a", "ab"]

        texts.clear()
        note = page.get_by_placeholder("Note")
        note.press_sequentially("a")
        page.clock.run_for(200)
        note.press_sequentially("b")
        page.clock.run_for(200)  # a new pause since the last key
        assert texts == ["ab"]  # the name's, left for the note
        with _posted(page):
            page.clock.run_for(100)
        assert texts == ["ab", "ab"]


def test_a_field_of_one_line_waits_for_a_pause_after_a_slow_answer(browser: Browser) -> None:
    app = WebApplication(build_main_view=_TypedMainView).create_starlette_app()
    with _serve(app) as url, _paused_page(browser, url) as (page, texts):
        held: list[Route] = []

        def hold(route: Route) -> None:
            held.append(route)

        page.route("**/_composeui/widget/**", hold)
        name = page.get_by_placeholder("Name")

        def answer_after(milliseconds: int) -> None:
            """Answer the post that waits, once the page's clock went on."""
            page.clock.run_for(milliseconds)
            route = held.pop()
            with page.expect_event("requestfinished", lambda request: request == route.request):
                route.continue_()

        name.press_sequentially("a")
        with page.expect_request("**/_composeui/widget/**"):
            page.clock.run_for(1)
        answer_after(150)  # a heavy page, or a slow network
        with page.expect_request("**/_composeui/widget/**"):
            name.press("Enter")  # the text that the app has: its quick answer tells nothing
        answer_after(0)
        for key in "bc":
            name.press_sequentially(key)
            page.clock.run_for(250)  # shorter than the pause
        with page.expect_request("**/_composeui/widget/**"):
            page.clock.run_for(50)
        answer_after(50)  # quick again
        name.press_sequentially("d")
        with page.expect_request("**/_composeui/widget/**"):
            page.clock.run_for(1)
        answer_after(0)
        assert texts == ["a", "a", "abc", "abcd"]


def test_a_character_being_composed_is_posted_after_a_pause_or_once_it_is_done(
    browser: Browser,
) -> None:
    app = WebApplication(build_main_view=_TypedMainView).create_starlette_app()
    with _serve(app) as url, _paused_page(browser, url) as (page, texts):
        keyboard = page.context.new_cdp_session(page)
        page.get_by_placeholder("Name").focus()

        def compose(text: str) -> None:
            """Show `text` as an input method does before the user picks the characters."""
            keyboard.send(
                "Input.imeSetComposition",
                {"text": text, "selectionStart": len(text), "selectionEnd": len(text)},
            )

        compose("n")
        page.clock.run_for(1)
        compose("ni")
        page.clock.run_for(1)
        assert texts == []
        with _posted(page):
            page.clock.run_for(300)  # a pause among the characters
        assert texts == ["ni"]

        keyboard.send("Input.insertText", {"text": "\u4f60"})  # the character picked
        with _posted(page):
            page.clock.run_for(1)
        assert texts == ["ni", "\u4f60"]


@define_view
class _MovedMainView(MainView):
    """A slider and a range slider, and a button that uses their values."""

    count: SliderView = child(SliderView, maximum=20)
    hours: RangeSliderView = child(RangeSliderView, maximum=23, value=(8, 18))
    use: ButtonView = child(ButtonView, text="Use")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.heard: list[object] = []
        self.count.value_changed.connect(self.heard.append)
        self.hours.value_changed.connect(self.heard.append)
        self.use.clicked.connect(
            lambda: self.heard.append(("used", self.count.value, self.hours.value))
        )


@pytest.mark.parametrize(
    ("position", "heard"),
    [
        (0, [1, 3, ("used", 3, (8, 18))]),
        (1, [(9, 18), (11, 18), ("used", 0, (11, 18))]),
        (2, [(8, 19), (8, 21), ("used", 0, (8, 21))]),
    ],
)
def test_a_click_sees_the_slider_moved_while_an_older_move_waits_for_its_answer(
    browser: Browser, position: int, heard: list[object]
) -> None:
    main_view = _MovedMainView()
    app = WebApplication(build_main_view=lambda: main_view).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        posts = _HeldPosts(page)
        slider = page.get_by_role("slider").nth(position)
        slider.press("ArrowRight")
        posts.expect_count(1)

        slider.press("ArrowRight")  # one post at a time, whatever the keys
        slider.press("ArrowRight")
        page.get_by_role("button", name="Use").click()
        posts.expect_count(3)  # the last value, then the click
        for _ in range(3):
            posts.let_go()

        assert main_view.heard == heard


def test_a_slider_dragged_posts_once_its_handle_rests_then_at_once_on_release(
    browser: Browser,
) -> None:
    app = WebApplication(build_main_view=_MovedMainView).create_starlette_app()
    with _serve(app) as url, _paused_page(browser, url) as (page, values):
        track = _box(page.get_by_role("slider").first)
        middle = track["y"] + track["height"] / 2

        def drag_to(part: float) -> None:
            page.mouse.move(track["x"] + track["width"] * part, middle)

        drag_to(0.25)
        page.mouse.down()
        page.clock.run_for(100)  # shorter than the pause
        drag_to(0.5)
        page.clock.run_for(100)
        with _posted(page):
            page.clock.run_for(50)
        drag_to(1)
        with _posted(page):
            page.mouse.up()
            page.clock.run_for(1)

        assert values == ["10", "20"]


@define_view
class _RatioSection(ExpanderView):
    ratio: FloatSliderView = child(FloatSliderView, maximum=5.0, step=0.5, value=2.5)


@define_view
class _RatioMainView(MainView):
    """A decimal slider in a section whose title shows its value, and a button that uses it."""

    section: _RatioSection = child(_RatioSection, title="No move", is_expanded=True)
    use: ButtonView = child(ButtonView, text="Use")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.used: list[float] = []
        ratio = self.section.ratio
        ratio.value_changed.connect(lambda value: setattr(self.section, "title", f"At {value}"))
        self.use.clicked.connect(lambda: self.used.append(ratio.value))


def test_a_decimal_slider_on_a_whole_value_posts_it_once(browser: Browser) -> None:
    main_view = _RatioMainView()
    app = WebApplication(build_main_view=lambda: main_view).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        posts = _HeldPosts(page)
        page.get_by_role("slider").press("ArrowRight")
        posts.expect_count(1)
        posts.let_go()  # the answer brings the slider with "3.0", which the browser reads as "3"
        expect(page.get_by_text("At 3.0", exact=True)).to_be_visible()

        page.get_by_role("button", name="Use").click()
        posts.expect_count(1)
        posts.let_go()
        assert main_view.used == [3.0]  # the click's post, not the value again


@define_view
class _MovedSection(ExpanderView):
    count: SliderView = child(SliderView, maximum=20)
    hours: RangeSliderView = child(RangeSliderView, maximum=23, value=(8, 18))


@define_view
class _MovedSectionMainView(MainView):
    """Sliders in a section whose title shows each value, which brings it again whole."""

    section: _MovedSection = child(_MovedSection, title="No move", is_expanded=True)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        for slider in (self.section.count, self.section.hours):
            slider.value_changed.connect(
                lambda value: setattr(self.section, "title", f"Moved to {value}")
            )


@pytest.mark.parametrize(
    ("position", "shown", "title"),
    [(0, "3", "Moved to 3"), (1, "11 \u2013 18", "Moved to (11, 18)")],
)
def test_a_slider_keeps_the_moves_made_before_an_answer_that_swaps_the_view_around_it(
    browser: Browser, position: int, shown: str, title: str
) -> None:
    app = WebApplication(build_main_view=_MovedSectionMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        posts = _HeldPosts(page)
        slider = page.get_by_role("slider").nth(position)
        slider.press("ArrowRight")
        posts.expect_count(1)
        slider.press("ArrowRight")
        slider.press("ArrowRight")

        posts.let_go()
        posts.expect_count(1)  # one post for both keys
        expect(page.locator("output").nth(min(position, 1))).to_have_text(shown)
        posts.let_go()
        expect(page.get_by_text(title, exact=True)).to_be_visible()
        expect(slider).to_be_focused()


def test_a_range_slider_keeps_both_ends_moved_before_an_answer_that_swaps_the_view_around_it(
    browser: Browser,
) -> None:
    main_view = _MovedSectionMainView()
    main_view.section.hours.value = (8, 9)
    app = WebApplication(build_main_view=lambda: main_view).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        posts = _HeldPosts(page)
        high = page.get_by_role("slider", name="To")
        high.press("ArrowRight")
        posts.expect_count(1)
        high.press("ArrowRight")
        high.press("ArrowRight")
        low = page.get_by_role("slider", name="From")
        low.press("ArrowRight")
        posts.expect_count(3)  # the high end's last move goes before the low one's first
        for _ in range(2):  # past the high end of the first answer
            low.press("ArrowRight")

        posts.let_go()  # moved to (8, 10)
        posts.expect_count(3)  # and the low one's last before the section says that it is open
        expect(page.locator("output").nth(1)).to_have_text("11 \u2013 12")
        for _ in range(3):
            posts.let_go()
        expect(page.get_by_text("Moved to (11, 12)", exact=True)).to_be_visible()


@define_view
class _SwappingMainView(MainView):
    """A button that swaps a label: a change of the page that a user makes."""

    change: ButtonView = child(ButtonView, text="Change")
    answer: LabelView = child(LabelView, text="0")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.change.clicked.connect(lambda: setattr(self.answer, "text", "1"))


@define_view
class _SwappingChartMainView(_SwappingMainView):
    chart: ChartView = child(ChartView, series=[Series.line("Curve", [1.0, 2.0], [1.0, 2.0])])


@define_view
class _SwappingMapMainView(_SwappingMainView):
    map: MapView = child(MapView, background=None)


@define_view
class _SwappingMeshMainView(_SwappingMainView):
    mesh: MeshView = child(MeshView, title="No mesh yet")


@define_view
class _SwappingDateMainView(_SwappingMainView):
    arrival: DateInputView = child(DateInputView)


@pytest.mark.parametrize(
    ("main_view", "library", "ready"),
    [
        (_SwappingChartMainView, "uPlot.iife.min.js", "typeof uPlot !== 'undefined'"),
        (_SwappingChartMainView, "charts.js", "ComposeUI.charts !== undefined"),
        (_SwappingMapMainView, "deckgl.min.js", "typeof deck !== 'undefined'"),
        (_SwappingMapMainView, "maps.js", "ComposeUI.maps !== undefined"),
        (_SwappingMeshMainView, "vtk.min.js", "typeof vtk !== 'undefined'"),
        (_SwappingMeshMainView, "meshes.js", "ComposeUI.meshes !== undefined"),
        (_SwappingDateMainView, "cally.js", "customElements.get('calendar-date') !== undefined"),
    ],
)
def test_a_library_that_failed_to_load_loads_again_on_the_next_swap(
    browser: Browser, main_view: type[MainView], library: str, ready: str
) -> None:
    app = WebApplication(build_main_view=main_view).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        requests: list[str] = []

        def fail_the_first(route: Route) -> None:
            requests.append(route.request.url)
            if len(requests) == 1:
                route.abort()
            else:
                route.continue_()

        page.route(f"**/{library}*", fail_the_first)
        with page.expect_event("requestfailed", lambda request: library in request.url) as failed:
            page.goto("/")
        # the page handles the failure after the browser reports it, by removing the script: a
        # change of the page before that finds the library still loading
        page.wait_for_function(
            "url => ![...document.scripts].some(script => script.src === url)",
            arg=failed.value.url,
        )
        # a change of the page; any other one since the failure may have asked first
        page.get_by_role("button", name="Change").click()

        is_ready = False
        for _ in range(600):  # frames, not time: the wait ends once the library runs
            is_ready = page.evaluate(ready)
            if is_ready:
                break
            page.evaluate("new Promise(requestAnimationFrame)")
        assert is_ready
        assert len(requests) == 2


@define_view
class _TwoAnswersMainView(MainView):
    first: ButtonView = child(ButtonView, text="First")
    second: ButtonView = child(ButtonView, text="Second")
    answer: LabelView = child(LabelView, text="none")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.first.clicked.connect(lambda: setattr(self.answer, "text", "first"))
        self.second.clicked.connect(lambda: setattr(self.answer, "text", "second"))


def _clocked_page(context: BrowserContext) -> Page:
    """Open the app in a page whose clock a test can stop, and that counts its answers."""
    page = context.new_page()
    page.clock.install()
    _open_counted(page)
    return page


def _open_counted(page: Page) -> None:
    """Open the app in a page that counts the answers that it takes (`_received`)."""
    page.add_init_script(
        """
        window.answers = 0;
        window.answerNumbers = [];
        document.addEventListener("htmx:before:request", event => {
          const request = event.detail.ctx.xhr;
          request.addEventListener("loadend", () => {
            window.answers += 1;
            window.answerNumbers.push(request.getResponseHeader("X-ComposeUI-Answer"));
          });
        });
        """
    )
    page.goto("/")
    # the answer to the permission of notifications, which the page reports by itself as it loads:
    # one that came later would pass for the answer that a test waits for
    page.wait_for_function("() => window.answers > 0")


@contextlib.contextmanager
def _received(page: Page, *, answers: int = 1) -> Generator[None, None, None]:
    """Wait until the page (`_open_counted`) took the whole next answer, not its headers alone.

    Or the next `answers`. A request that failed counts too.
    """
    known = page.evaluate("window.answers")
    yield
    page.wait_for_function("known => window.answers >= known", arg=known + answers)


def _hold_the_first(page: Page) -> list[tuple[Route, APIResponse]]:
    """Keep the answer to the page's next post of a widget from it, once the server made it."""
    held = _hold_next(
        page, "**/_composeui/widget/**", lambda request: not _reports_permission(request)
    )
    page.evaluate("window.isSamePage = true")
    return held


def _let_go(page: Page, held: list[tuple[Route, APIResponse]], *, is_paused: bool = False) -> None:
    """Give the page the answer that `_hold_the_first` kept, and wait until it shows.

    With `is_paused`, the clock of a `_clocked_page` is stopped: no frame comes until it runs.
    """
    ((route, answer),) = held
    if is_paused:
        with _received(page):
            route.fulfill(response=answer)
        page.clock.run_for(100)
    else:
        with page.expect_response(lambda response: response.request == route.request):
            route.fulfill(response=answer)
        page.evaluate("new Promise(requestAnimationFrame)")
    # it didn't load again, which would show the views whatever the scripts did
    assert page.evaluate("window.isSamePage")


def test_a_small_change_shows_before_an_earlier_answer_which_does_not_overwrite_it(
    browser: Browser,
) -> None:
    app = WebApplication(build_main_view=_TwoAnswersMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        held = _hold_the_first(page)
        page.get_by_role("button", name="First").click()
        _wait_for_held(page, held, 1)
        page.get_by_role("button", name="Second").click()
        expect(page.get_by_text("second", exact=True)).to_be_visible()

        _let_go(page, held)
        expect(page.get_by_text("second", exact=True)).to_be_visible()


def test_a_widget_that_asks_for_itself_shows_although_another_answer_replaced_it(
    browser: Browser,
) -> None:
    views: list[_TwoAnswersMainView] = []

    def build() -> _TwoAnswersMainView:
        views.append(_TwoAnswersMainView())
        return views[-1]

    app = WebApplication(build_main_view=build).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        main_view = views[-1]
        status_bar = main_view.status_bar
        asks: list[Route] = []

        def hold(route: Route) -> None:
            if route.request.method == "GET":
                asks.append(route)
            else:
                route.continue_()

        page.route("**/_composeui/widget/**", hold)
        status_bar.timeout = 0.1
        main_view.first.clicked.connect(lambda: status_bar.show_message("one"))
        page.get_by_role("button", name="First").click()
        _wait_for_held(page, asks, 1)  # the status bar's, once its message ends
        status_bar.timeout = 0
        main_view.second.clicked.connect(lambda: status_bar.show_message("two"))
        page.get_by_role("button", name="Second").click()
        expect(page.get_by_role("status").last).to_contain_text("two")

        status_bar.show_message("three")  # as a timer's thread does
        asks[0].continue_()
        expect(page.get_by_role("status").last).to_contain_text("three")


@define_view
class _RenamedTableMainView(MainView):
    """A button that changes a header, which draws the whole table; a table to sort."""

    rename: ButtonView = child(ButtonView, text="Rename")
    table: TableView = child(TableView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.table.headers = ["Name"]
        self.table.rows = [["b"], ["a"]]
        self.table.sortable_columns = [0]
        self.rename.clicked.connect(lambda: setattr(self.table, "headers", ["Room"]))


def test_a_late_answer_with_a_whole_table_keeps_the_sort_made_since(browser: Browser) -> None:
    app = WebApplication(build_main_view=_RenamedTableMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        held = _hold_the_first(page)
        page.get_by_role("button", name="Rename").click()
        _wait_for_held(page, held, 1)
        with _posted(page):
            page.locator("th").get_by_role("button").click()

        _let_go(page, held)
        expect(page.locator("th[aria-sort=ascending]")).to_contain_text("Room")
        expect(page.locator("tbody tr").first).to_contain_text("a")


@define_view
class _TwoLinesMainView(MainView):
    """Two buttons that each add a line to a console."""

    first: ButtonView = child(ButtonView, text="First")
    second: ButtonView = child(ButtonView, text="Second")
    console: ConsoleView = child(ConsoleView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.console.append("start\n")
        self.first.clicked.connect(lambda: self.console.append("one\n"))
        self.second.clicked.connect(lambda: self.console.append("two\n"))


def test_a_console_keeps_its_lines_in_order_after_a_late_answer(browser: Browser) -> None:
    app = WebApplication(build_main_view=_TwoLinesMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        held = _hold_the_first(page)
        page.get_by_role("button", name="First").click()
        _wait_for_held(page, held, 1)
        with _posted(page):
            page.get_by_role("button", name="Second").click()

        _let_go(page, held)
        console = page.locator("[data-cui=console]")
        expect(console).to_contain_text(re.compile(r"start\s*one\s*two"))


@define_view
class _ThreeAnswersMainView(_TwoAnswersMainView):
    before: ButtonView = child(ButtonView, text="Before")
    other: LabelView = child(LabelView, text="nothing")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.before.clicked.connect(lambda: setattr(self.other, "text", "done"))


def _hold_all_but_the_last(page: Page, names: list[str]) -> list[tuple[Route, APIResponse]]:
    """Click each button in turn, and keep the answers from the page, except the last one's."""
    held: list[tuple[Route, APIResponse]] = []
    page.evaluate("window.isSamePage = true")

    def hold(route: Route) -> None:
        if len(held) == len(names) - 1 or _reports_permission(route.request):
            route.continue_()
        else:
            held.append((route, route.fetch()))

    page.route("**/_composeui/widget/**", hold)
    for count, name in enumerate(names[:-1], start=1):
        page.get_by_role("button", name=name).click()
        _wait_for_held(page, held, count)
    with _received(page):
        page.get_by_role("button", name=names[-1]).click()
    return held


@pytest.mark.parametrize("is_in_turn", [True, False])
def test_a_small_change_stays_over_an_earlier_answer_that_comes_while_another_is_late(
    browser: Browser, *, is_in_turn: bool
) -> None:
    app = WebApplication(build_main_view=_ThreeAnswersMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = _clocked_page(context)
        # First's answer comes next: in its turn, or itself before the one of Before
        earlier = ["First", "Before"] if is_in_turn else ["Before", "First"]
        held = _hold_all_but_the_last(page, [*earlier, "Second"])
        _pause_clock(page)  # the page's wait for a late answer never ends
        expect(page.get_by_text("second", exact=True)).to_be_visible()

        first = held.pop(earlier.index("First"))
        _let_go(page, [first], is_paused=True)
        assert page.get_by_text("second", exact=True).is_visible()

        _let_go(page, held, is_paused=True)
        expect(page.get_by_text("done", exact=True)).to_be_visible()
        assert page.get_by_text("second", exact=True).is_visible()


def test_an_answer_that_came_while_the_page_was_busy_is_not_late(browser: Browser) -> None:
    app = WebApplication(build_main_view=_ThreeAnswersMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        _open_counted(page)
        held = _hold_all_but_the_last(page, ["Before", "First", "Second"])
        # the swap of the first answer lasts past the wait, as a very large one does
        page.evaluate(
            """() => {
              window.handled = 0;
              document.addEventListener("htmx:finally:request", () => { window.handled += 1; });
              document.addEventListener("composeui:before-part", () => {
                const end = performance.now() + 5500;
                while (performance.now() < end) { /* busy */ }
              }, {once: true});
            }"""
        )
        for route, answer in held:
            route.fulfill(response=answer)
        page.wait_for_function("() => window.handled === 3", timeout=15_000)
        assert page.evaluate("window.isSamePage")
        assert page.get_by_text("second", exact=True).is_visible()


def test_an_answer_shows_however_long_its_callback_takes(browser: Browser) -> None:
    """Htmx stops a request after a minute by default, though the server goes on with it."""
    app = WebApplication(build_main_view=_TwoAnswersMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = _clocked_page(context)
        stopped: list[PageRequest] = []

        def failed(request: PageRequest) -> None:  # Playwright takes no `stopped.append`
            stopped.append(request)

        page.on("requestfailed", failed)
        held = _hold_the_first(page)
        page.get_by_role("button", name="First").click()
        _wait_for_held(page, held, 1)
        page.clock.fast_forward("05:00")
        assert stopped == []
        _let_go(page, held)
        expect(page.get_by_text("first", exact=True)).to_be_visible()


def test_a_field_whose_answer_comes_too_late_still_posts_its_text(browser: Browser) -> None:
    main_view = _SetFieldMainView()
    app = WebApplication(build_main_view=lambda: main_view).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = _clocked_page(context)
        held = _hold_the_first(page)
        field = page.get_by_placeholder("Name")
        field.press_sequentially("a")
        _wait_for_held(page, held, 1)
        _pause_clock(page)
        with _received(page):
            field.press("Enter")
        page.clock.run_for(5000)
        _let_go(page, held, is_paused=True)

        with _posted(page):
            field.press_sequentially("b")
            page.clock.run_for(1000)
        assert main_view.name.text == "ab"
        assert page.evaluate("window.isSamePage")  # the user is still in the field


@define_view
class _RunLinesMainView(_TwoLinesMainView):
    """The two buttons, and a run that adds a line when the test says so (`goes_on`)."""

    run: ButtonView = child(ButtonView, text="Run")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.goes_on = threading.Event()
        self.has_reported = threading.Event()
        self.solver = self.build_task(self._compute)
        self.solver.progress_reported.connect(self.console.append)
        self.run.clicked.connect(self._start)

    def _start(self) -> None:
        self.solver.start()

    def _compute(self, job: Job[None, str]) -> None:
        self.goes_on.wait(30)
        job.report_progress("two\n")
        self.has_reported.set()


def test_a_poll_answered_after_a_click_shows_after_it(browser: Browser) -> None:
    main_view = _RunLinesMainView()
    app = WebApplication(build_main_view=lambda: main_view).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = _clocked_page(context)
        polled: list[str] = []

        def answer_poll(route: Route) -> None:
            answer = route.fetch()
            route.fulfill(response=answer)
            if "two" in answer.text():
                polled.append(answer.text())

        page.route("**/_composeui/jobs", answer_poll)
        _pause_clock(page)  # no poll leaves until the test runs it
        with _received(page):
            page.get_by_role("button", name="Run").click()
        held = _hold_the_first(page)
        page.get_by_role("button", name="First").click()
        _wait_for_held(page, held, 1)
        main_view.goes_on.set()
        assert main_view.has_reported.wait(10)
        with _received(page):
            page.clock.run_for(1000)  # the poll, but not the end of the wait for the click's answer
        _wait_for_held(page, polled, 1)
        console = page.locator("[data-cui=console]")
        expect(console).not_to_contain_text("two")

        _let_go(page, held, is_paused=True)
        expect(console).to_contain_text(re.compile(r"start\s*one\s*two"))


@define_view
class _CheckedMainView(_TwoAnswersMainView):
    is_ready: CheckBoxView = child(CheckBoxView, text="Ready")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.second.clicked.connect(lambda: setattr(self.is_ready, "is_checked", True))


def test_a_field_waits_for_an_earlier_answer(browser: Browser) -> None:
    app = WebApplication(build_main_view=_CheckedMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = _clocked_page(context)
        held = _hold_all_but_the_last(page, ["First", "Second"])
        _pause_clock(page)  # the page's wait for a late answer never ends
        ready = page.get_by_role("checkbox", name="Ready")
        assert not ready.is_checked()  # else the user could change it before its turn

        _let_go(page, held, is_paused=True)
        expect(ready).to_be_checked()


def test_a_page_opened_waits_for_an_earlier_answer_with_its_address(browser: Browser) -> None:
    app = WebApplication(build_main_view=_NotedPagesMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = _clocked_page(context)
        held = _hold_all_but_the_last(page, ["Note", "Other page"])
        _pause_clock(page)  # the page's wait for a late answer never ends
        assert page.get_by_placeholder("Name").is_visible()

        _let_go(page, held, is_paused=True)
        expect(page.get_by_role("button", name="Use")).to_be_visible()
        expect(page).to_have_url(re.compile("/other$"))


def test_an_answer_lost_on_its_way_holds_no_later_one(browser: Browser) -> None:
    app = WebApplication(build_main_view=_TwoLinesMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = _clocked_page(context)
        held = _hold_the_first(page)
        page.get_by_role("button", name="First").click()
        _wait_for_held(page, held, 1)
        _pause_clock(page)  # the page's wait for a late answer never ends
        with _received(page):
            page.get_by_role("button", name="Second").click()
        held[0][0].abort()
        expect(page.locator("[data-cui=console]")).to_contain_text("two")


def _start_slow_answer(page: Page, parts: threading.Semaphore, name: str) -> None:
    """Click on `name`, answered by `_SlowBody`: the page got the first part (`window.heard`)."""
    page.evaluate(
        """() => {
          window.heard = 0;
          document.addEventListener("htmx:before:request", event => {
            event.detail.ctx.xhr.addEventListener("progress", () => { window.heard += 1; });
          }, {once: true});
        }"""
    )
    page.set_extra_http_headers({_SlowBody.SLOW: "1"})
    page.get_by_role("button", name=name).click()
    parts.release()
    page.wait_for_function("() => window.heard >= 1")
    page.set_extra_http_headers({})


@define_view
class _SavedLinesMainView(_TwoLinesMainView):
    """The two buttons, a third one that adds a line too, and Save."""

    extension = ".lines"

    third: ButtonView = child(ButtonView, text="Third")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.third.clicked.connect(lambda: self.console.append("three\n"))


def test_an_answer_waits_for_no_later_one(browser: Browser) -> None:
    app = WebApplication(build_main_view=_SavedLinesMainView).create_starlette_app()
    parts = threading.Semaphore(0)
    app.add_middleware(_SlowBody, parts=parts)
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = _clocked_page(context)
        held: list[tuple[Route, APIResponse]] = []

        def hold(route: Route) -> None:
            if len(held) == 2 or _reports_permission(route.request):
                route.continue_()
            else:
                held.append((route, route.fetch()))

        page.route("**/_composeui/widget/**", hold)
        page.get_by_role("button", name="First").click()
        _wait_for_held(page, held, 1)
        page.get_by_role("button", name="Second").click()
        _wait_for_held(page, held, 2)
        try:
            _start_slow_answer(page, parts, "Third")
            _pause_clock(page)  # the page's wait for a late answer never ends
            with _received(page):
                held[0][0].abort()
            with _received(page):
                held[1][0].fulfill(response=held[1][1])
            expect(page.locator("[data-cui=console]")).to_contain_text("two")
        finally:
            parts.release(3)


def test_a_page_waits_for_a_missing_answer_only_so_long_then_shows_its_change_if_it_comes(
    browser: Browser,
) -> None:
    app = WebApplication(build_main_view=_TwoLinesMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = _clocked_page(context)
        console = page.locator("[data-cui=console]")
        held = _hold_the_first(page)
        page.get_by_role("button", name="First").click()
        _wait_for_held(page, held, 1)
        _pause_clock(page)
        with _received(page):
            page.get_by_role("button", name="Second").click()
        page.clock.run_for(4999)
        expect(console).not_to_contain_text("two")
        page.clock.run_for(1)
        expect(console).to_contain_text("two")

        _give_held(page, held)
        page.clock.run_for(1000)
        expect(console).to_contain_text(re.compile(r"start\s*one\s*two"))
        assert page.evaluate("window.isSamePage")


def test_another_answer_does_not_lengthen_the_wait_for_a_missing_one(browser: Browser) -> None:
    app = WebApplication(build_main_view=_SavedLinesMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = _clocked_page(context)
        held = _hold_the_first(page)
        page.get_by_role("button", name="First").click()
        _wait_for_held(page, held, 1)
        _pause_clock(page)
        with _received(page):
            page.get_by_role("button", name="Second").click()
        page.clock.run_for(4900)
        with _received(page):
            page.get_by_role("button", name="Third").click()
        page.clock.run_for(100)
        expect(page.locator("[data-cui=console]")).to_contain_text("two")


def test_a_page_that_its_session_forgot_still_shows_its_answers(
    browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("composeui.webcore.order.MAX_ANSWERED_PAGES", 1)
    app = WebApplication(build_main_view=_TwoAnswersMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        for name in ("First", "Second"):
            page.get_by_role("button", name=name).click()
            expect(page.get_by_text(name.lower(), exact=True)).to_be_visible()
        other = context.new_page()
        other.goto("/")
        with _posted(other):
            other.get_by_role("button", name="Second").click()

        page.evaluate("window.isSamePage = true")
        page.get_by_role("button", name="First").click()
        expect(page.get_by_text("first", exact=True)).to_be_visible()
        assert page.evaluate("window.isSamePage")


def _answer_late(page: Page, held: list[tuple[Route, APIResponse]]) -> None:
    """Give the page the answer held, once its wait for it, on a stopped clock, is over."""
    page.clock.run_for(5000)
    _give_held(page, held)


def _give_held(page: Page, held: list[tuple[Route, APIResponse]]) -> None:
    """Give the page the answer held, and wait until it took that one."""
    ((route, answer),) = held
    route.fulfill(response=answer)
    page.wait_for_function(
        "number => window.answerNumbers.includes(number)", arg=answer.headers[ANSWER_HEADER.lower()]
    )


def test_a_save_under_way_goes_on_as_the_page_shows_the_change_of_a_late_answer(
    browser: Browser,
) -> None:
    app = WebApplication(build_main_view=_SavedLinesMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        other = context.new_page()  # answers while Save holds the page (below)
        page = _clocked_page(context)
        held = _hold_the_first(page)
        page.get_by_role("button", name="First").click()
        _wait_for_held(page, held, 1)
        _pause_clock(page)
        with _received(page):
            page.get_by_role("button", name="Second").click()
        page.clock.run_for(5000)
        page.clock.resume()
        saves: list[Route] = []

        def hold_save(route: Route) -> None:
            saves.append(route)

        page.route("**/_composeui/state/download", hold_save)
        page.keyboard.press("Alt+Shift+KeyS")
        _wait_for(other, lambda: len(saves) == 1)
        # Save's post is a navigation: until its answer, Chromium runs no command on the page,
        # whose scripts go on
        ((route, answer),) = held
        with page.expect_event("requestfinished", lambda request: request == route.request):
            route.fulfill(response=answer)
        with page.expect_download():
            saves[0].continue_()
        expect(page.locator("[data-cui=console]")).to_contain_text(re.compile(r"start\s*one\s*two"))
        assert page.evaluate("window.isSamePage")


@define_view
class _EditedLinesMainView(_TwoLinesMainView):
    """The two buttons, with what the user can be editing as an answer comes too late."""

    count: SliderView = child(SliderView, maximum=20)
    places: TableView = child(
        TableView, headers=["Place"], rows=[["Lake"], ["Sea"]], filterable_columns=[0]
    )


def test_the_change_of_a_late_answer_shows_during_a_drag_which_goes_on(browser: Browser) -> None:
    app = WebApplication(build_main_view=_EditedLinesMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = _clocked_page(context)
        held = _hold_the_first(page)
        page.get_by_role("button", name="First").click()
        _wait_for_held(page, held, 1)
        slider = page.get_by_role("slider")
        track = _box(slider)
        middle = track["y"] + track["height"] / 2
        page.mouse.move(track["x"] + track["width"] / 4, middle)
        with _received(page):
            page.mouse.down()
            _pause_clock(page)  # which runs a second of the page's timers
            page.clock.run_for(200)  # the handle rests, still held
        _answer_late(page, held)
        page.clock.run_for(1000)
        expect(page.locator("[data-cui=console]")).to_contain_text("one")
        page.mouse.up()
        page.clock.run_for(1000)
        assert page.evaluate("window.isSamePage")
        expect(slider).to_have_value("5")


def test_the_change_of_a_late_answer_shows_beside_a_table_s_filter_which_stays(
    browser: Browser,
) -> None:
    app = WebApplication(build_main_view=_EditedLinesMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = _clocked_page(context)
        with _received(page):
            page.get_by_role("button", name="+ Filter", exact=True).click()
        held = _hold_the_first(page)
        page.get_by_role("button", name="First").click()
        _wait_for_held(page, held, 1)
        _pause_clock(page)
        with _received(page):
            page.get_by_role("button", name="Second").click()
        page.locator("form input[name=value]").fill("Lake")
        add = page.get_by_role("button", name="Add", exact=True)
        add.focus()
        _answer_late(page, held)
        page.clock.run_for(1000)
        expect(page.locator("[data-cui=console]")).to_contain_text("one")

        with _received(page):
            add.click()  # its answer closes the form
        page.clock.run_for(1000)
        assert page.evaluate("window.isSamePage")
        expect(page.get_by_role("row").filter(has_text="Sea")).to_have_count(0)


@define_view
class _BeamMainView(MainView):
    """A deflection that a click computes, with a note to type."""

    note: InputView = child(InputView, placeholder="Note")
    compute: ButtonView = child(ButtonView, text="Compute")
    other: ButtonView = child(ButtonView, text="Other")
    deflection: LabelView = child(LabelView, text="none")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.compute.clicked.connect(lambda: setattr(self.deflection, "text", "42 mm"))
        self.other.clicked.connect(lambda: None)


def _lose_the_next_answer(page: Page, times: int = 1) -> None:
    """Lose the answer to the page's next request (`times` ones), once the server made it."""

    def lose(route: Route) -> None:
        route.fetch()
        route.abort()

    page.route("**/_composeui/**", lose, times=times)


def test_the_change_of_a_lost_answer_shows_at_the_next_click_and_leaves_a_text_being_typed(
    browser: Browser,
) -> None:
    main_view = _BeamMainView()
    app = WebApplication(build_main_view=lambda: main_view).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = _clocked_page(context)
        page.evaluate("window.isSamePage = true")
        _pause_clock(page)  # the page doesn't ask by itself
        _lose_the_next_answer(page)
        with page.expect_event("requestfailed"):
            page.get_by_role("button", name="Compute").click()
        expect(page.get_by_text("none", exact=True)).to_be_visible()

        page.get_by_role("button", name="Other").click()
        note = page.get_by_placeholder("Note")
        note.press_sequentially("beam")
        page.clock.run_for(100)
        expect(page.get_by_text("42 mm", exact=True)).to_be_visible()
        expect(note).to_have_value("beam")
        expect(note).to_be_focused()
        assert page.evaluate("window.isSamePage")

        with _received(page):  # once more: the server could still take the click that failed
            page.clock.run_for(2000)
        page.clock.run_for(5000)
        polls: list[str] = []  # nothing is missing any more
        page.on(
            "request", lambda request: polls.append(request.url) if "/jobs" in request.url else None
        )
        with _received(page), page.expect_request("**/_composeui/widget/**") as click:
            page.get_by_role("button", name="Other").click()
        page.clock.run_for(5000)
        assert polls == []
        assert "x-composeui-lost" not in click.value.headers


def test_the_change_of_a_lost_answer_shows_without_another_click(browser: Browser) -> None:
    app = WebApplication(build_main_view=_BeamMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = _clocked_page(context)
        page.evaluate("window.isSamePage = true")
        _lose_the_next_answer(page, times=2)  # the first ask too: the page asks again
        page.get_by_role("button", name="Compute").click()
        expect(page.get_by_text("42 mm", exact=True)).to_be_visible(timeout=15000)
        assert page.evaluate("window.isSamePage")


def test_a_click_that_a_proxy_answers_with_an_error_shows_its_change(browser: Browser) -> None:
    app = WebApplication(build_main_view=_BeamMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = _clocked_page(context)

        def fail(route: Route) -> None:
            route.fetch()
            route.fulfill(status=504, body="Gateway Timeout")

        page.route("**/_composeui/widget/**", fail, times=1)
        page.get_by_role("button", name="Compute").click()
        expect(page.get_by_text("42 mm", exact=True)).to_be_visible(timeout=15000)


def _repeated(post: PageRequest) -> urllib.request.Request:
    """Get a post that the page sent, for the test to send it as the network held it."""
    headers = {
        name: value for name, value in post.all_headers().items() if not name.startswith(":")
    }
    return urllib.request.Request(  # noqa: S310 (the test's own server)
        post.url, data=(post.post_data or "").encode(), headers=headers
    )


def _send(request: urllib.request.Request) -> tuple[int, str]:
    with urllib.request.urlopen(request, timeout=60) as answer:  # noqa: S310 (the test's server)
        return answer.status, answer.read().decode()


def test_a_click_that_the_server_takes_after_the_page_asked_shows_its_change(
    browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(order, "ORDER_TIMEOUT", 60)
    admitted: list[int] = []
    admit = order._Page.admit  # noqa: SLF001 (to wait until the server has the post)

    def note(posts: order._Page, number: int) -> None:
        admit(posts, number)
        admitted.append(number)

    monkeypatch.setattr(order._Page, "admit", note)  # noqa: SLF001 (as above)
    app = WebApplication(build_main_view=_BeamMainView).create_starlette_app()
    with (
        _serve(app) as url,
        browser.new_context(base_url=url) as context,
        ThreadPoolExecutor() as threads,
    ):
        page = _clocked_page(context)
        failed: list[PageRequest] = []

        def fail(route: Route) -> None:
            failed.append(route.request)
            route.abort()

        page.route("**/_composeui/widget/**", fail, times=2)
        _pause_clock(page)
        with _received(page, answers=2):  # both fail, the text first
            page.get_by_placeholder("Note").press("b")
            page.get_by_role("button", name="Compute").click()
        # the click came, and waits for the text, which didn't come yet
        text, click = map(_repeated, failed)
        answer = threads.submit(_send, click)
        number = int(failed[1].headers["x-composeui-post"])
        _eventually(lambda: _assert_in(number, admitted))
        with _received(page):
            page.clock.run_for(2000)  # the page asks
        _send(text)
        assert "42 mm" in answer.result(timeout=60)[1]
        with _received(page):
            page.clock.run_for(2000)

        expect(page.get_by_text("42 mm", exact=True)).to_be_visible()


def _posted_text(posts: list[PageRequest], text: str) -> list[int]:
    """Get 1 for each of the `posts` that holds `text`."""
    return [1 for post in posts if text in (post.post_data or "")]


def _assert_in(item: object, items: Sequence[object]) -> None:
    assert item in items


@define_view
class _NameForm(FormView):
    name: FormInputView = child(FormInputView, label="Name")


@define_view
class _RunTabs(TabView):
    table: TabPage = child(TabPage, title="Table")
    chart: TabPage = child(TabPage, title="Chart")


@define_view
class _DeleteMainView(MainView):
    """What the browser changes by itself as the user acts, before the server answers."""

    delete: ButtonView = child(ButtonView, text="Delete")
    edit: ButtonView = child(ButtonView, text="Edit")
    start: ButtonView = child(ButtonView, text="Start")
    read: ButtonView = child(ButtonView, text="Read")
    notes: ContentDialogView[LabelView] = child(
        ContentDialogView[LabelView],
        title="Notes",
        kind=DialogKind.MESSAGE,
        content=LabelView(text="Checked"),
    )
    is_exact: CheckBoxView = child(CheckBoxView, text="Exact")
    method: ComboBoxView[str] = child(
        ComboBoxView[str],
        values={"Euler": "euler", "Newton": "newton", "Heun": "heun"},
        value="euler",
    )
    runs: _RunTabs = child(_RunTabs)
    confirm: DialogView = child(DialogView, title="Delete the run?", kind=DialogKind.CONFIRM)
    room: TypedFormDialogView[_NameForm] = child(
        TypedFormDialogView[_NameForm], title="Edit the room", form=_NameForm()
    )

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.done: list[str] = []
        self.delete.clicked.connect(self.confirm.open)
        self.edit.clicked.connect(self.room.open)
        self.read.clicked.connect(self.notes.open)
        self.start.clicked.connect(lambda: self.done.append("started"))
        self.confirm.accepted.connect(lambda: self.done.append("deleted"))
        self.room.accepted.connect(lambda: self.done.append(self.room.form.name.text))


_NO_ANSWER = "The server doesn't answer. Your last action may not have been done."
_NOT_DONE = "One of your actions didn't reach the server: check, then do it again if needed."


def _said(shown: Page | Locator, text: str) -> Locator:
    """Get the page's message about its connection, not the hidden copy that it is made from."""
    return shown.get_by_role("status").filter(has_text=text)


@contextlib.contextmanager
def _page_of(browser: Browser, main_view: MainView) -> Generator[Page]:
    app = WebApplication(build_main_view=lambda: main_view).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        yield _clocked_page(context)


@contextlib.contextmanager
def _cut(
    page: Page, failed: list[PageRequest] | None = None, *, status: int | None = None
) -> Generator[None]:
    """Cut the network while the block runs: no request reaches the server.

    With a `status`, the server alone is cut, and a proxy before it answers.
    """

    def fail(route: Route) -> None:
        if failed is not None:
            failed.append(route.request)
        if status is None:
            route.abort()
        else:
            route.fulfill(status=status, body="Bad Gateway")

    page.route("**/_composeui/**", fail)
    yield
    page.unroute("**/_composeui/**")


def _hold_next(
    page: Page, path: str, takes: Callable[[PageRequest], bool] = lambda _request: True
) -> list[tuple[Route, APIResponse]]:
    """Keep the answer to the page's next request of `path` that `takes`, once the server made it.

    The route stays: one with `times` can keep the request that comes as it ends.
    """
    held: list[tuple[Route, APIResponse]] = []
    first: list[Route] = []

    def hold(route: Route) -> None:
        if len(first) == 0 and takes(route.request):
            # before `fetch`, during which Playwright gives the next request here
            first.append(route)
            held.append((route, route.fetch()))
        else:
            route.fallback()

    page.route(path, hold)
    return held


def _long_cut(page: Page, button: Locator) -> None:
    """Lose the click of `button`, and the page's questions until it asks no sooner than usual."""
    with _cut(page):
        with _received(page):
            button.click()
        with _received(page):
            page.clock.run_for(2000)


@pytest.mark.parametrize("arrives", [True, False])
def test_a_dialog_answered_as_the_network_fails_opens_again_only_if_the_answer_never_came(
    browser: Browser, *, arrives: bool
) -> None:
    main_view = _DeleteMainView()

    def fail(route: Route) -> None:
        if arrives:
            route.fetch()
        route.abort()

    with _page_of(browser, main_view) as page:
        page.get_by_role("button", name="Delete").click()
        dialog = page.get_by_role("dialog", name="Delete the run?")
        expect(dialog).to_be_visible()
        _pause_clock(page)
        page.route("**/_composeui/widget/**", fail, times=1)
        with _received(page):  # the failure
            dialog.get_by_role("button", name="OK").click()
        expect(dialog).to_be_hidden()
        with _received(page):
            page.clock.run_for(2000)  # the page asks
        expect(_said(page, _NO_ANSWER)).to_have_count(0)
        if arrives:
            with _received(page):  # it asks once more
                page.clock.run_for(2000)
            expect(dialog).to_be_hidden()
            expect(_said(page, _NOT_DONE)).to_have_count(0)
        else:
            assert main_view.done == []
            expect(_said(dialog, _NOT_DONE)).to_be_visible()
            with _received(page):
                dialog.get_by_role("button", name="OK").click()
            expect(dialog).to_be_hidden()
            expect(_said(page, _NOT_DONE)).to_have_count(0)
        assert main_view.done == ["deleted"]


def test_a_question_that_escape_closed_during_a_cut_comes_back_once(
    browser: Browser,
) -> None:
    with _page_of(browser, _DeleteMainView()) as page:
        page.get_by_role("button", name="Delete").click()
        dialog = page.get_by_role("dialog", name="Delete the run?")
        expect(dialog).to_be_visible()
        page.evaluate(
            "() => { window.opened = 0; const show = HTMLDialogElement.prototype.showModal;"
            " HTMLDialogElement.prototype.showModal ="
            " function () { window.opened += 1; show.call(this); }; }"
        )
        _pause_clock(page)
        with _cut(page):
            with _received(page):
                page.keyboard.press("Escape")
            expect(dialog).to_be_hidden()
            with _received(page):
                page.get_by_role("button", name="Delete").click()
            with _received(page):
                page.clock.run_for(2000)  # the page asks, in vain
            with _received(page):
                page.get_by_role("button", name="Delete").click()
            expect(_said(page, _NO_ANSWER)).to_be_visible()
        with _received(page):
            page.clock.run_for(2000)
        expect(dialog).to_be_visible()
        expect(_said(page, _NO_ANSWER)).to_have_count(0)
        with _received(page):  # it asks once more
            page.clock.run_for(5000)
        assert page.evaluate("window.opened") == 1


def test_what_the_browser_changed_with_a_click_that_never_came_goes_back(browser: Browser) -> None:
    with _page_of(browser, _DeleteMainView()) as page:
        _pause_clock(page)
        exact = page.get_by_role("checkbox", name="Exact")
        chart = page.get_by_role("tab", name="Chart")
        with _cut(page), _received(page, answers=2):
            exact.check()
            chart.click()
        expect(chart).to_have_attribute("aria-selected", "true")
        with _received(page):
            page.clock.run_for(2000)
        expect(exact).not_to_be_checked()
        expect(chart).to_have_attribute("aria-selected", "false")


@define_view
class _RoomForm(GroupFormView):
    name: FormInputView = child(FormInputView, label="Name")
    is_heated: FormCheckBoxView = child(FormCheckBoxView, label="Heated")


@define_view
class _RoomMainView(MainView):
    """A form that the app swaps whole, as it changes its title."""

    room: _RoomForm = child(_RoomForm, title="Room")
    start: ButtonView = child(ButtonView, text="Start")


def test_a_text_that_the_app_sets_shows_after_a_choice_made_as_the_page_asks_for_a_lost_click(
    browser: Browser,
) -> None:
    main_view = _RoomMainView()
    room = main_view.room

    def rename() -> None:
        room.title = "Hall"
        room.name.text = "hall"

    with _page_of(browser, main_view) as page:
        name = page.get_by_role("textbox")
        name.press_sequentially("room")
        _eventually(lambda: _assert_in(room.name.text, ["room"]))
        with page.expect_response(lambda answer: "change" in (answer.request.post_data or "")):
            name.press("Tab")  # the edit ends
        _pause_clock(page)
        _long_cut(page, page.get_by_role("button", name="Start"))
        assert room.renderer is not None
        room.renderer.call_on_main_thread(rename)
        held = _hold_next(page, "**/_composeui/jobs")
        page.clock.run_for(2000)  # the page asks: the answer brings the form
        _eventually(lambda: _assert_in(page.evaluate("1"), [len(held)]))
        with _received(page):
            page.get_by_role("checkbox").check()
        with _received(page):
            held[0][0].fulfill(response=held[0][1])
        page.clock.resume()  # the page asks again, at once or in a while

        expect(page.get_by_text("Hall", exact=True)).to_be_visible(timeout=15000)
        expect(name).to_have_value("hall")
        expect(page.get_by_role("checkbox")).to_be_checked()
        assert room.name.text == "hall"


def test_a_change_of_the_app_shows_with_the_choice_that_the_server_gets_after_it(
    browser: Browser,
) -> None:
    main_view = _DeleteMainView()
    exact = main_view.is_exact
    with _page_of(browser, main_view) as page:
        _pause_clock(page)
        _long_cut(page, page.get_by_role("button", name="Start"))
        slow: list[Route] = []

        def hold(route: Route) -> None:
            if len(slow) == 0:
                slow.append(route)
            else:
                route.continue_()

        page.route("**/_composeui/widget/**", hold)
        page.get_by_role("checkbox", name="Exact").check()
        _eventually(lambda: _assert_in(page.evaluate("1"), [len(slow)]))
        assert exact.renderer is not None
        exact.renderer.call_on_main_thread(lambda: setattr(exact, "text", "Exact now"))
        with _received(page):
            page.clock.run_for(2000)  # the page asks: the answer has the box not checked yet
        with _received(page):
            slow[0].continue_()
        page.clock.resume()  # the page asks again, at once or in a while

        expect(page.get_by_role("checkbox", name="Exact now")).to_be_checked(timeout=15000)
        assert exact.is_checked


def test_a_change_that_comes_ahead_of_a_slow_answer_shows_after_a_lost_click(
    browser: Browser,
) -> None:
    main_view = _DeleteMainView()
    start = main_view.start
    with _page_of(browser, main_view) as page:
        _pause_clock(page)
        _long_cut(page, page.get_by_role("button", name="Edit"))
        slow = _hold_next(page, "**/_composeui/widget/**")
        page.get_by_role("button", name="Start").click()
        _eventually(lambda: _assert_in(page.evaluate("1"), [len(slow)]))
        assert start.renderer is not None
        start.renderer.call_on_main_thread(lambda: setattr(start, "text", "Start again"))
        with _received(page):
            page.clock.run_for(2000)  # the page asks: the answer comes before the click's
        with _received(page):
            page.get_by_role("combobox").select_option(label="Heun")
        with _received(page):
            slow[0][0].fulfill(response=slow[0][1])
        page.clock.resume()  # the page asks again, at once or in a while

        expect(page.get_by_role("button", name="Start again")).to_be_visible(timeout=15000)
        assert main_view.done == ["started"]


@pytest.mark.parametrize("status", [None, 502])
def test_a_text_typed_during_a_cut_stays_in_its_form_and_reaches_the_server(
    browser: Browser, status: int | None
) -> None:
    main_view = _DeleteMainView()
    with _page_of(browser, main_view) as page:
        page.get_by_role("button", name="Edit").click()
        dialog = page.get_by_role("dialog", name="Edit the room")
        name = dialog.get_by_role("textbox")
        shown = dialog.element_handle()
        failed: list[PageRequest] = []
        with _cut(page, failed, status=status):
            name.press_sequentially("hall")
            with _received(page):
                dialog.get_by_role("button", name="OK").click()
            expect(_said(dialog, _NO_ANSWER)).to_be_visible()
            name.press("End")
            name.press_sequentially("way")
            # each key posts, one at a time: the last one too, before the network is back.
            # `evaluate` lets Playwright run the route
            _eventually(lambda: _assert_in(page.evaluate("1"), _posted_text(failed, "hallway")))
        # its own OK closed nothing: the dialog isn't swapped, and the focus stays
        expect(_said(dialog, _NOT_DONE)).to_be_visible(timeout=15000)
        assert shown.evaluate("dialog => dialog.isConnected")
        expect(name).to_be_focused()
        failed.clear()
        with _cut(page, failed, status=status):
            dialog.get_by_role("button", name="Cancel").click()
            _eventually(lambda: _assert_in(page.evaluate("1"), _posted_text(failed, "reject")))
        # swapped, and open again. Its message can still be the first cut's: it tells nothing
        page.wait_for_function("dialog => !dialog.isConnected", arg=shown, timeout=15000)
        expect(_said(dialog, _NOT_DONE)).to_be_visible(timeout=15000)
        expect(name).to_have_value("hallway")
        with _received(page):
            dialog.get_by_role("button", name="OK").click()
        expect(dialog).to_be_hidden()
        assert main_view.done == ["hallway"]


def test_a_button_whose_click_never_came_says_so_until_the_next_one(browser: Browser) -> None:
    main_view = _DeleteMainView()
    with _page_of(browser, main_view) as page:
        _pause_clock(page)
        start = page.get_by_role("button", name="Start")
        with _cut(page):
            with _received(page):
                start.click()
            page.clock.run_for(1000)
            message = _said(page, _NO_ANSWER)
            expect(message).to_be_visible()
            page.get_by_role("button", name="Close").click()
            expect(message).to_have_count(0)
            with _received(page):
                start.click()
            page.clock.run_for(999)
            expect(message).to_have_count(0)
            with _received(page):  # the page asks, in vain
                page.clock.run_for(1)
            expect(message).to_be_visible()  # said again
        with _received(page):
            page.clock.run_for(2000)
        expect(_said(page, _NOT_DONE)).to_be_visible()
        assert main_view.done == []
        with _received(page):
            start.click()
        expect(_said(page, _NOT_DONE)).to_have_count(0)
        assert main_view.done == ["started"]

        with _cut(page), _received(page):  # for less than a second
            start.click()
        with _received(page):
            start.click()
        page.clock.run_for(1000)
        expect(message).to_have_count(0)


def test_escape_that_the_network_loses_leaves_a_dialog_that_waits_for_its_answer(
    browser: Browser,
) -> None:
    with _page_of(browser, _DeleteMainView()) as page:
        page.get_by_role("button", name="Read").click()
        dialog = page.get_by_role("dialog", name="Notes")
        expect(dialog).to_be_visible()
        _pause_clock(page)
        shown = dialog.element_handle()
        with _cut(page), _received(page):
            page.keyboard.press("Escape")
        with _received(page):
            page.clock.run_for(2000)
        expect(_said(dialog, _NOT_DONE)).to_be_visible()
        assert shown.evaluate("dialog => dialog.isConnected")


@define_view
class _TwoDialogsMainView(MainView):
    """A dialog declared first, which opens over the other one."""

    edit: ButtonView = child(ButtonView, text="Edit")
    confirm: DialogView = child(DialogView, title="Leave the form?", kind=DialogKind.CONFIRM)
    room: TypedFormDialogView[_NameForm] = child(
        TypedFormDialogView[_NameForm], title="Edit the room", form=_NameForm()
    )

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.edit.clicked.connect(self.room.open)
        self.room.form.name.editing_finished.connect(self.confirm.open)


def test_the_message_of_a_click_that_never_came_shows_in_the_dialog_on_top(
    browser: Browser,
) -> None:
    with _page_of(browser, _TwoDialogsMainView()) as page:
        page.get_by_role("button", name="Edit").click()
        room = page.get_by_role("dialog", name="Edit the room")
        room.get_by_role("textbox").press_sequentially("hall")
        room.get_by_role("textbox").press("Tab")
        confirm = page.get_by_role("dialog", name="Leave the form?")
        expect(confirm).to_be_visible()
        with _cut(page), _received(page):
            confirm.get_by_role("button", name="OK").click()
        expect(_said(confirm, _NOT_DONE)).to_be_visible(timeout=15000)
        confirm.get_by_role("button", name="Close").click()  # not inert
        expect(_said(page, _NOT_DONE)).to_have_count(0)


@define_view
class _SaveMainView(MainView):
    results: SavePathInputView = child(SavePathInputView)


def test_a_list_of_files_keeps_the_name_typed_and_comes_back_after_a_lost_cancel(
    browser: Browser, tmp_path: Path
) -> None:
    main_view = _SaveMainView()
    main_view.results.server_roots = (tmp_path,)
    with _page_of(browser, main_view) as page:
        page.get_by_role("button", name="Save as").click()
        files = page.get_by_role("dialog")
        name = files.get_by_role("textbox")
        name.fill("beam.csv")
        _pause_clock(page)
        with _cut(page), _received(page):
            files.get_by_role("button", name="Save", exact=True).click()
        with _received(page):
            page.clock.run_for(2000)
        expect(_said(files, _NOT_DONE)).to_be_visible()
        expect(name).to_have_value("beam.csv")

        with _cut(page), _received(page):
            files.get_by_role("button", name="Cancel").click()
        expect(files).to_be_hidden()
        with _received(page):
            page.clock.run_for(2000)
        expect(files).to_be_visible()


@define_view
class _FailingMainView(MainView):
    start: ButtonView = child(ButtonView, text="Start")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.start.clicked.connect(self._fail)

    def _fail(self) -> None:
        msg = "No such material"
        raise ValueError(msg)


def test_an_error_of_the_app_is_not_said_to_be_a_server_that_doesn_t_answer(
    browser: Browser,
) -> None:
    with _page_of(browser, _FailingMainView()) as page:
        _pause_clock(page)
        with page.expect_response(lambda answer: answer.status == 500), _received(page):
            page.get_by_role("button", name="Start").click()
        page.clock.run_for(1000)
        expect(_said(page, _NO_ANSWER)).to_have_count(0)


@define_view
class _RenameMainView(MainView):
    """A field that the app changes too."""

    name: FormInputView = child(FormInputView, label="Name")
    start: ButtonView = child(ButtonView, text="Start")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.start.clicked.connect(lambda: setattr(self.name, "text", "hall"))


@pytest.mark.parametrize("is_typed", [True, False])
def test_a_text_that_the_network_loses_stays_as_its_field_is_drawn_again(
    browser: Browser, *, is_typed: bool
) -> None:
    main_view = _RenameMainView()
    with _page_of(browser, main_view) as page:
        name = page.get_by_role("textbox")
        if is_typed:
            name.press_sequentially("hall")
        else:  # typed in before, then set by the app
            name.press_sequentially("h")
            page.get_by_role("button", name="Start").click()
        expect(name).to_have_value("hall")
        _eventually(lambda: _assert_in(main_view.name.text, ["hall"]))
        _pause_clock(page)
        with _cut(page):
            with _received(page):
                name.press("End")
                name.press("s")
                page.clock.run_for(1000)
            for _ in range(2):
                with _received(page):
                    page.clock.run_for(2000)
            assert main_view.name.renderer is not None
            main_view.name.renderer.call_on_main_thread(
                lambda: setattr(main_view.name, "placeholder", "Room")
            )
        with _received(page):
            page.clock.run_for(2000)  # the page asks: the answer has the field as the app has it
        expect(page.get_by_placeholder("Room")).to_have_value("halls")


def test_a_page_that_only_follows_other_sessions_asks_for_a_lost_answer_as_it_follows_them(
    browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    # its asks don't keep the session alive, which one for the user's own jobs does
    monkeypatch.setattr(Jobs, "follows_others", property(lambda _jobs: True))
    app = WebApplication(build_main_view=_BeamMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = _clocked_page(context)
        polls: list[str] = []
        page.on(
            "request", lambda request: polls.append(request.url) if "/jobs" in request.url else None
        )
        _lose_the_next_answer(page)
        with page.expect_event("requestfailed"):
            page.get_by_role("button", name="Compute").click()
        expect(page.get_by_text("42 mm", exact=True)).to_be_visible(timeout=15000)
        assert polls != []
        assert all("follow" in poll for poll in polls)


@define_view
class _HeldRunMainView(MainView):
    """A run that ends when the test says so (`goes_on`), and another button."""

    run: ButtonView = child(ButtonView, text="Run")
    other: ButtonView = child(ButtonView, text="Other")
    state: LabelView = child(LabelView, text="idle")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.goes_on = threading.Event()
        self.run.clicked.connect(self._run)
        self.other.clicked.connect(lambda: None)

    def _run(self) -> None:
        self.state.text = "running"
        self.jobs.start(lambda _job: self.goes_on.wait(60)).finished.connect(
            lambda _ended: setattr(self.state, "text", "done")
        )


def test_the_end_of_a_run_shows_although_the_answer_that_told_it_came_too_late(
    browser: Browser,
) -> None:
    """The page has no other reason to ask: no job runs any more."""
    main_view = _HeldRunMainView()
    app = WebApplication(build_main_view=lambda: main_view).create_starlette_app()
    try:
        with _serve(app) as url, browser.new_context(base_url=url) as context:
            page = _clocked_page(context)
            page.get_by_role("button", name="Run").click()
            expect(page.get_by_text("running", exact=True)).to_be_visible()
            held: list[tuple[Route, APIResponse]] = []

            def hold(route: Route) -> None:
                answer = route.fetch()
                if len(held) == 0 and "done" in answer.text():
                    held.append((route, answer))
                else:
                    route.fulfill(response=answer)

            page.route("**/_composeui/jobs*", hold)
            main_view.goes_on.set()
            _wait_for_held(page, held, 1)
            _pause_clock(page)
            with _received(page):
                page.get_by_role("button", name="Other").click()
            _answer_late(page, held)
            page.clock.resume()
            expect(page.get_by_text("done", exact=True)).to_be_visible()
    finally:
        main_view.goes_on.set()


@define_view
class _LoadsMainView(MainView):
    loads: TableView = child(
        TableView, headers=["Load"], rows=[["wind"], ["window"], ["snow"]], filterable_columns=[0]
    )


def test_a_search_goes_on_as_the_page_gets_the_rows_of_a_lost_answer(browser: Browser) -> None:
    app = WebApplication(build_main_view=_LoadsMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = _clocked_page(context)
        search = page.get_by_role("searchbox")
        # before the answer is lost: the page asks by itself 2 s later
        held = _hold_next(
            page, "**/_composeui/jobs*", lambda request: "x-composeui-lost" in request.headers
        )
        _lose_the_next_answer(page)
        with page.expect_event("requestfailed"):
            search.press_sequentially("w")
        search.press_sequentially("i")
        _wait_for_held(page, held, 1)
        search.press_sequentially("ndo")
        ((route, answer),) = held
        assert "window" in answer.text()
        with _received(page):
            route.fulfill(response=answer)
        expect(page.get_by_role("row").filter(has_text="window")).to_have_count(1)
        expect(page.get_by_role("row").filter(has_text=re.compile("^wind$"))).to_have_count(0)
        expect(search).to_have_value("windo")
        expect(search).to_be_focused()


def test_a_page_that_got_each_answer_asks_nothing_more(browser: Browser) -> None:
    app = WebApplication(build_main_view=_BeamMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = _clocked_page(context)
        _pause_clock(page)
        polls: list[str] = []
        page.on(
            "request", lambda request: polls.append(request.url) if "/jobs" in request.url else None
        )
        for _ in range(2):
            with _received(page):
                page.get_by_role("button", name="Compute").click()
        page.clock.run_for(10_000)
        expect(page.get_by_text("42 mm", exact=True)).to_be_visible()
        assert polls == []


@define_view
class _AskedView(VerticalView):
    """A record with a dialog and a table of its own."""

    confirm: DialogView = child(DialogView, title="Sure?", text="The beam goes.")
    state: LabelView = child(LabelView)
    loads: TableView = child(TableView, headers=["Load"], rows=[["12"]])
    checks: TableView = child(TableView, headers=["Check"], rows=[["Bending"]])


@define_view
class _AskedList(ListView[str]):
    @override
    def build_item(self, item: str) -> View:
        return _AskedView()


@define_view
class _AskedBeamsMainView(MainView):
    add: ButtonView = child(ButtonView, text="Add")
    ask: ButtonView = child(ButtonView, text="Ask")
    beams: _AskedList = child(_AskedList)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.add.clicked.connect(lambda: setattr(self.beams, "items", ["beam"]))
        self.ask.clicked.connect(self._ask)

    def _ask(self) -> None:
        (beam,) = self.beams.item_views
        assert isinstance(beam, _AskedView)
        beam.confirm.open()
        beam.state.text = "asked"
        beam.loads.rows = [["34"]]
        # the answer holds its rows alone
        beam.checks.cell_styles = {(0, 0): CellStyle(background="#ff0000")}


def test_a_dialog_that_a_lost_answer_added_opens(browser: Browser) -> None:
    app = WebApplication(build_main_view=_AskedBeamsMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = _clocked_page(context)
        # a script reads the place of each part: none comes for the rows of the table it lacks
        page.evaluate(
            "() => { window.places = []; document.addEventListener('composeui:before-part',"
            " event => window.places.push(event.detail.target !== null)); }"
        )
        _pause_clock(page)
        _lose_the_next_answer(page)
        with page.expect_event("requestfailed"):
            page.get_by_role("button", name="Add").click()
        page.get_by_role("button", name="Ask").click()
        page.clock.run_for(1000)
        expect(page.get_by_role("dialog", name="Sure?")).to_be_visible()
        expect(page.locator("dialog").filter(has_text="Sure?")).to_have_count(1)
        # in the list, which came again, and nowhere else
        expect(page.get_by_text("asked", exact=True)).to_have_count(1)
        expect(page.get_by_role("cell", name="34")).to_have_count(1)
        assert set(page.evaluate("window.places")) == {True}


@define_view
class _NotedPagesMainView(_NamePagesMainView):
    note: ButtonView = child(ButtonView, text="Note")
    switch: ButtonView = child(ButtonView, text="Switch")
    noted: LabelView = child(LabelView, text="nothing")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.note.clicked.connect(lambda: setattr(self.noted, "text", "noted"))
        self.switch.clicked.connect(lambda: self.router.navigate("other", replace=True))


@pytest.mark.parametrize(
    ("click", "next_click", "route", "steps"),
    [
        ("Other page", "Note", "other", 1),
        ("Switch", "Note", "other", 0),  # in the place of the page left
        ("Other page", "Back to the name", "name", 1),
    ],
)
def test_a_page_that_an_answer_opens_too_late_shows_unless_another_one_opened_since(
    browser: Browser, click: str, next_click: str, route: str, steps: int
) -> None:
    app = WebApplication(build_main_view=_NotedPagesMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = _clocked_page(context)
        before = page.evaluate("history.length")
        held = _hold_the_first(page)
        page.get_by_role("button", name=click).click()
        _wait_for_held(page, held, 1)
        _pause_clock(page)
        with _received(page):
            page.get_by_role("button", name=next_click).click()
        _answer_late(page, held)
        page.clock.run_for(1000)
        shown = {
            "other": page.get_by_role("button", name="Use"),
            "name": page.get_by_placeholder("Name"),
        }
        expect(shown[route]).to_be_visible()
        expect(page).to_have_url(re.compile(f"/{route}$"))
        assert page.evaluate("history.length") == before + steps
        assert page.evaluate("window.isSamePage")


class _SlowBody:
    """Answers a request that asks for it (`SLOW`) in three parts, each let go by the test."""

    SLOW = "x-slow"

    def __init__(self, app: ASGIApp, parts: threading.Semaphore) -> None:
        self._app = app
        self._parts = parts

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        is_slow = (self.SLOW.encode(), b"1") in scope.get("headers", [])

        async def send_slowly(message: Message) -> None:
            if not is_slow or message["type"] != "http.response.body":
                await send(message)
                return
            body = message.get("body", b"")
            for index in range(3):
                await run_in_threadpool(self._parts.acquire)
                part = body[index * len(body) // 3 : (index + 1) * len(body) // 3]
                await send({**message, "body": part, "more_body": index < 2})

        await self._app(scope, receive, send_slowly)


def test_an_answer_that_still_comes_holds_the_later_one_until_nothing_more_does(
    browser: Browser,
) -> None:
    app = WebApplication(build_main_view=_TwoLinesMainView).create_starlette_app()
    parts = threading.Semaphore(0)
    app.add_middleware(_SlowBody, parts=parts)
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = _clocked_page(context)
        console = page.locator("[data-cui=console]")
        try:
            _start_slow_answer(page, parts, "First")
            _pause_clock(page)
            with _received(page):
                page.get_by_role("button", name="Second").click()
            page.clock.run_for(4000)
            heard = page.evaluate("window.heard")
            parts.release()
            page.wait_for_function("heard => window.heard > heard", arg=heard)
            page.clock.run_for(4000)  # 8 s after the later answer, 4 s after the last part
            expect(console).not_to_contain_text("two")
            page.clock.run_for(1000)
            expect(console).to_contain_text("two")
        finally:
            parts.release(3)


def test_an_answer_that_the_server_made_last_shows_although_its_request_left_first(
    browser: Browser,
) -> None:
    app = WebApplication(build_main_view=_TwoAnswersMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        held: list[Route] = []

        def hold_the_first(route: Route) -> None:
            if len(held) == 0 and not _reports_permission(route.request):
                held.append(route)
            else:
                route.continue_()

        page.route("**/widget/*", hold_the_first)
        page.goto("/")
        page.get_by_role("button", name="First").click()
        _wait_for_held(page, held, 1)
        page.get_by_role("button", name="Second").click()  # the server stops waiting for it
        expect(page.get_by_text("second", exact=True)).to_be_visible(
            timeout=(ORDER_TIMEOUT + 5) * 1000
        )

        held[0].continue_()
        expect(page.get_by_text("first", exact=True)).to_be_visible()


def test_a_chart_draws_its_series_with_their_legend(chart_page: Page) -> None:
    chart_page.goto("/")
    chart_page.get_by_role("button", name="Add Curve").click()

    figure = chart_page.locator("figure")
    expect(figure.locator("canvas")).to_have_count(1)
    expect(figure.locator(".u-legend")).to_contain_text("D = 50 mm")
    expect(figure.locator(".u-legend")).to_contain_text("Flow Rate (L/s)")
    expect(figure.get_by_role("img")).to_have_attribute(
        "aria-label", "Pressure Drop: D = 50 mm against Flow Rate (L/s); Pump: 20 kPa"
    )
    # in a frame of its own: the figure, its title and its legend inside
    assert figure.evaluate("figure => getComputedStyle(figure).borderTopWidth") == "1px"


def test_the_chart_script_loads_only_once_a_chart_shows(page: Page, chart_pages_page: Page) -> None:
    page.goto("/")
    expect(page.locator("#app")).to_be_visible()
    assert page.evaluate("typeof uPlot") == "undefined"

    # the chart on a page not shown: not in the page, so nor is the chart script
    chart_pages_page.goto("/notes")
    expect(chart_pages_page.get_by_role("link", name="Chart")).to_be_visible()
    assert chart_pages_page.evaluate("typeof uPlot") == "undefined"

    chart_pages_page.get_by_role("link", name="Chart").click()

    figure = chart_pages_page.locator("figure").filter(has_text="Pressure")
    expect(figure.locator("canvas")).to_have_count(1)
    expect(figure.locator(".u-legend")).to_contain_text("Inlet")


def test_a_click_sees_the_value_typed_before_it_though_it_reaches_the_server_first(
    chart_page: Page,
) -> None:
    # the field's post, sent as the click takes the focus, held on its way to the server
    chart_page.add_init_script(
        "const send = XMLHttpRequest.prototype.send;"
        "XMLHttpRequest.prototype.send = function (body) {"
        "  if (String(body).includes('80')) {"
        "    window.isDelayed = true;"
        "    setTimeout(() => send.call(this, body), 500);"
        "  } else {"
        "    send.call(this, body);"
        "  }"
        "};"
    )
    chart_page.goto("/")

    chart_page.get_by_label("Diameter (mm)").fill("80")
    chart_page.get_by_role("button", name="Add Curve").click()

    # handled after the field's post, which left first: the curve of the new diameter
    expect(chart_page.locator(".u-legend")).to_contain_text("D = 80 mm")
    assert chart_page.evaluate("window.isDelayed")


def test_a_chart_of_other_series_is_drawn_again_at_the_zoom(chart_page: Page) -> None:
    chart_page.goto("/")
    add = chart_page.get_by_role("button", name="Add Curve")
    add.click()
    expect(chart_page.locator(".u-legend")).to_contain_text("D = 50 mm")
    with _posted(chart_page):
        _drag_x(chart_page.locator("figure"), 0.5, 1)
    zoom = _x_range(chart_page)
    assert zoom == pytest.approx([0.5, 1], abs=0.02)
    old_canvas = chart_page.locator("figure canvas").element_handle()

    # the server has the new diameter before the click: the two would else race
    with _posted(chart_page):
        chart_page.get_by_label("Diameter (mm)").fill("80")
    with _posted(chart_page):
        add.click()

    expect(chart_page.locator(".u-legend")).to_contain_text("D = 80 mm")
    # one chart, the old one gone with its legend
    expect(chart_page.locator(".uplot")).to_have_count(1)
    expect(chart_page.locator(".u-legend")).to_have_count(1)
    assert chart_page.evaluate("ComposeUI.charts.drawn.size") == 1
    assert not old_canvas.evaluate("canvas => canvas.isConnected")
    assert _x_range(chart_page) == zoom


@define_view
class _LiveChartMainView(MainView):
    """A solver's residual, a point more at each step, the earlier ones scaled again."""

    chart: ChartView = child(
        ChartView, series=[Series.line("Residual", [0, 1, 2, 3], [8.5, 4.2, 2.1, 1.3])]
    )
    step: ButtonView = child(ButtonView, text="Step")
    taller: ButtonView = child(ButtonView, text="Taller")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.chart.range_selected.connect(
            lambda low, high: setattr(self.step, "text", f"{low:.1f} to {high:.1f}")
        )
        self.step.clicked.connect(self._step)
        self.taller.clicked.connect(lambda: setattr(self.chart, "height", 500))

    def _step(self) -> None:
        (residual,) = self.chart.series
        count = len(residual.x)
        scaled = [2 * y for y in residual.y]
        self.chart.series = [Series.line("Residual", [*residual.x, count], [*scaled, 1.1 / count])]


def test_shift_drag_selects_an_x_range_without_zooming(browser: Browser) -> None:
    app = WebApplication(build_main_view=_LiveChartMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        over = page.locator(".u-over")
        box = over.bounding_box()
        assert box is not None
        shown = _x_range(page)
        points: list[dict[str, list[str]]] = []
        page.on("request", lambda request: points.append(parse_qs(request.post_data or "")))
        x, y = box["x"] + box["width"] / 3, box["y"] + 20
        page.keyboard.down("Shift")
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x + box["width"] / 3, y)
        expect(page.locator(".u-select")).to_be_visible()
        with _posted(page):
            page.mouse.up()
        page.keyboard.up("Shift")
        expect(page.get_by_role("button", name="1.0 to 2.0")).to_be_visible()
        expect(page.locator(".u-select")).to_be_hidden()
        assert _x_range(page) == shown
        # A Shift-click, a drag too short for a range, posts no point either.
        page.keyboard.down("Shift")
        page.mouse.click(x, y)
        page.keyboard.up("Shift")
        with _posted(page):
            page.get_by_role("button", name="Taller").click()
        assert not [form for form in points if "x" in form]


@pytest.mark.parametrize(
    ("bounds", "ticks", "labels"),
    [
        # just under a power of 10, from where uPlot's own ticks never ended
        ((0.0995, 10), [0.1, 0.2, 0.3], ["0.1", "1", "10"]),
        ((0.97, 1000), [1, 2, 3], ["1", "10", "100", "1,000"]),
        # within a decade: even steps, each with its label
        ((2.1, 4), [2.5, 3, 3.5, 4], ["2.5", "3", "3.5", "4"]),
    ],
)
def test_a_log_axis_has_round_ticks_from_any_bound(
    browser: Browser, bounds: tuple[float, float], ticks: list[float], labels: list[str]
) -> None:
    @define_view
    class GainMainView(MainView):
        gain: ChartView = child(
            ChartView,
            title="Gain",
            y=Axis("Gain", scale=Scale.LOG, minimum=bounds[0], maximum=bounds[1]),
            series=[Series.line("Gain", [0, 1, 2], [0.1, 3, 1000])],
        )

    app = WebApplication(build_main_view=GainMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        expect(page.locator(".uplot")).to_have_count(1)
        # uPlot draws the ticks and their labels on its canvas: its `_splits` and `_values`
        shown, texts = page.locator("[data-chart]").evaluate(
            "element => { const axis = ComposeUI.charts.drawn.get(element).axes[1];"
            " return [axis._splits, axis._values.filter(text => text)]; }"
        )
    assert shown[: len(ticks)] == ticks
    assert set(labels) <= set(texts)


@define_view
class _RegionMainView(MainView):
    """A chart of two y axes, one of categories and a heatmap, with the part each shows."""

    load: ChartView = child(
        ChartView,
        title="Load",
        series=[
            Series.line("Force", [0, 5, 10], [0, 10, 20]),
            Series.line("Wear", [0, 5, 10], [0, 1, 2], on_y2=True),
        ],
    )
    orders: ChartView = child(
        ChartView,
        title="Orders",
        categories=["Mon", "Tue", "Wed", "Thu"],
        series=[Series.bars("Orders", [4, 6, 5, 3])],
    )
    stress: HeatmapView = child(
        HeatmapView,
        title="Stress",
        grid=HeatmapGrid([[1, 2, 3], [4, 5, 6]], columns=[1, 2, 3], rows=[10, 20]),
    )
    focus: ButtonView = child(ButtonView, text="Focus")
    shown: LabelView = child(LabelView)
    #: whether the app adds a series at each zoom: the answer then draws the chart again
    redraws: bool = False

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        for chart in (self.load, self.orders, self.stress):
            chart.region_changed.connect(functools.partial(self._show, chart))
        self.focus.clicked.connect(lambda: setattr(self.load, "region", ChartRegion(x=(2, 4))))

    def _show(self, chart: Union[ChartView, HeatmapView]) -> None:
        region = chart.region or ChartRegion()
        x, y = (
            "all" if bounds is None else "{:.0f} to {:.0f}".format(*bounds)
            for bounds in (region.x, region.y)
        )
        self.shown.text = f"{chart.title}: x {x}, y {y}"
        if self.redraws and isinstance(chart, ChartView):
            count = len(chart.series)
            chart.series = [*chart.series, Series.line(f"Step {count}", [0, 10], [0, count])]


@pytest.fixture(scope="module")
def region_base_url() -> Iterator[str]:
    with _serve(WebApplication(build_main_view=_RegionMainView).create_starlette_app()) as url:
        yield url


@pytest.fixture
def region_page(browser: Browser, region_base_url: str) -> Iterator[Page]:
    with browser.new_context(base_url=region_base_url) as context:
        page = context.new_page()
        page.goto("/")
        expect(page.locator(".uplot")).to_have_count(3)
        yield page


def _figure(page: Page, caption: str) -> Locator:
    return page.locator("figure").filter(has=page.get_by_text(caption, exact=True))


def _ranges(figure: Locator) -> dict[str, list[float]]:
    """Get the range that each scale of the chart of `figure` shows, by its key."""
    ranges: dict[str, list[float]] = figure.locator("[data-chart]").evaluate(
        "element => Object.fromEntries(Object.entries("
        "ComposeUI.charts.drawn.get(element).scales).map(([key, s]) => [key, [s.min, s.max]]))"
    )
    return ranges


def _place(figure: Locator, point: tuple[float, float]) -> list[float]:
    """Get where a point of the axes of `figure`'s chart is, from its plot's left and top."""
    place: list[float] = figure.locator("[data-chart]").evaluate(
        "(element, [x, y]) => { const chart = ComposeUI.charts.drawn.get(element);"
        " const place = [chart.valToPos(x, 'x'), chart.valToPos(y, 'y')];"
        " return chart.scales.x.ori === 1 ? place.reverse() : place; }",  # x down the side
        list(point),
    )
    return place


def _drag(figure: Locator, start: tuple[float, float], end: tuple[float, float]) -> None:
    """Drag the mouse across the chart of `figure`, from a point of its axes to another."""
    plot = figure.locator(".u-over")
    plot.scroll_into_view_if_needed()
    box = plot.bounding_box()
    assert box is not None
    (first_x, first_y), (last_x, last_y) = (_place(figure, point) for point in (start, end))
    mouse = figure.page.mouse
    mouse.move(box["x"] + first_x, box["y"] + first_y)
    mouse.down()
    mouse.move(box["x"] + last_x, box["y"] + last_y, steps=5)
    mouse.up()


def test_a_drag_zooms_along_one_axis_or_into_a_rectangle_until_a_double_click(
    region_page: Page,
) -> None:
    load = _figure(region_page, "Load")
    whole = _ranges(load)

    _drag(load, (2, 15), (6, 5))
    expect(region_page.get_by_text("Load: x 2 to 6, y 5 to 15")).to_be_visible()
    shown = _ranges(load)
    assert shown["x"] == pytest.approx([2, 6], abs=0.05)
    # the second y axis is at the same place of the plot
    assert shown["y2"] == pytest.approx([y / 10 for y in shown["y"]], abs=0.02)

    # along y, if not quite flat: the x zoomed into before stays
    _drag(load, (4, 12), (4.04, 8))
    expect(region_page.get_by_text("Load: x 2 to 6, y 8 to 12")).to_be_visible()
    assert _ranges(load)["x"] == shown["x"]
    zoomed = _ranges(load)

    # where the user was, after a reload of the page
    region_page.reload()
    expect(region_page.locator(".uplot")).to_have_count(3)
    assert _ranges(load) == {key: pytest.approx(zoomed[key], abs=0.03) for key in zoomed}

    load.locator(".u-over").dblclick()
    expect(region_page.get_by_text("Load: x all, y all")).to_be_visible()
    assert _ranges(load) == whole


def test_a_chart_of_categories_and_a_heatmap_zoom_too(region_page: Page) -> None:
    orders, stress = _figure(region_page, "Orders"), _figure(region_page, "Stress")

    _drag(orders, (0.8, 3), (2.2, 3))
    expect(region_page.get_by_text("Orders: x 1 to 2, y all")).to_be_visible()
    assert _ranges(orders)["x"] == pytest.approx([0.8, 2.2], abs=0.02)
    orders.locator(".u-over").dblclick()
    expect(region_page.get_by_text("Orders: x all, y all")).to_be_visible()
    assert _ranges(orders)["x"] == [-0.5, 3.5]

    whole = _ranges(stress)
    _drag(stress, (1, 20), (2, 10))
    expect(region_page.get_by_text("Stress: x 1 to 2, y 10 to 20")).to_be_visible()
    stress.locator(".u-over").dblclick()
    expect(region_page.get_by_text("Stress: x all, y all")).to_be_visible()
    assert _ranges(stress) == whole
    _drag(stress, (1, 15), (2, 15))
    expect(region_page.get_by_text("Stress: x 1 to 2, y all")).to_be_visible()
    assert _ranges(stress)["y"] == whole["y"]


def test_the_app_s_region_moves_the_chart_and_its_new_points_keep_it(region_page: Page) -> None:
    load = _figure(region_page, "Load")
    drawn = load.locator("canvas").element_handle()
    with _posted(region_page):
        _drag(load, (6, 10), (8, 10))

    for _ in range(2):  # the same region again, over the user's zoom since
        with _posted(region_page):
            region_page.get_by_role("button", name="Focus").click()
        expect(load.locator(".uplot")).to_have_count(1)
        region_page.wait_for_function(
            "element => ComposeUI.charts.drawn.get(element)?.scales.x.max === 4",
            arg=load.locator("[data-chart]").element_handle(),
        )
        assert _ranges(load)["x"] == [2, 4]
        with _posted(region_page):
            _drag(load, (2.5, 5), (3, 5))

    assert drawn.evaluate("canvas => canvas.isConnected")  # not drawn again


def test_a_zoom_out_while_the_zoom_s_answer_is_on_its_way_is_the_last_word(
    browser: Browser,
) -> None:
    views: list[_RegionMainView] = []

    def build() -> _RegionMainView:
        views.append(_RegionMainView(redraws=True))
        return views[-1]

    app = WebApplication(build_main_view=build).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        held = _hold_next(
            page,
            "**/_composeui/widget/*",
            lambda request: "event=region" in (request.post_data or ""),
        )
        page.goto("/")
        load = _figure(page, "Load")
        expect(load.locator(".uplot")).to_have_count(1)  # drawn after the page loads
        whole = _ranges(load)["x"]
        _drag(load, (2, 10), (6, 10))
        load.locator(".u-over").dblclick()
        assert _ranges(load)["x"] == whole
        _wait_for_held(page, held, 1)

        # drawn again, with the series that the app added at the zoom, then at the zoom out
        (route, answer) = held[0]
        route.fulfill(response=answer)
        expect(load.locator(".u-legend")).to_contain_text("Step 3")

        assert _ranges(load)["x"] == whole
        assert views[-1].load.region is None


@define_view
class _GapsMainView(MainView):
    """Red lines with gaps: many small ones, and wide ones whose x another series fills in."""

    small: ChartView = child(
        ChartView,
        title="Small",
        series=[
            Series.line(
                "Run",
                range(20_000),
                [math.nan if x % 10 == 0 else math.sin(x / 3000) for x in range(20_000)],
                color="#d00000",
            )
        ],
    )
    wide: ChartView = child(
        ChartView,
        title="Wide",
        series=[
            Series.line(
                "Run",
                range(2001),
                [math.nan if 800 < x < 1200 else 1 for x in range(2001)],
                color="#d00000",
            ),
            Series.line("Other", [x + 0.5 for x in range(2000)], [2] * 2000, color="#0000d0"),
        ],
    )
    step: ChartView = child(
        ChartView,
        title="Step",
        series=[
            Series.line(
                "Run", range(21), [1] * 7 + [math.nan] * 6 + [5] * 8, color="#d00000", step=True
            )
        ],
    )
    lone: ChartView = child(
        ChartView,
        title="Lone",
        series=[
            Series.line(
                "Run", range(9), [2, math.nan, 3, 3, math.nan, 5, math.nan, 4, 4], color="#d00000"
            )
        ],
    )


@pytest.fixture(scope="module")
def gaps_base_url() -> Iterator[str]:
    with _serve(WebApplication(build_main_view=_GapsMainView).create_starlette_app()) as url:
        yield url


@pytest.fixture
def gaps_page(browser: Browser, gaps_base_url: str) -> Iterator[Page]:
    with browser.new_context(base_url=gaps_base_url) as context:
        page = context.new_page()
        page.goto("/")
        expect(page.locator(".uplot")).to_have_count(4)
        yield page


def _red_heights(figure: Locator, start: float, end: float) -> list[int]:
    """Get how many red pixels each column of the plot has, between two shares of its width."""
    heights: list[int] = figure.locator("[data-chart]").evaluate(
        """element => {
          const chart = ComposeUI.charts.drawn.get(element);
          const { left, top, width, height } = chart.bbox;
          const { data } = chart.ctx.getImageData(left, top, width, height);
          const heights = Array(width).fill(0);
          for (let at = 0; at < data.length; at += 4) {
            if (data[at] > 150 && data[at + 1] < 120 && data[at + 2] < 120 && data[at + 3] > 60) {
              heights[(at / 4) % width] += 1;
            }
          }
          return heights;
        }"""
    )
    return heights[round(start * len(heights)) : round(end * len(heights))]


def test_a_line_with_many_small_gaps_is_drawn_whole_and_a_wide_gap_stays_empty(
    gaps_page: Page,
) -> None:
    assert min(_red_heights(_figure(gaps_page, "Small"), 0.02, 0.98)) > 0
    wide = _figure(gaps_page, "Wide")
    assert min(_red_heights(wide, 0.02, 0.38)) > 0
    assert max(_red_heights(wide, 0.42, 0.58)) == 0
    assert min(_red_heights(wide, 0.62, 0.98)) > 0


def test_a_step_line_does_not_rise_across_a_gap(gaps_page: Page) -> None:
    step = _figure(gaps_page, "Step")
    # of the x from 0 to 20: 1 up to the gap, at 7, nothing up to 13, then 5
    assert max(_red_heights(step, 0.37, 0.63)) == 0
    assert 0 < max(_red_heights(step, 0.63, 0.98)) <= 4


def test_a_point_alone_between_two_gaps_shows_as_a_dot_in_the_page_and_its_image(
    gaps_page: Page, monkeypatch: pytest.MonkeyPatch
) -> None:
    lone = _figure(gaps_page, "Lone")
    # of the x from 0 to 8: the point at 5, and nothing around it; half the dot of the one at 0
    assert max(_red_heights(lone, 0.61, 0.64)) > 4
    assert max(_red_heights(lone, 0.4, 0.6) + _red_heights(lone, 0.65, 0.85)) == 0
    assert max(_red_heights(lone, 0, 0.01)) > 4
    # at the top of its curve, a long line whose small gaps don't show is no thicker for them
    assert max(_red_heights(_figure(gaps_page, "Small"), 0.23, 0.24)) <= 4

    monkeypatch.setattr(chartimage, "is_available", lambda: False)  # the page draws the image
    gaps_page.reload()
    expect(gaps_page.locator(".uplot")).to_have_count(4)
    with gaps_page.expect_download() as download_info:
        lone.get_by_role("button", name="Save Image (PNG)").click()
    reds = gaps_page.evaluate(
        """async (bytes) => {
          const image = await createImageBitmap(new Blob([new Uint8Array(bytes)]));
          const context = new OffscreenCanvas(image.width, image.height).getContext("2d");
          context.drawImage(image, 0, 0);
          const { data } = context.getImageData(0, 0, image.width, image.height / 4);
          return data.filter(
            (red, at) => at % 4 === 0 && red > 150 && data[at + 1] < 120 && data[at + 2] < 120
          ).length;
        }""",
        list(Path(download_info.value.path()).read_bytes()),
    )
    assert reds > 40  # the point at 5, over the others, which are at 4 or less


@define_view
class _ToolbarMainView(MainView):
    """Charts of each kind of axis, and what the app hears of the first one."""

    load: ChartView = child(
        ChartView,
        title="Load",
        series=[
            Series.line("Force", [0, 5, 10], [0, 10, 20]),
            Series.line("Wear", [0, 5, 10], [0, 1, 2], on_y2=True),
        ],
    )
    decay: ChartView = child(
        ChartView,
        title="Decay",
        x=Axis("Frequency", scale=Scale.LOG),
        y=Axis("Gain", scale=Scale.LOG),
        series=[Series.line("Gain", [1, 10, 1000], [100, 10, 1])],
    )
    orders: ChartView = child(
        ChartView,
        title="Orders",
        categories=["Mon", "Tue", "Wed", "Thu"],
        horizontal=True,
        series=[Series.bars("Orders", [4, 6, 5, 3])],
    )
    stress: HeatmapView = child(
        HeatmapView,
        title="Stress",
        grid=HeatmapGrid([[1, 2, 3], [4, 5, 6]], columns=[1, 2, 3], rows=["Top", "Bottom"]),
    )
    redraw: ButtonView = child(ButtonView, text="Redraw")
    disable: ButtonView = child(ButtonView, text="Disable")
    heard: LabelView = child(LabelView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.load.clicked.connect(lambda x, y: self._hear(f"click at {x:.0f}, {y:.0f}"))
        self.load.range_selected.connect(lambda x, y: self._hear(f"range {x:.0f} to {y:.0f}"))
        self.load.region_changed.connect(lambda: self._hear("region"))
        self.redraw.clicked.connect(
            lambda: setattr(
                self.load, "series", [*self.load.series, Series.line("Limit", [0, 10], [20, 20])]
            )
        )
        self.disable.clicked.connect(lambda: setattr(self.load, "is_enabled", False))

    def _hear(self, text: str) -> None:
        self.heard.text = f"{self.heard.text}{text}; "


@pytest.fixture(scope="module")
def toolbar_base_url() -> Iterator[str]:
    with _serve(WebApplication(build_main_view=_ToolbarMainView).create_starlette_app()) as url:
        yield url


@pytest.fixture
def toolbar_page(browser: Browser, toolbar_base_url: str) -> Iterator[Page]:
    with browser.new_context(base_url=toolbar_base_url) as context:
        page = context.new_page()
        page.goto("/")
        expect(page.locator(".uplot")).to_have_count(4)
        yield page


def _tool(figure: Locator, name: str) -> Locator:
    return figure.get_by_role("button", name=name, exact=True)


def test_the_toolbar_changes_what_a_drag_does_and_shows_all_the_data_again(
    toolbar_page: Page,
) -> None:
    load = _figure(toolbar_page, "Load")
    whole = _ranges(load)
    expect(_tool(load, "Zoom")).to_have_attribute("aria-pressed", "true")
    expect(_tool(load, "Reset View")).to_be_disabled()

    with _posted(toolbar_page):
        _tool(load, "Pan").click()
    expect(_tool(load, "Pan")).to_have_attribute("aria-pressed", "true")
    expect(_tool(load, "Zoom")).to_have_attribute("aria-pressed", "false")
    expect(_tool(load, "Pan")).to_be_focused()  # in the figure that the answer drew

    _drag(load, (5, 10), (3, 6))
    expect(toolbar_page.get_by_text("region;", exact=True)).to_be_visible()  # once
    moved = _ranges(load)
    assert moved["x"] == pytest.approx([bound + 2 for bound in whole["x"]], abs=0.05)
    assert moved["y"] == pytest.approx([bound + 4 for bound in whole["y"]], abs=0.2)
    assert moved["y2"] == pytest.approx([bound + 0.4 for bound in whole["y2"]], abs=0.02)

    _tool(load, "Reset View").click()
    assert _ranges(load) == whole
    expect(_tool(load, "Reset View")).to_be_disabled()
    expect(toolbar_page.get_by_text("region; region;", exact=True)).to_be_visible()

    with _posted(toolbar_page):
        _tool(load, "Zoom").click()
    _drag(load, (2, 10), (6, 10))
    assert _ranges(load)["x"] == pytest.approx([2, 6], abs=0.05)
    expect(_tool(load, "Reset View")).to_be_enabled()


@pytest.mark.parametrize(
    ("title", "start", "end"),
    [("Decay", (10, 10), (100, 30)), ("Orders", (1, 4), (2, 2)), ("Stress", (2, 1), (1.5, 0))],
)
def test_a_moved_chart_keeps_the_point_pressed_under_the_mouse(
    toolbar_page: Page, title: str, start: tuple[float, float], end: tuple[float, float]
) -> None:
    figure = _figure(toolbar_page, title)
    released = _place(figure, end)
    with _posted(toolbar_page):
        _tool(figure, "Pan").click()

    _drag(figure, start, end)

    assert _place(figure, start) == pytest.approx(released, abs=1.5)


@pytest.mark.parametrize("mode", ["Zoom", "Pan"])
def test_a_click_and_a_drag_with_shift_do_the_same_in_each_mode(
    toolbar_page: Page, mode: str
) -> None:
    load = _figure(toolbar_page, "Load")
    whole = _ranges(load)
    with _posted(toolbar_page):
        _tool(load, mode).click()

    _drag(load, (5, 10), (5, 10))
    expect(toolbar_page.get_by_text("click at 5, 10;", exact=True)).to_be_visible()

    toolbar_page.keyboard.down("Shift")
    _drag(load, (2, 10), (6, 10))
    toolbar_page.keyboard.up("Shift")
    expect(toolbar_page.get_by_text("click at 5, 10; range 2 to 6;", exact=True)).to_be_visible()
    assert _ranges(load) == whole


def test_a_chart_drawn_again_under_a_drag_goes_back_to_the_part_that_the_app_knows(
    toolbar_page: Page,
) -> None:
    load = _figure(toolbar_page, "Load")
    whole = _ranges(load)
    with _posted(toolbar_page):
        _tool(load, "Pan").click()
    box = load.locator(".u-over").bounding_box()
    assert box is not None
    toolbar_page.mouse.move(box["x"] + 200, box["y"] + 100)
    toolbar_page.mouse.down()
    toolbar_page.mouse.move(box["x"] + 100, box["y"] + 100)
    expect(_tool(load, "Reset View")).to_be_enabled()  # moved

    toolbar_page.get_by_role("button", name="Redraw").press("Enter")

    expect(load.locator(".u-legend")).to_contain_text("Limit")
    assert _ranges(load)["x"] == whole["x"]
    expect(_tool(load, "Reset View")).to_be_disabled()


def test_a_disabled_chart_takes_no_gesture(toolbar_page: Page) -> None:
    load = _figure(toolbar_page, "Load")
    with _posted(toolbar_page):
        _drag(load, (2, 10), (6, 10))
    zoomed = _ranges(load)
    with _posted(toolbar_page):
        toolbar_page.get_by_role("button", name="Disable").click()
    for name in ("Zoom", "Pan", "Reset View"):
        expect(_tool(load, name)).to_be_disabled()
    posts: list[str | None] = []
    toolbar_page.on("request", lambda request: posts.append(request.post_data))

    _drag(load, (3, 10), (5, 10))
    load.locator(".u-over").dblclick()

    assert _ranges(load) == zoomed
    assert posts == []  # nor a click


def _chart_state(page: Page) -> dict[str, Any]:
    """Get the page's one chart: its points, its x and y ranges, and if its series shows."""
    state: dict[str, Any] = page.evaluate(
        "(() => { const [chart] = ComposeUI.charts.drawn.values(); return {"
        " count: chart.data[0].length, x: [chart.scales.x.min, chart.scales.x.max],"
        " y: [chart.scales.y.min, chart.scales.y.max], shown: chart.series[1].show }; })()"
    )
    return state


def _wait_for_points(page: Page, count: int) -> None:
    """Wait until the page's one chart is drawn with `count` points."""
    page.wait_for_function(
        "count => { const [chart] = ComposeUI.charts ? ComposeUI.charts.drawn.values() : [];"
        " return chart && chart.data[0].length === count; }",
        arg=count,
    )


def test_a_chart_whose_points_change_takes_them_in_place(browser: Browser) -> None:
    app = WebApplication(build_main_view=_LiveChartMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        canvas = page.locator("figure canvas")
        expect(canvas).to_have_count(1)
        drawn = canvas.element_handle()
        step = page.get_by_role("button", name="Step")

        # all the points shown: the new one too
        with _posted(page):
            step.click()
        _wait_for_points(page, 5)
        shown = _chart_state(page)
        assert (shown["count"], shown["x"], shown["shown"]) == (5, [0, 4], True)

        # zoomed in by a drag: kept, the y range fitted to the points in it
        plot = page.locator(".u-over").bounding_box()
        assert plot is not None
        middle = plot["y"] + plot["height"] / 2
        page.mouse.move(plot["x"] + plot["width"] * 0.2, middle)
        page.mouse.down()
        page.mouse.move(plot["x"] + plot["width"] * 0.6, middle, steps=5)
        page.mouse.up()
        zoomed = _chart_state(page)["x"]
        assert zoomed != [0, 4]
        top = _chart_state(page)["y"][1]
        with _posted(page):
            step.click()
        _wait_for_points(page, 6)
        shown = _chart_state(page)
        # the step doubled the points in the zoom: 8.4 at x = 1, now 16.8
        assert top < 16.8
        assert (shown["x"], shown["y"][1] >= 16.8) == (zoomed, True)

        # the series hidden from the legend: kept hidden
        page.locator(".u-legend .u-series").filter(has_text="Residual").click()
        with _posted(page):
            step.click()
        _wait_for_points(page, 7)
        shown = _chart_state(page)
        assert (shown["x"], shown["shown"]) == (zoomed, False)
        # the same canvas, moved into the new element, its legend after it
        assert drawn.evaluate("canvas => canvas.isConnected")
        expect(page.locator(".uplot")).to_have_count(1)
        expect(page.locator(".u-legend")).to_have_count(1)
        assert page.locator("[data-chart] + .u-legend").count() == 1

        # a new height alone: the same canvas, as tall as its element
        with _posted(page):
            page.get_by_role("button", name="Taller").click()
        page.wait_for_function(
            "() => { const [chart] = ComposeUI.charts.drawn.values();"
            " return chart.height === 500; }"
        )
        assert drawn.evaluate("canvas => canvas.isConnected")


@define_view
class _GrowingChartMainView(MainView):
    """A sensor's curve, whose window moves, and a study's, whose gaps are filled."""

    chart: ChartView = child(
        ChartView,
        title="Load",
        series=[
            Series.line("Sensor", range(8), [float(x) for x in range(8)]),
            Series.line("Study", range(8), [math.nan] * 8),
        ],
    )
    add: ButtonView = child(ButtonView, text="Add")
    move: ButtonView = child(ButtonView, text="Move")
    fill: ButtonView = child(ButtonView, text="Fill")
    rename: ButtonView = child(ButtonView, text="Rename")
    other: ButtonView = child(ButtonView, text="Other")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.other.clicked.connect(lambda: setattr(self.other, "text", "Other shown"))
        self.add.clicked.connect(self._add)
        self.move.clicked.connect(self._move)
        self.fill.clicked.connect(self._fill)
        self.rename.clicked.connect(lambda: setattr(self.chart, "title", "Load 2"))

    def _show(self, x: list[float], sensor: list[float], study: list[float]) -> None:
        self.chart.series = [Series.line("Sensor", x, sensor), Series.line("Study", x, study)]

    def _add(self) -> None:
        sensor, study = self.chart.series
        last = sensor.x[-1] + 1
        self._show([*sensor.x, last], [*sensor.y, last], [*study.y, math.nan])

    def _move(self) -> None:
        self._add()
        sensor, study = self.chart.series
        self._show(sensor.x[1:], sensor.y[1:], study.y[1:])

    def _fill(self) -> None:
        sensor, study = self.chart.series
        self._show([*sensor.x], [*sensor.y], [*study.y[:3], 4.7, *study.y[4:]])


def _wait_for_columns(page: Page, x: list[float], study: list[float | None]) -> None:
    """Wait until the page's one chart draws a sensor's curve, y = x, and a study's values."""
    page.wait_for_function(
        "columns => { const [chart] = ComposeUI.charts ? ComposeUI.charts.drawn.values() : [];"
        " return chart && JSON.stringify(chart.data) === columns; }",
        arg=json.dumps([x, x, study], separators=(",", ":")),
    )


def _is_gone(element: ElementHandle) -> None:
    assert not element.evaluate("element => element.isConnected")


def _click_step(page: Page, name: str) -> None:
    with _posted(page):
        page.get_by_role("button", name=name, exact=True).click()


def test_a_chart_draws_the_points_that_each_answer_changes(browser: Browser) -> None:
    app = WebApplication(build_main_view=_GrowingChartMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        posts: list[str] = []
        page.on("request", lambda request: posts.append(request.post_data or ""))
        page.goto("/")
        canvas = page.locator("figure canvas")
        expect(canvas).to_have_count(1)
        drawn = canvas.element_handle()
        _click_step(page, "Add")
        _click_step(page, "Add")
        _wait_for_columns(page, [*range(10)], [None] * 10)
        _click_step(page, "Move")
        _wait_for_columns(page, [*range(1, 11)], [None] * 10)
        _click_step(page, "Fill")
        study = [None, None, None, 4.7, None, None, None, None, None, None]
        _wait_for_columns(page, [*range(1, 11)], study)
        # the legend's value has decimals from now on
        plot = page.locator(".u-over").bounding_box()
        assert plot is not None
        page.mouse.move(plot["x"] + plot["width"] * 3 / 9, plot["y"] + plot["height"] / 2)
        expect(page.locator(".u-legend .u-series").nth(2)).to_contain_text("4.700")
        assert drawn.evaluate("canvas => canvas.isConnected")
        # a figure without its points, then the theme: drawn again from those that the page has
        _click_step(page, "Rename")
        expect(page.get_by_text("Load 2", exact=True)).to_be_visible()
        _wait_for_columns(page, [*range(1, 11)], study)
        drawn = canvas.element_handle()
        page.emulate_media(color_scheme="dark")
        page.wait_for_function("canvas => !canvas.isConnected", arg=drawn)
        _wait_for_columns(page, [*range(1, 11)], study)
        _click_step(page, "Add")
        _wait_for_columns(page, [*range(1, 12)], [*study, None])
        # the page had each change's start: it asked for no points
        assert not any("event=points" in post for post in posts)


def test_a_chart_draws_the_points_that_changed_before_its_script_came(browser: Browser) -> None:
    app = WebApplication(build_main_view=_GrowingChartMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        held: list[Route] = []

        def hold(route: Route) -> None:
            held.append(route)

        page.route("**/charts*.js*", hold)
        posts: list[str] = []
        page.on("request", lambda request: posts.append(request.post_data or ""))
        with page.expect_request("**/charts*.js*"):
            page.goto("/", wait_until="commit")
        for step in ("Add", "Add", "Fill"):
            _click_step(page, step)
        held[0].continue_()
        _wait_for_columns(page, [*range(10)], [None, None, None, 4.7, *[None] * 6])
        assert not any("event=points" in post for post in posts)


def test_a_chart_takes_once_the_points_of_an_answer_shown_early_then_at_its_turn(
    browser: Browser,
) -> None:
    def build_view() -> _GrowingChartMainView:
        view = _GrowingChartMainView()
        view.chart.show_toolbar = False  # an answer with its fields never shows early
        view.rename.clicked.connect(view.add.clicked.emit)  # the figure, with a point more
        return view

    app = WebApplication(build_main_view=build_view).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        _open_counted(page)
        _wait_for_columns(page, [*range(8)], [None] * 8)
        _click_step(page, "Add")
        _wait_for_columns(page, [*range(9)], [None] * 9)
        posts: list[str] = []
        page.on("request", lambda request: posts.append(request.post_data or ""))
        held = _hold_the_first(page)
        page.get_by_role("button", name="Other").click()
        _wait_for_held(page, held, 1)
        page.get_by_role("button", name="Rename").click()
        _wait_for_columns(page, [*range(10)], [None] * 10)
        _let_go(page, held)
        expect(page.get_by_role("button", name="Other shown")).to_be_visible()
        _click_step(page, "Add")
        _wait_for_columns(page, [*range(11)], [None] * 11)
        assert not any("event=points" in post for post in posts)


def test_new_points_of_a_chart_wait_for_the_answer_that_brings_those_before(
    browser: Browser,
) -> None:
    def build_view() -> _GrowingChartMainView:
        view = _GrowingChartMainView()
        view.chart.show_toolbar = False  # an answer with its fields never shows early
        view.rename.clicked.connect(view.add.clicked.emit)  # the figure, with a point more
        return view

    app = WebApplication(build_main_view=build_view).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        _open_counted(page)
        _wait_for_columns(page, [*range(8)], [None] * 8)
        _click_step(page, "Add")
        _wait_for_columns(page, [*range(9)], [None] * 9)
        posts: list[str] = []
        page.on("request", lambda request: posts.append(request.post_data or ""))
        held = _hold_the_first(page)
        page.get_by_role("button", name="Add", exact=True).click()
        _wait_for_held(page, held, 1)
        with _received(page):
            page.get_by_role("button", name="Rename").click()
        _let_go(page, held)
        _wait_for_columns(page, [*range(11)], [None] * 11)
        assert not any("event=points" in post for post in posts)


def test_a_chart_asks_for_the_points_that_another_tab_got_although_they_go_on_changing(
    browser: Browser,
) -> None:
    app = WebApplication(build_main_view=_GrowingChartMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page, other = context.new_page(), context.new_page()
        other.clock.install()
        for tab in (page, other):
            tab.goto("/")
            _wait_for_columns(tab, [*range(8)], [None] * 8)
        _click_step(page, "Add")
        _click_step(page, "Fill")
        other.bring_to_front()
        _pause_clock(other)
        points = other.locator("[data-chart-points]")

        def add() -> None:
            shown = points.get_attribute("data-number") or ""
            other.get_by_role("button", name="Add", exact=True).click()
            expect(points).not_to_have_attribute("data-number", shown)
            # the last points that it can draw, until it gets all of them
            assert _chart_state(other)["count"] == 8

        add()
        # drawn again in another theme meanwhile: still the last points
        canvas = other.locator("figure canvas")
        drawn = canvas.element_handle()
        assert drawn is not None
        other.emulate_media(color_scheme="dark")
        _eventually(lambda: _is_gone(drawn))
        assert _chart_state(other)["count"] == 8
        other.clock.run_for(600)
        add()  # less than the wait since the first one
        with other.expect_request(lambda request: "event=points" in (request.post_data or "")):
            other.clock.run_for(600)
        other.clock.resume()
        _wait_for_columns(other, [*range(11)], [None, None, None, 4.7, *[None] * 7])


@define_view
class _TwoSensorsMainView(MainView):
    """Two sensors that measure in turn, each at its own times."""

    chart: ChartView = child(
        ChartView,
        series=[Series.line("Even", [0, 2], [0, 2]), Series.line("Odd", [1, 3], [1, 3])],
    )
    add: ButtonView = child(ButtonView, text="Add")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.add.clicked.connect(self._add)

    def _add(self) -> None:
        self.chart.series = [
            Series.line(line.name, [*line.x, line.x[-1] + 2], [*line.y, line.x[-1] + 2])
            for line in self.chart.series
        ]


def test_a_chart_adds_the_points_of_each_series_at_its_own_x(browser: Browser) -> None:
    app = WebApplication(build_main_view=_TwoSensorsMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        for count in (4, 6, 8):
            _wait_for_points(page, count)
            drawn = page.evaluate(
                "(() => { const [chart] = ComposeUI.charts.drawn.values();"
                " return JSON.stringify(chart.data); })()"
            )
            even = [x if x % 2 == 0 else None for x in range(count)]
            odd = [x if x % 2 == 1 else None for x in range(count)]
            assert json.loads(drawn) == [[*range(count)], even, odd]
            _click_step(page, "Add")


@define_view
class _FilteredHistogramMainView(MainView):
    """A histogram whose bars change height at each step."""

    chart: ChartView = child(
        ChartView, series=[Series.histogram("Runs", [0, 10, 20, 40], [6, 9, 4])]
    )
    step: ButtonView = child(ButtonView, text="Step")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.step.clicked.connect(self._step)

    def _step(self) -> None:
        (runs,) = self.chart.series
        heights = [6, 2, 12] if list(runs.y) == [6, 9, 4] else [6, 30, 12]
        self.chart.series = [Series.histogram("Runs", [0, 10, 20, 40], heights)]


def test_a_histogram_whose_heights_change_takes_them_in_place(browser: Browser) -> None:
    app = WebApplication(build_main_view=_FilteredHistogramMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        canvas = page.locator("figure canvas")
        expect(canvas).to_have_count(1)
        drawn = canvas.element_handle()

        def step(heights: list[int]) -> None:
            with _posted(page):
                page.get_by_role("button", name="Step").click()
            page.wait_for_function(
                "heights => { const [chart] = ComposeUI.charts.drawn.values();"
                " return chart && chart.data[1].join() === heights.join(); }",
                arg=heights,
            )

        def is_filled(x: float, y: float) -> bool:
            """Whether the plot has the color of a bar at a point (off the grid's lines)."""
            filled: bool = page.evaluate(
                "([x, y]) => { const [chart] = ComposeUI.charts.drawn.values();"
                " const at = value => chart.ctx.getImageData("
                "   Math.round(chart.valToPos(x, 'x', true)),"
                "   Math.round(chart.valToPos(value, 'y', true)), 1, 1).data.join();"
                " return at(y) === at(0.7); }",
                [x, y],
            )
            return filled

        assert (is_filled(13, 7.3), is_filled(33, 7.3)) == (True, False)
        step([6, 2, 12])
        assert (is_filled(13, 7.3), is_filled(33, 7.3)) == (False, True)

        # zoomed past the start of the bin that grows: the y range follows its top
        plot = page.locator(".u-over").bounding_box()
        assert plot is not None
        middle = plot["y"] + plot["height"] / 2
        page.mouse.move(plot["x"] + plot["width"] * 0.4, middle)
        page.mouse.down()
        page.mouse.move(plot["x"] + plot["width"] * 0.85, middle, steps=5)
        page.mouse.up()
        zoomed = _chart_state(page)
        assert 10 < zoomed["x"][0] < 18
        assert 12 <= zoomed["y"][1] < 30
        step([6, 30, 12])
        shown = _chart_state(page)
        assert (shown["x"], shown["y"][1] >= 30) == (zoomed["x"], True)
        assert (is_filled(18, 27.3), is_filled(18, 31.5)) == (True, False)

        assert drawn.evaluate("canvas => canvas.isConnected")
        expect(page.locator(".uplot")).to_have_count(1)


@define_view
class _OverlaidHistogramsMainView(MainView):
    """A histogram much lower than the one that it overlays."""

    chart: ChartView = child(
        ChartView,
        series=[
            Series.histogram("All", [0, 10, 20], [100, 80]),
            Series.histogram("Failed", [0, 10, 20], [9, 4]),
        ],
    )


def test_the_y_axis_fits_the_histograms_that_the_legend_leaves_shown(browser: Browser) -> None:
    app = WebApplication(build_main_view=_OverlaidHistogramsMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        expect(page.locator("figure canvas")).to_have_count(1)
        assert _chart_state(page)["y"][1] >= 100

        with _posted(page):
            page.locator(".u-legend .u-series").filter(has_text="All").click()

        assert 9 <= _chart_state(page)["y"][1] < 20


@define_view
class _HighLoopMainView(MainView):
    """A line that turns back, much higher than the dots beside it."""

    chart: ChartView = child(
        ChartView,
        series=[
            Series.line("Loop", [0, 2, 1], [100, 80, 90]),
            Series.scatter("Run", [0, 1, 2], [9, 4, 6]),
        ],
    )


def test_the_y_axis_leaves_out_a_hidden_loop_before_the_server_answers(
    browser: Browser,
) -> None:
    app = WebApplication(build_main_view=_HighLoopMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        expect(page.locator("figure canvas")).to_have_count(1)
        assert _chart_state(page)["y"][1] >= 100
        held: list[Route] = []

        def hold(route: Route) -> None:
            held.append(route)

        page.route("**/_composeui/widget/**", hold)

        page.locator(".u-legend .u-series").filter(has_text="Loop").click()

        assert 9 <= _chart_state(page)["y"][1] < 20
        _wait_requested(page, lambda: len(held) == 1)
        with _posted(page):
            held[0].continue_()


@define_view
class _RepeatedXMainView(MainView):
    """Charts whose points share an x, which one of them gets while it is shown."""

    loads: ChartView = child(
        ChartView,
        title="Loads",
        series=[
            Series.scatter("Tested", [1, 1, 1, 2], [1, 2, 3, 2]),
            Series.scatter("Computed", [1.5], [2]),
        ],
    )
    wear: ChartView = child(
        ChartView, title="Wear", series=[Series.scatter("Worn", [1, 2, 2, 2, 2], [5, 1, 2, 3, 9])]
    )
    valve: ChartView = child(
        ChartView,
        title="Valve",
        series=[
            Series.line("Opening", [0, 1, 1, 2], [0, 0, 1, 1]),
            Series.line("Command", [0, 0, 1, 2], [5, 4, 3, 3], step=True),
            Series.scatter("Measured", [0.5], [0.5]),
        ],
    )
    live: ChartView = child(
        ChartView,
        title="Live",
        series=[Series.scatter("Run", [1, 2], [1, 2]), Series.scatter("Limit", [1.5], [2])],
    )
    stock: ChartView = child(
        ChartView,
        title="Stock",
        series=[
            Series.bars("Kept", [1, 5, 2], x=[1, 1, 2]),
            Series.bars("Sold", [3, 3, 4], x=[1, 2, 2]),
        ],
        bar_mode=BarMode.STACKED,
        horizontal=True,
    )
    levels: ChartView = child(
        ChartView,
        title="Levels",
        series=[
            Series.bars("Level", [200, 300, 100], x=[1, 1, 2]),
            Series.bars("Limit", [100], x=[3]),
        ],
        y=Axis(scale=Scale.LOG),
    )
    counts: ChartView = child(
        ChartView,
        title="Counts",
        series=[
            Series.histogram("Count", [0, 1, 2, 3], [100, 200, 300]),
            Series.scatter("Mark", [3, 3], [150, 250]),
        ],
        y=Axis(scale=Scale.LOG),
    )
    more: ButtonView = child(ButtonView, text="More")
    shown: LabelView = child(LabelView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.more.clicked.connect(self._add_points)
        self.live.region_changed.connect(self._tell_region)
        self.live.range_selected.connect(
            lambda _low, high: setattr(self.shown, "text", f"selected to {high!r}")
        )

    def _add_points(self) -> None:
        self.live.series = [
            Series.scatter("Run", [1, 1, 1, 2, 2, 2], [1, 2, 3, 2, 5, 6]),
            Series.scatter("Limit", [1.5], [2]),
        ]

    def _tell_region(self) -> None:
        region = self.live.region
        self.shown.text = f"to {region.x[1]!r}" if region is not None and region.x else ""


#: a circle of 60 points, from its right side up, closed
_CIRCLE = [
    [function(math.tau * index / 59) for index in range(60)] for function in (math.cos, math.sin)
]


#: a step line's values: 3 held up to a gap, and 4 up to the one that ends the line
_HELD = [2, 3, math.nan, 4, math.nan, math.nan]


@define_view
class _HeldStepsMainView(MainView):
    """Charts of step lines with gaps, whose values are held up to them."""

    linear: ChartView = child(
        ChartView,
        title="Linear",
        series=[
            Series.line(
                "Run",
                range(1, 9),
                [1, 3, math.nan, 2, 4, 2, math.nan, math.nan],
                step=True,
                fill=True,
            ),
            # its x are rows of the chart where the other line has no point
            Series.scatter("Check", [2.5, 6.5, 9], [5, 5, 5]),
        ],
    )
    logs: ChartView = child(
        ChartView,
        title="Logs",
        series=[
            Series.line(
                "Run", range(1, 6), [0.01, 0.1, math.nan, 0.05, math.nan], step=True, fill=True
            )
        ],
        y=Axis(scale=Scale.LOG),
    )
    lone: ChartView = child(
        ChartView,
        title="Lone",
        series=[
            Series.line("Run", range(5), [math.nan, 2, math.nan, math.nan, 1], step=True),
            # the first gap is less than a pixel after its point
            Series.line("Short", [1, 1.0001, 2, 3, 4], [3, math.nan, math.nan, 4, 4], step=True),
        ],
    )
    slanted: ChartView = child(
        ChartView, title="Slanted", series=[Series.line("Run", range(1, 7), _HELD, fill=True)]
    )
    # a gap less than a pixel wide, after a value held for long: the line crosses it
    crossed: ChartView = child(
        ChartView,
        title="Crossed",
        series=[
            Series.line("Run", [0, 2, 2.0001], [1, math.nan, 3], step=True),
            Series.scatter("Check", [4], [1]),
        ],
    )
    # zoomed before a gap, which is out of the x shown
    edge: ChartView = child(
        ChartView,
        title="Edge",
        series=[Series.line("Run", range(1, 7), [2, 2, 2, math.nan, 2, 2], fill=True)],
        region=ChartRegion(x=(2.5, 2.501)),
    )
    # zoomed where a value is held: its point is out of the x shown, whose rows are gaps
    middle: ChartView = child(
        ChartView,
        title="Middle",
        series=[Series.line("Run", range(1, 7), _HELD, step=True)],
        region=ChartRegion(x=(2.9, 3.2)),
    )
    end: ChartView = child(
        ChartView,
        title="End",
        series=[Series.line("Run", range(1, 7), _HELD, step=True)],
        region=ChartRegion(x=(4.9, 5.1)),
    )
    back: ChartView = child(
        ChartView,
        title="Back",
        series=[Series.line("Run", range(6, 0, -1), _HELD, step=True)],
        region=ChartRegion(x=(3.8, 4.1)),
    )
    deep: ChartView = child(
        ChartView,
        title="Deep",
        series=[Series.line("Run", range(1, 7), _HELD, step=True)],
        region=ChartRegion(x=(4.5, 4.50000003)),
    )
    deep_area: ChartView = child(
        ChartView,
        title="Deep Area",
        series=[Series.line("Run", range(1, 7), _HELD, step=True, fill=True)],
        region=ChartRegion(x=(4.5, 4.50000003)),
    )


def _dashed(title: str, x: list[float], y: list[float], shown: tuple[float, float]) -> Any:
    """Get a chart of a dashed line, zoomed on a part of it."""
    line = Series.line("Run", x, y, step=True, style=LineStyle.DASHED)
    return child(ChartView, title=title, series=[line], region=ChartRegion(x=shown))


@define_view
class _DashesMainView(MainView):
    """Charts of dashed lines, zoomed a hundred times, and a hundred thousand."""

    corner: ChartView = _dashed("Corner", [1, 2, 3], [1, 2, 2], (1.995, 2.005))
    # the first dash shown starts before the corner, which is just out of the plot
    moved: ChartView = _dashed("Moved", [1, 2, 3], [1, 2, 2], (2.0001, 2.0101))
    # its last value, held up to a gap
    deep: ChartView = _dashed("Deep", [1, 2, 3], [1, 2, math.nan], (2.5, 2.50001))
    back_corner: ChartView = _dashed("Back Corner", [3, 2, 1], [1, 2, 2], (1.995, 2.005))
    back_moved: ChartView = _dashed("Back Moved", [3, 2, 1], [1, 2, 2], (1.9899, 1.9999))
    back_deep: ChartView = _dashed("Back Deep", [3, 2, 1], [1, 2, 2], (1.5, 1.50001))
    # not in steps: zoomed along the x, then along the y
    slope: ChartView = child(
        ChartView,
        title="Slope",
        series=[Series.line("Run", [1, 2], [1, 2], style=LineStyle.DASHED)],
        region=ChartRegion(x=(1.5, 1.50001)),
    )
    steep: ChartView = child(
        ChartView,
        title="Steep",
        series=[Series.line("Run", [1, 2], [1, 2], style=LineStyle.DASHED)],
        region=ChartRegion(y=(1.5, 1.500001)),
    )
    whole: ChartView = child(
        ChartView,
        title="Whole",
        series=[
            Series.line(
                "Run", range(6), [1, 3, math.nan, 2, 5, 4], style=LineStyle.DASHED, fill=True
            )
        ],
    )
    # several points in each column of pixels, some of them gaps
    dense: ChartView = child(
        ChartView,
        title="Dense",
        series=[
            Series.line(
                "Run",
                range(4000),
                [math.nan if index % 97 < 9 else index * 7919 % 101 for index in range(4000)],
                style=LineStyle.DASHED,
            )
        ],
    )
    # few points beside those of another series: too few to merge
    beside: ChartView = child(
        ChartView,
        title="Beside",
        series=[
            Series.line(
                "Run", range(2000), [index * 7919 % 101 for index in range(2000)], fill=True
            ),
            Series.line("Next", range(2000, 5000), [50] * 3000),
        ],
    )
    # enough points to merge, from the middle of a column of the points before them
    after: ChartView = child(
        ChartView,
        title="After",
        series=[
            Series.line(
                "Run",
                range(1003, 5002),
                [index * 7919 % 101 for index in range(3999)],
                style=LineStyle.DASHED,
            ),
            Series.line("Before", range(1003), [50] * 1003),
        ],
    )


@define_view
class _LoopsMainView(MainView):
    """Charts of lines that go back along the x, one of which gets points while it is shown."""

    circle: ChartView = child(ChartView, title="Circle", series=[Series.line("Path", *_CIRCLE)])
    broken: ChartView = child(
        ChartView,
        title="Broken",
        # a gap in one side of a loop, and a point alone in its middle
        series=[
            Series.line(
                "Path",
                [0, 1, 1.5, 2, 1, 0, 1, 1, math.nan],
                [1, 2, math.nan, 1, 0, 1, math.nan, 1, 3],
            )
        ],
    )
    area: ChartView = child(
        ChartView,
        title="Area",
        series=[
            Series.line("Path", _CIRCLE[0], [2 + y / 2 for y in _CIRCLE[1]], fill=True),
            Series.scatter("Origin", [1.5], [0]),
        ],
    )
    steps: ChartView = child(
        ChartView,
        title="Steps",
        series=[Series.line("Path", [4, 3, 2, 1], [1, 3, math.nan, 2], step=True, fill=True)],
    )
    logs: ChartView = child(
        ChartView,
        title="Logs",
        series=[Series.line("Path", [1, 10, 100, 10, 1], [10, 100, 10, 1, 10], fill=True)],
        x=Axis(scale=Scale.LOG),
        y=Axis(scale=Scale.LOG),
    )
    live: ChartView = child(
        ChartView,
        title="Live",
        series=[Series.line("Path", [0, 4, 4], [0, 0, 4]), Series.scatter("Start", [0], [0])],
    )
    steep: ChartView = child(
        ChartView,
        title="Steep",
        series=[Series.line("Path", [0, 0, 4, 4, 0], [8, 0, 10, 3, 3])],
    )
    # shown between x = 1 and 3, where no point is: those just outside don't hold the extremes
    axes: ChartView = child(
        ChartView,
        title="Axes",
        series=[
            Series.line("Path", [-1, 5, 5, -1, 0, 4], [0, 0, 4, 4, 2, 2]),
            Series.line("Right", [-1, 5, 5, -1, 0, 4], [0, 0, 40, 40, 20, 20], on_y2=True),
            Series.line("Hidden", [-1, 5, 5, -1, 0, 4], [0, 0, 400, 400, 20, 20]),
        ],
        y2=Axis(),
        region=ChartRegion(x=(1, 3)),
        hidden_series=["Hidden"],
    )
    # there and back, with a gap much narrower than a pixel after each point
    dusty: ChartView = child(
        ChartView,
        title="Dusty",
        series=[
            Series.line(
                "Path",
                [x / 500 for x in (*range(2001), *range(2000, -1, -1))],
                [math.nan if x % 2 else y for y in (4, 0) for x in range(2001)],
            )
        ],
    )
    plain: ChartView = child(
        ChartView,
        title="Plain",
        series=[Series.line("Path", [1, 2, 3], [3, 30, 300])],
        y=Axis(scale=Scale.LOG),
    )
    more: ButtonView = child(ButtonView, text="More")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.more.clicked.connect(self._close_loop)

    def _close_loop(self) -> None:
        self.live.series = [
            Series.line("Path", [0, 4, 4, 0, -4], [0, 0, 4, 4, -12]),
            Series.scatter("Start", [0], [0]),
        ]


@pytest.fixture(scope="module")
def loops_url() -> Iterator[str]:
    """Serve the page of the lines that go back."""
    app = WebApplication(build_main_view=_LoopsMainView).create_starlette_app()
    with _serve(app) as url:
        yield url


@pytest.fixture
def loops_page(browser: Browser, loops_url: str) -> Iterator[Page]:
    """Open the page of the lines that go back, its charts drawn."""
    with browser.new_context(base_url=loops_url) as context:
        page = context.new_page()
        page.goto("/")
        expect(page.locator("figure canvas")).to_have_count(10)
        yield page


def _drawn_at(figure: Locator, points: list[tuple[float, float]], *, reach: int = 0) -> list[bool]:
    """Tell whether the chart of `figure` draws a series at each of `points`, in its values.

    Or at a pixel up to `reach` away: a slanted line covers the one at its middle in part.
    """
    drawn: list[bool] = figure.locator("[data-chart]").evaluate(
        "(element, [points, reach]) => { const chart = ComposeUI.charts.drawn.get(element);"
        " return points.map(([x, y]) => {"
        "   const at = ["
        "     Math.round(chart.valToPos(x, 'x', true)), Math.round(chart.valToPos(y, 'y', true))];"
        "   if (chart.scales.x.ori === 1) at.reverse();"  # horizontal: the x down the side
        "   const size = 2 * reach + 1;"
        "   const { data } = chart.ctx.getImageData(at[0] - reach, at[1] - reach, size, size);"
        "   return Array.from({ length: size * size }, (_, pixel) => {"
        "     const [r, g, b, a] = data.slice(4 * pixel, 4 * pixel + 4);"
        # a series' color: neither the grid's grey nor the clear plot
        "     return a > 200 && Math.max(r, g, b) - Math.min(r, g, b) > 60;"
        "   }).some(Boolean); }); }",
        [points, reach],
    )
    return drawn


def test_a_chart_draws_each_point_of_those_at_the_same_x(browser: Browser) -> None:
    app = WebApplication(build_main_view=_RepeatedXMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        expect(page.locator("figure canvas")).to_have_count(7)
        loads, wear, valve, live, stock, levels, counts = (
            page.locator("figure").filter(has_text=name)
            for name in ("Loads", "Wear", "Valve", "Live", "Stock", "Levels", "Counts")
        )

        # beside a series with another x; the last, where no point is
        points: list[tuple[float, float]] = [(1, 1), (1, 2), (1, 3), (2, 2), (1.5, 2), (1.5, 1)]
        assert _drawn_at(loads, points) == [True] * 5 + [False]
        # at the end of the x range, of a series alone: the y range takes them in
        points = [(1, 5), (2, 1), (2, 2), (2, 3), (2, 9), (2, 6)]
        assert _drawn_at(wear, points) == [True] * 5 + [False]
        # a line's jump, upright
        assert _drawn_at(valve, [(1, 0.25), (1, 0.75)]) == [True, True]
        # bars of a stack, each on the one before it: 0 to 1, 1 to 6, then 6 to 9
        assert _drawn_at(stock, [(1, 0.5), (1, 3), (1, 7), (1, 9.2)]) == [True] * 3 + [False]
        assert _drawn_at(stock, [(2, 0.5), (2, 4), (2, 7), (2, 9.2)]) == [True] * 3 + [False]
        # on a log axis, bars side by side and bins, each up to its own value, the lowest too
        points = [(0.8, 250), (0.8, 350), (1.8, 50), (1.8, 150), (3.2, 50), (3.2, 150)]
        assert _drawn_at(levels, points) == [True, False] * 3
        points = [(0.5, 50), (0.5, 150), (1.5, 150), (1.5, 250), (2.5, 250), (2.5, 350)]
        assert _drawn_at(counts, points) == [True, False] * 3

        # points that come later, in the chart drawn
        canvas = live.locator("canvas").element_handle()
        with _posted(page):
            page.get_by_role("button", name="More").click()
        page.wait_for_function(
            "() => [...ComposeUI.charts.drawn.values()].some(chart => chart &&"
            " chart.series[1].label === 'Run' && chart.data[1].includes(6))"
        )
        points = [(1, 1), (1, 2), (1, 3), (2, 2), (2, 5), (2, 6), (1.5, 2)]
        assert _drawn_at(live, points) == [True] * 7
        assert canvas.evaluate("canvas => canvas.isConnected")

        # a zoom to the edge gives the app the last x itself
        live.scroll_into_view_if_needed()
        _drag_x(live, 1.4, 2)
        expect(page.get_by_text("to 2.0", exact=True)).to_be_visible()
        assert _drawn_at(live, [(2, 2), (2, 5), (2, 6)]) == [True] * 3
        # so does a range selected to it
        page.keyboard.down("Shift")
        _drag_x(live, 1.6, 2)
        page.keyboard.up("Shift")
        expect(page.get_by_text("selected to 2.0", exact=True)).to_be_visible()


@define_view
class _LoneBarsMainView(MainView):
    """Charts whose bars or bins have one x, alone, beside a line, or at a time."""

    lone: ChartView = child(ChartView, title="Lone", series=[Series.bars("Load", [5], x=[5])])
    shared: ChartView = child(
        ChartView,
        title="Shared",
        series=[Series.bars("Load", [5, 7], x=[5, 5])],
        reference_lines=[ReferenceLine(8, "Limit", vertical=True)],
    )
    binned: ChartView = child(
        ChartView, title="Binned", series=[Series.histogram("Count", [100, 101], [5])]
    )
    bounded: ChartView = child(
        ChartView,
        title="Bounded",
        series=[Series.bars("Load", [5], x=[5])],
        x=Axis(minimum=0),
    )
    dated: ChartView = child(
        ChartView,
        title="Dated",
        series=[Series.bars("Load", [5], x=[1_800_000_000])],
        x=Axis(scale=Scale.TIME),
    )
    # an x whose neighbors are 16 apart: half a bar's room is lost there
    huge: ChartView = child(ChartView, title="Huge", series=[Series.bars("Load", [5], x=[1e17])])
    change: ButtonView = child(ButtonView, text="Change")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.change.clicked.connect(self._change_bars)

    def _change_bars(self) -> None:
        xs = [5, 6] if len(self.lone.series[0].y) == 1 else [5]
        self.lone.series = [Series.bars("Load", xs, x=xs)]


def test_a_lone_bar_or_bin_fills_the_x_axis(browser: Browser) -> None:
    app = WebApplication(build_main_view=_LoneBarsMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        expect(page.locator("figure canvas")).to_have_count(6)

        def drawn(title: str) -> Locator:
            return page.locator("figure").filter(has_text=title).locator("[data-chart]")

        def shown(title: str) -> list[float]:
            ends: list[float] = drawn(title).evaluate(
                "element => { const x = ComposeUI.charts.drawn.get(element).scales.x;"
                " return [x.min, x.max]; }"
            )
            return ends

        assert shown("Lone") == [4.5, 5.5]  # half a bar's room on each side
        assert shown("Shared") == [4.5, 8.5]  # as far as the line
        assert shown("Binned") == [100, 101]
        assert shown("Bounded") == [0, 5.5]
        assert shown("Dated") == [1_799_999_999.5, 1_800_000_000.5]
        low, high = shown("Huge")
        assert low < 1e17 < high

        # the bars change in the chart drawn: a second one comes, then goes
        chart = drawn("Lone").evaluate_handle("element => ComposeUI.charts.drawn.get(element)")
        for xs, ends in (([5, 6], [4.5, 6.5]), ([5], [4.5, 5.5])):
            with _posted(page):
                page.get_by_role("button", name="Change").click()
            page.wait_for_function(
                "([chart, count]) => chart.data[0].length === count", arg=[chart, len(xs)]
            )
            assert shown("Lone") == ends


@define_view
class _LogBarsMainView(MainView):
    """Charts on a log axis: bars beside lower values, zoomed, hidden, on y2, and no point."""

    lined: ChartView = child(
        ChartView,
        title="Lined",
        series=[Series.bars("Load", [200, 500], x=[1, 2])],
        reference_lines=[ReferenceLine(100, "Limit")],
        y=Axis(scale=Scale.LOG),
    )
    zoomed: ChartView = child(
        ChartView,
        title="Zoomed",
        series=[Series.bars("Load", [300, 1000, 100], x=[1, 2, 3])],
        y=Axis(scale=Scale.LOG),
        region=ChartRegion(x=(0.5, 2.8)),
    )
    hidden: ChartView = child(
        ChartView,
        title="Hidden",
        series=[
            Series.line("Trend", [1, 2, 3], [100, 300, 200]),
            Series.bars("Load", [100, 1000, 300], x=[1, 2, 3]),
        ],
        hidden_series=["Load"],
        y=Axis(scale=Scale.LOG),
    )
    right: ChartView = child(
        ChartView,
        title="Right",
        series=[
            Series.bars("Cost", [2000, 3000, 4000], x=[1, 2, 3]),
            Series.bars("Load", [100, 1000, 300], x=[1, 2, 3], on_y2=True),
        ],
        y=Axis(scale=Scale.LOG),
        y2=Axis(scale=Scale.LOG),
    )
    waiting: ChartView = child(
        ChartView,
        title="Waiting",
        series=[Series.line("Trend", [], [])],
        y=Axis(scale=Scale.LOG, maximum=5000),
    )
    tiny: ChartView = child(
        ChartView,
        title="Tiny",
        series=[Series.bars("Load", [5e-324, 1])],
        y=Axis(scale=Scale.LOG),
    )


def test_a_log_axis_starts_under_the_lowest_bar_shown(browser: Browser) -> None:
    app = WebApplication(build_main_view=_LogBarsMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        # those without a point or a power of 10 under the lowest too: neither freezes the page
        expect(page.locator("figure canvas")).to_have_count(6)

        def low(title: str, scale: str) -> float | None:
            value: float | None = (
                page.locator("figure")
                .filter(has_text=title)
                .locator("[data-chart]")
                .evaluate(
                    "(element, scale) => ComposeUI.charts.drawn.get(element).scales[scale].min",
                    scale,
                )
            )
            return value

        assert low("Lined", "y") == 100  # a line needs no room under it
        assert low("Zoomed", "y") == 10  # the bar of 100, shown in part
        assert (low("Right", "y"), low("Right", "y2")) == (1000, 10)  # each its own bars
        assert low("Hidden", "y") == 100
        assert low("Waiting", "y") is None  # not 0, which a log axis can't show
        # shown again from the legend
        hidden = page.locator("figure").filter(has_text="Hidden")
        with _posted(page):
            hidden.locator(".u-legend .u-series").filter(has_text="Load").click()
        assert low("Hidden", "y") == 10


def test_a_line_that_goes_back_is_drawn_in_the_order_of_its_points(loops_page: Page) -> None:
    # joined by x, it would cross the circle from side to side
    around = [
        ((a + b) / 2, (c + d) / 2)
        for a, b, c, d in zip(_CIRCLE[0], _CIRCLE[0][1:], _CIRCLE[1], _CIRCLE[1][1:])
    ]
    assert all(_drawn_at(_figure(loops_page, "Circle"), around, reach=1))
    inside = [(x / 10, y / 10) for x in range(-6, 7, 2) for y in range(-6, 7, 2)]
    assert not any(_drawn_at(_figure(loops_page, "Circle"), inside))

    # the gap cuts its own side alone; the point alone is a dot
    points: list[tuple[float, float]] = [(1.5, 1.5), (0.5, 1.5), (0.5, 0.5), (1.5, 0.5), (1, 1)]
    assert _drawn_at(_figure(loops_page, "Broken"), points, reach=1) == [False] + [True] * 4

    # down to 0, under the curve too, and nowhere else
    points = [(0, 2), (0, 1), (-0.6, 0.5), (0.6, 0.5), (0, 2.45), (0.95, 2.4), (1.2, 1)]
    assert _drawn_at(_figure(loops_page, "Area"), points) == [True] * 5 + [False] * 2

    # each value held until the next point, to the left, or until a gap, and filled under it
    points = [(3.5, 1), (3, 2), (2.5, 3), (2.5, 1.5), (3.5, 1.5), (3.5, 3), (1.5, 1.5)]
    assert _drawn_at(_figure(loops_page, "Steps"), points, reach=1) == [True] * 4 + [False] * 3

    # one line over the gaps narrower than a pixel, not a thicker dot at each point
    points = [(1, 4), (3, 0), (1, 3.945), (3, 0.055)]
    assert _drawn_at(_figure(loops_page, "Dusty"), points) == [True] * 2 + [False] * 2

    # on log axes: down to the bottom
    root = math.sqrt(10)
    points = [(root, 10 * root * 0.99), (root, 1.5), (10 * root, 1.5), (root, 80)]
    assert _drawn_at(_figure(loops_page, "Logs"), points) == [True] * 3 + [False]


def test_a_line_that_goes_back_takes_new_points_and_fits_the_y_range_between_them(
    loops_page: Page,
) -> None:
    live = _figure(loops_page, "Live")
    points: list[tuple[float, float]] = [(2, 0), (4, 2), (2, 4)]
    assert _drawn_at(live, points, reach=1) == [True, True, False]
    canvas = live.locator("canvas").element_handle()

    with _posted(loops_page):
        loops_page.get_by_role("button", name="More").click()
    loops_page.wait_for_function(
        "() => [...ComposeUI.charts.drawn.values()].some(chart => chart &&"
        " chart.series[2]?.label === 'Start' && chart.data[0].length === 5)"
    )
    assert _drawn_at(live, [*points, (-2, -4), (2, 2)], reach=1) == [True] * 4 + [False]
    assert canvas.evaluate("canvas => canvas.isConnected")

    # a zoom to where two sides pass, but no point is: the y range takes both in, not the third
    with _posted(loops_page):
        _drag_x(live, 1, 3)
    loops_page.wait_for_function(
        "() => [...ComposeUI.charts.drawn.values()].some(chart => chart &&"
        " chart.series[2]?.label === 'Start' && chart.scales.x.min > 0.5)"
    )
    assert _drawn_at(live, [(2, 0), (2, 4), (2, 2)], reach=1) == [True, True, False]
    assert _ranges(live)["y"] == pytest.approx([0, 4.4])


def test_a_step_line_holds_its_value_up_to_a_gap(browser: Browser) -> None:
    app = WebApplication(build_main_view=_HeldStepsMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        expect(page.locator("figure canvas")).to_have_count(11)
        linear, logs, lone = (_figure(page, title) for title in ("Linear", "Logs", "Lone"))

        # the line, then its area, up to the gap at 3 and to the one that ends the line, at 7
        held: list[tuple[float, float]] = [(2.8, 3), (2.8, 1.5), (6.8, 2), (6.8, 1)]
        assert _drawn_at(linear, held) == [True] * 4
        # not in the gaps, nor over the line
        empty: list[tuple[float, float]] = [
            (3.2, 3),
            (3.5, 1),
            (3.8, 1),
            (7.2, 2),
            (7.5, 1),
            (6.8, 3),
        ]
        assert not any(_drawn_at(linear, empty))
        assert _drawn_at(logs, [(2.8, 0.1), (2.8, 0.02), (4.8, 0.05), (4.8, 0.02)]) == [True] * 4
        assert not any(_drawn_at(logs, [(3.5, 0.02), (3.5, 0.1), (4.8, 0.09)]))

        # a value held is no dot, as the last point is, and one whose gap is less than a pixel after
        points: list[tuple[float, float]] = [(1.5, 2), (0.985, 2), (4, 1.03), (1, 3.03)]
        assert _drawn_at(lone, points) == [True, False, True, True]

        # up to the next point, which is then no dot
        crossed = _figure(page, "Crossed")
        assert _drawn_at(crossed, [(1.9, 1), (2, 2), (1.985, 3)]) == [True, True, False]

        # a line that isn't in steps holds nothing
        slanted = _figure(page, "Slanted")
        assert _drawn_at(slanted, [(4.5, 4), (4.5, 2)], reach=1) == [False, False]

        # drawn up to the plot's side
        assert _drawn_at(_figure(page, "Edge"), [(2.501, 1)]) == [True]

        # zoomed on a value held, the y range takes it in
        assert _drawn_at(_figure(page, "Middle"), [(2.95, 3), (3.05, 3)]) == [True, False]
        assert _drawn_at(_figure(page, "End"), [(4.95, 4), (5.05, 4)]) == [True, False]
        assert _drawn_at(_figure(page, "Back"), [(4.05, 3), (3.95, 3)], reach=1) == [True, False]
        # however far its point is
        far = [4.500000003, 4.500000027]
        assert _drawn_at(_figure(page, "Deep"), [(x, 4) for x in far]) == [True] * 2
        assert _drawn_at(_figure(page, "Deep Area"), [(x, 2) for x in far]) == [True] * 2


def _dashes(figure: Locator, y: float) -> tuple[list[float], list[float]]:
    """Get the x at the middle of each dash of a flat line at `y`, and of each gap between two."""
    dashes, gaps = figure.locator("[data-chart]").evaluate(
        "(element, y) => { const chart = ComposeUI.charts.drawn.get(element);"
        " const { left, width } = chart.bbox;"
        " const row = Math.round(chart.valToPos(y, 'y', true));"
        " const { data } = chart.ctx.getImageData(left, row, width, 1);"
        " const isDrawn = at => data[4 * at + 3] > 90"  # half a pixel's, not the grid's
        "   && Math.max(...data.slice(4 * at, 4 * at + 3)) - data[4 * at] > 60;"
        " const middles = [[], []]; let start = 0;"
        " for (let at = 1; at < width; at++) {"
        "   if (isDrawn(at) === isDrawn(at - 1)) continue;"
        "   const middle = (start + at) / 2;"  # the first run can be cut by the plot's side
        "   if (start > 0) middles[isDrawn(at) ? 1 : 0].push("
        "     chart.posToVal(middle / devicePixelRatio, 'x'));"
        "   start = at; }"
        " return middles; }",
        y,
    )
    return dashes, gaps


def test_a_dashed_line_keeps_its_dashes_at_each_zoom(browser: Browser) -> None:
    app = WebApplication(build_main_view=_DashesMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        expect(page.locator("figure canvas")).to_have_count(12, timeout=15_000)

        # the canvas gives up on a line with too many dashes, and draws it solid
        for title in ("Deep", "Back Deep"):
            assert len(_dashes(_figure(page, title), 2)[0]) > 20
        assert len(_dashes(_figure(page, "Slope"), 1.5)[0]) > 20
        steep = [(1.5, 1.5 + at / 1e8) for at in range(5, 95)]
        assert 0.3 < sum(_drawn_at(_figure(page, "Steep"), steep, reach=1)) / len(steep) < 0.95

        # the whole of a line as uPlot draws it
        for title in ("Dense", "Whole", "Beside", "After"):
            is_same = (
                _figure(page, title)
                .locator("[data-chart]")
                .evaluate(
                    "async element => { const chart = ComposeUI.charts.drawn.get(element);"
                    " const { width, height } = chart.ctx.canvas;"
                    " const drawn = async () => { let data;"
                    # the browser draws in another way once a canvas is read several times
                    " for (let n = 0; n < 5; n++) { chart.redraw(); await Promise.resolve();"
                    " data = chart.ctx.getImageData(0, 0, width, height).data; }"
                    " return data; };"
                    " const ours = await drawn();"
                    " chart.series[1].paths = uPlot.paths.linear();"
                    " const theirs = await drawn();"
                    " return theirs.some(Boolean) && theirs.every((v, at) => v === ours[at]); }"
                )
            )
            assert is_same, title

        # in place as the plot moves along the line
        for start, shown in (("", (2.0003, 2.005)), ("Back ", (1.995, 1.9997))):
            both = _dashes(_figure(page, f"{start}Corner"), 2)
            dashes, gaps = ([(x, 2.0) for x in xs if shown[0] < x < shown[1]] for xs in both)
            assert len(dashes) > 10
            moved = _figure(page, f"{start}Moved")
            assert all(_drawn_at(moved, dashes, reach=1))
            assert not any(_drawn_at(moved, gaps))


#: how many times the line of `_TurnsMainView` turns back in its smaller chart
_TURNS = 5000


def _turns(count: int) -> ChartView:
    """Declare a chart of a filled line that goes there and back `count` times."""
    x = [index % 2 * (2 + index % 3) for index in range(count)]
    y = [4 - index % 5 / 5 if index < count / 2 else -2 + index % 5 / 5 for index in range(count)]
    # a gap, then a part to the right of the others, on each side of 0
    x, y = [*x, 5, 6, 8, 6], [*y, math.nan, 2, 2, -1]
    return child(ChartView, title=f"Turns {count}", series=[Series.line("Path", x, y, fill=True)])


@define_view
class _TurnsMainView(MainView):
    """Charts of filled lines that turn back many times."""

    few: ChartView = _turns(_TURNS)
    many: ChartView = _turns(4 * _TURNS)


def test_the_area_of_a_line_that_turns_back_many_times(browser: Browser) -> None:
    app = WebApplication(build_main_view=_TurnsMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.set_default_timeout(90_000)  # on a machine that other tests keep busy
        page.goto("/")
        expect(page.locator("figure canvas")).to_have_count(2)

        def make_area(count: int) -> Callable[[], object]:
            plot = _figure(page, f"Turns {count}").locator("[data-chart]")
            # its path made, then painted
            return lambda: plot.evaluate(
                "element => { const chart = ComposeUI.charts.drawn.get(element);"
                " const last = chart.data[0].length - 1;"
                " const { fill } = chart.series[1].paths(chart, 1, 0, last);"
                " const canvas = document.createElement('canvas');"
                " canvas.width = 700; canvas.height = 300;"
                " const context = canvas.getContext('2d', { willReadFrequently: true });"
                " context.fill(fill); return context.getImageData(0, 0, 1, 1).data[0]; }"
            )

        assert growth(make_area, _TURNS) < 8

        few = _figure(page, f"Turns {_TURNS}")
        inside: list[tuple[float, float]] = [(1, 1), (1, -1), (3.9, 1), (7, 1), (6.1, -0.3)]
        assert _drawn_at(few, inside) == [True] * 5
        outside: list[tuple[float, float]] = [
            (5, 1),
            (5, -1),
            (7, 2.5),
            (7, -1),
            (8, 1),
        ]  # the last: just past the plot
        assert not any(_drawn_at(few, outside))


def test_a_line_fits_the_range_of_its_own_y_axis_while_it_is_shown(loops_page: Page) -> None:
    ranges = _ranges(_figure(loops_page, "Axes"))
    assert ranges["y"] == pytest.approx([0, 4.4])
    assert ranges["y2"] == pytest.approx([0, 44])
    # one whose x are ascending: from its lowest point, not from a power of 10
    assert _ranges(_figure(loops_page, "Plain"))["y"] == pytest.approx([3, 1000])


@pytest.mark.parametrize(
    ("title", "cursor", "shown"),
    [
        # the top and the bottom of the circle, at the same x, each point with its own x
        ("Circle", (0.5, 0.87), (_CIRCLE[0][10], _CIRCLE[1][10])),
        ("Circle", (0.5, -0.87), (_CIRCLE[0][49], _CIRCLE[1][49])),
        # in the gap of a side, the other side, whose point at 2 is the nearest
        ("Broken", (1.6, 1.4), (2, 1)),
        # past the last x that the line reaches: the point with the nearest x
        ("Area", (1.45, 2), (1.5, 2)),
        # the value held to the left of its point, up to the gap, and nothing past it
        ("Steps", (2.2, 2), (3, 3)),
        ("Steps", (1.4, 2), (1, None)),
        ("Logs", (5, 60), (10, 100)),
        ("Logs", (5, 1.7), (10, 1)),
        # where the steep side crosses the cursor's x, not where its point is
        ("Steep", (1.9, 4.5), (0, 0)),
        # the free end of an upright side
        ("Steep", (0, 7.5), (0, 8)),
    ],
)
def test_the_legend_shows_the_part_of_a_line_nearest_the_cursor(
    loops_page: Page, title: str, cursor: tuple[float, float], shown: tuple[float, float | None]
) -> None:
    figure = _figure(loops_page, title)
    left, top = figure.locator("[data-chart]").evaluate(
        "(element, [x, y]) => { const chart = ComposeUI.charts.drawn.get(element);"
        " return [chart.valToPos(x, 'x'), chart.valToPos(y, 'y')]; }",
        list(cursor),
    )

    figure.locator(".u-over").hover(position={"x": left, "y": top})

    values = figure.locator(".u-legend .u-value")
    expect(values.nth(1)).not_to_have_text("--")
    legend = [None if text == "-" else float(text) for text in values.all_inner_texts()[:2]]
    assert legend == [None if value is None else pytest.approx(value, abs=1e-3) for value in shown]


def test_the_legend_shows_the_point_nearest_the_cursor_of_those_at_the_same_x(
    browser: Browser,
) -> None:
    app = WebApplication(build_main_view=_RepeatedXMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        loads = page.locator("figure").filter(has_text="Loads")
        expect(loads.locator("canvas")).to_have_count(1)
        tested = loads.locator(".u-legend .u-series").filter(has_text="Tested")
        for y in (1, 2, 3):
            left, top = loads.locator("[data-chart]").evaluate(
                "(element, y) => { const chart = ComposeUI.charts.drawn.get(element);"
                " return [chart.valToPos(1.05, 'x'), chart.valToPos(y, 'y')]; }",
                y,
            )
            loads.locator(".u-over").hover(position={"x": left, "y": top})
            expect(tested.locator(".u-value")).to_have_text(str(y))

        # horizontal bars of a stack: the one under the cursor, 0 to 1 then 1 to 6 at 1, and on
        # the first series' bar at 2, 2 to 5 then 5 to 9
        stock = page.locator("figure").filter(has_text="Stock")
        for name, x, place, height in (
            ("Kept", 1, 0.5, 1),
            ("Kept", 1, 2, 5),
            ("Kept", 1, 5.8, 5),
            ("Sold", 2, 4.5, 3),
            ("Sold", 2, 5.5, 4),
        ):
            left, top = stock.locator("[data-chart]").evaluate(
                "(element, [x, place]) => { const chart = ComposeUI.charts.drawn.get(element);"
                " return [chart.valToPos(place, 'y'), chart.valToPos(x, 'x')]; }",
                [x, place],
            )
            stock.locator(".u-over").hover(position={"x": left, "y": top})
            bars = stock.locator(".u-legend .u-series").filter(has_text=name)
            expect(bars.locator(".u-value")).to_have_text(str(height))

        # the last bin, at the edge of the plot, where two dots are too
        counts = page.locator("figure").filter(has_text="Counts")
        box = counts.locator(".u-over").bounding_box()
        assert box is not None
        counts.locator(".u-over").hover(position={"x": box["width"] - 0.5, "y": 20})
        count = counts.locator(".u-legend .u-series").filter(has_text="Count")
        expect(count.locator(".u-value")).to_have_text("300")

        # a step line, at the x of its two first points: the last one's value, which it holds
        valve = page.locator("figure").filter(has_text="Valve")
        valve.locator(".u-over").hover(position={"x": 0, "y": 10})
        command = valve.locator(".u-legend .u-series").filter(has_text="Command")
        expect(command.locator(".u-value")).to_have_text("4")


@define_view
class _ModesMainView(MainView):
    """A coax's modes, computed again under new names, in another order, by their keys."""

    chart: ChartView = child(
        ChartView,
        series=[
            Series.line("TE", [0, 1, 2], [100, 200, 300]),
            Series.line("TM", [0, 1, 2], [1, 2, 3]),
            Series.line("RHCP", [0, 1, 2], [4, 5, 6]),
        ],
    )
    hidden: LabelView = child(LabelView, text="Hidden:")
    compute: ButtonView = child(ButtonView, text="Compute")
    only_te: ButtonView = child(ButtonView, text="Only TE")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.chart.series_toggled.connect(
            lambda: setattr(self.hidden, "text", f"Hidden: {', '.join(self.chart.hidden_series)}")
        )
        self.compute.clicked.connect(self._compute)
        self.only_te.clicked.connect(lambda: setattr(self.chart, "hidden_series", ["TM", "RHCP"]))

    def _compute(self) -> None:
        self.chart.series = [
            attrs.evolve(curve, name=f"{curve.name} again") for curve in reversed(self.chart.series)
        ]


def _wait_for_shown(page: Page, *names: str) -> None:
    """Wait until the page's one chart draws the series of these names alone."""
    page.wait_for_function(
        "names => { const [chart] = ComposeUI.charts.drawn.values();"
        " return chart && JSON.stringify(names) === JSON.stringify("
        " chart.series.slice(1).filter(s => s.show).map(s => s.label)); }",
        arg=list(names),
    )


def test_the_series_hidden_in_the_legend_stay_hidden_in_a_chart_drawn_again(
    browser: Browser,
) -> None:
    app = WebApplication(build_main_view=_ModesMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.emulate_media(color_scheme="light")
        page.goto("/")
        canvas = page.locator("figure canvas")
        expect(canvas).to_have_count(1)
        drawn = canvas.element_handle()
        entries = page.locator(".u-legend .u-series .u-label")

        with _posted(page):
            entries.filter(has_text="TE").click()
        expect(page.get_by_text("Hidden: TE")).to_be_visible()
        _wait_for_shown(page, "TM", "RHCP")
        # set in code: the page's chart takes it in place
        with _posted(page):
            page.get_by_role("button", name="Only TE").click()
        _wait_for_shown(page, "TE")
        assert drawn.evaluate("canvas => canvas.isConnected")
        expect(page.get_by_text("Hidden: TE")).to_be_visible()  # not the user's change

        # with Ctrl held, all the others again, then one alone: several series in a post
        with _posted(page):
            entries.filter(has_text="TE").click(modifiers=["Control"])
        _wait_for_shown(page, "TE", "TM", "RHCP")
        with _posted(page):
            entries.filter(has_text="TM").click(modifiers=["Control"])
        expect(page.get_by_text("Hidden: TE, RHCP")).to_be_visible()
        _wait_for_shown(page, "TM")

        # drawn again: other names, in another order
        with _posted(page):
            page.get_by_role("button", name="Compute").click()
        _wait_for_shown(page, "TM again")
        assert not drawn.evaluate("canvas => canvas.isConnected")

        # drawn again in the dark theme's colors, after a click
        with _posted(page):
            entries.filter(has_text="RHCP").click()
        expect(page.get_by_text("Hidden: TE", exact=True)).to_be_visible()
        page.emulate_media(color_scheme="dark")
        _wait_for_shown(page, "RHCP again", "TM again")


@define_view
class _SharedKeyMainView(MainView):
    """A chart whose result and limit, on the right's axis, share a key."""

    chart: ChartView = child(
        ChartView,
        series=[
            Series.line("Gain", [0, 1, 2], [100, 200, 300]),
            Series.line("Loss", [0, 1, 2], [1, 2, 3], key="loss", on_y2=True),
            Series.line("Limit", [0, 1, 2], [4, 5, 6], key="loss", on_y2=True),
        ],
    )
    disable: ButtonView = child(ButtonView, text="Disable")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.disable.clicked.connect(lambda: setattr(self.chart, "is_enabled", False))


@pytest.fixture
def shared_key_page(browser: Browser) -> Iterator[Page]:
    app = WebApplication(build_main_view=_SharedKeyMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        _wait_for_shown(page, "Gain", "Loss", "Limit")
        yield page


def test_the_series_clicked_in_the_legend_decides_for_the_others_of_its_key(
    shared_key_page: Page,
) -> None:
    entries = shared_key_page.locator(".u-legend .u-series .u-label")
    # alone for uPlot, which hides the other series of its key
    with _posted(shared_key_page):
        entries.filter(has_text="Limit").click(modifiers=["Control"])
    _wait_for_shown(shared_key_page, "Loss", "Limit")

    with _posted(shared_key_page):
        entries.filter(has_text="Loss").click()
    _wait_for_shown(shared_key_page)


def test_a_zoomed_chart_saves_its_image_without_the_axis_whose_series_are_hidden(
    shared_key_page: Page,
) -> None:
    pytest.importorskip("matplotlib")
    with _posted(shared_key_page):
        shared_key_page.locator(".u-legend .u-series .u-label").filter(has_text="Loss").click()
    _wait_for_shown(shared_key_page, "Gain")
    link = shared_key_page.get_by_role("link", name="Save Image")
    plot = shared_key_page.locator(".u-over")
    box = plot.bounding_box()
    assert box is not None
    middle = box["y"] + box["height"] / 2

    shared_key_page.mouse.move(box["x"] + box["width"] * 0.2, middle)
    shared_key_page.mouse.down()
    shared_key_page.mouse.move(box["x"] + box["width"] * 0.6, middle, steps=5)
    shared_key_page.mouse.up()
    expect(link).to_have_attribute("href", re.compile(r"&x_min=[^&]+&x_max="))

    with shared_key_page.expect_download() as download_info:
        link.click()
    assert Path(download_info.value.path()).read_bytes().startswith(b"%PDF")


def test_a_chart_moves_and_stays_there_while_its_second_axis_is_hidden_and_shown(
    shared_key_page: Page,
) -> None:
    figure = shared_key_page.locator("figure")
    loss = shared_key_page.locator(".u-legend .u-series .u-label").filter(has_text="Loss")
    with _posted(shared_key_page):
        loss.click()
    _wait_for_shown(shared_key_page, "Gain")
    whole = _ranges(figure)
    with _posted(shared_key_page):
        _tool(figure, "Pan").click()

    with _posted(shared_key_page):
        _drag(figure, (1, 200), (0.5, 150))
    moved = _ranges(figure)
    assert moved["x"] == pytest.approx([bound + 0.5 for bound in whole["x"]], abs=0.05)
    assert moved["y"] == pytest.approx([bound + 50 for bound in whole["y"]], abs=5)
    assert moved["y2"] == [None, None]  # no series on it: nothing to move

    with _posted(shared_key_page):
        loss.click()
    _wait_for_shown(shared_key_page, "Gain", "Loss", "Limit")
    shown = _ranges(figure)
    assert (shown["x"], shown["y"]) == (moved["x"], moved["y"])
    assert shown["y2"] == pytest.approx([1.6, 6.4])  # the points from x = 0.5 on


def test_the_legend_of_a_disabled_chart_hides_no_series(shared_key_page: Page) -> None:
    with _posted(shared_key_page):
        shared_key_page.get_by_role("button", name="Disable").click()
    expect(shared_key_page.locator("[data-chart-disabled]")).to_have_count(1)
    posts: list[str] = []
    shared_key_page.on("request", lambda request: posts.append(request.url))

    shared_key_page.locator(".u-legend .u-series .u-label").filter(has_text="Gain").click()

    # uPlot would have hidden it, and the page asked the server, during the click
    _wait_for_shown(shared_key_page, "Gain", "Loss", "Limit")
    assert posts == []


def test_the_chart_follows_the_theme(chart_page: Page) -> None:
    chart_page.emulate_media(color_scheme="light")
    chart_page.goto("/")
    chart_page.get_by_role("button", name="Add Curve").click()
    expect(chart_page.locator(".u-legend")).to_contain_text("D = 50 mm")
    with _posted(chart_page):
        _drag_x(chart_page.locator("figure"), 0.5, 1)
    zoom = _x_range(chart_page)
    assert zoom == pytest.approx([0.5, 1], abs=0.02)
    canvas = chart_page.locator("figure canvas")
    light = canvas.evaluate("canvas => canvas.toDataURL()")

    chart_page.get_by_role("button", name="Theme").click()
    chart_page.get_by_role("button", name="Dark").click()

    assert canvas.evaluate("canvas => canvas.toDataURL()") != light
    expect(chart_page.locator(".uplot")).to_have_count(1)
    assert _x_range(chart_page) == zoom  # rebuilt at the same zoom


def test_a_chart_s_series_take_the_series_colors_of_the_theme_in_use(chart_page: Page) -> None:
    def first_stroke() -> object:
        return chart_page.evaluate(
            """() => {
                const chart = ComposeUI.charts.drawn.values().next().value;
                const stroke = chart.series[1].stroke;
                return typeof stroke === "function" ? stroke(chart, 1) : stroke;
            }"""
        )

    def rgb(color: str) -> str:
        red, green, blue = (int(color[i : i + 2], 16) for i in (1, 3, 5))
        return f"rgb({red}, {green}, {blue})"

    chart_page.emulate_media(color_scheme="light")
    chart_page.goto("/")
    chart_page.get_by_role("button", name="Add Curve").click()
    expect(chart_page.locator(".u-legend")).to_contain_text("D = 50 mm")
    # the series' own colors, not the theme's ink
    assert first_stroke() == rgb(series_color(0, is_dark=False))

    chart_page.get_by_role("button", name="Theme").click()
    chart_page.get_by_role("button", name="Dark").click()
    chart_page.wait_for_function(
        "color => { const chart = ComposeUI.charts.drawn.values().next().value;"
        " return chart.series[1].stroke(chart, 1) === color; }",
        arg=rgb(series_color(0, is_dark=True)),
    )


def test_the_chart_follows_its_element_s_width(chart_page: Page) -> None:
    chart_page.set_viewport_size({"width": 1200, "height": 900})
    chart_page.goto("/")
    canvas = chart_page.locator("figure canvas")
    expect(canvas).to_have_count(1)
    wide = canvas.bounding_box()

    chart_page.set_viewport_size({"width": 600, "height": 900})

    assert wide is not None
    chart_page.wait_for_function(
        "width => document.querySelector('figure canvas').getBoundingClientRect().width < width",
        arg=wide["width"],
    )
    plot = chart_page.locator("[data-chart]").bounding_box()
    narrow = canvas.bounding_box()
    assert plot is not None
    assert narrow is not None
    assert narrow["width"] <= plot["width"]


def test_measurements_are_drawn_as_dots_over_the_curve(chart_page: Page) -> None:
    chart_page.goto("/")
    chart_page.get_by_role("button", name="Add Curve").click()
    expect(chart_page.locator(".u-legend")).to_contain_text("D = 50 mm")

    chart_page.get_by_role("button", name="Add Measurements").click()

    expect(chart_page.locator(".u-legend")).to_contain_text("Measured, D = 50 mm")
    # whether uPlot draws each series' points, and its line
    drawn = chart_page.evaluate(
        "(() => { const chart = ComposeUI.charts.drawn.values().next().value;"
        " return chart.series.slice(1).map((series, index) =>"
        " [series.points.show(chart, index + 1), series.paths(chart, index + 1, 0, 1) !== null]);"
        " })()"
    )
    assert drawn == [[False, True], [True, False]]


def test_a_bar_chart_draws_its_bars_by_category(chart_pages_page: Page) -> None:
    chart_pages_page.goto("/chart")
    energy = chart_pages_page.locator("figure").filter(has_text="Energy")
    expect(energy.locator("canvas")).to_have_count(1)
    expect(energy.locator(".u-legend")).to_contain_text("Cooling")

    energy.scroll_into_view_if_needed()  # the mouse reaches only what the window shows
    box = energy.locator(".u-over").bounding_box()
    assert box is not None
    # the middle of the bedroom's group: its heating bar, and no cooling
    chart_pages_page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)

    legend = energy.locator(".u-legend")
    expect(legend).to_contain_text("Bedroom")
    expect(legend).to_contain_text("80 kWh")  # a whole number, as it is: not 80.00


def test_a_line_is_drawn_over_the_bars_of_the_same_categories(chart_pages_page: Page) -> None:
    chart_pages_page.goto("/chart")
    orders = chart_pages_page.locator("figure").filter(has_text="Orders")
    expect(orders.locator("canvas")).to_have_count(1)

    orders.scroll_into_view_if_needed()  # the mouse reaches only what the window shows
    box = orders.locator(".u-over").bounding_box()
    assert box is not None
    # the middle of February's group: its two bars, and the line's point over them
    chart_pages_page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)

    legend = orders.locator(".u-legend")
    expect(legend).to_contain_text("Feb")
    for value in ("140 k", "110 k", "95 k"):
        expect(legend).to_contain_text(value)
    # the bars stand on 0, the line's range with them
    y_min = orders.locator("[data-chart]").evaluate(
        "element => ComposeUI.charts.drawn.get(element).scales.y.min"
    )
    assert y_min == 0


@define_view
class _DashedLinesMainView(MainView):
    """A chart of lines in their own styles or the page's, some past the series' colors."""

    app_title = "Dashed lines"
    chart: ChartView = child(
        ChartView,
        title="Runs",
        series=[
            Series.line("Forecast", [0, 1], [0, 0], style=LineStyle.DASHED),
            *(Series.line(f"Run {index}", [0, 1], [index, index]) for index in range(1, 9)),
            Series.line("Target", [0, 1], [9, 9], style=LineStyle.SOLID),
            Series.line("Limit", [0, 1], [10, 10], style=LineStyle.DOTTED),
            Series.line(
                "Mean",
                [0, 1],
                [11, 11],
                style=LineStyle.DASH_DOT,
                fill=True,
                fill_color="#c0d0f0",
            ),
        ],
    )


def test_a_line_has_the_same_dashes_in_the_plot_and_the_legend_on_a_dense_screen(
    browser: Browser,
) -> None:
    app = WebApplication(build_main_view=_DashedLinesMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url, device_scale_factor=2) as context:
        page = context.new_page()
        page.goto("/")
        plot = page.locator("figure").filter(has_text="Runs").locator("[data-chart]")
        expect(plot.locator("canvas")).to_have_count(1)
        dashes = plot.evaluate(
            "element => ComposeUI.charts.drawn.get(element).series.map(series => series.dash)"
        )
        marks = plot.locator("xpath=following-sibling::*").locator(".u-marker line")
        legend = [mark.get_attribute("stroke-dasharray") for mark in marks.all()]
        # the one filled line's mark, over its area
        area = plot.locator("xpath=following-sibling::*").locator(".u-marker rect")
        expect(area).to_have_css("fill", "rgb(192, 208, 240)")
    # in CSS pixels, at two canvas pixels each; the lines between them solid
    assert dashes[1] == dashes[9] == [12, 8]
    assert dashes[2] == []
    # the app's styles past the colors, the solid one too
    assert dashes[10:] == [[], [4, 6], [12, 6, 4, 6]]
    assert len(legend) == 12
    drawn = [[length / 2 for length in line] for line in dashes[1:]]  # the x is at 0
    assert [[float(length) for length in (mark or "").split()] for mark in legend] == drawn


#: a PNG's height, and the runs of a color along a row of its pixels: where each starts, and
#: its length. The row is `above` pixels above the image's bottom
_PNG_RUNS = """async ([bytes, above, color]) => {
    const image = await createImageBitmap(new Blob([new Uint8Array(bytes)]));
    const canvas = new OffscreenCanvas(image.width, image.height);
    const context = canvas.getContext("2d");
    context.drawImage(image, 0, 0);
    const pixels = context.getImageData(0, image.height - above, image.width, 1).data;
    const runs = [];
    for (let x = 0; x < image.width; x += 1) {
        if (pixels.slice(4 * x, 4 * x + 3).join() !== color) continue;
        const last = runs[runs.length - 1];
        if (last !== undefined && last[0] + last[1] === x) last[1] += 1;
        else runs.push([x, 1]);
    }
    return [image.height, runs];
}"""


@define_view
class _SameColorMainView(MainView):
    """A chart of two lines of one color, told apart by their styles."""

    app_title = "Same color"
    chart: ChartView = child(
        ChartView,
        title="Loads",
        series=[
            Series.line("Measured", [0, 1], [0, 1], color="#204080"),
            Series.line("Forecast", [0, 1], [1, 2], color="#204080", style=LineStyle.DASHED),
        ],
    )


def _saved_png(page: Page) -> list[int]:
    """Save the image of the page's chart, drawn by the page: get its bytes."""
    expect(page.locator("[data-chart] canvas")).to_have_count(1)
    with page.expect_download() as download_info:
        page.get_by_role("button", name="Save Image (PNG)").click()
    return list(Path(download_info.value.path()).read_bytes())


def test_the_legend_of_a_chart_s_png_shows_each_line_in_its_style(
    browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(chartimage, "is_available", lambda: False)
    app = WebApplication(build_main_view=_SameColorMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        _height, runs = page.evaluate(_PNG_RUNS, [_saved_png(page), 35, "32,64,128"])

    (_start, solid), *dashes = [run for run in runs if run[1] > 1]
    assert len(dashes) > 1
    assert all(length < solid / 2 for _x, length in dashes)


@define_view
class _WallAndBracketMainView(MainView):
    """A chart of an upright line, and of a bracket beside it, open to the right."""

    app_title = "Wall and bracket"
    chart: ChartView = child(
        ChartView,
        title="Section",
        series=[
            Series.line("Wall", [1, 1], [0, 2], color="#204080"),
            Series.line("Bracket", [4, 2, 2, 4], [2, 2, 0, 0], color="#806020"),
        ],
    )


def test_a_chart_s_png_draws_its_lines_thicker_each_in_the_order_of_its_points(
    browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(chartimage, "is_available", lambda: False)
    app = WebApplication(build_main_view=_WallAndBracketMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        image = _saved_png(page)
        # a row across the plot, away from the grid's lines
        _height, wall = page.evaluate(_PNG_RUNS, [image, 480, "32,64,128"])
        _height, bracket = page.evaluate(_PNG_RUNS, [image, 480, "128,96,32"])

    # 2 pixels on the screen
    assert [length for _start, length in wall] == [3]
    # joined by x, the bracket would have a second upright side
    assert len(bracket) == 1


@define_view
class _ManyRunsMainView(MainView):
    """A chart of more lines than one row of an image's legend holds, all in one color."""

    app_title = "Many runs"
    chart: ChartView = child(
        ChartView,
        title="Runs",
        series=[
            Series.line(
                f"Run {index}", [0, 1], [index, index], color="#204080", style=LineStyle.SOLID
            )
            for index in range(1, 17)
        ],
    )


def test_the_legend_of_a_chart_s_png_takes_the_rows_that_its_series_need(
    browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(chartimage, "is_available", lambda: False)
    app = WebApplication(build_main_view=_ManyRunsMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        image = _saved_png(page)
        height, _runs = page.evaluate(_PNG_RUNS, [image, 35, "32,64,128"])
        # the rows from the last, 40 pixels apart: the image is taller for each past the first
        row_count = 1 + (height - 1000) // 40
        marks = [
            run
            for row in range(row_count)
            for run in page.evaluate(_PNG_RUNS, [image, 35 + 40 * row, "32,64,128"])[1]
        ]

    assert row_count > 1
    assert len(marks) == 16
    # each whole, less its blended ends, with room for its name before the image's edge
    assert all(46 <= length <= 48 and start + length < 1540 for start, length in marks)


@define_view
class _DotsMainView(MainView):
    """A chart of nine series of dots: the ninth, on the second y axis, in the first's color."""

    app_title = "Dots"
    chart: ChartView = child(
        ChartView,
        title="Dots",
        series=[
            Series.scatter("S0", [0, 1, 2, 3], [0] * 4, color="#204080"),
            *(Series.scatter(f"S{index}", [0, 1, 2, 3], [index] * 4) for index in range(1, 8)),
            Series.scatter(
                "S8", [0, 1, 2, 3], [3, 1.5, float("nan"), -3], color="#204080", on_y2=True
            ),
        ],
    )


#: how wide a color is, in canvas pixels, on the fourth row above and below each point given:
#: its series (from 1), its x and its y, on a screen of two canvas pixels each
_DOT_WIDTHS = """(element, [points, color]) => {
    const chart = ComposeUI.charts.drawn.get(element);
    return points.map(([index, atX, atY]) => {
        const x = Math.round(chart.valToPos(atX, "x", true));
        const y = Math.round(chart.valToPos(atY, chart.series[index].scale, true));
        return [y - 4, y + 3].map(row => {
            const pixels = chart.ctx.getImageData(x - 10, row, 20, 1).data;
            let count = 0;
            for (let i = 0; i < pixels.length; i += 4)
                if (pixels.slice(i, i + 3).join() === color) count += 1;
            return count;
        });
    });
}"""


def test_dots_past_the_colors_are_triangles_in_the_plot_and_the_legends(
    browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(chartimage, "is_available", lambda: False)
    app = WebApplication(build_main_view=_DotsMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url, device_scale_factor=2) as context:
        page = context.new_page()
        page.goto("/")
        plot = page.locator("[data-chart]")
        expect(plot.locator("canvas")).to_have_count(1)
        # the ninth's last one: where its missing value would show as a 0
        points = [[1, 1, 0], [9, 1, 1.5], [9, 0, 3], [9, 2, 0]]
        first, ninth, at_the_edge, missing = plot.evaluate(_DOT_WIDTHS, [points, "32,64,128"])
        expect(page.locator(".u-marker polygon")).to_have_count(1)
        mark = page.locator(".u-legend .u-series").filter(has_text="S8").locator("polygon")
        expect(mark).to_have_css("fill", "rgb(32, 64, 128)")
        # at the cursor, each over its dot and the dot's ring: a triangle over a triangle
        plot.locator(".u-over").hover(position={"x": 20, "y": 20})  # by the first points
        cursor_points = page.locator(".u-cursor-pt")
        expect(cursor_points.first).to_have_css("width", "8px")
        expect(cursor_points.first).to_have_css("clip-path", "none")
        expect(cursor_points.last).to_have_css("width", re.compile(r"^10\.\d+px$"))
        expect(cursor_points.last).to_have_css("clip-path", re.compile("^polygon"))
        image = _saved_png(page)
        # the legend's marks, 24 pixels high, near their top, then near their bottom
        _height, tops = page.evaluate(_PNG_RUNS, [image, 35 + 9, "32,64,128"])
        _height, bottoms = page.evaluate(_PNG_RUNS, [image, 35 - 9, "32,64,128"])

    # a circle is as wide above its middle as below, a triangle narrows
    assert first[0] == first[1] > 0
    assert ninth[0] > 2 * ninth[1] > 0
    assert at_the_edge == ninth
    assert missing == [0, 0]
    (_x, first_top), (_x, ninth_top) = tops
    (_x, first_bottom), (_x, ninth_bottom) = bottoms
    assert first_top == first_bottom >= 22  # less its blended edges
    assert ninth_top > 2 * ninth_bottom > 0


#: the plot's corners, a dot alone, and one over others a few pixels away: the server
#: gives the page the dots by ascending x
_OVERLAID_DOTS = [
    *[(0.0, 0.0), (0.0, 10.0), (10.0, 0.0), (10.0, 10.0), (0.0, 5.0), (2.0, 5.0)],
    *((4 + across / 200, 5 + up / 20) for across in range(-6, 1) for up in range(-3, 4)),
    (4.0, 5.0),
]


def _overlaid(name: str, count: int, *, before: int = 0) -> ChartView:
    """Declare a chart of `_OVERLAID_DOTS`, then `count` dots at the right, after other series."""
    dots = [*_OVERLAID_DOTS, *((8 + index / count, 5.0) for index in range(count))]
    return child(
        ChartView,
        title=name,
        series=[
            *(Series.scatter(f"S{index}", [10], [10]) for index in range(before)),
            Series.scatter("Dots", [x for x, _ in dots], [y for _, y in dots], color="#204080"),
        ],
    )


@define_view
class _OverlaidDotsMainView(MainView):
    """The same dots over each other, in charts of few dots and of many."""

    few: ChartView = _overlaid("Few", 5)
    many: ChartView = _overlaid("Many", 9000)
    few_triangles: ChartView = _overlaid("Few triangles", 5, before=8)
    many_triangles: ChartView = _overlaid("Many triangles", 9000, before=8)


#: how many of the canvas' pixels that two charts have at the left of an x are not the same: by
#: more than an edge's blend, over their share that either draws on
_OTHER_PIXELS = """(first, second) => {
    const read = element => {
        const chart = ComposeUI.charts.drawn.get(element);
        const right = Math.round(chart.valToPos(6, "x", true));
        return chart.ctx.getImageData(0, 0, right, chart.ctx.canvas.height).data;
    };
    const [one, two] = [read(first), read(second)];
    let drawn = 0;
    let others = 0;
    for (let i = 0; i < one.length; i += 4) {
        if (one[i + 3] === 0 && two[i + 3] === 0) continue;
        drawn += 1;
        // each over black: a ring is not a hole
        const shown = data => [0, 1, 2].map(at => data[i + at] * data[i + 3] / 255);
        const [a, b] = [shown(one), shown(two)];
        if (a.some((value, at) => Math.abs(value - b[at]) > 40)) others += 1;
    }
    return one.length === two.length ? others / drawn : 1;
}"""


@pytest.mark.parametrize("scale", [1, 2])
def test_each_dot_is_drawn_over_those_before_it(browser: Browser, scale: int) -> None:
    app = WebApplication(build_main_view=_OverlaidDotsMainView).create_starlette_app()
    with (
        _serve(app) as url,
        browser.new_context(base_url=url, device_scale_factor=scale) as context,
    ):
        page = context.new_page()
        page.goto("/")
        expect(page.locator("figure canvas")).to_have_count(4)

        for few, many in [("Few", "Many"), ("Few triangles", "Many triangles")]:
            # the last one whole: the rings of those before it are under it
            for figure in (_figure(page, few), _figure(page, many)):
                assert _drawn_at(figure, [(0, 5), (2, 5), (3, 5), (4, 5)]) == [
                    True,
                    True,
                    False,
                    True,
                ]
            # many are drawn another way, with the same look, also at the plot's edge
            other = _figure(page, many).locator("[data-chart]").element_handle()
            plot = _figure(page, few).locator("[data-chart]")
            assert plot.evaluate(_OTHER_PIXELS, other) < 0.03


#: how many dots the smaller series of `_ManyDotsMainView` has
_DOTS = 12_500


def _cloud(count: int) -> ChartView:
    """Declare a chart of `count` dots all over the plot."""
    return child(
        ChartView,
        title=f"Dots {count}",
        series=[
            Series.scatter(
                "Many",
                [index / count for index in range(count)],
                [index * 0.618 % 1 for index in range(count)],
            )
        ],
    )


@define_view
class _ManyDotsMainView(MainView):
    """Charts of many dots."""

    few: ChartView = _cloud(_DOTS)
    many: ChartView = _cloud(16 * _DOTS)


def test_many_dots_take_the_canvas_little_longer(browser: Browser) -> None:
    app = WebApplication(build_main_view=_ManyDotsMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.set_default_timeout(90_000)  # on a machine that other tests keep busy
        page.goto("/")
        expect(page.locator("figure canvas")).to_have_count(2)

        def draw(count: int) -> Callable[[], object]:
            plot = _figure(page, f"Dots {count}").locator("[data-chart]")
            # the canvas paints once its pixels are read
            return lambda: plot.evaluate(
                "element => { const chart = ComposeUI.charts.drawn.get(element);"
                " chart.batch(() => chart.redraw());"
                " return chart.ctx.getImageData(0, 0, 1, 1).data[3]; }"
            )

        assert growth(draw, _DOTS, factor=16) < 12


#: how many of a chart's canvas pixels near a row of a y axis' value have a CSS color, from
#: one x to another of the x axis: [x_from, x_to, y, color, scale], the scale "y" or "y2".
#: Opaque ones alone: a grid line is the text's color, faint
_CHART_INK_NEAR = """(element, [xFrom, xTo, y, color, scale]) => {
    const chart = ComposeUI.charts.drawn.get(element);
    const probe = document.createElement("canvas").getContext("2d");
    probe.fillStyle = color;
    probe.fillRect(0, 0, 1, 1);
    const [r, g, b] = probe.getImageData(0, 0, 1, 1).data;
    const left = Math.floor(chart.valToPos(xFrom, "x", true)) - 2;
    const right = Math.ceil(chart.valToPos(xTo, "x", true)) + 2;
    const top = Math.round(chart.valToPos(y, scale, true)) - 2;
    const pixels = chart.ctx.getImageData(left, top, right - left, 5).data;
    let count = 0;
    for (let i = 0; i < pixels.length; i += 4) {
        const near = Math.abs(pixels[i] - r) + Math.abs(pixels[i + 1] - g)
            + Math.abs(pixels[i + 2] - b);
        if (near < 40 && pixels[i + 3] > 200) count++;
    }
    return count;
}"""


def test_a_series_on_the_second_y_axis_is_drawn_against_an_axis_at_the_right(
    chart_pages_page: Page,
) -> None:
    chart_pages_page.goto("/chart")
    sales = chart_pages_page.locator("figure").filter(has_text="Sales")
    expect(sales.locator("canvas")).to_have_count(1)
    plot = sales.locator("[data-chart]")
    scales = (
        "element => { const scales = ComposeUI.charts.drawn.get(element).scales;"
        " return [scales.y.distr, scales.y.min, scales.y2.distr, scales.y2.min, scales.y2.max]; }"
    )

    # the bars on the left's linear axis, from 0; the revenue on the right's log one,
    # whose range takes the target in, past the revenue's power of 10
    y_distr, y_min, y2_distr, y2_min, y2_max = plot.evaluate(scales)
    assert (y_distr, y_min, y2_distr) == (1, 0, 3)
    assert 0 < y2_min <= 3.2
    assert y2_max >= 200
    # drawn at the right axis' values: the revenue's 41 k€ of month 2, in its legend's
    # color, and the target's dashes at 200 k€, in the text's, between the bars
    revenue = sales.locator(".u-legend .u-series").filter(has_text="Revenue")
    color = revenue.locator(".u-marker line").evaluate("line => getComputedStyle(line).stroke")
    assert plot.evaluate(_CHART_INK_NEAR, [2, 2, 41, color, "y2"]) > 0
    ink = plot.evaluate("element => getComputedStyle(element).color")
    assert plot.evaluate(_CHART_INK_NEAR, [1.45, 1.55, 200, ink, "y2"]) > 0

    sales.scroll_into_view_if_needed()  # the mouse reaches only what the window shows
    box = sales.locator(".u-over").bounding_box()
    assert box is not None
    middle = box["y"] + box["height"] / 2
    chart_pages_page.mouse.move(box["x"] + box["width"] / 2, middle)
    # each value in its own axis' unit
    legend = sales.locator(".u-legend")
    expect(legend.locator(".u-series").filter(has_text="Units").locator(".u-value")).to_have_text(
        "150"
    )
    expect(legend.locator(".u-series").filter(has_text="Revenue").locator(".u-value")).to_have_text(
        "41.00 k€"
    )

    # a zoom: the image's address holds the range each y axis shows
    chart_pages_page.mouse.move(box["x"] + box["width"] * 0.2, middle)
    chart_pages_page.mouse.down()
    chart_pages_page.mouse.move(box["x"] + box["width"] * 0.6, middle, steps=5)
    chart_pages_page.mouse.up()
    expect(sales.get_by_role("link", name="Save Image")).to_have_attribute(
        "href", re.compile(r"&y_min=[^&]+&y_max=[^&]+&y2_min=[^&]+&y2_max=[^&]+$")
    )


def test_an_axis_shows_the_app_s_bounds_until_the_user_zooms(chart_pages_page: Page) -> None:
    chart_pages_page.goto("/chart")
    load = chart_pages_page.locator("figure").filter(has_text="Load")
    expect(load.locator("canvas")).to_have_count(1)
    plot = load.locator("[data-chart]")
    scales = (
        "element => { const scales = ComposeUI.charts.drawn.get(element).scales;"
        " return [scales.x.min, scales.x.max, scales.y.min, scales.y.max]; }"
    )
    link = load.get_by_role("link", name="Save Image")

    # from 0 to 10, and from 0 up to the maximum's line
    x_min, x_max, y_min, y_max = plot.evaluate(scales)
    assert (x_min, x_max, y_min) == (0, 10, 0)
    assert y_max >= 20
    # no zoom
    expect(link).to_have_attribute("href", re.compile(r"\?format=pdf&session=[0-9a-f]+$"))

    load.scroll_into_view_if_needed()  # the mouse reaches only what the window shows
    box = load.locator(".u-over").bounding_box()
    assert box is not None
    middle = box["y"] + box["height"] / 2
    chart_pages_page.mouse.move(box["x"] + box["width"] * 0.3, middle)
    chart_pages_page.mouse.down()
    chart_pages_page.mouse.move(box["x"] + box["width"] * 0.6, middle, steps=5)
    chart_pages_page.mouse.up()
    # the user's zoom, not the bounds, nor out to the vertical line at 15
    zoom_min, zoom_max = plot.evaluate(scales)[:2]
    assert zoom_min == pytest.approx(3, abs=0.2)
    assert zoom_max == pytest.approx(6, abs=0.2)
    expect(link).to_have_attribute("href", re.compile(r"&x_min="))

    chart_pages_page.mouse.dblclick(box["x"] + box["width"] / 2, middle)
    assert plot.evaluate(scales)[:3] == [0, 10, 0]
    expect(link).to_have_attribute("href", re.compile(r"\?format=pdf&session=[0-9a-f]+$"))


def test_a_time_axis_shows_dates_in_utc_whatever_the_browser_s_zone(
    browser: Browser, chart_pages_base_url: str
) -> None:
    fourth = (datetime.date(2026, 11, 4) - datetime.date(1970, 1, 1)).days * 86400
    # west of UTC: its midnight is the day before there
    with browser.new_context(
        base_url=chart_pages_base_url, timezone_id="America/Los_Angeles"
    ) as context:
        page = context.new_page()
        page.goto("/chart")
        visits = page.locator("figure").filter(has_text="Visits")
        expect(visits.locator("canvas")).to_have_count(1)
        visits.scroll_into_view_if_needed()  # the mouse reaches only what the window shows
        plot = visits.locator("[data-chart]")
        x = plot.evaluate(
            "(element, x) => ComposeUI.charts.drawn.get(element).valToPos(x, 'x')", fourth
        )

        visits.locator(".u-over").hover(position={"x": x, "y": 10})

        expect(visits.locator(".u-legend")).to_contain_text("2026-11-04")
        assert _axis_texts(page, "Visits")[0][-1] == "11/7"
        # uPlot draws the ticks' labels: each at a midnight in UTC (its `_splits`)
        splits = plot.evaluate("element => ComposeUI.charts.drawn.get(element).axes[0]._splits")
        assert len(splits) > 1
        assert all(split % 86400 == 0 for split in splits)


def test_stacked_bars_stand_on_the_values_before_them(chart_pages_page: Page) -> None:
    chart_pages_page.goto("/chart")
    balance = chart_pages_page.locator("figure").filter(has_text="Balance")
    expect(balance.locator("canvas")).to_have_count(1)
    plot = balance.locator("[data-chart]")
    scales = (
        "element => { const scales = ComposeUI.charts.drawn.get(element).scales;"
        " return [scales.y.min, scales.y.max]; }"
    )

    # the range takes the totals in, not the series' own values alone
    y_min, y_max = plot.evaluate(scales)
    assert (y_min <= -60, y_max >= 150) == (True, True)
    # the cooling's bar in the kitchen, from the heating's 120 kWh up to 150 kWh
    cooling = balance.locator(".u-legend .u-series").filter(has_text="Cooling")
    # a bar's color, its marker's fill: its border is the background's, as the bar's line
    color = cooling.locator(".u-marker").evaluate(
        "marker => getComputedStyle(marker).backgroundColor"
    )
    assert plot.evaluate(_CHART_INK_NEAR, [-0.25, -0.15, 135, color, "y"]) > 0

    balance.scroll_into_view_if_needed()  # the mouse reaches only what the window shows
    x = plot.evaluate("element => ComposeUI.charts.drawn.get(element).valToPos(0, 'x')")
    balance.locator(".u-over").hover(position={"x": x, "y": 10})
    # each series' own value; no dot at it on a stacked bar, which ends past it
    expect(cooling.locator(".u-value")).to_have_text("30 kWh")
    dots = balance.locator(".u-cursor-pt")
    expect(dots).to_have_count(5)
    assert [dot.is_visible() for dot in dots.all()] == [False, False, False, True, False]


def test_horizontal_bars_lie_along_the_bottom_axis_the_first_category_at_the_top(
    chart_pages_page: Page,
) -> None:
    chart_pages_page.goto("/chart")
    pickups = chart_pages_page.locator("figure").filter(has_text="Pickups")
    expect(pickups.locator("canvas")).to_have_count(1)
    plot = pickups.locator("[data-chart]")
    weekdays = pickups.locator(".u-legend .u-series").filter(has_text="Weekdays")
    color = weekdays.locator(".u-marker").evaluate(
        "marker => getComputedStyle(marker).backgroundColor"
    )
    # whether the canvas has the color at a point of the axes: the y along the bottom, the
    # x down the side
    has_color_at = (
        "(element, [x, y, color]) => { const chart = ComposeUI.charts.drawn.get(element);"
        " const probe = document.createElement('canvas').getContext('2d');"
        " probe.fillStyle = color; probe.fillRect(0, 0, 1, 1);"
        " const expected = probe.getImageData(0, 0, 1, 1).data;"
        " const pixel = chart.ctx.getImageData(chart.valToPos(y, 'y', true),"
        " chart.valToPos(x, 'x', true), 1, 1).data;"
        " return [0, 1, 2].every(i => Math.abs(pixel[i] - expected[i]) <= 16); }"
    )

    # the centre's weekday bar, in its slot above the station's middle, 65 k long
    assert plot.evaluate(has_color_at, [0.8, 60, color])
    assert not plot.evaluate(has_color_at, [0.8, 70, color])
    north, south = plot.evaluate(
        "element => { const chart = ComposeUI.charts.drawn.get(element);"
        " return [chart.valToPos(0, 'x'), chart.valToPos(2, 'x')]; }"
    )
    assert north < south  # the first station at the top

    pickups.scroll_into_view_if_needed()  # the mouse reaches only what the window shows
    hovered, clicked = plot.evaluate(
        "element => { const chart = ComposeUI.charts.drawn.get(element);"
        " return [[chart.valToPos(10, 'y'), chart.valToPos(1, 'x')],"
        " [chart.valToPos(30, 'y'), chart.valToPos(2, 'x')]]; }"
    )
    pickups.locator(".u-over").hover(position={"x": hovered[0], "y": hovered[1]})
    legend = pickups.locator(".u-legend")
    expect(legend).to_contain_text("Centre")
    expect(weekdays.locator(".u-value")).to_have_text("65 k")
    # a click posts the axes' x, then their y
    with chart_pages_page.expect_request(
        lambda request: (
            request.method == "POST"
            and "/_composeui/widget/" in request.url
            and not _reports_permission(request)
        )
    ) as posted:
        pickups.locator(".u-over").click(position={"x": clicked[0], "y": clicked[1]})
    form = parse_qs(posted.value.post_data or "")
    assert (float(form["x"][0]), float(form["y"][0])) == (
        pytest.approx(2, abs=0.05),
        pytest.approx(30, abs=1),
    )


def test_bars_without_categories_show_whole_and_a_zoom_stays_as_it_is(
    chart_pages_page: Page,
) -> None:
    chart_pages_page.goto("/chart")
    # by its caption alone: "Save Image" then "Station" read "ageS" in the Pickups' text
    ages = chart_pages_page.locator("figure").filter(
        has=chart_pages_page.get_by_text("Ages", exact=True)
    )
    expect(ages.locator("canvas")).to_have_count(1)
    scales = (
        "element => { const chart = ComposeUI.charts.drawn.get(element);"
        " return [chart.scales.x.distr, chart.scales.x.min, chart.scales.x.max]; }"
    )
    plot = ages.locator("[data-chart]")

    # a linear axis, half a step of 10 past the first bar's x, 10, and the last's, 40
    assert plot.evaluate(scales) == [1, 5, 45]

    with _posted(chart_pages_page):
        _drag_x(ages, 12, 38)
    zoom = plot.evaluate(scales)
    assert zoom == pytest.approx([1, 12, 38], abs=0.3)
    chart_pages_page.get_by_role("button", name="Theme").click()
    chart_pages_page.get_by_role("button", name="Dark").click()
    expect(ages.locator(".uplot")).to_have_count(1)
    # rebuilt at the same zoom: not widened by half a step at each draw
    assert plot.evaluate(scales) == zoom


def test_a_log_axis_draws_on_a_log_scale(chart_pages_page: Page) -> None:
    chart_pages_page.goto("/chart")
    decay = chart_pages_page.locator("figure").filter(has_text="Decay")
    expect(decay.locator("canvas")).to_have_count(1)

    scales = decay.locator("[data-chart]").evaluate(
        "element => { const chart = ComposeUI.charts.drawn.get(element);"
        " return [chart.scales.x.distr, chart.scales.y.distr, chart.scales.x.min > 0]; }"
    )

    assert scales == [3, 3, True]  # uPlot's log scales, from above 0

    # the user's zoom, as dragged: not widened to the powers of 10 around it
    _drag_x(decay, 4, 30)
    expect(decay.locator("canvas")).to_have_count(1)
    assert _x_range_of(decay) == pytest.approx([4, 30], rel=0.05)


@define_view
class _AxisNumbersMainView(MainView):
    """Charts and a heatmap whose axes show numbers that need many digits."""

    residual: ChartView = child(
        ChartView,
        title="Residual",
        x=Axis(scale=Scale.LOG),
        y=Axis("Residual", scale=Scale.LOG),
        y2=Axis("Step"),
        series=[
            Series.line("Residual", [1e-6, 1], [1, 1e-8]),
            Series.line("Step", [1e-6, 1], [0, 2e-5], on_y2=True),
        ],
    )
    offset: ChartView = child(
        ChartView,
        title="Offset",
        x=Axis(minimum=0, maximum=0.002),
        series=[Series.line("Offset", [0, 0.002], [1000, 1000.0008])],
    )
    cycles: ChartView = child(
        ChartView,
        title="Cycles",
        y=Axis("Cycles", scale=Scale.LOG),
        y2=Axis("Limit", scale=Scale.LOG),
        series=[
            Series.line("Cycles", [1, 2], [1000, 1e11]),
            Series.line("Limit", [1, 2], [1000, 1e11], on_y2=True),
        ],
    )
    cells: HeatmapView = child(
        HeatmapView,
        title="Cells",
        grid=HeatmapGrid([[1.0, 2.0], [3.0, 4.0]], columns=[1e-6, 2e-6], rows=[10, 20]),
    )
    bounded: ChartView = child(
        ChartView,
        title="Bounded",
        x=Axis(minimum=72228.07, maximum=72228.078),
        y=Axis("Huge", scale=Scale.LOG),
        series=[Series.line("Huge", [72228.07, 72228.078], [1, 1e30])],
    )
    show_low: ButtonView = child(ButtonView, text="Show low")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.show_low.clicked.connect(self._show_low)

    def _show_low(self) -> None:
        self.cycles.region = ChartRegion(y=(1000, 5000))
        self.bounded.region = ChartRegion(x=(72228.071, 72228.079))


def _chart_figure(page: Page, title: str) -> Locator:
    """Get the element of the chart or the heatmap under `title`, once it is drawn."""
    figure = page.locator("figure").filter(has=page.get_by_text(title, exact=True))
    expect(figure.locator("canvas")).to_have_count(1)
    return figure.locator("[data-chart]")


def _axis_texts(page: Page, title: str) -> list[list[str]]:
    """Get the texts that each axis of a chart shows at its ticks, those without room left out."""
    texts: list[list[str]] = _chart_figure(page, title).evaluate(
        "element => ComposeUI.charts.drawn.get(element).axes.map("
        "axis => axis._values.filter(text => text !== ''))"
    )
    return texts


def _axis_rooms(page: Page, title: str) -> list[list[float]]:
    """Get the room of each vertical axis of a chart, and the width of its longest number."""
    rooms: list[list[float]] = _chart_figure(page, title).evaluate(
        "element => { const chart = ComposeUI.charts.drawn.get(element);"
        " return chart.axes.slice(1).map(axis => {"
        " chart.ctx.font = axis.font[0];"
        " const widths = axis._values.map(text => chart.ctx.measureText(text).width);"
        " return [axis._size, Math.max(...widths) / devicePixelRatio]; }); }"
    )
    return rooms


def test_an_axis_writes_each_number_apart_from_the_others(browser: Browser) -> None:
    app = WebApplication(build_main_view=_AxisNumbersMainView).create_starlette_app()
    with _serve(app) as url:
        with browser.new_context(base_url=url, locale="en-US") as context:
            page = context.new_page()
            page.goto("/")

            # a log axis: a power of 10 for each small number alone
            x, y, y2 = _axis_texts(page, "Residual")
            assert x == ["1e-6", "1e-5", "1e-4", "0.001", "0.01", "0.1", "1"]
            assert y == ["1e-8", "1e-6", "1e-4", "0.01", "1"]
            # a linear axis: for all its numbers, or none
            assert y2 == ["0", "5e-6", "1e-5", "1.5e-5", "2e-5"]
            x, y = _axis_texts(page, "Offset")
            assert x[:3] == ["0", "0.0002", "0.0004"]
            assert y == ["1,000", "1,000.0002", "1,000.0004", "1,000.0006", "1,000.0008"]
            columns, _rows = _axis_texts(page, "Cells")
            assert columns == [
                "6e-7",
                "8e-7",
                "1e-6",
                "1.2e-6",
                "1.4e-6",
                "1.6e-6",
                "1.8e-6",
                "2e-6",
                "2.2e-6",
                "2.4e-6",
            ]
            # numbers too long to all fit side by side at the bottom: one in 2, without the
            # last, 72,228.078, which the edge would cut
            x, y = _axis_texts(page, "Bounded")
            assert x == ["72,228.07", "72,228.072", "72,228.074", "72,228.076"]
            assert y[-1] == "1e30"

            # a vertical axis has room for its long numbers, beside its label
            _x, *vertical = _axis_texts(page, "Cycles")
            assert [texts[-1] for texts in vertical] == ["100,000,000,000"] * 2
            rooms = _axis_rooms(page, "Cycles")
            assert all(room > width for room, width in rooms), rooms
            # and keeps it once they go: the plot doesn't shift under a drag
            page.get_by_role("button", name="Show low").click()
            page.wait_for_function(
                "() => [...ComposeUI.charts.drawn.values()]"
                ".some(chart => chart.scales.y.max === 5000)"
            )
            assert _axis_texts(page, "Cycles")[1][-1] == "5,000"
            assert [room for room, _width in _axis_rooms(page, "Cycles")] == [
                room for room, _width in rooms
            ]
            # a move keeps the numbers that it leaves in range
            assert _axis_texts(page, "Bounded")[0] == [
                "72,228.072",
                "72,228.074",
                "72,228.076",
                "72,228.078",
            ]
            # a window made narrower takes that room back for the plot
            page.set_viewport_size({"width": 360, "height": 800})
            page.wait_for_function(
                "() => [...ComposeUI.charts.drawn.values()].every(chart => {"
                " const share = chart.over.clientWidth / chart.width;"
                " return chart.width < 300 && share > 0.1 && share < 1; })"
            )
        # on a phone, long numbers get a power of 10
        with browser.new_context(
            base_url=url, locale="en-US", viewport={"width": 360, "height": 800}
        ) as context:
            page = context.new_page()
            page.goto("/")
            assert [texts[-1] for texts in _axis_texts(page, "Cycles")[1:]] == ["1e11", "1e11"]
            assert all(room > width for room, width in _axis_rooms(page, "Cycles"))
        # in the user's own way to write numbers
        with browser.new_context(base_url=url, locale="fr-FR") as context:
            page = context.new_page()
            page.goto("/")
            assert _axis_texts(page, "Residual")[2] == ["0", "5e-6", "1e-5", "1,5e-5", "2e-5"]


_HOURS = [f"{hour:02}:00" for hour in range(24)]
#: each longer than a row of the heatmap is high
_STATIONS = [f"Station number {index}" for index in range(12)]


@define_view
class _NamesMainView(MainView):
    """A chart and a heatmap of more names than a narrow page has room for."""

    pickups: ChartView = child(
        ChartView,
        title="Pickups",
        categories=_HOURS,
        series=[Series.bars("Pickups", list(range(24)))],
    )
    week: HeatmapView = child(
        HeatmapView,
        title="Week",
        grid=HeatmapGrid([list(range(24))] * 12, columns=_HOURS, rows=_STATIONS),
    )


def _step_of_names(page: Page, title: str) -> int:
    """Get one name in how many the bottom axis of a chart of `_HOURS` writes, none touching."""
    indexes = [_HOURS.index(text) for text in _axis_texts(page, title)[0]]
    (step,) = {after - before for before, after in zip(indexes, indexes[1:])}
    apart, width = _chart_figure(page, title).evaluate(
        "element => { const chart = ComposeUI.charts.drawn.get(element);"
        " chart.ctx.font = chart.axes[0].font[0];"
        " return [chart.valToPos(1, 'x') - chart.valToPos(0, 'x'),"
        " chart.ctx.measureText('00:00').width / devicePixelRatio]; }"
    )
    assert step * apart > width
    return step


def test_the_names_along_the_bottom_are_spaced_until_they_have_room(browser: Browser) -> None:
    app = WebApplication(build_main_view=_NamesMainView).create_starlette_app()
    with (
        _serve(app) as url,
        browser.new_context(base_url=url, viewport={"width": 500, "height": 900}) as context,
    ):
        page = context.new_page()
        page.goto("/")
        narrow = _step_of_names(page, "Pickups")
        assert narrow > 1
        assert _step_of_names(page, "Week") > 1
        assert _axis_texts(page, "Week")[1] == _STATIONS  # the rows' names, each one

        # a wider page, then a zoom, give room to the names between
        page.set_viewport_size({"width": 1280, "height": 900})
        page.wait_for_function(
            "() => [...ComposeUI.charts.drawn.values()].every(chart => chart.width > 600)"
        )
        assert _step_of_names(page, "Pickups") < narrow
        with _posted(page):
            _drag(_figure(page, "Pickups"), (5.8, 5), (11.2, 5))
        assert _axis_texts(page, "Pickups")[0] == _HOURS[6:12]


def _is_near(pixel: str, color: tuple[int, int, int]) -> bool:
    """Whether a canvas' pixel, as "r,g,b", is about `color`."""
    return all(
        abs(int(channel) - expected) <= 16 for channel, expected in zip(pixel.split(","), color)
    )


def test_reference_lines_are_drawn_in_their_styles_in_range(chart_pages_page: Page) -> None:
    chart_pages_page.goto("/chart")
    pressure = chart_pages_page.locator("figure").filter(has_text="Pressure")
    expect(pressure.locator("canvas")).to_have_count(1)

    # the y range, past the data to the lines' 4.6 and 0.6; then the pixels along their rows
    y_range, solid, dotted = pressure.locator("[data-chart]").evaluate(
        "element => { const chart = ComposeUI.charts.drawn.get(element); const box = chart.bbox;"
        " const row = value => {"
        "   const y = Math.round(chart.valToPos(value, 'y', true));"
        "   const pixels = chart.ctx.getImageData(box.left, y, box.width, 1).data;"
        "   const colors = [];"
        "   for (let i = 0; i < pixels.length; i += 4) colors.push(pixels.slice(i, i + 3).join());"
        "   return colors; };"
        " return [[chart.scales.y.min, chart.scales.y.max], row(4.6), row(0.6)]; }"
    )

    assert y_range[0] <= 0.6
    assert y_range[1] >= 4.6
    # its color, though blended where a line crosses it
    assert all(_is_near(pixel, (208, 48, 48)) for pixel in solid)
    green = [_is_near(pixel, (32, 128, 64)) for pixel in dotted]
    assert any(green)
    assert not all(green)  # dotted


def test_a_histogram_draws_each_bin_across_its_interval_and_shows_the_bin_hovered(
    chart_pages_page: Page, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(chartimage, "is_available", lambda: False)  # the page draws the image
    chart_pages_page.goto("/chart")
    durations = chart_pages_page.locator("figure").filter(has_text="Durations")
    expect(durations.locator("canvas")).to_have_count(1)
    plot = durations.locator("[data-chart]")
    pixel = (
        "(element, [x, y]) => { const chart = ComposeUI.charts.drawn.get(element);"
        " return chart.ctx.getImageData(Math.round(chart.valToPos(x, 'x', true)),"
        "   Math.round(chart.valToPos(y, 'y', true)), 1, 1).data.join(); }"
    )

    # the last bin, from 40 to 80 min, under both tops: as painted far from its start as
    # near it, and not as the plot over them (off the grid's lines)
    near, far = plot.evaluate(pixel, [45, 1]), plot.evaluate(pixel, [75, 1])
    assert far == near
    assert near != plot.evaluate(pixel, [45, 6.3])
    # the range reaches the last bin's end
    x_max = plot.evaluate("element => ComposeUI.charts.drawn.get(element).scales.x.max")
    assert x_max >= 80

    durations.scroll_into_view_if_needed()  # the mouse reaches only what the window shows
    x = plot.evaluate("element => ComposeUI.charts.drawn.get(element).valToPos(35, 'x')")
    durations.locator(".u-over").hover(position={"x": x, "y": 10})
    legend = durations.locator(".u-legend")
    # the bin under the cursor, rather than the x of the nearest bin's start, at 40
    expect(legend.locator(".u-series").first).to_contain_text("20.00 \u2013 40.00 min")
    before = legend.locator(".u-series").filter(has_text="Before")
    expect(before.locator(".u-value")).to_have_text("5.000")
    expect(legend.locator(".u-series").filter(has_text="After").locator(".u-value")).to_have_text(
        "7"
    )
    # no dot at a bin's start
    assert not any(dot.is_visible() for dot in durations.locator(".u-cursor-pt").all())

    box = durations.locator(".u-over").bounding_box()
    assert box is not None
    middle = box["y"] + box["height"] / 2

    def zoom(low: float, high: float) -> float:
        """Drag across the plot from `low` to `high` min; get the top of the y axis then."""
        left, right = (
            plot.evaluate(f"element => ComposeUI.charts.drawn.get(element).valToPos({x}, 'x')")
            for x in (low, high)
        )
        chart_pages_page.mouse.move(box["x"] + left, middle)
        chart_pages_page.mouse.down()
        chart_pages_page.mouse.move(box["x"] + right, middle, steps=5)
        chart_pages_page.mouse.up()
        chart_pages_page.wait_for_function(
            "([element, low]) => Math.abs(ComposeUI.charts.drawn.get(element).scales.x.min"
            " - low) < 1",
            arg=[plot.element_handle(), low],
        )
        return float(plot.evaluate("element => ComposeUI.charts.drawn.get(element).scales.y.max"))

    # from 15 to 50 min: the bin from 10 to 20, 9 high, shows whole, though it starts left
    # of the view, which the 7 of the bins starting in it would cut
    assert zoom(15, 50) >= 9
    durations.locator(".u-over").dblclick()  # all the bins again
    chart_pages_page.wait_for_function(
        "element => ComposeUI.charts.drawn.get(element).scales.x.max >= 80",
        arg=plot.element_handle(),
    )
    # from 45 to 75 min, inside the last bin: up to its top, 3, not the 9 of a bin outside
    assert 3 <= zoom(45, 75) < 9

    # the image of the zoom too: the bin's top in the upper part of its 1000 pixels' height,
    # the first colored pixel down its middle (the grid and the text are gray)
    with chart_pages_page.expect_download() as download_info:
        durations.get_by_role("button", name="Save Image (PNG)").click()
    top = chart_pages_page.evaluate(
        """async (bytes) => {
            const image = await createImageBitmap(new Blob([new Uint8Array(bytes)]));
            const canvas = new OffscreenCanvas(image.width, image.height);
            const context = canvas.getContext("2d");
            context.drawImage(image, 0, 0);
            const column = context.getImageData(image.width / 2, 0, 1, image.height).data;
            for (let row = 0; row < image.height; row++) {
                const [r, g, b] = column.slice(row * 4, row * 4 + 3);
                if (Math.max(r, g, b) - Math.min(r, g, b) > 40) return row;
            }
            return null;
        }""",
        list(Path(download_info.value.path()).read_bytes()),
    )
    assert top is not None
    assert top < 400

    # both hidden: the x under the cursor, in no bin drawn
    for name in ("Before", "After"):
        with _posted(chart_pages_page):
            legend.locator(".u-series .u-label").filter(has_text=name).click()
        expect(legend.locator(".u-off").filter(has_text=name)).to_have_count(1)
    durations.locator(".u-over").hover(position={"x": x, "y": 10})
    expect(legend.locator(".u-series").first).to_contain_text("min")
    expect(legend.locator(".u-series").first).not_to_contain_text("\u2013")


def test_a_step_series_holds_each_value_until_the_next_point(chart_pages_page: Page) -> None:
    chart_pages_page.goto("/chart")
    jobs = chart_pages_page.locator("figure").filter(has_text="Jobs")
    expect(jobs.locator("canvas")).to_have_count(1)
    plot = jobs.locator("[data-chart]")
    # the fill at 3.5 h: under 3 running, held from 2 h to 5 h; a line would be at 2.5
    held, under = plot.evaluate(
        "element => { const chart = ComposeUI.charts.drawn.get(element);"
        " const pixel = (x, y) => chart.ctx.getImageData("
        "   Math.round(chart.valToPos(x, 'x', true)), Math.round(chart.valToPos(y, 'y', true)),"
        "   1, 1).data.join();"
        " return [pixel(3.5, 2.8), pixel(3.5, 1.8)]; }"
    )
    assert held == under

    x = plot.evaluate("element => ComposeUI.charts.drawn.get(element).valToPos(4.8, 'x')")
    jobs.locator(".u-over").hover(position={"x": x, "y": 10})

    # the values held at 4.8 h, rather than those of the points nearest it, at 5 h
    legend = jobs.locator(".u-legend")
    # a count, as it is; a series not all whole keeps its trailing zeros
    expect(legend.locator(".u-series").filter(has_text="Running").locator(".u-value")).to_have_text(
        "3"
    )
    expect(legend.locator(".u-series").filter(has_text="Queued").locator(".u-value")).to_have_text(
        "1.000"
    )


def test_a_zoom_on_all_the_data_but_not_a_vertical_line_past_it_is_kept(
    chart_pages_page: Page,
) -> None:
    chart_pages_page.goto("/chart")
    jobs = chart_pages_page.locator("figure").filter(has_text="Jobs")
    expect(jobs.locator("canvas")).to_have_count(1)
    link = jobs.get_by_role("link", name="Save Image")
    # 0 h to the line's 10 h
    expect(link).to_have_attribute("href", re.compile(r"\?format=pdf&session=[0-9a-f]+$"))
    jobs.scroll_into_view_if_needed()  # the mouse reaches only what the window shows
    box = jobs.locator(".u-over").bounding_box()
    assert box is not None
    middle = box["y"] + box["height"] / 2

    # from 7 h to past the left edge: from 0 h, the data's first x, over all of it
    chart_pages_page.mouse.move(box["x"] + box["width"] * 0.7, middle)
    chart_pages_page.mouse.down()
    chart_pages_page.mouse.move(box["x"] - 30, middle, steps=5)
    chart_pages_page.mouse.up()

    expect(link).to_have_attribute("href", re.compile(r"&x_min=0&x_max="))


def _tab_of(page: Page) -> str:
    """Get the id of the session that the page's address names (a session per tab)."""
    expect(page).to_have_url(re.compile(r"\?tab="))
    return page.url.rsplit("?tab=", 1)[-1]


def test_a_copy_of_a_tab_moves_to_a_session_of_its_own_and_a_reload_keeps_its_own(
    tab_sessions_page: Page,
) -> None:
    tab_sessions_page.goto("/")
    tab = _tab_of(tab_sessions_page)
    tab_sessions_page.get_by_role("button", name="Add Curve").click()
    expect(tab_sessions_page.locator(".u-legend")).to_contain_text("D = 50 mm")

    # e.g. a duplicated tab, or the address pasted in a new tab
    copy = tab_sessions_page.context.new_page()
    copy.goto(tab_sessions_page.url)
    expect(copy).not_to_have_url(re.compile(re.escape(tab)))
    _tab_of(copy)
    tab_sessions_page.reload()

    expect(copy.get_by_role("button", name="Add Curve")).to_be_visible()
    expect(copy.locator(".u-legend")).not_to_contain_text("D = 50 mm")
    expect(tab_sessions_page).to_have_url(re.compile(re.escape(tab)))
    expect(tab_sessions_page.locator(".u-legend")).to_contain_text("D = 50 mm")


def test_a_tab_whose_address_a_copy_opened_on_another_page_keeps_its_own_page(
    browser: Browser,
) -> None:
    """The copy's load opened its address's page in the session: the tab copied reloads."""
    app = WebApplication(
        build_main_view=PagesMainView, settings=WebSettings(session_per_tab=True)
    ).create_starlette_app()
    with _serve(app) as url:
        context = browser.new_context(base_url=url)
        page = context.new_page()
        page.goto("/")
        inputs_address = page.url
        tab = _tab_of(page)
        with _posted(page):
            page.get_by_role("link", name="Results").click()
        expect(page.get_by_text("Total: 0")).to_be_visible()

        # e.g. a bookmark of its first page, opened while the tab is still open
        copy = context.new_page()
        with page.expect_event("load"):
            copy.goto(inputs_address)
        expect(copy).not_to_have_url(re.compile(re.escape(tab)))

        expect(page).to_have_url(re.compile(rf"/results\?tab={re.escape(tab)}$"))
        expect(page.get_by_text("Total: 0")).to_be_visible()
        with _posted(page):
            page.get_by_role("link", name="Inputs").click()
        expect(page.get_by_role("textbox")).to_be_visible()  # the session shows its page
        context.close()


def test_a_link_shows_its_page_in_the_tab_and_a_click_with_ctrl_opens_it_in_a_new_one(
    browser: Browser,
) -> None:
    app = WebApplication(
        build_main_view=LinksMainView, settings=WebSettings(session_per_tab=True)
    ).create_starlette_app()
    # the queries of the run's page loaded: Playwright 1.63 misses the `page` event of some
    # tabs that a click with Ctrl or by the middle button opens, which Chromium still loads
    loads: list[dict[str, list[str]]] = []
    loaded = threading.Condition()

    async def recording_loads(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] == "GET" and scope["path"] == "/run":
            with loaded:
                loads.append(parse_qs(scope["query_string"].decode()))
                loaded.notify_all()
        await app(scope, receive, send)

    def loaded_in_another_session(run: str, tab: str) -> bool:
        """Wait until a tab of another session than `tab` loads the page of `run`."""
        with loaded:
            return loaded.wait_for(
                lambda: any(
                    query.get("run") == [run] and query.get("tab", [tab]) != [tab]
                    for query in loads
                ),
                timeout=10,
            )

    with _serve(cast("Starlette", recording_loads)) as url:
        context = browser.new_context(base_url=url)
        page = context.new_page()
        page.goto("/runs")
        tab = _tab_of(page)
        trail = page.get_by_role("navigation", name="Breadcrumb")

        # with Ctrl, or by the middle button: a new tab, of a session of its own
        page.get_by_role("link", name="Results of 8").click(modifiers=["ControlOrMeta"])
        assert loaded_in_another_session("8", tab)
        page.get_by_role("link", name="Run 42").click(button="middle")
        assert loaded_in_another_session("42", tab)
        expect(page).to_have_url(re.compile(rf"/runs\?tab={re.escape(tab)}$"))  # left alone

        # a plain click: the page in this tab, its address in the history
        with _posted(page):
            page.get_by_role("link", name="Run 42").click()
        expect(page).to_have_url(re.compile(rf"/run\?run=42&tab={re.escape(tab)}$"))
        with _posted(page):
            page.get_by_role("link", name="Next run").click()
        expect(trail).to_contain_text("Run 43")
        page.go_back()
        expect(page).to_have_url(re.compile(rf"/run\?run=42&tab={re.escape(tab)}$"))
        expect(trail).to_contain_text("Run 42")

        # a copy of the tab moves to a session of its own, on the same page
        copy = context.new_page()
        with page.expect_event("load"):
            copy.goto(page.url)
        expect(copy).to_have_url(re.compile(r"/run\?run=42&tab="))
        expect(copy).not_to_have_url(re.compile(re.escape(tab)))

        with _posted(page):
            trail.get_by_role("link", name="Runs").click()
        expect(page).to_have_url(re.compile(rf"/runs\?tab={re.escape(tab)}$"))
        # the click with Ctrl on a cell's link selected no row: the server takes the posts in
        # order, so any select it posted came before
        expect(page.get_by_role("link", name="Results of 8")).to_be_visible()
        expect(page.locator("tr[aria-current=true]")).to_have_count(0)
        context.close()


def test_a_copy_of_a_tab_leaves_the_tab_the_file_that_it_has_not_fetched_yet(
    browser: Browser,
) -> None:
    app = WebApplication(
        build_main_view=ReportMainView, settings=WebSettings(session_per_tab=True)
    ).create_starlette_app()
    lost = threading.Event()
    fetched: list[str] = []

    async def losing_the_first_fetch(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["path"].startswith("/_composeui/download/"):
            if not lost.is_set():
                # the tab's fetch of its file fails on the way: its ticket stays unfetched
                lost.set()
                await PlainTextResponse("Lost", status_code=503)(scope, receive, send)
                return
            fetched.append(scope["path"])
        await app(scope, receive, send)

    with _serve(cast("Starlette", losing_the_first_fetch)) as url:
        context = browser.new_context(base_url=url)
        page = context.new_page()
        page.goto("/")
        page.get_by_role("button", name="Export", exact=True).click()
        assert lost.wait(10)

        copy = context.new_page()
        # the tab copied reloads, and fetches its file again: the copy left it alone
        with page.expect_download() as download:
            copy.goto(page.url)

        assert download.value.suggested_filename == "report é.csv"
        assert Path(download.value.path()).read_bytes() == b"a,b\n1,2\n"
        context.close()
    assert len(fetched) == 1  # the copy fetched nothing, before it moved


def test_with_a_session_per_tab_the_image_link_names_the_tab_in_each_format(
    tab_sessions_page: Page,
) -> None:
    pytest.importorskip("matplotlib")
    tab_sessions_page.goto("/")
    tab = _tab_of(tab_sessions_page)
    tab_sessions_page.get_by_role("button", name="Add Curve").click()
    # the answer draws the figure again, with its link in the first format
    expect(tab_sessions_page.locator(".u-legend")).to_contain_text("D = 50 mm")
    link = tab_sessions_page.get_by_role("link", name="Save Image")

    tab_sessions_page.get_by_label("Image format").select_option("svg")

    expect(link).to_have_attribute(
        "href", re.compile(rf"\?format=svg&session=[0-9a-f]+&tab={re.escape(tab)}")
    )
    with tab_sessions_page.expect_download() as download_info:
        link.click()
    assert "Flow Rate (L/s)" in Path(download_info.value.path()).read_text()


def test_the_image_link_follows_the_zoom_and_the_format(chart_page: Page) -> None:
    pytest.importorskip("matplotlib")
    chart_page.goto("/")
    chart_page.get_by_role("button", name="Add Curve").click()
    expect(chart_page.locator(".u-legend")).to_contain_text("D = 50 mm")
    link = chart_page.get_by_role("link", name="Save Image")
    # a plain link: its address names the page's session, which the route checks
    expect(link).to_have_attribute("href", re.compile(r"/image\?format=pdf&session=[0-9a-f]+$"))

    with _posted(chart_page):
        _drag_x(chart_page.locator("figure"), 0.5, 1)
    chart_page.get_by_label("Image format").select_option("svg")

    expect(link).to_have_attribute(
        "href", re.compile(r"\?format=svg&session=[0-9a-f]+&x_min=[\d.]+&x_max=[\d.]+&y_min=")
    )
    with chart_page.expect_download() as download_info:
        link.click()
    download = download_info.value
    assert download.suggested_filename == "Pressure Drop.svg"
    assert "Flow Rate (L/s)" in Path(download.path()).read_text()


def test_a_pie_chart_downloads_its_image_in_the_format_picked(browser: Browser) -> None:
    pytest.importorskip("matplotlib")
    with _serve(WebApplication(build_main_view=PiesMainView).create_starlette_app()) as url:
        context = browser.new_context(base_url=url)
        page = context.new_page()
        page.goto("/")
        expenses = page.locator("figure").filter(has_text="Expenses")
        expenses.get_by_label("Image format").select_option("svg")

        # the page stays: the answer is an attachment
        with page.expect_download() as download_info:
            expenses.get_by_role("button", name="Save Image").click()

        download = download_info.value
        assert download.suggested_filename == "Expenses.svg"
        assert "Other: 150 (15%)" in Path(download.path()).read_text()
        expect(expenses.locator("svg").first).to_be_visible()
        context.close()


def test_a_series_fill_color_paints_its_area_and_the_png_legend_keeps_its_line_color(
    chart_pages_page: Page, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(chartimage, "is_available", lambda: False)
    chart_pages_page.goto("/chart")
    jobs = chart_pages_page.locator("figure").filter(has_text="Jobs")
    expect(jobs.locator("canvas")).to_have_count(1)
    area = jobs.locator("[data-chart]").evaluate(
        "element => { const chart = ComposeUI.charts.drawn.get(element);"
        " return chart.ctx.getImageData(Math.round(chart.valToPos(3.5, 'x', true)),"
        "   Math.round(chart.valToPos(1.8, 'y', true)), 1, 1).data.slice(0, 3).join(); }"
    )
    assert _is_near(area, (192, 208, 240))

    def saved_colors() -> tuple[list[str], list[str]]:
        """Save the image: get the colors of its plot, and of its legend's row below it."""
        with chart_pages_page.expect_download() as download_info:
            jobs.get_by_role("button", name="Save Image (PNG)").click()
        plot, legend = chart_pages_page.evaluate(
            """async (bytes) => {
                const image = await createImageBitmap(new Blob([new Uint8Array(bytes)]));
                const canvas = new OffscreenCanvas(image.width, image.height);
                const context = canvas.getContext("2d");
                context.drawImage(image, 0, 0);
                const colorsOf = (top, height) => {
                    const data = context.getImageData(0, top, image.width, height).data;
                    const colors = new Set();
                    for (let i = 0; i < data.length; i += 4) {
                        colors.add(`${data[i]},${data[i + 1]},${data[i + 2]}`);
                    }
                    return [...colors];
                };
                return [colorsOf(0, image.height - 70), colorsOf(image.height - 70, 70)];
            }""",
            list(Path(download_info.value.path()).read_bytes()),
        )
        return plot, legend

    plot, legend = saved_colors()
    assert ("192,208,240" in plot, "32,64,128" in legend) == (True, True)
    assert "192,208,240" not in legend

    # hidden in the legend: not in the image
    with _posted(chart_pages_page):
        jobs.locator(".u-legend .u-label").filter(has_text="Running").click()
    expect(jobs.locator(".u-legend .u-off")).to_have_count(1)
    plot, legend = saved_colors()
    assert ("192,208,240" in plot, "32,64,128" in legend) == (False, False)


def test_without_matplotlib_the_page_draws_a_light_png(
    chart_page: Page, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(chartimage, "is_available", lambda: False)
    chart_page.emulate_media(color_scheme="dark")
    chart_page.goto("/")
    chart_page.get_by_role("button", name="Add Curve").click()
    expect(chart_page.locator(".u-legend")).to_contain_text("D = 50 mm")
    expect(chart_page.get_by_label("Image format")).to_have_count(0)

    with chart_page.expect_download() as download_info:
        chart_page.get_by_role("button", name="Save Image (PNG)").click()

    download = download_info.value
    assert download.suggested_filename == "Pressure Drop.png"
    content = Path(download.path()).read_bytes()
    assert struct.unpack(">II", content[16:24]) == (1600, 1000)
    # its corner's pixel: white, the light theme's, under the page's dark one
    corner = chart_page.evaluate(
        """async (bytes) => {
            const image = await createImageBitmap(new Blob([new Uint8Array(bytes)]));
            const canvas = new OffscreenCanvas(image.width, image.height);
            const context = canvas.getContext("2d");
            context.drawImage(image, 0, 0);
            return Array.from(context.getImageData(2, 2, 1, 1).data);
        }""",
        list(content),
    )
    assert corner == [255, 255, 255, 255]
    # the off-screen chart is gone
    expect(chart_page.locator("[data-chart-stage]")).to_have_count(0)
    expect(chart_page.locator(".uplot")).to_have_count(1)


#: a theme far from ComposeUI's, so each of its colors shows it took
_STUDIO_THEME = Theme(
    light=Palette(base_100="#fff8e7", base_content="#1a1a1a"),
    dark=Palette(base_100="#101820", base_content="#e8e8e8"),
    radius_box="0",
    font='"Studio Sans", sans-serif',
)


@pytest.fixture(scope="module")
def styled_base_url(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """Serve the hello app in a theme and a stylesheet of its own, with its font."""
    matplotlib = pytest.importorskip("matplotlib")
    folder = tmp_path_factory.mktemp("style")
    (folder / "fonts").mkdir()
    font = Path(matplotlib.get_data_path()) / "fonts" / "ttf" / "DejaVuSans.ttf"
    (folder / "fonts" / "studio.ttf").write_bytes(font.read_bytes())
    (folder / "studio.css").write_text(
        '@font-face { font-family: "Studio Sans"; src: url("fonts/studio.ttf"); }\n'
        '[data-cui="header"] { border-bottom-width: 4px; }\n'
    )
    style = WebStyle(theme=_STUDIO_THEME, folder=folder, stylesheets=("studio.css",))
    app = WebApplication(build_main_view=HelloMainView, style=style)
    with _serve(app.create_starlette_app()) as url:
        yield url


def test_an_app_s_theme_font_and_stylesheet_restyle_the_page(
    browser: Browser, styled_base_url: str
) -> None:
    context = browser.new_context(base_url=styled_base_url)
    page = context.new_page()
    card = page.locator('[data-cui="card"]')
    # the page and its boxes on one surface: the page's background
    body = page.locator("body")

    def style(locator: Locator, name: str) -> object:
        return locator.evaluate(f"element => getComputedStyle(element).{name}")

    page.emulate_media(color_scheme="light")
    page.goto("/")
    assert style(body, "backgroundColor") == "rgb(255, 248, 231)"
    assert style(card, "color") == "rgb(26, 26, 26)"
    assert style(card, "borderRadius") == "0px"
    assert style(page.locator('[data-cui="header"]'), "borderBottomWidth") == "4px"
    # the font of the app's folder, loaded under the page's policy
    assert page.evaluate("document.fonts.load('16px \"Studio Sans\"').then(fonts => fonts.length)")
    assert str(style(page.locator("body"), "fontFamily")).startswith('"Studio Sans"')

    # its dark colors, picked by the Theme menu, then by the browser's preference
    page.get_by_role("button", name="Theme").click()
    page.get_by_role("button", name="Dark").click()
    assert style(body, "backgroundColor") == "rgb(16, 24, 32)"
    assert style(card, "borderRadius") == "0px"
    page.get_by_role("button", name="Theme").click()
    page.get_by_role("button", name="System").click()
    assert style(body, "backgroundColor") == "rgb(255, 248, 231)"
    page.emulate_media(color_scheme="dark")
    assert style(card, "color") == "rgb(232, 232, 232)"
    context.close()


@pytest.fixture(scope="module")
def batman_base_url() -> Iterator[str]:
    """Serve the app of colored series that a click reaches, for the whole module."""
    with _serve(WebApplication(build_main_view=BatmanMainView).create_starlette_app()) as url:
        yield url


def test_a_click_on_the_chart_reaches_the_app(browser: Browser, batman_base_url: str) -> None:
    context = browser.new_context(base_url=batman_base_url)
    page = context.new_page()
    page.goto("/")
    over = page.locator(".u-over")
    expect(over).to_have_count(1)
    chart = "ComposeUI.charts.drawn.values().next().value"
    point = page.evaluate(
        f"(() => {{ const chart = {chart};"
        " return [chart.valToPos(0, 'x'), chart.valToPos(0, 'y')]; })()"
    )
    zoom = f"(() => {{ const x = {chart}.scales.x; return [x.min, x.max]; }})()"
    clicks: list[str] = []

    def record(request: PageRequest) -> None:
        if request.method == "POST" and "event=click" in (request.post_data or ""):
            clicks.append(request.url)

    page.on("request", record)
    with _posted(page):
        over.click(position={"x": point[0], "y": point[1]})
    expect(page.get_by_text("I'm Batman")).to_be_visible()

    # a hand moving a little as it clicks: still a click, not a zoom
    box = over.bounding_box()
    assert box is not None
    shown = page.evaluate(zoom)
    with _posted(page):
        page.mouse.move(box["x"] + point[0], box["y"] + point[1])
        page.mouse.down()
        page.mouse.move(box["x"] + point[0] + 2, box["y"] + point[1] + 1)
        page.mouse.up()
    assert page.evaluate(zoom) == shown

    # dragging zooms, and posts no click
    page.mouse.move(box["x"] + 10, box["y"] + 10)
    page.mouse.down()
    page.mouse.move(box["x"] + 200, box["y"] + 10, steps=5)
    page.mouse.up()
    assert page.evaluate(zoom) != shown
    # then a click, answered: a click the drag posted would have been sent before it
    with _posted(page):
        over.click(position={"x": point[0], "y": point[1]})
    assert len(clicks) == 3
    context.close()


def test_the_legend_stays_put_while_the_cursor_moves(chart_page: Page) -> None:
    chart_page.goto("/")
    chart_page.get_by_role("button", name="Add Curve").click()
    chart_page.get_by_role("button", name="Add Measurements").click()
    legend = chart_page.locator(".u-legend")
    expect(legend).to_contain_text("Measured, D = 50 mm")
    box = chart_page.locator(".u-over").bounding_box()
    assert box is not None

    def hover(share: float) -> list[float]:
        """Hover the plot at `share` of its width; get where each legend entry starts."""
        # uPlot shows the cursor's values as it handles the move, which `move` waits for
        chart_page.mouse.move(box["x"] + box["width"] * share, box["y"] + box["height"] / 2)
        lefts: list[float] = legend.locator(".u-series").evaluate_all(
            "rows => rows.map(row => row.getBoundingClientRect().left)"
        )
        return lefts

    # values of fewer and more digits, and none (a measurement's x not under the cursor)
    shares = (0.02, 0.5, 0.97)
    for share in shares:
        hover(share)
    first = [hover(share) for share in shares]
    again = [hover(share) for share in shares]

    assert first[0] == first[1] == first[2] == again[0]
    # trailing zeros kept: the same digits wherever the cursor is
    expect(legend).to_contain_text(re.compile(r"\d\.\d{3} L/s|\d{2}\.\d{2} L/s"))


def test_the_plot_is_drawn_as_tall_as_the_chart_s_height(
    browser: Browser, batman_base_url: str
) -> None:
    context = browser.new_context(base_url=batman_base_url)
    page = context.new_page()
    page.goto("/")

    canvas = page.locator("figure canvas")
    expect(canvas).to_have_count(1)
    # the plot's element, its axes in it with the canvas
    box = page.locator("[data-chart]").bounding_box()
    assert box is not None
    assert box["height"] == 420
    context.close()


def test_typing_in_a_table_s_search_keeps_the_caret_while_its_rows_update(
    rooms_page: Page,
) -> None:
    page = rooms_page
    page.goto("/")
    search = page.get_by_label("Search", exact=True)
    with _posted(page):
        search.press_sequentially("Bdroom")
    expect(page.get_by_text("No rows match the filters")).to_be_visible()
    search.press("Home")
    search.press("ArrowRight")
    with _posted(page):
        search.press("e")
    expect(page.get_by_role("row").filter(has_text="Bedroom")).to_have_count(1)
    expect(page.get_by_role("row").filter(has_text="Hall")).to_have_count(0)
    expect(page.get_by_text("1 of 4")).to_be_visible()
    expect(search).to_have_value("Bedroom")
    expect(search).to_be_focused()
    expect(search).to_have_js_property("selectionStart", 2)


@define_view
class _MeasuredRoomsMainView(SortedRoomsMainView):
    """The sorted rooms, whose temperatures change without the user searching them."""

    measure: ButtonView = child(ButtonView, text="Measure")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.measures = 0
        self.measure.clicked.connect(self._measure)

    def _measure(self) -> None:
        self.measures += 1
        self.rooms.records = [
            attrs.evolve(room, temperature=30 + self.measures) for room in self.rooms.records
        ]


def test_a_table_s_search_keeps_what_the_user_types_as_new_rows_come(browser: Browser) -> None:
    with _page_of(browser, _MeasuredRoomsMainView()) as page:
        search = page.get_by_label("Search", exact=True)
        clear = page.get_by_role("button", name="Clear the search")
        rows = page.get_by_role("row")
        posts: list[str] = []
        page.on("request", lambda request: posts.append(request.post_data or ""))
        _pause_clock(page)
        held = _hold_the_first(page)
        page.get_by_role("button", name="Measure").click()
        _wait_for_held(page, held, 1)
        search.press_sequentially("Bdroom")
        search.press("Home")
        search.press("ArrowRight")  # not posted yet: the clock is stopped

        _let_go(page, held, is_paused=True)
        expect(rows.filter(has_text="31")).to_have_count(4)
        expect(search).to_have_value("Bdroom")
        expect(search).to_be_focused()
        expect(search).to_have_js_property("selectionStart", 1)
        expect(clear).to_be_visible()

        search.press("e")
        with _received(page):
            search.press("Enter")  # at once
        expect(rows.filter(has_text="31")).to_have_count(1)
        expect(search).to_have_value("Bedroom")

        # emptied by its button while the rows that the search found are on their way
        page.unroute("**/_composeui/widget/**")
        held = _hold_the_first(page)
        page.get_by_role("button", name="Measure").click()
        _wait_for_held(page, held, 1)
        with _received(page):
            clear.click()
        _let_go(page, held, is_paused=True)
        expect(rows.filter(has_text="32")).to_have_count(4)
        expect(search).to_have_value("")
        expect(clear).to_be_hidden()
        page.clock.run_for(1000)
        # each text once: a user who leaves the search posts nothing more
        searches = [parse_qs(post, keep_blank_values=True).get("search") for post in posts]
        assert [search for search in searches if search is not None] == [["Bedroom"], [""]]


def test_enter_in_a_table_s_search_posts_again_a_text_that_the_network_lost(
    browser: Browser,
) -> None:
    with _page_of(browser, _MeasuredRoomsMainView()) as page:
        search = page.get_by_label("Search", exact=True)
        _pause_clock(page)
        search.press_sequentially("Bedroom")
        with _cut(page), _received(page):
            search.press("Enter")
        with _received(page):
            search.press("Enter")
        expect(page.get_by_text("1 of 4")).to_be_visible()


def test_a_table_s_filter_editor_keeps_what_the_user_fills_in_as_new_rows_come(
    browser: Browser,
) -> None:
    main_view = _MeasuredRoomsMainView()
    with _page_of(browser, main_view) as page:
        measure = page.get_by_role("button", name="Measure")
        value = page.get_by_label("Value", exact=True)
        with _posted(page):
            page.get_by_role("button", name="+ Filter").click()
        page.get_by_title("Regular expression").click()  # drawn as a button
        # through a swap, another, and one after the server refused the value
        for measure_number, text in enumerate(("^Bdroom", "^Bedroom(", "^Bedroom"), start=1):
            held = _hold_the_first(page)
            measure.click()
            _wait_for_held(page, held, 1)
            value.fill(text)
            value.press("Home")
            _let_go(page, held)
            page.unroute("**/_composeui/widget/**")
            rows = page.get_by_role("row").filter(has_text=str(30 + measure_number))
            expect(rows).to_have_count(4)
            expect(value).to_have_value(text)
            expect(value).to_be_focused()
            expect(value).to_have_js_property("selectionStart", 0)
            expect(page.get_by_label("Regular expression")).to_be_checked()
            if text == "^Bedroom(":
                with _posted(page):
                    value.press("Enter")
                expect(value).to_have_attribute("aria-invalid", "true")

        # the user types elsewhere, with the editor open
        search = page.get_by_label("Search", exact=True)
        held = _hold_the_first(page)
        measure.click()
        _wait_for_held(page, held, 1)
        search.press_sequentially("B")
        _let_go(page, held)
        page.unroute("**/_composeui/widget/**")
        expect(page.get_by_role("row").filter(has_text="34")).not_to_have_count(0)
        expect(search).to_be_focused()
        search.press("Backspace")

        with _posted(page):
            value.press("Enter")
        expect(page.get_by_title("Edit the filter")).to_be_visible()
        expect(page.get_by_role("row").filter(has_text="34")).to_have_count(1)
        assert main_view.rooms.filters == {0: "/^Bedroom/"}

        # another filter's editor doesn't keep the text of the one it replaces
        with _posted(page):
            page.get_by_role("button", name="+ Filter").click()
        value.fill("Hall")
        with _posted(page):
            page.get_by_title("Edit the filter").click()
        expect(value).to_have_value("^Bedroom")
        value.fill("^Hall")
        with _posted(page):
            page.get_by_title("Edit the filter").click()  # opened again
        expect(value).to_have_value("^Bedroom")


def test_a_table_s_search_button_or_escape_empties_it_and_shows_every_row(rooms_page: Page) -> None:
    page = rooms_page
    page.goto("/")
    search = page.get_by_label("Search", exact=True)
    clear = page.get_by_role("button", name="Clear the search")
    expect(clear).to_be_hidden()
    with _posted(page):
        search.press_sequentially("Bdroom")
    expect(page.get_by_text("No rows match the filters")).to_be_visible()
    expect(clear).to_be_visible()

    with _posted(page):
        clear.click()
    expect(page.get_by_role("row").filter(has_text="Hall")).to_have_count(1)
    expect(search).to_have_value("")
    expect(search).to_be_focused()
    expect(clear).to_be_hidden()

    # Chromium's own Escape still empties it, its own clear button hidden (`app.css`)
    with _posted(page):
        search.press_sequentially("Bdroom")
    expect(clear).to_be_visible()
    with _posted(page):
        search.press("Escape")
    expect(page.get_by_role("row").filter(has_text="Hall")).to_have_count(1)
    expect(search).to_have_value("")
    expect(clear).to_be_hidden()


def test_the_filter_editor_marks_a_value_it_can_t_take_and_focuses_the_chip_it_adds(
    rooms_page: Page,
) -> None:
    page = rooms_page
    page.goto("/")
    add_filter = page.get_by_role("button", name="+ Filter")
    with _posted(page):
        add_filter.click()
    value = page.get_by_label("Value")
    expect(value).to_be_focused()
    # the hint follows the column picked
    page.get_by_label("Column").select_option(label="Temperature")
    expect(value).to_have_attribute("placeholder", ">=20, 18..24")

    with _posted(page):
        value.press_sequentially("warm")
        value.press("Enter")
    expect(page.get_by_text('"warm" isn\'t a number')).to_be_visible()
    expect(value).to_have_attribute("aria-invalid", "true")
    expect(value).to_be_focused()

    value.fill("")
    with _posted(page):
        value.press_sequentially(">=20")
        value.press("Enter")
    chip = page.get_by_role("button", name="Temperature: >=20")
    expect(page.get_by_role("row").filter(has_text="Hall")).to_have_count(0)
    # the filter's chip has the focus: Enter opens it again
    expect(chip).to_be_focused()
    with _posted(page):
        page.keyboard.press("Enter")
    expect(value).to_have_value(">=20")

    # Escape closes the editor, changing nothing, the focus on "+ Filter"
    expect(value).to_be_focused()
    with _posted(page):
        value.press("Escape")
    expect(value).to_have_count(0)
    expect(add_filter).to_be_focused()
    expect(chip).to_be_visible()


def test_a_table_s_body_swapped_with_another_table_leaves_that_one_whole(
    rooms_page: Page,
) -> None:
    page = rooms_page
    page.goto("/")
    with _posted(page):
        page.get_by_role("row").filter(has_text="Hall").click()
    expect(page.get_by_role("cell", name="1 selected")).to_be_visible()
    # hiding the hall deselects it: the rooms' body, then the notes whole, in one answer
    with _posted(page):
        page.get_by_label("Search", exact=True).press_sequentially("room")
    expect(page.get_by_role("cell", name="0 selected")).to_be_visible()
    expect(page.get_by_role("columnheader", name="Note")).to_be_visible()
    expect(page.get_by_role("row").filter(has_text="Bedroom")).to_have_count(1)


def test_the_filter_editor_s_toggle_shows_for_text_and_hints_at_a_pattern(
    rooms_page: Page,
) -> None:
    page = rooms_page
    page.goto("/")
    with _posted(page):
        page.get_by_role("button", name="+ Filter").click()
    value, pattern = page.get_by_label("Value"), page.get_by_label("Regular expression")
    expect(value).to_have_attribute("placeholder", "contains, =exact, start*, !not")
    page.get_by_title("Regular expression").click()  # the button drawing the checkbox
    expect(pattern).to_be_checked()
    expect(value).to_have_attribute("placeholder", "a regular expression, as Room [1-3]")
    # a number column takes comparisons, not a pattern
    page.get_by_label("Column").select_option(label="Temperature")
    expect(page.get_by_title("Regular expression")).to_be_hidden()
    expect(value).to_have_attribute("placeholder", ">=20, 18..24")
    page.get_by_label("Column").select_option(label="Room")
    with _posted(page):
        value.press_sequentially("^(hall|attic)$")
        value.press("Enter")
    expect(page.get_by_role("button", name="Room matches ^(hall|attic)$")).to_be_focused()
    expect(page.get_by_role("row").filter(has_text="kitchen")).to_have_count(0)
    expect(page.get_by_role("row").filter(has_text="Attic")).to_have_count(1)


def test_a_large_table_draws_the_rows_scrolled_to_keeping_the_focus(
    million_page: Page,
) -> None:
    page = million_page
    page.goto("/")
    # the row at position 3 holds 2 * 2
    row = page.get_by_role("row").filter(has=page.get_by_role("cell", name="4", exact=True))
    with _posted(page):
        row.click()
    expect(row).to_have_attribute("aria-current", "true")
    expect(row).to_be_focused()
    half = page.get_by_role("button", name="Half")
    with _posted(page):
        half.click()
    expect(page.locator("th[aria-sort=ascending]")).to_have_count(1)
    expect(half).to_be_focused()

    frame = page.locator("[data-virtual-scroll]")
    frame.hover()
    with _posted(page):
        page.mouse.wheel(0, 40_000)
    # the rows drawn cover the frame, wherever it was scrolled to, and it stays there
    top = frame.evaluate("frame => frame.scrollTop")
    assert top > 0
    page.wait_for_function(
        """frame => {
            const rows = frame.querySelectorAll("tr[data-window-row]");
            const view = frame.getBoundingClientRect();
            const head = frame.querySelector("thead").getBoundingClientRect().height;
            return rows.length > 0
                && rows[0].getBoundingClientRect().top <= view.top + head
                && rows[rows.length - 1].getBoundingClientRect().bottom >= view.bottom;
        }""",
        arg=frame.element_handle(),
    )
    assert frame.evaluate("frame => frame.scrollTop") == top
    first = page.locator("tr[data-window-row]").first.get_attribute("aria-rowindex")
    assert first is not None
    assert int(first) > 1_000


def test_a_large_table_s_hidden_row_numbers_take_no_place_and_stay_the_rows_headers(
    browser: Browser,
) -> None:
    class _UnnumberedApp(WebApplication[MillionRowsMainView]):
        @override
        def setup_session(self, main_view: MillionRowsMainView) -> None:
            main_view.table.shows_row_numbers = False

    app = _UnnumberedApp(build_main_view=MillionRowsMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        frame = page.locator("[data-virtual-scroll]")
        row = page.locator("tr[data-window-row]").nth(3)
        expect(row.get_by_role("rowheader")).to_have_text("4")

        # each column under its header, the first at the frame's edge, the last at the other
        def edges(cells: Locator) -> list[tuple[float, float]]:
            boxes = [cell.bounding_box() for cell in cells.all()]
            return [(box["x"], box["x"] + box["width"]) for box in boxes if box is not None]

        columns = edges(frame.get_by_role("columnheader"))
        assert edges(row.get_by_role("cell")) == columns
        assert len(columns) == 2
        inside = frame.evaluate(
            "frame => { const left = frame.getBoundingClientRect().left + frame.clientLeft;"
            " return [left, left + frame.clientWidth]; }"
        )
        assert [columns[0][0], columns[-1][1]] == pytest.approx(inside, abs=1)

        # nor do they come with the text of the rows that the user selects
        first, last = (row.get_by_role("cell").nth(column).bounding_box() for column in (0, 1))
        assert first is not None
        assert last is not None
        middle = first["y"] + first["height"] / 2
        page.mouse.move(first["x"] + 1, middle - first["height"])  # the row above
        page.mouse.down()
        page.mouse.move(last["x"] + last["width"] - 2, middle)
        page.mouse.up()
        assert page.evaluate("getSelection().toString()").split() == ["4", "1.0", "6", "1.5"]


#: counts the requests whose answers don't show yet
_COUNTS_REQUESTS = """
  window.underWay = 0;
  document.addEventListener("htmx:before:request", event => {
    window.underWay += 1;
    event.detail.ctx.xhr.addEventListener(
      window.ComposeUI.ANSWER_SHOWN, () => { window.underWay -= 1; });
  });
"""


@pytest.mark.parametrize("activates_on_click", [False, True])
def test_a_double_click_whose_first_click_gave_new_rows_opens_the_row_it_selected(
    browser: Browser, *, activates_on_click: bool
) -> None:
    app = _PlacesApp(activates_on_click=activates_on_click, reverses=True)
    with _serve(app.create_starlette_app()) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.add_init_script(_COUNTS_REQUESTS)
        page.goto("/")
        lake = page.get_by_role("row").filter(has_text="Lake")
        box = lake.get_by_text("Lake").bounding_box()
        assert box is not None
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)

        # the first click's answer reverses the rows: the second lands on the bay's row
        with _posted(page):
            page.mouse.down()
            page.mouse.up()
        expect(page.get_by_role("row").nth(3)).to_contain_text("Lake")
        page.mouse.down(click_count=2)
        page.mouse.up(click_count=2)
        expect(page.locator("footer")).to_have_text("Opened Lake (1)")
        # the second click posted no select: none waits for its answer, which would show
        # the bay selected
        page.wait_for_function("() => window.underWay === 0")
        expect(lake).to_have_attribute("aria-current", "true")


def test_a_double_click_whose_first_click_gave_new_rows_edits_no_cell(browser: Browser) -> None:
    app = _PlacesApp(reverses=True)
    with _serve(app.create_starlette_app()) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.add_init_script(_COUNTS_REQUESTS)
        page.goto("/")
        lake = page.get_by_role("row").filter(has_text="Lake")
        lake.get_by_text("Calm").hover()

        # the first click's answer reverses the rows: the second lands on the bay's note
        with _posted(page):
            page.mouse.down()
            page.mouse.up()
        expect(page.get_by_role("row").nth(3)).to_contain_text("Lake")
        with _posted(page):
            page.mouse.down(click_count=2)
            page.mouse.up(click_count=2)
        page.wait_for_function("() => window.underWay === 0")
        expect(page.get_by_label("Note")).to_have_count(0)
        expect(lake).to_have_attribute("aria-current", "true")

        # selected already, its rows stay: F2, then a double click, edit its own note
        lake.focus()
        page.keyboard.press("F2")
        expect(lake.get_by_label("Note")).to_be_focused()
        page.keyboard.press("Escape")
        expect(page.get_by_label("Note")).to_have_count(0)
        lake.get_by_text("Calm").dblclick()
        expect(lake.get_by_label("Note")).to_be_focused()


def test_a_double_click_edits_its_cell_once_new_rows_left_its_row_as_it_was(
    browser: Browser,
) -> None:
    class CountingApp(WebApplication[EditableTableMainView]):
        @override
        def setup_session(self, main_view: EditableTableMainView) -> None:
            places = main_view.places

            def change_harbour(rows: list[int]) -> None:
                places.rows = [places.rows[0], ["Harbour", f"Seen {len(rows)}"]]

            places.selection_changed.connect(change_harbour)

    app = CountingApp(build_main_view=EditableTableMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        page.get_by_text("Calm").hover()
        with _posted(page):
            page.mouse.down()
            page.mouse.up()
        expect(page.get_by_text("Seen 1")).to_be_visible()  # the new rows shown
        page.mouse.down(click_count=2)
        page.mouse.up(click_count=2)
        expect(page.get_by_label("Note")).to_have_value("Calm")


def test_enter_opens_its_row_in_a_table_selecting_several(browser: Browser) -> None:
    app = _PlacesApp(selection_mode=SelectionMode.MULTIPLE).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        harbour = page.get_by_role("row").filter(has_text="Harbour")

        # the page posts the version of the rows it shows: the server opens the row posted,
        # not a row selected, of which there can be several
        harbour.focus()
        with _posted(page):
            page.keyboard.press("Enter")
        expect(page.locator("footer")).to_have_text("Opened Harbour (1)")
        expect(harbour).to_have_attribute("aria-selected", "true")


def test_a_double_click_selects_its_row_once_in_a_table_selecting_several(
    browser: Browser,
) -> None:
    app = _PlacesApp(selection_mode=SelectionMode.MULTIPLE).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        lake, harbour = (
            page.get_by_role("row").filter(has_text=name) for name in ("Lake", "Harbour")
        )
        # the server answers in order: a selection that the second click posted would be handled
        # once the row is open, or the note's field shown
        lake.get_by_text("Lake").dblclick()
        expect(page.locator("footer")).to_have_text("Opened Lake (1)")
        expect(lake).to_have_attribute("aria-selected", "true")
        harbour.get_by_role("gridcell").nth(1).dblclick()
        expect(harbour.get_by_label("Note")).to_be_focused()
        expect(harbour).to_have_attribute("aria-selected", "true")


def test_a_double_click_s_second_click_on_another_row_selects_the_row_that_it_opens(
    browser: Browser,
) -> None:
    app = _PlacesApp(selection_mode=SelectionMode.MULTIPLE).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        page.get_by_text("Lake").click()
        # as when the table moves under the pointer between the two clicks
        page.get_by_text("Harbour").hover()
        page.mouse.down(click_count=2)
        page.mouse.up(click_count=2)

        expect(page.locator("footer")).to_have_text("Opened Harbour (1)")
        expect(page.locator("tr[aria-selected=true]")).to_have_count(2)


@pytest.mark.parametrize("is_large", [False, True])
def test_shift_selects_a_range_of_rows_by_click_and_by_key_and_no_text(
    browser: Browser, *, is_large: bool
) -> None:
    app = WebApplication(build_main_view=_RowsMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        table = page.get_by_role("table").or_(page.get_by_role("grid")).nth(1 if is_large else 0)
        rows = table.locator("tr[data-activate]")
        selected = table.get_by_role("row", selected=True)

        with _posted(page):
            rows.nth(1).get_by_text("Row 1").click()
        rows.nth(4).get_by_text("Row 4").hover()
        page.keyboard.down("Shift")
        page.mouse.down()
        assert page.evaluate("getSelection().toString()") == ""  # before the answer's swap
        with _posted(page):
            page.mouse.up()
        page.keyboard.up("Shift")
        expect(selected).to_have_count(4)

        # the click gave its row the focus, which goes on by key; Shift+Space scrolls nothing
        expect(rows.nth(4)).to_be_focused()
        rows.nth(40).focus()
        scrolls = "[...document.querySelectorAll('*')].map(e => e.scrollTop).filter(top => top > 0)"
        before = page.evaluate(scrolls)
        assert len(before) > 0  # the key would scroll up
        with _posted(page):
            page.keyboard.press("Shift+Space")
        expect(selected).to_have_count(40)
        assert page.evaluate(scrolls) == before


@define_view
class _LongTableMainView(MainView):
    table: TableView = child(
        TableView,
        headers=["Name"],
        rows=[[f"Row {row}"] for row in range(60)],
        selection_mode=SelectionMode.MULTIPLE,
    )


def test_a_click_on_a_row_of_a_long_table_leaves_the_page_where_it_is(browser: Browser) -> None:
    app = WebApplication(build_main_view=_LongTableMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        row = page.get_by_role("row", name="Row 20", exact=True)
        row.scroll_into_view_if_needed()
        before = page.evaluate("scrollY")
        assert before > 0

        with _posted(page):
            row.click()
        expect(row).to_have_attribute("aria-selected", "true")
        assert page.evaluate("scrollY") == before


def test_a_large_table_s_row_opens_on_a_double_click_or_enter_once_selected(
    million_page: Page,
) -> None:
    page = million_page
    page.goto("/")
    rows = page.locator("tr[data-window-row]")
    status_bar = page.locator("footer")

    with _posted(page):
        rows.nth(3).dblclick()
    expect(status_bar).to_have_text("Opened row 3")
    expect(rows.nth(3)).to_have_attribute("aria-current", "true")

    rows.nth(5).focus()
    with _posted(page):
        page.keyboard.press("Enter")
    expect(status_bar).to_have_text("Opened row 5")
    expect(rows.nth(5)).to_have_attribute("aria-current", "true")


def test_a_large_table_scrolled_past_its_rows_shows_the_rows_its_scroll_bar_stands_for(
    million_page: Page,
) -> None:
    page = million_page
    page.goto("/")
    frame = page.locator("[data-virtual-scroll]")
    height = page.locator("tr[data-window-row]").first.evaluate(
        "row => row.getBoundingClientRect().height"
    )
    frame.hover()
    # about 10 rows' heights past the 100 rows drawn, where a row's height stands for 2.5:
    # mid-row, not at a row's edge
    with _posted(page):
        page.mouse.wheel(0, 110.2 * height)
    top = frame.evaluate("frame => frame.scrollTop")
    expected = int(100 + (top - 100 * height) / height * 2.5)

    under_headers = frame.evaluate(
        """frame => {
            const view = frame.getBoundingClientRect();
            const head = frame.querySelector("thead").getBoundingClientRect().height;
            const row = document.elementFromPoint(view.left + 20, view.top + head + 2)
                .closest("tr[data-window-row]");
            return row === null ? null : Number(row.getAttribute("aria-rowindex")) - 2;
        }"""
    )
    assert under_headers == expected
    assert frame.evaluate("frame => frame.scrollTop") == top  # the frame didn't jump


class _PagedMillionApp(WebApplication[MillionRowsPageMainView]):
    """A large table on a page; a row selected names itself in the title of its box."""

    def __init__(self) -> None:
        super().__init__(build_main_view=MillionRowsPageMainView)

    @override
    def setup_session(self, main_view: MillionRowsPageMainView) -> None:
        box = main_view.router.rows.box

        def name_row(ids: object) -> None:
            box.title = f"Selected {ids}"  # draws the box again, with the table

        box.table.selection_changed.connect(name_row)


@pytest.fixture(scope="module")
def paged_million_base_url() -> Iterator[str]:
    """Serve an app with a large table on a page, for the whole module."""
    with _serve(_PagedMillionApp().create_starlette_app()) as url:
        yield url


@pytest.fixture
def scrolled_page(browser: Browser, paged_million_base_url: str) -> Iterator[Page]:
    """Open the large table's page, and scroll the table far, in a session of its own."""
    with browser.new_context(base_url=paged_million_base_url) as context:
        page = context.new_page()
        page.goto("/rows")
        page.locator("[data-virtual-scroll]").hover()
        with _posted(page):
            page.mouse.wheel(0, 400_000)
        _wait_for_rows(page, 400_000)
        yield page


def _wait_for_rows(page: Page, top: int) -> None:
    """Wait for the large table to be scrolled to `top`, its rows covering its frame.

    Within a row's height: a row that takes the focus, cut by the frame, scrolls whole into view.
    """
    page.wait_for_function(
        """top => {
            const frame = document.querySelector("[data-virtual-scroll]");
            if (frame === null || Math.abs(frame.scrollTop - top) > 40) return false;
            const rows = frame.querySelectorAll("tr[data-window-row]");
            const view = frame.getBoundingClientRect();
            const border = frame.clientTop;
            const head = frame.querySelector("thead").getBoundingClientRect().height;
            return view.height > 0 && rows.length > 0
                && rows[0].getBoundingClientRect().top <= view.top + border + head
                && rows[rows.length - 1].getBoundingClientRect().bottom >= view.bottom - border;
        }""",
        arg=top,
    )


@pytest.mark.parametrize("returns_by", ["its link", "a reload"])
def test_a_large_table_comes_back_where_the_user_scrolled_it(
    scrolled_page: Page, returns_by: str
) -> None:
    page = scrolled_page
    if returns_by == "its link":
        page.get_by_role("link", name="Notes").click()
        expect(page.locator("[data-virtual-scroll]")).to_be_hidden()
        page.get_by_role("link", name="Rows").click()
    else:
        page.reload()

    _wait_for_rows(page, 400_000)


class _LeftPagesApp(WebApplication[LeftPagesMainView]):
    """Pages whose widgets go once the user left them for two others, one with a large table."""

    def __init__(self) -> None:
        super().__init__(build_main_view=LeftPagesMainView, settings=WebSettings(kept_pages=2))
        self.views: list[LeftPagesMainView] = []

    @override
    def setup_session(self, main_view: LeftPagesMainView) -> None:
        main_view.router.pipe.readings.source = MillionSource()
        self.views.append(main_view)


def _show_by_links(page: Page, *names: str) -> None:
    """Show the pages of `names` by their links, each shown before the next one."""
    for name in names:
        page.get_by_role("link", name=name).click()
        expect(page.get_by_role("link", name=name)).to_have_attribute("aria-current", "page")


def test_a_large_table_whose_widgets_were_freed_comes_back_where_it_was_scrolled(
    browser: Browser,
) -> None:
    """The page's script keeps the place by the widget's id, its settings and its source."""
    app = _LeftPagesApp()
    with (
        _serve(app.create_starlette_app()) as base_url,
        browser.new_context(base_url=base_url) as context,
    ):
        page = context.new_page()
        page.goto("/pipe")
        page.locator("[data-virtual-scroll]").hover()
        with _posted(page):
            page.mouse.wheel(0, 400_000)
        _wait_for_rows(page, 400_000)

        _show_by_links(page, "Pump", "Help")
        (main_view,) = app.views
        assert main_view.router.pipe.readings.renderer is None
        _show_by_links(page, "Pipe")

        _wait_for_rows(page, 400_000)


def test_a_text_editor_left_with_its_page_and_back_still_numbers_its_lines(
    browser: Browser,
) -> None:
    """The editor that left the page has no size any more, which the page's script observes."""
    app = _LeftPagesApp()
    with (
        _serve(app.create_starlette_app()) as base_url,
        browser.new_context(base_url=base_url) as context,
    ):
        page = context.new_page()
        page.goto("/pipe")
        _show_by_links(page, "Pump", "Pipe")  # `_no_browser_error` fails on a script's error
        editor = page.locator("[data-text-editor]")
        editor.press_sequentially("a\nb")
        expect(page.locator("[data-editor-lines] > span")).to_have_count(2)


def test_a_tab_on_a_page_whose_widgets_another_tab_freed_reloads_and_acts_again(
    browser: Browser,
) -> None:
    app = _LeftPagesApp()
    with (
        _serve(app.create_starlette_app()) as base_url,
        browser.new_context(base_url=base_url) as context,
    ):
        left = context.new_page()
        left.goto("/pipe")
        other = context.new_page()
        for route in ("pipe", "pump", "help"):
            other.goto(f"/{route}")
        (main_view,) = app.views
        length = main_view.router.pipe.length
        assert length.renderer is None

        with left.expect_event("load"):
            left.get_by_label("Length").press_sequentially("1")
        notice = left.get_by_role("alertdialog", name="This page is out of date")
        expect(notice).to_have_accessible_description("Your last action wasn't done: do it again.")
        notice.get_by_role("button", name="Close").click()
        with _posted(left):
            left.get_by_label("Length").press_sequentially("2")
        assert length.text == "2"


def test_a_large_table_starts_from_its_first_row_in_a_new_order(scrolled_page: Page) -> None:
    page = scrolled_page
    with _posted(page):
        page.get_by_role("button", name="Half").click()
    _wait_for_rows(page, 0)
    page.reload()
    _wait_for_rows(page, 0)


def test_a_large_table_s_new_data_leaves_the_user_on_the_rows_they_read(
    browser: Browser,
) -> None:
    app = WebApplication(build_main_view=MeasuresMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        page.locator("[data-virtual-scroll]").hover()
        with _posted(page):
            page.mouse.wheel(0, 100_000)
        _wait_for_rows(page, 100_000)
        first = page.locator("tr[data-window-row]").first
        index = first.get_attribute("aria-rowindex")
        assert index is not None

        # as many rows as before, then more of them
        for measured, key in enumerate(["KeyM", "KeyA", "KeyM"], start=1):
            page.keyboard.press(f"Alt+Shift+{key}")
            expect(first.get_by_role("cell").last).to_have_text(str(measured))
            _wait_for_rows(page, 100_000)
            expect(first).to_have_attribute("aria-rowindex", index)
        expect(page.get_by_role("table")).to_have_attribute("aria-rowcount", "10501")

        page.reload()
        _wait_for_rows(page, 100_000)
        with _posted(page):
            page.get_by_role("button", name="Half").click()
        _wait_for_rows(page, 0)


@pytest.mark.parametrize("cleared_in", ["this tab", "another tab"])
def test_a_large_table_emptied_starts_from_its_first_row_as_it_fills_again(
    browser: Browser, cleared_in: str
) -> None:
    app = WebApplication(build_main_view=MeasuresMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        page.locator("[data-virtual-scroll]").hover()
        with _posted(page):
            page.mouse.wheel(0, 100_000)
        _wait_for_rows(page, 100_000)

        if cleared_in == "this tab":
            page.keyboard.press("Alt+Shift+KeyL")
        else:
            other = context.new_page()
            other.goto("/")
            with _posted(other):
                other.keyboard.press("Alt+Shift+KeyL")
            page.reload()
        expect(page.locator("tr[data-window-row]")).to_have_count(0)
        page.keyboard.press("Alt+Shift+KeyA")
        _wait_for_rows(page, 0)
        page.reload()
        _wait_for_rows(page, 0)


def test_a_large_table_s_late_answer_leaves_the_rows_scrolled_to_since(browser: Browser) -> None:
    app = WebApplication(build_main_view=MeasuresMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        held = _hold_the_first(page)
        page.keyboard.press("Alt+Shift+KeyM")
        _wait_for_held(page, held, 1)
        page.locator("[data-virtual-scroll]").hover()
        with _posted(page):
            page.mouse.wheel(0, 100_000)

        _let_go(page, held)  # its rows are the first ones
        _wait_for_rows(page, 100_000)


def test_a_large_table_scrolled_away_and_back_before_an_answer_shows_its_rows(
    browser: Browser,
) -> None:
    app = WebApplication(build_main_view=MeasuresMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        kept: list[Route] = []

        def scrolls(request: PageRequest) -> bool:
            return "event=scroll" in (request.post_data or "")

        def keep(route: Route) -> None:
            if scrolls(route.request) and len(kept) == 0:
                kept.append(route)  # never reaches the server, if the page sends it
            else:
                route.continue_()

        page.route("**/_composeui/widget/**", keep)
        held = _hold_next(page, "**/_composeui/widget/**", scrolls)  # asked before `keep`
        frame = page.locator("[data-virtual-scroll]")
        frame.hover()
        page.mouse.wheel(0, 100_000)
        _wait_for_held(page, held, 1)
        page.evaluate(
            "window.asks = 0; addEventListener('scroll-window', () => { window.asks += 1 }, true)"
        )
        page.mouse.wheel(0, 100_000)
        page.wait_for_function("() => window.asks === 1")
        page.mouse.wheel(0, -100_000)
        page.wait_for_function(
            "() => document.querySelector('[data-virtual-scroll]').scrollTop === 100000"
        )
        # the timer of the frame's scroll, set before this one, ends before it
        page.evaluate("() => new Promise(done => setTimeout(done, 200))")
        assert page.evaluate("window.asks") == 1  # the rows asked first are still on their way
        ((route, answer),) = held
        route.fulfill(response=answer)
        _wait_for_rows(page, 100_000)


def test_a_large_table_scrolled_twice_asks_once_for_each_place(browser: Browser) -> None:
    app = WebApplication(build_main_view=MillionRowsMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        held: list[tuple[Route, APIResponse]] = []

        def hold(route: Route) -> None:
            if "event=scroll" in (route.request.post_data or ""):
                held.append((route, route.fetch()))
            else:
                route.continue_()

        page.route("**/_composeui/widget/**", hold)
        page.locator("[data-virtual-scroll]").hover()
        for count in (1, 2):
            # far down a million rows, where a row's place depends on the rows drawn
            page.mouse.wheel(0, 4_000_000)
            _wait_for_held(page, held, count)
        for place in range(2):
            (route, answer) = held[place]
            with page.expect_response("**/_composeui/widget/**"):
                route.fulfill(response=answer)
            # longer than the pause after which a table looks for the rows that it lacks
            page.evaluate("() => new Promise(done => setTimeout(done, 300))")
        assert len(held) == 2
        _wait_for_rows(page, 8_000_000)


def test_a_large_table_s_late_rows_stay_out_of_the_table_drawn_whole_since(
    browser: Browser,
) -> None:
    views: list[MeasuresMainView] = []

    def build() -> MeasuresMainView:
        views.append(MeasuresMainView())
        return views[-1]

    app = WebApplication(build_main_view=build).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        table = views[-1].table
        held = _hold_the_first(page)
        page.keyboard.press("Alt+Shift+KeyM")
        _wait_for_held(page, held, 1)

        def hide_row_numbers() -> None:
            table.shows_row_numbers = False

        views[-1].toolbar.add.triggered.connect(hide_row_numbers)
        with _posted(page):
            page.keyboard.press("Alt+Shift+KeyA")  # no row is selected: the table alone comes back
        numbers = page.locator("tr[data-window-row] th:not(.sr-only)")

        _let_go(page, held)
        expect(numbers).to_have_count(0)


@pytest.mark.parametrize("late", ["new data", "scroll"])
def test_a_large_table_s_late_rows_stay_out_of_the_frame_of_a_newer_sort(
    browser: Browser, late: str
) -> None:
    app = WebApplication(build_main_view=MeasuresMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        held = _hold_the_first(page)
        if late == "new data":
            page.keyboard.press("Alt+Shift+KeyM")
        else:  # posted from the frame, which the sort replaces
            page.locator("[data-virtual-scroll]").hover()
            page.mouse.wheel(0, 100_000)
        _wait_for_held(page, held, 1)
        with _posted(page):
            page.get_by_role("button", name="Half").click()

        _let_go(page, held)
        # the rows of the frame's sort, not the late ones
        page.wait_for_function(
            """() => {
              const frame = document.querySelector("[data-virtual-scroll]");
              return frame.querySelector("tbody").dataset.asked === frame.dataset.virtualScroll;
            }"""
        )
        expect(page.locator("th[aria-sort=ascending]")).to_have_count(1)
        _wait_for_rows(page, 0)


def test_a_large_table_s_new_data_in_another_tab_brings_its_rows_count_and_headers(
    browser: Browser,
) -> None:
    app = WebApplication(build_main_view=MeasuresMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page, other = context.new_page(), context.new_page()
        for tab in (page, other):
            tab.goto("/")
        with _posted(page):
            page.keyboard.press("Alt+Shift+KeyA")
        other.keyboard.press("Alt+Shift+KeyM")
        expect(other.get_by_role("table")).to_have_attribute("aria-rowcount", "10501")

        half = page.get_by_role("button", name="Half")
        with _posted(page):
            half.click()
        other.keyboard.press("Alt+Shift+KeyM")
        expect(other.locator("th[aria-sort=ascending]")).to_have_count(1)

        with _posted(page):
            half.click()
        expect(page.locator("th[aria-sort=descending]")).to_have_count(1)
        page.locator("[data-virtual-scroll]").hover()
        with _posted(page):
            page.mouse.wheel(0, 100_000)
        _wait_for_rows(page, 100_000)
        other.keyboard.press("Alt+Shift+KeyM")
        expect(other.locator("th[aria-sort=descending]")).to_have_count(1)
        _wait_for_rows(other, 0)  # not where the first tab scrolled

        with _posted(page):
            half.click()  # in no order
        focused = other.get_by_role("button", name="Half")
        focused.focus()
        other.locator("[data-virtual-scroll]").hover()
        other.mouse.wheel(0, 100_000)  # in the older sort: the server answers with the new one
        expect(other.locator("th[aria-sort=descending]")).to_have_count(0)
        _wait_for_rows(other, 0)
        expect(focused).to_be_focused()


class _MeasuringApp(WebApplication[MeasuresMainView]):
    """A job gives a large table new data, and more rows, once `release` is set."""

    def __init__(self) -> None:
        super().__init__(build_main_view=MeasuresMainView)
        self.release = threading.Event()

    @override
    def setup_session(self, main_view: MeasuresMainView) -> None:
        source = main_view.table.source
        assert isinstance(source, MeasuresSource)
        measuring = main_view.jobs.task(lambda _job: self.release.wait(10))
        measuring.finished.connect(lambda: source.measure(rows=500))
        measuring.start()


@pytest.mark.parametrize("focused", ["row", "header"])
def test_a_large_table_s_new_data_leaves_the_keyboard_where_it_was(
    browser: Browser, focused: str
) -> None:
    app = _MeasuringApp()
    with (
        _serve(app.create_starlette_app()) as url,
        browser.new_context(base_url=url) as context,
    ):
        page = context.new_page()
        page.goto("/")
        row = page.locator("tr[data-window-row]").nth(3)
        reached = row if focused == "row" else page.get_by_role("button", name="Half")
        reached.focus()
        expect(row.get_by_role("cell").last).to_have_text("0")  # focused before the new data
        app.release.set()
        expect(row.get_by_role("cell").last).to_have_text("1")
        expect(reached).to_be_focused()


def test_a_large_table_starts_from_its_first_row_in_another_session(scrolled_page: Page) -> None:
    page = scrolled_page
    page.context.clear_cookies()
    page.reload()
    _wait_for_rows(page, 0)


def test_a_large_table_at_its_top_asks_for_no_other_rows(million_page: Page) -> None:
    page = million_page
    posted: list[str] = []
    page.on("request", lambda request: posted.append(request.post_data or ""))
    page.goto("/")
    # a post of the page's load would go before the click's
    with _posted(page):
        page.locator("tr[data-window-row]").nth(2).click()
    expect(page.locator("tr[aria-current=true]")).to_have_count(1)
    assert [form for form in posted if "event=scroll" in form] == []


def test_a_large_table_drawn_again_by_a_row_s_selection_stays_where_it_was(
    scrolled_page: Page,
) -> None:
    page = scrolled_page
    row = page.locator("tr[data-window-row]").nth(25)
    index = row.get_attribute("aria-rowindex")
    with _posted(page):
        row.click()

    expect(page.get_by_text("Selected [")).to_be_visible()
    _wait_for_rows(page, 400_000)
    selected = page.locator("tr[aria-current=true]")
    expect(selected).to_have_attribute("aria-rowindex", str(index))
    expect(selected).to_be_in_viewport()


def test_a_large_table_in_two_tabs_shows_in_each_the_rows_scrolled_to(
    million_page: Page,
) -> None:
    page = million_page
    page.goto("/")
    page.locator("[data-virtual-scroll]").hover()
    page.mouse.wheel(0, 400_000)
    _wait_for_rows(page, 400_000)
    other = page.context.new_page()
    other.goto("/")
    _wait_for_rows(other, 0)  # the session's rows are the first tab's: it asks for its own

    with _posted(page):
        page.locator("tr[data-window-row]").nth(25).click()  # its answer holds the other's rows
    expect(page.locator("tr[aria-current=true]")).to_be_in_viewport()
    _wait_for_rows(page, 400_000)


def test_a_large_table_scrolled_far_after_a_click_on_a_row_stays_there(million_page: Page) -> None:
    page = million_page
    page.goto("/")
    row = page.locator("tr[data-window-row]").nth(3)
    with _posted(page):
        row.click()
    expect(row).to_be_focused()

    page.mouse.wheel(0, 400_000)
    _wait_for_rows(page, 400_000)


def test_a_large_table_in_an_expander_closed_goes_back_as_it_opens(scrolled_page: Page) -> None:
    page = scrolled_page
    title = page.locator("summary")
    with _posted(page):
        title.click()
    expect(page.locator("[data-virtual-scroll]")).to_be_hidden()
    page.reload()
    expect(page.locator("[data-virtual-scroll]")).to_be_hidden()

    with _posted(page):
        title.click()
    _wait_for_rows(page, 400_000)


def _clipboard_becomes(page: Page, text: str) -> bool:
    """Wait, in the page, for the clipboard to hold `text`: the page writes it once answered.

    Its item, given during Ctrl+C, gets its text from the answer: written a moment after.
    """
    return bool(
        page.evaluate(
            """async text => {
                for (let tries = 0; tries < 100; tries++) {
                    const contents = await navigator.clipboard.readText();
                    if (contents.replace(/\\r\\n/g, "\\n") === text) return true;
                    await new Promise(resolve => requestAnimationFrame(resolve));
                }
                return false;
            }""",
            text,
        )
    )


def test_ctrl_c_writes_a_large_table_s_selected_row_to_the_clipboard(
    browser: Browser, million_base_url: str
) -> None:
    context = browser.new_context(
        base_url=million_base_url, permissions=["clipboard-read", "clipboard-write"]
    )
    page = context.new_page()
    page.goto("/")
    page.evaluate("navigator.clipboard.writeText('kept')")  # what the user copied before
    # no row selected: nothing to copy, the clipboard keeps its text
    page.get_by_role("button", name="Value").focus()
    with _posted(page):
        page.keyboard.press("ControlOrMeta+c")
    expect(page.locator("[data-copied]")).to_have_text("")
    assert page.evaluate("navigator.clipboard.readText()") == "kept"
    # the row at position 3 holds 2 * 2, then its half
    row = page.get_by_role("row").filter(has=page.get_by_role("cell", name="4", exact=True))
    with _posted(page):
        row.click()
    with _posted(page):
        page.keyboard.press("ControlOrMeta+c")
    expect(page.locator("[data-copied]")).to_have_text("4\t1.0")
    assert _clipboard_becomes(page, "4\t1.0")
    context.close()


def test_ctrl_c_writes_many_rows_to_the_clipboard_and_keeps_its_text_without_them(
    browser: Browser,
) -> None:
    """More rows than an answer holds: the page fetches their text apart."""

    class ManyApp(_MillionApp):
        @override
        def setup_session(self, main_view: MillionRowsMainView) -> None:
            super().setup_session(main_view)
            main_view.table.selection_mode = SelectionMode.MULTIPLE

    permissions = ["clipboard-read", "clipboard-write"]
    with (
        _serve(ManyApp().create_starlette_app()) as url,
        browser.new_context(base_url=url, permissions=permissions) as context,
    ):
        page = context.new_page()
        page.goto("/")
        page.evaluate("navigator.clipboard.writeText('kept')")
        rows = page.locator("tr[data-window-row]")
        with _posted(page):
            rows.first.click()
        page.locator("[data-virtual-scroll]").hover()
        with _posted(page):
            page.mouse.wheel(0, 9_000)
        row = rows.nth(50)
        last = int(row.get_attribute("aria-rowindex") or "") - 2
        assert last > 100
        with _posted(page):
            row.click(modifiers=["Shift"])
        # an address that names no session, as a page's whose session ended: refused
        page.route(
            "**/selection?*", lambda route: route.continue_(url=route.request.url.split("?")[0])
        )
        with page.expect_response("**/selection*") as refused:
            page.keyboard.press("ControlOrMeta+c")
        assert refused.value.status == 404
        assert _clipboard_becomes(page, "kept")
        page.unroute("**/selection?*")

        def text(rows: int) -> str:
            return "\n".join(f"{n * 2}\t{n / 2:.1f}" for n in range(rows))

        page.keyboard.press("ControlOrMeta+c")
        assert _clipboard_becomes(page, text(last + 1))
        # the user copies again while the first text still comes: it is cancelled
        page.route("**/selection?*", lambda _route: None, times=1)
        with page.expect_request("**/selection?*"):
            page.keyboard.press("ControlOrMeta+c")
        with _posted(page):
            row.click()  # deselects it
        with page.expect_event("requestfailed"):
            page.keyboard.press("ControlOrMeta+c")
        assert _clipboard_becomes(page, text(last))
        # a text of the page, copied before the server answers: the rows don't replace it
        held: list[Route] = []

        def hold(route: Route) -> None:
            held.append(route)

        page.route("**/_composeui/widget/*", hold, times=1)
        with page.expect_request("**/_composeui/widget/*"):
            page.keyboard.press("ControlOrMeta+c")
        page.get_by_text("Million", exact=True).first.dblclick()
        page.keyboard.press("ControlOrMeta+c")
        assert _clipboard_becomes(page, "Million")
        with page.expect_event("requestfinished", lambda request: "/selection?" in request.url):
            held[0].continue_()
        assert _clipboard_becomes(page, "Million")


@define_view
class _LockedRows(VerticalView):
    lock: ButtonView = child(ButtonView, text="Lock")
    table: SourceTableView = child(SourceTableView, selection_mode=SelectionMode.MULTIPLE)


@define_view
class _LockedRowsMainView(MainView):
    rows: _LockedRows = child(_LockedRows)


def test_ctrl_c_copies_again_after_a_copy_without_an_answer(browser: Browser) -> None:
    """Refused by a table disabled, then lost by the network: each later copy still works."""

    class LockedRowsApp(WebApplication[_LockedRowsMainView]):
        @override
        def setup_session(self, main_view: _LockedRowsMainView) -> None:
            table = main_view.rows.table
            table.source = MillionSource()

            def lock() -> None:
                table.is_enabled = not table.is_enabled

            main_view.rows.lock.clicked.connect(lock)

    app = LockedRowsApp(build_main_view=_LockedRowsMainView)
    permissions = ["clipboard-read", "clipboard-write"]
    with (
        _serve(app.create_starlette_app()) as url,
        browser.new_context(base_url=url, permissions=permissions) as context,
    ):
        page = context.new_page()
        page.goto("/")
        frame = page.locator("[data-virtual-scroll]")
        lock = page.get_by_role("button", name="Lock")
        rows = page.locator("tr[data-window-row]")
        with _posted(page):
            rows.nth(1).click()
        with _posted(page):
            lock.click()
        # the table is enabled, and its rows copied again, before the refusal comes
        held: list[Route] = []

        def hold(route: Route) -> None:
            held.append(route)

        page.route("**/_composeui/widget/*", hold, times=1)
        frame.focus()
        with page.expect_request("**/_composeui/widget/*"):
            page.keyboard.press("ControlOrMeta+c")
        lock.click()
        frame.focus()
        with (
            page.expect_response(lambda response: response.status == 400),
            page.expect_response(lambda response: "data-copy-answer" in response.text()),
        ):
            page.keyboard.press("ControlOrMeta+c")
            held[0].continue_()
        assert _clipboard_becomes(page, "2\t0.5")

        page.route("**/_composeui/widget/*", lambda route: route.abort(), times=1)
        with page.expect_event("requestfailed"):
            page.keyboard.press("ControlOrMeta+c")
        with _posted(page):
            rows.nth(2).click()
        with _posted(page):
            page.keyboard.press("ControlOrMeta+c")
        assert _clipboard_becomes(page, "2\t0.5\n4\t1.0")


@pytest.fixture(scope="module")
def drawing_base_url() -> Iterator[str]:
    """Serve an app whose slider moves a drawing, for the whole module."""
    with _serve(WebApplication(build_main_view=DrawingMainView).create_starlette_app()) as url:
        yield url


@pytest.fixture
def drawing_page(browser: Browser, drawing_base_url: str) -> Iterator[Page]:
    """Open the app with a drawing like `page`, in a session of its own."""
    context = browser.new_context(
        base_url=drawing_base_url, viewport={"width": 1000, "height": 900}
    )
    page = context.new_page()
    yield page
    context.close()


def test_a_slider_moves_a_drawing_that_keeps_its_proportions_and_text_size(
    drawing_page: Page,
) -> None:
    """The scale and the swap of the SVG show only once a browser lays it out."""
    page = drawing_page
    page.goto("/")
    diagram = page.get_by_role("img", name="A moving load")
    load = page.locator("svg text", has_text="Load")
    expect(load).to_be_visible()
    before = load.get_attribute("x")
    assert before is not None

    with _posted(page):
        page.get_by_label("Position").press("ArrowRight")

    expect(load).not_to_have_attribute("x", before)

    wide, wide_text = diagram.bounding_box(), load.bounding_box()
    page.set_viewport_size({"width": 420, "height": 900})
    narrow, narrow_text = diagram.bounding_box(), load.bounding_box()
    assert wide is not None
    assert narrow is not None
    assert wide_text is not None
    assert narrow_text is not None
    assert narrow["width"] < wide["width"]
    # its bounds: 4 wide and 2 tall
    assert wide["width"] / wide["height"] == pytest.approx(2, abs=0.02)
    assert narrow["width"] / narrow["height"] == pytest.approx(2, abs=0.02)
    assert narrow_text["height"] == pytest.approx(wide_text["height"], abs=1)


def _hatch_starts(pixels: Any, y: int) -> list[int]:
    """Get where each of the ground's hatch lines starts on a row of a screenshot."""
    red = int(GROUND[1:3], 16)

    def inked(x: int) -> bool:
        r, g, b = pixels.getpixel((x, y))
        # anti-aliased: the line's pixels are pale where it crosses them only in part
        return bool(r > red - 40 and g < 200 and b < 200 and r - g > 40)

    return [x for x in range(1, pixels.width) if inked(x) and not inked(x - 1)]


def test_a_drawing_s_hatch_lies_inside_its_shape_its_lines_as_far_apart_at_any_size(
    drawing_page: Page,
) -> None:
    """The mask and the pattern in pixels show only once a browser paints them."""
    image = pytest.importorskip("PIL.Image")
    page = drawing_page
    page.goto("/")
    diagram = page.get_by_role("img", name="A moving load")
    expect(diagram).to_be_visible()

    gaps: list[int] = []
    for width in (1000, 420):
        page.set_viewport_size({"width": width, "height": 900})
        pixels = image.open(io.BytesIO(diagram.screenshot())).convert("RGB")
        # the ground: the lowest 0.3 of the drawing's 2
        row = round(pixels.height * 0.93)
        starts, above = _hatch_starts(pixels, row), _hatch_starts(pixels, row - 1)
        assert len(starts) > 10
        assert _hatch_starts(pixels, round(pixels.height * 0.5)) == []
        gaps.append(sorted(b - a for a, b in zip(starts, starts[1:]))[len(starts) // 2])
        # rising to the right: a row up, each line is a pixel further right
        shifts = [min((a - start for a in above), key=abs) for start in starts]
        assert sorted(shifts)[len(shifts) // 2] == 1

    assert gaps == [8, 8]


def test_a_multi_combobox_stays_open_as_its_boxes_are_checked(choices_page: Page) -> None:
    page = choices_page
    page.goto("/")
    button = page.get_by_role("button", name="Bases")
    button.click()
    dropdown = page.locator(".dropdown").filter(has=button)
    weiter = dropdown.get_by_role("checkbox", name="Weiter")
    check_all = dropdown.get_by_role("checkbox", name="All")

    with _posted(page):
        weiter.check()

    expect(button).to_have_text("Weiter")
    expect(weiter).to_be_visible()  # the summary swapped, the dropdown still open
    expect(check_all).to_have_js_property("indeterminate", value=True)
    with _posted(page):
        check_all.click()  # partly checked: checks them all
    expect(button).to_have_text("All")
    unter = dropdown.get_by_role("checkbox", name="Unter")
    expect(unter).to_be_checked()
    expect(check_all).to_be_visible()

    with _posted(page):
        check_all.click()  # none left: the app checks "Unter" again, in code
    expect(button).to_have_text("Unter")
    expect(unter).to_be_checked()
    expect(unter).to_be_visible()  # swapped whole, the focus given back: still open
    expect(check_all).to_be_focused()
    with _posted(page):
        unter.click()  # the last one: checked again, the focus given back to its box
    expect(unter).to_be_checked()
    expect(unter).to_be_focused()
    page.get_by_role("heading", name="Choices").click()
    expect(unter).to_be_hidden()  # closed as the focus leaves, as before the swap


@define_view
class _CountedBases(ExpanderView):
    bases: MultiComboBoxView[str] = child(
        MultiComboBoxView[str], values={"Weiter": "weiter", "Unter": "unter"}
    )


@define_view
class _CountedBasesMainView(MainView):
    """An expander whose title counts the choices made in it."""

    # above the list, which covers what is under it
    away: LabelView = child(LabelView, text="Elsewhere")
    expander: _CountedBases = child(_CountedBases, title="Bases: 0", is_expanded=True)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.expander.bases.selected_changed.connect(self._count)

    def _count(self, selected: list[str]) -> None:
        self.expander.title = f"Bases: {len(selected)}"


def test_a_multi_combobox_swapped_with_its_expander_closes_once_the_focus_leaves_it(
    browser: Browser,
) -> None:
    app = WebApplication(build_main_view=_CountedBasesMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        page.get_by_role("button", name="None").click()
        unter = page.get_by_role("checkbox", name="Unter")

        unter.check()

        expect(page.get_by_text("Bases: 1")).to_be_visible()  # the expander, swapped whole
        expect(unter).to_be_focused()
        expect(unter).to_be_visible()
        page.get_by_text("Elsewhere").click()
        expect(unter).to_be_hidden()


def test_a_combobox_s_search_takes_the_keys_and_its_list_closes_on_a_pick(
    browser: Browser,
) -> None:
    with _serve(WebApplication(build_main_view=GroupMainView).create_starlette_app()) as url:
        context = browser.new_context(base_url=url)
        page = context.new_page()
        page.goto("/")
        group = page.get_by_role("button", name="Group")
        search = page.get_by_role("searchbox", name="Search")
        group.click()
        expect(search).to_be_visible()

        with _posted(page):
            search.press_sequentially("wall 1")
        options = page.get_by_role("option")
        expect(options).to_have_text(["Wall 1", "Wall 10", "Wall 11", "Wall 12"])
        expect(search).to_be_focused()  # only the list swapped
        search.press("ArrowDown")
        page.keyboard.press("ArrowDown")  # pressed on the first choice: to the next
        expect(page.get_by_role("option", name="Wall 10")).to_be_focused()
        page.keyboard.press("ArrowUp")
        page.keyboard.press("ArrowUp")  # from the first choice: back to the search
        expect(search).to_be_focused()

        with _posted(page):
            search.press("Enter")  # the choice shown first: Wall 5 isn't
        expect(group).to_have_text("Wall 1")
        expect(search).to_be_hidden()  # closed on the pick

        group.click()
        expect(page.get_by_role("option", name="Wall 1", exact=True)).to_have_attribute(
            "aria-selected", "true"
        )
        with _posted(page):
            page.get_by_role("option", name="Wall 12").click()
        expect(group).to_have_text("Wall 12")
        expect(search).to_be_hidden()
        group.click()
        expect(search).to_be_visible()
        page.keyboard.press("Escape")
        expect(search).to_be_hidden()

        group.click()
        search.click()
        page.keyboard.press("Tab")  # the choices are no stops of Tab: out of the combobox
        expect(search).to_be_hidden()
        context.close()


#: clicks the last choice once a search swapped the four of "wall 1" in. From the page, as the
#: click must come as soon as they land: one of Playwright's comes some milliseconds later.
_CLICK_AT_THE_SWAP = """() => {
  new MutationObserver((_, observer) => {
    const options = document.querySelectorAll('[role="option"]');
    if (options.length !== 4) return;
    observer.disconnect();
    options[3].click();
  }).observe(document.body, { childList: true, subtree: true });
}"""


def test_a_click_as_soon_as_a_swap_lands_acts(browser: Browser) -> None:
    with _serve(WebApplication(build_main_view=GroupMainView).create_starlette_app()) as url:
        context = browser.new_context(base_url=url)
        page = context.new_page()
        page.goto("/")
        group = page.get_by_role("button", name="Group")
        group.click()

        page.evaluate(_CLICK_AT_THE_SWAP)
        page.get_by_role("searchbox", name="Search").press_sequentially("wall 1")
        expect(group).to_have_text("Wall 12")
        context.close()


def test_enter_in_a_combobox_s_search_picks_by_its_text_before_the_list_shows_it(
    browser: Browser,
) -> None:
    with _serve(WebApplication(build_main_view=GroupMainView).create_starlette_app()) as url:
        context = browser.new_context(base_url=url)
        page = context.new_page()
        held: list[Route] = []

        def hold(route: Route) -> None:
            if "event=search" in (route.request.post_data or ""):
                held.append(route)  # the list stays the whole one, as with a slow server
            else:
                route.continue_()

        page.route("**/_composeui/widget/**", hold)
        page.goto("/")
        group = page.get_by_role("button", name="Group")
        search = page.get_by_role("searchbox", name="Search")
        group.click()
        search.press_sequentially("wall 12")
        for _ in range(200):  # Playwright calls `hold` between calls
            if len(held) > 0:
                break
            page.evaluate("() => new Promise(requestAnimationFrame)")
        assert len(held) == 1
        expect(page.get_by_role("option")).to_have_count(12)

        search.press("Enter")
        held.pop().continue_()
        expect(group).to_have_text("Wall 12")
        expect(search).to_be_hidden()  # closed on the pick

        # nothing found: the list stays open, and the choice as it was
        page.unroute("**/_composeui/widget/**")
        group.click()
        search.fill("roof")
        search.press("Enter")
        expect(page.get_by_role("option")).to_have_count(0)
        expect(search).to_be_focused()
        expect(group).to_have_text("Wall 12")
        context.close()


def test_a_combobox_s_list_reports_its_opening_once_while_the_app_swaps_it(
    browser: Browser,
) -> None:
    app = WebApplication(build_main_view=CheckedGroupMainView).create_starlette_app()
    with _serve(app) as url:
        context = browser.new_context(base_url=url)
        page = context.new_page()
        page.goto("/")
        group = page.get_by_role("button", name="Group")
        search = page.get_by_role("searchbox", name="Search")
        checks = page.get_by_text("Checks:")

        with _posted(page):
            group.click()
        expect(checks).to_have_text("Checks: 1")
        expect(page.get_by_role("option").first).to_have_text("Wall 1 (1)")  # swapped open
        expect(group).to_be_focused()  # given back by htmx: not another opening
        with _posted(page):
            search.press_sequentially("wall 1")
        page.keyboard.press("ArrowDown")  # from the search field to the choices: no opening
        expect(page.get_by_role("option", name="Wall 1 (1)")).to_be_focused()
        expect(checks).to_have_text("Checks: 1")

        page.keyboard.press("Escape")
        expect(search).to_be_hidden()
        with _posted(page):
            group.click()
        expect(checks).to_have_text("Checks: 2")
        context.close()


def test_a_drop_down_list_opens_as_wide_as_its_choices_and_within_the_window(
    browser: Browser,
) -> None:
    # in a row without shares, each closed list is as narrow as its summary
    with _serve(WebApplication(build_main_view=CompactMainView).create_starlette_app()) as url:
        context = browser.new_context(base_url=url, viewport={"width": 1200, "height": 800})
        page = context.new_page()
        page.goto("/")
        for name in ("Groups", "Group"):
            button = page.get_by_role("button", name=name, exact=True)
            content = page.locator(".dropdown").filter(has=button).locator(".dropdown-content")
            for width in (1200, 360):
                page.set_viewport_size({"width": width, "height": 800})
                # opened again while daisyUI's closing still shrinks it: still smaller as the
                # page's script measures it
                for scale in ("", "0.9"):
                    content.evaluate("(list, scale) => { list.style.scale = scale; }", scale)
                    button.click()
                    expect(content.get_by_role("searchbox")).to_be_visible()
                    content.evaluate("list => { list.style.scale = ''; }")
                    content.evaluate("list => list.getAnimations().forEach(a => a.finish())")
                    closed, opened = _box(button), _box(content)
                    assert opened["width"] > closed["width"] * 2
                    assert opened["y"] > closed["y"]  # below the closed list
                    assert opened["x"] >= 0
                    assert opened["x"] + opened["width"] <= width
                    page.get_by_role("heading", name="Compact").click()
                    expect(content).to_be_hidden()
        context.close()


def test_escape_closes_a_drop_down_list_or_a_menu_that_the_focus_holds_open(
    browser: Browser,
) -> None:
    with _serve(WebApplication(build_main_view=CompactMainView).create_starlette_app()) as url:
        context = browser.new_context(base_url=url)
        page = context.new_page()
        page.goto("/")
        groups = page.get_by_role("button", name="Groups", exact=True)
        search = page.locator(".dropdown").filter(has=groups).get_by_role("searchbox")
        groups.click()
        with _posted(page):
            search.press_sequentially("north")
        search.press("Escape")
        expect(search).to_be_hidden()
        groups.click()
        expect(search).to_have_value("north")  # closed, not emptied as a search field is

        page.get_by_role("button", name="Theme").click()
        dark = page.get_by_role("button", name="Dark")
        expect(dark).to_be_visible()
        page.keyboard.press("Escape")
        expect(dark).to_be_hidden()
        context.close()


def test_a_range_slider_s_handles_stop_on_each_other_and_part_from_the_end(
    browser: Browser,
) -> None:
    with _serve(WebApplication(build_main_view=RangesMainView).create_starlette_app()) as url:
        context = browser.new_context(base_url=url)
        page = context.new_page()
        page.goto("/")
        hours = page.get_by_role("group", name="Hours")
        low = hours.get_by_role("slider", name="From")
        high = hours.get_by_role("slider", name="To")
        ends = hours.locator("output")
        expect(ends).to_have_text("8 \u2013 18")

        with _posted(page):
            low.press("End")  # past the high handle: stops on it
        expect(ends).to_have_text("18 \u2013 18")
        expect(low).to_have_attribute("aria-valuetext", "18")
        # on one another near the end: a drag moves the low one, on top, down
        box = low.bounding_box()
        assert box is not None
        x = box["x"] + box["height"] / 2 + (box["width"] - box["height"]) * 18 / 23
        y = box["y"] + box["height"] / 2
        page.mouse.move(x, y)
        page.mouse.down()
        with _posted(page):
            page.mouse.move(x - box["width"] / 4, y, steps=5)
            page.mouse.up()
        expect(high).to_have_attribute("aria-valuetext", "18")
        expect(low).not_to_have_attribute("aria-valuetext", "18")

        page.reload()  # the server's range, as the page last posted it
        expect(ends).not_to_have_text("18 \u2013 18")
        expect(ends).to_have_text(re.compile(r"^\d+ \u2013 18$"))
        context.close()


def test_a_color_legend_shows_its_gradient_with_each_value_under_its_place(
    browser: Browser,
) -> None:
    app = WebApplication(build_main_view=ColorsMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        bar = page.get_by_role("img", name="Temperature (K), 0 to 10")
        expect(bar).to_be_visible()
        gradient = bar.evaluate("bar => getComputedStyle(bar).backgroundImage")
        assert gradient.startswith("linear-gradient(to right, rgb(68, 1, 84)")
        box = _box(bar)
        legend = page.get_by_text("Temperature (K)").locator("..")
        low, high = _box(legend.get_by_text("0", exact=True)), _box(legend.get_by_text("10"))
        # each value centered under its end of the bar
        assert low["x"] + low["width"] / 2 == pytest.approx(box["x"], abs=1)
        assert high["x"] + high["width"] / 2 == pytest.approx(box["x"] + box["width"], abs=1)
        assert low["y"] >= box["y"] + box["height"]
        # the end ticks inside the legend, within a pixel's rounding
        outer = _box(legend)
        assert low["x"] >= outer["x"] - 0.5
        assert high["x"] + high["width"] <= outer["x"] + outer["width"] + 0.5


def test_the_cells_of_colored_columns_take_their_colors(browser: Browser) -> None:
    app = WebApplication(build_main_view=ColoredTablesMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        tables = page.get_by_role("table")
        expect(tables).to_have_count(2)  # the small table's, then the large one's
        for table in (tables.first, tables.last):
            cell = table.get_by_role("cell", name="10.0", exact=True)
            expect(cell).to_be_visible()
            looks = cell.evaluate(
                "cell => [getComputedStyle(cell).backgroundColor, getComputedStyle(cell).color]"
            )
            # viridis's yellow, black text on it
            assert looks == ["rgb(253, 231, 37)", "rgb(0, 0, 0)"]


def test_a_heatmap_paints_its_cells_shows_the_cell_hovered_and_posts_the_cell_clicked(
    heatmaps_page: Page,
) -> None:
    heatmaps_page.set_viewport_size({"width": 1280, "height": 1200})  # both heatmaps shown
    heatmaps_page.goto("/")
    pickups = heatmaps_page.locator("figure").filter(has_text="Pickups")
    expect(pickups.locator("canvas")).to_have_count(1)
    plot = pickups.locator("[data-chart]")
    # the pixels of a row across a cell's middle, at the axes' values
    pixels = (
        "(element, [x, y]) => { const chart = ComposeUI.charts.drawn.get(element);"
        " const left = Math.round(chart.valToPos(x - 0.4, 'x', true));"
        " const right = Math.round(chart.valToPos(x + 0.4, 'x', true));"
        " const data = chart.ctx.getImageData(left, Math.round(chart.valToPos(y, 'y', true)),"
        "   right - left, 1).data;"
        " const found = [];"
        " for (let at = 0; at < data.length; at += 4) found.push("
        "   '#' + [0, 1, 2].map(i => data[at + i].toString(16).padStart(2, '0')).join(''));"
        " return found; }"
    )
    colors = HeatmapView.cell_colors(PICKUPS, HeatmapsMainView().heatmaps.pickups.color_scale)

    # Mon's first cell, at the top, in its color alone under its value; Wed's last, its
    # "100" in black
    assert set(plot.evaluate(pixels, [0, 0.35])) == {colors[0][0]}
    assert "#000000" in plot.evaluate(pixels, [3, 2])
    assert colors[2][3] in plot.evaluate(pixels, [3, 2])
    assert plot.evaluate(
        "element => { const chart = ComposeUI.charts.drawn.get(element);"
        " return chart.valToPos(0, 'y') < chart.valToPos(2, 'y'); }"
    )
    pickups.locator(".u-over").hover(position=_heatmap_position(pickups, 2, 1))
    expect(pickups.locator(".u-legend .u-value")).to_have_text(["12h", "Tue", "70"])

    # a drag zooms across both axes; a click on a cell swaps the heatmap, at the same zoom
    _drag_on_heatmap(heatmaps_page, pickups, (1.6, -0.4), (3.4, 0.4))
    zoomed = _heatmap_ranges(pickups)
    assert zoomed[0] == pytest.approx(1.6, abs=0.05)
    assert zoomed[3] == pytest.approx(0.4, abs=0.05)
    with _posted(heatmaps_page):
        pickups.locator(".u-over").click(position=_heatmap_position(pickups, 3, 0))

    expect(heatmaps_page.get_by_text("Pickups, cell 3, 0")).to_be_visible()
    figure = heatmaps_page.locator("figure").filter(has_text="cell 3, 0")
    expect(figure.locator("canvas")).to_have_count(1)
    assert _heatmap_ranges(figure) == zoomed

    # a new grid of other cells shows them all
    sweep = heatmaps_page.locator("figure").filter(has_text="Stress")
    _drag_on_heatmap(heatmaps_page, sweep, (1, 6), (2.5, 14))
    assert _heatmap_ranges(sweep)[1] == pytest.approx(2.5, abs=0.05)
    with _posted(heatmaps_page):
        sweep.locator(".u-over").click(position=_heatmap_position(sweep, 2, 10))

    # drawn again once swapped: the new column's cell ends at 10
    heatmaps_page.wait_for_function(
        "() => [...ComposeUI.charts.drawn.values()].some(chart => chart && chart.data[0][1] === 10)"
    )
    assert _heatmap_ranges(sweep) == [0.5, 10, 5, 25]


def _heatmap_position(figure: Locator, x: float, y: float) -> Position:
    """Get the point at the axes' `x` and `y`, from the plot's corner, in CSS pixels."""
    position: Position = figure.locator("[data-chart]").evaluate(
        "(element, [x, y]) => { const chart = ComposeUI.charts.drawn.get(element);"
        " return {x: chart.valToPos(x, 'x'), y: chart.valToPos(y, 'y')}; }",
        [x, y],
    )
    return position


def _drag_on_heatmap(
    page: Page, figure: Locator, start: tuple[float, float], end: tuple[float, float]
) -> None:
    """Drag the mouse over the heatmap of `figure` from the axes' `start` to their `end`."""
    box = figure.locator(".u-over").bounding_box()
    assert box is not None
    first, last = _heatmap_position(figure, *start), _heatmap_position(figure, *end)
    page.mouse.move(box["x"] + first["x"], box["y"] + first["y"])
    page.mouse.down()
    page.mouse.move(box["x"] + last["x"], box["y"] + last["y"], steps=5)
    page.mouse.up()


def _heatmap_ranges(figure: Locator) -> list[float]:
    """Get the x and the y ranges that the heatmap of `figure` shows."""
    ranges: list[float] = figure.locator("[data-chart]").evaluate(
        "element => { const scales = ComposeUI.charts.drawn.get(element).scales;"
        " return [scales.x.min, scales.x.max, scales.y.min, scales.y.max]; }"
    )
    return ranges


class _OrdersApp(WebApplication[OrdersMainView]):
    """Orders whose rows open (or expand) at a click: the status bar says which opened."""

    def __init__(self, *, expands: bool = False) -> None:
        super().__init__(build_main_view=OrdersMainView)
        self._expands = expands

    @override
    def setup_session(self, main_view: OrdersMainView) -> None:
        main_view.status_bar.timeout = 0
        if self._expands:
            main_view.orders.expands_on_click = True
        else:
            main_view.orders.activates_on_click = True

        def opened(row: int) -> None:
            main_view.status_bar.message = f"Opened {main_view.orders.records[row].number}"

        main_view.orders.row_activated.connect(opened)


def test_a_row_s_button_shows_its_detail_whose_clicks_stay_in_it(browser: Browser) -> None:
    with (
        _serve(_OrdersApp().create_starlette_app()) as url,
        browser.new_context(base_url=url) as context,
    ):
        page = context.new_page()
        page.goto("/")
        martin = page.get_by_role("row").filter(has_text="Martin").first
        status_bar = page.locator("footer")

        with _posted(page):
            martin.get_by_role("button", name="Show the details").click()
        button = martin.get_by_role("button", name="Hide the details")
        expect(button).to_have_attribute("aria-expanded", "true")
        expect(button).to_be_focused()  # htmx gives it the focus back after the swap
        pump = page.get_by_role("row", name="Pump 2", exact=True)
        expect(pump).to_be_visible()
        # neither the button's click nor the detail's opens or selects the order
        with _posted(page):
            pump.get_by_text("Pump").click()
        expect(pump).to_have_attribute("aria-current", "true")
        expect(martin).not_to_have_attribute("aria-current", "true")
        expect(status_bar).to_have_text("")

        button.focus()  # Enter on it toggles the detail, opening no row
        with _posted(page):
            page.keyboard.press("Enter")
        expect(pump).to_have_count(0)
        expect(status_bar).to_have_text("")


def test_a_click_on_a_row_expands_it_once_unless_on_its_button_or_without_a_detail(
    browser: Browser,
) -> None:
    with (
        _serve(_OrdersApp(expands=True).create_starlette_app()) as url,
        browser.new_context(base_url=url) as context,
    ):
        page = context.new_page()
        posted: list[str] = []  # the rows' toggles and openings, in order

        def note(request: PageRequest) -> None:
            event = parse_qs(request.post_data or "").get("event", [""])[0]
            if event in ("toggle_detail", "activate_row"):
                posted.append(event)

        page.on("request", note)
        page.goto("/")
        martin = page.get_by_role("row").filter(has_text="Martin").first
        dupont = page.get_by_role("row").filter(has_text="Dupont").first
        bernard = page.get_by_role("row").filter(has_text="Bernard").first
        pump = page.get_by_role("row", name="Pump 2", exact=True)
        valve = page.get_by_role("row", name="Valve 4", exact=True)
        status_bar = page.locator("footer")

        martin.get_by_text("101").click()  # selected, then expanded
        expect(pump).to_be_visible()
        expect(martin).to_have_attribute("aria-current", "true")
        with _posted(page):  # its button reports its click, and expands nothing
            martin.get_by_role("button", name="Call").click()
        expect(pump).to_be_visible()
        bernard.get_by_text("103").dblclick()  # its first click expands it, only
        expect(valve).to_be_visible()
        dupont.get_by_text("102").click()  # no detail: only selected
        expect(dupont).to_have_attribute("aria-current", "true")
        with _posted(page):  # Enter still opens the row; posted after the clicks' posts
            page.keyboard.press("Enter")
        expect(status_bar).to_have_text("Opened 102")
        # none for the double click's second click, nor for 102's row
        assert posted == ["toggle_detail", "toggle_detail", "activate_row"]
        expect(pump).to_be_visible()
        expect(valve).to_be_visible()


def test_a_row_s_menu_opens_by_its_button_or_the_menu_key_and_moves_by_arrows(
    browser: Browser,
) -> None:
    app = WebApplication(build_main_view=OrderMenusMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        martin = page.get_by_role("row").filter(has_text="Martin")
        dupont = page.get_by_role("row").filter(has_text="Dupont")
        open_entry = page.get_by_role("menuitem", name="Open")
        clear = page.get_by_role("menuitem", name="Clear the parts")
        expect(page.get_by_role("menu")).to_have_count(0)  # no list before a menu opens

        with _posted(page):
            dupont.get_by_role("button", name="Actions").click()
        expect(clear).to_be_disabled()  # Dupont's order has no parts
        expect(dupont).not_to_have_attribute("aria-current", "true")  # nor selected
        page.keyboard.press("ArrowDown")
        expect(open_entry).to_be_focused()
        page.keyboard.press("ArrowDown")  # past the last entry enabled: stays
        expect(open_entry).to_be_focused()
        page.keyboard.press("Escape")
        expect(dupont).to_be_focused()
        expect(open_entry).to_be_hidden()

        martin.focus()
        with _posted(page):
            page.keyboard.press("ContextMenu")
        expect(clear).to_be_enabled()
        page.keyboard.press("ArrowDown")
        page.keyboard.press("ArrowDown")
        page.keyboard.press("ArrowUp")
        page.keyboard.press("ArrowDown")
        expect(clear).to_be_focused()
        with _posted(page):
            page.keyboard.press("Enter")
        expect(clear).to_be_hidden()  # closed on the entry picked
        expect(martin).to_be_focused()
        with _posted(page):
            page.keyboard.press("Shift+F10")  # on the row, which has the focus back
        expect(clear).to_be_disabled()  # its parts cleared


def test_a_row_s_menu_shows_whole_past_the_table_s_frame_and_closes_as_the_focus_leaves(
    browser: Browser,
) -> None:
    app = WebApplication(build_main_view=OrderMenusMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        clear = page.get_by_role("menuitem", name="Clear the parts")
        # the last row's list, past the table's frame, which cuts what overflows it: whole,
        # over the page, where the pointer finds its last entry without a scroll
        bernard = page.get_by_role("row").filter(has_text="Bernard")
        with _posted(page):
            bernard.get_by_role("button", name="Actions").click()
        expect(clear).to_be_enabled()  # Bernard's order has parts
        on_top = "e => { const r = e.getBoundingClientRect();"
        on_top += " return document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2) === e }"
        assert clear.evaluate(on_top)
        with _posted(page):
            clear.click()
        expect(clear).to_be_hidden()
        expect(bernard).to_be_focused()
        with _posted(page):
            page.keyboard.press("Shift+F10")
        expect(clear).to_be_disabled()  # picked: its parts cleared
        page.keyboard.press("Shift+Tab")  # the focus out of the menu, back to the row
        expect(bernard).to_be_focused()
        expect(clear).to_be_hidden()


def test_a_late_answer_doesn_t_open_a_row_s_menu_beside_the_one_opened_since(
    browser: Browser,
) -> None:
    app = WebApplication(build_main_view=OrderMenusMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        rows = page.locator("tbody tr")
        menus = page.locator("tbody [role=menu]")

        def open_menu(row: int) -> None:
            rows.nth(row).focus()
            page.keyboard.press("Shift+F10")

        with _posted(page):
            open_menu(0)
        expect(menus).to_have_count(1)
        held = _hold_the_first(page)
        open_menu(1)  # its answer closes the first row's menu, and opens its own
        _wait_for_held(page, held, 1)
        with _posted(page):
            open_menu(2)

        _let_go(page, held)
        expect(menus).to_have_count(1)
        expect(rows.nth(2).get_by_role("menu")).to_be_visible()


class _RefreshingOrdersApp(WebApplication[OrderMenusMainView]):
    """Orders whose Open starts a job, held by `release`, that renames their clients."""

    def __init__(self, release: threading.Event) -> None:
        super().__init__(build_main_view=OrderMenusMainView)
        self._release = release

    @override
    def setup_session(self, main_view: OrderMenusMainView) -> None:
        orders = main_view.orders
        task = main_view.jobs.task(lambda _job: self._release.wait(10))

        def rename(_released: bool) -> None:
            orders.records = [
                attrs.evolve(order, client=f"{order.client} SA") for order in orders.records
            ]

        def start() -> None:
            task.start()

        task.finished.connect(rename)
        orders.order_menu.open_order.triggered.connect(start)


def test_a_row_s_menu_closed_stays_closed_as_a_job_s_result_swaps_its_table(
    browser: Browser,
) -> None:
    release = threading.Event()
    app = _RefreshingOrdersApp(release).create_starlette_app()
    try:
        with _serve(app) as url, browser.new_context(base_url=url) as context:
            page = context.new_page()
            page.goto("/")
            dupont = page.get_by_role("row").filter(has_text="Dupont")
            button = dupont.get_by_role("button", name="Actions")
            open_entry = page.get_by_role("menuitem", name="Open")
            with _posted(page):
                button.click()
            with _posted(page):
                open_entry.click()  # the job starts, held
            expect(dupont).to_be_focused()
            page.keyboard.press("Tab")  # onto the "⋮" button, without a click
            expect(button).to_be_focused()
            release.set()
            # the page asks for the job's result: the table's body swapped, with the list of
            # the row whose menu opened last, and its button given the focus back
            expect(page.get_by_role("cell", name="Dupont SA")).to_be_visible()
            expect(button).to_be_focused()
            listed = page.get_by_role("menuitem", name="Open", include_hidden=True)
            expect(listed).to_have_count(1)
            expect(listed).to_be_hidden()  # closed, as the user left it
    finally:
        release.set()


@pytest.fixture
def enlarge_page(browser: Browser, enlarge_base_url: str) -> Iterator[Page]:
    """Open the enlarging app like `page`, in a session of its own, scrolled to its end.

    There, the page would scroll back by the chart's height if the chart left its place.
    """
    context = browser.new_context(base_url=enlarge_base_url)
    page = context.new_page()
    page.set_viewport_size({"width": 1000, "height": 700})
    page.goto("/")
    expect(page.get_by_role("figure").locator("canvas").first).to_be_visible()
    page.mouse.wheel(0, 5000)

    def scrolled() -> None:
        assert page.evaluate("scrollY + innerHeight") == page.evaluate(
            "document.documentElement.scrollHeight"
        )

    _eventually(scrolled)
    yield page
    context.close()


def _places(page: Page) -> list[object]:
    """Get where the chart's neighbours are in the window, and how far the page scrolled."""
    boxes = [
        page.get_by_text("Left", exact=True).bounding_box(),
        _runs(page).bounding_box(),
        page.get_by_text("After", exact=True).bounding_box(),
    ]
    return [*boxes, page.evaluate("scrollY")]


def _runs(page: Page) -> Locator:
    """Get the table of runs, not the chart's legend."""
    return page.get_by_role("table").filter(has=page.get_by_role("columnheader", name="Run"))


def _covers_the_window(figure: Locator) -> None:
    box = figure.bounding_box()
    assert box is not None
    assert (box["x"], box["y"], box["width"], box["height"]) == (0, 0, 1000, 700)


def test_a_chart_enlarges_over_the_window_and_goes_back_where_it_was(enlarge_page: Page) -> None:
    page = enlarge_page
    figure = page.get_by_role("figure")
    places = _places(page)

    figure.get_by_role("button", name="Enlarge").click()

    expect(figure.get_by_role("button", name="Restore")).to_be_visible()
    _covers_the_window(figure)
    canvas = figure.locator("[data-chart] canvas").first

    def drawn_past_its_own_height() -> None:
        box = canvas.bounding_box()
        assert box is not None
        assert box["height"] > 3 * CHART_HEIGHT

    # uPlot draws again at the size of the room the page gives it
    _eventually(drawn_past_its_own_height)

    page.keyboard.press("Escape")

    expect(figure.get_by_role("button", name="Enlarge")).to_be_visible()
    assert _places(page) == places


def test_an_enlarged_chart_drawn_again_stays_enlarged_until_its_button_goes(
    enlarge_page: Page,
) -> None:
    page = enlarge_page
    figure = page.get_by_role("figure")
    places = _places(page)
    figure.get_by_role("button", name="Enlarge").click()
    expect(figure.get_by_role("button", name="Restore")).to_be_visible()

    # Redraw's new series swaps the whole figure: the new one goes over the window
    with _posted(page):
        page.keyboard.press("Alt+Shift+KeyR")
    expect(figure.get_by_role("button", name="Restore")).to_be_visible()
    _covers_the_window(figure)

    # its row hidden, then shown again: it went back to its place meanwhile
    with _posted(page):
        page.keyboard.press("Alt+Shift+KeyH")
    expect(figure).to_be_hidden()
    with _posted(page):
        page.keyboard.press("Alt+Shift+KeyH")
    expect(figure.get_by_role("button", name="Enlarge")).to_be_visible()
    assert _places(page) == places
    figure.get_by_role("button", name="Enlarge").click()

    # Lock takes its button away: it goes back to its place
    with _posted(page):
        page.keyboard.press("Alt+Shift+KeyL")
    expect(figure.get_by_role("button", name="Restore")).to_have_count(0)
    assert _places(page) == places


def test_an_enlarged_table_leaves_escape_to_its_search_and_keeps_its_button_s_text(
    enlarge_page: Page,
) -> None:
    page = enlarge_page
    table = page.locator("[data-enlargeable]").filter(has=_runs(page))
    table.get_by_role("button", name="Enlarge").click()
    search = table.get_by_role("searchbox")
    with _posted(page):
        search.press_sequentially("Run 3")
    expect(table.get_by_role("row")).to_have_count(1 + 1 + 10)  # headers, 3, 30 to 39

    with _posted(page):
        search.press("Escape")  # the browser empties the search
    expect(table.get_by_role("row")).to_have_count(1 + 40)
    expect(table.get_by_role("button", name="Restore")).to_be_visible()

    # the filter's editor swaps the table's bar, its button with it: still the one to restore
    with _posted(page):
        table.get_by_role("button", name="+ Filter").click()
    expect(table.get_by_role("button", name="Restore")).to_be_visible()

    table.get_by_role("button", name="Restore").press("Escape")
    expect(table.get_by_role("button", name="Enlarge")).to_be_visible()


#: the theme's error color, as the browser computes it
_ERROR_COLOR = """() => {
  const probe = document.body.appendChild(document.createElement("span"));
  probe.style.color = "var(--color-error)";
  const color = getComputedStyle(probe).color;
  probe.remove();
  return color;
}"""


@define_view
class _UnitMainView(MainView):
    frequency: FloatInputView = child(FloatInputView, value=868.0, unit="MHz")


@pytest.fixture(scope="module")
def unit_base_url() -> Iterator[str]:
    """Serve an app with a number field that has a unit, for the whole module."""
    with _serve(WebApplication(build_main_view=_UnitMainView).create_starlette_app()) as url:
        yield url


def test_a_number_field_s_unit_shows_at_its_right_the_text_stopping_before_it(
    browser: Browser, unit_base_url: str
) -> None:
    with browser.new_context(base_url=unit_base_url) as context:
        page = context.new_page()
        page.goto("/")
        frame = page.locator('[data-cui="float_input"]')
        field, unit = frame.locator("input"), frame.locator("label")
        expect(unit).to_have_text("MHz")
        frame_box, field_box, unit_box = (box.bounding_box() for box in (frame, field, unit))
        assert frame_box is not None
        assert field_box is not None
        assert unit_box is not None
        # the text's box ends where the unit starts, and the unit at the frame's right
        assert field_box["x"] + field_box["width"] <= unit_box["x"]
        frame_right = frame_box["x"] + frame_box["width"]
        assert 0 < frame_right - (unit_box["x"] + unit_box["width"]) < 24
        assert frame_box["y"] < unit_box["y"] < frame_box["y"] + frame_box["height"]

        unit.click()  # it puts the focus in the field
        expect(field).to_be_focused()

        # the frame, not the field in it, takes the color of a text that isn't a number
        valid_border = frame.evaluate("frame => getComputedStyle(frame).borderColor")
        page.keyboard.press("End")
        page.keyboard.type("9")
        page.keyboard.press("Tab")
        unit.click()
        focused_border = frame.evaluate("frame => getComputedStyle(frame).borderColor")
        page.keyboard.type("x")
        error = page.evaluate(_ERROR_COLOR)
        expect(frame).to_have_css("border-color", error)
        assert error not in (valid_border, focused_border)


@define_view
class _AloneMainView(MainView):
    """Fields outside a form, which has no line for their message."""

    fins: IntInputView = child(IntInputView, minimum=5, value=7, placeholder="Fins")
    days: DateRangeInputView = child(
        DateRangeInputView, minimum=datetime.date(2026, 6, 1), date_format="yyyy-MM-dd"
    )


def test_a_field_outside_a_form_is_marked_while_it_refuses_its_value(browser: Browser) -> None:
    app = WebApplication(build_main_view=_AloneMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        error = page.evaluate(_ERROR_COLOR)
        fins = page.get_by_placeholder("Fins")
        fins.press("Control+a")
        fins.press_sequentially("3")
        fins.press("Tab")
        expect(fins).to_have_css("border-color", error)
        expect(fins).to_have_attribute("aria-invalid", "true")

        # typed in again: the mark goes with the first key, and the field keeps every key
        fins.press("End")
        fins.press_sequentially("4")
        expect(fins).not_to_have_attribute("aria-invalid", "true")
        expect(fins).not_to_have_css("border-color", error)
        fins.press_sequentially("5")
        fins.press("Tab")
        expect(fins).not_to_have_attribute("aria-invalid", "true")
        expect(fins).to_have_value("345")

        # refused again for the same reason: marked again
        for typed in ("3", "4"):
            fins.press("Control+a")
            fins.press_sequentially(typed)
            fins.press("Tab")
            expect(fins).to_have_css("border-color", error)

        days = page.locator('[data-cui="date_range_input"]')
        start = days.locator("input").first
        start.press_sequentially("2026-02-31")
        start.press("Tab")
        expect(days.locator(".input").first).to_have_css("border-color", error)
        expect(start).to_have_value("2026-02-31")
        start.press("Control+a")
        start.press_sequentially("2026-06-02")
        expect(days.locator(".input").first).not_to_have_css("border-color", error)


def test_a_text_all_selected_stays_so_when_an_answer_draws_its_field_again(
    browser: Browser,
) -> None:
    app = WebApplication(build_main_view=_AloneMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        fins = page.get_by_placeholder("Fins")
        fins.press("Control+a")
        fins.press_sequentially("3")
        fins.press("Tab")
        expect(fins).to_have_attribute("aria-invalid", "true")
        fins.press("End")
        with _posted(page):
            fins.press_sequentially("4")

        # the user is back in the field before the answer that draws it without its mark
        held = _hold_next(
            page,
            "**/_composeui/widget/**",
            lambda request: "event=change" in (request.post_data or ""),
        )
        drawn = fins.element_handle()
        fins.press("Tab")
        _wait_for(page, lambda: len(held) == 1)
        fins.press("Control+a")
        route, answer = held[0]
        route.fulfill(response=answer)
        page.wait_for_function("field => !field.isConnected", arg=drawn)

        page.keyboard.type("6")
        expect(fins).to_have_value("6")


@define_view
class _HoursMainView(MainView):
    """An app that shows two times on the user's clock, in winter and in summer."""

    hours: LabelView = child(LabelView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        times = [
            datetime.datetime(2026, month, 1, 12, tzinfo=datetime.timezone.utc) for month in (1, 7)
        ]
        self.hours.text = " and ".join(
            time.astimezone(self.time_zone).strftime("%H:%M") for time in times
        )


@pytest.fixture(scope="module")
def hours_base_url() -> Iterator[str]:
    """Serve the app of `_HoursMainView`, for the whole module."""
    with _serve(WebApplication(build_main_view=_HoursMainView).create_starlette_app()) as url:
        yield url


@pytest.mark.parametrize(
    ("time_zone", "hours"),
    [("America/New_York", "07:00 and 08:00"), ("Asia/Tokyo", "21:00 and 21:00")],
)
def test_the_first_page_shows_times_on_the_browser_s_clock(
    browser: Browser, hours_base_url: str, time_zone: str, hours: str
) -> None:
    with browser.new_context(base_url=hours_base_url, timezone_id=time_zone) as context:
        page = context.new_page()
        page.goto("/")

        expect(page.get_by_text(hours)).to_be_visible()
        assert page.url == f"{hours_base_url}/"


def _without_scripts(browser: Browser, base_url: str) -> BrowserContext:
    return browser.new_context(base_url=base_url, java_script_enabled=False)


def _refusing_cookies(browser: Browser, base_url: str) -> BrowserContext:
    """Get a browser whose pages' scripts can't keep a cookie, as a privacy setting does."""
    context = browser.new_context(base_url=base_url)
    context.add_init_script(
        "Object.defineProperty(document, 'cookie', {get: () => '', set: () => {}})"
    )
    return context


@contextlib.contextmanager
def _loaded_documents(page: Page) -> Generator[list[str], None, None]:
    """List the addresses of the documents that `page` loads, until it asks for nothing more."""
    documents: list[str] = []
    page.on(
        "request",
        lambda request: (
            documents.append(request.url) if request.resource_type == "document" else None
        ),
    )
    yield documents
    page.wait_for_load_state("networkidle")  # never, for a page that loads without end


@pytest.mark.parametrize(
    ("open_context", "reloads"), [(_without_scripts, 0), (_refusing_cookies, 1)]
)
def test_a_browser_that_can_t_give_its_time_zone_opens_the_app_still(
    browser: Browser,
    hours_base_url: str,
    open_context: Callable[[Browser, str], BrowserContext],
    reloads: int,
) -> None:
    """On the server's clock, rather than a page that loads without end."""
    with open_context(browser, hours_base_url) as context:
        page = context.new_page()
        with _loaded_documents(page) as documents:
            page.goto("/")
            expect(page.get_by_text(re.compile(r"^\d\d:\d\d and \d\d:\d\d$"))).to_be_visible()

    assert documents == [
        *[f"{hours_base_url}/"] * (1 + reloads),
        f"{hours_base_url}/?cui-without-time-zone=",
    ]


class _CookieDroppingProxy:
    """A proxy before the app that takes the cookies out of the requests, or of the answers.

    A real one, not a route of Playwright's: that one's fetch keeps the answer's cookies in
    the browser, and Chromium adds its own to a request that a route lets through.
    """

    def __init__(self, app: ASGIApp, dropped: bytes) -> None:
        self._app = app
        self._dropped = dropped

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        async def send_without(message: Message) -> None:
            if message["type"] == "http.response.start":
                message["headers"] = self._without(message["headers"])
            await send(message)

        await self._app(
            {**scope, "headers": self._without(scope["headers"])}, receive, send_without
        )

    def _without(self, headers: Iterable[tuple[bytes, bytes]]) -> list[tuple[bytes, bytes]]:
        return [(name, value) for name, value in headers if name.lower() != self._dropped]


@pytest.mark.parametrize(
    ("dropped", "open_context"),
    [
        (b"cookie", Browser.new_context),
        (b"set-cookie", Browser.new_context),
        (b"set-cookie", _refusing_cookies),  # as a browser that keeps no cookie at all
    ],
    ids=["no-cookie-sent", "no-cookie-received", "no-cookie-kept"],
)
def test_a_browser_whose_cookies_never_come_back_is_told_so_and_loads_nothing_more(
    browser: Browser, dropped: bytes, open_context: Callable[..., BrowserContext]
) -> None:
    """Rather than a page whose first post finds no session, and reloads it without end."""
    app = WebApplication(build_main_view=_HoursMainView).create_starlette_app()
    app.add_middleware(_CookieDroppingProxy, dropped=dropped)
    with _serve(app) as url, open_context(browser, base_url=url) as context:
        page = context.new_page()
        with _loaded_documents(page) as documents:
            page.goto("/")
            expect(page.get_by_role("heading", name="This app needs cookies")).to_be_visible()

    assert documents == [f"{url}/", f"{url}/", f"{url}/?cui-without-time-zone="]


def test_a_table_scrolls_its_rows_in_its_max_height_until_enlarged(
    browser: Browser, capped_table_base_url: str
) -> None:
    context = browser.new_context(base_url=capped_table_base_url)
    page = context.new_page()
    page.set_viewport_size({"width": 1000, "height": 700})
    page.goto("/")
    frame = page.locator("[data-enlarge-body]")
    header = page.get_by_role("columnheader", name="Run")
    box = frame.bounding_box()
    assert box is not None
    assert box["height"] <= CAPPED_HEIGHT
    # the label after a hundred rows: in the window, the page not as long as the rows
    expect(page.get_by_text("After", exact=True)).to_be_in_viewport()

    frame.evaluate("frame => { frame.scrollTop = frame.scrollHeight; }")

    expect(page.get_by_role("cell", name="Run 99", exact=True)).to_be_in_viewport()
    header_box, frame_box = header.bounding_box(), frame.bounding_box()
    assert header_box is not None
    assert frame_box is not None
    assert frame_box["y"] <= header_box["y"] < frame_box["y"] + header_box["height"]
    last = page.get_by_role("row", name="Run 99")

    last.click()

    # swapped back with the click's selection, where the user scrolled it
    expect(last).to_have_attribute("aria-current", "true")
    expect(page.get_by_role("cell", name="Run 99", exact=True)).to_be_in_viewport()

    page.get_by_role("button", name="Enlarge").click()

    def taller() -> None:
        enlarged = frame.bounding_box()
        assert enlarged is not None
        assert enlarged["height"] > 2 * CAPPED_HEIGHT

    _eventually(taller)
    context.close()


@pytest.mark.browser
def test_a_large_table_scrolls_its_rows_in_its_max_height_until_enlarged(
    browser: Browser, capped_source_table_base_url: str
) -> None:
    context = browser.new_context(base_url=capped_source_table_base_url)
    page = context.new_page()
    page.set_viewport_size({"width": 1000, "height": 900})
    page.goto("/")
    frame = page.locator("[data-enlarge-body]")
    expect(page.get_by_role("cell", name="Room 0", exact=True)).to_be_visible()
    box = frame.bounding_box()
    assert box is not None
    # under its classes' 36rem, 576 pixels
    assert box["height"] == CAPPED_HEIGHT

    page.get_by_role("button", name="Enlarge").click()

    def taller() -> None:
        enlarged = frame.bounding_box()
        assert enlarged is not None
        assert enlarged["height"] > 2 * CAPPED_HEIGHT

    _eventually(taller)
    context.close()


@pytest.mark.browser
def test_a_tree_scrolls_its_nodes_in_its_max_height_and_keeps_its_scroll_through_a_click(
    browser: Browser, tall_site_base_url: str
) -> None:
    context = browser.new_context(base_url=tall_site_base_url)
    page = context.new_page()
    page.set_viewport_size({"width": 1000, "height": 700})
    page.goto("/")
    lists = page.locator("[data-keep-scroll]")
    box = lists.bounding_box()
    assert box is not None
    assert box["height"] <= CAPPED_TREE_HEIGHT
    # the label after forty nodes: in the window, the page not as long as the nodes
    expect(page.get_by_text("After", exact=True)).to_be_in_viewport()
    lists.evaluate("lists => { lists.scrollTop = lists.scrollHeight; }")
    node = page.get_by_role("button", name="Building 39")

    node.click()

    # swapped back with the click's selection, where the user scrolled it
    expect(node).to_have_attribute("aria-current", "true")
    expect(node).to_be_in_viewport()
    assert lists.evaluate("lists => lists.scrollTop") > 0

    page.get_by_role("searchbox").fill("Building 1")

    # other nodes: from their top
    expect(page.get_by_role("button", name="Building 1", exact=True)).to_be_in_viewport()
    assert lists.evaluate("lists => lists.scrollTop") == 0
    context.close()


@pytest.mark.browser
def test_a_markdown_view_scrolls_its_text_in_its_max_height_with_the_keys(
    browser: Browser, long_help_base_url: str
) -> None:
    context = browser.new_context(base_url=long_help_base_url)
    page = context.new_page()
    page.set_viewport_size({"width": 1000, "height": 700})
    page.goto("/")
    text = page.locator(".cui-markdown")
    box = text.bounding_box()
    assert box is not None
    assert box["height"] <= CAPPED_HELP_HEIGHT
    # the label after forty paragraphs: in the window, the page not as long as the text
    expect(page.get_by_text("After", exact=True)).to_be_in_viewport()

    text.focus()
    page.keyboard.press("End")

    expect(page.get_by_text("Step 39.", exact=True)).to_be_in_viewport()
    context.close()


@pytest.mark.browser
def test_a_text_editor_takes_its_height_until_enlarged(
    browser: Browser, sized_deck_base_url: str
) -> None:
    context = browser.new_context(base_url=sized_deck_base_url)
    page = context.new_page()
    page.set_viewport_size({"width": 1000, "height": 1000})
    page.goto("/")
    body = page.locator(".cui-editor-body")
    box = body.bounding_box()
    assert box is not None
    # over its stylesheet's 24rem, 384 pixels
    assert box["height"] == DECK_HEIGHT

    page.get_by_role("button", name="Enlarge").click()

    def taller() -> None:
        enlarged = body.bounding_box()
        assert enlarged is not None
        assert enlarged["height"] > DECK_HEIGHT + 200

    _eventually(taller)
    context.close()


@define_view
class _RunMenu(Menu):
    title: str = "Run"
    keep: ActionView = child(ActionView, text="Keep the run", shortcut="Ctrl+k")


@define_view
class _DecisionsMainView(MainView):
    """Runs to keep, with a button that counts them, a shortcut, and notes.

    `kept` holds the run selected at each decision.
    """

    run_menu: _RunMenu = child(_RunMenu)
    runs: TableView = child(TableView)
    keep: ButtonView = child(ButtonView, text="Keep, 0 kept")
    kept: LabelView = child(LabelView, text="Kept:")
    notes: TextAreaView = child(TextAreaView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.runs.headers = ["Run"]
        self.runs.rows = [["Run 1"], ["Run 2"], ["Run 3"]]
        self.keep.clicked.connect(self._keep)
        self.run_menu.keep.triggered.connect(self._keep)

    def _keep(self) -> None:
        self.kept.text += "".join(f" {self.runs.rows[row][0]};" for row in self.runs.selected_rows)
        # the answer draws the button again, while its other clicks wait
        self.keep.text = f"Keep, {self.kept.text.count(';')} kept"


def _hold_the_posts(page: Page) -> list[Route]:
    """Hold the page's next posts to its widgets, as a slow network does, and get them."""
    held: list[Route] = []

    def hold(route: Route) -> None:
        if _reports_permission(route.request):
            route.continue_()
        else:
            held.append(route)

    page.route("**/_composeui/widget/**", hold)
    return held


@pytest.mark.parametrize("way", ["button", "shortcut"])
def test_quick_clicks_each_act_on_the_row_clicked_before_them(browser: Browser, way: str) -> None:
    app = WebApplication(build_main_view=_DecisionsMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        held = _hold_the_posts(page)
        clicks = 0
        for run in ("Run 1", "Run 2", "Run 3"):
            page.get_by_role("cell", name=run).click()
            for _ in range(2):  # the second one of a user who clicks twice acts too
                if way == "button":
                    page.get_by_role("button", name="Keep, 0 kept").click()
                else:
                    page.keyboard.press("Alt+Shift+k")
            clicks += 3
            _wait_for_held(page, held, clicks)  # none waits for the answer to another

        for route in held:
            route.continue_()
        expect(page.get_by_text("Kept:")).to_have_text(
            "Kept: Run 1; Run 1; Run 2; Run 2; Run 3; Run 3;"
        )
        expect(page.get_by_role("button", name="Keep, 6 kept")).to_be_visible()


@pytest.mark.parametrize("pressed", ["Keep, 0 kept", "Run 2"])
def test_a_click_acts_although_an_answer_draws_its_target_during_the_press(
    browser: Browser, pressed: str
) -> None:
    app = WebApplication(build_main_view=_DecisionsMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        held = _hold_the_posts(page)
        # the answer to this click draws the table; to the next one, the button
        page.get_by_role("cell", name="Run 1").click()
        page.get_by_role("button", name="Keep, 0 kept").click()
        _wait_for_held(page, held, 2)
        page.get_by_text(pressed, exact=True).hover()
        page.mouse.down()
        for route in held:
            route.continue_()
        expect(page.get_by_role("button", name="Keep, 1 kept")).to_be_visible()
        expect(page.locator("tr[aria-current=true]")).to_contain_text("Run 1")
        page.mouse.up()
        _wait_for_held(page, held, 3)
        held[2].continue_()

        if pressed == "Run 2":
            expect(page.locator("tr[aria-current=true]")).to_contain_text("Run 2")
        else:
            expect(page.get_by_role("button", name="Keep, 2 kept")).to_be_visible()


def _draw_during_a_press(page: Page, held: list[Route], answers: Callable[[], None]) -> None:
    """Press the mouse where it is, let the held answers show, then release it."""
    page.mouse.down(click_count=2)
    for route in held:
        route.continue_()
    answers()
    page.mouse.up(click_count=2)


@pytest.mark.parametrize("activates_on_click", [False, True])
def test_a_double_click_opens_a_row_once_although_an_answer_draws_it_during_the_press(
    browser: Browser, *, activates_on_click: bool
) -> None:
    def build() -> _DecisionsMainView:
        main_view = _DecisionsMainView()
        main_view.runs.activates_on_click = activates_on_click
        return main_view

    app = WebApplication(build_main_view=build).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        held = _hold_the_posts(page)
        page.get_by_role("cell", name="Run 2").click()
        first = 2 if activates_on_click else 1
        _wait_for_held(page, held, first)
        _draw_during_a_press(
            page, held, lambda: expect(page.locator("tr[aria-current=true]")).to_be_visible()
        )
        page.get_by_role("button", name="Keep, 0 kept").click()  # leaves after any other
        # the second click of the double click selects nothing, and only a plain row opens at it
        _wait_for_held(page, held, 3)

        events = [json.dumps(route.request.post_data_json) for route in held]
        assert sum("activate_row" in event for event in events) == 1
        assert events[-1] == '{"event": "click"}'


@define_view
class _RunsToShowMainView(MainView):
    """A check box whose text a button changes, which draws it again."""

    is_shown: CheckBoxView = child(CheckBoxView, text="Show the runs")
    rename: ButtonView = child(ButtonView, text="Draw")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.rename.clicked.connect(self._draw)

    def _draw(self) -> None:
        self.is_shown.text = "Show the 3 runs"


def test_a_press_on_a_check_box_s_text_checks_it_although_an_answer_draws_it(
    browser: Browser,
) -> None:
    app = WebApplication(build_main_view=_RunsToShowMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        held = _hold_the_posts(page)
        page.get_by_role("button", name="Draw").click()
        _wait_for_held(page, held, 1)
        text = page.get_by_text("Show the runs")
        text.hover()
        page.mouse.down()
        held[0].continue_()
        expect(page.get_by_text("Show the 3 runs")).to_be_visible()
        page.mouse.up()

        expect(page.get_by_role("checkbox", name="Show the 3 runs")).to_be_checked()
        _wait_for_held(page, held, 2)


def test_a_click_acts_on_no_other_node_that_an_answer_puts_in_its_place(browser: Browser) -> None:
    def build() -> SiteMainView:
        main_view = SiteMainView()
        main_view.site.nodes = [TreeNode("Hall"), TreeNode("Yard"), TreeNode("Roof")]

        def reverse() -> None:
            main_view.site.nodes = list(reversed(main_view.site.nodes))

        main_view.site.selection_changed.connect(reverse)
        return main_view

    app = WebApplication(build_main_view=build).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        held = _hold_the_posts(page)
        page.get_by_role("button", name="Yard").click()
        _wait_for_held(page, held, 1)
        page.get_by_role("button", name="Hall").hover()
        _draw_during_a_press(
            page,
            held,
            # first, once the answer shows
            lambda: expect(page.locator("[id*='-node-']").first).to_have_text("Roof"),
        )
        page.get_by_role("button", name="Yard").click()  # leaves after any other
        _wait_for_held(page, held, 2)

        assert "Yard" in (held[-1].request.post_data or "")


def _hold_down(page: Page, key: str) -> None:
    """Press `key` and keep it down until it repeated twice, as the browser reports it."""
    for _ in range(3):
        page.keyboard.down(key)


def test_a_key_held_down_acts_once_but_in_a_text_of_several_lines(browser: Browser) -> None:
    app = WebApplication(build_main_view=_DecisionsMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        page.get_by_role("cell", name="Run 1").click()
        page.get_by_role("button", name="Keep, 0 kept").focus()
        _hold_down(page, "Enter")
        page.keyboard.up("Enter")
        page.keyboard.down("Alt")
        page.keyboard.down("Shift")
        _hold_down(page, "k")
        for key in ("k", "Shift", "Alt"):
            page.keyboard.up(key)
        expect(page.get_by_text("Kept:")).to_have_text("Kept: Run 1; Run 1;")
        # the server handles this one after any other that left
        page.get_by_role("cell", name="Run 2").click()
        page.get_by_role("button", name="Keep,").click()
        expect(page.get_by_text("Kept:")).to_have_text("Kept: Run 1; Run 1; Run 2;")

        notes = page.locator("textarea")
        notes.focus()
        _hold_down(page, "Enter")
        page.keyboard.up("Enter")
        expect(notes).to_have_value("\n\n\n")


def test_a_key_held_down_on_a_large_table_copies_its_rows_once(browser: Browser) -> None:
    app = WebApplication(build_main_view=RoomsDataMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        with _posted(page):
            page.get_by_role("cell", name="Kitchen").click()
        held = _hold_the_posts(page)
        page.keyboard.down("Control")
        _hold_down(page, "c")
        page.keyboard.up("c")
        page.keyboard.up("Control")
        page.get_by_role("cell", name="Hall").click()  # leaves after any other
        _wait_for_held(page, held, 2)
        for route in held:
            route.continue_()


@define_view
class _LeftPane(VerticalView):
    left: LabelView = child(LabelView, text="Left")


@define_view
class _RightPane(VerticalView):
    right: LabelView = child(LabelView, text="Right")


@define_view
class _TwoPanes(SplitterView):
    left: _LeftPane = child(_LeftPane)
    right: _RightPane = child(_RightPane)


@define_view
class _RunTab(TabPage):
    text: LabelView = child(LabelView, text="A run")


@define_view
class _FourTabs(TabView):
    first: _RunTab = child(_RunTab, title="Run 1")
    second: _RunTab = child(_RunTab, title="Run 2")
    third: _RunTab = child(_RunTab, title="Run 3")
    fourth: _RunTab = child(_RunTab, title="Run 4")


@define_view
class _HeldKeysMainView(MainView):
    """The controls that a key held down changes at each repeat."""

    panes: _TwoPanes = child(_TwoPanes)
    material: ComboBoxView[str] = child(
        ComboBoxView, values={"Steel": "s", "Copper": "c", "Brass": "b", "Lead": "l"}, value="s"
    )
    size: RadioGroupView[int] = child(
        RadioGroupView, values={"Small": 1, "Medium": 2, "Large": 3, "Huge": 4}, value=1
    )
    pages: _FourTabs = child(_FourTabs)
    map: MapView = child(MapView, title="Sites", background=None)


@define_view
class _FixedPanes(_TwoPanes):
    """The app gives the first pane three quarters of the width, whatever the user drags."""

    sizes: list[int] = attrs.field(factory=lambda: [1, 1], converter=lambda _sizes: [3, 1])


@define_view
class _FixedPanesMainView(MainView):
    panes: _FixedPanes = child(_FixedPanes)


def test_a_splitter_s_border_keeps_the_focus_when_the_app_changes_the_sizes(
    browser: Browser,
) -> None:
    app = WebApplication(build_main_view=_FixedPanesMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        border = page.get_by_role("separator")
        border.focus()
        for _ in range(2):  # the second key too
            with _posted(page):
                page.keyboard.press("ArrowLeft")
            expect(border).to_have_attribute("aria-valuenow", "75")
            expect(border).to_be_focused()


@pytest.mark.parametrize(
    ("control", "key", "back"),
    [
        ("select", "ArrowDown", "ArrowUp"),
        (".cui-splitter-border", "ArrowRight", "ArrowLeft"),
        ("[data-map]", "+", "-"),
        ("input[type=radio]:checked", "ArrowDown", "ArrowUp"),
        ("[role=tab][aria-selected=true]", "ArrowRight", "ArrowLeft"),
    ],
)
def test_a_key_held_down_on_a_value_posts_the_first_change_then_the_last(
    browser: Browser, control: str, key: str, back: str
) -> None:
    app = WebApplication(build_main_view=_HeldKeysMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        if control == "[data-map]":
            expect(page.get_by_role("region", name="Sites").locator("canvas")).to_be_visible()
        # as in Firefox: an arrow on a closed list changes its value at each repeat, and doesn't
        # open it. Chromium has `base-select`, and without it, its version 153 ignores the repeats
        page.locator("select").evaluate(
            """list => {
              list.style.appearance = "auto";
              list.addEventListener("keydown", event => {
                if (!event.repeat) return;
                event.preventDefault();
                list.selectedIndex += event.key === "ArrowDown" ? 1 : -1;
                list.dispatchEvent(new Event("change", {bubbles: true}));
              });
            }"""
        )
        held = _hold_the_posts(page)
        page.locator(control).first.focus()
        _hold_down(page, key)
        page.keyboard.up(key)
        _wait_for_held(page, held, 2)
        # the key still down, its last value goes before what the user does next
        _hold_down(page, back)
        page.get_by_text("Left").first.click()
        _wait_for_held(page, held, 4)
        page.keyboard.up(back)
        page.locator(control).first.focus()
        _hold_down(page, key)
        page.keyboard.down("Shift")
        _wait_for_held(page, held, 6)
        page.keyboard.up("Shift")
        page.keyboard.up(key)
        page.keyboard.press(back)  # leaves after any other
        _wait_for_held(page, held, 7)

        # the values one, three, two and no steps away: none of them is one in between
        assert len({route.request.post_data for route in held[:4]}) == 4
        for route in held:
            route.continue_()


@define_view
class _KeptRoomsMainView(RoomsDataMainView):
    """A large table of rooms to sort, and a button that keeps the one selected."""

    keep: ButtonView = child(ButtonView, text="Keep")
    kept: LabelView = child(LabelView, text="Kept:")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.keep.clicked.connect(self._keep)

    def _keep(self) -> None:
        self.kept.text += "".join(f" {row_id};" for row_id in self.rooms.selected_ids)


def test_a_click_on_a_large_table_s_row_before_a_sort_shows_acts_on_that_row(
    browser: Browser,
) -> None:
    app = WebApplication(build_main_view=_KeptRoomsMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        held = _hold_the_posts(page)
        page.get_by_role("columnheader", name="Room").get_by_role("button").click()
        _wait_for_held(page, held, 1)
        # Bedroom, the last room, comes first once sorted: the page still shows Kitchen there
        page.get_by_role("cell", name="Kitchen").click()
        page.get_by_role("button", name="Keep").click()
        _wait_for_held(page, held, 3)

        for route in held:
            route.continue_()
        expect(page.get_by_text("Kept:")).to_have_text("Kept: 0;")
        expect(page.locator("tr[aria-current=true]")).to_contain_text("Kitchen")


@pytest.fixture
def knob_page(browser: Browser) -> Iterator[Page]:
    """Open the app whose knob a script of its own draws."""
    app = WebApplication(build_main_view=KnobMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        yield page


def _knob_log(page: Page) -> list[str]:
    log: list[str] = page.evaluate("window.knobLog")
    return log


def test_a_script_draws_a_view_and_exchanges_its_values(knob_page: Page) -> None:
    page = knob_page
    knob = page.get_by_role("slider", name="Knob")
    expect(knob).to_have_value("3")
    expect(page.get_by_text("3 bar", exact=True)).to_be_visible()

    with _posted(page):
        knob.press("ArrowRight")
    expect(page.get_by_text("Turned to 4")).to_be_visible()

    page.get_by_role("button", name="Double").click()
    expect(knob).to_have_value("8")
    expect(page.get_by_text("8 bar", exact=True)).to_be_visible()
    # drawn once, told the change of the app's code alone, not the user's own
    assert _knob_log(page) == ["mount", "update value"]


def test_the_last_value_that_a_script_sets_wins(knob_page: Page) -> None:
    """Many changes in a row, such as a drag's, while the first post waits for its answer."""
    page = knob_page
    knob = page.get_by_role("slider", name="Knob")
    expect(knob).to_have_value("3")
    for _ in range(20):
        knob.press("ArrowRight")
    expect(page.get_by_text("Turned to 23")).to_be_visible()
    # a click sends the last value first
    knob.press("ArrowRight")
    page.get_by_role("button", name="Double").click()
    expect(page.get_by_text("48 bar", exact=True)).to_be_visible()
    expect(knob).to_have_value("48")


def test_each_event_that_a_script_emits_reaches_the_app(knob_page: Page) -> None:
    """The same event again too, and after the value set before it."""
    page = knob_page
    knob = page.get_by_role("slider", name="Knob")
    expect(knob).to_have_value("3")
    marks = page.get_by_text("Marks:")
    held = _hold_the_posts(page)
    shown = page.get_by_role("status").filter(has_text="bar")
    # the first value's post waits for its answer: the second value waits for that one
    knob.press("ArrowRight")
    _wait_for_held(page, held, 1)
    knob.press("ArrowRight")
    for _ in range(3):
        shown.click()
    _wait_for_held(page, held, 5)
    for route in held:
        route.continue_()
    expect(marks).to_have_text("Marks: 5 at 5; 5 at 5; 5 at 5;")

    page.unroute_all()
    knob.press("Delete")
    expect(marks).to_have_text("Marks:")
    # why the server refuses a value, for the script's author
    with page.expect_console_message(lambda message: "can't emit the value" in message.text):
        knob.press("Insert")


def _disabled_knob_view() -> KnobMainView:
    main_view = KnobMainView()
    main_view.knob.is_enabled = False
    return main_view


def test_a_script_emits_nothing_from_a_disabled_view(browser: Browser) -> None:
    """The server would refuse it: the browser's console would show an error at each click."""
    app = WebApplication(build_main_view=_disabled_knob_view).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        posts: list[str] = []

        def record(request: PageRequest) -> None:
            posts.append(request.post_data or "")

        page.on("request", record)
        page.get_by_role("status").filter(has_text="bar").click()
        with _posted(page):
            page.get_by_role("button", name="Double").click()
        expect(page.get_by_text("6 bar", exact=True)).to_be_visible()
        assert [post for post in posts if "marked" in post] == []


def test_a_script_waits_for_its_stylesheets_to_draw(knob_page: Page) -> None:
    """It may measure what it draws."""
    page = knob_page
    held: list[Route] = []

    def hold(route: Route) -> None:
        held.append(route)

    page.route("**/knob.css", hold)
    page.reload(wait_until="commit")  # its load waits for the stylesheet
    _wait_for_held(page, held, 1)
    # the script itself could run by now
    page.evaluate("import('/_composeui/widget-files/tests_knob.knob/knob.js').then(() => null)")
    assert page.get_by_role("slider", name="Knob").count() == 0
    held[0].continue_()
    expect(page.get_by_role("slider", name="Knob")).to_be_visible()
    assert page.evaluate("window.knobOutline") == "rgb(1, 2, 3)"


def test_a_script_and_its_stylesheet_load_again_after_the_network_fails(knob_page: Page) -> None:
    """A short cut of the network, with nothing for the user to do."""
    page = knob_page
    expect(page.get_by_role("slider", name="Knob")).to_be_visible()
    asked: list[str] = []

    def fail_twice(route: Route) -> None:
        name = route.request.url.rsplit("/", 1)[1]
        asked.append(name)
        if name.endswith("?retry=2"):
            route.continue_()
        else:
            route.abort()

    page.route(re.compile(r"/knob\.(js|css)"), fail_twice)
    page.reload()
    expect(page.get_by_role("slider", name="Knob")).to_be_visible(timeout=15_000)
    assert asked == [
        f"knob.{kind}{retry}" for kind in ("css", "js") for retry in ("", "?retry=1", "?retry=2")
    ]
    assert page.evaluate("window.knobOutline") == "rgb(1, 2, 3)"
    expect(page.get_by_text("This widget can't be shown.")).to_be_hidden()


@define_view
class _TurnMainView(MainView):
    left: TurnView = child(TurnView, name="left")
    right: TurnView = child(TurnView, name="right")
    reset: ButtonView = child(ButtonView, text="Reset")
    show: ButtonView = child(ButtonView, text="Show another")
    other: TurnView = child(TurnView, name="other", is_visible=False)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.reset.clicked.connect(lambda: setattr(self.left, "value", 0))
        self.show.clicked.connect(lambda: setattr(self.other, "is_visible", True))


@pytest.fixture
def turn_context(browser: Browser, tmp_path: Path, packages: None) -> Iterator[BrowserContext]:
    """Open an app with the widgets of a package whose web renderer adds its files to the page."""
    del packages  # its own `sys.path`
    install_turn_package(tmp_path)
    app = WebApplication(build_main_view=_TurnMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        yield context


def _turn_outline(page: Page) -> str:
    outline: str = page.locator("test-turn").first.evaluate("e => getComputedStyle(e).outlineColor")
    return outline


def test_a_package_s_renderer_adds_its_files_to_the_page_once(turn_context: BrowserContext) -> None:
    page = turn_context.new_page()
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url.rsplit("/", 1)[1]))
    page.goto("/")
    with _posted(page):
        page.get_by_role("button", name="Turn left").click()
    expect(page.get_by_text("left is at 1")).to_be_visible()
    assert _turn_outline(page) == "rgb(4, 5, 6)"

    # the answer replaced the HTML: the script draws in the new one
    with _posted(page):
        page.get_by_role("button", name="Turn left").click()
    expect(page.get_by_text("left is at 2")).to_be_visible()
    page.get_by_role("button", name="Reset").click()
    expect(page.get_by_text("left is at 0")).to_be_visible()
    page.get_by_role("button", name="Show another").click()
    page.get_by_role("button", name="Turn other").click()
    expect(page.get_by_text("other is at 1")).to_be_visible()

    assert [asked.count(name) for name in ("turn.css", "steps.js", "turn.js")] == [1, 1, 1]
    assert page.evaluate("window.turnRuns") == 1


def test_a_package_s_files_load_again_after_the_network_fails(turn_context: BrowserContext) -> None:
    page = turn_context.new_page()
    asked: list[str] = []

    def fail_once(route: Route) -> None:
        asked.append(route.request.url.rsplit("/", 1)[1])
        if "?retry=" in route.request.url:
            route.continue_()
        else:
            route.abort()

    page.route(re.compile(r"/(turn|steps)\.(js|css)"), fail_once)
    page.goto("/")
    page.get_by_role("button", name="Turn right").click()
    expect(page.get_by_text("right is at 1")).to_be_visible()
    assert _turn_outline(page) == "rgb(4, 5, 6)"
    expect(page.get_by_role("alert").filter(has_text="can't be shown")).to_have_count(0)
    # the stylesheet, then each script once the one before ran
    names = ("turn.css", "steps.js", "turn.js")
    assert asked == [name + retry for name in names for retry in ("", "?retry=1")]


def test_a_package_s_stylesheet_that_never_came_loads_with_the_next_widget(
    turn_context: BrowserContext,
) -> None:
    page = turn_context.new_page()
    page.route(re.compile(r"/turn\.css"), lambda route: route.abort())
    page.goto("/")
    turn = page.get_by_role("button", name="Turn left")
    expect(turn).to_be_visible(timeout=15_000)  # without its style, rather than not at all
    page.unroute(re.compile(r"/turn\.css"))
    page.get_by_role("button", name="Show another").click()
    _eventually(lambda: _assert_in(_turn_outline(page), ["rgb(4, 5, 6)"]))


def test_a_package_s_script_that_fails_as_it_runs_runs_once(turn_context: BrowserContext) -> None:
    page = turn_context.new_page()
    messages: list[str] = []
    page.on("console", lambda message: messages.append(message.text))
    code = "window.runs = (window.runs || 0) + 1; undefined.turn();"
    page.route(
        re.compile(r"/turn\.js"),
        lambda route: route.fulfill(body=code, content_type="text/javascript"),
    )
    page.goto("/")
    failed = page.get_by_role("alert").filter(has_text="Reload the page to try again.")
    expect(failed).to_have_count(2)
    assert page.evaluate("window.runs") == 1
    assert any("reading 'turn'" in message for message in messages)  # the script's own error


def test_a_message_takes_the_place_of_a_package_s_widget_until_its_files_load(
    turn_context: BrowserContext,
) -> None:
    page = turn_context.new_page()
    is_down = True

    def fail(route: Route) -> None:
        if is_down:
            route.abort()
        else:
            route.continue_()

    page.route(re.compile(r"/turn\.js"), fail)
    page.goto("/")
    failed = page.get_by_role("alert").filter(has_text="Reload the page to try again.")
    expect(failed).to_have_count(2, timeout=15_000)
    expect(page.get_by_text("left is at 0")).to_be_hidden()

    # another widget of the package, once the network is back, brings the others back too, shown
    # as the script draws in them: it can measure them
    is_down = False
    page.get_by_role("button", name="Show another").click()
    expect(page.get_by_text("other is at 0")).to_be_visible()
    expect(failed).to_have_count(0)
    expect(page.get_by_text("Kept hidden").first).to_be_hidden()
    page.get_by_role("button", name="Turn left").click()
    expect(page.get_by_text("left is at 1")).to_be_visible()
    assert page.evaluate("window.turnWidths.every((width) => width > 0)")


def test_a_message_takes_the_place_of_a_package_s_widget_that_the_app_refuses(
    turn_context: BrowserContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = attrs.evolve(TURN_FILES, needs=PageNeeds(eval=True))
    monkeypatch.setattr(TurnRenderer, "page_files", files)
    page = turn_context.new_page()
    page.goto("/")
    refused = page.get_by_role("alert").filter(has_text="the app doesn't allow what it needs")
    expect(refused).to_have_count(2)
    expect(page.get_by_text("left is at 0")).to_be_hidden()
    page.get_by_role("button", name="Show another").click()  # the rest of the page works
    expect(refused).to_have_count(3)
    assert page.evaluate("window.turnRuns") is None


def _code_html(renderer: TurnRenderer, *, oob: bool = False) -> Markup:
    """Draw a package's widget with code in its HTML, of each kind that htmx can run."""
    run = "window.ran = true"
    return Html(
        '<div {}><button hx-on:click="{}">Handler</button>'
        """<button hx-post="/_composeui/widget/{}" hx-vals="js:{{'step': {}}}">Value</button>"""
        '<button hx-post="/_composeui/widget/{}" hx-trigger="click[{}]">Filter</button>'
        '<button hx-post="https://example.com/taken">Elsewhere</button>'
        '<script src="/_composeui/static/ran.js"></script>'
        # htmx puts what it holds in the page, once it comes in an answer
        '<template hx-swap-oob="beforeend:body">'
        '<script src="/_composeui/static/ran.js?template"></script></template></div>'
    ).format(
        renderer._root_attributes(oob=oob),  # noqa: SLF001 (what a package's renderer calls)
        run,
        renderer.widget_id,
        run,
        renderer.widget_id,
        run,
    )


def test_htmx_runs_no_code_of_the_page_s_markup_even_where_the_app_allows_eval(
    browser: Browser, tmp_path: Path, packages: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    del packages  # its own `sys.path`
    install_turn_package(tmp_path)
    monkeypatch.setattr(TurnRenderer, "to_html", _code_html)
    needs = PageNeeds(eval=True)
    monkeypatch.setattr(TurnRenderer, "page_files", attrs.evolve(TURN_FILES, needs=needs))
    app = WebApplication(
        build_main_view=_TurnMainView, settings=WebSettings(page_needs=needs)
    ).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        refused: list[str] = []
        page.on("console", lambda message: refused.append(message.text))
        asked: list[str] = []
        page.on("request", lambda request: asked.append(request.url))
        page.goto("/")
        assert page.evaluate("new Function('return 1')()") == 1  # the policy allows it
        for name in ("Handler", "Value", "Filter"):
            page.get_by_role("button", name=name).first.click()
            assert _comes_true(page, lambda: any("runs no code" in text for text in refused))
            refused.clear()
        page.get_by_role("button", name="Elsewhere").first.click()
        assert _comes_true(page, lambda: any("its own server only" in text for text in refused))
        asked.clear()
        page.get_by_role("button", name="Show another").click()  # one more, in an answer
        expect(page.get_by_role("button", name="Filter")).to_have_count(3)
        assert page.evaluate("window.ran") is None
        assert not any("ran.js" in address for address in asked)


def _replacing_html(renderer: TurnRenderer, *, oob: bool = False) -> Markup:
    """Draw a package's widget whose next post replaces the one under way."""
    return Html(
        '<div {}><p>{} is at {}</p><input type="hidden" name="unused">'
        '<button hx-post="/_composeui/widget/{}" hx-sync="this:replace" hx-swap="none"'
        """ hx-vals='{{"event": "turned", "value": "7"}}'>Turn</button></div>"""
    ).format(
        renderer._root_attributes(oob=oob),  # noqa: SLF001 (what a package's renderer calls)
        renderer._view.name,  # noqa: SLF001 (its own view)
        renderer._view.value,  # noqa: SLF001 (its own view)
        renderer.widget_id,
    )


def test_an_answer_that_waits_its_turn_shows_though_the_next_post_replaces_its_request(
    turn_context: BrowserContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The server did what it says, and the next answer doesn't say it again."""
    monkeypatch.setattr(TurnRenderer, "to_html", _replacing_html)
    page = _clocked_page(turn_context)
    held = _hold_the_first(page)
    page.get_by_role("button", name="Show another").click()
    _wait_for_held(page, held, 1)
    _pause_clock(page)
    turn = page.get_by_role("button", name="Turn").first
    with _received(page):
        turn.click()
    expect(page.get_by_text("left is at 7")).to_have_count(0)  # it waits for the one held
    with _received(page):
        turn.click()
    _let_go(page, held, is_paused=True)
    expect(page.get_by_text("left is at 7")).to_be_visible()


def test_a_script_draws_the_field_of_a_form_row(browser: Browser) -> None:
    """Its label names it, and its script knows when the row's check refuses the value."""
    app = WebApplication(build_main_view=KnobFormMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        row = page.get_by_role("group", name="Angle")
        knob = row.get_by_role("slider", name="Turn")
        expect(knob).to_have_value("45")
        expect(knob).to_have_attribute("data-refused", "false")

        knob.press("End")
        expect(page.get_by_text("Angle of 100")).to_be_visible()
        expect(row).to_have_accessible_description("At most 90 deg")
        expect(row).to_have_attribute("aria-invalid", "true")
        expect(knob).to_have_attribute("data-refused", "true")

        knob.press("Home")  # the app gives the row another label, with a help
        row = page.get_by_role("group", name="Flat")
        knob = row.get_by_role("slider", name="Turn")
        expect(knob).to_have_attribute("data-refused", "false")
        expect(row).not_to_have_attribute("aria-invalid", "true")
        expect(row).to_have_accessible_description(re.compile("Along the ground"))


def test_an_answer_keeps_the_value_set_since_its_request(knob_page: Page) -> None:
    """The app changes the field that the user is changing: the user's last value stays."""
    page = knob_page
    knob = page.get_by_role("slider", name="Knob")
    expect(knob).to_have_value("3")
    held: list[tuple[Route, APIResponse]] = []

    def hold(route: Route) -> None:
        if len(held) == 0:
            held.append((route, route.fetch()))  # the server has it, the page not its answer
        else:
            route.continue_()

    page.route("**/_composeui/widget/*", hold)
    page.get_by_role("button", name="Double").click()
    _wait_for_held(page, held, 1)
    knob.press("ArrowRight")
    expect(page.get_by_text("Turned to 4")).to_be_visible()
    field = page.locator("[data-field=value]").element_handle()
    ((route, answer),) = held
    route.fulfill(response=answer)
    page.wait_for_function("(field) => !field.isConnected", arg=field)  # the answer is shown

    expect(knob).to_have_value("4")
    assert _knob_log(page) == ["mount"]


@define_view
class _KnobPage(PageView):
    route = "knob"
    page_title = "Knob"
    knob: KnobView = child(KnobView, value=3)


@define_view
class _KnoblessPage(PageView):
    route = "other"
    page_title = "Other"
    note: LabelView = child(LabelView, text="No knob here")


@define_view
class _KnobRouter(Router):
    knob: _KnobPage = child(_KnobPage)
    other: _KnoblessPage = child(_KnoblessPage)


@define_view
class _KnobPagesMainView(MainView):
    router: _KnobRouter = child(_KnobRouter)


def test_a_script_ends_with_its_page_and_starts_again_with_the_view_s_values(
    browser: Browser,
) -> None:
    app = WebApplication(build_main_view=_KnobPagesMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/knob")
        knob = page.get_by_role("slider", name="Knob")
        with _posted(page):
            knob.press("ArrowRight")

        page.get_by_role("link", name="Other").click()
        expect(page.get_by_text("No knob here")).to_be_visible()
        page.get_by_role("link", name="Knob").click()

        expect(knob).to_have_value("4")
        assert _knob_log(page) == ["mount", "remove", "mount"]


#: a script whose steps a test holds or breaks: `window.release` ends its `mount`
_DIAL = """
export async function mount(element, view) {
  const log = (window.dialLog = window.dialLog || []);
  log.push("mount " + view.value);
  if (view.value === 13) throw new Error("no 13 on this dial");
  if (view.is_slow) await new Promise((resolve) => { window.release = resolve; });
  const button = document.createElement("button");
  button.textContent = "Dial";
  button.onclick = () => {
    for (const [name, value] of [["value", view.value + 1], ["is_slow", true]]) {
      try { view.set(name, value); } catch (error) { log.push(error.message); }
    }
    log.push("shown " + view.value);
  };
  element.append(button);
  return {
    update(view, changed) {
      if (view.value === 13) throw new Error("no 13 on this dial");
      log.push(`update ${[...changed]} ${view.value}`);
    },
    remove() { log.push("remove"); },
  };
}
"""


@define_view
class _DialPage(PageView):
    route = "dial"
    page_title = "Dials"
    dial: View = child(LabelView)


@define_view
class _DialRouter(Router):
    area: _DialPage = child(_DialPage)
    other: _KnoblessPage = child(_KnoblessPage)


def _dial_app(
    folder: Path,
    *,
    script: str = _DIAL,
    value: int = 1,
    is_slow: bool = False,
    needs: PageNeeds = PageNeeds(),  # noqa: B008 (frozen)
) -> Starlette:
    """Build an app whose dial `script` draws, with buttons that change the view."""
    (folder / "dial.js").write_text(script, encoding="utf-8")

    @define_view(
        renderer_key="tests_browser.dial",
        web=WebWidget(folder=folder, script="dial.js", needs=needs),
    )
    class _DialView(View):
        value: int = attrs.field(default=1, metadata={JS_TWO_WAY: True})
        is_slow: bool = False
        value_changed: Signal[int] = attrs.field(factory=Signal)

    @define_view
    class _DialMainView(MainView):
        router: _DialRouter = attrs.field(
            factory=lambda: _DialRouter(
                area=_DialPage(dial=_DialView(value=value, is_slow=is_slow))
            )
        )
        thirteen: ButtonView = child(ButtonView, text="Thirteen")
        seven: ButtonView = child(ButtonView, text="Seven")
        hide: ButtonView = child(ButtonView, text="Hide")
        lock: ButtonView = child(ButtonView, text="Lock")
        answer: LabelView = child(LabelView, text="none")

        @override
        def __attrs_post_init__(self) -> None:
            super().__attrs_post_init__()
            dial = cast("Any", self.router.area.dial)
            dial.value_changed.connect(lambda value: setattr(self.answer, "text", f"Got {value}"))
            self.thirteen.clicked.connect(lambda: setattr(dial, "value", 13))
            self.seven.clicked.connect(lambda: setattr(dial, "value", 7))
            self.hide.clicked.connect(lambda: setattr(dial, "is_visible", not dial.is_visible))
            self.lock.clicked.connect(lambda: setattr(dial, "is_enabled", not dial.is_enabled))

    return WebApplication(build_main_view=_DialMainView).create_starlette_app()


def _expect_dial_log(page: Page, log: list[str]) -> None:
    for _ in range(600):  # frames, not time: the wait ends once the script wrote its lines
        if page.evaluate("window.dialLog") == log:
            break
        page.evaluate("new Promise(requestAnimationFrame)")
    assert page.evaluate("window.dialLog") == log


def test_a_hidden_or_disabled_script_s_view_stays_drawn_and_sets_nothing(
    browser: Browser, tmp_path: Path
) -> None:
    with _serve(_dial_app(tmp_path)) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        dial = page.get_by_role("button", name="Dial")
        expect(dial).to_be_visible()
        page.get_by_role("button", name="Hide").click()
        expect(dial).to_be_hidden()
        page.get_by_role("button", name="Hide").click()
        with _posted(page):
            dial.click()  # once shown again
        # a field that isn't JS_TWO_WAY is the script author's mistake, which `set` says
        refused = "is_slow isn't a JS_TWO_WAY field of the view"
        log = ["mount 1", refused, "shown 2"]
        _expect_dial_log(page, log)
        expect(page.get_by_text("Got 2")).to_be_visible()

        page.get_by_role("button", name="Lock").click()
        log.append("update is_enabled 2")
        _expect_dial_log(page, log)
        dial.click()
        # told again of the view's value, which its own drawing may have left
        _expect_dial_log(page, [*log, refused, "shown 2", "update value 2"])


@pytest.mark.parametrize(
    ("script", "value"),
    [
        ("export function mount( {", 1),
        ('import "./missing.js"; export function mount() {}', 1),
        ("export function draw() {}", 1),
        (_DIAL, 13),
    ],
    ids=["syntax", "import", "no mount", "mount raises"],
)
def test_a_script_that_fails_leaves_a_message_in_its_place_and_the_page_works(
    browser: Browser, tmp_path: Path, script: str, value: int
) -> None:
    app = _dial_app(tmp_path, script=script, value=value)
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        # after the last try, for a file that never comes
        expect(page.get_by_text("This widget can't be shown.")).to_be_visible(timeout=15_000)
        page.get_by_role("button", name="Seven").click()  # a change raises no error
        page.get_by_role("button", name="Hide").click()
        expect(page.get_by_text("This widget can't be shown.")).to_be_hidden()


#: a script that does what its view's `need` names with the files of `site`, and says it did
_NEEDY = """
const loaded = (tag, address, values) => new Promise((resolve, reject) => {
  const made = Object.assign(document.createElement(tag), values, address);
  made.onload = resolve;
  made.onerror = () => reject(new Error(tag + " refused"));
  document.body.append(made);
});
const uses = {
  images_from: (site) => loaded("img", {src: site + "/dot.svg"}, {}),
  data_from: async (site) => (await fetch(site + "/dot.svg")).text(),
  scripts_from: (site) => loaded("script", {src: site + "/ok.js"}, {}),
  styles_from: (site) => loaded("link", {href: site + "/ok.css"}, {rel: "stylesheet"}),
  fonts_from: (site) => new FontFace("other", `url(${site}/font.woff2)`).load(),
  frames_from: (site) => new Promise((resolve) => {
    addEventListener("message", resolve);
    loaded("iframe", {src: site + "/frame.html"}, {});
  }),
  webassembly: () => WebAssembly.compile(new Uint8Array([0, 97, 115, 109, 1, 0, 0, 0])),
  eval: () => new Function("return 1")(),
  workers: () => new Promise((resolve) => {
    const code = URL.createObjectURL(new Blob(["postMessage(1)"], {type: "text/javascript"}));
    new Worker(code).onmessage = resolve;
  }),
};
export async function mount(element, view) {
  await uses[view.need](view.site);
  element.textContent = "Used " + view.need;
}
"""


@pytest.fixture(scope="module")
def other_site() -> Iterator[str]:
    """Serve the files of another site: another port is another origin."""

    def file(path: str, content: str, media_type: str) -> StarletteRoute:
        async def endpoint(_request: Request) -> Response:
            return Response(
                content, media_type=media_type, headers={"Access-Control-Allow-Origin": "*"}
            )

        return StarletteRoute(path, endpoint)

    async def font(_request: Request) -> Response:
        static = Path(headers.__file__).parent / "static"
        return FileResponse(
            static / "hanken-grotesk.woff2", headers={"Access-Control-Allow-Origin": "*"}
        )

    dot = '<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>'
    frame = '<script>parent.postMessage("shown", "*")</script>'
    site = Starlette(
        routes=[
            file("/dot.svg", dot, "image/svg+xml"),
            file("/ok.js", "window.ok = 1", "text/javascript"),
            file("/ok.css", "body {}", "text/css"),
            file("/frame.html", frame, "text/html"),
            StarletteRoute("/font.woff2", font),
        ]
    )
    with _serve(site) as url:
        yield url


@pytest.mark.parametrize("need", [field.name for field in attrs.fields(PageNeeds)])
def test_a_script_does_what_the_app_agreed_to(
    browser: Browser, tmp_path: Path, other_site: str, need: str
) -> None:
    (tmp_path / "needy.js").write_text(_NEEDY, encoding="utf-8")
    # the field's name comes from the class: no checker can tell its type
    values: dict[str, Any] = {need: [other_site] if need.endswith("_from") else True}
    needs = PageNeeds(**values)

    @define_view(
        renderer_key="tests_browser.needy",
        web=WebWidget(folder=tmp_path, script="needy.js", needs=needs),
    )
    class _NeedyView(View):
        need: str = ""
        site: str = ""

    @define_view
    class _NeedyMainView(MainView):
        needy: View = attrs.field(factory=lambda: _NeedyView(need=need, site=other_site))

    app = WebApplication(
        build_main_view=_NeedyMainView, settings=WebSettings(page_needs=needs)
    ).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        expect(page.get_by_text(f"Used {need}")).to_be_visible()


def test_a_widget_whose_needs_the_app_didn_t_agree_to_leaves_a_message(
    browser: Browser, tmp_path: Path
) -> None:
    app = _dial_app(tmp_path, needs=PageNeeds(webassembly=True))
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        message = page.get_by_text("the app doesn't allow what it needs")
        expect(message).to_be_visible()
        page.get_by_role("button", name="Seven").click()  # the rest of the page works
        page.get_by_role("button", name="Hide").click()
        expect(message).to_be_hidden()
        assert page.evaluate("window.dialLog") is None


@pytest.mark.parametrize("update", ["update(", "async update("])
def test_a_script_that_fails_to_show_a_change_ends(
    browser: Browser, tmp_path: Path, update: str
) -> None:
    """Rather than go on showing a value that the view no longer holds."""
    app = _dial_app(tmp_path, script=_DIAL.replace("update(", update))
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        expect(page.get_by_role("button", name="Dial")).to_be_visible()
        page.get_by_role("button", name="Thirteen").click()
        expect(page.get_by_text("This widget can't be shown.")).to_be_visible()
        expect(page.get_by_role("button", name="Dial")).to_have_count(0)
        assert page.evaluate("window.dialLog") == ["mount 1", "remove"]


def test_a_script_slow_to_draw_gets_what_changed_meanwhile(
    browser: Browser, tmp_path: Path
) -> None:
    app = _dial_app(tmp_path, is_slow=True)
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        _expect_dial_log(page, ["mount 1"])
        with _posted(page):
            page.get_by_role("button", name="Seven").click()
        expect(page.locator("[data-field=value]")).to_have_value("7")
        assert page.evaluate("window.dialLog") == ["mount 1"]
        page.evaluate("window.release()")
        _expect_dial_log(page, ["mount 1", "update value 7"])


def test_a_script_whose_view_left_before_it_drew_ends_or_never_draws(
    browser: Browser, tmp_path: Path
) -> None:
    app = _dial_app(tmp_path, is_slow=True)
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        held: list[Route] = []

        def hold(route: Route) -> None:
            held.append(route)

        page.route("**/dial.js", hold)
        with page.expect_request("**/dial.js"):
            page.goto("/")
        shown, left = (page.get_by_role("link", name=name) for name in ("Dials", "Other"))
        drawn_in = page.locator("[data-web-widget]")
        left.click()
        expect(drawn_in).to_have_count(0)
        held[0].continue_()
        # over once the page's own import of the script is
        page.evaluate(
            "import('/_composeui/widget-files/tests_browser.dial/dial.js').then(() => null)"
        )
        assert page.evaluate("window.dialLog") is None

        # shown again, then left while its `mount` waits
        shown.click()
        _expect_dial_log(page, ["mount 1"])
        left.click()
        expect(drawn_in).to_have_count(0)
        page.evaluate("window.release()")
        _expect_dial_log(page, ["mount 1", "remove"])


#: a script that sets several fields at once, in an order of its own
_PICKER = """
export function mount(element, view) {
  const button = document.createElement("button");
  button.textContent = "Pick";
  button.onclick = () => { view.set("picked", "b"); view.set("clicks", view.clicks + 1); };
  const drag = document.createElement("button");
  drag.textContent = "Drag";
  drag.onclick = () => {
    window.drag = setInterval(() => view.set("clicks", view.clicks + 1), 50);
  };
  element.append(button, drag);
}
"""


@define_view
class _PickerNotes(MainView):
    picker: View = child(LabelView)
    note: LabelView = child(LabelView)


def _picker_app(folder: Path, clicks: list[tuple[int, str]]) -> Starlette:
    """Build an app that notes, at each change of `clicks`, what it reads in `picked`."""
    (folder / "pick.js").write_text(_PICKER, encoding="utf-8")

    @define_view(
        renderer_key="tests_browser.picker", web=WebWidget(folder=folder, script="pick.js")
    )
    class _PickerView(View):
        clicks: int = attrs.field(default=0, metadata={JS_TWO_WAY: True})
        picked: str = attrs.field(default="a", metadata={JS_TWO_WAY: True})
        clicks_changed: Signal[int] = attrs.field(factory=Signal)
        picked_changed: Signal[str] = attrs.field(factory=Signal)

    def build() -> _PickerNotes:
        picker = _PickerView()
        main_view = _PickerNotes(picker=picker)
        picker.clicks_changed.connect(lambda count: clicks.append((count, picker.picked)))
        picker.clicks_changed.connect(
            lambda count: setattr(main_view.note, "text", f"Click {count}")
        )
        return main_view

    return WebApplication(build_main_view=build).create_starlette_app()


def test_fields_set_in_a_row_reach_the_app_in_their_order(browser: Browser, tmp_path: Path) -> None:
    """A callback of the last one reads the others, such as a selection beside a click."""
    clicks: list[tuple[int, str]] = []
    app = _picker_app(tmp_path, clicks)
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        page.get_by_role("button", name="Pick").click()
        expect(page.get_by_text("Click 1", exact=True)).to_be_visible()
        assert clicks == [(1, "b")]


def test_the_app_follows_a_long_drag_over_a_slow_network(browser: Browser, tmp_path: Path) -> None:
    clicks: list[tuple[int, str]] = []
    app = _picker_app(tmp_path, clicks)
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")

        def slow(route: Route) -> None:
            response = route.fetch()
            # longer than the page takes for a slow answer
            page.evaluate("new Promise((resolve) => setTimeout(resolve, 200))")
            route.fulfill(response=response)

        page.route("**/_composeui/widget/*", slow)
        page.get_by_role("button", name="Drag").click()
        # each answer lets the next value go, while the script goes on setting others
        for _ in range(3):
            with _posted(page):
                pass
        page.evaluate("clearInterval(window.drag)")
        page.unroute_all(behavior="wait")
        assert len(clicks) >= 3


def test_the_guide_s_board_keeps_its_views_working_in_the_cards_that_the_user_moves(
    browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The board of the user guide: its order survives a reload of the page."""
    monkeypatch.setattr(sys, "path", [str(Path(__file__).parent.parent / "docs"), *sys.path])
    guide = importlib.import_module("guide_examples")
    build = functools.partial(
        guide.sample, "javascript-widgets", "Put views of ComposeUI in the widget", "BoardMainView"
    )
    app = WebApplication(build_main_view=build).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        cards = page.locator("[data-name]")
        chart = page.locator("[data-chart]")
        expect(cards.nth(0).locator("canvas").first).to_be_visible()
        measure = page.get_by_role("button", name="Measure")
        before = chart.get_attribute("data-chart") or ""
        measure.click()
        expect(chart).not_to_have_attribute("data-chart", before)
        expect(cards.nth(1)).to_contain_text("Measure")  # the button of the view moves no card

        with _posted(page):
            cards.nth(1).get_by_role("button", name="Move to top").press("Enter")
        expect(cards.nth(0)).to_contain_text("Measure")
        expect(cards.nth(0).get_by_role("button", name="Move to top")).to_be_focused()
        before = chart.get_attribute("data-chart") or ""
        measure.click()
        expect(chart).not_to_have_attribute("data-chart", before)

        page.reload()
        expect(cards.nth(0)).to_contain_text("Measure")
        expect(cards.nth(1).locator("canvas").first).to_be_visible()


#: a script that puts each view in a card, which its buttons take out of the page and bring back
_BOARD = """
export function mount(element, view) {
  window.mounts = (window.mounts || 0) + 1;
  const button = (text, onclick) =>
    Object.assign(document.createElement("button"), {textContent: text, onclick});
  if (view.fails === "mount") throw new Error("broken");
  let late = null;
  const bar = document.createElement("div");
  element.append(bar);
  for (const [name, place] of Object.entries(view.views)) {
    if (view.fails === "shadow" && name === "chart") {
      const host = document.createElement("div");
      host.attachShadow({mode: "open"}).append(place);
      element.append(host);
    }
    if (view.fails === "late" && name === "chart") {
      const root = document.createElement("div").attachShadow({mode: "open"});
      root.append(place);
      element.append(root.host);
      late = () => element.append(place);
      continue;
    }
    if (["forget", "shadow"].includes(view.fails) && name === "chart") continue;
    const card = document.createElement("section");
    card.dataset.card = name;
    card.append(place);
    if (view.fails !== "forget") element.append(card);  // else a closed one, not a forgotten one
    bar.append(
      button("Close " + name, () => card.remove()),
      button("Open " + name, () => element.append(card)),
      button("Free " + name, () => element.prepend(place)),
      button("Float " + name, () => document.body.append(place)),
      button("Fold " + name, () => { place.hidden = !place.hidden; }),
    );
  }
  const drawn = {update: () => { if (view.fails === "update") throw new Error("broken"); }};
  if (late === null) return drawn;
  return new Promise((resolve) => requestAnimationFrame(() => { late(); resolve(drawn); }));
}
"""


@define_view
class _HolderView(VerticalView):
    board: View = child(LabelView)


@define_view
class _BoardMainView(MainView):
    holder: View = child(LabelView)
    add: ButtonView = child(ButtonView, text="Add outside")
    lock: ButtonView = child(ButtonView, text="Lock")
    lock_all: ButtonView = child(ButtonView, text="Lock all")
    hide: ButtonView = child(ButtonView, text="Hide")
    hide_chart: ButtonView = child(ButtonView, text="Hide chart")
    hide_name: ButtonView = child(ButtonView, text="Hide name")
    fail: ButtonView = child(ButtonView, text="Fail")
    typed: LabelView = child(LabelView)


def _board_app(folder: Path, *, fails: str = "") -> Starlette:
    """Build an app whose board holds a chart, a button, a form row and a board with a field."""
    (folder / "board.js").write_text(_BOARD, encoding="utf-8")
    script = WebWidget(folder=folder, script="board.js")

    @define_view(renderer_key="tests_browser.tray", web=script)
    class _TrayView(VerticalView):
        note: InputView = child(InputView, text="note 2")

    @define_view(renderer_key="tests_browser.board", web=script)
    class _BoardView(VerticalView):
        fails: str = ""
        chart: ChartView = child(ChartView)
        measure: ButtonView = child(ButtonView, text="Measure")
        name: FormInputView = child(FormInputView, label="Name")
        tray: View = child(_TrayView)

    def build() -> _BoardMainView:
        board = _BoardView(fails=fails)
        holder = _HolderView(board=board)
        main_view = _BoardMainView(holder=holder)
        values = [1.0, 2.0]

        def show() -> None:
            board.chart.title = f"{len(values)} bars"
            board.chart.categories = [str(index) for index in range(len(values))]
            board.chart.series = [Series.bars("Pump", list(values))]
            cast("_TrayView", board.tray).note.text = f"note {len(values)}"

        def add() -> None:
            values.append(3.0)
            show()

        def turn(view: View, name: str) -> Callable[[], None]:
            return lambda: setattr(view, name, not getattr(view, name))

        show()
        board.measure.clicked.connect(add)
        main_view.add.clicked.connect(add)
        main_view.lock.clicked.connect(turn(board, "is_enabled"))
        main_view.lock_all.clicked.connect(turn(holder, "is_enabled"))
        main_view.hide.clicked.connect(turn(board, "is_visible"))
        main_view.hide_chart.clicked.connect(turn(board.chart, "is_visible"))
        main_view.hide_name.clicked.connect(turn(board.name, "is_visible"))
        main_view.fail.clicked.connect(lambda: setattr(board, "fails", "update"))
        board.name.editing_finished.connect(
            lambda: setattr(main_view.typed, "text", f"Hello {board.name.text}")
        )
        return main_view

    return WebApplication(build_main_view=build).create_starlette_app()


@pytest.fixture
def board_page(browser: Browser, tmp_path: Path) -> Iterator[Page]:
    with _serve(_board_app(tmp_path)) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        expect(page.locator("[data-card=chart] canvas").first).to_be_visible()
        expect(page.locator("[data-card=note] input")).to_be_visible()
        yield page


def _click_button(page: Page, name: str) -> None:
    page.get_by_role("button", name=name, exact=True).click()


def _expect_bars(page: Page, count: int) -> None:
    """Wait for the values of the app in the chart's card and in the inner board's."""
    expect(page.locator("[data-card=chart]").get_by_text(f"{count} bars")).to_be_visible()
    expect(page.locator("[data-card=chart] canvas").first).to_be_visible()
    expect(page.locator("[data-card=note] input")).to_have_value(f"note {count}")


def test_the_views_that_a_script_places_act_and_follow_the_app(board_page: Page) -> None:
    page = board_page
    _click_button(page, "Measure")
    _expect_bars(page, 3)
    name = page.get_by_label("Name")
    name.press_sequentially("Ada")
    name.press("Tab")
    expect(page.get_by_text("Hello Ada")).to_be_visible()


def test_a_view_in_a_card_taken_out_of_the_page_is_up_to_date_once_back(board_page: Page) -> None:
    page = board_page
    for name in ("chart", "tray", "measure"):
        _click_button(page, f"Close {name}")
    expect(page.locator("[data-chart]")).to_be_hidden()
    _click_button(page, "Add outside")
    # the page holds the closed views too: an answer finds them
    expect(page.locator("[data-cui-view=note] input")).to_have_value("note 3")

    # put elsewhere while its card is closed, the view stays there once the card is back
    _click_button(page, "Free measure")
    for name in ("chart", "tray", "measure"):
        _click_button(page, f"Open {name}")
    _expect_bars(page, 3)
    expect(page.locator("[data-card=measure] button")).to_have_count(0)
    _click_button(page, "Measure")
    _expect_bars(page, 4)
    assert page.evaluate("window.mounts") == 2  # the board and the one in it, once each


@define_view
class _DrawingsMainView(MainView):
    drawings: View = child(LabelView)
    change: ButtonView = child(ButtonView, text="Change")


def test_a_table_a_map_and_a_mesh_work_in_the_cards_of_a_script(
    browser: Browser, tmp_path: Path
) -> None:
    """Scripts of the page draw them: they see what an answer changes in the script's cards."""
    pytest.importorskip("numpy")  # the mesh extra's
    from tests.beam import beam  # noqa: PLC0415 (NumPy's)

    (tmp_path / "board.js").write_text(_BOARD, encoding="utf-8")

    @define_view(
        renderer_key="tests_browser.drawings", web=WebWidget(folder=tmp_path, script="board.js")
    )
    class _DrawingsView(VerticalView):
        table: TableView = child(
            TableView, headers=["Pump"], rows=[["P1"]], selection_mode=SelectionMode.SINGLE
        )
        map: MapView = child(MapView, title="Pumps", background=None)
        mesh: MeshView = child(MeshView, title="Beam", description="A beam")

    def build() -> _DrawingsMainView:
        drawings = _DrawingsView()
        drawings.mesh.mesh = beam(4)
        main_view = _DrawingsMainView(drawings=drawings)

        def change() -> None:
            drawings.table.rows = [["P1"], ["P2"]]
            drawings.map.points = [MapPoint(latitude=40.73, longitude=-73.98)]
            drawings.mesh.mesh = beam(6)

        main_view.change.clicked.connect(change)
        return main_view

    app = WebApplication(build_main_view=build).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        drawn = page.locator("[data-card=mesh] [data-mesh][aria-busy=false]")
        expect(drawn).to_be_visible()
        expect(page.locator("[data-card=map] canvas").first).to_be_visible()
        for name in ("map", "mesh"):
            _click_button(page, f"Close {name}")
        _click_button(page, "Change")
        row = page.locator("[data-card=table]").get_by_role("row", name="P2")
        row.click()
        expect(row).to_have_attribute("aria-current", "true")
        for name in ("map", "mesh"):
            _click_button(page, f"Open {name}")
        expect(drawn).to_be_visible()
        expect(page.locator("[data-card=map] canvas").first).to_be_visible()


def test_a_disabled_or_hidden_board_keeps_its_cards_and_disables_its_views(
    board_page: Page,
) -> None:
    page = board_page
    acts = [
        page.get_by_role("button", name="Measure", exact=True),
        page.get_by_label("Name"),
        page.locator("[data-card=note] input"),
    ]
    _click_button(page, "Lock")
    for act in acts:
        expect(act).to_be_disabled()
    _click_button(page, "Lock")
    for act in acts:
        expect(act).to_be_enabled()

    _click_button(page, "Hide")
    expect(acts[0]).to_be_hidden()
    _click_button(page, "Add outside")
    _click_button(page, "Hide")
    _expect_bars(page, 3)
    _click_button(page, "Measure")
    _expect_bars(page, 4)
    assert page.evaluate("window.mounts") == 2

    for name in ("chart", "name"):  # a form row's parts hide each on their own
        place = page.locator(f"[data-cui-view={name}]")
        _click_button(page, f"Hide {name}")
        expect(place).to_have_attribute("data-cui-view-hidden", "")
        expect(place).to_be_hidden()
        _click_button(page, f"Hide {name}")
        expect(place).to_be_visible()


def test_a_view_that_the_script_hides_stays_hidden_when_the_app_changes(board_page: Page) -> None:
    page = board_page
    _click_button(page, "Fold chart")
    _click_button(page, "Add outside")
    expect(page.locator("[data-card=note] input")).to_have_value("note 3")
    expect(page.locator("[data-cui-view=chart]")).to_be_hidden()
    _click_button(page, "Fold chart")
    _expect_bars(page, 3)


def test_a_view_put_outside_its_board_goes_with_it(board_page: Page) -> None:
    """Another of the same id comes with the board drawn again: an answer must find that one."""
    page = board_page
    _click_button(page, "Float measure")
    floating = page.locator("body > [data-cui-view=measure]")
    expect(floating).to_be_visible()
    _click_button(page, "Hide")
    expect(floating).to_be_hidden()
    _click_button(page, "Hide")
    expect(floating).to_be_visible()
    _click_button(page, "Lock all")
    expect(page.locator("[data-card=measure] button")).to_be_disabled()
    expect(page.locator("[data-cui-view=measure]")).to_have_count(1)
    _click_button(page, "Lock all")
    _click_button(page, "Measure")
    _expect_bars(page, 3)


@pytest.mark.parametrize("fails", ["forget", "shadow"])
def test_the_console_names_once_the_view_that_a_script_places_nowhere(
    browser: Browser, tmp_path: Path, fails: str
) -> None:
    # nor in a shadow root, where no answer of the server finds the view
    app = _board_app(tmp_path, fails=fails)
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        warnings: list[str] = []
        page.on(
            "console",
            lambda message: warnings.append(message.text) if message.type == "warning" else None,
        )
        page.goto("/")
        _click_button(page, "Open tray")
        expect(page.locator("[data-card=note] input")).to_be_visible()
        _click_button(page, "Close tray")
        _click_button(page, "Add outside")
        expect(page.locator("[data-cui-view=note] input")).to_have_value("note 3")
        (warning,) = [text for text in warnings if "view.views" in text]
        assert "board.js doesn't show view.views.chart:" in warning


def test_no_warning_for_a_view_that_leaves_a_shadow_root_during_the_mount(
    browser: Browser, tmp_path: Path
) -> None:
    app = _board_app(tmp_path, fails="late")
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        warnings: list[str] = []
        page.on("console", lambda message: warnings.append(message.text))
        page.goto("/")
        expect(page.locator("[data-cui-view=chart] canvas").first).to_be_visible()
        expect(page.locator("[data-web-widget][aria-busy=false]")).to_have_count(2)
        assert not [text for text in warnings if "view.views" in text]


@pytest.mark.parametrize("fails", ["mount", "update"])
def test_the_views_of_a_script_that_fails_show_below_its_message(
    browser: Browser, tmp_path: Path, fails: str
) -> None:
    app = _board_app(tmp_path, fails="mount" if fails == "mount" else "")
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        if fails == "update":
            _click_button(page, "Close chart")
            _click_button(page, "Fold measure")
            _click_button(page, "Fail")
        expect(page.get_by_text("This widget can't be shown.").first).to_be_visible()
        expect(page.locator("canvas").first).to_be_visible()
        _click_button(page, "Measure")
        expect(page.get_by_text("3 bars")).to_be_visible()
        expect(page.locator("[data-cui-view=note] input")).to_have_value("note 3")


def test_a_hidden_widget_s_script_sets_nothing(browser: Browser, tmp_path: Path) -> None:
    """The server refuses its post: the script gets the view's value again, not a silence."""
    script = _DIAL.replace("  element.append(button);", "  window.dial = button;")
    with (
        _serve(_dial_app(tmp_path, script=script)) as url,
        browser.new_context(base_url=url) as context,
    ):
        page = context.new_page()
        page.goto("/")
        _expect_dial_log(page, ["mount 1"])
        page.get_by_role("button", name="Hide").click()
        expect(page.locator("[data-field=value]")).to_be_disabled()
        page.evaluate("window.dial.click()")
        refused = "is_slow isn't a JS_TWO_WAY field of the view"
        _expect_dial_log(page, ["mount 1", refused, "shown 1", "update value 1"])


def test_a_widget_runs_only_a_script_of_a_widget_s_folder(knob_page: Page) -> None:
    """Markup that slipped in the page doesn't choose another file of the server to run."""
    page = knob_page
    expect(page.get_by_role("slider", name="Knob")).to_be_visible()
    page.evaluate(
        """() => document.body.insertAdjacentHTML("beforeend",
          `<div><div data-web-widget="x" data-stylesheets="[]"
            data-script="/_composeui/widget-files/../static/cally.js"></div>
          <div role="alert" hidden>Refused</div>
          <div data-hidden="false" data-enabled="true" hidden></div></div>`)"""
    )
    expect(page.get_by_text("Refused")).to_be_visible()
    page.evaluate(
        """() => document.body.insertAdjacentHTML("beforeend",
          `<div data-page-files='{"stylesheets": [],
            "scripts": ["/_composeui/widget-files/../static/cally.js"]}'
            data-page-files-message="Refused files"><p>x</p></div>`)"""
    )
    expect(page.get_by_text("Refused files")).to_be_visible()
    assert page.evaluate("customElements.get('calendar-date') === undefined")


#: a script that draws a cell's numbers in a button, and logs what it does
_CELL = """
window.cellLog = [];
export function mount(element, cell) {
  if (cell.value.length === 0) throw new Error("no measure");
  window.cellLog.push("mount " + cell.text);
  const drawing = document.createElement("span");
  drawing.className = "tests-cell";
  drawing.textContent = "Drawn " + cell.value.join("-");
  element.append(drawing);
  return {remove: () => window.cellLog.push("remove " + cell.text)};
}
"""


@attrs.frozen
class _Measures:
    name: str
    values: list[int]


def _cells_app(folder: Path) -> Starlette:
    """Build an app whose table has a column that a script draws."""
    (folder / "cell.js").write_text(_CELL, encoding="utf-8")
    (folder / "cell.css").write_text(".tests-cell { color: rgb(1, 2, 3); }", encoding="utf-8")
    # a key names one folder in a process, and each test has its own
    cell = WebCell(
        f"tests_browser.{folder.name}", folder=folder, script="cell.js", stylesheets=("cell.css",)
    )

    @define_view
    class _CellsMainView(MainView):
        change: ButtonView = child(ButtonView, text="Change")
        table: RecordTableView[_Measures] = child(
            RecordTableView[_Measures],
            columns=[
                Column("name", "Name"),
                Column("values", "Values", text=lambda values: f"{len(values)} values", web=cell),
            ],
            records=[_Measures("a", [1]), _Measures("b", [2, 3]), _Measures("c", [])],
        )

        @override
        def __attrs_post_init__(self) -> None:
            super().__attrs_post_init__()
            self.change.clicked.connect(
                lambda: setattr(
                    self.table, "records", [_Measures("a", [1]), _Measures("b", [4, 5, 6])]
                )
            )

    return WebApplication(build_main_view=_CellsMainView).create_starlette_app()


def test_a_script_draws_the_cells_and_draws_again_only_those_that_changed(
    browser: Browser, tmp_path: Path
) -> None:
    with _serve(_cells_app(tmp_path)) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        expect(page.get_by_role("cell", name="Drawn 1", exact=True)).to_be_visible()
        expect(page.get_by_text("Drawn 2-3")).to_have_css("color", "rgb(1, 2, 3)")
        # the script raised: the cell shows its text again
        expect(page.get_by_role("cell", name="0 values")).to_be_visible()
        assert page.evaluate("window.cellLog") == ["mount 1 values", "mount 2 values"]

        # a click on a row draws the whole table again: the drawings move to the new rows
        with _posted(page):
            page.get_by_role("cell", name="Drawn 2-3").click()
        expect(page.locator("tr[aria-current=true]")).to_contain_text("Drawn 2-3")
        assert page.evaluate("window.cellLog") == ["mount 1 values", "mount 2 values"]

        page.get_by_role("button", name="Change").click()
        expect(page.get_by_role("cell", name="Drawn 4-5-6")).to_be_visible()
        expect(page.get_by_role("cell", name="Drawn 1", exact=True)).to_be_visible()
        assert page.evaluate("window.cellLog") == [
            "mount 1 values",
            "mount 2 values",
            "remove 2 values",
            "mount 3 values",
        ]


#: a script that sets a cell's number, by its buttons or by a drag of its bar, 20 px for each step
_SCORE = """
window.scoreLog = [];
export function mount(element, cell) {
  const name = cell.text;
  const log = text => window.scoreLog.push(`${name} ${text}`);
  const bar = document.createElement("div");
  bar.style.width = "200px";
  bar.dataset.bar = name;
  const show = () => {
    bar.textContent = `Drawn ${cell.value}` + (cell.is_editable ? "" : " fixed");
  };
  bar.onpointerdown = event => bar.setPointerCapture(event.pointerId);
  bar.onpointermove = event => {
    if (event.buttons === 0) return;
    cell.set(Math.floor((event.clientX - bar.getBoundingClientRect().left) / 20));
    show();
  };
  bar.onlostpointercapture = () => log("released");
  element.append(bar);
  for (const value of [4, 9, 2.5]) {
    const button = document.createElement("span");
    button.tabIndex = 0;
    button.role = "button";
    button.textContent = `${name} to ${value}`;
    button.onclick = () => { cell.set(value); show(); };
    button.onkeydown = event => { if (event.key === "Enter") button.click(); };
    element.append(button);
  }
  show();
  log("mount");
  return {
    update: (_, changed) => { log(`update ${[...changed]} ${cell.value}`); show(); },
    remove: () => log("remove"),
  };
}
"""


@attrs.frozen
class _Scored:
    name: str
    score: int = attrs.field(validator=attrs.validators.le(8))


def _scores_app(folder: Path) -> tuple[Starlette, list[RecordTableView[_Scored]]]:
    """Build an app whose table has a column that a script edits; give its tables too."""
    (folder / "score.js").write_text(_SCORE, encoding="utf-8")
    cell = WebCell(f"tests_browser.{folder.name}", folder=folder, script="score.js")
    made: list[RecordTableView[_Scored]] = []

    @define_view
    class _ScoresMainView(MainView):
        change: ButtonView = child(ButtonView, text="Change")
        fix: ButtonView = child(ButtonView, text="Fix")
        edits: LabelView = child(LabelView, text="0 edits")
        table: RecordTableView[_Scored] = child(
            RecordTableView[_Scored],
            columns=[
                Column("name", "Name", sortable=True),
                Column("score", "Score", editable=True, web=cell),
            ],
            records=[_Scored("a", 1), _Scored("b", 2)],
        )

        @override
        def __attrs_post_init__(self) -> None:
            super().__attrs_post_init__()
            made.append(self.table)
            edited: list[int] = []

            def count(row: int) -> None:
                edited.append(row)
                self.edits.text = f"{len(edited)} edits"

            self.table.cell_edited.connect(count)
            self.change.clicked.connect(self._change)
            self.fix.clicked.connect(
                lambda: setattr(self.table, "cell_styles", {(1, 1): CellStyle(is_enabled=False)})
            )

        def _change(self) -> None:
            """Put a record first, and give another score to `b`."""
            self.table.records = [_Scored("new", 0), _Scored("a", 1), _Scored("b", 7)]

    app = WebApplication(build_main_view=_ScoresMainView).create_starlette_app()
    return app, made


def _score_log(page: Page) -> list[str]:
    log: list[str] = page.evaluate("window.scoreLog.splice(0)")
    return log


def _scores(table: RecordTableView[_Scored]) -> list[tuple[str, int]]:
    return [(record.name, record.score) for record in table.records]


def test_a_script_sets_the_value_of_its_cell_and_keeps_its_drawing(
    browser: Browser, tmp_path: Path
) -> None:
    app, made = _scores_app(tmp_path)
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        expect(page.get_by_text("Drawn 2")).to_be_visible()
        assert _score_log(page) == ["1 mount", "2 mount"]

        # by the mouse, then by the keyboard: the row stays as it was, and the drawing too
        page.get_by_role("button", name="2 to 4").click()
        expect(page.get_by_text("1 edits")).to_be_visible()
        assert _scores(made[-1]) == [("a", 1), ("b", 4)]
        expect(page.get_by_role("button", name="2 to 4")).to_be_focused()
        page.get_by_role("button", name="1 to 4").focus()
        page.keyboard.press("Enter")
        expect(page.get_by_text("2 edits")).to_be_visible()
        assert _scores(made[-1]) == [("a", 4), ("b", 4)]
        expect(page.get_by_role("button", name="1 to 4")).to_be_focused()
        expect(page.locator("tr[aria-current=true]")).to_have_count(0)
        assert _score_log(page) == []

        # the record's own check refuses 9: the drawing goes back
        page.get_by_role("button", name="2 to 9").click()
        expect(page.get_by_text("isn't a valid value")).to_be_visible()
        expect(page.get_by_text("Drawn 4")).to_have_count(2)
        assert _scores(made[-1]) == [("a", 4), ("b", 4)]
        assert _score_log(page) == ["2 update value 4"]

        # the app changes the values, and moves the rows: each drawing follows its record
        page.get_by_role("button", name="Change", exact=True).click()
        expect(page.get_by_text("Drawn 7")).to_be_visible()
        assert sorted(_score_log(page)) == ["0 mount", "1 update value 1", "2 update value 7"]
        page.get_by_role("button", name="2 to 4").click()
        expect(page.get_by_text("3 edits")).to_be_visible()
        assert _scores(made[-1]) == [("new", 0), ("a", 1), ("b", 4)]


def test_a_click_in_a_script_s_cell_that_can_t_change_selects_its_row(
    browser: Browser, tmp_path: Path
) -> None:
    app, made = _scores_app(tmp_path)
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        page.get_by_role("button", name="Fix").click()
        expect(page.get_by_text("Drawn 2 fixed")).to_be_visible()
        _score_log(page)

        with _posted(page):
            page.get_by_role("button", name="2 to 4").click()

        expect(page.locator("tr[aria-current=true]")).to_contain_text("Drawn 2 fixed")
        assert _score_log(page) == ["2 update value 2"]  # its own value refused: back to it
        assert _scores(made[-1]) == [("a", 1), ("b", 2)]


def test_a_click_in_a_cell_whose_script_failed_selects_its_row(
    browser: Browser, tmp_path: Path
) -> None:
    app, _made = _scores_app(tmp_path)
    (tmp_path / "score.js").write_text(
        "export function mount() { throw new Error('no drawing'); }", encoding="utf-8"
    )
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        with page.expect_console_message(lambda message: "no drawing" in message.text):
            page.goto("/")

        page.get_by_role("cell", name="2", exact=True).click()

        expect(page.locator("tr[aria-current=true]")).to_contain_text("b")


def test_a_value_of_another_type_that_a_script_sets_is_refused(
    browser: Browser, tmp_path: Path
) -> None:
    app, made = _scores_app(tmp_path)
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        with page.expect_console_message(
            lambda message: "can't hold the value 2.5" in message.text
        ):
            page.get_by_role("button", name="2 to 2.5").click()
        assert _scores(made[-1]) == [("a", 1), ("b", 2)]


def test_a_drag_in_a_script_s_cell_goes_on_while_the_table_changes(
    browser: Browser, tmp_path: Path
) -> None:
    app, made = _scores_app(tmp_path)
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        expect(page.get_by_text("Drawn 2")).to_be_visible()
        _score_log(page)
        box = page.locator("[data-bar='2']").bounding_box()
        assert box is not None
        x, y = box["x"], box["y"] + box["height"] / 2

        # each value makes the app draw its table again, which waits for the release
        page.mouse.move(x + 50, y)
        page.mouse.down()
        for edits, score in enumerate((3, 5, 6), start=1):
            page.mouse.move(x + 20 * score + 10, y)
            expect(page.get_by_text(f"{edits} edits")).to_be_visible()
            assert _scores(made[-1]) == [("a", 1), ("b", score)]
        assert _score_log(page) == []

        # another change of the app meanwhile shows once the user releases
        with page.expect_response("**/_composeui/**"):
            page.get_by_role("button", name="Change", exact=True).dispatch_event("click")
        page.mouse.up()
        expect(page.get_by_text("Drawn 7")).to_be_visible()
        assert _score_log(page)[0] == "2 released"


#: a script whose cell has no `update`, and shows why it can't set its value
_PLAIN = """
export function mount(element, cell) {
  const button = document.createElement("button");
  button.textContent = `Plain ${cell.value} ${cell.is_dark ? "dark" : "light"}`;
  button.onclick = () => {
    try { cell.set(cell.value + 1); } catch (error) { button.textContent = error.message; }
  };
  element.append(button);
}
"""


@attrs.frozen
class _Counted:
    score: int
    plain: int
    shown: int


def test_an_edited_cell_follows_the_theme_and_the_app_with_or_without_an_update(
    browser: Browser, tmp_path: Path
) -> None:
    (tmp_path / "score.js").write_text(_SCORE, encoding="utf-8")
    (tmp_path / "plain.js").write_text(_PLAIN, encoding="utf-8")
    key = f"tests_browser.{tmp_path.name}"
    score = WebCell(f"{key}_score", folder=tmp_path, script="score.js")
    plain = WebCell(f"{key}_plain", folder=tmp_path, script="plain.js")

    @define_view
    class _CountedMainView(MainView):
        change: ButtonView = child(ButtonView, text="Change")
        table: RecordTableView[_Counted] = child(
            RecordTableView[_Counted],
            columns=[
                Column("score", "Score", editable=True, web=score),
                Column("plain", "Plain", editable=True, web=plain),
                Column("shown", "Shown", web=plain),
            ],
            records=[_Counted(1, 20, 30)],
        )

        @override
        def __attrs_post_init__(self) -> None:
            super().__attrs_post_init__()
            self.change.clicked.connect(
                lambda: setattr(self.table, "records", [_Counted(1, 25, 30)])
            )

    app = WebApplication(build_main_view=_CountedMainView).create_starlette_app()
    with (
        _serve(app) as url,
        browser.new_context(base_url=url, color_scheme="light") as context,
    ):
        page = context.new_page()
        page.goto("/")
        expect(page.get_by_role("button", name="Plain 20 light")).to_be_visible()
        expect(page.get_by_role("button", name="Plain 30 light")).to_be_visible()
        expect(page.get_by_text("Drawn 1")).to_be_visible()

        page.emulate_media(color_scheme="dark")
        expect(page.get_by_role("button", name="Plain 20 dark")).to_be_visible()
        expect(page.get_by_role("button", name="Plain 30 dark")).to_be_visible()
        assert _score_log(page) == ["1 mount", "1 update is_dark 1"]

        page.get_by_role("button", name="Change", exact=True).click()
        expect(page.get_by_role("button", name="Plain 25 dark")).to_be_visible()
        # the new drawing sets its value too; a column that isn't editable refuses it
        with _posted(page):
            page.get_by_role("button", name="Plain 25 dark").click()
        page.reload()
        expect(page.get_by_role("button", name="Plain 26 dark")).to_be_visible()
        page.get_by_role("button", name="Plain 30 dark").click()
        expect(page.get_by_text("the column isn't editable")).to_be_visible()


#: a script that shows the page's theme, in a view or in a cell; `slow` holds the end of `mount`
_THEMED = """
window.themeLog ??= [];  // two addresses, so two modules
window.held ??= [];
const theme = view => (view.is_dark ? "dark" : "light");
export async function mount(element, view) {
  const name = view.text;
  window.themeLog.push(`${name} mount ${theme(view)}`);
  element.textContent = `${name} ${theme(view)}`;
  if (view.value === "slow") await new Promise(resolve => window.held.push(resolve));
  return {
    update: (_, changed) => {
      window.themeLog.push(`${name} update ${[...changed]}`);
      element.textContent = `${name} ${theme(view)}`;
    },
    remove: () => window.themeLog.push(`${name} remove`),
  };
}
"""


@attrs.frozen
class _Lamp:
    name: str
    state: str


def test_a_script_follows_the_theme_of_the_page(browser: Browser, tmp_path: Path) -> None:
    # a key names one folder in a process, and each run has its own
    (tmp_path / "themed.js").write_text(_THEMED, encoding="utf-8")

    @define_view(
        renderer_key=f"tests_browser.view_{tmp_path.name}",
        web=WebWidget(folder=tmp_path, script="themed.js"),
    )
    class _ThemedView(View):
        text: str = "View"
        value: str = "slow"

    @define_view
    class _ThemedMainView(MainView):
        themed: View = child(_ThemedView)
        table: RecordTableView[_Lamp] = child(
            RecordTableView[_Lamp],
            columns=[
                Column("name", "Name"),
                Column(
                    "state",
                    "State",
                    text=lambda state: f"Cell {state}",
                    web=WebCell(
                        f"tests_browser.{tmp_path.name}", folder=tmp_path, script="themed.js"
                    ),
                ),
            ],
            records=[_Lamp("a", "on"), _Lamp("b", "slow")],
        )

    app = WebApplication(build_main_view=_ThemedMainView).create_starlette_app()
    with (
        _serve(app) as url,
        browser.new_context(base_url=url, color_scheme="light") as context,
    ):
        page = context.new_page()
        page.goto("/")
        for text in ("View light", "Cell on light", "Cell slow light"):
            expect(page.get_by_text(text, exact=True)).to_be_visible()

        def theme_log() -> list[str]:
            """Read what the scripts did since the last call, sorted."""
            log: list[str] = page.evaluate("window.themeLog.splice(0)")
            return sorted(log)

        assert theme_log() == ["Cell on mount light", "Cell slow mount light", "View mount light"]

        # the browser's theme, while the view and a cell still draw: the view is told once it's
        # over, and each cell drawn again
        page.emulate_media(color_scheme="dark")
        for text in ("View light", "Cell on dark", "Cell slow dark"):
            expect(page.get_by_text(text, exact=True)).to_be_visible()
        page.evaluate("window.held.forEach(release => release())")
        expect(page.get_by_text("View dark", exact=True)).to_be_visible()
        assert theme_log() == [
            "Cell on mount dark",
            "Cell on remove",
            "Cell slow mount dark",
            "Cell slow remove",
            "View update is_dark",
        ]

        # the theme picked wins over the browser's: Dark changes nothing, Light does
        page.get_by_role("button", name="Theme").click()
        page.get_by_role("button", name="Dark").click()
        page.get_by_role("button", name="Theme").click()
        page.get_by_role("button", name="Light").click()
        for text in ("View light", "Cell on light", "Cell slow light"):
            expect(page.get_by_text(text, exact=True)).to_be_visible()
        assert theme_log() == [
            "Cell on mount light",
            "Cell on remove",
            "Cell slow mount light",
            "Cell slow remove",
            "View update is_dark",
        ]

        # a browser whose theme is dark from the start
        with browser.new_context(base_url=url, color_scheme="dark") as dark_context:
            page = dark_context.new_page()
            page.goto("/")
            for text in ("View dark", "Cell on dark", "Cell slow dark"):
                expect(page.get_by_text(text, exact=True)).to_be_visible()
            assert theme_log() == ["Cell on mount dark", "Cell slow mount dark", "View mount dark"]


def test_a_cell_gone_while_its_script_loads_is_never_drawn(
    browser: Browser, tmp_path: Path
) -> None:
    with _serve(_cells_app(tmp_path)) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        held: list[Route] = []
        page.route("**/cell.js", lambda route: held.append(route))  # noqa: PLW0108 (Playwright sets an attribute on it)
        with page.expect_request("**/cell.js"):
            page.goto("/")
        expect(page.get_by_role("cell", name="2 values")).to_be_visible()
        page.get_by_role("button", name="Change").click()
        expect(page.get_by_role("cell", name="3 values")).to_be_visible()
        (route,) = held
        route.continue_()
        expect(page.get_by_role("cell", name="Drawn 4-5-6")).to_be_visible()
        assert sorted(page.evaluate("window.cellLog")) == ["mount 1 values", "mount 3 values"]


def test_cells_whose_script_did_not_load_ask_for_it_again_once_drawn_again(
    browser: Browser, tmp_path: Path
) -> None:
    with _serve(_cells_app(tmp_path)) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.route("**/cell.js*", lambda route: route.abort())
        with page.expect_console_message(
            lambda message: message.text.startswith("The cell "), timeout=15_000
        ):
            page.goto("/")  # after the last try
        expect(page.get_by_role("cell", name="2 values")).to_be_visible()

        page.unroute("**/cell.js*")
        page.get_by_role("button", name="Change").click()
        expect(page.get_by_role("cell", name="Drawn 4-5-6")).to_be_visible()


def test_a_value_whose_post_failed_reaches_the_app_before_the_next_click(
    browser: Browser, tmp_path: Path
) -> None:
    with _serve(_dial_app(tmp_path)) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        dial = page.get_by_role("button", name="Dial")
        expect(dial).to_be_visible()
        context.set_offline(offline=True)
        with page.expect_event("requestfailed"):
            dial.click()
        context.set_offline(offline=False)
        page.get_by_role("button", name="Lock").click()
        expect(page.get_by_text("Got 2")).to_be_visible()


def test_a_value_of_the_wrong_type_is_refused_and_the_console_says_why(
    browser: Browser, tmp_path: Path
) -> None:
    script = _DIAL.replace("view.value + 1", "'high'")
    app = _dial_app(tmp_path, script=script)
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        with page.expect_console_message(
            lambda message: '_DialView.value can\'t hold the value "high"' in message.text
        ):
            page.get_by_role("button", name="Dial").click()
        expect(page.get_by_text("none", exact=True)).to_be_visible()


def test_a_password_stays_as_typed_through_a_swap_and_a_reload_never_shows_it(
    browser: Browser,
) -> None:
    main_view = ServerMainView()
    token = main_view.form.token
    # each edit swaps the field, as the app changes its row
    token.text_edited.connect(lambda text: setattr(token, "placeholder", f"{len(text)} letters"))
    finished: list[str] = []
    token.editing_finished.connect(lambda: finished.append(token.text))
    with _page_of(browser, main_view) as page:
        page.goto("/")
        field = page.get_by_label("Token")
        with _posted(page):
            field.press_sequentially("hf")
        _eventually(lambda: _assert_in(token.placeholder, ["2 letters"]))
        expect(field).to_have_attribute("data-placeholder", "2 letters")
        expect(field).to_have_value("hf")
        expect(field).to_have_attribute("type", "password")

        page.get_by_role("button", name="Show").click()
        expect(field).to_have_attribute("type", "text")
        with _posted(page):
            field.press_sequentially("_1")
        expect(field).to_have_attribute("data-placeholder", "4 letters")
        expect(field).to_have_value("hf_1")
        expect(field).to_have_attribute("type", "text")  # still shown
        expect(field).to_have_attribute("value", "")  # not in the page's markup
        page.get_by_role("button", name="Hide").click()
        expect(field).to_have_attribute("type", "password")
        assert finished == []  # still in the field

        # with the keyboard, the focus stays on the button
        with _posted(page):
            field.press("Tab")
        page.keyboard.press("Enter")
        expect(field).to_have_attribute("type", "text")
        expect(page.get_by_role("button", name="Hide")).to_be_focused()
        assert (token.text, finished) == ("hf_1", ["hf_1"])

        page.reload()
        expect(field).to_have_value("")
        expect(field).to_have_attribute("type", "password")
        expect(field).to_have_attribute("placeholder", "Already entered")


def test_a_password_typed_over_the_app_s_replaces_it_and_one_emptied_is_forgotten(
    browser: Browser,
) -> None:
    main_view = ServerMainView()
    token = main_view.form.token
    token.text = "hf_app"
    study = main_view.form.study
    study.text_edited.connect(lambda text: setattr(token, "text", f"hf_{text}"))
    finished: list[str] = []
    token.editing_finished.connect(lambda: finished.append(token.text))

    def refuse_blank(text: str) -> None:
        if text == " ":
            token.text = "hf_beam"

    token.text_edited.connect(refuse_blank)
    with _page_of(browser, main_view) as page:
        page.goto("/")
        field = page.get_by_label("Token")
        expect(field).to_have_attribute("placeholder", "Already entered")
        with _posted(page):
            field.press_sequentially("x")
        _eventually(lambda: _assert_in(token.text, ["x"]))

        with _posted(page):
            page.get_by_label("Study").fill("beam")  # the app then sets its own
        expect(field).to_have_value("")
        expect(field).to_have_attribute("placeholder", "Already entered")
        assert token.text == "hf_beam"

        field.press_sequentially(" ")  # the app keeps its own instead
        expect(field).to_have_value("")
        with _posted(page):
            field.blur()  # the end of the edit, without a text
        assert (token.text, finished) == ("hf_beam", ["x", "hf_beam"])

        field.press_sequentially("y")
        field.press("Backspace")
        field.blur()
        _eventually(lambda: _assert_in(token.text, [""]))
        page.reload()
        expect(field).to_have_attribute("placeholder", "")


def test_a_password_typed_while_the_app_sets_another_stays_and_reaches_the_app(
    browser: Browser,
) -> None:
    main_view = ServerMainView()
    token = main_view.form.token

    def replace(text: str) -> None:
        if text == "a":
            token.text = "hf_app"

    token.text_edited.connect(replace)
    with _page_of(browser, main_view) as page:
        page.goto("/")
        field = page.get_by_label("Token")
        held = _hold_the_first(page)
        field.press_sequentially("a")
        _wait_for_held(page, held, 1)
        assert token.text == "hf_app"
        field.press_sequentially("b")
        _let_go(page, held)
        expect(field).to_have_value("ab")
        field.blur()
        _eventually(lambda: _assert_in(token.text, ["ab"]))
        expect(field).to_have_value("ab")


def test_a_disabled_password_field_shows_only_a_text_that_the_app_has(browser: Browser) -> None:
    main_view = ServerMainView()
    token = main_view.form.token

    def disable(text: str) -> None:
        if text in ("a", "done"):
            token.is_enabled = False

    token.text_edited.connect(disable)
    main_view.form.study.text_edited.connect(
        lambda text: setattr(token, "is_enabled", text.strip() == "on")
    )
    with _page_of(browser, main_view) as page:
        page.goto("/")
        refused: list[str] = []
        page.on(
            "response", lambda answer: refused.append(answer.url) if answer.status >= 400 else None
        )
        field, study = page.get_by_label("Token"), page.get_by_label("Study")
        held = _hold_the_first(page)
        field.press_sequentially("a")
        _wait_for_held(page, held, 1)
        field.press_sequentially("b")  # too late: the app refuses it
        _let_go(page, held)
        page.unroute("**/_composeui/widget/**")
        expect(field).to_be_disabled()
        expect(field).to_have_value("")
        expect(field).to_have_attribute("placeholder", "Already entered")
        assert token.text == "a"

        study.fill("on")
        expect(field).to_be_enabled()
        field.press_sequentially("xy")
        _eventually(lambda: _assert_in(token.text, ["xy"]))
        study.fill("off")
        expect(field).to_be_disabled()
        expect(field).to_have_value("xy")
        study.fill("on")
        expect(field).to_be_enabled()
        expect(field).to_have_value("xy")
        field.press("End")
        field.press("Backspace")
        field.press("Backspace")
        _eventually(lambda: _assert_in(token.text, [""]))

        field.press_sequentially("done")  # disabled while the user is in it
        expect(field).to_be_disabled()
        expect(field).to_have_value("done")
        # back from another window: Playwright's pages never lose it
        page.evaluate("window.dispatchEvent(new Event('focus'))")
        study.fill("on ")
        expect(field).to_be_enabled()
        assert refused == []


def test_a_password_is_never_in_the_page_s_markup_its_address_nor_the_browser_s_storage(
    browser: Browser,
) -> None:
    """What a saved page, a copied link or another script of the address would show."""
    main_view = ServerMainView()
    token = main_view.form.token
    token.text_edited.connect(lambda text: setattr(token, "placeholder", f"{len(text)} letters"))
    with _page_of(browser, main_view) as page:
        page.goto("/")

        def check() -> None:
            kept = page.evaluate(
                "[location.href, document.cookie, ...Object.values(localStorage),"
                " ...Object.values(sessionStorage)].join(' ')"
            )
            assert "hf_" not in page.content() + kept
            # the browser doesn't keep a shown text either
            field = page.locator("input[data-text-version]")
            is_shown = field.get_attribute("type") == "text"
            assert field.get_attribute("autocomplete") == ("off" if is_shown else "new-password")

        field = page.get_by_label("Token")
        field.press_sequentially("hf_1")
        expect(field).to_have_attribute("data-placeholder", "4 letters")
        check()
        page.get_by_role("button", name="Show").click()
        check()
        held = _hold_the_first(page)
        field.press("Enter")
        _wait_for_held(page, held, 1)
        assert page.locator("[data-typed-copy]").count() == 1  # what posts the text
        check()
        _let_go(page, held)
        expect(page.locator("[data-typed-copy]")).to_have_count(0)
        assert token.text == "hf_1"
        check()


@define_view
class _SurveyForm(FormView):
    name: FormInputView = child(FormInputView, label="Name")
    area: FormFileUploadView = child(FormFileUploadView, label="Area")


@define_view
class _SurveyDialog(TypedFormDialogView[_SurveyForm]):
    form: _SurveyForm = child(_SurveyForm)


@define_view
class _SurveyMainView(MainView):
    edit: ButtonView = child(ButtonView, text="Edit")
    dialog: _SurveyDialog = child(_SurveyDialog, title="Survey")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.edit.clicked.connect(self.dialog.open)


def test_a_dialog_stays_open_when_the_user_closes_the_file_chooser(browser: Browser) -> None:
    """The file field's `cancel` goes up to the dialog, whose own one dismisses it."""
    with _page_of(browser, _SurveyMainView()) as page:
        page.get_by_role("button", name="Edit").click()
        dialog = page.get_by_role("dialog", name="Survey")
        dialog.get_by_label("Name").press_sequentially("North")
        # told once the page's own listeners had the event
        page.evaluate(
            "() => { addEventListener('cancel',"
            " () => setTimeout(() => console.info('chooser closed')), true); }"
        )
        # the browser closes its chooser as the user would
        page.context.new_cdp_session(page).send(
            "Page.setInterceptFileChooserDialog", {"enabled": True, "cancel": True}
        )
        with page.expect_console_message(lambda message: message.text == "chooser closed"):
            dialog.get_by_role("button", name=re.compile("Browse|Choose")).click()
        dialog.get_by_label("Name").press("End")  # Playwright's focus puts the caret first
        with _posted(page):
            dialog.get_by_label("Name").press_sequentially("!")
        expect(dialog).to_be_visible()
        expect(dialog.get_by_label("Name")).to_have_value("North!")


@define_view
class _LoginPane(VerticalView):
    token: PasswordInputView = child(PasswordInputView, placeholder="Token")


@define_view
class _LoginPanes(SplitterView):
    login: _LoginPane = child(_LoginPane)
    help: _RightPane = child(_RightPane)


@define_view
class _LoginPanesMainView(MainView):
    panes: _LoginPanes = child(_LoginPanes)


def test_a_post_from_around_a_field_does_not_send_its_text(browser: Browser) -> None:
    """By itself, htmx adds every field inside the element that posts."""
    with _page_of(browser, _LoginPanesMainView()) as page:
        page.get_by_placeholder("Token").press_sequentially("hf_1")
        border = page.get_by_role("separator", name="Resize the panes")
        with page.expect_request(lambda sent: "event=resize" in (sent.post_data or "")) as resized:
            border.press("ArrowRight")
        posted = urllib.parse.parse_qs(resized.value.post_data or "", keep_blank_values=True)
        assert "lengths" in posted
        assert "value" not in posted  # the field's name


@define_view
class _CheckedServerMainView(ServerMainView):
    check: ButtonView = child(ButtonView, text="Check")


def test_a_password_field_shown_before_any_text_stays_shown_through_a_swap(
    browser: Browser,
) -> None:
    main_view = _CheckedServerMainView()
    token = main_view.form.token
    main_view.check.clicked.connect(lambda: setattr(token, "placeholder", "hf_..."))
    with _page_of(browser, main_view) as page:
        page.goto("/")
        field = page.get_by_label("Token")
        page.get_by_role("button", name="Show").click()
        page.get_by_role("button", name="Check").click()
        expect(field).to_have_attribute("placeholder", "hf_...")
        expect(field).to_have_attribute("type", "text")
        expect(page.get_by_role("button", name="Hide")).to_be_visible()


def test_a_shown_password_hides_once_its_field_or_its_form_is_disabled(browser: Browser) -> None:
    main_view = _CheckedServerMainView()
    form, token = main_view.form, main_view.form.token
    parts = iter([token, token, form, form])

    def switch() -> None:
        part = next(parts)
        part.is_enabled = not part.is_enabled

    main_view.check.clicked.connect(switch)
    with _page_of(browser, main_view) as page:
        page.goto("/")
        field = page.get_by_label("Token")
        show, check = (
            page.get_by_role("button", name="Show"),
            page.get_by_role("button", name="Check"),
        )
        field.press_sequentially("hf_1")
        for _ in range(2):
            show.click()
            expect(field).to_have_attribute("type", "text")
            check.click()
            expect(field).to_be_disabled()
            expect(field).to_have_attribute("type", "password")
            expect(field).to_have_value("hf_1")
            expect(show).to_be_disabled()
            check.click()
            expect(field).to_be_enabled()
            expect(field).to_have_attribute("type", "password")


@define_view
class _ShortNameView(InputView):
    text: str = attrs.field(default="", validator=attrs.validators.max_len(4))


@define_view
class _ShortNameMainView(MainView):
    name: _ShortNameView = child(_ShortNameView)


def test_a_text_that_the_view_refuses_stays_as_the_user_types_then_goes(browser: Browser) -> None:
    app = WebApplication(build_main_view=_ShortNameMainView).create_starlette_app()
    with _serve(app) as url, browser.new_context(base_url=url) as context:
        page = context.new_page()
        page.goto("/")
        name = page.get_by_role("textbox")
        with _posted(page):
            name.press_sequentially("Pipe")
        with _posted(page):
            name.press_sequentially("s")
        expect(name).to_have_value("Pipes")
        with _posted(page):
            name.press("Enter")
        expect(name).to_have_value("Pipe")
        expect(name).to_be_focused()
        with _posted(page):  # the app goes on
            name.press("Backspace")
        expect(name).to_have_value("Pip")


#: the script and the style of the documentation site's images
_DOCS_STATIC = Path(__file__).parents[1] / "docs" / "_static"


@pytest.fixture
def docs_page(browser: Browser, tmp_path: Path) -> Iterator[Page]:
    """Open a page with images as Sphinx writes them, in a window of 1280 by 720 pixels."""
    for name, width, height in (("wide", 2000, 1000), ("small", 400, 200)):
        (tmp_path / f"{name}.svg").write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}">'
            '<rect width="100%" height="100%" fill="teal"/></svg>',
            encoding="utf-8",
        )
    (tmp_path / "diagram.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 300"/>', encoding="utf-8"
    )
    (tmp_path / "other.html").write_text("<title>Other page</title>", encoding="utf-8")
    (tmp_path / "index.html").write_text(
        f"""<!DOCTYPE html><title>Guide</title>
        <style>img {{ max-width: 100%; height: auto }} /* as the theme does */</style>
        <link rel="stylesheet" href="{(_DOCS_STATIC / "images.css").as_uri()}">
        <script src="{(_DOCS_STATIC / "images.js").as_uri()}"></script>
        <article>
        <img alt="In a guide" src="small.svg" style="width: 100px">
        <a class="reference internal image-reference" href="wide.svg">
        <img alt="In the catalog" src="wide.svg" style="width: 160px"></a>
        <a href="other.html"><img alt="To a page" src="small.svg" style="width: 100px"></a>
        <img alt="A diagram" src="diagram.svg" style="width: 500px">
        <img class="toggler" alt="Fold" src="small.svg" style="width: 20px">
        <div style="height: 3000px"></div>
        </article>""",
        encoding="utf-8",
    )
    with browser.new_context(viewport={"width": 1280, "height": 720}) as context:
        page = context.new_page()
        page.goto((tmp_path / "index.html").as_uri())
        yield page


def _bounds(locator: Locator) -> tuple[float, float, float, float]:
    box = _box(locator)
    return box["x"], box["y"], box["width"], box["height"]


def test_a_click_on_an_image_of_the_docs_opens_it_at_its_own_size(docs_page: Page) -> None:
    page = docs_page
    popup = page.get_by_role("dialog")
    page.get_by_role("link", name="In a guide").click()
    expect(popup).to_be_visible()
    assert _bounds(popup.get_by_role("img", name="In a guide")) == (440, 260, 400, 200)
    page.keyboard.press("Escape")
    expect(popup).to_be_hidden()

    # an image that Sphinx links to its file; larger than the window, it is shrunk to it
    page.get_by_role("link", name="In the catalog").click()
    image = popup.get_by_role("img", name="In the catalog")
    assert _bounds(image) == pytest.approx((32, 56, 1216, 608))
    image.click()
    expect(popup).to_be_visible()
    page.mouse.click(640, 20)  # beside the image
    expect(popup).to_be_hidden()

    page.get_by_role("link", name="In the catalog").click()
    popup.get_by_role("button", name="Close").click()
    expect(popup).to_be_hidden()

    with page.context.expect_page() as opened:
        page.get_by_role("link", name="In a guide").click(modifiers=["ControlOrMeta"])
    opened.value.wait_for_url("**/small.svg")
    expect(popup).to_be_hidden()

    # a diagram without a size of its own, which a browser takes for 300 pixels wide
    page.get_by_role("link", name="A diagram").click()
    assert _bounds(popup.get_by_role("img")) == pytest.approx((390, 235, 500, 250))
    page.keyboard.press("Escape")

    # Sphinx's icon in the index of the modules: its click folds the modules of a package
    page.get_by_role("img", name="Fold").click()
    expect(popup).to_be_hidden()

    page.get_by_role("link", name="To a page").click()
    expect(page).to_have_title("Other page")


def test_an_open_image_of_the_docs_changes_its_size_and_moves(docs_page: Page) -> None:
    page = docs_page
    page.get_by_role("link", name="In the catalog").click()
    popup = page.get_by_role("dialog")
    image = popup.get_by_role("img")
    larger = popup.get_by_role("button", name="Zoom in")
    smaller = popup.get_by_role("button", name="Zoom out")
    opened = _bounds(image)

    larger.click()
    assert _bounds(image)[2] == pytest.approx(1216 * 1.5)
    page.keyboard.press("-")
    assert _bounds(image) == pytest.approx(opened)
    smaller.click()  # never smaller than when it opened
    assert _bounds(image) == pytest.approx(opened)

    # the wheel keeps the point under the mouse in its place
    page.keyboard.press("+")
    x, y, width, height = _bounds(image)
    page.mouse.move(900, 500)
    page.mouse.wheel(0, -100)
    expect(image).not_to_have_css("width", f"{width:g}px")
    new_x, new_y, new_width, new_height = _bounds(image)
    assert new_width > width
    assert (900 - new_x) / new_width == pytest.approx((900 - x) / width, abs=0.001)
    assert (500 - new_y) / new_height == pytest.approx((500 - y) / height, abs=0.001)

    page.mouse.down()
    page.mouse.move(850, 480, steps=5)  # several moves, as a browser's own drag of an image needs
    page.mouse.up()
    assert _bounds(image)[:2] == pytest.approx((new_x - 50, new_y - 20), abs=1)
    expect(popup).to_be_visible()

    # the focus on a button, the arrows still move the image, not the page behind
    larger.click()
    x, y, _, _ = _bounds(image)
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowDown")
    assert _bounds(image)[:2] == pytest.approx((x - 128, y - 72), abs=1)
    assert page.evaluate("window.scrollY") == 0

    for _ in range(5):
        larger.click()
    assert _bounds(image)[2] == pytest.approx(2000 * 4)

    # opened again, it has its first size, and it follows the window's
    page.keyboard.press("Escape")
    page.get_by_role("link", name="In the catalog").click()
    assert _bounds(image) == pytest.approx(opened)
    # a drag that starts or ends beside the image doesn't close the popup
    for start, end in ((360, 20), (20, 360)):
        page.mouse.move(640, start)
        page.mouse.down()
        page.mouse.move(640, end, steps=5)
        page.mouse.up()
        expect(popup).to_be_visible()
    page.set_viewport_size({"width": 800, "height": 600})
    expect(image).to_have_css("width", "760px")
    larger.click()
    page.set_viewport_size({"width": 1000, "height": 600})
    larger.click()
    expect(image).to_have_css("width", f"{760 * 1.5 * 1.5:g}px")  # the larger window left its size
