"""Tests of the pie chart's slices: which are drawn, their places, and what a study keeps."""

from __future__ import annotations

import json
import math
from typing import TYPE_CHECKING

import numpy as np
import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from composeui.core.view import DrawnSlice, PieChartView, Slice
from tests.piecharts import EXPENSES, PiesMainView

if TYPE_CHECKING:
    from pathlib import Path


def _places(drawn: list[DrawnSlice]) -> list[tuple[str, float, float, float]]:
    return [(part.name, part.share, part.start, part.end) for part in drawn]


def test_the_slices_go_clockwise_from_the_top_as_parts_of_their_total() -> None:
    slices = [Slice("A", 3), Slice("B", 1), Slice("C", np.float64(4))]

    drawn = PieChartView.drawn_slices(slices, None, "Other")

    assert _places(drawn) == [
        ("A", 0.375, 0.0, 0.375),
        ("B", 0.125, 0.375, 0.5),
        ("C", 0.5, 0.5, 1.0),
    ]
    assert [(part.index, part.is_rest) for part in drawn] == [(0, False), (1, False), (2, False)]


def test_a_value_that_is_not_a_number_over_0_draws_no_slice() -> None:
    slices = [
        Slice("NaN", math.nan),
        Slice("Kept", 2),
        Slice("Zero", 0),
        Slice("Negative", -1),
        Slice("Infinite", math.inf),
    ]

    drawn = PieChartView.drawn_slices(slices, None, "Other")

    assert _places(drawn) == [("Kept", 1.0, 0.0, 1.0)]
    assert PieChartView.drawn_slices([Slice("Zero", 0)], None, "Other") == []


def test_past_max_slices_the_smallest_go_together_in_the_rest_last() -> None:
    drawn = PieChartView.drawn_slices(EXPENSES, 4, "Other")

    # Transport, the first of two equal values, keeps its slice; NaN counts for none
    assert _places(drawn) == [
        ("Rent", 0.5, 0.0, 0.5),
        ("Food", 0.25, 0.5, 0.75),
        ("Transport", 0.1, 0.75, pytest.approx(0.85)),
        ("Other", 0.15, pytest.approx(0.85), 1.0),
    ]
    assert [part.is_rest for part in drawn] == [False, False, False, True]
    assert drawn[-1].value == 150
    # as many as max_slices: no rest
    assert [part.name for part in PieChartView.drawn_slices(EXPENSES[:4], 4, "Other")] == [
        "Rent",
        "Food",
        "Transport",
        "Fun",
    ]


@given(values=st.lists(st.sampled_from([0, 1, 2, 3, 0.1, math.nan]), max_size=8))
@example(values=[0.1] * 7)
def test_the_drawn_slices_cover_one_turn_without_a_gap(values: list[float]) -> None:
    slices = [Slice(str(index), value) for index, value in enumerate(values)]
    drawn = PieChartView.drawn_slices(slices, 3, "Other")

    kept = [value for value in values if value > 0]
    if len(kept) == 0:
        assert drawn == []
        return
    assert drawn[0].start == 0
    assert drawn[-1].end == 1
    assert all(part.end == after.start for part, after in zip(drawn, drawn[1:]))
    assert math.fsum(part.value for part in drawn) == pytest.approx(math.fsum(kept))
    assert len(drawn) == min(len(kept), 3)


@pytest.mark.parametrize(
    ("x", "y", "name"),
    [
        (0.1, 0.9, "Rent"),  # just right of the top
        (0.1, -0.9, "Rent"),  # just right of the bottom: Rent is half a turn
        (-0.1, -0.9, "Food"),  # just left of it
        (-0.7, -0.1, "Food"),
        (-0.7, 0.3, "Transport"),
        (-0.1, 0.9, "Other"),  # just left of the top
        (0.0, 1.0, "Rent"),  # the top itself, the edge: the first slice's
        (0.1, 0.1, None),  # in the hole
        (0.8, 0.8, None),  # past the edge
    ],
)
def test_a_point_falls_in_the_slice_at_its_angle_and_none_off_the_ring(
    x: float, y: float, name: str | None
) -> None:
    drawn = PieChartView.drawn_slices(EXPENSES, 4, "Other")

    found = PieChartView.slice_at(drawn, x, y, 0.5)

    assert (found.name if found is not None else None) == name


@pytest.mark.parametrize(
    ("value", "share", "text"),
    [
        (1200, 0.4, "1200 (40%)"),
        (2.5, 0.025, "2.5 (2.5%)"),
        (1 / 3, 0.0996, "0.3333 (10%)"),  # 9.96% rounds to 10: no decimal
        (45280, 0.0004, "45280 (0.0%)"),
    ],
)
def test_a_slice_shows_its_value_and_share(value: float, share: float, text: str) -> None:
    assert DrawnSlice("A", value, share, 0, share, None, 0).text == text


def test_a_pie_refuses_a_hole_a_max_slices_or_a_color_it_can_t_draw() -> None:
    pie = PieChartView()
    with pytest.raises(ValueError, match="less than 1"):
        pie.hole = 1
    with pytest.raises(ValueError, match="less than 1"):
        pie.hole = -0.1
    with pytest.raises(ValueError, match="2 at least"):
        pie.max_slices = 1
    with pytest.raises(ValueError, match="#rrggbb"):
        Slice("A", 1, color="green")


def test_a_study_keeps_the_slices_but_not_the_pie_s_layout(tmp_path: Path) -> None:
    view = PiesMainView()
    filepath = tmp_path / "state.json"
    view.save_state(filepath)
    saved = json.dumps(json.loads(filepath.read_text()))
    for name in ("max_slices", "hole", "height"):
        assert f'"{name}"' not in saved

    view.pies.expenses.slices = []
    view.pies.expenses.hole = 0.2  # the app's, since
    view.load_state(filepath)
    assert [part.name for part in view.pies.expenses.slices] == [s.name for s in EXPENSES]
    assert math.isnan(view.pies.expenses.slices[4].value)  # Unknown
    assert view.pies.expenses.hole == 0.2
