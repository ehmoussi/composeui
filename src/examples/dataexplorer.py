# /// script
# requires-python = ">=3.9"
# dependencies = [
#     "composeui[web]>=0.5.0", "narwhals>=2.21.0", "polars>=1.36.1", "typing-extensions>=4.12",
# ]
#
# [tool.uv.sources.composeui]
# git = "https://github.com/ehmoussi/composeui.git"
# rev = "e55f70842eef67ee8725a2b3c971f4fe44316de9"
# ///
"""Profile a CSV or Parquet file: a summary of each column, a histogram, correlations, its rows.

Run ``uv run dataexplorer.py`` for the web, and add ``--local`` on your own computer, for files
of any size. For Qt and Textual, run
``uv run --with "composeui[pyside6]" dataexplorer.py --backend qt`` or
``uv run --with "composeui[tui]" dataexplorer.py --backend textual``. For pandas in place of
Polars, run ``uv run --with pandas --with pyarrow dataexplorer.py --engine pandas``.

"Open the earthquake catalogue" downloads the USGS catalogue beside the script the first time
(21 MB). Data from the U.S. Geological Survey, in the public domain
(https://earthquake.usgs.gov/).
"""

from __future__ import annotations

import math
import threading
from itertools import product
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, NamedTuple, Optional
from urllib.request import urlretrieve

import narwhals.stable.v2 as nw
from typing_extensions import override

from composeui.core.application import run
from composeui.core.colorscale import ColorScale
from composeui.core.dashboard import DashboardView, read_frame, show_frame
from composeui.core.histogram import histogram
from composeui.core.reactivity import reactive
from composeui.core.view import (
    Axis,
    ButtonView,
    ChartView,
    FileUploadView,
    FormComboBoxView,
    HeatmapGrid,
    HeatmapView,
    HorizontalView,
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

CATALOGUE = Path(__file__).with_name("earthquakes-catalogue.parquet")
CATALOGUE_URL = (
    "https://github.com/ehmoussi/composeui/releases/download/"
    "earthquakes-catalogue/earthquakes-catalogue.parquet"
)
BINS = 25
CORRELATED = 20  # the heatmap's most columns: more can't be read
_DOWNLOAD = threading.Lock()  # two sessions may ask for the catalogue at once
Engine = Literal["polars", "pandas"]


class Table(NamedTuple):
    """A file's rows and what the tabs show of them: `ranges` of finite numbers only."""

    frame: nw.DataFrame[Any]
    file: UploadedFile
    summary: list[list[str]]
    ranges: dict[str, tuple[float, float]]
    correlations: HeatmapGrid


def catalogue() -> UploadedFile:
    with _DOWNLOAD:
        if not CATALOGUE.is_file():  # once; a failed download leaves no catalogue
            part = CATALOGUE.with_suffix(".part")
            urlretrieve(CATALOGUE_URL, part)  # noqa: S310 (fixed HTTPS URL)
            part.replace(CATALOGUE)
    return UploadedFile.of_path(CATALOGUE)


def read_table(job: Job[Table, int], file: Optional[UploadedFile], engine: Engine) -> Table:
    file = catalogue() if file is None else file
    frame = read_frame(file.path, backend=engine)
    job.raise_if_canceled()  # a newer file replaced this one: stop before the long part
    summary, ranges = summarize(frame)
    return Table(frame, file, summary, ranges, correlations(frame, list(ranges)[:CORRELATED]))


def finite(name: str) -> nw.Expr:
    """Get a column's values as floats, None for a missing, NaN or infinite one."""
    values = nw.col(name).cast(nw.Float64)
    return nw.when(values.is_finite()).then(values).alias(name)


def summarize(frame: nw.DataFrame[Any]) -> tuple[list[list[str]], dict[str, tuple[float, float]]]:
    rows, ranges = [], {}
    for name, dtype in frame.schema.items():
        stats: list[Any] = [None, None, None]
        if dtype.is_numeric():
            values = finite(name)
            missing, *stats = frame.select(
                values.is_null().sum().alias("missing"),
                values.min().alias("min"),
                values.max().alias("max"),
                values.mean().alias("mean"),
            ).row(0)
            if missing < len(frame):  # a number at least
                ranges[name] = (stats[0], stats[1])
        else:
            missing = frame.select(nw.col(name).is_null().sum()).item()
        # no number: pandas gives NaN, Polars None
        texts = ("—" if value is None or math.isnan(value) else f"{value:.6g}" for value in stats)
        rows.append([name, str(dtype), f"{int(missing):,}", *texts])
    return rows, ranges


def correlations(frame: nw.DataFrame[Any], names: list[str]) -> HeatmapGrid:
    """Correlate each pair of `names`, on the rows where both values are finite."""
    if len(names) < 2:  # noqa: PLR2004 (a pair)
        return HeatmapGrid()
    values = frame.select(*(finite(name) for name in names))
    pairs = enumerate(product(names, repeat=2))
    found = values.select(*(nw.corr(a, b).alias(str(index)) for index, (a, b) in pairs)).row(0)
    grid = [found[start : start + len(names)] for start in range(0, len(found), len(names))]
    return HeatmapGrid(columns=names, rows=names, values=grid)


def size_text(size: int) -> str:
    return f"{size / 1024:.1f} KiB" if size < 1024**2 else f"{size / 1024**2:.1f} MiB"


@define_view
class Metrics(HorizontalView):
    rows: MetricView = child(MetricView, label="Rows")
    columns: MetricView = child(MetricView, label="Columns")
    size: MetricView = child(MetricView, label="Size")


@define_view
class Rows(TabPage):
    table: SourceTableView = child(SourceTableView)


@define_view
class Summary(TabPage):
    table: TableView = child(TableView, headers=["Column", "Type", "Missing", "Min", "Max", "Mean"])


@define_view
class Distribution(TabPage):
    column: FormComboBoxView[str] = child(FormComboBoxView[str], label="Column")
    chart: ChartView = child(ChartView, y=Axis("Rows"), height=300)


@define_view
class Correlations(TabPage):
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
    summary: Summary = child(Summary, title="Summary")
    distribution: Distribution = child(Distribution, title="Histogram")
    correlations: Correlations = child(Correlations, title="Correlations")


@define_view
class DataExplorerMainView(DashboardView):
    app_title = "Data explorer"
    # each session holds its file in memory (the catalogue: 86 MB with Polars): a public app
    # sets this for its RAM (no limit with --local)
    max_upload_size = 50 * 1024 * 1024

    upload: FileUploadView = child(
        FileUploadView,
        extensions={"Data": (".csv", ".parquet")},
        drop_area=True,
        drop_text="Drop a CSV or Parquet file",
        browse_text="Choose a data file",
    )
    catalogue: ButtonView = child(ButtonView, text="Open the earthquake catalogue")
    status: LabelView = child(LabelView)
    metrics: Metrics = child(Metrics)
    results: Results = child(Results)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self._engine: Engine = "polars"
        # a new file replaces the one being read, at once
        self.loader = self.jobs.task(read_table, debounce=0.0)
        self.upload.uploaded.connect(self._read)
        self.catalogue.clicked.connect(self._read_catalogue)

    @override
    @classmethod
    def add_arguments(cls, parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--engine", choices=("polars", "pandas"), default="polars")

    @override
    def apply_arguments(self, args: argparse.Namespace) -> None:
        self._engine = args.engine

    def _read(self, file: Optional[UploadedFile]) -> None:
        self.loader.start_latest(file, self._engine)

    def _read_catalogue(self) -> None:
        self.upload.clear()
        self._read(None)

    @reactive
    def show_state(self) -> None:
        has_table = self.loader.has_result and self.loader.error is None
        self.metrics.is_visible = self.results.is_visible = has_table
        if self.loader.is_running:
            self.status.text = "Reading the file..."
        elif self.loader.error is not None:
            self.status.text = f"Can't read the file: {self.loader.error}"
        elif has_table:
            self.status.text = "Filter the rows, then export those shown as CSV."
        else:
            self.status.text = "Choose a CSV or Parquet file, or open the earthquake catalogue."

    @reactive
    def show_table(self) -> None:
        if (table := self.loader.result) is None:
            return
        self.metrics.rows.value = f"{len(table.frame):,}"
        self.metrics.columns.value = str(len(table.frame.columns))
        self.metrics.size.value = size_text(table.file.size)
        rows = self.results.rows.table
        show_frame(rows, table.frame.to_native())
        rows.column_colors = {
            name: ColorScale.sequential(low=low, high=high)
            for name, (low, high) in table.ranges.items()
            if low < high
        }
        rows.export_filename = f"{Path(table.file.name).stem}-filtered.csv"
        self.results.summary.table.rows = table.summary
        self.results.correlations.chart.grid = table.correlations
        column = self.results.distribution.column
        column.values = {name: name for name in table.ranges}
        column.value = next(iter(table.ranges), None)

    @reactive
    def show_histogram(self) -> None:
        table, name = self.loader.result, self.results.distribution.column.value
        chart = self.results.distribution.chart
        if table is None or name is None:
            chart.series = []
            return
        low, high = table.ranges[name]
        if low == high:  # one value: bins around it, wider for a larger value
            low, high = low - abs(low) / 2 - 0.5, high + abs(high) / 2 + 0.5
        edges = [*(low + (high - low) * index / BINS for index in range(BINS)), high]
        values = table.frame.get_column(name).cast(nw.Float64).drop_nulls().to_native()
        chart.x = Axis(name)
        chart.series = [Series.histogram("Rows", edges, histogram(values, edges))]


def main() -> None:
    run(DataExplorerMainView)


if __name__ == "__main__":
    main()
