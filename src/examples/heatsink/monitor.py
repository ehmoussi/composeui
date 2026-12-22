# /// script
# requires-python = ">=3.9"
# dependencies = ["attrs", "composeui[tui]>=0.5", "numpy>=1.22", "typing-extensions>=4.12"]
#
# [tool.uv.sources.composeui]
# git = "https://github.com/ehmoussi/composeui.git"
# rev = "7bdbbefa209f719e85422cdd8d87cc0bb71a06b9"
# ///
"""Run a solver, an existing program, and follow how it converges.

Run ``uv run monitor.py --case FOLDER`` in a terminal, with ``solver.py`` and ``thermal.py`` beside
it. The examples guide gives the commands for Qt and the web.

``FOLDER`` holds the case: the input file, which Run writes from the form, and the results. The app
reads ``case.json`` of this folder again as it starts. The run ends with the app: a computation of
many hours needs a program that runs apart from it.
"""

from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING

import attrs
from typing_extensions import override

import composeui as cui

if TYPE_CHECKING:
    import argparse

SOLVER = Path(__file__).with_name("solver.py")
RESULT = "heat-sink.vtu"
CASE = Path("heat-sink-case")  # the case's folder without --case, in the current one
#: a line of the solver's output, among others that the app only shows
RESIDUAL = re.compile(r"iteration (\d+), residual (\S+)")
OUTPUT_FILE, OUTPUT_FOLDER = "Output file", "Output folder"
KIND, PATH = 1, 2  # columns
#: the sessions of a web server share the case's folder: one run at a time
ONE_RUN = cui.JobSlots(1)


def run_solver(
    job: cui.Job[int, str], case: Path, inputs: dict[str, float], input_file: str, results: str
) -> int:  # in its thread
    with ONE_RUN.slot(job):
        path = case / input_file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(inputs, indent=2) + "\n", encoding="utf-8")
        # UTF-8 for its output too: Windows gives a pipe another encoding
        command = [sys.executable, "-X", "utf8", str(SOLVER), input_file, results]
        return job.run_process(command, cwd=case, on_output=job.report_progress)


@cui.define_view
class CaseForm(cui.GroupFormView):
    fin_count: cui.FormIntInputView = cui.child(
        cui.FormIntInputView, label="Fins", value=12, minimum=1, maximum=200
    )
    fin_height: cui.FormFloatInputView = cui.child(
        cui.FormFloatInputView, label="Fin height (mm)", value=30.0, minimum=1, maximum=1000
    )
    power: cui.FormFloatInputView = cui.child(
        cui.FormFloatInputView, label="Power (W)", value=60.0, minimum=1, maximum=10_000
    )
    refinement: cui.FormIntInputView = cui.child(
        cui.FormIntInputView, label="Mesh refinement", value=6, minimum=1, maximum=12
    )

    def inputs(self) -> dict[str, float]:
        """Get the solver's inputs, by their name in its file."""
        rows: dict[str, cui.FormIntInputView | cui.FormFloatInputView] = {
            "fin_count": self.fin_count,
            "fin_height": self.fin_height,
            "power": self.power,
            "refinement": self.refinement,
        }
        inputs: dict[str, float] = {}
        for name, row in rows.items():
            low, high = row.minimum or 0, row.maximum or 0
            if row.value is None or not low <= row.value <= high:
                msg = f"{row.label}: enter a number from {low:g} to {high:g}"
                raise cui.RefusedError(msg)
            inputs[name] = row.value
        return inputs

    def read(self, path: Path) -> None:
        inputs = json.loads(path.read_text(encoding="utf-8"))
        fin_count, refinement = int(inputs["fin_count"]), int(inputs["refinement"])
        fin_height, power = float(inputs["fin_height"]), float(inputs["power"])
        self.fin_count.value, self.refinement.value = fin_count, refinement
        self.fin_height.value, self.power.value = fin_height, power


@cui.define_view
class CaseRow(cui.HorizontalView):
    form: CaseForm = cui.child(CaseForm, title="Heat sink")
    files: cui.TableView = cui.child(
        cui.TableView,
        headers=["File", "Kind", "Path"],
        rows=[["Input", OUTPUT_FILE, "case.json"], ["Results", OUTPUT_FOLDER, "results"]],
        editable_columns=[PATH],
    )


@cui.define_view
class Buttons(cui.HorizontalView):
    run: cui.ButtonView = cui.child(cui.ButtonView, text="Run")
    stop: cui.ButtonView = cui.child(cui.ButtonView, text="Stop", variant=cui.ButtonVariant.DANGER)


@cui.define_view
class Progress(cui.HorizontalView):
    residuals: cui.ChartView = cui.child(
        cui.ChartView,
        title="Convergence",
        x=cui.Axis("Iteration"),
        y=cui.Axis("Residual", scale=cui.Scale.LOG),
    )
    output: cui.ConsoleView = attrs.field(
        default=cui.child(cui.ConsoleView), metadata={cui.FILL: True}
    )


@cui.define_view
class SolverMonitor(cui.MainView):
    app_title = "Heat sink solver"
    has_file_menu = False  # the case's folder keeps the inputs and the results
    width = cui.PageWidth.WIDE

    case: CaseRow = cui.child(CaseRow)
    buttons: Buttons = cui.child(Buttons)
    status: cui.LabelView = cui.child(cui.LabelView)
    progress: Progress = attrs.field(default=cui.child(Progress), metadata={cui.FILL: True})

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.result = Path()
        self.use_folder(CASE)  # until the command line names one, also with no command line
        self.began, self.last_line = 0.0, ""  # of the run, and of its output, not ended yet
        self.iterations: list[int] = []
        self.values: list[float] = []
        self.solver = self.jobs.task(run_solver, asks_before_close=True)
        self.solver.disables(self.case.form, self.case.files, self.buttons.run)
        self.solver.cancel_with(self.buttons.stop)
        self.solver.progress_reported.connect(self.show_output)
        self.solver.finished.connect(self.show_exit)
        self.solver.failed.connect(self.show_failure)
        self.buttons.run.clicked.connect(self.start)

    @override
    @classmethod
    def add_arguments(cls, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "--case", type=Path, default=CASE, metavar="FOLDER", help="Run its case."
        )

    @override
    def apply_arguments(self, args: argparse.Namespace) -> None:
        self.open_case(args.case)

    def use_folder(self, folder: Path) -> None:
        self.folder = folder.absolute()
        roots, files = [self.folder], self.case.files
        kinds = {
            OUTPUT_FILE: cui.CellWidget.save_path({"JSON": (".json",)}, server_roots=roots),
            OUTPUT_FOLDER: cui.CellWidget.folder_path(server_roots=roots),
        }
        # the paths are relative to the case's folder, and stay in it
        paths = cui.CellWidget.path_by(KIND, kinds, self.folder, restrict_to_roots=True)
        files.cell_widgets = {PATH: paths}

    def open_case(self, folder: Path) -> None:
        self.use_folder(folder)
        files = self.case.files
        self.status.text = f"Case: {self.folder}"
        input_file = self.folder / files.rows[0][PATH]
        if input_file.is_file():
            try:
                self.case.form.read(input_file)
            except (OSError, ValueError, TypeError, KeyError) as error:
                self.notify(f"Can't read {input_file.name}: {error}", cui.LogType.ERROR)

    def start(self) -> None:
        with self.refusing("Can't start the solver: {error}"):
            inputs = self.case.form.inputs()
            input_file, results = (row[PATH].strip() for row in self.case.files.rows)
            if not input_file or not results:
                msg = "give a path to the input and to the results"
                raise cui.RefusedError(msg)
            self.result = self.folder / results / RESULT
            self.began, self.last_line = time.monotonic(), ""
            self.iterations, self.values = [], []
            self.progress.output.clear()
            self.progress.residuals.series = []
            self.status.text = "Waiting for the solver"
            self.solver.start(self.folder, inputs, input_file, results)

    def show_output(self, text: str) -> None:
        self.progress.output.append(text)
        # the text can end in the middle of a line
        *lines, self.last_line = (self.last_line + text).split("\n")
        found = [match for match in map(RESIDUAL.match, lines) if match]
        if found:
            self.iterations += [int(match[1]) for match in found]
            self.values += [float(match[2]) for match in found]
            curve = cui.Series.line("Residual", self.iterations, self.values)
            self.progress.residuals.series = [curve]
            iteration, residual = self.iterations[-1], self.values[-1]
            self.status.text = f"Iteration {iteration}, residual {residual:.1e}, {self.elapsed()}"

    def elapsed(self) -> str:
        return f"{time.monotonic() - self.began:.0f} s"

    def show_exit(self, code: int) -> None:
        if code == 0:
            self.status.text = f"Solved in {self.elapsed()}: {self.result}"
        else:
            self.status.text = f"The solver failed with the code {code}: its output says why"

    def show_failure(self, error: Exception) -> None:
        if isinstance(error, cui.JobCanceledError):  # by Stop
            self.status.text = f"Stopped after {self.elapsed()}"
        else:
            self.status.text = f"The solver didn't run: {error}"


def main() -> None:
    cui.run(SolverMonitor, default_backend=cui.RendererType.TEXTUAL)


if __name__ == "__main__":
    main()
