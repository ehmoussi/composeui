"""The runs of a campaign on heat sinks: their inputs, their results, and their warm-up curves.

It stands for the files that a solver left. The same call gives the same numbers on each machine:
nothing is random.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

SIZES = {"5,000 runs": 5_000, "50,000 runs": 50_000}
#: each input, with its lowest value, its highest value, and its decimals
INPUTS = {
    "Fins": (4, 30, 0),
    "Fin thickness (mm)": (0.5, 1.5, 2),
    "Fin height (mm)": (10.0, 60.0, 1),
    "Base thickness (mm)": (2.0, 10.0, 1),
    "Air speed (m/s)": (0.5, 8.0, 2),
    "Power (W)": (20.0, 120.0, 0),
}
#: each result, with its decimals
RESULTS = {
    "Final temperature (°C)": 1,
    "Mass (g)": 1,
    "Pressure drop (Pa)": 2,
    "Cost (€)": 2,
}
#: the times of a curve, in seconds
TIMES = np.linspace(0.0, 1800.0, 200)

_WIDTH = 60.0
_DEPTH = 60.0
_AIR_TEMPERATURE = 25.0
_HOTTEST = 180.0
_HIGHEST_PRESSURE = 400.0


@dataclass(frozen=True, eq=False)
class Campaign:
    """The runs, numbered from 1. The run `n` is at the position `n - 1` of each column."""

    #: the inputs, then the results, by name. A failed run has NaN for each result.
    columns: dict[str, np.ndarray]
    _time_constants: np.ndarray

    def __len__(self) -> int:
        return len(self._time_constants)

    def curve(self, run: int) -> np.ndarray:
        """Give the temperature of the run (°C) at each of `TIMES`. A failed run has NaN."""
        if not 1 <= run <= len(self):
            msg = f"There is no run {run}"
            raise ValueError(msg)
        rise = self.columns["Final temperature (°C)"][run - 1] - _AIR_TEMPERATURE
        # the fan starts late in some runs: the temperature then goes over its final value
        late = 0.35 * (run % 7 == 0) * np.exp(-(((TIMES - 400.0) / 180.0) ** 2))
        warm_up = 1.0 - np.exp(-TIMES / self._time_constants[run - 1])
        return np.round(_AIR_TEMPERATURE + rise * (warm_up + late), 2)


def load(size: str) -> Campaign:
    """Give the campaign of one of `SIZES`."""
    count = SIZES[size]
    columns = _inputs(count)
    fins, thickness, height, base, speed, power = columns.values()
    gap = _WIDTH / fins - thickness
    # between two fins, the air goes faster and rubs more
    channel_speed = speed * (_WIDTH / (fins * gap))
    diameter = 2.0 * gap * height / (gap + height) / 1000.0
    exchange = 6.0 * np.sqrt(channel_speed) / diameter**0.2
    slope = np.sqrt(2.0 * exchange / (200.0 * thickness / 1000.0)) * height / 1000.0
    area = _DEPTH * (fins * gap + 2.0 * fins * height * np.tanh(slope) / slope) / 1e6
    rise = power * (1.0 / (exchange * area) + 0.02 + 0.15 / base)
    mass = 2.7e-3 * _DEPTH * (_WIDTH * base + fins * thickness * height)
    pressure = 0.5 * 1.2 * channel_speed**2 * (0.6 + 0.3 * _DEPTH / 1000.0 / diameter)
    cost = 1.5 + 0.012 * mass + 0.09 * fins + 0.004 * height * fins / thickness**0.5
    time_constants = 60.0 + 0.9 * mass / (exchange * area)
    results = (_AIR_TEMPERATURE + rise, mass, pressure, cost)
    # the solver stops when the aluminium is too hot for the model, or the fan cannot push the air
    failed = (_AIR_TEMPERATURE + rise > _HOTTEST) | (pressure > _HIGHEST_PRESSURE)
    for (name, decimals), values in zip(RESULTS.items(), results):
        columns[name] = np.where(failed, np.nan, np.round(values, decimals))
    return Campaign(columns, np.where(failed, np.nan, time_constants))


def _inputs(count: int) -> dict[str, np.ndarray]:
    """Spread the runs over the inputs, without a grid (Martin Roberts' R sequence)."""
    ratio = 2.0
    for _ in range(60):
        ratio = (1.0 + ratio) ** (1.0 / (len(INPUTS) + 1))
    runs = np.arange(1, count + 1)
    columns = {}
    for position, (name, (low, high, decimals)) in enumerate(INPUTS.items(), start=1):
        share = (0.5 + runs * ratio**-position) % 1.0
        columns[name] = np.round(low + share * (high - low), decimals)
    return columns
