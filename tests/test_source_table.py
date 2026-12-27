"""The large table's view, in core: what it reads from its source, and what it keeps."""

from __future__ import annotations

import enum
import gc
import json
import logging
import threading
import tracemalloc
import weakref
from typing import TYPE_CHECKING, Any, Optional, cast

import attrs
import pytest
from attrs import Factory
from hypothesis import given
from hypothesis import strategies as st
from typing_extensions import override

from composeui.core._views.tables import (
    SOURCE_TABLE_CACHE,
    SOURCE_TABLE_WINDOW,
    SourceTableByPosition,
)
from composeui.core.application import Application
from composeui.core.view import (
    FilterError,
    ListSource,
    MainView,
    SelectionMode,
    SourceColumn,
    SourceTableView,
    child,
    define_view,
)
from tests.growth import growth
from tests.tables import MillionSource

if TYPE_CHECKING:
    from collections.abc import Callable, Hashable, Mapping, Sequence
    from pathlib import Path
    from types import FunctionType

    from composeui.core.view import Filter, Sort


class Kind(enum.Enum):
    PROBE = "probe"
    GAUGE = "gauge"


@attrs.frozen
class Sample:
    name: str
    value: float
    kind: Kind = Kind.PROBE
    note: Optional[float] = None


def _samples(count: int) -> list[Sample]:
    return [
        Sample(f"s{index:04d}", index / 4, Kind.GAUGE if index % 3 == 0 else Kind.PROBE)
        for index in range(count)
    ]


class CountingSource(ListSource[Sample]):
    """A list source that records what a table asks it for."""

    def __init__(self, samples: Sequence[Sample]) -> None:
        super().__init__(
            Sample, {"name": "Name", "value": "Value", "kind": "Kind", "note": "Note"}, samples
        )
        self.orders = 0
        self.read: list[list[Hashable]] = []

    @override
    def ordered_ids(
        self, sort: Optional[Sort], search: str, filters: Mapping[str, Filter]
    ) -> list[Hashable]:
        self.orders += 1
        return super().ordered_ids(sort, search, filters)

    @override
    def cells(self, ids: Sequence[Hashable], columns: Sequence[str]) -> dict[Hashable, list[Any]]:
        self.read.append(list(ids))
        return super().cells(ids, columns)


@pytest.fixture
def source() -> CountingSource:
    return CountingSource(_samples(1000))


@pytest.fixture
def table(source: CountingSource) -> SourceTableView:
    return SourceTableView(source=source)


def test_rows_read_the_windows_of_the_rows_asked_once(
    table: SourceTableView, source: CountingSource
) -> None:
    assert (table.row_count, source.orders) == (1000, 1)
    assert table.headers == ["Name", "Value", "Kind", "Note"]

    assert [row_id for row_id, _cells in table.rows(0, 50)] == list(range(50))
    assert source.read == [list(range(SOURCE_TABLE_WINDOW))]
    # half of it read already: only the next window
    assert len(table.rows(150, 250)) == 100
    assert source.read[1:] == [list(range(SOURCE_TABLE_WINDOW, 2 * SOURCE_TABLE_WINDOW))]
    table.rows(0, 50)
    assert len(source.read) == 2
    assert table.rows(990, 2000)[-1][0] == 999
    assert (table.rows(1000, 1100), table.rows(-5, 0)) == ([], [])


def test_the_rows_read_first_go_once_more_rows_are_read_than_the_cache_keeps() -> None:
    source = CountingSource(_samples(2 * SOURCE_TABLE_CACHE))
    table = SourceTableView(source=source)
    table.rows(0, 1)
    # the next rows, as many as the cache keeps: the first window goes
    table.rows(SOURCE_TABLE_WINDOW, SOURCE_TABLE_WINDOW + SOURCE_TABLE_CACHE)
    assert len(source.read) == 2

    table.rows(0, 1)
    assert source.read[2:] == [list(range(SOURCE_TABLE_WINDOW))]


def test_the_rows_asked_stay_while_the_rows_they_need_more_of_are_read() -> None:
    source = CountingSource(_samples(6 * SOURCE_TABLE_WINDOW))
    table = SourceTableView(source=source)
    table.rows(0, 1)  # the first window: the oldest one kept
    for window in range(2, 6):  # as many rows as the cache keeps
        table.rows(window * SOURCE_TABLE_WINDOW, window * SOURCE_TABLE_WINDOW + 1)

    # rows of the oldest window kept, and of the next one, not read yet
    end = SOURCE_TABLE_WINDOW + 50
    rows = table.rows(SOURCE_TABLE_WINDOW - 50, end)

    assert all(cells[0] != "" for _row_id, cells in rows)


#: a table's rows and the ranges it is asked for: past the cache, so windows go
_MOST_ROWS = SOURCE_TABLE_CACHE + 3 * SOURCE_TABLE_WINDOW


@given(
    st.integers(0, _MOST_ROWS),
    st.lists(
        st.tuples(st.integers(-5, _MOST_ROWS + 5), st.integers(0, 3 * SOURCE_TABLE_WINDOW)),
        min_size=1,
        max_size=12,
    ),
)
def test_rows_read_after_any_others_are_the_rows_a_new_table_reads(
    count: int, asked: list[tuple[int, int]]
) -> None:
    table = SourceTableView(source=CountingSource(_samples(count)))
    for start, length in asked:
        # whatever windows the table keeps, read or let go before
        fresh = SourceTableView(source=CountingSource(_samples(count)))
        assert table.rows(start, start + length) == fresh.rows(start, start + length)


@pytest.mark.parametrize(
    ("id_field", "selected", "kept"),
    [(None, 1, []), ("name", "s0001", ["s0001"])],
)
def test_new_records_clear_a_selection_of_positions_and_keep_one_of_ids(
    id_field: Optional[str], selected: Hashable, kept: list[Hashable]
) -> None:
    source = ListSource(Sample, {"value": "Value"}, _samples(3), id_field=id_field)
    table = SourceTableView(source=source, selection_mode=SelectionMode.MULTIPLE)
    table.selected_ids = [selected]
    emitted: list[Sequence[Any]] = []
    table.selection_changed.connect(emitted.append)

    source.records = _samples(3)

    assert table.selected_ids == kept
    assert emitted == ([] if kept else [[]])


def test_a_study_s_selection_survives_rows_that_replace_a_source_without_rows(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    main_view = SamplesMainView()
    main_view.samples.source = CountingSource(_samples(20))
    main_view.samples.selected_ids = [2, 5]
    path = tmp_path / "samples.json"
    main_view.save_state(path)

    placeholder = CountingSource([])
    reopened = SamplesMainView()
    reopened.samples.source = placeholder
    reopened.load_state(path)
    emitted: list[Sequence[Any]] = []
    reopened.samples.selection_changed.connect(emitted.append)
    placeholder.records = _samples(20)

    assert reopened.samples.selected_ids == [2, 5]
    assert emitted == []
    assert caplog.records == []  # nothing was left out


def test_a_source_of_its_own_clears_the_selection_with_a_new_row_ids_scope() -> None:
    source = ListSource(Sample, {"value": "Value"}, _samples(3), id_field="name")
    table = SourceTableView(source=source)
    table.selected_ids = ["s0001"]

    source.changed.emit()  # the rows changed, the ids still naming the same ones
    assert table.selected_ids == ["s0001"]
    source.row_ids_scope = object()
    source.changed.emit()
    assert table.selected_ids == []


def test_rows_known_by_text_ids_read_as_rows_known_by_numbers() -> None:
    samples = ListSource(Sample, {"value": "Value"}, _samples(3), id_field="name")
    table = SourceTableView(source=samples, sort_column="value", sort_descending=True)

    assert table.rows(0, 2) == [("s0002", ["0.5"]), ("s0001", ["0.25"])]


def test_a_new_language_leaves_the_cells_as_the_source_gives_them() -> None:
    main_view = SamplesMainView()
    table = main_view.samples
    count = 2 * SOURCE_TABLE_CACHE

    def samples() -> list[Sample]:
        return [Sample(main_view.tr("Cancel"), index) for index in range(count)]

    source = ListSource(Sample, {"name": "Name"}, samples())
    table.source = source
    table.rows(0, 1)

    main_view.set_language("fr")

    # the rows read before the change and the others alike, past what the cache keeps
    starts = range(0, count, SOURCE_TABLE_WINDOW)
    assert [table.rows(start, start + 1) for start in (*starts, 0)] == [
        [(start, ["Cancel"])] for start in (*starts, 0)
    ]

    source.records = samples()  # as the app's `retranslate` does
    assert table.rows(0, 1) == [(0, ["Annuler"])]


def test_rows_format_each_column_s_values(source: CountingSource) -> None:
    source.records = [Sample("a", 1.25, Kind.GAUGE, None), Sample("b", 2.0, note=0.5)]
    table = SourceTableView(source=source, column_formats={"value": ".1f", "note": ".0%"})

    assert table.rows(0, 2) == [(0, ["a", "1.2", "gauge", ""]), (1, ["b", "2.0", "probe", "50%"])]
    table.column_formats = {"name": ".1f"}  # a format for numbers: the text as it is
    assert table.rows(0, 1) == [(0, ["a", "1.25", "gauge", ""])]


def test_the_sort_the_search_and_the_filters_read_the_order_again(
    table: SourceTableView, source: CountingSource
) -> None:
    table.rows(0, 10)

    table.sort_column, table.sort_descending = "value", True
    assert table.ids(0, 3) == [999, 998, 997]
    table.search = "s000"
    assert table.ids(0, 20) == [9, 8, 7, 6, 5, 4, 3, 2, 1, 0]
    table.filters = {"value": "<1", "kind": "=gauge"}
    assert (table.ids(0, 20), table.row_count) == ([3, 0], 2)
    table.search = "s000"  # unchanged
    assert source.orders == 5
    # the rows already read, in another order
    assert [row_id for row_id, _cells in table.rows(0, 2)] == [3, 0]
    assert len(source.read) == 1


def test_a_header_s_clicks_sort_ascending_descending_then_as_the_source_gives(
    table: SourceTableView, source: CountingSource
) -> None:
    table.sort_by("kind")
    assert (table.sort_column, table.sort_descending) == ("kind", False)
    assert table.ids(0, 3) == [0, 3, 6]  # "gauge" before "probe", ties in the source's order
    table.sort_by("kind")
    assert (table.sort_column, table.sort_descending) == ("kind", True)
    table.sort_by("value")  # another column: ascending again, the source asked once
    assert (table.sort_column, table.sort_descending, table.ids(0, 2)) == ("value", False, [0, 1])
    assert source.orders == 4
    table.sort_by("value")
    table.sort_by("value")
    assert (table.sort_column, table.sort_descending, table.ids(0, 2)) == (None, False, [0, 1])

    with pytest.raises(ValueError, match="sort by SourceTableView's column 'mass'"):
        table.sort_by("mass")


def test_the_filter_bar_reads_its_count_chips_errors_and_hints_by_column_name(
    table: SourceTableView,
) -> None:
    assert table.count_text == ""  # every row shown
    table.filters = {"value": ">=249.5", "name": "/s09[89]/"}
    assert table.count_text == "2 of 1,000"
    assert table.filter_chip("value") == "Value: >=249.5"
    assert table.filter_chip("name") == "Name matches s09[89]"
    assert table.filter_error("value", "heavy") == '"heavy" isn\'t a number'
    assert table.filter_error("value", "<3") is None
    assert table.filter_takes_pattern("name")
    assert not table.filter_takes_pattern("value")
    assert table.filter_placeholder("value") == ">=20, 18..24"
    with pytest.raises(ValueError, match="filter SourceTableView's column 'mass'"):
        table.filter_error("mass", "1")


def test_turning_off_regular_expressions_hides_their_toggle_in_a_large_table(
    monkeypatch: pytest.MonkeyPatch, table: SourceTableView
) -> None:
    monkeypatch.setenv("COMPOSEUI_FILTER_PATTERNS", "off")
    assert not table.filter_takes_pattern("name")
    assert table.filter_error("name", "/s09/") == "This app doesn't accept regular expressions"
    table.filters = {"name": "s098"}
    assert table.count_text == "10 of 1,000"


def test_the_settings_name_the_source_s_columns(table: SourceTableView) -> None:
    with pytest.raises(ValueError, match="sort by SourceTableView's column 'mass'"):
        table.sort_column = "mass"
    with pytest.raises(ValueError, match="filter SourceTableView's column 'mass'"):
        table.filters = {"mass": ">1"}
    with pytest.raises(FilterError):
        table.filters = {"value": ">heavy"}
    assert (table.sort_column, table.filters) == (None, {})


def test_the_source_s_change_reads_the_order_and_the_rows_again(
    table: SourceTableView, source: CountingSource
) -> None:
    table.rows(0, 10)

    source.records = [*_samples(3), Sample("new", 9.0)]

    assert (table.row_count, source.orders) == (4, 2)
    assert table.rows(3, 4) == [(3, ["new", "9.0", "probe", ""])]
    assert len(source.read) == 2


def test_a_source_s_change_orders_its_table_once_and_keeps_no_table_alive(
    source: CountingSource,
) -> None:
    table = SourceTableView(source=source)
    table.source = source  # again, e.g. as a study opens
    orders = source.orders

    source.changed.emit()
    assert source.orders == orders + 1

    table.source = CountingSource(_samples(3))  # replaced: its change orders no table
    source.changed.emit()
    assert source.orders == orders + 1
    gone = weakref.ref(table)
    del table
    gc.collect()
    assert gone() is None


def test_a_row_gone_from_the_source_shows_empty_cells_until_its_change(
    table: SourceTableView, source: CountingSource
) -> None:
    # gone without a change: as a source read while another thread deletes its rows
    source._set_records(_samples(5))  # noqa: SLF001

    assert table.rows(4, 6) == [(4, ["s0004", "1.0", "probe", ""]), (5, ["", "", "", ""])]


def test_a_new_order_drops_the_selected_rows_it_hides(table: SourceTableView) -> None:
    emitted: list[Sequence[Any]] = []
    table.selection_changed.connect(emitted.append)
    table.selection_mode = SelectionMode.MULTIPLE
    table.selected_ids = [5, 1]

    table.filters = {"value": ">1"}
    assert (table.selected_ids, emitted) == ([5], [[5]])
    table.filters = {"value": ">0.5"}  # still shown: no change
    assert emitted == [[5]]

    with pytest.raises(ValueError, match="a row is selected twice"):
        table.selected_ids = [5, 5]
    table.selected_ids = [5, 9]
    table.selection_mode = SelectionMode.SINGLE
    assert table.selected_ids == [5]
    with pytest.raises(ValueError, match="selects a single row"):
        table.selected_ids = [5, 9]


def test_the_user_s_clicks_select_a_row_or_toggle_rows_saying_so(
    table: SourceTableView,
) -> None:
    emitted: list[Sequence[Any]] = []
    table.selection_changed.connect(emitted.append)
    table.sort_column, table.sort_descending = "value", True

    table.select_at(0)
    table.select_at(0)  # already selected: no change
    table.select_at(1)
    assert (table.selected_ids, emitted) == ([998], [[999], [998]])
    assert table.is_selected(998)
    assert not table.is_selected(999)

    table.selection_mode = SelectionMode.MULTIPLE
    table.select_at(3)
    table.select_at(1)  # selected: removed
    assert table.selected_ids == [996]
    table.select_at(2_000)  # no row there
    assert len(emitted) == 4


def test_a_shift_click_adds_the_rows_from_the_one_selected_last(table: SourceTableView) -> None:
    table.selection_mode = SelectionMode.MULTIPLE
    table.selected_ids = [500]
    table.extend_to(3)  # none selected by the user yet: a click
    table.extend_to(5)
    assert table.selected_ids == [500, 3, 4, 5]
    table.select_at(900)
    table.extend_to(898)  # backwards, rows never read
    assert table.selected_ids == [500, 3, 4, 5, 900, 898, 899]

    table.search = "s0"  # a new order: its positions start no range
    table.extend_to(1)
    assert table.selected_ids[-1] == 1

    table.selected_ids = [3, 1, 9]
    table.select_at(1)  # removed: so is its range
    assert table.selected_ids == [3, 9]
    table.extend_to(4)
    assert table.selected_ids == [9]

    table.selection_mode = SelectionMode.SINGLE
    table.extend_to(7)
    assert table.selected_ids == [7]


def test_a_table_made_with_a_row_selected_twice_is_refused() -> None:
    with pytest.raises(ValueError, match="a row is selected twice"):
        SourceTableView(selection_mode=SelectionMode.MULTIPLE, selected_ids=[1, 1, 2])


def test_a_range_to_a_position_before_the_first_row_stops_at_it(table: SourceTableView) -> None:
    table.selection_mode = SelectionMode.MULTIPLE
    table.select_at(2)
    table.extend_to(-3)
    assert list(table.selected_ids) == [2, 0, 1]
    assert len(table.selected_ids) == 3


def test_a_selection_of_a_million_rows_keeps_its_ends_and_reads_as_a_list() -> None:
    table = SourceTableView(selection_mode=SelectionMode.MULTIPLE)
    table.source = MillionSource()
    emitted: list[Sequence[Any]] = []
    table.selection_changed.connect(emitted.append)
    table.select_at(0)

    # an id each, in a list and a set, took 70 MB
    assert _kept_while(lambda: table.extend_to(999_999)) < 100_000

    assert emitted[-1] is table.selected_ids
    assert (len(table.selected_ids), sum(table.selected_ids)) == (1_000_000, 499_999_500_000)
    assert 999_999 in table.selected_ids
    assert 1_000_000 not in table.selected_ids


def test_a_selection_kept_by_a_new_order_frees_the_order_before() -> None:
    table = SourceTableView(selection_mode=SelectionMode.MULTIPLE)
    source = MillionSource()
    source.size = 200_000
    table.source = source
    table.select_at(3)
    table.extend_to(150_000)
    selected = table.selected_ids
    before = weakref.ref(cast("Any", table)._order)  # noqa: SLF001 (what the memory holds)
    assert 7 in selected

    table.sort_column = "value"
    gc.collect()

    assert table.selected_ids is selected
    assert before() is None


@pytest.mark.parametrize("left", [0, 80_000])
def test_an_order_whose_rows_were_deselected_is_freed(left: int) -> None:
    """The table marks its rows, for a large selection that the app set."""
    table = SourceTableView(selection_mode=SelectionMode.MULTIPLE)
    source = MillionSource()
    source.size = 200_000
    table.source = source
    table.selected_ids = list(range(150_000))
    positions = cast("Any", table)
    assert positions._is_selected_at(9)  # noqa: SLF001 (as a renderer shows the row)
    table.select_at(left)
    table.extend_to(149_999)
    assert len(table.selected_ids) == left
    before = weakref.ref(positions._order)  # noqa: SLF001 (what the memory holds)

    table.sort_column = "value"
    gc.collect()

    assert before() is None


def test_ctrl_c_copies_the_selected_rows_as_shown_tab_separated(
    table: SourceTableView, source: CountingSource
) -> None:
    assert table.selection_text() == ""
    source.records = [
        Sample("a\tb", 1.25, Kind.GAUGE, None),
        Sample("multi\nline", 2.0),
        Sample("c", 3.0),
    ]
    table.column_formats = {"value": ".1f"}
    table.selection_mode = SelectionMode.MULTIPLE
    table.selected_ids = [2, 0]
    table.sort_column, table.sort_descending = "value", True
    reads = len(source.read)

    # in their order, as shown, a tab in a cell a space
    assert table.selection_text() == "c\t3.0\tprobe\t\na b\t1.2\tgauge\t"
    assert len(source.read) == reads + 1  # one read, outside the table's cache
    table.selected_ids = [1]
    assert table.selection_text() == "multi line\t2.0\tprobe\t"


def test_an_export_gives_the_rows_shown_as_csv_their_values_in_full(
    table: SourceTableView, source: CountingSource, tmp_path: Path
) -> None:
    source.records = [
        Sample('a, "b"', 1.25, Kind.GAUGE, None),
        Sample("multi\nline", 2.0, note=0.1),
        Sample("hidden", 3.0),
        *_samples(SOURCE_TABLE_WINDOW + 1),
    ]
    table.column_formats = {"value": ".1f"}
    table.filters = {"name": "!hidden"}
    table.sort_column = "value"
    reads = len(source.read)
    chunks = table.csv_chunks()
    lines = next(chunks).splitlines() + next(chunks).splitlines()

    # a new order once the export started: the export keeps its own
    table.sort_descending = True
    lines += "".join(chunks).splitlines()

    assert lines[:8] == [
        "Name,Value,Kind,Note",
        "s0000,0.0,gauge,",
        "s0001,0.25,probe,",
        "s0002,0.5,probe,",
        "s0003,0.75,gauge,",
        "s0004,1.0,probe,",
        '"a, ""b""",1.25,gauge,',  # quoted; not as `column_formats` shows it
        "s0005,1.25,probe,",
    ]
    assert len(lines) == 1 + SOURCE_TABLE_WINDOW + 3 + 1  # the line break quoted too
    assert len(set(lines)) == len(lines)  # each row once
    assert lines[-1] == f"s{SOURCE_TABLE_WINDOW:04d},{SOURCE_TABLE_WINDOW / 4},probe,"
    assert '"multi\nline",2.0,probe,0.1' in "\n".join(lines)
    assert all(len(ids) <= SOURCE_TABLE_WINDOW for ids in source.read[reads:])

    table.export_csv(tmp_path / "rows.csv")  # not in an app: written at once
    assert (tmp_path / "rows.csv").read_text(encoding="utf-8").startswith("Name,Value,")


def test_an_export_that_fails_partway_leaves_no_file(tmp_path: Path) -> None:
    class Failing(CountingSource):
        """Its second window of cells can't be read, e.g. its database closed meanwhile."""

        @override
        def cells(
            self, ids: Sequence[Hashable], columns: Sequence[str]
        ) -> dict[Hashable, list[Any]]:
            if len(self.read) > 0:
                msg = "Cannot operate on a closed database."
                raise RuntimeError(msg)
            return super().cells(ids, columns)

    table = SourceTableView(source=Failing(_samples(2 * SOURCE_TABLE_WINDOW)))
    path = tmp_path / "rows.csv"

    with pytest.raises(RuntimeError, match="closed database"):
        table.export_csv(path)

    assert not path.exists()  # not a part of the rows looking whole


def test_a_new_source_drops_the_settings_of_columns_it_does_not_have(
    source: CountingSource,
) -> None:
    # set before any source, which takes any column: an app's, or a study's
    table = SourceTableView(filters={"gone": ">3", "value": ">1"}, sort_column="gone")

    table.source = source

    assert (table.filters, table.sort_column) == ({"value": ">1"}, None)
    by_position = SourceTableByPosition(table)
    by_position.add_filter(0, "s00")  # as the bar's Add: the other filters stay
    assert table.filters == {"value": ">1", "name": "s00"}


class _WideSource(CountingSource):
    """A source of no rows, and of `width` columns."""

    def __init__(self, width: int) -> None:
        super().__init__([])
        self._wide = tuple(SourceColumn(f"c{index}", f"Column {index}") for index in range(width))

    @property
    @override
    def columns(self) -> Sequence[SourceColumn]:
        return self._wide


def test_a_filter_bar_of_every_column_builds_in_a_time_that_grows_with_the_columns() -> None:
    def build(width: int) -> Callable[[], object]:
        table = SourceTableView(source=_WideSource(width))
        names = table.column_names
        by_position = SourceTableByPosition(table)

        def bar() -> None:
            assert by_position.bar_columns(names)[-1] == (width - 1, f"Column {width - 1}")

        return bar

    # each column's header found among all the headers, translated, grows with their square
    assert growth(build, 300) < 8


def test_a_double_click_activates_the_row_at_its_position(table: SourceTableView) -> None:
    activated: list[Any] = []
    table.row_activated.connect(activated.append)
    table.sort_column, table.sort_descending = "value", True

    table.activate_at(2)
    table.activate_at(5_000)  # no row there

    assert activated == [997]


def test_a_new_source_s_rows_replace_the_old_one_s(
    table: SourceTableView, source: CountingSource
) -> None:
    table.rows(0, 10)
    other = CountingSource(_samples(3))

    table.source = other
    source.records = _samples(7)  # the old source: no longer read

    assert table.row_count == 3
    assert source.orders == 1
    assert other.read == []
    assert len(table.rows(0, 10)) == 3


def _kept_while(change: Callable[[], object]) -> int:
    """Measure the memory that `change` allocates and keeps, on this thread alone.

    `tracemalloc` counts every thread's allocations: keep those whose traceback passes
    through `change`'s line, which no thread left by another test runs.
    """
    code = cast("FunctionType", change).__code__
    tracemalloc.start(16)  # deep enough to reach `change`'s frame, about 10 frames up
    try:
        change()
        snapshot = tracemalloc.take_snapshot()
    finally:
        tracemalloc.stop()
    line = tracemalloc.Filter(
        inclusive=True,
        filename_pattern=code.co_filename,
        lineno=code.co_firstlineno,
        all_frames=True,
    )
    return sum(trace.size for trace in snapshot.filter_traces([line]).traces)


def test_a_million_rows_keep_their_ids_alone_and_read_a_window() -> None:
    source = MillionSource()
    table = SourceTableView()
    kept = _kept_while(lambda: setattr(table, "source", source))

    # 8 bytes an id, in an array: a list of a million integers takes about 36 MB
    assert kept < 9_000_000
    assert table.rows(500_010, 500_012) == [
        (500_010, ["1000020", "250005.0"]),
        (500_011, ["1000022", "250005.5"]),
    ]
    assert len(source.read) == SOURCE_TABLE_WINDOW


@define_view
class SamplesMainView(MainView):
    samples: SourceTableView = child(SourceTableView, selection_mode=SelectionMode.MULTIPLE)


@define_view
class _OneSampleMainView(MainView):
    """The samples' main view of an app whose table selects one row."""

    samples: SourceTableView = child(SourceTableView, selection_mode=SelectionMode.SINGLE)


def test_a_study_opens_without_the_filters_and_rows_that_the_table_no_longer_takes(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    main_view = SamplesMainView()
    main_view.samples.source = CountingSource(_samples(20))
    main_view.samples.selected_ids = [5, 2]
    path = tmp_path / "samples.json"
    main_view.save_state(path)
    data = json.loads(path.read_text())
    views = data["views"]["samples"]
    views["selected_ids"] = [5, 5, 2]
    views["filters"] = {"name": "s00", "gone": "x"}  # a column that the source no longer has
    # a file without the mode, such as one saved before the table saved it: the table takes
    # the app's, which now selects one row
    del views["selection_mode"]
    path.write_text(json.dumps(data))

    reopened = _OneSampleMainView()
    reopened.samples.source = CountingSource(_samples(20))
    with caplog.at_level(logging.WARNING, logger="COMPOSEUI_VIEW"):
        reopened.load_state(path)
    assert reopened.samples.selected_ids == [5]
    assert reopened.samples.filters == {"name": "s00"}
    assert sorted(r.message for r in caplog.records) == [
        "Cannot restore SourceTableView's filter on 'gone': the table doesn't take it",
        "Cannot restore all of SourceTableView.selected_ids: 1 of the 3 saved are kept",
    ]


def test_a_study_opens_without_its_regular_expressions_when_they_are_turned_off(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    main_view = SamplesMainView()
    main_view.samples.source = CountingSource(_samples(20))
    main_view.samples.filters = {"name": " /s00(1|2)/ ", "kind": "=gauge"}
    path = tmp_path / "samples.json"
    main_view.save_state(path)

    monkeypatch.setenv("COMPOSEUI_FILTER_PATTERNS", "off")
    reopened = SamplesMainView()
    reopened.samples.source = CountingSource(_samples(20))
    reopened.load_state(path)
    assert reopened.samples.filters == {"kind": "=gauge"}


def test_a_study_drops_the_filters_that_its_source_no_longer_takes(tmp_path: Path) -> None:
    main_view = SamplesMainView()
    main_view.samples.source = CountingSource(_samples(20))
    main_view.samples.filters = {"kind": "=gauge"}
    path = tmp_path / "samples.json"
    main_view.save_state(path)
    data = json.loads(path.read_text())
    filters = {"value": ">warm", "mass": ">1", "kind": "=gauge"}
    data["views"]["samples"]["filters"] = filters
    path.write_text(json.dumps(data))

    reopened = SamplesMainView()
    reopened.samples.source = CountingSource(_samples(20))
    reopened.load_state(path)
    assert reopened.samples.filters == {"kind": "=gauge"}


def test_a_study_saves_the_settings_and_the_selection_never_the_rows(tmp_path: Path) -> None:
    main_view = SamplesMainView()
    main_view.samples.source = CountingSource(_samples(20))
    main_view.samples.sort_column, main_view.samples.sort_descending = "value", True
    main_view.samples.filters = {"kind": "=gauge"}
    main_view.samples.search = "s001"
    main_view.samples.selected_ids = [18, 3]
    path = tmp_path / "samples.json"

    main_view.save_state(path)

    assert "s0018" not in path.read_text()
    reopened = SamplesMainView()
    reopened.samples.source = CountingSource(_samples(20))
    reopened.load_state(path)
    assert reopened.samples.search == "s001"
    assert reopened.samples.ids(0, 3) == [18, 15, 12]
    assert reopened.samples.selected_ids == [18, 3]


def test_a_table_without_a_source_exports_no_row(tmp_path: Path) -> None:
    path = tmp_path / "rows.csv"

    SourceTableView().export_csv(path)

    assert path.read_text(encoding="utf-8") == ""


class _NarrowedSource(CountingSource):
    """A source whose columns narrow as it changes: e.g. a query reading fewer since."""

    def __init__(self, samples: Sequence[Sample]) -> None:
        super().__init__(samples)
        self.width = 4

    @property
    @override
    def columns(self) -> Sequence[SourceColumn]:
        return super().columns[: self.width]


def test_a_filter_on_a_column_the_source_no_longer_has_filters_nothing() -> None:
    source = _NarrowedSource(_samples(10))
    table = SourceTableView(source=source)
    table.filters = {"value": ">1"}
    filtered = table.row_count

    source.width = 1  # its name only
    source.changed.emit()

    assert (filtered, table.row_count) == (5, 10)


@define_view
class _ExportMainView(MainView):
    app_title = "Export"
    extension = ".export"

    samples: SourceTableView = Factory(SourceTableView)


class _GatedCellsSource(CountingSource):
    """A source whose cells, read in a job, wait for `gate`: an export still writing."""

    def __init__(self, samples: Sequence[Sample]) -> None:
        super().__init__(samples)
        self.gate = threading.Event()

    @override
    def cells(self, ids: Sequence[Hashable], columns: Sequence[str]) -> dict[Hashable, list[Any]]:
        if threading.current_thread() is not threading.main_thread():
            self.gate.wait(10)
        return super().cells(ids, columns)


def test_an_export_canceled_partway_leaves_no_file(tmp_path: Path) -> None:
    view = Application(build_main_view=_ExportMainView).main_view
    source = _GatedCellsSource(_samples(2 * SOURCE_TABLE_WINDOW))
    view.samples.source = source
    path = tmp_path / "rows.csv"
    path.write_text("the last export", encoding="utf-8")
    view.status_bar.show_message("Ready")

    view.samples.export_csv(path)  # in a job, waiting at its first window of cells
    view.jobs.cancel()  # e.g. New, Open, or closing the app
    source.gate.set()
    view.jobs.wait()

    # the last export as it was, no part of the new one beside it, and nothing said
    assert path.read_text(encoding="utf-8") == "the last export"
    assert [file.name for file in tmp_path.iterdir()] == ["rows.csv"]
    assert view.status_bar.message == "Ready"


def test_an_export_in_an_app_says_where_it_wrote_or_why_it_could_not(tmp_path: Path) -> None:
    view = Application(build_main_view=_ExportMainView).main_view
    view.samples.source = CountingSource(_samples(3))

    view.samples.export_csv(tmp_path / "rows.csv")  # in a job
    view.jobs.wait()
    assert view.status_bar.message == "Exported 3 rows to rows.csv."

    view.samples.export_csv(tmp_path / "missing" / "rows.csv")
    view.jobs.wait()
    assert view.notification.message.startswith("Can't export to rows.csv: [Errno 2]")


def test_a_callback_of_ordered_reads_the_new_order(source: CountingSource) -> None:
    table = SourceTableView(source=source)
    counts: list[int] = []
    table.ordered.connect(lambda: counts.append(table.row_count))

    table.search = "s001"
    table.filters = {"kind": "=gauge"}
    table.sort_by("value")
    source.records = [*source.records, Sample("s0010x", 0.5, Kind.GAUGE)]  # emits changed

    assert counts == [10, 3, 3, 4]
