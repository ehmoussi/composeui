# /// script
# requires-python = ">=3.9"
# dependencies = ["attrs", "composeui[report,web]>=0.5", "numpy>=1.22", "typing-extensions>=4.12"]
#
# [tool.uv.sources.composeui]
# git = "https://github.com/ehmoussi/composeui.git"
# rev = "4e389447c1207f938dcfd62661ee19f14ca99d90"
# ///
"""Find the heat sink that keeps an electronic component under 90 °C.

Run ``uv run study.py`` for the web, with ``thermal.py``, the model, beside it. For Qt and Textual,
run ``uv run --with "composeui[pyside6]" study.py --backend qt`` or
``uv run --with "composeui[tui]" study.py --backend textual``.

The form describes a heat sink, and the table says what varies: a sweep of one input, a grid of two,
or a Monte-Carlo draw of the uncertain ones. A job computes the points and writes them to the
study's SQLite database. Stop keeps those computed, and Continue computes the others, also once the
study is saved and opened again.
"""

from __future__ import annotations

import enum
import io
import itertools
import math
import tempfile
import time
import zipfile
from importlib import import_module
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

import attrs
import numpy as np
from typing_extensions import assert_never, override

import composeui as cui

if TYPE_CHECKING or __package__:
    from examples.heatsink import thermal
else:
    thermal = import_module("thermal")

LIMIT = 90.0  # °C, the highest temperature that the component stands
MAX_POINTS = 2000
WRITE_EVERY = 1.0  # seconds between two writes: each one draws the results again
METAL_COLOR, COMPONENT_COLOR = "#94a3b8", "#dc2626"
MATERIALS = {"Aluminium (200 W/m/K)": 200.0, "Copper (390 W/m/K)": 390.0, "Steel (50 W/m/K)": 50.0}
#: the form's inputs, by their field of `thermal.HeatSink`; the first six can vary
INPUTS = {
    "fin_count": "Fins",
    "fin_thickness": "Fin thickness (mm)",
    "fin_height": "Fin height (mm)",
    "air_speed": "Air speed (m/s)",
    "air_temperature": "Air temperature (°C)",
    "power": "Power (W)",
    "width": "Base width (mm)",
    "depth": "Base depth (mm)",
    "base_thickness": "Base thickness (mm)",
    "source_width": "Component width (mm)",
}
VARIABLE = tuple(INPUTS)[:6]
#: the range of each input, without its low end
RANGES = dict.fromkeys(INPUTS, (0.0, 10_000.0))
RANGES.update(fin_count=(0, 200), air_temperature=(-273.15, 10_000))


class Kind(enum.Enum):
    GRID = "Sweep or grid"
    MONTE_CARLO = "Monte-Carlo"


class Law(enum.Enum):
    UNIFORM = "Uniform"
    NORMAL = "Normal"
    LOGNORMAL = "Lognormal"


class State(enum.Enum):
    WAITING = "Waiting"
    DONE = "Done"
    FAILED = "Failed"


@attrs.frozen
class Variation:
    """How an input varies: from `low` to `high`, which hold 95 % of a normal or lognormal law."""

    field: str
    low: float
    high: float
    count: int = 10  # the values of a sweep
    law: Law = Law.NORMAL
    varies: bool = False

    def values(self, kind: Kind, draws: int, random: np.random.Generator) -> list[float]:
        """Get the values of the grid's axis, or of the draws."""
        middle, spread = (self.low + self.high) / 2, (self.high - self.low) / 2 / 1.96
        if kind is Kind.GRID:
            values = np.linspace(self.low, self.high, self.count)
        elif self.law is Law.UNIFORM:
            values = random.uniform(self.low, self.high, draws)
        elif self.law is Law.NORMAL:
            values = random.normal(middle, spread, draws)
        elif self.law is Law.LOGNORMAL:
            low, high = math.log(self.low), math.log(self.high)
            values = random.lognormal((low + high) / 2, (high - low) / 2 / 1.96, draws)
        else:
            assert_never(self.law)
        if self.field == "fin_count":
            values = np.unique(values.round()) if kind is Kind.GRID else values.round()
        return [float(value) for value in values]


@attrs.frozen
class Point:
    """A heat sink to compute: the inputs that can vary, then what the model found."""

    id: int
    fin_count: int
    fin_thickness: float
    fin_height: float
    air_speed: float
    air_temperature: float
    power: float
    state: State = State.WAITING
    highest: Optional[float] = None  # °C
    error: str = ""

    def computed(self, sink: thermal.HeatSink) -> Point:
        inputs = {field: getattr(self, field) for field in VARIABLE}
        try:
            highest = thermal.solve(attrs.evolve(sink, **inputs)).highest
        except (ValueError, ArithmeticError) as error:  # e.g. fins that don't fit on the base
            return attrs.evolve(self, state=State.FAILED, error=str(error))
        return attrs.evolve(self, state=State.DONE, highest=highest)


@attrs.frozen
class Plan:
    """What the points were made from, for Continue, the results and the report."""

    kind: Kind = Kind.GRID
    sink: thermal.HeatSink = attrs.Factory(thermal.HeatSink)
    varied: list[str] = attrs.Factory(list[str])


def make_points(plan: Plan, variations: list[Variation], draws: int) -> list[Point]:
    """Get the points of `plan`; raise a `RefusedError` that says what to change."""
    if not 1 <= len(variations) <= (2 if plan.kind is Kind.GRID else len(VARIABLE)):
        msg = "check one or two inputs to vary, or any number of them for Monte-Carlo"
        raise cui.RefusedError(msg)
    for row in variations:
        least, most = RANGES[row.field]
        if plan.kind is Kind.MONTE_CARLO and row.law is Law.LOGNORMAL:
            least = 0
        if not least < row.low < row.high <= most or row.count not in range(2, MAX_POINTS + 1):
            limits = f"From must be over {least:g} and under To, To up to {most:g}"
            msg = f"{INPUTS[row.field]}: {limits}, with 2 to {MAX_POINTS} values"
            raise cui.RefusedError(msg)
    if plan.kind is Kind.MONTE_CARLO and draws not in range(2, MAX_POINTS + 1):
        msg = f"enter 2 to {MAX_POINTS} draws"
        raise cui.RefusedError(msg)
    random = np.random.default_rng(1)  # the same draws at each run
    axes = [variation.values(plan.kind, draws, random) for variation in variations]
    if plan.kind is Kind.GRID and math.prod(map(len, axes)) > MAX_POINTS:
        msg = f"the grid has more than {MAX_POINTS} points"
        raise cui.RefusedError(msg)
    rows = itertools.product(*axes) if plan.kind is Kind.GRID else zip(*axes)
    nominal = {field: getattr(plan.sink, field) for field in VARIABLE}
    return [
        Point(**{**nominal, **dict(zip(plan.varied, row)), "id": number})
        for number, row in enumerate(rows, 1)
    ]


class Points(cui.SqliteTable):
    create = """
        CREATE TABLE point (
            id INTEGER PRIMARY KEY,
            fin_count INTEGER NOT NULL, fin_thickness REAL NOT NULL, fin_height REAL NOT NULL,
            air_speed REAL NOT NULL, air_temperature REAL NOT NULL, power REAL NOT NULL,
            state TEXT NOT NULL CHECK (state IN ('Waiting', 'Done', 'Failed')),
            highest REAL,
            error TEXT NOT NULL,
            CHECK ((state = 'Done') = (highest IS NOT NULL))
        );
    """

    def all(self) -> list[Point]:
        return self.fetch(Point, "SELECT * FROM point ORDER BY id")

    def replace(self, points: list[Point]) -> None:
        with self.connection() as db:
            db.execute("DELETE FROM point")
            self.save(points)

    def save(self, points: list[Point]) -> None:
        with self.connection() as db:
            db.executemany(
                "INSERT OR REPLACE INTO point VALUES (:id, :fin_count, :fin_thickness, :fin_height,"
                " :air_speed, :air_temperature, :power, :state, :highest, :error)",
                [cui.as_parameters(point) for point in points],
            )


class StudyDatabase(cui.SqliteDatabase):
    points = cui.table(Points)


class StudyModel(cui.DatabaseModel):
    study = cui.per_session(StudyDatabase, data_name="points.sqlite")


def compute(
    job: cui.Job[None], model: StudyModel, sink: thermal.HeatSink, points: list[Point]
) -> None:  # in its thread
    computed: list[Point] = []
    written = time.monotonic()
    for point in points:
        computed.append(point.computed(sink))
        is_over = job.is_canceled or point is points[-1]
        if is_over or time.monotonic() - written >= WRITE_EVERY:
            model.study.points.save(computed)
            computed, written = [], time.monotonic()
            job.raise_if_canceled()  # only here, where Stop loses no point computed


def _rectangle(left: float, bottom: float, width: float, height: float, color: str) -> cui.Shape:
    right, top = left + width, bottom + height
    corners = [(left, bottom), (right, bottom), (right, top), (left, top)]
    return cui.PolygonShape(corners, color=color, fill=True, weight=cui.LineWeight.LIGHT)


def section(sink: thermal.HeatSink) -> list[cui.Shape]:
    """Draw the base, its fins, the component under it, and their dimensions."""
    width, base, thickness = sink.width, sink.base_thickness, sink.fin_thickness
    top, below, pitch = base + sink.fin_height, -width / 15, width / sink.fin_count
    left, component = (width - sink.source_width) / 2, f"{sink.source_width:g} mm, {sink.power:g} W"
    fins = [(number + 0.5) * pitch - thickness / 2 for number in range(sink.fin_count)]
    return [
        _rectangle(0, 0, width, base, METAL_COLOR),
        *(_rectangle(x, base, thickness, sink.fin_height, METAL_COLOR) for x in fins),
        _rectangle(left, below, sink.source_width, -below, COMPONENT_COLOR),
        cui.TextShape((width / 2, 2 * below), component, anchor=cui.TextAnchor.MIDDLE),
        cui.DimensionShape((0, 3 * below), (width, 3 * below), f"{width:g} mm"),
        cui.DimensionShape((width - below, base), (width - below, top), f"{sink.fin_height:g} mm"),
    ]


def _number(field: str) -> Any:
    value = getattr(thermal.HeatSink(), field)
    row = cui.FormIntInputView if field == "fin_count" else cui.FormFloatInputView
    return cui.child(row, label=INPUTS[field], value=value)


@cui.define_view
class HeatSinkForm(cui.GroupFormView):
    material: cui.FormComboBoxView[float] = cui.child(
        cui.FormComboBoxView[float], label="Material", values=MATERIALS, value=200.0
    )
    width: cui.FormFloatInputView = _number("width")
    depth: cui.FormFloatInputView = _number("depth")
    base_thickness: cui.FormFloatInputView = _number("base_thickness")
    fin_count: cui.FormIntInputView = _number("fin_count")
    fin_thickness: cui.FormFloatInputView = _number("fin_thickness")
    fin_height: cui.FormFloatInputView = _number("fin_height")
    source_width: cui.FormFloatInputView = _number("source_width")
    power: cui.FormFloatInputView = _number("power")
    air_speed: cui.FormFloatInputView = _number("air_speed")
    air_temperature: cui.FormFloatInputView = _number("air_temperature")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        checks = {
            self.check_values: tuple(INPUTS),
            self._check_fins: ("width", "fin_count", "fin_thickness"),
            self._check_component: ("width", "source_width"),
        }
        for check, fields in checks.items():
            rows = [getattr(self, field) for field in fields]
            self.add_validator(check, *(row.editing_finished for row in rows), rows=rows)

    def check_values(self) -> Optional[str]:
        for field, label in INPUTS.items():
            value = getattr(self, field).value
            least, most = RANGES[field]
            if value is None or not least < value <= most:
                return f"{label}: enter a number over {least:g}, up to {most:g}"
        return None

    def _check_fins(self) -> Optional[str]:
        width, count = self.width.value or 0, self.fin_count.value or 0
        fins = count * (self.fin_thickness.value or 0)
        return f"{count} fins take {fins:g} mm of the {width:g} mm base" if fins >= width else None

    def _check_component(self) -> Optional[str]:
        fits = (self.source_width.value or 0) <= (self.width.value or 0)
        return None if fits else "The component is wider than the base"

    def sink(self) -> thermal.HeatSink:
        """Get the heat sink of values that `check_values` takes."""
        inputs = {field: getattr(self, field).value for field in INPUTS}
        return thermal.HeatSink(conductivity=self.material.value or 200, **inputs)


@cui.define_view
class HeatSinkColumns(cui.HorizontalView):
    form: HeatSinkForm = cui.child(HeatSinkForm, title="Dimensions and cooling")
    section: cui.DrawingView = cui.child(
        cui.DrawingView, description="The section of the heat sink", height=360
    )

    @cui.reactive
    def draw_section(self) -> None:
        # also of fins that touch, which the form refuses
        if self.form.check_values() is None:
            self.section.shapes = section(self.form.sink())


@cui.define_view
class HeatSinkTab(cui.TabPage):
    columns: HeatSinkColumns = cui.child(HeatSinkColumns)


@cui.define_view
class StudyTab(cui.TabPage):
    kind: cui.RadioGroupView[Kind] = cui.child(
        cui.RadioGroupView[Kind], values={kind.value: kind for kind in Kind}, value=Kind.GRID
    )
    help: cui.LabelView = cui.child(
        cui.LabelView,
        text="Check one input for a sweep, two for a grid, or any number for Monte-Carlo. A normal"
        " or lognormal law puts 95 % of its draws between From and To.",
    )
    inputs: cui.RecordTableView[Variation] = cui.child(
        cui.RecordTableView[Variation],
        records=[
            Variation("fin_count", 4, 40, 19, varies=True),
            Variation("fin_thickness", 0.8, 1.2),
            Variation("fin_height", 10, 50, 9),
            Variation("air_speed", 1, 3, 9),
            Variation("air_temperature", 20, 35, law=Law.UNIFORM),
            Variation("power", 50, 70, 5),
        ],
    )
    draws: cui.FormIntInputView = cui.child(
        cui.FormIntInputView, label="Draws", value=500, minimum=2, maximum=MAX_POINTS
    )

    @cui.reactive
    def show_kind(self) -> None:
        is_grid = self.kind.value is Kind.GRID
        self.draws.is_visible = not is_grid
        self.inputs.columns = [
            cui.Column("varies", "Varies", editable=True, widget=cui.CellWidget.check_box()),
            cui.Column("field", "Input", text=INPUTS.__getitem__),
            cui.Column("low", "From", editable=True),
            cui.Column("high", "To", editable=True),
            cui.Column("count", "Values", editable=True)
            if is_grid
            else cui.Column("law", "Law", editable=True, widget=cui.CellWidget.combobox()),
        ]


@cui.define_view
class ResultsTab(cui.TabPage):
    chart: cui.ChartView = cui.child(cui.ChartView, title="Highest temperature", height=320)
    heatmap: cui.HeatmapView = cui.child(
        cui.HeatmapView,
        title="Highest temperature (°C)",
        color_scale=cui.ColorScale.diverging(middle=LIMIT),
    )
    convergence: cui.ChartView = cui.child(
        cui.ChartView,
        title="Probability of a temperature over the limit",
        x=cui.Axis("Draws"),
        y=cui.Axis("Probability (%)"),
        height=240,
    )


@cui.define_view
class PointsTab(cui.TabPage):
    table: cui.SourceTableView = cui.child(cui.SourceTableView, export_filename="points.csv")


@cui.define_view
class ReportTab(cui.TabPage):
    text: cui.MarkdownView = cui.child(cui.MarkdownView)
    download: cui.DownloadView = cui.child(
        cui.DownloadView, text="Download the report", filename="heat-sink.zip", in_job=True
    )


@cui.define_view
class Tabs(cui.TabView):
    sink: HeatSinkTab = cui.child(HeatSinkTab, title="Heat sink")
    study: StudyTab = cui.child(StudyTab, title="Study")
    results: ResultsTab = cui.child(ResultsTab, title="Results")
    points: PointsTab = cui.child(PointsTab, title="Points")
    report: ReportTab = cui.child(ReportTab, title="Report")


@cui.define_view
class Buttons(cui.HorizontalView):
    run: cui.ButtonView = cui.child(cui.ButtonView, text="Run")
    stop: cui.ButtonView = cui.child(cui.ButtonView, text="Stop", variant=cui.ButtonVariant.DANGER)
    resume: cui.ButtonView = cui.child(
        cui.ButtonView, text="Continue", variant=cui.ButtonVariant.SECONDARY
    )
    reset: cui.ButtonView = cui.child(
        cui.ButtonView, text="Reset inputs", variant=cui.ButtonVariant.SECONDARY
    )


@cui.define_view
class HeatSinkStudy(cui.MainView):
    app_title = "Heat sink study"
    extension = ".heatsink"
    width = cui.PageWidth.WIDE

    buttons: Buttons = cui.child(Buttons)
    progress: cui.ProgressBarView = cui.child(cui.ProgressBarView, is_visible=False)
    tabs: Tabs = cui.child(Tabs)
    _plan: Plan = Plan()

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        bar, self.solver = self.progress, self.jobs.task(compute)
        self.solver.disables(self.buttons.run)
        self.solver.disables(
            self.buttons.resume,
            enabled_if=lambda: bar.is_visible and bar.value < (bar.maximum or 0),
        )
        self.solver.cancel_with(self.buttons.stop)
        self.solver.failed.connect(self.show_failure)
        self.buttons.run.clicked.connect(self.start)
        self.buttons.resume.clicked.connect(self.resume)
        self.buttons.reset.clicked.connect(self.reset_inputs)
        self.tabs.report.download.prepare = self.report_parts
        self.tabs.report.download.content = report_files

    def connect_model(self, model: StudyModel) -> None:
        # after each write of the job too, and after New and Open
        model.study.points.changed.connect(self.show_points, now=True)

    def start(self, *, model: StudyModel) -> None:
        form, sink_form = self.tabs.study, self.tabs.sink.columns.form
        with self.refusing("Can't start the study: {error}"):
            varied = [variation for variation in form.inputs.records if variation.varies]
            sink_form.validate()
            if sink_form.log_view.log_message:
                self.tabs.current_index = 0  # where the form says why
                msg = "fix the heat sink first"
                raise cui.RefusedError(msg)
            fields = [row.field for row in varied]
            plan = Plan(form.kind.value or Kind.GRID, sink_form.sink(), fields)
            points = make_points(plan, varied, form.draws.value or 0)
            self._plan = plan
            model.study.points.replace(points)
            self.tabs.current_index = 2
            self.resume(model=model)

    def resume(self, *, model: StudyModel) -> None:
        points = [point for point in model.study.points.all() if point.state is State.WAITING]
        self.solver.start(model, self._plan.sink, points)

    def show_failure(self, error: Exception) -> None:
        if not isinstance(error, cui.JobCanceledError):  # by Stop
            self.notify(f"The study stopped: {error}", cui.LogType.ERROR)

    def reset_inputs(self) -> None:
        """Set the values that a new app starts with; the results stay, unlike with New."""
        form, first_form = self.tabs.sink.columns.form, HeatSinkForm()
        for field in ("material", *INPUTS):
            getattr(form, field).value = getattr(first_form, field).value
        form.validate()  # clears the messages about the values replaced
        study, first_study = self.tabs.study, StudyTab()
        study.kind.value, study.draws.value = first_study.kind.value, first_study.draws.value
        study.inputs.records = first_study.inputs.records

    def show_points(self, *, model: StudyModel) -> None:
        points, plan = model.study.points.all(), self._plan
        over = [point for point in points if point.state is not State.WAITING]
        self.progress.is_visible = bool(points)
        self.progress.maximum = max(len(points), 1)
        self.progress.value = len(over)
        headers = {"id": "Point", **{field: INPUTS[field] for field in plan.varied}}
        headers.update(highest="Highest temperature (°C)", state="State", error="Error")
        table = self.tabs.points.table
        source = table.source
        if isinstance(source, cui.ListSource) and [c.name for c in source.columns] == [*headers]:
            source.records = points
        else:
            table.source = cui.ListSource(Point, headers, points, id_field="id")
            table.column_formats = dict.fromkeys(("highest", *plan.varied), ".4g")
        self.tabs.report.text.text = report(plan, points)
        results = self.tabs.results
        is_grid = plan.kind is Kind.GRID
        results.heatmap.is_visible = is_grid and len(plan.varied) > 1
        results.convergence.is_visible = not is_grid
        if is_grid and points and plan.varied:
            show_grid(plan, over, results)
        else:
            show_draws([point.highest for point in over if point.highest is not None], results)

    def report_parts(self) -> tuple[str, cui.ChartView]:
        """Copy what the report's job needs: the user can run another study meanwhile."""
        chart = self.tabs.results.chart
        fields = ("title", "x", "y", "series", "reference_lines")
        copied = {field: getattr(chart, field) for field in fields}
        return self.tabs.report.text.text, cui.ChartView(**copied)


def report_files(text: str, chart: cui.ChartView) -> bytes:  # in a job
    files = io.BytesIO()
    with tempfile.TemporaryDirectory() as folder, zipfile.ZipFile(files, "w") as archive:
        cui.save_chart_image(chart, Path(folder, "results.png"))
        archive.write(Path(folder, "results.png"), "results.png")
        archive.writestr("report.md", f"{text}\n![Results](results.png)\n")
    return files.getvalue()


def show_grid(plan: Plan, points: list[Point], results: ResultsTab) -> None:
    """Draw the temperature over the input with the most values, a curve per value of the other."""
    first, second = sorted(
        (plan.varied[0], plan.varied[-1]),
        key=lambda field: -len({getattr(point, field) for point in points}),
    )
    curves: dict[float, list[Point]] = {}
    for point in points:
        curves.setdefault(getattr(point, second) if second != first else 0, []).append(point)
    chart = results.chart
    chart.x, chart.y = cui.Axis(INPUTS[first]), cui.Axis("°C")
    chart.reference_lines = [cui.ReferenceLine(LIMIT, f"Limit: {LIMIT:g} °C")]
    chart.series = [
        cui.Series.line(
            f"{INPUTS[second]}: {value:.4g}" if second != first else chart.title,
            [getattr(point, first) for point in curve],
            [math.nan if point.highest is None else point.highest for point in curve],
        )
        for value, curve in sorted(curves.items())
    ]
    columns = sorted({getattr(point, first) for point in points})
    if second != first and columns:
        found = {(getattr(p, first), getattr(p, second)): p.highest for p in points}
        results.heatmap.x, results.heatmap.y = cui.Axis(INPUTS[first]), cui.Axis(INPUTS[second])
        results.heatmap.grid = cui.HeatmapGrid(
            [[found.get((column, row)) for column in columns] for row in sorted(curves)],
            columns=columns,
            rows=sorted(curves),
        )


def show_draws(temperatures: list[float], results: ResultsTab) -> None:
    """Draw the histogram of the draws, and the probability as they come."""
    chart = results.chart
    chart.x, chart.y = cui.Axis("°C"), cui.Axis("Draws")
    chart.reference_lines = [cui.ReferenceLine(LIMIT, f"Limit: {LIMIT:g} °C", vertical=True)]
    if temperatures and min(temperatures) < max(temperatures):
        edges = np.linspace(min(temperatures), max(temperatures), 26).tolist()
        chart.series = [cui.Series.histogram("Draws", edges, cui.histogram(temperatures, edges))]
    else:
        chart.series = []
    counts = np.arange(1, len(temperatures) + 1)
    share = 100 * np.cumsum(np.array(temperatures) > LIMIT) / counts
    results.convergence.series = [cui.Series.line("Probability", counts, share)]


def report(plan: Plan, points: list[Point]) -> str:
    done = [point for point in points if point.highest is not None]
    if not done:
        return "Run a study to get its report."
    lines = ["# Heat sink study", "", "| Input | Value |", "| --- | --- |"]
    lines.append(f"| Conductivity (W/m/K) | {plan.sink.conductivity:g} |")
    for field, label in INPUTS.items():
        text = f"{getattr(plan.sink, field):.4g}"
        if field in plan.varied:
            values = [getattr(point, field) for point in points]
            text = f"{min(values):.4g} to {max(values):.4g}"
        lines.append(f"| {label} | {text} |")
    failed = sum(point.state is State.FAILED for point in points)
    lines += ["", f"{len(done)} of the {len(points)} points are computed, and {failed} failed.", ""]
    temperatures = [point.highest or 0 for point in done]
    hot = sum(temperature > LIMIT for temperature in temperatures)
    if plan.kind is Kind.GRID:
        best = min(done, key=lambda point: point.highest or 0)
        inputs = ", ".join(f"{INPUTS[f]}: {getattr(best, f):.4g}" for f in plan.varied)
        lines.append(f"The coolest heat sink reaches **{best.highest:.1f} °C** ({inputs}).")
        lines.append(f"{len(done) - hot} heat sinks stay at {LIMIT:g} °C or under.")
    else:
        mean, deviation = np.mean(temperatures), np.std(temperatures)
        lines.append(f"The temperature is {mean:.1f} °C ± {deviation:.1f} °C (standard deviation).")
        lines.append(f"It is over {LIMIT:g} °C in **{hot / len(done):.0%}** of the draws.")
    return "\n".join(lines) + "\n"


def main() -> None:
    cui.run(HeatSinkStudy, build_model=StudyModel, setup_model=HeatSinkStudy.connect_model)


if __name__ == "__main__":
    main()
