"""Heat sink study: find the heat sink that keeps a component at 90 °C or under."""

from __future__ import annotations

import enum
import functools
import math

import attrs
import composeui as cui

from study import (
    INPUT_NAMES,
    LIMIT,
    Input,
    Limits,
    Outcome,
    Point,
    PointState,
    Study,
    Variation,
    compute,
    label_of,
    limits_of,
    value_text,
)
from thermal import HeatSink

MATERIALS = {"Aluminium": 200.0, "Copper": 390.0, "Steel": 50.0}
METAL, METAL_EDGE = "#94a3b8", "#475569"
COMPONENT, COMPONENT_EDGE = "#f97316", "#c2410c"
LIMIT_COLOR = "#dc2626"
DATA = {cui.OMIT: True}
AS_WIDE_AS_TEXT = {cui.STRETCH: 0}


# --- The heat sink ------------------------------------------------------------------------------


def _check_limits(row: cui.FormFloatInputView | cui.FormIntInputView, limits: Limits) -> None:
    """Show under `row` why its value is refused, as the user types."""
    row.set_validator(lambda: limits.check(row.value), row.text_edited)


def _number(cell: tuple[int, int], label: str, value: float) -> cui.FormFloatInputView:
    return cui.grid_cell(cell, cui.FormFloatInputView, label=label, value=value)


@cui.define_view
class HeatSinkFields(cui.GridView):
    """A row per field of `HeatSink`, of the same name."""

    conductivity: cui.FormComboBoxView[float] = cui.grid_cell(
        (0, 0), cui.FormComboBoxView, label="Material", values=MATERIALS, value=200.0
    )
    width: cui.FormFloatInputView = _number((0, 1), "Base width (mm)", 60)
    depth: cui.FormFloatInputView = _number((0, 2), "Base depth (mm)", 60)
    base_thickness: cui.FormFloatInputView = _number((0, 3), "Base thickness (mm)", 5)
    fin_count: cui.FormIntInputView = cui.grid_cell(
        (1, 0), cui.FormIntInputView, label="Fins", value=12
    )
    fin_thickness: cui.FormFloatInputView = _number((1, 1), "Fin thickness (mm)", 1)
    fin_height: cui.FormFloatInputView = _number((1, 2), "Fin height (mm)", 30)
    source_width: cui.FormFloatInputView = _number((1, 3), "Component width (mm)", 30)
    power: cui.FormFloatInputView = _number((2, 0), "Power (W)", 60)
    air_speed: cui.FormFloatInputView = _number((2, 1), "Air speed (m/s)", 2)
    air_temperature: cui.FormFloatInputView = _number((2, 2), "Air temperature (°C)", 25)


@cui.define_view
class HeatSinkForm(cui.FormView):
    """The heat sink, with its checks."""

    fields: HeatSinkFields = cui.child(HeatSinkFields)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        fields = self.fields
        for field in attrs.fields(HeatSink):
            if field.name != "conductivity":
                _check_limits(getattr(fields, field.name), limits_of(field.name))
        fins = (fields.fin_count, fields.fin_thickness, fields.width)
        self.add_validator(self._check_fins, *(row.text_edited for row in fins), rows=fins)
        component = (fields.source_width, fields.width)
        self.add_validator(
            self._check_component, *(row.text_edited for row in component), rows=component
        )

    def _check_fins(self) -> str | None:
        count, thickness = self.fields.fin_count.value, self.fields.fin_thickness.value
        width = self.fields.width.value
        if count is None or thickness is None or width is None or count * thickness < width:
            return None
        return f"{count:g} fins take {count * thickness:g} mm of the {width:g} mm base"

    def _check_component(self) -> str | None:
        source, width = self.fields.source_width.value, self.fields.width.value
        if source is None or width is None or source <= width:
            return None
        return "The component is wider than the base"

    def read(self) -> HeatSink | None:
        """Get the heat sink, or None while a check shows an error."""
        if not self.is_valid:
            return None
        names = [field.name for field in attrs.fields(HeatSink)]
        return HeatSink(**{name: getattr(self.fields, name).value for name in names})


def _box(left: float, bottom: float, right: float, top: float) -> list[tuple[float, float]]:
    return [(left, bottom), (right, bottom), (right, top), (left, top)]


@cui.define_view
class SectionView(cui.VerticalView):
    """The section of the heat sink, to scale, and its caption."""

    drawing: cui.DrawingView = cui.child(
        cui.DrawingView, description="Heat sink section", height=230
    )
    caption: cui.LabelView = cui.child(cui.LabelView, role=cui.TextRole.CAPTION)

    def show(self, sink: HeatSink) -> None:
        base, top = sink.base_thickness, sink.base_thickness + sink.fin_height
        metal = functools.partial(
            cui.PolygonShape,
            color=METAL_EDGE,
            fill=True,
            fill_color=METAL,
            weight=cui.LineWeight.LIGHT,
        )
        component = _box(
            (sink.width - sink.source_width) / 2,
            -(sink.width + top) / 30,  # its height is not an input: it is only for the eye
            (sink.width + sink.source_width) / 2,
            0,
        )
        pitch = sink.width / sink.fin_count
        starts = [pitch * number + sink.gap / 2 for number in range(sink.fin_count)]
        self.drawing.shapes = [
            metal(_box(0, 0, sink.width, base)),
            *(metal(_box(start, base, start + sink.fin_thickness, top)) for start in starts),
            cui.PolygonShape(
                component,
                color=COMPONENT_EDGE,
                fill=True,
                fill_color=COMPONENT,
                weight=cui.LineWeight.LIGHT,
            ),
        ]
        self.caption.text = (
            f"{sink.fin_count:g} fins, gap {sink.gap:g} mm, height {sink.fin_height:g} mm"
        )


@cui.define_view
class HeatSinkPanel(cui.HorizontalView):
    """The form of the heat sink, and its drawing, which follows it."""

    form: HeatSinkForm = attrs.field(default=cui.child(HeatSinkForm), metadata={cui.STRETCH: 2})
    section: SectionView = cui.child(SectionView)

    @cui.reactive
    def show_section(self) -> None:
        sink = self.form.read()
        if sink is not None:
            self.section.show(sink)


# --- The study ----------------------------------------------------------------------------------


@cui.define_view
class VariationRow(cui.HorizontalView):
    """The fields of an input that varies."""

    #: what starts the labels: "First" or "Second"
    place: str = attrs.field(default="", metadata={cui.OMIT: True})
    varied: cui.FormComboBoxView[Input | None] = attrs.field(
        default=cui.child(cui.FormComboBoxView, values={label_of(one): one for one in Input}),
        metadata={cui.STRETCH: 2},
    )
    low: cui.FormFloatInputView = cui.child(cui.FormFloatInputView)
    high: cui.FormFloatInputView = cui.child(cui.FormFloatInputView)
    count: cui.FormIntInputView = cui.child(cui.FormIntInputView)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.varied.label = f"{self.place} input"
        self.low.label = f"{self.place} from"
        self.high.label = f"{self.place} to"
        self.count.label = f"{self.place} values"

    def read(self) -> Variation | None:
        if self.varied.value is None:
            return None
        return Variation(self.varied.value, self.low.value, self.high.value, self.count.value)


@cui.define_view
class StudyForm(cui.VerticalView):
    """What varies in the study."""

    first: VariationRow = cui.child(VariationRow, place="First")
    second: VariationRow = cui.child(VariationRow, place="Second")

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.first.varied.value = Input.FINS
        self.first.low.value, self.first.high.value, self.first.count.value = 4, 40, 19
        self.second.varied.values = {**self.second.varied.values, "None": None}
        self.second.varied.value = Input.FIN_THICKNESS
        self.second.low.value, self.second.high.value, self.second.count.value = 0.5, 2, 16

    def plan(self, sink: HeatSink) -> Study:
        """Make the study asked, or raise a `ValueError` that says why it can't start."""
        first = self.first.read()
        assert first is not None  # only the second input can be "None"
        return Study.plan(sink, first, self.second.read())


class Status(enum.Enum):
    READY = "Ready"
    RUNNING = "Running"
    STOPPED = "Stopped"
    FINISHED = "Finished"


@cui.define_view
class RunnerLine(cui.HorizontalView):
    vertical_align = cui.Align.CENTER

    run: cui.ButtonView = cui.child(cui.ButtonView, text="Run")
    stop: cui.ButtonView = cui.child(
        cui.ButtonView, text="Stop", variant=cui.ButtonVariant.SECONDARY
    )
    resume: cui.ButtonView = cui.child(
        cui.ButtonView, text="Continue", variant=cui.ButtonVariant.SECONDARY
    )
    status: cui.LabelView = attrs.field(default=cui.child(cui.LabelView), metadata=AS_WIDE_AS_TEXT)
    progress: cui.ProgressBarView = cui.child(cui.ProgressBarView)
    count: cui.LabelView = attrs.field(default=cui.child(cui.LabelView), metadata=AS_WIDE_AS_TEXT)


@cui.define_view
class StudyRunner(cui.VerticalView):
    """The study: its buttons, its status, how much of it is over, and why it can't start."""

    line: RunnerLine = cui.child(RunnerLine)
    refusal: cui.LogView = cui.child(cui.LogView)

    #: the study shown, and the outcomes of its first points: data, which no widget shows itself
    study: Study | None = attrs.field(default=None, on_setattr=attrs.setters.NO_OP, metadata=DATA)
    outcomes: tuple[Outcome, ...] = attrs.field(
        default=(), on_setattr=attrs.setters.NO_OP, metadata=DATA
    )

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.solver = self.build_task(compute)
        self.solver.progress_reported.connect(self._add_outcomes)
        self.solver.failed.connect(self._show_failure)
        self.solver.disables(self.line.run)
        self.solver.disables(self.line.resume, enabled_if=lambda: self.status is Status.STOPPED)
        self.solver.cancel_with(self.line.stop)
        self.line.resume.clicked.connect(self._resume)

    @property
    def status(self) -> Status:
        if self.study is None:
            return Status.READY
        if self.solver.is_running:
            return Status.RUNNING
        return Status.FINISHED if len(self.outcomes) == self.study.total else Status.STOPPED

    def start(self, study: Study) -> None:
        """Replace the study shown with a new one, and compute it."""
        self.study, self.outcomes = study, ()
        self.solver.start(study, 0)

    def refuse(self, reason: str) -> None:
        self.refusal.log_message = f"The study can't start. {reason}."

    def forget_refusal(self) -> None:
        self.refusal.log_message = ""

    def _resume(self) -> None:
        assert self.study is not None
        self.solver.start(self.study, len(self.outcomes))

    def _add_outcomes(self, outcomes: list[Outcome]) -> None:
        self.outcomes = (*self.outcomes, *outcomes)

    def _show_failure(self, error: Exception, *, main_view: cui.MainView) -> None:
        if not isinstance(error, cui.JobCanceledError):  # not the user's Stop
            main_view.notify(str(error), cui.LogType.ERROR)

    @cui.reactive
    def show_state(self) -> None:
        self.line.status.text = f"Status: {self.status.value}"
        self.line.progress.is_visible = self.line.count.is_visible = self.study is not None
        if self.study is not None:
            over, total = len(self.outcomes), self.study.total
            self.line.progress.maximum, self.line.progress.value = total, over
            self.line.count.text = f"{over} / {total} points"


# --- The results --------------------------------------------------------------------------------


@cui.define_view
class SummaryView(cui.HorizontalView):
    """The three texts that sum up the points computed."""

    coolest: cui.LabelView = attrs.field(
        default=cui.child(cui.LabelView), metadata={cui.STRETCH: 2}
    )
    under: cui.LabelView = cui.child(cui.LabelView)
    failed: cui.LabelView = cui.child(cui.LabelView)

    def show(self, study: Study, points: list[Point]) -> None:
        done = [(point.highest, point) for point in points if point.highest is not None]
        self.is_visible = len(done) > 0
        if len(done) == 0:
            return
        lowest, coolest = min(done, key=lambda one: one[0])
        inputs = value_text(study.inputs[0], coolest.first)
        if coolest.second is not None:
            inputs += f", {value_text(study.inputs[1], coolest.second)}"
        self.coolest.text = f"Coolest: {lowest:.1f} °C ({inputs})"
        self.under.text = f"At 90 °C or under: {sum(highest <= LIMIT for highest, _ in done)}"
        self.failed.text = f"Failed: {sum(point.state is PointState.FAILED for point in points)}"


def _curve(name: str, points: list[Point], color: str | None) -> cui.AnySeries:
    """Draw the points done; one that waits or failed is a gap."""
    x = [point.first for point in points]
    y = [math.nan if point.highest is None else point.highest for point in points]
    if sum(point.highest is not None for point in points) == 1:
        return cui.Series.scatter(name, x, y, color=color)  # the page draws no line of one point
    return cui.Series.line(name, x, y, color=color, style=cui.LineStyle.SOLID)


@cui.define_view
class ResultsTab(cui.TabPage):
    summary: SummaryView = cui.child(SummaryView, is_visible=False)
    chart: cui.ChartView = cui.child(
        cui.ChartView,
        y=cui.Axis("Highest temperature", unit="°C"),
        reference_lines=[cui.ReferenceLine(LIMIT, "Limit: 90 °C", color=LIMIT_COLOR)],
        height=400,
    )

    def start(self, study: Study) -> None:
        """Name the axis of a new study, and show it whole."""
        name, unit = INPUT_NAMES[study.inputs[0]]
        self.chart.x = cui.Axis(name, unit=unit)
        if len(study.inputs) > 1:
            self.chart.title = f"A curve per value of {label_of(study.inputs[1])}"
        else:
            self.chart.title = ""
        self.chart.region, self.chart.hidden_series = None, []

    def show(self, study: Study, points: list[Point]) -> None:
        self.summary.show(study, points)
        curves: dict[float | None, list[Point]] = {}
        for point in points:
            curves.setdefault(point.second, []).append(point)
        # up to green alone: the yellow of the scale's end doesn't read on a light page
        scale = cui.ColorScale.sequential(low=0, high=len(curves) * 1.2)
        self.chart.series = [
            _curve("Highest temperature" if second is None else f"{second:g}", curve, color)
            for (second, curve), color in zip(
                curves.items(), map(scale.color, range(len(curves))), strict=True
            )
        ]


@cui.define_view
class PointsTab(cui.TabPage):
    download: cui.DownloadView = cui.child(
        cui.DownloadView, text="Download CSV", filename="points.csv", media_type="text/csv"
    )
    table: cui.SourceTableView = cui.child(
        cui.SourceTableView,
        column_formats={"first": "g", "second": "g", "highest": ".2f"},
        export_filename=None,  # the file has the names of the model's fields: `download`
        max_height=480,
    )

    def start(self, study: Study) -> None:
        """Show the columns of a new study."""
        varied = zip(("first", "second"), map(label_of, study.inputs), strict=False)
        headers = {"highest": "Highest (°C)", "state": "State", "error": "Error"}
        self.table.source = cui.ListSource(
            Point, {"number": "Point", **dict(varied), **headers}, id_field="number"
        )

    def show(self, points: list[Point]) -> None:
        assert isinstance(self.table.source, cui.ListSource)
        self.table.source.records = points


# --- The app ------------------------------------------------------------------------------------


@cui.define_view
class FormTab(cui.TabPage):
    sink: HeatSinkPanel = cui.child(HeatSinkPanel)
    study: StudyForm = cui.child(StudyForm)


@cui.define_view
class StudyTabs(cui.TabView):
    form: FormTab = cui.child(FormTab, title="Form")
    results: ResultsTab = cui.child(ResultsTab, title="Results")
    points: PointsTab = cui.child(PointsTab, title="Points")


@cui.define_view
class HeatSinkMainView(cui.MainView):
    app_title = "Heat sink study"
    has_file_menu = False
    width = cui.PageWidth.FULL

    runner: StudyRunner = cui.child(StudyRunner)
    tabs: StudyTabs = cui.child(StudyTabs)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.runner.line.run.clicked.connect(self._run)
        self.tabs.points.download.enabled_if = lambda: self.runner.study is not None
        self.tabs.points.download.content = self._make_csv
        # a refusal goes away at the next change of a field
        form = self.tabs.form
        for row in (
            *form.sink.form.field_rows,
            *form.study.first.children_views,
            *form.study.second.children_views,
        ):
            if isinstance(row, cui.FormComboBoxView):
                row.value_changed.connect(self.runner.forget_refusal)
            elif isinstance(row, (cui.FormFloatInputView, cui.FormIntInputView)):
                row.text_edited.connect(self.runner.forget_refusal)

    def _run(self) -> None:
        self.tabs.form.sink.form.check()
        sink = self.tabs.form.sink.form.read()
        if sink is None:
            self.runner.refuse("Correct the heat sink first: its form says what is wrong")
            return
        try:
            study = self.tabs.form.study.plan(sink)
        except ValueError as error:
            self.runner.refuse(str(error))
            return
        self.runner.forget_refusal()
        self.tabs.results.start(study)
        self.tabs.points.start(study)
        self.runner.start(study)

    def _make_csv(self) -> bytes:
        assert self.runner.study is not None
        return self.runner.study.csv(self.runner.outcomes)

    @cui.reactive
    def show_results(self) -> None:
        study = self.runner.study
        if study is not None:
            points = study.points(self.runner.outcomes)
            self.tabs.results.show(study, points)
            self.tabs.points.show(points)


if __name__ == "__main__":
    cui.run(HeatSinkMainView)
