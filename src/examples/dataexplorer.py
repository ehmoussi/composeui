# /// script
# requires-python = ">=3.9"
# dependencies = [
#     "composeui[web] @ git+https://github.com/ehmoussi/composeui3.git@e7e2c1675c4704dac28dcda35977fd84286749ba",
#     "narwhals>=2.21.0", "numpy>=2.0", "pandas>=2.3.3", "polars>=1.36.1",
#     "pyarrow>=21.0.0", "typing-extensions>=4.15.0",
# ]
# ///
"""Profile a CSV or Parquet file, explore its rows, and export the filtered data.

Run ``uv run dataexplorer.py`` for the web. In the repository, run
``uv run python -m examples.dataexplorer --backend qt`` or
``uv run python -m examples.dataexplorer --backend textual``.
For a standalone copy, take the backend extra from the same Git revision as the script.
Add ``--engine pandas`` to read files with pandas instead of Polars.
Select "Load Kelmarsh sample" to try the explorer with wind farm data.
"""

from __future__ import annotations

import math
import shutil
import sys
from decimal import Decimal
from itertools import count
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, Any, Literal, NamedTuple, Optional
from urllib.request import urlopen

import narwhals.stable.v2 as nw
import numpy as np
import pandas as pd
import polars as pl
from typing_extensions import override

from composeui.core.application import run
from composeui.core.colorscale import ColorScale
from composeui.core.dashboard import DashboardView, read_frame
from composeui.core.dataframesource import DataFrameSource
from composeui.core.reactivity import reactive
from composeui.core.view import (
    Axis,
    ButtonView,
    ChartView,
    FileUploadView,
    HeatmapGrid,
    HeatmapView,
    HorizontalView,
    LabelRowComboBoxView,
    LabelView,
    MetricView,
    Series,
    SourceTableView,
    TableView,
    TabPage,
    TabView,
    UploadedFile,
    child,
    define_view,
)

if TYPE_CHECKING:
    import argparse

    from composeui.core.jobs import Job

SAMPLE = Path(__file__).with_name("kelmarsh-sample.csv.gz")
SAMPLE_URL = (
    "https://raw.githubusercontent.com/ehmoussi/composeui3/"
    "e7e2c1675c4704dac28dcda35977fd84286749ba/src/examples/kelmarsh-sample.csv.gz"
)
CORRELATION_COLUMNS = 20
CORRELATION_ROWS = 20_000
CORRELATION_MIN_PAIRS = 2
HISTOGRAM_BINS = 25
Engine = Literal["polars", "pandas"]


class Table(NamedTuple):
    """A file's rows, with the file they came from: a newer one may be on its way."""

    frame: nw.DataFrame[Any]
    file: UploadedFile
    source: DataFrameSource
    headers: dict[str, str]
    profile: list[list[str]]
    numeric: list[str]
    colors: dict[str, ColorScale]
    correlations: HeatmapGrid
    correlation_note: str


def sample_path() -> Path:
    if SAMPLE.is_file():
        return SAMPLE
    cache = Path.home() / ".cache" / "composeui" / "kelmarsh-8252025"
    cache.mkdir(parents=True, exist_ok=True)
    sample = cache / SAMPLE.name
    if not sample.is_file():
        with TemporaryDirectory(dir=cache) as directory:
            pending = Path(directory) / sample.name
            with urlopen(SAMPLE_URL, timeout=30) as response, pending.open("wb") as target:  # noqa: S310 (fixed HTTPS URL)
                shutil.copyfileobj(response, target)
            pending.replace(sample)
    return sample


def read_table(_job: Job[Table, int], file: UploadedFile | None, engine: Engine) -> Table:
    # Import both engines before jobs start: Narwhals checks their classes even
    # when it reads a frame from the other engine.
    backend = pl if engine == "polars" else pd
    if file is None:
        file = UploadedFile.of_path(sample_path())
        # Some sensors have no readings at the start of the sample.
        if engine == "polars":
            frame = nw.read_csv(str(file.path), backend=backend, infer_schema_length=None)
        else:
            frame = nw.read_csv(str(file.path), backend=backend)
    else:
        frame = read_frame(file.path, backend=backend)
    frame, headers = literal_headers(frame)
    source = DataFrameSource(frame.to_native(), headers)
    profile, numeric, colors = column_profile(frame, source)
    grid, note = correlations(frame, numeric, headers)
    return Table(frame, file, source, headers, profile, numeric, colors, grid, note)


def literal_headers(frame: nw.DataFrame[Any]) -> tuple[nw.DataFrame[Any], dict[str, str]]:
    # Polars treats some names as selectors, and the table source uses its own ID columns.
    names = frame.columns
    existing = set(names)
    indexes = count()
    aliases = {}
    for name in names:
        if (
            name == "*"
            or name.startswith("__composeui_")
            or (name.startswith("^") and name.endswith("$"))
        ):
            alias = f"column_{next(indexes)}"
            while alias in existing:
                alias = f"column_{next(indexes)}"
            aliases[name] = alias
    headers = {aliases.get(name, name): name for name in names}
    return (frame.rename(aliases) if aliases else frame), headers


def column_profile(
    frame: nw.DataFrame[Any],
    source: DataFrameSource,
) -> tuple[list[list[str]], list[str], dict[str, ColorScale]]:
    schema = frame.schema
    profile = []
    numeric = []
    colors = {}
    for column in source.columns:
        name = column.name
        dtype = schema[name]
        # pandas stores Parquet decimals as objects. The source resolves their value type.
        decimal_object = dtype == nw.Object and column.type is Decimal
        cell = nw.col(name)
        missing = cell.is_null()
        if dtype.is_float():
            missing = missing | cell.is_nan().fill_null(value=False)
        counts = missing.sum().alias("missing")
        if dtype.is_numeric() or decimal_object:
            values = nw.when(cell.cast(nw.Float64).is_finite()).then(cell)
            count, low, high, mean = frame.select(
                counts,
                values.min().alias("min"),
                values.max().alias("max"),
                values.mean().alias("mean"),
            ).row(0)
            numeric.append(name)
            if low is not None and high is not None and float(low) < float(high):
                colors[name] = ColorScale.sequential(low=float(low), high=float(high))
        else:
            count = frame.select(counts).item()
            low = high = mean = None
        profile.append(
            [
                column.header,
                "Decimal" if decimal_object else str(dtype),
                f"{int(count):,}",
                *map(stat_text, (low, high, mean)),
            ]
        )
    return profile, numeric, colors


def stat_text(value: float | None) -> str:
    return f"{value:.6g}" if value is not None and math.isfinite(value) else "—"


def correlations(
    frame: nw.DataFrame[Any], numeric: list[str], headers: dict[str, str]
) -> tuple[HeatmapGrid, str]:
    if len(numeric) < CORRELATION_MIN_PAIRS:
        return HeatmapGrid(), "At least two numeric columns are needed for correlations."
    names = numeric[:CORRELATION_COLUMNS]
    sample = frame.select(nw.col(*names).cast(nw.Float64))
    if len(sample) > CORRELATION_ROWS:
        sample = sample.sample(n=CORRELATION_ROWS, seed=0)
    # pandas computes Pearson correlations on the rows where both values are finite.
    coefficients = sample.to_pandas().corr(min_periods=CORRELATION_MIN_PAIRS).to_numpy()
    coefficients = np.where(np.isfinite(coefficients), coefficients, np.nan)
    note = (
        f"{len(names)} of {len(numeric)} numeric columns · {len(sample):,} of {len(frame):,} rows"
    )
    labels = [headers[name] for name in names]
    return HeatmapGrid(columns=labels, rows=labels, values=coefficients), note


def histogram(_job: Job[Optional[Series], int], table: Table, name: str | None) -> Series | None:
    if name is None:
        return None
    values = table.frame.get_column(name).cast(nw.Float64).to_numpy()
    values = values[np.isfinite(values)]
    if not len(values):
        return None
    low, high = float(values.min()), float(values.max())
    if low == high:
        margin = max(0.5, abs(low) * 0.01)
        limit = sys.float_info.max
        edges = [-min(limit, margin - low), min(limit, high + margin)]
    else:
        # Interpolate without subtracting endpoints that may be far apart.
        fractions = np.linspace(0, 1, num=HISTOGRAM_BINS + 1)
        edges = np.unique((1 - fractions) * low + fractions * high).tolist()
    counts, bounds = np.histogram(values, bins=edges)
    return Series.histogram(table.headers[name], bounds, counts)


def size_text(size: int) -> str:
    return f"{size / 1024:.1f} KiB" if size < 1024**2 else f"{size / 1024**2:.1f} MiB"


@define_view
class Summary(HorizontalView):
    rows: MetricView = child(MetricView, label="Rows")
    columns: MetricView = child(MetricView, label="Columns")
    size: MetricView = child(MetricView, label="Size")


@define_view
class Rows(TabPage):
    table: SourceTableView = child(SourceTableView, is_visible=False)


@define_view
class Profile(TabPage):
    table: TableView = child(TableView, headers=["Column", "Type", "Missing", "Min", "Max", "Mean"])


@define_view
class Distribution(TabPage):
    column: LabelRowComboBoxView[str] = child(LabelRowComboBoxView[str], label="Numeric column")
    note: LabelView = child(LabelView)
    chart: ChartView = child(ChartView, y=Axis("Rows"), height=300)


@define_view
class Correlations(TabPage):
    note: LabelView = child(LabelView)
    chart: HeatmapView = child(
        HeatmapView,
        color_scale=ColorScale.diverging(low=-1, high=1),
        legend_title="Pearson correlation",
        show_values=True,
        value_format="{:.2f}",
        height=400,
    )


@define_view
class Results(TabView):
    rows: Rows = child(Rows, title="Rows")
    profile: Profile = child(Profile, title="Column summary")
    distribution: Distribution = child(Distribution, title="Histogram")
    correlations: Correlations = child(Correlations, title="Correlations")


@define_view
class DataExplorerMainView(DashboardView):
    app_title = "Data explorer"
    # the frame stays in memory, and each session has its own: a public app sets this for its RAM
    max_upload_size = 50 * 1024 * 1024

    upload: FileUploadView = child(
        FileUploadView,
        extensions={"Data": (".csv", ".parquet")},
        drop_area=True,
        drop_text="Drop a CSV or Parquet file",
        browse_text="Choose a data file",
    )
    sample: ButtonView = child(ButtonView, text="Load Kelmarsh sample")
    status: LabelView = child(LabelView)
    summary: Summary = child(Summary, is_visible=False)
    results: Results = child(Results, is_visible=False)

    @property
    def table(self) -> SourceTableView:
        return self.results.rows.table

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.engine: Engine = "polars"
        self.loader = self.jobs.task(read_table, debounce=0.0)
        self.histogram = self.jobs.task(histogram, debounce=0.0)
        self.upload.uploaded.connect(self._read)
        self.sample.clicked.connect(self._read_sample)
        self.loader.finished.connect(self._show_table)
        self.results.distribution.column.value_changed.connect(self._plot)
        self.histogram.finished.connect(self._show_histogram)
        self.histogram.failed.connect(self._histogram_error)

    @override
    @classmethod
    def add_arguments(cls, parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--engine", choices=("polars", "pandas"), default="polars")
        parser.add_argument("--sample", action="store_true", help="Open the Kelmarsh sample.")

    @override
    def apply_arguments(self, args: argparse.Namespace) -> None:
        self.engine = args.engine
        if args.sample:
            self._read_sample()

    def _read(self, file: UploadedFile | None) -> None:
        self.loader.start_latest(file, self.engine)

    def _read_sample(self) -> None:
        self.upload.clear()
        self._read(None)

    @reactive
    def show_state(self) -> None:
        has_table = self.loader.has_result and self.loader.error is None
        self.summary.is_visible = has_table
        self.table.is_visible = has_table
        self.results.is_visible = has_table
        if self.loader.is_running:
            self.status.text = "Reading the file..."
        elif self.loader.error is not None:
            self.status.text = f"Can't read the file: {self.loader.error}"
        elif has_table:
            self.status.text = "Filter the rows, then export those shown as CSV."
        else:
            self.status.text = "Choose a CSV or Parquet file to explore."

    def _show_table(self, table: Table) -> None:
        frame, file = table.frame, table.file
        self.summary.rows.value = f"{len(frame):,}"
        self.summary.columns.value = str(len(frame.columns))
        self.summary.size.value = size_text(file.size)
        self.table.export_filename = f"{Path(file.name.removesuffix('.gz')).stem}-filtered.csv"
        self.table.source = None
        self.table.filters = {}
        self.table.search = ""
        self.table.sort_column = None
        self.table.sort_descending = False
        self.table.source = table.source
        self.table.filterable_columns = list(table.headers)
        self.table.column_colors = table.colors
        self.results.profile.table.rows = table.profile
        self.results.correlations.chart.grid = table.correlations
        self.results.correlations.chart.is_visible = bool(table.correlations.columns)
        self.results.correlations.note.text = table.correlation_note
        column = self.results.distribution.column
        column.value = None
        column.values = {table.headers[name]: name for name in table.numeric}
        column.value = next(iter(table.numeric), None)
        column.is_visible = bool(table.numeric)
        self._plot(column.value)

    def _plot(self, name: str | None) -> None:
        table = self.loader.result
        assert table is not None  # the column picker is shown after the file loads
        distribution = self.results.distribution
        distribution.chart.is_visible = False
        distribution.note.text = "Counting values..." if name is not None else ""
        self.histogram.start_latest(table, name)

    def _show_histogram(self, series: Series | None) -> None:
        distribution = self.results.distribution
        distribution.chart.is_visible = series is not None
        if series is None:
            distribution.chart.series = []
            distribution.note.text = "No finite numeric values to plot."
        else:
            distribution.chart.x = Axis(series.name)
            distribution.chart.series = [series]
            distribution.note.text = ""

    def _histogram_error(self, error: Exception) -> None:
        self.results.distribution.note.text = f"Can't plot the histogram: {error}"


def main() -> None:
    run(DataExplorerMainView)


if __name__ == "__main__":
    main()
