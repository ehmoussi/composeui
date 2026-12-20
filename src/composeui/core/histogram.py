"""Bin samples for a histogram."""

from __future__ import annotations

import enum
import math
import sys
from bisect import bisect_right
from fractions import Fraction
from numbers import Integral
from typing import TYPE_CHECKING, Any, Optional, Union, cast

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    import narwhals.stable.v2 as nw
    import numpy as np
    import numpy.typing as npt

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

    A NumPy array, or a pandas or Polars series, counts without a Python loop: with NumPy
    when it is installed, else with the series' library. Other samples, and those that a
    float64 doesn't hold exactly, such as integers past ``2**53``, count one at a time in
    Python. A null in a series raises `TypeError`, as `None` in a list does.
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

    counts = _counted_in_bulk(samples, edges)
    if counts is None:
        counts = [0] * bin_count
        for sample in _exact_samples(samples):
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


def _counted_in_bulk(samples: Iterable[float], edges: Sequence[float]) -> Optional[list[int]]:
    """Count `samples` in each bin in their library, or None when the count could differ.

    The library compares in float64: only samples and edges that float64 holds exactly
    count there, so that each sample falls in the bin that Python's comparisons give.
    """
    if not hasattr(samples, "dtype"):
        return None  # a plain iterable, such as a list: no library to count in
    float_edges = [_float_edge(edge) for edge in edges]
    if None in float_edges:
        return None
    exact_edges = cast("list[float]", float_edges)
    try:
        import numpy as np  # noqa: PLC0415 (optional, and slow to import)
    except ImportError:
        series = _exact_series(samples)
        return None if series is None else _counted_by_narwhals(series, exact_edges)
    if type(samples) is np.ndarray:  # not a subclass, e.g. a masked array's own comparisons
        values = _exact_array(samples)
    else:
        series = _exact_series(samples)
        values = None if series is None else series.to_numpy()
    return None if values is None else _counted_by_numpy(values, exact_edges)


def _exact_samples(samples: Iterable[float]) -> Iterable[float]:
    """Get a NumPy array's numbers as Python numbers, which compare exactly with the edges.

    NumPy 2 compares a float32 with a Python float in float32, and a float64 or an integer
    past ``2**53`` with a large Python integer or a float in float64.
    """
    if not hasattr(samples, "dtype"):
        return samples  # a list: no NumPy to import
    try:
        # not `sys.modules`: an import waits for the end of another thread's import
        import numpy as np  # noqa: PLC0415 (optional, and slow to import)
    except ImportError:
        return samples
    samples_type = type(samples)  # not narrowed: NumPy's stubs differ by version
    if samples_type is not np.ndarray:
        return samples
    array = cast("npt.NDArray[Any]", samples)
    kind = array.dtype.kind
    if array.ndim == 1 and (
        kind in "iu" or (kind == "f" and array.dtype.itemsize <= np.dtype(np.float64).itemsize)
    ):
        return cast("list[float]", array.tolist())
    return samples


def _float_edge(edge: Union[float, Integral]) -> Optional[float]:
    """Get `edge` as a float, or None when a float doesn't hold it exactly."""
    try:
        value = float(edge)
    except OverflowError:
        return None
    return value if Fraction(value) == _exact_edge(edge) else None


#: the largest integer from which a float64 doesn't hold every integer
_FLOAT64_INTEGERS = 2**53


def _exact_array(samples: npt.NDArray[Any]) -> Optional[npt.NDArray[np.float64]]:
    """Get the samples of a NumPy array as float64, or None when float64 changes one."""
    import numpy as np  # noqa: PLC0415 (optional, and slow to import)

    kind = samples.dtype.kind
    if samples.ndim != 1:
        return None
    if kind == "f" and samples.dtype.itemsize <= np.dtype(np.float64).itemsize:
        return samples.astype(np.float64, copy=False)
    if kind in "iu" and (
        len(samples) == 0
        or (samples.min() >= -_FLOAT64_INTEGERS and samples.max() <= _FLOAT64_INTEGERS)
    ):
        return samples.astype(np.float64)
    return None


def _exact_series(samples: object) -> Optional[nw.Series[Any]]:
    """Get a series of a library as float64, or None when float64 changes a value.

    A null, which Python can't compare, counts one at a time, which raises `TypeError`; a
    float NaN that pandas calls a null too is skipped as NaN.
    """
    import narwhals.stable.v2 as nw  # noqa: PLC0415 (slow to import, only for a series)

    try:
        series = nw.from_native(samples, series_only=True, pass_through=True)
    except AttributeError:  # a library that another thread imports, without its names yet
        return None
    if not isinstance(series, nw.Series):
        return None
    dtype = series.dtype
    if dtype.is_float():
        if (series.is_null() & ~series.is_nan().fill_null(value=False)).any():
            return None
    elif (
        not dtype.is_integer()
        or series.null_count() > 0
        or (
            len(series) > 0
            and not (series.min() >= -_FLOAT64_INTEGERS and series.max() <= _FLOAT64_INTEGERS)
        )
    ):
        return None
    return series.cast(nw.Float64)


def _counted_by_numpy(values: npt.NDArray[np.float64], edges: list[float]) -> list[int]:
    """Count the float64 `values` in each bin: search the interior edges, as the loop does."""
    import numpy as np  # noqa: PLC0415 (optional, and slow to import)

    inside = values[(values >= edges[0]) & (values <= edges[-1])]
    bins = np.searchsorted(np.array(edges[1:-1], dtype=np.float64), inside, side="right")
    return [int(count) for count in np.bincount(bins, minlength=len(edges) - 1)]


def _counted_by_narwhals(series: nw.Series[Any], edges: list[float]) -> list[int]:
    """Count the float64 `series` in each bin with its library's expressions.

    Count the samples from each edge on, but past the last edge for the last: a bin's count
    is the difference of its two edges'. A NaN counts from no edge on (pandas), or from
    every edge on and past the last (Polars sorts it above every number): no bin holds it.
    """
    import narwhals.stable.v2 as nw  # noqa: PLC0415 (slow to import, only for a series)

    value = nw.col("value")
    bounds = [value >= edge for edge in edges[:-1]] + [value > edges[-1]]
    sums = [bound.sum().alias(f"bound_{i}") for i, bound in enumerate(bounds)]
    totals = [int(total) for total in series.alias("value").to_frame().select(*sums).row(0)]
    return [left - right for left, right in zip(totals, totals[1:])]
