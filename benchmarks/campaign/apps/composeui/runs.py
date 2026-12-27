"""The runs of the campaigns: their filters, their order, and the rows of their table."""

from __future__ import annotations

import functools
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

import attrs
import composeui as cui
import numpy as np

from campaign import INPUTS, RESULTS, SIZES, Campaign, load

RUN, DECISION = "Run", "Decision"
KEPT, REJECTED = "Kept", "Rejected"
TEMPERATURE, MASS = "Final temperature (°C)", "Mass (g)"
PRESSURE, COST = "Pressure drop (Pa)", "Cost (€)"

Range = tuple[float, float]

#: both sizes, loaded as the server starts, which every session reads: 3 MB
CAMPAIGNS = {size: load(size) for size in SIZES}
for _campaign in CAMPAIGNS.values():
    for _values in _campaign.columns.values():
        _values.flags.writeable = False


@attrs.frozen
class RunFilter:
    """A filter on a column of the campaign; `key` names it in the page's address."""

    key: str
    column: str
    limits: Range
    step: float

    @property
    def decimals(self) -> int:
        return 0 if self.step >= 1 else 1

    def parse(self, text: str) -> Range:
        """Read a range of the page's address, "25-60"; the limits when it is not one."""
        low, high = self.limits
        try:
            values = [float(value) for value in text.split("-")]
        except ValueError:
            return self.limits
        if len(values) != 2 or not low <= values[0] <= values[1] <= high:
            return self.limits
        steps = (round((value - low) / self.step) for value in values)
        first, last = (round(low + step * self.step, self.decimals) for step in steps)
        return first, last


FILTERS = (
    RunFilter("temperature", TEMPERATURE, (25, 180), 1),
    RunFilter("mass", MASS, (0, 500), 5),
    RunFilter("pressure", PRESSURE, (0, 400), 5),
    RunFilter("cost", COST, (0, 20), 0.5),
    RunFilter("fins", "Fins", (4, 30), 1),
    RunFilter("speed", "Air speed (m/s)", (0.5, 8), 0.1),
)


def find_shown(campaign: Campaign, ranges: Iterable[tuple[str, Range]]) -> np.ndarray:
    """Tell which runs are inside each range of a column, bounds included.

    A failed run has NaN for its results, which no range holds.
    """
    shown = np.ones(len(campaign), dtype=bool)
    for column, (low, high) in ranges:
        values = campaign.columns[column]
        shown &= (values >= low) & (values <= high)
    return shown


@functools.lru_cache(maxsize=1024)
def curve(size: str, run: int) -> np.ndarray:
    return CAMPAIGNS[size].curve(run)


@functools.cache
def _order(size: str, column: str, *, descending: bool) -> np.ndarray:
    """Get the positions of all the runs in the order of a column, the failed ones last."""
    values = CAMPAIGNS[size].columns[column]
    return np.argsort(-values if descending else values, kind="stable")


class RunSource:
    """The rows of the table, a `cui.TableSource`: the runs shown, by their number.

    NumPy sorts each column once for all the sessions. The order by decision is the one of the
    moment of the sort: a decision made since moves no row. A table keeps its source: a session
    whose source changes after its start is not saved for a restart.
    """

    def __init__(self) -> None:
        self.changed: cui.Signal[()] = cui.Signal()
        self.columns = [
            cui.SourceColumn(RUN, RUN, int),
            *(cui.SourceColumn(name, name, float) for name in (*INPUTS, *RESULTS)),
            cui.SourceColumn(DECISION, DECISION),
        ]
        self.open(next(iter(CAMPAIGNS)))

    def open(self, size: str) -> None:
        """Take the runs of a campaign, all shown, until `show` tells which ones."""
        self.size = size
        self._shown = np.ones(self.count(), dtype=bool)
        self._decisions: Mapping[int, str] = {}
        self._sort: cui.Sort | None = None
        self._sorted = np.arange(self.count())

    def show(self, shown: np.ndarray, decisions: Mapping[int, str]) -> None:
        self._shown, self._decisions = shown, decisions
        self.changed.emit()

    def count(self) -> int:
        return SIZES[self.size]

    def ordered_ids(
        self, sort: cui.Sort | None, search: str, filters: Mapping[str, cui.Filter]
    ) -> list[int]:
        del search, filters  # the page has its own filters
        if sort != self._sort:
            self._sort, self._sorted = sort, self._sort_all(sort)
        return (self._sorted[self._shown[self._sorted]] + 1).tolist()

    def _sort_all(self, sort: cui.Sort | None) -> np.ndarray:
        runs = np.arange(self.count())
        if sort is None:
            return runs
        if sort.column == RUN:
            return runs[::-1] if sort.descending else runs
        if sort.column == DECISION:
            ranks = np.full(self.count(), 2)
            for run, value in self._decisions.items():
                ranks[run - 1] = (value == REJECTED) != sort.descending
            return np.argsort(ranks, kind="stable")
        return _order(self.size, sort.column, descending=sort.descending)

    def cells(self, ids: Sequence[int], columns: Sequence[str]) -> dict[int, tuple[Any, ...]]:
        values = [self._column(name, ids) for name in columns]
        return dict(zip(ids, zip(*values, strict=True), strict=True))

    def _column(self, name: str, ids: Sequence[int]) -> list[Any]:
        if name == RUN:
            return list(ids)
        if name == DECISION:
            return [self._decisions.get(run, "") for run in ids]
        values = CAMPAIGNS[self.size].columns[name][np.asarray(ids, dtype=int) - 1]
        if name in INPUTS and INPUTS[name][2] == 0:
            values = values.astype(int)
        return [None if np.isnan(value) else value for value in values.tolist()]
