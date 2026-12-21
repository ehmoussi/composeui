"""The data explorer example: a user's file or the catalogue read, profiled, filtered, exported."""

from __future__ import annotations

import argparse
import math
import shutil
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from typing_extensions import override

pytest.importorskip("polars")
pytest.importorskip("starlette")
import polars as pl
from starlette.testclient import TestClient

from composeui.core.application import Application
from composeui.core.colorscale import ColorScale
from composeui.core.dashboard import read_frame
from composeui.core.view import HistogramSeries, UploadedFile
from composeui.webcore.webapplication import WebApplication
from composeui.webcore.webrenderer import WebRenderer
from examples import dataexplorer
from examples.dataexplorer import DataExplorerMainView, size_text
from tests.webcore.support import LOCAL_SERVER, _page_tag

_CSV = "base,count\nB02512,1\nB02764,2\nB02764,3\n"
_SAMPLE = Path(dataexplorer.__file__).parent / "earthquakes" / "earthquakes-sample.parquet"


@pytest.fixture
def main_view() -> DataExplorerMainView:
    return Application(build_main_view=DataExplorerMainView).main_view


@pytest.fixture
def quakes(tmp_path: Path) -> Path:
    """Write a file with a missing value, a NaN, an infinity, text, one value, and no number."""
    path = tmp_path / "quakes.parquet"
    pl.DataFrame(
        {
            "place": ["a", "b", None, "d", "e"],
            "depth": [10.0, None, float("nan"), 40.0, 20.0],
            "magnitude": [2.5, 3.0, float("inf"), 5.5, 6.0],
            "flat": [1, 1, 1, 1, 1],
            "empty": pl.Series([None] * 5, dtype=pl.Float64),
        }
    ).write_parquet(path)
    return path


def _give(main_view: DataExplorerMainView, path: Path) -> None:
    main_view.upload.take_file(UploadedFile.of_path(path))
    main_view.jobs.wait()


def _grid(main_view: DataExplorerMainView) -> list[list[float | None]]:
    """Get the correlations, each NaN as None: a NaN equals no other."""
    values = main_view.results.correlations.chart.grid.values
    return [[None if math.isnan(value) else round(value, 6) for value in row] for row in values]


def test_a_file_shows_a_summary_of_each_column_its_correlations_and_its_rows(
    main_view: DataExplorerMainView, quakes: Path
) -> None:
    assert main_view.status.text == (
        "Choose a CSV or Parquet file, or open the earthquake catalogue."
    )
    assert not main_view.results.is_visible

    _give(main_view, quakes)

    assert main_view.results.is_visible
    assert (main_view.metrics.rows.value, main_view.metrics.columns.value) == ("5", "5")
    # a NaN or an infinity counts as missing; a column of text has no numbers
    assert main_view.results.summary.table.rows == [
        ["place", "String", "1", "—", "—", "—"],
        ["depth", "Float64", "2", "10", "40", "23.3333"],
        ["magnitude", "Float64", "1", "2.5", "6", "4.25"],
        ["flat", "Int64", "0", "1", "1", "1"],
        ["empty", "Float64", "5", "—", "—", "—"],  # no number: no histogram nor correlation
    ]
    grid = main_view.results.correlations.chart.grid
    assert grid.columns == ("depth", "magnitude", "flat")
    # on the rows where both are finite; none for a column of one value
    assert _grid(main_view) == [
        [1.0, 0.662849, None],
        [0.662849, 1.0, None],
        [None, None, None],
    ]
    rows = main_view.results.rows.table
    assert rows.row_count == 5
    assert rows.column_colors == {  # one value has no scale
        "depth": ColorScale.sequential(low=10, high=40),
        "magnitude": ColorScale.sequential(low=2.5, high=6),
    }
    assert rows.export_filename == "quakes-filtered.csv"


def test_the_histogram_counts_the_column_chosen(
    main_view: DataExplorerMainView, quakes: Path
) -> None:
    _give(main_view, quakes)
    distribution = main_view.results.distribution
    assert distribution.column.values == {
        "depth": "depth",
        "magnitude": "magnitude",
        "flat": "flat",
    }
    (series,) = distribution.chart.series
    assert isinstance(series, HistogramSeries)
    assert len(series.y) == 25
    # the finite depths, 10, 20 and 40: the highest in the last bin
    assert (series.y[0], series.y[-1], sum(series.y)) == (1, 1, 3)
    assert (series.x[0], series.ends[-1]) == (10.0, 40.0)

    distribution.column.value = "flat"

    (series,) = distribution.chart.series
    assert isinstance(series, HistogramSeries)
    assert distribution.chart.x.title == "flat"
    assert sum(series.y) == 5  # one value: bins around it
    assert (series.x[0], series.ends[-1]) == (0.0, 2.0)


def test_the_histogram_counts_the_highest_value_that_its_edges_round_below(
    main_view: DataExplorerMainView, tmp_path: Path
) -> None:
    path = tmp_path / "ratios.parquet"
    pl.DataFrame({"ratio": [0.1, 0.8]}).write_parquet(path)  # 0.1 + 0.7 is 0.7999999999999999

    _give(main_view, path)

    (series,) = main_view.results.distribution.chart.series
    assert sum(series.y) == 2


@pytest.mark.parametrize(
    "value", [2**60, -(2**60), -4], ids=["large", "large-negative", "negative"]
)
def test_a_column_of_one_value_has_bins_around_it(
    main_view: DataExplorerMainView, tmp_path: Path, value: int
) -> None:
    path = tmp_path / "ids.parquet"
    pl.DataFrame({"id": [value] * 3}).write_parquet(path)  # 2**60 - 0.5 is 2**60 in floats

    _give(main_view, path)

    (series,) = main_view.results.distribution.chart.series
    assert sum(series.y) == 3


def test_the_correlations_take_the_first_20_numeric_columns(
    main_view: DataExplorerMainView, tmp_path: Path
) -> None:
    path = tmp_path / "wide.parquet"
    pl.DataFrame({f"x{index}": [1.0, 2.0, index] for index in range(21)}).write_parquet(path)

    _give(main_view, path)

    assert main_view.results.correlations.chart.grid.columns == tuple(f"x{i}" for i in range(20))


def test_pandas_reads_a_file_as_polars_does(main_view: DataExplorerMainView, quakes: Path) -> None:
    pd = pytest.importorskip("pandas")
    pytest.importorskip("pyarrow")
    with_pandas = Application(build_main_view=DataExplorerMainView).main_view
    parser = argparse.ArgumentParser()
    DataExplorerMainView.add_arguments(parser)
    with_pandas.apply_arguments(parser.parse_args(["--engine", "pandas"]))

    _give(main_view, quakes)
    _give(with_pandas, quakes)

    assert with_pandas.loader.result is not None
    assert isinstance(with_pandas.loader.result.frame.to_native(), pd.DataFrame)
    assert with_pandas.results.summary.table.rows == main_view.results.summary.table.rows
    assert _grid(with_pandas) == _grid(main_view)
    assert (
        with_pandas.results.distribution.chart.series == main_view.results.distribution.chart.series
    )
    rows, with_pandas_rows = main_view.results.rows.table, with_pandas.results.rows.table
    assert with_pandas_rows.column_colors == rows.column_colors


def test_the_catalogue_downloads_once_then_opens(
    main_view: DataExplorerMainView, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    catalogue = tmp_path / "earthquakes-catalogue.parquet"
    monkeypatch.setattr(dataexplorer, "CATALOGUE", catalogue)
    downloads: list[Path] = []

    def download(_url: str, path: Path) -> None:
        downloads.append(path)
        shutil.copyfile(_SAMPLE, path)

    monkeypatch.setattr(dataexplorer, "urlretrieve", download)
    first = tmp_path / "first.csv"
    first.write_text(_CSV, encoding="utf-8")
    _give(main_view, first)

    main_view.catalogue.clicked.emit()
    main_view.jobs.wait()

    assert main_view.upload.files == ()  # the catalogue replaced the user's file
    assert main_view.metrics.rows.value == f"{pl.read_parquet(_SAMPLE).height:,}"
    assert main_view.results.rows.table.export_filename == "earthquakes-catalogue-filtered.csv"
    assert sorted(path.name for path in tmp_path.iterdir()) == [
        "earthquakes-catalogue.parquet",
        "first.csv",
    ]

    main_view.catalogue.clicked.emit()
    main_view.jobs.wait()

    assert len(downloads) == 1


class _WatchedLock:
    """A lock that counts the threads that ask for it, for a test to see one wait."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.asked = threading.Semaphore(0)

    def __enter__(self) -> None:
        self.asked.release()
        self.lock.acquire()

    def __exit__(self, *_: object) -> None:
        self.lock.release()


def test_two_sessions_that_open_the_catalogue_at_once_download_it_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(dataexplorer, "CATALOGUE", tmp_path / "earthquakes-catalogue.parquet")
    lock = _WatchedLock()
    monkeypatch.setattr(dataexplorer, "_DOWNLOAD", lock)
    downloading, release = threading.Event(), threading.Event()
    downloads: list[Path] = []

    def download(_url: str, path: Path) -> None:
        downloads.append(path)
        downloading.set()
        assert release.wait(30)
        shutil.copyfile(_SAMPLE, path)

    monkeypatch.setattr(dataexplorer, "urlretrieve", download)
    first, second = (Application(build_main_view=DataExplorerMainView).main_view for _ in "ab")
    try:
        first.catalogue.clicked.emit()
        assert downloading.wait(30)
        second.catalogue.clicked.emit()
        # both asked: the second waits while the first downloads
        assert lock.asked.acquire(timeout=30)
        assert lock.asked.acquire(timeout=30)
    finally:
        release.set()
        first.jobs.wait()
        second.jobs.wait()

    assert len(downloads) == 1
    assert first.metrics.rows.value == second.metrics.rows.value != ""


def test_a_failed_download_leaves_no_catalogue_and_the_next_click_downloads_again(
    main_view: DataExplorerMainView, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    catalogue = tmp_path / "earthquakes-catalogue.parquet"
    monkeypatch.setattr(dataexplorer, "CATALOGUE", catalogue)

    def fail(_url: str, path: Path) -> None:
        path.write_bytes(b"PAR1 cut")
        msg = "network down"
        raise OSError(msg)

    monkeypatch.setattr(dataexplorer, "urlretrieve", fail)
    main_view.catalogue.clicked.emit()
    main_view.jobs.wait()

    assert main_view.status.text == "Can't read the file: network down"
    assert not catalogue.is_file()

    monkeypatch.setattr(
        dataexplorer, "urlretrieve", lambda _url, path: shutil.copyfile(_SAMPLE, path)
    )
    main_view.catalogue.clicked.emit()
    main_view.jobs.wait()

    assert main_view.results.is_visible


def test_the_tabs_keep_to_the_rows_shown_during_a_new_read(
    main_view: DataExplorerMainView, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = tmp_path / "first.csv"
    first.write_text(_CSV, encoding="utf-8")
    _give(main_view, first)
    assert main_view.metrics.size.value == "0.0 KiB"  # its 46 bytes
    second, third = tmp_path / "second.csv", tmp_path / "third.csv"
    second.write_text("x\n" + "1\n" * 5000, encoding="utf-8")
    third.write_text("x\n" + "1\n" * 7, encoding="utf-8")
    reading, release, ended = threading.Event(), threading.Event(), threading.Event()
    summarized: list[int] = []

    def wait_then_read(path: Path, *, backend: Any) -> Any:
        if path == second:
            reading.set()
        assert release.wait(30)
        return read_frame(path, backend=backend)

    def summarize(frame: Any) -> Any:
        summarized.append(len(frame))
        return real_summarize(frame)

    real_summarize = dataexplorer.summarize
    monkeypatch.setattr(dataexplorer, "read_frame", wait_then_read)
    monkeypatch.setattr(dataexplorer, "summarize", summarize)
    try:
        main_view.upload.take_file(UploadedFile.of_path(second))
        assert reading.wait(30)  # the second file's read has started

        assert main_view.status.text == "Reading the file..."
        assert main_view.results.rows.table.export_filename == "first-filtered.csv"
        assert main_view.metrics.size.value == "0.0 KiB"

        main_view.upload.take_file(UploadedFile.of_path(third))  # while the second is read
    finally:
        release.set()
        main_view.jobs.wait()
        main_view.jobs.after_workers(ended.set)  # the replaced read's thread too
        assert ended.wait(30)
    assert main_view.results.rows.table.export_filename == "third-filtered.csv"
    assert main_view.metrics.rows.value == "7"
    assert summarized == [7]  # the second file's read stopped once the third replaced it


@pytest.mark.parametrize(
    ("size", "text"), [(2048, "2.0 KiB"), (3 * 1024**2, "3.0 MiB")], ids=["small", "large"]
)
def test_a_file_s_size_reads_in_a_unit_that_fits_it(size: int, text: str) -> None:
    assert size_text(size) == text


def test_a_file_that_can_t_be_read_says_why_and_old_rows_stay_hidden(
    main_view: DataExplorerMainView, tmp_path: Path
) -> None:
    good = tmp_path / "good.csv"
    good.write_text(_CSV, encoding="utf-8")
    _give(main_view, good)
    bad = tmp_path / "bad.parquet"
    bad.write_text("not parquet", encoding="utf-8")

    _give(main_view, bad)

    assert main_view.status.text.startswith("Can't read the file: ")
    assert not main_view.results.is_visible
    assert not main_view.metrics.is_visible

    main_view.upload.take_file(UploadedFile.of_path(good))
    # only `wait` emits the outcome: the file is still read
    assert main_view.status.text == "Reading the file..."
    assert not main_view.results.is_visible
    assert not main_view.metrics.is_visible
    main_view.jobs.wait()
    assert main_view.results.is_visible


def test_a_user_uploads_a_dataset_filters_it_and_exports_the_rows_shown() -> None:
    views: list[DataExplorerMainView] = []

    class ExplorerApp(WebApplication[DataExplorerMainView]):
        @override
        def setup_session(self, main_view: DataExplorerMainView) -> None:
            views.append(main_view)

    app = ExplorerApp(build_main_view=DataExplorerMainView)
    dataset = b"base,count\n" + b"B02512,1\nB02764,2\n" * 5000
    with TestClient(
        app.create_starlette_app(),
        base_url=LOCAL_SERVER,
        headers={"Sec-Fetch-Site": "same-origin"},
    ) as client:
        page = client.get("/").text
        (main_view,) = views
        assert isinstance(main_view.upload.renderer, WebRenderer)
        response = client.post(
            f"/_composeui/widget/{main_view.upload.renderer.widget_id}/file",
            files={"file": ("pickups.csv", dataset, "text/csv")},
        )
        assert "pickups.csv" in response.text
        table = main_view.results.rows.table
        for _ in range(600):  # the page's poller: it brings the job's result to the views
            client.get("/_composeui/jobs")
            if table.row_count > 0:
                break
            time.sleep(0.05)
        assert table.row_count == 10000

        assert isinstance(table.renderer, WebRenderer)
        table_id = table.renderer.widget_id
        client.post(f"/_composeui/widget/{table_id}", data={"event": "search", "search": "B02764"})
        assert table.row_count == 5000

        # as the page's link names it: with its session
        response = client.get(
            f"/_composeui/widget/{table_id}/csv", params={"session": _page_tag(page)}
        )
        assert "pickups-filtered.csv" in response.headers["content-disposition"]
        exported = response.text.splitlines()
        assert exported[:2] == ["base,count", "B02764,2"]
        assert len(exported) == 5001
