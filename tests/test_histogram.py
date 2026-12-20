from __future__ import annotations

import decimal
import math
import sys
import types
from typing import TYPE_CHECKING

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from composeui.core import histogram as histogram_module
from composeui.core.histogram import HistogramMode, histogram

if TYPE_CHECKING:
    from collections.abc import Iterable


def test_histogram_includes_the_last_edge_and_skips_samples_outside_the_edges() -> None:
    samples = [-math.inf, -1, 0, 1, 1, 3, 4, math.inf, math.nan]
    edges = [0, 1, 3]

    assert histogram(iter(samples), edges) == (1, 3)
    assert histogram(samples, edges, mode=HistogramMode.PERCENT) == (25, 75)
    assert histogram(samples, edges, mode=HistogramMode.DENSITY) == (0.25, 0.375)


@given(
    samples=st.lists(st.integers(-8, 8)),
    edges=st.sets(st.integers(-6, 6), min_size=2),
)
@example(samples=[], edges={0, 1})
def test_histogram_counts_by_interval_and_normalizes_the_area(
    samples: list[int], edges: set[int]
) -> None:
    sorted_edges = sorted(edges)
    intervals = list(zip(sorted_edges, sorted_edges[1:]))
    expected = [sum(left <= sample < right for sample in samples) for left, right in intervals]
    expected[-1] += samples.count(sorted_edges[-1])
    assert histogram(samples, sorted_edges) == tuple(expected)

    percentages = histogram(samples, sorted_edges, mode=HistogramMode.PERCENT)
    densities = histogram(samples, sorted_edges, mode=HistogramMode.DENSITY)
    areas = [height * (right - left) for height, (left, right) in zip(densities, intervals)]
    total = sum(expected)
    shares = [count / total if total else 0 for count in expected]
    assert percentages == pytest.approx([share * 100 for share in shares])
    assert areas == pytest.approx(shares)


@pytest.mark.parametrize(
    "edges",
    [[], [0], [0, 0], [1, 0], [0, math.nan, 1], [0, math.inf], [-math.inf, 0]],
)
def test_histogram_refuses_edges_that_do_not_define_finite_bins(edges: list[float]) -> None:
    with pytest.raises(ValueError, match="finite, increasing edges"):
        histogram([], edges)


@pytest.mark.parametrize(("width", "expected"), [(1, 1.0), (3, 1 / 3)])
def test_histogram_preserves_widths_across_mixed_integer_and_float_edges(
    width: int, expected: float
) -> None:
    start = 2**53
    assert histogram([start], [float(start), start + width], mode=HistogramMode.DENSITY) == (
        expected,
    )


@pytest.mark.parametrize(
    ("edges", "expected"),
    [([0, 10**310], 1e-310), ([-1e308, 1e308], 5e-309)],
)
def test_histogram_computes_a_finite_density_for_very_wide_bins(
    edges: list[float], expected: float
) -> None:
    assert histogram([0], edges, mode=HistogramMode.DENSITY) == (expected,)


@pytest.mark.parametrize("edges", [[0.0, 1e-310], [0, 10**330]])
def test_histogram_refuses_a_density_outside_the_float_range(edges: list[float]) -> None:
    assert histogram([0], edges) == (1,)
    with pytest.raises(ValueError, match="density is outside the range of finite floats"):
        histogram([0], edges, mode=HistogramMode.DENSITY)


#: edges that a float64 holds exactly but 2**53 + 1; float32 rounds 0.7 down, and float64
#: rounds 2**53 + 3 up to 2**53 + 4
_EDGES = [-1, 0, 0.5, 0.7, 1, 2.5, 2**53 + 1, 2**53 + 4, float(2**53 + 4), 2**53 + 8]
_FLOATS = [
    *sorted(
        {
            near
            for edge in _EDGES[:-4]
            for near in (math.nextafter(edge, -math.inf), edge, math.nextafter(edge, math.inf))
        }
    ),
    -5.0,
    7.0,
    2.0**53,
    math.inf,
    -math.inf,
    math.nan,
]
_INTEGERS = [-2, -1, 0, 1, 2, 3, 2**53 + 3, 2**53 + 4]
_COLUMNS = [
    "numpy float64",
    "numpy float32",
    "numpy int64",
    "polars float64",
    "polars float32",
    "polars int64",
    "pandas float64",
    "pandas int64",
]


def _column(kind: str, values: list[float]) -> tuple[Iterable[float], list[float]]:
    """Build a column of `kind` holding `values`, and the Python numbers it holds."""
    np = pytest.importorskip("numpy")
    pl = pytest.importorskip("polars")
    pd = pytest.importorskip("pandas")
    library, dtype = kind.split()
    array = np.array(values, dtype=dtype)
    column: Iterable[float] = array
    if library == "polars":
        column = pl.Series(array)
    elif library == "pandas":
        column = pd.Series(array)
    return column, array.tolist()


@st.composite
def _kinds_and_values(draw: st.DrawFn) -> tuple[str, list[float]]:
    """Draw a kind of column, and its values: integers for an integer column."""
    kind = draw(st.sampled_from(_COLUMNS))
    pool: list[float] = [*_INTEGERS] if kind.endswith("int64") else _FLOATS
    return kind, draw(st.lists(st.sampled_from(pool)))


@given(
    column=_kinds_and_values(),
    edges=st.sets(st.sampled_from(_EDGES), min_size=2),
    mode=st.sampled_from(HistogramMode),
    without_numpy=st.booleans(),
)
@example(  # float32 holds 0.7 below float64's, and NumPy compares it with float32's
    column=("numpy float32", [0.7]),
    edges={0.7, 1},
    mode=HistogramMode.COUNT,
    without_numpy=False,
)
@example(
    column=("polars float32", [0.7]),
    edges={0.7, 1},
    mode=HistogramMode.COUNT,
    without_numpy=True,
)
@example(  # an edge that float64 can't hold: the float32 sample counts as in a list
    column=("numpy float32", [0.7]),
    edges={0.7, 1, 2**53 + 1},
    mode=HistogramMode.COUNT,
    without_numpy=False,
)
@example(  # a series' samples, rounded up by float64 to the next edge
    column=("polars int64", [2**53 + 3]),
    edges={0, 2**53 + 4, 2**53 + 8},
    mode=HistogramMode.COUNT,
    without_numpy=True,
)
@example(
    column=("polars int64", [2**53 + 3]),
    edges={0, 2**53 + 4, 2**53 + 8},
    mode=HistogramMode.COUNT,
    without_numpy=False,
)
@example(
    column=("pandas int64", [2**53 + 3]),
    edges={0, 2**53 + 4, 2**53 + 8},
    mode=HistogramMode.COUNT,
    without_numpy=False,
)
@example(column=("polars int64", []), edges={0, 1}, mode=HistogramMode.COUNT, without_numpy=False)
@example(  # an integer array that the loop counts, and float edges
    column=("numpy int64", [2**53 + 3]),
    edges={0.0, float(2**53 + 4), float(2**53 + 8)},
    mode=HistogramMode.COUNT,
    without_numpy=False,
)
@example(  # a float64 array that the loop counts, below an edge that float64 can't hold
    column=("numpy float64", [2.0**53]),
    edges={2**53 + 1, 2**53 + 4},
    mode=HistogramMode.COUNT,
    without_numpy=False,
)
@example(  # float64 rounds the sample up to the next edge
    column=("numpy int64", [2**53 + 3]),
    edges={0, 2**53 + 4, 2**53 + 8},
    mode=HistogramMode.COUNT,
    without_numpy=False,
)
@example(  # Polars sorts NaN above every number, past the last edge
    column=("polars float64", [math.nan, 1.0]),
    edges={0, 1},
    mode=HistogramMode.COUNT,
    without_numpy=True,
)
def test_histogram_of_a_library_column_counts_as_of_its_python_numbers(
    column: tuple[str, list[float]],
    edges: set[float],
    mode: HistogramMode,
    without_numpy: bool,
) -> None:
    kind, values = column
    samples, numbers = _column(kind, values)
    sorted_edges = sorted(edges)
    expected = histogram(numbers, sorted_edges, mode=mode)
    with pytest.MonkeyPatch.context() as monkeypatch:
        if without_numpy and kind.startswith("polars"):
            monkeypatch.setitem(sys.modules, "numpy", None)
        heights = histogram(samples, sorted_edges, mode=mode)
    assert heights == expected
    assert [type(height) for height in heights] == [type(height) for height in expected]


@pytest.mark.parametrize(
    ("kind", "without_numpy"),
    [
        ("numpy float64", False),
        ("numpy int64", False),
        ("polars float64", False),
        ("pandas float64", False),
        ("polars float64", True),
        ("polars int64", True),
    ],
)
def test_histogram_counts_a_library_column_in_its_library(
    kind: str,
    without_numpy: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    values: list[float] = (
        [-1, 0, 1, 1, 2] if kind.endswith("int64") else [-1, 0, 0.5, 1, 2, math.nan]
    )
    samples, numbers = _column(kind, values)
    expected = histogram(numbers, [0, 1, 2])
    if without_numpy:
        monkeypatch.setitem(sys.modules, "numpy", None)

    def refuse(*_arguments: object, **_options: object) -> int:
        msg = "searched the bin of one sample at a time"
        raise AssertionError(msg)

    # the loop over the samples searches each one's bin: a new loop needs a new check
    monkeypatch.setattr(histogram_module, "bisect_right", refuse)

    assert histogram(samples, [0, 1, 2]) == expected


def test_histogram_of_a_masked_array_skips_its_masked_samples() -> None:
    np = pytest.importorskip("numpy")
    samples = np.ma.array([0.5, 1.5, 0.6], mask=[False, True, False])

    assert histogram(samples, [0, 1, 2]) == (2, 0)


@pytest.mark.parametrize("library", ["polars", "pandas"])
@pytest.mark.parametrize("dtype", ["Float64", "Int64"])
def test_histogram_of_a_series_with_a_null_raises_as_of_a_list_with_none(
    library: str, dtype: str
) -> None:
    pl = pytest.importorskip("polars")
    pd = pytest.importorskip("pandas")
    if library == "polars":
        samples = pl.Series([1, None], dtype=getattr(pl, dtype))
    else:
        samples = pd.Series([1, None], dtype=dtype)

    with pytest.raises(TypeError):
        histogram(samples, [0, 2])


@pytest.mark.parametrize(
    ("edges", "expected"),
    [([0, 2**53 + 1, 2**53 + 2], (1, 0)), ([0, 10**400], (1,))],
    ids=["past 2**53", "past the floats"],
)
def test_histogram_of_an_array_by_edges_that_float64_cannot_hold_counts_them_exactly(
    edges: list[int], expected: tuple[int, ...]
) -> None:
    np = pytest.importorskip("numpy")

    assert histogram(np.array([2**53]), edges) == expected


def test_histogram_of_a_decimal_series_counts_it_exactly() -> None:
    pl = pytest.importorskip("polars")
    samples = pl.Series([decimal.Decimal("0.2999999999999999888")])  # below the float 0.3

    assert histogram(samples, [0, 0.3, 1]) == (1, 0)


def test_histogram_of_a_two_dimensional_array_raises_as_python_does() -> None:
    np = pytest.importorskip("numpy")

    with pytest.raises(ValueError, match="ambiguous"):
        histogram(np.array([[0.5, 1.5]]), [0, 1, 2])


class _OtherColumn(list[float]):
    """A column of a library that narwhals doesn't read, such as an xarray `DataArray`."""

    dtype = "float64"


@pytest.mark.parametrize("without_numpy", [False, True])
def test_histogram_of_a_column_that_narwhals_cannot_read_counts_one_at_a_time(
    without_numpy: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if without_numpy:
        monkeypatch.setitem(sys.modules, "numpy", None)

    assert histogram(_OtherColumn([0.5, 1.5, 2.0]), [0, 1, 2]) == (1, 2)


def test_histogram_of_a_list_reads_no_numpy_that_another_thread_imports(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # as another thread leaves NumPy while it imports it: without its names yet
    monkeypatch.setitem(sys.modules, "numpy", types.ModuleType("numpy"))

    assert histogram([0.5, 1.5], [0, 1, 2]) == (1, 1)


def test_histogram_of_a_column_reads_no_library_that_another_thread_imports(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # narwhals looks for pandas among the modules: another thread may still import it
    monkeypatch.setitem(sys.modules, "pandas", types.ModuleType("pandas"))

    assert histogram(_OtherColumn([0.5, 1.5, 2.0]), [0, 1, 2]) == (1, 2)
