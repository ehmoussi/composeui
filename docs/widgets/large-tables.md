# A large table

A `SourceTableView` shows the rows of a source, such as a million results of a study. It
never reads all the rows. It reads only the rows that it shows, a window at a time. A
`TableView` keeps every row as text. It suits a table of up to about 1,000 rows, and a table whose
cells the user edits. [Choose a table](tables.md#choose-a-table) compares the two.

| Web | Qt | Textual |
| --- | --- | --- |
| ![The source table shows sensor readings formatted to two decimal places](../images/guide/source-readings-web.png) | ![The source table shows sensor readings formatted to two decimal places, on Qt](../images/guide/source-readings-qt.png) | ![The source table shows sensor readings formatted to two decimal places, in a terminal](../images/guide/source-readings-textual.png) |

```python
import attrs

import composeui as cui


@attrs.frozen
class Reading:
    sensor: str
    temperature: float


RECORDS = [Reading("A12", 21.3), Reading("B04", 19.65), Reading("C33", 23.45)]


@cui.define_view
class ReadingsMainView(cui.MainView):
    readings: cui.SourceTableView = cui.child(
        cui.SourceTableView,
        column_formats={"temperature": ".2f"},
        filterable_columns=["sensor", "temperature"],
    )

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.readings.source = cui.ListSource(
            Reading, {"sensor": cui.T("Sensor"), "temperature": cui.T("Temperature")}, RECORDS
        )
```

The source is a `TableSource`. Three sources come with ComposeUI:

- **A `ListSource`** keeps `attrs` records in memory, for rows that the app has already.
- **A `SqliteSource`** reads the rows from SQLite (see [Rows in SQLite](#rows-in-sqlite)).
- **A `DataFrameSource`** reads the rows of a pandas, Polars, or PyArrow frame (see
  [Rows in a dataframe](#rows-in-a-dataframe)).

A source of your own gives:

| Member | What it gives |
| --- | --- |
| `columns` | The columns of the rows |
| `count` | The number of rows |
| `ordered_ids` | The ids of the rows shown, in order |
| `cells` | The values of some rows |
| `changed` | A signal that the rows changed |

An id stays with its row, so the selection stays on its rows when they change. If the ids of your
source are only positions, also give it a `row_ids_scope` attribute: a new object each time that
new rows replace the others, before `changed`. The view then clears the selection, and
`selection_changed` emits `[]` once the new rows are ordered. If the source had no rows before,
the view keeps the selection, for example one that a study restored before the data was loaded.

A `ListSource` without an `id_field` does this: new `records` clear the selection, even if only
one record changed. To keep the selection, give the source an `id_field`.

When the app sets a new source, the view drops the sort and the filters on the columns that
the new source does not have.

By default, the web shows a large table in a frame of 36rem at most, Qt gives it the spare
height of its column, and Textual makes it as tall as its rows, but not taller than its page
(see below). Set `max_height`, in pixels, for another limit, for example `max_height=300`: its
box is then as tall as its rows, up to that height, and the table scrolls its other rows. As on
a [table of records](tables.md#a-table-of-records), the height counts the headers and the rows, a
terminal line is about 16 pixels, and an enlarged table takes the whole window. A study does not
save `max_height`.

Each row starts with its position among the rows shown, from 1. A sort moves the rows, but the
positions stay in order. If your rows have a number of their own, hide the positions:

```python
runs: cui.SourceTableView = cui.child(cui.SourceTableView, shows_row_numbers=False)
```

On the web, a hidden position stays the header of its row for screen readers. A study does not
save `shows_row_numbers`.

## Sorting and filtering a large table

These settings of the view name the columns of the source:

- `sort_column` and `sort_descending` sort the rows.
- `search` finds a text in the text columns.
- `filters` hold the filters, written as the user types them (see
  [Sorting and filtering](tables.md#sorting-and-filtering)).

A click on a column's header sorts by it: ascending, descending, then in the source's
order. The app does the same with `sort_by(column)`.

Each new setting asks the source for the order once. The view keeps only the ids of the
rows shown. Integer ids go in an `array`, at 8 bytes each. `ordered` emits once the rows
have their new order. For example, its callback shows `row_count` of `total`. `total` is
the number of the source's rows, before the search and the filters.

A source of 100,000 rows or more (`SOURCE_TABLE_JOB_ROWS`) orders its rows in a
[job](../user-guide/threads.md) on Qt and Textual, so that the window stays
responsive:

- While the job runs, the table shows the previous order, and `is_ordering` is true.
- A setting changed while the job runs orders the rows once more, when the job is over.
- When the source changed, the job also counts its rows.
- When the source changed, the job also reads the ranges of the
  [colored columns](color-scales.md#colored-columns).
- When only `column_colors` changed, a job reads the new ranges alone. The rows keep their
  order.

The web orders the rows in the thread of the request. The page never freezes.

`filterable_columns` names the columns that the user filters. The table then shows the
filter bar of [Sorting and filtering](tables.md#sorting-and-filtering) above its rows. The bar has a
search, "+ Filter", the filters as chips, and the count of the rows shown
("1,234 of 1,000,000"). Without `filterable_columns`, only the app sets the search and the
filters.

## Cells, selection, copy, and export

- **The cells** show the values in the format that `column_formats` gives, such as `".2f"`
  or `".0%"`. A date or a time takes the codes of `strftime`, such as `"%Y-%m-%d %H:%M"`. The
  export keeps the full value. A cell of `None` is empty. An enum shows its text.
- **The selection** is the ids of the rows, in the order they were selected: `selected_ids`. A new
  order keeps the selected rows that it still shows. A click on a row selects it. With
  `SelectionMode.MULTIPLE`, the click adds the row, or removes it if it is selected. Shift+click
  selects the rows from the row clicked last, and so does Shift+Space on the row that has the
  keyboard's focus. If that click deselected its row, the two gestures deselect the rows instead.
  After a new order, such as a sort, a search or a filter, each one acts as a click.
  `selection_changed` emits the ids. A range can hold every row shown, a million in a large table.
  `selected_ids` keeps the two ends of a range, not each id, so such a range takes almost no memory.
  If the app searches many ids with `in`, integer ids then take 8 bytes each, and other ids about
  35. Read it as a list that never changes: loop over it, or use `len`, `in` and an index. Some
  functions take only a real list, such as `json.dumps`: give them `list(table.selected_ids)`, which
  takes about 35 MB for a million ids. A double click, or Enter, emits the id of the row with
  `row_activated`. With `activates_on_click`, a click without Ctrl or Shift emits it too, as on any
  table (see [A table of records](tables.md#a-table-of-records)).
- **Ctrl+C** copies the selected rows, in their order, as tab-separated text that a
  spreadsheet takes. Each row is a line, with its cells as shown, and without the headers
  (`selection_text`). The view reads the rows from the source a window at a time. On the web, a copy
  of more than 100 rows goes to the browser in pieces too, so the server never holds the whole text.
- **Export CSV** writes the rows shown, in their order, to a CSV file in UTF-8
  (`export_csv`). The file has the headers, then each value in full, not in its
  `column_formats` format. In an app, a job writes the file, a window of rows at a time,
  and the status bar says when the file is done. A new order during the export does not
  change the file. `csv_chunks` gives the same text in pieces. `export_filename` is the
  name offered for the file (`table.csv`). Set it to `None` to remove Export CSV from a
  table with nothing worth keeping, such as a list of files to open. Then no backend offers
  it, and the web refuses the table's CSV address.

  A spreadsheet runs a cell that starts with `=`, `+`, `-`, `@`, a tab, a line break, or a
  full-width `＝`, `＋`, `－` or `＠` as a formula. Such a formula can come from another user,
  for example through a shared database. So Export CSV writes such a header or text after a
  `'`, which the spreadsheet reads as text. A number stays as it is, such as `-5`.

  A spreadsheet whose lists take `;`, as in France, cuts a line of the file at each `;`, even
  inside a cell. So Export CSV also writes a `'` after a `;` that comes just before such a
  character: `a;=1+1` becomes `a;'=1+1`. It does the same after a carriage return, where a
  spreadsheet can start a new line. Two cases stay open:

  - A spreadsheet that cuts the lines at another character that the user chose, such as a tab,
    can still run a formula.
  - Excel can drop the `'` when it saves the file again: it then runs the formula when it opens
    that file.

  Set `csv_escapes_formulas` to `False` to write the exact values, for a file that a program
  reads.

The study saves the settings and `selected_ids`. It never saves the rows or the source:
the app gives the view its source again, for example from its command line or its model.

What each backend shows:

- **Qt** shows a `QTableView`. Its model asks the view only for the rows that Qt draws.
  - The header of the sorted column shows Qt's sort indicator.
  - A selected row has the highlight colors. Space selects the current row, and Enter
    activates it.
  - When the rows change, also after a sort, a search or a filter, the scroll and the current row
    keep their position in the table.
  - "Export CSV…", above the rows and in their context menu, asks where to save the file.
  - While a job orders the rows, the cursor over them is busy.
- **Textual** draws the headers on the first line, then only the lines on screen.
  - In a page, a tab, or a column, the table is as tall as its rows, but it and its filter bar
    are not taller than the page or the dialog that holds them. `max_height`, when it is set,
    replaces this limit, as for a table of records. Elsewhere, the table takes all the free
    lines.
  - A cursor marks a row. The arrow keys, Page Up, Page Down, Home, and End move it.
  - Space selects the row of the cursor. Enter or a double click activates the row. A range needs a
    terminal that passes Shift+click or Shift+Space on (see
    [A table of records](tables.md#a-table-of-records)).
  - When the rows change, the cursor keeps its position, or goes to the last row.
  - The header of the sorted column ends with ▲ or ▼.
  - The key `e` asks where to export the rows as CSV.
  - While a job orders the rows, Textual's loading indicator covers them.
- **The web** scrolls the rows in a frame, and draws only the rows near the view.
  - Once the user stops scrolling, the page asks for the rows shown. Past 400,000 rows,
    the scroll bar keeps the height of 400,000 rows, and its position maps to a row by its
    ratio.
  - Each header is a button, with `aria-sort`.
  - A sort, a search, a filter or a new `source` scrolls back to the top. New data in the same
    source, such as new `records`, keeps the scroll position. The keyboard's focus stays on the
    header, or on the row at the same position.
  - A click or Enter on a row selects it (`aria-selected`, or `aria-current` for one row
    at most). A double click or Enter then activates it.
  - A click selects the row that the page shows, also while a sort, a filter or new data is on its
    way. When that row is no longer in the table, or when the server can't tell which row it was,
    the click selects nothing, and a table that selects one row clears its selection. The server
    can't tell after new rows in a source whose ids are positions, such as a `DataFrameSource`
    without `id_column`.
  - The "Export CSV" link above the frame downloads the rows. The server streams them, a
    window at a time.

[`earthquakes/application.py`](../../src/examples/earthquakes/application.py) shows a catalogue
of a million earthquakes this way, sorted, filtered, and exported.

## Rows in SQLite

A `SqliteSource` gives a large table the rows of a query on a `SqliteDatabase`. SQLite sorts
and filters the rows. The table reads only the ids of the rows shown, and the rows that it
draws. So the rows never all come to Python.

A [`CSVSqliteTable`](../user-guide/csv-import.md#a-csv-table) gives its own source:
`model.study.readings.source()` takes the columns and their types from the row class. For
another table, or a query of your own, give the query and its columns:

```python
import composeui as cui

main_view.readings.source = cui.SqliteSource(
    model.study.readings,  # a SqliteTable: its connection, and its changed signal
    "SELECT * FROM reading",
    id_column="id",
    columns=[
        cui.SourceColumn("sensor", cui.T("Sensor")),
        cui.SourceColumn("temperature", cui.T("Temperature"), float),
    ],
)
```

- **`columns` lists the columns of the query that the table shows,** with their types.
  A `datetime.date` or `datetime.datetime` column needs no `cattrs` hook of its own. The
  columns sort and filter as the columns of a `ListSource` do. Only these columns sort and
  filter, because SQLite takes no column name as a parameter. The values of the filters
  are parameters. Without a sort, the rows come in the order of their ids.
- **The `changed` signal of the table reads the rows again,** for example after a job
  wrote rows.
- **Index the columns that sort.** With no search and no filter, SQLite reads the rows in
  the order of the index. This takes about 0.4 seconds for a million rows, where a sort
  takes about a second. A search or a filter sorts only the rows that pass it.
- **The source reads on connections of its own** (`SqliteDatabase.reading`). The order and
  the cells never wait for each other, or for a write, such as a job that writes rows.
  They read the committed rows. Once a write commits, the `changed` signal of the table
  reads the rows again.
- **The search and the filters ignore the case of a text,** as for a `ListSource`, with
  one difference:
  - SQLite compares a text typed in ASCII only (`COLLATE NOCASE`), so an index serves it.
    It does not find a cell whose letters fold into the text: "strasse" does not find
    "Straße".
  - For other text, SQLite calls Python on each row, as for a `/regex/` filter: "École"
    finds "ÉCOLE".

  A sort ignores the case of ASCII letters only.

[`uberpickups.py`](../../src/examples/uberpickups.py) downloads a CSV file of a million pickups
into a SQLite database that every session shares, then shows the pickups of an hour this way.

## Editing a record of a large table

Use a [form dialog](dialogs.md#form-dialogs) to edit a row in a large SQLite
table. Update the row by its primary key, which stays the same when sorting moves the row.

```python
from __future__ import annotations

from typing import Optional

from attrs import field

import composeui as cui


class Orders(cui.SqliteTable):
    create = """
        CREATE TABLE orders (id INTEGER PRIMARY KEY, city TEXT NOT NULL);
        INSERT INTO orders (id, city) VALUES (1, 'Paris'), (2, 'Lyon');
    """

    def save_city(self, order_id: int, city: str) -> None:
        with self.connection() as db:
            result = db.execute("UPDATE orders SET city = ? WHERE id = ?", (city, order_id))
            if result.rowcount == 0:
                raise cui.RefusedError("This order was removed.")


class OrderDatabase(cui.SqliteDatabase):
    orders = cui.table(Orders)


class OrderModel(cui.DatabaseModel):
    study = cui.per_session(OrderDatabase)


@cui.define_view
class DeliveryForm(cui.FormView):
    city: cui.FormInputView = cui.child(cui.FormInputView, label="Delivery city")


@cui.define_view
class DeliveryDialog(cui.TypedFormDialogView[DeliveryForm]):
    form: DeliveryForm = cui.child(DeliveryForm)
    order_id: Optional[int] = field(default=None, init=False, metadata={cui.OMIT: True})


@cui.define_view
class OrderMainView(cui.MainView):
    app_title = "Orders"
    orders: cui.SourceTableView = cui.child(cui.SourceTableView)
    edit: DeliveryDialog = cui.child(DeliveryDialog, title="Edit order", accept_text="Save")


def setup(main_view: OrderMainView, model: OrderModel) -> None:
    orders = model.study.orders
    dialog = main_view.edit
    source = cui.SqliteSource(
        orders,
        "SELECT id, city FROM orders",
        id_column="id",
        columns=[cui.SourceColumn("city", "Delivery city")],
    )
    main_view.orders.source = source

    def edit_order(order_id: int) -> None:
        if dialog.is_visible:
            return
        cells = source.cells([order_id], ["city"])
        if order_id in cells:
            dialog.order_id = order_id
            dialog.form.city.text = cells[order_id][0]
            dialog.open()

    def save_order() -> None:
        order_id = dialog.order_id
        assert order_id is not None
        with dialog.refusing("Can't save the order: {error}"):
            orders.save_city(order_id, dialog.form.city.text)

    main_view.orders.row_activated.connect(edit_order)
    dialog.accepting.connect(save_order)


if __name__ == "__main__":
    cui.run(OrderMainView, build_model=OrderModel, setup_model=setup)
```

The table's `row_activated` signal gives `edit_order` the row's id. The callback reads the
delivery city and stores the id in `dialog.order_id`, a field that holds
[data of the view](../user-guide/building-views.md#data-of-a-view). `OMIT` excludes the id from the
saved study.

When the user clicks "Save" and the checks pass, the dialog emits `accepting`.
`save_order` uses the stored id in the `UPDATE` query. If the order has been deleted,
`refusing` shows a message and keeps the dialog open with the entered city.
After SQLite commits the update, the `SqliteTable.changed` signal tells the view to read
the rows again. "Cancel" closes the dialog and leaves the stored city unchanged.

## Rows in a dataframe

A `DataFrameSource` gives a large table the rows of a dataframe. The frame's library sorts and
filters the rows with its own expressions, never row by row in Python. It reads them through
[narwhals](https://narwhals-dev.github.io/narwhals/), which ComposeUI installs. Narwhals reads the
frames of pandas, Polars, PyArrow, and other libraries through one API. The example uses Polars
(`pip install polars`):

```python
import polars as pl

import composeui as cui

frame = pl.read_csv("readings.csv")
main_view.readings.source = cui.DataFrameSource(
    frame, {"sensor": "Sensor", "temperature": "Temperature"}
)
```

- **The headers select, order, and label the columns.** Without them, the table shows every
  column under its name. The types of the columns come from the frame's schema: a number, a
  date, a duration, or a boolean sorts and filters as one, any other column as text. A
  duration shows as `1d 2h 30m` on each backend and in a CSV export.
- **A row's id is its position in the frame,** or the value of its `id_column` when the
  source has one. A lazy frame, such as a Polars `LazyFrame`, needs an `id_column`: its
  rows have no position of their own. The source then reads only the columns it needs.
  `ordered_ids` gives positions, and the ids of an integer `id_column` without nulls, in an
  `array` of 64-bit integers, and other ids in a list. With NumPy installed, it reads them in
  one block.
- **Set a new `frame` to change the rows.** The source emits `changed`, and the table
  reads the rows again. If a job builds the frame, set it in the job's `finished` callback,
  not in the job function. The new frame must hold the columns of the source, else the
  source raises a `ValueError`. Their types can differ. To show other columns, give the
  table a new `DataFrameSource`.
- **New rows clear the selection of a source without an `id_column`.** A position does not
  say which row it was. The same applies to a new `DataFrameSource` on the table, and even
  when the rows are equal. `selection_changed` emits `[]`. To keep the selection when the
  rows change, give the source an `id_column`.
- **A filter on a date with a time zone compares clock times.** `>2024-01-02` keeps the rows
  whose time, in the zone of the column, is after that date. A value with its own zone, such as
  `>2024-01-02T00:00+00:00`, compares instants. On Windows with Python 3.9, PyArrow 21 needs a
  time zone database for such a filter (see its documentation).
- **On Python 3.9, import each dataframe library when the app starts.** Narwhals fails to read
  a frame while a job imports pandas or Polars for the first time, with the error "partially
  initialized module". Python 3.10 and later do not have this limit.
- **A column of lists has no text to compare.** The search passes over it, and a filter or a
  sort on it does nothing.
- **The cells are Python values.** A missing value of pandas (`NaN`, `NaT`, or `NA`) is
  `None`, and a numpy value is the Python value it holds.
- **The search and the filters ignore the case of a text,** as for a `ListSource`, with
  two differences:
  - They compare the text in lower case, which is not Python's `casefold`: "strasse"
    does not find "Straße".
  - A `/regex/` filter is in the syntax of the frame's library: Rust's `regex` for Polars,
    Python's `re` for pandas, and RE2 for PyArrow.

The same module reads a chart's series ([`series_of`](charts.md#kinds-of-chart)) and a map's
points ([`points_of`](maps.md#coordinates-points-and-viewport)) from a frame's columns.

[`earthquakes/dashboard.py`](../../src/examples/earthquakes/dashboard.py) shows the earthquakes
of a year, from a Polars frame, this way.
