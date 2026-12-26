"""plotext's fill of an area, made quick for a line that goes through many dots.

Delete this module when the charts leave plotext, or when plotext no longer needs it.
"""

from __future__ import annotations

from typing import Any

from plotext import _utility

#: plotext's own fill: it looks for each dot in a list of all those before it, so the area of
#: a noisy line takes a time that grows with the square of its dots. Read from where
#: `use_quick_fill` keeps it, when this module is loaded again
plotext_fill = getattr(_utility, "own_fill_data", _utility.fill_data)


def fill_data(
    xs: list[int], ys: list[float], level: int | str, *looks: list[Any]
) -> list[list[Any]]:
    """Get the dots between a line's dots and `level`, the same ones as plotext's own fill.

    Each of `looks`, such as the colors, has an item per dot. A column of dots is filled once, from
    the lowest of its dots and the level to the highest.
    """
    if isinstance(level, str) or any(look != look[:1] * len(xs) for look in looks):
        # up to the next dot, or dots that look different: the order of the dots matters
        filled: list[list[Any]] = plotext_fill(xs, ys, level, *looks)
        return filled
    columns: dict[int, tuple[float, float]] = {}
    for x, y in zip(xs, ys):
        # dots that rise to the level stop just before it; a gap, NaN, is a dot at the level: `max`
        # keeps its first argument then
        start, end = (y, level - 1) if y < level else (level, max(level, y))
        lowest, highest = columns.get(x, (start, end))
        columns[x] = min(lowest, start), max(highest, end)
    filled_xs: list[int] = []
    filled_ys: list[int] = []
    for x, (lowest, highest) in columns.items():
        rows = range(int(lowest), int(highest) + 1)
        filled_xs += [x] * len(rows)
        filled_ys += rows
    return [filled_xs, filled_ys, *(look[:1] * len(filled_xs) for look in looks)]


def use_quick_fill() -> None:
    """Make plotext fill its areas with `fill_data`, in the whole process."""
    _utility.own_fill_data = plotext_fill
    _utility.fill_data = fill_data
