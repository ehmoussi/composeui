"""A large table's rows from SQLite (`SqliteSource`): as a `ListSource` gives the same rows."""

from __future__ import annotations

import array
import contextlib
import datetime
import enum
import math
import re
import sqlite3
import threading
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Optional
from unittest import mock

import attrs
import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st
from typing_extensions import override

from composeui.core import sqlitemodel
from composeui.core._views.tables import parse_filter
from composeui.core.sqlitemodel import (
    DatabaseModel,
    SqliteDatabase,
    SqliteSource,
    SqliteTable,
    as_parameters,
    per_session,
)
from composeui.core.view import Filter, FilterError, ListSource, Sort, SourceColumn, SourceTableView

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Hashable, Iterator, Sequence


class Kind(enum.Enum):
    LAKE = "lake"
    HARBOUR = "harbour"


@attrs.frozen
class Place:
    id: int
    name: str
    depth: Optional[float]
    surveyed: Optional[datetime.date]
    kind: Kind


PLACES = [
    Place(1, "Lake", 12.5, datetime.date(2024, 1, 31), Kind.LAKE),
    Place(2, "harbour", 3.0, None, Kind.HARBOUR),
    Place(3, "Pond 100%", None, datetime.date(2023, 6, 1), Kind.LAKE),
    Place(4, "O'Brien bay", 7.25, datetime.date(2024, 5, 2), Kind.HARBOUR),
    Place(5, "lake", 12.5, None, Kind.LAKE),
    Place(6, "", 0.5, datetime.date(2022, 2, 2), Kind.HARBOUR),
    # SQLite folds the case of ASCII letters alone
    Place(8, "Grande École", None, None, Kind.LAKE),
    Place(9, "Straße", 1.0, None, Kind.HARBOUR),
]
HEADERS = {"name": "Name", "depth": "Depth", "surveyed": "Surveyed", "kind": "Kind"}


class Places(SqliteTable):
    create = (
        "CREATE TABLE place(id INTEGER PRIMARY KEY, name TEXT NOT NULL, depth REAL,"
        " surveyed TEXT, kind TEXT NOT NULL);"
        # a filter on depth may read by it: the rows mustn't come in its order
        "CREATE INDEX place_depth ON place(depth);"
    )

    def add(self, place: Place) -> None:
        with self.connection() as db:
            db.execute(
                "INSERT INTO place VALUES (:id, :name, :depth, :surveyed, :kind)",
                as_parameters(place),
            )


class PlacesDatabase(SqliteDatabase):
    def __init__(self) -> None:
        super().__init__()
        self.places = self.add_table(Places)


class PlacesModel(DatabaseModel):
    study = per_session(PlacesDatabase)


@pytest.fixture
def model() -> Iterator[PlacesModel]:
    model = PlacesModel()
    for place in PLACES:
        model.study.places.add(place)
    yield model
    model.close()


@pytest.fixture
def sql(model: PlacesModel) -> SqliteSource:
    listed = ListSource(Place, HEADERS)
    return SqliteSource(
        model.study.places,
        "SELECT * FROM place",
        id_column="id",
        columns=[
            SourceColumn(column.name, column.header, column.type) for column in listed.columns
        ],
    )


@pytest.fixture
def listed() -> ListSource[Place]:
    return ListSource(Place, HEADERS, PLACES, id_field="id")


def _both(
    sql: SqliteSource,
    listed: ListSource[Place],
    sort: Optional[Sort] = None,
    search: str = "",
    filters: Optional[dict[str, Filter]] = None,
) -> tuple[Sequence[Hashable], Sequence[Hashable]]:
    return (
        list(sql.ordered_ids(sort, search, filters or {})),
        listed.ordered_ids(sort, search, filters or {}),
    )


@pytest.mark.parametrize(
    ("column", "text"),
    [
        ("name", "LAKE"),
        ("name", "!lake"),
        ("name", "=lake"),
        ("name", "!=lake"),
        ("name", "o'*"),
        ("name", "*BAY"),
        ("name", "/^(pond|harbour)/"),
        ("name", "100%"),
        ("name", "="),
        ("name", "école"),
        ("name", "=GRANDE ÉCOLE"),
        ("name", "!=grande école"),
        ("name", "!école"),
        ("name", "*ÉCOLE"),
        ("name", "grande é*"),
        ("name", "Straße"),
        ("depth", ">7.25"),
        ("depth", ">=7.25"),
        ("depth", ">=3"),
        ("depth", "<3"),
        ("depth", "<=3"),
        ("depth", "!=12.5"),
        ("depth", "12.5"),
        ("depth", "3..12.5"),
        ("depth", "="),
        ("surveyed", ">=2024-01-31"),
        ("surveyed", "2023-06-01..2024-02-01"),
        ("kind", "=harbour"),
    ],
)
def test_each_filter_keeps_the_rows_a_list_source_keeps(
    sql: SqliteSource, listed: ListSource[Place], column: str, text: str
) -> None:
    field_type = next(c.type for c in listed.columns if c.name == column)
    found, expected = _both(sql, listed, filters={column: parse_filter(text, field_type)})
    assert found == expected, text  # in the source's order: unsorted, by id


@pytest.mark.parametrize("operator", ["", "!=", ">", "<", ">=", "<="])
@pytest.mark.parametrize("number", [2**63 - 1, 2**63, -(2**63), -(2**63) - 1, 10**400])
def test_a_filter_by_an_int_that_sqlite_can_t_hold_keeps_the_rows_a_list_source_keeps(
    model: PlacesModel, operator: str, number: int
) -> None:
    listed = ListSource(Place, {"id": "Id"}, PLACES, id_field="id")
    sql = SqliteSource(
        model.study.places,
        "SELECT * FROM place",
        id_column="id",
        columns=[SourceColumn("id", "Id", int)],
    )
    for text in (f"{operator}{number}", f"1..{number}" if number > 0 else f"{number}..2"):
        found, expected = _both(sql, listed, filters={"id": parse_filter(text, int)})
        assert found == expected, text


@pytest.mark.parametrize("column", ["name", "depth", "surveyed", "kind"])
@pytest.mark.parametrize("descending", [False, True])
def test_a_sort_orders_as_a_list_source_empty_cells_last(
    sql: SqliteSource, listed: ListSource[Place], column: str, *, descending: bool
) -> None:
    found, expected = _both(sql, listed, sort=Sort(column, descending=descending))
    assert found == expected


def test_a_search_finds_its_text_as_typed_in_the_text_columns(
    model: PlacesModel, sql: SqliteSource, listed: ListSource[Place]
) -> None:
    # a quote, and LIKE's wildcards, are text
    for needle in ("o'b", "100%", "_", " HARBOUR ", "ÉCOLE", "straße"):
        found, expected = _both(sql, listed, search=needle)
        assert found == expected, needle
    assert list(sql.ordered_ids(None, "12.5", {})) == []  # no text column holds it
    # a source without text columns: no row holds any text
    columns = [SourceColumn("depth", "Depth", Optional[float])]
    numbers = SqliteSource(
        model.study.places, "SELECT * FROM place", id_column="id", columns=columns
    )
    numbered = ListSource(Place, {"depth": "Depth"}, PLACES, id_field="id")
    assert list(numbers.ordered_ids(None, "5", {})) == numbered.ordered_ids(None, "5", {}) == []


_ORDERS_AGGREGATES = sqlite3.sqlite_version_info >= (3, 44, 0)
#: how a source reads its ids: row by row (SQLite before 3.44), all in one JSON text, or
#: numbered in a temporary table, as a large result is; JSON from SQLite 3.44
_READS = ["rows", "one text", "numbered"] if _ORDERS_AGGREGATES else ["rows"]


@contextlib.contextmanager
def _reading(reads: str) -> Generator[None, None, None]:
    """Read the ids as `reads` says, `ID_BATCH` 3 at a time: the 8 places in 3 batches."""
    with contextlib.ExitStack() as stack:
        stack.enter_context(mock.patch.object(sqlitemodel, "ID_BATCH", 3))
        if reads == "rows":
            stack.enter_context(mock.patch.object(sqlitemodel, "_ORDERS_AGGREGATES", new=False))
        elif reads == "numbered":
            stack.enter_context(mock.patch.object(sqlitemodel, "ONE_TEXT_IDS", 0))
        yield


@pytest.mark.parametrize("reads", _READS)
def test_the_ids_are_read_in_batches_into_an_array_until_one_is_not_an_integer(
    model: PlacesModel, sql: SqliteSource, listed: ListSource[Place], reads: str
) -> None:
    with _reading(reads):
        # integers: 8 bytes each, however many batches
        assert sql.ordered_ids(None, "", {}) == array.array("q", [1, 2, 3, 4, 5, 6, 8, 9])
        # sorted across batches
        found, expected = _both(sql, listed, Sort("depth", descending=True))
        assert found == expected
        # keys of mixed types, as SQLite stores a column without one: integers first, then
        # text, which starts within the second batch, after one integer of it
        keyed = SqliteSource(
            model.study.places,
            "SELECT CASE WHEN id > 4 THEN 'k' || id ELSE id END AS key, * FROM place",
            id_column="key",
            columns=sql.columns,
        )
        assert keyed.ordered_ids(None, "", {}) == [1, 2, 3, 4, "k5", "k6", "k8", "k9"]


def test_ids_that_json_would_change_keep_their_exact_values(
    model: PlacesModel, sql: SqliteSource
) -> None:
    # JSON drops a real's last digits, and SQLite takes a blob for JSON of its own
    keyed = SqliteSource(
        model.study.places,
        "SELECT CASE id WHEN 1 THEN 0.1 + 0.2 WHEN 2 THEN x'00ff' ELSE id END AS key, * FROM place",
        id_column="key",
        columns=sql.columns,
    )
    ids = keyed.ordered_ids(None, "", {})
    assert ids == [0.1 + 0.2, 3, 4, 5, 6, 8, 9, b"\x00\xff"]
    assert keyed.cells(ids, ["name"]).keys() == set(ids)


# Generated places, from few values so that cells are often equal, or equal but for
# their case. Their text holds LIKE's wildcards, its escape, a quote, the filters' own
# syntax, and a letter in two cases that SQLite doesn't fold. Not letters folding into
# ASCII ones ("ß" into "ss"): text typed in ASCII doesn't find them, by design (see
# `sqlitemodel._folded`).
_ASCII_TEXT = st.text(st.sampled_from("aAbB_%\\' *!="), max_size=3)
_TEXT = st.text(st.sampled_from("aAbB_%\\' *!=éÉ"), max_size=3)
_DEPTHS = [-1.5, 0.0, 3.0]
_DATES = [datetime.date(2022, 2, 2), datetime.date(2024, 1, 31)]


@attrs.frozen
class _Query:
    """Places and what a table asks of them: filters, by column, and a search."""

    places: list[Place]
    filters: dict[str, Filter]
    search: str


@st.composite
def _queries(draw: st.DrawFn, texts: st.SearchStrategy[str]) -> _Query:
    """Draw places, and filters and a search often typed as a name is, maybe in other cases."""
    rows = draw(
        st.lists(
            st.tuples(
                texts,
                st.none() | st.sampled_from(_DEPTHS),
                st.none() | st.sampled_from(_DATES),
                st.sampled_from(Kind),
            ),
            max_size=8,
        )
    )
    places = [Place(row, *fields) for row, fields in enumerate(rows, start=1)]
    names = sorted({place.name for place in places})
    if names:
        named = st.sampled_from(names)
        texts = texts | named | named.map(str.swapcase)
    comparison = st.sampled_from(["", "=", "!=", "<", "<=", ">", ">="])
    number = st.sampled_from(_DEPTHS).map(str)
    date = st.sampled_from(_DATES).map(datetime.date.isoformat)
    name_filter = st.builds(
        "{}{}{}".format,
        st.sampled_from(["", "=", "!=", "!", "*"]),
        texts,
        st.sampled_from(["", "*"]),
    )
    filter_texts = st.one_of(
        # text filters half the time: they have the most ways to differ
        st.tuples(st.just("name"), name_filter),
        st.tuples(st.just("name"), name_filter),
        st.tuples(st.just("depth"), st.builds("{}{}".format, comparison, number)),
        st.tuples(st.just("depth"), st.builds("{}..{}".format, number, number)),
        st.tuples(st.just("surveyed"), st.builds("{}{}".format, comparison, date)),
        st.tuples(st.just("surveyed"), st.builds("{}..{}".format, date, date)),
    )
    types = {column.name: column.type for column in ListSource(Place, HEADERS).columns}
    filters = {}
    for column, text in draw(st.lists(filter_texts, max_size=2)):
        with contextlib.suppress(FilterError):  # e.g. an empty text
            filters[column] = parse_filter(text, types[column])
    return _Query(places, filters, draw(texts))


@contextlib.contextmanager
def _sources(
    places: list[Place],
) -> Generator[tuple[SqliteSource, ListSource[Place]], None, None]:
    model = PlacesModel()
    try:
        for place in places:
            model.study.places.add(place)
        listed = ListSource(Place, HEADERS, places, id_field="id")
        columns = [
            SourceColumn(column.name, column.header, column.type) for column in listed.columns
        ]
        yield (
            SqliteSource(
                model.study.places, "SELECT * FROM place", id_column="id", columns=columns
            ),
            listed,
        )
    finally:
        model.close()


# cheap examples, many: a difference needs a few cells and a filter to meet
@settings(max_examples=500)
@given(_queries(_TEXT))
def test_any_filters_and_search_keep_the_rows_a_list_source_keeps(query: _Query) -> None:
    with _sources(query.places) as (sql, listed):
        found, expected = _both(sql, listed, search=query.search, filters=query.filters)
        assert found == expected


# ASCII names alone: SQLite's NOCASE ignores the case of ASCII letters alone
@settings(max_examples=500)
@given(
    _queries(_ASCII_TEXT),
    st.sampled_from(list(HEADERS)),
    st.booleans(),
    st.sampled_from(_READS),
)
def test_any_sort_of_filtered_rows_orders_them_as_a_list_source(
    query: _Query, column: str, descending: bool, reads: str
) -> None:
    sort = Sort(column, descending=descending)
    with _reading(reads), _sources(query.places) as (sql, listed):
        found, expected = _both(sql, listed, sort, query.search, query.filters)
        assert found == expected


def test_cells_read_the_rows_asked_as_their_columns_types(sql: SqliteSource) -> None:
    assert sql.count() == len(PLACES)
    assert sql.cells([3, 2, 99], ["surveyed", "kind", "depth"]) == {
        3: [datetime.date(2023, 6, 1), Kind.LAKE, None],
        2: [None, Kind.HARBOUR, 3.0],
    }


def test_a_column_the_source_does_not_declare_is_refused(sql: SqliteSource) -> None:
    hostile = 'id" FROM place; --'  # a name that would end the query, were it pasted in
    with pytest.raises(ValueError, match="declares none"):
        sql.ordered_ids(Sort(hostile), "", {})
    with pytest.raises(ValueError, match="declares none"):
        sql.ordered_ids(None, "", {hostile: parse_filter("1")})
    with pytest.raises(ValueError, match="declares none"):
        sql.cells([1], [hostile])


def test_a_large_table_reads_the_rows_again_once_its_table_changes(
    model: PlacesModel, sql: SqliteSource
) -> None:
    table = SourceTableView(source=sql, sort_column="depth", sort_descending=True)
    assert table.rows(0, 1) == [(1, ["Lake", "12.5", "2024-01-31", "lake"])]

    model.study.places.add(Place(7, "Deep", 40.0, None, Kind.LAKE))

    assert table.row_count == len(PLACES) + 1
    assert table.rows(0, 1) == [(7, ["Deep", "40.0", "", "lake"])]


def test_the_rows_stay_in_sqlite_python_reading_only_the_ids_and_the_window(
    model: PlacesModel,
) -> None:
    reads: list[str] = []

    class Counted(SqliteSource):
        @override
        def cells(self, ids: Sequence[Any], columns: Sequence[str]) -> dict[Any, list[Any]]:
            reads.append(f"{len(ids)} rows")
            return super().cells(ids, columns)

    with model.study.places.connection() as db:
        db.executemany(
            "INSERT INTO place(name, depth, kind) VALUES (?, ?, 'lake')",
            ((f"p{i}", i / 10) for i in range(20_000)),
        )
    source = Counted(
        model.study.places,
        "SELECT * FROM place",
        id_column="id",
        columns=[SourceColumn("name", "Name"), SourceColumn("depth", "Depth", float)],
    )
    table = SourceTableView(source=source, sort_column="depth")
    table.rows(10_000, 10_010)
    assert table.row_count == 20_000 + len(PLACES)
    assert reads == ["200 rows"]


def test_a_table_s_cells_are_read_while_another_thread_orders_its_rows(
    model: PlacesModel, sql: SqliteSource, monkeypatch: pytest.MonkeyPatch
) -> None:
    started, gate = threading.Event(), threading.Event()

    def slow_regexp(pattern: str, value: Any) -> bool:  # held up, as a slow query is
        started.set()
        gate.wait(10)
        return re.search(pattern, value, re.IGNORECASE) is not None

    monkeypatch.setattr(sqlitemodel, "_regexp", slow_regexp)
    ordered: list[Sequence[Hashable]] = []
    read: list[dict[Any, list[Any]]] = []
    filters = {"name": parse_filter("/^lake$/", str)}
    ordering = threading.Thread(
        target=lambda: ordered.append(list(sql.ordered_ids(None, "", filters)))
    )
    ordering.start()
    assert started.wait(5)

    try:
        # as a job's order would: the table draws its rows meanwhile, the order still held
        reading = threading.Thread(target=lambda: read.append(sql.cells([4], ["name"])))
        reading.start()
        reading.join(5)
        assert read == [{4: ["O'Brien bay"]}]
        model.new()  # New, while the order reads the old study's rows
    finally:
        gate.set()
    ordering.join(5)

    assert ordered == [[1, 5]]


def test_a_table_s_rows_are_read_while_a_write_is_uncommitted(
    model: PlacesModel, sql: SqliteSource, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sqlitemodel, "WAIT_SECONDS", 1.0)  # a reader locked out fails soon
    read: list[tuple[int, dict[Any, list[Any]], Sequence[Hashable]]] = []

    def read_rows() -> None:
        deepest = list(sql.ordered_ids(Sort("depth", descending=True), "", {})[:2])
        read.append((sql.count(), sql.cells([4], ["name"]), deepest))

    # as a job writing many rows in one transaction: it holds the model's connection
    with model.study.places.connection() as db:
        db.execute("PRAGMA cache_size = 10")  # the write spills to the disk
        db.executemany(
            "INSERT INTO place(name, depth, kind) VALUES (?, 99, 'lake')",
            ((f"sea {i}" * 20,) for i in range(5_000)),
        )
        reading = threading.Thread(target=read_rows)
        reading.start()
        reading.join(5)

    assert read == [(len(PLACES), {4: ["O'Brien bay"]}, [1, 5])]  # the rows committed
    assert sql.count() == len(PLACES) + 5_000


def test_reads_reuse_a_connection_and_see_each_write_committed(
    model: PlacesModel, sql: SqliteSource, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[str] = []
    connect = sqlite3.connect

    def counted(database: str, *args: Any, **kwargs: Any) -> sqlite3.Connection:
        opened.append(database)
        connection: sqlite3.Connection = connect(database, *args, **kwargs)
        return connection

    monkeypatch.setattr(sqlite3, "connect", counted)
    table = SourceTableView(source=sql)
    for start in range(len(PLACES)):  # as many reads as a table's windows
        table.rows(start, start + 1)
        table.source = None
        table.source = sql
    assert len(opened) <= 1

    model.study.places.add(Place(7, "Deep", 40.0, None, Kind.LAKE))  # committed: seen at once
    assert sql.count() == len(PLACES) + 1
    assert sql.cells([7], ["name"]) == {7: ["Deep"]}


#: how a large result's ids start: copied in their order into a temporary table
_NUMBERING = "INSERT INTO temp.composeui_ids (id) "


def _plans(model: PlacesModel, order: Callable[[], object]) -> list[str]:
    """Get SQLite's plan of the check of empty cells and each ordered read `order` runs.

    A large result's ids are numbered in a temporary table, a small one's read in one JSON
    text: ``ONE_TEXT_IDS`` set to 0 makes any result with rows a large one.
    """
    queries: list[str] = []
    with model.study.places.reading() as db:  # the pool gives it back to the next read
        db.set_trace_callback(queries.append)
    order()
    with model.study.places.reading() as db:
        db.set_trace_callback(None)
        reads = [
            query.removeprefix(_NUMBERING)
            for query in queries
            if query.startswith(("SELECT EXISTS", _NUMBERING, "SELECT json_group_array"))
            and "composeui_ids" not in query.removeprefix(_NUMBERING)
        ]
        return [
            " ".join(row[-1] for row in db.execute(f"EXPLAIN QUERY PLAN {query}").fetchall())
            for query in reads
        ]


def test_a_sort_reads_its_column_s_index_unless_something_filters_the_rows(
    model: PlacesModel, sql: SqliteSource, monkeypatch: pytest.MonkeyPatch
) -> None:
    # a large result's order: SQLite would sort a small one again in its JSON text
    monkeypatch.setattr(sqlitemodel, "ONE_TEXT_IDS", 0)

    def sort_plans() -> list[str]:
        return _plans(model, lambda: sql.ordered_ids(Sort("depth", descending=True), "", {}))

    # whether a depth is empty, in the index; then the rows with a depth in its order, then
    # the empty ones
    check, *plans = sort_plans()
    assert "place_depth" in check
    assert len(plans) == 2
    assert "place_depth" in plans[0]
    assert "TEMP B-TREE FOR ORDER BY" not in plans[0]
    # no empty depth: one query in the index's order, without a scan for the empty ones
    with model.study.places.connection() as db:
        db.execute("UPDATE place SET depth = 0 WHERE depth IS NULL")
    _check, *plans = sort_plans()
    assert len(plans) == 1
    assert "place_depth" in plans[0]
    assert "TEMP B-TREE FOR ORDER BY" not in plans[0]
    # filtered: reading the table in the index's order would cost more than sorting
    plans = _plans(
        model, lambda: sql.ordered_ids(Sort("depth"), "", {"kind": parse_filter("=lake")})
    )
    assert "place_depth" not in plans[0]


def test_a_check_of_empty_cells_over_its_budget_sorts_the_rows_as_without_it(
    model: PlacesModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sqlitemodel, "ONE_TEXT_IDS", 0)  # each read in a plan of its own
    # a GROUP BY that the check computes again: no empty count, but finding it out costs
    query = "SELECT MIN(id) AS id, name, COUNT(*) AS places FROM place GROUP BY name"
    columns = [SourceColumn("name", "Name"), SourceColumn("places", "Places", int)]
    grouped = SqliteSource(model.study.places, query, id_column="id", columns=columns)

    def sort_plans() -> list[str]:
        return _plans(model, lambda: grouped.ordered_ids(Sort("places"), "", {}))

    # few rows: the check is cheap, then one query
    assert len(sort_plans()) == 2
    # many rows: the check stops at its budget, then the counts and the empty ones apart
    with model.study.places.connection() as db:
        db.executemany(
            "INSERT INTO place(name, kind) VALUES (?, 'lake')", [(f"p{i}",) for i in range(5000)]
        )
    assert len(sort_plans()) == 3
    # each name once: one place each, in the order of their ids
    with model.study.places.connection() as db:
        ids = [row_id for (row_id,) in db.execute("SELECT id FROM place")]
    assert list(grouped.ordered_ids(Sort("places"), "", {})) == sorted(ids)


def test_a_filter_by_a_decimal_keeps_the_rows_a_list_source_keeps(
    sql: SqliteSource, listed: ListSource[Place]
) -> None:
    # e.g. a column of a record whose field is a `Decimal`, compared as SQLite's numbers
    found, expected = _both(sql, listed, filters={"depth": parse_filter(">3", Decimal)})

    assert found == expected


@given(
    st.lists(
        st.sampled_from([None, math.nan, math.inf, -math.inf, -1.5, 0.0, 3.0, 12.5]), max_size=6
    )
)
@example([math.nan, math.inf])  # NaN stored as NULL, an infinity left out: no range
@example([-math.inf, 0.0, 12.5])
def test_a_column_s_range_is_the_range_a_list_source_finds(depths: list[float | None]) -> None:
    places = [
        Place(row, "Lake", depth, None, Kind.LAKE) for row, depth in enumerate(depths, start=1)
    ]
    with _sources(places) as (sql, listed):
        for name in HEADERS:  # the text, the date and the enum have none
            assert sql.column_range(name) == listed.column_range(name), name
            assert sql.lowest_positive(name) == listed.lowest_positive(name), name
