"""Bin samples for a histogram."""

from __future__ import annotations

import enum
import math
import sys
from bisect import bisect_right
from fractions import Fraction
from numbers import Integral
from typing import TYPE_CHECKING, Union

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

__all__ = ["HistogramMode", "histogram"]


class HistogramMode(enum.Enum):
    """What the height of each bin represents."""

    COUNT = "count"
    PERCENT = "percent"
    DENSITY = "density"


def _exact_edge(edge: Union[float, Integral]) -> Fraction:
    # Some integer scalar types do not have as_integer_ratio().
    if isinstance(edge, Integral):
        return Fraction(int(edge))
    return Fraction(*edge.as_integer_ratio())


def histogram(
    samples: Iterable[float],
    edges: Sequence[float],
    *,
    mode: HistogramMode = HistogramMode.COUNT,
) -> tuple[float, ...]:
    """Compute one height per interval between consecutive `edges`.

    Give at least two finite, strictly increasing edges.
    Each interval includes its left edge. Only the last includes its right edge.
    The calculation skips samples outside the edges and NaNs.

    `HistogramMode.COUNT` gives the number of samples in each bin.
    `HistogramMode.PERCENT` gives the percentage of samples inside the edges.
    `HistogramMode.DENSITY` divides the fraction of those samples by the bin width.
    It raises `ValueError` if a positive density is outside the range of finite floats.
    If no samples are inside the edges, all heights are zero in every mode.
    """
    edges = tuple(edges)
    bin_count = len(edges) - 1
    if (
        bin_count < 1
        or not (-math.inf < edges[0] and edges[-1] < math.inf)
        or any(not left < right for left, right in zip(edges, edges[1:]))
    ):
        msg = "Histogram needs at least two finite, increasing edges."
        raise ValueError(msg)
    mode = HistogramMode(mode)

    counts = [0] * bin_count
    for sample in samples:
        if edges[0] <= sample <= edges[-1]:
            # Search the interior edges so the last edge falls in the last bin.
            index = bisect_right(edges, sample, lo=1, hi=bin_count) - 1
            counts[index] += 1

    total = sum(counts)
    if mode is HistogramMode.COUNT or total == 0:
        return tuple(counts)
    if mode is HistogramMode.PERCENT:
        return tuple(count / total * 100 for count in counts)
    # Keep the widths and ratios exact until conversion, even for mixed int and float edges.
    exact_edges = [_exact_edge(edge) for edge in edges]
    densities: list[float] = []
    for count, left, right in zip(counts, exact_edges, exact_edges[1:]):
        density = Fraction(count, total) / (right - left)
        if density and not math.ulp(0.0) <= density <= sys.float_info.max:
            msg = "Histogram density is outside the range of finite floats."
            raise ValueError(msg)
        densities.append(float(density))
    return tuple(densities)
