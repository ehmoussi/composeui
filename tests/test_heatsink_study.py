"""The heat sink study: its plans, its job, its results and its saved study, without a window."""

from __future__ import annotations

import io
import math
import runpy
import sys
import threading
import types
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING, Optional

import attrs
import pytest

np = pytest.importorskip("numpy")

import composeui as cui  # noqa: E402 (after the skip)
from examples.heatsink import study, thermal  # noqa: E402 (after the skip)
from examples.heatsink.study import (  # noqa: E402 (after the skip)
    HeatSinkStudy,
    Kind,
    Law,
    Plan,
    State,
    StudyModel,
    Variation,
    make_points,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

    App = cui.ModelApplication[HeatSinkStudy, StudyModel]


@pytest.fixture
def app() -> Iterator[App]:
    app = _app()
    yield app
    app.model.close()


def _app() -> App:
    return cui.ModelApplication(
        build_main_view=HeatSinkStudy,
        build_model=StudyModel,
        setup_model=HeatSinkStudy.connect_model,
    )


def _vary(app: App, *variations: Variation) -> None:
    form = app.main_view.tabs.study
    form.inputs.records = [attrs.evolve(variation, varies=True) for variation in variations]


def _run(app: App) -> None:
    app.main_view.buttons.run.clicked.emit()
    app.main_view.jobs.wait(timeout=60)


def _states(app: App) -> list[State]:
    return [point.state for point in app.model.study.points.all()]


def test_a_sweep_draws_a_gap_where_the_fins_do_not_fit(app: App) -> None:
    _vary(app, Variation("fin_count", 20, 80, 3))

    _run(app)

    view = app.main_view
    [curve] = view.tabs.results.chart.series
    assert curve.x == [20, 50, 80]
    expected = thermal.solve(thermal.HeatSink(fin_count=20)).highest
    assert curve.y[0] == pytest.approx(expected)
    assert math.isnan(curve.y[2])
    assert not view.tabs.results.heatmap.is_visible
    assert (view.progress.value, view.progress.maximum) == (3, 3)
    table = view.tabs.points.table
    cells = [cells for _, cells in table.rows(0, 3)]
    assert cells[0] == ["1", "20", f"{expected:.4g}", "Done", ""]
    assert cells[2] == ["3", "80", "", "Failed", "80 fins take 80 mm of the 60 mm base"]
    text = view.tabs.report.text.text
    assert "| Fins | 20 to 80 |" in text
    assert "| Power (W) | 60 |" in text
    assert "2 of the 3 points are computed, and 1 failed." in text
    assert f"**{expected:.1f} °C** (Fins: 20)" in text


def test_a_grid_draws_few_long_curves_and_a_heatmap(app: App) -> None:
    _vary(app, Variation("fin_count", 8, 12, 2), Variation("air_speed", 1, 3, 3))

    _run(app)

    results = app.main_view.tabs.results
    names = [series.name for series in results.chart.series]
    assert names == ["Fins: 8", "Fins: 12"]  # and not three curves of two points
    grid = results.heatmap.grid
    assert results.heatmap.is_visible
    assert (list(grid.columns), list(grid.rows)) == ([1, 2, 3], [8, 12])
    found = thermal.solve(thermal.HeatSink(fin_count=12, air_speed=2)).highest
    assert grid.values[1][1] == pytest.approx(found)

    _vary(app, Variation("fin_count", 8, 12, 2))
    _run(app)
    assert len(_states(app)) == 2  # in place of the grid's points

    app.main_view.file_menu.new.triggered.emit()
    assert _states(app) == []
    assert not app.main_view.progress.is_visible
    assert not app.main_view.buttons.resume.is_enabled
    assert results.chart.series == []
    assert app.main_view.tabs.report.text.text == "Run a study to get its report."


def test_a_monte_carlo_study_counts_the_draws_over_the_limit(app: App) -> None:
    form = app.main_view.tabs.study
    form.kind.value = Kind.MONTE_CARLO
    form.draws.value = 40
    assert form.draws.is_visible
    assert form.inputs.columns[-1].field == "law"
    app.main_view.tabs.sink.columns.form.material.value = 50  # steel
    _vary(app, Variation("power", 40, 70, law=Law.UNIFORM), Variation("air_speed", 1.5, 3))

    _run(app)

    results, text = app.main_view.tabs.results, app.main_view.tabs.report.text.text
    [histogram] = results.chart.series
    assert sum(histogram.y) == 40
    points = app.model.study.points.all()
    last = thermal.HeatSink(50, power=points[-1].power, air_speed=points[-1].air_speed)
    assert points[-1].highest == pytest.approx(thermal.solve(last).highest)
    temperatures = [point.highest or 0 for point in points]
    over = sum(temperature > study.LIMIT for temperature in temperatures)
    assert 0 < over < 40
    [probability] = results.convergence.series
    assert results.convergence.is_visible
    assert probability.y[-1] == pytest.approx(100 * over / 40)
    assert f"**{over / 40:.0%}** of the draws" in text
    assert f"{np.mean(temperatures):.1f} °C ± {np.std(temperatures):.1f} °C" in text


@pytest.mark.parametrize("law", list(Law))
def test_a_law_puts_the_draws_in_its_range(law: Law) -> None:
    variation = Variation("fin_height", 10, 40, law=law)

    draws = variation.values(Kind.MONTE_CARLO, 4000, np.random.default_rng(0))

    inside = sum(10 <= draw <= 40 for draw in draws) / len(draws)
    assert inside == (1 if law is Law.UNIFORM else pytest.approx(0.95, abs=0.015))
    # halfway: by the ratio for a lognormal law
    middle = 20 if law is Law.LOGNORMAL else 25
    assert np.median(draws) == pytest.approx(middle, rel=0.05)


def test_the_number_of_fins_is_whole() -> None:
    variation = Variation("fin_count", 4, 6, 10)

    assert variation.values(Kind.GRID, 0, np.random.default_rng(0)) == [4, 5, 6]
    drawn = variation.values(Kind.MONTE_CARLO, 50, np.random.default_rng(0))
    assert all(value == int(value) for value in drawn)


@pytest.mark.parametrize(
    ("variations", "message"),
    [
        ([], "check one or two inputs"),
        ([Variation(field, 1, 2) for field in study.VARIABLE[:3]], "check one or two inputs"),
        ([Variation("power", 0, 50)], r"Power \(W\): From must be over 0"),
        ([Variation("power", 50, 50)], "From must be over 0 and under To"),
        ([Variation("power", 50, math.inf)], "From must be over 0 and under To"),
        ([Variation("power", 50, 60, 1)], "2 to 2000 values"),
        ([Variation("power", 50, 60, 50), Variation("air_speed", 1, 2, 41)], "more than 2000"),
    ],
)
def test_a_plan_that_cannot_run_is_refused(variations: list[Variation], message: str) -> None:
    plan = Plan(Kind.GRID, thermal.HeatSink(), [variation.field for variation in variations])

    with pytest.raises(cui.RefusedError, match=message):
        make_points(plan, variations, 0)


@pytest.mark.parametrize("draws", [None, -3, 1, 2001])
def test_a_number_of_draws_out_of_range_keeps_the_study_shown(
    app: App, draws: Optional[int]
) -> None:
    _vary(app, Variation("fin_count", 8, 12, 2))
    _run(app)
    form = app.main_view.tabs.study
    form.kind.value, form.draws.value = Kind.MONTE_CARLO, draws

    _run(app)

    assert _states(app) == [State.DONE, State.DONE]
    assert "enter 2 to 2000 draws" in app.main_view.notification.message


def test_the_section_follows_the_form(app: App) -> None:
    columns = app.main_view.tabs.sink.columns

    columns.form.fin_count.value = 3
    columns.form.fin_thickness.value = 25  # they touch: the drawing shows it

    base, *fins, _component, label, _width, height = columns.section.shapes
    assert isinstance(base, cui.PolygonShape)
    assert len(fins) == 3
    edges = [[x for x, _y in fin.points] for fin in fins if isinstance(fin, cui.PolygonShape)]
    assert max(edges[0]) > min(edges[1])
    assert sum(min(fin) + max(fin) for fin in edges) / 6 == pytest.approx(30)  # centered
    assert isinstance(height, cui.DimensionShape)
    assert height.text == "30 mm"
    assert isinstance(label, cui.TextShape)
    assert label.text == "30 mm, 60 W"

    columns.form.fin_count.value = None  # being typed: the last drawing stays
    assert len(columns.section.shapes) == 8


def test_the_air_can_be_under_0_degrees_but_not_in_a_lognormal_law() -> None:
    grid, draws = (Plan(kind, thermal.HeatSink(), ["air_temperature"]) for kind in Kind)
    cold = Variation("air_temperature", -20, 20, 3, law=Law.LOGNORMAL)

    assert [point.air_temperature for point in make_points(grid, [cold], 0)] == [-20, 0, 20]
    with pytest.raises(cui.RefusedError, match="must be over 0 and"):
        make_points(draws, [cold], 9)


def test_the_form_says_which_fields_do_not_agree_and_no_study_starts(app: App) -> None:
    view = app.main_view
    form = view.tabs.sink.columns.form
    form.fin_thickness.value = 5  # 12 fins of 5 mm on 60 mm
    form.source_width.value = 70
    form.power.value = None
    view.tabs.current_index = 1

    _run(app)

    assert form.log_view.log_message.splitlines() == [
        "- Power (W): enter a number over 0, up to 10000",
        "- 12 fins take 60 mm of the 60 mm base",
        "- The component is wider than the base",
    ]
    assert _states(app) == []
    assert view.tabs.current_index == 0  # the form's tab
    form.fin_thickness.value, form.source_width.value, form.power.value = 1, 60, 60
    form.validate()
    assert form.log_view.log_message == ""


@pytest.fixture
def held(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[threading.Event, threading.Event]]:
    """Hold the job in its third point: `reached` says that it's there, `go_on` lets it go."""
    reached, go_on = threading.Event(), threading.Event()
    solve = thermal.solve

    def held_solve(sink: thermal.HeatSink) -> thermal.Solution:
        if sink.fin_count == 6:
            reached.set()
            assert go_on.wait(30)
        return solve(sink)

    monkeypatch.setattr(study, "WRITE_EVERY", 0)  # each point is written once computed
    monkeypatch.setattr(thermal, "solve", held_solve)
    yield reached, go_on
    go_on.set()


def test_stop_keeps_the_points_computed_and_a_reopened_study_continues(
    app: App,
    tmp_path: Path,
    held: tuple[threading.Event, threading.Event],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reached, go_on = held
    view = app.main_view
    base = view.tabs.sink.columns.form.base_thickness
    base.value = 8
    _vary(app, Variation("fin_count", 4, 8, 5))
    view.buttons.run.clicked.emit()
    assert reached.wait(30)
    assert not view.buttons.run.is_enabled
    assert not view.buttons.resume.is_enabled
    assert _states(app)[:3] == [State.DONE, State.DONE, State.WAITING]
    monkeypatch.setattr(study, "WRITE_EVERY", 60)  # only Stop writes the third point

    view.buttons.stop.clicked.emit()
    go_on.set()
    view.jobs.wait(timeout=60)

    assert _states(app) == [State.DONE] * 3 + [State.WAITING] * 2
    assert view.buttons.run.is_enabled
    assert view.buttons.resume.is_enabled
    assert view.notification.message == ""
    # the points left keep the heat sink of their plan, whatever the form becomes
    base.value = 3
    path = tmp_path / "study.heatsink"
    cui.save_study(view, app.model, path)
    reopened = _app()
    cui.open_study(reopened.main_view, reopened.model, path)
    assert reopened.main_view.progress.value == 3
    [curve] = reopened.main_view.tabs.results.chart.series
    assert curve.x == [4, 5, 6]

    reopened.main_view.buttons.resume.clicked.emit()
    reopened.main_view.jobs.wait(timeout=60)

    assert _states(reopened) == [State.DONE] * 5
    assert not reopened.main_view.buttons.resume.is_enabled
    last = reopened.model.study.points.all()[-1]
    expected = thermal.solve(thermal.HeatSink(fin_count=8, base_thickness=8)).highest
    assert last.highest == pytest.approx(expected)
    assert len(reopened.main_view.tabs.results.chart.series[0].x) == 5
    reopened.model.close()


def test_stop_between_two_points_keeps_those_computed(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    view, readings = app.main_view, iter([0, 0, 1, 0])
    reached, go_on = threading.Event(), threading.Event()

    def monotonic() -> float:
        if next(readings) == 1:  # the second point is computed, and the job just looked for a Stop
            reached.set()
            assert go_on.wait(30)
        return 0

    monkeypatch.setattr(study, "time", types.SimpleNamespace(monotonic=monotonic))
    _vary(app, Variation("fin_count", 4, 8, 5))
    view.buttons.run.clicked.emit()
    assert reached.wait(30)
    view.buttons.stop.clicked.emit()
    go_on.set()
    view.jobs.wait(timeout=60)

    assert _states(app) == [State.DONE] * 3 + [State.WAITING] * 2


def test_a_study_that_fails_says_why(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    def failing(_sink: thermal.HeatSink) -> thermal.Solution:
        msg = "no memory left"
        raise MemoryError(msg)

    monkeypatch.setattr(thermal, "solve", failing)

    _run(app)

    assert app.main_view.notification.message == "The study stopped: no memory left"
    assert app.main_view.buttons.resume.is_enabled


def test_a_value_too_small_for_the_model_is_a_failed_point(app: App) -> None:
    _vary(app, Variation("air_speed", 1e-110, 2, 2))

    _run(app)

    assert _states(app) == [State.FAILED, State.DONE]


def test_the_report_downloads_with_its_figure(app: App) -> None:
    pytest.importorskip("matplotlib")
    _vary(app, Variation("fin_count", 8, 12, 2))
    _run(app)

    report = app.main_view.tabs.report
    assert report.download.prepare is not None
    assert callable(report.download.content)
    content = report.download.content(*report.download.prepare())
    assert isinstance(content, bytes)
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        assert archive.read("results.png").startswith(b"\x89PNG")
        expected = f"{report.text.text}\n![Results](results.png)\n"
        assert archive.read("report.md").decode() == expected


def test_reset_sets_the_first_inputs_and_keeps_the_results(app: App) -> None:
    view, first = app.main_view, _app().main_view
    _vary(app, Variation("fin_count", 8, 12, 2))
    _run(app)
    form, plan = view.tabs.sink.columns.form, view.tabs.study
    form.material.value, form.fin_count.value, form.power.value = 50.0, 70, 5
    plan.kind.value, plan.draws.value = Kind.MONTE_CARLO, 9
    form.validate()
    assert form.log_view.log_message != ""

    view.buttons.reset.clicked.emit()

    assert form.sink() == first.tabs.sink.columns.form.sink()
    assert form.log_view.log_message == ""
    assert plan.inputs.records == first.tabs.study.inputs.records
    assert (plan.kind.value, plan.draws.value) == (Kind.GRID, 500)
    assert _states(app) == [State.DONE, State.DONE]
    assert view.tabs.results.chart.series[0].x == [8, 12]


def test_the_study_finds_its_model_beside_it_as_a_script(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.syspath_prepend(Path(study.__file__).parent)  # as `uv run study.py` does

    try:
        script = runpy.run_path(study.__file__)
    finally:
        sys.modules.pop("thermal", None)

    assert script["thermal"].__name__ == "thermal"
