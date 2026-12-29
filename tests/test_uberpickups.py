"""CSV loading into a shared database, failures, and the queries of the pickups example."""

from __future__ import annotations

import gzip
import threading
from contextlib import closing
from html.parser import HTMLParser
from typing import TYPE_CHECKING, Any, TypeVar, cast

import pytest
from typing_extensions import override

import composeui as cui
from composeui.core.application import ModelApplication
from composeui.core.jobs import Job, JobCanceledError
from composeui.core.model import RefusedError
from composeui.core.registry import RendererType
from composeui.core.reload import load_reloaded_state, save_reloaded_state
from composeui.core.renderer import RendererContainer
from composeui.core.sqlitemodel import DatabaseModel, SqliteDatabase, per_session, table
from examples import uberpickups

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from pytestqt.qtbot import QtBot

    from composeui.core.view import View
    from composeui.qtcore.qtrenderer import QtWidgetRenderer
    from composeui.webcore.webrenderer import WebRenderer


App = ModelApplication[uberpickups.UberPickupsMainView, uberpickups.UberPickupsModel]
#: the hexagons of the CSV's pickups
_FIRST = uberpickups.GRID.cell(40.7, -73.9)
_SECOND = uberpickups.GRID.cell(40.8, -73.8)
_CSV = (
    "Date/Time,Lat,Lon,Base\n"
    "9/1/2014 11:01:00,40.7,-73.9,B02512\n"
    "9/1/2014 13:05:00,40.8,-73.8,B02512\n"
)


@pytest.fixture(autouse=True)
def _new_pickups() -> Iterator[None]:
    """Have each test's sessions read their own CSV: the process shares its rows."""
    yield
    with closing(uberpickups.UberPickupsModel()) as model:
        model.pickups.forget()


class _VisibilityParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids: set[str] = set()
        self.hidden_ids: set[str] = set()

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        element_id = attributes.get("id")
        if element_id is not None:
            self.ids.add(element_id)
            if "hidden" in attributes:
                self.hidden_ids.add(element_id)


def _app() -> App:
    return App(
        build_main_view=uberpickups.UberPickupsMainView,
        build_model=uberpickups.UberPickupsModel,
        setup_model=uberpickups.UberPickupsMainView.connect_model,
    )


@pytest.fixture
def app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[App]:
    path = tmp_path / "pickups.csv.gz"
    path.write_bytes(gzip.compress(_CSV.encode()))
    monkeypatch.setattr(uberpickups, "DATA_URL", path.as_uri())
    app = _app()
    yield app
    app.main_view.jobs.wait()
    app.model.close()


def test_pickups_load_progress_table_and_hourly_chart(app: App) -> None:
    app.main_view.jobs.wait()
    page = app.main_view
    assert not page.status.is_visible
    assert page.status.text == "Read 2 rows from CSV"
    assert page.pickups_chart.series[0].y == [*([0] * 11), 1, 0, 1, *([0] * 10)]
    # the slider's hour: its rows, its place on the chart, and its points
    assert page.table.source is not None
    assert page.table.source.count() == 1
    assert [line.value for line in page.pickups_chart.reference_lines] == [11]
    assert _counts(page) == {_FIRST: 1}
    assert page.pickups_map.areas[0].text == "Pickups: 1"
    assert page.pickups_chart.is_visible
    assert page.pickups_map.is_visible


def test_an_opened_study_shows_the_pickups_of_its_hour(app: App, tmp_path: Path) -> None:
    app.main_view.jobs.wait()
    app.main_view.filters.hour.value = 13
    app.main_view.filters.show_raw_data.is_checked = True
    path = tmp_path / "afternoon.uber"
    cui.save_study(app.main_view, app.model, path)
    reopened = _app()
    try:
        cui.open_study(reopened.main_view, reopened.model, path)
        reopened.main_view.jobs.wait()

        page = reopened.main_view
        assert page.filters.hour.value == 13
        assert page.filters.show_raw_data.is_checked
        # the study holds no row: the session reads those of 13:00 from the shared database
        assert _counts(page) == {_SECOND: 1}
        assert [line.value for line in page.pickups_chart.reference_lines] == [13]
    finally:
        reopened.model.close()


def test_an_hour_whose_hexagons_can_t_be_read_says_why_over_an_empty_map(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = app.main_view
    page.jobs.wait()
    read_pickups = uberpickups.PickupCellsTable.pickups_at

    def pickups_at(table: uberpickups.PickupCellsTable, at_hour: int) -> dict[int, int]:
        if at_hour == 12:
            msg = "the database is locked"
            raise RefusedError(msg)
        return read_pickups(table, at_hour)

    monkeypatch.setattr(uberpickups.PickupCellsTable, "pickups_at", pickups_at)
    page.filters.hour.value = 12
    page.jobs.wait()
    assert page.map_status.is_visible
    assert page.map_status.text == "Failed to read the hexagons: the database is locked"
    assert page.pickups_map.areas == []  # not the hexagons of 11:00

    page.filters.hour.value = 13
    page.jobs.wait()
    assert not page.map_status.is_visible
    assert _counts(page) == {_SECOND: 1}


def _counts(page: uberpickups.UberPickupsMainView) -> dict[object, float | None]:
    """Get the pickups in each hexagon of the map."""
    return {area.key: area.value for area in page.pickups_map.areas}


WidgetT = TypeVar("WidgetT")


def _qt_object(renderer: object, widget_type: type[WidgetT]) -> WidgetT:
    """Get the Qt widget of `renderer`, checked to be a `widget_type`."""
    renderer_type: type[QtWidgetRenderer[Any, Any]] = pytest.importorskip(
        "composeui.qtcore.qtrenderer"
    ).QtWidgetRenderer
    assert isinstance(renderer, renderer_type)
    widget = cast("QtWidgetRenderer[Any, Any]", renderer).qt_object
    assert isinstance(widget, widget_type)
    return widget


def _qt_field(row: View, widget_type: type[WidgetT]) -> WidgetT:
    """Get the Qt widget of the form row `row`'s field, checked to be a `widget_type`."""
    assert isinstance(row.renderer, RendererContainer)
    return _qt_object(row.renderer.get_renderer("field"), widget_type)


def _select_hour(
    qtbot: QtBot,
    view: uberpickups.UberPickupsMainView,
    hour: int,
    expected: dict[object, float | None],
) -> None:
    qt_widgets = pytest.importorskip("qtpy.QtWidgets")
    slider = _qt_field(view.filters.hour, qt_widgets.QSlider)
    slider.setValue(hour)
    # the hour's hexagons come from a job
    assert view.hexagons.is_running
    qtbot.waitUntil(lambda: not view.hexagons.is_running)
    assert _counts(view) == expected
    # the chart keeps every hour's pickups, and marks the hour picked
    assert view.pickups_chart.series[0].y == [*([0] * 11), 1, 0, 1, *([0] * 10)]
    assert [line.value for line in view.pickups_chart.reference_lines] == [hour]
    # each pickup of the test's CSV has its hexagon
    assert view.table.source is not None
    assert view.table.source.count() == len(expected)


def test_visibility_follows_loading_and_real_checkbox_clicks(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    qt_widgets = pytest.importorskip("qtpy.QtWidgets")
    path = tmp_path / "pickups.csv.gz"
    path.write_bytes(gzip.compress(_CSV.encode()))
    monkeypatch.setattr(uberpickups, "DATA_URL", path.as_uri())
    app = _app()
    view = app.main_view
    view.pickups_map.background = None
    try:
        # the loader started with the app, before it renders: its outcome still shows
        app.render(RendererType.QT)
        window = _qt_object(view.renderer, qt_widgets.QWidget)
        qtbot.addWidget(window)
        checkbox = _qt_object(view.filters.show_raw_data.renderer, qt_widgets.QCheckBox)
        table, chart, map_widget, status = (
            _qt_object(child.renderer, qt_widgets.QWidget)
            for child in (view.table, view.pickups_chart, view.pickups_map, view.status)
        )
        # the filters show in the sidebar, beside the content
        for widget in (checkbox, _qt_field(view.filters.hour, qt_widgets.QSlider)):
            assert window.isAncestorOf(widget)  # a widget never added is "visible" too
            assert widget.isVisibleTo(window)

        def assert_visibility(*, loaded: bool, raw: bool) -> None:
            assert chart.isVisibleTo(window) == loaded
            assert map_widget.isVisibleTo(window) == loaded
            assert status.isVisibleTo(window) == (not loaded)
            assert table.isVisibleTo(window) == raw

        qtbot.waitUntil(lambda: not view.loader.is_running)
        assert_visibility(loaded=True, raw=False)
        # once the rows are read, the map shows the slider's hour
        qtbot.waitUntil(lambda: not view.hexagons.is_running)
        assert _counts(view) == {_FIRST: 1}

        checkbox.click()
        assert_visibility(loaded=True, raw=True)
        _select_hour(qtbot, view, 13, {_SECOND: 1})
        checkbox.click()
        assert_visibility(loaded=True, raw=False)
        assert _counts(view) == {_SECOND: 1}
        _select_hour(qtbot, view, 12, {})
        view.jobs.drop()
        checkbox.click()
        assert_visibility(loaded=False, raw=True)
    finally:
        view.close()  # its window first: a table shown reads the model as it paints
        app.model.close()


def test_a_reload_shows_the_process_s_rows_without_downloading_them_again(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app.main_view.jobs.wait()
    save_reloaded_state(app.main_view, app.model, tmp_path)
    restored = _app()
    try:
        # the rows the process read suffice, though the file is gone
        monkeypatch.setattr(uberpickups, "DATA_URL", (tmp_path / "missing.csv.gz").as_uri())
        load_reloaded_state(restored.main_view, restored.model, tmp_path)
        restored.main_view.jobs.wait()
        page = restored.main_view
        assert page.table.source is not None
        assert page.table.source.count() == 1  # the pickups at 11:00
        assert page.pickups_chart.series[0].y == app.main_view.pickups_chart.series[0].y
        assert page.pickups_chart.is_visible
        assert not page.status.is_visible
    finally:
        restored.model.close()


def test_on_the_web_the_rows_read_after_the_page_shows_the_chart_and_the_map(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    web = pytest.importorskip("composeui.webcore.webapplication")
    renderer_type: type[WebRenderer[Any]] = pytest.importorskip(
        "composeui.webcore.webrenderer"
    ).WebRenderer
    testclient = pytest.importorskip("starlette.testclient")
    path = tmp_path / "pickups.csv.gz"
    path.write_bytes(gzip.compress(_CSV.encode()))
    monkeypatch.setattr(uberpickups, "DATA_URL", path.as_uri())
    views: list[uberpickups.UberPickupsMainView] = []

    def build_view() -> uberpickups.UberPickupsMainView:
        view = uberpickups.UberPickupsMainView()
        views.append(view)
        return view

    # the download outlasts the initial page render
    rendered = threading.Event()
    load_pickups = uberpickups.UberPickupsModel.load_pickups

    def load_once_rendered(
        model: uberpickups.UberPickupsModel, job: Job[list[int], int]
    ) -> list[int]:
        assert rendered.wait(10)
        return load_pickups(model, job)

    monkeypatch.setattr(uberpickups.UberPickupsModel, "load_pickups", load_once_rendered)
    app = web.WebModelApplication(
        build_main_view=build_view,
        build_model=uberpickups.UberPickupsModel,
        setup_model=uberpickups.UberPickupsMainView.connect_model,
    )
    done = threading.Event()
    with testclient.TestClient(app.create_starlette_app(), base_url="http://127.0.0.1") as client:
        client.get("/")
        rendered.set()
        view = views[-1]

        def finished() -> None:
            if not view.loader.is_running:
                done.set()

        view.loader.changed.connect(finished, now=True)
        assert done.wait(10)
        response = client.get("/_composeui/jobs")
        visibility = _VisibilityParser()
        visibility.feed(response.text)

        def widget_id_of(renderer: object) -> str:
            assert isinstance(renderer, renderer_type)
            return cast("WebRenderer[Any]", renderer).widget_id

        def widget_id(child: View) -> str:
            return widget_id_of(child.renderer)

        for child in (view.pickups_chart, view.pickups_map):
            assert widget_id(child) in visibility.ids
            assert widget_id(child) not in visibility.hidden_ids
        assert widget_id(view.status) in visibility.hidden_ids
        page = _VisibilityParser()
        page.feed(client.get("/").text)
        # the filters in the sidebar: the check box, and the slider's field, not only its label
        hour = view.filters.hour.renderer
        assert isinstance(hour, RendererContainer)
        for renderer in (view.filters.show_raw_data.renderer, hour.get_renderer("field")):
            assert widget_id_of(renderer) in page.ids
        assert view.loader.error is None


@pytest.mark.parametrize(
    "row",
    ["invalid-date,40.7,-73.9,B", "9/1/2014 0:01:00,invalid-lat,-73.9,B"],
)
def test_invalid_csv_is_shown_as_a_loading_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, row: str
) -> None:
    path = tmp_path / "invalid.csv.gz"
    path.write_bytes(gzip.compress(f"{_CSV}{row}\n".encode()))
    monkeypatch.setattr(uberpickups, "DATA_URL", path.as_uri())
    app = _app()
    try:
        app.main_view.jobs.wait()
        page = app.main_view
        assert page.status.is_visible
        assert page.status.text.startswith("Failed to read the CSV:")
        assert not page.pickups_chart.is_visible
        assert not page.pickups_map.is_visible
        with pytest.raises(RuntimeError, match="isn't filled yet"):  # no half of the rows kept
            app.model.pickups.uber_data.pickups_by_hour()
    finally:
        app.model.close()


def test_a_canceled_load_keeps_no_row_and_the_next_one_reads_them_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # two batches of rows: the waiting job holds the progress lock until it has canceled
    # the fill, which reports its first batch only then, and stops before the second
    large = tmp_path / "large.csv.gz"
    row = _CSV.splitlines(keepends=True)[1]
    large.write_bytes(gzip.compress((_CSV + row * 100_000).encode()))
    monkeypatch.setattr(uberpickups, "DATA_URL", large.as_uri())
    with closing(uberpickups.UberPickupsModel()) as model:
        # canceled before it waits, as New and Open cancel a session's loader
        canceled: Job[list[int], int] = Job(lambda _job, callback: callback())
        canceled.cancel()
        with pytest.raises(JobCanceledError):
            model.load_pickups(canceled)

        path = tmp_path / "pickups.csv.gz"
        path.write_bytes(gzip.compress(_CSV.encode()))
        monkeypatch.setattr(uberpickups, "DATA_URL", path.as_uri())
        job: Job[list[int], int] = Job(lambda _job, callback: callback())
        assert model.load_pickups(job) == [*([0] * 11), 1, 0, 1, *([0] * 10)]


class _Rows(SqliteDatabase):
    uber_data = table(uberpickups.UberPickupsTable)
    pickup_cells = table(uberpickups.PickupCellsTable)


class _RowsModel(DatabaseModel):
    """The example's table in a database of the test's own, which it writes."""

    study = per_session(_Rows)


def test_hourly_counts_ignore_rows_without_a_valid_hour() -> None:
    with closing(_RowsModel()) as model:
        with model.study.uber_data.connection() as db:
            db.execute("INSERT INTO uber_data VALUES ('not a timestamp', 0, 0, 'B')")
        assert model.study.uber_data.pickups_by_hour() == [0] * 24


def test_the_hexagons_of_an_hour_hold_each_of_its_pickups_on_the_map() -> None:
    with closing(_RowsModel()) as model:
        with model.study.uber_data.connection() as db:
            db.executemany(
                "INSERT INTO uber_data VALUES (?, ?, ?, ?)",
                [
                    ("2014-09-01 00:01:00", 90, 0, "B"),
                    ("not a date", 40.7, -73.9, "B"),
                    # several batches of rows
                    *(("2014-09-01 00:01:00", 40.7, -73.9, "B") for _ in range(60_000)),
                    *(("2014-09-02 00:59:00", 40.8, -73.8, "B") for _ in range(60_000)),
                    ("2014-09-01 23:01:00", 40.7, -73.9, "B"),
                ],
            )
        cells = model.study.pickup_cells
        cells.count_pickups()
        assert cells.pickups_at(0) == {_FIRST: 60_000, _SECOND: 60_000}
        assert cells.pickups_at(23) == {_FIRST: 1}
        assert cells.pickups_at(1) == {}


def test_the_queries_of_an_hour_read_only_its_rows() -> None:
    other_hour = 5000
    with closing(_RowsModel()) as model:
        with model.study.uber_data.connection() as db:
            db.executemany(
                "INSERT INTO uber_data VALUES (?, ?, ?, ?)",
                [
                    *(("2014-09-01 05:01:00", 40.7, -73.9, "B") for _ in range(other_hour)),
                    ("2014-09-01 11:01:00", 40.8, -73.8, "B"),
                ],
            )
        # SQLite's steps, not time: a query that reads each row takes several per row
        steps_per_call = 100
        calls = 0

        def count() -> int:
            nonlocal calls
            calls += 1
            return 0

        with model.study.uber_data.connection() as db:
            db.set_progress_handler(count, steps_per_call)
        with model.study.uber_data.reading() as reader:
            reader.set_progress_handler(count, steps_per_call)
        source = model.study.uber_data.source_at(11)
        assert source.count() == 1
        assert list(source.ordered_ids(None, "", {})) == [other_hour + 1]
        assert calls * steps_per_call < other_hour
