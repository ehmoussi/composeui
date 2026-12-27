"""The rules of the tables that every backend follows: colored columns, row menus, path cells."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import attrs
import pytest
from typing_extensions import override

from composeui.core.colorscale import ColorScale
from composeui.core.view import (
    CellWidget,
    Column,
    ListSource,
    MainView,
    RecordTableView,
    SelectionMode,
    SourceTableView,
    T,
    TableView,
    define_view,
)
from tests.colorscales import SAMPLES, ColoredTablesMainView
from tests.links import LinksMainView
from tests.tables import ORDERS, OrderMenusMainView, Part

if TYPE_CHECKING:
    from collections.abc import Hashable, Sequence
    from pathlib import Path

    from tests.colorscales import Sample
    from tests.contracts.support import Driver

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
