"""The heat sink's model: its temperatures against a formula, a finer mesh and the energy."""

from __future__ import annotations

import math

import pytest

np = pytest.importorskip("numpy")

from examples.heatsink import thermal  # noqa: E402 (after the skip)
from examples.heatsink.thermal import HeatSink, solve  # noqa: E402 (after the skip)


@pytest.mark.parametrize("convection", [20.0, 200.0])
def test_a_single_fin_has_the_temperature_of_the_fin_formula(convection: float) -> None:
    # a blade 2 mm thick and 50 mm high: the temperature of a thin fin has a formula
    blade = HeatSink(
        width=2,
        source_width=2,
        fin_count=1,
        fin_thickness=2,
        base_thickness=10,
        fin_height=40,
        power=2,
    )
    k, depth, height = blade.conductivity, 0.06, 0.05
    perimeter, area = 2 * depth, 0.002 * depth
    m = math.sqrt(convection * perimeter / k / area)
    tip = convection / m / k
    flux = (math.tanh(m * height) + tip) / (1 + tip * math.tanh(m * height))
    rise = blade.power / math.sqrt(convection * perimeter * k * area) / flux

    found = solve(blade, convection=convection).highest - blade.air_temperature

    assert found == pytest.approx(rise, rel=2e-3)


def test_a_finer_mesh_hardly_changes_the_temperature() -> None:
    coarse, fine = (solve(HeatSink(), refinement=n).highest for n in (1, 2))

    assert coarse == pytest.approx(fine, abs=0.2)


def test_the_air_takes_the_whole_power_and_heats_the_part_from_the_source_up() -> None:
    residuals: list[float] = []
    sink = HeatSink(fin_count=8, power=45)

    solution = solve(sink, report=lambda _iteration, residual: residuals.append(residual))

    assert solution.convected == pytest.approx(45, rel=1e-6)
    assert residuals[-1] <= 1e-8 < residuals[-2]
    # the section: metal in the base, 8 fins of 1 mm over it, symmetrical about its middle
    metal = ~np.isnan(solution.temperatures)
    assert (solution.x[-1], solution.y[-1]) == (pytest.approx(60), pytest.approx(35))
    assert metal[0].all()
    assert (np.diff(solution.x) * metal[-1]).sum() == pytest.approx(8)
    np.testing.assert_allclose(solution.temperatures, solution.temperatures[:, ::-1])
    assert np.nanmax(solution.temperatures) == np.nanmax(solution.temperatures[0])
    assert np.nanmax(solution.temperatures) < solution.highest
    assert np.nanmin(solution.temperatures) > sink.air_temperature


def test_the_best_heat_sink_has_neither_few_fins_nor_many() -> None:
    few, best, many = (solve(HeatSink(fin_count=count)).highest for count in (4, 24, 50))

    assert best < few
    assert best < many


def test_fins_that_leave_no_gap_are_refused() -> None:
    with pytest.raises(ValueError, match="30 fins take 60 mm of the 60 mm base"):
        solve(HeatSink(fin_count=30, fin_thickness=2))
    with pytest.raises(ValueError, match="30 fins take 90 mm of the 60 mm base"):
        solve(HeatSink(fin_count=30, fin_thickness=3), convection=50)


def test_a_power_that_is_not_positive_is_refused() -> None:
    with pytest.raises(ValueError, match="'power' must be > 0"):
        HeatSink(power=0)


def test_a_solution_that_does_not_converge_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(thermal, "MOST_ITERATIONS", 5)

    with pytest.raises(ValueError, match="didn't converge in 5 iterations"):
        solve(HeatSink())
