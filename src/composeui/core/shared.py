"""Data loaded once per process and shared by its sessions, read-only (see `shared_data`)."""

from __future__ import annotations

import contextlib
import copy
import enum
import functools
import inspect
import sys
import threading
import types
from datetime import date, time, timedelta
from decimal import Decimal
from fractions import Fraction
from typing import TYPE_CHECKING, Any, Callable, Generic, NoReturn, Optional, cast

import attrs
from typing_extensions import TypeIs, TypeVar, override

from composeui.core import jobs
from composeui.core.jobs import CalledInJobError, Job, JobCanceledError

if TYPE_CHECKING:
    from collections.abc import Iterable

__all__ = ["SharedData", "SharedDataError", "shared_data"]

R = TypeVar("R")
ProgressT = TypeVar("ProgressT", default=None)

#: seconds between two looks of a waiting job at whether it was canceled
_POLL = 0.1


class SharedDataError(Exception):
    """A shared load returned a value that a session could change, so it isn't shared."""


class SharedData(Generic[R, ProgressT]):
    """A value loaded once per process, given to each session's job: see `shared_data`.

    Pass it to `Jobs.task` or `Jobs.start` as the job's function. The first job starts the
    load in a thread of its own, the jobs that come meanwhile wait for it, and later jobs
    get the value at once. Each job reports the load's progress. A job canceled stops
    waiting and raises `JobCanceledError`; the load stops once no job waits for it. A
    failed load is not kept: the next job loads again.
    """

    def __init__(self, load: Callable[[Job[R, ProgressT]], R]) -> None:
        parameters = [
            parameter
            for parameter in inspect.signature(load).parameters.values()
            if parameter.default is inspect.Parameter.empty
            and parameter.kind not in {parameter.VAR_POSITIONAL, parameter.VAR_KEYWORD}
        ]
        if len(parameters) != 1:
            # an argument could come from a session, and its data would be shared
            msg = (
                f"shared_data needs a function of its job alone, but {load!r} takes"
                f" {len(parameters)} arguments: put fixed values in the function instead"
            )
            raise TypeError(msg)
        functools.update_wrapper(self, load)
        #: the load's name, so a task of it is named after it
        self.__name__: str = getattr(load, "__name__", "shared_data")
        self._load = load
        self._condition = threading.Condition()
        # the run whose value is kept: None when none is loading
        self._run: _Run[R, ProgressT] | None = None
        self._has_value = False
        self._value: R | None = None
        self._share: Callable[[R], R] = _as_is

    def __call__(self, job: Job[R, ProgressT]) -> R:
        """Get the value, loaded once, as this session's own copy; in a job's thread."""
        with self._condition:
            if self._has_value:
                value, share = self._value, self._share
            else:
                run = self._run
                if run is None:
                    run = self._run = _Run(self)
                    run.start()
                run.waiters += 1
                value, share = self._wait(job, run)
        # outside the lock: a copy can take a while, and the other jobs wait for the lock
        return share(value)  # type: ignore[arg-type]  # None only while it isn't loaded

    def forget(self) -> None:
        """Drop the value, so that the next job loads it again, e.g. after its data changed.

        The sessions keep their copies. A load going on still gives its value to the jobs
        that wait for it, but the next job loads again.
        """
        with self._condition:
            self._run = None
            self._has_value = False
            self._value = None
            self._share = _as_is

    def _wait(
        self, job: Job[R, ProgressT], run: _Run[R, ProgressT]
    ) -> tuple[R | None, Callable[[R], R]]:
        """Wait for `run`'s value, under the condition, reporting its progress to `job`.

        Give the value and how this job gets its own copy of it.
        """
        reported = 0
        # its last progress too: the load may end while the job reports the one before
        while not run.is_over or reported != run.reports:
            if reported != run.reports:
                reported, progress = run.reports, run.progress
                # outside the lock: a backend may run the job's callbacks here, such as Textual
                # before its app runs
                self._condition.release()
                try:
                    job.report_progress(progress)  # type: ignore[arg-type]  # reported once
                finally:
                    self._condition.acquire()
            elif job.is_canceled:
                break
            else:
                self._condition.wait(_POLL)
        run.waiters -= 1
        if not run.is_over:  # canceled
            if run.waiters == 0:
                # nobody else waits: stop it, and the next job loads again
                run.job.cancel()
                if self._run is run:  # not one forgotten: the current run is another's
                    self._run = None
            msg = f"The job stopped waiting for {self.__name__}: it was canceled"
            raise JobCanceledError(msg)
        if run.error is not None:
            raise own_copy(run.error)
        return run.value, run.share

    def _shared(self, value: R) -> tuple[R, Callable[[R], R]]:
        """Get the value to keep, and how each session gets it; refuse one it could change."""
        return _sharer(value, self.__name__)

    def _settle(self, run: _Run[R, ProgressT]) -> None:
        """Keep `run`'s value if it's still the current run, and wake its waiters."""
        with self._condition:
            run.is_over = True
            if self._run is run:
                self._run = None
                if run.error is None:
                    self._has_value = True
                    self._value = run.value
                    self._share = run.share
            self._condition.notify_all()


def shared_data(load: Callable[[Job[R, ProgressT]], R]) -> SharedData[R, ProgressT]:
    """Load `load`'s value once per process, and share it with every session, read-only.

    A decorator, e.g. of a function reading a large CSV, which each session's job then
    gets without reading it again. `load` takes only its job: its value can't depend on a
    session's input, which would share private data. The value is protected once loaded,
    or refused (`SharedDataError`) if a session could change it:

    - a Polars frame or series: each session gets a clone, which shares its columns;
    - a pandas frame or series, with pandas' copy-on-write on: a copy per session;
    - a NumPy array: read-only, with the arrays it's a view of, but not one over memory that
      can be written, e.g. a ``bytearray``;
    - a Polars lazy frame, a PyArrow table or chunked array: as it is;
    - an immutable value: a number, a string, a date, None, an enum member, or a tuple or
      frozenset of them;
    - a tuple, a named tuple or a frozen attrs class of these values: a copy per session
      when a session could change it, whose items are each shared by their own rule. A frozen
      attrs class's copy runs none of its code, and holds its fields only.
    """
    return SharedData(load)


class _Run(Generic[R, ProgressT]):
    """A run of a shared load, in a thread of its own; its fields change under the condition."""

    def __init__(self, shared: SharedData[R, ProgressT]) -> None:
        self.shared = shared
        self.job: Job[R, ProgressT] = _LoadJob(self)
        #: the jobs waiting for it
        self.waiters = 0
        #: the last progress the load reported, and how many it reported
        self.progress: ProgressT | None = None
        self.reports = 0
        self.is_over = False
        self.value: R | None = None
        self.error: BaseException | None = None
        self.share: Callable[[R], R] = _as_is

    def start(self) -> None:
        # a daemon, as a job's: closing the app doesn't wait for it
        threading.Thread(target=self._load, daemon=True).start()

    def report(self, value: ProgressT) -> None:
        with self.shared._condition:  # noqa: SLF001 (its own run)
            self.progress = value
            self.reports += 1
            self.shared._condition.notify_all()  # noqa: SLF001 (its own run)

    def _load(self) -> None:
        # so the load can't start jobs, as a job's function
        jobs._CURRENT.job = self.job  # noqa: SLF001 (the load's thread runs a job too)
        try:
            value = self.shared._load(self.job)  # noqa: SLF001 (its own run)
            self.value, self.share = self.shared._shared(value)  # noqa: SLF001 (its own run)
        except BaseException as error:  # noqa: BLE001 (each waiter raises it in its own thread)
            self.error = error
        finally:
            # a canceled load's part isn't kept: its last waiter left, detaching it
            self.shared._settle(self)  # noqa: SLF001 (its own run)
            self.job._end_function_process()  # noqa: SLF001 (its own job)


class _LoadJob(Job[R, ProgressT]):
    """The job of a shared load: its progress goes to every job waiting for it."""

    def __init__(self, run: _Run[R, ProgressT]) -> None:
        super().__init__(_no_main_thread)
        self._run = run

    @override
    def report_progress(self, value: ProgressT) -> None:
        self._run.report(value)


def own_copy(error: BaseException) -> BaseException:
    """Get a copy of `error` for one waiting job, its traceback continuing into the load's.

    Raised in each job's thread, one exception would gather the frames of every thread, and
    each session's task would keep the others' frames.
    """
    try:
        copied = copy.copy(error)
    except Exception:  # noqa: BLE001 (a class that can't be made again from its arguments)
        return error
    copied.__cause__, copied.__context__ = error.__cause__, error.__context__
    copied.__suppress_context__ = error.__suppress_context__
    return copied.with_traceback(error.__traceback__)


def _no_main_thread(_job: Job[Any, Any], _callback: Callable[[], None]) -> None:
    # several sessions wait for the load: there's no one main thread to call
    msg = "A shared load runs for every session: it can't call one's main thread"
    raise CalledInJobError(msg)


def _as_is(value: R) -> R:
    return value


def _sharer(value: R, name: str) -> tuple[R, Callable[[R], R]]:
    """Get the value to keep, and how each session gets it; refuse one it could change."""
    walk = _Walk(name)
    try:
        copier = walk.copy_of(value)
    except BaseException:
        walk.thaw()  # a refused value leaves the app's arrays as they were
        raise
    if copier is None:
        return value, _as_is
    # a value held twice is copied once: the copy keeps which items are the same
    return value, lambda held: copier(held, {})


#: how a session gets its own copy of a value, given the copies made so far for it, by id
_Copy = Callable[[Any, dict[int, Any]], Any]

#: the most containers that a session's copy makes one inside another: each is a call
_MAX_DEPTH = 100

#: the slot or the attribute of a frozen attrs class with `cache_hash=True`, which `hash()` fills
_CACHED_HASH = "_attrs_cached_hash"


@attrs.frozen
class _Layout:
    """What the instances of a tuple's or a frozen attrs class's class hold besides their items."""

    #: the names of its attrs fields, none for a tuple
    fields: tuple[str, ...]
    #: whether its instances have a __dict__, where a session could set an attribute
    has_dict: bool
    #: its slots outside its fields, such as a cached property's
    slots: tuple[types.MemberDescriptorType, ...]

    @property
    def has_room(self) -> bool:
        """Tell whether a session could keep a value in an instance, outside its items."""
        return self.has_dict or bool(self.slots)


class _Walk:
    """A check of a shared value, which finds how each session gets its own copy of it."""

    def __init__(self, name: str) -> None:
        self.name = name
        #: the arrays made read-only, by id, with whether each was writeable before
        self.frozen: dict[int, tuple[Any, bool]] = {}
        #: the layout of each class met, found once
        self.layouts: dict[type, _Layout] = {}

    def copy_of(self, value: object) -> Optional[_Copy]:
        """Get how a session gets its own copy of `value`, None for the value itself."""
        # without recursion: a value can nest deeper than Python's recursion limit
        #: by id: how a session gets a copy of each value walked, and how deep the copy is
        copies: dict[int, tuple[Optional[_Copy], int]] = {}
        #: the containers whose items are being walked: one met again holds itself
        walking: set[int] = set()
        # a container with its items comes back once they are walked
        pending: list[tuple[object, Optional[list[object]]]] = [(value, None)]
        while pending:
            held, items = pending.pop()
            if items is not None:
                walking.discard(id(held))
                copies[id(held)] = self._container_copy(held, items, copies)
            elif id(held) not in copies:
                if id(held) in walking:
                    _refuse(self.name, f"a {type(held).__name__} that holds itself")
                items = self._items(held)
                if items is None:
                    copies[id(held)] = (self._leaf_copy(held), 0)
                else:
                    held_items = [item for item in items if not _is_scalar(item)]
                    if held_items:
                        walking.add(id(held))
                        pending.append((held, items))
                        pending.extend((item, None) for item in held_items)
                    else:  # scalars only: no item to walk first
                        copies[id(held)] = self._container_copy(held, [], copies)
        return copies[id(value)][0]

    def _items(self, value: object) -> Optional[list[object]]:
        """Get what a container holds, each a value to share; None for a value that isn't one."""
        cls = type(value)
        if isinstance(value, tuple):
            if cls is not tuple and self.layout(cls).has_room:
                # shared as it is, or a named tuple made again from its items only
                _refuse(self.name, f"a {cls.__name__} that can hold attributes besides its items")
            return list(value)
        if _is_frozen_attrs(cls):
            layout = self.layout(cls)
            self._refuse_state(value, layout)
            try:
                return [getattr(value, field) for field in layout.fields]
            except AttributeError:
                _refuse(self.name, f"a {cls.__name__} with a field that isn't set")
        return None

    def _leaf_copy(self, value: object) -> Optional[_Copy]:
        """Get how a session gets its own copy of a value that isn't a container."""
        if _is_scalar(value):
            return None
        if isinstance(value, frozenset):
            self.check_immutable([value])
            return None
        if _instance_of(value, "polars", "DataFrame") or _instance_of(value, "polars", "Series"):
            import polars as pl  # noqa: PLC0415 (only when the value is one)

            frame = cast("Any", value)
            dtypes = frame.dtypes if isinstance(frame, pl.DataFrame) else [frame.dtype]
            if any(dtype == pl.Object for dtype in dtypes):
                _refuse(self.name, "a Polars frame with a column of Python objects")
            return _clone  # shares the columns: a session's change stays in its clone
        if (
            _instance_of(value, "polars", "LazyFrame")
            or _instance_of(value, "pyarrow", "Table")
            or _instance_of(value, "pyarrow", "ChunkedArray")
        ):
            return None
        if _instance_of(value, "numpy", "ndarray"):
            self._freeze(value)
            return _view
        if not (_is_pandas(value, "DataFrame") or _is_pandas(value, "Series")):
            _refuse(self.name, f"a {type(value).__name__}")
        self._check_pandas(value)
        return _shallow_copy

    def _container_copy(
        self, container: object, items: list[object], copies: dict[int, tuple[Optional[_Copy], int]]
    ) -> tuple[Optional[_Copy], int]:
        """Get how a session gets its own copy of a container, from those of its items."""
        #: the position and the copy of each item that a session gets a copy of
        copied: list[tuple[int, _Copy]] = []
        depth = 0
        for position, item in enumerate(items):
            # none for a scalar: alive in the container, no value walked has its id
            copier, item_depth = copies.get(id(item), (None, 0))
            if copier is not None:
                copied.append((position, copier))
                depth = max(depth, item_depth)
        if depth >= _MAX_DEPTH:
            msg = (
                f"shared_data {self.name} returned a frame or an array inside more than"
                f" {_MAX_DEPTH} nested containers, too deep to copy for each session"
            )
            raise SharedDataError(msg)
        cls = type(container)
        if isinstance(container, tuple):
            if not copied:
                return None, 0
            return _tuple_copy(container, copied, self.name), depth + 1
        # `_items` gives the items of a tuple or a frozen attrs class only
        layout = self.layout(cls)
        if not copied and not layout.has_room:
            return None, 0
        # a session could keep a value in its slot or its __dict__, such as a cached property
        return _attrs_copy(cast("type[attrs.AttrsInstance]", cls), layout, copied), depth + 1

    def layout(self, cls: type) -> _Layout:
        """Get what the instances of `cls`, a tuple's or a frozen attrs class's, hold."""
        layout = self.layouts.get(cls)
        if layout is None:
            fields = tuple(field.name for field in attrs.fields(cls)) if attrs.has(cls) else ()
            if attrs.has(cls) and cls.__new__ is not object.__new__:
                # its own __new__ may need arguments, or give an instance already made
                _refuse(self.name, f"a {cls.__name__} with a __new__ of its own")
            layout = self.layouts[cls] = _Layout(
                fields=fields,
                has_dict=any("__dict__" in vars(klass) for klass in cls.__mro__),
                slots=tuple(
                    descriptor
                    for klass in cls.__mro__
                    for slot, descriptor in vars(klass).items()
                    if isinstance(descriptor, types.MemberDescriptorType)
                    and slot not in fields
                    and slot != _CACHED_HASH
                ),
            )
        return layout

    def _refuse_state(self, value: object, layout: _Layout) -> None:
        """Refuse an instance holding values outside its fields, which no check sees."""
        # e.g. a cached property read while loading, or an attribute set in __attrs_post_init__
        cls = type(value)
        extra = set(getattr(value, "__dict__", {})).difference(layout.fields, {_CACHED_HASH})
        for descriptor in layout.slots:
            with contextlib.suppress(AttributeError):  # not set
                descriptor.__get__(value, cls)
                extra.add(descriptor.__name__)
        if extra:
            _refuse(
                self.name, f"a {cls.__name__} holding {', '.join(sorted(extra))} outside its fields"
            )

    def check_immutable(self, values: Iterable[object]) -> None:
        """Raise `SharedDataError` unless every value, and all it holds, is immutable.

        For the values shared as they are, inside a frozenset or a column of Python objects: a
        frozen attrs class there must have slots, and none outside its fields, which a session
        could fill.
        """
        pending = list(values)
        # a value held twice is checked once, and one holding itself doesn't loop
        seen: set[int] = set()
        while pending:
            value = pending.pop()
            if _is_scalar(value) or id(value) in seen:
                continue
            seen.add(id(value))
            cls = type(value)
            if isinstance(value, (tuple, frozenset)):
                if cls not in {tuple, frozenset} and self.layout(cls).has_room:
                    _refuse(self.name, f"a {cls.__name__} that can hold attributes")
                pending.extend(value)
            elif _is_frozen_attrs(cls):
                layout = self.layout(cls)
                if layout.has_room:
                    _refuse(self.name, f"a {cls.__name__} with a slot outside its fields, or none")
                try:
                    pending.extend([getattr(value, field) for field in layout.fields])
                except AttributeError:
                    _refuse(self.name, f"a {cls.__name__} with a field that isn't set")
            else:
                _refuse(self.name, f"a {cls.__name__}")

    def _check_pandas(self, value: Any) -> None:
        """Refuse a pandas value that a session's shallow copy could change."""
        # not on pandas 3, which always copies on write: the tests of Python 3.11+ install it
        if not _copies_on_write():  # pragma: no cover
            _refuse(
                self.name,
                "a pandas frame without copy-on-write: turn it on"
                " (pd.options.mode.copy_on_write = True), or return a Polars or PyArrow frame",
            )
        frame = value.to_frame() if _is_pandas(value, "Series") else value
        # by position: a name can be that of several columns
        for position, dtype in enumerate(frame.dtypes):
            if dtype.kind == "O":
                # copy-on-write copies a column, not the objects in its cells
                self.check_immutable(frame.iloc[:, position].tolist())

    def _freeze(self, array: Any) -> None:
        """Make `array` read-only: each session gets a view of it, which can't be made writeable.

        Not a copy: the arrays it is a view of are made read-only too, the app's own included,
        and a memory-mapped file stays in its file.
        """
        # a structured array's fields too
        if array.dtype.hasobject:
            self.check_immutable(array.ravel().tolist())
        numpy: Any = sys.modules["numpy"]  # imported: it made the array
        base = array
        while isinstance(base, numpy.ndarray):
            self.frozen.setdefault(id(base), (base, base.flags.writeable))
            base.flags.writeable = False
            base = base.base
        if _can_be_made_writeable(array):
            _refuse(
                self.name,
                "a NumPy array over memory that can be written, e.g. a bytearray or a file"
                " opened with mmap_mode='r+': return a copy, or a file opened with"
                " mmap_mode='r'",
            )

    def thaw(self) -> None:
        """Make the arrays made read-only writeable again, as they were."""
        if not self.frozen:
            return
        numpy: Any = sys.modules["numpy"]  # imported: it made the arrays
        for array, _ in self.frozen.values():
            # an array can be writeable only once the arrays it is a view of are
            chain = []
            base = array
            while isinstance(base, numpy.ndarray):
                chain.append(base)
                base = base.base
            for frozen in reversed(chain):
                # not one over memory that NumPy doesn't own: the refusal goes on
                if self.frozen[id(frozen)][1]:
                    with contextlib.suppress(ValueError):
                        frozen.flags.writeable = True


def _copy_item(item: Any, copier: _Copy, copies: dict[int, Any]) -> Any:
    """Get the session's copy of `item`, made once however many times the value holds it."""
    copied = copies.get(id(item), copies)  # the dict itself for none yet: no item is it
    if copied is copies:
        copied = copies[id(item)] = copier(item, copies)
    return copied


def _tuple_copy(value: tuple[Any, ...], copied: list[tuple[int, _Copy]], name: str) -> _Copy:
    """Get how a session gets its own copy of a tuple holding the `copied` items."""
    cls = type(value)
    if cls is tuple:
        make: Callable[[list[Any]], Any] = tuple
    elif hasattr(cls, "_fields") and hasattr(cls, "_make"):  # a named tuple
        make = cls._make
    else:
        # its constructor may take other arguments than its items
        _refuse(name, f"a value to copy in a {cls.__name__}, a tuple other than a named tuple")

    def copier(held: tuple[Any, ...], copies: dict[int, Any]) -> Any:
        items = list(held)
        for position, item_copier in copied:
            items[position] = _copy_item(items[position], item_copier, copies)
        return make(items)

    return copier


def _attrs_copy(
    cls: type[attrs.AttrsInstance], layout: _Layout, copied: list[tuple[int, _Copy]]
) -> _Copy:
    """Get how a session gets its own instance of a frozen attrs class `cls`."""
    copiers: list[Optional[_Copy]] = [None] * len(layout.fields)
    for position, item_copier in copied:
        copiers[position] = item_copier

    def copier(held: Any, copies: dict[int, Any]) -> Any:
        # not its __init__, nor attrs.evolve: its validators and post-init would run again
        # in each session, and a field outside __init__ couldn't be given; `layout` refuses a
        # class with a __new__ of its own
        own = object.__new__(cls)
        for field, field_copier in zip(layout.fields, copiers):
            field_value = getattr(held, field)
            if field_copier is not None:
                field_value = _copy_item(field_value, field_copier, copies)
            # as attrs' __init__ sets a frozen class's fields
            object.__setattr__(own, field, field_value)
        if hasattr(held, _CACHED_HASH):
            # as attrs' __init__ does: the copy's first hash fills it
            object.__setattr__(own, _CACHED_HASH, None)
        return own

    return copier


def _can_be_made_writeable(array: Any) -> bool:
    """Tell whether a view of `array` can be made writeable: its memory can be written."""
    try:
        array.view().flags.writeable = True
    except ValueError:
        return False
    return True


def _clone(value: Any, _copies: dict[int, Any]) -> Any:
    return value.clone()


def _view(value: Any, _copies: dict[int, Any]) -> Any:
    return value.view()


def _shallow_copy(value: Any, _copies: dict[int, Any]) -> Any:
    return value.copy(deep=False)


#: the first major version of pandas that always copies on write
_ALWAYS_COPIES_ON_WRITE = 3


def _copies_on_write() -> bool:
    """Tell whether pandas copies a frame's columns on write, so a shallow copy is safe."""
    import pandas as pd  # noqa: PLC0415 (only when the value is a pandas one)

    major = int(pd.__version__.split(".", maxsplit=1)[0])
    # pandas 3 always does, and reading the option warns there; the option doesn't exist
    # before pandas 1.5, and its "warn" keeps the old behavior
    return major >= _ALWAYS_COPIES_ON_WRITE or (
        getattr(pd.options.mode, "copy_on_write", False) is True
    )


@attrs.frozen
class _Frozen:
    """A frozen attrs class: frozen ones, subclasses included, share its `__setattr__`."""


_IMMUTABLE = (
    type(None),
    bool,
    int,
    float,
    complex,
    str,
    bytes,
    Decimal,
    Fraction,
    date,  # a datetime too
    time,
    timedelta,
    range,
    enum.Enum,
)


def _is_frozen_attrs(cls: type) -> TypeIs[type[attrs.AttrsInstance]]:
    return attrs.has(cls) and cls.__setattr__ is _Frozen.__setattr__


def _is_scalar(value: object) -> bool:
    if isinstance(value, _IMMUTABLE):
        return True
    # as `_instance_of`, with one lookup for both classes: it runs for each item
    numpy = sys.modules.get("numpy")
    generic = getattr(numpy, "generic", ())
    # not a structured scalar, whose fields can be written: refused while `void` is missing
    return isinstance(value, generic) and not isinstance(value, getattr(numpy, "void", generic))


def _instance_of(value: object, module: str, name: str) -> bool:
    """Tell whether `value` is an instance of the class `name` of `module`, without importing it.

    `name` can be dotted, such as `pandas.DataFrame` of `fireducks`.

    Another thread may be importing the module: it is in `sys.modules` before it has its
    classes. Until the import ends, no other thread has an instance of them.
    """
    owner: Any = sys.modules.get(module)
    for part in name.split("."):
        owner = getattr(owner, part, ())  # an instance of no class
    return isinstance(value, owner)


def _is_pandas(value: object, name: str) -> bool:
    """Tell whether `value` is a pandas `name`, or one of FireDucks, as narwhals does."""
    return _instance_of(value, "pandas", name) or _instance_of(value, "fireducks", f"pandas.{name}")


def _refuse(name: str, what: str) -> NoReturn:
    msg = (
        f"shared_data {name} returned {what}, which a session could change: return a"
        " Polars or PyArrow frame, a NumPy array, immutable values, or a tuple, a named tuple"
        " or a frozen attrs class of them"
    )
    raise SharedDataError(msg)
