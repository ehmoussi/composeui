"""The points of a chart's line or dots that a view shows: some of the data's own, none moved.

pyqtgraph's own thinning and clipping need an even, increasing x: they move or drop the points
of other series.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import numpy as np

if TYPE_CHECKING:
    import numpy.typing as npt

    Values = npt.NDArray[np.float64]

#: the points that a line keeps at most of each run in a column
_POINTS_PER_RUN = 4


def is_increasing(x: Values) -> bool:
    """Tell whether each x is at least the one before it, with none missing (NaN)."""
    return bool(np.all(x[1:] >= x[:-1]))


def points_near_view(x: Values, y: Values, low: float, high: float) -> tuple[Values, Values]:
    """Get the points from `low` to `high`, and the one on each side, of an increasing x.

    It searches the x rather than read them all: a pan of a long line's zoom stays fast.
    """
    start, end = np.searchsorted(x, low, "left"), np.searchsorted(x, high, "right")
    near = slice(max(int(start) - 1, 0), int(end) + 1)
    return x[near], y[near]


def dots_in_view(x: Values, y: Values, low: float, high: float) -> tuple[Values, Values]:
    """Get the dots whose x is from `low` to `high`, in any order."""
    is_in_view = (x >= low) & (x <= high)
    return x[is_in_view], y[is_in_view]


def line_in_view(  # noqa: PLR0913 (the line, the view, and what the view fits)
    x: Values, y: Values, low: float, high: float, columns: int, *, keeps_outside: bool
) -> tuple[Values, Values]:
    """Get the points that draw a line as all of its points do, from `low` to `high`.

    The view is `columns` narrow columns. Of a long line's points that follow each other in one
    column, it keeps the first, the lowest, the highest and the last. This needs no order of x: a
    closed curve keeps its shape.

    Past each end of the view, the line keeps the points that lead into the view and out of it,
    or as in a column with `keeps_outside`, for a view about to fit all the data.

    When a long line has more gaps (NaN) than the view has columns, those narrower than a column
    are left out: its parts are too narrow to show one by one.
    """
    drawn = np.flatnonzero(np.isfinite(x) & np.isfinite(y))
    is_long = len(drawn) > _POINTS_PER_RUN * columns
    if len(drawn) == 0 or (keeps_outside and not is_long):
        return x, y
    xs, ys = x[drawn], y[drawn]
    is_outside = (xs < low) | (xs > high)
    if not is_long and not is_outside.any():
        return x, y
    column = np.minimum(np.floor((xs - low) / (high - low) * columns), columns - 1)
    column[xs < low] = -1
    column[xs > high] = columns

    # whether the line is cut, then leaves its column, after each point
    leaves = column[1:] != column[:-1]
    is_cut = (np.diff(drawn) > 1) & (leaves | ~is_outside[1:])
    if is_long and np.count_nonzero(is_cut) > columns:
        steps = np.abs(np.diff(xs))
        is_cut &= (steps == 0) | (steps >= (high - low) / columns)
    next_starts = np.flatnonzero(is_cut | leaves) + 1
    starts, ends = np.append(0, next_starts), np.append(next_starts - 1, len(xs) - 1)

    is_run_drawn = ~is_outside[starts] | keeps_outside
    is_run_cut = is_cut[next_starts - 1]
    kept = np.zeros(len(xs), dtype=bool)
    # outside, a run's end that nothing follows leads nowhere
    kept[starts] = is_run_drawn | ~np.append(True, is_run_cut)
    kept[ends] |= is_run_drawn | ~np.append(is_run_cut, True)
    if is_long:
        for extreme in (np.minimum, np.maximum):
            kept[_first_extremes(ys, starts, extreme)[is_run_drawn]] = True
    else:
        kept |= ~is_outside

    at = np.flatnonzero(kept)
    part = np.append(0, np.cumsum(is_cut))[at]
    gaps = np.flatnonzero(np.diff(part)) + 1
    xs, ys = xs[at], ys[at]
    return np.insert(xs, gaps, xs[gaps - 1]), np.insert(ys, gaps, np.nan)


def _first_extremes(ys: Values, starts: npt.NDArray[np.intp], extreme: Any) -> Any:
    """Get the first point at the `extreme` (`np.minimum` or `np.maximum`) of each run."""
    lengths = np.diff(starts, append=len(ys))
    run = np.repeat(np.arange(len(starts)), lengths)
    at = np.flatnonzero(ys == extreme.reduceat(ys, starts)[run])
    return at[np.diff(run[at], prepend=-1) > 0]


def nearest_branch(xs: Values, ys: Values, x: float, y: float, *, holds: bool) -> int | None:
    """Get the index of the point that a line whose x can decrease shows at `x`; None without any.

    Such a line can pass `x` several times: the pass nearest to `y` counts, and of its two points,
    the nearest along the x, or with `holds`, the first one, whose value a step line holds.
    Without a pass, it is the point with the nearest x, or with `holds`, none.
    """
    is_drawn = np.isfinite(xs) & np.isfinite(ys)
    low, high = np.minimum(xs[:-1], xs[1:]), np.maximum(xs[:-1], xs[1:])
    # a step line holds its value up to a gap
    is_joined = is_drawn[:-1] & (holds | is_drawn[1:])
    passes = np.flatnonzero(is_joined & (low <= x) & (x <= high))
    if len(passes) == 0:
        drawn = np.flatnonzero(is_drawn)
        if holds or len(drawn) == 0:
            return None
        away = np.abs(xs[drawn] - x)
        nearest = drawn[away == away.min()]
        return int(nearest[np.argmin(np.abs(ys[nearest] - y))])
    before, after = xs[passes], xs[passes + 1]
    width = after - before
    # along a pass at one x, the point nearest to `y`
    is_upright = width == 0
    share = np.where(is_upright, 0, (x - before) / np.where(is_upright, 1, width))
    is_after = np.where(
        is_upright, np.abs(ys[passes + 1] - y) < np.abs(ys[passes] - y), share > 1 / 2
    )
    if holds:
        points, heights = passes, ys[passes]
    else:
        points = passes + is_after
        crossed = ys[passes] + share * (ys[passes + 1] - ys[passes])
        heights = np.where(is_upright, ys[points], crossed)
    return int(points[np.argmin(np.abs(heights - y))])
