# /// script
# requires-python = ">=3.9"
# dependencies = ["composeui[web]>=0.4.0", "polars>=1.36.1", "typing-extensions>=4.12"]
# ///
"""Explore wind and power measurements from the Kelmarsh wind farm.

Run ``uv run kelmarsh.py`` for the web. For Qt and Textual, run
``uv run --with "composeui[pyside6]" kelmarsh.py --backend qt`` or
``uv run --with "composeui[tui]" kelmarsh.py --backend textual``.
Add ``--full`` to load the SCADA archive from 2016 to 2022.

Data from Cubico Sustainable Investments Ltd, CC BY 4.0
(https://doi.org/10.5281/zenodo.8252025).
"""

from __future__ import annotations

from datetime import date
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING
from urllib.request import urlopen
from zipfile import ZipFile

import polars as pl
from typing_extensions import override

from composeui.core.application import run
from composeui.core.dashboard import (
    DashboardView,
    bar_chart,
    column_filter,
    counts_of,
    fill_filters,
    filtered,
    frame_content,
    show_frame,
)
from composeui.core.jobs import JobCanceledError
from composeui.core.reactivity import reactive
from composeui.core.shared import shared_data
from composeui.core.translation import T
from composeui.core.view import (
    Axis,
    ChartView,
    DownloadView,
    HorizontalView,
    LabelRowDateRangeInputView,
    LabelRowFloatRangeSliderView,
    LabelRowMultiComboBoxView,
    LabelView,
    MapPoint,
    MapView,
    MetricView,
    Scale,
    Series,
    SidebarView,
    SourceTableView,
    child,
    define_view,
)

if TYPE_CHECKING:
    import argparse

    from composeui.core.jobs import Job

TIME = "Time (UTC)"
TURBINE = "Turbine"
WIND = "Wind speed (m/s)"
POWER = "Power (kW)"
AVAILABILITY = "System availability (fraction)"
RATED_KW = 2050
POSITIONS = {
    f"Kelmarsh {index}": MapPoint(latitude=latitude, longitude=longitude)
    for index, (latitude, longitude) in enumerate(
        [
            (52.400604, -0.947133),
            (52.402551, -0.949527),
            (52.403834, -0.944190),
            (52.398781, -0.941150),
            (52.402308, -0.940537),
            (52.400687, -0.936093),
        ],
        start=1,
    )
}
WIND_BINS = [*(f"{low}-{low + 2}" for low in range(0, 30, 2)), "≥30"]
SCATTER_LIMIT = 3000


@define_view
class Filters(SidebarView):
    turbines: LabelRowMultiComboBoxView[str] = column_filter(
        LabelRowMultiComboBoxView[str], TURBINE, label=T("Turbines")
    )
    dates: LabelRowDateRangeInputView = column_filter(
        LabelRowDateRangeInputView, TIME, label=T("Dates")
    )
    wind: LabelRowFloatRangeSliderView = column_filter(
        LabelRowFloatRangeSliderView, WIND, label=T("Wind speed (m/s)")
    )


@define_view
class Metrics(HorizontalView):
    energy: MetricView = child(MetricView, label=T("Energy produced (MWh)"))
    capacity: MetricView = child(MetricView, label=T("Capacity factor (%)"))
    availability: MetricView = child(MetricView, label=T("System availability (%)"))


@define_view
class KelmarshDashboard(DashboardView):
    app_title = "Kelmarsh wind farm"

    filters: Filters = child(Filters, title="Filters")
    status: LabelView = child(LabelView)
    metrics: Metrics = child(Metrics)
    curve: ChartView = child(
        ChartView, title="Power curve", x=Axis(WIND), y=Axis(POWER), height=250
    )
    daily: ChartView = child(
        ChartView,
        title="Daily production",
        x=Axis("Date (UTC)", scale=Scale.TIME),
        y=Axis("Energy", unit="MWh"),
        height=250,
    )
    wind: ChartView = bar_chart(
        "Wind speed distribution", WIND_BINS, x=Axis(WIND), y=Axis("Measurements"), height=250
    )
    locations: MapView = child(MapView, title="Selected turbines", height=250)
    download_rows: DownloadView = child(
        DownloadView, text="Download filtered CSV", filename="kelmarsh.csv"
    )
    table: SourceTableView = child(SourceTableView, export_filename="kelmarsh.csv")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self._loader = self.jobs.task(load_measurements)
        self._loader.show_state(
            self.status,
            views=[
                self.filters,
                self.metrics,
                self.curve,
                self.daily,
                self.wind,
                self.locations,
                self.table,
                self.download_rows,
            ],
        )

    @override
    @classmethod
    def add_arguments(cls, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "--full", action="store_true", help="Load measurements from 2016 to 2022."
        )

    @override
    def apply_arguments(self, args: argparse.Namespace) -> None:
        self._loader.start(args.full)

    @reactive
    def fill(self) -> None:
        if (frame := self._loader.result) is not None:
            fill_filters(self.filters, frame)

    @reactive
    def show_locations(self) -> None:
        self.locations.points = [POSITIONS[name] for name in self.filters.turbines.selected]

    @reactive
    def show_measurements(self) -> None:
        if (frame := self._loader.result) is None:
            return
        rows: pl.DataFrame = filtered(frame, self.filters)
        show_production(rows, self.metrics, self.daily, self.wind)
        show_power_curve(rows, self.curve)
        show_measurement_rows(rows, self.table, self.download_rows)


def show_production(
    rows: pl.DataFrame, metrics: Metrics, daily_chart: ChartView, wind_chart: ChartView
) -> None:
    power = pl.col(POWER).clip(lower_bound=0)
    # Six ten-minute averages give one hour of production.
    mwh = (power.sum() / (6 * 1000)).alias("MWh")
    energy, capacity, availability = rows.select(
        mwh, (power.mean() / RATED_KW).alias("Capacity factor"), pl.col(AVAILABILITY).mean()
    ).row(0)
    metrics.energy.value = f"{energy:,.2f}" if capacity is not None else "—"
    metrics.capacity.value = percentage(capacity)
    metrics.availability.value = percentage(availability)

    daily = rows.drop_nulls(POWER).group_by(pl.col(TIME).dt.date()).agg(mwh).sort(TIME)
    daily_chart.series = [Series.line(daily_chart.tr("Energy"), daily[TIME], daily["MWh"])]
    bins = rows.select(Bin=(pl.col(WIND) / 2).clip(upper_bound=15).cast(pl.Int32))
    wind_chart.series = [
        Series.bars(wind_chart.tr("Measurements"), counts_of(bins, "Bin", range(16)))
    ]


def show_power_curve(rows: pl.DataFrame, chart: ChartView) -> None:
    measured = rows.select(WIND, POWER).drop_nulls()
    sample = measured.sample(min(measured.height, SCATTER_LIMIT), seed=0)
    chart.series = [Series.scatter(chart.tr("Measurements"), sample[WIND], sample[POWER])]


def show_measurement_rows(
    rows: pl.DataFrame, table: SourceTableView, download: DownloadView
) -> None:
    show_frame(table, rows, filterable=False)
    download.content = partial(frame_content, rows)


def percentage(fraction: float | None) -> str:
    return "—" if fraction is None else f"{100 * fraction:.1f}"


ARCHIVE_URL = "https://zenodo.org/records/8252025/files/"
ARCHIVES = dict(enumerate((3082, 3083, 3084, 3085, 3086, 4456, 4457), start=2016))
SAMPLE = Path(__file__).with_name("kelmarsh-sample.csv.gz")
SAMPLE_START = date(2016, 11, 1)
SAMPLE_END = date(2016, 11, 14)
SCADA_COLUMNS = {
    "# Date and time": TIME,
    WIND: WIND,
    POWER: POWER,
    "Time-based System Avail.": AVAILABILITY,
}


def read_archive(path: Path) -> pl.DataFrame:
    frames = []
    with ZipFile(path) as archive:
        for member in archive.namelist():
            if not member.startswith("Turbine_Data_Kelmarsh_"):
                continue
            turbine = member.split("_")[3]
            with archive.open(member) as csv_file:
                frame = pl.read_csv(
                    csv_file,
                    skip_lines=9,
                    columns=list(SCADA_COLUMNS),
                    null_values="NaN",
                    schema_overrides=dict.fromkeys(list(SCADA_COLUMNS)[1:], pl.Float64),
                ).rename(SCADA_COLUMNS)
            frames.append(
                frame.with_columns(
                    pl.lit(f"Kelmarsh {turbine}").alias(TURBINE),
                    pl.col(TIME).str.to_datetime("%Y-%m-%d %H:%M:%S"),
                    pl.when(pl.col(WIND).is_finite() & (pl.col(WIND) >= 0))
                    .then(pl.col(WIND))
                    .alias(WIND),
                    pl.when(pl.col(POWER).is_finite()).then(pl.col(POWER)).alias(POWER),
                    pl.when(pl.col(AVAILABILITY).is_between(0, 1))
                    .then(pl.col(AVAILABILITY))
                    .alias(AVAILABILITY),
                ).select(TIME, TURBINE, WIND, POWER, AVAILABILITY)
            )
    return pl.concat(frames).sort(TIME, TURBINE)


def cached_year(job: Job[pl.DataFrame, str], year: int) -> pl.DataFrame:
    cache = Path.home() / ".cache" / "composeui" / "kelmarsh-8252025"
    cache.mkdir(parents=True, exist_ok=True)
    parquet = cache / f"{year}.parquet"
    if parquet.is_file():
        return pl.read_parquet(parquet)
    job.report_progress(f"downloading {year}")
    url = f"{ARCHIVE_URL}Kelmarsh_SCADA_{year}_{ARCHIVES[year]}.zip"
    with TemporaryDirectory(dir=cache) as directory:
        path = Path(directory) / "scada.zip"
        # The URL is formed from the fixed HTTPS archive directory and year IDs above.
        with urlopen(url, timeout=30) as response, path.open("wb") as target:  # noqa: S310 (fixed HTTPS URL)
            while chunk := response.read(1024 * 1024):
                if job.is_canceled:
                    raise JobCanceledError
                target.write(chunk)
        job.report_progress(f"reading {year}")
        frame = read_archive(path)
        pending = path.with_suffix(".parquet")
        frame.write_parquet(pending)
        pending.replace(parquet)
        return frame


@shared_data
def read_sample(job: Job[pl.DataFrame, str]) -> pl.DataFrame:
    if SAMPLE.is_file():
        return pl.read_csv(
            SAMPLE,
            schema_overrides={
                TIME: pl.Datetime,
                WIND: pl.Float64,
                POWER: pl.Float64,
                AVAILABILITY: pl.Float64,
            },
        )
    return cached_year(job, 2016).filter(
        pl.col(TIME).dt.date().is_between(SAMPLE_START, SAMPLE_END)
    )


@shared_data
def read_full(job: Job[pl.DataFrame, str]) -> pl.DataFrame:
    return pl.concat(cached_year(job, year) for year in ARCHIVES)


def load_measurements(job: Job[pl.DataFrame, str], full: bool) -> pl.DataFrame:
    return read_full(job) if full else read_sample(job)


def main() -> None:
    run(KelmarshDashboard)


if __name__ == "__main__":
    main()
