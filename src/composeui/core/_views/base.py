"""The base of the views: `View`, `define_view`, the converter and the lazy signals."""

from __future__ import annotations

import contextlib
import contextvars
import copy
import datetime
import decimal
import enum
import inspect
import logging
import re
import sys
import threading
import weakref
from collections import deque
from collections.abc import Callable, Sequence
from collections.abc import Set as AbstractSet
from contextvars import ContextVar
from typing import (
    TYPE_CHECKING,
    Any,
    ClassVar,
    Literal,
    NamedTuple,
    NoReturn,
    Optional,
    TypeVar,
    Union,
    cast,
    get_args,
    get_origin,
    overload,
)

import attrs
import cattrs
from cattrs.cols import list_structure_factory
from typing_extensions import (
    Format,
    ParamSpec,
    assert_never,
    dataclass_transform,
    get_annotations,
    override,
)

from composeui.core._json import (
    is_array_type,
    is_number_array,
    is_numpy_number_type,
    list_of_set,
    plain_number,
)
from composeui.core.jobs import Jobs, Task, _check_main_thread
from composeui.core.model import Model, RefusedError
from composeui.core.reactivity import (
    WATCHES,
    register_types,
    register_view_class,
    set_value,
    tell_change,
)
from composeui.core.registry import (
    RendererType,
    add_renderer_path,
    add_web_widget,
    create_renderer,
    forget_given,
    set_replaced_key,
)
from composeui.core.renderer import (
    Renderer,
    RendererContainer,
    note_converted,
    note_refusal,
)
from composeui.core.signal import Signal
from composeui.core.translation import (
    T,
    Translate,
    TranslatedText,
    no_translation,
    translate_again,
)
from composeui.core.webwidget import JS_EVENT, JS_TWO_WAY, WebWidget, check_web_widget

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Mapping
    from contextlib import AbstractContextManager
    from pathlib import Path
    from typing import SupportsIndex

    from attrs import AttrsInstance
    from typing_extensions import Concatenate

    # attrs resolves it at run time: `main`, which imports this module, sets it here
    from composeui.core._views.main import MainView  # noqa: TC004
    from composeui.core.jobs import DisplayDelay, Job, P, ProgressT, R
    from composeui.core.renderer import ViewLike


LOGGER = logging.getLogger("COMPOSEUI_VIEW")
_STREAM_HANDLER = logging.StreamHandler(sys.stdout)
_STREAM_HANDLER.setFormatter(logging.Formatter("%(asctime)s: %(message)s", "%Y-%m-%d %H:%M:%S"))
LOGGER.addHandler(_STREAM_HANDLER)


CONVERTER = cattrs.Converter(unstruct_collection_overrides={AbstractSet: list_of_set})

_OMITTED_TYPES = (Signal, Renderer, RendererContainer, threading.Timer)
#: Field metadata key for fields that must skip (de)serialization but aren't one of
#: `_OMITTED_TYPES` - e.g. `Validator` fields, whose type (bare/`Optional`/`list`-
#: wrapped `Callable`) isn't a single class `_is_omitted_type` can match generically.
#: `field` sets it for a view, with ``omit=True``
OMIT = "omit"
#: Field metadata key for a view field of a `HorizontalView`: its share of the row's
#: width, against its siblings' (its view's `default_stretch` when unset); 0 keeps it
#: as wide as its content. `field` sets it, with ``stretch=3``
STRETCH = "stretch"
#: Field metadata key for a view field of a column (the main view's, a page's, a tab's, a
#: `VerticalView`): the view takes the column's height that the other views leave, and
#: scrolls within it: True, or a `Fill` that gives its least height. Only a view whose class
#: allows it (`View.can_fill`) takes it, at most one per column. In a `HorizontalView`, each
#: pane marked takes the row's height. A row or a column passes its height on only when its
#: own field is marked too. `field` sets it, with ``fill=True``
FILL = "fill"
#: Field metadata key for a view field of a `GridView`: its cell, a `GridPosition` (or a
#: tuple of its values)
GRID_POSITION = "grid_position"
#: Field metadata key for what the app's code shows rather than what the user enters: text
#: (labels, titles...), and what the app shows now, such as a progress bar's value. It belongs
#: to the app, not to a study: never saved or loaded, and New sets it back
UI_TEXT = "ui_text"
#: Field metadata key for a field left out of a study (`OMIT` or `UI_TEXT`) that a session
#: keeps when it is saved and opened again, idle on the web (`WebSettings.session_idle`) or
#: across a ``--reload``: where the user is, such as the tab shown, or what the app shows now,
#: such as a progress bar, not study data
SESSION = "session"
#: Field metadata key for a private field that holds an app's data, not the view's text: a
#: change of language leaves it as it is
_DATA = "data"
#: what applying structurally wrong state can raise: cattrs's errors, and a field's own
#: conversion, such as ``float("abc")`` or ``float`` of an integer of 400 digits
_BAD_STATE_ERRORS = (
    ValueError,
    TypeError,
    KeyError,
    AttributeError,
    OverflowError,
    cattrs.BaseValidationError,
    cattrs.StructureHandlerNotFoundError,
)


class LogType(enum.Enum):
    """How a log message reads: an error, a warning or information."""

    ERROR = enum.auto()
    WARNING = enum.auto()
    INFO = enum.auto()


class Orientation(enum.Enum):
    """How a view lays out its parts: a splitter its panes, a radio group its choices."""

    #: side by side, in a row
    HORIZONTAL = enum.auto()
    #: one above the other, in a column
    VERTICAL = enum.auto()


def is_vertical(orientation: Orientation) -> bool:
    """Tell whether `orientation` lays out the parts one above the other."""
    if orientation is Orientation.HORIZONTAL:
        return False
    if orientation is Orientation.VERTICAL:
        return True
    assert_never(orientation)


class PageWidth(enum.Enum):
    """How wide the content of a main view, a page or a dialog may grow on the web."""

    #: a column of fields, easy to read
    NARROW = enum.auto()
    #: room for side by side views, e.g. tables
    WIDE = enum.auto()
    #: the whole window, or almost all of it for a dialog
    FULL = enum.auto()


class Tone(enum.Enum):
    """What a badge or a frame says, which gives its color in the theme, e.g. a run's state."""

    #: no state in particular, e.g. a draft: gray
    NEUTRAL = enum.auto()
    #: a state to know, e.g. a running computation: blue
    INFO = enum.auto()
    #: a state that went well, e.g. a computation done: green
    SUCCESS = enum.auto()
    #: a state to look at, e.g. results out of date: orange
    WARNING = enum.auto()
    #: a state that went wrong, e.g. a failed computation: red
    ERROR = enum.auto()


def notify_renderer(instance: View, attribute: Any, value: Any) -> Any:
    """Push the new `value` of a view's field to its renderer, if the value changed.

    The ``on_setattr`` hook of every view field (see `define_view`). Return `value`. A
    plain field that a subclass adds without a renderer key of its own holds data: the renderer
    hears of it only if it has a handler for it.
    """
    attribute_name = str(attribute.name)
    if not attribute_name.startswith("_") and hasattr(instance, attribute_name):
        old_value = getattr(instance, attribute_name)
        renderer = instance.renderer
        if isinstance(old_value, View) or isinstance(value, View):
            # not equality: the screen shows the old view, whatever the new one's fields
            changed = old_value is not value
        elif attribute_name in _added_fields(type(instance)) and not (
            renderer is not None and renderer.has_attr(attribute_name)
        ):
            return value  # data, not compared: an array's `!=` gives an array
        else:
            changed = old_value != value
        if changed and renderer is not None and not renderer.is_updating_state():
            renderer.refresh_attribute(attribute.name, value)
    return value


def _follow_use(view: View, attribute: attrs.Attribute[Any], value: Any) -> Any:
    """Tell a view, those in it and its renderer that the user can use it or not; the last hook."""
    if attribute.name in ("is_visible", "is_enabled") and getattr(view, attribute.name) != value:
        set_value(view, attribute.name, value)
        view._change_use(is_usable=view.is_visible and view.is_enabled)  # noqa: SLF001 (the hook of its field)
        if view.renderer is not None:
            view.renderer.follow_use()
    return value


_ADDED_FIELDS: dict[type[View], frozenset[str]] = {}


def _added_fields(cls: type[View]) -> frozenset[str]:
    """Get the names of the fields that `cls` adds to those of the class setting its renderer key.

    They hold data unless the renderer has a handler for them. A field of the class that sets
    the key needs a handler: a missing one raises. A subclass whose fields need one too sets the
    key again. A class whose script or renderer replaces another view on a backend adds its fields
    to that view's, whose renderer knows none of them on the other backends.
    """
    names = _ADDED_FIELDS.get(cls)
    if names is None:
        keyed = next(
            base
            for base in cls.__mro__
            if "_renderer_key" in vars(base) and vars(base).get("_replaced_key") is None
        )
        shown = {f.name for f in getattr(keyed, "__attrs_attrs__", ())}
        names = frozenset(f.name for f in view_fields(cls) if f.name not in shown)
        _ADDED_FIELDS[cls] = names
    return names


def _attach_jobs(root: View, jobs: Jobs) -> None:
    """Give `root` and its children the jobs that run their tasks, and adopt those built."""
    reference = weakref.ref(jobs)
    views: deque[View] = deque([root])
    while len(views) > 0:
        view = views.popleft()
        # once: a view is in the main view as it is built, or a list builds it
        view._task_jobs = reference  # noqa: SLF001
        for task in view._own_tasks or ():  # noqa: SLF001 (the view's jobs, which this module keeps)
            jobs._adopt(task)  # noqa: SLF001 (shared task lifecycle)
        views.extend(view.children_views)


def _release_tasks(root: View) -> None:
    """Forget the tasks of `root` and its children, a list's row view removed."""
    views: deque[View] = deque([root])
    while len(views) > 0:
        view = views.popleft()
        jobs = None if view._task_jobs is None else view._task_jobs()  # noqa: SLF001 (the view's jobs, which this module keeps)
        view._task_jobs = None  # noqa: SLF001 (the view's jobs, which this module keeps)
        if jobs is not None:
            for task in view._own_tasks or ():  # noqa: SLF001 (the view's jobs, which this module keeps)
                jobs._release(task)  # noqa: SLF001 (shared task lifecycle)
        views.extend(view.children_views)


def _set_up_built(owner: View, view: View, model: Optional[Model]) -> View:
    """Set up `view`, which `owner` built since, as the views built with the main view were.

    Its signals pass the main view and `model` on, its tasks run in the main view's jobs,
    and it shows the main view's language.
    """
    main_view = main_view_of(owner)
    if main_view is not None:
        set_references(view, main_view, model)
    jobs = None if owner._task_jobs is None else owner._task_jobs()  # noqa: SLF001 (the view's jobs, which this module keeps)
    if jobs is not None:
        _attach_jobs(view, jobs)
    _retranslate(view, owner._tr)  # noqa: SLF001 (set as the views are translated)
    return view


def set_references(root: View, main_view: MainView, model: Optional[Model]) -> None:
    """Give `root` and its children their main view, and their signals the main view and model.

    What the signals pass to a callback asking for ``main_view`` or ``model`` by name.
    A list of views keeps both, for the views it builds later.
    """
    views: deque[View] = deque([root])
    main_view_reference = weakref.ref(main_view)
    if model is not None:
        main_view._model_reference = weakref.ref(model)  # noqa: SLF001 (set as the main view is built)
    while len(views) > 0:
        current_view = views.popleft()
        current_view._main_view = main_view_reference  # noqa: SLF001 (set as the main view is built)
        current_view._keep_model(model)  # noqa: SLF001 (set as the main view is built)
        # its children, not only its view fields: e.g. a language menu's actions
        views.extend(current_view.children_views)
        # the signals made so far: the others get them as they're made (see `_LazySignal`)
        for _name, signal in made_signals(current_view):
            signal.set_main_view(main_view)
            if model is not None:
                signal.set_model(model)


def _retranslate(view: View, translate: Translate) -> None:
    """Show the text of `view` and its children translated with `translate`.

    The text `tr` translated, wherever a field keeps it; text set without `tr` is left as
    it is.
    """
    for child in view.children_views:
        _retranslate(child, translate)
    view._tr = translate  # noqa: SLF001 (set as the views are translated)
    for f in view_fields(type(view)):
        if f.metadata.get(_DATA, False):
            continue
        value = getattr(view, f.name)
        translated = translate_again(value, translate)
        if translated is value:
            continue
        if f.on_setattr is attrs.setters.frozen:
            # set once by the app, e.g. the main view's title: only a language changes it
            translated = _fix_collections(view, f, translated)
            notify_renderer(view, f, translated)
            set_value(view, f.name, translated)
        else:
            setattr(view, f.name, translated)
    view._show_language()  # noqa: SLF001 (View's hook for this)
    view.retranslate()
    view._check_again()  # noqa: SLF001 (View's hook for this)


_ListItemT = TypeVar("_ListItemT")


class FixedList(list[_ListItemT]):
    """A view field's list: read it as any list, and set a new one to change it.

    A change in place would reach neither the renderer nor anything that follows the field,
    so it raises `TypeError`. ``view.points += [point]`` sets a new list, and so works.
    """

    __slots__ = ("_field",)

    def __init__(self, items: Iterable[_ListItemT] = (), field: str = "") -> None:
        super().__init__(items)
        self._field = field

    @property
    def field(self) -> str:
        """Get the view field holding it, e.g. ``MapView.points``, for the error."""
        return self._field

    def _refuse(self) -> NoReturn:
        msg = (
            f"{self._field} can't change in place, which nothing would see: set a new list,"
            " e.g. with += or [*items, item]"
        )
        raise TypeError(msg)

    @override
    def append(self, _item: _ListItemT, /) -> NoReturn:
        self._refuse()

    @override
    def extend(self, _items: Iterable[_ListItemT], /) -> NoReturn:
        self._refuse()

    @override
    def insert(self, _index: SupportsIndex, _item: _ListItemT, /) -> NoReturn:
        self._refuse()

    @override
    def pop(self, _index: SupportsIndex = -1, /) -> NoReturn:
        self._refuse()

    @override
    def remove(self, _item: _ListItemT, /) -> NoReturn:
        self._refuse()

    @override
    def clear(self) -> NoReturn:
        self._refuse()

    @override
    def sort(self, *_args: Any, **_kwargs: Any) -> NoReturn:
        self._refuse()

    @override
    def reverse(self) -> NoReturn:
        self._refuse()

    @override
    def __setitem__(self, _index: Any, _value: Any, /) -> NoReturn:
        self._refuse()

    @override
    def __delitem__(self, _index: Any, /) -> NoReturn:
        self._refuse()

    @override
    def __iadd__(self, items: Iterable[_ListItemT], /) -> list[_ListItemT]:  # type: ignore[override]
        return [*self, *items]  # a new list, which `+=` then sets on the view

    @override
    def __imul__(self, count: SupportsIndex, /) -> list[_ListItemT]:  # type: ignore[override]
        return list(self) * count

    @override
    def __reduce__(self) -> tuple[type[list[_ListItemT]], tuple[list[_ListItemT]]]:
        return (list, (list(self),))  # a copy, or a pickle, is a plain list


_KeyT = TypeVar("_KeyT")
_ValueT = TypeVar("_ValueT")


class FixedDict(dict[_KeyT, _ValueT]):
    """A view field's dict: read it as any dict, and set a new one to change it.

    A change in place would reach neither the renderer nor the field's checks, so it raises
    `TypeError`. ``view.filters |= {0: "a"}`` sets a new dict, and so works.
    """

    __slots__ = ("_field",)

    def __init__(self, items: Mapping[_KeyT, _ValueT], field: str) -> None:
        super().__init__(items)
        self._field = field

    @property
    def field(self) -> str:
        """Get the view field holding it, e.g. ``TableView.filters``, for the error."""
        return self._field

    def _refuse(self) -> NoReturn:
        msg = (
            f"{self._field} can't change in place, which nothing would see: set a new dict,"
            " e.g. with |= or {**items, key: value}"
        )
        raise TypeError(msg)

    @override
    def __setitem__(self, _key: _KeyT, _value: _ValueT, /) -> NoReturn:
        self._refuse()

    @override
    def __delitem__(self, _key: _KeyT, /) -> NoReturn:
        self._refuse()

    @override
    def update(self, *_args: Any, **_kwargs: Any) -> NoReturn:
        self._refuse()

    @override
    def pop(self, *_args: Any) -> NoReturn:
        self._refuse()

    @override
    def popitem(self) -> NoReturn:
        self._refuse()

    @override
    def setdefault(self, *_args: Any) -> NoReturn:
        self._refuse()

    @override
    def clear(self) -> NoReturn:
        self._refuse()

    @override
    def __ior__(self, items: Any, /) -> dict[_KeyT, _ValueT]:  # type: ignore[override]
        changed = dict(self)
        changed.update(items)
        return changed  # a new dict, which `|=` then sets on the view

    @override
    def __reduce__(self) -> tuple[type[dict[_KeyT, _ValueT]], tuple[dict[_KeyT, _ValueT]]]:
        return (dict, (dict(self),))  # a copy, or a pickle, is a plain dict


def _refuse_in_item(field: str) -> NoReturn:
    owner = field.partition(".")[0]
    msg = (
        f"{field} can't change in place, which nothing would see: make a new {owner}, e.g."
        " with attrs.evolve"
    )
    raise TypeError(msg)


class ItemList(FixedList[_ListItemT]):
    """A list of a frozen item, such as `Series.x`: make a new item to change it.

    A copy of it, as a copy of its item makes, stays so: ``list(series.x)`` is a plain list.
    """

    __slots__ = ()

    @override
    def _refuse(self) -> NoReturn:
        _refuse_in_item(self.field)

    @override
    def __reduce__(self) -> tuple[type[ItemList[_ListItemT]], tuple[list[_ListItemT], str]]:  # type: ignore[override]
        # kept in a copy: a copy of its item, such as `child`'s, holds it as it is
        return (ItemList, (list(self), self.field))


class ItemDict(FixedDict[_KeyT, _ValueT]):
    """A dict of a frozen item, such as `CellWidget.editors`: make a new item to change it.

    A copy of it, as a copy of its item makes, stays so: ``dict(widget.editors)`` is a plain
    dict.
    """

    __slots__ = ()

    @override
    def _refuse(self) -> NoReturn:
        _refuse_in_item(self.field)

    @override
    def __reduce__(  # type: ignore[override]
        self,
    ) -> tuple[type[ItemDict[_KeyT, _ValueT]], tuple[dict[_KeyT, _ValueT], str]]:
        # kept in a copy: a copy of its item, such as `child`'s, holds it as it is
        return (ItemDict, (dict(self), self.field))


def _unstructure_fixed_list(value: FixedList[Any]) -> list[Any]:
    """Unstructure a view's list as any list: cattrs takes its subclass for another type."""
    return [CONVERTER.unstructure(item) for item in value]


CONVERTER.register_unstructure_hook(FixedList, _unstructure_fixed_list)


#: the types that hold no list and no dict: a list of these alone is copied at once, 10 times
#: faster than one looked at item by item
_PLAIN_TYPES = frozenset({float, int, str, bool, type(None)})


def _fixed(value: Any, field: str) -> Any:
    """Get `value` as `FixedList` or `FixedDict`, the lists and dicts it holds too.

    Anything else stays as it is, a subclass of `dict` such as a `defaultdict` too: as a
    `FixedDict`, it would lose what it does.
    """
    if type(value) in (FixedList, FixedDict) and value.field == field:
        return value  # what it holds is fixed already
    if type(value) is dict or isinstance(value, FixedDict):
        return FixedDict({key: _fixed(item, field) for key, item in value.items()}, field)
    if isinstance(value, list):
        if _PLAIN_TYPES.issuperset(map(type, value)):
            return FixedList(value, field)
        return FixedList((_fixed(item, field) for item in value), field)
    return value


def _fix_collections(instance: View, attribute: Any, value: Any) -> Any:
    """Set a list or a dict as a `FixedList` or `FixedDict` (a hook of every view field).

    Not in a private field: the view's own code may change it in place. It's the first hook
    of each field, so it also tells `watch_writes` of the change.
    """
    if WATCHES:
        tell_change(instance, attribute.name, value)
    if attribute.name.startswith("_"):
        return value
    return _fixed(value, f"{type(instance).__name__}.{attribute.name}")


def _take_value(instance: View, attribute: Any, value: Any) -> Any:
    """Convert a value as the view's `__init__` does, then fix its lists and dicts."""
    if attribute.converter is not None and _RESTORED.get() != (id(instance), attribute.name):
        given = value
        value = attrs.setters.convert(instance, attribute, value)
        # not a list, a dict or an object of the app's, which would show again at each step
        is_shown = _is_shown(value) and value is not given
        # the type first: an array's `!=` gives an array
        if is_shown and (not _is_shown(given) or value != given):
            note_converted(instance, attribute.name)
    return _fix_collections(instance, attribute, value)


def _is_shown(value: object) -> bool:
    """Tell whether a field shows `value` as texts or positions: one, or those of a range."""
    return isinstance(value, _SHOWN_TYPES) or (
        isinstance(value, tuple) and all(isinstance(part, _SHOWN_TYPES) for part in value)
    )


#: the types of what a field shows as one text or one position; a range shows a tuple of them
_SHOWN_TYPES = (str, int, float, datetime.date, type(None))
#: the field, by its view's id and its name, that takes a value from a view that converted it
_RESTORED: ContextVar[Optional[tuple[int, str]]] = ContextVar("restored", default=None)


def restore_field(view: View, attribute: attrs.Attribute[Any], value: Any) -> None:
    """Set a field to a value that a view held, such as a study's, without converting it again.

    A converter can change its own result, such as one from millimeters to meters.
    """
    if attribute.converter is None:
        setattr(view, attribute.name, value)
        return
    token = _RESTORED.set((id(view), attribute.name))
    try:
        setattr(view, attribute.name, value)
    finally:
        _RESTORED.reset(token)


def _checking(*hooks: Callable[[Any, Any, Any], Any]) -> Callable[[Any, Any, Any], Any]:
    """Get a hook that runs `hooks`, and notes which field refused the user's change."""

    def check(instance: View, attribute: Any, value: Any) -> Any:
        try:
            for hook in hooks:
                value = hook(instance, attribute, value)
        except Exception as error:
            note_refusal(instance, attribute.name, error)
            raise
        return value

    return check


#: field metadata key of a signal field made on its first read (see `_LazySignal`): its factory
_LAZY_SIGNAL = "lazy_signal"
#: held while a view's signal is made, so two threads reading it first share one
_MAKING_SIGNAL = threading.Lock()


def _signal_factory(field: attrs.Attribute[Any]) -> Optional[Callable[[], Signal[Any]]]:
    """Get the factory of `field`'s signal, if its default makes one, else None."""
    made = field.metadata.get(_LAZY_SIGNAL)
    if made is not None:
        return cast("Callable[[], Signal[Any]]", made)
    default: Any = field.default  # an `attrs.Factory`, whose type attrs doesn't export
    factory = getattr(default, "factory", None)
    if factory is None or getattr(default, "takes_self", False):
        return None
    made_class = getattr(factory, "__origin__", factory)
    if isinstance(made_class, type) and issubclass(made_class, Signal):
        return cast("Callable[[], Signal[Any]]", factory)
    return None


class _LazySignal:
    """A view's signal field, made on its first read, as most signals are never connected.

    A page has views by the hundred, each with signals, and a web session a page: a signal
    that nothing reads costs nothing. It keeps the signals made in the view's
    `_signals`, so the view's attributes stay the ones every view of its class has: a list
    of names and signals, smaller than a dict, as a view has few signals.
    """

    __slots__ = ("_factory", "_name")

    def __init__(self, name: str, factory: Callable[[], Signal[Any]]) -> None:
        self._name = name
        self._factory = factory

    def __get__(self, view: Optional[View], owner: Optional[type] = None) -> Any:
        if view is None:
            return self
        signal = made_signal(view, self._name)
        if signal is None:
            with _MAKING_SIGNAL:
                signal = made_signal(view, self._name)
                if signal is None:
                    signal = self._factory()
                    self._store(view, signal)
        return signal

    def __set__(self, view: View, value: Optional[Signal[Any]]) -> None:
        if value is not None:  # None: `__init__`'s, for a signal not made yet
            with _MAKING_SIGNAL:
                self._store(view, value)

    def _store(self, view: View, signal: Signal[Any]) -> None:
        # first: a signal another view owns is refused, and keeps its name for the error
        signal.set_view(view)
        # interned: each instance of the view, e.g. each session's, shares the name
        signal.set_name(sys.intern(f"{type(view).__name__}.{self._name}"))
        main_view = main_view_of(view)
        if main_view is not None:
            signal.set_main_view(main_view)
            reference = main_view._model_reference  # noqa: SLF001 (set as the main view is built)
            model = None if reference is None else reference()
            if model is not None:
                signal.set_model(model)
        signals = view._signals  # noqa: SLF001 (the signals that this module makes)
        if signals is None:
            object.__setattr__(view, "_signals", [self._name, signal])
            return
        for index in range(0, len(signals), 2):
            if signals[index] == self._name:  # a signal set in its place
                signals[index + 1] = signal
                return
        signals.extend((self._name, signal))


def made_signal(view: View, name: str) -> Optional[Signal[Any]]:
    """Get the signal of `view`'s field `name` if it's made, without making it."""
    signals = view._signals  # noqa: SLF001 (the signals that this module makes)
    if signals is not None:
        for index in range(0, len(signals), 2):
            if signals[index] == name:
                return cast("Signal[Any]", signals[index + 1])
    return None


def emit_if_made(view: View, name: str, *args: object) -> None:
    """Emit `view`'s signal `name` if it's made: one never read has no callback to call."""
    signal = made_signal(view, name)
    if signal is not None:
        signal.emit(*args)


def made_signals(view: View) -> list[tuple[str, Signal[Any]]]:
    """Get the signals of `view` made so far, with their field names, without making others."""
    signals = view._signals or []  # noqa: SLF001 (the signals that this module makes)
    return list(zip(signals[::2], signals[1::2]))


def _lazy_signals_on_set(_cls: type, fields: list[Any]) -> list[Any]:
    """Make each signal field one made on its first read (see `_LazySignal`)."""
    lazy = []
    for field in fields:
        factory = _signal_factory(field)
        if factory is not None:
            # not in `repr`, which reads every field: it would make them all
            field = field.evolve(  # noqa: PLW2901
                default=None, repr=False, metadata={**field.metadata, _LAZY_SIGNAL: factory}
            )
        lazy.append(field)
    return lazy


_VIEW_FIELDS: dict[type, tuple[attrs.Attribute[Any], ...]] = {}


def view_fields(cls: type) -> tuple[attrs.Attribute[Any], ...]:
    """Get the fields of the view class `cls` but its signals, which a read would make."""
    fields = _VIEW_FIELDS.get(cls)
    if fields is None:
        fields = tuple(
            f
            for f in attrs.fields(cast("type[AttrsInstance]", cls))
            if _LAZY_SIGNAL not in f.metadata
        )
        _VIEW_FIELDS[cls] = fields
    return fields


def _base_fields(cls: type) -> dict[str, attrs.Attribute[Any]]:
    """Get each field of the `attrs` bases of `cls`, by name, from the nearest base that has it."""
    found: dict[str, attrs.Attribute[Any]] = {}
    for base in cls.__mro__[1:]:
        for field in getattr(base, "__attrs_attrs__", ()):
            found.setdefault(field.name, field)
    return found


def _inherit_redeclared(cls: type, fields: list[Any]) -> list[Any]:
    """Give a field redeclared in `cls` the settings of its base's that it doesn't give.

    A redeclaration only changes the default, as ``row_menu: Optional[Menu] = child(...)``
    does: `attrs` would otherwise drop the base's validator, hooks and tags, such as a
    frozen field becoming settable, or `OMIT` data that a study saves. The field also keeps
    its base's place: Open sets the fields in their order, such as a table's `selection_mode`
    before the `selected_rows` that it limits, and a page shows its views in it.
    """
    bases = _base_fields(cls)
    kept = []
    redeclared: dict[str, Any] = {}
    for field in fields:
        base = None if field.inherited else bases.get(field.name)
        if base is not None:
            own = field.validator
            validator = base.validator if own is None else own
            if own is not None and base.validator is not None:
                validator = attrs.validators.and_(base.validator, own)
            # a signal's factory is its own field's: the base's would make the base's signal
            metadata = {k: v for k, v in base.metadata.items() if k != _LAZY_SIGNAL}
            hooks = base.on_setattr if field.on_setattr is None else field.on_setattr
            if (
                field.on_setattr is None
                and callable(hooks)
                and hooks is not attrs.setters.frozen
                and base.converter is None
                and field.converter is not None
            ):
                # the base's hooks convert nothing: they would leave out the new converter
                hooks = attrs.setters.pipe(_take_value, hooks)
            field = field.evolve(  # noqa: PLW2901 (the field, replaced by its changed copy)
                validator=validator,
                converter=base.converter if field.converter is None else field.converter,
                repr=base.repr and field.repr,  # a password's text stays out
                on_setattr=hooks,
                metadata={**metadata, **field.metadata},
            )
            redeclared[field.name] = field
        else:
            kept.append(field)
    if not redeclared:
        return kept
    # `attrs` puts the redeclared fields after the inherited ones: each goes back after the
    # field that comes before it in its base, or first when none does
    before: set[str] = set()
    for name in bases:
        if name in redeclared:
            place = next((i + 1 for i in range(len(kept) - 1, -1, -1) if kept[i].name in before), 0)
            kept.insert(place, redeclared[name])
        before.add(name)
    return kept


def _fix_collections_on_set(_cls: type, fields: list[Any]) -> list[Any]:
    """Run `_fix_collections` first among the hooks of each field that has hooks of its own.

    Alone for `NO_OP`, which would leave it out: a list that `+=` set would be a plain one,
    changed in place by the next `+=`, which nothing would see.
    """
    fields = _lazy_signals_on_set(_cls, _inherit_redeclared(_cls, fields))
    fixed = []
    for field in fields:
        hooks = field.on_setattr
        if hooks is attrs.setters.NO_OP:
            field = field.evolve(on_setattr=_fix_collections)  # noqa: PLW2901 (the field, replaced by its changed copy)
        elif hooks is not None and hooks is not attrs.setters.frozen:
            field = field.evolve(on_setattr=_checking(_fix_collections, hooks))  # noqa: PLW2901 (the field, replaced by its changed copy)
        fixed.append(field)
    return fixed


#: how `attrs` finds a `ClassVar`, which it leaves out of the fields
_CLASS_VARS = ("typing.ClassVar", "t.ClassVar", "ClassVar", "typing_extensions.ClassVar")


def _typed_names(cls: type) -> set[str]:
    """Get the names that `cls` declares with a type, which `define_view` makes fields."""
    types = get_annotations(cls, format=Format.FORWARDREF)
    return {
        name for name, kind in types.items() if not str(kind).strip("'\"").startswith(_CLASS_VARS)
    }


def _undefined_names(cls: type) -> set[str]:
    """Get the fields that `cls` gives a value: without `define_view`, no view gets it.

    A name with a type alone, such as ``_cache: dict[str, int]``, only tells type checkers of it.
    """
    return {name for name in _typed_names(cls) if name in cls.__dict__}


def _refuse_ignored_defaults(cls: type) -> None:
    """Refuse a value that `cls`, or a class before the field's own, gives it without its type.

    `attrs` makes no field of it, so the base's default would hide it in each view, without a word.
    """
    fields = _base_fields(cls)
    typed = _typed_names(cls)
    made: set[str] = set()  # the fields of the classes already walked, whose values come first
    for owner in cls.__mro__:
        own = owner.__dict__.get("__attrs_attrs__", ())
        made.update(field.name for field in own if not field.inherited)
        # `define_view` keeps descriptors in a class that it made, also for the fields it inherits
        given = (owner.__dict__.keys() & fields.keys()) - typed - made
        for name in sorted(given.difference(field.name for field in own) if given else ()):
            kind: object = fields[name].type  # its text, under postponed annotations
            shown = kind if isinstance(kind, str) else inspect.formatannotation(kind)
            msg = (
                f"{owner.__name__}.{name} would be ignored: {name} is a field of the view."
                f" Give its default in {cls.__name__} with a type, as its base does:"
                f" '{name}: {shown}'"
            )
            raise TypeError(msg)


def _refuse_undefined(view: View, *_args: Any, **_kwargs: Any) -> None:
    """Stand for the `__init__` of a class that gives fields a value, until `define_view`'s."""
    msg = _undefined_message(type(view))
    raise TypeError(msg)


def _undefined_message(cls: type) -> str:
    names = ", ".join(sorted(_undefined_names(cls)))
    return (
        f"{cls.__name__} needs @define_view above its class: without it, {names} would be ignored"
    )


_ClassT = TypeVar("_ClassT", bound=type)


def _add_key(
    cls: type[Any],
    key: str,
    web: Optional[WebWidget],
    paths: dict[str, str],
    replaced_key: Optional[str],
) -> None:
    """Tell the registry what shows the views of `cls`, whose key was `replaced_key` before."""
    owner = f"{cls.__module__}.{cls.__qualname__}"
    if web is not None:
        fields = attrs.fields(cls)
        check_web_widget(
            cls,
            [f.name for f in fields if f.metadata.get(JS_TWO_WAY)],
            [f.name for f in fields if f.metadata.get(JS_EVENT)],
            {f.name for f in fields if _LAZY_SIGNAL in f.metadata},
        )
        add_web_widget(key, web, owner)
    for backend, path in paths.items():
        add_renderer_path(backend, key, path, owner)
    forget_given(key, owner, [*paths, *([] if web is None else ["web"])])
    shows_replaced = web is not None or len(paths) > 0 or cls._shows_replaced
    set_replaced_key(key, replaced_key if shows_replaced else None, owner)


def _renderer_paths(own: Mapping[str, Optional[str]], others: Mapping[str, str]) -> dict[str, str]:
    """Get the renderer classes that `define_view` is given, by backend's name.

    `own` has those of each backend of ComposeUI, None without one. Refuse one of them in `others`,
    and a name that ``--backend`` wouldn't take, which would show nothing without a word.
    """
    for backend, path in others.items():
        if backend in own:
            msg = f"others can't name ComposeUI's own backend {backend!r}: write {backend}={path!r}"
            raise TypeError(msg)
        if backend != backend.lower():
            msg = f"others names a backend as --backend does: {backend.lower()!r}, not {backend!r}"
            raise ValueError(msg)
    return {**{backend: path for backend, path in own.items() if path is not None}, **others}


def _set_lazy_signals(defined: type[AttrsInstance]) -> None:
    """Make each signal field of the class `defined` on its first read (`_LazySignal`)."""
    for f in attrs.fields(defined):
        factory = f.metadata.get(_LAZY_SIGNAL)
        inherited = getattr(defined, f.name, None)
        if factory is None and isinstance(inherited, _LazySignal):
            # the signal's descriptor, inherited, would take the field's values
            msg = f"{defined.__name__}.{f.name} replaces a signal with another kind of field"
            raise TypeError(msg)
        if factory is not None and not isinstance(defined.__dict__.get(f.name), _LazySignal):
            type.__setattr__(defined, f.name, _LazySignal(f.name, factory))


@overload
def define_view(cls: _ClassT) -> _ClassT: ...
@overload
def define_view(
    cls: None = None,
    *,
    renderer_key: Optional[str] = None,
    web: Union[WebWidget, str, None] = None,
    qt: Optional[str] = None,
    textual: Optional[str] = None,
    others: Optional[Mapping[str, str]] = None,
    **kwargs: Any,
) -> Callable[[_ClassT], _ClassT]: ...
@dataclass_transform(kw_only_default=True, field_specifiers=(attrs.field,))
def define_view(  # noqa: PLR0913 (keyword-only: what shows the view on each backend)
    cls: Union[_ClassT, None] = None,
    *,
    renderer_key: Optional[str] = None,
    web: Union[WebWidget, str, None] = None,
    qt: Optional[str] = None,
    textual: Optional[str] = None,
    others: Optional[Mapping[str, str]] = None,
    **kwargs: Any,
) -> Union[_ClassT, Callable[[_ClassT], _ClassT]]:
    """Define a view class: an `attrs` class whose field changes reach its renderer.

    Use it as ``@define_view``, or as ``@define_view(...)`` with keyword arguments for
    `attrs.define`. The fields are keyword-only. A field's ``converter`` runs each time that the
    field is set, then its validators. A value that a study, New or a reload gives back is not
    converted again. Hooks of the class (``on_setattr``) run after them, before the renderer hears
    the change; a subclass gives them again to keep them. A field with an ``on_setattr`` of its own
    runs only that. A field whose default makes a `Signal` makes it on its first read, and its
    `repr` leaves it out.

    A field that a subclass declares again keeps the validator, converter, hooks and metadata
    of its base's field. Those that it gives replace them, except a validator, which runs
    after the base's, and the metadata, which adds to the base's. The field keeps its
    base's place among the fields. Without its type, the new default raises a `TypeError`:
    `attrs` would ignore it. A subclass that gives its fields a default without `define_view`
    raises a `TypeError` when the app builds it.

    A plain field that an app adds to a view of ComposeUI holds the app's data: no widget shows
    it, and the reactive methods that read it run again when it changes.

    `renderer_key` names the renderer that shows the view, for a view that an app or a package
    adds, with its renderers (see `composeui.core.registry`) or with a script (`web`). The
    renderer must then show each field of the view that changes. A subclass without
    `renderer_key` can add fields for data. Give it the same `renderer_key` if the renderer must
    show its fields too.

    `web` names the script that draws the view on the web, in place of a web renderer (see
    `composeui.core.webwidget`). It needs a `renderer_key` with a dot, such as
    ``"acme_knob.knob"``, which also names the view's renderers on the other backends. A backend
    without one shows a subclass of another view, such as `SliderView`, as that view.

    `qt` and `textual` name the renderer class that shows the view on their backend, as a module
    and a class, such as ``"my_app.qt_widgets:QtAngle"``. The module is imported only when the app
    runs on that backend: as a Qt app starts, else once the view shows. `web` can name a web
    renderer class in the same way. `others` names those of the backends that packages add, by
    the name that ``--backend`` takes, such as ``{"tk": "my_app.tk_widgets:TkAngle"}``. A wrong
    name raises no error, as the backend may not be installed: the view then shows as on a backend
    that it names no class for, with a warning in the log. Each needs a `renderer_key` with a dot
    too, and comes before the renderers of a package.
    """
    script = None if isinstance(web, str) else web
    own = {"qt": qt, "textual": textual, "web": web if isinstance(web, str) else None}
    paths = _renderer_paths(own, {} if others is None else others)
    if renderer_key is None and (web is not None or paths):
        name = "web" if web is not None else next(iter(paths))
        msg = f"{name} needs a renderer_key too, such as 'acme_knob.knob'"
        raise TypeError(msg)

    def wrap(cls: _ClassT) -> _ClassT:
        replaced_key = None
        if renderer_key is not None:
            replaced_key = cast("type[View]", cls)._take_renderer_key(renderer_key)  # noqa: SLF001 (the views' own rule)
            if script is not None or paths:
                type.__setattr__(cls, "_replaced_key", replaced_key)
                type.__setattr__(cls, "_gives_script", script is not None)
        if not hasattr(cls, "_renderer_key"):  # a mixin: `View.__init_subclass__` checks a view
            _refuse_ignored_defaults(cls)
        if cls.__dict__.get("__init__") is _refuse_undefined:
            type.__delattr__(cls, "__init__")
        # with `auto_attribs`, attrs refuses an `attrs.field` without a type, which would
        # otherwise make it leave out the class's typed fields
        options = {"kw_only": True, "slots": False, "auto_attribs": True, **kwargs}
        own = options.pop("on_setattr", [])
        hooks = list(own) if isinstance(own, Sequence) else [own]
        defined = attrs.define(
            cls,
            on_setattr=[
                _checking(_take_value, attrs.setters.validate, *hooks),
                notify_renderer,
                _follow_use,
            ],
            field_transformer=_fix_collections_on_set,
            **options,
        )
        _set_lazy_signals(defined)
        if renderer_key is not None:
            _add_key(defined, renderer_key, script, paths, replaced_key)
        register_view_class(defined)
        return defined

    if cls is None:
        return wrap
    return wrap(cls)


_P = ParamSpec("_P")
_ViewT = TypeVar("_ViewT", bound="View")


def catching_context(
    func: Callable[_P, Iterator[None]],
) -> Callable[_P, AbstractContextManager[None, bool]]:
    """Make a context manager, as `contextlib.contextmanager`, that may catch the error.

    Its type says so: mypy then knows that the code after the `with` block can run.
    """
    return cast("Callable[_P, AbstractContextManager[None, bool]]", contextlib.contextmanager(func))


def child(cls: Callable[_P, _ViewT], /, *args: _P.args, **kwargs: _P.kwargs) -> _ViewT:
    """Get a view field's default: a `cls` view built with these arguments, one per view.

    E.g. ``add: ButtonView = child(ButtonView, text=T("Add"))``. The arguments are copied
    for each view built, so a list among them is never shared.
    """

    def build() -> _ViewT:
        return cls(*copy.deepcopy(args), **copy.deepcopy(kwargs))

    return attrs.Factory(build)


def field(
    view: Union[Callable[[], _ViewT], _ViewT],
    /,
    *,
    fill: Union[bool, Fill, None] = None,
    stretch: Optional[int] = None,
    omit: Optional[bool] = None,
) -> _ViewT:
    """Get a view field that builds a `view`, with its place in its parent and in a study.

    `view` is a view class: ``log: ConsoleView = field(ConsoleView, fill=True)``. To set fields of
    the view too, give `child`: ``field(child(ConsoleView, max_lines=500), fill=True)``.

    `fill` makes the view take the spare height of its column (`FILL`): True, or a `Fill` that
    also gives its least height. `stretch` is its share of a row's width (`STRETCH`). `omit`
    leaves the view out of a study (`OMIT`). In a subclass that declares the field again, an
    option left out keeps what the base's field says.
    """
    default: Any = view
    if not isinstance(default, attrs.Factory):  # type: ignore[arg-type]
        if not callable(default):  # a view already built would be shared by every parent
            msg = f"field() needs a view class or child(...), not a {type(view).__name__}"
            raise TypeError(msg)
        default = attrs.Factory(default)
    options = {FILL: fill, STRETCH: stretch, OMIT: omit}
    metadata = {key: value for key, value in options.items() if value is not None}
    made: _ViewT = attrs.field(default=default, metadata=metadata)
    return made


@define_view
class View:
    """The base of every view: a part of the UI that a renderer shows on a backend.

    Setting a field of a view pushes the change to its renderer. `is_visible` shows or hides
    the view, and `is_enabled` enables or disables it. `tooltip` explains the view while the
    pointer rests on it.
    """

    #: key of this view's renderer in the backend's ``RENDERERS`` mapping
    #: (see `composeui.core.registry`); concrete views set it
    _renderer_key: ClassVar[Optional[str]] = None
    #: whether a log leaves out what its signals carry, such as a password
    _hides_text: ClassVar[bool] = False
    #: the key of the view that this class's own script or renderers replace, if any; set by each
    #: class that gives one, and by no other
    _replaced_key: ClassVar[Optional[str]]
    #: whether this class gives the script that draws it on the web; set with `_replaced_key`
    _gives_script: ClassVar[bool]
    #: whether a class with a key and no script shows as the view that it subclasses too, on a
    #: backend without a renderer for its key
    _shows_replaced: ClassVar[bool] = False
    #: its share of a `HorizontalView`'s width when its field sets no `STRETCH`
    default_stretch: ClassVar[int] = 1
    #: whether its field may take a column's spare height (`FILL`)
    can_fill: ClassVar[bool] = False
    #: whether it shows in its parent's layout: a dialog shows apart, and a form holding
    #: it doesn't check its rows
    _is_laid_out: ClassVar[bool] = True

    #: its signals made so far, each after its field name; None until its first (`_LazySignal`)
    _signals: Optional[list[Any]] = attrs.field(
        default=None, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    # properties
    is_visible: bool = attrs.field(default=True)
    is_enabled: bool = attrs.field(default=True)
    #: what the view is for, shown while the pointer rests on it; nothing if empty
    tooltip: str = attrs.field(default="", metadata={UI_TEXT: True})
    # renderer
    renderer: Optional[Union[Renderer[Any, Any], RendererContainer[Any]]] = attrs.field(
        default=None
    )
    #: translates the view's text into its main view's language (see `MainView.set_language`)
    _tr: Translate = attrs.field(
        default=no_translation, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: the main view holding this view, set by the application; weak, as a view's parent
    _main_view: Optional[Callable[[], Optional[MainView]]] = attrs.field(
        default=None, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: the jobs of the main view holding this view, which run its tasks; weak, as `_main_view`
    _task_jobs: Optional[Callable[[], Optional[Jobs]]] = attrs.field(
        default=None, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: the tasks that `build_task` built, released with a list's row view removed
    _own_tasks: Optional[list[Task[Any, Any, Any]]] = attrs.field(
        default=None, init=False, repr=False, eq=False, metadata={OMIT: True}
    )

    #: the fields that a task sets as it runs (e.g. `Task.disables`), each with its value before the
    #: task took it, which stands for it in what the study's unsaved changes are compared with
    _task_fields: Optional[dict[str, bool]] = attrs.field(
        default=None, init=False, repr=False, eq=False, metadata={OMIT: True}
    )

    @override
    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        for base in cls.__mro__[1:]:
            if base.__dict__.get("__init__") is _refuse_undefined:
                raise TypeError(_undefined_message(base))
        _refuse_ignored_defaults(cls)
        if _undefined_names(cls) and "__init__" not in cls.__dict__:
            type.__setattr__(cls, "__init__", _refuse_undefined)

    def __attrs_post_init__(self) -> None:
        for f in view_fields(type(self)):
            value = getattr(self, f.name, None)
            if isinstance(value, (list, dict)) and not f.name.startswith("_"):
                # as `_fix_collections` sets it: the hooks don't run in `__init__`
                object.__setattr__(self, f.name, _fixed(value, f"{type(self).__name__}.{f.name}"))
        self.retranslate()

    def build_task(  # noqa: PLR0913 (the options of a task, each by its name)
        self,
        work: Callable[Concatenate[Job[R, ProgressT], P], R],
        *,
        debounce: float = 0.2,
        every: float | None = None,
        backoff: float = 2.0,
        max_wait: float | None = None,
        asks_before_close: bool = False,
        display_delay: DisplayDelay | None = None,
    ) -> Task[R, P, ProgressT]:
        """Build a reusable task for `work`, run by the jobs of this view's main view.

        Call it on the main thread, e.g. in `__attrs_post_init__`. The task can start once a
        main view holds this view: once the main view is built, or a list builds the row.
        `debounce` is the seconds `Task.start_latest` waits for a newer call. With `every`,
        the task repeats its runs, `every` seconds apart, with `backoff` and `max_wait` after
        failures (see `Task`). With `asks_before_close`, New, Open and Exit ask before they
        stop a run. On the web, `display_delay` says how soon and how often the page shows
        what a run changes.
        """
        _check_main_thread("View.build_task")
        jobs = None if self._task_jobs is None else self._task_jobs()
        task: Task[R, P, ProgressT] = Task(
            None,
            work,
            debounce=debounce,
            every=every,
            backoff=backoff,
            max_wait=max_wait,
            asks_before_close=asks_before_close,
            display_delay=display_delay,
        )
        if jobs is not None:
            jobs._adopt(task)  # noqa: SLF001 (shared task lifecycle)
        if self._own_tasks is None:
            self._own_tasks = []
        self._own_tasks.append(task)
        return task

    def _leave_to_task(self, name: Literal["is_enabled", "is_visible"]) -> None:
        """Leave the field `name` to a task from now on: what it sets is no unsaved change.

        A study then holds `is_enabled` as it was before the task: no run goes on once it's
        opened. It holds `is_visible` as shown, as it may hold the result that the view shows,
        such as a chart's series.
        """
        self._task_fields = {name: getattr(self, name), **(self._task_fields or {})}

    def tr(self, text: str) -> TranslatedText:
        """Translate `text`, as written in the code, into the main view's language.

        A view that keeps the translation, in a field or in a list or dict of one, shows it in
        the next language that `MainView.set_language` sets. Formatted text follows too.
        `text` can also be `TranslatedText`, formatted or joined: it is translated again.
        """
        if isinstance(text, TranslatedText):
            return text.translated(self._tr)
        return TranslatedText(self._tr(text), text)

    @catching_context
    def refusing(self, message: str) -> Iterator[None]:
        """Show the model's refusal of the block's change as an error above the page (`notify`).

        `message` shows the `RefusedError`'s message, translated (unless `tr` gave it), as
        ``{error}``, e.g. ``self.tr("Can't add a room: {error}")``. In a `cell_edited`
        callback, the edit is refused too: the cell keeps its old text.
        """
        try:
            yield
        except RefusedError as error:
            main_view = main_view_of(self)
            if main_view is None:  # not shown by an application: nowhere to show it
                raise
            main_view.notify(self._refusal(message, error), LogType.ERROR)
            if _editing_cell.get():
                raise EditRefusedError from error

    def _refusal(self, message: str, error: RefusedError) -> str:
        """Get `message` telling the user of `error`, its reason translated, as ``{error}``."""
        reason = error.args[0] if error.args else ""
        if not isinstance(reason, TranslatedText):
            reason = self.tr(str(reason))
        return message.format(error=reason)

    def retranslate(self) -> None:
        """Update text that `tr` alone doesn't follow, e.g. built from other text.

        Called once while the view is built, before the rest of `__attrs_post_init__`. Then
        `MainView.set_language` calls it on every view once their text is translated,
        children before their parent.
        """

    def _show_language(self) -> None:
        """Show again what the view reads in the language, but keeps in no field of its own.

        `MainView.set_language` calls it once the fields are translated, before `retranslate`.
        """

    def _check_again(self) -> None:
        """Run the view's check again: its message on show is in the previous language.

        `MainView.set_language` calls it after `retranslate`. A view with a check sets it.
        """

    def _change_use(self, *, is_usable: bool) -> None:
        """Follow this view or one around it, shown and enabled, or no longer (`_follow_use`)."""
        if not self._is_laid_out:
            return  # a dialog, which shows apart
        for view in self.children_views:
            if view.is_visible and view.is_enabled:  # else nothing changes for it
                view._change_use(is_usable=is_usable)  # noqa: SLF001 (View's own)

    def _end_typed(self) -> None:
        """Follow a change of the user's, which the view holds now (`Renderer.stop_refresh`)."""

    def _keep_model(self, model: Optional[Model]) -> None:
        """Keep `model` for the views that the view builds later (see `set_references`)."""

    def _may_fill(self) -> bool:
        """Tell whether the view may take a column's spare height (`FILL`): its `can_fill`.

        A view that can fill only in some layouts, such as a row, tells which.
        """
        return self.can_fill

    def _shows_view(self, _child: View) -> bool:
        """Tell whether `child`, one of its views, shows while the view does: yes by default.

        A view showing one of its views at a time, such as tabs, tells which one.
        """
        return True

    def _show_view(self, child: View) -> None:
        """Show `child`, one of its views, e.g. its tab: already shown by default."""

    def _start_again(self, new_view: View) -> None:
        """Set what no study holds, but New and Open start again, as `new_view` has it.

        `new_view` is the same view of a new study. E.g. a password.
        """

    def _session_content(self) -> object:
        """Get what the view shows that a session keeps beside its `SESSION` fields, as JSON.

        None for nothing. A view whose content no field holds, such as a console's text,
        gives it, and `_load_session_content` shows it again.
        """
        return None

    def _load_session_content(self, content: object) -> None:
        """Show again what `_session_content` gave; raise if it doesn't fit, e.g. ValueError.

        `load_session_data` leaves the view as it is then, as for a field's value that doesn't
        fit.
        """

    @property
    def children_views(self) -> list[View]:
        """Get the views in the fields of this view, in order."""
        children_views: list[View] = []
        for field_row_attr in view_fields(type(self)):
            view = getattr(self, field_row_attr.name)
            if isinstance(view, View):
                children_views.append(view)
        return children_views

    def render(self, renderer_type: RendererType) -> None:
        self._render_children(renderer_type)
        if self.renderer is None:
            self._create_renderer(renderer_type)
        if self.renderer is not None:
            self.renderer.render_view()

    def _create_renderer(self, renderer_type: RendererType) -> None:
        """Create the renderer of the view."""
        if self._renderer_key is None:
            raise NotImplementedError(self._create_renderer)
        self.renderer = create_renderer(renderer_type, self._renderer_key, self)

    def _drop_renderer(self) -> None:
        """Forget the view's renderer: `render` makes a new one, and its fields can change."""
        # not its renderer's to hear, as a field's change is
        object.__setattr__(self, "renderer", None)

    @classmethod
    def _take_renderer_key(cls, key: str) -> Optional[str]:
        """Have the renderer of `key` show the class's views; get the key it had, if any.

        A class that takes its key again replaces the view of another key above it.
        """
        replaced_key = cls._key_before("_renderer_key", key)
        type.__setattr__(cls, "_renderer_key", key)
        return replaced_key

    @classmethod
    def _key_before(cls, name: str, key: str) -> Optional[str]:
        """Get the key other than `key` that the nearest class holds in `name`, if any."""
        keys = (vars(base).get(name) for base in cls.__mro__)
        return next((held for held in keys if held is not None and held != key), None)

    @classmethod
    def _renderer_keys(cls) -> tuple[str, ...]:
        """Get the keys of the renderers that show the view: a backend needs each of them."""
        return () if cls._renderer_key is None else (cls._renderer_key,)

    def _render_children(self, renderer_type: RendererType) -> None:
        for child_view in self.children_views:
            child_view.render(renderer_type)


register_types(View, Signal)


def main_view_of(view: View) -> Optional[MainView]:
    """Get the main view that shows `view`, or None if no application shows it."""
    return None if view._main_view is None else view._main_view()  # noqa: SLF001 (set as the main view is built)


def write_view_text(view: View, path: Path, text: str, done: str) -> None:
    """Write `text` to the file `path`, in UTF-8, then show `done`, with the file's name.

    Outside a main view, a failure raises `OSError` instead of telling the user.
    """
    main_view = main_view_of(view)
    try:
        path.write_text(text, encoding="utf-8")
    except OSError as error:
        if main_view is None:
            raise
        failed = view.tr("Can't save to {name}: {error}.")
        main_view.notify(failed.format(name=path.name, error=error), LogType.ERROR)
        return
    if main_view is not None:
        main_view.status_bar.show_message(done.format(name=path.name))


def _follow_refusal(view: Any, attribute: attrs.Attribute[Any], value: Any) -> Any:
    """Check a value or a limit that code sets, at once; the last hook of its field.

    The user's own change is checked once the view holds it (`View._end_typed`).
    """
    name = attribute.name
    renderer = view.renderer
    is_typed = renderer is not None and renderer.is_updating_state()
    if getattr(view, name) == value:
        if name == "value" and not is_typed:
            view._drop_unread_text(value)  # noqa: SLF001 (the hook of its field)
        return value
    if is_typed:
        view._is_edited = True  # noqa: SLF001 (the hook of its field)
        return value
    # the view holds it for the check, which can run the app's callbacks
    set_value(view, name, value)
    if name == "value":  # shown in place of what the user typed
        view._is_edited, view._unread_parts = False, frozenset()  # noqa: SLF001 (the hook of its field)
    view._show_refusal(shows=True)  # noqa: SLF001 (the hook of its field)
    return value


def _tell_refusal(view: Any, attribute: attrs.Attribute[Any], message: str) -> str:
    """Have the field of a view outside a form show or hide its mark, also as the user types."""
    renderer = view.renderer
    is_shown = isinstance(renderer, Renderer) and renderer.has_attr(attribute.name)
    if is_shown and getattr(view, attribute.name) != message:
        renderer.refresh_attribute(attribute.name, message)
    return message


#: the hooks of a field that the check of a refused value reads
_CHECKED_FIELD: list[Callable[[Any, attrs.Attribute[Any], Any], Any]] = [
    attrs.setters.validate,
    notify_renderer,
    _follow_refusal,
]


@define_view
class RefusingInput:
    """What the fields that can refuse a value share: the reason, and when it shows.

    A value refused stays in the field, which shows as invalid. A form row shows the reason as its
    message; a field outside a form has none (`_RefusingRowView`). It shows once the user has
    finished the edit, or at once for a value or a limit that code sets, and goes as soon as the
    value is good. A renderer gives the user's text with `take_typed` or in the view's `text`,
    inside `taking_text`, and calls `finish_edit` as the edit ends.
    """

    #: the text that isn't a value
    _unread_text: ClassVar[str] = T("Not a valid value")

    #: why the field refuses what it holds, as shown: a form row's message, and the mark of a field
    #: outside a form; "" for a value that it takes
    _refused_text: str = attrs.field(
        default="",
        init=False,
        repr=False,
        eq=False,
        on_setattr=[_tell_refusal],
        metadata={OMIT: True},
    )
    #: the parts of the field whose text isn't a value: 0, or 1 for the end of a range
    _unread_parts: frozenset[int] = attrs.field(
        default=frozenset(), init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: the user's edit isn't finished
    _is_edited: bool = attrs.field(
        default=False, init=False, repr=False, eq=False, metadata={OMIT: True}
    )

    def _refused_as(self) -> str:
        """Get why the field refuses what it holds, a text to translate; "" if it doesn't."""
        return self._unread_text if self._unread_parts else ""

    def _limit_texts(self) -> dict[str, str]:
        """Get the texts of the limits, for the message."""
        return {"minimum": "", "maximum": ""}

    def _find_refusal(self) -> str:
        """Get the message of what the field holds now, "" for a value that it takes."""
        reason = self._refused_as()
        if reason == "":
            return ""
        return self._refusal_text(reason).format(**self._limit_texts())

    def _refusal_text(self, reason: str) -> str:
        """Get the text of the message that says `reason`, before the limits are written in it."""
        return cast("View", self).tr(reason)

    def _show_refusal(self, *, shows: bool) -> None:
        """Show the message of what the field holds now, or none for a value that it takes.

        Without `shows`, only change or hide the message on show: the user is typing.
        """
        if shows or self._refused_text != "":
            refusal = self._find_refusal()
            if refusal != self._refused_text or not self._is_on_show(refusal):
                self._put_refusal(refusal)

    def _is_on_show(self, _refusal: str) -> bool:
        """Tell whether the message kept is still the one shown."""
        return True

    def _put_refusal(self, refusal: str) -> None:
        self._refused_text = refusal

    def _drop_unread_text(self, value: Any) -> None:
        """Show `value`, the view's own, in place of a text that the user left and isn't a value.

        Not while they type: a callback of the text can set the same value again.
        """
        if self._unread_parts and not self._is_edited:
            self._unread_parts = frozenset()
            renderer = cast("View", self).renderer
            if renderer is not None:
                renderer.refresh_attribute("value", value)
            self._show_refusal(shows=False)

    def _reset_refusal(self, *, shows: bool) -> None:
        """Forget what the user typed: the study was replaced. Check its value if `shows`."""
        self._is_edited = False
        if self._unread_parts:
            self._drop_unread_text(getattr(self, "value"))  # noqa: B009 (a text that isn't a value)
        if shows:
            self._show_refusal(shows=True)
        elif self._refused_text != "":
            self._put_refusal("")

    def _end_typed(self) -> None:
        self._show_refusal(shows=False)


@define_view
class _LimitedInput(RefusingInput):
    """What the fields with a `minimum` and a `maximum` share: they refuse a value outside."""

    _under_text: ClassVar[str] = T("At least {minimum}")
    _over_text: ClassVar[str] = T("At most {maximum}")

    def _checked_values(self) -> tuple[Any, ...]:
        """Get the values to compare with the limits: one, or a range's two ends."""
        return (getattr(self, "value"),)  # noqa: B009 (the field of each subclass)

    def _limits(self) -> tuple[Any, Any]:
        return getattr(self, "minimum"), getattr(self, "maximum")  # noqa: B009 (as above)

    @override
    def _refused_as(self) -> str:
        reason = super()._refused_as()
        if reason != "":
            return reason
        minimum, maximum = self._limits()
        values = [value for value in self._checked_values() if value is not None]
        if minimum is not None and any(value < minimum for value in values):
            return self._under_text
        if maximum is not None and any(value > maximum for value in values):
            return self._over_text
        return ""

    def _limit_text(self, limit: Any) -> str:
        """Show a limit in the message: a whole number of a decimal field without its ".0"."""
        text = str(limit)
        return text.removesuffix(".0")

    @override
    def _limit_texts(self) -> dict[str, str]:
        minimum, maximum = self._limits()
        return {
            "minimum": "" if minimum is None else self._limit_text(minimum),
            "maximum": "" if maximum is None else self._limit_text(maximum),
        }


def take_typed(view: Any, value: Any, *, is_unread: bool = False, part: int = 0) -> None:
    """Give `view` the `value` of the text that the user typed, inside `Renderer.taking_text`.

    With `is_unread`, the text isn't a value, and `value` is None. `part` is the end of a range.
    """
    parts: frozenset[int] = view._unread_parts  # noqa: SLF001 (what its renderer tells it)
    view._unread_parts = parts | {part} if is_unread else parts - {part}  # noqa: SLF001 (same)
    view._is_edited = True  # noqa: SLF001 (same)
    view.value = value


def is_unread(view: Any, part: int = 0) -> bool:
    """Tell whether the `part` of the field of `view` holds a text that isn't a value."""
    return part in view._unread_parts  # noqa: SLF001 (what its renderer told it)


def is_edited(view: object) -> bool:
    """Tell whether the user is typing in the field of `view`, a view that can refuse a value."""
    return isinstance(view, RefusingInput) and view._is_edited  # noqa: SLF001 (of this module)


def is_refusing(view: object) -> bool:
    """Tell whether the field of `view` shows that it refuses what it holds."""
    return isinstance(view, RefusingInput) and view._refused_text != ""  # noqa: SLF001 (of this module)


def finish_edit(view: ViewLike) -> None:
    """Check what the field of `view` holds: the user has finished the edit.

    A text that the view refused (`Renderer.taking_text`) goes, for the view's value.
    """
    renderer = cast("View", view).renderer
    is_given_back = renderer is not None and renderer._end_text()  # noqa: SLF001 (its hook for this)
    if isinstance(view, RefusingInput):
        if is_given_back:
            view._unread_parts = frozenset()  # noqa: SLF001 (of this module)
        view._is_edited = False  # noqa: SLF001 (of this module)
        view._show_refusal(shows=True)  # noqa: SLF001 (same)


def abandon_edit(view: object) -> None:
    """End the edit of the field of `view`, if any, without the text half typed: it is lost.

    It runs none of the app's code, as a page that loads must not: a value out of the limits shows
    its message at the form's next check. A text whose message shows stays, with it.
    """
    if isinstance(view, RefusingInput) and view._is_edited:  # noqa: SLF001 (of this module)
        view._is_edited = False  # noqa: SLF001 (same)
        if view._refused_text == "":  # noqa: SLF001 (same)
            view._unread_parts = frozenset()  # noqa: SLF001 (same)


def reset_refusals(root: View, *, shows: bool) -> None:
    """Check again the fields under `root`, whose study was replaced (`_reset_refusal`)."""
    views = deque([root])
    while len(views) > 0:
        view = views.popleft()
        views.extend(view.children_views)
        field: object = view  # mypy finds no view that is also this mixin
        if isinstance(field, RefusingInput):
            field._reset_refusal(shows=shows)  # noqa: SLF001 (of this module)
        renderer = view.renderer
        if renderer is not None:
            renderer.drop_text()


def _unstructure_date(value: datetime.date) -> str:
    return value.isoformat()


def _structure_date(value: Any, _type: type) -> datetime.date:
    return datetime.date.fromisoformat(str(value))


#: a UTC offset of less than a second, which `fromisoformat` reads as UTC on older Pythons
_OFFSET_UNDER_A_SECOND = re.compile(r"([+-])00:00:00\.(\d{6})$")


def _structure_datetime(value: Any, _type: type) -> datetime.datetime:
    if isinstance(value, datetime.datetime):
        return value
    text = str(value)
    parsed = datetime.datetime.fromisoformat(text)
    offset = _OFFSET_UNDER_A_SECOND.search(text)
    if offset is None:
        return parsed
    microseconds = int(offset[1] + offset[2])
    return parsed.replace(tzinfo=datetime.timezone(datetime.timedelta(microseconds=microseconds)))


def _unstructure_decimal(value: decimal.Decimal) -> str:
    # its exact text: JSON has no decimals, and a float would round it
    return str(value)


def _structure_decimal(value: Any, _type: type) -> decimal.Decimal:
    try:
        return decimal.Decimal(str(value))
    except decimal.InvalidOperation as error:  # an `ArithmeticError`: a bad state's error
        msg = f"{value!r} isn't a decimal number"
        raise ValueError(msg) from error


def _structure_numpy_number(value: Any, tp: Any) -> Any:
    number = plain_number(value)
    plain = value if number is None else number
    if not isinstance(plain, (int, float)):
        msg = f"{value!r} isn't a number"
        raise TypeError(msg)
    # a type of several sizes, such as `np.integer`, makes no number
    return plain if tp.__name__ in _NUMPY_NUMBER_FAMILIES else tp(plain)


_NUMPY_NUMBER_FAMILIES = ("integer", "signedinteger", "unsignedinteger", "floating")


def _unstructure_array(value: Any) -> Any:
    """Copy an array of numbers, which the app can change while the autosave writes it."""
    if is_number_array(value):
        return value.copy()
    # of texts or of Python's objects; the JSON refuses the others, e.g. dates
    return value.tolist() if value.dtype.kind in ("U", "O") else value


def _is_array_field(tp: Any) -> bool:
    origin = get_origin(tp)
    return is_array_type(tp if origin is None else origin)


def _structure_array(value: Any, tp: Any) -> Any:
    import numpy as np  # noqa: PLC0415 (slow to load, and loaded already: the field's type is its)

    if not isinstance(value, (list, np.ndarray)):
        msg = f"{value!r} isn't an array"
        raise TypeError(msg)
    # `np.ndarray[Any, np.dtype[np.float32]]`, which is `NDArray[np.float32]`
    of = get_args(get_args(tp)[1]) if len(get_args(tp)) > 1 else ()
    is_sized = len(of) > 0 and isinstance(of[0], type) and issubclass(of[0], np.generic)
    is_sized = is_sized and of[0].__name__ not in (*_NUMPY_NUMBER_FAMILIES, "generic", "number")
    return np.array(value, dtype=of[0] if is_sized else None)


def _is_plain_list(tp: Any) -> bool:
    return get_origin(tp) is list and get_args(tp)[0] in _PLAIN_TYPES


def _plain_list_hook(tp: Any, converter: cattrs.BaseConverter) -> Callable[[Any, Any], Any]:
    """Read a list whose items are of its type already, as JSON gives them, at once.

    A million numbers, read twice as a study opens, took 300 ms each time item by item.
    """
    read_each = list_structure_factory(tp, converter)
    item_type = {get_args(tp)[0]}

    def read(value: Any, _tp: Any) -> Any:
        if type(value) is list and item_type.issuperset(map(type, value)):
            return value.copy()
        return read_each(value, tp)

    return read


# before the hooks by type: cattrs asks the last one registered first
CONVERTER.register_structure_hook_factory(_is_plain_list, _plain_list_hook)
CONVERTER.register_structure_hook_func(is_numpy_number_type, _structure_numpy_number)
CONVERTER.register_unstructure_hook_func(is_array_type, _unstructure_array)
CONVERTER.register_structure_hook_func(_is_array_field, _structure_array)
# registered with their type: cattrs can't read a postponed annotation on 3.9
CONVERTER.register_unstructure_hook(datetime.date, _unstructure_date)
CONVERTER.register_structure_hook(datetime.date, _structure_date)
CONVERTER.register_structure_hook(datetime.datetime, _structure_datetime)
CONVERTER.register_unstructure_hook(decimal.Decimal, _unstructure_decimal)
CONVERTER.register_structure_hook(decimal.Decimal, _structure_decimal)


def _check_height(view: View, attribute: attrs.Attribute[Any], height: Optional[int]) -> None:
    if height is not None and height <= 0:
        msg = f"Cannot set {type(view).__name__}.{attribute.name} to {height}: it must be positive."
        raise ValueError(msg)


def _check_minimum_height(_fill: Fill, _attribute: attrs.Attribute[int], value: int) -> None:
    if value <= 0:
        msg = f"Cannot fill with a minimum height of {value}: it must be positive."
        raise ValueError(msg)


@attrs.frozen(kw_only=True)
class Fill:
    """How a view takes the spare height of its column: at least `minimum_height` pixels.

    It is the `fill` of a view's `field`: ``field(ConsoleView, fill=Fill(minimum_height=600))``.
    In a shorter window, the view keeps this height and what holds it scrolls. With
    ``fill=True``, the view keeps the backend's own least height.
    """

    #: the least height of the whole view, e.g. a console with its search bar, in pixels: a
    #: terminal shows a row for 16 of them
    minimum_height: int = attrs.field(validator=_check_minimum_height)


class FilledView(NamedTuple):
    """A view that takes the spare height of its column or row (`FILL`)."""

    view: View
    #: its least height in pixels (`Fill`), None for the backend's own
    minimum_height: Optional[int]


def may_fill(view: View) -> bool:
    """Tell whether `view` may take a column's spare height (`FILL`)."""
    return view._may_fill()  # noqa: SLF001 (View's hook for this)


def _filled_fields(view: View) -> list[tuple[str, FilledView]]:
    """Get the fields of `view` that take its spare height (`FILL`), named, with their views.

    Raise a TypeError for a view that can't fill, or for a metadata that is no `Fill`.
    """
    filled: list[tuple[str, FilledView]] = []
    for f in view_fields(type(view)):
        fill = f.metadata.get(FILL, False)
        if fill is False:
            continue
        name = f"{type(view).__name__}.{f.name}"
        if fill is not True and not isinstance(fill, Fill):
            msg = f"{name} can't fill with {fill!r} (FILL): give True or a Fill"
            raise TypeError(msg)
        child_view = getattr(view, f.name)
        if not isinstance(child_view, View) or not may_fill(child_view):
            msg = f"{name} can't take the spare height (FILL): its view can't fill"
            raise TypeError(msg)
        minimum_height = fill.minimum_height if isinstance(fill, Fill) else None
        filled.append((name, FilledView(child_view, minimum_height)))
    return filled


def filled_views(row: View) -> list[FilledView]:
    """Get the views of `row`'s fields that take the row's height (`FILL`), in order.

    Raise a TypeError for a view that can't fill.
    """
    return [filled for _, filled in _filled_fields(row)]


def filled_view(column: View) -> Optional[FilledView]:
    """Get the view of `column`'s fields that takes the column's spare height (`FILL`).

    None when no field asks for it. Raise a TypeError for a view that can't fill, or for a
    second one: a column has a single height to spare.
    """
    filled = _filled_fields(column)
    if len(filled) > 1:
        msg = f"{filled[1][0]} can't take the spare height (FILL): another field of the column does"
        raise TypeError(msg)
    return filled[0][1] if filled else None


@define_view
class EnlargeMixin:
    """The fields of a view that the user can enlarge to the whole window, e.g. a chart.

    With `can_enlarge`, a button of the view enlarges it (the `f` key on Textual), and the
    same button or Escape puts it back in its place. The other views don't move meanwhile.
    Only the view changes size: it keeps its zoom, camera or selection.
    """

    #: whether the view shows the button that enlarges it
    can_enlarge: bool = attrs.field(default=False, metadata={OMIT: True})
    #: the button's text while the view is in its place
    enlarge_text: str = attrs.field(default=T("Enlarge"), metadata={UI_TEXT: True})
    #: the button's text while the view is enlarged
    restore_text: str = attrs.field(default=T("Restore"), metadata={UI_TEXT: True})


_COLOR_PATTERN = re.compile(r"#[0-9a-fA-F]{6}")


class EditRefusedError(Exception):
    """Raised by a `cell_edited` callback to refuse the edit: the cell keeps its old text."""


#: whether a `cell_edited` callback is running, for `View.refusing` to refuse its edit
_editing_cell: contextvars.ContextVar[bool] = contextvars.ContextVar("_editing_cell", default=False)

#: while a study loads (`MainView.load_state_data`): the saved values that it leaves out,
#: as messages for the log with their arguments, formatted only once logged. None outside a
#: load
_left_out: contextvars.ContextVar[Optional[list[tuple[str, tuple[object, ...]]]]] = (
    contextvars.ContextVar("composeui_left_out", default=None)
)


def leave_out(message: str, *args: object) -> None:
    """Tell of a saved value that the view no longer takes, `message` formatted with `args`.

    A study's load counts it and logs it once the load is over; elsewhere, it goes to the
    log at once.
    """
    left_out = _left_out.get()
    if left_out is None:
        LOGGER.warning(message, *args)
    else:
        left_out.append((message, args))


def _check_value_format(view: View, _attribute: attrs.Attribute[Any], value_format: str) -> None:
    if value_format == "":
        return
    try:
        value_format.format(1.5)
    # e.g. "{:d}", "{0} {1}", "{x}", "{0[0]}", "{0.foo}"
    except (ValueError, IndexError, KeyError, TypeError, AttributeError) as error:
        msg = (
            f"Cannot write the values of {type(view).__name__} with {value_format!r}: give a"
            " format of one number, such as '{:.2f}'."
        )
        raise ValueError(msg) from error
