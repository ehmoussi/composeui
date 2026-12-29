"""The heatmap's grid and the values that every backend draws it from."""

from __future__ import annotations

import math
import warnings
from typing import Any

import numpy as np
import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from composeui.core.colorscale import ColorScale, LogSpacing
from composeui.core.view import Axis, HeatmapGrid, HeatmapView, Scale


def test_a_grid_takes_numpy_rows_and_leaves_none_and_nan_cells_empty() -> None:
    grid = HeatmapGrid(np.array([[1, np.nan], [3, 4]]), columns=np.array([0, 10]), rows=["a", "b"])
    with_none = HeatmapGrid([[1, None], [3, 4]], columns=[0, 10], rows=["a", "b"])

    for found in (grid, with_none):
        assert found.columns == (0.0, 10.0)
        assert [type(label) for label in found.columns] == [float, float]
        assert math.isnan(found.values[0][1])
        assert found.value_range() == (1.0, 4.0)
        assert HeatmapView.cell_colors(found, ColorScale.sequential())[0] == ["#440154", None]


def test_names_take_a_cell_around_their_index_and_numbers_halfway_to_their_neighbours() -> None:
    grid = HeatmapGrid([[0, 0, 0]], columns=[1, 2, 4], rows=["only"])

    assert grid.column_edges() == [0.5, 1.5, 3.0, 5.0]
    assert grid.row_edges() == [-0.5, 0.5]
    assert HeatmapGrid([[0]], columns=[7], rows=["a"]).column_edges() == [6.5, 7.5]
    # a cell holds its start, the last one its end too; nothing outside them
    assert grid.cell_at(1.5, 0) == (1, 0)
    assert grid.cell_at(5.0, 0.5) == (2, 0)
    assert grid.cell_at(5.01, 0) is None
    assert grid.cell_at(1, -0.6) is None
    assert HeatmapGrid().cell_at(0, 0) is None


@given(
    centers=st.lists(st.sampled_from([-3, -1, 0, 0.5, 1, 2, 10]), min_size=1, unique=True),
    point=st.sampled_from([-3.5, -2, -1, -0.5, 0, 0.25, 0.5, 0.75, 1, 1.5, 2, 6, 10, 10.5]),
)
@example(centers=[0, 1, 10], point=0.5)  # halfway: the later cell, which holds its start
@example(centers=[0, 2], point=3.5)  # just past the last cell, which ends at 3
@example(centers=[0, 2], point=-1.5)  # just before the first, which starts at -1
def test_a_point_on_the_cells_lies_in_the_cell_of_the_nearest_number(
    centers: list[float], point: float
) -> None:
    columns = sorted(centers)
    grid = HeatmapGrid([[0.0] * len(columns)], columns=columns, rows=["row"])
    # the end cells reach as far past their numbers as toward their neighbours; 0.5 alone
    low = columns[0] - ((columns[1] - columns[0]) / 2 if len(columns) > 1 else 0.5)
    high = columns[-1] + ((columns[-1] - columns[-2]) / 2 if len(columns) > 1 else 0.5)

    found = grid.cell_at(point, 0)

    if not low <= point <= high:
        assert found is None
        return
    distances = [abs(point - center) for center in columns]
    expected = max(index for index, distance in enumerate(distances) if distance == min(distances))
    assert found == (expected, 0)


@pytest.mark.parametrize(
    ("values", "columns", "rows", "message"),
    [
        ([[1, 2]], ["a"], ["r"], "its row 0 has 2 values"),
        ([[1]], ["a"], ["r", "s"], "2 rows from 1"),
        ([[1, 2]], ["a", 1], ["r"], "mix names and numbers"),
        ([[1, 2]], [2, 1], ["r"], "finite, increasing"),
        ([[1, 2]], [1, math.inf], ["r"], "finite, increasing"),
        ([[1, math.inf]], ["a", "b"], ["r"], "infinite value"),
    ],
)
def test_a_grid_refuses_cells_its_labels_cannot_place(
    values: list[list[float]], columns: list[str | float], rows: list[str | float], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        HeatmapGrid(values, columns=columns, rows=rows)


def test_the_colors_span_the_values_unless_the_scale_has_its_own_range() -> None:
    grid = HeatmapGrid([[0, 5, 10]], columns=["a", "b", "c"], rows=["r"])

    assert HeatmapView.color_range(grid, ColorScale.sequential()) == (0, 10)
    assert HeatmapView.cell_colors(grid, ColorScale.sequential())[0] == [
        "#440154",
        "#21918c",
        "#fde725",
    ]
    own = ColorScale.sequential(low=0, high=20)
    assert HeatmapView.color_range(grid, own) == (0, 20)
    assert HeatmapView.cell_colors(grid, own)[0][2] == "#21918c"  # halfway
    # no value: no range, every cell empty
    empty = HeatmapGrid([[None]], columns=["a"], rows=["r"])
    assert HeatmapView.color_range(empty, ColorScale.sequential()) is None
    assert HeatmapView.cell_colors(empty, ColorScale.sequential()) == [[None]]


@pytest.mark.parametrize(
    ("scale", "unit"),
    [
        (ColorScale.sequential(), 1.0),
        (ColorScale.diverging(low=0.0, middle=1e-300, high=1e308), 1e306),  # NumPy overflows
    ],
)
def test_many_cells_take_the_colors_of_their_values_one_by_one(
    scale: ColorScale, unit: float
) -> None:
    """NumPy colors the cells of a large grid: the same colors, without its warnings."""
    values = [[unit * (row * column % 97) for column in range(70)] for row in range(50)]
    values[3][4] = math.nan
    grid = HeatmapGrid(values, columns=range(70), rows=range(50))
    span = HeatmapView.color_range(grid, scale)
    assert span is not None

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        colors = HeatmapView.cell_colors(grid, scale)

    assert colors == [
        [scale.color(value, low=span[0], high=span[1]) for value in row] for row in values
    ]


@pytest.mark.parametrize(
    ("value", "value_format", "text"),
    [
        (12.0, "", "12"),
        (-3.0, "", "-3"),
        (2.0e6, "", "2e+06"),
        (0.123456, "", "0.123"),
        (1234.6, "", "1235"),
        (999.5, "", "1000"),  # not 1e+03, its 3 digits
        (-0.0, "", "0"),
        (999_999.6, "", "1e+06"),
        (2.5e6, "", "2.5e+06"),
        (0.256, "{:.0%}", "26%"),
        (math.nan, "{:.2f}", ""),
    ],
)
def test_a_cell_writes_its_value_short_or_in_the_app_s_format(
    value: float, value_format: str, text: str
) -> None:
    assert HeatmapView.value_text(value, value_format) == text


def test_a_value_is_written_black_or_white_unless_the_app_gives_its_color() -> None:
    assert HeatmapView.value_ink("#fde725", None) == "#000000"  # on yellow
    assert HeatmapView.value_ink("#440154", None) == "#ffffff"  # on dark violet
    assert HeatmapView.value_ink("#440154", "#ff0000") == "#ff0000"


def test_the_hover_names_the_cell_s_column_row_and_value_after_their_titles() -> None:
    grid = HeatmapGrid([[1.5, None]], columns=[10, 20], rows=["Mon"])

    lines = HeatmapView.cell_lines(
        grid, 0, 0, x=Axis("Length", unit="m"), y=Axis(), legend_title="Stress", value_format=""
    )
    empty = HeatmapView.cell_lines(
        grid, 1, 0, x=Axis(), y=Axis("Day"), legend_title="", value_format=""
    )

    assert lines == ["Length (m): 10", "Mon", "Stress: 1.5"]
    assert empty == ["20", "Day: Mon", "-"]


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"x": Axis(scale=Scale.LOG)}, "HeatmapView.x as a log axis"),
        ({"y": Axis(scale=Scale.TIME)}, "HeatmapView.y as a time axis"),
        ({"x": Axis(minimum=0)}, "Cannot bound HeatmapView.x"),
        ({"value_format": "{:d}"}, "a format of one number"),
        ({"value_format": "{0} {1}"}, "a format of one number"),
        ({"value_format": "{0[0]}"}, "a format of one number"),
        ({"value_format": "{0.digits}"}, "a format of one number"),
        ({"value_color": "red"}, "give #rrggbb"),
    ],
)
def test_a_heatmap_refuses_what_it_cannot_draw(fields: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        HeatmapView(**fields)


def test_a_heatmap_colors_by_the_logarithm_from_its_lowest_value_over_0() -> None:
    grid = HeatmapGrid(((0, 1), (10, 100)), ("a", "b"), ("c", "d"))
    scale = ColorScale(("#000000", "#ffffff"), spacing=LogSpacing())
    assert HeatmapView.color_range(grid, scale) == (1, 100)
    assert HeatmapView.cell_colors(grid, scale) == [["#000000", "#000000"], ["#808080", "#ffffff"]]
    # none over 0: no range, so no color and no legend
    assert HeatmapView.color_range(HeatmapGrid(((0, -1),), ("a", "b"), ("c",)), scale) is None
