"""The data explorer example: a user's file uploaded, read, filtered and exported."""

from __future__ import annotations

import argparse
import subprocess
import sys
import threading
import time
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from typing_extensions import override

pytest.importorskip("polars")
pytest.importorskip("starlette")
import polars as pl
from starlette.testclient import TestClient

from composeui.core.application import Application
from composeui.core.dashboard import read_frame
from composeui.core.view import UploadedFile
from composeui.webcore.webapplication import WebApplication
from composeui.webcore.webrenderer import WebRenderer
from examples import dataexplorer
from examples.dataexplorer import DataExplorerMainView, size_text

if TYPE_CHECKING:
    from typing import BinaryIO

_CSV = "base,count\nB02512,1\nB02764,2\nB02764,3\n"

_CONCURRENT_READS = """
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from composeui.core.view import UploadedFile
from examples.dataexplorer import read_table

file = UploadedFile.of_path(Path(sys.argv[1]))
first_engine, second_engine = sys.argv[2:]
first_ready = threading.Event()
release = threading.Event()

def hold_first_import(frame, event, _arg):
    if event == "call" and frame.f_globals.get("__name__") == first_engine:
        first_ready.set()
        assert release.wait(30)

def read_first():
    try:
        return read_table(None, file, first_engine)
    finally:
        first_ready.set()
        assert release.wait(30)

threading.settrace(hold_first_import)
with ThreadPoolExecutor(max_workers=1) as pool:
    first = pool.submit(read_first)
    try:
        assert first_ready.wait(30)
        # A lazy import is paused with its module present in sys.modules.
        second = read_table(None, file, second_engine)
    finally:
        release.set()
    assert len(second.frame) == len(first.result().frame) == 3
"""


@pytest.mark.parametrize(("first", "second"), [("pandas", "polars"), ("polars", "pandas")])
def test_the_first_reads_can_use_different_engines_at_once(
    tmp_path: Path, first: str, second: str
) -> None:
    path = tmp_path / "readings.csv"
    path.write_text(_CSV, encoding="utf-8")
    # A fresh process ensures that earlier tests have not already imported either engine.
    result = subprocess.run(  # noqa: S603 (fixed Python executable and the test's own code)
        [sys.executable, "-c", _CONCURRENT_READS, str(path), first, second],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr


@pytest.fixture
def main_view() -> DataExplorerMainView:
    return Application(build_main_view=DataExplorerMainView).main_view


def _give(main_view: DataExplorerMainView, path: Path) -> None:
    main_view.upload.take_file(UploadedFile.of_path(path))
    main_view.jobs.wait()


def test_a_csv_or_parquet_file_shows_its_rows_and_its_summary(
    main_view: DataExplorerMainView, tmp_path: Path
) -> None:
    assert main_view.status.text == "Choose a CSV or Parquet file to explore."
    assert not main_view.table.is_visible
    csv = tmp_path / "pickups.csv"
    csv.write_text(_CSV, encoding="utf-8")

    _give(main_view, csv)

    assert main_view.table.is_visible
    assert main_view.table.row_count == 3
    assert main_view.summary.rows.value == "3"
    assert main_view.summary.columns.value == "2"
    assert main_view.table.export_filename == "pickups-filtered.csv"

    parquet = tmp_path / "more.parquet"
    pl.DataFrame({"name": ["a", "b"], "x": [1, 2], "y": [3, 4]}).write_parquet(parquet)
    _give(main_view, parquet)

    assert main_view.table.row_count == 2
    assert main_view.summary.columns.value == "3"

    text = tmp_path / "labels.csv"
    text.write_text("label\nOne\nTwo\n", encoding="utf-8")
    _give(main_view, text)

    assert main_view.table.row_count == 2
    assert not main_view.results.distribution.column.is_visible
    assert not main_view.results.distribution.chart.is_visible
    assert not main_view.results.correlations.chart.is_visible


@pytest.mark.parametrize("engine", ["polars", "pandas"])
def test_header_names_are_literal_in_the_profile_and_export(
    main_view: DataExplorerMainView, tmp_path: Path, engine: str
) -> None:
    main_view.apply_arguments(argparse.Namespace(engine=engine, sample=False))
    path = tmp_path / "measurements.csv"
    headers = "__composeui_id,__composeui_cell_id,*,^wind$,wind,column_0"
    path.write_text(f"{headers}\n20,21,22,23,24,25\n10,11,12,13,14,15\n", encoding="utf-8")

    _give(main_view, path)

    assert main_view.table.is_visible
    assert main_view.table.headers == headers.split(",")
    assert [row[3] for row in main_view.results.profile.table.rows] == [
        "10",
        "11",
        "12",
        "13",
        "14",
        "15",
    ]
    assert main_view.results.correlations.chart.grid.columns == tuple(headers.split(","))
    assert main_view.results.distribution.chart.series[0].name == "__composeui_id"
    main_view.table.sort_by(main_view.table.column_names[0])
    assert "".join(main_view.table.csv_chunks()).splitlines() == [
        headers,
        "10,11,12,13,14,15",
        "20,21,22,23,24,25",
    ]


@pytest.mark.parametrize("engine", ["polars", "pandas"])
def test_parquet_decimals_keep_their_numeric_profile(
    main_view: DataExplorerMainView, tmp_path: Path, engine: str
) -> None:
    main_view.apply_arguments(argparse.Namespace(engine=engine, sample=False))
    path = tmp_path / "decimals.parquet"
    pl.DataFrame({"Reading": [Decimal("1.25"), Decimal("2.74"), None]}).write_parquet(path)

    _give(main_view, path)

    (profile,) = main_view.results.profile.table.rows
    assert profile[1].startswith("Decimal")
    assert profile[2:] == ["1", "1.25", "2.74", "1.995"]
    (histogram,) = main_view.results.distribution.chart.series
    assert sum(histogram.y) == 2


@pytest.mark.parametrize("engine", ["polars", "pandas"])
def test_numeric_profiles_ignore_missing_values_and_the_histogram_follows_the_column(
    main_view: DataExplorerMainView, tmp_path: Path, engine: str
) -> None:
    main_view.apply_arguments(argparse.Namespace(engine=engine, sample=False))
    path = tmp_path / "measurements.csv"
    path.write_text("wind,power,turbine\n1,30,A\n2,20,B\n3,,B\n,10,A\n", encoding="utf-8")

    _give(main_view, path)

    profile = main_view.results.profile.table.rows
    assert [(row[0], row[2:]) for row in profile] == [
        ("wind", ["1", "1", "3", "2"]),
        ("power", ["1", "10", "30", "20"]),
        ("turbine", ["0", "—", "—", "—"]),
    ]
    assert profile[2][1] == "String"
    assert set(main_view.table.column_colors) == {"wind", "power"}
    grid = main_view.results.correlations.chart.grid
    assert grid.columns == grid.rows == ("wind", "power")
    assert grid.values[0][1] == pytest.approx(-1)

    distribution = main_view.results.distribution
    (wind,) = distribution.chart.series
    assert wind.name == "wind"
    assert sum(wind.y) == 3

    distribution.column.value = "power"
    distribution.column.value_changed.emit("power")
    main_view.jobs.wait()
    (power,) = distribution.chart.series
    assert power.name == "power"
    assert sum(power.y) == 3
    assert power.x[0] == 10


def test_the_bundled_sample_opens_without_an_upload(main_view: DataExplorerMainView) -> None:
    parser = argparse.ArgumentParser()
    main_view.add_arguments(parser)
    main_view.apply_arguments(parser.parse_args(["--sample"]))
    main_view.jobs.wait()

    assert main_view.table.row_count > 1000
    numeric = main_view.results.distribution.column.values.values()
    assert {"Wind speed (m/s)", "Power (kW)"}.issubset(numeric)
    assert main_view.table.export_filename == "kelmarsh-sample-filtered.csv"


def test_the_sample_download_is_cached_for_a_standalone_copy(
    main_view: DataExplorerMainView, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundled = dataexplorer.SAMPLE
    downloads = []

    def download(url: str, *, timeout: int) -> BinaryIO:
        assert timeout > 0
        downloads.append(url)
        return bundled.open("rb")

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(dataexplorer, "SAMPLE", tmp_path / "standalone" / bundled.name)
    monkeypatch.setattr(dataexplorer, "urlopen", download)
    main_view.apply_arguments(argparse.Namespace(engine="pandas", sample=False))

    for _ in range(2):
        main_view.sample.clicked.emit()
        main_view.jobs.wait()
        assert main_view.table.row_count == 12_096
    assert len(downloads) == 1


def test_a_numeric_column_with_no_finite_values_has_no_histogram(
    main_view: DataExplorerMainView, tmp_path: Path
) -> None:
    path = tmp_path / "missing.parquet"
    pl.DataFrame({"Reading": [float("nan"), float("inf"), None]}).write_parquet(path)

    _give(main_view, path)

    assert main_view.table.row_count == 3
    assert main_view.results.profile.table.rows == [["Reading", "Float64", "2", "—", "—", "—"]]
    distribution = main_view.results.distribution
    assert not distribution.chart.is_visible
    assert distribution.note.text == "No finite numeric values to plot."


def test_a_histogram_error_keeps_the_rows_available(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail_plot(*_args: Any) -> None:
        msg = "Histogram unavailable"
        raise ValueError(msg)

    monkeypatch.setattr(dataexplorer, "histogram", fail_plot)
    main_view = Application(build_main_view=DataExplorerMainView).main_view
    path = tmp_path / "readings.csv"
    path.write_text(_CSV, encoding="utf-8")

    _give(main_view, path)

    assert main_view.table.row_count == 3
    assert "Histogram unavailable" in main_view.results.distribution.note.text


def test_the_summary_and_the_export_keep_to_the_rows_shown_during_a_new_read(
    main_view: DataExplorerMainView, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = tmp_path / "first.csv"
    first.write_text(_CSV, encoding="utf-8")
    _give(main_view, first)
    size = main_view.summary.size.value
    second = tmp_path / "second.csv"
    second.write_text("x\n" + "1\n" * 5000, encoding="utf-8")
    entered = threading.Event()
    release = threading.Event()

    def wait_then_read(path: Path, *, backend: Any) -> Any:
        entered.set()
        assert release.wait(30)
        return read_frame(path, backend=backend)

    monkeypatch.setattr(dataexplorer, "read_frame", wait_then_read)
    main_view.upload.take_file(UploadedFile.of_path(second))

    try:
        assert entered.wait(30)
        assert main_view.table.export_filename == "first-filtered.csv"
        assert main_view.summary.size.value == size
    finally:
        release.set()
        main_view.jobs.wait()
    assert main_view.table.export_filename == "second-filtered.csv"
    assert main_view.summary.rows.value == "5,000"
    (constant,) = main_view.results.distribution.chart.series
    assert constant.x[0] < 1 < constant.ends[0]
    assert constant.y == [5000]


@pytest.mark.parametrize(
    ("size", "text"), [(2048, "2.0 KiB"), (3 * 1024**2, "3.0 MiB")], ids=["small", "large"]
)
def test_a_file_s_size_reads_in_a_unit_that_fits_it(size: int, text: str) -> None:
    assert size_text(size) == text


def test_a_file_that_can_t_be_read_says_why_and_shows_no_old_rows(
    main_view: DataExplorerMainView, tmp_path: Path
) -> None:
    good = tmp_path / "good.csv"
    good.write_text(_CSV, encoding="utf-8")
    _give(main_view, good)
    bad = tmp_path / "bad.parquet"
    bad.write_text("not parquet", encoding="utf-8")

    _give(main_view, bad)

    assert main_view.status.text.startswith("Can't read the file: ")
    assert not main_view.table.is_visible
    assert not main_view.summary.is_visible


def test_a_user_uploads_a_dataset_filters_it_and_exports_the_rows_shown() -> None:
    views: list[DataExplorerMainView] = []

    class ExplorerApp(WebApplication[DataExplorerMainView]):
        @override
        def setup_session(self, main_view: DataExplorerMainView) -> None:
            views.append(main_view)

    app = ExplorerApp(build_main_view=DataExplorerMainView)
    dataset = b"base,count,vehicles\n" + b"B02512,1,1\nB02764,2,2\n" * 12_000
    with TestClient(
        app.create_starlette_app(), headers={"Sec-Fetch-Site": "same-origin"}
    ) as client:
        client.get("/")
        (main_view,) = views
        assert isinstance(main_view.upload.renderer, WebRenderer)
        response = client.post(
            f"/_composeui/widget/{main_view.upload.renderer.widget_id}/file",
            files={"file": ("pickups.csv", dataset, "text/csv")},
        )
        assert "pickups.csv" in response.text
        for _ in range(600):  # the page's poller: it brings the job's result to the views
            client.get("/_composeui/jobs")
            if main_view.table.row_count > 0:
                break
            time.sleep(0.05)
        assert main_view.table.row_count == 24_000
        assert "20,000 of 24,000 rows" in main_view.results.correlations.note.text

        assert isinstance(main_view.table.renderer, WebRenderer)
        table_id = main_view.table.renderer.widget_id
        client.post(f"/_composeui/widget/{table_id}", data={"event": "search", "search": "B02764"})
        assert main_view.table.row_count == 12_000

        response = client.get(f"/_composeui/widget/{table_id}/csv")
        assert "pickups-filtered.csv" in response.headers["content-disposition"]
        exported = response.text.splitlines()
        assert exported[:2] == ["base,count,vehicles", "B02764,2,2"]
        assert len(exported) == 12_001
