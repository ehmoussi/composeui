"""Sorting and filtering a table's rows, in core: the rows shown, whatever the backend."""

from __future__ import annotations

import datetime
import json
import operator
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Optional, cast

import attrs
import pytest
from hypothesis import given
from hypothesis import strategies as st

from composeui.core._views.tables import parse_filter
from composeui.core.application import Application
from composeui.core.view import (
    CellStyle,
    Column,
    FilterError,
    FilterProblem,
    RecordTableView,
    SelectionMode,
    T,
    TableView,
)
from tests.tables import Room, SortedRoomsMainView

if TYPE_CHECKING:
    from pathlib import Path

#: the rooms' columns, by their fields
NAME, TEMPERATURE, OCCUPANTS, HEATED = range(4)


@pytest.fixture
def main_view() -> SortedRoomsMainView:
    return Application(build_main_view=SortedRoomsMainView).main_view


def _names(main_view: SortedRoomsMainView) -> list[str]:
    return [main_view.rooms.records[row].name for row in main_view.rooms.shown_rows]


def test_a_header_s_clicks_sort_ascending_descending_then_as_the_app_gave() -> None:
    table = SortedRoomsMainView().rooms

    table.sort_by(OCCUPANTS)
    # as numbers, 9 before 10, and the empty cell last
    assert [table.rows[row][OCCUPANTS] for row in table.shown_rows] == ["2", "9", "10", ""]
    table.sort_by(OCCUPANTS)
    assert [table.rows[row][OCCUPANTS] for row in table.shown_rows] == ["10", "9", "2", ""]
    table.sort_by(OCCUPANTS)
    assert (table.sort_column, table.shown_rows) == (None, [0, 1, 2, 3])

    # text ignoring case; another column starts ascending
    table.sort_by(OCCUPANTS)
    table.sort_by(NAME)
    assert (table.sort_column, table.sort_descending) == (NAME, False)
    assert [table.rows[row][NAME] for row in table.shown_rows] == [
        "Attic",
        "Bedroom",
        "Hall",
        "kitchen",
    ]


def test_a_table_of_text_sorts_stably_by_text() -> None:
    table = TableView(headers=["Count", "Place"], sortable_columns=[0])
    table.rows = [["10", "Lake"], ["9", "Harbour"], ["10", "Pond"], ["", "Field"]]

    table.sort_column = 0
    # text: "10" before "9"; equal cells in the app's order; the empty cell last
    assert table.shown_rows == [0, 2, 1, 3]
    table.sort_descending = True
    assert table.shown_rows == [1, 0, 2, 3]


@given(
    st.lists(st.sampled_from(["", "a", "A", "b", "B", "ab", "Ab", "ß", "ss", "10", "9"])),
    st.booleans(),
)
def test_any_text_column_sorts_ignoring_case_stably_its_empty_cells_last(
    cells: list[str],
    descending: bool,
) -> None:
    table = TableView(headers=["Text", "Row"], sortable_columns=[0])
    table.rows = [[cell, str(row)] for row, cell in enumerate(cells)]
    table.sort_column = 0
    table.sort_descending = descending

    shown = table.shown_rows
    assert sorted(shown) == list(range(len(cells)))
    filled = [row for row in shown if cells[row] != ""]
    assert shown[len(filled) :] == [row for row, cell in enumerate(cells) if cell == ""]
    for before, after in zip(filled, filled[1:]):
        first, second = cells[before].casefold(), cells[after].casefold()
        in_order = second < first if descending else first < second
        assert in_order or (first == second and before < after)  # equal cells as given


@pytest.mark.parametrize(
    ("text", "field_type", "value", "matches"),
    [
        (">20", float, 20.5, True),
        (">20", float, 20.0, False),
        (">=20", float, 20.0, True),
        ("<20", int, 20, False),
        ("<= 20", int, 20, True),
        ("!=20", Optional[int], 21, True),
        ("!=20", Optional[int], None, False),
        ("18..24", float, 24.0, True),
        ("18..24", float, 17.9, False),
        ("20", Decimal, Decimal("20.0"), True),
        ("=", Optional[int], None, True),
        ("=", Optional[int], 0, False),
        ("true", bool, True, True),
        ("FALSE", bool, True, False),
        (">=2024-01-31", datetime.date, datetime.date(2024, 2, 1), True),
        (
            "2024-01-31 08:00+00:00",
            datetime.datetime,
            datetime.datetime(2024, 1, 31, 8, tzinfo=datetime.timezone.utc),
            True,
        ),
    ],
)
def test_a_filter_compares_a_number_a_date_or_a_boolean_by_value(
    text: str, field_type: Any, value: Any, *, matches: bool
) -> None:
    cell = "" if value is None else str(value)
    assert parse_filter(text, field_type).matches(value, cell) is matches


_COMPARE_TEXTS = {
    ">": operator.gt,
    ">=": operator.ge,
    "<": operator.lt,
    "<=": operator.le,
    "!=": operator.ne,
    "": operator.eq,
}


@given(st.sampled_from(sorted(_COMPARE_TEXTS)), st.integers(), st.integers())
def test_a_number_filter_compares_any_number_as_python_does(
    comparison: str, bound: int, value: int
) -> None:
    number_filter = parse_filter(f"{comparison}{bound}", int)
    assert number_filter.matches(value, str(value)) is _COMPARE_TEXTS[comparison](value, bound)


@given(st.integers(), st.integers(), st.integers())
def test_a_number_range_keeps_any_number_between_its_ends_or_is_refused_reversed(
    lower: int, upper: int, value: int
) -> None:
    text = f"{lower}..{upper}"
    if lower > upper:
        with pytest.raises(FilterError) as error:
            parse_filter(text, int)
        assert error.value.problem is FilterProblem.REVERSED_RANGE
    else:
        assert parse_filter(text, int).matches(value, str(value)) is (lower <= value <= upper)


_WORDS = st.text(st.characters(categories=["Lu", "Ll"]), min_size=1, max_size=4)


@given(_WORDS, st.text(max_size=8))
def test_a_word_filters_the_cells_containing_it_and_its_negation_the_others(
    word: str, cell: str
) -> None:
    contains = word.casefold() in cell.casefold()
    assert parse_filter(word, str).matches(cell, cell) is contains
    assert parse_filter(f"!{word}", str).matches(cell, cell) is not contains


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        ("CHEN", ["Kitchen"]),
        ("*chen*", ["Kitchen"]),
        ("=kitchen", ["Kitchen"]),
        ("=kit", []),
        ("!=kitchen", ["Hall", "Bedroom", ""]),
        ("!room", ["Kitchen", "Hall", ""]),
        ("b*", ["Bedroom"]),
        ("*L", ["Hall"]),
        ("/^(hall|kitchen)$/", ["Kitchen", "Hall"]),
        ("/o{2}/", ["Bedroom"]),
        # "<" and ">" are text in a text column
        (">2", []),
        ("=", [""]),
    ],
)
def test_a_text_filter_keeps_the_cells_as_its_syntax_says_ignoring_case(
    text: str, kept: list[str]
) -> None:
    text_filter = parse_filter(text, str)
    cells = ["Kitchen", "Hall", "Bedroom", ""]
    assert [cell for cell in cells if text_filter.matches(cell, cell)] == kept


@pytest.mark.parametrize(
    ("text", "field_type", "problem"),
    [
        ("  ", str, FilterProblem.EMPTY),
        (">warm", float, FilterProblem.NOT_A_NUMBER),
        ("18..", float, FilterProblem.NOT_A_NUMBER),
        ("24..18", float, FilterProblem.REVERSED_RANGE),
        ("2024-13-01", datetime.date, FilterProblem.NOT_A_DATE),
        ("yes", bool, FilterProblem.NOT_A_BOOLEAN),
        ("/(kitchen/", str, FilterProblem.NOT_A_PATTERN),
    ],
)
def test_a_filter_that_doesn_t_parse_says_why(
    text: str, field_type: Any, problem: FilterProblem
) -> None:
    with pytest.raises(FilterError) as error:
        parse_filter(text, field_type)
    assert error.value.problem is problem


def test_the_search_and_the_filters_combine(main_view: SortedRoomsMainView) -> None:
    table = main_view.rooms

    table.search = "ROOM"
    assert _names(main_view) == ["Bedroom"]
    table.search = ""
    table.filters = {TEMPERATURE: ">=20", HEATED: "true"}
    assert _names(main_view) == ["kitchen", "Bedroom"]
    table.filters = {TEMPERATURE: "18..20.5"}
    assert _names(main_view) == ["Hall", "kitchen"]
    table.filters = {OCCUPANTS: "="}
    assert _names(main_view) == ["Hall"]


def test_a_filter_the_table_can_t_take_is_refused_saying_why(
    main_view: SortedRoomsMainView,
) -> None:
    table = main_view.rooms
    with pytest.raises(FilterError):
        table.filters = {TEMPERATURE: ">warm"}
    assert table.filter_error(TEMPERATURE, ">warm") == '"warm" isn\'t a number'
    assert table.filter_error(TEMPERATURE, ">20") is None

    # translated, as the rest of the bar
    main_view.set_language("fr")
    assert table.filter_error(TEMPERATURE, ">warm") == "« warm » n'est pas un nombre"
    assert table.filter_texts["add_filter"] == "+ Filtre"

    with pytest.raises(ValueError, match="filterable"):
        main_view.notes.filters = {0: "Calm"}
    with pytest.raises(ValueError, match="sortable"):
        main_view.notes.sort_column = 0
    # a column refused leaves the order as it was
    main_view.rooms.sort_by(NAME)
    main_view.rooms.sort_by(NAME)
    with pytest.raises(ValueError, match="sortable"):
        main_view.rooms.sort_by(9)
    assert (main_view.rooms.sort_column, main_view.rooms.sort_descending) == (NAME, True)


def test_hiding_a_selected_row_deselects_it_the_indexes_staying_those_of_the_rows(
    main_view: SortedRoomsMainView,
) -> None:
    table = main_view.rooms
    table.selection_mode = SelectionMode.MULTIPLE
    emitted: list[list[int]] = []
    table.selection_changed.connect(emitted.append)
    table.sort_by(NAME)
    table.selected_rows = [0, 1]  # the hall and the kitchen, wherever they show

    table.filters = {HEATED: "true"}
    assert table.selected_records == [Room("kitchen", 20.5, 10, is_heated=True)]
    assert emitted == [[1]]
    # a sort hides nothing
    table.sort_by(NAME)
    assert emitted == [[1]]


def test_new_records_keep_the_sort_and_the_filters(main_view: SortedRoomsMainView) -> None:
    table = main_view.rooms
    table.sort_by(TEMPERATURE)
    table.filters = {TEMPERATURE: "<21"}
    table.selected_rows = [1]  # the kitchen

    # the hall colder, first now; the attic too warm, hidden; the kitchen still selected
    table.records = [
        Room("Hall", 5),
        Room("kitchen", 20.5, 10, is_heated=True),
        Room("Attic", 22, 2),
        Room("Bedroom", 21, 9, is_heated=True),
    ]
    assert _names(main_view) == ["Hall", "kitchen"]
    assert table.selected_rows == [1]


def test_a_study_reopens_sorted_and_filtered_dropping_what_its_columns_no_longer_take(
    main_view: SortedRoomsMainView, tmp_path: Path
) -> None:
    table = main_view.rooms
    table.sort_by(OCCUPANTS)
    table.sort_by(OCCUPANTS)
    table.search = "e"
    table.filters = {TEMPERATURE: ">18"}
    path = tmp_path / "rooms.sorted"
    main_view.save_state(path)

    other = Application(build_main_view=SortedRoomsMainView).main_view
    other.load_state(path)
    assert (other.rooms.sort_column, other.rooms.sort_descending) == (OCCUPANTS, True)
    assert (other.rooms.search, other.rooms.filters) == ("e", {TEMPERATURE: ">18"})
    assert _names(other) == ["kitchen", "Bedroom"]

    # a filter its column no longer parses, and a column gone, are dropped, not refused
    data = json.loads(path.read_text())["views"]
    data["rooms"]["filters"] = {str(TEMPERATURE): ">warm", "9": "x", str(NAME): "en"}
    data["rooms"]["sort_column"] = 9
    other.load_state_data(data)
    assert (other.rooms.sort_column, other.rooms.filters) == (None, {NAME: "en"})


def test_turning_off_regular_expressions_refuses_them_and_keeps_the_other_filters(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, main_view: SortedRoomsMainView
) -> None:
    table = main_view.rooms
    table.filters = {NAME: "/^k/"}
    path = tmp_path / "rooms.sorted"
    main_view.save_state(path)
    assert _names(main_view) == ["kitchen"]

    monkeypatch.setenv("COMPOSEUI_FILTER_PATTERNS", "off")
    # a saved filter no longer loads
    other = Application(build_main_view=SortedRoomsMainView).main_view
    other.load_state(path)
    assert other.rooms.filters == {}
    # the app's own setting is refused, as any filter that doesn't parse
    with pytest.raises(FilterError) as error:
        other.rooms.filters = {NAME: "/^k/"}
    assert error.value.problem is FilterProblem.PATTERNS_OFF
    assert not other.rooms.filter_takes_pattern(NAME)
    assert other.rooms.filter_error(NAME, "/^k/") == "This app doesn't accept regular expressions"
    other.rooms.filters = {NAME: "kit*"}
    assert _names(other) == ["kitchen"]


@pytest.mark.parametrize(
    ("setting", "is_refused"),
    [
        ("off", True),
        ("OFF", True),
        (" off ", True),
        ("false", True),
        ("0", True),
        ("no", True),
        ("on", False),
        ("true", False),
        ("1", False),
        ("yes", False),
        ("", False),
    ],
)
def test_the_setting_of_regular_expressions_reads_its_usual_spellings(
    monkeypatch: pytest.MonkeyPatch, setting: str, *, is_refused: bool
) -> None:
    monkeypatch.setenv("COMPOSEUI_FILTER_PATTERNS", setting)
    if is_refused:
        with pytest.raises(FilterError):
            parse_filter("/^k/")
    else:
        parse_filter("/^k/")


def test_a_mistyped_setting_of_regular_expressions_stops_the_app_from_starting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("COMPOSEUI_FILTER_PATTERNS", "offf")
    with pytest.raises(ValueError, match="COMPOSEUI_FILTER_PATTERNS must be off or on, not 'offf'"):
        Application(build_main_view=SortedRoomsMainView)


def test_a_column_no_longer_sortable_or_filterable_drops_its_sort_and_filters() -> None:
    table = SortedRoomsMainView().rooms
    table.sort_by(OCCUPANTS)
    table.filters = {HEATED: "true"}
    table.search = "room"

    table.sortable_columns = [NAME]
    table.filterable_columns = [NAME, TEMPERATURE]
    filtered_search = table.search
    table.filterable_columns = []  # nothing left to search

    assert table.sort_column is None
    assert table.filters == {}
    assert (filtered_search, table.search) == ("room", "")


def test_columns_that_code_removes_take_their_sort_and_filter_with_them() -> None:
    table = SortedRoomsMainView().rooms
    table.filters = {HEATED: "true"}
    table.sort_by(HEATED)
    assert len(table.shown_rows) < len(table.records)

    table.columns = table.columns[:HEATED]

    assert (table.sort_column, table.filters) == (None, {})
    assert table.shown_rows == list(range(len(table.records)))


def test_values_of_another_type_sort_by_their_text_and_match_no_comparison() -> None:
    table = SortedRoomsMainView().rooms
    # e.g. a column whose type changed since its records were made
    table.records = [Room("Hall", 18), Room("Attic", cast("float", "warm")), Room("Bedroom", 9)]

    table.sort_by(TEMPERATURE)
    by_text = [table.records[row].name for row in table.shown_rows]
    table.filters = {TEMPERATURE: ">10"}

    assert by_text == ["Hall", "Bedroom", "Attic"]  # "18" < "9" < "warm"
    assert [table.records[row].name for row in table.shown_rows] == ["Hall"]


@attrs.define
class _Inspection:
    room: str
    on: datetime.date


def test_a_date_column_s_filter_is_hinted_with_a_date() -> None:
    table = RecordTableView[_Inspection](
        columns=[Column("room", T("Room")), Column("on", T("On"), filterable=True)]
    )

    assert table.filter_placeholder(1) == ">=2024-01-31"


@attrs.frozen
class _Run:
    elapsed: datetime.timedelta
    pause: Optional[datetime.timedelta] = None


@pytest.mark.parametrize("column", [0, 1])
def test_a_duration_column_s_filter_is_hinted_with_a_duration(column: int) -> None:
    table = RecordTableView[_Run](
        columns=[
            Column("elapsed", T("Elapsed"), filterable=True),
            Column("pause", T("Pause"), filterable=True),
        ]
    )

    assert table.filter_placeholder(column) == ">=1d 2h, 1m..90m"


def test_the_cell_styles_of_columns_gone_are_left_out() -> None:
    table = TableView(headers=["Room"], rows=[["Hall"]])
    table.cell_styles = {
        (0, 0): CellStyle(background="#dc2626"),
        (0, 3): CellStyle(background="#dc2626"),
    }

    assert list(table.shown_cell_styles()) == [(0, 0)]


@attrs.frozen
class _File:
    name: str
    size: int


def _size_text(size: int) -> str:
    return f"{size} B" if size < 1024 else f"{size / 1024:.1f} KiB"


def _files_table() -> RecordTableView[_File]:
    table = RecordTableView[_File](
        columns=[
            Column("name", T("File")),
            Column("size", T("Size"), sortable=True, filterable=True, text=_size_text),
        ]
    )
    table.records = [_File("big", 12_582_912), _File("small", 171), _File("mid", 3482)]
    return table


def _file_names(table: RecordTableView[_File]) -> list[str]:
    return [table.records[row].name for row in table.shown_rows]


def test_a_column_with_text_shows_it_and_sorts_by_the_value() -> None:
    table = _files_table()

    table.sort_column = 1

    # by text, "12288.0 KiB" would come first and "3.4 KiB" last
    assert [row[1] for row in table.rows] == ["12288.0 KiB", "171 B", "3.4 KiB"]
    assert _file_names(table) == ["small", "mid", "big"]


def test_a_column_with_text_filters_by_the_value_and_is_searched_by_its_text() -> None:
    table = _files_table()

    table.filters = {1: ">1000"}
    assert _file_names(table) == ["big", "mid"]
    table.filters = {}
    table.search = "kib"
    assert _file_names(table) == ["big", "mid"]
