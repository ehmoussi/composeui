# Tables

A table shows records that the user sorts, filters, and edits. Its cells can hold widgets, as
[Widgets in table cells](table-cells.md) shows, and its rows a detail and a menu
([Details and menus of a row](table-rows.md)). [A large table](large-tables.md) reads its rows
from a source, and [Color scales](color-scales.md) color cells by their value.

## Choose a table

Choose the table by the number of rows, and by what the user does in a row:

| | `TableView`, `RecordTableView` | `SourceTableView` |
| --- | --- | --- |
| Rows | Up to about 1,000 | From a few to a million |
| Rows that a click sends to the web page | All the rows shown | A window of 100 rows |
| Edit in a cell | Yes | No: edit the record in a [form dialog](dialogs.md#form-dialogs) |
| [Widgets in the cells](table-cells.md), and [menus on the rows](table-rows.md#a-menu-on-each-row) | Yes | No |
| [Details under a row](table-rows.md#details-under-a-row) | `RecordTableView` only | No |
| [Marks, badges, and header groups](#how-cells-and-headers-look) | Yes | No |
| [Copy the rows and export them as CSV](large-tables.md#cells-selection-copy-and-export) | No | Yes |

A `RecordTableView` takes a list of `attrs` records. For a longer list, keep the records and give
them to a [`SourceTableView`](large-tables.md) in a `ListSource`. A study then no longer saves the
records: the app gives them to the source again.

The limit is for the web and Textual. There, a sort draws all the rows of a `RecordTableView` again,
and on the web, so does a click on a row. These times are until the result shows, for a table of 6
columns of text and numbers, with the server and the browser on the same computer:

| Rows | Click on the web | Sort on the web | Sort on Textual |
| --- | --- | --- | --- |
| 500 | 0.12 s | 0.13 s | 0.10 s |
| 1,000 | 0.23 s | 0.21 s | 0.14 s |
| 2,000 | 0.46 s | 0.46 s | 0.24 s |
| 10,000 | 2.3 s | 2.2 s | 0.9 s |

With a check box and a menu in each row, a click on the web takes 1.0 s for 2,000 rows. A
`SourceTableView` takes about 0.05 s at each of these sizes.

Textual also takes 5 s to show 10,000 rows in a `RecordTableView` at first, and less than 1 s in a
`SourceTableView`. Qt sorts these 10,000 rows in 0.03 s in a `RecordTableView`, which suits them in
an app for Qt only.

## A table of records

A `TableView` shows text that the app formats itself. A `RecordTableView` shows `attrs`
records, with a column per field, such as the records that the `fetch` of a
[SQLite database](../user-guide/sqlite-model.md) returns:

```python
import attrs

import composeui as cui


@attrs.frozen
class Run:
    id: str
    radius: float


@cui.define_view
class RunsMainView(cui.MainView):
    runs: cui.RecordTableView[Run] = cui.child(
        cui.RecordTableView[Run],
        columns=[
            cui.Column("id", cui.T("Run")),
            cui.Column("radius", cui.T("Radius"), editable=True),
        ],
        records=[Run("A", 12.5), Run("B", 8.0)],
    )
```

| Web | Qt | Textual |
| --- | --- | --- |
| ![Run names and radii appear in two table columns, in the browser](../images/guide/table-records-web.png) | ![The same runs and radii on Qt](../images/guide/table-records-qt.png) | ![The terminal shows the Run and Radius columns](../images/guide/table-records-textual.png) |

- **Update.** Set `records` to update the table (`table.records = model.study.runs.above(0.1)`).
  A record changed in place, such as `table.records[0].name = "B"`, does not reach the table:
  the records are your own classes, which ComposeUI can't watch. Set new `records`, with a new
  record made by `attrs.evolve`.
- **Selection.** The user selects one row by default. Read `selected_record`, or `selected_records`.
  With `selection_mode = SelectionMode.MULTIPLE`, a click adds its row, or removes it if it is
  selected. `selected_rows` holds the indexes in `rows`, and `selection_changed` emits them.
  A click on a cell's [widget](table-cells.md), such as a button, does not change the selection.
- **A range of rows.** With `SelectionMode.MULTIPLE`, Shift+click selects the rows shown from the
  row clicked last. If that click deselected its row, Shift+click deselects the rows instead. The
  other rows keep their state. A range emits `selection_changed` once. Shift+Space does the same up
  to the row that has the keyboard's focus. After new `records` or `rows`, or while a filter hides
  the row clicked last, Shift+click acts as a click. On Textual, a range needs a terminal that
  passes these gestures on: some keep Shift+click for their own selection of text, and some send
  Shift+Space as Space.
- **Height on Textual.** In a page, a tab, or a column, the table is as tall as its rows, but
  not taller than the terminal, or than `max_height` when it is set. It scrolls its other rows,
  and the page scrolls to the views under the table. Where the window sets its height, such as
  alone in the window or in a pane of a vertical `SplitterView`, the table is not taller than
  that height.
- **Most height.** By default, the table is as tall as its rows. Set `max_height`, in pixels,
  to keep a long table short, for example `max_height=400`. The table then scrolls its other
  rows, and its headers stay at the top. The height counts the headers and the rows, not the
  filter bar. On Textual, a line is about 16 pixels: 400 gives 25 lines, the headers included,
  and the table keeps at least 2 lines. There, `max_height` replaces the terminal's height as
  the limit of a table in a column. On the web, the table keeps its scroll when the user
  clicks a row. Enlarged with `can_enlarge`, the table takes the whole window. A
  [study](../user-guide/core-concepts.md#studies) does not save `max_height`.
- **Activation.** Connect to `row_activated` to open a row: a double click, or Enter, emits the
  row's index in `rows`. A double click on a cell that edits, or on a button or a link, does not.
  Enter in a cell while the user edits it keeps the text, and neither opens the row nor answers
  a dialog. On Textual and the web, Enter also selects the row first.
  When a `selection_changed` callback gives new rows, the row selected opens, wherever it
  moved. In a table that selects several rows, a gesture whose selection gave new rows opens
  nothing.
- **Open on a click.** Set `activates_on_click = True` to open a row with one click, as in
  a list of files where each row opens its file. The click selects the row, then
  `row_activated` emits. A double click emits once, for its first click. A click on a cell
  that edits, on a button or on a link does not open the row. A click with Ctrl or Shift only
  selects. The app sets the option: a study does not save it. To show that a click opens the
  row, Qt tints the row under the pointer, and the web shows a hand pointer. In a table whose
  rows expand, a click can expand the row instead (see
  [Details under a row](table-rows.md#details-under-a-row)): set one of the two options, not both.
- **Edits.** The table parses an edited cell into the type of its field, through the `cattrs`
  converter of the views. In an enum's cell, the user types a member's value as the cell
  shows it, such as `1` or `red`, not the member's name. `record_edited` emits the old and
  the new record.
- **Refused edits.** When a cell does not parse, or when the validator of the record's field refuses
  its value, the table refuses the edit and says why in a
  [notification](../user-guide/main-view.md#notifications).
- **Rows moved under a double click.** The first click of a double click selects the row. When a
  `selection_changed` callback then gives other rows, the double click edits no cell: another row
  can be under the pointer. To edit the cell, the user double-clicks it again, or presses F2. The
  same rows, given again, change nothing. The web also edits the cell when only other rows changed.
- **After an edit.** `record_edited`, and `cell_edited` on any table, emit before the table
  holds the edit, so that a callback can refuse it or assign other rows. To read the new
  records, connect `cell_edit_applied`: it emits the row, the column, and the cell's text once
  the table holds the edit. It does not emit for a refused edit, or when a callback assigned
  the rows or the records.

The study saves and loads the records by their type. So build the table as
`RecordTableView[Run]`, or subclass it.

### Sorting and filtering

Mark a column that the user sorts and filters:
`Column("radius", T("Radius"), sortable=True, filterable=True)`. On a `TableView`,
`sortable_columns` and `filterable_columns` list these columns.

| Web | Qt | Textual |
| --- | --- | --- |
| ![The active Radius filter keeps the values from 18 to 24](../images/guide/table-filters-web.png) | ![The active Radius filter keeps the values from 18 to 24, on Qt](../images/guide/table-filters-qt.png) | ![The active Radius filter keeps the values from 18 to 24, in a terminal](../images/guide/table-filters-textual.png) |

A click on a sortable header sorts by its column: ascending, then descending, then back in
the app's order.

While a column is filterable, a bar above the table has:

- a search over the text of the filterable columns, once the user stops typing for
  `SEARCH_DELAY_MS` (300 ms), or presses Enter. While the search holds text, a clear button
  empties it. Escape empties it too on Qt and Textual, and on the web in the browsers that
  clear a search field on Escape, such as Chrome. In an empty search, Escape works as it does
  elsewhere, for example to close a dialog;
- "+ Filter", which adds a filter on a column. The filter shows as a chip. A click on the
  chip opens it for editing, and so does Enter, since the focus lands on the chip.

A filter accepts these values:

- In a text column, ignoring case:
  - the text: the cells that contain it;
  - `=kitchen`: the cells equal to it;
  - `!=kitchen`: the cells not equal to it;
  - `!kit`: the cells that do not contain it;
  - `kit*`: the cells that start with it;
  - `*en`: the cells that end with it;
  - with the `.*` toggle of the editor on, a regular expression, for example `Room [1-3]`.
    The chip reads "Room matches Room [1-3]". The app sets this filter as
    `as_pattern("Room [1-3]")`, between slashes.
- In a number, a date, or a duration column (`1d 2h 30m`, or a number of seconds): `>20`, `>=20`,
  `<20`, `<=20`, `!=20`, a range `18..24` (both ends included), or a bare value, which means `=`.
- In a boolean column: `true` or `false`.
- In any column: `=` alone, for the empty cells.

A deployed app can refuse regular expressions: see
[What the server refuses](../deploying/serving-the-app.md#what-the-server-refuses).

A `RecordTableView` sorts by the values of the fields, so numbers and dates sort as numbers
and dates. A `TableView` sorts its text.

The app sets the order and the filters too: `sort_column`, `sort_descending`, `search`,
`filters`, or `sort_by(column)`, as a click does. The study saves them. Open leaves out a
sort or a filter on a column that the table no longer sorts or filters, and the selected rows
that the table no longer has or selects, and warns of it (see
[Versions of the state](../user-guide/saving-and-loading-state.md#versions-of-the-state)).

`shown_rows` lists the rows shown, in order, as indexes into `rows`. `selected_rows`,
`selection_changed`, and the edited row always use indexes into `rows`, whatever the
order. When a search or a filter hides a selected row, the table deselects it.

On the web, the page's address can hold the sort, the search, and the filters (see
[Links that keep the state](organizing-the-window.md#links-that-keep-the-state)).

### A value shown as text

A `Column` with `text` shows each value of its field as the function returns it. The column
still sorts and filters by the value. For example, a size in bytes shows as "3.4 KiB" and
sorts as a number:

```python
import attrs

import composeui as cui


@attrs.frozen
class File:
    name: str
    size: int


def size_text(size: int) -> str:
    return f"{size} B" if size < 1024 else f"{size / 1024:.1f} KiB"


files = cui.RecordTableView[File](
    columns=[
        cui.Column("name", cui.T("File")),
        cui.Column("size", cui.T("Size"), sortable=True, filterable=True, text=size_text),
    ],
    records=[File("small.txt", 171), File("mesh.med", 3482)],
)
assert files.rows == [["small.txt", "171 B"], ["mesh.med", "3.4 KiB"]]
```

- **Filters.** A filter on the column takes the value, such as `>1000` for the sizes above
  1000 bytes. The search finds the text that the cells show.
- **Language.** Text that the function builds with `T`, such as
  `T("{n} files").format(n=value)`, follows the language. Other text stays as the function
  wrote it.
- **No edits.** The user's text can't go back to the value. So a column with `text` refuses
  `editable=True`, and the widgets that read or change the cell's text: check boxes,
  comboboxes, and paths. A button or a link shows the text.
- **A drawing on the web.** A script of the app can draw the value instead, such as a small curve.
  In an `editable` column, without a `text`, it can also change the value. See
  [Draw the cells of a table](../user-guide/javascript-widgets.md#draw-the-cells-of-a-table).

### How cells and headers look

A cell can have a background color, such as red for NaN or orange for a warning. It can be
disabled, show a mark, or span the rows under it. Set `cell_styles`, a `CellStyle` per cell
by its index in `rows` and its column. Here, `table` is a `TableView`:

```python
import composeui as cui

table.headers = ["Group", "Point", "Standard space", "Physical space"]
table.header_groups = [cui.HeaderGroup(cui.T("Coordinates"), column=2, column_count=2)]
table.rows = [["A", "P1", "0.5", "12.0"], ["", "P2", "nan", "nan"]]
table.cell_styles = {
    (0, 0): cui.CellStyle(row_span=2),
    (1, 2): cui.CellStyle(background="#dc2626"),
    (1, 3): cui.CellStyle(background="#fde68a", mark=cui.NodeMark.WARNING),
    (1, 1): cui.CellStyle(is_enabled=False),
}
```

| Web | Qt | Textual |
| --- | --- | --- |
| ![A shared header spans two columns and colors distinguish the cell states](../images/guide/table-header-styles-web.png) | ![A shared header spans two columns and colors distinguish the cell states, on Qt](../images/guide/table-header-styles-qt.png) | ![A shared header spans two columns and colors distinguish the cell states, in a terminal](../images/guide/table-header-styles-textual.png) |

- **`background`** is a color as `#rrggbb`, the same in every theme. The text on it is black
  or white, whichever reads better (`CellStyle.text_color`).
- **`is_enabled`**, `True` by default, as for a view. `False` grays the cell. The user never
  edits it, even in an editable column, and its widget is disabled. `check_all` leaves it as it is,
  and `column_checked` ignores it.
- **`mark`** shows a `NodeMark` before the text: done, warning, error, running, or queued.
  `done_text`, `warning_text`, `error_text`, `running_text`, and `queued_text` name it, as a
  tooltip (Qt, the web) and for screen readers (Qt, the web). See
  [Running and queued cells](#running-and-queued-cells).
- **`badge`** shows the cell's text in a badge, a pill of a `Tone`'s color: `NEUTRAL`,
  `INFO`, `SUCCESS`, `WARNING`, or `ERROR`. On Qt and the web, the pill is a tint of the tone's
  color over the theme, and the text keeps the theme's color, which reads on it. A cell with a
  widget shows no badge.
- **`row_span`** makes the cell cover the cells under it in its column, for example a group
  over its rows. The span holds only while the table shows those rows right under the cell,
  in their order. A sort or a filter that moves or hides them shortens it.

Set `cell_styles` together with the rows that they describe. The styles go by index, so
new rows take the styles of the rows that were at their indexes.

On a `RecordTableView`, `column_index(field)` gives the index of the column that shows a
field, for example `table.column_index("deviation")`.

`header_groups` puts a header over several columns, on a row above their headers. A
`HeaderGroup` has its text, its first column, and its number of columns. A column is in one
group at most.

`row_headers` puts a header before each row, by its index in `rows`. Use it for a small
key/value table of results:

```python
table.headers = [cui.T("Value")]
table.row_headers = [cui.T("Number of calls"), cui.T("Time (s)")]
table.rows = [["2500"], ["3.2"]]
```

The study does not save `cell_styles`, `header_groups`, or `row_headers`: the app sets them.

On Qt and the web, a text longer than its column, such as a long path, stays on one line and
ends with "…".

What each backend shows:

- **Qt** colors the cell, grays a disabled cell, draws the mark as an icon and the badge as a
  rounded pill after it. A cell spans its rows (`QTableView.setSpan`). The header is twice as
  tall with groups. A click on a group sorts nothing. The rows' headers show in the vertical
  header. The columns share the table's width, except a column whose widget is
  [`CellWidget.check_box()`](table-cells.md#widgets-in-cells), which is as wide as its box or its
  header. A column whose check boxes come from [`cell_widget`](table-cells.md#a-widget-per-row)
  shares the width too.
- **Textual** colors the cell's text, dims a disabled cell, and shows the mark as a glyph
  (✓, !, ✗, ◌, ◷). It shows a badge as black text on the tone's color, the same in every
  terminal theme. A terminal has no cell across rows: the covered cells are empty. With groups,
  the header has two lines, each group's text over its first column. The rows' headers are
  the `DataTable`'s row labels. A column is as wide as its longest text, and the table
  scrolls sideways: Textual cuts no text.
- **The web** colors the cell, grays a disabled cell, and shows the mark as an icon named for screen
  readers. A badge is a daisyUI `badge`, tinted by the tone's color. A cell spans its rows
  (`rowspan`), and a group its columns (`colspan`). Each row starts with its header
  (`<th scope="row">`). A column is 20rem wide at most. A text cut there shows whole in a tooltip,
  and screen readers read it whole. A [large table](large-tables.md) cuts its texts the same way.

The table of [`gallery.py`](../../src/examples/gallery.py) groups its headers, has rows' headers,
and a cell across two rows. [`velib.py`](../../src/examples/velib.py) shows the state of each
alarm as a badge, and disables the Acknowledge button of an alarm that waits for no one.

### Running and queued cells

A cell can show the state of a job, such as a computation: `NodeMark.RUNNING` while it runs,
`NodeMark.QUEUED` while it waits its turn, then `DONE` or `ERROR`. Put the details in the
cell's text, such as the start time or the position in the queue. Here, `runs` is a `TableView`:

```python
import composeui as cui

runs.headers = ["Run", "State"]
runs.rows = [["Mesh", "Since 10:02"], ["Load", "2nd in line"]]
runs.cell_styles = {
    (0, 1): cui.CellStyle(mark=cui.NodeMark.RUNNING, badge=cui.Tone.INFO),
    (1, 1): cui.CellStyle(mark=cui.NodeMark.QUEUED, badge=cui.Tone.NEUTRAL),
}
```

| Web | Qt | Textual |
| --- | --- | --- |
| ![Mesh shows its start time and Load shows its queue position](../images/guide/table-job-states-web.png) | ![Mesh shows its start time and Load shows its queue position, on Qt](../images/guide/table-job-states-qt.png) | ![Mesh shows its start time and Load shows its queue position, in a terminal](../images/guide/table-job-states-textual.png) |

The badges are optional. Each one shows the cell's text in a pill of its tone's color. The
web puts the mark inside the pill, and Qt and Textual put it before the pill.

The running mark turns, except on Textual, and the queued mark is a clock:

- **Qt** turns a blue open circle while the table shows, 10 times a second. It redraws only
  the cells of the running marks, and stops while the table is hidden.
- **Textual** shows a blue circle that stands still (◌): a turning mark would make Textual
  draw all the cells that the table shows again, 10 times a second. The clock is ◷.
- **The web** turns a blue circle, unless the browser asks for less motion
  (`prefers-reduced-motion`). Then the circle stands still.

A screen reader reads the mark's name, then the text, on Qt and the web. A terminal has no
screen reader support: let the cell's text say the state when it matters.

## More about tables

These pages hold the sections that were on this page:

<!-- Keep the bookmarks of the sections that this page held next to their links. -->

- [Widgets in table cells](table-cells.md)
  - <a id="widgets-in-cells" name="widgets-in-cells"></a>
    [Widgets in cells](table-cells.md#widgets-in-cells)
  - <a id="paths-by-the-row-s-kind" name="paths-by-the-row-s-kind"></a>
    <a id="paths-by-the-rows-kind" name="paths-by-the-rows-kind"></a>
    [Paths by the row's kind](table-cells.md#paths-by-the-rows-kind)
  - <a id="a-widget-per-row" name="a-widget-per-row"></a>
    [A widget per row](table-cells.md#a-widget-per-row)
  - <a id="a-link-s-query-from-the-record" name="a-link-s-query-from-the-record"></a>
    <a id="a-links-query-from-the-record" name="a-links-query-from-the-record"></a>
    [A link's query from the record](table-cells.md#a-links-query-from-the-record)
- [Details and menus of a row](table-rows.md)
  - <a id="details-under-a-row" name="details-under-a-row"></a>
    [Details under a row](table-rows.md#details-under-a-row)
  - <a id="a-menu-on-each-row" name="a-menu-on-each-row"></a>
    [A menu on each row](table-rows.md#a-menu-on-each-row)
- <a id="a-large-table" name="a-large-table"></a>
  [A large table](large-tables.md)
  - <a id="sorting-and-filtering-a-large-table" name="sorting-and-filtering-a-large-table"></a>
    [Sorting and filtering a large table](large-tables.md#sorting-and-filtering-a-large-table)
  - <a id="cells-selection-copy-and-export" name="cells-selection-copy-and-export"></a>
    [Cells, selection, copy, and export](large-tables.md#cells-selection-copy-and-export)
  - <a id="rows-in-sqlite" name="rows-in-sqlite"></a>
    [Rows in SQLite](large-tables.md#rows-in-sqlite)
  - <a id="editing-a-record-of-a-large-table" name="editing-a-record-of-a-large-table"></a>
    [Editing a record of a large table](large-tables.md#editing-a-record-of-a-large-table)
  - <a id="rows-in-a-dataframe" name="rows-in-a-dataframe"></a>
    [Rows in a dataframe](large-tables.md#rows-in-a-dataframe)
- <a id="color-scales" name="color-scales"></a>
  [Color scales](color-scales.md)
  - <a id="colored-columns" name="colored-columns"></a>
    [Colored columns](color-scales.md#colored-columns)
  - <a id="a-color-legend" name="a-color-legend"></a>
    [A color legend](color-scales.md#a-color-legend)
