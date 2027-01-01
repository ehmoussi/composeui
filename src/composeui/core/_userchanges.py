"""What a renderer does with the user's changes, whatever its toolkit.

Each function or class gives the view a change that its widget reports, then tells the app. A
backend keeps what its toolkit asks for: its widgets, and how it shows a value. Its renderers take
from `core/backend.py` the names that the three backends use, and from here those that Qt and
Textual alone share, such as `TableChanges`.
"""

from __future__ import annotations

import math
from abc import abstractmethod
from typing import TYPE_CHECKING, Any, NamedTuple, TypeVar, cast

from typing_extensions import Protocol

from composeui.core._views.base import take_typed
from composeui.core._views.graphics import MapPoint
from composeui.core._views.inputs import DateRangeInputMixin
from composeui.core._views.tables import as_pattern
from composeui.core.renderer import UNREAD_ERRORS, Renderer, ViewLike

if TYPE_CHECKING:
    import datetime
    from collections.abc import Callable, Mapping, Sequence

    from composeui.core._views.actions import Menu
    from composeui.core._views.base import View
    from composeui.core._views.choices import ChoicesShown, NodeMark, TreePath
    from composeui.core._views.tables import CellStyle, CellWidget, HeaderGroup, SelectionMode
    from composeui.core.signal import Signal, SignalNoArgs

TObject = TypeVar("TObject")


class _ValueLike(Protocol):
    value: Any
    value_changed: Signal[Any]


class _CheckedLike(Protocol):
    is_checked: bool
    toggled: Signal[bool]


class _TreeLike(Protocol):
    selected: TreePath | None
    selection_changed: Signal[TreePath]


class _ExpandableLike(Protocol):
    is_expanded: bool
    toggled: Signal[bool]


class _NodesLike(Protocol):
    expanded: list[TreePath]
    toggled: Signal[TreePath, bool]

    def expanded_with(self, path: TreePath, *, is_expanded: bool) -> list[TreePath]: ...


class _TabsLike(Protocol):
    current_index: int
    current_changed: Signal[int]


class _PanesLike(Protocol):
    sizes: list[int]
    resized: Signal[list[int]]

    def shares_of(self, lengths: Sequence[float]) -> list[int]: ...


class _MapLike(Protocol):
    center: MapPoint | None
    zoom: float | None
    viewport_changed: SignalNoArgs


class _RangeLike(_ValueLike, Protocol):
    minimum: float
    maximum: float
    step: float


def take_value(
    renderer: Renderer[Any, Any], view: _ValueLike, value: object, *, is_typed: bool = False
) -> None:
    """Give `view` the user's `value`, and report it unless the field's converter took it back.

    With `is_typed`, the value is that of a text being typed, which stays if it's refused.
    """
    before = view.value
    with renderer.taking_text() if is_typed else renderer.stop_refresh():
        view.value = value
    if view.value != before:
        view.value_changed.emit(view.value)


def take_fields(renderer: Renderer[Any, Any], view: object, **values: Any) -> bool:
    """Give `view` what the user did to each of these fields, such as where a map is centered.

    The widget shows it already: it shows again what a field's converter changed. Tell whether
    something is left to report, as the converters can take it all back.
    """
    before = {name: getattr(view, name) for name in values}
    with renderer.stop_refresh():
        for name, value in values.items():
            # a converter can change its list in place
            setattr(view, name, list(value) if isinstance(value, list) else value)
    changed = tuple(name for name, value in values.items() if getattr(view, name) != value)
    renderer._show_again(changed)  # noqa: SLF001 (the renderers' own rule)
    return changed == () or any(getattr(view, name) != before[name] for name in values)


def take_viewport(
    renderer: Renderer[Any, Any], view: _MapLike, *, latitude: float, longitude: float, zoom: float
) -> None:
    """Move the map of `view` as the user did, and report it unless its converters took it back."""
    shown = view.center
    if shown is not None:
        # a map computes its middle: a move north also changes the longitude, by a rounding that
        # depends on the machine, which isn't a move of the user's
        latitude = _kept(shown.latitude, latitude)
        longitude = _kept(shown.longitude, longitude)
    center = MapPoint(latitude=latitude, longitude=longitude)
    if take_fields(renderer, view, center=center, zoom=zoom):
        view.viewport_changed.emit()


def _kept(shown: float, moved: float) -> float:
    """Get `shown` while `moved` is the same place but for a rounding, a tenth of a millimeter."""
    return shown if math.isclose(shown, moved, rel_tol=0, abs_tol=1e-9) else moved


def take_checked(renderer: Renderer[Any, Any], view: _CheckedLike, *, is_checked: bool) -> None:
    """Check `view` or not as the user did, and report it unless its converter took it back."""
    with renderer.stop_refresh():
        view.is_checked = is_checked
    if view.is_checked == is_checked:
        view.toggled.emit(is_checked)


def take_node(
    renderer: Renderer[Any, Any], view: _TreeLike, path: TreePath, *, is_shown: bool = True
) -> None:
    """Select the node at `path` as the user did, and report the view's one if it's another.

    `is_shown` tells whether the widget shows it already, as a toolkit's does on a click.
    """
    before = view.selected
    with renderer.stop_refresh() if is_shown else renderer.giving_back():
        view.selected = cast("TreePath | None", path)  # its converter may give none
    if view.selected is not None and view.selected != before:
        view.selection_changed.emit(view.selected)


def take_expanded(
    renderer: Renderer[Any, Any], view: _ExpandableLike, *, is_expanded: bool
) -> None:
    """Expand `view` or not as the user did, and report it unless its converter took it back."""
    with renderer.stop_refresh():
        view.is_expanded = is_expanded
    if view.is_expanded == is_expanded:
        view.toggled.emit(is_expanded)


def take_expanded_node(
    renderer: Renderer[Any, Any],
    view: _NodesLike,
    path: TreePath,
    *,
    is_expanded: bool,
    is_shown: bool = True,
) -> None:
    """Expand the node at `path` or not as the user did, and report it unless it's taken back.

    The field's converter can also expand or collapse others. `is_shown` tells whether the widget
    shows the user's change already, as a toolkit's does.
    """
    nodes = view.expanded_with(path, is_expanded=is_expanded)
    with renderer.stop_refresh() if is_shown else renderer.giving_back():
        view.expanded = list(nodes)  # a converter can change its list in place
    if is_shown and view.expanded != nodes:
        renderer._show_again(("expanded",))  # noqa: SLF001 (the renderers' own rule)
    if (path in view.expanded) == is_expanded:
        view.toggled.emit(path, is_expanded)


def take_tab(renderer: Renderer[Any, Any], view: _TabsLike, index: int) -> None:
    """Show the tab at `index` as the user did, and report the view's one if it's another."""
    before = view.current_index
    with renderer.stop_refresh():
        view.current_index = index
    if view.current_index != before:
        view.current_changed.emit(view.current_index)


def take_lengths(
    renderer: Renderer[Any, Any],
    view: _PanesLike,
    lengths: Sequence[float],
    furthest: Callable[[], Sequence[float]] | None = None,
) -> None:
    """Share `view` as its panes' `lengths` after the user's move, and report the view's sizes.

    `furthest`, for a key's move, gives the lengths with the border as far as it goes that way,
    to look there for sizes that a converter which rounds takes. It can move the widget.
    """
    before = view.sizes
    sizes = view.shares_of(lengths)
    if sizes == before:  # a click, or a move against a pane's minimum
        return
    with renderer.stop_refresh():
        view.sizes = list(sizes)  # a converter can change its list in place
        if furthest is not None and view.sizes != sizes:
            _pass_rounding(view, before, sizes, view.shares_of(furthest()))
    if view.sizes != sizes:  # as the field's converter changed them
        renderer._show_again(("sizes",))  # noqa: SLF001 (the renderers' own rule)
    if view.sizes != before:
        view.resized.emit(list(view.sizes))  # the app's own


#: the most sizes tried for a key: a percent apart, from one end of the panes to the other
_MOST_TRIES = 100


def _pass_rounding(view: _PanesLike, before: list[int], near: list[int], far: list[int]) -> None:
    """Move the border of `view` on from `near`, up to `far`, until its sizes pass `before`.

    A converter that rounds more than a key moves gives back the sizes from before: no key would
    ever move the border. It also takes a key back when the widget doesn't show the last one yet.
    """
    moves = [end - start for start, end in zip(near, far)]
    tries = min(max(map(abs, moves)), _MOST_TRIES)
    if tries == 0:  # against a pane's minimum
        return
    longer, shorter = moves.index(max(moves)), moves.index(min(moves))

    def has_passed() -> bool:
        sizes = view.sizes
        return sizes[longer] * before[shorter] > before[longer] * sizes[shorter]

    for step in range(1, tries + 1):
        if has_passed():
            return
        try:
            view.sizes = [start + round(move * step / tries) for start, move in zip(near, moves)]
        except UNREAD_ERRORS:  # such as a pane rounded to nothing
            break
    if not has_passed():
        view.sizes = list(before)


def take_handles(
    renderer: Renderer[Any, Any], view: _RangeLike, positions: tuple[int, int], rules: Any
) -> None:
    """Give `view` the range at the `positions` of its two handles, by the `rules` of its mixin."""
    value = rules.moved(view.value, positions, view.minimum, view.maximum, view.step)
    # the web posts both positions for each handle: one post can hold the other's
    if value != view.value:
        take_value(renderer, view, value)


def take_number(
    renderer: Renderer[Any, Any], view: object, text: str, parse: Callable[[str], float]
) -> None:
    """Give `view` the number typed: none for an empty text, or one that `parse` can't read."""
    value: float | None = None
    is_number = True
    if text != "":
        try:
            value = parse(text)
        except ValueError:  # such as "-", maybe on the way to "-5"
            is_number = False
    with renderer.taking_text():
        take_typed(view, value, is_unread=not is_number)


def take_end(
    renderer: Renderer[Any, Any],
    view: _ValueLike,
    index: int,
    date: datetime.date | None,
    show_end: Callable[[int, datetime.date | None], None],
) -> None:
    """Give `view` the user's date for the end `index` of its range (0 the start, 1 the end).

    `show_end` shows the other end when it followed this one; not the one typed in, whose text the
    user writes.
    """
    before = view.value
    value = DateRangeInputMixin.with_end(before, index, date)
    other = 1 - index
    has_followed = value[other] != before[other]
    with renderer.taking_text():
        if has_followed:
            take_typed(view, value, part=other)  # it shows a date, whatever was typed there
        else:
            view.value = value
    if has_followed:
        show_end(other, value[other])
    if view.value != before:  # else the field's converter took it back
        view.value_changed.emit(view.value)


class TextChange(NamedTuple):
    """The part of a text to replace to get another, and where the caret goes then."""

    start: int
    end: int
    text: str
    caret: int


def text_change(before: str, after: str, caret: int) -> TextChange:
    """Get the change of `before` to `after`, as the app corrects the text that the user types.

    Only the part that differs, so that the caret, an index of `before`, stays at its place.
    """
    shortest = min(len(before), len(after))
    start = _same_length(shortest, lambda size: before.startswith(after[:size]))
    same_end = _same_length(
        shortest - start, lambda size: before.endswith(after[len(after) - size :])
    )
    end, after_end = len(before) - same_end, len(after) - same_end
    if caret > start:  # else before the change, or where the app adds a text
        caret = caret + after_end - end if caret >= end else min(caret, after_end)
    return TextChange(start, end, after[start:after_end], caret)


def _same_length(longest: int, is_same: Callable[[int], bool]) -> int:
    """Get the largest size up to `longest` that `is_same` accepts, as it does all below it."""
    low, high = 0, longest
    while low < high:  # halves the range: a file's text is long to compare by character
        middle = (low + high + 1) // 2
        if is_same(middle):
            low = middle
        else:
            high = middle - 1
    return low


class ChoicesViewLike(ViewLike, Protocol):
    """What a renderer needs of a choice of several values."""

    selected: list[Any]
    has_search: bool
    search: str
    has_check_all: bool
    check_all_text: str
    search_text: str
    selected_changed: Signal[list[Any]]

    @property
    def shown(self) -> ChoicesShown: ...

    def shown_once(self, name: str, value: Any) -> ChoicesShown: ...

    def select_keys(self, keys: Mapping[str, bool]) -> bool: ...

    def check_all(self, *, is_checked: bool) -> bool: ...


class ChoicesChanges(Renderer[ChoicesViewLike, TObject]):
    """The user's changes of a choice of several values, whose widget Qt or Textual draws."""

    @abstractmethod
    def _show(self, widget: TObject, shown: ChoicesShown) -> None:
        """Show the choices that the search leaves, and which are checked."""

    def _after_user_change(self, *, is_changed: bool) -> None:
        """Show the view as the user left it, and tell if the choice changed."""
        # only the widget's own signals call it
        self._show(cast("TObject", self._rendered_object), self._view.shown)
        if is_changed:
            self._view.selected_changed.emit(list(self._view.selected))  # the app's own

    def _toggle(self, key: str, is_checked: bool) -> None:
        with self.stop_refresh():
            is_changed = self._view.select_keys({key: is_checked})
        self._after_user_change(is_changed=is_changed)

    def _check_all(self, is_checked: bool) -> None:
        # the box's state as the user saw it change, partly checked to checked
        with self.stop_refresh():
            is_changed = self._view.check_all(is_checked=is_checked)
        self._after_user_change(is_changed=is_changed)

    def _search(self, text: str) -> None:
        with self.stop_refresh():
            self._view.search = text
        self._after_user_change(is_changed=False)


class FilterBarLike(Protocol):
    """What `take_filter` needs of a table's filter bar, a widget of Qt or Textual."""

    #: why a column's text can't filter it, or None if it can
    check: Callable[[int, str], str | None]
    #: whether a regular expression filters a column
    takes_pattern: Callable[[int], bool]
    #: the column whose chip takes the focus once shown, its filter just added
    focused_chip: int | None
    #: a signal of the toolkit's or of the core's: a column and its text
    filter_added: Any

    def mark_invalid(self, reason: str | None) -> None: ...

    def close_editor(self) -> None: ...


def take_filter(bar: FilterBarLike, column: int, text: str, *, is_pattern: bool) -> None:
    """Filter `column` by the `text` that the user typed in `bar`, or say why it can't."""
    if is_pattern and bar.takes_pattern(column):
        text = as_pattern(text)
    reason = bar.check(column, text)
    if reason is not None:
        bar.mark_invalid(reason)
        return
    bar.close_editor()
    # its chip takes the focus: Enter opens it again
    bar.focused_chip = column
    bar.filter_added.emit(column, text)
    bar.focused_chip = None


class TableViewLike(ViewLike, Protocol):
    """What a renderer of Qt or Textual needs of a table of records or texts."""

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

    def edit_cell(
        self,
        row: int,
        column: int,
        text: str,
        assign: Callable[[list[list[str]]], None] | None = None,
    ) -> bool: ...
    def mark_text(self, mark: NodeMark) -> str: ...
    def cell_widget(self, row: int, column: int) -> CellWidget | None: ...
    def click_cell(self, row: int, column: int) -> None: ...
    def shown_cell_styles(self) -> dict[tuple[int, int], CellStyle]: ...
    def column_checked(self, column: int) -> bool | None: ...
    def check_all(self, column: int, *, is_checked: bool) -> None: ...
    def sort_by(self, column: int) -> None: ...
    def filter_error(self, column: int, text: str) -> str | None: ...
    def filter_placeholder(self, column: int, *, is_pattern: bool = False) -> str: ...
    def filter_takes_pattern(self, column: int) -> bool: ...
    def filter_chip(self, column: int) -> str: ...


class TableChanges(Renderer[TableViewLike, TObject]):
    """The user's changes of a table of records or texts, whose widget Qt or Textual draws.

    The widget knows the rows by where they show: `shown_rows` gives their indexes in `rows`.
    """

    @abstractmethod
    def _show_checked_columns(self) -> None:
        """Show each check-all box as its column is."""

    def _start_range(self, position: int, adds: bool) -> None:
        row = self._view.shown_rows[position]
        self._view._start_range(row, adds=adds)  # noqa: SLF001 (the view's, for its renderers)

    def _extend_selection(self, position: int) -> None:
        row = self._view.shown_rows[position]
        rows = self._view._extended_rows(row)  # noqa: SLF001 (the view's, for its renderers)
        before = self._view.selected_rows
        with self.giving_back():
            self._view.selected_rows = rows  # shown by the widget too, which has not changed
        if self._view.selected_rows != before:
            self._view.selection_changed.emit(list(self._view.selected_rows))  # the app's own

    def _update_selected_rows(self, positions: list[int]) -> None:
        shown = self._view.shown_rows
        rows = sorted(shown[position] for position in positions)
        before = self._view.selected_rows
        with self.stop_refresh():
            self._view.selected_rows = list(rows)  # a converter can change its list in place
        if self._view.selected_rows != rows:  # as the field's converter changed it
            self._show_again(("selected_rows",))
        if self._view.selected_rows != before:
            self._view.selection_changed.emit(list(self._view.selected_rows))  # the app's own

    def _update_cell(self, position: int, column: int, text: str) -> None:
        self._view.edit_cell(self._view.shown_rows[position], column, text, self._assign_rows)
        self._show_checked_columns()  # a check-all box follows its column

    def _assign_rows(self, rows: list[list[str]]) -> None:
        """Set the user's edit in `rows`, which the widget already shows."""
        with self.stop_refresh():
            self._view.rows = rows

    def _click_cell(self, position: int, column: int) -> None:
        self._view.click_cell(self._view.shown_rows[position], column)

    def _cell_widget(self, position: int, column: int) -> CellWidget | None:
        """Get the widget of the cell at `position` among the rows shown."""
        return self._view.cell_widget(self._view.shown_rows[position], column)

    def _activate_row(self, position: int) -> None:
        self._view.row_activated.emit(self._view.shown_rows[position])

    def _toggle_detail(self, position: int) -> None:
        self._view.toggle_detail(self._view.shown_rows[position])

    def _check_all(self, column: int) -> None:
        if column in self._view.editable_columns:
            self._view.check_all(column, is_checked=self._view.column_checked(column) is not True)

    def _sort_by(self, column: int) -> None:
        if column in self._view.sortable_columns:
            self._view.sort_by(column)

    def _update_search(self, text: str) -> None:
        with self.stop_refresh():
            self._view.search = text

    def _add_filter(self, column: int, text: str) -> None:
        with self.giving_back():
            self._view.filters = {**self._view.filters, column: text}

    def _remove_filter(self, column: int) -> None:
        with self.giving_back():
            self._view.filters = {
                other: text for other, text in self._view.filters.items() if other != column
            }

    def _clear_filters(self) -> None:
        with self.giving_back():
            self._view.filters = {}
