"""A table of typed records: shown, edited, saved and loaded through its records."""

from __future__ import annotations

import datetime
import decimal
import enum
import json
import math
from typing import TYPE_CHECKING, Optional, TypeVar

import attrs
import pytest
from hypothesis import given
from hypothesis import strategies as st
from typing_extensions import override

from composeui.core.application import Application, _add_reference_to_signals
from composeui.core.model import InvalidStateError, RefusedError
from composeui.core.view import (
    CellStyle,
    CellWidget,
    Column,
    MainView,
    Menu,
    PickFileAction,
    RecordTableView,
    T,
    TableView,
    View,
    child,
    define_view,
)
from tests.tables import (
    COLUMNS,
    ORDERS,
    Order,
    OrderMenu,
    OrderMenusMainView,
    OrdersMainView,
    OrdersTableView,
    Part,
    PartsTableView,
    Room,
    RoomsMainView,
)

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def main_view() -> RoomsMainView:
    return Application(build_main_view=RoomsMainView).main_view


def test_records_show_as_cells_under_their_columns(
    main_view: RoomsMainView, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    table = main_view.rooms
    assert table.headers == ["Room", "Temperature", "Occupants", "Heated"]
    assert table.editable_columns == [0, 1, 2, 3]
    assert table.rows == [["Hall", "18", "", "False"], ["Kitchen", "20.5", "2", "True"]]
    table.selected_rows = [1]
    assert table.selected_record == Room("Kitchen", 20.5, 2, is_heated=True)
    assert table.selected_records == [table.selected_record]

    # the headers follow the language, new columns' too
    (tmp_path / "fr.json").write_text(json.dumps({"Room": "Pièce"}), encoding="utf-8")
    monkeypatch.setattr(RoomsMainView, "translations_dir", tmp_path)
    main_view.set_language("fr")
    assert table.headers[:2] == ["Pièce", "Temperature"]
    table.columns = [Column("name", T("Room"))]
    assert table.headers == ["Pièce"]
    assert table.rows == [["Hall"], ["Kitchen"]]
    assert table.editable_columns == []


def test_a_field_s_column_index_styles_its_cells(main_view: RoomsMainView) -> None:
    table = main_view.rooms
    assert table.column_index("occupants") == table.headers.index("Occupants")
    with pytest.raises(ValueError, match="has no column showing 'area'"):
        table.column_index("area")


@pytest.mark.parametrize(
    ("column", "text", "edited", "cells"),
    [
        (1, "21", Room("Kitchen", 21.0, 2, is_heated=True), ["Kitchen", "21.0", "2", "True"]),
        (2, "", Room("Kitchen", 20.5, None, is_heated=True), ["Kitchen", "20.5", "", "True"]),
        (3, "false", Room("Kitchen", 20.5, 2), ["Kitchen", "20.5", "2", "False"]),
    ],
)
def test_an_edit_emits_the_records_then_shows_the_new_one_still_selected(
    main_view: RoomsMainView, column: int, text: str, edited: Room, cells: list[str]
) -> None:
    table = main_view.rooms
    table.selected_rows = [1]
    emitted: list[tuple[Room, Room, list[Room]]] = []
    table.record_edited.connect(lambda old, new: emitted.append((old, new, table.records)))
    applied: list[tuple[int, int, str, list[Room]]] = []
    table.cell_edit_applied.connect(
        lambda row, column, text: applied.append((row, column, text, table.records))
    )
    hall, kitchen = table.records

    assert table.edit_cell(1, column, text)

    # emitted while the table still holds the old record
    assert emitted == [(kitchen, edited, [hall, kitchen])]
    assert table.records == [hall, edited]
    assert table.rows[1] == cells
    assert table.selected_record == edited
    # then once it holds the new one, with the cell's text as the record shows it
    assert applied == [(1, column, cells[column], [hall, edited])]


def test_records_the_app_assigns_answer_an_edit_keeping_its_record_selected(
    main_view: RoomsMainView,
) -> None:
    table = main_view.rooms
    table.selected_rows = [0]

    def sort_by_name(_old: Room, new: Room) -> None:
        table.records = sorted([new, table.records[1]], key=lambda room: room.name)

    table.record_edited.connect(sort_by_name)
    applied: list[int] = []
    table.cell_edit_applied.connect(lambda row, _column, _text: applied.append(row))
    assert not table.edit_cell(0, 0, "Pantry")

    assert [room.name for room in table.records] == ["Kitchen", "Pantry"]
    assert table.selected_record == Room("Pantry", 18)
    assert applied == []  # the app's records, not the user's edit


@pytest.mark.parametrize(("column", "text"), [(1, "warm"), (2, "2.5"), (3, "yes")])
def test_a_cell_that_doesn_t_parse_refuses_the_edit_and_says_why(
    main_view: RoomsMainView, column: int, text: str
) -> None:
    table = main_view.rooms
    records, rows = table.records, table.rows
    emitted: list[Room] = []
    table.record_edited.connect(lambda _old, new: emitted.append(new))
    applied: list[int] = []
    table.cell_edit_applied.connect(lambda row, _column, _text: applied.append(row))

    assert not table.edit_cell(1, column, text)

    assert (table.records, table.rows, emitted, applied) == (records, rows, [], [])
    header = table.headers[column]
    assert main_view.notification.message == f'{header}: "{text}" isn\'t a valid value'
    # in the app's language too
    main_view.set_language("fr")
    assert main_view.notification.message == f"{header} : « {text} » n'est pas une valeur valide"


@attrs.frozen
class _Run:
    elapsed: datetime.timedelta
    pause: Optional[datetime.timedelta] = None


def _run_table() -> RecordTableView[_Run]:
    return RecordTableView[_Run](
        records=[_Run(datetime.timedelta(minutes=2))],
        columns=[Column("elapsed", T("Elapsed"), editable=True)],
    )


def test_a_duration_cell_is_edited_in_the_format_it_shows() -> None:
    table = _run_table()
    assert table.rows == [["2m"]]

    table.emit_cell_edited(0, 0, "1d 2h")

    assert table.records == [_Run(datetime.timedelta(days=1, hours=2))]
    assert table.rows == [["1d 2h"]]


def test_a_duration_cell_refuses_a_length_too_long() -> None:
    table = _run_table()

    table.emit_cell_edited(0, 0, "1e400")

    assert table.rows == [["2m"]]


@define_view
class _RunsMainView(MainView):
    runs: RecordTableView[_Run] = child(
        RecordTableView[_Run], columns=[Column("elapsed", T("Elapsed"))]
    )


_RUNS = [
    _Run(datetime.timedelta(days=1, hours=2), datetime.timedelta(microseconds=-15)),
    _Run(datetime.timedelta(0)),
]


def test_a_study_saves_and_opens_durations(tmp_path: Path) -> None:
    main_view = _RunsMainView()
    main_view.runs.records = _RUNS
    path = tmp_path / "runs.json"
    main_view.save_state(path)

    reopened = _RunsMainView()
    reopened.load_state(path)

    assert reopened.runs.records == _RUNS


def test_a_study_with_a_duration_that_cannot_be_read_is_refused(tmp_path: Path) -> None:
    main_view = _RunsMainView()
    main_view.runs.records = _RUNS
    path = tmp_path / "runs.json"
    main_view.save_state(path)
    path.write_text(path.read_text().replace("1d 2h", "soon"))

    with pytest.raises(InvalidStateError):
        _RunsMainView().load_state(path)


def test_a_refusal_in_record_edited_refuses_the_edit(main_view: RoomsMainView) -> None:
    table = main_view.rooms
    records = table.records

    def refuse(_old: Room, _new: Room) -> None:
        reason = "too cold"
        with table.refusing("Can't edit the room: {error}"):
            raise RefusedError(reason)

    table.record_edited.connect(refuse)
    table.emit_cell_edited(0, 1, "5")

    assert table.records == records
    assert main_view.notification.message == "Can't edit the room: too cold"


class Role(enum.Enum):
    INPUT = "Input"
    OUTPUT = "Output"


@attrs.define
class Variable:
    name: str
    role: Role
    is_kept: bool = False


def test_a_column_s_widgets_edit_its_records_and_check_every_shown_row() -> None:
    table = RecordTableView[Variable](
        columns=[
            Column(
                "is_kept", T("Keep"), editable=True, widget=CellWidget.check_box(check_all=True)
            ),
            Column("name", T("Variable"), filterable=True),
            Column("role", T("Role"), editable=True, widget=CellWidget.combobox()),
        ]
    )
    table.records = [
        Variable("Length", Role.INPUT),
        Variable("Stress", Role.OUTPUT, is_kept=True),
        Variable("Width", Role.INPUT),
    ]
    # a combobox without options offers the enum's
    assert table.cell_widgets[2].options == ("Input", "Output")
    assert table.column_checked(0) is None
    table.emit_cell_edited(0, 2, "Output")
    assert table.records[0].role is Role.OUTPUT

    # checking every shown row edits each record, the selection staying on its row
    edited: list[Variable] = []
    table.record_edited.connect(lambda _old, new: edited.append(new))
    applied: list[tuple[int, int, str]] = []
    table.cell_edit_applied.connect(lambda row, column, text: applied.append((row, column, text)))
    table.filters = {1: "!Width"}
    table.selected_rows = [0]
    table.check_all(0, is_checked=True)
    assert edited == [Variable("Length", Role.OUTPUT, is_kept=True)]
    assert applied == [(0, 0, "True")]
    assert [variable.is_kept for variable in table.records] == [True, True, False]
    assert (table.column_checked(0), table.is_checked(2, 0)) == (True, False)
    assert table.selected_rows == [0]


def test_a_study_without_records_opens_with_those_of_a_new_study(tmp_path: Path) -> None:
    main_view = RoomsMainView()
    main_view.rooms.records = [Room("Attic", 12.5, 1)]
    main_view.rooms.selected_rows = [0]
    first, older = tmp_path / "first.rooms", tmp_path / "older.rooms"
    main_view.save_state(first)
    RoomsMainView().save_state(older)
    data = json.loads(older.read_text())
    del data["views"]["rooms"]["records"]  # saved before the app had the table
    older.write_text(json.dumps(data))

    opened = RoomsMainView()
    opened.load_state(first)
    opened.load_state(older)
    assert (opened.rooms.records, opened.rooms.selected_rows) == (RoomsMainView().rooms.records, [])


def test_a_study_saves_and_loads_the_records_by_their_type(tmp_path: Path) -> None:
    main_view = RoomsMainView()
    main_view.rooms.records = [Room("Attic", 12.5, 1)]
    main_view.rooms.selected_rows = [0]
    main_view.others.records = [Room("Cellar", 9)]
    path = tmp_path / "study.rooms"
    main_view.save_state(path)
    # the records alone: the rows show them
    saved = json.loads(path.read_text())["views"]["rooms"]
    assert saved["records"] == [
        {"name": "Attic", "temperature": 12.5, "occupants": 1, "is_heated": False}
    ]
    assert "rows" not in saved

    loaded = RoomsMainView()
    loaded.load_state(path)
    assert loaded.rooms.records == [Room("Attic", 12.5, 1)]
    assert loaded.rooms.rows == [["Attic", "12.5", "1", "False"]]
    assert loaded.rooms.selected_rows == [0]
    assert loaded.others.records == [Room("Cellar", 9.0)]

    loaded.reset_state()
    assert loaded.rooms.records == RoomsMainView().rooms.records
    assert loaded.others.records == []


class _Level(enum.Enum):
    LOW = 1
    HIGH = 2


class _Size(enum.IntEnum):
    SMALL = 1
    LARGE = 2


class _Shade(str, enum.Enum):
    LIGHT = "light"
    DARK = "dark"


@attrs.frozen
class _Sample:
    """A record with a field of each type a cell parses."""

    name: str
    count: int
    ratio: float
    is_kept: bool
    price: decimal.Decimal
    day: datetime.date
    taken: datetime.datetime
    level: _Level
    size: _Size
    shade: _Shade
    spare: Optional[int]


@define_view
class _SamplesMainView(MainView):
    app_title = "Samples"
    extension = ".samples"

    samples: RecordTableView[_Sample] = child(
        RecordTableView[_Sample],
        columns=[Column(name, name, editable=True) for name in attrs.fields_dict(_Sample)],
    )


_SAMPLE = _Sample(
    name="Pump",
    count=2,
    ratio=0.5,
    is_kept=True,
    price=decimal.Decimal("9.50"),
    day=datetime.date(2026, 11, 3),
    taken=datetime.datetime(2026, 11, 3, 8, tzinfo=datetime.timezone.utc),
    level=_Level.HIGH,
    size=_Size.LARGE,
    shade=_Shade.DARK,
    spare=None,
)


_SAMPLES = st.builds(
    _Sample,
    st.text(),
    st.integers(),
    st.floats(allow_nan=False),
    st.booleans(),
    st.decimals(allow_nan=False, allow_infinity=False),
    st.dates(),
    st.datetimes(timezones=st.none() | st.just(datetime.timezone.utc)),
    st.sampled_from(_Level),
    st.sampled_from(_Size),
    st.sampled_from(_Shade),
    st.none() | st.integers(),
)


def test_a_cell_edited_to_the_text_another_shows_takes_its_value() -> None:
    main_view = Application(build_main_view=_SamplesMainView).main_view
    table = main_view.samples

    @given(_SAMPLES, _SAMPLES)
    def edit(record: _Sample, other: _Sample) -> None:
        table.records = [record, other]
        main_view.clear_notification()
        for column, name in enumerate(attrs.fields_dict(_Sample)):
            table.emit_cell_edited(0, column, table.rows[1][column])
            # the other's value, of the field's type: an enum's member, not its value
            edited, expected = getattr(table.records[0], name), getattr(other, name)
            assert (edited, type(edited)) == (expected, type(expected)), name
            assert main_view.notification.message == "", name

    edit()


# a decimal that isn't a number; an enum's name, which no cell shows: its value does
@pytest.mark.parametrize(("field", "text"), [("price", "cheap"), ("level", "HIGH")])
def test_a_decimal_or_an_enum_cell_that_doesn_t_parse_refuses_the_edit(
    field: str, text: str
) -> None:
    main_view = Application(build_main_view=_SamplesMainView).main_view
    table = main_view.samples
    column = list(attrs.fields_dict(_Sample)).index(field)
    table.records = [_SAMPLE]

    table.emit_cell_edited(0, column, text)

    assert table.records == [_SAMPLE]
    assert main_view.notification.message == f'{field}: "{text}" isn\'t a valid value'


@attrs.frozen
class _Rated:
    name: str
    score: int = attrs.field(validator=attrs.validators.le(5))


@define_view
class _RatedMainView(MainView):
    rated: RecordTableView[_Rated] = child(
        RecordTableView[_Rated],
        columns=[Column("name", "Name"), Column("score", "Score", editable=True)],
        records=[_Rated("Inlet", 3)],
    )


def test_a_value_that_the_record_s_validator_refuses_refuses_the_edit() -> None:
    main_view = Application(build_main_view=_RatedMainView).main_view

    assert not main_view.rated.edit_cell(0, 1, "9")

    assert main_view.rated.records == [_Rated("Inlet", 3)]
    assert main_view.notification.message == 'Score: "9" isn\'t a valid value'


def test_a_study_saves_decimals_as_they_are_and_enums_of_numbers(tmp_path: Path) -> None:
    main_view = _SamplesMainView()
    main_view.samples.records = [_SAMPLE]
    path = tmp_path / "study.samples"
    main_view.save_state(path)
    saved = json.loads(path.read_text())["views"]["samples"]["records"][0]
    assert (saved["price"], saved["level"], saved["size"]) == ("9.50", 2, 2)  # exact

    opened = _SamplesMainView()
    opened.load_state(path)
    assert opened.samples.records == [_SAMPLE]


def test_a_study_keeps_a_record_s_float_that_is_not_a_number(tmp_path: Path) -> None:
    main_view = _SamplesMainView()
    main_view.samples.records = [attrs.evolve(_SAMPLE, ratio=math.nan)]
    path = tmp_path / "study.samples"
    main_view.save_state(path)

    opened = _SamplesMainView()
    opened.load_state(path)
    assert math.isnan(opened.samples.records[0].ratio)


def test_a_study_with_records_that_don_t_fit_is_refused() -> None:
    main_view = RoomsMainView()
    data = main_view.state_data()
    data["rooms"]["records"] = [{"name": "Attic", "temperature": "warm"}]
    with pytest.raises(InvalidStateError):
        main_view.load_state_data(data)
    assert main_view.rooms.records == RoomsMainView().rooms.records


def test_a_table_not_knowing_its_records_type_says_how_to_build_it() -> None:
    with pytest.raises(TypeError, match=r"RecordTableView\[Room\]"):
        _ = RecordTableView(columns=COLUMNS).record_type


def test_a_cell_that_doesn_t_parse_outside_an_app_is_refused_saying_nothing() -> None:
    view = RoomsMainView()  # not shown by an application: no notification to tell
    table = view.rooms
    records = table.records

    table.emit_cell_edited(1, 1, "warm")

    assert table.records == records
    assert view.notification.message == ""


_T = TypeVar("_T", bound=attrs.AttrsInstance)


@define_view
class _AnyRecordsTable(RecordTableView[_T]):
    """A table generic in its records: still not knowing their type."""


def test_a_generic_table_not_told_its_records_type_says_how_to_build_it() -> None:
    with pytest.raises(TypeError, match=r"RecordTableView\[Room\]"):
        _ = _AnyRecordsTable(columns=COLUMNS).record_type


@pytest.fixture
def orders_view() -> OrdersMainView:
    view = OrdersMainView()
    view.status_bar.timeout = 0
    _add_reference_to_signals(view, None)  # as the app does
    return view


def _parts(table: RecordTableView[Order], row: int) -> list[Part]:
    detail = table.detail_view(row)
    assert isinstance(detail, PartsTableView)
    return detail.records


def test_a_row_s_detail_is_built_as_it_first_expands_and_kept_while_collapsed(
    orders_view: OrdersMainView,
) -> None:
    orders = orders_view.orders  # the main view kept: the views hold it weakly
    emitted: list[list[int]] = []
    orders.expanded_changed.connect(emitted.append)
    assert [orders.row_has_detail(row) for row in range(3)] == [True, False, True]
    assert orders.detail_view(0) is None

    orders.toggle_detail(0)
    assert orders.expanded_rows == [0]
    assert emitted == [[0]]
    detail = orders.detail_view(0)
    assert _parts(orders, 0) == list(ORDERS[0].parts)
    assert orders.expanded_details() == {0: detail}
    # its signals pass the main view on, as those of the views built with it
    received: list[object] = []
    assert isinstance(detail, PartsTableView)
    detail.selection_changed.connect(lambda _rows, main_view: received.append(main_view))
    detail.selection_changed.emit([0])
    assert received == [orders_view]

    orders.toggle_detail(0)
    assert (orders.expanded_rows, orders.expanded_details()) == ([], {})
    orders.toggle_detail(0)
    assert orders.detail_view(0) is detail  # kept, with what the user did in it
    assert emitted == [[0], [], [0]]

    orders.toggle_detail(1)  # a row without a detail
    orders.expanded_rows = [0, 2]  # the app's: not emitted
    assert emitted == [[0], [], [0]]
    assert _parts(orders, 2) == [Part("Valve", 4)]
    with pytest.raises(ValueError, match=r"rows \[1\] have no detail"):
        orders.expanded_rows = [1]
    with pytest.raises(ValueError, match="a row is expanded twice"):
        orders.expanded_rows = [2, 2]
    assert orders.expanded_rows == [0, 2]


def test_new_records_keep_each_detail_and_its_expansion_by_the_record_s_key(
    orders_view: OrdersMainView, monkeypatch: pytest.MonkeyPatch
) -> None:
    orders = orders_view.orders
    orders.expanded_rows = [0, 2]
    martin, bernard = orders.detail_view(0), orders.detail_view(2)

    # moved, changed, new
    orders.records = [ORDERS[2], Order(101, "Martin", (Part("Pump", 3),)), Order(104, "Petit")]
    assert orders.expanded_rows == [0, 1]
    assert orders.detail_view(0) is bernard
    assert orders.detail_view(1) is not martin
    assert _parts(orders, 1) == [Part("Pump", 3)]

    def update(_table: OrdersTableView, view: View, record: Order) -> bool:
        assert isinstance(view, PartsTableView)
        view.records = list(record.parts)
        return True

    monkeypatch.setattr(OrdersTableView, "update_detail", update)
    shown = orders.detail_view(1)
    orders.records = [ORDERS[2], Order(101, "Martin", (Part("Pump", 4),)), Order(104, "Petit")]
    assert orders.detail_view(1) is shown
    assert _parts(orders, 1) == [Part("Pump", 4)]

    orders.records = [ORDERS[1], Order(101, "Martin", (Part("Pump", 4),))]
    assert orders.expanded_rows == [1]  # 103's gone with its record
    orders.records = [*orders.records, ORDERS[2]]
    assert (orders.expanded_rows, orders.detail_view(2)) == ([1], None)

    with pytest.raises(ValueError, match="have the key 101"):
        orders.records = [ORDERS[0], ORDERS[0]]
    assert orders.expanded_rows == [1]


@define_view
class _OrdersByRecordView(RecordTableView[Order]):
    """Orders with the defaults: told apart by the whole record, which an edit changes."""

    @override
    def build_detail(self, record: Order) -> PartsTableView:
        return PartsTableView(columns=[Column("name", "Part")], records=list(record.parts))


def test_a_record_the_user_edits_keeps_its_row_expanded_under_its_new_key() -> None:
    table = _OrdersByRecordView(
        columns=[Column("number", "Order"), Column("client", "Client", editable=True)],
        records=list(ORDERS),
    )
    # by default, every row has a detail, and the search doesn't read it
    assert [table.row_has_detail(row) for row in range(3)] == [True, True, True]
    table.search = "Pump"
    assert table.shown_rows == []
    table.search = ""
    table.expanded_rows = [0]
    table.edit_cell(0, 1, "Martine")
    assert table.records[0].client == "Martine"
    assert table.expanded_rows == [0]
    assert _parts(table, 0) == list(ORDERS[0].parts)


def test_an_edit_giving_a_record_another_record_s_key_is_refused_and_says_why(
    orders_view: OrdersMainView,
) -> None:
    orders = orders_view.orders
    orders.columns = [Column("number", "Order", editable=True)]
    orders.expanded_rows = [2]
    records = orders.records
    emitted: list[Order] = []
    orders.record_edited.connect(lambda _old, new: emitted.append(new))

    assert not orders.edit_cell(0, 0, "103")

    assert (orders.records, orders.expanded_rows, emitted) == (records, [2], [])
    assert orders_view.notification.message == 'Order: another row has "103"'
    orders_view.set_language("fr")
    assert orders_view.notification.message == "Order : une autre ligne a « 103 »"
    assert orders.edit_cell(0, 0, "104")  # a key no other record has
    assert [order.number for order in orders.records] == [104, 102, 103]


def test_a_click_either_opens_or_expands_a_row_not_both(orders_view: OrdersMainView) -> None:
    orders = orders_view.orders
    orders.expands_on_click = True
    with pytest.raises(ValueError, match="Set expands_on_click to False first"):
        orders.activates_on_click = True
    orders.expands_on_click = False
    orders.activates_on_click = True
    with pytest.raises(ValueError, match="Set activates_on_click to False first"):
        orders.expands_on_click = True
    assert (orders.activates_on_click, orders.expands_on_click) == (True, False)
    with pytest.raises(ValueError, match=r"Cannot set OrdersTableView\.\w+_on_click to True"):
        OrdersTableView(activates_on_click=True, expands_on_click=True)


def test_the_search_finds_a_row_by_its_detail_s_text(orders_view: OrdersMainView) -> None:
    orders = orders_view.orders
    orders.search = "VALVE"
    assert orders.shown_rows == [2]
    orders.search = "martin"
    assert orders.shown_rows == [0]


def test_a_cell_spans_the_rows_under_it_down_to_a_row_whose_detail_shows(
    orders_view: OrdersMainView,
) -> None:
    orders = orders_view.orders
    orders.cell_styles = {(0, 1): CellStyle(row_span=3)}
    orders.expanded_rows = [2]
    assert orders.shown_cell_styles()[0, 1].row_span == 3
    orders.expanded_rows = [0]  # its detail between its rows and those under it
    assert orders.shown_cell_styles()[0, 1].row_span == 1


def test_a_row_s_menu_follows_its_row_s_cells_through_new_rows_or_closes() -> None:
    table = TableView(headers=["Room"], rows=[["Kitchen"], ["Hall"]], row_menu=OrderMenu())
    seen: list[Optional[int]] = []
    table.row_menu_opened.connect(lambda: seen.append(table.menu_row))
    assert table.open_row_menu(1)
    assert seen == [1]  # set before the callbacks run
    table.rows = [["Hall"], ["Attic"], ["Kitchen"]]
    assert table.menu_row == 0
    table.rows = [["Hall"], ["Hall"]]  # twice: no way to tell which
    assert table.menu_row is None

    table.rows = [["Kitchen"], ["Hall"]]
    table.search = "Kit"
    assert not table.open_row_menu(1)  # not shown
    assert (seen, table.menu_row) == ([1], None)
    table.row_menu_opened.connect(lambda: setattr(table, "rows", []))
    assert not table.open_row_menu(0)  # its callbacks removed its row
    assert not TableView(rows=[["Kitchen"]]).open_row_menu(0)  # no menu


def test_a_record_s_menu_stays_on_its_record_through_new_columns() -> None:
    orders = OrderMenusMainView().orders
    orders.open_row_menu(2)
    orders.columns = [Column("client", "Client")]  # each row's cells change
    assert orders.menu_row == 2


def test_a_record_the_user_edits_keeps_its_menu_under_its_new_key() -> None:
    table = RecordTableView[Order](
        columns=[Column("number", "Order"), Column("client", "Client", editable=True)],
        records=list(ORDERS),
        row_menu=OrderMenu(),
    )  # no details: each record is its own key, which the edit changes
    table.open_row_menu(0)
    table.edit_cell(0, 1, "Martine")
    assert table.menu_row == 0
    table.records = [*table.records[1:], table.records[0]]
    assert table.menu_row == 2


@define_view
class _PickFileMenu(Menu):
    pick: PickFileAction = child(PickFileAction)


@define_view
class _SubmenuMenu(Menu):
    orders: OrderMenu = child(OrderMenu)


@pytest.mark.parametrize(
    ("menu", "entry"),
    [(_PickFileMenu, "PickFileAction"), (_SubmenuMenu, "OrderMenu")],
)
def test_a_row_s_menu_refuses_an_entry_a_row_s_list_can_t_show(
    menu: type[Menu], entry: str
) -> None:
    # a file action runs through a form of its own on the web, and a submenu shows on Qt only
    with pytest.raises(TypeError, match=f"SeparatorAction entries, not a {entry}"):
        TableView(row_menu=menu())


@pytest.mark.parametrize(
    ("editable", "widget"),
    [(True, None), (False, CellWidget.check_box()), (False, CellWidget.combobox())],
)
def test_a_column_with_text_that_the_user_would_edit_is_refused(
    *, editable: bool, widget: Optional[CellWidget]
) -> None:
    # the user's text can't go back to the value the text shows
    with pytest.raises(ValueError, match="'temperature'"):
        Column("temperature", "Temperature", editable=editable, widget=widget, text=str)


def test_a_column_with_text_takes_a_link_or_a_button() -> None:
    for widget in (CellWidget.link("rooms"), CellWidget.button("Open")):
        table = RecordTableView[Room](
            columns=[Column("name", "Room", widget=widget, text=str.upper)],
            records=[Room("Hall", 19.5)],
        )

        assert table.rows == [["HALL"]]
