"""`SelectedIds`, which keeps ranges of rows, gives what a list of the selected ids gives."""

from __future__ import annotations

import array
from typing import Any
from unittest import mock

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from composeui.core import _selectedids
from composeui.core._selectedids import SelectedIds, compact_ids

_ROWS = 12
#: what the user or the app does: rows selected or deselected, a new order of some of the rows,
#: or ids set by code
_ACTIONS = st.lists(
    st.one_of(
        st.tuples(
            st.sampled_from(["add", "remove"]),
            st.integers(0, _ROWS - 1),
            st.integers(0, _ROWS - 1),
        ),
        st.tuples(st.just("order"), st.permutations(range(_ROWS)), st.integers(1, _ROWS)),
        st.tuples(st.just("set"), st.permutations(range(_ROWS)), st.integers(0, _ROWS)),
    ),
    max_size=8,
)


def _check(selected: SelectedIds, expected: list[Any], order: Any) -> None:
    assert list(selected) == expected
    assert selected == expected
    assert (len(selected), selected[:3], selected[::-1]) == (
        len(expected),
        expected[:3],
        expected[::-1],
    )
    assert [selected[place] for place in range(-len(expected), len(expected))] == expected * 2
    for _ in range(2):  # a second search takes an index
        assert [row_id for row_id in order if row_id in selected] == [
            row_id for row_id in order if row_id in expected
        ]
    assert [selected.holds(order, place) for place in range(len(order))] == [
        row_id in expected for row_id in order
    ]
    shown = [
        row_id for ids, start, stop in selected.in_order_of(order) for row_id in ids[start:stop]
    ]
    assert shown == [row_id for row_id in order if row_id in expected]


@pytest.mark.parametrize("as_text", [False, True], ids=["integers", "texts"])
@pytest.mark.parametrize("in_a_set", [0, 3, 100], ids=["many", "some", "few"])
@pytest.mark.parametrize("most_parts", [2, 64])
def test_ranges_of_rows_give_what_a_list_of_their_ids_gives(
    *, as_text: bool, in_a_set: int, most_parts: int
) -> None:
    @given(actions=_ACTIONS)
    @example(actions=[("add", 0, 11), ("remove", 5, 5), ("order", list(range(11, -1, -1)), 9)])
    @example(actions=[("set", list(range(12)), 6), ("add", 2, 9), ("remove", 4, 7), ("add", 0, 11)])
    # a new order of every row, all then deselected
    @example(
        actions=[
            ("add", 0, 11),
            ("order", list(range(12)), 12),
            ("remove", 0, 11),
            ("order", list(range(12)), 12),
        ]
    )
    # more than 3 rows apart, then fewer, whose marks an order after must not keep
    @example(
        actions=[
            ("set", list(range(12)), 6),
            ("remove", 0, 3),
            ("order", list(range(11, -1, -1)), 12),
            ("add", 0, 1),
        ]
    )
    # more ranges than are kept apart, over rows apart whose marks aren't made
    @example(
        actions=[("set", list(range(12)), 2), ("add", 4, 4), ("add", 6, 6), ("add", 8, 8)],
    )
    def check(actions: list[tuple[str, Any, int]]) -> None:
        def ids_of(rows: list[int]) -> Any:
            return compact_ids([f"row {row}" for row in rows] if as_text else rows)

        order = ids_of(list(range(_ROWS)))
        selected, expected = SelectedIds(), list[Any]()
        for action, first, last in actions:
            if action == "order":
                order = ids_of(first[:last])
                selected = selected.among(order)
                selected.release_order(order)
                expected = [row_id for row_id in expected if row_id in order]
            elif action == "set":
                expected = [row_id for row_id in ids_of(first[:last]) if row_id in order]
                selected = SelectedIds(expected)
            else:
                start, stop = min(first, last), min(max(first, last) + 1, len(order))
                if start >= stop:  # no row there: the table asks nothing
                    continue
                rows = list(order[start:stop])
                if action == "add":
                    selected = selected.with_rows(order, start, stop)
                    expected += [row_id for row_id in rows if row_id not in expected]
                else:
                    selected = selected.without_rows(order, start, stop)
                    expected = [row_id for row_id in expected if row_id not in rows]
            _check(selected, expected, order)

    with mock.patch.multiple(_selectedids, _IN_A_SET=in_a_set, _MOST_PARTS=most_parts, _READ=3):
        check()


def test_selected_ids_act_as_a_list_where_an_app_reads_them() -> None:
    selected, more = SelectedIds([4, 2, 9]), [1]

    assert selected + more == [4, 2, 9, 1]
    assert more + selected == [1, 4, 2, 9]
    assert repr(selected) == "[4, 2, 9]"
    same = selected
    assert selected == same
    assert selected != (4, 2, 9)
    for position in (3, -4):
        with pytest.raises(IndexError):
            selected[position]


def test_a_text_is_in_no_large_selection_of_integers() -> None:
    selected = SelectedIds(range(200_000))

    assert ["4" in selected, "4" in selected] == [False, False]  # read, then searched
    assert 4 in selected


def test_an_array_of_the_app_s_changed_later_changes_no_selection() -> None:
    ids = array.array("q", [1, 2])
    selected = SelectedIds(ids)

    ids[0] = 3

    assert selected == [1, 2]


def test_a_new_order_asked_and_not_shown_leaves_the_rows_shown_right() -> None:
    """A job's thread looks for the selected ids in the new order; the user clicks meanwhile."""
    order, asked = compact_ids(range(12)), compact_ids(range(11, -1, -1))
    with mock.patch.object(_selectedids, "_IN_A_SET", 3):
        selected = SelectedIds(range(8))
        selected.among(asked)
        left = selected.without_rows(order, 0, 2)

        assert [place for place in range(12) if left.holds(order, place)] == [2, 3, 4, 5, 6, 7]
