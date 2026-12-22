# /// script
# requires-python = ">=3.9"
# dependencies = ["attrs", "composeui[web]>=0.5", "typing-extensions>=4.12"]
#
# [tool.uv.sources.composeui]
# git = "https://github.com/ehmoussi/composeui.git"
# rev = "4e389447c1207f938dcfd62661ee19f14ca99d90"
# ///
"""Explore the Uber pickups of New York City by hour: their count, a map, and the rows.

Run ``uv run uberpickups.py`` for the web. For Qt and Textual, run
``uv run --with "composeui[pyside6]" uberpickups.py --backend qt`` or
``uv run --with "composeui[tui]" uberpickups.py --backend textual`` (no map on Textual).

The first session downloads the 1,028,136 pickups of September 2014 from their CSV file into a
SQLite database that every session shares, read-only: on the web, the users don't each download
and store them. The data and the app come from Streamlit's tutorial
(https://docs.streamlit.io/get-started/tutorials/create-an-app).
"""

from __future__ import annotations

import contextlib
import json
from datetime import datetime

import attrs
from typing_extensions import override

import composeui as cui


@cui.define_csv_row
class UberPickup:
    date_time: datetime = cui.csv_field(name="Date/Time", date_format="%m/%d/%Y %H:%M:%S")
    lat: float = cui.csv_field(
        name="Lat",
        validator=attrs.validators.and_(attrs.validators.ge(-90), attrs.validators.le(90)),
    )
    lon: float = cui.csv_field(
        name="Lon",
        validator=attrs.validators.and_(attrs.validators.ge(-180), attrs.validators.le(180)),
    )
    base: str = cui.csv_field(name="Base")


class UberPickupsTable(cui.CSVSqliteTable, row_type=UberPickup, name="uber_data"):
    # the queries below filter on this same expression: without it, each reads every row
    indexes = """--sql
    CREATE INDEX uber_data_hour ON uber_data(CAST(strftime('%H', date_time) AS INTEGER));
    """

    def pickups_by_hour(self) -> list[int]:
        with self.connection() as db:
            cursor = db.execute("""--sql
            SELECT
                CAST(strftime('%H', date_time) AS INTEGER) AS hour,
                COUNT(*) AS pickups
            FROM uber_data
            GROUP BY hour
            ORDER BY hour
            """)
            rows = cursor.fetchall()
            pickups = [0] * 24
            for hour, count in rows:
                if hour is not None:
                    pickups[hour] = count
            return pickups

    def source_at(self, at_hour: int) -> cui.SqliteSource:
        """Get a source of the rows picked up during the hour `at_hour`."""
        # a source's query takes no parameter: the hour goes in it as an int
        hour = f"CAST(strftime('%H', date_time) AS INTEGER) = {int(at_hour)}"
        query = f"SELECT rowid AS rowid, * FROM uber_data WHERE {hour}"  # noqa: S608 (an int)
        return cui.SqliteSource(self, query, id_column="rowid", columns=self.source().columns)

    def pickup_points(self, at_hour: int) -> list[cui.MapPoint]:
        with self.connection() as db:
            count = db.execute(
                """--sql
                SELECT COUNT(*) FROM uber_data
                WHERE CAST(strftime('%H', date_time) AS INTEGER) = :at_hour
                """,
                {"at_hour": at_hour},
            ).fetchone()[0]
            stride = max(1, (count + 9999) // 10000)
            # the points in one JSON text: each row read hands Python's lock to another
            # thread, and sessions reading at once wait on each other at each row
            (points,) = db.execute(
                """--sql
                SELECT json_group_array(json_array(lat, lon)) FROM (
                    SELECT lat, lon
                    FROM uber_data
                    WHERE (rowid - 1) % :stride = 0
                        AND CAST(strftime('%H', date_time) AS INTEGER) = :at_hour
                        AND lat BETWEEN -85.05112878 AND 85.05112878
                        AND lon BETWEEN -180 AND 180 ORDER BY rowid LIMIT 10000
                )
                """,
                {"stride": stride, "at_hour": at_hour},
            ).fetchone()
            return [cui.MapPoint(latitude=lat, longitude=lon) for lat, lon in json.loads(points)]


DATA_URL: str = "https://s3-us-west-2.amazonaws.com/streamlit-demo-data/uber-raw-data-sep14.csv.gz"


class Pickups(cui.SqliteDatabase):
    uber_data = cui.table(UberPickupsTable)

    @override
    def fill(self, job: cui.Job[None, int]) -> None:
        """Read the rows from the CSV file, once for every session."""
        with contextlib.closing(self.uber_data.fill_from_url(DATA_URL)) as batches:
            for nb_read in batches:
                if job.is_canceled:  # no session waits any longer: nothing is kept
                    return
                job.report_progress(nb_read)


class UberPickupsModel(cui.DatabaseModel):
    pickups = cui.shared(Pickups, read_only=True)

    def load_pickups(self, job: cui.Job[list[int], int]) -> list[int]:
        """Wait for the rows, which the first session reads; get the pickups by hour."""
        self.pickups.ready(job)
        return self.pickups.uber_data.pickups_by_hour()

    def load_points(self, _job: cui.Job[list[cui.MapPoint]], at_hour: int) -> list[cui.MapPoint]:
        return self.pickups.uber_data.pickup_points(at_hour)


HOURS = [f"{hour:02d}:00" for hour in range(24)]


@cui.define_view
class PickupFilters(cui.SidebarView):
    show_raw_data: cui.CheckBoxView = cui.child(cui.CheckBoxView, text="Show raw data")
    hour: cui.FormSliderView = cui.child(cui.FormSliderView, label="Hour", maximum=23, value=11)


@cui.define_view
class UberPickupsMainView(cui.DashboardView):
    app_title = "Uber pickups in NYC"
    # a study keeps the hour picked; the rows are the process's
    has_file_menu = True
    extension = ".uber"

    filters: PickupFilters = cui.child(PickupFilters, title="Filters")
    status: cui.LabelView = cui.child(cui.LabelView)
    # the user filters the hour's rows further, e.g. by base
    table: cui.SourceTableView = cui.child(
        cui.SourceTableView, filterable_columns=["date_time", "lat", "lon", "base"]
    )
    pickups_chart: cui.ChartView = cui.bar_chart(
        "Number of pickups by hour",
        HOURS,
        x=cui.Axis("Hour of day"),
        y=cui.Axis("Number of pickups"),
        height=400,
    )
    # why the map is empty, after a failure: not for a study to keep
    map_status: cui.LabelView = attrs.field(
        default=cui.child(cui.LabelView), metadata={cui.OMIT: True}
    )
    pickups_map: cui.MapView = cui.child(
        cui.MapView, title="Pickup locations (up to 10,000 sampled pickups)"
    )

    def connect_model(self, model: UberPickupsModel) -> None:
        self.model = model
        self.loader = self.jobs.task(model.load_pickups)
        self.points = self.jobs.task(model.load_points)
        self.loader.show_state(
            self.status,
            views=[self.pickups_chart, self.pickups_map],
            loading_text="Loading the rows",
            progress_text="Read {progress:,} rows from CSV",
            failed_text="Failed to read the CSV: {error}",
        )
        self.filters.show_raw_data.shows(self.table)
        # New and Open drop the loader's result: get it again, at once once the rows are read
        self.loaded.connect(self._start_loading)
        self._start_loading()

    def _start_loading(self) -> None:
        if not self.loader.is_running:
            self.loader.start()

    @cui.reactive
    def show_pickups(self) -> None:
        self.pickups_chart.series = [cui.Series.bars("Pickups", self.loader.result or [])]

    @cui.reactive
    def show_hour(self) -> None:
        # the hour picked filters the table and the map, and stands out on the chart
        hour = self.filters.hour.value
        self.pickups_chart.reference_lines = [cui.ReferenceLine(hour, HOURS[hour], vertical=True)]
        if self.loader.has_result:  # the rows are read: the session may query them
            self.table.source = self.model.pickups.uber_data.source_at(hour)
            # a query per hour picked: the latest one shows, however long the previous ones take
            self.points.start_latest(hour)

    @cui.reactive
    def show_points(self) -> None:
        self.pickups_map.points = self.points.result or []
        error = self.points.error
        self.map_status.is_visible = error is not None
        self.map_status.text = "" if error is None else f"Failed to read the points: {error}"


def main() -> None:
    cui.run(
        UberPickupsMainView,
        build_model=UberPickupsModel,
        setup_model=UberPickupsMainView.connect_model,
    )


if __name__ == "__main__":
    main()
