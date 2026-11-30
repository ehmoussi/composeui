"""Tests of `ColorScale`: the color of a value, and the ticks of a legend."""

from __future__ import annotations

import math
from decimal import Decimal

import numpy as np
import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from composeui.core.colorscale import ColorScale
from composeui.core.view import ColorLegendView


def test_a_value_takes_the_color_of_its_place_between_low_and_high_clamped_past_them() -> None:
    scale = ColorScale(["#000000", "#ffffff"], low=0, high=10)
    assert scale.color(0) == "#000000"
    assert scale.color(10) == "#ffffff"
    assert scale.color(5) == "#808080"  # halfway: 127.5, rounded to even
    assert scale.color(2.5) == "#404040"
    assert scale.color(-3) == "#000000"
    assert scale.color(math.inf) == "#ffffff"
    assert scale.color(np.int64(10)) == "#ffffff"  # a number a frame gives
    assert scale.color(Decimal(10)) == "#ffffff"


@pytest.mark.parametrize("value", [None, math.nan, np.float64("nan"), "3", True])
def test_none_nan_text_and_bool_take_no_color(value: object) -> None:
    assert ColorScale.sequential(low=0, high=1).color(value) is None


def test_a_value_between_two_stops_mixes_their_colors() -> None:
    scale = ColorScale(["#000000", "#ff0000", "#ffffff"], low=0, high=1)
    assert scale.color(0.5) == "#ff0000"
    assert scale.color(0.75) == "#ff8080"


def test_a_scale_without_a_range_takes_the_one_given_and_keeps_its_own_end() -> None:
    scale = ColorScale(["#000000", "#ffffff"], high=10)
    with pytest.raises(ValueError, match="without a range"):
        scale.color(5)
    assert scale.color(5, low=0, high=100) == "#808080"  # its own high, the given low
    assert scale.range(-1, 1) == (-1, 10)
    with pytest.raises(ValueError, match="low <= high"):
        scale.range(11)
    assert ColorScale(["#000000", "#ffffff"]).color(4, low=4, high=4) == "#808080"


def test_a_diverging_scale_shows_its_middle_color_on_the_middle_whatever_the_range() -> None:
    scale = ColorScale.diverging(low=-1, high=3)
    assert scale.color(0) == scale.colors[len(scale.colors) // 2]
    assert scale.color(-1) == scale.colors[0]
    assert scale.color(3) == scale.colors[-1]
    assert scale.position(-0.5) == 0.25  # halfway down to low: a quarter
    assert scale.position(1.5) == 0.75  # halfway up to high: three quarters
    # every value above the middle: the half below unused, a value past low taken at low
    assert ColorScale.diverging().position(2, low=1, high=5) == 0.7
    assert ColorScale.diverging().position(0.5, low=1, high=5) == 0.6
    # every value below the middle: past high taken at high
    assert ColorScale.diverging().position(-3, low=-5, high=-1) == 0.2
    assert ColorScale.diverging().position(1, low=-5, high=-1) == 0.4


_GRAYS = ("#000000", "#ffffff")


@pytest.mark.parametrize(
    ("colors", "low", "high", "middle", "message"),
    [
        (("#000000",), None, None, None, "2 at least"),
        (("#000000", "red"), None, None, None, "#rrggbb"),
        (_GRAYS, 1, 1, None, "low < high"),
        (_GRAYS, math.nan, None, None, "finite"),
        (_GRAYS, 0, 1, 2, "outside"),
    ],
)
def test_a_scale_refuses_what_colors_nothing(
    colors: tuple[str, ...],
    low: float | None,
    high: float | None,
    middle: float | None,
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        ColorScale(colors, low=low, high=high, middle=middle)


def test_a_table_of_colors_runs_from_the_first_color_to_the_last() -> None:
    scale = ColorScale(["#000000", "#ff0000", "#ffffff"])
    assert scale.table(5) == ["#000000", "#800000", "#ff0000", "#ff8080", "#ffffff"]
    with pytest.raises(ValueError, match="2 at least"):
        scale.table(1)


@pytest.mark.parametrize(
    ("low", "high", "ticks"),
    [
        (0, 1, [0, 0.2, 0.4, 0.6, 0.8, 1]),
        (273.15, 300, [275, 280, 285, 290, 295, 300]),
        (-0.001, 0.001, [-0.001, -0.0005, 0, 0.0005, 0.001]),
        (0, 100_000, [0, 20_000, 40_000, 60_000, 80_000, 100_000]),
        (-3.7, 12.2, [0, 5, 10]),
        (5, 5, [5]),
        (5e-324, 1e-323, [5e-324, 1e-323]),  # two subnormals: their own ticks
    ],
)
def test_ticks_are_round_values_a_step_of_1_2_or_5_apart(
    low: float, high: float, ticks: list[float]
) -> None:
    assert ColorScale.ticks(low, high) == ticks


def test_a_range_wider_than_a_float_has_ticks_and_colors() -> None:
    # finite ends whose difference is past the largest float
    assert ColorScale.ticks(-1e308, 1e308) == [-1e308, -5e307, 0, 5e307, 1e308]
    scale = ColorScale(["#000000", "#ffffff"], low=-1e308, high=1e308)
    assert scale.color(0) == "#808080"
    assert scale.colors_of(np.array([0.0, 1e308])) == ["#808080", "#ffffff"]


@pytest.mark.parametrize(
    ("low", "high", "texts"),
    [
        (1_000_000, 1_000_005, ["1000000", "1000001", "1000002", "1000003", "1000004", "1000005"]),
        (0, 100_000, ["0", "20000", "40000", "60000", "80000", "100000"]),
        (2.5, 2.6, ["2.5", "2.52", "2.54", "2.56", "2.58", "2.6"]),
        (0, 1e20, ["0", "2e+19", "4e+19", "6e+19", "8e+19", "1e+20"]),
        (1_000_005, 1_000_005, ["1000005"]),
    ],
)
def test_a_legend_s_ticks_have_the_digits_that_tell_them_apart(
    low: float, high: float, texts: list[str]
) -> None:
    marks = ColorLegendView.marks(ColorScale.sequential(), low, high)
    assert [text for _, text in marks] == texts


def test_ticks_refuse_a_range_upside_down_or_infinite() -> None:
    with pytest.raises(ValueError, match="Cannot place ticks"):
        ColorScale.ticks(2, 1)
    with pytest.raises(ValueError, match="Cannot place ticks"):
        ColorScale.ticks(0, math.inf)


_VALUES = st.sampled_from([-1.0, 0.0, 0.25, 0.5, 1.0, 2.5, 3.0, 10.0, math.nan, math.inf])
_ENDS = st.sampled_from([-1.0, 0.0, 0.5, 1.0, 3.0])


@given(
    values=st.lists(_VALUES, max_size=8),
    ends=st.tuples(_ENDS, _ENDS).map(sorted),
    middle=st.sampled_from([None, -2.0, 0.0, 0.5, 4.0]),
)
@example(values=[0.5], ends=[1.0, 1.0], middle=None)  # all values equal
@example(values=[0.0], ends=[-1.0, 1.0], middle=0.0)  # a value on the middle
@example(values=[0.0, 3.0], ends=[0.5, 1.0], middle=0.0)  # every value above the middle
@example(values=[0.0, 3.0], ends=[-1.0, 1.0], middle=4.0)  # every value below the middle
def test_an_array_of_numbers_takes_the_colors_its_values_take_one_by_one(
    values: list[float], ends: list[float], middle: float | None
) -> None:
    low, high = ends
    scale = ColorScale.diverging(middle=middle)
    one_by_one = [scale.color(value, low=low, high=high) for value in values]
    assert scale.colors_of(np.array(values), low=low, high=high) == one_by_one


def test_colors_of_takes_a_list_with_none_or_an_array_of_integers() -> None:
    scale = ColorScale(["#000000", "#ffffff"], low=0, high=10)
    assert scale.colors_of([0, None, "10", 10]) == ["#000000", None, None, "#ffffff"]
    assert scale.colors_of(np.array([0, 5, 10])) == ["#000000", "#808080", "#ffffff"]
    with pytest.raises(ValueError, match="without a range"):
        ColorScale.sequential().colors_of(np.array([1.0]))
