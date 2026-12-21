# /// script
# requires-python = ">=3.9"
# dependencies = ["composeui[web]>=0.5.0", "polars>=1.36.1", "typing-extensions>=4.12"]
#
# [tool.uv.sources.composeui]
# git = "https://github.com/ehmoussi/composeui.git"
# rev = "a2bb4139558c479287059ca5780039496b1a43eb"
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

from composeui.core.application import run
from composeui.core.colorscale import ColorScale
from composeui.core.dashboard import (
    DashboardView,
    column_filter,
    fill_filters,
    filtered,
    show_frame,
)
from composeui.core.dataframesource import points_of
from composeui.core.histogram import histogram
from composeui.core.reactivity import reactive
from composeui.core.shared import shared_data
from composeui.core.translation import T
from composeui.core.view import (
    Axis,
    ChartView,
    FormDateRangeInputView,
    FormFloatRangeSliderView,
    FormMultiComboBoxView,
    HorizontalView,
    LabelView,
    MapView,
    MetricView,
    Scale,
    Series,
    SidebarView,
    SourceTableView,
    VerticalView,
    child,
    define_view,
)

if TYPE_CHECKING:
    from composeui.core.jobs import Job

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


@shared_data
def read_sample(_job: Job[pl.DataFrame]) -> pl.DataFrame:
    """Read the earthquakes once, for every session."""
    return pl.read_parquet(SAMPLE if SAMPLE.is_file() else SAMPLE_URL)


@define_view
class Filters(SidebarView):
    magnitude: FormFloatRangeSliderView = column_filter(
        FormFloatRangeSliderView, MAGNITUDE, label=T("Magnitude")
    )
    period: FormDateRangeInputView = column_filter(FormDateRangeInputView, TIME, label=T("Period"))
    depth: FormFloatRangeSliderView = column_filter(
        FormFloatRangeSliderView, DEPTH, label=T("Depth (km)")
    )
    event_types: FormMultiComboBoxView[str] = column_filter(
        FormMultiComboBoxView[str], EVENT_TYPE, label=T("Event types")
    )


@define_view
class Metrics(HorizontalView):
    count: MetricView = child(MetricView, label=T("Events"))
    strongest: MetricView = child(MetricView, label=T("Strongest magnitude"))
    median_depth: MetricView = child(MetricView, label=T("Median depth (km)"))


@define_view
class Charts(VerticalView):
    magnitudes: ChartView = child(
        ChartView, title=T("Magnitudes"), x=Axis(T("Magnitude")), y=Axis(T("Events")), height=200
    )
    daily: ChartView = child(
        ChartView,
        title=T("Events per day"),
        x=Axis(T("Date (UTC)"), scale=Scale.TIME),
        y=Axis(T("Events")),
        height=200,
    )


@define_view
class Overview(HorizontalView):
    locations: MapView = child(
        MapView,
        title=T("The 5,000 strongest"),
        height=460,
        # most events are shallow: the deep ones share the last color
        color_scale=ColorScale.sequential(low=0, high=300),
        legend_title=T("Depth (km)"),
        value_format="{:.0f}",
    )
    charts: Charts = child(Charts)


@define_view
class EarthquakesDashboard(DashboardView):
    app_title = T("World earthquakes")

    filters: Filters = child(Filters, title=T("Filters"))
    status: LabelView = child(LabelView)
    metrics: Metrics = child(Metrics)
    overview: Overview = child(Overview)
    table: SourceTableView = child(
        SourceTableView,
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

    @reactive
    def fill(self) -> None:
        if (earthquakes := self.loader.result) is not None:
            fill_filters(self.filters, earthquakes)

    @reactive
    def show_earthquakes(self) -> None:
        if (earthquakes := self.loader.result) is not None:
            show_earthquakes(
                filtered(earthquakes, self.filters), self.metrics, self.overview, self.table
            )


def show_earthquakes(
    rows: pl.DataFrame, metrics: Metrics, overview: Overview, table: SourceTableView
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
    overview.locations.points = points_of(
        strongest, "Latitude", "Longitude", value=DEPTH, radius=RADIUS, text=SUMMARY
    )
    counts = histogram(rows[MAGNITUDE], MAGNITUDE_EDGES)
    charts = overview.charts
    charts.magnitudes.series = [
        Series.histogram(charts.magnitudes.tr("Events"), MAGNITUDE_EDGES, counts)
    ]
    daily = rows.group_by(pl.col(TIME).dt.date()).len().sort(TIME)
    charts.daily.series = [Series.line(charts.daily.tr("Events"), daily[TIME], daily["len"])]
    show_frame(table, rows)


def main() -> None:
    run(EarthquakesDashboard)


if __name__ == "__main__":
    main()
