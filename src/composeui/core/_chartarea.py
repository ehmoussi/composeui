"""The parts of a chart's line and the area under it, for what draws them with NumPy."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import numpy as np

if TYPE_CHECKING:
    import numpy.typing as npt

    Values = npt.NDArray[np.float64]


def line_parts(is_drawn: npt.NDArray[np.bool_]) -> tuple[Any, Any]:
    """Get where each part of a line between two gaps starts, and its last point."""
    edges = np.flatnonzero(np.diff(is_drawn, prepend=False, append=False))
    return edges[::2], edges[1::2] - 1


def turns_back(xs: Values) -> bool:
    """Tell whether a line's x increase then decrease, or the reverse, as a closed curve's do."""
    steps = np.diff(xs[np.isfinite(xs)])
    return bool((steps > 0).any() and (steps < 0).any())


def area_outlines(
    xs: Values, ys: Values, base: float, *, longest: int | None = None
) -> tuple[Values, Values]:
    """Get the outlines of the area between a line and `base`, each followed by a gap (NaN).

    One for each run of points between two gaps whose x don't turn back. All go toward the larger
    x: painted together by their winding, those that overlap add up. Painted by the odd-even rule,
    or drawn as the line goes, they would cancel out below a closed curve.

    With `longest`, a run is also cut at each multiple of `longest` points of the line, into
    outlines side by side: none has more steps.
    """
    is_drawn = np.isfinite(xs) & np.isfinite(ys)
    first, last = line_parts(is_drawn)
    sides = np.sign(np.diff(np.where(is_drawn, xs, 0)))
    # a step up or down the same x goes on as the step before it
    known = np.where(sides != 0, np.arange(len(sides)), 0)
    sides = sides[np.maximum.accumulate(known)]
    is_step = is_drawn[1:] & is_drawn[:-1]
    # a point where the line turns back ends a run and starts the next one
    turns = np.flatnonzero(is_step[1:] & is_step[:-1] & (sides[1:] != sides[:-1])) + 1
    if longest is not None:
        cuts = np.arange(longest, len(xs) - 1, longest)
        turns = np.union1d(turns, cuts[is_step[cuts] & is_step[cuts - 1]])
    starts, ends = np.sort(np.append(first, turns)), np.sort(np.append(last, turns))

    sizes = ends - starts + 1
    nth = np.arange(sizes.sum()) - np.repeat(np.cumsum(sizes) - sizes, sizes)
    is_back = np.repeat(xs[starts] > xs[ends], sizes)
    at = np.where(is_back, np.repeat(ends, sizes) - nth, np.repeat(starts, sizes) + nth)
    lows, highs = np.minimum(xs[starts], xs[ends]), np.maximum(xs[starts], xs[ends])
    # after each run, down to the base, back under its start, then a gap
    level, gap = np.full(len(starts), float(base)), np.full(len(starts), np.nan)
    after = np.repeat(np.cumsum(sizes), 3)
    return (
        np.insert(xs[at], after, np.column_stack([highs, lows, gap]).ravel()),
        np.insert(ys[at], after, np.column_stack([level, level, gap]).ravel()),
    )
