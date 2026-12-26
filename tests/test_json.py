"""Reading JSON that anyone may have written (`read_json`)."""

from __future__ import annotations

import json
import sys
import tracemalloc
from typing import TYPE_CHECKING, Any

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from composeui.core import _json
from composeui.core._json import MAX_NESTING, read_json

if TYPE_CHECKING:
    from collections.abc import Iterator

#: texts whose brackets, quotes and escapes could be taken for the JSON's own
_TEXTS = st.text(alphabet='[]{}"\\a\n', max_size=6)
_VALUES = st.recursive(
    st.one_of(st.none(), st.integers(0, 2), _TEXTS),
    lambda values: st.one_of(
        st.lists(values, max_size=3), st.dictionaries(_TEXTS, values, max_size=3)
    ),
    max_leaves=8,
)


@pytest.fixture
def raised_recursion_limit() -> Iterator[None]:
    """Let `json` read more levels than by default, as an app or a library can."""
    limit = sys.getrecursionlimit()
    sys.setrecursionlimit(3 * MAX_NESTING)
    yield
    sys.setrecursionlimit(limit)


@pytest.mark.usefixtures("raised_recursion_limit")
@pytest.mark.parametrize(("opening", "closing"), [("[", "]"), ('{"a":', "}")])
def test_json_is_refused_by_its_nesting_not_by_the_recursion_limit(
    opening: str, closing: str
) -> None:
    """A deep text would overflow a small stack before `json` reaches a high limit."""

    def nested(levels: int) -> str:
        return opening * levels + "1" + closing * levels

    longest = nested(MAX_NESTING)
    assert read_json(longest) == read_json(longest.encode("utf-16")) == json.loads(longest)
    for text in (nested(MAX_NESTING + 1), nested(MAX_NESTING + 1).encode("utf-16")):
        with pytest.raises(ValueError, match="nested too deep"):
            read_json(text)


def test_json_read_from_deep_in_the_app_s_calls_is_a_value_error() -> None:
    """`json` has no call left for its own, however few the levels."""

    def descend() -> Any:
        try:
            return descend()
        except RecursionError:
            return read_json("[]")

    with pytest.raises(ValueError, match="nested too deep"):
        descend()


def _levels(value: Any) -> int:
    if isinstance(value, dict):
        return 1 + max(map(_levels, value.values()), default=0)
    return 1 + max(map(_levels, value), default=0) if isinstance(value, list) else 0


@given(value=_VALUES, as_bytes=st.booleans())
@example(value='[[["', as_bytes=False)
@example(value=["\\", [[[]]]], as_bytes=False)  # a string that ends with a backslash
@example(value=[[], [], []], as_bytes=False)  # more brackets than levels
@example(value=['\\"[[[', "]"], as_bytes=True)
def test_the_brackets_of_a_text_are_not_levels(value: Any, *, as_bytes: bool) -> None:
    content = json.dumps(value)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(_json, "MAX_NESTING", 2)
        if _levels(value) > 2:
            with pytest.raises(ValueError, match="nested too deep"):
                read_json(content.encode() if as_bytes else content)
        else:
            assert read_json(content.encode() if as_bytes else content) == value


def test_a_long_text_of_short_lines_takes_no_memory_for_each_of_its_escapes() -> None:
    """A study can hold a log, or a solver's file, of many lines, each with its escape."""
    text = json.dumps([[[]] * MAX_NESTING, "a\n" * 500_000])  # brackets enough to count levels

    tracemalloc.start()
    try:
        read_json(text)
        _size, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    assert peak < 10 * len(text)  # a few copies of it
