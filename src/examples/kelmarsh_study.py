# /// script
# requires-python = ">=3.9"
# dependencies = ["attrs", "composeui[web]>=0.4.0", "polars>=1.36.1", "typing-extensions>=4.12"]
#
# [tool.uv.sources.composeui]
# git = "https://github.com/ehmoussi/composeui.git"
# rev = "4e9c5ed61bd6cfe9976d9853f03786b95b88a2eb"
# ///
"""Review wind turbine underproduction and save annotations in a Kelmarsh study."""

from __future__ import annotations

from datetime import datetime
from importlib import import_module
from pathlib import Path
from typing import TYPE_CHECKING, Optional, cast

import attrs
import polars as pl
from typing_extensions import override

from composeui.core.application import run
from composeui.core.dashboard import DashboardView, bar_chart, fill_filters, filtered
from composeui.core.reactivity import reactive
from composeui.core.sqlitemodel import (
    DatabaseModel,
    SqliteDatabase,
    SqliteTable,
    as_parameters,
    per_session,
    table,
)
from composeui.core.translation import T
from composeui.core.view import (
    OMIT,
    ActionView,
    Axis,
    ChartView,
    Column,
    DialogKind,
    DialogView,
    DownloadView,
    FormView,
    HorizontalView,
    LabelRowComboBoxView,
    LabelRowInputView,
    LabelRowTextAreaView,
    LabelView,
    LanguageMenu,
    MapView,
    Menu,
    MetricView,
    PageNavigation,
    PageView,
    PageWidth,
    RecordTableView,
    Router,
    Scale,
    SourceTableView,
    TypedFormDialogView,
    VerticalView,
    child,
    define_view,
)

if TYPE_CHECKING:
    import argparse

    from composeui.core.jobs import Job

if TYPE_CHECKING or __package__:
    from examples import kelmarsh
else:
    kelmarsh = import_module("kelmarsh")

WIND = kelmarsh.WIND
POWER = kelmarsh.POWER
TIME = kelmarsh.TIME
TURBINE = kelmarsh.TURBINE
AVAILABILITY = kelmarsh.AVAILABILITY
END = "End"
EXPECTED = "Expected"
MINIMUM_REFERENCE_KW = 100
MINIMUM_AVAILABLE = 0.95
MINIMUM_POWER_RATIO = 0.60
MINIMUM_READINGS = 3
SEVERITIES: dict[str, str] = {T("Low"): "low", T("Medium"): "medium", T("High"): "high"}
SEVERITY_LABELS = {code: label for label, code in SEVERITIES.items()}


@attrs.frozen
class Period:
    turbine: str
    start: datetime
    end: datetime
    wind: float
    observed: float
    expected: float

    @property
    def key(self) -> str:
        return f"{self.turbine}/{self.start.isoformat()}"


def underproduction(frame: pl.DataFrame) -> pl.DataFrame:
    """Find runs of at least three low-power readings, with no gaps, per turbine."""
    measurements = (
        frame.lazy()
        .select(TURBINE, TIME, WIND, POWER, AVAILABILITY)
        .drop_nulls([WIND, POWER])
        .with_columns(band=pl.col(WIND).floor())
    )
    reference = (
        measurements.filter(pl.col(AVAILABILITY) >= MINIMUM_AVAILABLE)
        .group_by(TURBINE, "band")
        .agg(pl.col(POWER).median().alias(EXPECTED))
        .filter(pl.col(EXPECTED) >= MINIMUM_REFERENCE_KW)
    )
    return (
        measurements.join(reference, on=[TURBINE, "band"])
        .filter(pl.col(POWER) < MINIMUM_POWER_RATIO * pl.col(EXPECTED))
        .sort(TURBINE, TIME)
        # A normal or missing reading leaves a gap after filtering.
        .with_columns(
            run=(
                (pl.col(TIME).diff() != pl.duration(minutes=10)).fill_null(value=True).cum_sum()
            ).over(TURBINE)
        )
        .group_by(TURBINE, "run")
        .agg(
            pl.col(TIME).min(),
            (pl.col(TIME).max() + pl.duration(minutes=10)).alias(END),
            pl.col(WIND).mean(),
            pl.col(POWER).mean(),
            pl.col(EXPECTED).mean(),
            pl.len().alias("readings"),
        )
        .filter(pl.col("readings") >= MINIMUM_READINGS)
        .select(TURBINE, TIME, END, WIND, POWER, EXPECTED)
        .sort(TIME, TURBINE, descending=[True, False])
        .collect()
    )


@attrs.frozen(eq=False)
class Measurements:
    frame: pl.DataFrame
    periods: pl.DataFrame
    full: bool


def load_study_measurements(job: Job[Measurements, str], full: bool) -> Measurements:
    # The dashboard loader uses this job only for progress and cancellation.
    frame = kelmarsh.load_measurements(cast("Job[pl.DataFrame, str]", job), full)
    return Measurements(frame, underproduction(frame), full)


@attrs.frozen
class Annotation:
    period: str
    cause: str
    severity: str
    comment: str
    dismissed: bool = False


class Annotations(SqliteTable):
    create = """
        CREATE TABLE annotation (
            period TEXT PRIMARY KEY NOT NULL,
            cause TEXT NOT NULL,
            severity TEXT NOT NULL CHECK (severity IN ('', 'low', 'medium', 'high')),
            comment TEXT NOT NULL,
            dismissed INTEGER NOT NULL CHECK (dismissed IN (0, 1)),
            CHECK (dismissed = 1 OR (severity <> '' AND trim(cause) <> ''))
        );
    """

    def annotations(self) -> dict[str, Annotation]:
        annotations = self.fetch(Annotation, "SELECT * FROM annotation")
        return {annotation.period: annotation for annotation in annotations}

    def save(self, annotation: Annotation) -> None:
        with self.connection() as db:
            db.execute(
                """
                INSERT INTO annotation VALUES (:period, :cause, :severity, :comment, :dismissed)
                ON CONFLICT(period) DO UPDATE SET cause = excluded.cause,
                    severity = excluded.severity, comment = excluded.comment,
                    dismissed = excluded.dismissed
                """,
                as_parameters(annotation),
            )

    def dismiss(self, period: str) -> None:
        with self.connection() as db:
            db.execute(
                """
                INSERT INTO annotation VALUES (?, '', '', '', 1)
                ON CONFLICT(period) DO UPDATE SET dismissed = 1
                """,
                (period,),
            )


class StudyDatabase(SqliteDatabase):
    annotations = table(Annotations)


class KelmarshStudyModel(DatabaseModel):
    study = per_session(StudyDatabase, data_name="annotations.sqlite")


@define_view
class StudyFilters(kelmarsh.Filters):
    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        # Open can restore the turbine keys before the measurements arrive.
        self.turbines.values = {name: name for name in kelmarsh.POSITIONS}
        self.turbines.selected = list(kelmarsh.POSITIONS)


@define_view
class OverviewPage(PageView):
    route = "overview"
    page_title = T("Overview")
    page_section = T("Measurements")
    width = PageWidth.WIDE

    metrics: kelmarsh.Metrics = attrs.Factory(kelmarsh.Metrics)
    daily: ChartView = child(
        ChartView,
        title=T("Daily production"),
        x=Axis(T("Date (UTC)"), scale=Scale.TIME),
        y=Axis(T("Energy"), unit="MWh"),
        height=250,
    )
    wind: ChartView = bar_chart(
        T("Wind speed distribution"),
        kelmarsh.WIND_BINS,
        x=Axis(T("Wind speed (m/s)")),
        y=Axis(T("Measurements")),
        height=250,
    )
    locations: MapView = child(MapView, title=T("Selected turbines"), height=250)


@define_view
class PowerPage(PageView):
    route = "power"
    page_title = T("Power curve")
    page_section = T("Measurements")
    width = PageWidth.WIDE

    curve: ChartView = child(
        ChartView,
        title=T("Measured power"),
        x=Axis(T("Wind speed (m/s)")),
        y=Axis(T("Power (kW)")),
        height=280,
    )
    download_rows: DownloadView = child(
        DownloadView, text=T("Download filtered CSV"), filename="kelmarsh.csv"
    )
    table: SourceTableView = child(SourceTableView, export_filename="kelmarsh.csv")


@attrs.frozen
class Anomaly:
    period: Period
    severity: str
    cause: str
    comment: str

    @property
    def turbine(self) -> str:
        return self.period.turbine

    @property
    def start(self) -> str:
        return self.period.start.isoformat(sep=" ", timespec="minutes")


@define_view
class AnomalyMenu(Menu):
    annotate: ActionView = child(ActionView, text=T("Annotate"))
    dismiss: ActionView = child(ActionView, text=T("Dismiss"))


@define_view
class AnomalyDetail(VerticalView):
    summary: LabelView = attrs.Factory(LabelView)
    cause: LabelView = attrs.Factory(LabelView)
    comment: LabelView = attrs.Factory(LabelView)


@define_view
class AnomalyTable(RecordTableView[Anomaly]):
    row_menu: Optional[Menu] = child(AnomalyMenu)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.menu.annotate.triggered.connect(self._annotate)
        self.menu.dismiss.triggered.connect(self._dismiss)

    @property
    def menu(self) -> AnomalyMenu:
        return cast("AnomalyMenu", self.row_menu)

    def _annotate(self, *, main_view: KelmarshStudy) -> None:
        if (row := self.menu_row) is not None:
            main_view.edit_annotation(self.records[row].period)

    def _dismiss(self, *, main_view: KelmarshStudy) -> None:
        if (row := self.menu_row) is not None:
            main_view.confirm_dismissal(self.records[row].period)

    @override
    def detail_key(self, record: Anomaly) -> str:
        return record.period.key

    @override
    def detail_text(self, record: Anomaly) -> str:
        return f"{record.cause} {record.comment}"

    @override
    def build_detail(self, record: Anomaly) -> AnomalyDetail:
        detail = AnomalyDetail()
        period = record.period
        detail.summary.text = self.tr(
            "Ends at {end} UTC. Mean wind {wind:.1f} m/s. Mean power {power:.0f} kW"
            " (expected {expected:.0f} kW)."
        ).format(
            end=period.end.isoformat(sep=" ", timespec="minutes"),
            wind=period.wind,
            power=period.observed,
            expected=period.expected,
        )
        detail.cause.text = record.cause
        detail.cause.is_visible = bool(record.cause)
        detail.comment.text = record.comment
        detail.comment.is_visible = bool(record.comment)
        return detail


@define_view
class AnomaliesPage(PageView):
    route = "anomalies"
    page_title = T("Anomalies")
    page_section = T("Review")
    width = PageWidth.WIDE

    instructions: LabelView = child(
        LabelView,
        text=T("Expand a row to see the readings and review the anomaly."),
    )
    table: AnomalyTable = child(
        AnomalyTable,
        columns=[
            Column("turbine", T("Turbine"), sortable=True),
            Column("start", T("Start (UTC)"), sortable=True),
            Column("severity", T("Severity"), sortable=True, filterable=True),
            Column("cause", T("Cause"), sortable=True),
        ],
    )


@define_view
class ReviewTotals(HorizontalView):
    unreviewed: MetricView = child(MetricView, label=T("To review"))
    annotated: MetricView = child(MetricView, label=T("Annotated"))
    dismissed: MetricView = child(MetricView, label=T("Dismissed"))


@define_view
class ReportPage(PageView):
    route = "report"
    page_title = T("Report")
    page_section = T("Review")

    scope: LabelView = child(LabelView, text=T("Totals for the current filters."))
    totals: ReviewTotals = attrs.Factory(ReviewTotals)
    method: LabelView = child(
        LabelView,
        text=T(
            "An anomaly is at least 30 minutes below 60% of expected power. "
            "Expected power is the median for the turbine and wind speed band "
            "when the turbine was available."
        ),
    )


@define_view
class StudyPages(Router):
    # These pages display results derived from the measurements, filters and database. They
    # are listed above the filters, in the sidebar, grouped by their sections.
    navigation = PageNavigation.SIDE_LIST
    overview: OverviewPage = attrs.Factory(OverviewPage)
    power: PowerPage = attrs.Factory(PowerPage)
    anomalies: AnomaliesPage = attrs.Factory(AnomaliesPage)
    report: ReportPage = attrs.Factory(ReportPage)


@define_view
class AnnotationForm(FormView):
    cause: LabelRowInputView = child(LabelRowInputView, label=T("Cause"))
    severity: LabelRowComboBoxView[str] = child(
        LabelRowComboBoxView[str], label=T("Severity"), values=SEVERITIES
    )
    comment: LabelRowTextAreaView = child(LabelRowTextAreaView, label=T("Comment"))


@define_view
class AnnotationDialog(TypedFormDialogView[AnnotationForm]):
    form: AnnotationForm = attrs.Factory(AnnotationForm)
    title: str = T("Annotate the anomaly")
    accept_text: str = T("Save")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.add_check(self._check_annotation, self.form.cause.text_edited)
        self.add_check(self._check_severity, self.form.severity.value_changed)

    def _check_annotation(self) -> Optional[str]:
        return None if self.form.cause.text.strip() else self.tr("Enter a cause.")

    def _check_severity(self) -> Optional[str]:
        return None if self.form.severity.value else self.tr("Choose a severity.")


@define_view
class DismissDialog(DialogView):
    kind: DialogKind = DialogKind.CONFIRM
    title: str = T("Dismiss the anomaly")
    text: str = T("Remove this anomaly from the review list?")
    accept_text: str = T("Dismiss")
    is_destructive: bool = True


@define_view
class KelmarshStudy(DashboardView):
    app_title = T("Kelmarsh wind farm study")
    extension = ".kelmarsh"
    has_file_menu = True
    autosave = True
    translations_dir = Path(__file__).with_name("locales") / "kelmarsh_study"

    language_menu: LanguageMenu = attrs.Factory(LanguageMenu)
    filters: StudyFilters = child(StudyFilters, title=T("Filters"))
    pages: StudyPages = attrs.field(factory=StudyPages, metadata={OMIT: True})
    status: LabelView = attrs.field(factory=LabelView, metadata={OMIT: True})
    annotation: AnnotationDialog = attrs.field(factory=AnnotationDialog, metadata={OMIT: True})
    confirmation: DismissDialog = attrs.field(factory=DismissDialog, metadata={OMIT: True})
    # App state can trigger reactions without asking the main renderer to display it.
    full_archive: bool = attrs.field(default=False, on_setattr=attrs.setters.NO_OP)
    measurements: Optional[Measurements] = attrs.field(
        default=None, init=False, repr=False, on_setattr=attrs.setters.NO_OP, metadata={OMIT: True}
    )
    annotations: dict[str, Annotation] = attrs.field(
        factory=dict, init=False, on_setattr=attrs.setters.NO_OP, metadata={OMIT: True}
    )
    periods: list[Period] = attrs.field(
        factory=list, init=False, on_setattr=attrs.setters.NO_OP, metadata={OMIT: True}
    )

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.loader = self.jobs.task(load_study_measurements)
        self._has_started = False
        self._editing = ""
        self._dismissing = ""
        self.loaded.connect(self._study_loaded)
        self.annotation.accepting.connect(self._save_annotation)
        self.confirmation.accepted.connect(self._dismiss_anomaly)

    @override
    @classmethod
    def add_arguments(cls, parser: argparse.ArgumentParser) -> None:
        kelmarsh.KelmarshDashboard.add_arguments(parser)

    @override
    def apply_arguments(self, args: argparse.Namespace) -> None:
        if self.state_filepath is None:
            self.full_archive = args.full
        self._has_started = True
        self._load_measurements()

    def connect_model(self, model: KelmarshStudyModel) -> None:
        model.study.annotations.changed.connect(self._read_annotations, now=True)

    def _read_annotations(self, model: KelmarshStudyModel) -> None:
        self.annotations = model.study.annotations.annotations()

    def _study_loaded(self) -> None:
        self.annotation.is_visible = self.confirmation.is_visible = False
        self._editing = self._dismissing = ""
        if self._has_started:
            self._load_measurements()

    def _load_measurements(self) -> None:
        if self.measurements is not None and self.measurements.full == self.full_archive:
            fill_filters(self.filters, self.measurements.frame)
        else:
            # Opening or starting a study drops the app's jobs, including a pending load.
            self.measurements = None
            self.periods = []
            self.loader.start(self.full_archive)

    @reactive
    def take_measurements(self) -> None:
        if (result := self.loader.result) is not None:
            fill_filters(self.filters, result.frame)
            self.measurements = result

    @reactive
    def show_load_status(self) -> None:
        ready = self.measurements is not None
        self.status.is_visible = not ready
        self.pages.is_visible = ready
        if not ready:
            if self.loader.error is None:
                self.status.text = self.tr("Loading measurements…")
            else:
                self.status.text = self.tr("Could not load measurements: {error}").format(
                    error=self.loader.error
                )

    @reactive
    def show_measurements(self) -> None:
        if (measurements := self.measurements) is None:
            return
        overview, power = self.pages.overview, self.pages.power
        rows = filtered(measurements.frame, self.filters)
        kelmarsh.show_production(rows, overview.metrics, overview.daily, overview.wind)
        kelmarsh.show_power_curve(rows, power.curve)
        kelmarsh.show_measurement_rows(rows, power.table, power.download_rows)
        overview.locations.points = [
            kelmarsh.POSITIONS[name] for name in self.filters.turbines.selected
        ]
        periods = filtered(measurements.periods, self.filters)
        self.periods = [Period(*row) for row in periods.iter_rows()]

    @reactive
    def show_review(self) -> None:
        records = []
        annotated = dismissed = 0
        for period in self.periods:
            note = self.annotations.get(period.key)
            if note is None:
                records.append(Anomaly(period, self.tr("To review"), "", ""))
            elif note.dismissed:
                dismissed += 1
            else:
                annotated += 1
                severity = self.tr(SEVERITY_LABELS[note.severity])
                records.append(Anomaly(period, severity, note.cause, note.comment))
        self.pages.anomalies.table.records = records
        totals = self.pages.report.totals
        unreviewed = len(records) - annotated
        totals.unreviewed.value = str(unreviewed)
        # the anomalies left to review, on the page's entry too
        self.pages.anomalies.badge = str(unreviewed) if unreviewed > 0 else ""
        totals.annotated.value = str(annotated)
        totals.dismissed.value = str(dismissed)

    @override
    def retranslate(self) -> None:
        super().retranslate()
        self.show_review()

    def edit_annotation(self, period: Period) -> None:
        note = self.annotations.get(period.key)
        form = self.annotation.form
        form.cause.text = "" if note is None else note.cause
        form.severity.value = None if note is None else note.severity
        form.comment.text = "" if note is None else note.comment
        self._editing = period.key
        self.annotation.open()

    def confirm_dismissal(self, period: Period) -> None:
        self._dismissing = period.key
        self.confirmation.open()

    def _save_annotation(self, *, model: KelmarshStudyModel) -> None:
        form = self.annotation.form
        assert form.severity.value is not None  # The dialog checks it before accepting.
        with self.annotation.refusing(self.tr("Could not save the annotation: {error}")):
            model.study.annotations.save(
                Annotation(
                    self._editing, form.cause.text.strip(), form.severity.value, form.comment.text
                )
            )

    def _dismiss_anomaly(self, *, model: KelmarshStudyModel) -> None:
        with self.refusing(self.tr("Could not dismiss the anomaly: {error}")):
            model.study.annotations.dismiss(self._dismissing)


def main() -> None:
    run(KelmarshStudy, build_model=KelmarshStudyModel, setup_model=KelmarshStudy.connect_model)


if __name__ == "__main__":
    main()
