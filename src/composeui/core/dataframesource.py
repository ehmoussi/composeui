"""A dataframe's rows in a large table, a chart or a map: pandas, Polars, PyArrow, lazy...

`narwhals` reads each library's frame through one API, so the library sorts and filters the
rows with its own expressions, never row by row in Python.
"""

from __future__ import annotations

import array
import datetime
import decimal
import math
import operator
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, NamedTuple, Optional, Union

import attrs

from composeui.core._views.graphics import MAP_POINT_RADIUS
from composeui.core._views.mapareas import MAP_LATITUDE_LIMIT
from composeui.core._views.tables import ColumnKind, column_kind, has_range
from composeui.core.model import RefusedError
from composeui.core.signal import SignalNoArgs
from composeui.core.view import FilterOperator, MapMarker, MapPoint, Series, SourceColumn

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Hashable, Iterator, Mapping, Sequence

    import narwhals.stable.v2 as nw
    from narwhals.stable.v2.typing import IntoFrame

    from composeui.core.sqlitemodel import CSVSqliteTable, Parameters, _CSVField
    from composeui.core.view import Filter, Sort

__all__ = ["DataFrameSource", "fill_from_frame", "points_of", "series_of"]

#: the column of the rows' ids added to a frame without an `id_column`
ROW_ID = "__composeui_id"
_EMPTY_KEY = "__composeui_empty"
_SORT_KEY = "__composeui_key"
#: the rows' ids in `cells`, apart from the id column that a column may show too
_CELL_ID_KEY = "__composeui_cell_id"
#: a frame's row positions, which break a sort's ties when the ids aren't them
_POSITION_KEY = "__composeui_position"

_TEXT_OPERATORS = (
    FilterOperator.CONTAINS,
    FilterOperator.NOT_CONTAINS,
    FilterOperator.TEXT_EQUAL,
    FilterOperator.TEXT_NOT_EQUAL,
    FilterOperator.STARTS_WITH,
    FilterOperator.ENDS_WITH,
)


def _python_type(dtype: Any) -> Any:
    """Get the Python type of a column's values, which sets how it sorts and filters."""
    from composeui.core._narwhals import nw

    if dtype.is_integer():
        return int
    if dtype.is_numeric():  # a float or a decimal
        return float
    for frame_type, python_type in (
        (nw.Boolean, bool),
        (nw.Datetime, datetime.datetime),
        (nw.Date, datetime.date),
        (nw.Duration, datetime.timedelta),
    ):
        if dtype == frame_type:
            return python_type
    return str  # a text, a category, or a type shown as its text


class DataFrameSource:
    """A `TableSource` of a dataframe's rows, which a large table reads a window at a time.

    Build it with any frame `narwhals` reads (pandas, Polars, PyArrow, a Polars
    ``LazyFrame``...) and the headers by column: ``DataFrameSource(frame, {"lat":
    T("Latitude")})``, every column under its name without them. A row's id is its
    position in the frame, or its `id_column` when it has one: a lazy frame needs one, its
    rows having no position of their own. Assign a new `frame` to change the rows, which
    emits `changed`: it must hold the same columns, whose types may differ. New rows without
    an `id_column` clear a table's selection, as a position doesn't say which row it was.

    The frame's library sorts and filters. A text compares in lower case, which isn't
    Python's ``casefold`` ("ß" doesn't find "SS"), and a ``/regex/`` is in the library's
    syntax (Rust's ``regex`` for Polars, ``re`` for pandas, RE2 for PyArrow). Equal cells, and
    the rows unsorted, keep the frame's order; a lazy frame's equal cells are in the order of
    their ids.
    """

    def __init__(
        self,
        frame: IntoFrame,
        headers: Optional[Mapping[str, str]] = None,
        *,
        id_column: Optional[str] = None,
    ) -> None:
        self._id_column = id_column
        self._changed = SignalNoArgs()
        self._native = frame
        self._frame = self._wrapped(frame)
        self.row_ids_scope = self._new_row_ids_scope()
        names = self._frame.collect_schema() if headers is None else headers
        self._columns = self._read_columns(
            self._frame, {name: name if headers is None else headers[name] for name in names}
        )

    def _read_columns(
        self, frame: Union[nw.DataFrame[Any], nw.LazyFrame[Any]], headers: Mapping[str, str]
    ) -> dict[str, SourceColumn]:
        """Get the columns of `headers` with their types in `frame`, which must hold them."""
        schema = frame.collect_schema()
        id_columns = [] if self._id_column is None else [self._id_column]
        for name in [*headers, *id_columns]:
            if name not in schema:
                msg = f"Cannot build a DataFrameSource: the frame has no column {name!r}."
                raise ValueError(msg)
        return {
            name: SourceColumn(name, header, self._type_of(frame, name, schema[name]))
            for name, header in headers.items()
            if name != ROW_ID
        }

    @property
    def columns(self) -> Sequence[SourceColumn]:
        return tuple(self._columns.values())

    @property
    def changed(self) -> SignalNoArgs:
        return self._changed

    @property
    def frame(self) -> IntoFrame:
        """Get the frame given, in its own library."""
        return self._native

    @frame.setter
    def frame(self, frame: IntoFrame) -> None:
        wrapped = self._wrapped(frame)
        # the same columns, for the headers that a table shows; their types can differ
        columns = self._read_columns(
            wrapped, {column.name: column.header for column in self._columns.values()}
        )
        self._native, self._frame, self._columns = frame, wrapped, columns
        self.row_ids_scope = self._new_row_ids_scope()
        self._changed.emit()

    @property
    def _id(self) -> str:
        return ROW_ID if self._id_column is None else self._id_column

    @staticmethod
    def _type_of(frame: Union[nw.DataFrame[Any], nw.LazyFrame[Any]], name: str, dtype: Any) -> Any:
        """Get a column's Python type: pandas holds decimals as objects, so read the values."""
        from composeui.core._narwhals import nw

        if dtype == nw.Object and isinstance(frame, nw.DataFrame):
            values = frame.get_column(name).drop_nulls().to_list()
            if all(isinstance(value, decimal.Decimal) for value in values):
                return decimal.Decimal
        return _python_type(dtype)

    def _new_row_ids_scope(self) -> Optional[object]:
        """Get what a table compares to tell that the ids now name other rows, if they can."""
        return None if self._id_column is not None else object()

    def _wrapped(self, frame: IntoFrame) -> Union[nw.DataFrame[Any], nw.LazyFrame[Any]]:
        from composeui.core._narwhals import nw

        wrapped = nw.from_native(frame)
        if self._id_column is not None:
            return wrapped
        if isinstance(wrapped, nw.LazyFrame):
            msg = "Cannot build a DataFrameSource of a lazy frame without an id_column."
            raise TypeError(msg)
        return wrapped.with_row_index(ROW_ID)

    def count(self) -> int:
        from composeui.core._narwhals import nw

        return int(_collected(self._frame.select(nw.len())).item())

    def ordered_ids(
        self, sort: Optional[Sort], search: str, filters: Mapping[str, Filter]
    ) -> Sequence[Hashable]:
        """Get the ids as `TableSource.ordered_ids` says: integer ids in an `array`.

        Positions, and the ids of an integer column that has no null and that 64 signed bits
        hold, come in an `array`. With NumPy installed, they read in one block, not as Python
        objects. Other ids come in a list.
        """
        from composeui.core._narwhals import nw

        for name in [*filters, *([] if sort is None else [sort.column])]:
            self._column(name)
        # the frame once: in a job, the main thread may assign a new one meanwhile
        frame = self._frame
        schema = frame.collect_schema()
        without_text = {name for name, dtype in schema.items() if dtype in (nw.List, nw.Array)}
        if sort is not None and sort.column in without_text:
            sort = None
        filters = {name: value for name, value in filters.items() if name not in without_text}
        conditions = [
            self._condition(
                frame, self._column(name), row_filter, getattr(schema[name], "time_zone", None)
            )
            for name, row_filter in filters.items()
        ]
        needle = search.strip()
        if needle != "":
            names = [
                name
                for name, column in self._columns.items()
                if column_kind(column.type) is ColumnKind.TEXT and name not in without_text
            ]
            if len(names) == 0:
                return []  # no text column holds it, as a `ListSource` finds
            conditions.append(
                nw.any_horizontal(
                    *(
                        _text(name).str.contains(_lowered(frame, name, needle), literal=True)
                        for name in names
                    ),
                    ignore_nulls=True,
                )
            )
        if len(conditions) > 0:
            frame = frame.filter(*conditions)
        if sort is None:
            ordered = frame.select(self._id)
        else:
            column = self._column(sort.column)
            is_text = column_kind(column.type) is ColumnKind.TEXT
            cell = nw.col(column.name)
            text = _as_text(cell)
            empty = cell.is_null() | (text == "") if is_text else cell.is_null()
            # an empty text's key is null, as a missing one's: the empty cells in the
            # frame's order, "" sorting before null otherwise
            key = nw.when(text != "").then(text.str.to_lowercase()) if is_text else cell
            tie = self._id
            if self._id_column is not None and isinstance(frame, nw.DataFrame):
                frame, tie = frame.with_row_index(_POSITION_KEY), _POSITION_KEY
            ordered = (
                frame.select(
                    *dict.fromkeys((self._id, tie)),
                    empty.alias(_EMPTY_KEY),
                    key.alias(_SORT_KEY),
                )
                # the empty cells last in both orders, equal cells in the frame's order
                .sort(
                    _EMPTY_KEY,
                    _SORT_KEY,
                    tie,
                    descending=[False, sort.descending, False],
                    nulls_last=True,
                )
                .select(self._id)
            )
        return _ids(_collected(ordered).get_column(self._id))

    def cells(self, ids: Sequence[Hashable], columns: Sequence[str]) -> dict[Hashable, list[Any]]:
        from composeui.core._narwhals import nw

        names = [self._column(name).name for name in columns]
        frame = self._frame
        if isinstance(frame, nw.DataFrame) and self._id_column is None:
            # the ids are the rows' positions: read those rows alone, rather than compare
            # each row's id with them
            count = len(frame)
            positions = sorted(
                {row_id for row_id in ids if type(row_id) is int and 0 <= row_id < count}
            )
            frame = frame[positions, :]
        else:
            frame = frame.filter(nw.col(self._id).is_in(list(ids)))
        rows = _collected(frame.select(nw.col(self._id).alias(_CELL_ID_KEY), *names))
        return {
            _python_value(row[0]): [_python_value(value) for value in row[1:]]
            for row in rows.iter_rows()
        }

    def column_range(self, name: str) -> Optional[tuple[float, float]]:
        """Get the lowest and the highest finite number of a column of numbers, or None.

        The frame's library computes them, NaN and infinities left out.
        """
        from composeui.core._narwhals import nw

        if not has_range(self._column(name).type):
            return None
        frame, cell = self._frame, nw.col(name)
        if frame.collect_schema()[name].is_float():
            frame = frame.filter(cell.is_finite())
        ends = _collected(frame.select(cell.min(), cell.max().alias(_SORT_KEY))).row(0)
        low, high = (_python_value(end) for end in ends)  # pandas' NA: None
        if low is None:
            return None
        return float(low), float(high)

    def lowest_positive(self, name: str) -> Optional[float]:
        """Get the lowest finite number over 0 of a column of numbers, or None.

        The frame's library computes it.
        """
        from composeui.core._narwhals import nw

        if not has_range(self._column(name).type):
            return None
        frame, cell = self._frame, nw.col(name)
        if frame.collect_schema()[name].is_float():
            frame = frame.filter(cell.is_finite())
        low = _python_value(_collected(frame.filter(cell > 0).select(cell.min())).row(0)[0])
        return None if low is None else float(low)

    def _column(self, name: str) -> SourceColumn:
        column = self._columns.get(name)
        if column is None:
            msg = f"Cannot read the column {name!r} of a DataFrameSource: it has none so."
            raise ValueError(msg)
        return column

    @staticmethod
    def _condition(
        frame: Union[nw.DataFrame[Any], nw.LazyFrame[Any]],
        column: SourceColumn,
        row_filter: Filter,
        time_zone: Optional[str],
    ) -> nw.Expr:
        """Get the expression of `row_filter` on `column`, as `Filter.matches` reads a cell.

        An empty cell's text is "", and it fails a comparison. `time_zone` is the column's.
        """
        from composeui.core._narwhals import nw

        cell = nw.col(column.name)
        operator, value = row_filter.operator, row_filter.value
        if operator is FilterOperator.EMPTY:
            if column_kind(column.type) is ColumnKind.TEXT:
                return cell.is_null() | (cell.cast(nw.String) == "")
            return cell.is_null()
        if operator in _TEXT_OPERATORS:
            typed = value if row_filter.typed is None else row_filter.typed
            return _text_condition(
                _text(column.name), operator, _lowered(frame, column.name, typed)
            )
        if operator is FilterOperator.MATCHES:
            text = _as_text(cell)
            return text.str.contains(f"(?i){value.pattern}")
        within = _within_limits(row_filter, frame.collect_schema()[column.name])
        if isinstance(within, bool):
            return ~cell.is_null() & nw.lit(within)
        row_filter = within
        if operator is FilterOperator.RANGE:
            on_one_clock, lower = _on_one_clock(cell, row_filter.value, time_zone)
            _, upper = _on_one_clock(cell, row_filter.upper, time_zone)
            compared = on_one_clock.is_between(lower, upper)
        else:
            on_one_clock, compared_value = _on_one_clock(cell, row_filter.value, time_zone)
            compared = _comparison(on_one_clock, operator, compared_value)
        # an empty cell fails, though pandas' NaN differs from any value
        return ~cell.is_null() & compared


def series_of(frame: IntoFrame, x: str, y: str, *, name: Optional[str] = None) -> Series:
    """Make a chart's line of a frame's columns `x` and `y`, under `name`, else `y`.

    The rows missing either value are left out, in the frame's order otherwise.
    """
    from composeui.core._narwhals import nw

    rows = _collected(nw.from_native(frame).select(x, y).drop_nulls())
    return Series.line(
        y if name is None else name, rows.get_column(x).to_list(), rows.get_column(y).to_list()
    )


def points_of(  # noqa: PLR0913 (a column's name for each part of a point)
    frame: IntoFrame,
    latitude: str,
    longitude: str,
    *,
    value: Optional[str] = None,
    radius: Optional[str] = None,
    text: Optional[str] = None,
    key: Optional[str] = None,
) -> list[MapPoint]:
    """Get a map's points of a frame's columns `latitude` and `longitude`, in degrees.

    The rows missing either coordinate, or out of a Web Mercator map (see `MapPoint`), are
    left out. With `value`, `radius`, `text` or `key`, the names of columns, each point is a
    `MapMarker` of its row's value, which the map colors, its radius, in pixels, its text on
    hover, and its key, which names it in `MapView.selected_keys`. A missing value takes no color
    of the scale, a missing radius is the default one, a missing text shows none, and a point of a
    missing key can't be selected. A text that isn't a string shows as `str` writes it.
    """
    from composeui.core._narwhals import nw

    # a column once, though it gives the value and the radius
    columns = list(dict.fromkeys(name for name in (value, radius, text, key) if name is not None))
    rows = _collected(
        nw.from_native(frame)
        .select(latitude, longitude, *columns)
        .drop_nulls(subset=[latitude, longitude])
        .filter(
            nw.col(latitude).is_between(-MAP_LATITUDE_LIMIT, MAP_LATITUDE_LIMIT),
            nw.col(longitude).is_between(-180, 180),
        )
    )
    if not columns:
        return [MapPoint(latitude=row[0], longitude=row[1]) for row in rows.iter_rows()]
    value_index = None if value is None else 2 + columns.index(value)
    radius_index = None if radius is None else 2 + columns.index(radius)
    text_index = None if text is None else 2 + columns.index(text)
    key_index = None if key is None else 2 + columns.index(key)
    return [
        MapMarker(
            latitude=row[0],
            longitude=row[1],
            value=None if value_index is None else row[value_index],
            radius=_point_radius(None if radius_index is None else row[radius_index]),
            text=_point_text(None if text_index is None else row[text_index]),
            key=None if key_index is None else _point_key(row[key_index]),
        )
        for row in rows.iter_rows()
    ]


def _point_radius(value: Optional[float]) -> float:
    """Get a point's radius, the default one for a missing value: None, or pandas' NaN."""
    return MAP_POINT_RADIUS if value is None or math.isnan(value) else value


def _point_text(value: object) -> str:
    """Get a point's text on hover: none for a missing value, None or pandas' NaN."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return ""
    return value if isinstance(value, str) else str(value)


def _point_key(value: Any) -> Any:
    """Get a point's key, None for a missing one: pandas holds integers as floats beside one."""
    if isinstance(value, float):
        if math.isnan(value):
            return None
        return int(value) if value.is_integer() else value  # refused by `MapMarker`
    return value


def _lowered(frame: Union[nw.DataFrame[Any], nw.LazyFrame[Any]], name: str, text: str) -> str:
    """Get `text` in lower case as the library of `frame` lowers a cell of its column `name`.

    Python's `str.casefold` would make "Straße" "strasse", and PyArrow lowers "İ" to "i",
    where Python's `str.lower` makes it "i̇": the text would not find its own cell. A
    pandas column lowers by its type: with PyArrow in a "string[pyarrow]" one.
    """
    from composeui.core._narwhals import nw

    if isinstance(frame, nw.DataFrame):
        # in place of the column's first text, so that it is lowered by the column's type
        first = frame.head(1).select(_as_text(nw.col(name))).get_column(name)
        if len(first) == 1:
            return str(first.scatter(0, text).str.to_lowercase().item(0))
    try:
        texts = nw.new_series("", [text], nw.String(), backend=frame.implementation)
    except ValueError:  # pragma: no cover (a lazy-only library, which tests don't install)
        return text.lower()
    return str(texts.str.to_lowercase().item())


def _text(name: str) -> nw.Expr:
    """Get a cell's text in lower case, an empty cell's being ""."""
    from composeui.core._narwhals import nw

    return _as_text(nw.col(name)).str.to_lowercase()


def _as_text(cell: nw.Expr) -> nw.Expr:
    """Get a cell's text, an empty cell's being "": pandas casts it to "None" or "nan"."""
    from composeui.core._narwhals import nw

    # not `otherwise`: in `narwhals.stable.v2` it returns an `Expr` of the unstable API
    return nw.when(~cell.is_null()).then(cell.cast(nw.String)).fill_null("")


def _text_condition(text: nw.Expr, operator: FilterOperator, value: str) -> nw.Expr:
    if operator is FilterOperator.CONTAINS:
        return text.str.contains(value, literal=True)
    if operator is FilterOperator.NOT_CONTAINS:
        return ~text.str.contains(value, literal=True)
    if operator is FilterOperator.TEXT_EQUAL:
        return text == value
    if operator is FilterOperator.TEXT_NOT_EQUAL:
        return text != value
    if operator is FilterOperator.STARTS_WITH:
        return text.str.starts_with(value)
    return text.str.ends_with(value)


def _int_limits(dtype: Any) -> tuple[int, int]:
    """Get the lowest and the highest int that the frame's library compares with `dtype`."""
    from composeui.core._narwhals import nw

    if dtype in (nw.UInt64, nw.UInt128):
        return 0, (1 << (64 if dtype == nw.UInt64 else 128)) - 1
    bits = 128 if dtype == nw.Int128 else 64
    return -(1 << (bits - 1)), (1 << (bits - 1)) - 1


def _within_limits(row_filter: Filter, dtype: Any) -> Union[Filter, bool]:
    """Get `row_filter` with ints that `dtype` holds: a library fails on another one.

    Or whether each cell of the column passes it, when the ints asked are past all of them.
    """
    value, upper = row_filter.value, row_filter.upper
    if not isinstance(value, int):
        return row_filter
    lowest, highest = _int_limits(dtype)
    if row_filter.operator is FilterOperator.RANGE:
        if value > highest or upper < lowest:
            return False
        return attrs.evolve(row_filter, value=max(value, lowest), upper=min(upper, highest))
    if lowest <= value <= highest:
        return row_filter
    return bool(_comparison(0, row_filter.operator, value))  # as for any cell


def _on_one_clock(cell: nw.Expr, value: Any, time_zone: Optional[str]) -> tuple[nw.Expr, Any]:
    """Get a cell and a filter's value that the frame's library can compare.

    A library refuses to compare a time with a zone and one without. A time typed without a zone is
    the clock's in the column's zone, as the cell shows it. One typed with a zone is an instant.
    A column without a zone has no instant to compare with: its clock is read instead.
    """
    if not isinstance(value, datetime.datetime):
        return cell, value
    if value.tzinfo is None:
        return (cell if time_zone is None else cell.dt.replace_time_zone(None)), value
    if time_zone is None:
        return cell, value.replace(tzinfo=None)
    utc = cell.dt.convert_time_zone("UTC").dt.replace_time_zone(None)
    return utc, value.astimezone(datetime.timezone.utc).replace(tzinfo=None)


def _comparison(cell: Any, operator: FilterOperator, value: object) -> Any:
    if operator is FilterOperator.EQUAL:
        return cell == value
    if operator is FilterOperator.NOT_EQUAL:
        return cell != value
    if operator is FilterOperator.LESS:
        return cell < value
    if operator is FilterOperator.LESS_OR_EQUAL:
        return cell <= value
    if operator is FilterOperator.GREATER:
        return cell > value
    return cell >= value


def _python_value(value: Any) -> Any:
    """Get a cell as Python's value: pandas gives numpy's scalars, and NaN or NaT for none."""
    try:
        if value is None or bool(value != value):  # noqa: PLR0124 (NaN and NaT differ from themselves)
            return None
    except TypeError:  # pandas' NA, which is neither true nor false
        return None
    if hasattr(value, "to_pydatetime"):  # a pandas Timestamp
        return value.to_pydatetime()
    if hasattr(value, "to_pytimedelta"):  # a pandas Timedelta
        return value.to_pytimedelta()
    if hasattr(value, "item"):  # a numpy scalar
        return value.item()
    return value


def _collected(frame: Union[nw.DataFrame[Any], nw.LazyFrame[Any]]) -> nw.DataFrame[Any]:
    from composeui.core._narwhals import nw

    return frame.collect() if isinstance(frame, nw.LazyFrame) else frame


def _frame_rows(frame: nw.DataFrame[Any], window: int) -> Iterator[dict[str, Any]]:
    """Get the rows of `frame` as dictionaries, a window of them in Python at a time."""
    for start in range(0, len(frame), window):
        part = frame[start : start + window]
        # a library's own mark for a missing value, such as pandas' NaN or NaT, becomes None
        columns = [
            [
                None if is_null else value
                for value, is_null in zip(part[name].to_list(), part[name].is_null().to_list())
            ]
            for name in part.columns
        ]
        for values in zip(*columns):
            yield dict(zip(part.columns, values))


def fill_from_frame(
    table: CSVSqliteTable,
    frame: IntoFrame,
    *,
    batch_size: int = 100_000,
    limit: Optional[int] = None,
) -> Generator[int]:
    """Import the rows of a frame into `table`, and yield cumulative row counts.

    Build the frame with any library that `narwhals` reads, such as a Parquet file read with
    ``polars.read_parquet``. A column gives the field whose CSV header it names: its `csv_field`
    name, else its field name. Its null values give None. A lazy frame is collected first: the
    data stays in memory during the import.

    The frame's library checks the columns. Python checks each row when the row class runs
    its own code, such as a converter, or when a column needs a conversion, such as text for a
    number. The rows refused, and the messages, are the same.

    Exhaust the generator to commit, or use ``contextlib.closing`` to roll back when
    stopping early, as with `CSVSqliteTable.fill`. A row that its row class refuses raises
    `RefusedError`.
    """
    from composeui.core._narwhals import nw

    collected = _collected(nw.from_native(frame))
    yield from table._insert_rows(  # noqa: SLF001 (the table's import, from a frame's columns)
        _frame_parameters(table, collected, batch_size=batch_size, limit=limit),
        batch_size=batch_size,
        limit=limit,
    )


def _frame_parameters(
    table: CSVSqliteTable, frame: nw.DataFrame[Any], *, batch_size: int, limit: Optional[int]
) -> Iterator[Parameters]:
    """Get the SQL parameters of `frame`'s rows, checked in the frame's library if it can.

    A generator: the import checks its own arguments before any row is read.
    """
    if limit is not None:
        frame = frame.head(limit)  # as the rows' import, refuse no row after the limit
    columns = _stored_columns(table, frame)
    if columns is None:
        yield from (
            table.row_parameters(table._typed_row(row))  # noqa: SLF001 (as `fill_rows`)
            for row in _frame_rows(frame, batch_size)
        )
        return
    # in Python a batch at a time, as `_frame_rows`: the frame's values take less memory
    for start in range(0, len(frame), batch_size):
        stop = min(start + batch_size, len(frame))
        yield from zip(*(column.cells(start, stop) for column in columns))


#: the comparisons of attrs' number validators (`attrs.validators.ge`...), in the frame
_BOUNDS: Mapping[str, Callable[[Any, Any], Any]] = MappingProxyType(
    {"<": operator.lt, "<=": operator.le, ">=": operator.ge, ">": operator.gt}
)
_NUMBER_VALIDATOR: type[Any] = type(attrs.validators.ge(0))
_AND_VALIDATOR: type[Any] = type(attrs.validators.and_())
_OPTIONAL_VALIDATOR: type[Any] = type(attrs.validators.optional(attrs.validators.ge(0)))
#: a date's text in SQLite: its own method, as pandas' adds the nanoseconds to Python's
_ISO_TEXT = operator.methodcaller("isoformat")
#: the integers that SQLite stores, in absolute value, at most
_INTEGER_BOUND = float(2**63)  # a float: PyArrow compares a column to a C long


class _Column(NamedTuple):
    values: nw.Series[Any]
    #: where the row has no value: a null, or NaN
    missing: nw.Series[Any]
    #: the value that SQLite stores for each cell, if not the cell itself
    stored: Optional[Callable[[Any], Any]] = None

    def cells(self, start: int, stop: int) -> list[Any]:
        """Get the values that SQLite stores for the rows from `start` to `stop`."""
        cells = self.values[start:stop].to_list()
        stored = self.stored
        missing = self.missing[start:stop]
        if missing.any():
            nones = missing.to_list()
            if stored is None:
                return [None if is_missing else cell for cell, is_missing in zip(cells, nones)]
            return [None if is_missing else stored(cell) for cell, is_missing in zip(cells, nones)]
        return cells if stored is None else [stored(cell) for cell in cells]


class _Default(NamedTuple):
    """The cells of a field that the frame doesn't give: its default."""

    value: Any

    def cells(self, start: int, stop: int) -> list[Any]:
        return [self.value] * (stop - start)


class _Refusal(NamedTuple):
    """The first row that a check refuses, which the import refuses if no check is earlier."""

    row: int
    #: the checks of a row, in the order of `CSVSqliteTable.fill_rows`: the types of its
    #: values, then each field's missing value, then the row class's validators
    step: int
    position: int
    refuse: Callable[[int], None]


def _stored_columns(
    table: CSVSqliteTable, frame: nw.DataFrame[Any]
) -> Optional[list[Union[_Column, _Default]]]:
    """Get the columns whose values `fill_rows` would store, one per column of the table.

    Check the columns in the frame's library, and refuse the first row that `fill_rows`
    refuses, with its message. None when the rows need Python: a field with a converter or
    another validator than a number's, a column of text for a number...
    """
    if _runs_own_code(table):
        return None
    csv_fields = iter(table._csv_fields)  # noqa: SLF001 (the table's import)
    columns: list[Union[_Column, _Default]] = []
    refusals: list[_Refusal] = []
    for position, field in enumerate(attrs.fields(table.row_type)):
        csv_field_ = next(csv_fields) if field.init else None
        if csv_field_ is None or csv_field_.header not in frame.columns:
            cells: Optional[Union[_Column, _Default]] = _default_cells(field)
        else:
            cells = _field_cells(frame[csv_field_.header], field, csv_field_, position, refusals)
        if cells is None:
            return None
        columns.append(cells)
    if refusals:
        first = min(refusals)
        first.refuse(first.row)
        # the frame's library and Python differ on its value, such as a nanosecond that
        # Python's date doesn't hold: Python checks every row
        return None
    return columns


def _runs_own_code(table: CSVSqliteTable) -> bool:
    """Tell whether the table's row class or its import runs code of the app on each row."""
    from composeui.core.sqlitemodel import CSVSqliteTable  # loaded: `table` is one

    return (
        hasattr(table.row_type, "__attrs_post_init__")
        or hasattr(table.row_type, "__attrs_init__")  # the class's own `__init__` calls it
        or type(table).row_parameters is not CSVSqliteTable.row_parameters
        or any(field.converter is not None for field in attrs.fields(table.row_type))
    )


def _default_cells(field: attrs.Attribute[Any]) -> Optional[_Default]:
    """Get the cells of a field that the frame doesn't give: its default, if a plain value."""
    default = field.default
    if (
        field.validator is not None
        or default is attrs.NOTHING  # the row class refuses the row, with its message
        or isinstance(default, attrs.Factory)  # type: ignore[arg-type]
    ):
        return None
    from composeui.core.sqlitemodel import _STORED_AS_IS, _csv_cell  # loaded

    return _Default(default if type(default) in _STORED_AS_IS else _csv_cell(default))


def _field_cells(
    series: nw.Series[Any],
    field: attrs.Attribute[Any],
    csv_field_: _CSVField,
    position: int,
    refusals: list[_Refusal],
) -> Optional[_Column]:
    """Get the column of a field, and add its refusals."""
    column = _typed_column(series, csv_field_, position, refusals)
    if column is None:
        return None
    if csv_field_.is_required:
        refusals.extend(_first_refusal(column.missing, 1, position, _no_value(csv_field_.header)))
    if field.validator is not None and not attrs.validators.get_disabled():
        fails = _validator_fails(field.validator, column)
        if fails is None:
            return None
        refusals.extend(_first_refusal(fails, 2, position, _validator_refusal(field, column)))
    return column


def _typed_column(
    series: nw.Series[Any], field: _CSVField, position: int, refusals: list[_Refusal]
) -> Optional[_Column]:
    """Get a column of the frame as `_typed_value` gets its values, or None if it can't."""
    from composeui.core._narwhals import nw
    from composeui.core.sqlitemodel import _typed_value  # loaded with the table

    def refuse(row: int) -> None:
        _typed_value(_cell(series, row), field.value_type, field.header)

    missing = series.is_null()
    if series.dtype.is_float():
        missing = (missing | series.is_nan()).fill_null(value=True)
    if isinstance(series.dtype, (nw.Date, nw.Datetime)):
        return _date_column(series, missing, field.value_type, _Refuse(refusals, position, refuse))
    return _plain_column(series, missing, field.value_type, _Refuse(refusals, position, refuse))


class _Refuse(NamedTuple):
    """Where a column's type refuses its first row: in `refusals`."""

    refusals: list[_Refusal]
    position: int
    refuse: Callable[[int], None]

    def first(self, refused: nw.Series[Any]) -> None:
        self.refusals.extend(_first_refusal(refused, 0, self.position, self.refuse))


def _plain_column(
    series: nw.Series[Any], missing: nw.Series[Any], value_type: Any, refuse: _Refuse
) -> Optional[_Column]:
    from composeui.core._narwhals import nw

    dtype = series.dtype
    # the integer types that `_INTEGER_BOUND` holds
    integers = (nw.Int8, nw.Int16, nw.Int32, nw.Int64, nw.UInt8, nw.UInt16, nw.UInt32)
    if (value_type is str and dtype == nw.String) or (value_type is bool and dtype == nw.Boolean):
        return _Column(series, missing)
    if value_type is float and (dtype.is_float() or isinstance(dtype, integers)):
        return _Column(series.cast(nw.Float64), missing)
    if value_type is int and isinstance(dtype, integers):
        return _Column(series, missing)
    if value_type is int and dtype.is_float():
        kept = ~missing
        if (kept & (series.abs() >= _INTEGER_BOUND)).any():
            return None  # SQLite doesn't store it: as a row's error
        fraction = kept & (series % 1 != 0)
        refuse.first(fraction)
        zeros = missing.cast(nw.Float64) * 0
        return _Column(series.zip_with(kept & ~fraction, zeros).cast(nw.Int64), missing)
    return None


def _date_column(
    series: nw.Series[Any], missing: nw.Series[Any], value_type: Any, refuse: _Refuse
) -> Optional[_Column]:
    from composeui.core._narwhals import nw

    dtype = series.dtype
    if isinstance(dtype, nw.Datetime) and dtype.time_zone is not None:
        return None
    if value_type is datetime.date and dtype == nw.Date:
        return _Column(series, missing, _ISO_TEXT)
    if value_type is datetime.date:
        times = series.dt.hour() + series.dt.minute() + series.dt.second() + series.dt.nanosecond()
        refuse.first(~missing & (times != 0))
        return _Column(series, missing, _date_text)
    if value_type is datetime.datetime and dtype == nw.Date:
        return _Column(series, missing, _midnight_text)
    if value_type is datetime.datetime:
        return _Column(series, missing, _ISO_TEXT)
    return None


def _date_text(value: datetime.datetime) -> str:
    return value.date().isoformat()


def _midnight_text(value: datetime.date) -> str:
    return datetime.datetime.combine(value, datetime.time()).isoformat()


def _cell(series: nw.Series[Any], row: int) -> Any:
    """Get a cell as `_frame_rows` does: a missing value as None."""
    return None if series.is_null()[row] else series[row : row + 1].to_list()[0]


def _first_refusal(
    refused: nw.Series[Any], step: int, position: int, refuse: Callable[[int], None]
) -> list[_Refusal]:
    rows = refused.fill_null(value=False).arg_true().head(1).to_list()
    return [_Refusal(rows[0], step, position, refuse)] if rows else []


def _no_value(header: str) -> Callable[[int], None]:
    def refuse(_row: int) -> None:
        msg = f"The row has no value for {header}"
        raise RefusedError(msg)

    return refuse


def _validator_fails(validator: Any, column: _Column) -> Optional[nw.Series[Any]]:
    """Get where `validator` refuses a number of `column`; None for another validator."""
    if type(validator) is _AND_VALIDATOR:
        fails = column.missing & ~column.missing
        for each in validator._validators:  # noqa: SLF001 (attrs' `and_`, read alone)
            each_fails = _validator_fails(each, column)
            if each_fails is None:
                return None
            fails = fails | each_fails
        return fails
    if type(validator) is _OPTIONAL_VALIDATOR:
        inner = _validator_fails(validator.validator, column)
        return None if inner is None else inner & ~column.missing
    if (
        type(validator) is _NUMBER_VALIDATOR
        and type(validator.bound) in (int, float)
        and column.values.dtype.is_numeric()
    ):
        compare = _BOUNDS[validator.compare_op]
        # None fails: Python can't compare it
        in_bounds: nw.Series[Any] = ~(
            compare(column.values, validator.bound).fill_null(value=False) & ~column.missing
        )
        return in_bounds
    return None


def _validator_refusal(field: attrs.Attribute[Any], column: _Column) -> Callable[[int], None]:
    def refuse(row: int) -> None:
        # the row class's own validator, for its message
        value = None if column.missing[row] else column.values[row : row + 1].to_list()[0]
        try:
            field.validator(None, field, value)  # type: ignore[misc]
        except (ValueError, TypeError) as error:
            raise RefusedError(str(error)) from error

    return refuse


#: the ids that an `array` of 64-bit integers holds
_INT64_MIN, _INT64_MAX = -(2**63), 2**63 - 1


def _ids(column: nw.Series[Any]) -> Sequence[Hashable]:
    """Get a column's ids: integers in an `array` (8 bytes each), any others in a list.

    The column's type says that each id is an integer: no test of each id, as
    `SourceTableView` makes of a list's.
    """
    from composeui.core._narwhals import nw

    dtype = column.dtype
    if (
        not dtype.is_integer()
        or column.null_count() > 0
        or (len(column) > 0 and (column.min() < _INT64_MIN or column.max() > _INT64_MAX))
    ):
        return list(column.to_list())
    try:
        import numpy as np  # optional, and slow to import
    except ImportError:
        return array.array("q", column.to_list())
    ids = array.array("q")
    ids.frombytes(column.cast(nw.Int64).to_numpy().astype(np.int64, copy=False).tobytes())
    return ids
