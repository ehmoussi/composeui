"""Take screenshots of the examples guide and widget catalog on each backend.

It also takes the screenshot of the README's quickstart, from the code in the README.

Each example is set up as a reader would leave it (a form filled in, records added, a job
run to its end) before it is rendered, so that the three backends show the same state.
The images go to `docs/images/`, as `<example>-<backend>.png`, in the light theme.
Run `make widget-screenshots` to capture the sample views from `widget_previews.py`.
Their images go to `docs/images/widgets/` as `<class>-<backend>.png`.

Qt renders offscreen and grabs its window, or in a window of the display for an example that
VTK draws in, Textual exports its screen as an SVG, and
headless Chromium shows the web page and turns Textual's SVG into a PNG. It needs the
`browser` dependency group and a Chromium: `uv run --group browser playwright install
chromium` once.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import datetime
import gzip
import importlib
import json
import os
import random
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import types
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Optional, cast

import attrs
import uvicorn
from playwright.sync_api import Page, sync_playwright
from qtpy.QtCore import QEvent, QObject, QPoint
from qtpy.QtWidgets import QApplication, QToolBar
from typing_extensions import override

from composeui.core import view as view_module
from composeui.core.model import Model
from composeui.core.registry import RendererType
from composeui.core.services import Service
from composeui.core.view import MainView, UploadedFile, View
from composeui.qtcore.qtapplication import QtApplication, QtModelApplication
from composeui.textualcore.textualapplication import TextualApplication, TextualModelApplication
from composeui.textualcore.widgets.composeconsole import ComposeConsole
from composeui.webcore.webapplication import WebApplication, WebModelApplication
from examples import (
    batman,
    beam,
    dataexplorer,
    figureviewer,
    gallery,
    kelmarsh,
    kelmarsh_study,
    largetable,
    markdownviewer,
    pipecatalogue,
    pipechart,
    pipeform,
    pipesweep,
    studyinputs,
    taskview,
    textual_demo,
    uberdashboard,
    uberpickups,
    uberpickupsframe,
    velib,
    webhello,
)
from examples.earthquakes import analysis_app as earthquakes_analysis
from examples.earthquakes import application as earthquakes_application
from examples.earthquakes import dashboard as earthquakes
from examples.heatsink import monitor as heatsink_monitor
from examples.heatsink import results as heatsink_results
from examples.heatsink import study as heatsink

if TYPE_CHECKING:
    from collections.abc import Iterator

    from playwright.sync_api import Browser
    from qtpy.QtWidgets import QMainWindow, QWidget
    from starlette.applications import Starlette

    from composeui.core.application import Application

ROOT = Path(__file__).resolve().parent.parent
IMAGES = ROOT / "docs" / "images"
#: the window's size on Qt and the page's on the web, in pixels
WINDOW = (1200, 800)
#: the terminal's size on Textual, in columns and rows
TERMINAL = (120, 40)
BACKENDS = ("qt", "textual", "web")
#: views that Qt stretches to its window, and that are taller than the others' windows
TALL = ("textual", "web")

Prepare = Callable[["Any", "Optional[Model]"], None]


@attrs.frozen
class Example:
    """An app to set up and render for screenshots."""

    name: str
    build_main_view: Callable[[], MainView]
    prepare: Prepare = lambda _main_view, _model: None
    build_model: Optional[Callable[[], Model]] = None
    setup_model: Optional[Callable[[Any, Any], None]] = None
    backends: tuple[str, ...] = BACKENDS
    #: the app's services, which each backend starts before `prepare`
    services: tuple[Service[Any], ...] = ()
    #: what to do before each backend builds the app, such as replace the data it reads
    setup: Callable[[], None] = lambda: None
    #: the web app's class, when the example has its own
    web_application: Optional[Callable[..., Any]] = None
    #: the window's size on Qt and the page's on the web, in pixels
    window: tuple[int, int] = WINDOW
    #: the backends whose window fits the views' height: the height to spare goes under them, an
    #: empty area in an image, and a fixed window trims taller views. Not Qt where a view stretches
    fits_height: tuple[str, ...] = ()
    #: the web takes the whole page, not only the window, e.g. not a page of a hundred alarms
    full_page: bool = True
    #: VTK draws a view of it in Qt's OpenGL widget, which Qt's offscreen platform lacks: Qt
    #: takes it in a window of the display, in a process of its own
    on_display: bool = False
    terminal: tuple[int, int] = TERMINAL
    web_window: tuple[int, int] | None = None
    web_target: str = ""
    web_ready: str = ""
    web_action: Callable[[Page], None] | None = None
    menu_label: str = ""
    dialog: bool = False
    toolbar: bool = False


def _quiet(main_view: MainView) -> None:
    # a status bar message stays: no timer thread clearing it while the image is taken
    main_view.status_bar.timeout = 0


def _pipeform(main_view: Any, _model: Optional[Model]) -> None:
    form = main_view.pages.inputs.pipe_form
    form.name.text = "Junction A"
    form.material.value = pipeform.Material.Copper
    form.insulated.is_checked = True
    form.insulated.toggled.emit(True)  # noqa: FBT003 (the signal's argument)
    form.main_pipe.radius.value, form.main_pipe.width.value = 50.0, 10.0
    form.main_pipe.half_length.value = 200.0
    form.incident_pipe.radius.value, form.incident_pipe.width.value = 30.0, 8.0
    form.incident_pipe.half_length.value = 120.0
    form.edge_type.value = pipeform.EdgeType.Fillet
    form.edge_type.value_changed.emit(pipeform.EdgeType.Fillet)
    form.comment.text = "Cooling loop, north side.\nChecked on site in March."
    form.check()


def _pipecatalogue(main_view: Any, _model: Optional[Model]) -> None:
    materials = pipecatalogue.Material
    pipes = [
        ("Header", materials.STEEL, (80.0, 8.0, 12.0), datetime.date(2026, 3, 2)),
        ("Branch north", materials.STEEL, (40.0, 4.0, 6.0), datetime.date(2026, 4, 15)),
        ("Drain", materials.PVC, (55.0, 3.0, 20.0), None),
        ("Feed line", materials.COPPER, (15.0, 1.0, 9.0), datetime.date(2026, 9, 30)),
    ]
    form = main_view.add.pipe
    for name, material, (radius, thickness, length), installed in pipes:
        form.name.text = name
        form.name.text_edited.emit(name)  # as typed: its check runs
        form.material.value = material
        form.radius.value, form.thickness.value, form.length.value = radius, thickness, length
        form.installed.value = installed
        main_view.add.add_pipe.clicked.emit()
    main_view.catalogue.browser.pipes.item_views[0].is_expanded = True


def _pipechart(main_view: Any, _model: Optional[Model]) -> None:
    for diameter in (40.0, 50.0, 65.0):
        main_view.pipe.diameter.value = diameter
        main_view.add_curve()
    main_view.add_measurements()


def _pipesweep(main_view: Any, _model: Optional[Model]) -> None:
    pipesweep.SOLVE_SECONDS = 0
    form = main_view.form
    form.pressure.value, form.thickness.value = 2.0, 5.0
    form.min_radius.value, form.max_radius.value, form.steps.value = 20.0, 60.0, 12
    main_view.buttons.run.clicked.emit()
    main_view.jobs.wait()


def _taskview(main_view: Any, _model: Optional[Model]) -> None:
    # the same durations and failures on every backend, and from one run to the next
    random.seed(7)
    main_view.config.min_duration.value, main_view.config.max_duration.value = 1, 3
    # two runs: the metrics then show how each count changed since the last one
    for _ in range(2):
        main_view.buttons.run.clicked.emit()
        main_view.jobs.wait(timeout=30)


def _largetable(main_view: Any, _model: Optional[Model]) -> None:
    main_view.apply_arguments(argparse.Namespace(rows=1_000_000))
    main_view.jobs.wait(timeout=120)
    # as two clicks on its header: the hottest first
    main_view.table.sort_by("temperature")
    main_view.table.sort_by("temperature")
    # a filter added in the bar
    main_view.table.filters = {"status": "=ok"}
    # a click on the second row, then a Shift+click on the fourth
    main_view.table.select_at(1)
    main_view.table.extend_to(3)


def _figureviewer(main_view: Any, _model: Optional[Model]) -> None:
    main_view.loaded.emit()  # as `run` does, which the screenshots don't go through


def _markdownviewer(main_view: Any, _model: Optional[Model]) -> None:
    readme = ROOT / "README.md"
    main_view.markdown_file.text = "README.md"
    main_view.open_markdown(readme)


def _studyinputs(main_view: Any, _model: Optional[Model]) -> None:
    # a study folder of no one's machine: the line under the table shows it
    main_view.show_study(Path("/studies/beam"))
    main_view.files.selected_rows = [0]
    main_view.files.selection_changed.emit([0])


def _webhello(main_view: Any, _model: Optional[Model]) -> None:
    main_view.form.name.text = "Ada"
    main_view.form.name.text_edited.emit("Ada")
    main_view.form.age.value = 36.0
    main_view.form.age.text_edited.emit("36")
    main_view.form.colour.value = webhello.Colour.GREEN
    main_view.form.colour.value_changed.emit(webhello.Colour.GREEN)


def _textual_demo(main_view: Any, _model: Optional[Model]) -> None:
    form = main_view.form
    form.name.text = "widget-42"
    form.name.text_edited.emit("widget-42")
    form.shape.value = "HEXAGON"
    form.shape.value_changed.emit("HEXAGON")


def _generated_pickups() -> Path:
    """Write generated pickups in a CSV file: no download of the full one."""
    lines = ["Date/Time,Lat,Lon,Base"] + [
        f"9/1/2014 {hour}:01:00,{40.70 + index * 0.002},"
        f"{-74.02 + index * 0.002 + hour * 0.0005},B02512"
        for hour in range(24)
        for index in range(10 + hour)
    ]
    path = Path(tempfile.mkdtemp()) / "pickups.csv"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _uberpickups_setup(main_view: Any, model: Any) -> None:
    # the shared database reads them as the loader starts; street tiles still need the network
    uberpickups.DATA_URL = _generated_pickups().as_uri()
    model.pickups.forget()  # read the CSV just written, not one read before
    main_view.connect_model(model)


def _uberpickupsframe_setup(main_view: Any, model: Any) -> None:
    uberpickupsframe.DATA_URL = str(_generated_pickups())
    uberpickupsframe.read_pickups.forget()  # read the CSV just written, not one read before
    main_view.connect_model(model)


def _uberdashboard_main_view() -> MainView:
    # made-up pickups over three days and two bases, in a CSV the app reads as it starts
    lines = ["Date/Time,Lat,Lon,Base"] + [
        f"9/{day}/2014 {hour}:01:00,{40.70 + index * 0.002:.4f},"
        f"{-74.02 + index * 0.002 + hour * 0.0005:.4f},{('B02512', 'B02598')[index % 2]}"
        for day in (1, 2, 3)
        for hour in range(24)
        for index in range(3 + hour // 2 + day)
    ]
    path = Path(tempfile.mkdtemp()) / "pickups.csv"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    uberdashboard.DATA_URL = str(path)
    uberdashboard.read_pickups.forget()  # read the CSV just written, not one read before
    return uberdashboard.UberDashboardMainView()


def _uberdashboard(main_view: Any, _model: Optional[Model]) -> None:
    main_view.jobs.wait()
    main_view.filters.hours.value = (6, 22)


def _earthquakes(main_view: earthquakes.EarthquakesDashboard, _model: Optional[Model]) -> None:
    main_view.overview.locations.tiles = False
    main_view.jobs.wait()


def _earthquakes_application_setup() -> None:
    # the sample in place of the catalogue, a download of 21 MB
    earthquakes_application.CATALOGUE = earthquakes.SAMPLE


def _earthquakes_application(
    main_view: earthquakes_application.EarthquakesApplication, _model: Optional[Model]
) -> None:
    main_view.pages.overview.overview.locations.tiles = False
    main_view.loaded.emit()  # as the app's start does
    main_view.jobs.wait()
    main_view.pages.navigate("sequences")
    main_view.pages.sequences.browser.table.toggle_detail(0)


def _earthquakes_application_web(page: Page) -> None:
    # its name holds its badge, the number of sequences left to review
    page.get_by_role("navigation", name="Pages").get_by_role("link", name="Sequences").click()
    page.get_by_role("button", name="Show the details").first.click()


def _kelmarsh(main_view: kelmarsh.KelmarshDashboard, _model: Optional[Model]) -> None:
    main_view.locations.tiles = False
    main_view.apply_arguments(argparse.Namespace(full=False))
    main_view.jobs.wait()
    main_view.filters.dates.value = (datetime.date(2016, 11, 2), None)


def _kelmarsh_study(main_view: kelmarsh_study.KelmarshStudy, _model: Optional[Model]) -> None:
    main_view.apply_arguments(argparse.Namespace(full=False))
    main_view.jobs.wait()
    main_view.filters.turbines.selected = ["Kelmarsh 1"]
    main_view.pages.navigate("anomalies")
    main_view.pages.anomalies.table.toggle_detail(0)


def _earthquakes_analysis(
    main_view: earthquakes_analysis.AnalysisApp, _model: Optional[Model]
) -> None:
    main_view.loaded.emit()  # as the app's start does
    main_view.jobs.wait()  # the whole catalogue, a download of 21 MB when it isn't there
    main_view.results.law.chart.clicked.emit(5.0, 1.0)
    main_view.jobs.wait()


def _earthquakes_analysis_web(page: Page) -> None:
    # the app's start, after the preparation, reads the catalogue and estimates again
    page.get_by_text("0.328 ±").first.wait_for()
    page.get_by_role("slider", name="Magnitude of completeness").fill("5")
    page.get_by_text("1.067 ±").first.wait_for()


def _kelmarsh_study_web(page: Page) -> None:
    # its name holds its badge, the number of anomalies left to review
    page.get_by_role("navigation", name="Pages").get_by_role("link", name="Anomalies").click()
    page.get_by_role("button", name="Show the details").first.click()
    page.get_by_role("button", name="Actions", exact=True).first.click()
    page.get_by_role("menuitem", name="Annotate", exact=True).wait_for()


def _uberpickups(main_view: Any, _model: Optional[Model]) -> None:
    main_view.jobs.wait()


def _dataexplorer(main_view: Any, _model: Optional[Model]) -> None:
    sample = Path(dataexplorer.__file__).parent / "earthquakes" / "earthquakes-sample.parquet"
    main_view.upload.take_file(UploadedFile.of_path(sample))
    main_view.jobs.wait()


def _heatsink(main_view: Any, model: Optional[Model]) -> None:
    inputs = main_view.tabs.study.inputs
    grid = ("fin_count", "air_speed")
    inputs.records = [
        attrs.evolve(row, varies=row.field in grid, count=19 if row.field == "fin_count" else 5)
        for row in inputs.records
    ]
    main_view.start(model=model)
    main_view.jobs.wait(timeout=60)


def _heatsink_monitor(main_view: Any, _model: Optional[Model]) -> None:
    with tempfile.TemporaryDirectory() as folder:
        main_view.open_case(Path(folder, "heat-sink-case"))
        main_view.start()
        main_view.jobs.wait(timeout=60)
    # the same text at each run
    result = "/home/ada/heat-sink-case/results/heat-sink.vtu"
    main_view.status.text = f"Solved in 4 s: {result}"


def _heatsink_results(main_view: Any, _model: Optional[Model]) -> None:
    main_view.loaded.emit()  # as the app's start does
    main_view.jobs.wait()


def _heatsink_results_web(page: Page) -> None:
    """Pick a fin: the web's image shows its curve, and Qt's the whole part."""
    page.get_by_label("Group", exact=True).select_option(label="Fin 6")
    page.wait_for_timeout(1000)  # the mesh's groups, and the chart


def _quickstart_main_view() -> Callable[[], MainView]:
    """Get the main view of the README's quickstart, run from the README's own code."""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    quickstart = readme[readme.index("## Quickstart") :]
    match = re.search(r"```python\n(.*?)```", quickstart, re.DOTALL)
    if match is None:
        msg = "README.md: no Python code under its Quickstart"
        raise ValueError(msg)
    # a module of its own, for `attrs` to resolve the views' types from its globals
    module = types.ModuleType("quickstart")
    sys.modules[module.__name__] = module
    exec(compile(match.group(1), "README.md", "exec"), module.__dict__)  # noqa: S102 (the repo's own README)
    return cast("Callable[[], MainView]", module.HelloMainView)


def _quickstart(main_view: Any, _model: Optional[Model]) -> None:
    main_view.greeting.text = "Ada"
    main_view.greeting.text_edited.emit("Ada")


_VELIB_SAMPLE = Path(velib.__file__).with_name("velib-sample.json.gz")
#: stations of the recording whose bikes change most, followed in the chart
_VELIB_FOLLOWED = ("3011", "14035", "15026")


def _gallery(main_view: gallery.Gallery, _model: Optional[Model]) -> None:
    main_view.families.navigate("charts")


def _gallery_web(page: Page) -> None:
    # its name holds its badge, the number of views on the page
    page.get_by_role("navigation", name="Pages").get_by_role("link", name="Charts").click()
    page.wait_for_timeout(1000)  # the charts


def _velib_setup() -> None:
    """Replay the recording of the Vélib' feed fast, from its first reading: no network."""
    with gzip.open(_VELIB_SAMPLE, "rt", encoding="utf-8") as sample:
        recorded = json.load(sample)
    statuses = iter(recorded["station_status"])
    last = recorded["station_status"][-1]

    def read_recorded(name: str) -> Any:
        if name == "station_information.json":
            return recorded["station_information"]
        return next(statuses, last)

    velib.read_json = read_recorded
    # each session looks every 15 s, as in the app: the web page then has quiet times
    velib.READ_EVERY = 0.05


def _velib(main_view: velib.VelibView, _model: Optional[Model]) -> None:
    main_view.overview.places.tiles = False
    with gzip.open(_VELIB_SAMPLE, "rt", encoding="utf-8") as sample:
        statuses = json.load(sample)["station_status"]
    stamp = statuses[-1]["lastUpdatedOther"]
    last = f"Stations at {datetime.datetime.fromtimestamp(stamp, velib.PARIS):%H:%M}"
    main_view.watcher.start()  # before the app's start emits `loaded`
    main_view.jobs.wait(until=lambda: main_view.status.text == last, timeout=60)
    stations = main_view.tabs.stations.row
    stations.table.selected_ids = list(_VELIB_FOLLOWED)
    stations.table.selection_changed.emit(list(_VELIB_FOLLOWED))
    main_view.jobs.wait(
        until=lambda: (
            [len(series.y) for series in stations.followed.series]
            == [len(statuses)] * len(_VELIB_FOLLOWED)
        )
    )
    main_view.jobs.cancel()  # the recording is over: the page stays as it is


def _examples() -> list[Example]:
    return [
        Example(
            "quickstart",
            _quickstart_main_view(),
            _quickstart,
            backends=("web",),
            window=(900, 360),
        ),
        Example(
            "pipeform", pipeform.PipeMainView, _pipeform, window=(1200, 1200), fits_height=BACKENDS
        ),
        Example(
            "pipecatalogue",
            pipecatalogue.PipeCatalogueMainView,
            _pipecatalogue,
            pipecatalogue.PipeCatalogueModel,
            pipecatalogue.PipeCatalogueMainView.connect_model,
            fits_height=TALL,
        ),
        Example("pipechart", pipechart.PipeChartMainView, _pipechart, fits_height=TALL),
        Example(
            "pipesweep",
            pipesweep.PipeSweepMainView,
            _pipesweep,
            pipesweep.PipeSweepModel,
            pipesweep.PipeSweepMainView.connect_model,
            fits_height=TALL,
        ),
        Example("taskview", taskview.TaskMainView, _taskview, fits_height=TALL),
        Example(
            "earthquakes_dashboard",
            earthquakes.EarthquakesDashboard,
            _earthquakes,
            window=(1280, 900),
            terminal=(120, 50),
            fits_height=("web",),
        ),
        Example(
            "earthquakes_application",
            earthquakes_application.EarthquakesApplication,
            _earthquakes_application,
            earthquakes_application.EarthquakesModel,
            earthquakes_application.EarthquakesApplication.connect_model,
            setup=_earthquakes_application_setup,
            window=(1440, 700),
            terminal=(120, 40),
            fits_height=("web",),
            web_action=_earthquakes_application_web,
        ),
        Example(
            "earthquakes_analysis_app",
            earthquakes_analysis.AnalysisApp,
            _earthquakes_analysis,
            window=(1200, 820),
            terminal=(120, 30),
            fits_height=("web",),
            web_action=_earthquakes_analysis_web,
        ),
        Example(
            "kelmarsh",
            kelmarsh.KelmarshDashboard,
            _kelmarsh,
            window=(1200, 1540),
            terminal=(120, 75),
            fits_height=("web",),
        ),
        Example(
            "kelmarsh_study",
            kelmarsh_study.KelmarshStudy,
            _kelmarsh_study,
            kelmarsh_study.KelmarshStudyModel,
            kelmarsh_study.KelmarshStudy.connect_model,
            window=(1200, 530),
            terminal=(120, 27),
            fits_height=("web",),
            web_action=_kelmarsh_study_web,
        ),
        Example(
            "velib",
            velib.VelibView,
            _velib,
            services=(velib.velib,),
            setup=_velib_setup,
            window=(1200, 1300),
            full_page=False,
            terminal=(120, 60),
        ),
        Example(
            "uberdashboard",
            _uberdashboard_main_view,
            _uberdashboard,
            window=(1200, 1600),
            # not Textual: its window would grow with each row of the table
            fits_height=("web",),
        ),
        Example(
            "uberpickups",
            uberpickups.UberPickupsMainView,
            _uberpickups,
            uberpickups.UberPickupsModel,
            _uberpickups_setup,
            window=(1200, 1200),
            fits_height=BACKENDS,
        ),
        Example(
            "uberpickupsframe",
            uberpickupsframe.UberPickupsMainView,
            _uberpickups,
            uberpickupsframe.UberPickupsModel,
            _uberpickupsframe_setup,
            window=(1200, 1200),
            fits_height=BACKENDS,
        ),
        Example(
            "heatsink_study",
            heatsink.HeatSinkStudy,
            _heatsink,
            heatsink.StudyModel,
            heatsink.HeatSinkStudy.connect_model,
            window=(1200, 960),
            fits_height=TALL,
            terminal=(120, 60),
        ),
        Example(
            "heatsink_monitor",
            heatsink_monitor.SolverMonitor,
            _heatsink_monitor,
            window=(1200, 760),
            fits_height=("web",),
            terminal=(120, 44),
        ),
        Example(
            "heatsink_results",
            heatsink_results.HeatSinkResults,
            _heatsink_results,
            backends=("qt", "web"),
            window=(1200, 620),
            fits_height=("web",),
            on_display=True,
            web_ready='[data-mesh][aria-busy="false"]',
            web_action=_heatsink_results_web,
        ),
        Example(
            "dataexplorer", dataexplorer.DataExplorerMainView, _dataexplorer, window=(1200, 1200)
        ),
        Example(
            "figureviewer", figureviewer.FigureViewerMainView, _figureviewer, fits_height=BACKENDS
        ),
        Example("batman", batman.BatmanMainView, fits_height=BACKENDS),
        Example(
            "beam",
            beam.BeamMainView,
            backends=("qt", "web"),
            window=(1200, 660),
            fits_height=("web",),
            on_display=True,
        ),
        Example("gallery", gallery.Gallery, _gallery, full_page=False, web_action=_gallery_web),
        Example(
            "largetable",
            largetable.LargeTableMainView,
            _largetable,
            largetable.ReadingsModel,
            largetable.LargeTableMainView.connect_model,
        ),
        Example("markdownviewer", markdownviewer.MarkdownViewerMainView, _markdownviewer),
        Example("studyinputs", studyinputs.StudyInputsMainView, _studyinputs, fits_height=BACKENDS),
        Example(
            "webhello",
            webhello.HelloMainView,
            _webhello,
            backends=("web",),
            web_application=webhello.HelloApp,
            fits_height=("web",),
        ),
        Example(
            "textual_demo", textual_demo.TextualDemoMainView, _textual_demo, fits_height=BACKENDS
        ),
    ]


def _application(example: Example, application: Any, model_application: Any) -> Application[Any]:
    """Build the app of `example` with the backend's classes, start its services, set it up."""
    example.setup()
    if example.build_model is None:
        app = application(build_main_view=example.build_main_view, services=example.services)
        if example.services:
            app.__enter__()  # no `run`: start the services as a test does
        model = None
    else:
        app = model_application(
            build_main_view=example.build_main_view,
            build_model=example.build_model,
            setup_model=example.setup_model,
        )
        model = app.model
    _quiet(app.main_view)
    example.prepare(app.main_view, model)
    return app


def _close(app: Any) -> None:
    if len(app.services) > 0:
        app.__exit__(None, None, None)
    model = getattr(app, "model", None)
    if model is not None:
        model.close()


#: what the user types or points at: a window on the display takes the keyboard's focus
_USER_INPUT = frozenset(
    {
        QEvent.Type.KeyPress,
        QEvent.Type.KeyRelease,
        QEvent.Type.ShortcutOverride,
        QEvent.Type.MouseButtonPress,
        QEvent.Type.MouseButtonRelease,
        QEvent.Type.MouseButtonDblClick,
        QEvent.Type.MouseMove,
        QEvent.Type.Wheel,
        QEvent.Type.Enter,
        QEvent.Type.HoverEnter,
        QEvent.Type.HoverMove,
        QEvent.Type.TouchBegin,
        QEvent.Type.TouchUpdate,
        QEvent.Type.TouchEnd,
    }
)


class _IgnoreUserInput(QObject):
    """Drop the user's input to the app's windows, which a screenshot must not show.

    On the display, the new window takes the keyboard's focus, its first button with it (the
    sidebar's): a Space typed in another window then retracts the sidebar.
    """

    @override
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        return event.type() in _USER_INPUT


def _qt_target(example: Example, window: QMainWindow) -> QWidget:
    if example.menu_label and not example.toolbar and example.name != "MenuButtonView":
        menu = window.menuBar().actions()[0].menu()
        menu.popup(window.mapToGlobal(QPoint(0, 0)))
        QApplication.processEvents()
        return menu
    if example.dialog:
        target = QApplication.activeModalWidget()
    elif example.toolbar:
        target = window.findChild(QToolBar)
    else:
        return window
    if target is None:
        msg = f"{example.name} has no visible Qt widget"
        raise RuntimeError(msg)
    return target


def qt_screenshot(example: Example, path: Path) -> None:
    qt_app = QApplication.instance() or QApplication(sys.argv[:1])
    ignore_user_input = _IgnoreUserInput()
    qt_app.installEventFilter(ignore_user_input)
    try:
        app = _application(example, QtApplication, QtModelApplication)
        app.render(RendererType.QT)
        window = app.main_view.renderer.qt_object
        window.resize(*example.window)
        window.show()
        # a few passes: layouts settle, and pyqtgraph draws its charts once shown
        for _ in range(100 if example.name == "uberpickups" else 10):
            qt_app.processEvents()
            time.sleep(0.05)
        if "qt" in example.fits_height:
            window.setMinimumSize(0, 0)  # the app's own floor, under which its views still fit
            window.resize(example.window[0], window.sizeHint().height())
            for _ in range(10):
                qt_app.processEvents()
                time.sleep(0.05)
        try:
            target = _qt_target(example, window)
            try:
                if not target.grab().save(str(path)):
                    msg = f"Could not save {path}"
                    raise OSError(msg)
            finally:
                if target is not window and target.isWindow():
                    target.close()
        finally:
            window.close()
    finally:
        qt_app.removeEventFilter(ignore_user_input)
    _close(app)


def _qt_on_display(example: Example, *, widgets: bool) -> None:
    """Take the Qt screenshot of `example` in a window, in a process of its own."""
    environment = dict(os.environ)
    environment.pop("QT_QPA_PLATFORM", None)  # the platform's own windows, not offscreen
    # the script's own command, from the repository: no input of a user
    args = [sys.executable, __file__, "--qt-on-display", example.name]
    if widgets:
        args.append("--widgets")
    subprocess.run(args, check=True, env=environment)  # noqa: S603 (this script's own command)


def _content_rows(screen: Any) -> int:
    """Get the rows that the screen's views take, with what is docked under them, as a footer."""
    bottom = 0
    docked = screen.size.height
    for widget in screen.query("*"):
        if widget.children or not widget.display:
            continue
        if any(node.styles.dock == "bottom" for node in widget.ancestors_with_self):
            docked = min(docked, widget.region.y)
        else:
            bottom = max(bottom, widget.region.bottom)
    return bottom + screen.size.height - docked


def textual_svg(example: Example) -> str:
    app = _application(example, TextualApplication, TextualModelApplication)

    async def export() -> str:
        # rendered in the event loop: on Python 3.9, a widget's lock takes the running one
        app.render(RendererType.TEXTUAL)
        textual_app = app.main_view.renderer.app
        async with textual_app.run_test(size=example.terminal) as pilot:
            textual_app.theme = "textual-light"
            await pilot.pause(0.5)
            # the focus may have scrolled the screen: show it from the top, as it opens, and a
            # console from its end
            for widget in textual_app.screen.query("*"):
                if widget.is_scrollable and not isinstance(widget, ComposeConsole):
                    widget.scroll_home(animate=False)
            await pilot.pause(0.2)
            if "textual" in example.fits_height:
                rows = _content_rows(textual_app.screen)
                await pilot.resize_terminal(example.terminal[0], rows)
                await pilot.pause(0.2)
                # the rows that a container's own border and padding still push out of view
                screen = textual_app.screen
                hidden = max(
                    (
                        widget.max_scroll_y
                        for widget in (screen, *screen.query("*"))
                        if widget.show_vertical_scrollbar
                        and all(node.display for node in widget.ancestors_with_self)
                    ),
                    default=0,
                )
                await pilot.resize_terminal(example.terminal[0], rows + hidden)
                await pilot.pause(0.2)
            return str(textual_app.export_screenshot())

    try:
        return asyncio.run(export())
    finally:
        _close(app)


def svg_to_png(browser: Browser, svg: str, path: Path) -> None:
    page = browser.new_page()
    page.set_content(f'<body style="margin:0;background:#fff">{svg}</body>')
    page.wait_for_timeout(300)
    page.locator("svg").first.screenshot(path=str(path))
    page.close()


def _web_starlette_app(example: Example) -> Starlette:
    example.setup()
    prepare = example.prepare
    if example.build_model is None:
        base = example.web_application or WebApplication

        class PreparedApp(base):  # type: ignore[misc, valid-type]
            def setup_session(self, main_view: MainView) -> None:
                super().setup_session(main_view)
                _quiet(main_view)
                prepare(main_view, None)

        app = (
            PreparedApp()
            if example.web_application is not None
            else PreparedApp(build_main_view=example.build_main_view, services=example.services)
        )
    else:

        class PreparedModelApp(WebModelApplication):  # type: ignore[type-arg]
            def setup_model(self, main_view: MainView, model: Model) -> None:
                super().setup_model(main_view, model)
                _quiet(main_view)
                prepare(main_view, model)

        app = PreparedModelApp(
            build_main_view=example.build_main_view,
            build_model=example.build_model,
            setup_model=example.setup_model,
        )
    return app.create_starlette_app()


@contextlib.contextmanager
def _serve(app: Starlette) -> Iterator[str]:
    """Serve `app` on a free local port while the block runs; yield its base url."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.01)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join()


def web_screenshot(browser: Browser, example: Example, path: Path) -> None:
    with _serve(_web_starlette_app(example)) as url:
        width, height = example.web_window or example.window
        context = browser.new_context(
            viewport={"width": width, "height": height},
            color_scheme="light",
        )
        page = context.new_page()
        page.goto(url)
        page.wait_for_load_state("networkidle")
        if example.name == "uberpickups":
            page.locator('[data-map][aria-busy="false"]').wait_for()
        if example.name == "beam":
            page.locator('[data-mesh][aria-busy="false"]').wait_for()
        if example.web_ready:
            page.locator(example.web_ready).wait_for()
        if example.menu_label and example.name != "FileMenu":
            page.get_by_role("button", name=example.menu_label, exact=True).click()
        if example.web_action is not None:
            example.web_action(page)
        page.wait_for_timeout(500)
        if "web" in example.fits_height:
            # the page's own height, under a smaller window than its views: `min-h-screen` is out
            page.set_viewport_size({"width": width, "height": 100})
            height = page.evaluate("document.documentElement.scrollHeight")
            page.set_viewport_size({"width": width, "height": height})
            page.wait_for_timeout(500)
        elif example.full_page and not example.web_target:
            # a page taller than the window: the status bar, stuck to the window's bottom, would
            # cover the middle of the image
            height = page.evaluate("document.documentElement.scrollHeight")
            if height > page.evaluate("window.innerHeight"):
                page.set_viewport_size({"width": width, "height": height})
                page.wait_for_timeout(500)
        if example.web_target:
            page.locator(example.web_target).screenshot(path=str(path))
        else:
            page.screenshot(path=str(path), full_page=example.full_page)
        context.close()


def _widget_examples() -> list[Example]:
    from widget_previews import open_dialog, preview_factory  # noqa: PLC0415 (widget mode only)

    renderers = {
        backend.name.lower(): importlib.import_module(backend.value.renderers).RENDERERS
        for backend in RendererType
    }
    return [
        Example(
            name,
            preview_factory(name),
            open_dialog,
            backends=tuple(backend for backend, keys in renderers.items() if key in keys),
            window=(550, 330),
            terminal=(52, 10 if key in _COMPACT_KEYS | _RIBBON_KEYS else 23),
            fits_height=_preview_fit(key),
            on_display=key == "mesh",
            web_window=_web_preview_window(key),
            web_target=_web_preview_target(key),
            web_ready=_WEB_READY.get(key, ""),
            menu_label=_MENU_LABELS.get(name, ""),
            dialog=key in _DIALOG_KEYS,
            toolbar=key in _TOOLBAR_KEYS | _RIBBON_KEYS,
        )
        for name in view_module.__all__
        if isinstance(view_type := getattr(view_module, name), type) and issubclass(view_type, View)
        if (
            key := _shown_as.get(name)
            or getattr(view_type, "_field_renderer_key", None)
            or getattr(view_type, "_renderer_key", None)
        )
    ]


#: the views whose preview shows them in another view, by that view's key
_shown_as = {"PageAction": "router"}  # its badge in the router's toolbar


_WINDOW_KEYS = {
    "action",
    "content_dialog",
    "dialog",
    "dialog_button",
    "form_dialog",
    "main",
    "menu",
    "theme_menu",
    "notification_bar",
    "ribbon",
    "ribbon_group",
    "ribbon_tab",
    "router",
    "separator",
    "sidebar",
    "status_bar",
    "status_zones",
    "toolbar",
    "splitter",
    "source_table",
    "table",
    "tree",
}
_WEB_READY = {"map": '[data-map][aria-busy="false"]', "mesh": '[data-mesh][aria-busy="false"]'}
_DIALOG_KEYS = {"content_dialog", "dialog", "dialog_button", "form_dialog"}
_TOOLBAR_KEYS = {"action", "separator", "toolbar"}
#: a ribbon's bar on Qt, its first tab's menu opened on the web
_RIBBON_KEYS = {"ribbon", "ribbon_group", "ribbon_tab"}
_COMPACT_KEYS = _TOOLBAR_KEYS | {
    "menu",
    "theme_menu",
    "notification_bar",
    "router",
    "status_bar",
    "status_zones",
}
_MENU_LABELS = {
    "Menu": "Messages",
    "FileMenu": "File",
    "LanguageMenu": "Language",
    "ThemeMenu": "Theme",
    "MenuButtonView": "More",
    "Ribbon": "Show",
    "RibbonTab": "Show",
    "RibbonGroup": "Show",
}


def _preview_fit(key: str) -> tuple[str, ...]:
    if key in {"main", "router", "menu", "theme_menu"}:
        # Keep the fixed footer below the content in the captured viewport.
        return ("web",)
    return ("qt", "textual") if key not in _WINDOW_KEYS else ()


def _web_preview_target(key: str) -> str:
    if key in _DIALOG_KEYS:
        return "dialog[open] .modal-box"
    if key in _TOOLBAR_KEYS:
        return '[role="toolbar"]'
    if key in {"notification_bar", "status_bar", "status_zones"}:
        # the zones with the bar that they stay in
        return f'[data-cui="{"status_line" if key == "status_zones" else key}"]'
    if key == "splitter":
        return '[data-cui="card"]'
    if key in {"menu", "theme_menu", "menu_button"} | _RIBBON_KEYS:
        return ""
    return '[data-cui="card"]' if key not in _WINDOW_KEYS else ""


def _web_preview_window(key: str) -> tuple[int, int]:
    if key == "sidebar":
        return (1060, 245)
    if key in {"grid", "splitter"}:
        return (820, 690)
    if key in _COMPACT_KEYS:
        return (550, 230)
    return (550, 690 if key not in _WINDOW_KEYS and key != "menu_button" else 330)


def capture(examples: list[Example], images: Path, *, widgets: bool, backend: str | None) -> None:
    # Qt and Textual first: Playwright's sync API keeps an event loop running, which
    # Textual's own can't run beside
    svgs: dict[Path, str] = {}
    for example in examples:
        if "qt" in example.backends and backend in (None, "qt"):
            path = images / f"{example.name}-qt.png"
            if example.on_display:
                _qt_on_display(example, widgets=widgets)
            else:
                qt_screenshot(example, path)
            print(path.relative_to(ROOT))  # noqa: T201 (the command's output)
        if "textual" in example.backends and backend in (None, "textual"):
            svgs[images / f"{example.name}-textual.png"] = textual_svg(example)
    if backend == "qt":
        return
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        for path, svg in svgs.items():
            svg_to_png(browser, svg, path)
            print(path.relative_to(ROOT))  # noqa: T201 (the command's output)
        for example in examples:
            if "web" in example.backends and backend in (None, "web"):
                path = images / f"{example.name}-web.png"
                web_screenshot(browser, example, path)
                print(path.relative_to(ROOT))  # noqa: T201 (the command's output)
        browser.close()


def configure_offscreen() -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    if os.name == "nt" and os.environ["QT_QPA_PLATFORM"] == "offscreen":
        # Windows' offscreen Qt plugin needs a font directory to render text.
        os.environ.setdefault("QT_QPA_FONTDIR", str(Path(os.environ["SYSTEMROOT"]) / "Fonts"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("names", nargs="*", help="examples or widget classes to capture")
    parser.add_argument("--widgets", action="store_true", help="capture the widget catalog")
    parser.add_argument("--backend", choices=BACKENDS, help="capture only this backend")
    parser.add_argument("--qt-on-display", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    images = IMAGES / "widgets" if args.widgets else IMAGES
    available = _widget_examples() if args.widgets else _examples()
    names = set(args.names)
    if unknown := names.difference(example.name for example in available):
        parser.error(f"unknown names: {', '.join(sorted(unknown))}")
    examples = [example for example in available if not names or example.name in names]
    images.mkdir(parents=True, exist_ok=True)
    if args.qt_on_display:
        (example,) = examples
        qt_screenshot(example, images / f"{example.name}-qt.png")
        return
    configure_offscreen()
    capture(examples, images, widgets=args.widgets, backend=args.backend)


if __name__ == "__main__":
    main()
