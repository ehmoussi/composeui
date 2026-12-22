"""The earthquakes dashboard filters the USGS sample and exports the rows it shows."""

from __future__ import annotations

import csv
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from statistics import median

import pytest

pytest.importorskip("polars")

import polars as pl

from composeui.core.application import Application
from examples.earthquakes import dashboard
from examples.earthquakes.dashboard import SAMPLE, EarthquakesDashboard


def _dashboard() -> EarthquakesDashboard:
    page = Application(build_main_view=EarthquakesDashboard).main_view
    page.jobs.wait()
    return page


def test_filters_update_the_dashboard_and_its_export_without_a_browser(tmp_path: Path) -> None:
    page = _dashboard()
    assert page.table.row_count == pl.read_parquet(SAMPLE).height
    assert "mining explosion" in page.filters.event_types.selected
    # shallow under 70 km, deep from 300 km: the sample has depths of exactly 70 km
    depths = pl.read_parquet(SAMPLE)["Depth (km)"].to_list()
    assert page.overview.charts.depths.series[0].y == [
        sum(depth < 70 for depth in depths),
        sum(70 <= depth < 300 for depth in depths),
        sum(depth >= 300 for depth in depths),
    ]

    march = (date(2025, 3, 1), date(2025, 3, 31))
    page.filters.magnitude.value = (4.5, 6.0)
    page.filters.period.value = march
    page.filters.depth.value = (0, 100)
    page.filters.event_types.selected = ["earthquake"]

    # in the sample's order, by time
    expected = pl.read_parquet(SAMPLE).filter(
        pl.col("Magnitude").is_between(4.5, 6.0),
        pl.col("Time (UTC)").dt.date().is_between(*march),
        pl.col("Depth (km)").is_between(0, 100),
        pl.col("Event type") == "earthquake",
    )
    assert expected.height > 100
    magnitudes = expected["Magnitude"].to_list()
    assert page.metrics.count.value == f"{expected.height:,}"
    assert page.metrics.strongest.value == f"{max(magnitudes):.1f}"
    assert page.metrics.median_depth.value == f"{median(expected['Depth (km)'].to_list()):.1f}"
    # bins of half a magnitude from 2.5, each with its left edge: 6.0 is in the bin of 6 to 6.5
    assert page.overview.charts.magnitudes.series[0].y[4:8] == [
        sum(4.5 <= magnitude < 5 for magnitude in magnitudes),
        sum(5 <= magnitude < 5.5 for magnitude in magnitudes),
        sum(5.5 <= magnitude < 6 for magnitude in magnitudes),
        magnitudes.count(6.0),
    ]
    assert sum(page.overview.charts.magnitudes.series[0].y) == expected.height
    days = Counter(expected["Time (UTC)"].dt.date().to_list())
    daily = page.overview.charts.daily.series[0]
    assert [datetime.fromtimestamp(x, timezone.utc).date() for x in daily.x] == sorted(days)
    assert daily.y == [days[day] for day in sorted(days)]
    assert len(page.overview.locations.points) == expected.height
    assert page.table.row_count == expected.height
    first = expected.row(0, named=True)
    # the table shows the time to the second and numbers to fixed decimals, the export in full
    assert page.table.rows(0, 1)[0][1][:5] == [
        f"{first['Time (UTC)']:%Y-%m-%d %H:%M:%S}",
        f"{first['Latitude']:.4f}",
        f"{first['Longitude']:.4f}",
        f"{first['Depth (km)']:.1f}",
        f"{first['Magnitude']:.1f}",
    ]

    exported = tmp_path / "earthquakes.csv"
    page.table.export_csv(exported)
    page.jobs.wait()
    with exported.open(encoding="utf-8", newline="") as rows:
        rows_exported = list(csv.DictReader(rows))
    assert [row["Place"] for row in rows_exported] == expected["Place"].to_list()
    assert rows_exported[0]["Time (UTC)"] == first["Time (UTC)"].isoformat()


def test_the_map_shows_the_strongest_earthquakes_only() -> None:
    page = _dashboard()
    year = pl.read_parquet(SAMPLE)
    # the 5,000th strongest magnitude: above it, every event within a map's latitudes shows
    cutoff = year["Magnitude"].top_k(dashboard.MAP_LIMIT).min()
    stronger = year.filter(pl.col("Magnitude") > cutoff, pl.col("Latitude").abs() < 85)

    shown = {(point.latitude, point.longitude) for point in page.overview.locations.points}
    assert len(shown) <= dashboard.MAP_LIMIT
    assert set(zip(stronger["Latitude"], stronger["Longitude"])) <= shown


def test_the_table_keeps_its_order_when_a_filter_changes() -> None:
    page = _dashboard()
    page.table.sort_by("Magnitude")
    page.table.sort_by("Magnitude")  # a second click: the strongest first
    page.jobs.wait()
    assert page.table.rows(0, 1)[0][1][4] == "8.8"

    page.filters.magnitude.value = (2.5, 6.0)
    page.jobs.wait()

    assert page.table.sort_column == "Magnitude"
    assert page.table.sort_descending
    assert page.table.rows(0, 1)[0][1][4] == "6.0"


def test_the_table_s_filter_stays_on_the_rows_that_the_sidebar_keeps() -> None:
    page = _dashboard()
    page.table.filters = {"Event type": "=landslide"}
    landslides = pl.read_parquet(SAMPLE).filter(pl.col("Event type") == "landslide")
    assert page.table.row_count == landslides.height
    strongest = landslides["Magnitude"].max()
    assert isinstance(strongest, float)

    page.filters.magnitude.value = (strongest, page.filters.magnitude.maximum)

    assert page.table.filters == {"Event type": "=landslide"}
    assert page.table.row_count == 1


def test_a_selection_without_rows_shows_no_values() -> None:
    page = _dashboard()
    page.filters.event_types.selected = []

    assert page.table.row_count == 0
    assert page.metrics.count.value == "0"
    assert page.metrics.strongest.value == "—"
    assert page.metrics.median_depth.value == "—"
    assert not page.overview.locations.points
    assert page.overview.charts.depths.series[0].y == [0, 0, 0]
    assert not any(page.overview.charts.magnitudes.series[0].y)
    assert not page.overview.charts.daily.series[0].x


def test_without_the_sample_beside_it_the_script_reads_its_url(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> None:
    published = tmp_path / "published.parquet"
    pl.read_parquet(SAMPLE).head(10).write_parquet(published)
    monkeypatch.setattr(dashboard, "SAMPLE", tmp_path / "missing.parquet")
    monkeypatch.setattr(dashboard, "SAMPLE_URL", str(published))
    dashboard.read_sample.forget()
    request.addfinalizer(dashboard.read_sample.forget)

    assert _dashboard().table.row_count == 10


def test_a_sample_that_cannot_be_read_shows_why_in_place_of_the_dashboard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> None:
    monkeypatch.setattr(dashboard, "SAMPLE", tmp_path / "missing.parquet")
    monkeypatch.setattr(dashboard, "SAMPLE_URL", str(tmp_path / "unpublished.parquet"))
    dashboard.read_sample.forget()
    request.addfinalizer(dashboard.read_sample.forget)

    page = _dashboard()

    assert page.status.text.startswith("Failed:")
    assert "unpublished.parquet" in page.status.text
    assert not page.table.is_visible
    assert not page.overview.is_visible


def test_the_url_names_the_sample_in_the_repository() -> None:
    src = Path(dashboard.__file__).parent.parent.parent
    path = SAMPLE.relative_to(src).as_posix()
    assert dashboard.SAMPLE_URL.endswith(f"/main/src/{path}")
