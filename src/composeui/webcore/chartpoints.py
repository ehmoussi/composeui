"""The points of a chart that the page draws, and what changed in them.

A long line is thinned to what a chart can show. An answer then brings only the points that the
page lacks: a solver adds one to each curve, a sensor's window moves by one, a study fills a gap.
"""

from __future__ import annotations

import bisect
import itertools
import math
import operator
from collections.abc import Iterable, Sequence
from typing import Any, Final, NamedTuple, Optional

from composeui.core.view import ChartView, LineSeries, Series

#: the points a line sends at most, about twice a wide chart's pixels: a longer one is
#: thinned to the extremes of each bucket of its points, so its peaks stay. Dots, bars and
#: the points of a line whose x turn back are all sent
CHART_MAX_POINTS: Final = 4000
#: the widest a bucket of points is before it is split, in even shares of the x range, as many as
#: the buckets: over 1, so that a bucket of evenly spaced points, about 1 wide, stays whole
_WIDEST_BUCKET = 1.5
#: points as uPlot takes them: their x, then the y of each series, None at a gap
Columns = Sequence[Sequence[Optional[float]]]


def json_numbers(values: list[float]) -> Sequence[float | None]:
    """Get `values` for JSON, which has no NaN or infinity: None, uPlot's gap."""
    if _is_finite(values):
        return values
    return [value if math.isfinite(value) else None for value in values]


class LinePoints(NamedTuple):
    """A line's points that the page draws, and what the next ones start from (`chart_points`)."""

    x: list[float]
    y: list[float]
    thinned: _Thinned | None


class _Thinned(NamedTuple):
    """What a thinned line was made from, and the points kept of it: see `_goes_on`."""

    x: list[float]
    y: list[float]
    x_log: bool
    #: the size of the buckets, and the width past which they are split
    size: int
    width: float
    #: the indexes of the points kept
    kept: list[int]


def _thin(x: list[float], y: list[float], *, x_log: bool, last: _Thinned | None) -> _Thinned:
    """Keep each bucket's lowest and highest point, and its widest gap, of a long series.

    Its x only increase, or only decrease. The points of `last`, if any, are the first ones: while
    the buckets keep their size, only the last of these buckets and the next ones are read.
    """
    # as far along the axis as each is drawn
    places = [math.log10(value) for value in x] if x_log else x

    def thin_into(count: int) -> _Thinned:
        size = math.ceil(len(places) / count)
        width = _stepped_up(abs(places[-1] - places[0]) / count)
        first, kept = 0, []
        if last is not None and (last.size, last.width) == (size, width):
            first = (len(last.y) - 1) // size * size
            kept = last.kept[: bisect.bisect_left(last.kept, first)]
        kept = _kept_points(places, y, _bucket_starts(places, size, width, first), kept)
        return _Thinned(x, y, x_log, size, width, kept)

    # a bucket without a gap keeps two points: with few gaps, buckets of three fit. One with gaps
    # keeps five, at most ten, and the wide buckets split into at most as many again
    thinned = thin_into(CHART_MAX_POINTS // 3)
    for share in (5, 10, 20):
        if len(thinned.kept) > CHART_MAX_POINTS:
            thinned = thin_into(CHART_MAX_POINTS // share)
    return thinned


def _bucket_starts(places: list[float], size: int, width: float, first: int = 0) -> list[int]:
    """Get where each bucket of the points starts, from `first` on: every `size`, or less.

    With uneven x, such as a solver's adaptive step, a few points apart can cross most of the
    chart: in one bucket, they would keep only two. So a bucket wider than `width` is split by x.

    A point added at the end changes the last bucket alone, until all of them grow at once, by a
    point or by a step of `width`. So the page has nearly all the points that are kept.
    """
    starts: list[int] = []
    for start in range(first, len(places), size):
        end = min(start + size, len(places))
        starts.append(start)
        if abs(places[end - 1] - places[start]) > _WIDEST_BUCKET * width:
            columns = [place // width for place in places[start:end]]
            starts += [
                start + index
                for index in range(1, len(columns))
                if columns[index] != columns[index - 1]
            ]
    return starts


def _stepped_up(width: float) -> float:
    """Get the next of the widths that are each a fifth larger than the one before."""
    return 0.0 if width == 0 else 2.0 ** (math.ceil(math.log2(width) * 4) / 4)


def _kept_points(
    places: list[float], y: list[float], starts: list[int], before_starts: list[int]
) -> list[int]:
    """Get the indexes of the points that `_thin` keeps, in order.

    They are the two ends of the line, and at most ten points a bucket.

    Those of the buckets before the first of `starts` are given.

    A gap is kept with the points on each side of it, so that it takes its own room. With its
    bucket's extremes alone, it would reach from one to the other: a series with a small gap in
    each bucket would be all gaps. Of the gaps within a bucket, the widest is kept. So are those at
    its two ends: they can go on far past it.
    """
    # the ends of the line, which can be no extremes: the last one is a live curve's new point
    kept = {0, len(y) - 1, *before_starts}
    for start, end in zip(starts, [*starts[1:], len(y)]):
        part = y[start:end]
        if math.isfinite(sum(part)):  # no gap, tested at once: the usual bucket
            if start > 0 and not math.isfinite(y[start - 1]):
                kept.add(start)  # where the gap of the bucket before ends
            kept.add(start + part.index(min(part)))
            kept.add(start + part.index(max(part)))
            continue
        drawn = [index for index in range(start, end) if math.isfinite(y[index])]
        if len(drawn) == 0:
            kept.update((max(start - 1, 0), start))
            continue
        if drawn[0] == start > 0 and not math.isfinite(y[start - 1]):
            kept.add(start)  # where the gap of the bucket before ends
        kept.add(min(drawn, key=y.__getitem__))
        kept.add(max(drawn, key=y.__getitem__))
        if drawn[0] > start:
            kept.update((max(start - 1, 0), start, drawn[0]))
        if drawn[-1] < end - 1:
            kept.update((drawn[-1], drawn[-1] + 1))
        within = [(before, after) for before, after in zip(drawn, drawn[1:]) if after > before + 1]
        if len(within) > 0:
            before, after = max(within, key=lambda gap: abs(places[gap[1]] - places[gap[0]]))
            kept.update((before, before + 1, after))
    return sorted(kept)


def chart_points(
    series: Series,
    categories: list[str],
    *,
    x_log: bool,
    y_log: bool,
    last: LinePoints | None = None,
) -> LinePoints:
    """Get the points that the page draws of a series: bars and dots by ascending x.

    A log axis' values it can't show are left out (`ChartView.drawn_points`), and a bar
    series or a histogram gives the bars it draws (`ChartView.bars_of`). Only a line is thinned:
    each dot is a measurement that no other one stands for, and a bar left out would be a hole, or
    leave a stack's other bars without their base. `last` is what a line's points before gave.
    """
    if series.is_bars:
        xs, ys = ChartView.bars_of(series, categories, y_log=y_log)
    else:
        xs, ys = ChartView.drawn_points(series, x_log=x_log, y_log=y_log)
    if isinstance(series, LineSeries):
        return _line_points(xs, ys, x_log=x_log, last=None if last is None else last.thinned)
    if _is_finite(xs) and is_ascending(xs):
        return LinePoints(xs, ys, None)
    points = [(x, y) for x, y in zip(xs, ys) if math.isfinite(x)]
    if not is_ascending([x for x, _y in points]):
        points.sort(key=lambda point: point[0])
    return LinePoints([point[0] for point in points], [point[1] for point in points], None)


def _line_points(
    xs: list[float], ys: list[float], *, x_log: bool, last: _Thinned | None
) -> LinePoints:
    """Get a line's points in the order that joins them, the data's; a long one is thinned.

    Not one whose x turn back, such as a closed curve: a bucket of its points can hold any part
    of its shape, which its lowest and highest points alone don't give.
    """
    if last is not None and not _goes_on(last, xs, ys, x_log=x_log):
        last = None
    if last is not None:
        x, y, is_thinned = xs, ys, True
    else:
        x, y = (xs, ys) if _is_finite(xs) else _gaps_without_x(xs, ys)
        is_thinned = len(x) > CHART_MAX_POINTS and (is_ascending(x) or is_ascending(x[::-1]))
    if not is_thinned:
        return LinePoints(x, y, None)
    thinned = _thin(x, y, x_log=x_log, last=last)
    kept = thinned.kept
    return LinePoints([x[index] for index in kept], [y[index] for index in kept], thinned)


def _goes_on(last: _Thinned, xs: list[float], ys: list[float], *, x_log: bool) -> bool:
    """Tell whether a line is the last one with points added at its end, its x ascending."""
    count = len(last.y)
    added = xs[count - 1 :]
    return (
        x_log is last.x_log
        and xs[:count] == last.x
        and ys[:count] == last.y
        and _is_finite(added)
        and is_ascending(added)
        and last.x[0] < last.x[-1]
    )


def _gaps_without_x(xs: list[float], ys: list[float]) -> tuple[list[float], list[float]]:
    """Make each point without an x, which no place draws, a gap after the point before it."""
    x: list[float] = []
    y: list[float] = []
    for point_x, point_y in zip(xs, ys):
        if math.isfinite(point_x):
            x.append(point_x)
            y.append(point_y)
        elif len(x) > 0:
            x.append(x[-1])
            y.append(math.nan)
    return x, y


def is_ascending(x: list[float]) -> bool:
    return all(map(operator.le, x, itertools.islice(x, 1, None)))


def _is_finite(values: Iterable[float]) -> bool:
    return all(map(math.isfinite, values))


def points_change(old: Sequence[Columns], new: Sequence[Columns]) -> list[dict[str, Any]] | None:
    """Get what turns the `old` points into the `new` ones; None when they have little in common.

    One change for each group of columns, all of the same x.
    """
    if len(old) != len(new):
        return None
    changes: list[dict[str, Any]] = []
    for before, after in zip(old, new):
        change = _columns_change(before, after)
        if change is None:
            return None
        changes.append(change)
    return changes


def _columns_change(old: Columns, new: Columns) -> dict[str, Any] | None:
    """Get how the page makes the rows of `new` from those of `old`.

    It drops the first ones (``drop``), keeps the next ones (``keep``), changes some of their
    values (``set``: a column, a row and its value), then adds the last ones (``add``).
    """
    old_x, x = old[0], new[0]
    if len(old) != len(new) or len(old_x) == 0 or len(x) == 0:
        return None
    drop = 0
    if x[0] != old_x[0]:
        # a window that moves: its first point was further in the last one
        try:
            drop = old_x.index(x[0])
        except ValueError:
            return None
    keep = _common_length(old_x[drop:], x)
    # past half of the points, all of them cost about as much, and the page reads them faster
    most = (len(new) * len(x) // 2 - len(new) * (len(x) - keep)) // 3
    if most < 0:
        return None
    values: list[tuple[int, int, float | None]] = []
    for number, (before, after) in enumerate(zip(old[1:], new[1:]), start=1):
        kept_before, kept_after = before[drop : drop + keep], after[:keep]
        # compared at once first: nearly always the same
        if kept_before != kept_after:
            changed = (
                (number, row, value)
                for row, (last, value) in enumerate(zip(kept_before, kept_after))
                if last != value
            )
            # no more than what tells that they are too many
            values += itertools.islice(changed, most + 1 - len(values))
            if len(values) > most:
                return None
    change: dict[str, Any] = {"drop": drop, "keep": keep}
    if len(values) > 0:
        change["set"] = values
    if keep < len(x):
        change["add"] = [column[keep:] for column in new]
    return change


def _common_length(first: Sequence[float | None], second: Sequence[float | None]) -> int:
    """Get how many values are the same from the start of both."""
    length = min(len(first), len(second))
    if first[:length] == second[:length]:
        return length
    return next(row for row, (a, b) in enumerate(zip(first, second)) if a != b)
