"""Reading JSON that anyone may have written (`read_json`)."""

from __future__ import annotations

import json
import sys
import tracemalloc
import uuid
from functools import partial
from typing import TYPE_CHECKING, Any

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from composeui.core import _json
from composeui.core._json import (
    MAX_NESTING,
    UnsavableStateError,
    as_read,
    digest_json,
    read_json,
    write_json,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

#: texts whose brackets, quotes and escapes could be taken for the JSON's own
_TEXTS = st.text(alphabet='[]{}"\\a\n', max_size=6)
_VALUES = st.recursive(
    st.one_of(st.none(), st.integers(0, 2), _TEXTS),
    lambda values: st.one_of(
        st.lists(values, max_size=3), st.dictionaries(_TEXTS, values, max_size=3)
    ),
    max_leaves=8,
)


#: what a study holds: equal floats and integers, and keys that JSON writes as texts
_STUDIES = st.recursive(
    st.sampled_from([None, True, 0, 1, 0.0, 1.0, 1.5, "a", 'b"é']),
    lambda values: st.one_of(
        st.lists(values, max_size=7),
        st.tuples(values, values),
        st.dictionaries(st.sampled_from(["a", "b", 'c"', 1, None, True]), values, max_size=6),
    ),
    max_leaves=25,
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


@given(_STUDIES, _STUDIES)
@example([0.0, 1.0, 1.5], [0.0, 1.0, 1.0])
@example([0.0, 1.0, 1.5], [0, 1, 1.5])
def test_a_study_written_a_part_at_a_time_is_the_same(study: Any, other: Any) -> None:
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(_json, "_VALUES_AT_ONCE", 3)
        assert write_json(study) == json.dumps(study)
        # the digests differ when the files do: else a change would count as saved
        is_same = json.dumps(study) == json.dumps(other)
        assert (digest_json(study) == digest_json(other)) == is_same


def test_a_deep_tree_of_long_lists_is_written_as_deep_as_a_study_opens(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(_json, "_VALUES_AT_ONCE", 3)
    tree: list[Any] = []
    for _ in range(MAX_NESTING - 1):
        tree = [1, 2, 3, tree]

    text = write_json(tree)

    assert text == "[1, 2, 3, " * (MAX_NESTING - 1) + "[]" + "]" * (MAX_NESTING - 1)
    assert read_json(text) == tree


@pytest.mark.parametrize("write", [write_json, digest_json])
def test_what_check_raises_stops_the_write_of_a_long_list(write: Callable[..., str]) -> None:
    items = [float(number) for number in range(20_000)]
    steps: list[None] = []
    write({"items": items}, check=partial(steps.append, None))
    assert len(steps) > 3

    def cancel() -> None:
        steps.pop()
        if len(steps) == 1:
            raise InterruptedError

    with pytest.raises(InterruptedError):
        write({"items": items}, check=cancel)


@pytest.mark.parametrize("kind", ["numbers", "rows", "names", "matrix", "curves"])
def test_a_long_list_never_holds_the_other_threads_for_long(
    monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    """`json.dumps` lets no other thread run: the window would freeze during a Save."""
    items: Any = [float(number) for number in range(20_000)]
    if kind == "rows":
        items = [{"id": number} for number in items]
    elif kind == "names":
        items = {str(number): number for number in items}
    elif kind == "matrix":
        items = [items[:200]] * 100
    elif kind == "curves":
        items = {"first": {"y": items}, "second": {"y": items}}
    written: list[int] = []
    marks: list[object] = []
    dumps, uuid4 = json.dumps, uuid.uuid4

    def dumps_noted(data: Any, **options: Any) -> str:
        text = dumps(data, **options)
        written.append(len(text))
        return text

    def uuid4_noted() -> uuid.UUID:
        marks.append(None)
        return uuid4()

    monkeypatch.setattr(json, "dumps", dumps_noted)
    monkeypatch.setattr(uuid, "uuid4", uuid4_noted)

    text = write_json({"views": {"items": items}})

    assert max(written) < len(text) / 3
    # a call that lets go of Python's lock for an instant, at each part, keeps the others waiting
    assert len(marks) == 1


def test_a_study_s_numbers_of_numpy_are_written_as_python_s() -> None:
    np = pytest.importorskip("numpy")
    numbers = [np.int64(3), np.float32(0.5), np.bool_(1), np.array(2), np.float64(1.5)]
    assert write_json({"numbers": numbers}) == '{"numbers": [3, 0.5, true, 2, 1.5]}'
    keyed = {None: "none", np.int64(1): (np.int64(2), "a")}
    assert write_json({"seen": {np.int64(2), np.int64(1)}}) == '{"seen": [1, 2]}'
    assert write_json(keyed) == '{"null": "none", "1": [2, "a"]}'


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({"a": {"b": [1, b"x"]}}, r"^a\.b\.1 can't be saved: bytes isn't"),
        ({"a": 1, "b": b"x"}, r"^b can't be saved: bytes isn't"),
        ({"a": (1, {b"x"})}, r"^a\.1\.0 can't be saved: bytes isn't"),
        ({"a": {None: 0, (1, 2): 3}}, r"^a\.\(1, 2\) can't be saved: tuple isn't"),
    ],
)
def test_a_value_that_a_study_can_t_hold_is_named(data: Any, message: str) -> None:
    with pytest.raises(UnsavableStateError, match=message):
        write_json(data)


@given(_STUDIES)
@example({1: "a", "1": "b"})
@example([{1.5, None}, frozenset((2,)), {None: (1, 2)}])
def test_what_a_study_reads_again_is_got_without_its_text(study: Any) -> None:
    assert repr(as_read(study)) == repr(read_json(write_json(study)))  # `1 == True`, not their text


def test_what_a_study_reads_again_of_numpy_is_python_s() -> None:
    np = pytest.importorskip("numpy")
    study = {np.int64(1): [np.float32(0.5), np.eye(2)], "b": np.bool_(1)}
    assert repr(as_read(study)) == repr(read_json(write_json(study)))


def test_a_study_that_holds_itself_is_refused() -> None:
    rows: list[Any] = []
    rows.append(rows)
    with pytest.raises(UnsavableStateError, match=r"^the study can't be saved"):
        write_json({"rows": rows})


@pytest.mark.parametrize("kind", ["longdouble", "complex", "date"])
def test_a_value_of_numpy_that_isn_t_a_number_of_json_is_refused(kind: str) -> None:
    np = pytest.importorskip("numpy")
    value = {
        "longdouble": np.longdouble(1),
        "complex": np.complex64(1),
        "date": np.datetime64("2026-12-31", "ns"),
    }[kind]
    with pytest.raises(UnsavableStateError, match=r"^a can't be saved"):
        write_json({"a": value})
