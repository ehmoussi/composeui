"""The wind farm dashboard filters SCADA measures and exports the same rows."""

from __future__ import annotations

import argparse
import csv
import gzip
import io
from datetime import date
from pathlib import Path
from statistics import mean
from urllib.parse import urlsplit
from zipfile import ZipFile

import pytest

pytest.importorskip("polars")

import polars as pl

from composeui.core.application import Application
from composeui.core.jobs import Job, JobCanceledError
from composeui.core.view import MapPoint, StreamContent
from examples import kelmarsh
from examples.kelmarsh import SAMPLE, KelmarshDashboard


def test_filters_update_the_dashboard_and_csv_without_a_browser() -> None:
    page = Application(build_main_view=KelmarshDashboard).main_view
    page.apply_arguments(argparse.Namespace(full=False))
    page.jobs.wait()
    assert len(page.filters.turbines.selected) == 6
    assert page.table.row_count == 12096

    day = date(2016, 11, 5)
    page.filters.turbines.selected = ["Kelmarsh 1"]
    page.filters.dates.value = (day, day)
    page.filters.wind.value = (5, 10)

    with gzip.open(SAMPLE, "rt", encoding="utf-8", newline="") as sample:
        expected = [
            row
            for row in csv.DictReader(sample)
            if row["Turbine"] == "Kelmarsh 1"
            and row["Time (UTC)"].startswith(day.isoformat())
            and row["Wind speed (m/s)"]
            and 5 <= float(row["Wind speed (m/s)"]) <= 10
        ]
    assert expected
    production = [max(float(row["Power (kW)"]), 0) for row in expected if row["Power (kW)"]]
    availability = [
        float(row["System availability (fraction)"])
        for row in expected
        if row["System availability (fraction)"]
    ]
    assert page.metrics.energy.value == f"{sum(production) / 6000:,.2f}"
    assert page.metrics.capacity.value == f"{mean(production) / 2050:.1%}".removesuffix("%")
    assert page.metrics.availability.value == f"{mean(availability):.1%}".removesuffix("%")
    assert page.daily.series[0].y == pytest.approx([sum(production) / 6000])
    assert sum(page.wind.series[0].y) == len(expected)
    assert len(page.curve.series[0].x) == len(production)
    assert page.locations.points == [MapPoint(latitude=52.400604, longitude=-0.947133)]
    assert page.table.row_count == len(expected)
    content = page.download_rows.content
    assert content is not None
    stream = content()
    assert isinstance(stream, StreamContent)
    sink = io.BytesIO()
    stream.write(sink)
    exported = list(csv.DictReader(io.StringIO(sink.getvalue().decode())))
    assert [row["Time (UTC)"] for row in exported] == [row["Time (UTC)"] for row in expected]
    assert {row["Turbine"] for row in exported} == {"Kelmarsh 1"}

    page.filters.turbines.selected = []
    assert page.table.row_count == 0
    assert page.metrics.capacity.value == "—"
    assert not page.locations.points


@pytest.mark.parametrize("full", [False, True])
def test_standalone_downloads_are_reused_on_the_next_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest, *, full: bool
) -> None:
    monkeypatch.setattr(kelmarsh, "SAMPLE", tmp_path / "missing.csv.gz")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    load = kelmarsh.read_full if full else kelmarsh.read_sample
    load.forget()
    request.addfinalizer(load.forget)
    downloads: list[str] = []

    def fetch(url: str, **_kwargs: object) -> io.BytesIO:
        name = Path(urlsplit(url).path).name
        downloads.append(name)
        year = name.split("_")[2]
        payload = io.BytesIO()
        with ZipFile(payload, mode="w") as archive:
            archive.writestr("Status_Kelmarsh_1.csv", "# Event log")
            archive.writestr(
                f"Turbine_Data_Kelmarsh_1_{year}.csv",
                "# Dataset metadata\n"
                * 9
                + "# Date and time,Power (kW),Wind speed (m/s),Time-based System Avail.\n"
                f"{year}-10-31 23:50:00,1000,7,1\n"
                f"{year}-11-01 00:00:00,1200,8,1\n"
                f"{year}-11-01 00:10:00,600,6,0.5\n"
                f"{year}-11-15 00:00:00,1000,7,1\n",
            )
        payload.seek(0)
        return payload

    monkeypatch.setattr(kelmarsh, "urlopen", fetch)
    parser = argparse.ArgumentParser()
    KelmarshDashboard.add_arguments(parser)
    args = parser.parse_args(["--full"] if full else [])
    for _run in range(2):
        page = Application(build_main_view=KelmarshDashboard).main_view
        page.apply_arguments(args)
        page.jobs.wait()
        assert page.table.row_count == (28 if full else 2)
        assert page.metrics.energy.value == ("4.43" if full else "0.30")
        assert page.metrics.availability.value == ("87.5" if full else "75.0")
        load.forget()  # a new process would have only the disk cache

    assert downloads[0] == "Kelmarsh_SCADA_2016_3082.zip"
    assert [name.split("_")[2] for name in downloads] == (
        [str(year) for year in range(2016, 2023)] if full else ["2016"]
    )


def test_canceling_a_download_leaves_no_partial_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    job = Job[pl.DataFrame, str](lambda _job, _callback: None)

    def fetch(_url: str, **_kwargs: object) -> io.BytesIO:
        job.cancel()
        return io.BytesIO(b"archived data")

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(kelmarsh, "urlopen", fetch)
    with pytest.raises(JobCanceledError):
        kelmarsh.cached_year(job, 2016)
    assert not any(path.is_file() for path in tmp_path.rglob("*"))
