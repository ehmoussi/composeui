"""Tests of `ColorScale`: the color of a value, the ticks of a legend, the colored tables."""

from __future__ import annotations

import colorsys
import math
import operator
import sys
from decimal import Decimal
from typing import TYPE_CHECKING, Any

import attrs
import numpy as np
import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from composeui.core._views.tables import ColumnKind, column_kind
from composeui.core.colorscale import ColorScale
from composeui.core.view import (
    CellStyle,
    ColorLegendView,
    Column,
    ListSource,
    MeshView,
    NodeMark,
    SourceTableView,
)
from tests.colorscales import SAMPLES, ColoredTablesMainView, Sample

if TYPE_CHECKING:
    from collections.abc import Hashable, Mapping, Sequence

    from composeui.core.signal import SignalNoArgs
    from composeui.core.view import Filter, Sort, SourceColumn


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


@pytest.mark.parametrize(
    ("value", "hues"),
    [(0.15, (200, 260)), (0.45, (90, 150)), (0.9, (0, 30))],
)
def test_a_rainbow_goes_from_blue_through_green_to_red(value: float, hues: tuple[int, int]) -> None:
    color = ColorScale.rainbow(low=0, high=1).color(value)
    assert color is not None
    red, green, blue = (int(color[index : index + 2], 16) / 255 for index in (1, 3, 5))
    hue = colorsys.rgb_to_hsv(red, green, blue)[0] * 360
    assert hues[0] <= hue <= hues[1], (color, hue)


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
        # equal but for the rounding of their computation
        (-0.4989785016466694, -0.498978501646669, ["-0.498979"]),
        (1_000_004.9999999999, 1_000_005.0000000001, ["1000005"]),
        (0.1 + 0.2, 0.1 + 0.2, ["0.3"]),
        # from a million, whole: 6 digits would round more than the unit
        (999_999.5, 999_999.5, ["1000000"]),
        (1_234_567.8, 1_234_567.8, ["1234568"]),
        (1e20, 1e20 + 1e5, ["1e+20"]),
    ],
)
def test_a_legend_s_ticks_have_the_digits_that_tell_them_apart(
    low: float, high: float, texts: list[str]
) -> None:
    marks = ColorLegendView.marks(ColorScale.sequential(), low, high)
    assert [text for _, text in marks] == texts


@pytest.mark.parametrize("view_class", [ColorLegendView, MeshView])
def test_a_legend_refuses_a_format_that_writes_no_number(
    view_class: type[ColorLegendView | MeshView],
) -> None:
    with pytest.raises(ValueError, match="a format of one number"):
        view_class(value_format="{:d}")


_JUST_ABOVE_HALF = 0.5 + 1e-15


@pytest.mark.parametrize(
    ("middle", "low", "high", "position"),
    [
        (None, 0.5, _JUST_ABOVE_HALF, 0.5),
        (0.5, 0.5 - 1e-15, _JUST_ABOVE_HALF, 0.5),  # on the middle, but for rounding
        (0.5, _JUST_ABOVE_HALF, 0.5 + 3e-15, 0.5),
        (0.0, 0.5, _JUST_ABOVE_HALF, 1.0),  # above the middle: the high color
        (1.0, 0.5, _JUST_ABOVE_HALF, 0.0),
    ],
)
def test_values_equal_but_for_rounding_take_one_color(
    middle: float | None, low: float, high: float, position: float
) -> None:
    scale = ColorScale.diverging(middle=middle)
    values = [low, (low + high) / 2, high]
    assert [scale.position(value, low=low, high=high) for value in values] == [position] * 3
    assert scale.positions_of(np.array(values), low=low, high=high).tolist() == [position] * 3
    assert len(set(scale.colors_of(values, low=low, high=high))) == 1


def test_a_range_taken_twice_is_the_same() -> None:
    # a mesh and a heatmap take the range, then color by it; a table colors by the first one
    low, high = 1.0, 1 + 8e-13
    for middle in (1 - 4e-13, 1 + 1.2e-12, 1 - 2e-12):
        scale = ColorScale.diverging(middle=middle)
        ends = scale.range(low, high)
        assert scale.range(*ends) == ends
        assert scale.position(low, low=low, high=high) == scale.position(
            low, low=ends[0], high=ends[1]
        )


def test_whole_numbers_are_exact_and_keep_their_colors() -> None:
    low, high = 10**13, 10**13 + 10
    scale = ColorScale.sequential()
    ends = (scale.colors[0], scale.colors[-1])
    assert (scale.color(low, low=low, high=high), scale.color(high, low=low, high=high)) == ends
    assert tuple(scale.colors_of(np.array([low, high]), low=low, high=high)) == ends


def test_a_narrow_range_wider_than_rounding_keeps_its_colors() -> None:
    low, high = 1e6, 1e6 + 1e-5
    scale = ColorScale.sequential()
    assert scale.range(low, high) == (low, high)
    assert (scale.color(low, low=low, high=high), scale.color(high, low=low, high=high)) == (
        scale.colors[0],
        scale.colors[-1],
    )
    assert scale.range(-1e-17, 1e-17) == (-1e-17, 1e-17)  # around 0, any width is the values' own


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
def test_an_array_of_numbers_takes_the_colors_and_places_its_values_take_one_by_one(
    values: list[float], ends: list[float], middle: float | None
) -> None:
    low, high = ends
    scale = ColorScale.diverging(middle=middle)
    one_by_one = [scale.color(value, low=low, high=high) for value in values]
    assert scale.colors_of(np.array(values), low=low, high=high) == one_by_one
    places = [
        math.nan if math.isnan(value) else scale.position(value, low=low, high=high)
        for value in values
    ]
    np.testing.assert_allclose(scale.positions_of(np.array(values), low=low, high=high), places)


def test_colors_of_takes_a_list_with_none_or_an_array_of_integers() -> None:
    scale = ColorScale(["#000000", "#ffffff"], low=0, high=10)
    assert scale.colors_of([0, None, "10", 10]) == ["#000000", None, None, "#ffffff"]
    assert scale.colors_of(np.array([0, 5, 10])) == ["#000000", "#808080", "#ffffff"]
    with pytest.raises(ValueError, match="without a range"):
        ColorScale.sequential().colors_of(np.array([1.0]))


def test_a_list_source_s_range_is_its_finite_numbers_ends_and_none_for_other_columns() -> None:
    samples = [*SAMPLES, Sample("e", math.inf), Sample("f", -2)]
    source = ListSource(Sample, {"name": "Name", "temperature": "T"}, samples)
    assert source.column_range("temperature") == (-2, 10)
    assert source.column_range("name") is None  # text
    assert ListSource(Sample, {"temperature": "T"}, SAMPLES[3:]).column_range("temperature") is None
    with pytest.raises(ValueError, match="none of this name"):
        source.column_range("depth")


@pytest.mark.skipif(sys.version_info < (3, 10), reason="`X | None` needs Python 3.10")
def test_a_column_of_optional_numbers_written_with_a_bar_has_a_range() -> None:
    # `float | None`, built at run time: the module's annotations run on Python 3.9 too
    optional_float = operator.or_(float, type(None))
    record_type = attrs.make_class("Reading", {"value": attrs.field(type=optional_float)})
    source = ListSource(record_type, {"value": "Value"}, [record_type(2.0), record_type(None)])
    assert source.column_range("value") == (2.0, 2.0)
    assert column_kind(optional_float) is ColumnKind.NUMBER


def test_a_colored_record_column_keeps_a_cell_s_own_background_and_colors_the_others() -> None:
    table = ColoredTablesMainView().tables.records
    table.cell_styles = {
        (0, 1): CellStyle(background="#ff0000"),
        (1, 1): CellStyle(mark=NodeMark.WARNING),
    }
    assert table.cell_style(0, 1).background == "#ff0000"
    assert table.cell_style(1, 1) == CellStyle(background="#21918c", mark=NodeMark.WARNING)
    assert table.shown_cell_styles()[0, 1].background == "#ff0000"
    assert table.shown_cell_styles()[1, 1].mark is NodeMark.WARNING
    assert (3, 1) not in table.shown_cell_styles()  # NaN: plain


def test_a_legend_follows_the_range_its_table_colors_by() -> None:
    tables = ColoredTablesMainView().tables
    records, source = ColorLegendView(), ColorLegendView()
    tables.records.fill_legend("temperature", records)
    tables.source.fill_legend("temperature", source)
    assert (records.low, records.high) == (source.low, source.high) == (0, 10)

    tables.records.records = [*SAMPLES, Sample("e", 20)]
    assert (records.low, records.high) == (0, 20)
    list_source = tables.source.source
    assert isinstance(list_source, ListSource)
    list_source.records = [*SAMPLES, Sample("e", -5)]  # its `changed`
    assert (source.low, source.high) == (-5, 10)

    with pytest.raises(ValueError, match="no color_scale"):
        tables.records.fill_legend("name", records)
    with pytest.raises(ValueError, match="no scale"):
        tables.source.fill_legend("name", source)


def test_a_column_without_numbers_has_no_colors_and_its_legend_no_values() -> None:
    table = ColoredTablesMainView().tables.records
    legend = ColorLegendView(low=1, high=2)
    table.fill_legend("temperature", legend)
    table.records = [Sample("a", math.nan), Sample("b", math.inf)]
    assert table.shown_cell_styles() == {}
    assert (legend.low, legend.high) == (None, None)


def test_a_scale_s_own_end_wins_over_the_column_s_numbers() -> None:
    table = ColoredTablesMainView().tables.records
    legend = ColorLegendView()
    table.fill_legend("temperature", legend)
    table.columns = [
        Column("temperature", "T", color_scale=ColorScale(["#000000", "#ffffff"], low=20))
    ]
    # every number below its low: they all take its color
    assert (legend.low, legend.high) == (20, 20)
    assert table.cell_style(2, 0).background == "#808080"  # 20 == 20: halfway
    table.columns = [Column("temperature", "T")]  # no longer colored: the legend stays
    assert (legend.low, legend.high) == (20, 20)


class _NoRangeSource:
    """A source of the samples without `column_range`, as a third party's may be."""

    def __init__(self) -> None:
        self._source = ListSource(Sample, {"name": "Name", "temperature": "T"}, SAMPLES)

    @property
    def columns(self) -> Sequence[SourceColumn]:
        return self._source.columns

    @property
    def changed(self) -> SignalNoArgs:
        return self._source.changed

    def count(self) -> int:
        return self._source.count()

    def ordered_ids(
        self, sort: Sort | None, search: str, filters: Mapping[str, Filter]
    ) -> list[Hashable]:
        return self._source.ordered_ids(sort, search, filters)

    def cells(self, ids: Sequence[Hashable], columns: Sequence[str]) -> dict[Hashable, list[Any]]:
        return self._source.cells(ids, columns)


def test_a_source_without_column_range_takes_only_scales_with_their_own_range() -> None:
    with pytest.raises(TypeError, match="has no column_range"):
        SourceTableView(
            source=_NoRangeSource(), column_colors={"temperature": ColorScale.sequential()}
        )
    table = SourceTableView(
        source=_NoRangeSource(),
        column_colors={"temperature": ColorScale.sequential(low=0, high=20)},
    )
    table.rows(0, 4)
    assert table.cell_colors(2) == [None, "#21918c"]  # 10: halfway


def test_a_large_table_colors_only_columns_its_source_has() -> None:
    table = ColoredTablesMainView().tables.source
    with pytest.raises(ValueError, match="its source has none"):
        table.column_colors = {"depth": ColorScale.sequential()}
    legend = ColorLegendView()
    table.fill_legend("temperature", legend)
    # a new source without the column: its scale goes, as its filters do; the legend stays
    table.source = ListSource(Sample, {"name": "Name"}, SAMPLES)
    assert table.column_colors == {}
    assert (legend.low, legend.high) == (0, 10)
    table.rows(0, 1)
    assert table.cell_colors(0) == []
