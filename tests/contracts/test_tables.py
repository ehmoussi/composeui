"""The rules of the tables that every backend follows: colored columns, row menus, path cells."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import attrs
import pytest
from typing_extensions import override

from composeui.core._views.tables import SOURCE_TABLE_WINDOW
from composeui.core.colorscale import ColorScale
from composeui.core.view import (
    CellStyle,
    CellWidget,
    Column,
    EditRefusedError,
    ListSource,
    MainView,
    RecordTableView,
    SelectionMode,
    SourceTableView,
    T,
    TableView,
    child,
    define_view,
)
from tests.colorscales import SAMPLES, ColoredTablesMainView
from tests.links import LinksMainView
from tests.tables import (
    ORDERS,
    SORTED_COLUMNS,
    CellWidgetsMainView,
    EditableTableMainView,
    MillionRowsMainView,
    MillionSource,
    OrderMenusMainView,
    OrdersMainView,
    Part,
    Room,
    SortedRoomsMainView,
)

if TYPE_CHECKING:
    from collections.abc import Hashable, Sequence
    from pathlib import Path

    from tests.colorscales import Sample
    from tests.contracts.driver import Driver

#: viridis's ends and middle, with the text that reads on each
_DARK_BLUE = ("#440154", "#ffffff")
_TEAL = ("#21918c", "#ffffff")
_YELLOW = ("#fde725", "#000000")
_PLAIN = (None, None)


def _table(
    main_view: ColoredTablesMainView, kind: str
) -> RecordTableView[Sample] | SourceTableView:
    return main_view.tables.records if kind == "records" else main_view.tables.source


def _change_rows(main_view: ColoredTablesMainView, kind: str) -> None:
    """Give the table its rows again, as new ones."""
    if kind == "records":
        main_view.tables.records.records = list(SAMPLES)
    else:
        source = main_view.tables.source.source
        assert isinstance(source, ListSource)
        source.records = list(SAMPLES)  # its `changed`


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["records", "source"])
async def test_a_cell_of_a_colored_column_shows_the_scale_s_color_with_readable_text(
    driver: Driver, kind: str
) -> None:
    main_view = ColoredTablesMainView()
    table = _table(main_view, kind)
    async with driver.open(main_view):
        # 0 to 10, the range of the column's numbers, NaN left plain, the name column too
        looks = [driver.cell_look(table, position, 1) for position in range(4)]
        assert looks == [_DARK_BLUE, _TEAL, _YELLOW, _PLAIN]
        assert driver.cell_look(table, 0, 0) == _PLAIN

        async with driver.by_code():
            table.search = "c"  # 10 alone shown, the highest
            _change_rows(main_view, kind)  # the range read again while rows are hidden
        # the range of all the rows, not of those shown: alone, 10 would be the middle's
        assert driver.cell_look(table, 0, 1) == _YELLOW


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["records", "source"])
@pytest.mark.parametrize(
    ("scale", "look"),
    [
        # its own range: 10 halfway
        (ColorScale(["#000000", "#ffffff"], low=0, high=20), ("#808080", "#000000")),
        # the column's range, read again: 10 the highest
        (ColorScale(["#ffffff", "#000000"]), ("#000000", "#ffffff")),
    ],
)
async def test_a_new_scale_colors_the_cells_again(
    driver: Driver, kind: str, scale: ColorScale, look: tuple[str, str]
) -> None:
    main_view = ColoredTablesMainView()
    table = _table(main_view, kind)
    async with driver.open(main_view):
        assert driver.cell_look(table, 2, 1) == _YELLOW  # read: Qt keeps the row read last
        async with driver.by_code():
            if kind == "records":
                records = main_view.tables.records
                records.columns = [
                    attrs.evolve(column, color_scale=scale if column.color_scale else None)
                    for column in records.columns
                ]
            else:
                main_view.tables.source.column_colors = {"temperature": scale}
        assert driver.cell_look(table, 2, 1) == look


@pytest.mark.asyncio
async def test_a_row_s_menu_shows_its_entries_as_its_callbacks_set_them_for_the_row(
    driver: Driver,
) -> None:
    main_view = OrderMenusMainView()
    orders = main_view.orders
    opened: list[int] = []
    orders.row_menu_opened.connect(opened.append)
    async with driver.open(main_view):
        # 102 has no parts: Clear the parts disabled for it alone
        await driver.open_row_menu(orders, 1)
        assert driver.menu_entries(orders) == [("Open", True), ("Clear the parts", False)]
        assert (opened, orders.menu_row) == ([1], 1)
        await driver.pick_menu_entry(orders, "Open")  # closes it
        await driver.open_row_menu(orders, 0)
        assert driver.menu_entries(orders) == [("Open", True), ("Clear the parts", True)]
        # the entry's callback acts on the menu's row
        await driver.pick_menu_entry(orders, "Clear the parts")
        assert [order.parts for order in orders.records] == [(), (), ORDERS[2].parts]

        await driver.open_row_menu(orders, 2)
        async with driver.by_code():
            # its row moved, its record changed: found by its key, the order's number
            orders.records = [attrs.evolve(ORDERS[2], client="Bernard SA"), ORDERS[0]]
        assert orders.menu_row == 0
        assert driver.menu_entries(orders) == [("Open", True), ("Clear the parts", True)]
        async with driver.by_code():
            orders.records = [ORDERS[0]]  # its row gone: the menu closes
        assert orders.menu_row is None
        assert driver.menu_entries(orders) == []

        # a row that the menu's callbacks remove shows no menu
        async with driver.by_code():
            orders.row_menu_opened.connect(lambda: setattr(orders, "records", []))
        await driver.open_row_menu(orders, 0)
        assert (orders.records, orders.menu_row) == ([], None)
        assert driver.menu_entries(orders) == []


@pytest.mark.asyncio
async def test_a_disabled_row_menu_lists_its_entries_disabled(driver: Driver) -> None:
    main_view = OrderMenusMainView()
    orders = main_view.orders
    assert orders.row_menu is not None
    async with driver.open(main_view):
        async with driver.by_code():
            orders.row_menu.is_enabled = False
        await driver.open_row_menu(orders, 0)
        entries = [("Open", False), ("Clear the parts", False)]
        assert driver.menu_entries(orders) == entries


@pytest.mark.asyncio
async def test_a_link_cell_shows_the_page_of_its_row(driver: Driver) -> None:
    main_view = LinksMainView()
    router = main_view.router
    async with driver.open(main_view):
        async with driver.by_code():
            router.runs.runs.sort_descending = True  # 8, then 7: a position isn't a row
            router.runs.runs.sort_column = 0
        await driver.click_cell(router.runs.runs, 1, 1)
        assert (router.current_route, router.current_query) == ("run", {"run": "7"})


@attrs.frozen
class _Run:
    state: str


class _TranslatingSource(ListSource[_Run]):
    """A source that gives its text in the main view's language, as it is read."""

    main_view: MainView

    @override
    def cells(self, ids: Sequence[Hashable], columns: Sequence[str]) -> dict[Hashable, list[Any]]:
        cells = super().cells(ids, columns)
        return {
            row_id: [str(self.main_view.tr(text)) for text in row] for row_id, row in cells.items()
        }


@define_view
class _RunsMainView(MainView):
    runs: SourceTableView = attrs.Factory(
        lambda: SourceTableView(
            source=_TranslatingSource(_Run, {"state": T("Open")}, [_Run("Cancel"), _Run("Save")]),
            filterable_columns=["state"],
            filters={"state": "c"},
        )
    )
    states: TableView = attrs.Factory(
        lambda: TableView(
            headers=[T("Open")], rows=[["c"], ["d"]], filterable_columns=[0], filters={0: "c"}
        )
    )

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        assert isinstance(self.runs.source, _TranslatingSource)
        self.runs.source.main_view = self


@pytest.mark.asyncio
async def test_a_large_table_follows_the_language_in_its_headers_its_filters_and_its_source(
    driver: Driver,
) -> None:
    main_view = _RunsMainView()
    async with driver.open(main_view):
        shown = " ".join(driver.table_texts(main_view.runs))
        assert "Open: c" in shown  # the filter's chip
        assert "Cancel" in shown

        async with driver.by_code():
            main_view.set_language("fr")

        shown = " ".join(driver.table_texts(main_view.runs)).replace("\xa0", " ")
        assert "Ouvrir : c" in shown
        assert "Annuler" in shown
        assert "1 sur 2" in shown
        assert "Open" not in shown  # nor the header, nor the columns to filter
        assert "Cancel" not in shown


@pytest.mark.asyncio
async def test_a_table_and_its_filters_follow_the_language_then_headers_set_in_code(
    driver: Driver,
) -> None:
    main_view = _RunsMainView()
    table = main_view.states
    async with driver.open(main_view):
        shown = " ".join(driver.table_texts(table))
        assert "Open: c" in shown
        assert "1 of 2" in shown

        async with driver.by_code():
            main_view.set_language("fr")

        shown = " ".join(driver.table_texts(table)).replace("\xa0", " ")
        assert "Ouvrir : c" in shown
        assert "1 sur 2" in shown
        assert "Open" not in shown  # nor the header, nor the columns to filter

        async with driver.by_code():
            table.headers = ["State"]

        shown = " ".join(driver.table_texts(table)).replace("\xa0", " ")
        assert "State : c" in shown
        assert "Ouvrir" not in shown


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["runs", "states"])
async def test_a_table_s_filters_show_the_filter_texts_set_in_code(
    driver: Driver, name: str
) -> None:
    main_view = _RunsMainView()
    table: TableView | SourceTableView = getattr(main_view, name)
    async with driver.open(main_view):
        async with driver.by_code():
            table.filter_texts = {
                **table.filter_texts,
                "chip": "{header} = {filter}",
                "count": "{shown}/{total}",
            }

        shown = " ".join(driver.table_texts(table))
        assert "Open = c" in shown
        assert "1/2" in shown


@define_view
class _FilteredRecordsMainView(MainView):
    parts: RecordTableView[Part] = attrs.Factory(
        lambda: RecordTableView[Part](
            columns=[Column("name", "Name"), Column("quantity", "Quantity", filterable=True)],
            records=[Part("Bolt", 4), Part("Nut", 8)],
        )
    )


@pytest.mark.asyncio
async def test_a_table_drops_the_filter_of_a_column_that_code_removes(driver: Driver) -> None:
    main_view = _FilteredRecordsMainView()
    parts = main_view.parts
    parts.filters = {1: "4"}
    async with driver.open(main_view):
        assert "Nut" not in " ".join(driver.table_texts(parts))

        async with driver.by_code():
            parts.columns = [Column("name", "Name")]

        shown = " ".join(driver.table_texts(parts))
        assert "Nut" in shown
        assert "Quantity" not in shown


@define_view
class _PathCellsMainView(MainView):
    files: TableView = attrs.Factory(
        lambda: TableView(headers=["Name", "File"], rows=[["Mesh", ""]], editable_columns=[1])
    )


@pytest.mark.asyncio
async def test_a_path_cell_takes_the_normalized_text_of_a_path_in_its_roots(
    driver: Driver, tmp_path: Path
) -> None:
    root = tmp_path / "studies"
    view = _PathCellsMainView()
    table = view.files
    normalized: list[str] = []

    def normalize(text: str) -> str:
        normalized.append(text)
        if text.startswith("~other"):
            msg = "~other isn't mounted."
            raise ValueError(msg)
        return text.replace("~studies", str(root)).removeprefix("./")

    table.cell_widgets = {
        1: CellWidget.file_path(
            server_roots=(root,), base_folder=root, restrict_to_roots=True, normalize_text=normalize
        )
    }
    edits: list[str] = []
    table.cell_edited.connect(lambda _row, _column, text: edits.append(text))
    outside = "Can't take {}: it isn't in the folders this column lists."

    async with driver.open(view):
        # refused, as typed or as `normalize_text` gives it: the cell keeps its text
        for typed, message in (
            # on Windows, on the drive of `base_folder`
            ("/etc/passwd", outside.format(root / "/etc/passwd")),
            ("~studies/../flows.csv", outside.format(root / ".." / "flows.csv")),
            ("~other/beam.comm", "~other isn't mounted."),
        ):
            await driver.type_cell(table, 0, 1, typed)
            assert (table.rows, edits, view.notification.message) == (
                [["Mesh", ""]],
                [],
                message,
            ), typed
        # taken as `normalize_text` gives it: relative to `base_folder` if it is
        await driver.type_cell(table, 0, 1, "~studies/beam/beam.comm")
        await driver.type_cell(table, 0, 1, "beam/beam.export")
        # as `normalize_text` returns it, its separators kept
        assert edits == [f"{root}/beam/beam.comm", "beam/beam.export"]
        assert table.rows == [["Mesh", "beam/beam.export"]]
        # rewritten to the cell's text: no edit
        await driver.type_cell(table, 0, 1, "./beam/beam.export")
        assert (len(edits), table.rows) == (2, [["Mesh", "beam/beam.export"]])
        # once for each text the user typed, never for the app's
        async with driver.by_code():
            table.rows = [["Mesh", "~studies/beam"]]
        assert normalized == [
            "/etc/passwd",
            "~studies/../flows.csv",
            "~other/beam.comm",
            "~studies/beam/beam.comm",
            "beam/beam.export",
            "./beam/beam.export",
        ]
        assert table.rows == [["Mesh", "~studies/beam"]]


@attrs.frozen
class _Point:
    number: int
    flow: float


@define_view
class _PointsMainView(MainView):
    points: SourceTableView = attrs.Factory(
        lambda: SourceTableView(
            source=ListSource(
                _Point,
                {"number": "Point", "flow": "Flow"},
                [_Point(7, 1.5), _Point(8, 0.5)],
                id_field="number",
            ),
            sort_column="flow",
            shows_row_numbers=False,
        )
    )


@pytest.mark.asyncio
async def test_a_large_table_hides_the_position_of_its_rows(driver: Driver) -> None:
    main_view = _PointsMainView()
    points = main_view.points
    async with driver.open(main_view):
        assert [driver.row_texts(points, row) for row in (0, 1)] == [["8", "0.5"], ["7", "1.5"]]
        async with driver.by_code():
            points.shows_row_numbers = True
        assert [driver.row_texts(points, row) for row in (0, 1)] == [
            ["1", "8", "0.5"],
            ["2", "7", "1.5"],
        ]
        async with driver.by_code():
            points.shows_row_numbers = False
        assert driver.row_texts(points, 0) == ["8", "0.5"]


@attrs.frozen
class _Trial:
    name: str
    load: int


#: by load, C, A, D, B, F, E: not the order of their names
_TRIALS = [_Trial(name, load) for name, load in zip("ABCDEF", (2, 4, 1, 3, 6, 5))]


@define_view
class _TrialsMainView(MainView):
    small: TableView = attrs.field(
        factory=lambda: TableView(
            headers=["Trial", "Load"],
            rows=[[trial.name, str(trial.load)] for trial in _TRIALS],
            sortable_columns=[1],
            filterable_columns=[0],
            selection_mode=SelectionMode.MULTIPLE,
        )
    )
    large: SourceTableView = attrs.field(
        factory=lambda: SourceTableView(
            source=ListSource(_Trial, {"name": "Trial", "load": "Load"}, list(_TRIALS)),
            selection_mode=SelectionMode.MULTIPLE,
        )
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["small", "large"])
async def test_shift_and_a_click_select_the_rows_from_the_last_click_or_deselect_them(
    driver: Driver, kind: str
) -> None:
    main_view = _TrialsMainView()
    table = main_view.small if kind == "small" else main_view.large
    emitted: list[list[int]] = []
    table.selection_changed.connect(lambda rows: emitted.append(sorted(rows)))
    async with driver.open(main_view):
        await driver.click_row(table, 5)
        await driver.click_row(table, 1)
        await driver.click_row(table, 3, extends=True)
        assert emitted == [[5], [1, 5], [1, 2, 3, 5]]
        await driver.click_row(table, 2, extends=True)  # selected already: nothing changes
        assert len(emitted) == 3
        await driver.click_row(table, 0, extends=True)  # upwards, from the same row
        assert emitted[3:] == [[0, 1, 2, 3, 5]]

        # a click that deselects its row: the range is deselected, the other rows stay
        await driver.click_row(table, 3)
        await driver.click_row(table, 1, extends=True)
        assert emitted[4:] == [[0, 1, 2, 5], [0, 5]]


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["small", "large"])
async def test_shift_and_a_click_select_one_row_in_a_table_that_selects_one(
    driver: Driver, kind: str
) -> None:
    main_view = _TrialsMainView()
    small, large = main_view.small, main_view.large
    small.selection_mode = large.selection_mode = SelectionMode.SINGLE
    async with driver.open(main_view):
        await driver.click_row(small if kind == "small" else large, 1)
        await driver.click_row(small if kind == "small" else large, 3, extends=True)
        assert (small.selected_rows if kind == "small" else large.selected_ids) == [3]


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["small", "large"])
async def test_a_range_adds_its_rows_after_code_cleared_the_selection(
    driver: Driver, kind: str
) -> None:
    main_view = _TrialsMainView()
    small, large = main_view.small, main_view.large
    async with driver.open(main_view):
        await driver.click_row(small if kind == "small" else large, 1)
        async with driver.by_code():
            small.selected_rows = []
            large.selected_ids = []
        await driver.click_row(small if kind == "small" else large, 3, extends=True)
        selected = small.selected_rows if kind == "small" else large.selected_ids
        assert selected == [1, 2, 3]


@pytest.mark.asyncio
async def test_a_range_of_a_small_table_follows_the_rows_shown(driver: Driver) -> None:
    main_view = _TrialsMainView()
    table = main_view.small
    async with driver.open(main_view):
        await driver.click_row(table, 0)  # A
        async with driver.by_code():
            table.sort_column = 1
        await driver.click_row(table, 3, extends=True)  # B: past D, and not C, above A now
        assert table.selected_rows == [0, 1, 3]

        async with driver.by_code():
            table.filters = {0: "!=A"}  # the range's first row is hidden: a click
        await driver.click_row(table, 4, extends=True)  # E
        assert table.selected_rows == [1, 3, 4]


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["small", "large"])
async def test_new_rows_start_no_range(driver: Driver, kind: str) -> None:
    main_view = _TrialsMainView()
    small, large = main_view.small, main_view.large
    async with driver.open(main_view):
        await driver.click_row(small if kind == "small" else large, 0)
        async with driver.by_code():
            small.rows = [["G", "7"], ["H", "8"], ["I", "9"]]
            source = large.source
            assert isinstance(source, ListSource)
            source.records = [_Trial("G", 7), _Trial("H", 8), _Trial("I", 9)]
        await driver.click_row(small if kind == "small" else large, 2, extends=True)
        assert (small.selected_rows if kind == "small" else large.selected_ids) == [2]


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["small", "large"])
async def test_a_click_before_a_change_of_the_selection_mode_starts_no_range(
    driver: Driver, kind: str
) -> None:
    main_view = _TrialsMainView()
    table = main_view.small if kind == "small" else main_view.large
    emitted: list[Sequence[int]] = []
    table.selection_changed.connect(emitted.append)
    async with driver.open(main_view):
        await driver.click_row(table, 1)
        async with driver.by_code():
            table.selection_mode = SelectionMode.SINGLE
            table.selection_mode = SelectionMode.MULTIPLE
        await driver.click_row(table, 4, extends=True)
    assert emitted == [[1], [1, 4]]


#: numbers that sort otherwise as text (9 < 10), an empty cell, names in mixed case
_ROOMS = [
    Room("Hall", 18),
    Room("kitchen", 20.5, 10, is_heated=True),
    Room("Attic", 9, 2),
    Room("Bedroom", 21, 9, is_heated=True),
]

#: every column sortable and filterable; none editable, whose double click would open no row
_ROOM_COLUMNS = [attrs.evolve(column, editable=False) for column in SORTED_COLUMNS]


@define_view
class _RoomTablesMainView(MainView):
    """The same rooms in a small table and in a large one, each room known by its name."""

    small: RecordTableView[Room] = attrs.field(
        factory=lambda: RecordTableView[Room](columns=_ROOM_COLUMNS, records=list(_ROOMS))
    )
    large: SourceTableView = attrs.field(
        factory=lambda: SourceTableView(
            source=ListSource(
                Room,
                {column.field: column.header for column in _ROOM_COLUMNS},
                list(_ROOMS),
                id_field="name",
            ),
            filterable_columns=[column.field for column in _ROOM_COLUMNS],
        )
    )


class _Rooms:
    """One of the two tables of rooms, its rows told by the rooms' names."""

    def __init__(self, kind: str) -> None:
        self.main_view = _RoomTablesMainView()
        self._is_small = kind == "small"
        self.table = self.main_view.small if self._is_small else self.main_view.large
        (self.main_view.large if self._is_small else self.main_view.small).is_visible = False
        #: the names of the rows that each signal reported
        self.selections: list[list[str]] = []
        self.activated: list[str] = []
        self.table.selection_changed.connect(
            lambda rows: self.selections.append([self._name(row) for row in rows])
        )
        self.table.row_activated.connect(lambda row: self.activated.append(self._name(row)))

    def _name(self, row: Any) -> str:
        return self.main_view.small.records[row].name if self._is_small else str(row)

    @property
    def selected(self) -> list[str]:
        if self._is_small:
            return [self._name(row) for row in self.main_view.small.selected_rows]
        return list(self.main_view.large.selected_ids)

    def select(self, *names: str) -> None:
        """Select the rows of these rooms, by code."""
        names_shown = [room.name for room in self.main_view.small.records]
        if self._is_small:
            self.main_view.small.selected_rows = [names_shown.index(name) for name in names]
        else:
            self.main_view.large.selected_ids = list(names)

    def give(self, rooms: Sequence[Room]) -> None:
        """Give the table these rooms, by code."""
        if self._is_small:
            self.main_view.small.records = list(rooms)
        else:
            source = self.main_view.large.source
            assert isinstance(source, ListSource)
            source.records = list(rooms)

    def filters(self) -> dict[str, str]:
        """Read the filters by their column's field."""
        if self._is_small:
            fields = [column.field for column in _ROOM_COLUMNS]
            return {fields[column]: text for column, text in self.main_view.small.filters.items()}
        return dict(self.main_view.large.filters)


_KINDS = pytest.mark.parametrize("kind", ["small", "large"])


@pytest.mark.asyncio
@_KINDS
async def test_a_click_selects_a_row_that_new_rows_keep_and_only_the_click_is_reported(
    driver: Driver, kind: str
) -> None:
    rooms = _Rooms(kind)
    hall, kitchen, attic, bedroom = _ROOMS
    async with driver.open(rooms.main_view):
        assert await driver.selected_positions(rooms.table) == []
        await driver.click_row(rooms.table, 1)
        assert await driver.selected_positions(rooms.table) == [1]
        async with driver.by_code():
            rooms.select("Attic")
        assert await driver.selected_positions(rooms.table) == [2]
        # new rows that still hold it, where it was, then moved
        for given, position in (([bedroom, hall, attic], 2), ([attic, kitchen], 0)):
            async with driver.by_code():
                rooms.give(given)
            assert await driver.selected_positions(rooms.table) == [position]
        assert (rooms.selected, rooms.selections) == (["Attic"], [["kitchen"]])
        async with driver.by_code():
            rooms.give([kitchen])
        assert await driver.selected_positions(rooms.table) == []


@pytest.mark.asyncio
@_KINDS
async def test_each_click_adds_or_removes_its_row_in_a_table_selecting_several(
    driver: Driver, kind: str
) -> None:
    rooms = _Rooms(kind)
    table = rooms.table
    table.selection_mode = SelectionMode.MULTIPLE
    async with driver.open(rooms.main_view):
        await driver.click_row(table, 2)
        await driver.click_row(table, 0)
        assert await driver.selected_positions(table) == [0, 2]
        await driver.click_row(table, 2)
        assert await driver.selected_positions(table) == [0]
        assert [sorted(names) for names in rooms.selections] == [
            ["Attic"],
            ["Attic", "Hall"],
            ["Hall"],
        ]

        async with driver.by_code():
            rooms.select("kitchen", "Attic")
        assert await driver.selected_positions(table) == [1, 2]
        async with driver.by_code():
            rooms.give([_ROOMS[2], _ROOMS[0], _ROOMS[1]])  # the attic, the hall, the kitchen
        assert await driver.selected_positions(table) == [0, 2]
        async with driver.by_code():
            table.selection_mode = SelectionMode.SINGLE  # a click replaces the row
        await driver.click_row(table, 1)
        assert await driver.selected_positions(table) == [1]
        assert rooms.selections[3:] == [["Hall"]]


@define_view
class _SortedTownsMainView(MainView):
    towns: TableView = child(
        TableView,
        headers=["Town"],
        rows=[["Metz"], ["Brest"], ["Lyon"]],
        sortable_columns=[0],
        sort_column=0,
        selection_mode=SelectionMode.MULTIPLE,
    )


@pytest.mark.asyncio
async def test_a_sorted_table_gives_its_rows_selected_in_the_order_of_rows(driver: Driver) -> None:
    view = _SortedTownsMainView()
    reported: list[list[int]] = []
    view.towns.selection_changed.connect(reported.append)
    async with driver.open(view):
        await driver.click_row(view.towns, 1)  # Lyon, the last of `rows`
        await driver.click_row(view.towns, 2)  # Metz, the first
        assert view.towns.selected_rows == [0, 2]
        assert await driver.selected_positions(view.towns) == [1, 2]
        assert reported == [[2], [0, 2]]


@pytest.mark.asyncio
@_KINDS
@pytest.mark.parametrize("mode", list(SelectionMode))
async def test_a_double_click_opens_the_row_shown_there_and_selects_it_once(
    driver: Driver, kind: str, mode: SelectionMode
) -> None:
    rooms = _Rooms(kind)
    rooms.table.selection_mode = mode
    async with driver.open(rooms.main_view):
        async with driver.by_code():
            rooms.give(list(reversed(_ROOMS)))
        await driver.click_header(rooms.table, 0)  # Attic, Bedroom, Hall, kitchen
        await driver.click_row(rooms.table, 0)
        assert rooms.activated == []
        await driver.open_row(rooms.table, 2)
        assert rooms.activated == ["Hall"]
        selected = [2] if mode is SelectionMode.SINGLE else [0, 2]
        assert await driver.selected_positions(rooms.table) == selected


@pytest.mark.asyncio
@_KINDS
async def test_a_click_selects_then_opens_its_row_with_activates_on_click_and_opens_it_again(
    driver: Driver, kind: str
) -> None:
    rooms = _Rooms(kind)
    table = rooms.table
    table.activates_on_click = True
    selected_first: list[list[str]] = []
    table.row_activated.connect(lambda: selected_first.append(list(rooms.selected)))
    async with driver.open(rooms.main_view):
        await driver.click_row(table, 1)
        assert (rooms.selections, rooms.activated) == ([["kitchen"]], ["kitchen"])
        await driver.click_row(table, 1)  # selected already: only opened
        assert (rooms.selections, rooms.activated) == ([["kitchen"]], ["kitchen", "kitchen"])
        assert selected_first == [["kitchen"], ["kitchen"]]


@pytest.mark.asyncio
async def test_a_click_opens_its_row_when_its_selection_gives_the_same_rows(
    driver: Driver,
) -> None:
    main_view = EditableTableMainView()
    places = main_view.places
    places.editable_columns = []
    places.activates_on_click = True
    activated: list[int] = []

    def give_again(_rows: list[int]) -> None:
        places.rows = [list(cells) for cells in places.rows]

    places.selection_changed.connect(give_again)
    places.row_activated.connect(activated.append)
    async with driver.open(main_view):
        await driver.click_row(places, 1)
        assert (activated, await driver.selected_positions(places)) == ([1], [1])
        await driver.click_row(places, 0)
        assert (activated, await driver.selected_positions(places)) == ([1, 0], [0])


@pytest.mark.asyncio
@_KINDS
async def test_a_click_opens_a_row_with_activates_on_click_unless_it_extends(
    driver: Driver, kind: str
) -> None:
    rooms = _Rooms(kind)
    table = rooms.table
    table.selection_mode = SelectionMode.MULTIPLE
    table.activates_on_click = True
    async with driver.open(rooms.main_view):
        await driver.click_row(table, 0)
        assert (rooms.selected, rooms.activated) == (["Hall"], ["Hall"])
        await driver.click_row(table, 2, extends=True)
        assert (rooms.selected, rooms.activated) == (["Hall", "kitchen", "Attic"], ["Hall"])
        await driver.open_row(table, 3)  # its first click opens the row, once
        assert rooms.activated == ["Hall", "Bedroom"]
        assert rooms.selected == ["Hall", "kitchen", "Attic", "Bedroom"]


@pytest.mark.asyncio
@_KINDS
@pytest.mark.parametrize("gesture", ["double click", "click", "double click that opens once"])
async def test_a_row_opened_is_the_one_clicked_once_its_selection_moved_the_rows(
    driver: Driver, kind: str, gesture: str
) -> None:
    rooms = _Rooms(kind)
    table = rooms.table
    table.activates_on_click = gesture != "double click"
    if kind == "small":
        table.selection_changed.connect(lambda: rooms.give(list(reversed(_ROOMS))))
    else:  # the rows it has, in another order
        table.selection_changed.connect(lambda: rooms.main_view.large.sort_by("temperature"))
    async with driver.open(rooms.main_view):
        # the hall's row: the last one now, or the one after the attic's
        if gesture == "click":
            await driver.click_row(table, 0)
        else:
            await driver.open_row(table, 0)
        assert (rooms.activated, rooms.selected) == (["Hall"], ["Hall"])
        position = 3 if kind == "small" else 1
        assert await driver.selected_positions(table) == [position]


@pytest.mark.asyncio
@_KINDS
async def test_clicks_on_a_header_sort_the_rows_by_it_then_back(driver: Driver, kind: str) -> None:
    rooms = _Rooms(kind)
    table = rooms.table
    async with driver.open(rooms.main_view):
        assert driver.shown_order(table) is None
        for order, occupants in (
            ((2, False), ["2", "9", "10", ""]),  # an empty cell last, either way
            ((2, True), ["10", "9", "2", ""]),
            (None, ["", "10", "2", "9"]),
        ):
            await driver.click_header(table, 2)
            assert (driver.shown_order(table), driver.column_texts(table, 2)) == (order, occupants)


@pytest.mark.asyncio
@_KINDS
async def test_a_sort_that_answers_a_search_shows_its_order(driver: Driver, kind: str) -> None:
    rooms = _Rooms(kind)
    table, small, large = rooms.table, rooms.main_view.small, rooms.main_view.large

    def sort() -> None:
        if kind == "small":
            small.sort_by(2)
        else:
            large.sort_by(large.column_names[2])

    rooms.select(small.records[0].name)
    table.selection_changed.connect(sort)
    async with driver.open(rooms.main_view):
        await driver.search_rows(table, "no such room")
        assert driver.shown_order(table) == (2, False)


@pytest.mark.asyncio
async def test_a_click_on_the_header_of_a_column_that_cannot_sort_sorts_nothing(
    driver: Driver,
) -> None:
    main_view = _TrialsMainView()
    table = main_view.small
    async with driver.open(main_view):
        await driver.click_header(table, 0)
        assert (driver.shown_order(table), table.sort_column) == (None, None)
        await driver.click_header(table, 1)
        assert (driver.shown_order(table), table.sort_column) == ((1, False), 1)


@pytest.mark.asyncio
@_KINDS
async def test_a_search_shows_the_rows_that_hold_its_text_and_their_count(
    driver: Driver, kind: str
) -> None:
    rooms = _Rooms(kind)
    table = rooms.table
    async with driver.open(rooms.main_view):
        await driver.search_rows(table, "ROOM")
        assert (table.search, driver.column_texts(table, 0)) == ("ROOM", ["Bedroom"])
        assert driver.shown_count(table) == "1 of 4"
        async with driver.by_code():
            table.search = "h"
        assert driver.row_search(table) == "h"
        assert driver.column_texts(table, 0) == ["Hall", "kitchen"]
        await driver.search_rows(table, "")
        assert (table.search, len(driver.column_texts(table, 0))) == ("", 4)
        assert driver.shown_count(table) == ""


@pytest.mark.asyncio
@_KINDS
async def test_the_bar_s_filters_combine_and_each_is_replaced_or_removed(
    driver: Driver, kind: str
) -> None:
    rooms = _Rooms(kind)
    table = rooms.table
    async with driver.open(rooms.main_view):
        assert await driver.add_filter(table, "Temperature", "warm") == '"warm" isn\'t a number'
        assert (rooms.filters(), driver.filter_chips(table)) == ({}, [])
        assert await driver.add_filter(table, "Temperature", ">=20") == ""
        assert driver.filter_chips(table) == ["Temperature: >=20"]
        assert driver.column_texts(table, 0) == ["kitchen", "Bedroom"]

        assert await driver.open_filter(table, "Temperature: >=20") == (">=20", False)
        assert await driver.add_filter(table, "Temperature", ">=10") == ""
        assert driver.filter_chips(table) == ["Temperature: >=10"]
        assert driver.column_texts(table, 0) == ["Hall", "kitchen", "Bedroom"]
        assert await driver.add_filter(table, "Occupants", ">9") == ""
        assert rooms.filters() == {"temperature": ">=10", "occupants": ">9"}
        assert driver.column_texts(table, 0) == ["kitchen"]

        await driver.remove_filter(table, "Temperature: >=10")
        assert driver.filter_chips(table) == ["Occupants: >9"]
        assert driver.no_row_text(table) == ""
        assert await driver.add_filter(table, "Room", "hall") == ""
        assert rooms.filters() == {"occupants": ">9", "name": "hall"}  # no regular expression
        assert driver.column_texts(table, 0) == []
        assert driver.no_row_text(table) == "No rows match the filters"
        await driver.clear_filters(table)
        assert (rooms.filters(), driver.filter_chips(table)) == ({}, [])
        assert (len(driver.column_texts(table, 0)), driver.no_row_text(table)) == (4, "")


@pytest.mark.asyncio
@_KINDS
async def test_the_filter_editor_s_toggle_makes_its_text_a_regular_expression(
    driver: Driver, kind: str
) -> None:
    rooms = _Rooms(kind)
    table = rooms.table
    chip = "Room matches ^(hall|attic)$"
    async with driver.open(rooms.main_view):
        assert await driver.add_filter(table, "Room", "^(hall|attic)$", is_pattern=True) == ""
        assert driver.column_texts(table, 0) == ["Hall", "Attic"]
        assert driver.filter_chips(table) == [chip]
        assert await driver.open_filter(table, chip) == ("^(hall|attic)$", True)
        assert (
            await driver.add_filter(table, "Room", "(hall", is_pattern=True)
            == '"(hall" isn\'t a valid regular expression'
        )
        assert rooms.filters() == {"name": "/^(hall|attic)$/"}


@pytest.mark.asyncio
async def test_an_edited_cell_is_reported_then_applied_moved_or_refused_as_the_app_answers(
    driver: Driver,
) -> None:
    main_view = EditableTableMainView()
    places = main_view.places
    reported: list[tuple[int, int, str, list[str]]] = []

    def record(row: int, column: int, text: str) -> None:
        # the row as the edit finds it, then as `cell_edit_applied` does
        reported.append((row, column, text, places.rows[row]))

    def answer(_row: int, _column: int, text: str) -> None:
        if text == "Windy":  # the app's own rows, the lake's now last
            places.rows = [["Harbour", "Busy"], ["Lake", "Windy"]]
        elif text == "Foggy":
            raise EditRefusedError

    places.cell_edited.connect(record)
    places.cell_edit_applied.connect(record)
    places.cell_edited.connect(answer)
    async with driver.open(main_view):
        await driver.type_cell(places, 1, 1, "Busy")  # its row is short of the cell
        assert places.rows == [["Lake", "Calm"], ["Harbour", "Busy"]]
        assert reported == [(1, 1, "Busy", ["Harbour"]), (1, 1, "Busy", ["Harbour", "Busy"])]
        assert await driver.selected_positions(places) == [1]

        await driver.type_cell(places, 0, 1, "Windy")
        assert driver.column_texts(places, 1) == ["Busy", "Windy"]
        assert await driver.selected_positions(places) == [1]
        assert [edit[:3] for edit in reported[2:]] == [(0, 1, "Windy")]

        await driver.type_cell(places, 1, 1, "Foggy")
        assert driver.column_texts(places, 1) == ["Busy", "Windy"]
        assert await driver.selected_positions(places) == [1]
        assert [edit[:3] for edit in reported[3:]] == [(1, 1, "Foggy")]

        await driver.type_cell(places, 0, 1, "Busy")  # the text it has
        assert len(reported) == 4


@pytest.mark.asyncio
async def test_a_double_click_types_in_an_editable_cell_rather_than_opening_its_row(
    driver: Driver,
) -> None:
    main_view = EditableTableMainView()
    places = main_view.places
    activated: list[int] = []
    edited: list[str] = []
    places.row_activated.connect(activated.append)
    places.cell_edited.connect(lambda _row, _column, text: edited.append(text))
    async with driver.open(main_view):
        assert await driver.edit_opens(places, 0, 1)
        assert (activated, edited) == ([], [])
        async with driver.by_code():
            places.cell_styles = {(0, 1): CellStyle(is_enabled=False)}
        assert not await driver.edit_opens(places, 0, 1)
        assert activated == [0]
        assert not await driver.edit_opens(places, 1, 0)  # not an editable column's
        assert activated == [0, 1]


@pytest.mark.asyncio
async def test_a_double_click_edits_no_cell_once_its_selection_moved_the_rows(
    driver: Driver,
) -> None:
    main_view = EditableTableMainView()
    places = main_view.places

    def put_first(rows: list[int]) -> None:
        (row,) = rows
        places.rows = [places.rows[row], *places.rows[:row], *places.rows[row + 1 :]]

    places.selection_changed.connect(put_first)
    async with driver.open(main_view):
        # its note would be the lake's: the row now under the pointer
        assert not await driver.edit_opens(places, 1, 1)
        assert places.rows == [["Harbour"], ["Lake", "Calm"]]
        assert await driver.selected_positions(places) == [0]
        assert await driver.edit_opens(places, 0, 1)  # selected already: its rows stay


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", list(SelectionMode))
async def test_a_double_click_acts_on_its_cell_when_its_selection_gives_the_same_rows(
    driver: Driver, mode: SelectionMode
) -> None:
    main_view = EditableTableMainView()
    places = main_view.places
    places.selection_mode = mode

    def give_again() -> None:
        places.rows = [list(cells) for cells in places.rows]

    activated: list[int] = []
    places.selection_changed.connect(give_again)
    places.row_activated.connect(activated.append)
    async with driver.open(main_view):
        assert await driver.edit_opens(places, 0, 1)
        assert await driver.edit_opens(places, 1, 1)
        if mode is SelectionMode.SINGLE:  # else the web, which knows no row selected, opens none
            await driver.open_row(places, 0)
            assert activated == [0]


@pytest.mark.asyncio
async def test_a_click_and_an_edit_on_a_sorted_filtered_table_reach_their_rows(
    driver: Driver,
) -> None:
    main_view = SortedRoomsMainView()
    rooms = main_view.rooms
    selections: list[list[int]] = []
    edited: list[tuple[Room, Room]] = []
    rooms.selection_changed.connect(selections.append)
    rooms.record_edited.connect(lambda old, new: edited.append((old, new)))
    bedroom, study = _ROOMS[3], attrs.evolve(_ROOMS[3], name="Study")
    async with driver.open(main_view):
        async with driver.by_code():
            rooms.filters = {3: "true"}
            rooms.sort_descending = True
            rooms.sort_column = 0
        assert driver.column_texts(rooms, 0) == ["kitchen", "Bedroom"]
        await driver.type_cell(rooms, 1, 0, "Study")
        # the row clicked, renamed: sorted first, and still selected
        assert (selections, edited) == ([[3]], [(bedroom, study)])
        assert driver.column_texts(rooms, 0) == ["Study", "kitchen"]
        assert rooms.selected_records == [study]
        assert await driver.selected_positions(rooms) == [0]


@pytest.mark.asyncio
async def test_a_cell_s_widget_edits_it_or_reports_its_click_opening_no_row(
    driver: Driver,
) -> None:
    main_view = CellWidgetsMainView()
    variables = main_view.variables
    variables.activates_on_click = True
    events: list[tuple[object, ...]] = []
    variables.cell_edited.connect(lambda row, column, text: events.append((row, column, text)))
    variables.cell_clicked.connect(lambda row, column: events.append((row, column)))
    variables.row_activated.connect(lambda row: events.append(("activated", row)))
    async with driver.open(main_view):
        assert (driver.checked_cells(variables, 0), driver.checked_column(variables, 0)) == (
            [True, False],
            None,
        )
        await driver.check_cell(variables, 1, 0)
        assert (driver.checked_cells(variables, 0), driver.checked_column(variables, 0)) == (
            [True, True],
            True,
        )
        await driver.check_column(variables, 0)
        assert (driver.checked_cells(variables, 0), driver.checked_column(variables, 0)) == (
            [False, False],
            False,
        )
        assert events == [(1, 0, "True"), (0, 0, "False"), (1, 0, "False")]

        await driver.pick_cell(variables, 0, 2, "Output")
        assert driver.column_texts(variables, 2) == ["Output", "Output"]
        await driver.click_cell(variables, 1, 3)  # a button
        await driver.click_cell(variables, 0, 4)  # a link
        assert events[3:] == [(0, 2, "Output"), (1, 3), (0, 4)]


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", list(SelectionMode))
async def test_a_click_on_a_cell_s_widget_leaves_the_selection(
    driver: Driver, mode: SelectionMode
) -> None:
    main_view = CellWidgetsMainView()
    variables = main_view.variables
    # a plain first cell, which a click on the row selects
    variables.headers = ["Variable", "Keep", "Role", "Distribution", "Help"]
    variables.rows = [["Length", "", "Input", "", "doc"], ["Stress", "", "Output", "", "doc"]]
    variables.cell_widgets = {
        1: CellWidget.check_box(),
        **{column: variables.cell_widgets[column] for column in (2, 3, 4)},
    }
    variables.editable_columns = [1, 2]
    variables.selection_mode = mode
    selections: list[list[int]] = []
    clicked: list[tuple[int, int]] = []
    variables.selection_changed.connect(selections.append)
    variables.cell_clicked.connect(lambda row, column: clicked.append((row, column)))

    async def use_widgets(row: int, picked: str) -> None:
        await driver.check_cell(variables, row, 1)
        await driver.pick_cell(variables, row, 2, picked)
        await driver.click_cell(variables, row, 3)  # a button
        await driver.click_cell(variables, row, 4)  # a link

    async with driver.open(main_view):
        await use_widgets(1, "Input")
        assert await driver.selected_positions(variables) == []
        await driver.click_row(variables, 0)
        await use_widgets(1, "Output")  # of another row, then of the row selected
        await use_widgets(0, "Output")
        assert await driver.selected_positions(variables) == [0]
    assert selections == [[0]]
    assert clicked == [(1, 3), (1, 4), (1, 3), (1, 4), (0, 3), (0, 4)]
    assert [cells[1:3] for cells in variables.rows] == [["True", "Output"], ["False", "Output"]]


@pytest.mark.asyncio
async def test_a_box_that_the_user_cannot_edit_ignores_its_clicks(driver: Driver) -> None:
    main_view = CellWidgetsMainView()
    variables = main_view.variables
    variables.cell_styles = {(1, 0): CellStyle(is_enabled=False)}
    async with driver.open(main_view):
        await driver.check_cell(variables, 1, 0)
        assert driver.checked_cells(variables, 0) == [True, False]
        await driver.check_column(variables, 0)  # the boxes enabled alone
        assert driver.checked_cells(variables, 0) == [False, False]

        async with driver.by_code():
            variables.cell_styles = {}
            variables.editable_columns = []
        await driver.check_cell(variables, 0, 0)
        await driver.check_column(variables, 0)
        assert driver.checked_cells(variables, 0) == [False, False]


@pytest.mark.asyncio
async def test_a_row_s_arrow_shows_its_detail_without_selecting_the_row(driver: Driver) -> None:
    main_view = OrdersMainView()
    orders = main_view.orders
    expanded: list[list[int]] = []
    selections: list[list[int]] = []
    orders.expanded_changed.connect(expanded.append)
    orders.selection_changed.connect(selections.append)
    async with driver.open(main_view):
        assert driver.expanded_arrows(orders) == [False, None, False]  # 102 has no parts
        await driver.expand_row(orders, 0)
        assert driver.expanded_arrows(orders) == [True, None, False]
        first = orders.detail_view(0)
        assert first is not None
        assert driver.is_detail_shown(orders, first)
        await driver.expand_row(orders, 0)
        assert driver.expanded_arrows(orders) == [False, None, False]
        assert not driver.is_detail_shown(orders, first)
        assert (expanded, selections) == ([[0], []], [])

        async with driver.by_code():
            orders.expanded_rows = [0, 2]
        assert driver.expanded_arrows(orders) == [True, None, True]
        first = orders.detail_view(0)
        last = orders.detail_view(2)
        assert first is not None
        assert last is not None
        async with driver.by_code():
            orders.search = "Bernard"  # the first row hidden, with its detail
        assert (driver.is_detail_shown(orders, first), driver.is_detail_shown(orders, last)) == (
            False,
            True,
        )
        async with driver.by_code():
            orders.search = ""
            orders.records = [ORDERS[2], ORDERS[1]]  # moved, and gone
        assert driver.expanded_arrows(orders) == [True, None]
        assert driver.is_detail_shown(orders, last)
        assert len(expanded) == 2


@pytest.mark.asyncio
async def test_a_click_expands_a_row_with_expands_on_click_unless_on_its_button(
    driver: Driver,
) -> None:
    main_view = OrdersMainView()
    orders = main_view.orders
    events: list[tuple[str, object]] = []
    orders.selection_changed.connect(lambda rows: events.append(("selected", rows)))
    orders.expanded_changed.connect(lambda rows: events.append(("expanded", rows)))
    orders.row_activated.connect(lambda row: events.append(("activated", row)))
    orders.cell_clicked.connect(lambda row, _column: events.append(("clicked", row)))
    async with driver.open(main_view):
        async with driver.by_code():
            orders.expands_on_click = True
        await driver.click_row(orders, 0)
        assert events == [("selected", [0]), ("expanded", [0])]
        await driver.click_row(orders, 0)  # selected already
        assert events[2:] == [("expanded", [])]
        await driver.click_cell(orders, 0, 2)
        assert events[3:] == [("clicked", 0)]
        await driver.click_row(orders, 1)  # without a detail
        assert events[4:] == [("selected", [1])]
        await driver.click_row(orders, 0)
        assert events[5:] == [("selected", [0]), ("expanded", [0])]
        await driver.open_row(orders, 2)  # its first click expands the row, the second nothing
        assert events[7:] == [("selected", [2]), ("expanded", [0, 2])]


@pytest.mark.asyncio
async def test_a_row_expanded_is_the_one_clicked_once_its_selection_moved_the_rows(
    driver: Driver,
) -> None:
    main_view = OrdersMainView()
    orders = main_view.orders
    orders.expands_on_click = True
    orders.selection_changed.connect(
        lambda: setattr(orders, "records", list(reversed(orders.records)))
    )
    async with driver.open(main_view):
        await driver.click_row(orders, 0)  # 101, now last
        assert driver.column_texts(orders, 0) == ["103", "102", "101"]
        assert driver.expanded_arrows(orders) == [False, None, True]
        assert await driver.selected_positions(orders) == [2]


@pytest.mark.asyncio
async def test_a_large_table_reads_only_the_windows_of_the_rows_scrolled_to(
    driver: Driver,
) -> None:
    main_view = MillionRowsMainView()
    table = main_view.table
    source = table.source
    assert isinstance(source, MillionSource)
    async with driver.open(main_view):
        assert driver.row_texts(table, 1) == ["2", "2", "0.5"]
        await driver.scroll_to(table, 500_000)
        assert driver.row_texts(table, 500_000) == ["500,001", "1000000", "250000.0"]
        assert len(source.read) < 10 * SOURCE_TABLE_WINDOW

        async with driver.by_code():
            source.size = 3
            source.changed.emit()
            await driver.wait_until(lambda: table.row_count == 3)  # a job orders so many rows
        assert driver.column_texts(table, 0) == ["0", "2", "4"]


@pytest.mark.asyncio
async def test_a_large_table_s_selected_rows_are_copied_in_their_order(driver: Driver) -> None:
    main_view = MillionRowsMainView()
    table = main_view.table
    table.selection_mode = SelectionMode.MULTIPLE
    async with driver.open(main_view):
        await driver.click_row(table, 3)
        await driver.click_row(table, 1)
        assert await driver.copy_rows(table) == "2\t0.5\n6\t1.5"


@pytest.mark.asyncio
async def test_a_large_table_s_new_source_shows_its_columns_in_its_headers_and_its_bar(
    driver: Driver,
) -> None:
    rooms = _Rooms("large")
    table = rooms.main_view.large
    async with driver.open(rooms.main_view):
        async with driver.by_code():
            table.filters = {"name": "hall"}
            table.source = ListSource(Room, {"name": "Place"}, [Room("Hall", 18), Room("Cave", 9)])
        shown = " ".join(driver.table_texts(table))
        assert ("Room" in shown, "Occupants" in shown) == (False, False)
        # in the headers, which come first, and not in the filter only
        assert "Place" in driver.table_texts(table)[0].replace("Place: hall", "")
        assert driver.filter_chips(table) == ["Place: hall"]
        assert driver.column_texts(table, 0) == ["Hall"]


@pytest.mark.asyncio
async def test_new_styles_color_a_table_s_cells_in_place_of_the_old_ones(driver: Driver) -> None:
    main_view = EditableTableMainView()
    places = main_view.places
    places.cell_styles = {(0, 0): CellStyle(background="#dc2626")}
    async with driver.open(main_view):
        assert driver.cell_look(places, 0, 0) == ("#dc2626", "#ffffff")
        async with driver.by_code():
            places.cell_styles = {(1, 0): CellStyle(background="#fde68a")}
        assert driver.cell_look(places, 0, 0) == _PLAIN
        assert driver.cell_look(places, 1, 0) == ("#fde68a", "#000000")
