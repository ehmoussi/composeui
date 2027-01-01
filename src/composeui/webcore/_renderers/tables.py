"""The web renderers of tables: a table of rows, and a large table read from a source."""

from __future__ import annotations

import hashlib
import itertools
import json
import math
from abc import abstractmethod
from collections import Counter, OrderedDict
from contextlib import contextmanager
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Callable, ClassVar, Final, NamedTuple

import attrs
from markupsafe import Markup, escape
from typing_extensions import Protocol, assert_never, override

from composeui.core._json import write_json
from composeui.core._selectedids import compact_ids
from composeui.core.backend import (
    PLAIN_CELL,
    ClickAction,
    SourceTableByPosition,
    click_action,
    rows_count,
    split_pattern,
    text_color,
)
from composeui.core.registry import RendererType
from composeui.core.renderer import ViewLike
from composeui.core.view import (
    CHECKED_TEXTS,
    ActionView,
    CellKind,
    CellStyle,
    NodeMark,
    SelectionMode,
    SeparatorAction,
    Tone,
    as_pattern,
)
from composeui.webcore._renderers.actions import _between_items
from composeui.webcore._renderers.files import _PATH_KINDS, _FilesTexts, _ServerFiles
from composeui.webcore._renderers.webwidget import (
    RefusedValueError,
    files_html,
    posted_value,
    set_field_html,
    value_json,
)
from composeui.webcore.changes import _DIRTY
from composeui.webcore.markup import Html
from composeui.webcore.pagefiles import is_agreed, log_refused
from composeui.webcore.serverfiles import resolve_roots
from composeui.webcore.webrenderer import (
    _MARK_ICONS,
    _WHOLE,
    KEEP_SCROLL,
    TView,
    UnsupportedEventError,
    WebRenderer,
    _file_types,
    _icon,
    _view_html,
    is_index,
    link_attributes,
    max_height_style,
)

if TYPE_CHECKING:
    import contextlib
    from collections.abc import Collection, Generator, Iterable, Iterator, Mapping, Sequence
    from pathlib import Path

    from composeui.core.signal import Signal
    from composeui.core.view import CellWidget, HeaderGroup, Menu, View
    from composeui.core.webwidget import WebCell


#: the names of the rows whose cells a script edits: none is given twice, so that a page's late post
#: never reaches another row
_ROW_NAMES: Final = itertools.count(1)
#: the rows of a large table the page draws at once, around those scrolled to
SOURCE_TABLE_WINDOW_ROWS = 100
#: the windows of rows drawn last whose ids a large table keeps: a page can still show one of an
#: older order as the user clicks a row, its new rows on their way
_DRAWN_WINDOWS: Final = 16
#: the rows of a large table that the scroll bar's height can stand for at most, 2.25rem
#: each: past them, a scroll position maps to a row by its ratio, as browsers cap an
#: element's height (about 33M pixels in Chrome, 17M in Firefox)
SOURCE_TABLE_SCROLLED_ROWS = 400_000


#: a line between two groups of a row menu's entries
_MENU_SEPARATOR: Final = Markup('<li role="separator"><hr class="my-1 border-base-300 p-0"></li>')

#: a cell's text on one line, ended with "…" past its column's width, as Qt does: a long path
#: would widen its column, a long text with spaces make its row tall (whole on hover, see
#: `tables.js`)
_TEXT_CELL: Final = "max-w-80 truncate"
#: a cell of text alone, as `_cell_html` writes it: most cells, written in one step
_PLAIN_TEXT_CELL: Final = Html('<td class="{}">{{}}</td>').format(_TEXT_CELL)

#: the attribute of a row's digest, which is hexadecimal: joined, not formatted, for each row
_CELLS_START: Final = Markup(' data-cells="')
_CELLS_END: Final = Markup('"')

#: a badge's color by its role, the theme's (whole names: `make css` finds them here); the
#: neutral one the text's own
_BADGE_CLASSES: Final = {
    Tone.NEUTRAL: "",
    Tone.INFO: "badge-info",
    Tone.SUCCESS: "badge-success",
    Tone.WARNING: "badge-warning",
    Tone.ERROR: "badge-error",
}


#: the headers of a table whose frame scrolls its rows (`max_height`): over the rows
_PINNED_HEAD = Markup(' class="sticky top-0 z-10 bg-base-100"')


#: between a frame's own style and its `max_height`
_CAP_JOIN = Markup("; ")


def _is_extended(form: Mapping[str, str]) -> bool:
    """Tell whether the user extends the selection to the row posted (see `tables.js`)."""
    return form.get("extended") == "true"


class TableViewLike(ViewLike, Protocol):
    headers: list[str]
    max_height: int | None
    filter_texts: dict[str, str]
    selection_mode: SelectionMode
    rows: list[list[str]]
    sortable_columns: list[int]
    filterable_columns: list[int]
    sort_column: int | None
    sort_descending: bool
    search: str
    filters: dict[int, str]
    selected_rows: list[int]
    shown_rows: list[int]
    selection_changed: Signal[list[int]]
    row_activated: Signal[int]
    activates_on_click: bool
    expands_on_click: bool
    editable_columns: list[int]
    cell_edited: Signal[int, int, str]
    cell_widgets: dict[int, CellWidget]
    file_texts: dict[str, str]
    cell_clicked: Signal[int, int]
    cell_styles: dict[tuple[int, int], CellStyle]
    header_groups: list[HeaderGroup]
    row_headers: list[str]
    expand_text: str
    collapse_text: str
    row_menu: Menu | None
    menu_row: int | None
    menu_text: str
    _keeps_to_roots: bool
    _rows_version: int

    @property
    def children_views(self) -> list[View]: ...
    def _start_range(self, row: int, *, adds: bool) -> None: ...
    def _extended_rows(self, row: int) -> list[int]: ...
    def activate_selected(self) -> None: ...
    def open_row_menu(self, row: int) -> bool: ...
    def row_has_detail(self, row: int) -> bool: ...
    def expanded_details(self) -> dict[int, View]: ...
    def toggle_detail(self, row: int) -> None: ...
    def toggle_selected_detail(self) -> None: ...

    def refusing(self, message: str) -> contextlib.AbstractContextManager[None]: ...
    def edit_cell(
        self,
        row: int,
        column: int,
        text: str,
        assign: Callable[[list[list[str]]], None] | None = None,
    ) -> bool: ...
    def mark_text(self, mark: NodeMark) -> str: ...
    def shown_cell_styles(self) -> dict[tuple[int, int], CellStyle]: ...
    def is_checked(self, row: int, column: int) -> bool: ...
    def cell_widget(self, row: int, column: int) -> CellWidget | None: ...
    def click_cell(self, row: int, column: int) -> None: ...
    def link_address(self, row: int, column: int) -> str: ...
    def _web_cells(self) -> dict[int, WebCell]: ...
    def _web_value(self, row: int, column: int) -> Any: ...
    def _field_type(self, row: int, column: int) -> Any: ...
    def _row_identity(self, row: int, edited: Collection[int]) -> str: ...
    def _row_record(self, row: int) -> object: ...
    def _edit_value(
        self, row: int, column: int, value: Any, applying: contextlib.AbstractContextManager[None]
    ) -> object: ...
    def cell_style(self, row: int, column: int) -> CellStyle: ...
    def header_group(self, column: int) -> HeaderGroup | None: ...
    def column_checked(self, column: int) -> bool | None: ...
    def check_all(self, column: int, *, is_checked: bool) -> None: ...
    def sort_by(self, column: int) -> None: ...
    def filter_error(self, column: int, text: str) -> str | None: ...
    def filter_placeholder(self, column: int, *, is_pattern: bool = False) -> str: ...
    def filter_takes_pattern(self, column: int) -> bool: ...
    def filter_chip(self, column: int) -> str: ...


#: the order a sortable column's header shows, as `aria-sort` says it
_ARIA_SORT: Final[dict[bool | None, str]] = {None: "none", False: "ascending", True: "descending"}


class FilteredLike(Protocol):
    """What a table's filter bar reads and sets, its columns known by their positions."""

    search: str
    filters: dict[int, str]

    @property
    def headers(self) -> list[str]: ...
    @property
    def filter_texts(self) -> dict[str, str]: ...
    @property
    def filterable_columns(self) -> list[int]: ...
    def filter_error(self, column: int, text: str) -> str | None: ...
    def filter_takes_pattern(self, column: int) -> bool: ...
    def filter_placeholder(self, column: int, *, is_pattern: bool = False) -> str: ...
    def filter_chip(self, column: int) -> str: ...


#: the parts of a filter bar each part holds: the count is in the bar
_BAR_PARTS_INSIDE: Mapping[str, tuple[str, ...]] = MappingProxyType({"bar": ("count",)})


class WebFilterBarRenderer(WebRenderer[TView]):
    """A table's renderer with a filter bar: a search, "+ Filter" and the filters' chips.

    The bar reads and sets `_filtered`, its columns known by their positions. The search
    posts as the user types; "+ Filter" opens an editor in the bar (a column, a value and
    Add), and the filters show as chips. A change swaps only the parts it changes
    (`_mark_parts`): "bar", "count" or "error", never the field the user types in. A
    value that can't filter swaps only its message in, the page marking the field invalid.

    A table adds its own parts (`_own_parts`), and what one holds (`_parts_inside`): a
    change marking the whole (`_mark_dirty`) swaps the table whole.
    """

    #: the parts each part holds, which swap with it rather than apart
    _parts_inside: ClassVar[Mapping[str, tuple[str, ...]]] = _BAR_PARTS_INSIDE
    _part_marks: ClassVar[tuple[str, ...]] = ("_dirty_parts", "_is_whole_dirty")

    def __init__(self, view: TView) -> None:
        super().__init__(view)
        #: the parts to swap, unless the whole table is (`_mark_dirty`)
        self._dirty_parts: set[str] = set()
        self._is_whole_dirty = False
        #: the filter editor, while open: its column (None for the first) and its text
        self._editor: tuple[int | None, str] | None = None
        #: why the editor's text can't filter, once the user added it
        self._editor_error: str | None = None
        #: counts the editor's openings: the page keeps the form of one through a swap
        self._editor_opening = 0
        #: whether "+ Filter" takes the focus back, the editor or a chip just gone
        self._focus_add_filter = False
        #: the column whose chip takes the focus, its filter just added: Enter reopens it
        self._focused_chip: int | None = None

    @staticmethod
    def _table_part(markup: Markup, *, oob: bool) -> Markup:
        """Wrap a part of the `<table>` swapped out of band in a `<template>` of its own.

        htmx parses an answer as a template's content. A `<tr>` or a `<tbody>` among the
        rest would switch the parser to a table's rules for what follows, mangling the
        next fragments, e.g. another table swapped whole.
        """
        return Html("<template>{}</template>").format(markup) if oob else markup

    @property
    @abstractmethod
    def _filtered(self) -> FilteredLike:
        """Get what the bar reads and sets: the view, or what knows its columns by position."""

    @abstractmethod
    def _count_text(self) -> str:
        """Count the rows shown, while the search or the filters hide some: else ""."""

    @abstractmethod
    def _own_parts(self) -> dict[str, Callable[..., Markup]]:
        """Get how to render each of the table's own parts, in the order they're swapped."""

    @abstractmethod
    def _whole_html(self, *, oob: bool) -> Markup:
        """Render the whole table, its bar and its parts."""

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        parts, self._dirty_parts = self._dirty_parts, set()
        is_whole, self._is_whole_dirty = self._is_whole_dirty or not oob or not parts, False
        html_ = self._whole_html(oob=oob) if is_whole else self._parts_html(parts)
        self._focus_add_filter, self._focused_chip = False, None
        return html_

    def _parts_html(self, parts: set[str]) -> Markup:
        """Render the parts changed, out of band, each one only once."""
        for part, inside in self._parts_inside.items():
            if part in parts:
                parts.difference_update(inside)
        if len(self._filterable_columns()) == 0:
            # a hidden bar draws no count: htmx would find no element to swap it into
            parts.discard("count")
        # the bar last: it may hold the element that sent the request, which htmx swaps
        # nothing more from once it's gone
        renders: dict[str, Callable[..., Markup]] = {
            **self._own_parts(),
            "count": self._count_html,
            "error": self._error_html,
            "bar": self._bar_html,
        }
        return Markup("").join(
            render(oob=True) for part, render in renders.items() if part in parts
        )

    @override
    def _mark_dirty(self, view: TView, rendered_object: str, value: Any) -> None:
        self._is_whole_dirty = True
        super()._mark_dirty(view, rendered_object, value)

    # refresh handlers, a method for each part: a closure, which the handlers of the renderer
    # would hold, would keep a renderer freed alive until the garbage collector runs
    def _mark_bar(self, _view: TView, _rendered_object: str, _value: Any) -> None:
        self._mark_parts("bar")

    @override
    def kept_state(self) -> object | None:
        if self._editor is None:
            return None
        return self._editor, self._editor_error, self._editor_opening

    @override
    def restore_state(self, state: Any) -> None:
        self._editor, self._editor_error, self._editor_opening = state

    def _mark_parts(self, *parts: str) -> None:
        """Swap these parts of the table: "bar", "count" or "error", or its own."""
        dirty = _DIRTY.get()
        if dirty is not None:
            self._dirty_parts.update(parts)
            dirty[self.widget_id] = self

    def _oob(self, *, oob: bool) -> Markup:
        return Markup(' hx-swap-oob="true"') if oob else Markup()

    def _post(self, values: Mapping[str, str | int]) -> Markup:
        """Get the attributes posting an event of the table, without swapping its element back."""
        return Html(
            """ hx-post="/_composeui/widget/{}" hx-vals='{}'"""
            ' hx-swap="none"'
        ).format(self.widget_id, json.dumps(values))

    def _count_html(self, *, oob: bool = False) -> Markup:
        text = self._count_text()
        return Html(
            '<span id="{widget_id}-count" class="ms-auto text-sm opacity-70"'
            ' aria-live="polite"{oob}>{text}</span>'
        ).format(widget_id=self.widget_id, oob=self._oob(oob=oob), text=text)

    def _filterable_columns(self) -> list[int]:
        return [
            column
            for column in self._filtered.filterable_columns
            if column < len(self._filtered.headers)
        ]

    def _bar_html(self, *, oob: bool = False) -> Markup:
        bar_id = f"{self.widget_id}-bar"
        if len(self._filterable_columns()) == 0:
            if not self._can_enlarge:
                return Html('<div id="{}" hidden{}></div>').format(bar_id, self._oob(oob=oob))
            # no search: the bar holds only the button enlarging the table
            return Html(
                '<div id="{}" class="flex items-center justify-end gap-2"{}>{}</div>'
            ).format(bar_id, self._oob(oob=oob), self._enlarge_html())
        texts = self._filtered.filter_texts
        disabled = "" if self.is_enabled else " disabled"
        search_label = texts.get("search", "")
        search = Html(
            '<label class="input input-sm w-56">'
            '{search_icon}<input id="{widget_id}-search" type="search"'
            ' name="search" value="{search}"'
            ' placeholder="{search_label}" aria-label="{search_label}"'
            ' hx-post="/_composeui/widget/{widget_id}"'
            # posted a pause after the last key, and kept as it is typed through a swap of the
            # whole table, such as at new rows (`page.js`)
            ' data-typed-text hx-trigger="typed"'
            ' hx-vals=\'{{"event": "search"}}\' hx-swap="none"'
            ' autocomplete="off" data-search{disabled}>'
            '<button type="button" class="btn btn-ghost btn-xs btn-circle -me-1"'
            ' aria-label="{clear_label}" title="{clear_label}" data-clear-search'
            "{hidden}{disabled}>\u00d7</button></label>"
        ).format(
            search_icon=_icon("search"),
            widget_id=self.widget_id,
            search=self._filtered.search,
            search_label=search_label,
            clear_label=texts.get("clear_search", ""),
            hidden=" hidden" if self._filtered.search == "" else "",
            disabled=disabled,
        )
        if self._editor is None:
            focus = " autofocus" if self._focus_add_filter else ""
            editor: Markup = Html(
                '<button id="{widget_id}-add-filter" type="button"'
                ' class="btn btn-sm btn-soft"{post}'
                "{focus}{disabled}>{get}</button>"
            ).format(
                widget_id=self.widget_id,
                post=self._post({"event": "open_editor"}),
                focus=focus,
                disabled=disabled,
                get=texts.get("add_filter", ""),
            )
        else:
            editor = self._editor_html()
        chips = Markup("").join(
            self._chip_html(column) for column in sorted(self._filtered.filters)
        )
        clear = ""
        if len(self._filtered.filters) >= 2:  # noqa: PLR2004 (a clear button for two filters or more)
            clear = Html(
                '<button type="button" class="btn btn-sm btn-ghost"{post}{disabled}>{get}</button>'
            ).format(
                post=self._post({"event": "clear_filters"}),
                disabled=disabled,
                get=texts.get("clear", ""),
            )
        return Html(
            '<div id="{bar_id}" role="search" class="flex flex-wrap items-center gap-2"'
            "{oob}>{search}{editor}{chips}{clear}{count_html}{enlarge}</div>"
        ).format(
            bar_id=bar_id,
            oob=self._oob(oob=oob),
            search=search,
            editor=editor,
            chips=chips,
            clear=clear,
            count_html=self._count_html(),
            enlarge=self._enlarge_html(),
        )

    def _editor_html(self) -> Markup:
        assert self._editor is not None
        texts = self._filtered.filter_texts
        columns = self._filterable_columns()
        column, typed = self._editor
        chosen = column if column in columns else columns[0]
        takes_pattern = self._filtered.filter_takes_pattern(chosen)
        # slashes are the pattern's only where a pattern is taken: else the text as typed
        text, is_pattern = split_pattern(typed) if takes_pattern else (typed, False)
        options = Markup("").join(
            Html(
                '<option value="{option}"'
                ' data-placeholder="{filter_placeholder}"'
                ' data-pattern-placeholder="{pattern_placeholder}"'
                "{value}>"
                "{headers}</option>"
            ).format(
                option=option,
                filter_placeholder=self._filtered.filter_placeholder(option),
                pattern_placeholder=self._pattern_placeholder(option),
                value=" selected" if option == chosen else "",
                headers=self._filtered.headers[option],
            )
            for option in columns
        )
        value_id = f"{self.widget_id}-value"
        value_label = texts.get("value", "")
        pattern_label = texts.get("pattern", "")
        placeholder = self._filtered.filter_placeholder(chosen, is_pattern=is_pattern)
        # a checkbox drawn as a button: on, the value is a regular expression; the page
        # shows it only for a column a pattern filters, and hints at what to type
        pattern = Html(
            '<label class="btn btn-sm btn-soft font-mono has-checked:btn-primary"'
            ' title="{pattern_label}" data-filter-pattern{value}>'
            '<input type="checkbox" name="pattern" value="1" class="sr-only"'
            ' aria-label="{pattern_label}"{value2}>.*</label>'
        ).format(
            pattern_label=pattern_label,
            value="" if takes_pattern else " hidden",
            value2=" checked" if is_pattern else "",
        )
        # the page keeps the form that the user fills in through a swap of the whole table, such as
        # at new rows (`tables.js`): the one of the same opening, with the same columns and texts.
        # Not of the same column and value, which a value refused changes here alone.
        form_key = [
            self._editor_opening,
            [
                [
                    column,
                    self._filtered.headers[column],
                    self._filtered.filter_placeholder(column),
                    self._pattern_placeholder(column),
                ]
                for column in columns
            ],
            sorted(texts.items()),
        ]
        return Html(
            '<form id="{widget_id}-editor" class="flex flex-wrap items-center gap-2"'
            ' data-filter-editor="{form_key}"{post}>'
            '<select name="column" class="select select-sm w-auto" data-filter-column'
            ' aria-label="{get}">{options}</select>'
            "{pattern}"
            '<input id="{value_id}" name="value" class="input input-sm w-60" type="text"'
            ' value="{text}" aria-label="{value_label}"'
            ' placeholder="{placeholder}"'
            ' aria-describedby="{value_id}-error" autocomplete="off" autofocus'
            ' hx-post="/_composeui/widget/{widget_id}" hx-trigger="escape-key"'
            """ hx-vals='{{"event": "close_editor"}}' hx-swap="none">"""
            "{error_html}"
            '<button type="submit" class="btn btn-sm btn-primary">'
            "{get2}</button></form>"
        ).format(
            widget_id=self.widget_id,
            form_key=hashlib.blake2b(json.dumps(form_key).encode(), digest_size=8).hexdigest(),
            post=self._post({"event": "add_filter"}),
            get=texts.get("column", ""),
            options=options,
            pattern=pattern,
            value_id=value_id,
            text=text,
            value_label=value_label,
            placeholder=placeholder,
            error_html=self._error_html(),
            get2=texts.get("add", ""),
        )

    def _pattern_placeholder(self, column: int) -> str:
        """Hint at a regular expression filtering `column`, or "" if none does."""
        if not self._filtered.filter_takes_pattern(column):
            return ""
        return self._filtered.filter_placeholder(column, is_pattern=True)

    def _error_html(self, *, oob: bool = False) -> Markup:
        """Render the editor's message, why its text can't filter; the page marks the field."""
        error = self._editor_error
        hidden = "" if error else " hidden"
        return Html(
            '<span id="{widget_id}-value-error" class="text-sm text-error"'
            ' data-log="error"{hidden}{oob}>{value}</span>'
        ).format(widget_id=self.widget_id, hidden=hidden, oob=self._oob(oob=oob), value=error or "")

    def _chip_html(self, column: int) -> Markup:
        if column >= len(self._filtered.headers):
            return Markup()
        texts, header = self._filtered.filter_texts, self._filtered.headers[column]
        remove = texts.get("remove", "{header}").format(header=header)
        edit = texts.get("edit", "{header}").format(header=header)
        disabled = "" if self.is_enabled else " disabled"
        focus = " autofocus" if self._focused_chip == column else ""
        # named by its text, the filter; the pencil and the tooltip say it edits it
        return Html(
            '<span class="badge badge-soft badge-primary gap-1 pe-0">'
            '<button id="{widget_id}-chip-{column}" type="button"'
            ' class="inline-flex cursor-pointer items-center gap-1 hover:underline"'
            ' title="{edit}"'
            "{post}{focus}{disabled}>"
            "{filter_chip}{pencil_icon}</button>"
            '<button type="button" class="btn btn-ghost btn-xs btn-circle"'
            ' aria-label="{remove}" title="{remove}"'
            "{post2}{disabled}>\u00d7</button>"
            "</span>"
        ).format(
            widget_id=self.widget_id,
            column=column,
            edit=edit,
            post=self._post({"event": "open_editor", "column": column}),
            focus=focus,
            disabled=disabled,
            filter_chip=self._filtered.filter_chip(column),
            pencil_icon=_icon("pencil", "size-3"),
            remove=remove,
            post2=self._post({"event": "remove_filter", "column": column}),
        )

    def _column(self, form: Mapping[str, str], columns: Collection[int]) -> int | None:
        """Get the column posted, if one of `columns`: a stale page may post another."""
        column = form.get("column", "")
        return int(column) if is_index(column) and int(column) in columns else None

    def _search(self, form: Mapping[str, str]) -> None:
        # not swapped back: the user is typing in it
        with self.stop_refresh():
            self._filtered.search = form.get("search", "")

    def _open_editor(self, form: Mapping[str, str]) -> None:
        column = self._column(form, self._filterable_columns())
        text = self._filtered.filters.get(column, "") if column is not None else ""
        self._editor, self._editor_error = (column, text), None
        self._editor_opening += 1
        self._mark_parts("bar")

    def _close_editor(self, _form: Mapping[str, str]) -> None:
        self._editor, self._editor_error = None, None
        self._focus_add_filter = True
        self._mark_parts("bar")

    def _add_filter(self, form: Mapping[str, str]) -> None:
        column = self._column(form, self._filterable_columns())
        if column is None or self._editor is None:
            self._mark_parts("bar")  # a stale page: the bar as it now is
            return
        text = form.get("value", "")
        if form.get("pattern") == "1" and self._filtered.filter_takes_pattern(column):
            text = as_pattern(text)
        error = self._filtered.filter_error(column, text)
        if error is not None:
            # the field keeps the text typed: only its message is swapped in
            self._editor, self._editor_error = (column, text), error
            self._mark_parts("error")
            return
        self._close_editor(form)
        self._focus_add_filter, self._focused_chip = False, column
        with self.giving_back():
            self._filtered.filters = {**self._filtered.filters, column: text}

    def _remove_filter(self, form: Mapping[str, str]) -> None:
        column = self._column(form, list(self._filtered.filters))
        self._focus_add_filter = True
        self._mark_parts("bar")
        if column is not None:
            filters = self._filtered.filters
            with self.giving_back():
                self._filtered.filters = {o: text for o, text in filters.items() if o != column}

    def _clear_filters(self, _form: Mapping[str, str]) -> None:
        self._focus_add_filter = True
        self._mark_parts("bar")
        with self.giving_back():
            self._filtered.filters = {}


class _NamedRow(NamedTuple):
    """A row whose cells a script edits, by the name that the page knows it by."""

    #: what tells it apart (`_row_identity`)
    identity: str
    #: its cells that a script edits: they tell apart the rows that look alike otherwise
    values: tuple[str, ...]
    #: the object that it shows: held, so that no other one takes its `id`
    record: object
    name: str


@attrs.frozen
class _BodyLooks:
    """How a table's shown rows look, found once for its whole body."""

    #: how the shown cells look, by position among the shown rows and column
    styles: dict[tuple[int, int], CellStyle]
    #: the cells that a cell spanning rows above covers, by position and column
    covered: set[tuple[int, int]]
    #: the positions of the rows that have a cell in `covered`
    covered_rows: set[int]
    #: the last column that `styles` name, by position
    last_styled: dict[int, int]
    #: the selected rows, by index in `rows`
    selected: set[int]
    #: the editable columns that have a header
    editable: frozenset[int]
    #: the attributes naming the files of the script that draws a column's cells, by column
    scripts: dict[int, Markup]
    #: the name of each row for the cells that a script edits, empty without one
    names: dict[int, str]


class WebTableRenderer(WebFilterBarRenderer[TableViewLike]):
    """A table under its filter bar, scrolling sideways on its own when wider than the page.

    Clicking a row, or pressing Enter on it, selects it. The table is swapped back to
    show it selected, each row keeping its own id so htmx gives the focus back to the
    row that had it. Selecting one row, it is the current one (`aria-current`).
    Selecting several, the table is a grid whose rows are each selected or not
    (`aria-selected`), and a click adds or removes its row. A double click on a row, or
    Enter, then activates it, posted by `tables.js`; with `activates_on_click`, a click
    instead of a double click (`data-activate-on-click`). With `expands_on_click`, a click
    instead expands or collapses the row's detail, posted with the rows' version as
    activating it is, and a double click does nothing more (`data-expand-on-click`).

    Double clicking a cell of `editable_columns`, or pressing F2 on its row (see
    `tables.js`), edits it. The table comes back with a field in the cell, named by its
    header, its text selected. Enter or leaving the field posts the text, Escape puts the
    old text back first; either way the cell is text again. The page keeps the text the
    user is typing through a swap of the table, e.g. answering the double click's first click.

    A column of `cell_widgets` holds a widget in each cell: a check box or a select,
    posting its change. Its row alone comes back, with the digest of its new cells and its
    links' new addresses, and a check-all box in the header follows. A button after the
    cell's text, or the text as a link-like button, posting a click. A check-all column's
    header starts with its box, partly checked (see `tables.js`) while some rows are; its
    click swaps back the rows, not itself. A file path is typed as a plain cell, and its "…"
    button opens the browser's picker, a hidden file input uploading the file picked with
    its row and column (`/_composeui/widget/{id}/file`, see `WebSession.pick_file`). The
    cell then shows its copy's path.

    A cell of `cell_styles` has its background color, its text black or white on it, and
    its mark before its text, named for screen readers. A disabled one is grayed, its
    widget disabled and its text never edited. A cell spanning rows covers those under
    it (`rowspan`). The rows' headers start each row (`<th scope="row">`), and
    `header_groups` add a row of headers above the columns', each over its columns.

    A row with a detail (`RecordTableView.build_detail`) starts with a button expanding or
    collapsing it (`aria-expanded`), posting its row. An expanded row has its detail's view in
    a row of its own under it, across the columns. Each detail is rendered into the session
    once built, and dropped from it once its record is gone. The page holds only the details
    of the rows shown.

    With a `row_menu`, each row ends with a "⋮" button, named by `menu_text`, whose click
    (or the keyboard's menu key on the row, see `tables.js`) posts its row. The answer
    swaps the row's cell with the list of the entries as `open_row_menu` leaves them, and
    the cell of the row opened before without its list. The list is a popover anchored to
    the button, which `tables.js` shows. An entry posts its place in the menu and the
    number of the opening, refused for an older one, a row gone, or an entry disabled or
    hidden since. The entries' own renderers take no event: the table takes them for them.
    An entry changed while its list is open shows as changed at the next opening.

    The table shows `shown_rows`, each row keeping the id of its index in `rows`. A
    sortable column's header is a button sorting by it. While a column filters, the bar
    above the table has a search, posted as the user types, and "+ Filter", opening an
    editor in the bar: a column, a value and Add. The filters show as chips. A sort, a
    search or a filter swaps only what it changes (the headers, the body, the count, the
    bar), never the field the user types in. A value that can't filter swaps only its
    message in, the page marking the field invalid.
    """

    _role = "table"
    _parts_inside = MappingProxyType({**_BAR_PARTS_INSIDE, "body": ("menu", "edited")})
    _part_marks = ("_dirty_parts", "_is_whole_dirty", "_edited_rows")

    def __init__(self, view: TableViewLike) -> None:
        super().__init__(view)
        # the user can type any path of the server: a path cell keeps to its roots
        view._keeps_to_roots = True  # noqa: SLF001
        #: the cell the user is editing, by row and column
        self._editing: tuple[int, int] | None = None
        self._server_files: _ServerFiles | None = None
        #: the rows that a check, a choice or a script edited, to draw again by themselves
        self._edited_rows: set[int] = set()
        #: the file path cell the list of the server's files picks for
        #: With its row's cells as it opened (`_row_digest`): another row may take its index
        self._files_cell: tuple[int, int, str] | None = None
        #: the rows as last named (see `_row_names`)
        self._named_rows: list[_NamedRow] = []
        #: whether the page has the list of the server's files, drawn with the whole table
        self._has_files = False
        self._refresh_dispatcher.update(
            {
                "headers": self._mark_dirty,
                "max_height": self._mark_dirty,
                "filter_texts": self._mark_dirty,
                "file_texts": self._mark_dirty,
                "selection_mode": self._mark_dirty,
                "activates_on_click": self._mark_body,
                "expands_on_click": self._mark_body,
                "rows": self._refresh_rows,
                "sortable_columns": self._mark_dirty,
                "filterable_columns": self._mark_dirty,
                "sort_column": self._mark_head,
                "sort_descending": self._mark_head,
                "search": self._mark_bar,
                "filters": self._mark_bar,
                "selected_rows": self._mark_dirty,
                "shown_rows": self._refresh_shown_rows,
                "editable_columns": self._mark_dirty,
                "cell_widgets": self._mark_dirty,
                "cell_styles": self._mark_body,
                "header_groups": self._mark_dirty,
                "row_headers": self._mark_dirty,
                "done_text": self._mark_body,
                "warning_text": self._mark_body,
                "error_text": self._mark_body,
                "running_text": self._mark_body,
                "queued_text": self._mark_body,
                "expand_text": self._mark_body,
                "collapse_text": self._mark_body,
                # set once
                "row_menu": lambda _view, _rendered_object, _value: None,
                "menu_text": self._mark_body,
                "menu_row": self._mark_menu,
            }
        )
        #: counts the menu's openings: an entry posted from an older one is refused
        self._menu_opening = 0
        #: the version of the rows and the index that the last click on a row posted
        self._last_clicked: tuple[str, str] | None = None
        #: the row whose list of entries the page holds filled
        self._menu_list_row: int | None = None
        #: the menu text and enabled state it was made for, and the cell's markup
        self._menu_cell_template: tuple[tuple[str, bool], Markup] | None = None
        #: the details built, whose renderers are in the session
        self._details: list[View] = []
        #: whether a row has a detail, as `rows` were at a version
        self._details_found = (-1, False)

    @override
    def render(self) -> None:
        super().render()
        self._render_details()
        menu = self._view.row_menu
        if menu is not None:
            # the table draws the menu's list in its rows: the menu has no element of its own,
            # and its entries, disabled with the table, post to it (see `passes_events`)
            self._adopt([menu])

    @override
    def passes_events(self, child: WebRenderer[Any]) -> bool:
        is_menu = child._view is self._view.row_menu  # noqa: SLF001 (a renderer of this backend)
        return not is_menu and super().passes_events(child)

    def _render_details(self) -> None:
        """Render the details expanded since into the session, and drop those gone."""
        views = self._view.expanded_details().values()
        with self._in_session():
            for view in views:
                if view.renderer is None:
                    view.render(RendererType.WEB)
        self._remember(views)
        self._adopt(views)
        built = self._view.children_views
        kept = {id(view) for view in built}
        self._forget([view for view in self._details if id(view) not in kept])
        self._details = built

    @property
    def _version(self) -> int:
        """Count the changes of `rows`: a row's index posted from an older page is another's.

        The view's count, which goes on while its page is freed, without a renderer.
        """
        return self._view._rows_version  # noqa: SLF001 (the view's count, for its renderers)

    @override
    def kept_state(self) -> object | None:
        files = None if self._server_files is None else (self._files_cell, self._server_files)
        state = (super().kept_state(), self._menu_opening, self._editing, files)
        return None if state == (None, 0, None, None) else (*state, self._version)

    @override
    def restore_state(self, state: Any) -> None:
        bar, self._menu_opening, editing, files, version = state
        if bar is not None:
            super().restore_state(bar)
        if version == self._version:  # else the rows of these cells may have moved, or be gone
            self._editing = editing
        if files is not None:
            self._files_cell, self._server_files = files
            self._forget_files_row_gone()

    def _mark_head(self, _view: TableViewLike, _rendered_object: str, _value: Any) -> None:
        self._mark_parts("head")

    def _mark_body(self, _view: TableViewLike, _rendered_object: str, _value: Any) -> None:
        self._mark_parts("body")

    def _mark_menu(self, _view: TableViewLike, _rendered_object: str, _value: Any) -> None:
        self._mark_parts("menu")

    def _refresh_rows(self, view: TableViewLike, rendered_object: str, value: Any) -> None:
        self._editing = None  # its row may have moved, or be gone
        self._mark_dirty(view, rendered_object, value)

    def _refresh_shown_rows(self, _view: TableViewLike, _rendered_object: str, _value: Any) -> None:
        self._render_details()  # with the rows, the details expanded or collapsed
        self._forget_files_row_gone()
        self._mark_parts("body", "count")

    @override
    def shows(self, child: WebRenderer[Any]) -> bool:
        shown = set(self._view.shown_rows)
        return any(
            child._view is view  # noqa: SLF001 (a renderer of this backend)
            for row, view in self._view.expanded_details().items()
            if row in shown
        )

    def _has_details(self) -> bool:
        """Tell whether a row has a detail: the rows then start with its button's column.

        Once per change of `rows`, which the records' details follow, not once per row.
        """
        version, has_details = self._details_found
        if version != self._version:
            rows = range(len(self._view.rows))
            has_details = any(self._view.row_has_detail(row) for row in rows)
            self._details_found = (self._version, has_details)
        return has_details

    @property
    @override
    def _filtered(self) -> FilteredLike:
        return self._view

    @override
    def _count_text(self) -> str:
        view = self._view
        return rows_count(view.filter_texts, len(view.shown_rows), len(view.rows))

    @override
    def _own_parts(self) -> dict[str, Callable[..., Markup]]:
        return {
            "head": self._head_html,
            "body": self._body_html,
            "files": self._files_html,
            "files-list": self._files_list_html,
            "menu": self._menu_html,
            "edited": self._edited_rows_html,
        }

    @override
    def _whole_html(self, *, oob: bool) -> Markup:
        grid = Markup(' role="grid" aria-multiselectable="true"') if self._is_multiple() else ""
        # a widget that `cell_widget` gave a cell since may have opened it: see `_mark_files`
        is_open = self._server_files is not None and self._server_files.is_open
        self._has_files = is_open or any(
            widget is not None and widget.kind.is_path and widget.server_roots
            for widget in self._path_widgets()
        )
        return Html(
            # the table swapped would else move the page: the row clicked could leave the screen
            '<div {root_attributes} class="flex flex-col gap-2" style="overflow-anchor: none">'
            "{bar_html}"
            '<div class="overflow-x-auto rounded-box border border-base-300"{capped}'
            " data-enlarge-body>"
            '<table class="table table-zebra table-sm"{grid}>'
            "{head_html}{body_html}</table></div>{files_html}</div>"
        ).format(
            root_attributes=self._root_attributes(oob=oob),
            bar_html=self._bar_html(),
            capped=self._capped(),
            grid=grid,
            head_html=self._head_html(),
            body_html=self._body_html(),
            files_html=self._files_html() if self._has_files else "",
        )

    @property
    def _files(self) -> _ServerFiles:
        # once rendered, with its id
        if self._server_files is None:
            self._server_files = _ServerFiles(f"{self.widget_id}-files", self.widget_id)
        return self._server_files

    def _path_widgets(self) -> Iterator[CellWidget | None]:
        """Get the widgets of the columns, those of a `CellWidget.path_by`'s kinds, and the cells'.

        The cells' are those of the rows shown, which `cell_widget` may give alone.
        """
        for widget in self._view.cell_widgets.values():
            yield widget
            yield from widget.editors.values()
        for row in self._view.shown_rows:
            for column in range(len(self._view.headers)):
                yield self._view.cell_widget(row, column)

    def _mark_files(self, part: str) -> None:
        """Mark a part of the list of the server's files, or the table if the page lacks it.

        The page lacks it when only `cell_widget` gave a cell a widget that lists them.
        """
        if self._has_files:
            self._mark_parts(part)
        else:
            self._mark_dirty(self._view, self.widget_id, self._view.rows)

    def _files_widget(self) -> CellWidget | None:
        """Get the widget of the cell the list of the server's files picks for, if still one.

        One of the kind of path the list was opened for: the row's kind may have changed.
        """
        cell = self._files_cell
        if cell is None or self._row_digest(cell[0]) != cell[2]:
            return None
        widget = self._view.cell_widget(*cell[:2])
        if (
            widget is None
            or widget.kind is not _PATH_KINDS[self._files.kind]
            or not widget.server_roots
        ):
            return None
        return widget

    def _forget_files_row_gone(self) -> None:
        """Close the list of the server's files if its cell's row moved, changed or is gone.

        The path picked would go to the row that has its index now. The change of `rows` draws the
        whole table again, with the list hidden. A pick on its way then finds no cell.
        """
        if self._files_cell is not None and self._files_widget() is None:
            self._files_cell = None

    def _files_texts(self, widget: CellWidget | None) -> _FilesTexts:
        texts = self._view.file_texts
        return _FilesTexts(
            "" if widget is None else widget.text,
            texts.get("parent_folder", ""),
            texts.get("cancel", ""),
            texts.get("unreadable_folder", ""),
            texts.get("partial_folder", ""),
            texts.get("choose_folder", ""),
            texts.get("file_name", ""),
            texts.get("save", ""),
            texts.get("replace_question", ""),
            texts.get("replace", ""),
        )

    def _files_html(self, *, oob: bool = False) -> Markup:
        """Render the list of the server's files of a file path cell, hidden while closed."""
        widget = self._files_widget()
        return self._files.dialog_html(
            self._files_texts(widget),
            [] if widget is None else resolve_roots(widget.server_roots),
            () if widget is None else tuple(_file_types(widget.extensions)),
            is_enabled=self.is_enabled and widget is not None,
            oob=oob,
        )

    def _files_list_html(self, *, oob: bool = False) -> Markup:
        widget = self._files_widget()
        return self._files.list_html(
            self._files_texts(widget),
            [] if widget is None else resolve_roots(widget.server_roots),
            () if widget is None else tuple(_file_types(widget.extensions)),
            oob=oob,
        )

    def _head_html(self, *, oob: bool = False) -> Markup:
        """Render the headers: a row of them, under a row of `header_groups` if any.

        A column without a group has its header across both rows.
        """
        headers = self._view.headers
        groups = [group for group in self._view.header_groups if group.column < len(headers)]
        span = Markup(' rowspan="2"') if len(groups) > 0 else ""
        # the corner over the rows' headers, and over the details' buttons
        top: list[Markup] = (
            [Html("<td{}></td>").format(span)] if len(self._view.row_headers) > 0 else []
        )
        if self._has_details():
            top.insert(0, Html("<td{}></td>").format(span))
        bottom = []
        corner = [Html("<td{}></td>").format(span)] if self._view.row_menu is not None else []
        for column in range(len(headers)):
            group = self._view.header_group(column)
            if group is None:
                top.append(self._header_html(column, span))
                continue
            if group.column == column:
                columns = min(group.column_count, len(headers) - column)
                top.append(
                    Html('<th colspan="{}" scope="colgroup" class="text-center">{}</th>').format(
                        columns, group.text
                    )
                )
            bottom.append(self._header_html(column, ""))
        rows = Html("<tr>{}</tr>").format(Markup("").join([*top, *corner])) + (
            Html("<tr>{}</tr>").format(Markup("").join(bottom)) if groups else ""
        )
        # in a frame that scrolls its rows: the headers stay over them
        pinned = _PINNED_HEAD if self._view.max_height is not None else ""
        return self._table_part(
            Html('<thead id="{widget_id}-head"{pinned}{oob}>{rows}</thead>').format(
                widget_id=self.widget_id, pinned=pinned, oob=self._oob(oob=oob), rows=rows
            ),
            oob=oob,
        )

    def _capped(self) -> Markup:
        """Give the frame its `max_height`: it scrolls the other rows.

        It keeps its scroll through a swap of the whole table, such as a click's on a row, as
        through a swap of its rows alone, such as a search's (`page.js`).
        """
        height = self._view.max_height
        if height is None:
            return Markup()
        return Html(' id="{}-frame" style="{}"{}').format(
            self.widget_id, max_height_style(height), KEEP_SCROLL
        )

    def _header_html(self, column: int, span: str) -> Markup:
        """Render a column's header, with its check-all box, a button if sortable."""
        header = self._view.headers[column]
        box = self._check_all_html(column)
        if column not in self._view.sortable_columns:
            if box == "":
                return Html("<th{}>{}</th>").format(span, header)
            return Html(
                '<th{span}><span class="flex items-center gap-2">{box}{header}</span></th>'
            ).format(span=span, box=box, header=header)
        order = self._view.sort_descending if self._view.sort_column == column else None
        arrow = {None: "", False: " ▲", True: " ▼"}[order]
        disabled = "" if self.is_enabled else " disabled"
        return Html(
            '<th{span} aria-sort="{ARIA_SORT}" class="p-0">'
            '<span class="flex items-center{value}">{box}'
            '<button type="button" class="btn btn-ghost btn-sm flex-1 justify-start'
            ' font-semibold"{post}{disabled}>'
            '{header}<span aria-hidden="true">{arrow}</span></button></span></th>'
        ).format(
            span=span,
            ARIA_SORT=_ARIA_SORT[order],
            value=" ps-3" if box else "",
            box=box,
            post=self._post({"event": "sort", "column": column}),
            disabled=disabled,
            header=header,
            arrow=arrow,
        )

    def _edited_rows_html(self, *, oob: bool = False) -> Markup:
        """Render the rows edited in place (`_edited_rows`), those still shown, each by its id."""
        edited, self._edited_rows = self._edited_rows, set()
        positions = {row: position for position, row in enumerate(self._view.shown_rows)}
        looks = self._looks()
        return Markup("").join(
            self._table_part(self._row_html(row, positions[row], looks, oob=oob), oob=oob)
            for row in sorted(edited)
            # a row hidden or moved since brings the body, which draws it: kept safe if not
            if row in positions
        )

    def _body_html(self, *, oob: bool = False) -> Markup:
        # drawn with the others, not again by themselves: also when the body comes in a whole
        # table, or in a later answer, `_parts_inside` leaving out only the part's render
        self._edited_rows = set()
        shown = self._view.shown_rows
        looks = self._looks()
        has_details = self._has_details()
        details = self._view.expanded_details() if has_details else {}
        columns = (
            max(len(self._view.headers), 1)
            + (1 if self._view.row_headers else 0)
            + (1 if has_details else 0)
            + (1 if self._view.row_menu is not None else 0)
        )
        # the body holds the entries of the menu's row, as the menu part does
        self._menu_list_row = self._view.menu_row
        rows = Markup("").join(
            self._row_html(index, position, looks)
            + self._detail_html(index, details.get(index), columns)
            for position, index in enumerate(shown)
        )
        if len(shown) == 0 and len(self._view.rows) > 0:
            no_match = self._view.filter_texts.get("no_match", "")
            rows = Html('<tr><td colspan="{}" class="text-center opacity-70">{}</td></tr>').format(
                columns, no_match
            )
        return self._table_part(
            Html(
                '<tbody id="{widget_id}-body" data-version="{version}"{oob}>{rows}</tbody>'
            ).format(
                widget_id=self.widget_id, version=self._version, oob=self._oob(oob=oob), rows=rows
            ),
            oob=oob,
        )

    def _looks(self) -> _BodyLooks:
        """Get how the shown rows' cells look: once for all the rows a part draws."""
        styles = self._view.shown_cell_styles()
        # each position's last styled column, found once: not by each row through all styles
        last_styled: dict[int, int] = {}
        for position, column in styles:
            last_styled[position] = max(column, last_styled.get(position, -1))
        covered = {
            (position + offset, column)
            for (position, column), style in styles.items()
            for offset in range(1, style.row_span)
        }
        return _BodyLooks(
            styles=styles,
            covered=covered,
            covered_rows={position for position, _column in covered},
            last_styled=last_styled,
            # a set: each row looks itself up, among up to all the rows
            selected=set(self._view.selected_rows),
            editable=frozenset(self._editable_columns()),
            scripts=self._scripts(),
            names=self._row_names(),
        )

    def _row_names(self) -> dict[int, str]:
        """Name each row of `rows`, for the cells that a script edits; empty without one.

        The page finds a cell by the name of its row, not by its index: a drawing, and a value that
        the user is setting, stay on their record as the app adds, moves or changes others.
        """
        edited = self._script_edited()
        if len(edited) == 0:
            return {}
        rows = [self._identity(row, edited) for row in range(len(self._view.rows))]
        # the same object is the same record, wherever the app moves it
        held: dict[int, list[str]] = {}
        for named in self._named_rows:
            held.setdefault(id(named.record), []).append(named.name)
        shown = Counter(id(record) for _identity, _values, record in rows)
        names = {key: iter(kept) for key, kept in held.items() if len(kept) == shown[key]}
        # new objects, as when the app reads its records again: what they show tells them apart
        alike = self._names_alike(rows, names)
        none: Iterator[str] = iter(())
        self._named_rows = [
            _NamedRow(
                identity,
                values,
                record,
                next(names.get(id(record), alike.get(identity, none)), "") or str(next(_ROW_NAMES)),
            )
            for identity, values, record in rows
        ]
        return {row: named.name for row, named in enumerate(self._named_rows)}

    def _names_alike(
        self, rows: list[tuple[str, tuple[str, ...], object]], kept: Collection[int]
    ) -> dict[str, Iterator[str]]:
        """Get the names that the rows of each identity keep, in order, whatever their objects.

        Rows that look alike keep theirs only while none comes, goes or moves: which one did isn't
        known, and a value on its way must not go to another record. When the page still shows an
        object of theirs (`kept`, by `id`), the app didn't make them all again: another one came.
        """
        given: dict[str, list[_NamedRow]] = {}
        for named in self._named_rows:
            given.setdefault(named.identity, []).append(named)
        shown: dict[str, list[tuple[str, ...]]] = {}
        for identity, values, _record in rows:
            shown.setdefault(identity, []).append(values)
        return {
            identity: iter([named.name for named in alike])
            for identity, alike in given.items()
            if all(id(named.record) not in kept for named in alike)
            and (
                len(alike) == len(shown.get(identity, ())) == 1
                or [named.values for named in alike] == shown.get(identity)
            )
        }

    def _script_edited(self) -> frozenset[int]:
        """Get the columns whose cells a script edits."""
        return frozenset(self._view._web_cells()).intersection(self._editable_columns())  # noqa: SLF001 (its renderer)

    def _identity(self, row: int, edited: frozenset[int]) -> tuple[str, tuple[str, ...], object]:
        """Get what tells a row apart, its cells that a script edits, and its record."""
        cells = self._view.rows[row]
        values = tuple(cells[column] for column in sorted(edited))
        identity = self._view._row_identity(row, edited)  # noqa: SLF001 (its renderer)
        return identity, values, self._view._row_record(row)  # noqa: SLF001 (its renderer)

    def _scripts(self) -> dict[int, Markup]:
        """Get the scripts to load for the cells, by column, without those that the app refuses."""
        cells = self._view._web_cells()  # noqa: SLF001 (its renderer)
        agreed = self._agreed_needs
        scripts: dict[int, Markup] = {}
        for column, cell in cells.items():
            if is_agreed(cell.needs, agreed):
                scripts[column] = files_html(cell.key, cell)
            else:  # the cells show their text
                log_refused(f"The WebCell {cell.key!r} doesn't show", cell.key, cell.needs, agreed)
        return scripts

    def _check_all_html(self, column: int) -> Markup:
        """Render a check-all column's box, or "" for another column."""
        if column not in self._check_all_columns():
            return Markup()
        is_checked = self._view.column_checked(column)
        state = {True: " checked", False: "", None: " data-indeterminate"}[is_checked]
        disabled = "" if self.is_enabled and column in self._view.editable_columns else " disabled"
        # its own id, so htmx gives it the focus back when the head is swapped
        return Html(
            '<input id="{widget_id}-check-all-{column}" type="checkbox"'
            ' class="checkbox checkbox-sm" aria-label="{headers}" name="checked" value="on"'
            "{state}{post}"
            ' hx-trigger="change" autocomplete="off"{disabled}>'
        ).format(
            widget_id=self.widget_id,
            column=column,
            headers=self._view.headers[column],
            state=state,
            post=self._post({"event": "check_all", "column": column}),
            disabled=disabled,
        )

    def _check_all_columns(self) -> list[int]:
        return [
            column
            for column, widget in self._view.cell_widgets.items()
            if widget.kind is CellKind.CHECK_BOX
            and widget.check_all
            and column < len(self._view.headers)
        ]

    def _row_html(
        self,
        index: int,
        position: int,
        looks: _BodyLooks,
        *,
        oob: bool = False,
    ) -> Markup:
        """Render a row, at `position` among those shown, as `looks` say its cells look.

        The cells that `looks` says are covered by a cell spanning rows above aren't
        rendered. When a row has a detail, every row starts with its detail's button, or an
        empty cell.
        """
        row = self._view.rows[index]
        if self._is_plain_row(index, position, looks):
            # most rows: the text of each cell alone, written in one step, as the cells
            # one by one write it (#519)
            cells: Markup = _PLAIN_TEXT_CELL.format_each(row)
        else:
            cells = self._cells_html(index, position, looks)
        if len(self._view.row_headers) > 0:
            header = self._view.row_headers[index] if index < len(self._view.row_headers) else ""
            cells = Html('<th scope="row">{}</th>{}').format(header, cells)
        if self._has_details():
            cells = self._expander_html(index) + cells
        if self._view.row_menu is not None:
            cells += self._menu_cell_html(index)

        is_selected = index in looks.selected
        if self._is_multiple():
            selected: Markup = Html(' aria-selected="{}"').format(
                "true" if is_selected else "false"
            )
        else:
            selected = Markup(' aria-current="true"') if is_selected else Markup()
        if not self.is_enabled:
            return Html("<tr{}>{}</tr>").format(selected, cells)
        return Html(
            '<tr id="{widget_id}-row-{index}" class="cursor-pointer" tabindex="0"'
            '{selected} hx-post="/_composeui/widget/{widget_id}"'
            # a click or Enter, not from a cell's field or widget, which takes its own
            ' hx-trigger="activate"'
            """ hx-vals='{{"event": "select", "row": "{index}"}}'"""
            ' hx-swap="none"'
            # a double click, Enter, or a click then activates it (see `tables.js`)
            ' data-activate="{index}"{on_click}{digest}{oob}>'
            "{cells}</tr>"
        ).format(
            widget_id=self.widget_id,
            index=index,
            # what the edit of a cell names its row by, with the rows' version
            digest=_CELLS_START + self._row_digest(index) + _CELLS_END
            if looks.editable
            else Markup(),
            oob=self._oob(oob=oob),
            selected=selected,
            on_click=_click_marker(
                click_action(
                    activates=self._view.activates_on_click,
                    expands=self._view.expands_on_click,
                )
            ),
            cells=cells,
        )

    def _is_plain_row(self, index: int, position: int, looks: _BodyLooks) -> bool:
        """Tell whether each cell of a row is its text alone, as `_body_cell_html` writes it.

        A row isn't when one of its cells has a style, an editor or a widget, or when a cell
        spanning rows above covers one. A widget's column past the row's last cell counts too:
        the row gets that widget's cell.
        """
        columns = max(len(self._view.rows[index]), len(self._view.headers))
        return (
            not looks.editable
            and not looks.scripts
            and position not in looks.last_styled
            and position not in looks.covered_rows
            and all(self._view.cell_widget(index, column) is None for column in range(columns))
        )

    def _cells_html(self, index: int, position: int, looks: _BodyLooks) -> Markup:
        """Render the cells of a row, one by one, as `looks` say they look."""
        row = self._view.rows[index]
        # a row short of an editable cell, a widget's or a styled one's still gets the
        # cell, empty
        widths = [
            *looks.editable,
            *(
                column
                for column in range(len(row), len(self._view.headers))
                if self._view.cell_widget(index, column) is not None
            ),
            looks.last_styled.get(position, -1),
        ]
        width = max(len(row), *(column + 1 for column in widths), 0)
        return Markup("").join(
            self._body_cell_html(
                index,
                column,
                row[column] if column < len(row) else "",
                looks.styles.get((position, column), PLAIN_CELL),
                looks,
            )
            for column in range(width)
            if (position, column) not in looks.covered
        )

    def _expander_html(self, row: int) -> Markup:
        """Render the cell of a row's detail's button, empty for a row without a detail."""
        if not self._view.row_has_detail(row):
            return Markup('<td class="w-0"></td>')
        is_expanded = row in self._view.expanded_details()
        text = self._view.collapse_text if is_expanded else self._view.expand_text
        controls = (
            Html(' aria-controls="{}-detail-{}"').format(self.widget_id, row)
            if is_expanded
            else Markup()
        )
        # its own id, so htmx gives it the focus back when the body is swapped
        return Html(
            '<td class="w-0 px-1"><button id="{widget_id}-expand-{row}" type="button"'
            ' class="btn btn-ghost btn-xs btn-square"'
            ' aria-expanded="{expanded}" aria-label="{text}" title="{text}"{controls}'
            ' hx-post="/_composeui/widget/{widget_id}" hx-swap="none"'
            """ hx-vals='{{"event": "toggle_detail", "row": "{row}"}}'{disabled}>"""
            '<span class="transition-transform{turn}">{icon}</span></button></td>'
        ).format(
            expanded="true" if is_expanded else "false",
            text=text,
            controls=controls,
            widget_id=self.widget_id,
            row=row,
            disabled="" if self.is_enabled else Markup(" disabled"),
            turn="" if is_expanded else " -rotate-90",
            icon=_icon("chevron"),
        )

    def _menu_cell_html(self, row: int, *, oob: bool = False) -> Markup:
        """Render the cell of a row's "⋮" button, with its list for the menu's row only."""
        # the same for every row but its number: escaped once, rather than for each row
        key = (self._view.menu_text, self.is_enabled)
        if self._menu_cell_template is None or self._menu_cell_template[0] != key:
            # the button's own id, so htmx gives it the focus back, and `tables.js` shows
            # its list again, when its cell or the body is swapped
            template = Html(
                '<td id="{widget_id}-menu-cell-{{row}}" class="w-0 px-1"{{oob}}>'
                "<div data-row-menu>"
                '<button id="{widget_id}-menu-{{row}}" type="button"{{anchor}}'
                ' class="btn btn-ghost btn-xs btn-square" aria-haspopup="menu"'
                ' aria-label="{text}" hx-post="/_composeui/widget/{widget_id}" hx-swap="none"'
                """ hx-vals='{{{{"event": "open_menu", "row": "{{row}}"}}}}'{disabled}>"""
                "⋮</button>{{list}}</div></td>"
            ).format(
                widget_id=self.widget_id,
                # its braces kept as text by the row's own `format`, which reads the template
                text=escape(self._view.menu_text).replace("{", "{{").replace("}", "}}"),
                disabled="" if self.is_enabled else Markup(" disabled"),
            )
            self._menu_cell_template = (key, template)
        is_menu_row = row == self._view.menu_row
        return self._menu_cell_template[1].format(
            row=row,
            oob=self._oob(oob=oob),
            # the list is placed by its button: one list at a time, one name per table
            anchor=Html(' style="anchor-name: --{}-menu"').format(self.widget_id)
            if is_menu_row
            else Markup(),
            list=self._menu_list_html() if is_menu_row else Markup(),
        )

    def _menu_list_html(self) -> Markup:
        """Render the list of the menu's entries, as `row_menu_opened` left them."""
        menu = self._view.row_menu
        assert menu is not None  # a row has a menu only then
        items: list[tuple[bool, str]] = [
            (
                isinstance(entry, SeparatorAction),
                _MENU_SEPARATOR
                if isinstance(entry, SeparatorAction)
                else self._menu_entry_html(place, entry, is_enabled=menu.is_enabled),
            )
            for place, entry in enumerate(menu.children_views)
            if isinstance(entry, (ActionView, SeparatorAction)) and entry.is_visible
        ]
        # a popover, over the page: the table's frame cuts what overflows it. Under its
        # button, or over it, where the window has no room under it.
        return Html(
            '<ul role="menu" tabindex="-1" popover class="dropdown dropdown-end menu my-1'
            ' w-max min-w-40 rounded-box border border-base-300 bg-base-100 p-2 shadow-lg"'
            ' style="position-anchor: --{widget_id}-menu; position-try-fallbacks: flip-block">'
            "{items}</ul>"
        ).format(
            widget_id=self.widget_id,
            items=Markup("").join(item for _, item in _between_items(items)),
        )

    def _menu_entry_html(self, place: int, entry: ActionView, *, is_enabled: bool) -> Markup:
        """Render an entry of the menu, posting its place in the menu and the opening's number."""
        check = "✓ " if entry.is_checkable and entry.is_checked else ""
        if not (self.is_enabled and is_enabled and entry.is_enabled):
            return Html(
                '<li class="menu-disabled"><button type="button" role="menuitem" disabled>'
                "{}{}</button></li>"
            ).format(check, entry.text)
        return Html(
            '<li><button type="button" role="menuitem"{post}>{check}{text}</button></li>'
        ).format(
            post=self._post(
                {"event": "menu_entry", "entry": str(place), "opening": str(self._menu_opening)}
            ),
            check=check,
            text=entry.text,
        )

    def _menu_html(self, *, oob: bool = False) -> Markup:
        """Render the cells that changed: the one with a list before, then the menu row's."""
        shown = set(self._view.shown_rows)
        before, row = self._menu_list_row, self._view.menu_row
        self._menu_list_row = row
        cells = [
            self._menu_cell_html(before, oob=oob)
            if before is not None and before != row and before in shown
            else Markup(),
            self._menu_cell_html(row, oob=oob) if row is not None and row in shown else Markup(),
        ]
        return self._table_part(Markup("").join(cells), oob=oob)

    def _detail_html(self, row: int, detail: View | None, columns: int) -> Markup:
        """Render the row of an expanded row's detail, across the columns; "" for another row."""
        if detail is None:
            return Markup()
        return Html(
            '<tr id="{widget_id}-detail-{row}" data-cui="detail">'
            '<td colspan="{columns}" class="bg-base-200 p-3">{content}</td></tr>'
        ).format(widget_id=self.widget_id, row=row, columns=columns, content=_view_html(detail))

    def _body_cell_html(
        self, row: int, column: int, text: str, style: CellStyle, looks: _BodyLooks
    ) -> Markup:
        """Render a cell of the body, a cell of text alone in one step: `_cell_html`'s HTML.

        Three `Markup.format` per cell cost more than the text that they write (#501).
        """
        if column in looks.scripts:
            return self._script_cell_html(row, column, text, style, looks)
        if (
            style is PLAIN_CELL
            and column not in looks.editable
            and self._view.cell_widget(row, column) is None
        ):
            return _PLAIN_TEXT_CELL.format(text)
        return self._cell_html(row, column, text, style)

    def _script_cell_html(
        self,
        row: int,
        column: int,
        text: str,
        style: CellStyle,
        looks: _BodyLooks,
    ) -> Markup:
        """Render a cell that a script draws, with the field that it sets in an editable column."""
        script = looks.scripts[column]
        # the text shows until the script draws, and stays if it can't
        value = value_json(self._view._web_value(row, column))  # noqa: SLF001 (its renderer)
        if column not in looks.editable:
            drawn = Html('<div data-web-cell class="{}"{} data-value="{}">{}</div>').format(
                _TEXT_CELL, script, value, text
            )
            return Html("<td{}>{}</td>").format(self._look(style), self._badged(style, drawn))
        name = looks.names[row]
        field_id = f"{self.widget_id}-set-{column}-{name}"
        is_enabled = self.is_enabled and style.is_enabled
        drawn = Html('<div data-web-cell class="{}"{} data-set-field="{}">{}</div>').format(
            _TEXT_CELL, script, field_id, text
        )
        field = set_field_html(
            field_id,
            Markup() if is_enabled else Markup(" disabled"),
            value,
            self.widget_id,
            {"row": name, "column": column},
        )
        # the script takes the clicks and the keys, not the row
        return Html("<td{}{}>{}{}</td>").format(
            self._look(style),
            Markup(" data-own-events") if is_enabled else "",
            self._badged(style, drawn),
            field,
        )

    def _cell_html(self, row: int, column: int, text: str, style: CellStyle) -> Markup:
        """Render a cell: its mark, then its text, widget or field, as `style` says."""

        def post(event: str) -> Markup:
            return Html(
                ' hx-post="/_composeui/widget/{widget_id}" hx-swap="none"'
                """ hx-vals='{{"event": "{event}", "row": "{row}", "column": "{column}"}}'"""
            ).format(widget_id=self.widget_id, event=event, row=row, column=column)

        widget = self._view.cell_widget(row, column)
        is_typed = self._is_typed(column, widget) and self.is_enabled and style.is_enabled
        # a file path's, typed in, is a field while edited
        if (
            widget is not None
            and column < len(self._view.headers)
            and self._editing != (row, column)
        ):
            content = self._widget_html(row, column, text, widget, is_disabled=not style.is_enabled)
            # a disabled widget is grayed already
            look = self._look(attrs.evolve(style, is_enabled=True))
            edit = Html(' data-edit hx-trigger="dblclick"{}').format(post("start_edit"))
            return Html("<td{}{}>{}</td>").format(
                look, edit if is_typed else Markup(), self._marked(style, content)
            )
        if not is_typed:
            return Html("<td{}>{}</td>").format(
                self._look(style, _TEXT_CELL), self._badged(style, text)
            )
        if self._editing != (row, column):
            return Html('<td{look} data-edit hx-trigger="dblclick"{post}>{marked}</td>').format(
                look=self._look(style, _TEXT_CELL),
                post=post("start_edit"),
                marked=self._badged(style, text),
            )
        header = self._view.headers[column]
        # its own id, so htmx gives it the focus back when the table is swapped
        return Html(
            '<td{look}><input id="{widget_id}-cell-{row}-{column}"'
            ' type="text"'
            ' class="input input-ghost input-sm w-full min-w-0" name="text" data-cell'
            ' value="{text}" data-original="{text}"'
            ' aria-label="{header}" autocomplete="off" autofocus'
            ' hx-trigger="enter-key, blur"'
            "{post}></td>"
        ).format(
            look=self._look(style, "p-0"),
            widget_id=self.widget_id,
            row=row,
            column=column,
            text=text,
            header=header,
            post=post("edit"),
        )

    @staticmethod
    def _look(style: CellStyle, classes: str = "") -> Markup:
        """Get the attributes giving a cell its colors, grayed if disabled, and its rows' span."""
        if not style.is_enabled:
            classes = f"{classes} opacity-50".strip()
        attributes = Html(' class="{}"').format(classes) if classes else Markup()
        if style.background is not None:
            attributes += Html(' style="background-color: {}; color: {}"').format(
                style.background, style.text_color
            )
        if style.row_span > 1:
            attributes += Html(' rowspan="{}"').format(style.row_span)
        return attributes

    def _badged(self, style: CellStyle, text: str) -> Markup:
        """Put a cell's text, after its mark, in its badge, if any."""
        if style.mark is not None:
            # the mark's row is a flex box: its text cut there, as the cell's
            text = Html('<span class="min-w-0 truncate">{}</span>').format(text)
        if style.badge is None:
            return self._marked(style, text)
        classes = f"badge badge-sm cui-cell-badge {_BADGE_CLASSES[style.badge]}".strip()
        return Html('<span class="{}">{}</span>').format(classes, self._marked(style, text))

    def _marked(self, style: CellStyle, content: str) -> Markup:
        """Put the cell's mark, if any, before its content, named for screen readers."""
        if style.mark is None:
            return escape(content)
        icon, color = _MARK_ICONS[style.mark]
        text = self._view.mark_text(style.mark)
        return Html(
            '<span class="flex items-center gap-1"><span class="shrink-0 {color}" role="img"'
            ' aria-label="{text}" title="{text}">{icon}</span>{content}</span>'
        ).format(color=color, text=text, icon=_icon(icon), content=content)

    def _widget_html(
        self, row: int, column: int, text: str, widget: CellWidget, *, is_disabled: bool
    ) -> Markup:
        """Render a cell's widget, named by its column's header; disabled with its cell."""
        header = self._view.headers[column]
        is_editable = self.is_enabled and column in self._view.editable_columns and not is_disabled
        values = self._cell_values(row, column)
        # its own id, so htmx gives it the focus back when the table is swapped
        widget_id = f"{self.widget_id}-cell-{row}-{column}"
        if widget.kind is CellKind.CHECK_BOX:
            checked = " checked" if self._view.is_checked(row, column) else ""
            return Html(
                '<input id="{widget_id}" type="checkbox" class="checkbox checkbox-sm"'
                ' name="checked" value="on" aria-label="{header}"{checked}'
                '{post} hx-trigger="change"'
                ' autocomplete="off"{value}>'
            ).format(
                widget_id=widget_id,
                header=header,
                checked=checked,
                post=self._post({"event": "check", **values}),
                value="" if is_editable else " disabled",
            )
        if widget.kind is CellKind.COMBOBOX:
            options = [*widget.options, *([] if text in widget.options else [text])]
            choices = Markup("").join(
                Html('<option value="{option}"{value}>{option}</option>').format(
                    option=option, value=" selected" if option == text else ""
                )
                for option in options
            )
            return Html(
                '<select id="{widget_id}" class="select select-sm w-full min-w-24" name="text"'
                ' aria-label="{header}"{post}'
                ' hx-trigger="change" autocomplete="off"{value}>'
                "{choices}</select>"
            ).format(
                widget_id=widget_id,
                header=header,
                post=self._post({"event": "pick", **values}),
                value="" if is_editable else " disabled",
                choices=choices,
            )
        disabled = "" if self.is_enabled and not is_disabled else " disabled"
        is_link = widget.kind is CellKind.LINK
        address = self._view.link_address(row, column) if is_link else ""
        # a link's address too: a stale page's row may now link to another page
        click = self._post(
            {"event": "click_cell", **values, **({"address": address} if address else {})}
        )
        if is_link and address and not disabled:
            return Html(
                '<a id="{widget_id}" class="link link-primary"{link}{click}>{text}</a>'
            ).format(widget_id=widget_id, link=link_attributes(address), click=click, text=text)
        if is_link:
            return Html(
                '<button id="{widget_id}" type="button" class="link'
                ' link-primary"{click}{disabled}>{text}</button>'
            ).format(widget_id=widget_id, click=click, disabled=disabled, text=text)
        if widget.kind.is_path:
            return self._path_html(row, column, text, widget, is_editable=is_editable)
        label = f"{self._view.headers[column]}: {widget.text}"
        return Html(
            '<span class="flex items-center gap-2"><span class="flex-1">{text}'
            '</span><button id="{widget_id}" type="button" class="btn btn-xs btn-soft"'
            ' aria-label="{label}" title="{label}"{click}{disabled}>'
            "{text2}</button></span>"
        ).format(
            text=text,
            widget_id=widget_id,
            label=label,
            click=click,
            disabled=disabled,
            text2=widget.text,
        )

    def _path_html(
        self, row: int, column: int, text: str, widget: CellWidget, *, is_editable: bool
    ) -> Markup:
        """Render a path's text, then its "…" button: a file's opens the hidden file input.

        With `server_roots`, the button opens the list of the server's files instead. The
        browser can't give the page a folder's path, or one to save to: without
        `server_roots`, such a path is typed, and has no button.
        """
        label = f"{self._view.headers[column]}: {widget.text}"
        widget_id = f"{self.widget_id}-cell-{row}-{column}"
        types = ",".join(_file_types(widget.extensions))
        disabled = "" if is_editable else " disabled"
        if widget.server_roots:
            return Html(
                '<span class="flex items-center gap-2"><span class="flex-1">{text}</span>'
                '<button id="{widget_id}" type="button" class="btn btn-xs btn-soft"'
                ' aria-label="{label}" title="{label}"{browse}{disabled}>…</button></span>'
            ).format(
                text=text,
                widget_id=widget_id,
                label=label,
                browse=self._post({"event": "browse", **self._cell_values(row, column)}),
                disabled=disabled,
            )
        if widget.kind is not CellKind.FILE_PATH:
            return escape(text)
        return Html(
            '<span class="flex items-center gap-2"><span class="flex-1">{text}</span>'
            '<button id="{widget_id}" type="button" class="btn btn-xs btn-soft"'
            ' aria-label="{label}" title="{label}" data-file-browse{disabled}>…</button>'
            # emptied once sent: picking the same file again is a change too
            '<input type="file" name="file"{accept} hidden tabindex="-1"'
            ' aria-hidden="true" hx-post="/_composeui/widget/{table_id}/file"'
            """ hx-vals='{values}' hx-encoding="multipart/form-data" hx-trigger="change\""""
            ' hx-swap="none" data-clear-after-post autocomplete="off"{disabled}></span>'
        ).format(
            text=text,
            widget_id=widget_id,
            label=label,
            disabled=disabled,
            accept=Html(' accept="{}"').format(types) if types else "",
            table_id=self.widget_id,
            values=json.dumps(self._cell_values(row, column)),
        )

    def file_path_cell(self, form: Mapping[str, str]) -> tuple[int, int] | None:
        """Get the file path cell an upload names, if the user can edit it; a stale page's, None.

        The session refuses the upload before, while the table takes no events (`takes_events`).
        None too for a cell with `server_roots`, which lists the server's files: its page
        uploads nothing, and a crafted upload would write in `upload_folder`.
        """
        cell = self._widget_cell(form, (CellKind.FILE_PATH,))
        widget = None if cell is None else self._view.cell_widget(*cell)
        return None if widget is None or widget.server_roots else cell

    def file_types(self, cell: tuple[int, int]) -> list[str]:
        """Get the file types a file path cell's picker offers, e.g. [".csv"]; empty for any."""
        widget = self._view.cell_widget(*cell)
        assert widget is not None  # a cell `file_path_cell` found
        return _file_types(widget.extensions)

    def upload_folder(self, cell: tuple[int, int]) -> Path | None:
        """Get the folder that keeps a file path cell's upload, the app's; None: a copy."""
        widget = self._view.cell_widget(*cell)
        assert widget is not None  # a cell `file_path_cell` found
        return widget.upload_folder

    def holds_file(self, path: Path) -> bool:
        """Tell whether a file path cell names `path`, from its `base_folder` if relative."""
        path = path.resolve()
        for row, cells in enumerate(self._view.rows):
            for column, text in enumerate(cells):
                widget = self._view.cell_widget(row, column)
                if (
                    widget is not None
                    and widget.kind is CellKind.FILE_PATH
                    and widget.path(text).resolve() == path
                ):
                    return True
        return False

    def file_paths(self) -> set[str]:
        """Get the texts of the file path cells, the paths whose uploads are kept."""
        return {
            text
            for row, cells in enumerate(self._view.rows)
            for column, text in enumerate(cells)
            if getattr(self._view.cell_widget(row, column), "kind", None) is CellKind.FILE_PATH
        }

    def pick_file(self, cell: tuple[int, int] | None, path: Path | None) -> None:
        """Give a file path cell the path of the file its picker uploaded, as the user's edit.

        Without a cell, or a path, swap the table back as it now is, e.g. for a stale page.
        """
        if cell is not None and path is not None:
            widget = self._view.cell_widget(*cell)
            assert widget is not None  # a cell `file_path_cell` found
            self._set_widget_cell(cell, widget.path_text(path))
        # the picker only uploaded: the cell shows the path once swapped back
        self._mark_dirty(self._view, self.widget_id, self._view.rows)

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        if event in ("start_edit", "edit"):
            self._edit(event, form)
            return
        if event.startswith("browse"):
            self._browse(event, form)
            return
        handlers = {
            "check": self._check,
            "pick": self._pick,
            "check_all": self._check_all,
            "input": self._set_cell,  # a value that a script set (`set_field_html`)
            "click_cell": self._click_cell,
            "sort": self._sort,
            "search": self._search,
            "open_editor": self._open_editor,
            "close_editor": self._close_editor,
            "add_filter": self._add_filter,
            "remove_filter": self._remove_filter,
            "clear_filters": self._clear_filters,
            "select": self._select,
            "activate_row": self._activate_row,
            "toggle_detail": self._toggle_detail,
            "open_menu": self._open_menu,
            "menu_entry": self._pick_menu_entry,
        }
        if event in handlers:
            handlers[event](form)
        else:
            super().dispatch(event, form)

    def _posted_row(self, form: Mapping[str, str]) -> int | None:
        """Get the row that `form` names, or None for a row a stale page still shows."""
        row = form.get("row", "")
        if not is_index(row) or int(row) not in self._view.shown_rows:
            # swap the table back as it now is
            self._mark_dirty(self._view, self.widget_id, self._view.rows)
            return None
        return int(row)

    def _select(self, form: Mapping[str, str]) -> None:
        clicked = form.get("version", str(self._version)), form.get("row", "")
        if clicked == self._last_clicked and clicked[0] != str(self._version):
            # the row clicked again before the page showed the new rows that the first click's
            # callbacks gave: that click selected the row, which has another index now
            return
        self._last_clicked = clicked
        row = self._posted_row(form)
        if row is None:
            return
        if not self._is_multiple():
            rows = [row]
        elif _is_extended(form):
            rows = self._view._extended_rows(row)  # noqa: SLF001 (as `_rows_version`)
        else:
            selected = set(self._view.selected_rows)
            self._view._start_range(row, adds=row not in selected)  # noqa: SLF001 (as above)
            rows = sorted(selected ^ {row})
        before = self._view.selected_rows
        if rows == before:
            return
        with self.giving_back():
            self._view.selected_rows = rows
        if self._view.selected_rows != before:  # else the field's converter took it back
            self._view.selection_changed.emit(list(self._view.selected_rows))  # the app's own

    def _activate_row(self, form: Mapping[str, str]) -> None:
        if form.get("version") != str(self._version):
            # the click or Enter before it selected the row, and that selection's callbacks
            # gave new rows: the row posted is another one now
            self._view.activate_selected()
            return
        row = self._posted_row(form)
        if row is not None:
            # the click or Enter before it has selected the row
            self._view.row_activated.emit(row)

    def _toggle_detail(self, form: Mapping[str, str]) -> None:
        if "version" in form and form["version"] != str(self._version):
            # a click on the row, not its button: as in `_activate_row`
            self._view.toggle_selected_detail()
            return
        row = self._posted_row(form)
        if row is not None:
            self._view.toggle_detail(row)

    def _open_menu(self, form: Mapping[str, str]) -> None:
        row = self._posted_row(form)
        if row is None:
            return
        self._menu_opening += 1
        self._view.open_row_menu(row)
        # its entries as the callbacks left them, or its list emptied, its row gone
        self._mark_parts("menu")

    def _pick_menu_entry(self, form: Mapping[str, str]) -> None:
        menu = self._view.row_menu
        place = form.get("entry", "")
        entries = [] if menu is None else menu.children_views
        is_place = is_index(place) and int(place) < len(entries)
        entry = entries[int(place)] if is_place else None
        if (
            form.get("opening") != str(self._menu_opening)
            or self._view.menu_row is None
            or menu is None
            or not menu.is_enabled
            or not isinstance(entry, ActionView)
            or not (entry.is_visible and entry.is_enabled)
        ):
            self._mark_parts("menu")  # the list as it now is
            return
        entry.triggered.emit()

    def _sort(self, form: Mapping[str, str]) -> None:
        column = self._column(form, self._view.sortable_columns)
        if column is None:
            self._mark_parts("head", "body")  # as it now is
            return
        self._view.sort_by(column)

    def _edit(self, event: str, form: Mapping[str, str]) -> None:
        """Start editing a cell, or end it with the text posted."""
        # either way the table comes back: with the field, or with the cell's text
        self._mark_dirty(self._view, self.widget_id, self._view.rows)
        row, column = form.get("row", ""), form.get("column", "")
        if (
            not is_index(row)
            or int(row) not in self._view.shown_rows
            or not is_index(column)
            or not self._is_typed(int(column), self._view.cell_widget(int(row), int(column)))
            or not self._view.cell_style(int(row), int(column)).is_enabled
        ):
            return  # a cell a stale page still shows
        cell = (int(row), int(column))
        if event == "start_edit":
            # new rows since the page's, or since a double click's first click, can have put
            # another row there. The version counts no edit of the user's, which changes a row's
            # cells; the cells tell a row that new rows left as it was
            if form.get("version") == str(self._version) or (
                form.get("cells") == self._row_digest(cell[0])
            ):
                self._editing = cell
            return
        if self._editing != cell:
            return  # a field already gone, e.g. leaving it after Enter
        self._editing = None
        cells, text = self._view.rows[cell[0]], form.get("text", "")
        if text == (cells[cell[1]] if cell[1] < len(cells) else ""):
            return
        # unless the app answered with its own rows, which it has marked to show
        self._view.edit_cell(*cell, text, self._assign_rows)

    def _browse(self, event: str, form: Mapping[str, str]) -> None:
        """Open, move or close a path cell's list of the server's files, or pick a path.

        A file's, a folder's or one to save to, as the cell's widget says when it opens.
        """
        files = self._files
        if not files.takes(event):
            raise UnsupportedEventError(self, event)
        name = form.get("name", "")
        start = None
        if event == "browse":
            cell = self._widget_cell(form, _PATH_KINDS.values())
            opened = None if cell is None else self._view.cell_widget(*cell)
            if cell is None or opened is None or not opened.server_roots:
                return  # a cell a stale page still shows: the table comes back as it is
            self._files_cell = (*cell, self._row_digest(cell[0]))
            files.kind = next(kind for kind, path in _PATH_KINDS.items() if path is opened.kind)
            files.confirms_overwrite = opened.confirms_overwrite
            cells = self._view.rows[cell[0]]
            text = cells[cell[1]] if cell[1] < len(cells) else ""
            name = str(opened.path(text)) if text.strip() != "" else ""
            start = opened.base_folder
        widget = self._files_widget()
        if widget is None:  # its column changed since: nothing to pick for
            files.move("browse-close", "", [], ())
            self._mark_files("files")
            return
        was_open = files.is_open
        picked = files.move(
            event,
            name,
            resolve_roots(widget.server_roots),
            tuple(_file_types(widget.extensions)),
            start=start,
        )
        # opened or closed: the dialog; else only its list, the dialog left open
        self._mark_files("files-list" if was_open == files.is_open else "files")
        if picked is not None:
            assert self._files_cell is not None  # the widget's
            self._set_widget_cell(self._files_cell[:2], widget.path_text(picked))
            # unlike a check box's, the cell doesn't show it yet
            self._mark_parts("body")

    def _cell_values(self, row: int, column: int) -> dict[str, str | int]:
        """Get the values naming a cell in a widget's post: its row, column and row's cells."""
        return {"row": row, "column": column, "cells": self._row_digest(row)}

    def _row_digest(self, row: int) -> str:
        """Get a digest of a row's cells: a stale page's row at the same index may be another.

        The row's own, not a count of the changes of `rows`: a job that changes other rows,
        such as a progress column, leaves the user's clicks on this one alone.
        """
        cells = self._view.rows[row] if row < len(self._view.rows) else []
        return hashlib.blake2b(write_json(cells).encode(), digest_size=8).hexdigest()

    def _widget_cell(
        self, form: Mapping[str, str], kinds: Iterable[CellKind]
    ) -> tuple[int, int] | None:
        """Get the cell posted, if a shown one of a widget of `kinds` the user can use.

        A stale page may post another, or the same index of another row. A
        `CellWidget.path_by`'s cell is of its row's kind.
        """
        row, column = form.get("row", ""), form.get("column", "")
        if not is_index(row) or int(row) not in self._view.shown_rows or not is_index(column):
            return None
        if form.get("cells") != self._row_digest(int(row)):
            return None
        widget = self._view.cell_widget(int(row), int(column))
        if (
            widget is None
            or widget.kind not in tuple(kinds)
            or int(column) >= len(self._view.headers)
        ):
            return None
        is_edit = widget.kind in (CellKind.CHECK_BOX, CellKind.COMBOBOX) or widget.kind.is_path
        if is_edit and int(column) not in self._view.editable_columns:
            return None
        if not self._view.cell_style(int(row), int(column)).is_enabled:
            return None
        return int(row), int(column)

    def _check(self, form: Mapping[str, str]) -> None:
        self._set_widget_cell(
            self._widget_cell(form, (CellKind.CHECK_BOX,)), CHECKED_TEXTS["checked" in form]
        )

    def _pick(self, form: Mapping[str, str]) -> None:
        self._set_widget_cell(self._widget_cell(form, (CellKind.COMBOBOX,)), form.get("text", ""))

    def _set_widget_cell(self, cell: tuple[int, int] | None, text: str) -> None:
        """Apply a check box's or a select's change, then draw its row again.

        The widget already shows the change, but the row's widgets post a digest of its old
        cells, which the next post would be refused with, and its links show their old
        addresses.
        """
        if cell is None:
            self._mark_dirty(self._view, self.widget_id, self._view.rows)  # as it now is
            return
        cells = self._view.rows[cell[0]]
        if text == (cells[cell[1]] if cell[1] < len(cells) else ""):
            return
        widgets = self._row_widgets(cell[0])
        # unless the app answered with its own rows, which it has marked to show
        if self._view.edit_cell(*cell, text, self._assign_rows):
            if len(self._check_all_columns()) > 0:
                self._mark_parts("head")  # a check-all box follows its column's
            if self._row_widgets(cell[0]) != widgets:
                self._mark_parts("body")  # a cell's widget follows the edit, e.g. a kind's
            else:
                self._edited_rows.add(cell[0])
                self._mark_parts("edited")

    def _set_cell(self, form: Mapping[str, str]) -> None:
        """Apply the value that a script set in its cell."""
        edited = self._script_edited()
        column = self._column(form, edited)
        names = self._row_names()
        row = next((row for row, name in names.items() if name == form.get("row")), None)
        if (
            column is None
            or row is None
            or row not in self._view.shown_rows
            or not self._view.cell_style(row, column).is_enabled
        ):
            self._mark_dirty(self._view, self.widget_id, self._view.rows)  # as it now is
            return
        text = form.get("value", "")
        found = posted_value(text, self._view._field_type(row, column))  # noqa: SLF001 (its renderer)
        if found is None:
            msg = f"{self._view.headers[column]!r} can't hold the value {text[:100]}"
            raise RefusedValueError(self, msg)
        value, shown = found
        before = self._view.rows
        # the page can post a value again, e.g. after a post that failed: emitted once
        if shown == value_json(self._view._web_value(row, column)):  # noqa: SLF001 (its renderer)
            return
        named = self._named_rows[row]
        was_applied = False

        @contextmanager
        def applying() -> Generator[None]:
            nonlocal was_applied
            with self._drawing_row(row):
                yield
            was_applied = True

        try:
            made = self._view._edit_value(row, column, value, applying())  # noqa: SLF001 (its renderer)
        finally:
            if not was_applied:
                # the app's own rows, or the record's value again if the edit is refused
                self._mark_dirty(self._view, self.widget_id, self._view.rows)
        # the same record, wherever the app put it, also when its other cells followed the edit,
        # such as a total
        if made is not None and any(
            self._view._row_record(other) is made  # noqa: SLF001 (its renderer)
            for other in range(len(self._view.rows))
        ):
            self._named_rows[row] = named._replace(record=made)
        elif len(self._view.rows) == len(before) and all(
            was == now
            for other, (was, now) in enumerate(zip(before, self._view.rows))
            if other != row
        ):
            identity, values, record = self._identity(row, edited)
            self._named_rows[row] = _NamedRow(identity, values, record, named.name)

    @contextmanager
    def _drawing_row(self, row: int) -> Generator[None]:
        """Draw only `row` again for an edit of it, unless the others follow it too."""
        before = self._beside(row)
        with self.stop_refresh():
            yield
        if self._beside(row) != before:
            self._details_found = (-1, False)  # `rows` keep their version
            self._render_details()  # a new one for the record, expanded
            self._mark_dirty(self._view, self.widget_id, self._view.rows)
            return
        self._edited_rows.add(row)
        self._mark_parts("edited")

    def _beside(self, row: int) -> tuple[object, ...]:
        """Get what an edit of `row` can change beside its cells, such as a scale's other colors."""
        detail = self._view.expanded_details().get(row)
        styles = self._view.shown_cell_styles()
        position = self._view.shown_rows.index(row) if row in self._view.shown_rows else -1
        return (
            self._view.row_has_detail(row),
            id(detail),
            self._row_widgets(row),
            {cell: style for cell, style in styles.items() if cell[0] != position},
        )

    def _assign_rows(self, rows: list[list[str]]) -> None:
        """Set the user's edit in `rows`, which the widget already shows."""
        with self.stop_refresh():
            self._view.rows = rows

    def _row_widgets(self, row: int) -> list[CellWidget | None]:
        return [self._view.cell_widget(row, column) for column in range(len(self._view.headers))]

    def _check_all(self, form: Mapping[str, str]) -> None:
        column = self._column(form, self._check_all_columns())
        if column is None or column not in self._view.editable_columns:
            self._mark_parts("head")  # a stale page: the head as it now is
            return
        # the rows swapped back, not the box, which sent the request and shows the click. Its
        # state as the page showed it change, partly checked to checked: not the server's,
        # which a stale page may not show
        with self._take_change(unread=()):  # not the errors of the app's callbacks of each cell
            self._view.check_all(column, is_checked="checked" in form)
        self._editing = None
        self._mark_parts("body", "count")

    def _click_cell(self, form: Mapping[str, str]) -> None:
        cell = self._widget_cell(form, (CellKind.BUTTON, CellKind.LINK))
        if cell is None or form.get("address", "") != self._view.link_address(*cell):
            self._mark_dirty(self._view, self.widget_id, self._view.rows)  # as it now is
            return
        self._view.click_cell(*cell)

    def _editable_columns(self) -> list[int]:
        """Get the `editable_columns` the table has a header for."""
        return [
            column
            for column in self._view.editable_columns
            if 0 <= column < len(self._view.headers)
        ]

    def _is_typed(self, column: int, widget: CellWidget | None) -> bool:
        """Tell whether the user types in a cell of `column` with `widget`: a path, or none."""
        return column in self._editable_columns() and (widget is None or widget.kind.is_path)

    def _is_multiple(self) -> bool:
        return self._view.selection_mode is SelectionMode.MULTIPLE


def _on_click(activates: bool) -> Markup:
    """Mark a row that a click activates, for `tables.js`."""
    return Markup(" data-activate-on-click") if activates else Markup()


def _click_marker(action: ClickAction) -> Markup:
    """Mark a row as what a click on it does, for `tables.js`."""
    if action is ClickAction.NONE:
        return Markup()
    if action is ClickAction.ACTIVATE:
        return Markup(" data-activate-on-click")
    if action is ClickAction.EXPAND:
        return Markup(" data-expand-on-click")
    assert_never(action)


class SourceTableViewLike(ViewLike, Protocol):
    max_height: int | None
    shows_row_numbers: bool
    texts: dict[str, str]
    sort_column: str | None
    sort_descending: bool
    selection_mode: SelectionMode
    activates_on_click: bool
    search: str
    filters: dict[str, str]
    filterable_columns: list[str]
    filter_texts: dict[str, str]
    selected_ids: Sequence[Any]
    selection_changed: Signal[Sequence[Any]]
    _rows_version: int
    _row_ids_scope: object | None

    @property
    def _asked_version(self) -> int: ...
    def _position_of(self, row_id: Any) -> int | None: ...
    @property
    def headers(self) -> list[str]: ...
    @property
    def column_names(self) -> list[str]: ...
    @property
    def row_count(self) -> int: ...
    @property
    def count_text(self) -> str: ...
    def rows(self, start: int, stop: int) -> list[tuple[Any, list[str]]]: ...
    def cell_colors(self, row_id: Any) -> list[str | None]: ...
    def sort_by(self, column: str) -> None: ...
    def _is_selected_at(self, position: int) -> bool: ...
    def select_at(self, position: int) -> None: ...
    def extend_to(self, position: int) -> None: ...
    def activate_at(self, position: int) -> None: ...
    def activate_selected(self) -> None: ...
    def header(self, column: str) -> str: ...
    def filter_error(self, column: str, text: str) -> str | None: ...
    def filter_takes_pattern(self, column: str) -> bool: ...
    def filter_placeholder(self, column: str, *, is_pattern: bool = False) -> str: ...
    def filter_chip(self, column: str) -> str: ...
    def selection_text(self) -> str: ...
    def csv_chunks(self) -> Iterator[str]: ...
    def _selection_chunks(self) -> Iterator[str]: ...

    export_filename: str | None


class WebSourceTableRenderer(WebFilterBarRenderer[SourceTableViewLike]):
    """A large table, scrolled in a frame: the page draws only the rows around the view.

    The frame holds the headers, a window of `SOURCE_TABLE_WINDOW_ROWS` rows, and two filler
    rows that give the scroll bar the height of every row. When the user stops scrolling
    outside the window, `tables.js` posts the first row shown (`scroll`), and only the
    `<tbody>` comes back, the scroll position kept, that row still under the headers.
    The page keeps where the user scrolled, for when the frame is drawn again.
    Past `SOURCE_TABLE_SCROLLED_ROWS` rows, the fillers stop growing: a filler's height
    stands for more rows than as many drawn ones (`_fillers`).
    Each row starts with its position, from 1, and tells screen readers where it is
    (`aria-rowindex` of `aria-rowcount`). With `shows_row_numbers` False, the position is
    hidden (`sr-only`), out of the columns: it stays the row's header for screen readers.

    A sort, a search, a filter or another source swaps the whole frame, scrolled to the
    top. New data in the same source swaps the rows alone, the scroll position kept
    (`_reorder`). The `<tbody>` holds the number of rows, which `tables.js` gives the
    `<table>`, and which frame it goes in (`_order_asked`): another tab of the session,
    whose frame has the headers of the order before, asks for the new one. A header is a
    button sorting by its column (`SourceTableView.sort_by`), keeping the focus as it
    comes back (`autofocus`). A click on a row, or Enter on it, selects it (`select_at`),
    also when the rows have a new order that the page doesn't show yet
    (`_clicked_position`): only the rows come back, the row keeping the focus. A double
    click on a row, or Enter, then activates it (`activate_at`, posted by `tables.js`), or
    a click with `activates_on_click`. Shift+click or Shift+Space on a row extends the
    selection to it (`extend_to`): `tables.js` posts `extended`. While a column of
    `filterable_columns` filters, the filter bar (`WebFilterBarRenderer`) is above the
    frame. Ctrl+C in the frame posts `copy` (see `tables.js`): the selected rows' text
    (`SourceTableView.selection_text`) comes back in a hidden element, which the page
    writes to the clipboard. For more than `SOURCE_TABLE_WINDOW_ROWS` rows, the element holds
    the address of the text instead (`data-copy-from`, streamed by the
    `/_composeui/widget/{id}/selection` route). A link above the frame downloads the rows shown as
    CSV (`csv_chunks`, streamed by the `/_composeui/widget/{id}/csv` route), unless
    `export_filename` is None.
    """

    #: its `dispatch` decides by event: a disabled table still scrolls and is read, a hidden one not
    @property
    @override
    def takes_events(self) -> bool:
        return self._is_view_shown and self._is_held

    _role = "source_table"

    def __init__(self, view: SourceTableViewLike) -> None:
        super().__init__(view)
        self._by_position = SourceTableByPosition(view)
        #: the position of the window's first row
        self._start = 0
        #: the filler's height above the window, in rows' heights, where the page scrolled
        #: to; None: its rows scaled (`_scale`)
        self._before: float | None = None
        #: the `_order_asked` of the frame that the page scrolled
        self._place = self._order_asked
        #: the column whose header takes the focus as it comes back: the user sorted by it
        self._focused_header: str | None = None
        #: the position of the row that takes the focus as it comes back: the user selected it
        self._focused_row: int | None = None
        #: the text the user copied, sent once in the "copied" part; None: nothing to send
        self._copied: str | None = None
        #: that text is asked for apart, in pieces
        self._is_copied_apart = False
        #: the ids of the windows of rows drawn last, by the rows' version and the position of
        #: the first row, the oldest first
        self._drawn: OrderedDict[tuple[str, int], Sequence[Any]] = OrderedDict()
        #: which rows these ids name (`row_ids_scope` of the source)
        self._drawn_scope: object | None = None
        self._refresh_dispatcher.update(
            {
                **dict.fromkeys(
                    (
                        "source",
                        "headers",
                        "texts",
                        "filter_texts",
                        "filterable_columns",
                        "export_filename",
                        "max_height",
                        "shows_row_numbers",
                    ),
                    self._mark_dirty,
                ),
                "row_count": self._reorder,
                **dict.fromkeys(
                    (
                        "column_formats",
                        "column_colors",
                        "selected_ids",
                        "selection_mode",
                        "activates_on_click",
                    ),
                    self._mark_rows,
                ),
                "search": self._mark_bar,
                "filters": self._mark_bar,
                # shown with the order they give, which the view sends as `row_count`
                "sort_column": lambda _view, _table, _value: None,
                "sort_descending": lambda _view, _table, _value: None,
                # read by each export
                "csv_escapes_formulas": lambda _view, _table, _value: None,
                # never: the web orders in the request's thread (`draws_on_main_thread`)
                "is_ordering": lambda _view, _table, _value: None,
            }
        )

    @property
    @override
    def _filtered(self) -> FilteredLike:
        return self._by_position

    @override
    def _count_text(self) -> str:
        return self._view.count_text

    @property
    def _version(self) -> int:
        """Count the rows' new orders: a position posted from an older page is another row's.

        The view's count, which goes on while its page is freed, without a renderer.
        """
        return self._view._rows_version  # noqa: SLF001 (the view's count, for its renderers)

    @override
    def kept_state(self) -> object | None:
        bar = super().kept_state()
        if bar is None and (self._start, self._before) == (0, None):
            return None
        return bar, self._start, self._before, self._place

    @override
    def restore_state(self, state: Any) -> None:
        bar, start, before, place = state
        if bar is not None:
            super().restore_state(bar)
        # the page keeps where the user scrolled for the same order alone
        if place == self._order_asked:
            self._start, self._before = start, before
            self._keep_rows_in_window()

    @property
    def _order_asked(self) -> int:
        """Get the number of the source, sort, search and filters shown: new data keeps it."""
        return self._view._asked_version  # noqa: SLF001 (the view's count, for its renderers)

    def _keep_rows_in_window(self) -> None:
        """Draw the last window when the new data has fewer rows than those scrolled to."""
        last_start = max(self._view.row_count - SOURCE_TABLE_WINDOW_ROWS, 0)
        if self._start > last_start:
            self._start, self._before = last_start, None

    def _mark_rows(self, _view: SourceTableViewLike, _rendered_object: str, _value: Any) -> None:
        self._mark_parts("rows")

    def _reorder(self, _view: SourceTableViewLike, _rendered_object: str, _value: Any) -> None:
        """Show the rows from the first for a new source or settings; new data, where it was.

        New data comes without the user, e.g. each second while a study runs: only the rows
        come back, so that the frame stays, and a scroll under way goes on.
        """
        if self._place != self._order_asked:
            self._start, self._before, self._place = 0, None, self._order_asked
            self._mark_parts("frame", "count")
        else:
            self._keep_rows_in_window()
            self._mark_parts("rows", "count")

    _parts_inside = MappingProxyType({**_BAR_PARTS_INSIDE, "frame": ("rows",)})

    @override
    def _own_parts(self) -> dict[str, Callable[..., Markup]]:
        return {"frame": self._frame_html, "rows": self._rows_html, "copied": self._copied_html}

    @override
    def _whole_html(self, *, oob: bool) -> Markup:
        return Html(
            '<div {root_attributes} class="flex flex-col gap-2">{bar_html}'
            "{export_html}{frame_html}{copied_html}</div>"
        ).format(
            root_attributes=self._root_attributes(oob=oob),
            bar_html=self._bar_html(),
            export_html=self._export_html(),
            frame_html=self._frame_html(),
            copied_html=self._copied_html(),
        )

    def _export_html(self) -> Markup:
        """Render the link downloading the rows shown as CSV; nothing without a file name."""
        if self._view.export_filename is None:
            return Markup()
        return Html(
            # a plain link: htmx can't start a download
            '<a class="btn btn-ghost btn-xs self-end" href="{url}" download>{export}</a>'
        ).format(
            url=self._resource_url(f"/_composeui/widget/{self.widget_id}/csv"),
            export=self._view.texts.get("export", ""),
        )

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        # a scroll only reads: a disabled table still shows the rows scrolled to
        if not self.is_enabled and event != "scroll":
            super().dispatch(event, form)
        handlers: dict[str, Callable[[Mapping[str, str]], None]] = {
            "search": self._search,
            "open_editor": self._open_editor,
            "close_editor": self._close_editor,
            "add_filter": self._add_filter,
            "remove_filter": self._remove_filter,
            "clear_filters": self._clear_filters,
            "sort": self._sort,
            "select": self._select,
            "activate_row": self._activate,
            "scroll": self._scroll,
            "copy": self._copy,
        }
        if event not in handlers:
            super().dispatch(event, form)
        handlers[event](form)

    def _sort(self, form: Mapping[str, str]) -> None:
        column = form.get("column", "")
        if column not in self._view.column_names:
            super().dispatch("sort", form)
        self._focused_header = column
        self._view.sort_by(column)

    def _select(self, form: Mapping[str, str]) -> None:
        position = self._clicked_position(form)
        if position is None:
            # a row a stale page still shows: swap the rows back as they now are
            self._mark_parts("rows")
            if self._view.selection_mode is SelectionMode.SINGLE and self._view.selected_ids:
                # the user left the row selected before: what they click next isn't for it
                self._view.selected_ids = []
                self._view.selection_changed.emit([])
            return
        self._focused_row = position
        with self.giving_back():
            if _is_extended(form):
                self._view.extend_to(position)
            else:
                self._view.select_at(position)

    def _clicked_position(self, form: Mapping[str, str]) -> int | None:
        """Get where the row that the user clicked is now; None if it isn't shown any more.

        The page can show an older order, such as before a sort whose answer is on its way: the
        row is the one that this order had at the position posted.
        """
        position = form.get("position", "")
        if not is_index(position):
            return None
        clicked = int(position)
        version = form.get("version", str(self._version))
        if version == str(self._version):
            return clicked if clicked < self._view.row_count else None
        if self._drawn_scope is not self._view._row_ids_scope:  # noqa: SLF001 (as `_version`)
            return None  # the same ids name other rows now
        for (drawn_version, start), ids in self._drawn.items():
            if drawn_version == version and start <= clicked < start + len(ids):
                return self._view._position_of(ids[clicked - start])  # noqa: SLF001 (as `_version`)
        return None

    def _keep_drawn(self, start: int, ids: list[Any]) -> None:
        """Keep the ids of a window of rows drawn, which the page shows until its next answer."""
        scope = self._view._row_ids_scope  # noqa: SLF001 (as `_version`)
        if scope is not self._drawn_scope:
            self._drawn.clear()
            self._drawn_scope = scope
        window = str(self._version), start
        self._drawn[window] = compact_ids(ids)
        self._drawn.move_to_end(window)
        if len(self._drawn) > _DRAWN_WINDOWS:
            self._drawn.popitem(last=False)

    def _activate(self, form: Mapping[str, str]) -> None:
        if form.get("version") != str(self._version):
            # the click or Enter before it selected the row, and that selection's callbacks
            # gave the rows a new order: the position posted is another row's now
            self._view.activate_selected()
            return
        position = form.get("row", "")
        if not is_index(position) or int(position) >= self._view.row_count:
            self._mark_parts("rows")  # a row a stale page still shows
            return
        # the click or Enter before it has selected the row
        self._view.activate_at(int(position))

    def _scroll(self, form: Mapping[str, str]) -> None:
        """Draw the window around the first row shown, a fifth of it above.

        The page posts the row under the headers (`start`) and how far down the frame it
        is (`offset`, in rows' heights). The filler above the window gets the height that
        keeps that row there, the frame's scroll position kept. From a frame of an older sort,
        search, filter or source (`asked`), it gets the new one back. The rows come back too
        when the page draws others (`drawn`): their answer may have failed, or another tab scrolled.
        """
        if form.get("asked", str(self._order_asked)) != str(self._order_asked):
            self._mark_parts("frame", "count")
            return
        shown = form.get("start", "")
        if not is_index(shown):
            return
        last_start = max(self._view.row_count - SOURCE_TABLE_WINDOW_ROWS, 0)
        start = min(max(int(shown) - SOURCE_TABLE_WINDOW_ROWS // 5, 0), last_start)
        try:
            offset = float(form.get("offset", ""))
        except ValueError:
            offset = math.nan
        before = offset - (int(shown) - start) if math.isfinite(offset) else None
        is_drawn = form.get("drawn", str(start)) == str(start)
        if (start, before) != (self._start, self._before) or not is_drawn:
            self._start, self._before = start, before
            self._mark_parts("rows")

    def csv_file(self) -> tuple[str, Iterator[str]] | None:
        """Get the download's name, and the rows shown as CSV, in pieces; None: no export."""
        filename = self._view.export_filename
        if filename is None:
            return None
        return filename, self._view.csv_chunks()

    def copied_chunks(self) -> Iterator[str]:
        """Get the text of the selected rows, in pieces."""
        return self._view._selection_chunks()  # noqa: SLF001 (its renderer)

    def _copy(self, _form: Mapping[str, str]) -> None:
        # a few rows in the answer itself; the page asks for more in pieces, which the server
        # doesn't hold together
        self._is_copied_apart = len(self._view.selected_ids) > SOURCE_TABLE_WINDOW_ROWS
        self._copied = "" if self._is_copied_apart else self._view.selection_text()
        self._mark_parts("copied")

    @override
    def show_again(self, parts: Mapping[str, Any] = _WHOLE) -> None:
        super().show_again(parts)
        if "copied" in parts.get("_dirty_parts", ()):  # the page still waits for the text
            self._copy({})

    def _copied_html(self, *, oob: bool = False) -> Markup:
        """Render the hidden element posting a copy, holding the text copied once answered.

        For many rows, it holds the address of the text instead (`data-copy-from`).

        An answer (`data-copy-answer`, its text empty without a row selected) is sent
        once, out of band or in the whole table: the page waits for no other.
        """
        copied, self._copied = self._copied, None
        answer = Markup() if copied is None else Markup(" data-copy-answer")
        if copied is not None and self._is_copied_apart:
            address = self._resource_url(f"/_composeui/widget/{self.widget_id}/selection")
            answer += Html(' data-copy-from="{}"').format(address)
        return Html(
            '<pre id="{widget_id}-copied" hidden data-copied{answer}'
            ' hx-post="/_composeui/widget/{widget_id}"'
            """ hx-trigger="copy-rows" hx-vals='{{"event": "copy"}}' hx-swap="none"{oob}>"""
            "{copied}</pre>"
        ).format(
            widget_id=self.widget_id,
            answer=answer,
            oob=Markup(' hx-swap-oob="true"') if oob else Markup(),
            copied="" if copied is None else copied,
        )

    def _scale(self) -> float:
        """Get the rows each row's height of the scroll bar stands for: 1 up to the cap."""
        return max(self._view.row_count / SOURCE_TABLE_SCROLLED_ROWS, 1.0)

    def _header_html(self, index: int, name: str, header: str, *, is_focused: bool) -> Markup:
        """Render a column's header: a button sorting by the column, its order after it."""
        view = self._view
        order = view.sort_descending if view.sort_column == name else None
        arrow = {None: "", False: " ▲", True: " ▼"}[order]
        return Html(
            '<th scope="col" aria-sort="{aria_sort}" class="p-0">'
            '<button type="button" id="{widget_id}-sort-{index}"'
            ' class="btn btn-ghost btn-sm w-full justify-start'
            ' font-semibold"{post}{disabled}{autofocus}>'
            '{header}<span aria-hidden="true">{arrow}</span></button></th>'
        ).format(
            widget_id=self.widget_id,
            index=index,
            aria_sort=_ARIA_SORT[order],
            post=self._post({"event": "sort", "column": name}),
            disabled="" if self.is_enabled else " disabled",
            autofocus=" autofocus" if is_focused else "",
            header=header,
            arrow=arrow,
        )

    def _row_html(
        self, position: int, row_id: Any, cells: list[str], *, is_focused: bool
    ) -> Markup:
        """Render a row: its position, then its cells; a click or Enter selects it."""
        is_selected = self._view._is_selected_at(position)  # noqa: SLF001 (its renderer)
        if self._view.selection_mode is SelectionMode.MULTIPLE:
            selected: Markup = Html(' aria-selected="{}"').format(
                "true" if is_selected else "false"
            )
        else:
            selected = Markup(' aria-current="true"') if is_selected else Markup()
        content = Html('<th scope="row" class="{number_class}">{position}</th>{cells}').format(
            number_class="tabular-nums whitespace-nowrap"
            if self._view.shows_row_numbers
            else "sr-only select-none",  # nor in the text that the user selects and copies
            position=f"{position + 1:,}",
            cells=Markup("").join(
                self._source_cell_html(cell, color)
                for cell, color in itertools.zip_longest(cells, self._view.cell_colors(row_id))
                if cell is not None
            ),
        )
        if not self.is_enabled:
            return Html('<tr class="h-9" aria-rowindex="{}"{} data-window-row>{}</tr>').format(
                position + 2, selected, content
            )
        return Html(
            # its id: htmx gives the focus back to the row at this position, new data shown
            '<tr id="{widget_id}-row-{position}" class="h-9 cursor-pointer" tabindex="0"'
            ' aria-rowindex="{index}"{selected}{autofocus} data-window-row'
            ' hx-post="/_composeui/widget/{widget_id}"'
            """ hx-trigger="activate" hx-vals='{vals}'"""
            ' hx-swap="none"'
            # a double click, Enter, or a click then activates it (see `tables.js`)
            ' data-activate="{position}"{on_click}>{content}</tr>'
        ).format(
            position=position,
            on_click=_on_click(self._view.activates_on_click),
            index=position + 2,
            selected=selected,
            autofocus=" autofocus" if is_focused else "",
            widget_id=self.widget_id,
            vals=json.dumps({"event": "select", "position": str(position)}),
            content=content,
        )

    @staticmethod
    def _source_cell_html(cell: str, color: str | None) -> Markup:
        """Render a cell: on its column's color, if any, its text black or white on it."""
        if color is None:
            return Html('<td class="{}">{}</td>').format(_TEXT_CELL, cell)
        return Html('<td class="{}" style="background-color: {}; color: {}">{}</td>').format(
            _TEXT_CELL, color, text_color(color), cell
        )

    def _frame_html(self, *, oob: bool = False) -> Markup:
        """Render the scrolled frame: the headers, then the window of rows between fillers.

        Its hidden field takes the first row shown, which `tables.js` posts on a scroll.
        """
        view = self._view
        focused, self._focused_header = self._focused_header, None
        head = Markup("").join(
            self._header_html(index, name, header, is_focused=name == focused)
            for index, (name, header) in enumerate(zip(view.column_names, view.headers))
        )
        return Html(
            '<div id="{widget_id}-frame" class="max-h-[36rem] overflow-y-auto rounded-box'
            # rows swapped, one with the focus, would else move the scroll position: to the end
            ' border border-base-300" style="overflow-anchor: none{capped}" tabindex="0"'
            ' data-virtual-scroll="{place}" data-enlarge-body{oob}>'
            '<input type="hidden" name="offset" id="{widget_id}-offset" data-scroll-offset>'
            '<input type="hidden" name="drawn" id="{widget_id}-drawn" data-scroll-drawn>'
            '<input type="hidden" name="start" data-scroll-start'
            ' hx-post="/_composeui/widget/{widget_id}" hx-trigger="scroll-window"'
            ' hx-include="#{widget_id}-offset, #{widget_id}-drawn"'
            """ hx-vals='{{"event": "scroll", "asked": "{place}"}}' hx-swap="none">"""
            '<table class="table table-zebra table-sm" aria-rowcount="{row_count}">'
            '<thead class="sticky top-0 z-10 bg-base-100"><tr aria-rowindex="1"><td{number}></td>'
            "{head}</tr></thead>{rows_html}</table></div>"
        ).format(
            widget_id=self.widget_id,
            oob=Markup(' hx-swap-oob="true"') if oob else Markup(),
            capped=Markup()
            if view.max_height is None
            else _CAP_JOIN + max_height_style(view.max_height),
            place=self._order_asked,
            row_count=view.row_count + 1,
            number=Markup() if view.shows_row_numbers else Markup(' class="sr-only"'),
            head=head,
            rows_html=self._rows_html(),
        )

    def _rows_html(self, *, oob: bool = False) -> Markup:
        """Render the `<tbody>`: the window of rows, between the fillers standing for the rest.

        A filler is as tall as its rows, `_scale` of them to a row's height.
        """
        view = self._view
        start = min(self._start, max(view.row_count - 1, 0))
        rows = view.rows(start, start + SOURCE_TABLE_WINDOW_ROWS)
        self._keep_drawn(start, [row_id for row_id, _ in rows])
        # at least 1, the least that HTML takes: a table without a source has no column
        width = max(len(view.headers) + (1 if view.shows_row_numbers else 0), 1)
        if len(rows) == 0:
            empty = view.filter_texts.get("no_match", "") if view.count_text else ""
            body = Html('<tr><td colspan="{}" class="text-center opacity-70">{}</td></tr>').format(
                width, empty or view.texts.get("empty", "")
            )
        else:
            focused_row, self._focused_row = self._focused_row, None
            before, after = self._fillers(start, len(rows))
            body = Html("{before}{rows}{after}").format(
                before=self._filler_html(before, width),
                rows=Markup("").join(
                    self._row_html(
                        start + offset, row_id, cells, is_focused=start + offset == focused_row
                    )
                    for offset, (row_id, cells) in enumerate(rows)
                ),
                after=self._filler_html(after, width),
            )
        return self._table_part(
            Html(
                '<tbody id="{}-rows" data-version="{}" data-asked="{}" data-row-count="{}"{}>'
                "{}</tbody>"
            ).format(
                self.widget_id,
                self._version,
                self._order_asked,
                view.row_count,
                Markup(' hx-swap-oob="true"') if oob else Markup(),
                body,
            ),
            oob=oob,
        )

    def _fillers(self, start: int, drawn: int) -> tuple[float, float]:
        """Get the heights, in rows' heights, of the fillers above and under the window.

        Together they stand for the rows not drawn, scaled: the frame keeps its height. The
        one above is where the page scrolled to (`_before`), else its rows scaled, and none
        from the first row.
        """
        hidden = (self._view.row_count - drawn) / self._scale()
        before = start / self._scale() if self._before is None else self._before
        before = 0.0 if start == 0 else min(max(before, 0.0), hidden)
        if start + drawn >= self._view.row_count:
            before = hidden  # down to the last row: no filler under it
        return before, hidden - before

    @staticmethod
    def _filler_html(height: float, width: int) -> Markup:
        """Render a row standing for rows not drawn, `height` rows' heights tall."""
        if height <= 0:
            return Markup()
        return Html(
            '<tr aria-hidden="true" style="height: calc(2.25rem * {})"><td colspan="{}"></td></tr>'
        ).format(f"{height:.3f}", width)
