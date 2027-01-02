"""The main view, and the state of its views: what a study saves and loads."""

from __future__ import annotations

import contextlib
import contextvars
import datetime
import functools
import inspect
import itertools
import mimetypes
import re
import subprocess
import threading
import types
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path, PurePosixPath
from typing import (
    TYPE_CHECKING,
    Any,
    ClassVar,
    Literal,
    NamedTuple,
    Optional,
    Union,
    cast,
    get_args,
    get_origin,
)

import attrs
import cattrs
from cattrs.fns import identity
from cattrs.gen import make_dict_unstructure_fn
from cattrs.gen import override as attribute_override
from typing_extensions import override

from composeui.core._files import go_on, partial_path
from composeui.core._filework import FileWork
from composeui.core._json import (
    UnsavableStateError,
    as_read,
    digest_json,
    is_number_array,
    is_numpy_number_type,
    read_json,
    write_json,
)
from composeui.core._views import base
from composeui.core._views.actions import FileMenu, LanguageMenu, ThemeMenu
from composeui.core._views.address import ViewsAddress
from composeui.core._views.backendlooks import QtWindow, WebPage, check_looks
from composeui.core._views.base import (
    _BAD_STATE_ERRORS,
    _OMITTED_TYPES,
    _PLAIN_TYPES,
    CONVERTER,
    OMIT,
    SESSION,
    UI_TEXT,
    LogType,
    View,
    _attach_jobs,
    _left_out,
    _retranslate,
    define_view,
    reset_refusals,
    restore_field,
    view_fields,
)
from composeui.core._views.charts import ChartView
from composeui.core._views.choices import ChoicesMixin
from composeui.core._views.content import (
    NotificationBar,
    NotificationPermission,
    StatusBar,
    StatusZones,
)
from composeui.core._views.controls import CheckBoxMixin, LimitedSlider
from composeui.core._views.dialogs import (
    DialogView,
    DiscardChangesDialogView,
    ProgressDialogView,
    ReplaceFileDialogView,
    RestoreWorkDialogView,
    StopRunDialogView,
)
from composeui.core._views.files import (
    DownloadedFile,
    SavePathInputMixin,
    StreamContent,
    _publish,
    is_within_roots,
)
from composeui.core._views.forms import _RefusingRowView
from composeui.core._views.graphics import MapView
from composeui.core._views.navigation import PageNavigation, Router, SidebarView
from composeui.core._views.tables import RecordTableView, SourceTableView, TableMixin
from composeui.core.autosave import Autosave
from composeui.core.client import (
    User,
    building_for_browser,
    check_url,
    current_browser_id,
    current_client,
    current_time_zone,
    current_user,
    launch,
)
from composeui.core.jobs import Job, Jobs, Task, _check_main_thread
from composeui.core.model import DATABASE_VERSION_MESSAGE, InvalidStateError, Model
from composeui.core.reactivity import (
    batch,
    watch_writes,
)
from composeui.core.renderer import MainRenderer
from composeui.core.signal import SignalNoArgs
from composeui.core.translation import (
    CATALOGS_DIR,
    T,
    join_text,
    translator,
)

if TYPE_CHECKING:
    import argparse
    from collections.abc import Generator, Iterable, Iterator

    from attrs import AttrsInstance

    from composeui.core.client import ClientCapabilities
    from composeui.core.registry import RendererType


#: the version of how a study file holds the views' state, written in it as
#: ``{"composeui": {"format": ...}, "app": {"version": ...}, "views": ...}``. A file
#: without them is from before, and holds the views' state alone.
STATE_FORMAT = 1
#: `MainView._saved_study` of a study changed whatever it holds: no study has its mark
_UNSAVED_STUDY = ("", -1)
#: the mark of a study with a field that holds a value that no file can: no saved study has it
_UNSAVABLE_STUDY = ("", -2)
#: the text of the web's Log out entry (`MainView.on_log_out`), which the renderer shows
LOG_OUT_TEXT = T("Log out")


def _is_version(value: Any) -> bool:
    """Tell whether a study file's version is one: a positive integer, not a bool."""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 1


def _is_omitted_type(tp: Any) -> bool:
    """Check whether a (possibly generic/Optional/Union) type is or wraps an omitted type."""
    origin = get_origin(tp)
    if origin is Union:
        return any(_is_omitted_type(arg) for arg in get_args(tp))
    cls = origin if origin is not None else tp
    # a dialog is what the app asks the user, the language and the theme how it shows, the
    # status bar's zones what it does now: not study data
    if not isinstance(cls, type):
        return False
    if issubclass(cls, DialogView):
        return not _saves_content(cls)
    return issubclass(cls, (*_OMITTED_TYPES, LanguageMenu, ThemeMenu, StatusZones))


def _is_view_type(tp: Any) -> bool:
    """Check whether a (possibly generic or Optional) type is a view's."""
    origin = get_origin(tp)
    if origin in {Union, getattr(types, "UnionType", Union)}:  # also `View | None`
        return any(_is_view_type(arg) for arg in get_args(tp))
    cls = origin if origin is not None else tp
    return isinstance(cls, type) and issubclass(cls, View)


def _saves_content(cls: type[DialogView]) -> bool:
    """Check whether a study saves what the dialog shows, as a `ColorScaleDialog`'s choices."""
    return cls._saves_content


def _is_omitted_field(cls: type, f: attrs.Attribute[Any]) -> bool:
    """Check whether `f` of `cls` should skip (de)serialization: by type, or by `OMIT` tag."""
    if issubclass(cls, DialogView) and f.name != "content":
        return True  # whether it shows, its text: what the app asks
    return _is_omitted_type(f.type) or bool(f.metadata.get(OMIT, False))


def _is_state_field(cls: type, f: attrs.Attribute[Any]) -> bool:
    """Check whether `f` of `cls` is study data, which state files save and load."""
    return not _is_omitted_field(cls, f) and not f.metadata.get(UI_TEXT, False)


#: the names of each view class's study fields (`_state_names`)
_STATE_NAMES: dict[type, frozenset[str]] = {}


def _state_names(cls: type) -> frozenset[str]:
    """Get the names of the fields of the view class `cls` that are study data.

    A field whose type can't be read is one of them: the view is in no study, which couldn't
    be saved, so the app's own code may set it all the same.
    """
    names = _STATE_NAMES.get(cls)
    if names is None:
        view_cls = cast("type[AttrsInstance]", cls)
        with contextlib.suppress(Exception):
            attrs.resolve_types(view_cls)
        names = frozenset(f.name for f in attrs.fields(view_cls) if _is_state_field(view_cls, f))
        _STATE_NAMES[cls] = names
    return names


#: the hooks made during one generation of a view's hook, by class (`_unstructure_hook_of`)
_HOOKS_IN_GENERATION = threading.local()


@CONVERTER.register_unstructure_hook_factory(attrs.has)
def _omit_renderer_and_signals(
    cls: type[AttrsInstance],
) -> Callable[[Any], dict[str, Any]]:
    """Make the hook that unstructures the views of `cls`, sharing a class's hook in its tree.

    cattrs looks up the hook of each field without its cache, so it makes a class's hook again
    for each field of that class: 1,250 hooks rather than 36 for 20 pages of 10 rows. In one
    generation the converter's hooks don't change, so each class's hook is the same. The cache
    of the hook made at the top stays cattrs' own, which a hook registered later empties.
    """
    hooks: dict[Any, Callable[[Any], dict[str, Any]]] | None = getattr(
        _HOOKS_IN_GENERATION, "hooks", None
    )
    if hooks is not None:
        hook = hooks.get(cls)
        if hook is None:
            hook = hooks[cls] = _unstructure_hook_of(cls)
        return hook
    _HOOKS_IN_GENERATION.hooks = {}
    try:
        return _unstructure_hook_of(cls)
    finally:
        del _HOOKS_IN_GENERATION.hooks


def _undo_tasks(view: View, data: dict[str, Any]) -> None:
    """Set in `data`, the study data of `view`, the fields that a task owns to those before it.

    Not left out: a view given to a task during the study, such as a `DownloadView` at its
    first click, would else change the study.
    """
    if view._task_fields is None:  # noqa: SLF001 (what a study holds of a view)
        return
    is_digesting = _IS_DIGESTING.get()
    data.update(
        (name, value)
        for name, value in view._task_fields.items()  # noqa: SLF001 (same)
        # saved as it is: the study may hold the result that the view shows
        if is_digesting or name != "is_visible"
    )


def _unstructure_hook_of(cls: type[AttrsInstance]) -> Callable[[Any], dict[str, Any]]:
    """Make the hook that unstructures the views of `cls`: their study data only."""
    # a generic view's class, e.g. a field's `RecordTableView[Room]`
    view_cls = get_origin(cls) or cls
    attrs.resolve_types(view_cls)
    # cattrs leaves out a view that the class makes itself, unless told not to
    overrides = {
        str(f.name): attribute_override(omit=not _is_state_field(view_cls, f))
        for f in attrs.fields(view_cls)
        if not _is_state_field(view_cls, f) or (not f.init and _is_view_type(f.type))
    }
    _warn_of_unsavable_fields(view_cls)
    unstructure_fields = make_dict_unstructure_fn(
        cls,
        CONVERTER,
        # every field, even one equal to its attrs default: views set their starting
        # state in `__attrs_post_init__`, so a default value left out of the file would
        # load back as that starting state instead (e.g. a validator message, or a
        # group hidden until an option shows it)
        _cattrs_omit_if_default=False,
        _cattrs_use_linecache=True,
        _cattrs_use_alias="from_converter",
        _cattrs_include_init_false=False,
        **overrides,
    )
    if not issubclass(view_cls, View):
        return unstructure_fields

    def unstructure(obj: AttrsInstance) -> dict[str, Any]:
        data = unstructure_fields(obj)
        _undo_tasks(cast("View", obj), data)
        row: object = obj  # mypy finds no attrs class that is also this view
        if isinstance(row, _RefusingRowView) and row._shows_refusal:  # noqa: SLF001 (what a study holds of a view)
            # no study data: the check shows it again, from the value
            data["log_message"] = ""
        return data

    if issubclass(view_cls, RecordTableView):

        def unstructure_record_table(obj: RecordTableView[Any]) -> dict[str, Any]:
            data = unstructure(cast("AttrsInstance", obj))
            # the records by their own type, which the field's `RecordT` doesn't name;
            # the rows only show them, and the columns, the app's, set what's editable
            data["records"] = CONVERTER.unstructure(obj.records)
            for name in ("rows", "editable_columns", "sortable_columns", "filterable_columns"):
                del data[name]
            return data

        return unstructure_record_table
    if not issubclass(view_cls, ChoicesMixin):
        return unstructure

    def unstructure_choices(obj: ChoicesMixin[Any]) -> dict[str, Any]:
        data = unstructure(cast("AttrsInstance", obj))
        data[obj.choice_field] = obj.saved_choice()
        return data

    return unstructure_choices


#: the warnings that `_warn_once` logged
_WARNED: set[str] = set()


def _warn_once(message: str) -> None:
    """Warn the app's developer: once, not for each session of the web."""
    if message not in _WARNED:
        _WARNED.add(message)
        base.LOGGER.warning(message)


def _unsavable_type(tp: Any) -> Optional[type]:
    """Find in the type of a field a class whose objects a study can't hold; None without one.

    A type that says nothing of what the field holds, such as `Any` or a base class with
    abstract methods, has none.
    """
    origin = get_origin(tp)
    if origin is Callable or origin is type:
        return cast("type", origin)
    if origin is not None:
        if attrs.has(origin):  # a view's or a record's own hook reads its fields
            return None
        # e.g. an array's: of numbers, or of dates
        found = (_unsavable_type(arg) for arg in (origin, *get_args(tp)))
        return next((each for each in found if each is not None), None)
    is_plain = (
        not isinstance(tp, type)
        or tp is object
        # a `NamedTuple` or a `TypedDict` too
        or issubclass(tp, (str, int, float, type(None), tuple, list, dict))
        or attrs.has(tp)
        or inspect.isabstract(tp)
        or getattr(tp, "_is_protocol", False)
        or is_numpy_number_type(tp)
        or (tp.__module__ == "numpy" and tp.__name__ == "dtype")
    )
    if is_plain or CONVERTER.get_unstructure_hook(tp) is not identity:
        return None
    return cast("type", tp)


def _warn_of_unsavable_fields(view_cls: type[AttrsInstance]) -> None:
    """Warn of each study field of `view_cls` whose type names what a study can't hold."""
    for f in attrs.fields(view_cls):
        held = _unsavable_type(f.type) if _is_state_field(view_cls, f) else None
        if held is not None:
            _warn_once(
                f"{view_cls.__name__}.{f.name} can hold a {held.__name__}, which a study can't:"
                " Save then fails. Give the field another type, or tag it with `OMIT`."
            )


def _unsavable_field(view: View) -> Optional[str]:
    """Find the field under `view` whose value can't be unstructured; None if each one can."""
    for field in attrs.fields(cast("type[AttrsInstance]", type(view))):
        if not _is_state_field(type(view), field):
            continue
        value = getattr(view, field.name)
        if isinstance(value, View):
            inner = _unsavable_field(value)
            if inner is not None:
                return f"{field.name}.{inner}"
        try:
            # a view whole too: the field's type can say more than its class, such as the type of
            # a table's records
            CONVERTER.unstructure(value, unstructure_as=field.type)
        except Exception:  # noqa: BLE001 (the study's own failure is the one told)
            return str(field.name)
    return None


def _reason(error: Exception, path: str) -> str:
    """Tell the app's developer, in a line, why the field at `path` refuses what a study holds."""
    texts = (
        cattrs.transform_error(error, path=path)
        if isinstance(error, cattrs.BaseValidationError)
        else [str(error)]
    )
    # a message can repeat the whole value, which anyone may have written in the file
    line = " ".join(texts[0].split())
    return line if len(line) <= _REASON_LENGTH else f"{line[:_REASON_LENGTH]}…"


_REASON_LENGTH = 300


class _RefusedFieldError(ValueError):
    """The error of a field that can't take what a study holds: its message names the field."""

    def __init__(self, path: str, error: Exception) -> None:
        super().__init__(f"{path} can't be opened: {_reason(error, path)}")


@contextlib.contextmanager
def _naming_field(path: str) -> Generator[None]:
    """Name the field at `path` in the error of a value that it can't take."""
    try:
        yield
    except _BAD_STATE_ERRORS as error:
        raise _RefusedFieldError(path, error) from error


def _loads_by_type(view: View, field: attrs.Attribute[Any], names: frozenset[str]) -> bool:
    """Tell whether Open sets `field` of `view` from the study, by its type.

    `names` are the view's study fields. A choice and a table's records load in their own way
    (`_apply_first`).
    """
    return (
        field.name in names
        and field.on_setattr is not attrs.setters.frozen
        and not (isinstance(view, ChoicesMixin) and field.name in ("values", view.choice_field))
        and not (field.name in _RECORD_TABLE_SETUP and isinstance(view, RecordTableView))
    )


class _SavedValue(NamedTuple):
    """A value of a study, with the type by which Open reads it; it holds no view."""

    path: str
    value: Any
    type: Any


def _check_opens(values: Iterable[_SavedValue], check: Callable[[], None] = go_on) -> None:
    """Raise `UnsavableStateError` for the first of `values` that Open refuses.

    Each value is read by its field's type, as Open does. It builds no new study, unlike
    `MainView.check_state_data`: that takes 0.8 s for the gallery, at each autosave. So it
    refuses only what Open refuses too, but Open may refuse more. It reads no view. `check` is
    called before each value: what it raises stops the work.
    """
    for path, value, tp in values:
        check()
        if not _reads_back(value, tp):
            _check_reads(path, value, functools.partial(CONVERTER.structure, cl=tp))


def _saved_values(view: View, data: Any) -> list[_SavedValue]:
    """Get the values of `data`, the state of `view`, that Open reads by their field's type."""
    saved: list[_SavedValue] = []
    states: deque[tuple[str, View, Any]] = deque([("", view, data)])
    while len(states) > 0:
        prefix, current, values = states.popleft()
        if not isinstance(values, dict):  # the app's own `state_data`
            continue
        if isinstance(current, RecordTableView) and "records" in values:
            path, records = f"{prefix}records", values["records"]
            if type(current).structure_records is RecordTableView.structure_records:
                records_type = cast("Any", list)[current.record_type]
                saved.append(_SavedValue(path, records, records_type))
            else:  # the app's own, which may read its view: at once
                _check_reads(path, records, current.structure_records)
        cls = cast("type[AttrsInstance]", type(current))
        names = _state_names(cls)
        for f in attrs.fields(cls):
            if f.name not in values or not _loads_by_type(current, f, names):
                continue
            path, value, held = f"{prefix}{f.name}", values[f.name], getattr(current, f.name)
            if isinstance(held, View):
                states.append((f"{path}.", held, value))
            else:
                saved.append(_SavedValue(path, value, f.type))
    return saved


def _reads_back(value: Any, tp: Any) -> bool:
    """Tell at once whether `value`, large, is of the type `tp` already, as it is once read.

    To make a million numbers or rows again, only to drop them, froze the window for 0.7 to 3 s.
    False when it isn't known.
    """
    if is_number_array(value):
        try:
            return bool(CONVERTER.structure(value[:0], tp).dtype == value.dtype)
        except (AttributeError, *_BAD_STATE_ERRORS):  # not a field of arrays
            return False
    if type(value) is not list or get_origin(tp) is not list:
        return False
    (item_type,) = get_args(tp)
    items: Iterable[Any] = value
    if get_origin(item_type) is list and {list}.issuperset(map(type, value)):  # a table's rows
        (item_type,) = get_args(item_type)
        items = itertools.chain.from_iterable(value)
    return item_type in _PLAIN_TYPES and {item_type}.issuperset(map(type, items))


def _check_reads(path: str, value: Any, read: Callable[[Any], Any]) -> None:
    try:
        plain = as_read(value)
    except (TypeError, ValueError, RecursionError):
        return  # no JSON holds it: `write_json` says so, and names what in it
    try:
        read(plain)
    except _BAD_STATE_ERRORS as error:
        msg = f"{path} can't be saved: Open would refuse it: {_reason(error, path)}"
        raise UnsavableStateError(msg) from error
    except Exception:  # noqa: BLE001 (such as a tree too deep to read: Open's own failure)
        return


#: what a `RecordTableView`'s records and columns set, which loading leaves to them
_RECORD_TABLE_SETUP = (
    "rows",
    "records",
    "editable_columns",
    "sortable_columns",
    "filterable_columns",
)


#: set while the study is read for its digest (`MainView._views_digest`), not to be saved
_IS_DIGESTING: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "composeui_is_digesting", default=False
)


#: where `file_data` puts the values to check, rather than check them (`_data_to_save`)
_CHECKED_LATER: contextvars.ContextVar[Optional[list[_SavedValue]]] = contextvars.ContextVar(
    "composeui_checked_later", default=None
)


#: set while a study is saved for a code that may have changed (`save_reloaded_state`): a field
#: may have another type there
_ANOTHER_CODE_OPENS: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "composeui_another_code_opens", default=False
)


#: set while a reload opens its study (`load_reloaded_state`): what changes the state to load
_RELOADED_STATE: contextvars.ContextVar[Callable[[Any], Any] | None] = contextvars.ContextVar(
    "composeui_reloaded_state", default=None
)


#: what Open shows when the study it opened held values that the app no longer takes, its
#: ``{name}`` the file's, its ``{count}`` the values': for one value, and for several
_LEFT_OUT_ONE = T(
    "Opened {name}, but 1 value no longer fits this version of the app and was left out."
)
_LEFT_OUT_MANY = T(
    "Opened {name}, but {count} values no longer fit this version of the app and were left out."
)
#: what it adds where Save writes into the file opened: not on the web, where Save downloads
_KEEP_ORIGINAL = T("Save under another name to keep the original file.")


def _choice_field(view: View) -> Optional[str]:
    """Get the field of a `ChoicesMixin`'s choice, which loads by its keys: else None."""
    return view.choice_field if isinstance(view, ChoicesMixin) else None


@batch()
def _apply_state(view: View, data: dict[str, Any], initial: Optional[View] = None) -> None:
    """Update a live view tree in place from previously saved state.

    With `initial`, the same tree as a new study has it, a study field that `data` lacks takes
    the value of `initial`'s, rather than keep the value of the study opened before.

    A fresh ``CONVERTER.structure(data, type(view))`` would build new nested
    view instances, losing their bound renderers and connected signals. Setting
    the existing attributes instead lets the normal ``notify_renderer``
    on_setattr hook refresh the UI as each value is applied.

    The choice of a `ChoicesMixin` (``ValuesGroupMixin.value``,
    ``MultiValuesMixin.selected``) is handled separately: its declared type is an
    unresolved generic ``TypeVar`` that cattrs can't structure statically. So it is
    saved by its keys and restored through the mixin's own `values`. ``values`` is
    included in saved state (for inspection/debugging) but never restored from it on load.
    It's app-defined config, not persisted user data, and has the same unresolved-`TValue`
    structuring problem, without an equivalent key-based workaround.
    ``RecordTableView.records`` is restored first, by `RecordTableView.record_type`: its
    rows, before the selection checked against them.
    """
    states: _States = deque([("", view, data, initial)])
    while len(states) > 0:
        prefix, current_view, new_data, new_view = states.popleft()
        current_cls = cast("type[AttrsInstance]", type(current_view))
        attrs.resolve_types(current_cls)
        if new_view is not None:
            current_view._start_again(new_view)  # noqa: SLF001 (View's hook for this)
        new_data = _apply_first(prefix, current_view, new_data, new_view)
        names = _state_names(current_cls)
        for f in attrs.fields(current_cls):
            if not _loads_by_type(current_view, f, names):
                continue
            current_field = getattr(current_view, f.name, None)
            new_value = new_data.get(f.name, _MISSING)
            if new_value is _MISSING:
                # also a view that isn't an argument, such as the content of a dialog
                if new_view is not None and (f.init or isinstance(current_field, View)):
                    _apply_new(states, prefix, current_view, f, current_field, new_view)
            elif isinstance(current_field, View) and isinstance(new_value, dict):
                child_view = None if new_view is None else getattr(new_view, f.name, None)
                if type(child_view) is not type(current_field):
                    child_view = None
                states.append((f"{prefix}{f.name}.", current_field, new_value, child_view))
            else:
                with _naming_field(f"{prefix}{f.name}"):
                    _load_field(current_view, f, new_value)


def _load_field(view: View, field: attrs.Attribute[Any], saved: Any) -> None:
    """Set `field` of `view` to what a study holds for it."""
    value = CONVERTER.structure(saved, cast("type[Any]", field.type))
    if isinstance(view, (TableMixin, SourceTableView, LimitedSlider, MapView)):
        # such as a sort on a column the table no longer sorts, or a slider's value out of
        # its limits, or the keys that a map no longer selects
        value = view.loadable(field.name, value)
    restore_field(view, field, value)


#: the views whose state is still to load: the path of each one's fields, the view, its saved
#: state, and the same view in a new study, if any
_States = deque[tuple[str, View, dict[str, Any], Optional[View]]]


#: a field that a study's data lacks
_MISSING = object()


def _apply_first(
    prefix: str, view: View, data: dict[str, Any], new_view: Optional[View]
) -> dict[str, Any]:
    """Load what `view` sets in its own way, before its fields: get the data of its fields.

    A choice loads by its key, and a table of records loads its records, before the selection
    checked against them. Without them in `data`, they take those of `new_view`, a view of
    the same class in a new study, if any. A chart's data saved in an older form is upgraded.
    """
    if isinstance(view, ChoicesMixin):
        if view.choice_field in data:
            with _naming_field(f"{prefix}{view.choice_field}"):
                view.load_choice(data[view.choice_field])
        elif new_view is not None:
            # a new study's choice, not the file's: what the view no longer offers isn't left
            # out of the file
            token = _left_out.set([])
            try:
                view.load_choice(cast("ChoicesMixin[Any]", new_view).saved_choice())
            finally:
                _left_out.reset(token)
    if isinstance(view, RecordTableView):
        if "records" in data:
            with _naming_field(f"{prefix}records"):
                view.records = view.structure_records(data["records"])
        elif new_view is not None:
            view.records = cast("RecordTableView[Any]", new_view).records
    return ChartView.loadable_state(data) if isinstance(view, ChartView) else data


def _apply_new(  # noqa: PLR0913 (a field, and where it goes)
    states: _States,
    prefix: str,
    view: View,
    field: attrs.Attribute[Any],
    value: Any,
    new_view: View,
) -> None:
    """Set the `field` of `view`, which a study lacks, as `new_view`, a new study, has it.

    A view field goes on `states` with no data, to set its own study fields: the live view
    stays, with its renderer and connections.
    """
    new_value = getattr(new_view, field.name)
    if isinstance(value, View) or isinstance(new_value, View):
        if type(value) is type(new_value):
            states.append((f"{prefix}{field.name}.", value, {}, new_value))
        return
    restore_field(view, field, new_value)


def _clear_messages(view: View) -> None:
    """Clear the message of each status bar under `view`: it told of the study replaced."""
    views = deque([view])
    while len(views) > 0:
        current = views.popleft()
        if isinstance(current, StatusBar):
            current.clear_message()
        views.extend(current.children_views)


def _show_checked(view: View) -> None:
    """Show the views of each check box under `view` as the box is: a study's done loading.

    Their own visibility, a state too, may have been loaded after their box's.
    """
    views = deque([view])
    while len(views) > 0:
        current = views.popleft()
        # an `object`: from Python 3.13, mypy finds the `__replace__` of attrs' `View` and
        # mixin incompatible, so a view that is both looks impossible to it
        checkable: object = current
        if isinstance(checkable, CheckBoxMixin):
            for shown in checkable.shown_views:
                shown.is_visible = checkable.is_checked
        views.extend(current.children_views)


#: the key of a view's `_session_content` after its path: no field has this name
_CONTENT_KEY = "<content>"


def window_title(app_status: str, title: str) -> str:
    """Get the title of the window, or of the browser's tab: what the app does, then its name.

    Of the values, not of the main view: a renderer shows a value before the view has it.
    """
    return " \u2013 ".join(text for text in (app_status, title) if text != "")


def session_views(view: View) -> Iterator[tuple[str, View]]:
    """Get `view` and the views in its fields, below it too, each with its path as a prefix.

    Not the views of a list, such as a `ListView`'s: a session doesn't keep them.
    """
    views: deque[tuple[str, View]] = deque([("", view)])
    while len(views) > 0:
        prefix, current = views.popleft()
        yield prefix, current
        attrs.resolve_types(cast("type[AttrsInstance]", type(current)))
        for f in view_fields(type(current)):
            if not f.metadata.get(SESSION, False):
                value = getattr(current, f.name)
                if isinstance(value, View):
                    views.append((f"{prefix}{f.name}.", value))


def _session_fields(view: View) -> Iterator[tuple[str, View, attrs.Attribute[Any]]]:
    """Get the `SESSION` fields of `view` and of the views under it, each with its path."""
    for prefix, current in session_views(view):
        for f in view_fields(type(current)):
            if f.metadata.get(SESSION, False):
                yield f"{prefix}{f.name}", current, f


def _load_session_fields(view: View, data: Mapping[str, Any], *, shown: bool) -> None:
    """Set the `SESSION` fields in `data` that are `UI_TEXT` as `shown` says, where they fit.

    A field that the code added keeps its value, and so does one given a value that it no
    longer takes (e.g. a tab removed): it's only where the user was, or what the app showed,
    not their data.
    """
    for path, current, f in _session_fields(view):
        if (
            path in data
            and bool(f.metadata.get(UI_TEXT, False)) is shown
            # else kept as it is, e.g. a text that follows the language, not a copy of it
            and CONVERTER.unstructure(getattr(current, f.name)) != data[path]
        ):
            # resolved by `_session_fields`
            field_type = cast("type[Any]", f.type)
            with contextlib.suppress(*_BAD_STATE_ERRORS):
                restore_field(current, f, CONVERTER.structure(data[path], field_type))


def shown_session_values(view: View) -> Callable[[], None]:
    """Get a function that sets what the app shows (`SESSION` and `UI_TEXT`) back as it is now.

    With the values themselves, such as a text that follows the language, not copies.
    """
    values = [
        (current, f, getattr(current, f.name))
        for _, current, f in _session_fields(view)
        if f.metadata.get(UI_TEXT, False)
    ]

    @batch()
    def restore() -> None:
        for current, field, value in values:
            restore_field(current, field, value)

    return restore


def session_data(view: View) -> dict[str, Any]:
    """Get the `SESSION` fields of `view` and of the views under it, by their path.

    And what each view shows that no field holds (`View._session_content`).
    """
    data = {
        path: CONVERTER.unstructure(getattr(current, f.name))
        for path, current, f in _session_fields(view)
    }
    for prefix, current in session_views(view):
        content = current._session_content()  # noqa: SLF001 (View's hook for this)
        if content is not None:
            data[f"{prefix}{_CONTENT_KEY}"] = content
    return data


@batch()
def load_shown_session_data(view: View, data: Mapping[str, Any]) -> None:
    """Set the `SESSION` fields of what the app shows (`UI_TEXT`) that `session_data` got.

    Before the study opens: a callback of `loaded` that shows them again, e.g. a badge's
    count of the data, which may have changed meanwhile, gets the last word.
    """
    _load_session_fields(view, data, shown=True)


@batch()
def load_session_data(view: View, data: Mapping[str, Any]) -> None:
    """Set the other `SESSION` fields that `session_data` got, where the user is.

    After the study opens: the user's place wins over what a callback of `loaded` sets.
    `load_shown_session_data` sets the rest.
    """
    _load_session_fields(view, data, shown=False)
    for prefix, current in session_views(view):
        key = f"{prefix}{_CONTENT_KEY}"
        if key in data:
            with contextlib.suppress(*_BAD_STATE_ERRORS):
                current._load_session_content(data[key])  # noqa: SLF001 (View's hook for this)


@batch()
def _reset_state(view: View, initial: View) -> None:
    """Set a live view tree back to `initial`'s state, in place.

    `initial` is a freshly built instance of the same class. Copying from it, rather than
    from attrs defaults, also restores whatever its `__attrs_post_init__` set up (titles,
    `values`, an initial validator message...). Like `_apply_state`, it sets the existing
    attributes, so renderers and connected signals stay bound and only what actually
    changed is pushed to the UI. Fields `_apply_state` never restores are skipped the
    same way (omitted, frozen); a `ChoicesMixin`'s `values` is reset before its choice,
    which must be among them, and `RecordTableView.records` before the selection.
    """
    states: deque[tuple[View, View]] = deque([(view, initial)])
    while len(states) > 0:
        current_view, initial_view = states.popleft()
        current_view._start_again(initial_view)  # noqa: SLF001 (View's hook for this)
        current_cls = cast("type[AttrsInstance]", type(current_view))
        attrs.resolve_types(current_cls)
        choice = _choice_field(current_view)
        if isinstance(current_view, RecordTableView) and isinstance(initial_view, RecordTableView):
            current_view.records = initial_view.records
        for f in attrs.fields(current_cls):
            if (
                _is_omitted_field(current_cls, f)
                or f.on_setattr is attrs.setters.frozen
                or (isinstance(current_view, ChoicesMixin) and f.name in ("values", choice))
                or (f.name in ("rows", "records") and isinstance(current_view, RecordTableView))
            ):
                continue
            current_field = getattr(current_view, f.name)
            initial_field = getattr(initial_view, f.name)
            if isinstance(current_field, View) and isinstance(initial_field, View):
                states.append((current_field, initial_field))
            else:
                restore_field(current_view, f, initial_field)
        if isinstance(current_view, ChoicesMixin) and isinstance(initial_view, ChoicesMixin):
            current_view.values = initial_view.values
            name = current_view.choice_field
            restore_field(
                current_view, attrs.fields_dict(current_cls)[name], getattr(initial_view, name)
            )


# class FileType(enum.Enum):
#     OpenFile = enum.auto()
#     SaveFile = enum.auto()


@define_view
class FileView(View):
    """The file path that the last file dialog of the main view gave."""

    filepath: Optional[Path] = attrs.field(default=None)
    extensions: dict[str, tuple[str, ...]] = attrs.Factory(dict[str, tuple[str, ...]])
    # file_type: FileType = attrs.field(default=FileType.OpenFile)

    @override
    def _create_renderer(self, renderer_type: RendererType) -> None:
        return None


@define_view
class MainView(View):
    """The root view of an app: its window, with the menus, the status bar and the content.

    A subclass sets `app_title`, `extension` and `translations_dir`, and adds its views as
    fields. The main view saves and loads the state of its views (`save_state`,
    `load_state`), and runs work in threads with `jobs`.
    """

    _renderer_key = "main"

    #: how the web shows the content, and its pages by default; a subclass sets it:
    #: ``web = WebPage(width=PageWidth.WIDE)``. Without a card here, no page shows one either
    web: ClassVar[WebPage] = WebPage()

    #: the window on Qt, its size at the start and its least size; a subclass sets it:
    #: ``qt = QtWindow(size=(1200, 800))``. The browser or the terminal sizes the others' window
    qt: ClassVar[QtWindow] = QtWindow()

    #: the app's name, in the window's title; a subclass sets it: ``app_title = T("Pipes")``
    app_title: ClassVar[str] = ""
    #: the extension of the app's study files; a subclass sets it: ``extension = ".pipe"``
    extension: ClassVar[str] = ""
    #: the app's icon, an image file: the window's on Qt, the browser tab's and the header's
    #: on the web. ComposeUI's by default; a subclass sets its own, or None for none
    app_icon: ClassVar[Optional[Path]] = Path(__file__).parents[2] / "images" / "composeui.svg"
    #: whether the window has `file_menu`, the studies' New, Open, Save, Save As and Exit;
    #: an app without studies, e.g. a viewer, sets it to False and leaves it out
    has_file_menu: ClassVar[bool] = True
    #: the version of the app's state, saved with it: a subclass raises it when a change of
    #: its views would lose an older study's state, and upgrades the state in `migrate_state`
    state_version: ClassVar[int] = 1
    #: whether Qt and Textual save the unsaved work to a folder of the app's own, every
    #: `autosave_interval` seconds, and open it at the next start after a crash. False by
    #: default: a form that must start empty must not open old values
    autosave: ClassVar[bool] = False
    #: the seconds between two autosaves, while the study has unsaved changes
    autosave_interval: ClassVar[float] = 60.0
    #: a fixed name of the app's folder of autosaves, e.g. ``"pipes"``; None names it after
    #: the main view's module and class, and a script's (``__main__``) after its file
    app_id: ClassVar[Optional[str]] = None
    #: `app_title`, in the main view's language
    title: str = attrs.field(
        default=attrs.Factory(lambda self: self.app_title, takes_self=True),
        init=False,
        on_setattr=attrs.setters.frozen,
    )
    #: what the app does now, such as "45 %", before its name in the title of the window on Qt
    #: and of the browser's tab on the web; empty, the name alone. Textual doesn't show it. The
    #: app sets it, and a study doesn't save it: Open keeps it, New sets it back, and a session
    #: keeps it
    app_status: str = attrs.field(default="", metadata={UI_TEXT: True, SESSION: True})
    state_filepath: Optional[Path] = None

    file_menu: FileMenu = attrs.Factory(FileMenu)
    # study_toolbar: StudyToolbar = StudyToolbar(title="study")
    # a file dialog's last answer, not study data: never saved, loaded or reset
    file_view: FileView = attrs.field(factory=FileView, metadata={OMIT: True})
    #: what `download` gave without a backend, for a test to read
    _downloads: list[DownloadedFile] = attrs.field(
        factory=list, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: the app's model, for the signals made later (see `set_references`); weak
    _model_reference: Optional[Callable[[], Optional[Model]]] = attrs.field(
        default=None, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    # message_view: MessageView = MessageView()
    status_bar: StatusBar = attrs.Factory(StatusBar)
    #: a message above the page that stays until closed, such as an error (`notify`); not
    #: study data: never saved, loaded or reset
    notification: NotificationBar = attrs.field(factory=NotificationBar, metadata={OMIT: True})
    #: the question before `write_file` replaces a file that exists
    replace_file: ReplaceFileDialogView = attrs.Factory(ReplaceFileDialogView)
    #: the question before New, Open or Exit loses unsaved changes (`ask_discard_changes`)
    discard_changes: DiscardChangesDialogView = attrs.Factory(DiscardChangesDialogView)
    #: the question before New, Open or Exit stops a run of a task that `asks_before_close`
    stop_run: StopRunDialogView = attrs.Factory(StopRunDialogView)
    #: the question as the app starts after a crash, about the work its autosave kept
    restore_work: RestoreWorkDialogView = attrs.Factory(RestoreWorkDialogView)
    #: the dialog shown while Save or Open takes more than 0.3 s; its Cancel stops the work.
    #: Theirs only: give a task another one (`Task.show_progress`)
    file_progress: ProgressDialogView = attrs.Factory(ProgressDialogView)
    #: the data checked and the new study it was applied to, within `_checking_once`
    _checked_studies: Optional[dict[int, tuple[Any, MainView]]] = attrs.field(
        default=None, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: what runs Save and Open, apart from the main thread
    _file_work: FileWork = attrs.field(
        factory=FileWork, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: changed each time another study takes the place of the one shown
    _study_number: int = attrs.field(
        default=0, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: the study as last saved, opened or started (`_mark_saved`): its views' digest and the
    #: model's `Model.data_version`. None until then: nothing known to lose
    _saved_study: Optional[tuple[str, int]] = attrs.field(
        default=None, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: emitted once the views and the model's data are in place: as the app starts, with the
    #: study of ``-f`` or a new one, and after New and Open (after `Model.loaded`). The app
    #: gives again then what a study doesn't hold, such as the source of a large table
    loaded: SignalNoArgs = attrs.Factory(SignalNoArgs)
    #: emitted once a session saved and opened again is where the user left it: after
    #: `loaded`, with the `SESSION` fields, such as the tab shown, set again. On a reload
    #: and as a web session wakes from disk; never after New or Open
    session_restored: SignalNoArgs = attrs.Factory(SignalNoArgs)
    #: emitted once the user saved the study, with Save or Save As: its file is written, or on
    #: the web ready to download. Never when the study isn't saved, unlike `triggered` of these
    #: actions, nor when code saves it (`save_state`, `save_study`) or the autosave does, nor on
    #: the web for a study that Open would refuse (`WebSettings.max_study_size`)
    saved: SignalNoArgs = attrs.Factory(SignalNoArgs)
    #: the study file last opened or saved, and its modification time then (``st_mtime_ns``):
    #: Save asks before it writes over a file changed on disk since. None: not known
    _study_file: Optional[tuple[str, int]] = attrs.field(
        default=None, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: the views that the address holds (`address_views`); None until the app started
    _address: Optional[ViewsAddress] = attrs.field(
        default=None, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: how many saved values the study last loaded left out (`leave_out`)
    _left_out_count: int = attrs.field(
        default=0, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: the `NotificationBar.number` of the warning that told of them; 0 if none
    _left_out_notice: int = attrs.field(
        default=0, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: the study file that Open left values out of: Save asks before it replaces it. None if
    #: none, or once it's saved
    _left_out_file: Optional[str] = attrs.field(
        default=None, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: the app's autosave, which `_mark_saved` tells; None without one
    _autosave: Optional[Autosave] = attrs.field(
        default=None, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: functions run in threads, their results given back on the main thread
    jobs: Jobs = attrs.field(
        default=attrs.Factory(Jobs, takes_self=True),
        init=False,
        repr=False,
        eq=False,
        metadata={OMIT: True},
    )

    #: the directory of the app's catalogs, ``<language>.json`` files (see
    #: `composeui.core.translation`); a subclass sets it, e.g. to
    #: ``Path(__file__).parent / "locales"``
    translations_dir: ClassVar[Optional[Path]] = None
    #: the language the app's text is written in, shown until `set_language`
    source_language: ClassVar[str] = "en"
    #: set by `set_language`; empty while the text shows as written in the code
    _language: str = attrs.field(default="", init=False, repr=False, metadata={OMIT: True})
    #: the browser's id, or the user's account (`browser_id`), fixed as the view is built
    _browser_id: str = attrs.field(
        factory=current_browser_id, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: the user that a login proxy named (`user`), fixed as the view is built
    _user: Optional[User] = attrs.field(
        factory=current_user, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: the time zone of the user's browser (`time_zone`), fixed as the view is built
    _time_zone: Optional[datetime.tzinfo] = attrs.field(
        factory=current_time_zone, init=False, repr=False, eq=False, metadata={OMIT: True}
    )

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        check_looks(self, qt=QtWindow, web=WebPage)
        self._check_navigation()
        # the tasks that the views built as they were built start from now on
        _attach_jobs(self, self.jobs)
        for menu in self._language_menus():
            menu.set_languages(self.languages)
            for action in menu.actions:
                action.triggered.connect(functools.partial(self.set_language, action.data))
            menu.check(self.language)

    def _check_navigation(self) -> None:
        """Raise `ValueError` if a router lists its pages in a sidebar that the view lacks.

        Or in a breadcrumb, which only the routers inside a page have.
        """
        children = super().children_views
        for view in children:
            if isinstance(view, Router) and view.navigation is PageNavigation.BREADCRUMB:
                msg = (
                    f"{type(view).__name__} can't show its pages in a breadcrumb"
                    " (PageNavigation.BREADCRUMB): only a router inside a page can."
                )
                raise ValueError(msg)
        if any(isinstance(view, SidebarView) for view in children):
            return
        for view in children:
            if isinstance(view, Router) and view.navigation is PageNavigation.SIDE_LIST:
                msg = (
                    f"{type(view).__name__} lists its pages in the sidebar"
                    " (PageNavigation.SIDE_LIST), but the main view has no SidebarView: add"
                    " one, e.g. sidebar: SidebarView = child(SidebarView)."
                )
                raise ValueError(msg)

    @property
    @override
    def children_views(self) -> list[View]:
        views = super().children_views
        if self.has_file_menu:
            return views
        # never rendered: no backend shows it, or binds its shortcuts
        return [view for view in views if view is not self.file_menu]

    def address_views(self) -> Mapping[str, View]:
        """Get the views whose state the app's address holds on the web, each by its key.

        None by default. The app overrides it, e.g. ``return {"type": self.kind}``: once the user
        chooses, the address holds ``type=volcano``, and a copy of it opens the same view. It
        takes fields of one line, dates, choices, check boxes, sliders, tabs, and tables, with
        their sort, search and filters. The app calls it once, as it starts. On
        the web, it calls it once per session. On every backend, a `LinkView` whose `query` has
        these keys sets the views too.

        Anyone with the address reads these values, and it sets a view even while it is disabled
        or hidden: leave out what is private, and what the user must not change.
        """
        return {}

    def _views_address(self) -> ViewsAddress:
        """Get the views that the address holds, made as the app starts (`_mark_saved`)."""
        address = self._address
        if address is None:
            address = self._address = ViewsAddress(self)
        return address

    @classmethod
    def add_arguments(cls, parser: argparse.ArgumentParser) -> None:
        """Add the app's own command-line options to `parser`, e.g. a file to show.

        After the backend's (``-f``, ``--language``, ``--port``...); `apply_arguments` gets
        their values. None by default.
        """

    def apply_arguments(self, args: argparse.Namespace) -> None:
        """Apply the app's own command-line options (`add_arguments`), parsed in `args`.

        Once the main view is wired and ``-f``'s study is open: once on Qt and Textual, for
        every session on the web.
        """

    @property
    def language(self) -> str:
        """Get the language the text shows in: set with `set_language`, or the source's."""
        return self._language or self.source_language

    @property
    def languages(self) -> list[str]:
        """Get the languages the app shows: `source_language`, then the catalogs'."""
        found = (
            []
            if self.translations_dir is None
            else sorted(path.stem for path in self.translations_dir.glob("*.json"))
        )
        return list(dict.fromkeys([self.source_language, *found]))

    def set_language(self, language: str) -> None:
        """Show the text of every view in `language`, e.g. "fr" or "fr-CA".

        From the app's catalogs (`translations_dir`), then ComposeUI's; text neither
        translates shows as written in the code.
        """
        directories = [d for d in (self.translations_dir, CATALOGS_DIR) if d is not None]
        # first: `retranslate` can show it
        self._language = language
        _retranslate(self, translator(language, directories))
        for menu in self._language_menus():
            menu.check(language)

    def _language_menus(self) -> list[LanguageMenu]:
        return [view for view in self.children_views if isinstance(view, LanguageMenu)]

    def load_state(self, filepath: Path) -> None:
        """Load the state saved in a json file; see `load_state_data`."""
        with filepath.open("rb") as f:
            try:
                data = read_json(f.read())
            except ValueError as error:  # also covers bytes that aren't text
                msg = f"it isn't a valid {self.extension} file"
                raise InvalidStateError(msg) from error
        self.load_state_data(self.state_data_from_file(data))
        self.state_filepath = filepath

    def file_data(self) -> dict[str, Any]:
        """Get what a study file holds: the views' state (`state_data`) and its versions.

        Raises a `TypeError` that names the field whose value a study can't hold, or that Open
        would refuse.
        """
        views = self._savable_state()
        if not _ANOTHER_CODE_OPENS.get() and not self._opens_its_own_way():
            values = _saved_values(self, views)
            later = _CHECKED_LATER.get()
            if later is None:
                _check_opens(values)
            else:
                later.extend(values)
        return {
            "composeui": {"format": STATE_FORMAT},
            "app": {"version": self.state_version},
            "views": views,
        }

    def _data_to_save(self) -> tuple[dict[str, Any], Callable[[Callable[[], None]], None]]:
        """Get `file_data`, and the check of its values by Open, to run before it is written.

        The check takes long for a large table. It can run in a thread, and holds no view.
        """
        values: list[_SavedValue] = []
        token = _CHECKED_LATER.set(values)
        try:
            return self.file_data(), functools.partial(_check_opens, values)
        finally:
            _CHECKED_LATER.reset(token)

    def _opens_its_own_way(self) -> bool:
        """Tell whether the app changes what a file holds before the fields take it."""
        cls = type(self)
        return (
            cls.load_state is not MainView.load_state
            or cls.load_state_data is not MainView.load_state_data
            or cls.state_data_from_file is not MainView.state_data_from_file
        )

    def state_data_from_file(self, data: Any) -> Any:
        """Get the views' state from what a study file holds (`file_data`), upgraded.

        A state of an older `state_version` goes through `migrate_state`. Raises
        `InvalidStateError` for a file of a newer ComposeUI or app, or not one at all.
        """
        invalid = f"it isn't a valid {self.extension} file"
        if not isinstance(data, dict):
            raise InvalidStateError(invalid)
        if "composeui" not in data:
            # saved before the versions were: the first of each
            state_format, version, views = 1, 1, data
        else:
            try:
                state_format = data["composeui"]["format"]
                version = data["app"]["version"]
                views = data["views"]
            except (KeyError, TypeError) as error:
                raise InvalidStateError(invalid) from error
        if not _is_version(state_format) or not _is_version(version):
            raise InvalidStateError(invalid)
        if state_format > STATE_FORMAT:
            msg = "it was saved by a newer version of ComposeUI"
            raise InvalidStateError(msg)
        if version > self.state_version:
            msg = "it was saved by a newer version of this application"
            raise InvalidStateError(msg)
        if version == self.state_version:
            return views
        try:
            return self.migrate_state(views, version)
        except _BAD_STATE_ERRORS as error:
            msg = "it doesn't match this application"
            raise InvalidStateError(msg) from error

    def migrate_state(self, data: Any, version: int) -> Any:
        """Upgrade a state saved by an older `state_version` of the app, `version`.

        Return the state as `state_data` gets it now. The app overrides it when it raises
        `state_version`, e.g. to move a renamed field's value to its new name. Without an
        override, the state loads as it is: the fields it no longer has are skipped.
        """
        del version
        return data

    def load_state_data(self, data: Any) -> None:
        """Load state, as `state_data` gets it: a study file's from `state_data_from_file`.

        Raises `InvalidStateError`, leaving this view unchanged, when the data doesn't fit
        it (see `check_state_data`). A saved value that the views no longer take, such as a
        choice no longer offered, is left out, and goes to the log. A field that the data
        lacks takes its value in a new study (`build_initial_view`).
        """
        # the check's new study gives the fields that the data lacks
        initial = self._checked_initial(data, reuses=True)
        # after the check: a saved value that no longer fits drops the study, even if edited
        adapt = _RELOADED_STATE.get()
        if adapt is not None:
            data = adapt(data)
        self.jobs.drop()  # working for the study replaced
        self._study_number += 1
        if self._address is not None:
            self._address.forget()
        left_out: list[tuple[str, tuple[object, ...]]] = []
        token = _left_out.set(left_out)
        try:
            # one batch: the reactive methods run once, on the new study, after the clear;
            # one may show a message about it
            with batch():
                _clear_messages(self)
                self._clear_left_out()
                _apply_state(self, data, initial)
        finally:
            _left_out.reset(token)
        for message, args in left_out:
            base.LOGGER.warning(message, *args)
        self._left_out_count = len(left_out)
        reset_refusals(self, shows=True)
        self.jobs._show_as_saved()  # noqa: SLF001 (the study may hold what a result shows)
        # the study holds the `is_enabled` of the views that the tasks own (`Task.disables`,
        # `cancel_with`) from before the task, or as an older file has it: set it again. The method
        # is private because only an opened study needs it; public, it would be an API that
        # apps have no use for
        self.jobs._set_views()  # noqa: SLF001
        _show_checked(self)

    def build_initial_view(self) -> MainView:
        """Build a new, unrendered main view of the same class in its initial state.

        By default, this calls the class without arguments. Override it if the constructor
        needs arguments. Do not share child views with the running app or start jobs here.
        ComposeUI uses the new view to check saved state, start a new study, and compare
        initial values across a reload.
        """
        return type(self)()

    def _initial_view(self) -> MainView:
        """Build the view of `build_initial_view` for this view's browser (`browser_id`).

        Outside the session's build, e.g. for New: a view that reads its id as it is built
        would read the server's account instead.
        """
        with building_for_browser(lambda: self._browser_id, self._user, self._time_zone):
            return self.build_initial_view()

    def check_state_data(self, data: Any) -> None:
        """Raise `InvalidStateError` if the data does not fit the view.

        Apply the data to a new view from `build_initial_view`. If a field fails to load
        after other fields have loaded, this view stays unchanged. Errors from building
        the new view propagate as they are.
        """
        self._checked_initial(data)

    @contextlib.contextmanager
    def _checking_once(self) -> Generator[None]:
        """Have `load_state_data` take the check that `check_state_data` made in the block.

        To build a new study and fill it takes as long as to load the data.
        """
        self._checked_studies = {}
        try:
            yield
        finally:
            self._checked_studies = None

    def _checked_initial(self, data: Any, *, reuses: bool = False) -> MainView:
        """Check the data as `check_state_data` does: get the new study that it applied it to."""
        checked = (self._checked_studies or {}).get(id(data)) if reuses else None
        if checked is not None:
            return checked[1]
        if not isinstance(data, dict):
            msg = f"it isn't a valid {self.extension} file"
            raise InvalidStateError(msg)
        initial = self._initial_view()
        token = _left_out.set([])  # the load tells of them, not its check
        try:
            _apply_state(initial, data)
        except _BAD_STATE_ERRORS as error:
            # the user is told that the study doesn't fit, not the field
            base.LOGGER.warning("The study doesn't match the app: %s", error)
            msg = "it doesn't match this application"
            raise InvalidStateError(msg) from error
        finally:
            _left_out.reset(token)
        if self._checked_studies is not None:
            # with the data: the id stays its own
            self._checked_studies[id(data)] = (data, initial)
        return initial

    def state_data(self) -> Any:
        """Get the state `save_state` writes, before it's turned into json."""
        return CONVERTER.unstructure(self)

    def reset_state(self) -> None:
        """Set every view back to the state from `build_initial_view` (a new study).

        The tree is reset in place, as `load_state` loads into it, so renderers and
        connected signals keep working.
        """
        _check_main_thread("MainView.reset_state")
        initial = self._initial_view()
        self.jobs.drop()  # working for the study replaced
        self._study_number += 1
        if self._address is not None:
            self._address.forget()
        # one batch: the reactive methods run once, on the new study, after the clear; one
        # may show a message about it
        with batch():
            _clear_messages(self)
            self._clear_left_out()
            _reset_state(self, initial)
            reset_refusals(self, shows=False)
        _show_checked(self)
        # the new view's text is as written in the code
        _retranslate(self, self._tr)
        # the reset copied what the tasks set, e.g. `is_enabled`, from the new view, whose
        # fields may differ from this one's: a condition of `Task.disables` may read a field
        # that New keeps, as the study doesn't hold it (see `load_state_data`). New's action
        # runs in a batch, before the new view's `show_state` has set its views
        self.jobs._set_views()  # noqa: SLF001

    def _has_own_file(self, method: Literal["save_state", "load_state"]) -> bool:
        """Tell whether the app overrides `method`: File's Save or Open then calls it, as it is."""
        return getattr(type(self), method) is not getattr(MainView, method)

    def save_state(self, filepath: Path) -> None:
        """Save the current state into a json file, with its versions (`file_data`).

        Raises a `TypeError` that names the field whose value a study can't hold, or that Open
        would refuse: the file stays as it was.
        """
        path = filepath.resolve()
        with partial_path(path) as partial:
            with partial.open("w") as f:
                f.write(write_json(self.file_data(), outer=1))
            _publish(partial, path)
        self.state_filepath = filepath

    def has_unsaved_changes(self) -> bool:
        """Tell whether the study changed since it was last saved, opened or started.

        It compares what Save would write: the views' state and the model's data (see
        `Model.data_version`). A change undone is no change; nor is UI text, a dialog but for
        the choices of a `ColorScaleDialog`, the status bar's message and zones, a notification,
        or the study's file name. A study that can't be saved, as a field holds a value that JSON
        can't, counts as changed.
        """
        if self._saved_study is None:
            return False
        mark = self._mark_to_lose()
        return mark == _UNSAVABLE_STUDY or mark != self._saved_study

    def _remember_study_file(self, path: Path, modified: Optional[int] = None) -> None:
        """Remember the study file `path`, as opened or saved now: its modification time.

        `modified` is that time (``st_mtime_ns``) as the file was read or written, if it was
        before: what another app wrote since then is still a change on disk.

        Opened, it holds what the load left out, which `_tell_left_out` tells of after. Saved
        now, it holds the whole study: the warning of values left out of it goes, and Save no
        longer asks about them.
        """
        time = path.stat().st_mtime_ns if modified is None else modified
        self._study_file = (str(path), time)
        if self._is_left_out_file(path):
            self._clear_left_out()

    def _tell_left_out(
        self, path: Path, name: str, *, saves_in_place: Optional[bool] = None
    ) -> None:
        """Warn that the study `path`, the file `name`, opened without the values it left out.

        Nothing if it left none out, and not within a reload, which opens a session saved in a
        file of its own, not the user's: it tells once the user's file is back
        (`_tell_left_out_of_study`). Where Save writes into the file, it asks before it replaces
        `path` (`_is_left_out_file`). `saves_in_place` says whether it does, for a main view not
        rendered yet; else its renderer says.
        """
        count = self._left_out_count
        if count == 0 or _RELOADED_STATE.get() is not None:
            return
        # told once: a study that a callback of `loaded` opened told of its own
        self._left_out_count = 0
        text = self.tr(_LEFT_OUT_ONE if count == 1 else _LEFT_OUT_MANY)
        message: str = text.format(name=name, count=count)
        in_place = self._saves_in_place() if saves_in_place is None else saves_in_place
        if in_place:
            message = join_text(" ", [message, self.tr(_KEEP_ORIGINAL)])
        self.notify(message, LogType.WARNING)
        self._left_out_notice = self.notification.number
        self._left_out_file = str(path) if in_place else None

    def _tell_left_out_of_study(self) -> None:
        """Warn of the values that a reload or a restore of the unsaved work left out.

        The warning names the study's file. A study without a file tells of them in the log
        only.
        """
        path = self.state_filepath
        if path is not None:
            self._tell_left_out(path, path.name)

    def _clear_left_out(self) -> None:
        """Clear the warning of the study opened before, if the bar still shows it.

        Also what a load left out and didn't tell of yet: New in a callback of `loaded` drops
        that study.
        """
        notice = self._left_out_notice
        if notice != 0 and notice == self.notification.number and self.notification.message:
            self.clear_notification()
        self._left_out_notice = 0
        self._left_out_count = 0
        self._left_out_file = None

    def _is_left_out_file(self, path: Path) -> bool:
        """Tell whether `path` is the file of the study opened with values left out.

        Relative or absolute: `-f` gives the path as typed, a file dialog an absolute one.
        """
        left_out = self._left_out_file
        # not `resolve`, which reads the disk
        return left_out is not None and Path(left_out).absolute() == path.absolute()

    def _saves_in_place(self) -> bool:
        """Tell whether Save writes into the study's file: not on the web, which downloads it."""
        renderer = self.renderer
        return not isinstance(renderer, MainRenderer) or renderer.saves_in_place

    def _is_study_file_changed(self, path: Path) -> bool:
        """Tell whether the study file `path` changed on disk since it was opened or saved.

        False when it's not known, e.g. a path the app set, or when the file is gone.
        """
        known = self._study_file
        if known is None or known[0] != str(path):
            return False
        try:
            return path.stat().st_mtime_ns != known[1]
        except FileNotFoundError:
            return False

    def _mark_saved(self, mark: Optional[tuple[str, int]] = None) -> None:
        """Take the study as it is now as saved: `has_unsaved_changes` is False until a change.

        The app's start, New, Open and Save do it, and a job started with the study once it
        gave its result (`starting_study`). `mark` is the study's as Save read it, if it can have
        changed since: what changed is unsaved.
        """
        is_start = self._saved_study is None
        try:
            self._saved_study = self._study_mark() if mark is None else mark
        except UnsavableStateError as error:  # the app works all the same, but for Save
            _warn_once(f"The study of {type(self).__name__} can't be saved: {error}")
            self._saved_study = _UNSAVABLE_STUDY
        address = self._views_address()
        if is_start:  # the app's own code may have navigated before, and set the views since
            address.take_start()
        if self._autosave is not None:
            self._autosave.forget()  # older than the study saved, opened or started

    @contextlib.contextmanager
    def _keeping_saved(self) -> Generator[None]:
        """Keep a study without unsaved changes so: what the block changes isn't the user's.

        To read the study takes as long as it is large. It is read only once one of its fields
        is about to change, while it still holds what the user left, and again after the block
        if it was saved. A block that changes none of them, e.g. one that shows other rows of
        a `SourceTableView`, reads nothing.

        What changes without a write of a field, e.g. an object changed in place, isn't seen:
        the study then counts as changed. So does a study that can't be read.
        """
        saved, data_version = self._saved_study, self._data_version()
        if saved is None or saved[1] != data_version:
            yield  # nothing to keep
            return
        was_saved: Optional[bool] = None  # not read yet

        def read_study() -> None:
            nonlocal was_saved
            was_saved = False  # first: a read that fails, or that sets a field, isn't done again
            try:
                was_saved = self._views_digest() == saved[0]
            except Exception:  # noqa: BLE001 (not the failure of the app that sets the field)
                base.LOGGER.exception(
                    "Reading the study before a change failed: it counts as changed"
                )

        def watch(view: object, name: str) -> None:
            if was_saved is None and name in _state_names(type(view)):
                read_study()

        with watch_writes(watch):
            yield
        if was_saved is None and self._data_version() != data_version:
            read_study()  # the model's data alone changed
        if was_saved:
            self._mark_saved()

    def _mark_unsaved(self) -> None:
        """Take the study as changed, whatever it holds: e.g. a reload restoring it unsaved."""
        self._saved_study = _UNSAVED_STUDY

    def _study_mark(self) -> tuple[str, int]:
        """Get the study's mark: its views' digest and its data's version."""
        return self._views_digest(), self._data_version()

    def _savable_state(self) -> Any:
        """Get `state_data`; raise `UnsavableStateError` for a value that it can't write.

        E.g. a date of NumPy in a field of a `datetime.date`.
        """
        try:
            return self.state_data()
        except Exception as error:
            msg = f"{_unsavable_field(self) or 'the study'} can't be saved: {error}"
            raise UnsavableStateError(msg) from error

    def _mark_to_lose(self) -> tuple[str, int]:
        """Get the study's mark, also of one that can't be saved: the user is asked all the same."""
        try:
            return self._study_mark()
        except UnsavableStateError:  # Save logs which field
            return _UNSAVABLE_STUDY

    def _views_digest(self) -> str:
        """Get the digest of the views' state, without what a task made of them."""
        return digest_json(self._digested_state())

    def _digested_state(self) -> dict[str, Any]:
        """Get a copy of the state that `_views_digest` digests, which any thread can read."""
        token = _IS_DIGESTING.set(True)
        try:
            views = dict(self._savable_state())
        finally:
            _IS_DIGESTING.reset(token)
        # the name of the user's file, which the web's Save keeps apart from what it writes
        views.pop("state_filepath", None)
        return views

    def _data_version(self) -> int:
        """Get the `Model.data_version` of the app's model, 0 without one."""
        model = None if self._model_reference is None else self._model_reference()
        return 0 if model is None else model.data_version

    def notify(self, message: str, kind: LogType = LogType.INFO) -> None:
        """Show `message` above the page, as `kind`, instead of the message shown.

        A warning or an error stays until the user closes it or `clear_notification`, an
        information for `notification`'s timeout. The status bar suits a passing message,
        such as "Saved".
        """
        self.notification.show(message, kind)

    def _tell_outdated(self) -> None:
        """Tell the user of a `DatabaseVersionError` that the app didn't catch.

        The backends call it on the main thread. An app that catches the error says it itself.
        """
        self.notify(self.tr(DATABASE_VERSION_MESSAGE), LogType.ERROR)

    def notify_system(self, message: str, kind: LogType = LogType.INFO, *, title: str = "") -> None:
        """Show `message` as `notify` does, and by the system if the app isn't in front.

        Use it for what the user waits for in another window, such as the end of a long run.
        When the app's window or tab isn't the one in front, the system shows it under
        `title`, or the app's `title` if empty. Qt shows it in the notification area, the web
        as the browser's notification once the user allowed it (`ask_system_notifications`),
        and Textual rings the terminal's bell. `system_notifications` says whether the system
        shows it. The same message again goes to the system again.
        """
        self.notification.show(message, kind, system_title=title or self.title)

    @property
    def system_notifications(self) -> NotificationPermission:
        """Get whether the system shows the messages of `notify_system`.

        Qt knows it once the window is made. On the web, the page says it as it loads and
        after an ask, each time with `notification.permission_changed`: e.g. show a button
        that calls `ask_system_notifications` while it is `ASK`. Before that, and on
        Textual, it is `UNAVAILABLE`.
        """
        return self.notification.permission

    def ask_system_notifications(self) -> None:
        """Ask the browser's user to allow the messages of `notify_system`, on the web.

        Call it from a click's callback, such as a button's `clicked`: a browser can refuse to
        ask without a recent click. It asks only while `system_notifications` is `ASK`.
        Elsewhere than on the web, it does nothing.
        """
        self.notification.ask_permission()

    def clear_notification(self) -> None:
        """Remove the message that `notify` shows, if any."""
        self.notification.clear()

    @property
    def client(self) -> ClientCapabilities:
        """Get what the app can do for its user, from where it runs for them.

        Each backend sets it, and `WebSettings.client` on the web. Read it only to hide or
        change a control, such as an "Open folder" button where `can_open_on_desktop` is
        False: `open_folder`, `open_file`, `open_url` and `display_path` adapt by
        themselves. It is set before the app builds its main view.
        """
        return current_client()

    @property
    def browser_id(self) -> str:
        """Get a lasting id of the user's browser on the web; elsewhere, of their account.

        Label what the app keeps with it to show a browser its own work first, such as the
        studies it opened, from every one of its visits. On the web, every tab of a browser
        has the same id, and so has each of its sessions for `WebSettings.browser_ttl` after
        its last visit, also after a restart of a server with a `session_folder`. Another
        browser, a private window or cleared cookies get another id. On Qt and Textual, it
        is the name of the account that runs the app (``getpass.getuser``), the same for
        each user of a served terminal app. It never changes for a main view, and is known
        once the main view is made. It is no user, and no proof of one: never grant access
        by it.
        """
        return self._browser_id

    @property
    def user(self) -> User | None:
        """Get the user whom a login proxy let in, on the web; else None.

        A web server with `WebSettings.user_header` reads the user's `User.id` from that
        header, which the proxy sets on each request, and their name and email from
        `user_name_header` and `user_email_header`. Each session belongs to its user's id:
        another user, even in the same browser, gets a session and a `browser_id` of their
        own. Without a login, on Qt and Textual, and on the web without `user_header`, it is
        None. It never changes for a main view, and is known once the main view is made.
        """
        return self._user

    @property
    def time_zone(self) -> datetime.tzinfo | None:
        """Get the time zone to show the user times in; None for that of the app's computer.

        Give it to ``astimezone``, which takes None as the computer's own time zone:
        ``when.astimezone(self.time_zone)`` shows ``when`` on the user's clock on every
        backend. On the web, it is the browser's, or None when the browser gives none that
        the server knows. On Qt and Textual, it is None. It never changes for a main view,
        and is known once the main view is made: a browser whose time zone changes gets the
        new one with its next session.

        For the time now, write ``datetime.now(timezone.utc).astimezone(self.time_zone)``:
        ``datetime.now(None)`` gives a time without a time zone.
        """
        return self._time_zone

    def open_folder(self, path: Path) -> None:
        """Open the folder `path` in the user's file manager: Windows' Explorer in WSL.

        Where the app can't reach the user's desktop (`client`), e.g. on a web server, the
        page says so above it (`notify`). So it does for a folder that isn't there, or a
        file manager that doesn't start. Call it on the main thread.
        """
        _check_main_thread("MainView.open_folder")
        self._open_on_desktop(path, is_folder=True, download=False)

    def open_file(self, path: Path, *, download: bool = False) -> None:
        """Open the file `path` in the app that the user's desktop opens it with.

        Where the app can't reach the user's desktop (`client`), the page says so above it
        (`notify`), or with `download` gives the user the file (`MainView.download`), e.g.
        a report. So it does for a file that isn't there, or an app that doesn't start.
        Call it on the main thread.
        """
        _check_main_thread("MainView.open_file")
        self._open_on_desktop(path, is_folder=False, download=download)

    def open_url(self, url: str) -> None:
        """Open `url` in the user's browser: in a new tab on the web.

        Only ``http`` and ``https`` URLs open: another raises `ValueError`.
        Where the app reaches neither the browser nor the desktop, e.g. Textual over SSH,
        the page shows the URL for the user to open. Call it on the main thread.
        """
        _check_main_thread("MainView.open_url")
        check_url(url)
        if isinstance(self.renderer, MainRenderer) and self.renderer.open_url(url):
            return
        if self.client.can_open_on_desktop:
            self._launch(url, url)
        else:
            self.notify(self.tr("Open {url} in your browser.").format(url=url), LogType.WARNING)

    def on_log_out(self) -> None:
        """Answer the user's click on Log out: log them out (`log_out`).

        The web has a Log out entry with `WebSettings.logout_url`. Override it to choose what
        Log out does, then call `log_out`, or not, to keep the user in the app. E.g. ask
        first with a dialog, ``self.confirm.ask(self.log_out)``, or end the session too,
        with `close` then `log_out`. While a job that it started runs, and until its result
        arrives, another click on Log out doesn't call it.
        """
        self.log_out()

    def log_out(self) -> None:
        """Send the user to the login proxy's logout address (`WebSettings.logout_url`).

        The page goes there with the next answer that the session gives it: of the click,
        the dialog's answer, the poll that brings a job's result, or the page's load. The
        session stays, as when the user closes the tab: until it ends (`session_ttl`), the
        same user who logs in again finds it. `close` first ends it. Without `logout_url`,
        and on Qt and Textual, it does nothing. Call it on the main thread.
        """
        _check_main_thread("MainView.log_out")
        if isinstance(self.renderer, MainRenderer):
            self.renderer.log_out()

    def display_path(self, path: Path, roots: Iterable[Path] = ()) -> str:
        """Get the text that names `path` for the user.

        The whole path where the user shares the app's files (`client`). Elsewhere, a
        server's path means nothing to the user: inside one of `roots`, e.g. a field's
        `server_roots`, the path from that root, its name first (``results/run-3``); else
        the name alone.
        """
        if self.client.shares_files:
            return str(path)
        for root in roots:
            if is_within_roots(path, (root,)):
                folder = root.expanduser().resolve()
                inside = path.expanduser().resolve().relative_to(folder)
                return PurePosixPath(folder.name, *inside.parts).as_posix()
        return path.name

    def _open_on_desktop(self, path: Path, *, is_folder: bool, download: bool) -> None:
        name = self.display_path(path)
        on_desktop = self.client.can_open_on_desktop
        if not on_desktop and not download:
            elsewhere = self.tr("Can't open {name} here: the app runs on another computer.")
            self.notify(elsewhere.format(name=name), LogType.WARNING)
        elif not (path.is_dir() if is_folder else path.is_file()):
            missing = self.tr("Can't open {name}: it isn't there.")
            self.notify(missing.format(name=name), LogType.ERROR)
        elif on_desktop:
            self._launch(str(path), name)
        else:
            self.download(path.name, path)

    def _launch(self, target: str, name: str) -> None:
        """Open `target` on the desktop; say why above the page if it can't."""
        try:
            launch(target)
        except (OSError, subprocess.SubprocessError) as error:
            failed = self.tr("Can't open {name}: {error}.")
            self.notify(failed.format(name=name, error=error), LogType.ERROR)

    def ask_discard_changes(self, proceed: Callable[[], object]) -> None:
        """Call `proceed()` now if it loses nothing, else once the user agrees.

        New, Open and Exit ask before they discard the study's unsaved changes, and before
        they stop a run of a task built with `asks_before_close`; Cancel leaves the study and
        the run as they are. An app asks too before it replaces the study its own way.
        Without a File menu (`has_file_menu`), the user can't save, so it asks about a run only.
        """
        self._ask_before_loss(proceed)

    def _loses_changes(self) -> bool:
        """Tell whether New, Open or Exit now would lose changes that the user can save."""
        return self.has_file_menu and self.has_unsaved_changes()

    def _loses_work(self) -> bool:
        """Tell whether `ask_discard_changes` wouldn't go on now: it would ask, or do nothing."""
        runs = self.jobs._runs_to_ask_about()  # noqa: SLF001 (only the main view's questions ask)
        return self._file_work.is_busy or len(runs) > 0 or self._loses_changes()

    def _ask_before_loss(
        self,
        proceed: Callable[[], object],
        *,
        stopped: tuple[Task[Any, ..., Any], ...] = (),
        asked: tuple[Job[Any, Any], ...] = (),
        discarded: tuple[str, int] | None = None,
    ) -> None:
        """Call `proceed()` if it loses only what the user agreed to lose, else ask.

        The user agreed to stop the runs of `stopped`, and to discard the study's changes at its
        mark `discarded`. What changed since the last question is read again at its answer: a
        run that it was about (`asked`) can have ended, and its result be in the study.

        Nothing happens while Save or Open is at work: its dialog can cancel it.
        """
        if self._file_work.is_busy:
            return
        running = self.jobs._runs_to_ask_about()  # noqa: SLF001 (only the main view's questions ask)
        loses_run = any(task not in stopped for task in running)
        loses_changes = self._loses_changes()
        if loses_changes and discarded is not None:
            has_ended = any(job not in running.values() for job in asked)
            mark = self._mark_to_lose()
            # the mark of a study that can't be saved is the same whatever it holds
            loses_changes = has_ended and (mark == _UNSAVABLE_STUDY or mark != discarded)
        # one question at a time: one still open is about other work
        if not loses_run:
            self.stop_run.forget()
        if loses_run or not loses_changes:
            self.discard_changes.forget()
        if not loses_run and not loses_changes:
            proceed()
            return
        ask_again = functools.partial(
            self._ask_before_loss,
            proceed,
            stopped=(*stopped, *running),
            asked=tuple(running.values()) if loses_run else (),
            discarded=self._mark_to_lose() if loses_changes else discarded,
        )
        if loses_run:
            self.stop_run.ask_stop(ask_again, loses_changes=loses_changes)
        else:
            self.discard_changes.ask(ask_again)

    def can_hibernate(self) -> bool:
        """Tell whether the web may save this session to disk while it's idle, and free it.

        See `WebSettings.session_idle`. An app returns False while the session holds what
        its views' state and its model's data don't, e.g. an object that a callback built
        from the user's input: the session then stays in memory.
        """
        return True

    def keeps_live(self) -> bool:
        """Tell whether the web keeps this session while its page only follows the others.

        A page whose session follows other sessions' writes, such as a shared database's,
        shows them without the user. This is no use of the session: after `session_idle`
        without a request of the user's, the session goes to disk, after `session_ttl` it
        ends, and the page stops following. While this returns True, it counts as one: the
        session stays while its page is open. E.g. True while a page that users watch is shown.
        The web calls it every few seconds, with the session locked: keep it quick.
        """
        return False

    def ask_open_filepath(self, extensions: dict[str, tuple[str, ...]]) -> Optional[Path]:
        self.file_view.extensions = extensions
        if isinstance(self.renderer, MainRenderer):
            self.file_view.filepath = self.renderer.open_file()
        return self.file_view.filepath

    def write_file(
        self, target: Union[SavePathInputMixin, Path], write: Callable[[Path], object]
    ) -> None:
        """Call `write(path)` to write a file, once the user agrees to replace one that exists.

        `target` is a save path field, whose `path` it writes, or a path. Nothing happens
        while the field is empty. A field asks with its own texts, and only once: not again
        when the user already agreed in its picker (`SavePathInputMixin.is_replace_agreed`).
        The app's `write` writes the file; Cancel writes nothing. Give `write` the data as
        it is now, e.g. with `functools.partial`: the answer comes later.
        """
        dialog = self.replace_file
        if isinstance(target, Path):
            dialog.title, dialog.accept_text = "", self.tr("Replace")
            dialog.save(target, write)
            return
        path = target.path
        if path is None:
            return
        dialog.title, dialog.accept_text = target.browse_text, target.replace_text
        dialog.save(
            path, write, is_agreed=target.is_replace_agreed, question=target.replace_question_text
        )

    def ask_save_filepath(self, extensions: dict[str, tuple[str, ...]]) -> Optional[Path]:
        self.file_view.extensions = extensions
        if isinstance(self.renderer, MainRenderer):
            self.file_view.filepath = self.renderer.save_file()
        return self.file_view.filepath

    def download(
        self,
        filename: str,
        content: Union[bytes, Path, StreamContent],
        media_type: Optional[str] = None,
    ) -> None:
        """Give the user a file that the app made, e.g. a report, to save where they choose.

        `content` is the file's bytes, the path of a file that the app wrote, read when the
        user saves it and never deleted, or a `StreamContent`, which writes the file as the
        user receives it. `filename` names the file; `media_type` says what it holds,
        guessed from `filename` when None. The web downloads it in the browser. Qt and
        Textual ask where to save it, then write it, and say how it went.
        Call it on the main thread, e.g. from a job's `finished` callback. While no backend
        shows the main view, e.g. in a test, `downloads` keeps the file.
        """
        _check_main_thread("MainView.download")
        # a name, never a folder: the browser or the dialog picks the folder
        name = re.split(r"[\\/]", filename)[-1] or "download"
        if media_type is None:
            media_type = mimetypes.guess_type(name)[0] or "application/octet-stream"
        file = DownloadedFile(name, content, media_type)
        if isinstance(self.renderer, MainRenderer):
            self.renderer.download(file)
        else:
            self._downloads.append(file)

    @property
    def downloads(self) -> Sequence[DownloadedFile]:
        """Get the files `download` gave while no backend showed the main view, e.g. in a test."""
        return self._downloads

    @override
    def _render_children(self, renderer_type: RendererType) -> None:
        for view in self.children_views:
            if view is not self.file_progress:  # see `_create_renderer`
                view.render(renderer_type)

    @override
    def _create_renderer(self, renderer_type: RendererType) -> None:
        super()._create_renderer(renderer_type)
        # never opened on the web, whose page shows a dialog of its own (`FileWork.run`)
        if isinstance(self.renderer, MainRenderer) and self.renderer.saves_in_place:
            self.file_progress.render(renderer_type)

    @override
    def render(self, renderer_type: RendererType) -> None:
        super().render(renderer_type)
        if self.renderer is not None:
            # the jobs started before, e.g. by `setup_model`, show their results now
            self.jobs.hand_over_to(self.renderer)

    def close(self) -> None:
        self.jobs.drop()
        if isinstance(self.renderer, MainRenderer):
            self.renderer.close()


# `View._main_view` names it, which attrs resolves in `base`'s module: there, as `base` can't
# import this module, which imports it
vars(base)["MainView"] = MainView
