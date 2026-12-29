"""The points of a chart that the page draws, and what changed in them."""

from __future__ import annotations

import itertools
import math
from typing import Any, Optional

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from composeui.core.view import Series
from composeui.webcore import chartpoints
from composeui.webcore.chartpoints import chart_points, points_change

Rows = list[tuple[float, Optional[float]]]


def _changed(columns: list[list[float | None]], change: dict[str, Any]) -> list[list[float | None]]:
    """Change the points that a page has, as its script does."""
    kept = [column[change["drop"] :][: change["keep"]] for column in columns]
    for column, row, value in change.get("set", []):
        kept[column][row] = value
    added = change.get("add", [[] for _ in kept])
    return [[*column, *more] for column, more in zip(kept, added)]


_values = st.sampled_from([0.0, 1.0, 2.5, None])


@given(
    rows=st.lists(st.tuples(st.sampled_from([0.0, 1.0, 1.5]), _values), min_size=1, max_size=12),
    dropped=st.integers(0, 4),
    filled=st.dictionaries(st.integers(0, 11), _values, max_size=3),
    added=st.lists(st.tuples(st.sampled_from([0.0, 1.0]), _values), max_size=4),
)
@example(rows=[(1.0, 2.5), (1.0, 0.0), (0.0, 1.0)], dropped=1, filled={}, added=[])  # x twice
def test_a_change_makes_the_new_points_of_the_last_ones(
    rows: Rows, dropped: int, filled: dict[int, float | None], added: Rows
) -> None:
    """A window that moves, gaps filled and points added, at once or not."""
    # by ascending x: each step from the x before
    x, old_y = (
        [sum(step for step, _y in rows[: at + 1]) for at in range(len(rows))],
        [y for _step, y in rows],
    )
    new_y = [filled.get(at, y) for at, y in enumerate(old_y)]
    new_x = [*x[dropped:], *(x[-1] + at + step for at, (step, _y) in enumerate(added, start=1))]
    old: list[list[float | None]] = [[*x], old_y]
    new: list[list[float | None]] = [[*new_x], [*new_y[dropped:], *(y for _step, y in added)]]

    changes = points_change([old], [new])

    # None: all the points are sent
    assert changes is None or _changed(old, changes[0]) == new


def test_a_change_holds_only_what_the_page_lacks() -> None:
    x: list[float | None] = [float(value) for value in range(1000)]
    empty: list[float | None] = [None] * 1000

    assert points_change([[x[:999], x[:999]]], [[x, x]]) == [
        {"drop": 0, "keep": 999, "add": [[999], [999]]}
    ]
    assert points_change([[x[:999], x[:999]]], [[x[1:], x[1:]]]) == [
        {"drop": 1, "keep": 998, "add": [[999], [999]]}
    ]
    assert points_change([[x, empty]], [[x, [*empty[:12], 4.7, *empty[13:]]]]) == [
        {"drop": 0, "keep": 1000, "set": [(1, 12, 4.7)]}
    ]
    # a dot between the others: those after it come again, with their x
    assert points_change([[x, x]], [[[*x[:900], 899.5, *x[900:]]] * 2]) == [
        {"drop": 0, "keep": 900, "add": [[899.5, *x[900:]]] * 2}
    ]
    # each series by its own x
    assert points_change([[x[:9], x[:9]], [x[:8], x[:8]]], [[x[:9], x[:9]], [x[:9], x[:9]]]) == [
        {"drop": 0, "keep": 9},
        {"drop": 0, "keep": 8, "add": [[8], [8]]},
    ]
    # a curve cleared, then started again
    assert points_change([[x, x]], [[[], []]]) is None
    assert points_change([[[], []]], [[x, x]]) is None
    # other points altogether, and another number of series of the same x
    assert points_change([[x, x]], [[x, empty]]) is None
    assert points_change([[x, x]], [[x, x, x]]) is None
    assert points_change([[x, x]], [[x, x], [x, x]]) is None


def test_all_the_points_are_sent_past_half_of_their_cost() -> None:
    """A value that changes costs three: its column, its row and itself."""
    x: list[float | None] = [float(value) for value in range(12)]
    more: list[float | None] = [*x, *(float(value) for value in range(12, 18))]

    def risen(count: int) -> list[float | None]:
        return [-1.0] * count + x[count:]

    (change,) = points_change([[x, x]], [[x, risen(4)]]) or [{}]
    assert len(change["set"]) == 4
    assert points_change([[x, x]], [[x, risen(5)]]) is None
    # the points added count too
    assert points_change([[x, x]], [[more, more]]) == [
        {"drop": 0, "keep": 12, "add": [more[12:], more[12:]]}
    ]
    assert points_change([[x, x]], [[more, [*risen(3), *more[3:]]]]) is None


@given(
    steps=st.lists(
        # tiny steps and wide ones, so that some buckets split; and gaps
        st.tuples(st.sampled_from([0.01, 1.0, 1.0, 9.0]), st.sampled_from([1.0, 2.0, 5.0, None])),
        min_size=70,
        max_size=70,
    ),
    start=st.integers(20, 50),
    # a few points at a time: most often, the buckets keep their size
    grown=st.lists(st.integers(0, 3), min_size=2, max_size=6),
    corrected=st.integers(0, 19),
    is_log=st.booleans(),
)
def test_a_line_that_grows_is_thinned_as_a_new_one(
    steps: Rows, start: int, grown: list[int], corrected: int, *, is_log: bool
) -> None:
    x = [1 + sum(step for step, _y in steps[: at + 1]) for at in range(len(steps))]
    y = [math.nan if value is None else value for _step, value in steps]

    def thinned(count: int, last: Any = None) -> Any:
        line = Series.line("Residual", x[:count], y[:count])
        return chart_points(line, [], x_log=is_log, y_log=False, last=last)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(chartpoints, "CHART_MAX_POINTS", 24)
        last = None
        counts = list(itertools.accumulate([start, *grown]))
        for at, count in enumerate(counts):
            if at == len(counts) - 1:
                y[corrected] = 9.0  # one of the points sent already
            last = thinned(count, last)
            fresh = thinned(count)
            assert last.x == fresh.x
            # as text: a gap is not equal to itself
            assert str(last.y) == str(fresh.y)


def test_a_line_that_grows_point_by_point_is_thinned_as_a_new_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """At each place of its end in the last bucket, and at each size of the buckets."""
    monkeypatch.setattr(chartpoints, "CHART_MAX_POINTS", 24)
    x = [index + (index % 11 == 0) / 2 for index in range(300)]
    y = [float(index * 7919 % 31) for index in range(300)]
    last = None
    for count in range(1, 300):
        line = Series.line("Residual", x[:count], y[:count])
        last = chart_points(line, [], x_log=False, y_log=False, last=last)
        fresh = chart_points(line, [], x_log=False, y_log=False)
        assert (last.x, last.y) == (fresh.x, fresh.y)


_UNEVEN = [float(index + 40 * (index // 17)) for index in range(1, 200)]

#: x that cross as much of a log axis as of a linear one, so with buckets as wide
_AS_LONG_IN_LOG = [0.1371 + 0.8629 * (index / 149) ** 3 for index in range(150)]


@pytest.mark.parametrize(
    ("before", "after", "is_log"),
    [
        pytest.param(_UNEVEN[:150], _UNEVEN[20:180], False, id="a window that moves"),
        pytest.param(_UNEVEN[:150], [*_UNEVEN[:150], 3.0, 200.0], False, id="turns back"),
        pytest.param(_UNEVEN[:150], [*_UNEVEN[:150], math.inf], False, id="no x"),
        pytest.param(_AS_LONG_IN_LOG, _AS_LONG_IN_LOG, True, id="a log axis"),
        pytest.param(
            _UNEVEN[150::-1], [*_UNEVEN[150::-1], _UNEVEN[0], 90.0], False, id="descending"
        ),
    ],
)
def test_a_line_that_does_not_go_on_is_thinned_from_its_start(
    before: list[float], after: list[float], *, is_log: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The y are all the same: only the x tell."""
    monkeypatch.setattr(chartpoints, "CHART_MAX_POINTS", 60)
    last = chart_points(
        Series.line("Load", before, [1.0] * len(before)), [], x_log=False, y_log=False
    )
    line = Series.line("Load", after, [1.0] * len(after))

    points = chart_points(line, [], x_log=is_log, y_log=False, last=last)

    fresh = chart_points(line, [], x_log=is_log, y_log=False)
    assert str((points.x, points.y)) == str((fresh.x, fresh.y))


def test_a_point_added_to_a_long_line_shows_and_moves_few_others(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(chartpoints, "CHART_MAX_POINTS", 300)
    y = [math.sin(index / 50) + index % 7 / 10 for index in range(1100)]
    sent = []
    last = None
    for count in range(1000, 1100):
        line = chart_points(
            Series.line("Load", range(count), y[:count]), [], x_log=False, y_log=False, last=last
        )
        assert (line.x[-1], line.y[-1]) == (count - 1, y[count - 1])
        if last is not None:
            changes = points_change([[last.x, last.y]], [[line.x, line.y]])
            sent.append(len(line.x) if changes is None else len(changes[0].get("add", [[]])[0]))
        last = line

    # all the points only as the buckets grow
    assert sorted(sent)[-3] <= 4


def test_a_gap_wider_than_a_bucket_keeps_its_width_on_a_thinned_line(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(chartpoints, "CHART_MAX_POINTS", 60)
    y = [math.nan if 300 <= index < 700 else index % 7 for index in range(1000)]

    line = chart_points(Series.line("Load", range(1000), y), [], x_log=False, y_log=False)

    drawn = [x for x, value in zip(line.x, line.y) if math.isfinite(value)]
    assert [(a, b) for a, b in zip(drawn, drawn[1:]) if b - a > 300] == [(299, 700)]


def test_a_dot_without_an_x_is_left_out() -> None:
    dots = Series.scatter("Runs", [1, math.nan, 2], [4, 5, 6])

    points = chart_points(dots, [], x_log=False, y_log=False)

    assert (points.x, points.y) == ([1, 2], [4, 6])
