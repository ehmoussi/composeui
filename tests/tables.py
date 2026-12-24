"""Tables shared by the backend tests: cells the user edits, and a large table's rows."""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING, Optional

import attrs
from attrs import Factory
from typing_extensions import override

from composeui.core.signal import SignalNoArgs
from composeui.core.view import (
    SOURCE_TABLE_JOB_ROWS,
    ActionView,
    CellStyle,
    CellWidget,
    Column,
    ExpanderView,
    FormView,
    HeaderGroup,
    LabelView,
    ListSource,
    MainView,
    Menu,
    NodeMark,
    PageView,
    RecordTableView,
    Router,
    SeparatorAction,
    SourceColumn,
    SourceTableView,
    T,
    TableView,
    Tone,
    ToolBar,
    TypedFormDialogView,
    child,
    define_view,
)

if TYPE_CHECKING:
    from collections.abc import Hashable, Mapping, Sequence

    from composeui.core.view import Filter, Sort


@define_view
class EditableTableMainView(MainView):
    app_title = "Places"
    extension = ".places"

    places: TableView = Factory(TableView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.places.headers = ["Place", "Note"]
        # the harbour has no note yet: its row is short of the cell
        self.places.rows = [["Lake", "Calm"], ["Harbour"]]
        self.places.editable_columns = [1]


@define_view
class PlacesForm(FormView):
    places: TableView = child(
        TableView, headers=["Place", "Note"], rows=[["Lake", "Calm"]], editable_columns=[1]
    )


@define_view
class PlacesDialog(TypedFormDialogView[PlacesForm]):
    form: PlacesForm = Factory(PlacesForm)


@define_view
class PlacesDialogMainView(MainView):
    """Places edited in the table of a form dialog."""

    app_title = "Places"
    extension = ".places"

    dialog: PlacesDialog = Factory(PlacesDialog)


@attrs.define
class Room:
    name: str
    temperature: float
    occupants: Optional[int] = None
    is_heated: bool = False


COLUMNS = [
    Column("name", T("Room"), editable=True),
    Column("temperature", T("Temperature"), editable=True),
    Column("occupants", T("Occupants"), editable=True),
    Column("is_heated", T("Heated"), editable=True),
]


@define_view
class RoomsTableView(RecordTableView[Room]):
    """Its records' type from its base, rather than from ``RecordTableView[Room]``."""


@define_view
class RoomsMainView(MainView):
    app_title = "Rooms"
    extension = ".rooms"

    rooms: RecordTableView[Room] = child(RecordTableView[Room], columns=COLUMNS)
    others: RoomsTableView = child(RoomsTableView, columns=COLUMNS[:2])

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.status_bar.timeout = 0
        self.rooms.records = [Room("Hall", 18), Room("Kitchen", 20.5, 2, is_heated=True)]


#: every column sortable and filterable
SORTED_COLUMNS = [
    Column(column.field, column.header, editable=True, sortable=True, filterable=True)
    for column in COLUMNS
]


@define_view
class SortedRoomsMainView(MainView):
    """A table the user sorts and filters by every column; a table of text that doesn't."""

    app_title = "Sorted rooms"
    extension = ".sorted"

    rooms: RecordTableView[Room] = child(RecordTableView[Room], columns=SORTED_COLUMNS)
    notes: TableView = Factory(TableView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.status_bar.timeout = 0
        # numbers that sort otherwise as text (9 < 10), an empty cell, names in mixed case
        self.rooms.records = [
            Room("Hall", 18),
            Room("kitchen", 20.5, 10, is_heated=True),
            Room("Attic", 9, 2),
            Room("Bedroom", 21, 9, is_heated=True),
        ]
        self.notes.headers = ["Note"]
        self.notes.rows = [["Calm"], ["Busy"]]


@define_view
class CellWidgetsMainView(MainView):
    """A table of variables: kept or not, their role picked, a button and a link each."""

    app_title = "Variables"
    extension = ".variables"

    variables: TableView = Factory(TableView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.variables.headers = ["Keep", "Variable", "Role", "Distribution", "Help"]
        self.variables.rows = [
            ["True", "Length", "Input", "Normal", "doc"],
            ["false", "Stress", "Output", "", "doc"],
        ]
        self.variables.editable_columns = [0, 2]
        self.variables.cell_widgets = {
            0: CellWidget.check_box(check_all=True),
            2: CellWidget.combobox(["Input", "Output"]),
            3: CellWidget.button(),
            4: CellWidget.link(),
        }


@define_view
class RequiredOptionsTableView(TableView):
    """Options, each checked in its first cell; those the app requires have no box."""

    _required: tuple[int, ...] = ()

    def require(self, rows: tuple[int, ...]) -> None:
        """Require the options of `rows`, before the rows are shown."""
        self._required = rows

    @override
    def cell_widget(self, row: int, column: int) -> Optional[CellWidget]:
        if column == 0 and row not in self._required:
            return CellWidget.check_box()
        return super().cell_widget(row, column)


@define_view
class RequiredOptionsMainView(MainView):
    """A study's options: the mesh is required, the report is not."""

    app_title = "Options"
    extension = ".options"

    options: RequiredOptionsTableView = Factory(RequiredOptionsTableView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.options.require((0,))
        self.options.headers = ["Use", "Option"]
        self.options.rows = [["True", "Mesh"], ["False", "Report"]]
        self.options.editable_columns = [0]


@define_view
class DataFilesTableMainView(MainView):
    """A study's inputs, each read from a file picked in its row."""

    app_title = "Inputs"
    extension = ".inputs"

    inputs: TableView = Factory(TableView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.inputs.headers = ["Input", "File"]
        self.inputs.rows = [["Flows", ""], ["Levels", ""]]
        self.inputs.editable_columns = [1]
        self.inputs.cell_widgets = {1: CellWidget.file_path({"CSV": (".csv",)})}


@define_view
class StyledTablesMainView(MainView):
    """A result's points, colored, marked and grouped, its numbers, and its runs.

    Its numbers are a key/value table; of its runs, one is running, one waits its turn, each
    state in a badge.
    """

    app_title = "Results"
    extension = ".results"

    points: TableView = Factory(TableView)
    numbers: TableView = Factory(TableView)
    runs: TableView = Factory(TableView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.points.headers = ["Group", "Point", "Standard space", "Physical space", "Kept"]
        self.points.header_groups = [HeaderGroup("Coordinates", 2, 2)]
        self.points.rows = [
            ["A", "P1", "0.5", "12.0", "True"],
            ["", "P2", "nan", "nan", "False"],
            ["B", "P3", "1.5", "40.0", "True"],
        ]
        self.points.editable_columns = [1, 4]
        self.points.cell_widgets = {4: CellWidget.check_box(check_all=True)}
        self.points.cell_styles = {
            # group A over its two points
            (0, 0): CellStyle(row_span=2),
            (1, 2): CellStyle(background="#dc2626"),
            (1, 3): CellStyle(background="#dc2626"),
            (2, 3): CellStyle(background="#fde68a", mark=NodeMark.WARNING),
            (1, 1): CellStyle(is_enabled=False),
            (1, 4): CellStyle(is_enabled=False),
            (0, 4): CellStyle(badge=Tone.SUCCESS),  # a check box: no badge
        }
        self.numbers.headers = ["Value"]
        self.numbers.row_headers = ["Number of calls", "Time (s)"]
        self.numbers.rows = [["2500"], ["3.2"]]
        self.runs.headers = ["Run", "State"]
        self.runs.rows = [["Mesh", "Since 10:02"], ["Load", "2nd in line"]]
        self.runs.cell_styles = {
            (0, 1): CellStyle(mark=NodeMark.RUNNING, badge=Tone.INFO),
            (1, 1): CellStyle(mark=NodeMark.QUEUED, badge=Tone.NEUTRAL),
        }


#: a study's folder on a server, longer than its column: one word, no space to wrap at
LONG_FOLDER = "/scratch/projects/" + "a_folder_without_spaces_" * 6 + "study"
#: a note longer than its column
LONG_NOTE = "a note of many words " * 6 + "end"


@define_view
class LongCellsMainView(MainView):
    """A table of studies whose folder and note are longer than their columns.

    The second study's note is marked, as a warning.
    """

    app_title = "Studies"

    studies: TableView = Factory(TableView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.studies.headers = ["Name", "Folder", "Note"]
        self.studies.rows = [
            ["Beam", LONG_FOLDER, "short"],
            ["Plate", "/short", LONG_NOTE],
        ]
        self.studies.cell_styles = {(1, 2): CellStyle(mark=NodeMark.WARNING)}


class MillionSource:
    """A million rows (`size`), as a database would give them: an integer id each.

    It records the ids whose cells a table reads (`read`).
    """

    columns = (SourceColumn("value", "Value", int), SourceColumn("half", "Half", float))

    def __init__(self) -> None:
        self.changed = SignalNoArgs()
        self.size = 1_000_000
        self.read: list[int] = []

    def ordered_ids(
        self, sort: Optional[Sort], search: str, filters: Mapping[str, Filter]
    ) -> range:
        return range(self.size)

    def count(self) -> int:
        return self.size

    def cells(self, ids: Sequence[int], columns: Sequence[str]) -> dict[int, list[float]]:
        self.read.extend(ids)
        return {row_id: [row_id * 2, row_id / 2] for row_id in ids if row_id < self.size}


@define_view
class MillionRowsMainView(MainView):
    app_title = "Million"
    extension = ".million"

    table: SourceTableView = child(SourceTableView, column_formats={"half": ".1f"})

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.table.source = MillionSource()


class MeasuresSource(MillionSource):
    """Ten thousand rows, the scroll bar standing for each, whose values `measure` changes."""

    def __init__(self) -> None:
        super().__init__()
        self.size = 10_000
        self.measured = 0

    def measure(self, rows: int = 0) -> None:
        """Give each row its next value, and add `rows` rows."""
        self.measured += 1
        self.size += rows
        self.changed.emit()

    @override
    def cells(self, ids: Sequence[int], columns: Sequence[str]) -> dict[int, list[float]]:
        return {row_id: [row_id, self.measured] for row_id in ids if row_id < self.size}


@define_view
class _MeasuresToolBar(ToolBar):
    measure: ActionView = child(ActionView, text="Measure", shortcut="Ctrl+m")
    add: ActionView = child(ActionView, text="Add rows", shortcut="Ctrl+a")
    clear: ActionView = child(ActionView, text="Clear", shortcut="Ctrl+l")


@define_view
class MeasuresMainView(MainView):
    """A large table whose data the actions of a toolbar change."""

    toolbar: _MeasuresToolBar = child(_MeasuresToolBar)
    table: SourceTableView = child(SourceTableView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        source = MeasuresSource()
        self.table.source = source
        self.toolbar.measure.triggered.connect(source.measure)
        self.toolbar.add.triggered.connect(lambda: source.measure(rows=500))
        self.toolbar.clear.triggered.connect(lambda: source.measure(rows=-source.size))


@define_view
class _NotesPage(PageView):
    route = "notes"
    page_title = "Notes"


@define_view
class _RowsBox(ExpanderView):
    table: SourceTableView = child(SourceTableView)


@define_view
class _RowsPage(PageView):
    route = "rows"
    page_title = "Rows"

    box: _RowsBox = child(_RowsBox, title="Measures", is_expanded=True)


@define_view
class _RowsRouter(Router):
    rows: _RowsPage = child(_RowsPage)
    notes: _NotesPage = child(_NotesPage)


@define_view
class MillionRowsPageMainView(MainView):
    """A large table of a million rows in an expander, on a page, and a page beside it."""

    app_title = "Million"
    extension = ".million"

    router: _RowsRouter = child(_RowsRouter)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.router.rows.box.table.source = MillionSource()


@define_view
class RoomsDataMainView(MainView):
    """Rooms in a large table whose bar searches them and filters two of their columns."""

    app_title = "Rooms"
    extension = ".rooms"

    rooms: SourceTableView = child(SourceTableView, filterable_columns=["name", "temperature"])

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.rooms.source = ListSource(
            Room,
            {"name": T("Room"), "temperature": T("Temperature"), "occupants": T("Occupants")},
            [Room("Kitchen", 21.5, 2), Room("Hall", 18.0), Room("Bedroom", 19.5, 1)],
        )


class GatedSource:
    """`size` rows, valued by their ids, whose order and range in a job wait for `gate`.

    So a test sees a table while a job orders its rows; on the main thread, it doesn't wait.
    It records the sort of each order asked (`orders`). Descending reverses the rows; any
    other order keeps them. It records on which thread it counts and reads a range.
    """

    columns = (SourceColumn("value", "Value", int),)

    def __init__(self) -> None:
        self.changed = SignalNoArgs()
        self.size = SOURCE_TABLE_JOB_ROWS
        self.gate = threading.Event()
        self.gate.set()
        self.orders: list[Optional[Sort]] = []
        #: for each count asked, whether on the main thread
        self.counted_on_main: list[bool] = []
        #: for each range asked, whether on the main thread
        self.ranged_on_main: list[bool] = []

    def ordered_ids(
        self, sort: Optional[Sort], search: str, filters: Mapping[str, Filter]
    ) -> range:
        self.orders.append(sort)
        size = self.size  # as a query reads the rows as they are when it starts
        if threading.current_thread() is not threading.main_thread():
            self.gate.wait(10)
        if sort is not None and sort.descending:
            return range(size - 1, -1, -1)
        return range(size)

    def count(self) -> int:
        self.counted_on_main.append(threading.current_thread() is threading.main_thread())
        return self.size

    def cells(self, ids: Sequence[int], columns: Sequence[str]) -> dict[int, list[int]]:
        return {row_id: [row_id] for row_id in ids if row_id < self.size}

    def column_range(self, _name: str) -> tuple[float, float]:
        on_main = threading.current_thread() is threading.main_thread()
        self.ranged_on_main.append(on_main)
        size = self.size
        if not on_main:
            self.gate.wait(10)
        return 0, size - 1


@define_view
class GatedMainView(MainView):
    app_title = "Gated"
    extension = ".gated"

    table: SourceTableView = child(SourceTableView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.table.source = GatedSource()


@attrs.frozen
class Part:
    name: str
    quantity: int


@attrs.frozen
class Order:
    number: int
    client: str
    parts: tuple[Part, ...] = ()


@define_view
class PartsTableView(RecordTableView[Part]):
    """An order's parts: the detail of its row."""


@define_view
class OrdersTableView(RecordTableView[Order]):
    """Orders, each with a detail of its parts, if it has some; told apart by number."""

    @override
    def build_detail(self, record: Order) -> PartsTableView:
        return PartsTableView(
            columns=[Column("name", "Part"), Column("quantity", "Quantity")],
            records=list(record.parts),
        )

    @override
    def has_detail(self, record: Order) -> bool:
        return len(record.parts) > 0

    @override
    def detail_key(self, record: Order) -> Hashable:
        return record.number

    @override
    def detail_text(self, record: Order) -> str:
        return " ".join(part.name for part in record.parts)


@define_view
class CachedOrdersTableView(OrdersTableView):
    """Orders whose details it keeps, by number: an order shown again gets its detail back."""

    _cache: dict[int, PartsTableView] = attrs.field(factory=dict, init=False, eq=False, repr=False)

    @override
    def build_detail(self, record: Order) -> PartsTableView:
        if record.number not in self._cache:
            self._cache[record.number] = super().build_detail(record)
        return self._cache[record.number]


@define_view
class CachedOrdersMainView(MainView):
    """Orders whose details come back with their orders."""

    orders: CachedOrdersTableView = child(
        CachedOrdersTableView, columns=[Column("number", "Order")]
    )


ORDERS = [
    Order(101, "Martin", (Part("Pump", 2), Part("Sensor", 7))),
    Order(102, "Dupont"),
    Order(103, "Bernard", (Part("Valve", 4),)),
]


@define_view
class OrdersMainView(MainView):
    """Orders, whose rows expand to show their parts, with a button each."""

    app_title = "Orders"

    orders: OrdersTableView = child(
        OrdersTableView,
        columns=[
            Column("number", "Order"),
            Column("client", "Client", filterable=True),
            Column("client", "Call", widget=CellWidget.button("Call")),
        ],
    )

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.orders.records = list(ORDERS)


@define_view
class OrderMenu(Menu):
    """An order's menu: Open, then Clear the parts, which an order without parts disables."""

    open_order: ActionView = child(ActionView, text="Open")
    separator: SeparatorAction = child(SeparatorAction)
    clear_parts: ActionView = child(ActionView, text="Clear the parts")


@define_view
class MenuOrdersTableView(OrdersTableView):
    """Orders with a menu on each row."""

    row_menu: Optional[Menu] = child(OrderMenu)

    @property
    def order_menu(self) -> OrderMenu:
        assert isinstance(self.row_menu, OrderMenu)
        return self.row_menu


@define_view
class OrderMenusMainView(MainView):
    """Orders whose menu clears an order's parts, an entry disabled for an order without."""

    app_title = "Order menus"

    orders: MenuOrdersTableView = child(
        MenuOrdersTableView,
        columns=[Column("number", "Order"), Column("client", "Client", filterable=True)],
    )

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.orders.records = list(ORDERS)
        self.orders.row_menu_opened.connect(self._enable_entries)
        self.orders.order_menu.clear_parts.triggered.connect(self._clear_parts)

    def _enable_entries(self, row: int) -> None:
        self.orders.order_menu.clear_parts.is_enabled = len(self.orders.records[row].parts) > 0

    def _clear_parts(self) -> None:
        row = self.orders.menu_row
        assert row is not None
        records = list(self.orders.records)
        records[row] = attrs.evolve(records[row], parts=())
        self.orders.records = records


#: the most height of `CappedTableMainView`'s table, in pixels: 12 of a terminal's lines
CAPPED_HEIGHT = 192


@define_view
class CappedTableMainView(MainView):
    """A table of a hundred runs, capped by its `max_height`, over a label."""

    runs: TableView = Factory(
        lambda: TableView(
            can_enlarge=True,
            max_height=CAPPED_HEIGHT,
            headers=["Run"],
            rows=[[f"Run {index}"] for index in range(100)],
        )
    )
    after: LabelView = child(LabelView, text="After")


@define_view
class CappedSourceTableMainView(MainView):
    """A large table of a hundred rooms, capped by its `max_height`, over a label."""

    rooms: SourceTableView = child(SourceTableView, can_enlarge=True, max_height=CAPPED_HEIGHT)
    after: LabelView = child(LabelView, text="After")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.rooms.source = ListSource(
            Room,
            {"name": T("Room")},
            [Room(f"Room {index}", 20.0) for index in range(100)],
        )
