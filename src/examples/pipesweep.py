"""A sweep of a pipe's radius, a worker thread writing its runs to a SQLite model.

`python -m examples.pipesweep --backend qt` (or `textual`, or `web`). Run sweeps the
outer radius of a pipe under pressure. A job, in a thread of its own, works out the wall's
hoop stress at each radius, one radius at a time, and writes each run to the model's
database as it is done. The views never hear from the worker. Each write's `changed` is
emitted on the main thread (see `Job.call_on_main_thread`), where the chart and the table,
each on a tab, show the runs written so far, and the progress bar shows how far the running
sweep went. Cancel stops the sweep after the run it's working on; File saves and opens the runs
with the views. A study doesn't save the bar: a callback of `loaded` shows the runs of the study
opened on it. The app is translated into French (`--language fr`, or its Language menu).
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Optional

import attrs
from attrs import Factory
from typing_extensions import override

from composeui.core.application import run
from composeui.core.sqlitemodel import (
    DatabaseModel,
    SqliteDatabase,
    SqliteTable,
    as_parameters,
    per_session,
    table,
)
from composeui.core.view import (
    Align,
    Axis,
    ButtonVariant,
    ButtonView,
    ChartView,
    FormFloatInputView,
    FormIntInputView,
    GroupFormView,
    HorizontalView,
    LanguageMenu,
    MainView,
    ProgressBarView,
    Series,
    T,
    TableView,
    TabPage,
    TabView,
    child,
    define_view,
)

if TYPE_CHECKING:
    from composeui.core.jobs import Job

#: how long the worker takes over a run, in seconds, as a solver would
SOLVE_SECONDS = 0.3


@attrs.frozen
class SweepRun:
    """The stress a run found in the pipe's wall at one outer radius."""

    #: the outer radius (mm)
    radius: float
    #: the hoop stress (MPa)
    stress: float


class SweepRuns(SqliteTable):
    create = """
        CREATE TABLE sweep_run(
            id INTEGER PRIMARY KEY,
            radius REAL NOT NULL,
            stress REAL NOT NULL
        );
    """

    def add(self, sweep_run: SweepRun) -> None:
        with self.connection() as db:
            db.execute(
                "INSERT INTO sweep_run(radius, stress) VALUES (:radius, :stress)",
                as_parameters(sweep_run),
            )

    def clear(self) -> None:
        with self.connection() as db:
            db.execute("DELETE FROM sweep_run")

    def all(self) -> list[SweepRun]:
        return self.fetch(SweepRun, "SELECT radius, stress FROM sweep_run ORDER BY radius")


class SweepDatabase(SqliteDatabase):
    runs = table(SweepRuns)


class PipeSweepModel(DatabaseModel):
    study = per_session(SweepDatabase, data_name="data.sqlite")


def hoop_stress(pressure: float, radius: float, thickness: float) -> float:
    """Get the hoop stress (MPa) in a thin wall, under `pressure` (MPa), sizes in mm."""
    return pressure * (radius - thickness) / thickness


def sweep(
    job: Job[int],
    model: PipeSweepModel,
    pressure: float,
    thickness: float,
    radii: list[float],
) -> int:
    """Run the sweep in the job's thread, writing each run as it's done; get their count."""
    for count, radius in enumerate(radii):
        if not job.sleep(SOLVE_SECONDS):
            return count
        found = SweepRun(radius, round(hoop_stress(pressure, radius, thickness), 2))
        with model.study.runs.connection():
            # checked within the transaction: New and Open drop the job before they replace
            # the database, so a run canceled meanwhile never lands in the next study
            if job.is_canceled:
                return count
            model.study.runs.add(found)
    return len(radii)


@define_view
class PositiveInputView(FormFloatInputView):
    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.minimum = 0


@define_view
class SweepForm(GroupFormView):
    pressure: PositiveInputView = child(PositiveInputView, label=T("Pressure (MPa)"), value=2)
    thickness: PositiveInputView = child(PositiveInputView, label=T("Wall Thickness (mm)"), value=5)
    min_radius: PositiveInputView = child(
        PositiveInputView, label=T("Minimum Outer Radius (mm)"), value=20
    )
    max_radius: PositiveInputView = child(
        PositiveInputView, label=T("Maximum Outer Radius (mm)"), value=100
    )
    steps: FormIntInputView = child(
        FormIntInputView, label=T("Radii"), value=17, minimum=2, maximum=100
    )

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.title = self.tr("Sweep")
        sizes = (self.pressure, self.thickness, self.min_radius, self.max_radius)
        self.add_validator(
            self._check_positive, *(row.editing_finished for row in sizes), rows=sizes
        )
        radii = (self.thickness, self.min_radius, self.max_radius, self.steps)
        self.add_validator(self._check_radii, *(row.editing_finished for row in radii), rows=radii)

    def _check_positive(self) -> Optional[str]:
        values = (
            self.pressure.value,
            self.thickness.value,
            self.min_radius.value,
            self.max_radius.value,
        )
        if any(value is None or value <= 0 for value in values):
            return self.tr("Every value must be greater than 0")
        return None

    def _check_radii(self) -> Optional[str]:
        thickness, minimum = self.thickness.value, self.min_radius.value
        maximum, steps = self.max_radius.value, self.steps.value
        if steps is None or steps < 2:  # noqa: PLR2004 (a sweep's two ends)
            return "A sweep takes at least 2 radii"
        if minimum is not None and maximum is not None and minimum >= maximum:
            return self.tr("The minimum radius must be smaller than the maximum radius")
        if thickness is not None and minimum is not None and minimum <= thickness:
            return self.tr("The wall must be thinner than the minimum radius")
        return None

    def radii(self) -> list[float]:
        """Get the radii swept, evenly spaced from the minimum to the maximum."""
        minimum, maximum = self.min_radius.value or 0, self.max_radius.value or 0
        steps = self.steps.value or 2
        return [round(minimum + (maximum - minimum) * i / (steps - 1), 2) for i in range(steps)]


@define_view
class SweepButtons(HorizontalView):
    align = Align.END
    run: ButtonView = child(ButtonView, text=T("Run"))
    cancel: ButtonView = child(
        ButtonView, text=T("Cancel"), variant=ButtonVariant.DANGER, is_enabled=False
    )


@define_view
class ChartTab(TabPage):
    chart: ChartView = child(
        ChartView,
        title=T("Hoop Stress"),
        x=Axis(T("Outer Radius"), unit="mm"),
        y=Axis(T("Stress"), unit="MPa"),
        height=280,
    )


@define_view
class RunsTab(TabPage):
    table: TableView = child(TableView, headers=[T("Outer Radius (mm)"), T("Hoop Stress (MPa)")])


@define_view
class ResultTabs(TabView):
    chart_tab: ChartTab = child(ChartTab, title=T("Chart"))
    runs_tab: RunsTab = child(RunsTab, title=T("Runs"))


@define_view
class PipeSweepMainView(MainView):
    app_title = T("Pipe Sweep")
    extension = ".sweep"
    translations_dir = Path(__file__).parent / "locales" / "pipesweep"

    language_menu: LanguageMenu = Factory(LanguageMenu)

    form: SweepForm = Factory(SweepForm)
    buttons: SweepButtons = Factory(SweepButtons)
    #: the runs written, out of the radii swept, while a sweep runs
    progress: ProgressBarView = child(ProgressBarView, maximum=17)
    results: ResultTabs = Factory(ResultTabs)

    @property
    def chart(self) -> ChartView:
        """The chart, on its tab."""
        return self.results.chart_tab.chart

    @property
    def runs(self) -> TableView:
        """The runs' table, on its tab."""
        return self.results.runs_tab.table

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        # the callbacks get the model through their `model` parameter
        self.buttons.run.clicked.connect(self.start)
        self.buttons.cancel.clicked.connect(self.jobs.cancel)
        self.jobs.running_changed.connect(self._show_running)

    def start(self, model: PipeSweepModel) -> None:
        """Start a sweep, replacing the runs of the last one."""
        if self.jobs.is_running:
            return
        self.form.validate()
        if self.form.log_view.log_message != "":
            self.status_bar.show_message(self.tr("Fix the sweep first"))
            return
        radii = self.form.radii()
        model.study.runs.clear()
        self.progress.maximum = len(radii)
        self.progress.value = 0
        job = self.jobs.start(
            sweep, model, self.form.pressure.value or 0, self.form.thickness.value or 0, radii
        )
        job.finished.connect(self._report)

    def show_runs(self, model: PipeSweepModel) -> None:
        """Show the runs written so far, on the main thread, as each is written."""
        runs = model.study.runs.all()
        self.runs.rows = [[f"{found.radius:g}", f"{found.stress:g}"] for found in runs]
        self.chart.series = [
            Series.line(
                self.tr("Hoop Stress"),
                [found.radius for found in runs],
                [found.stress for found in runs],
            )
        ]
        if self.jobs.is_running:  # a study opened shows its own (`_show_study_runs`)
            self.progress.value = len(runs)

    def _report(self, count: int) -> None:
        total = self.progress.maximum
        message = self.tr("Swept {count} of {total} radii")
        self.status_bar.show_message(message.format(count=count, total=total))

    def _show_running(self, is_running: bool) -> None:
        self.form.is_enabled = not is_running
        self.buttons.run.is_enabled = not is_running
        self.buttons.cancel.is_enabled = is_running

    def connect_model(self, model: PipeSweepModel) -> None:
        """Keep the views showing the database's runs, whichever thread writes them."""
        model.study.runs.changed.connect(self.show_runs, now=True)
        self.loaded.connect(self._show_study_runs)

    def _show_study_runs(self, model: PipeSweepModel) -> None:
        """Show on the bar the runs of the study opened, whose sweep no longer runs.

        Left as it is when it shows them already, e.g. a canceled sweep's after a reload.
        """
        count = len(model.study.runs.all())
        if self.progress.value == count:
            return
        self.progress.value = count
        if count > 0:
            self.progress.maximum = count


def main() -> None:
    run(
        PipeSweepMainView,
        build_model=PipeSweepModel,
        setup_model=PipeSweepMainView.connect_model,
    )


if __name__ == "__main__":
    main()
