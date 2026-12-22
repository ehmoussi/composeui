"""The temperature of a finned heat sink cooled by air: a model in 2D, with NumPy alone.

The model takes the heat sink's cross-section, the same all along its depth, once its temperature
no longer changes. The power enters under the base, over the width of the heat source, and the air
takes it away from every other face but the base's underside. It leaves out the radiation and the
heat lost at the two ends of the fins. The air speed between the fins is an input: it doesn't fall
as their number grows. The formula of the air holds for a laminar flow, so for moderate speeds.

`solve` cuts the section into rectangles, whose edges follow the fins, writes that each one gives
as much heat as it gets, and solves these equations by conjugate gradients. A heat source
of 1 or 2 mm needs a higher `refinement`: the default one finds it a few percent too cool.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any, Optional

import attrs
import numpy as np
from numpy.typing import NDArray

if TYPE_CHECKING:
    from collections.abc import Callable

#: air near 40 °C: its conductivity (W/m/K), kinematic viscosity (m²/s) and Prandtl number
AIR_CONDUCTIVITY, AIR_VISCOSITY, AIR_PRANDTL = 0.027, 1.7e-5, 0.71
TOLERANCE = 1e-8  # the residual at which the solver stops, over the first one
MOST_ITERATIONS = 20_000


def _positive(default: float) -> Any:
    return attrs.field(default=default, validator=attrs.validators.gt(0))


@attrs.frozen
class HeatSink:
    """An aluminium heat sink by default. Its lengths are in mm."""

    conductivity: float = _positive(200.0)  # W/m/K
    width: float = _positive(60.0)
    depth: float = _positive(60.0)  # along the fins, as the air flows
    base_thickness: float = _positive(5.0)
    source_width: float = _positive(30.0)
    fin_count: int = attrs.field(
        default=12, converter=int, validator=[attrs.validators.ge(1), attrs.validators.le(200)]
    )
    fin_thickness: float = _positive(1.0)
    fin_height: float = _positive(30.0)
    air_speed: float = _positive(2.0)  # between the fins, in m/s
    power: float = _positive(60.0)  # W
    air_temperature: float = 25.0  # °C

    @property
    def gap(self) -> float:
        """The space between two fins; half of it is left beyond the first and the last."""
        return self.width / self.fin_count - self.fin_thickness

    def convection(self) -> float:
        """Get the heat that the air takes from the faces, in W/m²/K.

        By the formula of Teertstra et al. (2000) for the air between parallel fins: narrow
        gaps let the air warm up, wide ones leave it far from the faces.
        """
        if self.gap <= 0:
            fins = self.fin_count * self.fin_thickness
            msg = f"{self.fin_count} fins take {fins:g} mm of the {self.width:g} mm base"
            raise ValueError(msg)
        gap = self.gap / 1000
        reynolds = self.air_speed * gap / AIR_VISCOSITY * self.gap / self.depth
        warm = reynolds * AIR_PRANDTL / 2
        entering = 0.664 * math.sqrt(reynolds) * AIR_PRANDTL ** (1 / 3)
        entering *= math.sqrt(1 + 3.65 / math.sqrt(reynolds))
        nusselt = (warm**-3 + entering**-3) ** (-1 / 3)
        return float(nusselt * AIR_CONDUCTIVITY / gap)


@attrs.frozen(eq=False)
class Solution:
    """The temperature of each rectangle of the section, in °C, by rows from the base up."""

    x: NDArray[np.float64]  # the rectangles' edges, in mm: one more than the columns
    y: NDArray[np.float64]
    temperatures: NDArray[np.float64]  # NaN in the air
    highest: float  # on the heated face, where the part is the hottest
    convected: float  # the power that the air takes away, in W


def _cells(sink: HeatSink, refinement: int) -> tuple[Any, Any, Any]:
    """Get the rectangles' widths and heights, in m, and which of them are metal."""
    n = refinement
    half_gap = np.full(n, sink.gap / 2 / n)
    fin = np.full(2 * n, sink.fin_thickness / 2 / n)
    widths = np.tile(np.concatenate([half_gap, fin, half_gap]), sink.fin_count)
    in_fin = np.tile(np.repeat([False, True, False], [n, 2 * n, n]), sink.fin_count)
    base, height = 4 * n, 20 * n
    heights = np.repeat([sink.base_thickness / base, sink.fin_height / height], [base, height])
    metal = np.ones((base + height, len(widths)), dtype=bool)
    metal[base:] = in_fin
    shown = widths > 0  # no gap: a fin as wide as the base
    return widths[shown] / 1000, heights / 1000, metal[:, shown]


def solve(
    sink: HeatSink,
    *,
    refinement: int = 1,
    convection: Optional[float] = None,
    report: Optional[Callable[[int, float], None]] = None,
) -> Solution:
    """Get the temperatures of `sink`; `report` gets each iteration and its residual.

    `refinement` cuts each rectangle further, in both directions. `convection` replaces the
    value of `HeatSink.convection`. Raises a `ValueError` for fins that don't fit on the base,
    or when it doesn't converge.
    """
    # fins wider than the base are refused there, whatever the convection
    h = sink.convection() if convection is None or sink.gap < 0 else convection
    k, depth = sink.conductivity, sink.depth / 1000
    widths, heights, metal = _cells(sink, refinement)
    dx, dy = np.broadcast_arrays(widths, heights[:, None])
    # what passes between two rectangles of metal, from center to center, in W/K
    across = metal[:, 1:] & metal[:, :-1]
    across = across * k * depth * dy[:, 1:] * 2 / (dx[:, 1:] + dx[:, :-1])
    along = (metal[1:] & metal[:-1]) * k * depth * dx[1:] * 2 / (dy[1:] + dy[:-1])
    # and from a rectangle's center to the air beside it, on the left, on the right and above
    solid = np.pad(metal, 1)
    beside = 2 - solid[1:-1, :-2].astype(int) - solid[1:-1, 2:]
    to_air = beside * depth * dy / (1 / h + dx / 2 / k)
    to_air += ~solid[2:, 1:-1] * depth * dx / (1 / h + dy / 2 / k)
    to_air *= metal
    edges = np.concatenate([[0], np.cumsum(widths)])
    start, end = (sink.width - sink.source_width) / 2000, (sink.width + sink.source_width) / 2000
    heated = np.clip(np.minimum(edges[1:], end) - np.maximum(edges[:-1], start), 0, None)
    received = np.zeros(metal.shape)
    received[0] = sink.power * heated / heated.sum()

    total = to_air + ~metal  # 1 in the air, whose temperature stays 0
    total[:, 1:] += across
    total[:, :-1] += across
    total[1:] += along
    total[:-1] += along

    def given(rise: Any) -> Any:
        """Get the heat that each rectangle gives, for its rise over the air's temperature."""
        heat = total * rise
        heat[:, 1:] -= across * rise[:, :-1]
        heat[:, :-1] -= across * rise[:, 1:]
        heat[1:] -= along * rise[:-1]
        heat[:-1] -= along * rise[1:]
        return heat

    rise = np.zeros(metal.shape)
    left = received.copy()  # the heat that no rectangle gives yet
    # a sum, not np.linalg.norm: its BLAS spreads each iteration's few cells over every core
    first = residual = math.sqrt(float((left * left).sum()))
    direction, size, iteration = np.zeros(metal.shape), 1.0, 0
    while not residual <= TOLERANCE * first:  # also for a NaN
        if iteration == MOST_ITERATIONS:
            msg = f"The solver didn't converge in {MOST_ITERATIONS} iterations"
            raise ValueError(msg)
        scaled = left / total
        previous, size = size, float((left * scaled).sum())
        direction = scaled + size / previous * direction
        heat = given(direction)
        step = size / (direction * heat).sum()
        rise += step * direction
        left -= step * heat
        residual, iteration = math.sqrt(float((left * left).sum())), iteration + 1
        if report is not None:
            report(iteration, float(residual / first))
    # from the center of the first row down to the heated face
    face = rise[0] + received[0] * heights[0] / 2 / (k * depth * widths)
    return Solution(
        x=edges * 1000,
        y=np.concatenate([[0], np.cumsum(heights)]) * 1000,
        temperatures=np.where(metal, rise + sink.air_temperature, np.nan),
        highest=float(face.max()) + sink.air_temperature,
        convected=float((to_air * rise).sum()),
    )
