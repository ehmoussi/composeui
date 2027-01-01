"""The table views, their filters and cells, and the sources of a source table."""

from __future__ import annotations

import contextlib
import csv
import datetime
import decimal
import enum
import io
import math
import numbers
import operator
import os
import re
import types
import weakref
from collections import Counter, OrderedDict
from collections.abc import Callable, Collection, Hashable, Mapping, Sequence
from pathlib import Path
from typing import (
    TYPE_CHECKING,
    Any,
    Generic,
    NamedTuple,
    Optional,
    Protocol,
    TypeVar,
    Union,
    cast,
    get_args,
    get_origin,
)

import attrs
from typing_extensions import assert_never, override

from composeui.core._selectedids import SelectedIds, compact_ids
from composeui.core._views.actions import (
    ActionView,
    Menu,
    OpenFileAction,
    PickFileAction,
    SaveAction,
    SaveAsAction,
    SeparatorAction,
)
from composeui.core._views.base import (
    _BAD_STATE_ERRORS,
    _COLOR_PATTERN,
    _DATA,
    CONVERTER,
    OMIT,
    UI_TEXT,
    EditRefusedError,
    EnlargeMixin,
    ItemDict,
    LogType,
    Tone,
    View,
    _check_height,
    _editing_cell,
    _release_tasks,
    _set_up_built,
    define_view,
    emit_if_made,
    leave_out,
    main_view_of,
    notify_renderer,
)
from composeui.core._views.charts import ColorLegendView
from composeui.core._views.choices import NodeMark, name_mark
from composeui.core._views.files import (
    FORMULA_STARTS,
    _write_csv,
    escaped_formula,
    is_within_roots,
    path_of_text,
    text_of_path,
)
from composeui.core._views.navigation import (
    _check_route,
    _checked_query,
    address_of,
    follow_link,
)
from composeui.core.colorscale import ColorScale, LogSpacing, text_color
from composeui.core.model import Model, RefusedError
from composeui.core.reactivity import (
    set_value,
)
from composeui.core.renderer import MainRenderer, Renderer, RendererContainer
from composeui.core.signal import Signal, SignalNoArgs
from composeui.core.translation import (
    T,
    Translate,
    translate_again,
)
from composeui.core.webwidget import WebCell

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from attrs import AttrsInstance

    from composeui.core.jobs import Job, Jobs


class SelectionMode(enum.Enum):
    """How many of a table's rows the user can select."""

    #: one row at most: selecting another row replaces it
    SINGLE = enum.auto()
    #: any number of rows: selecting a row adds it, and selecting it again removes it
    MULTIPLE = enum.auto()


class ClickAction(enum.Enum):
    """What a click on a row's cell that edits or clicks nothing does, beside selecting it.

    The backends' choice, from `activates_on_click` and `expands_on_click` (see
    `click_action`): a double click then doesn't do it again, nor open the row.
    """

    #: nothing more: a double click opens the row
    NONE = enum.auto()
    #: it opens the row (`row_activated`)
    ACTIVATE = enum.auto()
    #: it expands or collapses the row's detail, if it has one
    EXPAND = enum.auto()


class _RangeStart(NamedTuple):
    """The row that the user's last click added or removed: a Shift+click's range starts there."""

    #: its index in `TableMixin.rows`, or its position in a `SourceTableView`'s order
    row: int
    #: whether the click added it: the range is then added too, or else removed
    adds: bool


def click_action(*, activates: bool, expands: bool) -> ClickAction:
    """Get what a click on a row does, from the table's `activates_on_click` and expansion."""
    if activates:
        return ClickAction.ACTIVATE
    return ClickAction.EXPAND if expands else ClickAction.NONE


def shown_positions(shown_rows: Sequence[int], rows: Sequence[int]) -> list[int]:
    """Get where `rows` show among `shown_rows`, in order; nothing for a row that is hidden."""
    positions = {row: position for position, row in enumerate(shown_rows)}
    return sorted(positions[row] for row in rows if row in positions)


def filterable_headers(headers: Sequence[str], columns: Sequence[int]) -> list[tuple[int, str]]:
    """Get the position and the header of each of `columns`, as a filter bar lists them."""
    return [(column, headers[column]) for column in columns if column < len(headers)]


def filter_chips(
    headers: Sequence[str], filters: Mapping[int, str], chip: Callable[[int], str]
) -> list[tuple[int, str, str, str]]:
    """Get each of `filters` as a filter bar shows it: as `SourceTableByPosition.chips`."""
    return [
        (column, chip(column), text, headers[column])
        for column, text in sorted(filters.items())
        if column < len(headers)
    ]


def rows_count(texts: Mapping[str, str], shown: int, total: int) -> str:
    """Count the rows shown, in the words of `texts`; "" while the filters hide none."""
    return "" if shown == total else texts.get("count", "").format(shown=shown, total=total)


def replace_cell(rows: list[list[str]], row: int, column: int, text: str) -> list[list[str]]:
    """Return `rows` with `text` in a cell, as new lists: a row short of it is filled with ""."""
    cells = [*rows[row], *[""] * (column + 1 - len(rows[row]))]
    cells[column] = text
    return [*rows[:row], cells, *rows[row + 1 :]]


def _parse_bool(text: Any, _type: type) -> bool:
    if isinstance(text, str) and text.lower() in ("true", "false"):
        return text.lower() == "true"
    msg = f"{text!r} isn't a boolean"
    raise ValueError(msg)


#: parses a cell's text into a record's field; strict about booleans, which
#: ``bool("False")`` would make true
#: the longest duration read: the frames' libraries refuse a longer one in a filter
_MAX_DURATION = datetime.timedelta(microseconds=2**63 - 1)
#: what the log says of a saved filter that a table no longer takes: no longer filtered, or
#: its text no longer fits the column
_FILTER_LEFT_OUT = "Cannot restore %s's filter on %r: the table doesn't take it"
#: what the log says of saved selected rows or ids that a table no longer takes
_SELECTION_LEFT_OUT = "Cannot restore all of %s.%s: %d of the %d saved are kept"
_DURATION_TEXT = re.compile(
    r"(-?)(?:([0-9]+)d)?\s*(?:([0-9]+)h)?\s*(?:([0-9]+)m)?\s*(?:([0-9]+(?:\.[0-9]*)?)s)?"
)


def _duration_text(duration: datetime.timedelta) -> str:
    """Write a duration in full with its units, such as ``1d 2h 30m`` or ``-1.5s``."""
    magnitude = abs(duration)
    hours, rest = divmod(magnitude.seconds, 3600)
    minutes, seconds = divmod(rest, 60)
    fraction = f"{magnitude.microseconds:06d}".rstrip("0")
    second_text = f"{seconds}.{fraction}" if fraction != "" else str(seconds)
    parts = [
        f"{value}{unit}"
        for value, unit in ((magnitude.days, "d"), (hours, "h"), (minutes, "m"))
        if value != 0
    ]
    if second_text != "0" or len(parts) == 0:
        parts.append(f"{second_text}s")
    return f"{'-' if duration < datetime.timedelta(0) else ''}{' '.join(parts)}"


def _parse_duration(value: Any, _type: Any = None) -> datetime.timedelta:
    """Read a duration as a cell shows it (``1d 2h 30m``), or a number of seconds."""
    text = str(value).strip()
    match = _DURATION_TEXT.fullmatch(text)
    try:
        if match is None or text in ("", "-"):
            duration = datetime.timedelta(seconds=float(text))
        else:
            sign, days, hours, minutes, seconds = match.groups()
            duration = datetime.timedelta(
                days=int(days or 0),
                hours=int(hours or 0),
                minutes=int(minutes or 0),
                seconds=float(seconds or 0),
            )
            duration = -duration if sign == "-" else duration
    except OverflowError as error:
        raise ValueError(text) from error
    if abs(duration) > _MAX_DURATION:
        raise ValueError(text)
    return duration


CONVERTER.register_unstructure_hook(datetime.timedelta, _duration_text)
CONVERTER.register_structure_hook(datetime.timedelta, _parse_duration)
_CELL_CONVERTER = CONVERTER.copy()
_CELL_CONVERTER.register_structure_hook(bool, _parse_bool)


class FilterProblem(enum.Enum):
    """Why a filter's text doesn't parse (see `parse_filter`)."""

    #: nothing typed
    EMPTY = enum.auto()
    #: not a number, for a number column
    NOT_A_NUMBER = enum.auto()
    #: not a date, for a date column
    NOT_A_DATE = enum.auto()
    #: neither true nor false, for a boolean column
    NOT_A_BOOLEAN = enum.auto()
    #: a range whose start is after its end
    REVERSED_RANGE = enum.auto()
    #: not a valid regular expression, for a text column's ``/pattern/``
    NOT_A_PATTERN = enum.auto()
    #: a ``/pattern/`` while ``COMPOSEUI_FILTER_PATTERNS`` turns regular expressions off
    PATTERNS_OFF = enum.auto()


class FilterError(ValueError):
    """A filter's text that doesn't parse: `problem` says why (see `TableMixin.filter_error`)."""

    def __init__(self, problem: FilterProblem, text: str) -> None:
        super().__init__(f"{text!r}: {problem.name.lower().replace('_', ' ')}")
        self.problem = problem
        self.text = text


class FilterOperator(enum.Enum):
    """How a filter compares a cell with its value."""

    CONTAINS = "contains"
    NOT_CONTAINS = "!"
    TEXT_EQUAL = "=text"
    TEXT_NOT_EQUAL = "!=text"
    STARTS_WITH = "start*"
    ENDS_WITH = "*end"
    MATCHES = "/regex/"
    EMPTY = "empty"
    EQUAL = "="
    NOT_EQUAL = "!="
    LESS = "<"
    LESS_OR_EQUAL = "<="
    GREATER = ">"
    GREATER_OR_EQUAL = ">="
    RANGE = ".."


#: the comparisons a filter's text starts with, the longer before their prefixes
_COMPARISONS = (
    FilterOperator.GREATER_OR_EQUAL,
    FilterOperator.LESS_OR_EQUAL,
    FilterOperator.NOT_EQUAL,
    FilterOperator.GREATER,
    FilterOperator.LESS,
    FilterOperator.EQUAL,
)


#: each comparison, as a function of a cell's value and the filter's
_COMPARE: Mapping[FilterOperator, Callable[[Any, Any], Any]] = {
    FilterOperator.EQUAL: operator.eq,
    FilterOperator.NOT_EQUAL: operator.ne,
    FilterOperator.LESS: operator.lt,
    FilterOperator.LESS_OR_EQUAL: operator.le,
    FilterOperator.GREATER: operator.gt,
    FilterOperator.GREATER_OR_EQUAL: operator.ge,
}


#: each text comparison, as a function of the filter's value and a cell's text
_TEXT_MATCHES: Mapping[FilterOperator, Callable[[Any, str], Any]] = {
    FilterOperator.CONTAINS: lambda value, text: value in text.casefold(),
    FilterOperator.NOT_CONTAINS: lambda value, text: value not in text.casefold(),
    FilterOperator.TEXT_EQUAL: lambda value, text: text.casefold() == value,
    FilterOperator.TEXT_NOT_EQUAL: lambda value, text: text.casefold() != value,
    FilterOperator.STARTS_WITH: lambda value, text: text.casefold().startswith(value),
    FilterOperator.ENDS_WITH: lambda value, text: text.casefold().endswith(value),
    FilterOperator.MATCHES: lambda value, text: value.search(text) is not None,
}


@attrs.frozen
class Filter:
    """A column's filter, parsed from the text the user typed (see `parse_filter`)."""

    operator: FilterOperator
    #: the text a cell is compared with (casefolded), a compiled regular expression, or
    #: the value a cell's is compared with
    value: Any = None
    #: a range's end
    upper: Any = None
    #: a text's filter typed in ASCII characters alone, which SQLite folds as Python does
    #: (see `SqliteSource`)
    typed_ascii: bool = True
    #: a text's filter as typed, before casefolding, which a frame's library lowers as it
    #: lowers the cells (see `DataFrameSource`); `None` lowers `value`
    typed: Optional[str] = None

    def matches(self, value: Any, text: Optional[str] = None) -> bool:
        """Tell whether a cell passes: its value (its text in a text column) and its text.

        Without `text`, the filter writes the cell's text from `value`, as a cell shows it,
        and only when its operator reads the text.
        """
        if self.operator is FilterOperator.EMPTY:
            return value is None or (_cell_text(value) if text is None else text) == ""
        if self.operator in _TEXT_MATCHES:
            text = _cell_text(value) if text is None else text
            return bool(_TEXT_MATCHES[self.operator](self.value, text))
        if value is None:
            return False
        try:
            return self._compares(value)
        except TypeError:  # a value of another type, e.g. the column's since changed
            return False

    def _compares(self, value: Any) -> bool:
        if self.operator is FilterOperator.RANGE:
            return bool(self.value <= value <= self.upper)
        return bool(_COMPARE[self.operator](value, self.value))


class ColumnKind(enum.Enum):
    """What a column's cells hold, which sets how they sort and filter."""

    TEXT = enum.auto()
    NUMBER = enum.auto()
    DATE = enum.auto()
    BOOLEAN = enum.auto()


#: the origins of an optional type: ``Optional[X]``, and ``X | None`` since Python 3.10
_UNIONS = (Union, getattr(types, "UnionType", Union))


def _without_none(field_type: Any) -> Any:
    """Get `field_type` without its None, if optional: ``Optional[X]`` or ``X | None``."""
    others = [arg for arg in get_args(field_type) if arg is not type(None)]
    if get_origin(field_type) in _UNIONS and len(others) == 1:
        return others[0]
    return field_type


def column_kind(field_type: Any) -> ColumnKind:
    """Get the kind of a column showing a field of `field_type` (`Optional` or not)."""
    field_type = _without_none(field_type)
    if field_type is bool:
        return ColumnKind.BOOLEAN
    if field_type in (int, float, decimal.Decimal, datetime.timedelta):
        return ColumnKind.NUMBER
    if field_type in (datetime.date, datetime.datetime):
        return ColumnKind.DATE
    return ColumnKind.TEXT


def has_range(field_type: Any) -> bool:
    """Tell whether a column of `field_type` has a range of numbers: an int, float or Decimal."""
    return _without_none(field_type) in (int, float, decimal.Decimal)


def finite_number(value: Any) -> Optional[float]:
    """Get `value` as a float if it's a finite number, else None: None, NaN, a bool, a text."""
    if isinstance(value, bool) or not isinstance(value, (numbers.Real, decimal.Decimal)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _parse_value(text: str, field_type: Any, kind: ColumnKind) -> Any:
    """Parse a filter's value as the column's field, the way an edit is parsed."""
    types = [arg for arg in get_args(field_type) if arg is not type(None)]
    base = types[0] if get_origin(field_type) is Union and len(types) == 1 else field_type
    problems = {
        ColumnKind.NUMBER: FilterProblem.NOT_A_NUMBER,
        ColumnKind.DATE: FilterProblem.NOT_A_DATE,
        ColumnKind.BOOLEAN: FilterProblem.NOT_A_BOOLEAN,
    }
    try:
        # as `_cell_text` writes a date: ISO, which the converter doesn't read
        if base is datetime.datetime:
            parsed = datetime.datetime.fromisoformat(text)
            if parsed.tzinfo is not None:  # raises at the ends of the calendar, without UTC
                parsed.astimezone(datetime.timezone.utc)
            return parsed
        if base is datetime.date:
            return datetime.date.fromisoformat(text)
        if base is decimal.Decimal:
            return decimal.Decimal(text)
        return _CELL_CONVERTER.structure(text, base)
    except (*_BAD_STATE_ERRORS, decimal.InvalidOperation) as error:
        raise FilterError(problems[kind], text) from error


#: environment variable that a deployed app sets to ``off`` to refuse the regular expressions
#: of filters: a crafted one can run for a long time in Python's ``re``, which no timeout
#: stops and which holds the GIL, so that every session of the process waits
FILTER_PATTERNS_VARIABLE = "COMPOSEUI_FILTER_PATTERNS"


def take_filter_patterns() -> bool:
    """Tell whether filters take regular expressions; a value nobody can read is an error."""
    setting = os.environ.get(FILTER_PATTERNS_VARIABLE, "").strip().lower()
    if setting in ("", "on", "true", "1", "yes"):
        return True
    if setting in ("off", "false", "0", "no"):
        return False
    # a security setting: a typo mustn't leave the regular expressions on, unnoticed
    msg = f"{FILTER_PATTERNS_VARIABLE} must be off or on, not {setting!r}"
    raise ValueError(msg)


def as_pattern(text: str) -> str:
    """Write a regular expression as a text column's filter: between slashes."""
    return f"/{text}/"


def split_pattern(text: str) -> tuple[str, bool]:
    """Get a filter's text without its slashes, and whether it's a regular expression.

    The user writes a pattern without them, a toggle saying it is one (see `as_pattern`).
    """
    is_pattern = len(text) >= 2 and text.startswith("/") and text.endswith("/")  # noqa: PLR2004 (a clear button for two filters or more)
    return (text[1:-1], True) if is_pattern else (text, False)


def _parse_text(text: str) -> Filter:
    """Parse a text column's filter, its text stripped and neither empty nor ``=``.

    A regular expression (`as_pattern`) searches the cells (ignoring case), ``=kitchen``
    keeps the cells equal to the text and ``!=kitchen`` the others, ``!kit`` the cells not
    containing it, ``kit*`` those starting with it and ``*en`` those ending with it. Else
    the cells containing it.
    """
    pattern, is_pattern = split_pattern(text)
    if is_pattern:
        if not take_filter_patterns():
            raise FilterError(FilterProblem.PATTERNS_OFF, pattern)
        try:
            return Filter(FilterOperator.MATCHES, re.compile(pattern, re.IGNORECASE))
        except re.error as error:
            raise FilterError(FilterProblem.NOT_A_PATTERN, pattern) from error
    for prefix, comparison in (
        ("!=", FilterOperator.TEXT_NOT_EQUAL),
        ("=", FilterOperator.TEXT_EQUAL),
        ("!", FilterOperator.NOT_CONTAINS),
    ):
        if text.startswith(prefix) and len(text) > len(prefix):
            return _text_filter(comparison, text[len(prefix) :].strip())
    if len(text) > 1 and text.endswith("*") and not text.startswith("*"):
        return _text_filter(FilterOperator.STARTS_WITH, text[:-1])
    if len(text) > 1 and text.startswith("*") and not text.endswith("*"):
        return _text_filter(FilterOperator.ENDS_WITH, text[1:])
    return _text_filter(FilterOperator.CONTAINS, text.strip("*"))


def _text_filter(operator: FilterOperator, text: str) -> Filter:
    """Get the filter comparing the cells with `text`, ignoring any case (casefolded)."""
    return Filter(operator, text.casefold(), typed_ascii=text.isascii(), typed=text)


def parse_filter(text: str, field_type: Any = str) -> Filter:
    """Parse a filter's text for a column showing a field of `field_type`.

    In a text column, ignoring case: the cells that contain the text, or as `_parse_text`
    says (``=exact``, ``!=exact``, ``!not``, ``start*``, ``*end``, ``/regex/``). In a
    number, a date or a duration column (``1d 2h`` or seconds): a comparison (``>20``, ``>=20``,
    ``<20``, ``<=20``, ``!=20``). Or a range (``18..24``, both ends included), or a bare
    value, which means ``=``. In a boolean column: ``true`` or ``false``. In any column:
    ``=`` alone, for the empty cells. Raise `FilterError` when the text doesn't parse, or for
    a ``/regex/`` when the ``COMPOSEUI_FILTER_PATTERNS`` environment variable is ``off``.
    """
    text = text.strip()
    if text == "":
        raise FilterError(FilterProblem.EMPTY, text)
    if text == "=":
        return Filter(FilterOperator.EMPTY)
    kind = column_kind(field_type)
    if kind is ColumnKind.TEXT:
        return _parse_text(text)
    if kind is ColumnKind.BOOLEAN:
        return Filter(FilterOperator.EQUAL, _parse_value(text, field_type, kind))
    for comparison in _COMPARISONS:
        if text.startswith(comparison.value):
            value = text[len(comparison.value) :].strip()
            return Filter(comparison, _parse_value(value, field_type, kind))
    if ".." in text:
        lower, _, upper = (part.strip() for part in text.partition(".."))
        range_filter = Filter(
            FilterOperator.RANGE,
            _parse_value(lower, field_type, kind),
            _parse_value(upper, field_type, kind),
        )
        try:
            is_reversed = range_filter.value > range_filter.upper
        except TypeError as error:  # a time zone at one end only
            raise FilterError(FilterProblem.NOT_A_DATE, text) from error
        if is_reversed:
            raise FilterError(FilterProblem.REVERSED_RANGE, text)
        return range_filter
    return Filter(FilterOperator.EQUAL, _parse_value(text, field_type, kind))


class CellKind(enum.Enum):
    """What the cells of a column show (see `CellWidget`)."""

    #: a check box, checked when the cell's text is "true", ignoring case
    CHECK_BOX = enum.auto()
    #: a combobox of `CellWidget.options`, showing the cell's text
    COMBOBOX = enum.auto()
    #: the cell's text, then a button
    BUTTON = enum.auto()
    #: the cell's text as a link
    LINK = enum.auto()
    #: a file's path, then a "…" button picking one (see `CellWidget.file_path`)
    FILE_PATH = enum.auto()
    #: a folder's path, then a "…" button picking one (see `CellWidget.folder_path`)
    FOLDER_PATH = enum.auto()
    #: a path to save a file to, then a "…" button picking one (see `CellWidget.save_path`)
    SAVE_PATH = enum.auto()
    #: a path picked as the row's kind says, by another cell (see `CellWidget.path_by`)
    PATH_BY_KIND = enum.auto()

    @property
    def is_path(self) -> bool:
        """Tell whether its "…" button picks a path: a file's, a folder's, or one to save to."""
        return self in (CellKind.FILE_PATH, CellKind.FOLDER_PATH, CellKind.SAVE_PATH)


def reports_click(kind: CellKind) -> bool:
    """Tell whether a click on a cell's widget is reported by `cell_clicked`; else it edits."""
    if kind is CellKind.BUTTON or kind is CellKind.LINK:
        return True
    if (
        kind is CellKind.CHECK_BOX
        or kind is CellKind.COMBOBOX
        or kind is CellKind.FILE_PATH
        or kind is CellKind.FOLDER_PATH
        or kind is CellKind.SAVE_PATH
        or kind is CellKind.PATH_BY_KIND
    ):
        return False
    assert_never(kind)


#: a check box cell's text, by whether it's checked, as `str` writes a boolean
CHECKED_TEXTS: Mapping[bool, str] = {True: "True", False: "False"}


def _to_texts(texts: Iterable[str]) -> tuple[str, ...]:
    return tuple(texts)


def _to_paths(paths: Iterable[Path]) -> tuple[Path, ...]:
    return tuple(paths)


def _to_extensions(extensions: Mapping[str, tuple[str, ...]]) -> dict[str, tuple[str, ...]]:
    return ItemDict(extensions, "CellWidget.extensions")


def _to_editors(editors: Mapping[str, CellWidget]) -> dict[str, CellWidget]:
    return ItemDict(editors, "CellWidget.editors")


def _to_query_columns(columns: Mapping[str, int]) -> dict[str, int]:
    owner = "CellWidget.query_columns"
    return ItemDict(_checked_query(columns, owner), owner)


@attrs.frozen
class CellWidget:
    """A widget in each cell of a table's column, by `TableMixin.cell_widgets`.

    A check box and a combobox edit their cell when the column is in `editable_columns`.
    Then `cell_edited` emits the new text, as for a typed edit; a check box's text comes
    from `CHECKED_TEXTS`. Else they only show the cell's text. A button and a link emit
    `cell_clicked`, and the user never types in their cells. A link with a `route` shows
    that page of the app's router first, as a `LinkView` does, with a query of the row's
    cells (`query_columns`): ``CellWidget.link("runs", {"run": 0})`` links each row to the
    page of its run, by the id in its first column. A table whose `TableMixin.link_query`
    is overridden takes the query from it instead, e.g. from a record's field that no
    column shows. On the web, it opens in a new tab too.

    A file path cell is typed in, and its "…" button picks a file, as `FilePathInputView`'s
    does: the toolkit's file dialog on Qt and Textual, an upload on the web, whose copy the
    session keeps while a cell holds its path. `cell_edited` then emits the file's path.
    With `upload_folder`, the web keeps the upload in that folder instead, as the app's
    own file, unless no cell holds its path once the edit is over, e.g. refused.
    Its button is enabled only in an editable column. With `server_roots`, the web lists
    the server's files in them instead, and refuses a path typed outside them: the cell
    keeps its text, and a notification says why. With `restrict_to_roots`, Qt and Textual
    refuse a path outside them too, typed or picked. With `normalize_text`, the cell takes
    the text it returns for the user's, e.g. a Windows path typed under WSL as the path of
    its Linux mount: `rows` and `cell_edited` hold it. A folder path cell and a save path cell
    pick as `FolderPathInputView` and `SavePathInputView` do: on the web, without
    `server_roots`, their path is typed, and they have no button. With `base_folder`, a
    relative path names a path in that folder, and a path picked in it shows relative to
    it, as in a path field.

    `path_by` picks the widget of each cell by the row's kind: the text of another cell of
    the row. When the user changes that cell, the path cell's widget follows.
    """

    kind: CellKind
    #: a combobox's choices, the texts its cells take
    options: tuple[str, ...] = attrs.field(default=(), converter=_to_texts)
    #: a button's text; a file path button's name, as a tooltip and a screen reader show it
    text: str = "\u2026"
    #: whether a check box column's header has a box checking or unchecking every shown row
    check_all: bool = False
    #: the file types a file path's dialog offers, by name: ``{"CSV": (".csv",)}``; on the
    #: web, a file of another type is refused
    extensions: dict[str, tuple[str, ...]] = attrs.field(
        factory=dict[str, tuple[str, ...]], converter=_to_extensions, hash=False
    )
    #: the folders of the server whose files a file path's "…" lists on the web, rather
    #: than uploading a copy; on Qt and Textual, the dialog opens in the first one while
    #: the cell is empty, and the user can leave it (see `FilePathInputMixin.server_roots`)
    server_roots: tuple[Path, ...] = attrs.field(default=(), converter=_to_paths)
    #: whether a path cell keeps to `server_roots` on Qt and Textual too, as on the web:
    #: a path outside them, typed or picked, is refused with a notification
    restrict_to_roots: bool = False
    #: rewrites the text the user types or picks in a path cell, once, before the roots are
    #: checked: the cell takes the text it returns, relative to `base_folder` if it is; a
    #: `ValueError` refuses the edit, its message notified. Never applied to the app's rows
    normalize_text: Optional[Callable[[str], str]] = None
    #: the folder of a path cell's relative path (see `PathInputMixin.base_folder`)
    base_folder: Optional[Path] = None
    #: the folder that keeps a file path's upload on the web (see
    #: `FilePathInputMixin.upload_folder`)
    upload_folder: Optional[Path] = None
    #: whether a save path's user agrees to replace a file that exists, before it's picked
    confirms_overwrite: bool = True
    #: for `path_by`: the column of the row's kind, and the path widget of each kind
    kind_column: int = 0
    editors: dict[str, CellWidget] = attrs.field(
        factory=dict[str, "CellWidget"], converter=_to_editors, hash=False
    )
    #: the route of a link's page, as `LinkView.route`; none for a link that only clicks
    route: str = attrs.field(default="", validator=[_check_route])
    #: a link's query, by its keys: the column of the row's cell that holds each value
    query_columns: dict[str, int] = attrs.field(
        factory=dict[str, int], converter=_to_query_columns, hash=False
    )

    def translated(self, translate: Translate) -> CellWidget:
        """Get it with a button's text translated again, if it's `TranslatedText`."""
        text = translate_again(self.text, translate)
        editors = {kind: editor.translated(translate) for kind, editor in self.editors.items()}
        if text is self.text and all(editors[kind] is self.editors[kind] for kind in editors):
            return self
        return attrs.evolve(self, text=text, editors=editors)

    def for_row(self, cells: Sequence[str]) -> Optional[CellWidget]:
        """Get the widget of a cell of the row `cells`: for `path_by`, its kind's, if any.

        A kind's widget without a `base_folder`, an `upload_folder` or a `normalize_text`
        takes this one's, and keeps to its roots with this one's `restrict_to_roots` too.
        """
        if self.kind is not CellKind.PATH_BY_KIND:
            return self
        kind = cells[self.kind_column] if self.kind_column < len(cells) else ""
        editor = self.editors.get(kind)
        if editor is None:
            return None
        inherited: dict[str, Any] = {
            name: getattr(self, name)
            for name in ("base_folder", "upload_folder", "normalize_text")
            if getattr(editor, name) is None and getattr(self, name) is not None
        }
        if self.restrict_to_roots and not editor.restrict_to_roots:
            inherited["restrict_to_roots"] = True
        # most rows: the editor itself, not a copy made for each cell drawn
        return attrs.evolve(editor, **inherited) if inherited else editor

    def path(self, text: str) -> Path:
        """Get the path a path cell's `text` names: from `base_folder` if relative."""
        return path_of_text(text.strip(), self.base_folder)

    def path_text(self, path: Path) -> str:
        """Get the text a path cell shows for `path`: relative to `base_folder` when inside it."""
        return text_of_path(path, self.base_folder)

    def start_folder(self) -> Optional[Path]:
        """Get the folder a path cell's dialog opens in while it's empty, if any.

        `base_folder`, else the first of `server_roots`.
        """
        if self.base_folder is not None:
            return self.base_folder.expanduser()
        return self.server_roots[0] if self.server_roots else None

    @classmethod
    def check_box(cls, *, check_all: bool = False) -> CellWidget:
        return cls(CellKind.CHECK_BOX, check_all=check_all)

    @classmethod
    def combobox(cls, options: Iterable[str] = ()) -> CellWidget:
        return cls(CellKind.COMBOBOX, _to_texts(options))

    @classmethod
    def button(cls, text: str = "\u2026") -> CellWidget:
        return cls(CellKind.BUTTON, text=text)

    @classmethod
    def link(cls, route: str = "", query_columns: Optional[Mapping[str, int]] = None) -> CellWidget:
        return cls(CellKind.LINK, route=route, query_columns=dict(query_columns or {}))

    def query(self, cells: Sequence[str]) -> dict[str, str]:
        """Get a link's query in the row `cells`: an empty value for a column it lacks."""
        return {
            key: cells[column] if column < len(cells) else ""
            for key, column in self.query_columns.items()
        }

    @classmethod
    def file_path(  # noqa: PLR0913 (a path cell's options, each by its name)
        cls,
        extensions: Optional[dict[str, tuple[str, ...]]] = None,
        text: str = T("Choose a file"),
        server_roots: Iterable[Path] = (),
        base_folder: Optional[Path] = None,
        upload_folder: Optional[Path] = None,
        *,
        restrict_to_roots: bool = False,
        normalize_text: Optional[Callable[[str], str]] = None,
    ) -> CellWidget:
        return cls(
            CellKind.FILE_PATH,
            text=text,
            extensions=dict(extensions or {}),
            server_roots=_to_paths(server_roots),
            restrict_to_roots=restrict_to_roots,
            normalize_text=normalize_text,
            base_folder=base_folder,
            upload_folder=upload_folder,
        )

    @classmethod
    def folder_path(
        cls,
        text: str = T("Choose a folder"),
        server_roots: Iterable[Path] = (),
        base_folder: Optional[Path] = None,
        *,
        restrict_to_roots: bool = False,
        normalize_text: Optional[Callable[[str], str]] = None,
    ) -> CellWidget:
        return cls(
            CellKind.FOLDER_PATH,
            text=text,
            server_roots=_to_paths(server_roots),
            restrict_to_roots=restrict_to_roots,
            normalize_text=normalize_text,
            base_folder=base_folder,
        )

    @classmethod
    def save_path(  # noqa: PLR0913 (a path cell's options, each by its name)
        cls,
        extensions: Optional[dict[str, tuple[str, ...]]] = None,
        text: str = T("Save as"),
        server_roots: Iterable[Path] = (),
        base_folder: Optional[Path] = None,
        *,
        confirms_overwrite: bool = True,
        restrict_to_roots: bool = False,
        normalize_text: Optional[Callable[[str], str]] = None,
    ) -> CellWidget:
        """Get a save path cell: picking a file that exists asks first, nothing is written."""
        return cls(
            CellKind.SAVE_PATH,
            text=text,
            extensions=dict(extensions or {}),
            server_roots=_to_paths(server_roots),
            restrict_to_roots=restrict_to_roots,
            normalize_text=normalize_text,
            base_folder=base_folder,
            confirms_overwrite=confirms_overwrite,
        )

    @classmethod
    def path_by(  # noqa: PLR0913 (a path cell's options, each by its name)
        cls,
        kind_column: int,
        editors: Mapping[str, CellWidget],
        base_folder: Optional[Path] = None,
        upload_folder: Optional[Path] = None,
        *,
        restrict_to_roots: bool = False,
        normalize_text: Optional[Callable[[str], str]] = None,
    ) -> CellWidget:
        """Get a path cell whose widget is that of the row's kind, the text of `kind_column`.

        `editors` are file, folder or save path widgets, by kind. A row whose kind has none
        shows a plain cell. `base_folder`, `upload_folder` and `normalize_text` are those of
        the widgets that have none. With `restrict_to_roots`, each widget keeps to its own
        `server_roots`.
        """
        for kind, editor in editors.items():
            if not editor.kind.is_path:
                msg = f"Cannot pick a path for the kind {kind!r} with a {editor.kind.name} cell."
                raise ValueError(msg)
        return cls(
            CellKind.PATH_BY_KIND,
            text="",
            kind_column=kind_column,
            editors=dict(editors),
            restrict_to_roots=restrict_to_roots,
            normalize_text=normalize_text,
            base_folder=base_folder,
            upload_folder=upload_folder,
        )


@attrs.frozen
class CellStyle:
    """How a table's cell looks, by `TableMixin.cell_styles`: plain by default."""

    def _check_background(self, _attribute: attrs.Attribute[Any], color: Optional[str]) -> None:
        if color is not None and _COLOR_PATTERN.fullmatch(color) is None:
            msg = f"Cannot color a cell's background {color!r}: give it as #rrggbb."
            raise ValueError(msg)

    def _check_row_span(self, _attribute: attrs.Attribute[Any], row_span: int) -> None:
        if row_span < 1:
            msg = f"Cannot make a cell span {row_span} rows: it spans 1 at least."
            raise ValueError(msg)

    #: its color, as #rrggbb, the same in every theme, e.g. red for NaN; its text is
    #: black or white, whichever reads on it (`text_color`)
    background: Optional[str] = attrs.field(default=None, validator=[_check_background])
    #: False: grayed, and never edited, even in an editable column: its widget is disabled
    is_enabled: bool = True
    #: a mark before its text, e.g. a warning, named by the table's `mark_text`
    mark: Optional[NodeMark] = None
    #: its text in a badge of the tone's color, e.g. a run's state; not on a cell with a
    #: widget
    badge: Optional[Tone] = None
    #: how many rows it covers, its own and those under it, which show nothing in its
    #: column; only while the table shows them right under it, unsorted and unfiltered
    row_span: int = attrs.field(default=1, validator=[_check_row_span])

    @property
    def text_color(self) -> Optional[str]:
        """Get the color of the text on `background`, black or white; None without one."""
        return None if self.background is None else text_color(self.background)


def _range_used(
    scale: ColorScale, found: Optional[tuple[float, float]]
) -> Optional[tuple[float, float]]:
    """Get the range a column colors by: the scale's own ends, else those of its numbers.

    An end of the scale's own past the numbers' other end wins: the range is then a value.
    """
    low = scale.low if scale.low is not None else None if found is None else found[0]
    high = scale.high if scale.high is not None else None if found is None else found[1]
    if low is None or high is None:
        return None
    if low > high:
        low, high = (low, low) if scale.low is not None else (high, high)
    return low, high


def _fill_legend(
    legend: ColorLegendView, scale: ColorScale, span: Optional[tuple[float, float]]
) -> None:
    legend.scale = scale
    legend.low, legend.high = (None, None) if span is None else span


#: a cell without a style of its own
PLAIN_CELL = CellStyle()


@attrs.frozen
class HeaderGroup:
    """A header over several columns, on a row above theirs, by `TableMixin.header_groups`.

    E.g. "Coordinates" over "Standard space" and "Physical space".
    """

    text: str
    #: its first column
    column: int
    #: how many columns it covers, from `column` on
    column_count: int

    def translated(self, translate: Translate) -> HeaderGroup:
        """Get it with its text translated again, if it's `TranslatedText`."""
        text = translate_again(self.text, translate)
        return self if text is self.text else attrs.evolve(self, text=text)

    def covers(self, column: int) -> bool:
        return self.column <= column < self.column + self.column_count


#: the milliseconds a table's filter bar waits after the last key typed in its search
#: before it searches: one search for a word, not one per letter (Enter searches at once).
#: On the web, a table's search waits 300 ms too, the pause of every text field
SEARCH_DELAY_MS = 300

#: the text of a table's filter bar, which the renderers show
FILTER_TEXTS: Mapping[str, str] = {
    "search": T("Search"),
    "clear_search": T("Clear the search"),
    "add_filter": T("+ Filter"),
    "column": T("Column"),
    "value": T("Value"),
    "add": T("Add"),
    "clear": T("Clear"),
    "count": T("{shown} of {total}"),
    "no_match": T("No rows match the filters"),
    "remove": T("Remove the filter on {header}"),
    "edit": T("Edit the filter on {header}"),
    "chip": T("{header}: {filter}"),
    "chip_pattern": T("{header} matches {filter}"),
    "pattern": T("Regular expression"),
}

#: the texts of the web's list of the server's files, for a table's file path cells
FILE_TEXTS: Mapping[str, str] = {
    "parent_folder": T("Parent folder"),
    "cancel": T("Cancel"),
    "unreadable_folder": T("This folder can't be read."),
    "partial_folder": T("This folder holds too many items to list them all: type the file's path."),
    "outside_roots": T("Can't take {path}: it isn't in the folders this column lists."),
    "choose_folder": T("Choose this folder"),
    "file_name": T("File name"),
    "save": T("Save"),
    "replace_question": T("{name} already exists. Replace it?"),
    "replace": T("Replace"),
}

_ItemT = TypeVar("_ItemT")


def _sorted_by(
    items: Sequence[_ItemT],
    value: Callable[[_ItemT], Any],
    text: Callable[[_ItemT], str],
    *,
    is_text: bool,
    descending: bool,
) -> list[_ItemT]:
    """Sort `items` stably by `value`: text by `str.casefold`, empty cells last.

    Values that don't compare (e.g. a column's type since changed) sort by their `text`.
    """

    def key(item: _ItemT) -> Any:
        cell = value(item)
        if cell is None or cell == "":
            return None
        return cell.casefold() if is_text else cell

    keyed = [(item, key(item)) for item in items]
    present = [(item, cell) for item, cell in keyed if cell is not None]
    try:
        ordered = sorted(present, key=operator.itemgetter(1), reverse=descending)
    except TypeError:
        ordered = sorted(present, key=lambda pair: text(pair[0]).casefold(), reverse=descending)
    return [item for item, _ in ordered] + [item for item, cell in keyed if cell is None]


def _filter_error(tr: Callable[[str], str], text: str, field_type: Any) -> Optional[str]:
    """Say why `text` can't filter a column of `field_type`, translated by `tr`; None if it can."""
    try:
        parse_filter(text, field_type)
    except FilterError as error:
        messages = {
            FilterProblem.EMPTY: tr("Type a value to filter by"),
            FilterProblem.NOT_A_NUMBER: tr('"{text}" isn\'t a number'),
            FilterProblem.NOT_A_DATE: tr('"{text}" isn\'t a date, as 2024-01-31'),
            FilterProblem.NOT_A_BOOLEAN: tr('"{text}" isn\'t true or false'),
            FilterProblem.REVERSED_RANGE: tr("The range's start is after its end"),
            FilterProblem.NOT_A_PATTERN: tr('"{text}" isn\'t a valid regular expression'),
            FilterProblem.PATTERNS_OFF: tr("This app doesn't accept regular expressions"),
        }
        return messages[error.problem].format(text=error.text)
    return None


def _filter_placeholder(tr: Callable[[str], str], field_type: Any, *, is_pattern: bool) -> str:
    """Hint at what filters a column of `field_type`: a regular expression, or else text."""
    kind = column_kind(field_type)
    if is_pattern and kind is ColumnKind.TEXT:
        return tr("a regular expression, as Room [1-3]")
    if datetime.timedelta in (field_type, *get_args(field_type)):
        return tr(">=1d 2h, 1m..90m")
    if kind is ColumnKind.NUMBER:
        return tr(">=20, 18..24")
    if kind is ColumnKind.DATE:
        return tr(">=2024-01-31")
    if kind is ColumnKind.BOOLEAN:
        return tr("true or false")
    return tr("contains, =exact, start*, !not")


def _filter_chip(texts: Mapping[str, str], header: str, typed: str, *, takes_pattern: bool) -> str:
    """Show a filter as its chip does: its column's header, then the text typed.

    Apart, as a label and its value: the header isn't part of what's typed. A regular
    expression without its slashes: "Room matches Room [1-3]".
    """
    text, is_pattern = split_pattern(typed)
    if is_pattern and takes_pattern:
        chip = texts.get("chip_pattern", "{header} {filter}")
    else:
        chip, text = texts.get("chip", "{header}: {filter}"), typed
    return chip.format(header=header, filter=text)


#: the fields that say how a table sorts, which its headers' arrow shows
_ORDER_FIELDS = ("sort_column", "sort_descending")


def _store(view: View, attribute: attrs.Attribute[Any], value: Any) -> None:
    """Set `view`'s attribute, then notify its renderer: it shows the view as it now is.

    While the renderer takes the user's change, its widget already shows that field. The order
    is the exception: a callback can sort the table as it answers a search.
    """
    old = getattr(view, attribute.name)
    set_value(view, attribute.name, value)
    renderer = view.renderer
    if (
        old != value
        and isinstance(renderer, (Renderer, RendererContainer))
        and (attribute.name in _ORDER_FIELDS or not renderer.is_updating_state())
    ):
        renderer.refresh_attribute(attribute.name, value)


def _sort_value(value: Any) -> Any:
    """Get the value a field's cell sorts and filters by: an enum by its text, as shown."""
    return _cell_text(value) if isinstance(value, enum.Enum) else value


@define_view
class TableMixin:
    """A table of text: the app formats each cell itself.

    Each row has one cell per header. Assign new lists to update the table: changing a
    list in place doesn't reach the renderer. The user selects rows as `selection_mode`
    allows. `selected_rows` holds their indexes, and `selection_changed` emits them when
    the user changes them. With `SelectionMode.MULTIPLE`, Shift+click or Shift+Space
    selects the rows shown from the one clicked last, or deselects them if that click
    deselected it. New `rows` keep each selected row selected when they hold it exactly
    once, wherever it moved, and drop it otherwise. `row_activated` emits a row's index
    when the user opens it: a double click on a cell that doesn't edit or click, or Enter,
    which also selects it on Textual and the web. With `activates_on_click`, a click on
    such a cell selects the row and opens it, and the double click opens it once; a click
    with Ctrl or Shift only selects.

    The user edits the cells of the columns in `editable_columns` (none by default).
    `cell_edited` emits the row, the column and the new text while `rows` still holds the
    old text. Then the edit replaces its row in `rows`, and keeps the selection. To refuse
    or reformat the edit, or to show what it changed elsewhere, assign `rows` from the
    callback instead. The table shows these rows, and doesn't apply the edit on top. The
    edited row stays selected when they hold it as edited (e.g. renamed, then sorted), or
    else as it was (the edit refused). Raising `EditRefusedError` refuses the edit too,
    and the rows stay as they are, e.g. when the model refused the new text and changed
    nothing. A `RefusedError` caught by `View.refusing` in the callback does the same.
    To read the edited rows instead, connect `cell_edit_applied`: it emits the row, the
    column and the cell's text once `rows` holds the edit, and not for an edit refused or
    answered with other rows.

    A column of `cell_widgets` shows a widget in each cell (see `CellWidget`), whose click
    doesn't change the selection. A check box, a combobox or a file path edits the cell. A
    button or a link emits `cell_clicked` with its row and column. A check box column's
    header can check or uncheck every shown row (`check_all`), and each change is emitted
    as the user's edit. To give a cell a widget that its row decides, override
    `cell_widget`.

    The user sorts the rows by a column of `sortable_columns` (`sort_column`, ascending
    unless `sort_descending`). The user also searches the text of `filterable_columns`
    (`search`), and filters each of them (`filters`, the text typed, see `parse_filter`).
    The table shows `shown_rows`, which these compute. The indexes that the table emits or
    takes stay those of `rows`, whatever the order. A search or a filter that hides a
    selected row deselects it, and `selection_changed` emits. New `rows` keep the order,
    the search and the filters.

    Each cell of `cell_styles` looks as its `CellStyle` says: a background color, grayed
    and never edited, a mark, spanning the rows under it. Assign the styles with the rows
    they describe. They are by index in `rows`, so new rows keep the styles of the rows
    that were at their indexes. `header_groups` put a header over several columns, on a
    row above theirs. `row_headers` put a header before each row, e.g. the keys of a small
    key/value table of results.

    `row_menu` gives each row a menu of its entries, the `ActionView` and `SeparatorAction`
    fields of a `Menu`. A right click or the keyboard's menu key opens it on Qt, Shift+F10
    on Textual, and a "⋮" button at the end of the row on the web. `row_menu_opened` emits
    the row before the menu shows, so that its callbacks enable or disable the entries for
    it, and `menu_row` holds the row, for the entries' callbacks. New `rows` keep
    `menu_row` on its row when they hold it exactly once (a `RecordTableView` finds its
    record by `detail_key`), else they close the menu, and `menu_row` becomes None.
    """

    def _check_row_menu(self, _attribute: attrs.Attribute[Any], menu: Optional[Menu]) -> None:
        # what every backend shows in a row's list: no submenu, nor a file action, which
        # the web runs through a form of its own
        for entry in [] if menu is None else menu.children_views:
            if not isinstance(entry, (ActionView, SeparatorAction)) or isinstance(
                entry, (OpenFileAction, PickFileAction, SaveAction, SaveAsAction)
            ):
                msg = (
                    f"Cannot set {type(self).__name__}.row_menu: a row's menu holds ActionView"
                    f" and SeparatorAction entries, not a {type(entry).__name__}."
                )
                raise TypeError(msg)

    def _check_selected_rows(self, _attribute: attrs.Attribute[Any], rows: list[int]) -> None:
        name = type(self).__name__
        if any(not 0 <= row < len(self.rows) for row in rows):
            msg = f"Cannot set {name}.selected_rows to {rows}: the table has {len(self.rows)} rows."
            raise ValueError(msg)
        if len(set(rows)) != len(rows):
            msg = f"Cannot set {name}.selected_rows to {rows}: a row is selected twice."
            raise ValueError(msg)
        if self.selection_mode is SelectionMode.SINGLE and len(rows) > 1:
            msg = f"Cannot set {name}.selected_rows to {rows}: the table selects a single row."
            raise ValueError(msg)

    def _check_activates_on_click(self, _attribute: attrs.Attribute[Any], activates: bool) -> None:
        if activates and self.expands_on_click:
            msg = (
                f"Cannot set {type(self).__name__}.activates_on_click to True: a click expands"
                " the rows (expands_on_click). Set expands_on_click to False first."
            )
            raise ValueError(msg)

    def _check_expands_on_click(self, _attribute: attrs.Attribute[Any], expands: bool) -> None:
        if expands and self.activates_on_click:
            msg = (
                f"Cannot set {type(self).__name__}.expands_on_click to True: a click opens"
                " the rows (activates_on_click). Set activates_on_click to False first."
            )
            raise ValueError(msg)

    def _check_header_groups(
        self, _attribute: attrs.Attribute[Any], groups: list[HeaderGroup]
    ) -> None:
        name = type(self).__name__
        covered: set[int] = set()
        for group in groups:
            columns = set(range(group.column, group.column + group.column_count))
            if group.column < 0 or group.column_count < 1:
                msg = f"Cannot group {name}'s headers under {group.text!r}: it covers no column."
                raise ValueError(msg)
            if len(columns & covered) > 0:
                msg = (
                    f"Cannot group {name}'s headers under {group.text!r}: a column is in two"
                    " groups."
                )
                raise ValueError(msg)
            covered |= columns

    def _check_sort_column(self, _attribute: attrs.Attribute[Any], column: Optional[int]) -> None:
        if column is not None and not self._is_column(column, self.sortable_columns):
            name = type(self).__name__
            msg = f"Cannot sort {name} by column {column}: it isn't one of its sortable columns."
            raise ValueError(msg)

    def _check_filters(self, _attribute: attrs.Attribute[Any], filters: dict[int, str]) -> None:
        name = type(self).__name__
        for column, text in filters.items():
            if not self._is_column(column, self.filterable_columns):
                msg = (
                    f"Cannot filter {name} by column {column}: it isn't one of its filterable"
                    " columns."
                )
                raise ValueError(msg)
            parse_filter(text, self._column_type(column))

    def _reconcile_mode(
        self, attribute: attrs.Attribute[Any], mode: SelectionMode
    ) -> SelectionMode:
        """Keep only the first selected row when the table comes to select a single one."""
        self._range_start = None  # the click before the change starts no range
        if mode is SelectionMode.SINGLE and len(self.selected_rows) > 1:
            self.selected_rows = self.selected_rows[:1]
        return cast("SelectionMode", notify_renderer(cast("View", self), attribute, mode))

    def _reconcile_rows(
        self, attribute: attrs.Attribute[Any], rows: list[list[str]]
    ) -> list[list[str]]:
        """Move `selected_rows` to their rows in `rows` (or drop them), and notify the renderer."""
        renderer = cast("View", self).renderer
        if isinstance(renderer, (Renderer, RendererContainer)) and renderer.is_updating_state():
            # the user edited a cell: the selection stays on its rows, which may still move
            # or hide, as their cells sort or filter, and so does the menu's row
            set_value(self, "rows", rows)
            self._show_rows(self.selected_rows, force=False)
            return rows
        edited = self._edited_rows if self._edited_rows is not None else self.rows
        # each selected row as edited, then as it was, and the menu's row the same way
        selected = [(edited[row], self.rows[row]) for row in self.selected_rows]
        menu = self.menu_row
        menu_cells = [] if menu is None else [(edited[menu], self.rows[menu])]
        # unshown until the rows are: the renderer shows the selection with them
        set_value(self, "selected_rows", [])
        self._range_start = None  # an index of the old rows
        self._rows_version += 1
        rows = notify_renderer(cast("View", self), attribute, rows)
        set_value(self, "rows", rows)
        # where each selected row's cells are in `rows`, -1 when there are several: one pass
        # over the rows, rather than a search of every selected row
        wanted = {tuple(cells) for candidates in [*selected, *menu_cells] for cells in candidates}
        places: dict[tuple[str, ...], int] = {}
        if wanted:
            for index, cells in enumerate(rows):
                key = tuple(cells)
                if key in wanted:
                    places[key] = -1 if key in places else index
        found: set[int] = set()
        for candidates in selected:
            held = [places.get(tuple(cells), -1) for cells in candidates]
            found.update([place for place in held if place >= 0][:1])
        if menu is not None:
            held = [places.get(tuple(cells), -1) for cells in menu_cells[0]]
            moved = next((place for place in held if place >= 0), None)
            # before the rows show: the renderer closes the menu of a row gone
            self._set_menu_row(self._moved_menu_row(moved))
        # forced: the web draws the rows again, even the same ones, with their links' addresses
        self._show_rows(sorted(found), force=True)
        return rows

    def _reconcile_sortable(self, attribute: attrs.Attribute[Any], columns: list[int]) -> list[int]:
        """Stop sorting by a column no longer sortable, and notify the renderer."""
        self._store(attribute, columns)
        if self.sort_column is not None and self.sort_column not in columns:
            self.sort_column = None
        return columns

    def _reconcile_filterable(
        self, attribute: attrs.Attribute[Any], columns: list[int]
    ) -> list[int]:
        """Drop the filters of columns no longer filterable, and notify the renderer."""
        self._store(attribute, columns)
        if any(column not in columns for column in self.filters):
            self.filters = {
                column: text for column, text in self.filters.items() if column in columns
            }
        if len(columns) == 0 and self.search != "":
            self.search = ""  # nothing left to search
        return columns

    def _store(self, attribute: attrs.Attribute[Any], value: Any) -> None:
        """Set an attribute, then notify the renderer: it shows the view as it now is."""
        _store(cast("View", self), attribute, value)

    def _restyle(self, attribute: attrs.Attribute[Any], value: Any) -> Any:
        """Set how the table looks, and notify the renderer, which shows it with the rows."""
        self._store(attribute, value)
        return value

    def _reshow(self, attribute: attrs.Attribute[Any], value: Any) -> Any:
        """Show the rows as `value` sorts or filters them, and notify the renderer."""
        if getattr(self, attribute.name) == value:
            return value
        self._store(attribute, value)
        self._show_again()
        return value

    def _show_again(self) -> None:
        """Show the rows as they now sort and filter, and report the selection that they drop."""
        selected = self.selected_rows
        shown = self._show_rows(selected, force=True)
        if shown != selected:
            self.selection_changed.emit(shown)

    headers: list[str] = attrs.field(
        factory=list[str], on_setattr=_restyle, metadata={UI_TEXT: True}
    )
    #: the filter bar's text, by what it's for (see `FILTER_TEXTS`)
    filter_texts: dict[str, str] = attrs.field(
        factory=lambda: dict(FILTER_TEXTS), on_setattr=_restyle, metadata={UI_TEXT: True}
    )
    # before `selected_rows`, which it limits
    selection_mode: SelectionMode = attrs.field(
        default=SelectionMode.SINGLE, on_setattr=_reconcile_mode
    )
    rows: list[list[str]] = attrs.field(factory=list[list[str]], on_setattr=_reconcile_rows)
    # the sort and the filters, after `rows` and before `selected_rows`: loading saved state
    # shows the rows as they were before selecting them again
    sortable_columns: list[int] = attrs.field(factory=list[int], on_setattr=_reconcile_sortable)
    filterable_columns: list[int] = attrs.field(factory=list[int], on_setattr=_reconcile_filterable)
    sort_column: Optional[int] = attrs.field(
        default=None,
        validator=[_check_sort_column],
        on_setattr=[attrs.setters.validate, _reshow],
    )
    sort_descending: bool = attrs.field(default=False, on_setattr=_reshow)
    #: text the shown rows contain in a filterable column, ignoring case
    search: str = attrs.field(default="", on_setattr=_reshow)
    #: the filters by column, as typed (see `parse_filter`)
    filters: dict[int, str] = attrs.field(
        factory=dict[int, str],
        validator=[_check_filters],
        on_setattr=[attrs.setters.validate, _reshow],
    )
    # after `rows`: loading saved state checks it against the rows already loaded
    selected_rows: list[int] = attrs.field(factory=list[int], validator=[_check_selected_rows])
    #: the indexes in `rows` of the rows shown, in their order: computed, never set
    shown_rows: list[int] = attrs.field(
        factory=list[int], init=False, on_setattr=attrs.setters.frozen, metadata={OMIT: True}
    )
    selection_changed: Signal[list[int]] = attrs.Factory(Signal[list[int]])
    #: the user opened a row (a double click, Enter): its index in `rows`
    row_activated: Signal[int] = attrs.Factory(Signal[int])
    #: whether a click opens a row too, instead of a double click: the app's, not a study's
    activates_on_click: bool = attrs.field(
        default=False, validator=[_check_activates_on_click], metadata={OMIT: True}
    )
    #: whether a click expands or collapses a row's detail too (`RecordTableView`): the app's
    expands_on_click: bool = attrs.field(
        default=False, validator=[_check_expands_on_click], metadata={OMIT: True}
    )
    editable_columns: list[int] = attrs.Factory(list[int])
    cell_edited: Signal[int, int, str] = attrs.Factory(Signal[int, int, str])
    #: `rows` holds the user's edit: its row, its column and the cell's text
    cell_edit_applied: Signal[int, int, str] = attrs.Factory(Signal[int, int, str])
    #: the widget in each cell of a column, by column: the app's setup, not study data
    cell_widgets: dict[int, CellWidget] = attrs.field(
        factory=dict[int, CellWidget], on_setattr=_restyle, metadata={OMIT: True}
    )
    #: the texts of the web's list of the server's files, for a file path cell with
    #: `server_roots`, by what they're for (see `FILE_TEXTS`)
    file_texts: dict[str, str] = attrs.field(
        factory=lambda: dict(FILE_TEXTS), metadata={UI_TEXT: True}
    )
    #: the user clicked a button or a link cell: its row and its column
    cell_clicked: Signal[int, int] = attrs.Factory(Signal[int, int])
    #: how each cell looks, by its index in `rows` and its column (see `CellStyle`): the
    #: app's to set with the rows, not study data
    cell_styles: dict[tuple[int, int], CellStyle] = attrs.field(
        factory=dict[tuple[int, int], CellStyle], on_setattr=_restyle, metadata={OMIT: True}
    )
    #: headers over several columns, on a row above `headers`
    header_groups: list[HeaderGroup] = attrs.field(
        factory=list[HeaderGroup],
        validator=[_check_header_groups],
        on_setattr=[attrs.setters.validate, _restyle],
        metadata={UI_TEXT: True},
    )
    #: a header before each row, by its index in `rows`; none shown while empty
    row_headers: list[str] = attrs.field(
        factory=list[str], on_setattr=_restyle, metadata={UI_TEXT: True}
    )
    #: each `NodeMark`'s name, for screen readers (web) and as a tooltip (Qt)
    done_text: str = attrs.field(default=T("Done"), metadata={UI_TEXT: True})
    warning_text: str = attrs.field(default=T("Warning"), metadata={UI_TEXT: True})
    error_text: str = attrs.field(default=T("Error"), metadata={UI_TEXT: True})
    running_text: str = attrs.field(default=T("Running"), metadata={UI_TEXT: True})
    queued_text: str = attrs.field(default=T("Queued"), metadata={UI_TEXT: True})
    #: the names of the button expanding a row's detail, and collapsing it, for screen
    #: readers (see `RecordTableView.build_detail`)
    expand_text: str = attrs.field(
        default=T("Show the details"), on_setattr=_restyle, metadata={UI_TEXT: True}
    )
    collapse_text: str = attrs.field(
        default=T("Hide the details"), on_setattr=_restyle, metadata={UI_TEXT: True}
    )
    #: the menu of each row (see `open_row_menu`): the app's setup, not study data
    row_menu: Optional[Menu] = attrs.field(
        default=None,
        validator=[_check_row_menu],
        on_setattr=attrs.setters.frozen,
        metadata={OMIT: True},
    )
    #: the name of the web's "⋮" button opening a row's menu, for screen readers
    menu_text: str = attrs.field(default=T("Actions"), metadata={UI_TEXT: True})
    #: the row whose menu the user opened last, by its index in `rows`; None before, or
    #: once its row is gone: computed, never set
    menu_row: Optional[int] = attrs.field(
        default=None, init=False, on_setattr=attrs.setters.frozen, metadata={OMIT: True}
    )
    #: the user opens a row's menu: its index in `rows`, before the menu shows
    row_menu_opened: Signal[int] = attrs.Factory(Signal[int])
    #: `rows` as the edit being emitted leaves them, while its callbacks run
    _edited_rows: Optional[list[list[str]]] = attrs.field(
        default=None, init=False, repr=False, metadata={OMIT: True}
    )
    #: whether path cells keep to their `server_roots`: set by the web, which lists only
    #: their files
    _keeps_to_roots: bool = attrs.field(
        default=False, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: counts the changes of `rows`, but the user's own edits: the web refuses an index posted
    #: from a page that shows older ones
    _rows_version: int = attrs.field(
        default=0, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: where a range that the user selects starts, in a table that selects several rows
    _range_start: Optional[_RangeStart] = attrs.field(
        default=None, init=False, repr=False, eq=False, metadata={OMIT: True}
    )

    def _start_range(self, row: int, *, adds: bool) -> None:
        """Start the next range at `row`, which the user's click adds, or else removes."""
        self._range_start = _RangeStart(row, adds)

    def _extended_rows(self, row: int) -> list[int]:
        """Get the rows selected once the user extends the selection to `row`, by Shift+click.

        The rows shown from the one clicked last to `row` are added, or removed if that click
        removed its row. Without such a row shown, `row` alone is, as by a click.
        """
        start = self._range_start
        selected = set(self.selected_rows)
        if start is None or start.row not in self.shown_rows:
            self._start_range(row, adds=row not in selected)
            return sorted(selected ^ {row})
        first, last = sorted((self.shown_rows.index(start.row), self.shown_rows.index(row)))
        covered = self.shown_rows[first : last + 1]
        return sorted(selected.union(covered) if start.adds else selected.difference(covered))

    def open_row_menu(self, row: int) -> bool:
        """Open a row's menu as the user does; tell whether to show it.

        `menu_row` becomes the row, then `row_menu_opened` emits it. False without a menu,
        for a row not shown, or when the callbacks removed the row.
        """
        if self.row_menu is None or row not in self.shown_rows:
            return False
        self._set_menu_row(row)
        self.row_menu_opened.emit(row)
        return self.menu_row is not None

    def _set_menu_row(self, row: Optional[int]) -> None:
        if row == self.menu_row:
            return
        set_value(self, "menu_row", row)
        renderer = cast("View", self).renderer
        if isinstance(renderer, (Renderer, RendererContainer)):
            renderer.refresh_attribute("menu_row", row)

    def _moved_menu_row(self, place: Optional[int]) -> Optional[int]:
        """Get the menu's row in new `rows`: `place`, where its cells are, if only once."""
        return place

    def activate_selected(self) -> None:
        """Emit `row_activated` with the row selected, the only one, as the user's gesture did.

        For a gesture whose selection's callbacks gave new rows: the row it selected has
        moved, or is gone and nothing is selected. Selecting several, nothing says which row
        the gesture meant, and nothing emits.
        """
        if self.selection_mode is SelectionMode.SINGLE and len(self.selected_rows) == 1:
            self.row_activated.emit(self.selected_rows[0])

    def sort_by(self, column: int) -> None:
        """Sort as a click on the column's header does: ascending, descending, then not.

        The table orders and shows its rows once, for the column and the direction together.
        """
        fields = attrs.fields(cast("type[AttrsInstance]", type(self)))
        self._check_sort_column(fields.sort_column, column)
        if self.sort_column != column:
            settings: tuple[Optional[int], bool] = (column, False)
        elif not self.sort_descending:
            settings = (column, True)
        else:
            settings = (None, False)
        for attribute, value in zip((fields.sort_column, fields.sort_descending), settings):
            self._store(attribute, value)
        self._show_again()

    def filter_error(self, column: int, text: str) -> Optional[str]:
        """Say why `text` can't filter `column`, translated; None if it can."""
        return _filter_error(cast("View", self).tr, text, self._column_type(column))

    def filter_takes_pattern(self, column: int) -> bool:
        """Tell whether a regular expression filters `column`: a text column."""
        return take_filter_patterns() and column_kind(self._column_type(column)) is ColumnKind.TEXT

    def filter_placeholder(self, column: int, *, is_pattern: bool = False) -> str:
        """Hint at what filters `column`, translated: a regular expression, or else text."""
        tr = cast("View", self).tr
        return _filter_placeholder(tr, self._column_type(column), is_pattern=is_pattern)

    def filter_chip(self, column: int) -> str:
        """Show a filter as its chip does: its column's header, then the text typed.

        Apart, as a label and its value: the header isn't part of what's typed. A regular
        expression without its slashes: "Room matches Room [1-3]".
        """
        header = self.headers[column] if column < len(self.headers) else ""
        return _filter_chip(
            self.filter_texts,
            header,
            self.filters[column],
            takes_pattern=self.filter_takes_pattern(column),
        )

    def mark_text(self, mark: NodeMark) -> str:
        """Get the name of `mark` in the main view's language."""
        return name_mark(self, mark)

    def cell_style(self, row: int, column: int) -> CellStyle:
        """Get how a cell looks, by its index in `rows`: plain unless `cell_styles` say."""
        return self.cell_styles.get((row, column), PLAIN_CELL)

    def cell_widget(self, row: int, column: int) -> Optional[CellWidget]:
        """Get the widget of a cell, by its index in `rows`: its row's kind's for `path_by`.

        Every backend draws and edits a cell with the widget this gives. Override it to give
        each row its own widget, e.g. a file or a folder by what the row holds. The tables
        ask again when `rows` or `cell_widgets` change: set what it reads before them.
        """
        widget = self.cell_widgets.get(column)
        if widget is None:
            return None
        return widget.for_row(self.rows[row] if row < len(self.rows) else [])

    def link_query(self, row: int, column: int) -> dict[str, str]:
        """Get the query of a link cell's page, by the cell's index in `rows`.

        By default, the row's cells that `CellWidget.query_columns` names; empty for a cell
        that isn't a link. Override it to take values that the table doesn't show, e.g. a
        record's field or the id of the study that the table shows. Every backend opens the
        page with the query this gives, and the web shows it in the link's address. The web
        asks again each time `rows` or `records` are assigned. When a value that it reads
        changes alone, assign them again: else the link keeps its old address, and the web
        refuses its click and draws the table again.
        """
        widget = self.cell_widget(row, column)
        if widget is None or widget.kind is not CellKind.LINK:
            return {}
        return widget.query(self.rows[row])

    def link_address(self, row: int, column: int) -> str:
        """Get the web's address of a link cell's page; empty for a cell without a route."""
        widget = self.cell_widget(row, column)
        if widget is None or widget.kind is not CellKind.LINK or not widget.route:
            return ""
        return address_of(widget.route, self._link_query(row, column))

    def _web_cells(self) -> dict[int, WebCell]:
        """Get the scripts that draw cells on the web, by column (`Column.web`)."""
        return {}

    def _web_value(self, row: int, column: int) -> Any:
        """Get the value of a cell that a script draws, by the cell's index in `rows`."""
        raise NotImplementedError(self._web_value)  # pragma: no cover (no script draws its cells)

    def _row_identity(self, row: int, edited: Collection[int]) -> str:
        """Get what tells a row from the others while scripts change its `edited` columns."""
        raise NotImplementedError(self._row_identity)  # pragma: no cover (as `_web_value`)

    def _row_record(self, row: int) -> object:
        """Get the object that a row shows, which tells it from the rows that look alike."""
        raise NotImplementedError(self._row_record)  # pragma: no cover (as `_web_value`)

    def _field_type(self, row: int, column: int) -> Any:
        """Get the type of the value of a cell that a script draws."""
        raise NotImplementedError(self._field_type)  # pragma: no cover (as `_web_value`)

    def _edit_value(
        self, row: int, column: int, value: Any, applying: contextlib.AbstractContextManager[None]
    ) -> object:
        """Apply the user's edit of a cell that a script draws to `value`, of the cell's type.

        The view sets its rows within `applying`, unless its callbacks answered with their own.
        Return the row's new record, which these can hold too; None if the edit is refused.
        """
        raise NotImplementedError(self._edit_value)  # pragma: no cover (as `_web_value`)

    def _link_query(self, row: int, column: int) -> dict[str, str]:
        """Get `link_query`, checked as `query_columns` is: an address takes it as it is."""
        return _checked_query(self.link_query(row, column), f"{type(self).__name__}.link_query")

    def click_cell(self, row: int, column: int) -> None:
        """Click a button or a link cell, by its index in `rows`, as the user does.

        A link with a route shows its page, with `link_query`, then `cell_clicked` emits
        the cell.
        """
        widget = self.cell_widget(row, column)
        if widget is not None and widget.kind is CellKind.LINK and widget.route:
            follow_link(cast("View", self), widget.route, self._link_query(row, column))
        self.cell_clicked.emit(row, column)

    def is_cell_editable(self, row: int, column: int) -> bool:
        """Tell whether the user edits a cell: in `editable_columns`, and not disabled."""
        return column in self.editable_columns and self.cell_style(row, column).is_enabled

    def header_group(self, column: int) -> Optional[HeaderGroup]:
        """Get the group of `header_groups` over `column`, if any."""
        return next((group for group in self.header_groups if group.covers(column)), None)

    def shown_cell_styles(self) -> dict[tuple[int, int], CellStyle]:
        """Get how the shown cells look, by position in `shown_rows` and column.

        A cell spans the shown rows right under it that follow it in `rows`, up to its
        `row_span`, and up to a row whose detail shows under it. Its style here says how
        many rows it spans as shown.
        """
        positions = {row: position for position, row in enumerate(self.shown_rows)}
        expanded = self.expanded_details()
        styles: dict[tuple[int, int], CellStyle] = {}
        for (row, column), style in self.cell_styles.items():
            position = positions.get(row)
            if position is None or column >= len(self.headers):
                continue
            span = 1
            while (
                span < style.row_span
                and position + span < len(self.shown_rows)
                and self.shown_rows[position + span] == row + span
                and row + span - 1 not in expanded
            ):
                span += 1
            styles[position, column] = attrs.evolve(style, row_span=span)
        return styles

    def is_checked(self, row: int, column: int) -> bool:
        """Tell whether a check box cell is checked: its text is "true", ignoring case."""
        return self._cell_text(row, column).casefold() == "true"

    def column_checked(self, column: int) -> Optional[bool]:
        """Tell whether a check box column's shown cells are all checked, none, or some (None).

        Its disabled cells don't count: the check-all box doesn't change them.
        """
        checked = {
            self.is_checked(row, column)
            for row in self.shown_rows
            if self.cell_style(row, column).is_enabled
        }
        return None if len(checked) > 1 else checked == {True}

    def check_all(self, column: int, *, is_checked: bool) -> None:
        """Check or uncheck a check box column's shown cells, as its header's box does.

        Each cell changing is the user's edit: `cell_edited` emits it, and the edit applies
        unless its callbacks assigned `rows` or refused it. A disabled cell stays as it is.
        """
        text = CHECKED_TEXTS[is_checked]
        positions, position = list(self.shown_rows), 0
        # rows have no identity but their cells: those already tried, by their cells, are
        # left alone when a callback's new rows are read from the start
        tried: Counter[tuple[str, ...]] = Counter()
        seen: Counter[tuple[str, ...]] = Counter()
        edits_left = len(positions)  # a callback that keeps answering can't make it endless
        while position < len(positions) and edits_left > 0:
            row = positions[position]
            position += 1
            if (
                row >= len(self.rows)
                or self.is_checked(row, column) == is_checked
                or not self.cell_style(row, column).is_enabled
            ):
                continue
            cells = tuple(self.rows[row])
            seen[cells] += 1
            if seen[cells] <= tried[cells]:
                continue
            tried[cells] += 1
            edits_left -= 1
            edited = self._edit_cell(row, column, text, self._assign_edited)
            # unless the rows are the edit's, another row may now be anywhere: the
            # callbacks of `cell_edited` or `cell_edit_applied` answered with their own
            if edited is None or self.rows is not edited:
                positions, position, seen = list(self.shown_rows), 0, Counter()

    def edit_cell(
        self,
        row: int,
        column: int,
        text: str,
        assign: Optional[Callable[[list[list[str]]], None]] = None,
    ) -> bool:
        """Emit the user's edit, apply it unless its callbacks answered, and say if it applied.

        `assign` sets `rows` to the edited rows: a renderer's, which its widget already
        shows. Once `rows` holds the edit, `cell_edit_applied` emits it.
        """
        return self._edit_cell(row, column, text, assign or self._assign_edited) is not None

    def _edit_cell(
        self, row: int, column: int, text: str, assign: Callable[[list[list[str]]], None]
    ) -> Optional[list[list[str]]]:
        """Edit the cell as `edit_cell` does, and get the rows holding the edit, if applied."""
        rows = self.rows
        widget = self.cell_widget(row, column)
        if widget is not None and widget.kind.is_path:
            taken = self._taken_path_text(widget, text)
            cells = rows[row] if row < len(rows) else []
            old = cells[column] if column < len(cells) else ""
            if taken is None or (taken != text and taken == old):
                # the widget shows the cell's text again, not the user's
                self.rows = [list(cells) for cells in rows]
                return None
            if taken != text:  # a renderer's `assign` leaves the user's text shown
                text, assign = taken, self._assign_edited
        if not self.emit_cell_edited(row, column, text):
            if self.rows is not rows:  # refused, or answered with the callbacks' rows
                return None
            assign(replace_cell(rows, row, column, text))
        edited = self.rows
        # most tables' isn't connected: don't make it
        emit_if_made(cast("View", self), "cell_edit_applied", row, column, edited[row][column])
        return edited

    def _taken_path_text(self, widget: CellWidget, text: str) -> Optional[str]:
        """Get the text a path cell takes for the user's `text`; None if refused, notified.

        `normalize_text` rewrites it once. Where the cell keeps to its `server_roots`, a path
        outside them is refused.
        """
        if widget.normalize_text is not None and text.strip() != "":
            try:
                text = widget.normalize_text(text)
            except ValueError as error:
                self._notify_error(str(error))
                return None
        if text.strip() == "" or not widget.server_roots:
            return text
        path = widget.path(text)
        if (widget.restrict_to_roots or self._keeps_to_roots) and not is_within_roots(
            path, widget.server_roots
        ):
            message = self.file_texts.get("outside_roots", "")
            self._notify_error(message.replace("{path}", str(path)))
            return None
        return text

    def _notify_error(self, message: str) -> None:
        """Show `message` as an error above the page, as a refused edit's, if shown."""
        with contextlib.suppress(RefusedError), cast("View", self).refusing("{error}"):
            raise RefusedError(message)

    def _assign_edited(self, rows: list[list[str]]) -> None:
        # as edited, for the selection to stay on its row
        self._edited_rows = rows
        try:
            self.rows = rows
        finally:
            self._edited_rows = None

    def emit_cell_edited(self, row: int, column: int, text: str) -> bool:
        """Emit `cell_edited` for the user's edit, `rows` still holding the old text.

        Rows its callbacks assign keep the edited row selected as `TableMixin` says.
        Return whether the view applied the edit itself, as a `RecordTableView` does:
        else `edit_cell` applies it.
        """
        return self._emit_with(row, column, text, self._emit_edit)

    def _emit_with(
        self, row: int, column: int, text: str, emit: Callable[[int, int, str], bool]
    ) -> bool:
        """Emit the user's edit with `emit`, as `emit_cell_edited` says."""
        self._edited_rows = replace_cell(self.rows, row, column, text)
        token = _editing_cell.set(True)
        try:
            return emit(row, column, text)
        except EditRefusedError:
            # the rows answering the edit, as when a callback puts them back itself
            self.rows = [list(cells) for cells in self.rows]
            return False
        finally:
            _editing_cell.reset(token)
            self._edited_rows = None

    def _emit_edit(self, row: int, column: int, text: str) -> bool:
        """Emit the edit's signals, `_edited_rows` holding the rows as it leaves them.

        Return whether the view applied the edit itself.
        """
        self.cell_edited.emit(row, column, text)
        return False

    def loadable(self, name: str, value: Any) -> Any:
        """Get the part of a saved field (`name`) that the table still takes.

        A sort or a filter on a column that the table no longer sorts or filters is left out,
        and so are a filter whose text no longer fits its column, and the selected rows that the
        table no longer has or selects.
        """
        table = type(self).__name__
        if name == "sort_column":
            if value is None or self._is_column(value, self.sortable_columns):
                return value
            leave_out("Cannot restore %s.sort_column: the table doesn't sort %r", table, value)
            return None
        if name == "filters":
            kept = {
                column: text
                for column, text in value.items()
                if self._is_column(column, self.filterable_columns)
                and self.filter_error(column, text) is None
            }
            for column in (c for c in value if c not in kept):
                leave_out(_FILTER_LEFT_OUT, table, column)
            return kept
        if name == "selected_rows":
            rows = list(dict.fromkeys(row for row in value if 0 <= row < len(self.rows)))
            if self.selection_mode is SelectionMode.SINGLE:
                rows = rows[:1]
            if rows != value:
                leave_out(_SELECTION_LEFT_OUT, table, "selected_rows", len(rows), len(value))
            return rows
        return value

    def _is_column(self, column: int, columns: list[int]) -> bool:
        return column in columns and 0 <= column < len(self.headers)

    def _column_type(self, _column: int) -> Any:
        """Get the type of the field a column shows: text, in a table of text."""
        return str

    def _cell_value(self, row: int, column: int) -> Any:
        """Get the value a cell sorts and filters by: its text, in a table of text."""
        return self._cell_text(row, column)

    def _searched_text(self, _row: int) -> str:
        """Get the text the search finds a row by, beside its cells: none, in a table of text."""
        return ""

    def row_has_detail(self, _row: int) -> bool:
        """Tell whether a row, by its index in `rows`, expands to show a detail: none here."""
        return False

    def expanded_details(self) -> dict[int, View]:
        """Get the details shown, by the index in `rows` of their rows: none here."""
        return {}

    def toggle_detail(self, row: int) -> None:
        """Expand or collapse a row's detail, as the user's click does: no row has one here."""

    def toggle_selected_detail(self) -> None:
        """Expand or collapse the detail of the row selected, the only one, as a click did.

        For a click whose selection's callbacks gave new rows: the row it selected has
        moved, or is gone and nothing is selected. Selecting several, nothing says which row
        the click meant, and nothing changes.
        """
        if self.selection_mode is SelectionMode.SINGLE and len(self.selected_rows) == 1:
            self.toggle_detail(self.selected_rows[0])

    def _cell_text(self, row: int, column: int) -> str:
        cells = self.rows[row]
        return cells[column] if column < len(cells) else ""

    def _shown(self) -> list[int]:
        """Get the indexes in `rows` of the rows the search and the filters pass, sorted."""
        filters: dict[int, Filter] = {}
        for column, text in self.filters.items():
            # a filter the columns no longer take, e.g. changed since, filters nothing
            with contextlib.suppress(FilterError):
                filters[column] = parse_filter(text, self._column_type(column))
        needle = self.search.strip().casefold()
        searched = [column for column in self.filterable_columns if column < len(self.headers)]
        shown = [
            row
            for row in range(len(self.rows))
            if (
                needle == ""
                or any(needle in self._cell_text(row, column).casefold() for column in searched)
                or needle in self._searched_text(row).casefold()
            )
            and all(
                row_filter.matches(self._cell_value(row, column), self._cell_text(row, column))
                for column, row_filter in filters.items()
            )
        ]
        if self.sort_column is None or self.sort_column >= len(self.headers):
            return shown
        return self._sorted(shown, self.sort_column)

    def _sorted(self, rows: list[int], column: int) -> list[int]:
        """Sort `rows` by `column`, stably: by value, text by `str.casefold`, empty cells last."""
        return _sorted_by(
            rows,
            lambda row: self._cell_value(row, column),
            lambda row: self._cell_text(row, column),
            is_text=column_kind(self._column_type(column)) is ColumnKind.TEXT,
            descending=self.sort_descending,
        )

    def _show_rows(self, selected: list[int], *, force: bool) -> list[int]:
        """Compute `shown_rows`, keep the shown rows of `selected` selected, and show both.

        The renderer gets `shown_rows` when they changed, or always with `force` (it shows
        the rows with them); once the view holds them both, so it can show them together.
        Return the rows still selected.
        """
        shown = self._shown()
        is_shown = set(shown)
        kept = [row for row in selected if row in is_shown]
        changed = shown != self.shown_rows
        set_value(self, "shown_rows", shown)
        set_value(self, "selected_rows", kept)
        renderer = cast("View", self).renderer
        if isinstance(renderer, (Renderer, RendererContainer)) and (force or changed):
            # even while the renderer updates the view: its widget doesn't order the rows
            renderer.refresh_attribute("shown_rows", shown)
        return kept


@define_view
class TableView(EnlargeMixin, TableMixin, View):
    """A table of text that the app formats cell by cell (see `TableMixin`).

    On the web and Textual, it suits up to about 1,000 rows. Show more in a `SourceTableView`.
    """

    _renderer_key = "table"

    #: the most height on screen, in pixels (a terminal line is about 16 pixels): the table
    #: scrolls its other rows; None: as tall as its rows. The app's layout: a study doesn't
    #: save it
    max_height: Optional[int] = attrs.field(
        default=None, validator=[_check_height], metadata={OMIT: True}
    )

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        set_value(self, "shown_rows", self._shown())


RecordT = TypeVar("RecordT", bound="AttrsInstance")


@attrs.frozen
class Column:
    """A column of a `RecordTableView`: a field of its records, under `header`."""

    #: the name of the records' field the column shows
    field: str
    header: str
    #: whether the user edits the column's cells
    editable: bool = False
    #: whether the user sorts the rows by the column
    sortable: bool = False
    #: whether the user searches and filters the column
    filterable: bool = False
    #: the widget in each of its cells (see `CellWidget`); a combobox without options, on
    #: an enum field, offers the enum's members
    widget: Optional[CellWidget] = None
    #: colors each cell by its value; a scale without a range takes the column's numbers'
    color_scale: Optional[ColorScale] = None
    #: shows the field's value in its cell, e.g. a size in bytes as "3.4 KiB", while the
    #: column sorts and filters by the value; text built with `T` follows the language
    text: Optional[Callable[[Any], str]] = None
    #: the script that draws the field's value on the web, such as a small curve of a list of
    #: numbers, and changes it if the column is `editable`. Qt and Textual show the cell's text, and
    #: so does the web when the script can't
    web: Optional[WebCell] = None

    def __attrs_post_init__(self) -> None:
        if self.web is not None and self.widget is not None:
            msg = f"Column {self.field!r}: a script draws its cells, so the column has no widget"
            raise ValueError(msg)
        if self.text is None:
            return
        # the user's text can't go back to the value that `text` showed
        if self.editable:
            msg = f"Column {self.field!r}: a column with text isn't editable"
            raise ValueError(msg)
        if self.widget is not None and _edits_text(self.widget.kind):
            msg = f"Column {self.field!r}: a column with text has no {self.widget.kind.name} widget"
            raise ValueError(msg)


def _edits_text(kind: CellKind) -> bool:
    """Tell whether a cell widget of `kind` reads or changes the cell's text as its value."""
    if kind is CellKind.BUTTON or kind is CellKind.LINK:
        return False
    if (
        kind is CellKind.CHECK_BOX
        or kind is CellKind.COMBOBOX
        or kind is CellKind.FILE_PATH
        or kind is CellKind.FOLDER_PATH
        or kind is CellKind.SAVE_PATH
        or kind is CellKind.PATH_BY_KIND
    ):
        return True
    assert_never(kind)


def _cell_text(value: Any) -> str:
    """Show a record's field in its cell: as saved, None as an empty cell."""
    return "" if value is None else str(CONVERTER.unstructure(value))


def _csv_text(value: Any, *, escapes_formulas: bool) -> str:
    """Write a source's value in a CSV cell, as `_cell_text`, a formula escaped if asked.

    A number stays as it is: a spreadsheet reads ``-5`` as a number, never as a formula.
    """
    text = _cell_text(value)
    if (
        escapes_formulas
        and (text.startswith(FORMULA_STARTS) or ";" in text or "\r" in text)
        and not isinstance(value, numbers.Number)
    ):
        return escaped_formula(text)
    return text


def _parse_cell(text: str, field_type: Any) -> Any:
    """Parse a cell's text into a record's field of `field_type`, as its cell shows it.

    An enum's member by the text of its value: cattrs would read "1" as text, or an
    `IntEnum`'s as an `int`. Raises a `ValueError` for text no cell shows.
    """
    types = [arg for arg in get_args(field_type) if arg is not type(None)]
    if text == "" and len(types) < len(get_args(field_type)):
        return None  # an empty cell: an `Optional` field's None
    base = types[0] if get_origin(field_type) is Union and len(types) == 1 else field_type
    if isinstance(base, type) and issubclass(base, enum.Enum):
        for member in base:
            if _cell_text(member) == text:
                return member
        msg = f"{text!r} isn't a value of {base.__name__}"
        raise ValueError(msg)
    return _CELL_CONVERTER.structure(text, field_type)


@define_view
class RecordTableView(TableView, Generic[RecordT]):
    """A table of records, `attrs` instances, each a row with a cell per column.

    Build it with its records' type, so a study can save and load them:
    ``child(RecordTableView[Room], columns=[Column("name", T("Room"), editable=True)])``.
    `columns` set the headers and the editable columns. The table formats each field in
    its cell (`str`, None as an empty cell), or as its column's `Column.text` says: assign
    new `records`, not `rows`.

    The user's edit is parsed into the field's type with `CONVERTER`. A cell that doesn't
    parse, or whose value the field's validator refuses, refuses the edit, and a notification says
    why. Else `record_edited` emits the
    old and the new record while `records` still holds the old one. Then the new record
    replaces the old one, unless the callbacks assigned `records` themselves. Refusing the
    edit works as with `cell_edited` (`View.refusing`).

    A column with a `Column.color_scale` colors each cell by its value, its text black or
    white on it. A scale without a range takes the lowest and the highest number of the
    column, in all the records, whatever the search and the filters show. A cell of
    `cell_styles` with a background keeps its own. `fill_legend` shows the scale in a
    `ColorLegendView`.

    A column with a `Column.web` has its cells drawn on the web by a script, which gets the
    field's value and the cell's text. In an editable column, the script changes the value, as the
    user's edit.

    A row can expand to show a detail under it, a view of its own, e.g. a table of the
    record's parts. A subclass builds a record's detail (`build_detail`), and `has_detail`
    says which records have one: all of them by default. Such a row starts with a button,
    whose click expands or collapses it without selecting or opening it, and
    `expanded_changed` emits the rows expanded. With `expands_on_click`, a click on a cell
    that doesn't edit or click selects the row and expands or collapses it too, and the
    double click does it once, opening nothing: Enter still opens the row. A click with Ctrl
    or Shift only selects. A click does one thing: `expands_on_click` and
    `activates_on_click` can't both be set. `expanded_rows` holds the rows expanded, and the
    app sets them too. A detail is built when its row first expands, and kept while
    collapsed, so it keeps what the user did in it. New records keep each record's detail
    and expansion, told by its key (`detail_key`), as `ListView` keeps its views: a changed
    record keeps its detail if `update_detail` shows the change in it, else it gets a new
    one. A record the user edited in the table keeps both under its new key, and an edit
    giving it another record's key is refused. The search finds a row by its detail's text
    too (`detail_text`). The details and the expansion are the app's, not study data: never
    saved, loaded or reset. On Textual, whose tables show only text, the details show under
    the table, each with its row's text as its title.
    """

    _renderer_key = "table"

    def _reconcile_columns(
        self, _attribute: attrs.Attribute[Any], columns: list[Column]
    ) -> list[Column]:
        # first: the rows sort and filter by the columns' fields
        set_value(self, "columns", columns)
        self.headers = [translate_again(column.header, self._tr) for column in columns]
        self.editable_columns = [index for index, column in enumerate(columns) if column.editable]
        # the filters before the sort: each shows the rows again, and a filter reads its column's
        # type, gone with it
        self.filterable_columns = [
            index for index, column in enumerate(columns) if column.filterable
        ]
        self.sortable_columns = [index for index, column in enumerate(columns) if column.sortable]
        self.cell_widgets = self._cell_widgets()
        self._color_cells()  # first: the rows show with their colors
        self._menu_found = (self.menu_row,)  # the same records
        try:
            self.rows = [self._cells(record, columns) for record in self.records]
        finally:
            self._menu_found = None
        return columns

    def _cell_widgets(self) -> dict[int, CellWidget]:
        return {
            index: self._cell_widget(index, column.widget)
            for index, column in enumerate(self.columns)
            if column.widget is not None
        }

    def _cell_widget(self, column: int, widget: CellWidget) -> CellWidget:
        """Get a column's widget, translated.

        A combobox without options, on an enum field, offers the enum's members.
        """
        widget = widget.translated(self._tr)
        field_type = self._column_type(column)
        if (
            widget.kind is not CellKind.COMBOBOX
            or len(widget.options) > 0
            or not isinstance(field_type, type)
            or not issubclass(field_type, enum.Enum)
        ):
            return widget
        return attrs.evolve(widget, options=_to_texts(_cell_text(member) for member in field_type))

    def _reconcile_records(
        self, _attribute: attrs.Attribute[Any], records: list[RecordT]
    ) -> list[RecordT]:
        menu = self._menu_record_row(records)  # first: `_carry_details` drops `_renamed`
        expanded = self._carry_details(records)
        # first: the rows sort and filter by the records' values
        set_value(self, "records", records)
        # before the rows: the renderer shows the details with them
        set_value(self, "expanded_rows", expanded)
        # the records' type may be known only since: ``RecordTableView[Room](...)`` sets it
        # once built
        self.cell_widgets = self._cell_widgets()
        self._color_cells()  # first: the rows show with their colors, even the same rows
        self._menu_found = (menu,)
        try:
            self.rows = [self._cells(record, self.columns) for record in records]
        finally:
            self._menu_found = None
        return records

    def _menu_record_row(self, records: list[RecordT]) -> Optional[int]:
        """Find the record of the menu's row in `records`, by its key (`detail_key`).

        A record that the user edited, under its new key.
        """
        if self.menu_row is None:
            return None
        key = self.detail_key(self.records[self.menu_row])
        if self._renamed is not None and self._renamed[0] == key:
            key = self._renamed[1]
        return next(
            (row for row, record in enumerate(records) if self.detail_key(record) == key), None
        )

    @override
    def _moved_menu_row(self, place: Optional[int]) -> Optional[int]:
        return place if self._menu_found is None else self._menu_found[0]

    def _check_expanded_rows(self, _attribute: attrs.Attribute[Any], rows: list[int]) -> None:
        name = type(self).__name__
        if len(set(rows)) != len(rows):
            msg = f"Cannot set {name}.expanded_rows to {rows}: a row is expanded twice."
            raise ValueError(msg)
        lacking = [row for row in rows if row not in self._detailed]
        if len(lacking) > 0:
            msg = f"Cannot set {name}.expanded_rows to {rows}: rows {lacking} have no detail."
            raise ValueError(msg)

    def _reconcile_expanded(self, attribute: attrs.Attribute[Any], rows: list[int]) -> list[int]:
        """Build the details expanded for the first time, then show them."""
        rows = sorted(rows)
        for row in rows:
            key = self.detail_key(self.records[row])
            if key not in self._details:
                self._details[key] = self._new_detail(self.records[row])
        set_value(self, attribute.name, rows)
        # the renderer shows the details with the rows
        self._show_rows(self.selected_rows, force=True)
        return rows

    def _carry_details(self, records: list[RecordT]) -> list[int]:
        """Keep the details of `records`, the new records, by key; get the rows expanded.

        A detail whose record is gone, or changed and not updated, is released.
        """
        renamed, self._renamed = self._renamed, None
        if not self._has_details():
            self._detailed = frozenset()
            return []
        keys = self._detail_keys(records)
        old = {self.detail_key(record): record for record in self.records}
        expanded = {self.detail_key(self.records[row]) for row in self.expanded_rows}
        details = dict(self._details)
        if renamed is not None and renamed[0] in old:
            # the record the user edited, under its new key
            gone, kept = renamed
            old[kept] = old.pop(gone)
            details = {kept if key == gone else key: view for key, view in details.items()}
            expanded = {kept if key == gone else key for key in expanded}
        self._details = self._kept_details(keys, records, old, details)
        self._detailed = frozenset(
            row for row, record in enumerate(records) if self.has_detail(record)
        )
        rows = [row for row, key in enumerate(keys) if key in expanded and row in self._detailed]
        for row in rows:
            if keys[row] not in self._details:
                self._details[keys[row]] = self._new_detail(records[row])
        return rows

    def _kept_details(
        self,
        keys: list[Hashable],
        records: list[RecordT],
        old: dict[Hashable, RecordT],
        details: dict[Hashable, View],
    ) -> dict[Hashable, View]:
        """Get the details that `records` keep, by key; release the others."""
        kept: dict[Hashable, View] = {}
        for key, record in zip(keys, records):
            view = details.pop(key, None)
            if view is not None and (old[key] == record or self.update_detail(view, record)):
                kept[key] = view
            elif view is not None:
                _release_tasks(view)
        for view in details.values():  # their records are gone
            _release_tasks(view)
        return kept

    def _detail_keys(self, records: list[RecordT]) -> list[Hashable]:
        """Get the records' keys; raise `ValueError` when two records have the same."""
        keys = [self.detail_key(record) for record in records]
        seen: set[Hashable] = set()
        for key in keys:
            if key in seen:
                msg = f"Two records of {type(self).__name__} have the key {key!r}."
                raise ValueError(msg)
            seen.add(key)
        return keys

    def _has_details(self) -> bool:
        return type(self).build_detail is not RecordTableView.build_detail

    def _new_detail(self, record: RecordT) -> View:
        model = None if self._model is None else self._model()
        return _set_up_built(cast("View", self), self.build_detail(record), model)

    def _color_cells(self) -> None:
        """Color the cells of the columns with a scale, and fill their legends."""
        ranges: dict[int, Optional[tuple[float, float]]] = {}
        colors: dict[tuple[int, int], str] = {}
        for index, column in enumerate(self.columns):
            scale = column.color_scale
            if scale is None:
                continue
            values = [getattr(record, column.field) for record in self.records]
            numbers = [number for number in map(finite_number, values) if number is not None]
            low = scale.usable_low(min(numbers), numbers) if len(numbers) > 0 else None
            found = None if low is None else (low, max(numbers))
            span = ranges[index] = _range_used(scale, found)
            if span is not None:  # else no number to color
                for row, value in enumerate(values):
                    color = scale.color(value, low=span[0], high=span[1])
                    if color is not None:
                        colors[row, index] = color
        self._color_ranges, self._column_colors = ranges, colors
        for field, legend in self._legends.items():
            place = next((i for i, c in enumerate(self.columns) if c.field == field), None)
            scale = None if place is None else self.columns[place].color_scale
            if place is not None and scale is not None:
                _fill_legend(legend, scale, ranges[place])

    # the table's setup, by the app: not study data
    columns: list[Column] = attrs.field(
        factory=list[Column], on_setattr=_reconcile_columns, metadata={OMIT: True}
    )
    records: list[RecordT] = attrs.field(factory=list, on_setattr=_reconcile_records)
    #: the user edited a record: the old one, then the new one
    record_edited: Signal[RecordT, RecordT] = attrs.Factory(Signal[RecordT, RecordT])
    #: the rows whose detail shows, by index in `records` (see `build_detail`): the app's
    expanded_rows: list[int] = attrs.field(
        factory=list[int],
        validator=[_check_expanded_rows],
        on_setattr=[attrs.setters.validate, _reconcile_expanded],
        metadata={OMIT: True},
    )
    #: the user expanded or collapsed a row: the rows now expanded, by index in `records`
    expanded_changed: Signal[list[int]] = attrs.Factory(Signal[list[int]])
    #: the details built, by their records' keys
    _details: dict[Hashable, View] = attrs.field(
        factory=dict, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: the rows that have a detail, by index in `records`
    _detailed: frozenset[int] = attrs.field(
        default=frozenset(), init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: the key of the record the user edited, then of the new one, while it replaces it
    _renamed: Optional[tuple[Hashable, Hashable]] = attrs.field(
        default=None, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: the model the signals of the details pass on (see `set_references`)
    _model: Optional[Callable[[], Optional[Model]]] = attrs.field(
        default=None, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: the range each colored column colors by, by index; None: no number to color
    _color_ranges: dict[int, Optional[tuple[float, float]]] = attrs.field(
        factory=dict, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: the color of each cell its column colors, by index in `records` and column
    _column_colors: dict[tuple[int, int], str] = attrs.field(
        factory=dict, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: the legend of each colored column, by field (see `fill_legend`)
    _legends: dict[str, ColorLegendView] = attrs.field(
        factory=dict, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: the menu's row in the records being assigned, found by key, while they are
    _menu_found: Optional[tuple[Optional[int]]] = attrs.field(
        default=None, init=False, repr=False, eq=False, metadata={OMIT: True}
    )

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.columns = self.columns
        self.records = self.records

    @override
    def _keep_model(self, model: Optional[Model]) -> None:
        self._model = None if model is None else weakref.ref(model)

    @property
    @override
    def children_views(self) -> list[View]:
        return [*super().children_views, *self._details.values()]

    def build_detail(self, record: RecordT) -> View:
        """Get a new view showing the detail of `record`; a subclass builds it."""
        raise NotImplementedError(self.build_detail)

    def has_detail(self, record: RecordT) -> bool:
        """Tell whether `record`'s row expands: every row, once a subclass builds details."""
        return self._has_details()

    def detail_key(self, record: RecordT) -> Hashable:
        """Get what tells `record` apart from the other records: the record itself by default.

        A record changed, with the same key, keeps its detail, and stays expanded; e.g. a
        key of its name or id. It also keeps what the user does in a cell that a script edits
        (`Column.web`), such as a slider that they drag while the record changes.
        """
        return cast("Hashable", record)

    def update_detail(self, view: View, record: RecordT) -> bool:
        """Show `record`, changed, in `view`, its detail; return False to get a new detail.

        The default, so a subclass only shows a change in place where it's worth it.
        """
        return False

    def detail_text(self, record: RecordT) -> str:
        """Get the text of `record`'s detail that the search finds its row by: none by default."""
        return ""

    def detail_view(self, row: int) -> Optional[View]:
        """Get the detail of a row, by its index in `records`: None until it first expands."""
        return self._details.get(self.detail_key(self.records[row]))

    @override
    def row_has_detail(self, row: int) -> bool:
        return row in self._detailed

    @override
    def expanded_details(self) -> dict[int, View]:
        return {
            row: self._details[self.detail_key(self.records[row])] for row in self.expanded_rows
        }

    @override
    def toggle_detail(self, row: int) -> None:
        if row not in self._detailed:
            return
        expanded = self.expanded_rows
        self.expanded_rows = (
            [shown for shown in expanded if shown != row] if row in expanded else [*expanded, row]
        )
        self.expanded_changed.emit(self.expanded_rows)

    @override
    def _searched_text(self, row: int) -> str:
        return self.detail_text(self.records[row]) if row in self._detailed else ""

    @property
    def record_type(self) -> type:
        """Get the records' type, from ``RecordTableView[Room]`` or a subclass's base."""
        bases = [getattr(self, "__orig_class__", None)]
        bases += [base for cls in type(self).__mro__ for base in getattr(cls, "__orig_bases__", ())]
        for base in bases:
            origin = get_origin(base)
            if isinstance(origin, type) and issubclass(origin, RecordTableView):
                (record_type,) = get_args(base)
                if isinstance(record_type, type):
                    return record_type
        msg = (
            f"{type(self).__name__} doesn't know its records' type: build it as "
            "RecordTableView[Room](...)."
        )
        raise TypeError(msg)

    def column_index(self, field: str) -> int:
        """Get the index of the column showing `field`, e.g. to style its cells.

        Raise `ValueError` when no column shows it.
        """
        for index, column in enumerate(self.columns):
            if column.field == field:
                return index
        msg = f"{type(self).__name__} has no column showing {field!r}."
        raise ValueError(msg)

    def fill_legend(self, field: str, legend: ColorLegendView) -> None:
        """Show the scale of the column of `field` in `legend`, and the range it colors by.

        The legend follows the column: new records or columns fill it again. Raise
        `ValueError` when no column shows `field` with a `Column.color_scale`.
        """
        index = self.column_index(field)
        scale = self.columns[index].color_scale
        if scale is None:
            msg = f"Cannot fill a legend of {field!r}: its column has no color_scale."
            raise ValueError(msg)
        self._legends[field] = legend
        _fill_legend(legend, scale, self._color_ranges.get(index))

    @override
    def cell_style(self, row: int, column: int) -> CellStyle:
        style = super().cell_style(row, column)
        color = self._column_colors.get((row, column))
        if color is None or style.background is not None:
            return style
        return attrs.evolve(style, background=color)

    @override
    def shown_cell_styles(self) -> dict[tuple[int, int], CellStyle]:
        styles = super().shown_cell_styles()
        if len(self._column_colors) == 0:
            return styles
        for position, row in enumerate(self.shown_rows):
            for column in self._color_ranges:
                color = self._column_colors.get((row, column))
                style = styles.get((position, column), PLAIN_CELL)
                if color is not None and style.background is None:
                    styles[position, column] = attrs.evolve(style, background=color)
        return styles

    @property
    def selected_record(self) -> Optional[RecordT]:
        """Get the first selected record, or None if no row is selected."""
        return self.records[self.selected_rows[0]] if len(self.selected_rows) > 0 else None

    @property
    def selected_records(self) -> list[RecordT]:
        """Get the selected records, as `selected_rows` lists them."""
        return [self.records[row] for row in self.selected_rows]

    def structure_records(self, data: Any) -> list[RecordT]:
        """Build records of `record_type` from their saved data."""
        return cast("list[RecordT]", CONVERTER.structure(data, cast("Any", list)[self.record_type]))

    def _cells(self, record: Any, columns: Sequence[Column]) -> list[str]:
        # the common case without a call more per cell: it runs for each cell of the table
        return [
            _cell_text(getattr(record, column.field))
            if column.text is None
            else self._column_text(column.text, getattr(record, column.field))
            for column in columns
        ]

    def _column_text(self, text: Callable[[Any], str], value: Any) -> str:
        """Show `value` as a column's `Column.text` says, translated."""
        return cast("str", translate_again(text(value), self._tr))

    @override
    def _column_type(self, column: int) -> Any:
        """Get the type of the column's field, by which its cells sort and filter."""
        assert column < len(self.columns)  # a sort's, a filter's or a header's: one of them
        try:
            fields = attrs.fields_dict(attrs.resolve_types(self.record_type))
        except TypeError:  # a table not knowing its records' type: its cells are text
            return str
        field = fields.get(self.columns[column].field)
        return str if field is None else field.type

    @override
    def _cell_value(self, row: int, column: int) -> Any:
        # the rows are the records' cells, under their columns
        assert row < len(self.records)
        assert column < len(self.columns)
        return _sort_value(getattr(self.records[row], self.columns[column].field))

    @override
    def _web_cells(self) -> dict[int, WebCell]:
        return {i: column.web for i, column in enumerate(self.columns) if column.web is not None}

    @override
    def _web_value(self, row: int, column: int) -> Any:
        return getattr(self.records[row], self.columns[column].field)

    @override
    def _field_type(self, row: int, column: int) -> Any:
        fields = attrs.fields_dict(attrs.resolve_types(type(self.records[row])))
        return fields[self.columns[column].field].type

    @override
    def _row_identity(self, row: int, edited: Collection[int]) -> str:
        if type(self).detail_key is not RecordTableView.detail_key:
            return repr(self.detail_key(self.records[row]))
        # without a key, the cells that the scripts leave alone
        return repr([cell for i, cell in enumerate(self.rows[row]) if i not in edited])

    @override
    def _row_record(self, row: int) -> object:
        return self.records[row]

    @override
    def _edit_value(
        self, row: int, column: int, value: Any, applying: contextlib.AbstractContextManager[None]
    ) -> object:
        made: list[RecordT] = []

        def emit(row: int, column: int, text: str) -> bool:
            return self._emit_value(row, column, text, value, applying, made)

        if self._emit_with(row, column, _cell_text(value), emit):
            text = self.rows[row][column]
            emit_if_made(cast("View", self), "cell_edit_applied", row, column, text)
        return made[0] if len(made) > 0 else None

    def _refuse_edit(self, message: str, column: int, text: str) -> None:
        """Tell the user why the table refuses their edit of `column` to `text`."""
        main_view = main_view_of(self)
        if main_view is not None:
            main_view.notify(message.format(header=self.headers[column], text=text), LogType.ERROR)

    def _refuse_value(self, column: int, text: str) -> None:
        self._refuse_edit(self.tr('{header}: "{text}" isn\'t a valid value'), column, text)

    @override
    def _emit_edit(self, row: int, column: int, text: str) -> bool:
        try:
            value = _parse_cell(text, self._field_type(row, column))
        except _BAD_STATE_ERRORS as error:
            self._refuse_value(column, text)
            raise EditRefusedError from error
        return self._emit_value(row, column, text, value, contextlib.nullcontext(), [])

    def _emit_value(  # noqa: PLR0913 (what `_edit_value` adds to an edit)
        self,
        row: int,
        column: int,
        text: str,
        value: Any,
        applying: contextlib.AbstractContextManager[None],
        made: list[RecordT],
    ) -> bool:
        """Emit the edit of a cell to `value`, which shows as `text`, as `_emit_edit` does.

        `made` gets the new record, before the callbacks do. See `_edit_value` for `applying`.
        """
        old = self.records[row]
        name = self.columns[column].field
        try:
            # with the record's own checks. `old` as `Any`: mypy's attrs plugin doesn't take a bound
            # type variable
            new: RecordT = attrs.evolve(cast("Any", old), **{name: value})
        except _BAD_STATE_ERRORS as error:
            self._refuse_value(column, text)
            raise EditRefusedError from error
        if self._has_details() and any(
            self.detail_key(record) == self.detail_key(new)
            for position, record in enumerate(self.records)
            if position != row
        ):
            # the records then have two details with one key
            self._refuse_edit(self.tr('{header}: another row has "{text}"'), column, text)
            raise EditRefusedError
        assert self._edited_rows is not None  # set by `emit_cell_edited`, its only caller
        # as the table will show it, to keep it selected once the records come back
        self._edited_rows[row] = self._cells(new, self.columns)
        made.append(new)
        records, rows = self.records, self.rows
        super()._emit_edit(row, column, text)
        self.record_edited.emit(old, new)
        if self.records is not records or self.rows is not rows:
            return False
        # the edited row keeps its detail, its expansion and its menu, if its key changed
        self._renamed = (self.detail_key(old), self.detail_key(new))
        with applying:
            self.records = [*records[:row], new, *records[row + 1 :]]
        return True


@attrs.frozen
class SourceColumn:
    """A column of a `TableSource`: the values it holds, under `header`."""

    #: the name the source knows the column by, e.g. a record's field or a query's column
    name: str
    header: str
    #: the type of its values, which sets how they sort and filter (see `column_kind`)
    type: Any = str


@attrs.frozen
class Sort:
    """The order of a table's rows: by the values of the column named `column`."""

    column: str
    descending: bool = False


IdT = TypeVar("IdT")


class TableSource(Protocol[IdT]):
    """The rows of a large table, each known by its id, which the table reads in windows.

    The source sorts, searches and filters its rows itself (e.g. in SQL), so that a table
    never reads them all: it asks once for the ids of the rows it shows, in order, then
    for the cells of the rows on screen. `changed` says the rows changed, so the table
    reads them again. An id is a hashable value that stays its row's own while the rows
    change (e.g. a primary key), so that a table's selection stays on its rows.
    `ListSource` is a source of records in memory.

    A source whose ids are only positions also has a ``row_ids_scope`` attribute: a new
    object each time that new rows replace the others, which clears a table's selection,
    unless the source had no rows before.

    A source may also have a ``column_range(name)`` method: the lowest and the highest
    finite number of a column of numbers (`has_range`), over all its rows, or None without
    one. A table colors a column by a scale without a range of its own with it
    (`SourceTableView.column_colors`). For a scale with a `LogSpacing`, a source has a
    ``lowest_positive(name)`` method too: the lowest finite number over 0 of the column, or None
    without one. `ListSource`, `DataFrameSource` and `SqliteSource` have both.
    """

    @property
    def columns(self) -> Sequence[SourceColumn]:
        """Get the columns, in the order a table shows them."""
        ...

    @property
    def changed(self) -> SignalNoArgs:
        """Get the signal emitted once the rows changed."""
        ...

    def count(self) -> int:
        """Get the number of rows, before any search or filter."""
        ...

    def ordered_ids(
        self, sort: Optional[Sort], search: str, filters: Mapping[str, Filter]
    ) -> Sequence[IdT]:
        """Get the ids of the rows that `search` and `filters` pass, in the order of `sort`.

        `search` keeps the rows where the cell of a text column contains it, ignoring case;
        a blank one keeps every row. `filters` holds a `Filter` by column name (see
        `parse_filter`), which a cell passes as `Filter.matches` says. `sort` orders the
        rows by a column's values, text ignoring case, the empty cells last in both orders
        and equal cells in the source's order. Without it, the rows keep the source's
        order. Raise `ValueError` for a column the source doesn't have.
        """
        ...

    def cells(self, ids: Sequence[IdT], columns: Sequence[str]) -> Mapping[IdT, Sequence[Any]]:
        """Get the values of the rows `ids` in `columns`, by id; an id now gone is left out.

        Raise `ValueError` for a column the source doesn't have.
        """
        ...


class ListSource(Generic[RecordT]):
    """A `TableSource` of `attrs` records in memory: a row per record, a column per header.

    Build it with the records' type and the headers by field:
    ``ListSource(Room, {"name": T("Room"), "temperature": T("Temperature")})``. A row's id
    is its index in `records`, or its `id_field` when it has one: then new records keep a
    table's selection on the same records. Assign new `records` to change the rows, which
    emits `changed`. It sorts, searches and filters as a `RecordTableView` does: an enum
    by its text, as shown.
    """

    def __init__(
        self,
        record_type: type[RecordT],
        headers: Mapping[str, str],
        records: Sequence[RecordT] = (),
        *,
        id_field: Optional[str] = None,
    ) -> None:
        fields = attrs.fields_dict(attrs.resolve_types(record_type))
        for name in [*headers, *([] if id_field is None else [id_field])]:
            if name not in fields:
                msg = f"Cannot build a ListSource of {record_type.__name__}: no field {name!r}."
                raise ValueError(msg)
        self._columns = {
            name: SourceColumn(name, header, fields[name].type) for name, header in headers.items()
        }
        self._id_field = id_field
        self._changed = SignalNoArgs()
        self._records: tuple[RecordT, ...] = ()
        #: the records by id, in their order
        self._rows: dict[Hashable, RecordT] = {}
        self._set_records(records)

    @property
    def columns(self) -> Sequence[SourceColumn]:
        return tuple(self._columns.values())

    @property
    def changed(self) -> SignalNoArgs:
        return self._changed

    @property
    def records(self) -> Sequence[RecordT]:
        return self._records

    @records.setter
    def records(self, records: Sequence[RecordT]) -> None:
        self._set_records(records)
        self._changed.emit()

    def count(self) -> int:
        return len(self._records)

    def _set_records(self, records: Sequence[RecordT]) -> None:
        rows = {
            index if self._id_field is None else getattr(record, self._id_field): record
            for index, record in enumerate(records)
        }
        if len(rows) != len(records):
            msg = f"Cannot set the records of a ListSource: two have the same {self._id_field}."
            raise ValueError(msg)
        self._records = tuple(records)
        self._rows = rows
        #: a new object for new rows: an index names another record in them (see `TableSource`)
        self.row_ids_scope = None if self._id_field is not None else object()

    def ordered_ids(
        self, sort: Optional[Sort], search: str, filters: Mapping[str, Filter]
    ) -> list[Hashable]:
        for name in [*filters, *([] if sort is None else [sort.column])]:
            self._column(name)
        needle = search.strip().casefold()
        searched = [
            column.name
            for column in self._columns.values()
            if column_kind(column.type) is ColumnKind.TEXT
        ]
        # the records once: in a job, the main thread may assign new ones meanwhile
        rows = self._rows
        ids: list[Hashable] = list(rows)
        if needle != "":
            ids = [
                row_id
                for row_id in ids
                if any(needle in self._text(rows[row_id], name).casefold() for name in searched)
            ]
        for name, row_filter in filters.items():
            # the value alone: a cell's text is slow to write, and a comparison doesn't read it
            ids = [row_id for row_id in ids if row_filter.matches(self._value(rows[row_id], name))]
        if sort is None:
            return ids
        return _sorted_by(
            ids,
            lambda row_id: self._value(rows[row_id], sort.column),
            lambda row_id: self._text(rows[row_id], sort.column),
            is_text=column_kind(self._column(sort.column).type) is ColumnKind.TEXT,
            descending=sort.descending,
        )

    def cells(self, ids: Sequence[Hashable], columns: Sequence[str]) -> dict[Hashable, list[Any]]:
        names = [self._column(name).name for name in columns]
        rows = self._rows  # once, as `ordered_ids` does
        return {
            row_id: [getattr(rows[row_id], name) for name in names]
            for row_id in ids
            if row_id in rows
        }

    def column_range(self, name: str) -> Optional[tuple[float, float]]:
        """Get the lowest and the highest finite number of a column of numbers, or None."""
        if not has_range(self._column(name).type):
            return None
        values = [finite_number(getattr(record, name)) for record in self._records]
        numbers = [value for value in values if value is not None]
        return (min(numbers), max(numbers)) if len(numbers) > 0 else None

    def lowest_positive(self, name: str) -> Optional[float]:
        """Get the lowest finite number over 0 of a column of numbers, or None."""
        if not has_range(self._column(name).type):
            return None
        values = (finite_number(getattr(record, name)) for record in self._records)
        return min((value for value in values if value is not None and value > 0), default=None)

    def _column(self, name: str) -> SourceColumn:
        column = self._columns.get(name)
        if column is None:
            msg = f"Cannot read the column {name!r} of a ListSource: it has none of this name."
            raise ValueError(msg)
        return column

    @staticmethod
    def _value(record: Any, name: str) -> Any:
        return _sort_value(getattr(record, name))

    @staticmethod
    def _text(record: Any, name: str) -> str:
        return _cell_text(getattr(record, name))


#: the text of a large table: what the web says without rows, and its export's action
SOURCE_TABLE_TEXTS: Mapping[str, str] = {"empty": T("No rows"), "export": T("Export CSV")}

#: the rows a `SourceTableView` reads from its source at once, from a multiple of it on
SOURCE_TABLE_WINDOW = 200
#: the rows whose values a `SourceTableView` keeps, the ones read last
SOURCE_TABLE_CACHE = 1_000
#: the rows from which a `SourceTableView` orders its source's in a job, on Qt and Textual
SOURCE_TABLE_JOB_ROWS = 100_000
#: a table's row ids before its first source
_NO_ROW_IDS = object()


class _WeakCallback:
    """A view's method connected to a signal, held weakly, and called no more once dropped.

    So a source outliving its table (e.g. the model's) keeps no table alive, and calls
    none that replaced it.
    """

    def __init__(self, method: Callable[[], None]) -> None:
        self._method: Optional[weakref.WeakMethod[Callable[[], None]]] = weakref.WeakMethod(method)

    def drop(self) -> None:
        self._method = None

    def __call__(self) -> None:
        method = None if self._method is None else self._method()
        if method is not None:
            method()


class _Order(NamedTuple):
    """The rows a `SourceTableView` shows, as its source ordered them."""

    #: the source's rows' count, if counted with the order
    total: Optional[int]
    #: None: the ranges alone were read, the rows keep their order
    ids: Optional[Sequence[Any]]
    #: the ids selected when the order was asked, and those of them that it shows
    asked: SelectedIds
    shown: SelectedIds
    #: the range each colored column colors by, if read with the order
    ranges: Optional[dict[str, Optional[tuple[float, float]]]] = None


def _ordered_ids(
    _job: Optional[Job[_Order]],
    source: TableSource[Any],
    settings: Optional[tuple[Optional[Sort], str, Mapping[str, Filter]]],
    *,
    is_counting: bool,
    selected: SelectedIds,
    colors: Optional[Mapping[str, ColorScale]] = None,
) -> _Order:
    """Ask `source` for its rows' count, if `is_counting`, then the ids of those shown.

    `settings` are the sort, the search and the filters the source orders them by. Then
    find which ids of `selected` the order shows: in a job, this pass over every id runs
    on the job's thread too. Read the range of each column of `colors` too, if given: a
    query of all the rows, as the count. Without `settings`, read the ranges alone.
    """
    total = source.count() if is_counting else None
    ranges = None if colors is None else _column_ranges(source, colors)
    if settings is None:
        return _Order(total, None, selected, selected, ranges)
    ids = compact_ids(source.ordered_ids(*settings))
    return _Order(total, ids, selected, selected.among(ids), ranges)


class _RangedSource(Protocol):
    """A source that reads a column's range (see `TableSource`)."""

    def column_range(self, name: str) -> Optional[tuple[float, float]]: ...
    def lowest_positive(self, name: str) -> Optional[float]: ...


def _column_ranges(
    source: Optional[TableSource[Any]], colors: Mapping[str, ColorScale]
) -> dict[str, Optional[tuple[float, float]]]:
    """Get the range each column of `colors` colors by in `source`'s rows.

    A scale without a range of its own takes the source's ``column_range``, which
    `_check_ranges_readable` checked.
    """
    ranges: dict[str, Optional[tuple[float, float]]] = {}
    for name, scale in colors.items():
        found = None
        if source is not None and _reads_range(scale):
            ranged = cast("_RangedSource", source)
            found = ranged.column_range(name)
            if found is not None and found[0] <= 0 and _reads_lowest_positive(scale):
                low = ranged.lowest_positive(name)
                found = None if low is None else (low, found[1])
        ranges[name] = _range_used(scale, found)
    return ranges


def _reads_range(scale: ColorScale) -> bool:
    """Tell whether `scale` takes its range from the source: it lacks a low or a high."""
    return scale.low is None or scale.high is None


def _reads_lowest_positive(scale: ColorScale) -> bool:
    """Tell whether `scale` can start only over 0, and takes its low from the source."""
    return isinstance(scale.spacing, LogSpacing) and scale.low is None


def _check_ranges_readable(
    view: object, source: Optional[TableSource[Any]], colors: Mapping[str, ColorScale]
) -> None:
    """Raise `TypeError` for a scale without a range when `source` has no ``column_range``.

    And for a `LogSpacing` without a low when it has no ``lowest_positive``.
    """
    if source is None:
        return
    for name, scale in colors.items():
        if _reads_lowest_positive(scale) and not hasattr(source, "lowest_positive"):
            msg = (
                f"Cannot color {type(view).__name__}'s column {name!r} by a LogSpacing without a"
                f" low: {type(source).__name__} has no lowest_positive. Give the scale a low over"
                " 0."
            )
            raise TypeError(msg)
        if _reads_range(scale) and not hasattr(source, "column_range"):
            msg = (
                f"Cannot color {type(view).__name__}'s column {name!r} by a scale without a"
                f" low and a high: {type(source).__name__} has no column_range. Give the scale"
                " a low and a high."
            )
            raise TypeError(msg)


@attrs.frozen
class _Asked:
    """What gives the rows of a large table their order, and the first version of them."""

    source: Optional[TableSource[Any]]
    #: the sort, the search and the filters
    settings: tuple[Any, ...]
    version: int


@define_view
class SourceTableView(EnlargeMixin, View):
    """A large table, whose rows a source keeps and the table reads a window at a time.

    On the web and Textual, choose it over a `TableView` past about 1,000 rows. The user
    doesn't edit its cells.

    `source` (a `TableSource`) sorts, searches and filters the rows. For each
    `sort_column`, `sort_descending`, `search` and `filters`, the view asks it once for
    the ids of the rows shown, in order, and keeps only these ids (in an `array` when
    they are integers). `rows` gives the cells of the rows at some positions, formatted
    as `column_formats` says. It reads them from the source by windows of
    `SOURCE_TABLE_WINDOW` rows, and keeps the values of the last `SOURCE_TABLE_CACHE` rows.
    The source's `changed` makes it read the order and the cells again. A source of
    `SOURCE_TABLE_JOB_ROWS` rows or more orders them in a job on Qt and Textual
    (`is_ordering`), and `ordered` emits once the rows have their new order.

    The columns are the source's, by name: `sort_column`, the keys of `filters` and of
    `column_formats`. A filter is the text the user typed (see `parse_filter`), and the
    search looks in the text columns. The user selects rows as `selection_mode` allows:
    `selected_ids` holds their ids in the order they were selected, and `selection_changed`
    emits them when the user changes them. Read them as a list that never changes. A range
    of rows is kept as its two ends, whatever its length. ``list(view.selected_ids)`` makes a
    plain list. The ids the app sets are kept as they are. A new order (a search, a
    filter, the source's `changed`) drops the selected rows it hides, and
    `selection_changed` emits. `row_activated` emits a row's id (a double click, Enter,
    or a click with `activates_on_click`, as on `TableView`).

    A study saves the settings and `selected_ids`, as JSON values (e.g. integers), and
    never the rows or the source: the app gives the view its source again.

    Each backend scrolls the rows, drawing only those around the view. A click on a
    column's header sorts by it (`sort_by`). A click on a row selects it (`select_at`);
    Shift+click or Shift+Space extends the selection (`extend_to`), and a double click or
    Enter activates the row (`activate_at`). Ctrl+C copies the selected rows to the
    clipboard (`selection_text`). Export CSV writes the rows shown to a file
    (`export_csv`): Qt's button and context menu, Textual's key `e`, the web's link above the
    rows.
    `export_filename` None takes Export CSV away, e.g. from a list with nothing to keep.
    Export CSV writes a text that a spreadsheet would run as a formula, such as ``=1+1``,
    after a ``'``, which the spreadsheet reads as text, and such a formula after a ``;`` or a
    carriage return too.
    `csv_escapes_formulas` False keeps the exact values, for a program that reads the file.

    `column_colors` colors each cell of a column by its value, with a `ColorScale`, its text
    black or white on it (`cell_colors`). A scale without a range takes the lowest and the
    highest number of the column, in all the source's rows, whatever the search and the
    filters show: the source's ``column_range`` computes them (see `TableSource`), with the
    order, in its job, again on its `changed`, and alone for new `column_colors`. A source
    without it needs scales with a `low` and a `high`.
    `fill_legend` shows a column's scale in a `ColorLegendView`.

    Each row starts with its position among the rows shown, from 1. The positions stay in
    order when a sort moves the rows. `shows_row_numbers` False hides them, e.g. when the
    rows have a number of their own.

    While `filterable_columns` names columns, a filter bar shows above the rows, as a
    `TableView`'s: a search, "+ Filter" opening an editor of a column and a value, and the
    filters as chips. It counts the rows shown while some are hidden (`count_text`).
    """

    _renderer_key = "source_table"

    def _check_sort_column(self, _attribute: attrs.Attribute[Any], column: Optional[str]) -> None:
        if column is not None:
            self._source_column(column, "sort by")

    def _check_filters(self, _attribute: attrs.Attribute[Any], filters: dict[str, str]) -> None:
        for column, text in filters.items():
            parse_filter(text, self._source_column(column, "filter").type)

    def loadable(self, name: str, value: Any) -> Any:
        """Get the part of a saved field (`name`) that the table still takes.

        A filter on a column that the source no longer has is left out, and so are a filter
        whose text no longer fits its column, and the selected ids that the table no longer
        selects.
        """
        table = type(self).__name__
        if name == "filters":
            names = None if self.source is None else {c.name for c in self.source.columns}
            kept = {
                column: text
                for column, text in value.items()
                if (names is None or column in names) and self.filter_error(column, text) is None
            }
            for column in (c for c in value if c not in kept):
                leave_out(_FILTER_LEFT_OUT, table, column)
            return kept
        if name == "selected_ids":
            ids: Sequence[Any] = list(dict.fromkeys(value))
            if self.selection_mode is SelectionMode.SINGLE:
                ids = ids[:1]
            if len(ids) != len(value):  # a study's come in a tuple
                leave_out(_SELECTION_LEFT_OUT, table, "selected_ids", len(ids), len(value))
            return ids
        return value

    def _check_selected_ids(self, _attribute: attrs.Attribute[Any], ids: Sequence[Any]) -> None:
        name = type(self).__name__
        if self.selection_mode is SelectionMode.SINGLE and len(ids) > 1:
            msg = f"Cannot set {name}.selected_ids to {ids}: the table selects a single row."
            raise ValueError(msg)
        # the table's own hold no id twice
        if not isinstance(ids, SelectedIds) and len(set(ids)) != len(ids):
            msg = f"Cannot set {name}.selected_ids to {ids}: a row is selected twice."
            raise ValueError(msg)

    def _check_column_colors(
        self, _attribute: attrs.Attribute[Any], colors: dict[str, ColorScale]
    ) -> None:
        for column in colors:
            self._source_column(column, "color")

    def _reconcile_column_colors(
        self, attribute: attrs.Attribute[Any], colors: dict[str, ColorScale]
    ) -> dict[str, ColorScale]:
        """Read the columns' ranges, not the order, and have the renderer show the scales.

        A scale with its own range reads nothing. The others read theirs in a job when the
        source has many rows, as its order: the scales show with the old ranges until it's
        over. While the order is read, it reads them too, once more.
        """
        _check_ranges_readable(self, self.source, colors)  # first: refused, nothing changes
        set_value(self, attribute.name, colors)
        if self._ordering:  # its ranges are the old scales': the order and them again
            self._rerange = True
            self._read_order()
        elif self.source is None or not any(map(_reads_range, colors.values())):
            self._set_color_ranges(_column_ranges(self.source, colors))
            self._repaint_colors()
        else:
            self._rerange = True
            self._read_order(ranges_only=True)  # without a job: shown already
        if self._ordering:
            self._repaint_colors()
        return colors

    def _repaint_colors(self) -> None:
        """Have the renderer draw the rows shown again, in their columns' colors."""
        renderer = self.renderer
        if isinstance(renderer, (Renderer, RendererContainer)):
            renderer.refresh_attribute("column_colors", self.column_colors)

    def _reconcile_source(
        self, attribute: attrs.Attribute[Any], source: Optional[TableSource[Any]]
    ) -> Optional[TableSource[Any]]:
        """Read the new source's rows, and read them again each time they change.

        The renderer shows the new source's columns, e.g. in the filter bar. The filters,
        the sort and the colors on columns it doesn't have go: they'd filter, sort and
        color nothing, and the bar couldn't show them.
        """
        names = None if source is None else {column.name for column in source.columns}
        colors = {
            name: scale
            for name, scale in self.column_colors.items()
            if names is None or name in names
        }
        _check_ranges_readable(self, source, colors)  # first: refused, nothing changes
        set_value(self, attribute.name, source)
        if source is not None:
            self._drop_other_columns_settings(source)
        if self._listener is not None:
            # the old source's `changed` keeps it, inert: a signal can't drop one callback
            self._listener.drop()
            self._listener = None
        if source is not None:
            self._listener = _WeakCallback(self._read_source_again)
            source.changed.connect(self._listener)
        self._source_changed()
        renderer = self.renderer
        if isinstance(renderer, (Renderer, RendererContainer)):
            renderer.refresh_attribute(attribute.name, source)
        return source

    def _drop_other_columns_settings(self, source: TableSource[Any]) -> None:
        """Drop the filters and the sort on columns `source` doesn't have, e.g. set before it."""
        names = {column.name for column in source.columns}
        fields = attrs.fields(cast("type[AttrsInstance]", type(self)))
        filters = {name: text for name, text in self.filters.items() if name in names}
        if filters != self.filters:
            _store(self, fields.filters, filters)
        if self.sort_column is not None and self.sort_column not in names:
            _store(self, fields.sort_column, None)
            _store(self, fields.sort_descending, value=False)
        colors = {name: scale for name, scale in self.column_colors.items() if name in names}
        if colors != self.column_colors:
            _store(self, fields.column_colors, colors)

    def _reconcile_mode(
        self, attribute: attrs.Attribute[Any], mode: SelectionMode
    ) -> SelectionMode:
        """Keep only the first selected row when the table comes to select a single one."""
        self._range_start = None  # the click before the change starts no range
        if mode is SelectionMode.SINGLE and len(self.selected_ids) > 1:
            self.selected_ids = self.selected_ids[:1]
        return cast("SelectionMode", notify_renderer(self, attribute, mode))

    def _reorder(self, attribute: attrs.Attribute[Any], value: Any) -> Any:
        """Read the order of the rows as `value` sorts or filters them."""
        if getattr(self, attribute.name) == value:
            return value
        _store(self, attribute, value)
        self._read_order()
        return value

    def _relabel(self, attribute: attrs.Attribute[Any], value: Any) -> Any:
        """Set a text, then notify the renderer: the count and the filters read it in the view."""
        _store(self, attribute, value)
        return value

    #: the most height on screen, in pixels (a terminal line is about 16 pixels): the table
    #: scrolls its other rows; None: the backend's own, 36rem at most on the web, the column's
    #: spare height on Qt, as tall as its rows in a column on Textual. The app's layout: a
    #: study doesn't save it
    max_height: Optional[int] = attrs.field(
        default=None, validator=[_check_height], metadata={OMIT: True}
    )
    # first: the settings check their columns against it
    source: Optional[TableSource[Any]] = attrs.field(
        default=None, on_setattr=_reconcile_source, repr=False, metadata={OMIT: True}
    )
    #: the format of each column's values, by column name (e.g. ``".6g"``): `format`'s
    column_formats: dict[str, str] = attrs.field(factory=dict[str, str])
    #: the scale coloring each column's cells, by column name; the app's, not a study's
    column_colors: dict[str, ColorScale] = attrs.field(
        factory=dict[str, ColorScale],
        validator=[_check_column_colors],
        on_setattr=[attrs.setters.validate, _reconcile_column_colors],
        metadata={OMIT: True},
    )
    #: the text the web shows (see `SOURCE_TABLE_TEXTS`)
    texts: dict[str, str] = attrs.field(
        factory=lambda: dict(SOURCE_TABLE_TEXTS), metadata={UI_TEXT: True}
    )
    #: the text of the filter bar, by what it's for (see `FILTER_TEXTS`)
    filter_texts: dict[str, str] = attrs.field(
        factory=lambda: dict(FILTER_TEXTS), on_setattr=_relabel, metadata={UI_TEXT: True}
    )
    #: the columns the user filters in the table's bar, by name: none hides the bar
    filterable_columns: list[str] = attrs.field(factory=list[str])
    #: the name Export CSV offers for the file; the app's, not a study's. None: no Export CSV
    export_filename: Optional[str] = attrs.field(default="table.csv", metadata={OMIT: True})
    #: whether Export CSV writes a text that starts as a formula, such as ``=1+1``, after a
    #: ``'``, which a spreadsheet reads as text; the app's, not a study's
    csv_escapes_formulas: bool = attrs.field(default=True, metadata={OMIT: True})
    selection_mode: SelectionMode = attrs.field(
        default=SelectionMode.SINGLE, on_setattr=_reconcile_mode
    )
    sort_column: Optional[str] = attrs.field(
        default=None,
        validator=[_check_sort_column],
        on_setattr=[attrs.setters.validate, _reorder],
    )
    sort_descending: bool = attrs.field(default=False, on_setattr=_reorder)
    #: text the shown rows contain in a text column, ignoring case
    search: str = attrs.field(default="", on_setattr=_reorder)
    #: the filters by column name, as typed (see `parse_filter`)
    filters: dict[str, str] = attrs.field(
        factory=dict[str, str],
        validator=[_check_filters],
        on_setattr=[attrs.setters.validate, _reorder],
    )

    def _reconcile_selected(
        self, attribute: attrs.Attribute[Any], ids: Sequence[Any]
    ) -> Sequence[Any]:
        """Keep the selected ids as `SelectedIds`, and notify the renderer."""
        return cast("Sequence[Any]", notify_renderer(self, attribute, SelectedIds.of(ids)))

    # after the settings: loading saved state selects the rows once in their order
    selected_ids: Sequence[Any] = attrs.field(
        factory=SelectedIds,
        validator=[_check_selected_ids],
        on_setattr=[attrs.setters.validate, _reconcile_selected],
    )
    # signals
    selection_changed: Signal[Sequence[Any]] = attrs.Factory(Signal[Sequence[Any]])
    row_activated: Signal[Any] = attrs.Factory(Signal[Any])
    #: whether a click opens a row too, instead of a double click: the app's, not a study's
    activates_on_click: bool = attrs.field(default=False, metadata={OMIT: True})
    #: whether each row shows its position, from 1, before its first column; the app's, not a
    #: study's
    shows_row_numbers: bool = attrs.field(default=True, metadata={OMIT: True})
    #: the rows shown have a new order, e.g. to show `row_count`: a sort, a search, a
    #: filter, the source's change
    ordered: SignalNoArgs = attrs.Factory(SignalNoArgs)
    #: the ids of the rows shown, in order
    _order: Sequence[Any] = attrs.field(factory=list, init=False, repr=False, metadata={OMIT: True})
    #: the values of the rows read last, by id, the oldest first
    _cache: OrderedDict[Any, Sequence[Any]] = attrs.field(
        factory=OrderedDict, init=False, repr=False, metadata={OMIT: True, _DATA: True}
    )
    #: the number of the source's rows, before any search or filter
    _total: int = attrs.field(default=0, init=False, repr=False, metadata={OMIT: True})
    #: the position the user clicked last, where a range they extend starts
    _range_start: Optional[_RangeStart] = attrs.field(
        default=None, init=False, repr=False, metadata={OMIT: True}
    )
    #: the source whose ids `_order` holds
    _order_source: Optional[TableSource[Any]] = attrs.field(
        default=None, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: which rows the ids of the last source name (see `_drop_selection_of_other_rows`)
    _row_ids_scope: Optional[object] = attrs.field(
        default=_NO_ROW_IDS, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: a job is ordering the rows
    _ordering: bool = attrs.field(default=False, init=False, repr=False, metadata={OMIT: True})
    #: the main view's jobs' `running_changed` is connected
    _watches_jobs: bool = attrs.field(default=False, init=False, repr=False, metadata={OMIT: True})
    #: connected to the source's `changed`, until the source is replaced
    _listener: Optional[_WeakCallback] = attrs.field(
        default=None, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: the requests for the order: each new one makes the orders asked before outdated
    _order_request: int = attrs.field(default=0, init=False, repr=False, metadata={OMIT: True})
    #: the latest request waits for the job running to be over
    _order_pending: bool = attrs.field(default=False, init=False, repr=False, metadata={OMIT: True})
    #: the source changed since `_total` counted its rows: the next order counts them
    _recount: bool = attrs.field(default=False, init=False, repr=False, metadata={OMIT: True})
    #: whether new rows cleared the selection, not yet emitted: they are still being ordered
    _selection_cleared: bool = attrs.field(
        default=False, init=False, repr=False, metadata={OMIT: True}
    )
    #: counts the new orders of the rows: a position posted from a page that shows an older one
    #: can be another row's
    _rows_version: int = attrs.field(
        default=0, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: whether the source of `_row_ids_scope` had no rows, so that its ids named none
    _scope_had_no_rows: bool = attrs.field(
        default=False, init=False, repr=False, metadata={OMIT: True}
    )
    #: the source and the settings of the rows shown; None: no rows read yet
    _asked: Optional[_Asked] = attrs.field(
        default=None, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: the range each colored column colors by, by name; None: no number to color
    _color_ranges: dict[str, Optional[tuple[float, float]]] = attrs.field(
        factory=dict, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: the source or the scales changed since `_color_ranges` were read: the next order
    #: reads them
    _rerange: bool = attrs.field(default=False, init=False, repr=False, metadata={OMIT: True})
    #: the legend of each colored column, by name (see `fill_legend`)
    _legends: dict[str, ColorLegendView] = attrs.field(
        factory=dict, init=False, repr=False, eq=False, metadata={OMIT: True}
    )

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        # once checked: the validator takes the ids given
        set_value(self, "selected_ids", SelectedIds.of(self.selected_ids))
        self.source = self.source

    @property
    def headers(self) -> list[str]:
        """Get the headers of the source's columns, in its order."""
        if self.source is None:
            return []
        return [translate_again(column.header, self._tr) for column in self.source.columns]

    @property
    def column_names(self) -> list[str]:
        """Get the names of the source's columns, in its order."""
        return [] if self.source is None else [column.name for column in self.source.columns]

    @property
    def row_count(self) -> int:
        """Get the number of rows shown: the rows the search and the filters pass."""
        return len(self._order)

    def sort_by(self, column: str) -> None:
        """Sort as a click on the column's header does: ascending, descending, then not.

        The source orders the rows once, for the column and the direction together.
        """
        fields = attrs.fields(cast("type[AttrsInstance]", type(self)))
        self._check_sort_column(fields.sort_column, column)
        if self.sort_column != column:
            settings: tuple[Optional[str], bool] = (column, False)
        elif not self.sort_descending:
            settings = (column, True)
        else:
            settings = (None, False)
        for attribute, value in zip((fields.sort_column, fields.sort_descending), settings):
            _store(self, attribute, value)
        self._read_order()

    @property
    def count_text(self) -> str:
        """Count the rows shown, while the search or the filters hide some: else "".

        E.g. "1,234 of 1,000,000", in `filter_texts`' words.
        """
        if self.row_count == self._total or self._order_source is not self.source:
            return ""  # all shown, or the source's rows not ordered yet
        count = self.filter_texts.get("count", "")
        return count.format(shown=f"{self.row_count:,}", total=f"{self._total:,}")

    def filter_error(self, column: str, text: str) -> Optional[str]:
        """Say why `text` can't filter `column`, translated; None if it can."""
        return _filter_error(self.tr, text, self._source_column(column, "filter").type)

    def filter_takes_pattern(self, column: str) -> bool:
        """Tell whether a regular expression filters `column`: a text column."""
        column_type = self._source_column(column, "filter").type
        return take_filter_patterns() and column_kind(column_type) is ColumnKind.TEXT

    def filter_placeholder(self, column: str, *, is_pattern: bool = False) -> str:
        """Hint at what filters `column`, translated: a regular expression, or else text."""
        field_type = self._source_column(column, "filter").type
        return _filter_placeholder(self.tr, field_type, is_pattern=is_pattern)

    def filter_chip(self, column: str) -> str:
        """Show the filter of `column` as its chip does: its header, then the text typed."""
        header = self.header(column)
        takes_pattern = self.filter_takes_pattern(column)
        return _filter_chip(
            self.filter_texts, header, self.filters[column], takes_pattern=takes_pattern
        )

    def header(self, column: str) -> str:
        """Get the header of the source's column `column`, translated."""
        names = self.column_names
        return self.headers[names.index(column)] if column in names else column

    def selection_text(self) -> str:
        """Get the selected rows as Ctrl+C copies them: tab-separated text, a line per row.

        The rows in their order, the cells as the table shows them, without the headers,
        as a spreadsheet takes them. A tab or a line break in a cell is a space. The rows
        are read from the source a window at a time, outside the table's cache.
        """
        return "".join(self._selection_chunks())

    def _selection_chunks(self) -> Iterator[str]:
        """Get `selection_text` in pieces, a window of rows each, so that it needn't fit in memory.

        The rows selected at the call, in the order shown then, as `csv_chunks`.
        """
        source = self.source
        if source is None or len(self.selected_ids) == 0:
            return iter(())
        columns = source.columns
        names = [column.name for column in columns]
        parts = self._selection.in_order_of(self._order)

        def chunks() -> Iterator[str]:
            line_break = ""
            for ids, first, stop in parts:
                for start in range(first, stop, SOURCE_TABLE_WINDOW):
                    window = ids[start : min(start + SOURCE_TABLE_WINDOW, stop)]
                    values = source.cells(window, names)
                    lines = (
                        "\t".join(
                            " ".join(cell.split())
                            for cell in self._cells(columns, values.get(row_id, ()))
                        )
                        for row_id in window
                    )
                    yield line_break + "\n".join(lines)
                    line_break = "\n"

        return chunks()

    def csv_chunks(self) -> Iterator[str]:
        """Get the rows shown as CSV, in pieces: the headers, then a window of rows each.

        The rows in their order, each value in full, not as `column_formats` shows it:
        None as an empty cell, an enum by its value, a date as ISO. A header or a value that
        isn't a number gets a ``'`` before a formula's start, at its start or after a ``;`` or
        a carriage return, unless `csv_escapes_formulas` is False. The order is the one
        shown at the call: a new order, while the pieces are read, changes none of them.
        The rows are read from the source a window at a time, outside the table's cache.
        """
        source, order = self.source, self._order
        if source is None:
            return iter(())
        names = [column.name for column in source.columns]
        escapes_formulas = self.csv_escapes_formulas
        headers = (
            [escaped_formula(header) for header in self.headers]
            if escapes_formulas
            else self.headers
        )

        def chunks() -> Iterator[str]:
            buffer = io.StringIO()
            writer = csv.writer(buffer)
            writer.writerow(headers)
            yield buffer.getvalue()
            for start in range(0, len(order), SOURCE_TABLE_WINDOW):
                buffer.seek(0)
                buffer.truncate()
                window = order[start : start + SOURCE_TABLE_WINDOW]
                values = source.cells(window, names)
                writer.writerows(
                    [
                        _csv_text(value, escapes_formulas=escapes_formulas)
                        for value in values.get(row_id, [None] * len(names))
                    ]
                    for row_id in window
                )
                yield buffer.getvalue()

        return chunks()

    def export_csv(self, path: Path) -> None:
        """Write the rows shown to the CSV file `path`, in UTF-8, as `csv_chunks` gives them.

        In an app, a job writes them, the app staying responsive, and the status bar says
        when it's done, or a notification why it failed. Else they are written before the
        call returns.
        """
        chunks, count = self.csv_chunks(), self.row_count
        main_view = main_view_of(self)
        if main_view is None:
            _write_csv(None, chunks, path)
            return
        job = main_view.jobs.start(_write_csv, chunks, path)
        done = self.tr("Exported {count} rows to {name}.")
        failed = self.tr("Can't export to {name}: {error}.")

        def report(is_written: bool) -> None:
            if is_written:
                main_view.status_bar.show_message(done.format(count=f"{count:,}", name=path.name))

        def report_failure(error: Exception) -> None:
            main_view.notify(failed.format(name=path.name, error=error), LogType.ERROR)

        job.finished.connect(report)
        job.failed.connect(report_failure)

    def is_selected(self, row_id: Any) -> bool:
        """Tell whether the row `row_id` is selected."""
        return row_id in self.selected_ids

    @property
    def _selection(self) -> SelectedIds:
        """Get `selected_ids` as the table keeps them."""
        return cast("SelectedIds", self.selected_ids)

    def _is_selected_at(self, position: int) -> bool:
        """Tell whether the row at `position` is selected, faster than `is_selected` its id."""
        return position < len(self._order) and self._selection.holds(self._order, position)

    def select_at(self, position: int) -> None:
        """Select the row at `position` as the user's click does, and say so if it changed.

        One row at most selects it; any number of rows add it, or remove it if selected.
        """
        ids = self.ids(position, position + 1)
        if len(ids) == 0:
            return
        (row_id,) = ids
        is_single = self.selection_mode is SelectionMode.SINGLE
        adds = is_single or not self._is_selected_at(position)
        self._range_start = _RangeStart(position, adds)
        if is_single:
            self._select(SelectedIds([row_id]))
        else:
            self._select_rows(position, position + 1, adds=adds)

    def extend_to(self, position: int) -> None:
        """Add the rows from the one clicked last to `position`, as a Shift+click does.

        If that click removed its row from the selection, remove them instead. One row at
        most, or none clicked since the rows' order changed: as `select_at`.
        """
        start = self._range_start
        if self.selection_mode is SelectionMode.SINGLE or start is None:
            self.select_at(position)
            return
        first, last = sorted((start.row, max(position, 0)))
        self._select_rows(first, min(last + 1, len(self._order)), adds=start.adds)

    def _select_rows(self, first: int, stop: int, *, adds: bool) -> None:
        change = self._selection.with_rows if adds else self._selection.without_rows
        self._select(change(self._order, first, stop))

    def activate_at(self, position: int) -> None:
        """Emit `row_activated` with the id of the row at `position`, as a double click."""
        ids = self.ids(position, position + 1)
        if len(ids) > 0:
            self.row_activated.emit(ids[0])

    def activate_selected(self) -> None:
        """Emit `row_activated` with the row selected, the only one, as the user's gesture did.

        For a gesture whose selection's callbacks gave the rows a new order: the row it
        selected has moved, or is gone and nothing is selected. Selecting several, nothing
        says which row the gesture meant, and nothing emits.
        """
        if self.selection_mode is SelectionMode.SINGLE and len(self.selected_ids) == 1:
            self.row_activated.emit(self.selected_ids[0])

    def _select(self, selected: SelectedIds) -> None:
        if selected != self.selected_ids:
            self.selected_ids = selected
            self.selection_changed.emit(selected)

    def ids(self, start: int, stop: int) -> list[Any]:
        """Get the ids of the rows shown from position `start` to `stop` (excluded)."""
        return list(self._order[max(start, 0) : max(stop, 0)])

    def _position_of(self, row_id: Any) -> Optional[int]:
        """Get the position of the row `row_id` among the rows shown; None if it isn't one.

        It reads the order up to the row: for a user's action, not for each row.
        """
        try:
            return self._order.index(row_id)
        except ValueError:
            return None

    def rows(self, start: int, stop: int) -> list[tuple[Any, list[str]]]:
        """Get the id and the formatted cells of the rows shown from `start` to `stop`.

        A row gone from the source since the order was read has empty cells, until its
        `changed` reads the order again.
        """
        ids = self.ids(start, stop)
        if self.source is None or len(ids) == 0:
            return []
        for row_id in ids:  # the latest read: the windows read next don't evict them
            if row_id in self._cache:
                self._cache.move_to_end(row_id)
        if any(row_id not in self._cache for row_id in ids):
            self._read_windows(self.source, max(start, 0), max(start, 0) + len(ids))
        columns = self.source.columns
        empty = [""] * len(columns)
        rows: list[tuple[Any, list[str]]] = []
        for row_id in ids:
            values = self._cache.get(row_id)
            cells = empty if values is None else self._cells(columns, values)
            rows.append((row_id, cells))
        return rows

    def _read_windows(self, source: TableSource[Any], start: int, stop: int) -> None:
        """Read the values of the windows of rows from `start` to `stop` into the cache."""
        first = start - start % SOURCE_TABLE_WINDOW
        last = min(-(-stop // SOURCE_TABLE_WINDOW) * SOURCE_TABLE_WINDOW, len(self._order))
        ids = [row_id for row_id in self._order[first:last] if row_id not in self._cache]
        values = source.cells(ids, [column.name for column in source.columns])
        for row_id in ids:
            # a row gone: its cells are empty until the source says it changed
            self._cache[row_id] = values.get(row_id, ())
        while len(self._cache) > max(SOURCE_TABLE_CACHE, last - first):
            self._cache.popitem(last=False)

    def _cells(self, columns: Sequence[SourceColumn], values: Sequence[Any]) -> list[str]:
        if len(values) == 0:  # gone
            return [""] * len(columns)
        return [
            self._format(value, self.column_formats.get(column.name, ""))
            for column, value in zip(columns, values)
        ]

    @staticmethod
    def _format(value: Any, spec: str) -> str:
        """Format a cell's value: None as an empty cell, an enum by its text, else by `spec`."""
        if value is None or spec == "" or isinstance(value, enum.Enum):
            return _cell_text(value)
        try:
            return format(value, spec)
        except (TypeError, ValueError):  # a format for another type of value
            return _cell_text(value)

    def _source_changed(self) -> None:
        """Count the rows of the source, new or changed, then order them."""
        source = self.source
        self._selection_cleared |= self._drop_selection_of_other_rows(source)
        self._cache.clear()
        self._rerange = True  # new values: new ranges for the scales without their own
        if source is None:
            self._total, self._recount = 0, False
        elif source is not self._order_source or self._ordering_jobs() is None:
            # a new source: its count says whether a job orders its rows
            self._total, self._recount = source.count(), False
        else:
            self._recount = True  # in the ordering job, the rows' count costing a query too
        if source is not self._order_source and len(self._order) > 0:
            # the old source's ids: no row until the new source's order, selected ones kept
            self._order, self._order_source = [], None
            self._refresh_order()
        self._read_order()

    def _announce_cleared_selection(self) -> None:
        """Emit the selection cleared by new rows, now ordered, for what a callback reads."""
        is_announced, self._selection_cleared = self._selection_cleared, False
        # a selection made while a job ordered the rows was emitted, and is the current one
        if is_announced and len(self.selected_ids) == 0:
            self.selection_changed.emit(self.selected_ids)

    def _drop_selection_of_other_rows(self, source: Optional[TableSource[Any]]) -> bool:
        """Clear the selection if `source`'s ids name other rows, and tell whether it did.

        A row's position in a frame is its id there only: the same number in new rows is
        another row. The first source keeps the selection, which a study may have restored,
        and so does a source that replaces one without rows: those ids named no row.
        """
        if source is None:
            return False
        previous, had_no_rows = self._row_ids_scope, self._scope_had_no_rows
        # optional: a source whose ids are its rows' own has none
        self._row_ids_scope = getattr(source, "row_ids_scope", None)
        # counted only for positions, in memory: another source's count can cost a query
        self._scope_had_no_rows = self._row_ids_scope is not None and source.count() == 0
        if (
            previous is _NO_ROW_IDS
            or had_no_rows
            or previous is self._row_ids_scope
            or len(self.selected_ids) == 0
        ):
            return False
        self.selected_ids = []
        return True

    @property
    def total(self) -> int:
        """Get the number of the source's rows, before the search and the filters."""
        return self._total

    @property
    def is_ordering(self) -> bool:
        """Tell whether a job is ordering the rows, the old order shown meanwhile."""
        return self._ordering

    def _read_order(self, *, ranges_only: bool = False) -> None:
        """Ask the source for the ids of the rows shown, in their order, then show them.

        A source of `SOURCE_TABLE_JOB_ROWS` rows or more, in an app whose window the main
        thread draws (Qt, Textual), orders them in a job, the app staying responsive
        meanwhile (`is_ordering`). One job at a time: the settings changed while it runs
        order the rows again once it's over, its order dropped. With `ranges_only`, read the
        scales' ranges alone, the same way; while a job runs, the next order reads them.
        """
        # any order asked before, a job's still running, is outdated
        self._order_request += 1
        self._order_pending = False
        source = self.source
        jobs = self._ordering_jobs()
        if source is None:
            self._show_order(None, _Order(0, [], self._selection, SelectedIds()))
        elif jobs is None:
            settings = None if ranges_only else self._order_settings(source)
            order = _ordered_ids(
                None,
                source,
                settings,
                is_counting=self._recount,
                selected=self._selection,
                colors=self._colors_to_range(),
            )
            self._show_order(source, order)
        elif self._ordering:
            self._order_pending = True
        else:
            request = self._order_request
            self._set_ordering(is_ordering=True)
            settings = None if ranges_only else self._order_settings(source)
            job = jobs.start(
                _ordered_ids,
                source,
                settings,
                is_counting=self._recount,
                selected=self._selection,
                colors=self._colors_to_range(),
            )
            job.finished.connect(lambda order: self._ordered(request, order))
            job.failed.connect(lambda _error: self._ordered(request, None))

    def _colors_to_range(self) -> Optional[dict[str, ColorScale]]:
        """Get the scales whose ranges the next order reads; None while they're read."""
        return dict(self.column_colors) if self._rerange else None

    def _ordering_jobs(self) -> Optional[Jobs]:
        """Get the jobs to order the rows in, or None to order them on the main thread."""
        main_view = main_view_of(self)
        if main_view is None or self._total < SOURCE_TABLE_JOB_ROWS:
            return None
        renderer = main_view.renderer
        if not isinstance(renderer, MainRenderer) or not renderer.draws_on_main_thread:
            return None
        if not self._watches_jobs:
            # New and Open drop the jobs, the ordering's too: its order never comes
            main_view.jobs.running_changed.connect(self._jobs_running)
            self._watches_jobs = True
        return main_view.jobs

    def _jobs_running(self, is_running: bool) -> None:
        if not is_running and self._ordering:  # dropped
            self._set_ordering(is_ordering=False)
            self._read_order()

    def _ordered(self, request: int, order: Optional[_Order]) -> None:
        """Show the order a job got for `request`, unless a newer one was asked meanwhile.

        A newer request waiting for the job orders now; one answered at once (e.g. the
        source got smaller) is shown already: the job's order is dropped.
        """
        self._set_ordering(is_ordering=False)
        if request == self._order_request:
            if order is not None:
                self._show_order(self.source, order)
            else:  # it failed, logged: the old order stays
                self._announce_cleared_selection()
        elif self._order_pending:
            self._read_order()

    def _set_ordering(self, *, is_ordering: bool) -> None:
        self._ordering = is_ordering
        renderer = self.renderer
        if isinstance(renderer, (Renderer, RendererContainer)):
            renderer.refresh_attribute("is_ordering", is_ordering)

    @property
    def _asked_version(self) -> int:
        """Get the `_rows_version` at which the source or the settings last changed.

        New data in the same source keeps it: the web keeps where the user scrolled for it.
        """
        return 0 if self._asked is None else self._asked.version

    def _refresh_order(self) -> None:
        """Give the renderer the new `row_count`: it shows the rows from their new order."""
        self._range_start = None  # a position of the old order
        self._rows_version += 1
        source, asked = self.source, self._asked
        settings = (self.sort_column, self.sort_descending, self.search, dict(self.filters))
        if asked is None or asked.source is not source or asked.settings != settings:
            self._asked = _Asked(source, settings, self._rows_version)
        renderer = self.renderer
        if isinstance(renderer, (Renderer, RendererContainer)):
            renderer.refresh_attribute("row_count", self.row_count)

    @override
    def _show_language(self) -> None:
        """Show the headers translated, and the rows as the source now gives them."""
        self._cache.clear()
        renderer = self.renderer
        if isinstance(renderer, (Renderer, RendererContainer)):
            renderer.refresh_attribute("headers", self.headers)

    def _read_source_again(self) -> None:
        self._source_changed()

    def _set_color_ranges(self, ranges: dict[str, Optional[tuple[float, float]]]) -> None:
        """Color by `ranges` and fill the legends; the order shown with them redraws the rows."""
        self._color_ranges, self._rerange = ranges, False
        for name, legend in self._legends.items():
            if name in self.column_colors:
                _fill_legend(legend, self.column_colors[name], ranges.get(name))

    def fill_legend(self, column: str, legend: ColorLegendView) -> None:
        """Show the scale of `column` in `legend`, and the range it colors by.

        The legend follows the column: the source's `changed` fills it again. Raise
        `ValueError` when `column_colors` has no scale for `column`.
        """
        scale = self.column_colors.get(column)
        if scale is None:
            msg = f"Cannot fill a legend of {column!r}: column_colors has no scale for it."
            raise ValueError(msg)
        self._legends[column] = legend
        _fill_legend(legend, scale, self._color_ranges.get(column))

    def cell_colors(self, row_id: Any) -> list[Optional[str]]:
        """Get the background of each cell of a row that `rows` read, as #rrggbb, or None.

        By column, in the source's order; empty without `column_colors`.
        """
        values = self._cache.get(row_id, ())
        if len(self.column_colors) == 0 or self.source is None or len(values) == 0:
            return []
        colors: list[Optional[str]] = []
        for column, value in zip(self.source.columns, values):
            scale, span = self.column_colors.get(column.name), self._color_ranges.get(column.name)
            if scale is None or span is None:
                colors.append(None)
            else:
                colors.append(scale.color(value, low=span[0], high=span[1]))
        return colors

    def _show_order(self, source: Optional[TableSource[Any]], order: _Order) -> None:
        """Show the rows of `order`, drop the selected ones it hides, emit `ordered`.

        The order found which ids it shows of those selected when it was asked. Only a
        selection changed since is looked for in the order here, on this thread.
        """
        if order.total is not None:
            self._total, self._recount = order.total, False
        if order.ranges is not None:
            self._set_color_ranges(order.ranges)
        if order.ids is None:  # the ranges alone: the same rows in their new colors
            self._repaint_colors()
            return
        self._order, self._order_source = order.ids, source
        self._refresh_order()
        emit_if_made(self, "ordered")  # most tables' isn't connected: don't make it
        if len(self.selected_ids) > 0:
            selected = self._selection
            # e.g. clicked while a job ordered: a pass over every id
            shown = order.shown if selected is order.asked else selected.among(order.ids)
            shown.release_order(order.ids)
            if len(shown) < len(selected):
                self.selected_ids = shown
                self.selection_changed.emit(shown)
        self._announce_cleared_selection()

    def _order_settings(
        self, source: TableSource[Any]
    ) -> tuple[Optional[Sort], str, dict[str, Filter]]:
        """Get what `source` orders the rows by: the sort, the search, the filters parsed."""
        columns = {column.name: column for column in source.columns}
        filters: dict[str, Filter] = {}
        for name, text in self.filters.items():
            # a filter its column no longer takes (e.g. a new source) filters nothing
            with contextlib.suppress(FilterError):
                if name in columns:
                    filters[name] = parse_filter(text, columns[name].type)
        sort = None
        if self.sort_column is not None and self.sort_column in columns:
            sort = Sort(self.sort_column, descending=self.sort_descending)
        return sort, self.search, filters

    def _source_column(self, name: str, action: str) -> SourceColumn:
        """Get the source's column `name`, for `action`; any column without a source yet."""
        if self.source is None:
            return SourceColumn(name, name)
        column = next((column for column in self.source.columns if column.name == name), None)
        if column is None:
            msg = f"Cannot {action} {type(self).__name__}'s column {name!r}: its source has none."
            raise ValueError(msg)
        return column


class SourceTableLike(Protocol):
    """What `SourceTableByPosition` reads and sets of a `SourceTableView`."""

    search: str
    filters: dict[str, str]
    sort_column: Optional[str]
    sort_descending: bool

    @property
    def headers(self) -> list[str]: ...
    @property
    def column_names(self) -> list[str]: ...
    @property
    def filter_texts(self) -> dict[str, str]: ...
    @property
    def filterable_columns(self) -> list[str]: ...
    def header(self, column: str) -> str: ...
    def filter_error(self, column: str, text: str) -> Optional[str]: ...
    def filter_takes_pattern(self, column: str) -> bool: ...
    def filter_placeholder(self, column: str, *, is_pattern: bool = False) -> str: ...
    def filter_chip(self, column: str) -> str: ...
    def sort_by(self, column: str) -> None: ...
    def select_at(self, position: int) -> None: ...
    def extend_to(self, position: int) -> None: ...


class SourceTableByPosition:
    """A large table as a backend's widgets know it: its columns by their positions.

    A `SourceTableView` knows its columns by name, and the widgets (a header, a filter bar,
    as a `TableView`'s) by position in its source. The renderers of every backend read
    and set the view through it, so the names map to positions in one place.
    """

    def __init__(self, view: SourceTableLike) -> None:
        self._view = view

    @property
    def headers(self) -> list[str]:
        return self._view.headers

    @property
    def filter_texts(self) -> dict[str, str]:
        return self._view.filter_texts

    @property
    def search(self) -> str:
        return self._view.search

    @search.setter
    def search(self, text: str) -> None:
        self._view.search = text

    @property
    def filters(self) -> dict[int, str]:
        names = self._view.column_names
        return {
            names.index(name): text for name, text in self._view.filters.items() if name in names
        }

    @filters.setter
    def filters(self, filters: dict[int, str]) -> None:
        names = self._view.column_names
        self._view.filters = {names[column]: text for column, text in filters.items()}

    @property
    def filterable_columns(self) -> list[int]:
        # positions only: no header to translate
        filterable = set(self._view.filterable_columns)
        return [
            position for position, name in enumerate(self._view.column_names) if name in filterable
        ]

    @property
    def sort(self) -> Optional[tuple[int, bool]]:
        """Get the sorted column's position and whether it's descending; None if none."""
        names = self._view.column_names
        if self._view.sort_column not in names:
            return None
        return names.index(self._view.sort_column), self._view.sort_descending

    def bar_columns(self, filterable_columns: list[str]) -> list[tuple[int, str]]:
        """Get the position and the header of each of `filterable_columns`, as a bar lists them.

        Takes the names, as a renderer refreshes them before the view holds them.
        """
        # the headers translated once: not once for each column
        headers = self._view.headers
        filterable = set(filterable_columns)
        return [
            (position, headers[position])
            for position, name in enumerate(self._view.column_names)
            if name in filterable
        ]

    def chips(self, filters: dict[str, str]) -> list[tuple[int, str, str, str]]:
        """Get each of `filters` as a bar's chip, by name: as `bar_columns` takes them.

        Each its position, the chip's text, the text typed and the header.
        """
        # the headers translated once: not once for each chip
        headers = self._view.headers
        return [
            (
                position,
                _filter_chip(
                    self._view.filter_texts,
                    headers[position],
                    self._view.filters[name],
                    takes_pattern=self._view.filter_takes_pattern(name),
                ),
                filters[name],
                headers[position],
            )
            for position, name in enumerate(self._view.column_names)
            if name in filters
        ]

    def filter_error(self, column: int, text: str) -> Optional[str]:
        return self._view.filter_error(self._name(column), text)

    def filter_takes_pattern(self, column: int) -> bool:
        return self._view.filter_takes_pattern(self._name(column))

    def filter_placeholder(self, column: int, *, is_pattern: bool = False) -> str:
        return self._view.filter_placeholder(self._name(column), is_pattern=is_pattern)

    def filter_chip(self, column: int) -> str:
        return self._view.filter_chip(self._name(column))

    def add_filter(self, column: int, text: str) -> None:
        """Filter the column at `column` with `text`, as the bar's Add does."""
        self.filters = {**self.filters, column: text}

    def remove_filter(self, column: int) -> None:
        """Stop filtering the column at `column`, as its chip's remove button does."""
        self.filters = {other: text for other, text in self.filters.items() if other != column}

    def clear_filters(self) -> None:
        self._view.filters = {}

    def sort_by(self, column: int) -> None:
        """Sort by the column at `column`, as a click on its header does."""
        names = self._view.column_names
        assert column < len(names)  # a header's
        self._view.sort_by(names[column])

    def select(self, position: int, *, is_extended: bool) -> None:
        """Select the row at `position`, as a click does: extended to it with Shift."""
        if is_extended:
            self._view.extend_to(position)
        else:
            self._view.select_at(position)

    def _name(self, column: int) -> str:
        return self._view.column_names[column]
