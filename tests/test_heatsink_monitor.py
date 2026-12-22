"""The heat sink monitor: the solver that it runs, follows, stops and runs again."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest

np = pytest.importorskip("numpy")

import composeui as cui  # noqa: E402 (after the skip)
from examples.heatsink import monitor, solver, thermal  # noqa: E402 (after the skip)
from examples.heatsink.monitor import PATH, SolverMonitor  # noqa: E402 (after the skip)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

#: a solver that prints a residual, the end of the line once the test has created the file `go`
_HELD = """
import time
from pathlib import Path

print("iteration 10, resi", end="", flush=True)
while not Path("go").exists():
    time.sleep(0.01)
print("dual 5.0e-01")
"""
#: the example's solver, whose computation doesn't end once it has printed a residual
_ENDLESS = f"""
import sys
import time

sys.path.insert(0, {str(monitor.SOLVER.parent)!r})
import solver


def solve(sink, *, refinement, report):
    report(10, 0.5)
    print("iteration 2", end="", flush=True)
    time.sleep(600)


solver.thermal.solve = solve
solver.main()
"""


@pytest.fixture
def page(tmp_path: Path) -> Iterator[SolverMonitor]:
    page = _opened(tmp_path / "case")
    yield page
    # a solver that a failed test left would hold the slot of the next tests' runs
    page.jobs.cancel()
    page.jobs.wait(timeout=60)


@pytest.fixture
def use_solver(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[[str], None]:
    def use(code: str) -> None:
        script = tmp_path / "other_solver.py"
        script.write_text(code, encoding="utf-8")
        monkeypatch.setattr(monitor, "SOLVER", script)

    return use


def _opened(folder: Path) -> SolverMonitor:
    page = cui.Application(build_main_view=SolverMonitor).main_view
    page.open_case(folder)
    page.case.form.refinement.value = 1
    return page


def _run(page: SolverMonitor) -> None:
    page.buttons.run.clicked.emit()
    page.jobs.wait(timeout=60)


def _solution(**inputs: Any) -> tuple[thermal.Solution, dict[int, float]]:
    residuals: dict[int, float] = {}
    sink = thermal.HeatSink(**inputs)
    return thermal.solve(sink, report=residuals.__setitem__), residuals


def test_a_run_draws_the_residuals_and_writes_a_result_that_the_results_app_opens(
    page: SolverMonitor,
) -> None:
    page.case.form.fin_count.value = 8
    page.case.form.power.value = 45.5

    _run(page)

    solution, residuals = _solution(fin_count=8, power=45.5)
    [curve] = page.progress.residuals.series
    assert curve.x == list(range(10, len(residuals) + 1, 10))
    assert curve.y == pytest.approx([residuals[int(x)] for x in curve.x], rel=1e-3)
    text = page.progress.output.text
    assert text.endswith(f"Highest temperature: {solution.highest:.1f} °C\n")
    result = page.folder / "results" / solver.RESULT
    assert page.status.text.startswith("Solved in ")
    assert page.status.text.endswith(str(result))
    assert page.buttons.run.is_enabled

    pytest.importorskip("vtkmodules")
    from vtkmodules.vtkFiltersVerdict import vtkCellSizeFilter  # noqa: PLC0415 (the vtk extra's)

    from examples.heatsink.results import HeatSinkResults  # noqa: PLC0415 (the vtk extra's)

    results = cui.Application(build_main_view=HeatSinkResults).main_view
    results.controls.upload.take_file(cui.UploadedFile.of_path(result))
    results.jobs.wait()
    mesh = results.parts.part.mesh
    assert mesh is not None
    assert mesh.bounds() == pytest.approx((0, 60, 0, 60, 0, 35))
    assert results.parts.part.shown_field == "Temperature (°C)"
    metal = solution.temperatures[~np.isnan(solution.temperatures)]
    assert mesh.fields["Temperature (°C)"].values.ravel() == pytest.approx(metal)
    sizes = vtkCellSizeFilter()
    sizes.SetInputData(_read(result))
    sizes.Update()
    volumes = sizes.GetOutput().GetCellData().GetArray("Volume")
    assert volumes.GetRange()[0] > 0  # the points of a cell in VTK's order


def _read(path: Path) -> Any:
    from vtkmodules.vtkIOXML import (  # noqa: PLC0415 (the vtk extra's)
        vtkXMLUnstructuredGridReader,
    )

    reader = vtkXMLUnstructuredGridReader()
    reader.SetFileName(str(path))
    reader.Update()
    return reader.GetOutput()


def test_stop_leaves_no_result_not_even_that_of_the_run_before(
    page: SolverMonitor,
    use_solver: Callable[[str], None],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    solver_script = monitor.SOLVER
    _run(page)
    result = page.folder / "results" / solver.RESULT
    assert result.is_file()

    use_solver(_ENDLESS)
    page.buttons.run.clicked.emit()
    page.jobs.wait(timeout=60, until=lambda: page.progress.output.text.endswith("iteration 2"))
    assert not page.buttons.run.is_enabled
    page.buttons.stop.clicked.emit()
    page.jobs.wait(timeout=60)
    assert page.status.text.startswith("Stopped after ")
    assert not result.exists()
    assert page.values == [0.5]
    assert page.progress.output.text == "iteration 10, residual 5.000e-01\niteration 2"

    monkeypatch.setattr(monitor, "SOLVER", solver_script)
    _run(page)
    assert result.is_file()
    assert page.iterations[0] == 10  # the line that Stop cut is gone


def test_a_residual_whose_line_comes_in_two_parts_is_drawn_once_it_is_whole(
    page: SolverMonitor, use_solver: Callable[[str], None]
) -> None:
    use_solver(_HELD)
    page.buttons.run.clicked.emit()
    page.jobs.wait(timeout=60, until=lambda: page.progress.output.text.endswith("resi"))
    assert page.progress.residuals.series == []

    (page.folder / "go").touch()
    page.jobs.wait(timeout=60)

    [curve] = page.progress.residuals.series
    assert (curve.x, curve.y) == ([10], [0.5])


def test_an_input_that_the_solver_refuses_shows_its_message(page: SolverMonitor) -> None:
    page.case.form.fin_count.value = 60  # as wide as the base, side by side

    _run(page)

    assert page.progress.output.text == "ERROR: 60 fins take 60 mm of the 60 mm base\n"
    assert page.status.text == "The solver failed with the code 1: its output says why"


def test_a_case_that_cannot_be_written_says_why(page: SolverMonitor) -> None:
    page.folder.write_text("a file, not a folder", encoding="utf-8")

    _run(page)

    assert page.status.text.startswith("The solver didn't run: ")


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (lambda page: _set(page, None), "Mesh refinement: enter a number from 1 to 12"),
        (lambda page: _set(page, 13), "Mesh refinement: enter a number from 1 to 12"),
        (lambda page: _type(page, " "), "give a path to the input and to the results"),
    ],
    ids=["empty", "out of range", "no path"],
)
def test_a_run_that_lacks_an_input_does_not_start(
    page: SolverMonitor, change: Callable[[SolverMonitor], None], reason: str
) -> None:
    change(page)

    page.buttons.run.clicked.emit()

    assert page.notification.message == f"Can't start the solver: {reason}"
    assert not page.solver.is_running


def _set(page: SolverMonitor, refinement: int | None) -> None:
    page.case.form.refinement.value = refinement


def _type(page: SolverMonitor, path: str) -> None:
    page.case.files.edit_cell(1, PATH, path)


def test_the_files_stay_in_the_folder_of_the_case(page: SolverMonitor) -> None:
    _type(page, "../elsewhere")
    assert page.case.files.rows[1][PATH] == "results"

    _type(page, "runs/first")
    _run(page)
    assert (page.folder / "runs" / "first" / solver.RESULT).is_file()


def test_the_app_reads_the_case_of_the_command_line_again(
    page: SolverMonitor, monkeypatch: pytest.MonkeyPatch
) -> None:
    page.case.form.fin_count.value = 5
    page.case.form.fin_height.value = 12.5
    page.case.form.power.value = 45.5
    _run(page)

    monkeypatch.setattr("sys.argv", ["monitor", "--case", str(page.folder)])
    app = cui.Application(build_main_view=SolverMonitor)
    app.run()

    form = app.main_view.case.form
    values = (form.fin_count.value, form.fin_height.value, form.power.value, form.refinement.value)
    assert values == (5, 12.5, 45.5, 1)


def test_the_app_without_a_case_uses_its_own_folder_in_the_current_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["monitor"])
    app = cui.Application(build_main_view=SolverMonitor)
    app.run()
    assert app.main_view.folder == Path.cwd() / "heat-sink-case"


def test_a_monitor_that_no_command_line_opened_keeps_the_paths_in_its_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # as a web app that a server starts without run() builds it, for each session
    monkeypatch.chdir(tmp_path)
    page = cui.Application(build_main_view=SolverMonitor).main_view
    assert page.folder == tmp_path / "heat-sink-case"
    page.case.files.edit_cell(1, PATH, "../elsewhere")
    assert page.case.files.rows[1][PATH] == "results"


@pytest.mark.parametrize("text", ["{", '{"fin_count": 20}', "[]"])
def test_an_input_file_that_cannot_be_read_leaves_the_form_as_it_was(
    tmp_path: Path, text: str
) -> None:
    (tmp_path / "case.json").write_text(text, encoding="utf-8")

    page = _opened(tmp_path)

    assert page.notification.message.startswith("Can't read case.json: ")
    assert page.case.form.fin_count.value == 12


def test_a_second_session_on_the_case_waits_for_the_run_of_the_first(
    page: SolverMonitor, use_solver: Callable[[str], None]
) -> None:
    use_solver(_HELD)
    page.buttons.run.clicked.emit()
    page.jobs.wait(timeout=60, until=lambda: page.progress.output.text != "")
    other = _opened(page.folder)
    other.case.form.fin_count.value = 7
    other.buttons.run.clicked.emit()

    def fins() -> int:
        inputs: dict[str, int] = json.loads((page.folder / "case.json").read_text(encoding="utf-8"))
        return inputs["fin_count"]

    try:
        with pytest.raises(TimeoutError):  # the time that a run which doesn't wait takes
            other.jobs.wait(timeout=0.5, until=lambda: fins() == 7)
    finally:
        (page.folder / "go").touch()
        page.jobs.wait(timeout=60)
        other.jobs.wait(timeout=60)
    assert fins() == 7
    assert other.values == [0.5]


@pytest.mark.asyncio
async def test_the_terminal_shows_the_run(tmp_path: Path) -> None:
    pytest.importorskip("textual")
    from textual.widget import Widget  # noqa: PLC0415 (the tui extra's)

    from composeui.textualcore.textualapplication import (  # noqa: PLC0415 (the tui extra's)
        TextualApplication,
    )
    from tests.textualcore.support import (  # noqa: PLC0415 (the tui extra's)
        _app_of,
        _click_laid_out,
        _wait_until,
        _widget,
    )

    page = TextualApplication(build_main_view=SolverMonitor).main_view
    page.open_case(tmp_path)
    page.case.form.refinement.value = 1
    async with _app_of(page).run_test(size=(120, 50)) as pilot:
        run = _widget(page.buttons.run)
        assert isinstance(run, Widget)
        await _click_laid_out(pilot, run)
        await _wait_until(pilot, lambda: page.status.text.startswith("Solved in "))
        # the screen follows the views; its SVG image has no plain space
        shown = "Highest&#160;temperature:"
        await _wait_until(pilot, lambda: shown in pilot.app.export_screenshot())
        assert page.buttons.run.is_enabled
