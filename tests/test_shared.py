"""Shared data: one load for every job that asks, its value protected from their changes."""

from __future__ import annotations

import contextlib
import functools
import importlib.metadata
import sys
import threading
import traceback
import types
from typing import TYPE_CHECKING, Any, Callable, ClassVar, NamedTuple, Optional, cast

import attrs
import pytest
from typing_extensions import Self, override

from composeui.core.jobs import CalledInJobError, Job, JobCanceledError
from composeui.core.shared import SharedData, SharedDataError, shared_data
from composeui.core.view import MapPoint

if TYPE_CHECKING:
    from pathlib import Path

pl = pytest.importorskip("polars")

#: seconds a test waits for a thread before it fails
_TIMEOUT = 10


def _pandas_major() -> int:
    try:
        return int(importlib.metadata.version("pandas").split(".")[0])
    except importlib.metadata.PackageNotFoundError:
        return 0


#: pandas 3 always copies on write, and reading its option warns
_ALWAYS_COPIES_ON_WRITE = _pandas_major() >= 3


class _Session:
    """A session's job asking for shared data in a thread, as a session's `Jobs` does."""

    def __init__(self, shared: SharedData[Any, Any]) -> None:
        # the progress callbacks run in the job's thread, as on the web
        self.job: Job[Any, Any] = Job(lambda _job, callback: callback())
        self.progress: list[object] = []
        self.joined = threading.Event()
        self.job.progress.connect(self._report)
        self.outcome: object = None
        self._thread = threading.Thread(target=self._run, args=(shared,), daemon=True)
        self._thread.start()

    def _report(self, value: object) -> None:
        self.progress.append(value)
        self.joined.set()

    def _run(self, shared: SharedData[Any, Any]) -> None:
        try:
            self.outcome = shared(self.job)
        except Exception as error:  # noqa: BLE001 (the test reads it)
            self.outcome = error

    def result(self) -> Any:
        self._thread.join(_TIMEOUT)
        assert not self._thread.is_alive()
        return self.outcome


class _Gated:
    """A load that reports its first progress, then waits until the test opens its gate.

    Canceled, it returns a part, as a real load would: never its value, which another run
    of it may be taking at the same time.
    """

    def __init__(self, value: Callable[[], object]) -> None:
        self.value = value
        self.gate = threading.Event()
        self.calls = 0
        self.canceled: list[bool] = []
        # two runs can go on at once; a canceled one ends after its session stopped waiting
        self._ended = threading.Condition()

    def __call__(self, job: Job[Any, Any]) -> object:
        with self._ended:
            self.calls += 1
            call = self.calls
        job.report_progress(call)
        # until the gate opens, or every session stops waiting
        while not self.gate.wait(0.01) and not job.is_canceled:
            pass
        with self._ended:
            self.canceled.append(job.is_canceled)
            self._ended.notify_all()
        return ("part",) if job.is_canceled else self.value()

    def wait_until_ended(self, runs: int) -> None:
        """Wait until that many runs have ended."""
        with self._ended:
            assert self._ended.wait_for(lambda: len(self.canceled) == runs, _TIMEOUT)


def _joined(*sessions: _Session) -> None:
    """Wait until each session waits for the load: it got the load's progress."""
    for session in sessions:
        assert session.joined.wait(_TIMEOUT)


def test_sessions_waiting_together_share_one_load_each_with_its_own_clone() -> None:
    load = _Gated(lambda: pl.DataFrame({"a": [1, 2, 3]}))
    pickups = shared_data(load)
    sessions = [_Session(pickups) for _ in range(4)]
    _joined(*sessions)  # the last one joined after the progress: it gets it as it joins
    load.gate.set()
    frames = [session.result() for session in sessions]

    assert load.calls == 1
    assert [session.progress for session in sessions] == [[1]] * 4
    frames[0].insert_column(1, pl.Series("b", [0, 0, 0]))
    assert [frame.columns for frame in frames] == [["a", "b"], *[["a"]] * 3]
    # a session after the load gets the value at once: the one before any change
    later = _Session(pickups)
    assert later.result().columns == ["a"]
    assert later.progress == []
    assert load.calls == 1


class _SlowReporter(_Session):
    """A session whose job holds its first progress until the test resumes it."""

    def __init__(self, shared: SharedData[Any, Any]) -> None:
        self.resume = threading.Event()
        super().__init__(shared)

    @override
    def _report(self, value: object) -> None:
        super()._report(value)
        if value == 1:
            assert self.resume.wait(_TIMEOUT)


def test_a_session_gets_the_last_progress_of_a_load_that_ended_while_it_reported() -> None:
    go = threading.Event()

    def load(job: Job[tuple[int, ...], int]) -> tuple[int, ...]:
        job.report_progress(1)
        assert go.wait(_TIMEOUT)
        job.report_progress(2)
        return (1, 2)

    shared = shared_data(load)
    session = _SlowReporter(shared)
    _joined(session)  # reporting 1, its job holds it
    go.set()
    assert _Session(shared).result() == (1, 2)  # the load is over: its value is kept
    session.resume.set()

    assert session.result() == (1, 2)
    assert session.progress == [1, 2]


def test_a_session_canceled_stops_waiting_and_the_others_still_get_the_load() -> None:
    load = _Gated(lambda: (1, 2))
    shared = shared_data(load)
    canceled, waiting = _Session(shared), _Session(shared)
    _joined(canceled, waiting)

    canceled.job.cancel()

    assert isinstance(canceled.result(), JobCanceledError)
    load.gate.set()
    assert waiting.result() == (1, 2)
    assert load.canceled == [False]


def test_the_load_stops_when_its_last_session_cancels_and_the_next_one_loads_again() -> None:
    load = _Gated(lambda: ("all",))
    shared = shared_data(load)
    session = _Session(shared)
    _joined(session)

    session.job.cancel()
    assert isinstance(session.result(), JobCanceledError)

    # the canceled load's part isn't kept: the next session loads it all
    load.gate.set()
    assert _Session(shared).result() == ("all",)
    assert load.calls == 2
    load.wait_until_ended(2)  # the canceled one ends when it notices, maybe after the other
    assert sorted(load.canceled) == [False, True]


def test_a_failed_load_is_not_kept_and_the_next_session_loads_again() -> None:
    outcomes: list[Callable[[], int]] = [lambda: 1, _raise_os_error]

    @shared_data
    def load(_job: Job[int]) -> int:
        return outcomes.pop()()

    failed = _Session(load).result()
    assert isinstance(failed, OSError)
    assert _Session(load).result() == 1


def _raise_os_error() -> int:
    msg = "unreachable"
    raise OSError(msg)


def test_sessions_waiting_for_a_failed_load_each_get_their_own_exception() -> None:
    load = _Gated(_raise_os_error)
    shared = shared_data(load)
    sessions = [_Session(shared) for _ in range(3)]
    _joined(*sessions)
    load.gate.set()

    errors = [session.result() for session in sessions]
    assert [type(error) for error in errors] == [OSError] * 3
    assert [str(error) for error in errors] == ["unreachable"] * 3
    # one object raised in each thread would gather every session's frames
    assert len({id(error) for error in errors}) == 3
    for error in errors:
        frames = traceback.extract_tb(error.__traceback__)
        assert [frame.name for frame in frames].count("_run") == 1  # its own session's
        assert frames[-1].name == "_raise_os_error"  # then the load's


class _KeywordError(Exception):
    """An exception that can't be made again from its arguments, so can't be copied."""

    def __init__(self, *, reason: str) -> None:
        super().__init__(f"failed: {reason}")


def test_an_exception_that_can_t_be_copied_still_reaches_the_session() -> None:
    error = _KeywordError(reason="no luck")

    @shared_data
    def load(_job: Job[int]) -> int:
        raise error

    assert _Session(load).result() is error


def test_forget_makes_the_next_session_load_again_and_keeps_the_copies_given() -> None:
    values = iter([pl.DataFrame({"a": [1]}), pl.DataFrame({"a": [2]})])

    @shared_data
    def load(_job: Job[Any]) -> Any:
        return next(values)

    before = _Session(load).result()
    load.forget()

    assert _Session(load).result().item() == 2
    assert before.item() == 1


def test_a_load_going_on_when_forgotten_gives_its_waiters_its_value_but_not_later_ones() -> None:
    values = iter([("old",), ("new",)])
    load = _Gated(lambda: next(values))
    shared = shared_data(load)
    waiting = _Session(shared)
    _joined(waiting)

    shared.forget()
    load.gate.set()

    assert waiting.result() == ("old",)
    assert _Session(shared).result() == ("new",)


def test_a_forgotten_load_canceled_leaves_the_load_that_replaced_it() -> None:
    load = _Gated(lambda: ("value",))
    shared = shared_data(load)
    forgotten = _Session(shared)
    _joined(forgotten)
    shared.forget()
    waiting = _Session(shared)
    _joined(waiting)

    forgotten.job.cancel()
    assert isinstance(forgotten.result(), JobCanceledError)
    load.gate.set()

    assert waiting.result() == ("value",)
    assert _Session(shared).result() == ("value",)
    assert load.calls == 2
    load.wait_until_ended(2)  # the canceled one ends when it notices, maybe after the other
    assert sorted(load.canceled) == [False, True]


def test_a_shared_load_can_t_call_a_session_s_main_thread() -> None:
    @shared_data
    def load(job: Job[int]) -> int:
        job.call_on_main_thread(lambda: None)
        return 1

    assert isinstance(_Session(load).result(), CalledInJobError)


def test_a_function_taking_more_than_its_job_can_t_be_shared() -> None:
    def load(_job: Job[str], url: str) -> str:
        return url

    with pytest.raises(TypeError, match="fixed values"):
        shared_data(cast("Any", load))  # a type checker refuses it too


@attrs.define
class _Mutable:
    value: int


def _polars_objects() -> object:
    return pl.DataFrame({"a": [object()]}, schema={"a": pl.Object})


def _numpy_lists() -> object:
    numpy = pytest.importorskip("numpy")
    array = numpy.empty(1, dtype=object)
    array[0] = [1]
    return array


def _numpy_over_a_bytearray() -> object:
    numpy = pytest.importorskip("numpy")
    return numpy.frombuffer(bytearray(8), dtype="int64")


def _pandas_without_copy_on_write() -> object:
    pd = pytest.importorskip("pandas")
    return pd.DataFrame({"a": [1]})


def _numpy_structured_lists() -> object:
    numpy = pytest.importorskip("numpy")
    return numpy.array([(1, [1])], dtype=[("a", "int64"), ("b", object)])


@attrs.frozen(eq=False)
class _Holder:
    value: Any


class _Frames(NamedTuple):
    earthquakes: Any
    size: int


class _TaggedFrames(_Frames):
    """A subclass of a named tuple: its instances have a __dict__."""


class _Pair(tuple[Any, ...]):
    """A subclass of tuple whose constructor ComposeUI can't know."""

    __slots__ = ()


class _OpenTuple(tuple[Any, ...]):  # noqa: SLOT001 (one that has a __dict__)
    """A subclass of tuple whose instances have a __dict__, where a session could set values."""


@attrs.frozen(eq=False)
class _HoldsItself:
    itself: Any = attrs.field(init=False)

    def __attrs_post_init__(self) -> None:
        object.__setattr__(self, "itself", self)


@attrs.frozen
class _Cached:
    count: int

    @functools.cached_property
    def items(self) -> list[int]:
        return []


@attrs.frozen(slots=False)
class _Unslotted:
    count: int


@attrs.frozen
class _Interned:
    """A frozen class whose __new__ gives an instance already made."""

    count: int

    def __new__(cls, *_args: object, **_kwargs: object) -> Self:
        return super().__new__(cls)


@attrs.frozen(eq=False)
class _Unset:
    frame: Any = attrs.field(init=False)


@attrs.frozen(slots=False)
class _UnslottedCached:
    count: int

    @functools.cached_property
    def items(self) -> list[int]:
        return []


def _unslotted_cached_read() -> object:
    cached = _UnslottedCached(1)
    _ = cached.items  # kept in its __dict__, outside its fields
    return cached


def _numpy_void() -> object:
    numpy = pytest.importorskip("numpy")
    return numpy.zeros(1, dtype=[("a", "int64")])[0]  # its field can be written


def _cached_read() -> object:
    cached = _Cached(1)
    _ = cached.items  # kept in the instance, outside its fields
    return cached


def _frame_deep_inside() -> object:
    value: object = pl.DataFrame({"a": [1]})
    for _ in range(101):
        value = (value,)
    return value


@pytest.mark.parametrize(
    "value",
    [
        lambda: [1],
        lambda: {"a": 1},
        lambda: (1, [2]),
        lambda: _Mutable(1),
        lambda: _Holder([1]),
        _polars_objects,
        lambda: _Holder(_polars_objects()),
        _numpy_lists,
        _numpy_structured_lists,
        _numpy_over_a_bytearray,
        pytest.param(
            _pandas_without_copy_on_write,
            marks=pytest.mark.skipif(_ALWAYS_COPIES_ON_WRITE, reason="pandas 3 always copies"),
        ),
        lambda: _Pair((pl.DataFrame({"a": [1]}),)),
        lambda: _TaggedFrames(pl.DataFrame({"a": [1]}), 1),
        lambda: frozenset({_OpenTuple((1,))}),
        lambda: _Interned(1),
        _Unset,
        lambda: frozenset({_Unset()}),
        _unslotted_cached_read,
        _numpy_void,
        lambda: frozenset({_Holder(pl.DataFrame({"a": [1]}))}),
        lambda: frozenset({_Unslotted(1)}),
        lambda: frozenset({_Cached(1)}),
        _HoldsItself,
        _cached_read,
        _frame_deep_inside,
    ],
    ids=[
        "list",
        "dict",
        "tuple-of-list",
        "mutable-attrs",
        "list-in-a-field",
        "polars-objects",
        "polars-objects-in-a-field",
        "numpy-lists",
        "numpy-structured-lists",
        "numpy-bytearray",
        "pandas",
        "frame-in-a-tuple-subclass",
        "named-tuple-with-a-dict",
        "tuple-with-a-dict-in-a-frozenset",
        "own-new",
        "unset-field",
        "unset-field-in-a-frozenset",
        "unslotted-cached-property-read",
        "numpy-void",
        "frame-in-a-frozenset",
        "unslotted-in-a-frozenset",
        "cached-property-in-a-frozenset",
        "holds-itself",
        "cached-property-read",
        "frame-deep-inside",
    ],
)
def test_a_value_a_session_could_change_is_refused(value: Callable[[], object]) -> None:
    made = value()  # here: a skip in the load's thread would fail the load instead
    shared = shared_data(lambda _job: made)

    assert isinstance(_Session(shared).result(), SharedDataError)


@attrs.frozen(cache_hash=True)
class _Key:
    count: int


def _numpy_scalars() -> object:
    numpy = pytest.importorskip("numpy")
    return (numpy.int64(1), numpy.bool_(True))  # noqa: FBT003 (a value)


def _pyarrow_table() -> object:
    pa = pytest.importorskip("pyarrow")
    return pa.table({"a": [1]})


def _pyarrow_column() -> object:
    pa = pytest.importorskip("pyarrow")
    return pa.chunked_array([[1], [2]])


@pytest.mark.parametrize(
    "value",
    [
        lambda: (None, "a", b"b", 1.5, frozenset({MapPoint(latitude=1, longitude=2)})),
        lambda: (MapPoint(latitude=1, longitude=2), _Frames(_Key(1), 2)),
        lambda: frozenset({_HoldsItself()}),
        lambda: pl.LazyFrame({"a": [1]}),
        _numpy_scalars,
        _pyarrow_table,
        _pyarrow_column,
    ],
    ids=[
        "immutable",
        "frozen-attrs",
        "holds-itself-in-a-frozenset",
        "polars-lazy",
        "numpy-scalars",
        "pyarrow",
        "pyarrow-chunked-array",
    ],
)
def test_values_no_session_can_change_are_shared_as_they_are(value: Callable[[], object]) -> None:
    made = value()
    shared = shared_data(lambda _job: made)

    assert _Session(shared).result() is _Session(shared).result()


def test_values_nested_deeper_than_python_s_recursion_limit_are_shared() -> None:
    value: object = 1
    for _ in range(10_000):
        value = (value,)
    shared = shared_data(lambda _job: value)

    assert _Session(shared).result() is value


def _nested(value: object, depth: int) -> object:
    for _ in range(depth):
        value = (value,)
    return value


def _nested_frame(value: Any, depth: int) -> Any:
    for _ in range(depth):
        value = value[0]
    return value


@attrs.frozen(eq=False, slots=False)
class _UnslottedCatalogue:
    earthquakes: Any


@attrs.frozen(eq=False)
class _Catalogue:
    earthquakes: Any
    sequences: Any


@pytest.mark.parametrize(
    ("make", "frame_of"),
    [
        (lambda frame: _Catalogue(frame, frame.head(1)), lambda value: value.earthquakes),
        (lambda frame: (frame, 1), lambda value: value[0]),
        (lambda frame: _Frames(frame, 1), lambda value: value.earthquakes),
        (lambda frame: ((_Catalogue(frame, 1),), 2), lambda value: value[0][0].earthquakes),
        (_UnslottedCatalogue, lambda value: value.earthquakes),
        (lambda frame: _nested(frame, 100), lambda value: _nested_frame(value, 100)),
    ],
    ids=["frozen-attrs", "tuple", "named-tuple", "nested", "unslotted", "100-deep"],
)
def test_frames_in_a_container_are_each_session_s_own(
    make: Callable[[Any], object], frame_of: Callable[[Any], Any]
) -> None:
    made = make(pl.DataFrame({"a": [1, 2]}))
    shared = shared_data(lambda _job: made)
    first = _Session(shared).result()
    frame_of(first).insert_column(1, pl.Series("b", [0, 0]))
    frame_of(first)[0, "a"] = 9

    second = _Session(shared).result()

    assert type(second) is type(made)
    assert frame_of(second).to_dict(as_series=False) == {"a": [1, 2]}
    assert frame_of(made).to_dict(as_series=False) == {"a": [1, 2]}


def test_each_field_of_a_frozen_class_is_shared_by_its_own_rule() -> None:
    numpy = pytest.importorskip("numpy")
    owner = numpy.arange(3)
    lazy = pl.LazyFrame({"a": [1]})
    shared = shared_data(lambda _job: _Catalogue(pl.Series("a", [1, 2]), (owner, lazy, "x")))
    first = _Session(shared).result()
    first.earthquakes[0] = 9

    second = _Session(shared).result()

    assert second.earthquakes.to_list() == [1, 2]
    array, its_lazy, text = second.sequences
    with pytest.raises(ValueError, match="WRITEABLE"):
        array.flags.writeable = True
    with pytest.raises(ValueError, match="read-only"):
        owner[0] = 9  # shared without a copy, as when the array is the value
    assert its_lazy is lazy
    assert text == "x"


@attrs.frozen(eq=False)
class _Derived:
    #: what ran: a validator or a post-init that ran again in each session would show here
    runs: ClassVar[list[str]] = []

    frame: Any = attrs.field(validator=lambda *_: _Derived.runs.append("validator"))
    total: Any = attrs.field(init=False)

    def __attrs_post_init__(self) -> None:
        self.runs.append("post-init")
        object.__setattr__(self, "total", self.frame.sum())


def test_a_session_s_copy_of_a_frozen_class_runs_none_of_its_code() -> None:
    shared = shared_data(lambda _job: _Derived(pl.DataFrame({"a": [1, 2]})))
    first = _Session(shared).result()
    runs = len(_Derived.runs)
    first.total[0, "a"] = 9  # a field outside __init__: each session's own clone too

    second = _Session(shared).result()

    assert len(_Derived.runs) == runs
    assert second.total.to_dict(as_series=False) == {"a": [3]}


def test_a_frame_held_twice_is_one_clone_in_a_session_s_copy() -> None:
    frame = pl.DataFrame({"a": [1]})
    shared = shared_data(lambda _job: _Catalogue(frame, (frame,)))

    copy = _Session(shared).result()

    assert copy.earthquakes is copy.sequences[0]
    assert copy.earthquakes is not frame


@attrs.frozen(cache_hash=True, slots=False)
class _UnslottedKey:
    count: int


def test_a_session_s_copy_of_a_frozen_class_caching_its_hash_hashes() -> None:
    shared = shared_data(lambda _job: _UnslottedKey(1))
    _ = hash(_Session(shared).result())  # fills the cache of the first session's copy

    assert hash(_Session(shared).result()) == hash(_UnslottedKey(1))


def test_a_cached_property_of_a_frozen_class_is_each_session_s_own() -> None:
    shared = shared_data(lambda _job: _Cached(1))
    _Session(shared).result().items.append(1)

    assert _Session(shared).result().items == []


def test_a_session_s_slow_copy_holds_back_no_other_session() -> None:
    numpy = pytest.importorskip("numpy")
    copying, release = threading.Event(), threading.Event()
    #: the thread whose copy waits for `release`
    slow: list[threading.Thread] = []

    ndarray: Any = numpy.ndarray

    class _SlowViews(ndarray):  # type: ignore[misc, no-any-unimported]  # NumPy, importorskip
        """An array whose view, a session's copy, waits in the slow session's thread."""

        def view(self, *args: Any, **kwargs: Any) -> Any:
            if threading.current_thread() in slow:
                copying.set()
                assert release.wait(_TIMEOUT)
            return super().view(*args, **kwargs)

    load = _Gated(lambda: numpy.arange(3).view(_SlowViews))
    shared = shared_data(load)
    first = _Session(shared)
    slow.append(first._thread)  # noqa: SLF001 (the thread to hold)
    _joined(first)  # it waits for the load: it copies the value as the load ends
    load.gate.set()
    assert copying.wait(_TIMEOUT)

    # before, the first session copied under the lock that every session takes
    assert _Session(shared).result().tolist() == [0, 1, 2]
    release.set()
    assert first.result().tolist() == [0, 1, 2]


def test_a_refused_value_leaves_the_app_s_arrays_writeable() -> None:
    numpy = pytest.importorskip("numpy")
    owner = numpy.arange(3)
    over_bytes = numpy.frombuffer(bytearray(8), dtype="int64")
    read_only = numpy.arange(2)
    read_only.flags.writeable = False
    views = (owner[1:], owner[:2])  # each made read-only with its owner
    # the last items are checked first, and made read-only, before the refusal
    shared = shared_data(lambda _job: (over_bytes, *views, read_only))

    assert isinstance(_Session(shared).result(), SharedDataError)
    owner[1] = 9
    over_bytes[0] = 9
    views[0][0] = 8
    views[1][0] = 7
    assert owner.tolist() == [7, 8, 2]
    assert not read_only.flags.writeable


@pytest.mark.parametrize("shape", [(6,), (2, 3)], ids=["its-own-data", "a-view-of-another"])
def test_a_numpy_array_is_shared_read_only(shape: tuple[int, ...]) -> None:
    numpy = pytest.importorskip("numpy")
    owner = numpy.arange(6)
    # a reshape is a view of the app's array: making it writeable again would write there
    shared = shared_data(lambda _job: owner.reshape(shape) if len(shape) > 1 else owner)
    array = _Session(shared).result()

    with pytest.raises(ValueError, match="read-only"):
        array.flat[0] = 9
    with pytest.raises(ValueError, match="WRITEABLE"):
        array.flags.writeable = True
    # shared without a copy: the app's own array is read-only too
    with pytest.raises(ValueError, match="read-only"):
        owner[0] = 9


def _numpy_array() -> object:
    return pytest.importorskip("numpy").arange(3)


@pytest.mark.parametrize(
    ("importing", "value", "shared"),
    [
        ("numpy", lambda: pl.DataFrame({"a": [1]}), lambda value: value.shape == (1, 1)),
        ("numpy", lambda: [1], lambda value: "returned a list," in str(value)),
        ("polars", _numpy_array, lambda value: not value.flags.writeable),
        ("pyarrow", _numpy_array, lambda value: not value.flags.writeable),
        ("pandas", lambda: [1], lambda value: "returned a list," in str(value)),
        ("fireducks", lambda: [1], lambda value: "returned a list," in str(value)),
    ],
    ids=[
        "numpy-polars-frame",
        "numpy-list",
        "polars-array",
        "pyarrow-array",
        "pandas-list",
        "fireducks-list",
    ],
)
def test_a_load_is_shared_while_another_thread_imports_a_library_it_checks_for(
    monkeypatch: pytest.MonkeyPatch,
    importing: str,
    value: Callable[[], object],
    shared: Callable[[Any], bool],
) -> None:
    made = value()
    # in `sys.modules` before its classes, as while another thread imports it
    monkeypatch.setitem(sys.modules, importing, types.ModuleType(importing))

    result = _Session(shared_data(lambda _job: made)).result()

    assert shared(result), result


def test_a_memory_mapped_array_is_shared_from_its_file(tmp_path: Path) -> None:
    numpy = pytest.importorskip("numpy")
    numpy.save(tmp_path / "values.npy", numpy.arange(6))
    mapped = numpy.load(tmp_path / "values.npy", mmap_mode="r")
    shared = shared_data(lambda _job: mapped[::2])

    array = _Session(shared).result()

    assert array.tolist() == [0, 2, 4]
    assert numpy.shares_memory(array, mapped)  # not copied into memory


def _copy_on_write() -> contextlib.AbstractContextManager[object]:
    """Turn pandas' copy-on-write on: always on from pandas 3, where the option warns."""
    pd = pytest.importorskip("pandas")
    if _ALWAYS_COPIES_ON_WRITE:
        return contextlib.nullcontext()
    context: contextlib.AbstractContextManager[object, Optional[bool]] = pd.option_context(
        "mode.copy_on_write",
        True,  # noqa: FBT003 (pandas' API)
    )
    return context


def test_a_pandas_frame_with_copy_on_write_is_a_copy_per_session() -> None:
    pd = pytest.importorskip("pandas")
    with _copy_on_write():
        shared = shared_data(lambda _job: pd.DataFrame({"a": [3, 1, 2], "s": ["x", "y", "z"]}))
        first = _Session(shared).result()
        first["a"] = [9, 9, 9]
        first.loc[0, "s"] = "changed"

        assert _Session(shared).result().to_dict("list") == {
            "a": [3, 1, 2],
            "s": ["x", "y", "z"],
        }


def test_a_pandas_series_with_copy_on_write_is_a_copy_per_session() -> None:
    pd = pytest.importorskip("pandas")
    with _copy_on_write():
        shared = shared_data(lambda _job: pd.Series(["x", "y"]))
        _Session(shared).result()[0] = "changed"

        assert _Session(shared).result().tolist() == ["x", "y"]


class _FireDucksFrame:
    """A frame of FireDucks, whose `fireducks.pandas` stands for pandas."""

    dtypes = ()

    def copy(self, *, deep: bool) -> _FireDucksFrame:
        return self


def test_a_fireducks_frame_is_a_copy_per_session(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("pandas")
    fireducks = types.ModuleType("fireducks")
    fireducks.__dict__["pandas"] = types.SimpleNamespace(DataFrame=_FireDucksFrame)
    monkeypatch.setitem(sys.modules, "fireducks", fireducks)
    made = _FireDucksFrame()
    with _copy_on_write():
        copy = _Session(shared_data(lambda _job: made)).result()

    assert copy is made


def test_a_pandas_frame_holding_lists_is_refused_even_with_copy_on_write() -> None:
    pd = pytest.importorskip("pandas")
    with _copy_on_write():
        # two columns of one name: each is checked
        frame = pd.DataFrame([[1, [1]]], columns=["a", "a"])
        shared = shared_data(lambda _job: frame)

        assert isinstance(_Session(shared).result(), SharedDataError)
