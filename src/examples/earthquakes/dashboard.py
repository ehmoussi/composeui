# /// script
# requires-python = ">=3.9"
# dependencies = ["composeui[web]>=0.7", "polars>=1.36.1", "typing-extensions>=4.12"]
#
# [tool.uv.sources.composeui]
# git = "https://github.com/ehmoussi/composeui.git"
# branch = "main"
# ///
"""Explore the world's earthquakes of 2025, filtered by magnitude, period, depth and type.

Run ``uv run dashboard.py`` for the web. For Qt and Textual, run
``uv run --with "composeui[pyside6]" dashboard.py --backend qt`` or
``uv run --with "composeui[tui]" dashboard.py --backend textual``.

Data from the U.S. Geological Survey's earthquake catalogue, in the public domain
(https://earthquake.usgs.gov/fdsnws/event/1/).
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import polars as pl
from typing_extensions import override

import composeui as cui

if TYPE_CHECKING:
    from collections.abc import Mapping

SAMPLE = Path(__file__).with_name("earthquakes-sample.parquet")
SAMPLE_URL = (
    "https://raw.githubusercontent.com/ehmoussi/composeui/main/"
    "src/examples/earthquakes/earthquakes-sample.parquet"
)
TIME = "Time (UTC)"
MAGNITUDE = "Magnitude"
DEPTH = "Depth (km)"
EVENT_TYPE = "Event type"
# bins of half a magnitude, from 2.5 to 9.5
MAGNITUDE_EDGES = [edge / 2 for edge in range(5, 20)]
MAP_LIMIT = 5000  # as the map's title says
#: the depth classes of seismology: shallow under 70 km, deep from 300 km
DEPTH_CLASS = "Depth class"
DEPTH_CLASSES = ("shallow", "intermediate", "deep")
SHALLOW_BELOW, DEEP_FROM = 70, 300
#: a point's radius on the map, in pixels: larger for a stronger event
RADIUS = "Radius"
#: what the map shows of an event under the pointer
SUMMARY = "Summary"
COLUMN_FORMATS = {
    TIME: "%Y-%m-%d %H:%M:%S",
    "Latitude": ".4f",
    "Longitude": ".4f",
    DEPTH: ".1f",
    MAGNITUDE: ".1f",
}


@cui.shared_data
def read_sample(_job: cui.Job[pl.DataFrame]) -> pl.DataFrame:
    """Read the earthquakes once, for every session."""
    return pl.read_parquet(SAMPLE if SAMPLE.is_file() else SAMPLE_URL)


@cui.define_view
class Filters(cui.SidebarView):
    magnitude: cui.FormFloatRangeSliderView = cui.column_filter(
        cui.FormFloatRangeSliderView, MAGNITUDE, label=cui.T("Magnitude")
    )
    period: cui.FormDateRangeInputView = cui.column_filter(
        cui.FormDateRangeInputView, TIME, label=cui.T("Period")
    )
    depth: cui.FormFloatRangeSliderView = cui.column_filter(
        cui.FormFloatRangeSliderView, DEPTH, label=cui.T("Depth (km)")
    )
    event_types: cui.FormMultiComboBoxView[str] = cui.column_filter(
        cui.FormMultiComboBoxView[str], EVENT_TYPE, label=cui.T("Event types")
    )


@cui.define_view
class Metrics(cui.HorizontalView):
    count: cui.MetricView = cui.child(cui.MetricView, label=cui.T("Events"))
    strongest: cui.MetricView = cui.child(cui.MetricView, label=cui.T("Strongest magnitude"))
    median_depth: cui.MetricView = cui.child(cui.MetricView, label=cui.T("Median depth (km)"))


@cui.define_view
class Charts(cui.VerticalView):
    magnitudes: cui.ChartView = cui.child(
        cui.ChartView,
        title=cui.T("Magnitudes"),
        x=cui.Axis(cui.T("Magnitude")),
        y=cui.Axis(cui.T("Events")),
        height=140,
    )
    depths: cui.ChartView = cui.bar_chart(
        cui.T("Depth classes"),
        [cui.T("< 70 km"), cui.T("70 to 300 km"), cui.T("≥ 300 km")],
        y=cui.Axis(cui.T("Events")),
        height=140,
    )
    daily: cui.ChartView = cui.child(
        cui.ChartView,
        title=cui.T("Events per day"),
        x=cui.Axis(cui.T("Date (UTC)"), scale=cui.Scale.TIME),
        y=cui.Axis(cui.T("Events")),
        height=140,
    )


@cui.define_view
class Overview(cui.HorizontalView):
    locations: cui.MapView = cui.child(
        cui.MapView,
        title=cui.T("The 5,000 strongest"),
        height=460,
        world_longitude=160,  # the Pacific, whose Ring of Fire has most of the events
        # most events are shallow: the deep ones share the last color
        color_scale=cui.ColorScale.sequential(low=0, high=300),
        legend_title=cui.T("Depth (km)"),
        value_format="{:.0f}",
        point_opacity=0.8,  # near the legend's colors, and darker where events overlap
    )
    charts: Charts = cui.child(Charts)


@cui.define_view
class EarthquakesDashboard(cui.DashboardView):
    app_title = cui.T("World earthquakes")

    filters: Filters = cui.child(Filters, title=cui.T("Filters"))
    status: cui.LabelView = cui.child(cui.LabelView)
    metrics: Metrics = cui.child(Metrics)
    overview: Overview = cui.child(Overview)
    table: cui.SourceTableView = cui.child(
        cui.SourceTableView,
        export_filename="earthquakes.csv",
        column_formats=COLUMN_FORMATS,
    )

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.loader = self.jobs.task(read_sample)
        self.loader.show_state(
            self.status, views=[self.filters, self.metrics, self.overview, self.table]
        )
        self.loader.start()

    @override
    def address_views(self) -> Mapping[str, cui.View]:
        # on the web, a copy of the page's address opens the same filters and table
        return {
            "magnitude": self.filters.magnitude,
            "period": self.filters.period,
            "depth": self.filters.depth,
            "type": self.filters.event_types,
            "table": self.table,
        }

    @cui.reactive
    def fill(self) -> None:
        if (earthquakes := self.loader.result) is not None:
            cui.fill_filters(self.filters, earthquakes)

    @cui.reactive
    def show_earthquakes(self) -> None:
        if (earthquakes := self.loader.result) is not None:
            show_earthquakes(
                cui.filtered(earthquakes, self.filters), self.metrics, self.overview, self.table
            )


def show_earthquakes(
    rows: pl.DataFrame, metrics: Metrics, overview: Overview, table: cui.SourceTableView
) -> None:
    """Show the earthquakes `rows` in the metrics, the map, the charts and the table."""
    top, depth = rows.select(pl.col(MAGNITUDE).max(), pl.col(DEPTH).median()).row(0)
    metrics.count.value = f"{rows.height:,}"
    metrics.strongest.value = "—" if top is None else f"{top:.1f}"
    metrics.median_depth.value = "—" if depth is None else f"{depth:.1f}"
    strongest = rows.top_k(MAP_LIMIT, by=MAGNITUDE).with_columns(
        (1.5 * (pl.col(MAGNITUDE) - 3)).clip(2, 10).alias(RADIUS),
        pl.format(
            overview.locations.tr("M{} at {} km, {}"),
            pl.col(MAGNITUDE),
            pl.col(DEPTH).round(0).cast(pl.Int64),
            pl.col("Place"),
        ).alias(SUMMARY),
    )
    overview.locations.points = cui.points_of(
        strongest, "Latitude", "Longitude", value=DEPTH, radius=RADIUS, text=SUMMARY
    )
    counts = cui.histogram(rows[MAGNITUDE], MAGNITUDE_EDGES)
    charts = overview.charts
    charts.magnitudes.series = [
        cui.Series.histogram(charts.magnitudes.tr("Events"), MAGNITUDE_EDGES, counts)
    ]
    depth = pl.col(DEPTH)
    shallow, intermediate, deep = (pl.lit(name) for name in DEPTH_CLASSES)
    classes = rows.select(
        pl.when(depth < SHALLOW_BELOW)
        .then(shallow)
        .when(depth < DEEP_FROM)
        .then(intermediate)
        .when(depth >= DEEP_FROM)
        .then(deep)
        .alias(DEPTH_CLASS)
    )
    depths = cui.counts_of(classes, DEPTH_CLASS, DEPTH_CLASSES)
    charts.depths.series = [cui.Series.bars(charts.depths.tr("Events"), depths)]
    daily = rows.group_by(pl.col(TIME).dt.date()).len().sort(TIME)
    charts.daily.series = [cui.Series.line(charts.daily.tr("Events"), daily[TIME], daily["len"])]
    cui.show_frame(table, rows)


def main() -> None:
    cui.run(EarthquakesDashboard)


if __name__ == "__main__":
    main()
