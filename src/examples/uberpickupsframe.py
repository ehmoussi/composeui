"""Explore NYC pickups as `uberpickups`, the rows in a Polars frame instead of SQLite."""

from __future__ import annotations

from typing import TYPE_CHECKING

import polars as pl

from composeui.core.application import run
from composeui.core.dashboard import DashboardView, bar_chart, counts_of, show_frame
from composeui.core.dataframesource import points_of
from composeui.core.model import Model
from composeui.core.reactivity import reactive
from composeui.core.shared import shared_data
from composeui.core.view import (
    Axis,
    ChartView,
    CheckBoxView,
    LabelRowSliderView,
    LabelView,
    MapPoint,
    MapView,
    ReferenceLine,
    Series,
    SidebarView,
    SourceTableView,
    child,
    define_view,
)

if TYPE_CHECKING:
    from composeui.core.jobs import Job


DATA_URL: str = "https://s3-us-west-2.amazonaws.com/streamlit-demo-data/uber-raw-data-sep14.csv.gz"


@shared_data
def read_pickups(_job: Job[pl.DataFrame]) -> pl.DataFrame:
    """Read the pickups once, for every session: each gets its own clone of the frame."""
    pickups = pl.read_csv(DATA_URL)
    return pickups.with_columns(pl.col("Date/Time").str.to_datetime("%m/%d/%Y %H:%M:%S"))


def pickups_by_hour(frame: pl.DataFrame) -> list[int]:
    return counts_of(frame.select(Hour=pl.col("Date/Time").dt.hour()), "Hour", range(24))


def pickups_at(frame: pl.DataFrame, at_hour: int) -> pl.DataFrame:
    return frame.filter(pl.col("Date/Time").dt.hour() == at_hour)


def pickup_points(at: pl.DataFrame) -> list[MapPoint]:
    # at most 10,000 pickups, spread over the hour
    return points_of(at.gather_every(max(1, (at.height + 9999) // 10000)), "Lat", "Lon")


class UberPickupsModel(Model):
    """No data of its own: the loader's result holds the pickups."""


HOURS = [f"{hour:02d}:00" for hour in range(24)]


@define_view
class PickupFilters(SidebarView):
    show_raw_data: CheckBoxView = child(CheckBoxView, text="Show raw data")
    hour: LabelRowSliderView = child(LabelRowSliderView, label="Hour", maximum=23, value=11)


@define_view
class UberPickupsMainView(DashboardView):
    app_title = "Uber pickups in NYC"

    filters: PickupFilters = child(PickupFilters, title="Filters")
    status: LabelView = child(LabelView)
    # the user filters the hour's rows further, e.g. by base
    table: SourceTableView = child(
        SourceTableView, filterable_columns=["Date/Time", "Lat", "Lon", "Base"]
    )
    pickups_chart: ChartView = bar_chart(
        "Number of pickups by hour",
        HOURS,
        x=Axis("Hour of day"),
        y=Axis("Number of pickups"),
        height=400,
    )
    pickups_map: MapView = child(MapView, title="Pickup locations (up to 10,000 sampled pickups)")

    def connect_model(self, _model: UberPickupsModel) -> None:
        self._loader = self.jobs.task(read_pickups)
        self._loader.show_state(
            self.status,
            views=[self.pickups_chart, self.pickups_map],
            failed_text="Failed to read the CSV: {error}",
        )
        self.filters.show_raw_data.shows(self.table)
        self._loader.start()

    @reactive
    def show_pickups(self) -> None:
        frame = self._loader.result
        if frame is not None:
            self.pickups_chart.series = [Series.bars("Pickups", pickups_by_hour(frame))]

    @reactive
    def show_hour(self) -> None:
        # the hour picked filters the table and the map, and stands out on the chart
        frame = self._loader.result
        if frame is not None:
            hour = self.filters.hour.value
            at = pickups_at(frame, hour)
            show_frame(self.table, at, filterable=False)
            self.pickups_chart.reference_lines = [ReferenceLine(hour, HOURS[hour], vertical=True)]
            self.pickups_map.points = pickup_points(at)


def main() -> None:
    run(
        UberPickupsMainView,
        build_model=UberPickupsModel,
        setup_model=UberPickupsMainView.connect_model,
    )


if __name__ == "__main__":
    main()
