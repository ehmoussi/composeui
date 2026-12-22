# /// script
# requires-python = ">=3.9"
# dependencies = [
#     "composeui[report,web]>=0.5.0", "matplotlib>=3.9", "polars>=1.36.1",
#     "typing-extensions>=4.12",
# ]
#
# [tool.uv.sources.composeui]
# git = "https://github.com/ehmoussi/composeui.git"
# rev = "7b46cc9b7a5dd9699a1c9c13baf84e9587608797"
# ///
"""Give a notebook's analysis an app: the Gutenberg-Richter law of the world's earthquakes.

Run ``uv run analysis_app.py`` for the web, with ``analysis.py``, the notebook's functions, beside
it. The app calls them as they are, in a task, and shows one of their figures as an image. A click
on the chart chooses the magnitude from which the catalogue is complete, and a report keeps the
result.

The app reads the USGS catalogue (21 MB) beside the script, where ``application.py`` keeps it, or
else from the web at each start. Data from the U.S. Geological Survey, in the public domain
(https://earthquake.usgs.gov/).
"""

from __future__ import annotations

import io
import math
import zipfile
from importlib import import_module
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple, Optional
from urllib.request import urlopen

import polars as pl
from typing_extensions import override

import composeui as cui

if TYPE_CHECKING or __package__:
    from examples.earthquakes import analysis
else:
    analysis = import_module("analysis")

if TYPE_CHECKING:
    from matplotlib.figure import Figure

CATALOGUE = Path(__file__).with_name("earthquakes-catalogue.parquet")
CATALOGUE_URL = (
    "https://github.com/ehmoussi/composeui/releases/download/"
    "earthquakes-catalogue/earthquakes-catalogue.parquet"
)
YEARS = (1970, 2026)
WORLD = "World"
REPORT = """\
# Earthquakes: {region}, {first} to {last}

- Magnitude of completeness: {fit.completeness:.1f}
- Earthquakes of this magnitude or more: {fit.events:,}
- b-value: {b}
"""
FIGURES = """
![The law fitted to the counts](law.png)

![The b-value by magnitude of completeness](stability.png)
"""


class Study(NamedTuple):
    counts: pl.DataFrame
    fit: analysis.Fit
    stability: bytes  # the figure, as a PNG image
    report: str  # in Markdown


@cui.shared_data
def read_earthquakes(_job: cui.Job[pl.DataFrame]) -> pl.DataFrame:
    """Read the earthquakes once, for every session."""
    if CATALOGUE.is_file():
        return analysis.prepare(pl.read_parquet(CATALOGUE))
    with urlopen(CATALOGUE_URL, timeout=30) as response:  # noqa: S310 (fixed HTTPS URL)
        return analysis.prepare(pl.read_parquet(response.read()))


def study(
    _job: cui.Job[Study],
    earthquakes: pl.DataFrame,
    region: str,
    years: tuple[int, int],
    completeness: Optional[float],
) -> Study:
    """Run the notebook's functions; without a `completeness`, estimate it."""
    chosen = earthquakes.filter(pl.col("Year").is_between(*years))
    if region != WORLD:
        chosen = chosen.filter(pl.col("Region") == region)
    if chosen.is_empty():
        message = "no earthquake in this region and period"
        raise ValueError(message)
    counts = analysis.count_magnitudes(chosen)
    if completeness is None:
        completeness = analysis.estimate_completeness(counts)
    fit = analysis.fit_law(chosen, completeness)
    stability = png(analysis.draw_stability(chosen, fit))
    report = REPORT.format(region=region, first=years[0], last=years[1], b=b_text(fit), fit=fit)
    return Study(counts, fit, stability, report)


def png(figure: Figure) -> bytes:
    content = io.BytesIO()
    figure.savefig(content, format="png")
    return content.getvalue()


def b_text(fit: analysis.Fit) -> str:
    return "—" if math.isnan(fit.b) else f"{fit.b:.3f} ± {fit.error:.3f}"


@cui.define_view
class Parameters(cui.SidebarView):
    region: cui.FormComboBoxView[str] = cui.child(
        cui.FormComboBoxView[str], label="Region", values={WORLD: WORLD}, value=WORLD
    )
    years: cui.FormRangeSliderView = cui.child(
        cui.FormRangeSliderView, label="Years", minimum=YEARS[0], maximum=YEARS[1], value=YEARS
    )
    completeness: cui.FormFloatSliderView = cui.child(
        cui.FormFloatSliderView,
        label="Magnitude of completeness",
        minimum=analysis.LOWEST,
        maximum=analysis.HIGHEST,
        step=analysis.STEP,
    )


@cui.define_view
class Metrics(cui.HorizontalView):
    events: cui.MetricView = cui.child(cui.MetricView, label="Earthquakes used")
    b: cui.MetricView = cui.child(cui.MetricView, label="b-value")


@cui.define_view
class LawTab(cui.TabPage):
    chart: cui.ChartView = cui.child(
        cui.ChartView,
        title="Choose where the counts start to follow a line",
        x=cui.Axis("Magnitude"),
        y=cui.Axis("Earthquakes", scale=cui.Scale.LOG),
        height=320,
    )
    stability: cui.ImageView = cui.child(
        cui.ImageView, description="The b-value by magnitude of completeness"
    )


@cui.define_view
class ReportTab(cui.TabPage):
    download: cui.DownloadView = cui.child(
        cui.DownloadView, text="Download the report", filename="earthquakes.zip"
    )
    text: cui.MarkdownView = cui.child(cui.MarkdownView)


@cui.define_view
class Results(cui.TabView):
    law: LawTab = cui.child(LawTab, title="Gutenberg-Richter")
    report: ReportTab = cui.child(ReportTab, title="Report")


@cui.define_view
class AnalysisApp(cui.DashboardView):
    app_title = "Earthquake analysis"

    parameters: Parameters = cui.child(Parameters, title="Parameters")
    loading: cui.LabelView = cui.child(cui.LabelView)
    status: cui.LabelView = cui.child(cui.LabelView)
    metrics: Metrics = cui.child(Metrics)
    results: Results = cui.child(Results)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.loader = self.jobs.task(read_earthquakes)
        self.study = self.jobs.task(study)
        self.loader.show_state(self.loading, loading_text="Reading the catalogue...")
        self.study.show_state(self.status, views=[self.metrics, self.results], loading_text="")
        self.loaded.connect(self._load)
        self.loader.finished.connect(self._show_regions)
        self.study.finished.connect(self.show_study)
        self.parameters.region.value_changed.connect(self._estimate)
        self.parameters.years.value_changed.connect(self._estimate)
        self.parameters.completeness.value_changed.connect(self._start)
        self.results.law.chart.clicked.connect(self._choose)
        self.results.report.download.content = self.report_files
        self.results.report.download.enabled_if = lambda: self.study.has_result

    def _load(self) -> None:
        self.loader.start()

    def _show_regions(self, earthquakes: pl.DataFrame) -> None:
        active = earthquakes["Region"].value_counts().top_k(20, by="count")["Region"]
        region = self.parameters.region
        region.values = {name: name for name in [WORLD, *active]}
        region.value = region.value or WORLD  # none when a session wakes: its list was short
        self._estimate()

    def _estimate(self) -> None:
        self._start(None)

    def _choose(self, magnitude: float) -> None:
        self._start(round(min(max(magnitude, analysis.LOWEST), analysis.HIGHEST), 1))

    def _start(self, completeness: Optional[float]) -> None:
        if (earthquakes := self.loader.result) is not None:
            region = self.parameters.region.value or WORLD
            self.study.start_latest(earthquakes, region, self.parameters.years.value, completeness)

    def show_study(self, found: Study) -> None:
        counts, fit = found.counts, found.fit
        self.parameters.completeness.value = fit.completeness
        self.metrics.events.value = f"{fit.events:,}"
        self.metrics.b.value = b_text(fit)
        ends = [fit.completeness, counts["Magnitude"][-1]]
        chart = self.results.law.chart
        chart.series = [
            cui.Series.scatter("This magnitude or more", counts["Magnitude"], counts["Total"]),
            cui.Series.scatter("This magnitude", counts["Magnitude"], counts["Events"]),
            cui.Series.line("Law", ends, [10 ** (fit.a - fit.b * end) for end in ends]),
        ]
        chart.reference_lines = [cui.ReferenceLine(fit.completeness, vertical=True)]
        self.results.law.stability.image = found.stability
        self.results.report.text.text = found.report

    def report_files(self) -> bytes:
        found, files = self.study.result, io.BytesIO()
        assert found is not None  # the button is enabled with a result
        with zipfile.ZipFile(files, "w") as archive:
            archive.writestr("report.md", found.report + FIGURES)
            archive.writestr("law.png", png(analysis.draw_law(found.counts, found.fit)))
            archive.writestr("stability.png", found.stability)
        return files.getvalue()


def main() -> None:
    cui.run(AnalysisApp)


if __name__ == "__main__":
    main()
