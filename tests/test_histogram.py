from __future__ import annotations

import math

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from composeui.core.histogram import HistogramMode, histogram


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
