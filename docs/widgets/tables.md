# Tables

These views show records in a table: a table that the user edits, and a large table that reads
its rows from a source. A color scale colors their cells, with a legend.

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

| Qt | Textual | Web |
| --- | --- | --- |
| ![Run names and radii appear in two table columns](../images/guide/table-records-qt.png) | ![The terminal shows the Run and Radius columns](../images/guide/table-records-textual.png) | ![The browser shows the same runs and radii](../images/guide/table-records-web.png) |

- **Update.** Set `records` to update the table (`table.records = model.study.runs.above(0.1)`).
  A record changed in place, such as `table.records[0].name = "B"`, does not reach the table:
  the records are your own classes, which ComposeUI can't watch. Set new `records`, with a new
  record made by `attrs.evolve`.
- **Selection.** Read `selected_record`, or `selected_records`.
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
  [Details under a row](#details-under-a-row)): set one of the two options, not both.
- **Edits.** The table parses an edited cell into the type of its field, through the `cattrs`
  converter of the views. In an enum's cell, the user types a member's value as the cell
  shows it, such as `1` or `red`, not the member's name. `record_edited` emits the old and
  the new record.
- **Refused edits.** When a cell does not parse, the table refuses the edit and says why in a
  [notification](../user-guide/main-view.md#notifications).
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

![The active Radius filter keeps the values from 18 to 24](../images/guide/table-filters-web.png)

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
[What the server refuses](../user-guide/running-the-app.md#what-the-server-refuses).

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

### Widgets in cells

A column can show a widget in each of its cells, such as a check box to keep a variable or
a combobox to pick its role. Set the column's `widget` to a `CellWidget`:

```python
import enum

import attrs

import composeui as cui


class Role(enum.Enum):
    INPUT = "Input"
    OUTPUT = "Output"


@attrs.frozen
class Variable:
    is_kept: bool
    name: str
    role: Role
    distribution: str
    doc: str
    data: str


@cui.define_view
class VariablesMainView(cui.MainView):
    variables: cui.RecordTableView[Variable] = cui.child(
        cui.RecordTableView[Variable],
        columns=[
            cui.Column(
                "is_kept",
                cui.T("Keep"),
                editable=True,
                widget=cui.CellWidget.check_box(check_all=True),
            ),
            cui.Column("name", cui.T("Variable")),
            cui.Column("role", cui.T("Role"), editable=True, widget=cui.CellWidget.combobox()),
            cui.Column("distribution", cui.T("Distribution"), widget=cui.CellWidget.button()),
            cui.Column("doc", cui.T("Help"), widget=cui.CellWidget.link()),
            cui.Column(
                "data",
                cui.T("Data"),
                editable=True,
                widget=cui.CellWidget.file_path({"CSV": (".csv",)}),
            ),
        ],
        records=[
            Variable(True, "Radius", Role.INPUT, "Normal", "Units", "radius.csv"),
            Variable(False, "Mass", Role.OUTPUT, "Fixed", "Units", "mass.csv"),
        ],
    )
```

![The table shows editable check boxes and choices inside its cells](../images/guide/table-cell-widgets-web.png)

On a `TableView`, `cell_widgets` maps each column's index to its `CellWidget`. To give each
row its own, see [A widget per row](#a-widget-per-row).

- **`CellWidget.check_box()`** shows a check box. The box is checked when the cell's text
  is "true", ignoring case. A change sets the text to "True" or "False".
- **`CellWidget.combobox(options)`** shows the cell's text in a combobox of `options`.
  Without options, on an enum field of a `RecordTableView`, it offers the enum's members.
- **`CellWidget.button(text)`** shows the cell's text, then a button ("…" by default).
  A text such as `T("Retry")` follows the app's language.
- **`CellWidget.link()`** shows the cell's text as a link. With a route, such as
  `CellWidget.link("run", {"run": 0})`, the link shows that page of the router, with a query of
  the row's cells: here, the `run` of each row is the text of its first column (see
  [Links between pages](organizing-the-window.md#links-between-pages)). For a query of values
  that no column shows, see [A link's query from the record](#a-links-query-from-the-record).
- **`CellWidget.file_path(extensions)`** shows a file's path, then a "…" button that picks a
  file, as a [file path input](file-and-folder-paths.md#file-path-input) does. The dialog offers the
  file types of `extensions`, such as `{"CSV": (".csv",)}`; the web refuses a file of another type.
  Its `text`, "Choose a file" by default, names the button for a tooltip and a screen reader. With
  `server_roots`, such as `CellWidget.file_path(extensions, server_roots=(studies,))`, the web lists
  the server's files in those folders, as a
  [field with server roots](file-and-folder-paths.md#files-on-the-server) does, instead of uploading
  a copy.
- **`CellWidget.folder_path()`** shows a folder's path, then a "…" button that picks a
  folder, as a [folder path input](file-and-folder-paths.md#folder-path-input) does.
- **`CellWidget.save_path(extensions)`** shows a path to save a file to, then a "…" button
  that picks it, as a [save path input](file-and-folder-paths.md#save-path-input) does. The file may
  not exist yet. The first of `extensions` is added to a name without one of them. With
  `confirms_overwrite` (on by default), the user agrees to replace a file that exists before it is
  picked. Picking a path writes nothing: the app writes the file.
- **`CellWidget.path_by(kind_column, editors)`** picks the path widget of each row by the
  row's kind (see [Paths by the row's kind](#paths-by-the-rows-kind)).

The three path widgets take `server_roots`, `restrict_to_roots`, `normalize_text` and
`base_folder`, as the path inputs do (see
[Files on the server](file-and-folder-paths.md#files-on-the-server),
[Relative paths](file-and-folder-paths.md#relative-paths) and
[Typed text rewritten](file-and-folder-paths.md#typed-text-rewritten)). With `base_folder`, a
relative path in the cell names a path in that folder, and a path picked in it shows relative to it.

With `normalize_text`, the cell takes the text that the function returns for the text that the
user types or picks, such as the Linux mount of a Windows path under WSL. Unlike a path field,
the cell shows the rewritten text, and `rows` and `cell_edited` hold it. A relative text stays
relative to `base_folder`. A `ValueError` that the function raises refuses the edit, and a
notification shows its message. The function never reads the rows that the app sets.

A check box, a combobox, or a path changes its cell only when the column is editable.
Otherwise it only shows the cell, and the "…" button picks nothing. The change is an edit, as
when the user types in a cell: `cell_edited` emits it, and on a `RecordTableView`,
`record_edited` too. The user also types in a path cell, but not in the other cells with a
widget. On the web, the server resolves `..` and symbolic links in a typed path, and refuses a path
outside the column's `server_roots`. With `restrict_to_roots=True`, Qt and Textual refuse it too,
typed or picked in the dialog. Without it, they take it: the app runs on the user's own machine.
The roots check the path that `normalize_text` gives. A refused path leaves the cell with its
text, and a notification says why. `file_texts` holds the texts of the list of the server's files
and of that message, by what they're for.

A click on a button or a link emits `cell_clicked` with the row and the column. The row
is an index into `rows`, whatever the order. A link with a route shows its page first.
`click_cell(row, column)` does the same from code.

With `check_all=True`, the column's header starts with a check box. The box is checked when
all the shown rows are, and partly checked when only some are. A click checks every shown
row, or unchecks them all when all are checked. Each changed cell is an edit. The app does
the same with `check_all(column, is_checked=True)`. `column_checked(column)` tells whether
the shown rows are all checked (`True`), none (`False`), or some (`None`).

The study does not save `cell_widgets`: they are the app's setup.

[`pipechart.py`](../../src/examples/pipechart.py) shows or hides each curve with a check box,
and picks how to draw it with a combobox. [`taskview.py`](../../src/examples/taskview.py) runs
a task again from its Retry button, and opens the error of a failed task from a link.

What each backend shows:

- **Qt** draws a checkable cell, a combobox frame, a push button, or underlined link text.
  A click or F2 on an editable combobox cell opens a `QComboBox`. Space toggles the current
  check box, or clicks the current button or link. A path's "…" button, or Space on its
  cell, opens a `QFileDialog`: a file, a folder, or a save dialog. It opens on the cell's
  path, else in its `base_folder`, else in the first of its `server_roots`.
- **Textual** shows the cell as text: a box (☑ or ☐), the text and ▾, the text and the
  button's text in brackets, or underlined text.
  - A click toggles a box, and so does Space on the cursor's row.
  - A click on an editable combobox cell opens a list of its options.
  - A click on a button or a link cell clicks it.
  - A path shows its text and "[…]". A click on an editable path cell opens the picker of a
    file, a folder, or a file to save. The picker opens on the cell's path, else in its
    `base_folder`, else in the first of its `server_roots`. F2's editor types the path.
  - A check-all header shows its box (▣ when partly checked), and a click on the header
    toggles it instead of sorting.
- **The web** shows a check box, a `<select>`, a button, or a link-like button. A link with
  a route is a real link to its page's address: a middle click, or a click with Ctrl, opens it
  in a new tab. A click on a widget does not select its row.
  - A file path's "…" button uploads the file that the user picks in the browser. The session
    keeps a copy of the file, and the cell shows the copy's path.
  - At the table's next upload, the session removes each copy whose path no cell of the table
    holds any more, and that no other view shows, such as a field where the app copied the path.
    It removes all the copies when it ends. The copies that stay use disk space (see
    [When the copy is deleted](file-upload.md#when-the-copy-is-deleted)).
  - With `CellWidget.file_path(upload_folder=...)`, the session puts the file in that folder
    instead, as the [file path input](file-and-folder-paths.md#file-path-input) does. A name that a
    cell of the table holds is taken too, even after its file is gone: the new file gets a number,
    and the cell's edit shows that it changed. The file is the app's, and the session doesn't remove
    it. If no cell holds its path once the edit is over, for example because a `cell_edited`
    callback refused the edit, the session deletes it. `CellWidget.path_by(..., upload_folder=...)`
    gives the folder to its widgets that have none.
  - With `server_roots`, the button opens the list of the server's files instead, and a file
    picked there puts its path on the server in the cell.
  - The browser cannot give the page a folder's path, or a path to save to. Without
    `server_roots`, a folder or a save path cell has no button: the user types the path. With
    them, the button lists the server's folders, as the
    [folder](file-and-folder-paths.md#folder-path-input) and
    [save](file-and-folder-paths.md#save-path-input) path inputs do.

### Paths by the row's kind

A column can hold paths of several kinds, such as a study's files: some are files to read,
some folders, and some files to write. `CellWidget.path_by` gives the column a path widget
per kind. The row's kind is the text of another of its cells, such as a combobox's:

```python
from pathlib import Path

import composeui as cui

STUDY = Path.home() / "studies" / "beam"
KIND, PATH = 1, 2


@cui.define_view
class StudyFilesMainView(cui.MainView):
    files: cui.TableView = cui.child(
        cui.TableView,
        headers=["Name", "Kind", "Path"],
        rows=[["Mesh", "Input file", "inputs/mesh.med"], ["Results", "Output folder", "results"]],
        editable_columns=[KIND, PATH],
        cell_widgets={
            KIND: cui.CellWidget.combobox(["Input file", "Output file", "Output folder"]),
            PATH: cui.CellWidget.path_by(
                KIND,
                {
                    "Input file": cui.CellWidget.file_path({"MED": (".med",)}),
                    "Output file": cui.CellWidget.save_path({"Text": (".txt",)}),
                    "Output folder": cui.CellWidget.folder_path(),
                },
                base_folder=STUDY,
            ),
        },
    )
```

![The Mesh input file and Results output folder share one path column](../images/guide/paths-by-kind-web.png)

- **The row's kind picks the widget.** The "Input file" row's "…" button picks a file, and
  the "Output folder" row's a folder. When the user changes the kind, the path cell's
  widget follows: the app does nothing. The path's text stays as it is.
- **A kind without a widget** shows a plain cell, which the user types in when the column is
  editable.
- **`base_folder`** applies to the widgets of the kinds that have no `base_folder` of their own.
- **`cell_widget(row, column)`** gets a cell's widget. For `path_by`, it gets the widget of the
  row's kind. For example, to read its path: `table.cell_widget(row, PATH).path(text)` gives the
  path that `text` names from `base_folder`. It is `None` for a cell without a widget.

[`studyinputs.py`](../../src/examples/studyinputs.py) lists a study's files this way.

### A widget per row

When no cell of a row tells which widget its cells need, override `cell_widget(row, column)`.
For example, a study's inputs can have the same name but be a file or a folder, and only the
app knows which:

```python
from typing import Optional

import composeui as cui

PATH = 1


@cui.define_view
class InputsTableView(cui.TableView):
    # the rows of folders, which no cell shows
    _folders: tuple[int, ...] = ()

    def show_inputs(self, rows: list[list[str]], folders: tuple[int, ...]) -> None:
        self._folders = folders
        self.rows = rows

    def cell_widget(self, row: int, column: int) -> Optional[cui.CellWidget]:
        if column != PATH:
            return super().cell_widget(row, column)
        return cui.CellWidget.folder_path() if row in self._folders else cui.CellWidget.file_path()


@cui.define_view
class StudyInputsMainView(cui.MainView):
    inputs: InputsTableView = cui.child(
        InputsTableView, headers=["Name", "Path"], editable_columns=[PATH]
    )

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.inputs.show_inputs([["Mesh", "mesh.med"], ["Mesh", "materials"]], folders=(1,))
```

![The two Mesh rows show mesh.med and the materials folder in their Path cells](../images/guide/widget-per-row-web.png)

- **Every backend uses it.** Qt, Textual, and the web draw each cell with the widget that
  `cell_widget` gives, and its "…" button picks a path of that kind. On the web, the list of the
  server's files opens for it, and an upload stays while a cell holds its path.
- **Set what it reads before `rows`.** The table asks `cell_widget` again when `rows` or
  `cell_widgets` change, and after the user's edit. In the example, `show_inputs` sets
  `_folders` first. A field whose name starts with `_` doesn't reach the renderer.
- **The header's check box comes from `cell_widgets`.** A check-all box (`check_all`) is a
  column's: `cell_widget` doesn't add one.

### A link's query from the record

A link cell's query takes the row's cells (`query_columns`). When the page needs values that
the table doesn't show, override `link_query(row, column)`. It gives the query of the cell's
link. For example, each produced file links to the viewer, by its study, its run, and its name,
but the table shows only its name:

```python
import attrs

import composeui as cui


@attrs.frozen
class RunFile:
    name: str
    run: str


@cui.define_view
class FilesTable(cui.RecordTableView[RunFile]):
    # the study of the files, which no row shows
    _study: str = ""

    def show_files(self, study: str, files: list[RunFile]) -> None:
        self._study = study
        self.records = files

    def link_query(self, row: int, column: int) -> dict[str, str]:
        record = self.records[row]
        return {"study": self._study, "run": record.run, "file": record.name}


@cui.define_view
class FilesPage(cui.PageView):
    route = "files"
    page_title = "Files"

    files: FilesTable = cui.child(
        FilesTable,
        columns=[
            cui.Column("name", "File"),
            cui.Column("name", "View", widget=cui.CellWidget.link("viewer")),
        ],
    )


@cui.define_view
class ViewerPage(cui.PageView):
    route = "viewer"
    page_title = "Viewer"


@cui.define_view
class Pages(cui.Router):
    files: FilesPage = cui.child(FilesPage)
    viewer: ViewerPage = cui.child(ViewerPage)


@cui.define_view
class AppMainView(cui.MainView):
    pages: Pages = cui.child(Pages)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.pages.files.files.show_files("12", [RunFile("resu.rmed", "beam-1")])
```

The View cell of `resu.rmed` shows the viewer with the query
`{"study": "12", "run": "beam-1", "file": "resu.rmed"}`. On the web, its address is
`/viewer?study=12&run=beam-1&file=resu.rmed`.

- **Every backend uses it.** A click on the link shows its page with this query. A link without a
  route doesn't ask for it.
- **Assign `records` again when a value that it reads changes alone.** On the web, the table asks
  `link_query` again each time `records` or `rows` are assigned, also for records whose cells are
  the same. Qt and Textual ask only at the click. In the example, `show_files` sets `_study`, then
  `records`. A field whose name starts with `_` doesn't reach the renderer. Else the link keeps
  its old address on the web: the web refuses its click, and draws the table again.
- **The query never holds the key `tab`**, which the web's addresses take. The link's click
  raises `ValueError`, and on the web, its drawing too.

### Details under a row

A row of a `RecordTableView` can expand to show a detail under it: a view of its own, such as a
table of an order's parts. Subclass the table and override `build_detail`:

```python
from collections.abc import Hashable

import attrs

import composeui as cui


@attrs.frozen
class Part:
    name: str
    quantity: int


@attrs.frozen
class Order:
    number: int
    client: str
    parts: tuple[Part, ...] = ()


@cui.define_view
class PartsTableView(cui.RecordTableView[Part]):
    pass


@cui.define_view
class OrderDetail(cui.VerticalView):
    parts: PartsTableView


@cui.define_view
class OrdersTableView(cui.RecordTableView[Order]):
    def build_detail(self, record: Order) -> OrderDetail:
        return OrderDetail(
            frame=cui.Frame(title=f"Order {record.number} items"),
            parts=PartsTableView(
                columns=[cui.Column("name", "Part"), cui.Column("quantity", "Quantity")],
                records=list(record.parts),
            ),
        )

    def has_detail(self, record: Order) -> bool:
        return len(record.parts) > 0

    def detail_key(self, record: Order) -> Hashable:
        return record.number

    def detail_text(self, record: Order) -> str:
        return " ".join(part.name for part in record.parts)


@cui.define_view
class OrdersMainView(cui.MainView):
    orders: OrdersTableView = cui.child(
        OrdersTableView,
        columns=[cui.Column("number", "Order"), cui.Column("client", "Client")],
    )

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.orders.records = [
            Order(101, "Martin", (Part("Pump", 2), Part("Sensor", 7))),
            Order(102, "Dupont"),
        ]
```

![The expanded row contains a framed Order 101 items table with Pump and Sensor](../images/guide/table-details-web.png)

- **Which rows expand.** `has_detail` says which records have a detail: all of them by
  default. A row with a detail starts with an arrow. A click on the arrow expands or collapses
  the row, and doesn't select or open it.
- **Expand on a click.** Set `expands_on_click = True` to expand or collapse a row with a click
  anywhere on it, as its arrow does. The click selects the row too, so the keys go on from it.
  A double click expands or collapses the row once, and opens nothing: Enter still opens the
  row. A click on a cell that edits, on a button or on a link, or with Ctrl or Shift, does what
  it does without the option. A click on a row without a detail only selects it. When a
  `selection_changed` callback gives new records, the row selected expands, wherever it moved.
  A click does one thing: setting `expands_on_click` and `activates_on_click` together raises
  a `ValueError`. The app sets the option: a study does not save it. Qt tints the row under the
  pointer if it has a detail.
- **The rows expanded.** `expanded_rows` holds the indexes in `records` of the rows expanded.
  The app sets it to expand rows itself. `expanded_changed` emits the new list when the user
  expands or collapses a row, not when the app sets it. `detail_view(row)` gives a row's detail,
  or `None` before it first expands.
- **A detail is built once.** The table builds a row's detail when the row first expands, and
  keeps it while the row is collapsed, with what the user did in it. Its signals get the main
  view and the model, as the table's do.
- **New records.** When `records` changes, each record keeps its detail and stays expanded if
  its key stays: `detail_key` gives the key, the record itself by default. A changed record
  with the same key gets a new detail, unless `update_detail(view, record)` shows the change
  in the detail and returns `True`. A record that the user edits in the table keeps its detail
  under its new key. Two records with the same key raise a `ValueError`. The table refuses a
  user's edit that would give a record the key of another one, and says why in a notification.
- **Search.** The table's search finds a row by the text of its cells, and by the text that
  `detail_text` gives: none by default.
- **Not saved.** The details and `expanded_rows` are the app's: the study doesn't save, load
  or reset them.

Qt shows the detail's widget under the row's cells, inset in a band across the table, and
the arrow in the row's header. The + and - keys expand and collapse the current row. On the
web, the arrow is a button in the row's first cell, and the detail is a row under it. Textual
tables show only text: the arrow is in the row's label, the + and - keys work as on Qt, and the
details show under the table, each with its row's text as its title. The names of the arrow
for screen readers are `expand_text` and `collapse_text`.

### A menu on each row

A table can give each row a menu of actions, such as Open and Delete the results for a list of
studies. Set its `row_menu` to a `Menu`, whose `ActionView` and `SeparatorAction` fields are the
entries, in order, as in a menu of the window:

```python
from typing import Optional, cast

import attrs

import composeui as cui


@attrs.frozen
class Study:
    name: str
    has_results: bool = False


@cui.define_view
class StudyMenu(cui.Menu):
    open_study: cui.ActionView = cui.child(cui.ActionView, text="Open")
    separator: cui.SeparatorAction = cui.child(cui.SeparatorAction)
    delete_results: cui.ActionView = cui.child(cui.ActionView, text="Delete the results")


@cui.define_view
class StudiesTableView(cui.RecordTableView[Study]):
    row_menu: Optional[cui.Menu] = cui.child(StudyMenu)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.row_menu_opened.connect(self._enable_entries)
        self.menu.delete_results.triggered.connect(self._delete_results)

    @property
    def menu(self) -> StudyMenu:
        return cast("StudyMenu", self.row_menu)

    def _enable_entries(self, row: int) -> None:
        self.menu.delete_results.is_enabled = self.records[row].has_results

    def _delete_results(self) -> None:
        row = self.menu_row
        if row is not None:  # None when the row is gone since the menu opened
            records = list(self.records)
            records[row] = attrs.evolve(records[row], has_results=False)
            self.records = records


@cui.define_view
class StudiesMainView(cui.MainView):
    studies: StudiesTableView = cui.child(StudiesTableView, columns=[cui.Column("name", "Study")])

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.studies.records = [Study("Beam", has_results=True), Study("Plate")]
```

- **Entries for the row.** `row_menu_opened` emits the row's index in `rows` when the user opens
  its menu, before the menu shows. Its callbacks enable, disable, check or hide the entries for
  that row.
- **The menu's row.** `menu_row` holds the index of the row whose menu the user opened last. An
  entry's `triggered` callbacks read it to act on that row. It is `None` before the first
  opening, and once the row is gone.
- **New rows.** When `rows` changes, `menu_row` follows its row if the new rows hold the row's
  cells exactly once. A `RecordTableView` finds the row's record by `detail_key` instead, so a
  record that changes but keeps its key keeps its menu, and so does a record that the user
  edits in the table, under its new key. Else the menu closes, and `menu_row` becomes `None`.
- **Set once.** Give `row_menu` when the table is built, as a field's default or an argument:
  it can't change after.
- **Entries only.** A row's menu holds `ActionView` and `SeparatorAction` fields. A submenu or
  a file action (a `PickFileAction`, or the Open, Save, or Save As entry of `FileMenu`) raises a
  `TypeError`. An entry's `shortcut` does nothing there: the menu acts on the row it opened on.
- **Not saved.** The study doesn't save, load or reset the menu, its entries, or `menu_row`.

Qt pops up a `QMenu` at the pointer on a right click on a row, and under the current cell on
the keyboard's menu key or Shift+F10. Textual shows a list under the selected row on Shift+F10.

On the web, each row ends with a "⋮" button. Its list opens under it, or over it where the
window has no room under it. The keyboard's menu key or Shift+F10 on a row opens it too. The
arrow keys move through the entries, and Escape closes the list. An entry that changes while
its list is open shows the change at the next opening. The name of the button for screen
readers is `menu_text`.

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

![A shared header spans two columns and colors distinguish the cell states](../images/guide/table-header-styles-web.png)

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
  `CellWidget.check_box()`, which is as wide as its box or its header. A column whose check boxes
  come from `cell_widget` shares the width too.
- **Textual** colors the cell's text, dims a disabled cell, and shows the mark as a glyph
  (✓, !, ✗, ◌, ◷). It shows a badge as black text on the tone's color, the same in every
  terminal theme. A terminal has no cell across rows: the covered cells are empty. With groups,
  the header has two lines, each group's text over its first column. The rows' headers are
  the `DataTable`'s row labels. A column is as wide as its longest text, and the table
  scrolls sideways: Textual cuts no text.
- **The web** colors the cell, grays a disabled cell, and shows the mark as an icon named
  for screen readers. A badge is a daisyUI `badge`, tinted by the tone's color. A cell spans
  its rows (`rowspan`), and a group its columns (`colspan`). Each row starts with its header
  (`<th scope="row">`). A column is 20rem wide at most. A text cut there shows whole in a
  tooltip, and screen readers read it whole. A large table cuts its texts the same way.

The Measurements tab of [`pipechart.py`](../../src/examples/pipechart.py) uses each of these
looks.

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

![Mesh shows its start time and Load shows its queue position](../images/guide/table-job-states-web.png)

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

## A large table

A `SourceTableView` shows the rows of a source, such as a million results of a study. It
never reads all the rows. It reads only the rows that it shows, a window at a time. A
`TableView` keeps every row as text, which suits a small table that the user edits.

![The source table shows sensor readings formatted to two decimal places](../images/guide/source-readings-web.png)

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
height of its column, and Textual makes it as tall as its rows, but not taller than the terminal
(see below). Set `max_height`, in pixels, for another limit, for example `max_height=300`: its
box is then as tall as its rows, up to that height, and the table scrolls its other rows. As on
a [table of records](#a-table-of-records), the height counts the headers and the rows, a
terminal line is about 16 pixels, and an enlarged table takes the whole window. A study does not
save `max_height`.

### Sorting and filtering a large table

These settings of the view name the columns of the source:

- `sort_column` and `sort_descending` sort the rows.
- `search` finds a text in the text columns.
- `filters` hold the filters, written as the user types them (see
  [Sorting and filtering](#sorting-and-filtering)).

![The large readings table shows an active status filter and the remaining rows](../images/largetable-web.png)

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
  [colored columns](#colored-columns).
- When only `column_colors` changed, a job reads the new ranges alone. The rows keep their
  order.

The web orders the rows in the thread of the request. The page never freezes.

`filterable_columns` names the columns that the user filters. The table then shows the
filter bar of [Sorting and filtering](#sorting-and-filtering) above its rows. The bar has a
search, "+ Filter", the filters as chips, and the count of the rows shown
("1,234 of 1,000,000"). Without `filterable_columns`, only the app sets the search and the
filters.

### Cells, selection, copy, and export

- **The cells** show the values in the format that `column_formats` gives, such as `".2f"`
  or `".0%"`. A date or a time takes the codes of `strftime`, such as `"%Y-%m-%d %H:%M"`. The
  export keeps the full value. A cell of `None` is empty. An enum shows its text.
- **The selection** is a list of ids: `selected_ids`. A new order keeps the selected rows
  that it still shows. A click on a row selects it. With `SelectionMode.MULTIPLE`, the
  click adds the row, or removes it if it is selected. `selection_changed` emits the ids.
  A double click, or Enter, emits the id of the row with `row_activated`. With
  `activates_on_click`, a click without Ctrl or Shift emits it too, as on any table (see
  [A table of records](#a-table-of-records)).
- **Ctrl+C** copies the selected rows, in their order, as tab-separated text that a
  spreadsheet takes. Each row is a line, with its cells as shown, and without the headers
  (`selection_text`). The view reads the rows from the source a window at a time.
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
  - Each row starts with its position, and the header shows Qt's sort indicator.
  - A selected row has the highlight colors. Shift+click selects the rows from the row
    clicked last. Space selects the current row, and Enter activates it.
  - "Export CSV…", above the rows and in their context menu, asks where to save the file.
  - While a job orders the rows, the cursor over them is busy.
- **Textual** draws the headers on the first line, then only the lines on screen.
  - In a page, a tab, or a column, the table is as tall as its rows, but not taller than the
    terminal, or than `max_height` when it is set, as a table of records. Elsewhere, it takes
    all the free lines.
  - A cursor marks a row. The arrow keys, Page Up, Page Down, Home, and End move it.
  - Space selects the row of the cursor, and Shift+Space or Shift+click a range. Enter or
    a double click activates the row.
  - The header of the sorted column ends with ▲ or ▼.
  - The key `e` asks where to export the rows as CSV.
  - While a job orders the rows, Textual's loading indicator covers them.
- **The web** scrolls the rows in a frame, and draws only the rows near the view.
  - Once the user stops scrolling, the page asks for the rows shown. Past 400,000 rows,
    the scroll bar keeps the height of 400,000 rows, and its position maps to a row by its
    ratio.
  - Each header is a button, with `aria-sort`. A sort scrolls back to the top.
  - A click or Enter on a row selects it (`aria-selected`, or `aria-current` for one row
    at most). A double click or Enter then activates it. The web selects no range.
  - The "Export CSV" link above the frame downloads the rows. The server streams them, a
    window at a time.

[`largetable.py`](../../src/examples/largetable.py) shows a million rows this way.

### Rows in SQLite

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

[`largetable.py`](../../src/examples/largetable.py) writes its readings into SQLite in a job,
then shows them this way.

### Editing a record of a large table

Use a [form dialog](organizing-the-window.md#form-dialogs) to edit a row in a large SQLite
table. Update the row by its primary key, which stays the same when sorting moves the row.

```python
from __future__ import annotations

from typing import Optional

from attrs import field, setters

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
    order_id: Optional[int] = field(
        default=None, init=False, on_setattr=setters.NO_OP, metadata={cui.OMIT: True},
    )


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
delivery city and stores the id in `dialog.order_id`. `OMIT` excludes the id from the saved
study. `setters.NO_OP` skips renderer updates for that field.

When the user clicks "Save" and the checks pass, the dialog emits `accepting`.
`save_order` uses the stored id in the `UPDATE` query. If the order has been deleted,
`refusing` shows a message and keeps the dialog open with the entered city.
After SQLite commits the update, the `SqliteTable.changed` signal tells the view to read
the rows again. "Cancel" closes the dialog and leaves the stored city unchanged.

### Rows in a dataframe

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

[`uberpickupsframe.py`](../../src/examples/uberpickupsframe.py) shows a million pickups of a
Polars frame this way.

## Color scales

A `ColorScale` gives a value its color between a low and a high value, such as a
temperature from blue to red. A table colors the cells of a column by it, a map its points
(see [Points that carry data](maps.md#points-that-carry-data)), and a `ColorLegendView` shows
which value each color stands for.

```python
import composeui as cui

scale = cui.ColorScale.sequential(low=0, high=100)
scale.color(25)  # "#3b528b"
scale.color(150)  # "#fde725": past `high`, the color of `high`
scale.color(None)  # None: no color
```

- **`ColorScale.sequential()`** is viridis: dark blue for low values, to yellow for high
  values. It stays readable in grayscale and with color blindness.
- **`ColorScale.rainbow()`** is Turbo: dark blue for low values, through cyan, green and
  yellow, to dark red. It is the rainbow that simulation tools often show, without the false
  bands of light of the older "jet". Unlike viridis, it isn't readable in grayscale or with
  color blindness.
- **`ColorScale.diverging(middle=0)`** is ParaView's "Cool to Warm": blue below `middle`,
  gray on it, and red above it. The blue half covers `low` to `middle`, and the red half
  `middle` to `high`, so `middle` stays gray in any range.
- **`ColorScale(colors, low=..., high=..., middle=...)`** is a scale of your own: two
  `#rrggbb` colors at least, evenly spaced from `low` to `high`. A value between two colors
  takes a color between theirs.

A value below `low` takes the color of `low`, and a value above `high` the color of `high`.
`None`, NaN, and text take no color. The colors are data: they are the same in every theme.

A scale without `low` or `high` needs a range from elsewhere. A table gives it the range of
the column's numbers (see [Colored columns](#colored-columns)). Elsewhere, give it to
`color(value, low=..., high=...)`. `colors_of(values, low=..., high=...)` colors a
list or a NumPy array at once. `table(count)` gives `count` colors evenly spaced from the first
to the last, for example for a lookup table. `positions_of(values, low=..., high=...)` gives
where each number of a NumPy array falls on the scale, from 0 to 1, NaN for no value: the place of
its color in such a table. A [mesh's field](meshes.md#fields) uses them.

Values that are equal but for the rounding of their computation take one color. A range is that
narrow when its width is at most 1e-12 times its largest end, in absolute value. The values then
take the color of the middle of the scale, as equal values do. With `middle`, they take the gray
on it, or the last color on their side of it. A column, a heatmap and a mesh's field follow this
rule too, also in a range that the app gives. Integers are exact, and keep their colors. The rule
doesn't apply to rounding around 0, such as from -1e-17 to 1e-17: only the app can
tell that these values are 0. Give the scale its own `low` and `high` there.

A `TableView` colors its cells through `cell_styles` (see
[How cells and headers look](#how-cells-and-headers-look)). The text on each cell is black or
white, whichever reads better. Here, `scale` is the scale of the example above:

```python
import composeui as cui

temperatures = [12.5, 48.0, 96.1]
table.rows = [[f"{value:.1f}"] for value in temperatures]
table.cell_styles = {
    (row, 0): cui.CellStyle(background=scale.color(value))
    for row, value in enumerate(temperatures)
}
```

### Colored columns

A `RecordTableView` colors a column by the `color_scale` of its `Column`. A
`SourceTableView` colors the columns of `column_colors`, a `ColorScale` by column name:

```python
import attrs

import composeui as cui


@attrs.frozen
class Sample:
    name: str
    temperature: float


SAMPLES = [Sample("a", 12.5), Sample("b", 48.0), Sample("c", 96.1)]


@cui.define_view
class SamplesView(cui.VerticalView):
    small: cui.RecordTableView[Sample] = cui.child(
        cui.RecordTableView[Sample],
        columns=[
            cui.Column("name", "Name"),
            cui.Column("temperature", "Temperature", color_scale=cui.ColorScale.sequential()),
        ],
        records=SAMPLES,
    )
    large: cui.SourceTableView = cui.child(
        cui.SourceTableView,
        source=cui.ListSource(Sample, {"name": "Name", "temperature": "Temperature"}, SAMPLES),
        column_colors={"temperature": cui.ColorScale.sequential()},
    )
```

![Temperature cells follow a color scale in both tables](../images/guide/table-colors-web.png)

- **A scale without a range takes the column's.** The range goes from the lowest to the
  highest number of the column, in all the rows, also the rows that the search and the
  filters hide. So a cell keeps its color while the user filters. NaN and the infinities
  are left out.
- **The range follows the rows.** New records, or the source's `changed`, compute it again.
- **A large table asks its source for the range** (`column_range`): with the order of its
  rows when the source changed, alone when `column_colors` changed. On Qt and Textual, a job
  reads it from a source of 100,000 rows or more. A scale with a `low` and a `high` asks for
  nothing.
  `ListSource`, `DataFrameSource`, and `SqliteSource` compute the range: the frame's library
  or SQLite does the work, not Python. SQLite reads each end from the column's index, or else
  reads the whole column: index a column that a large table colors. A source of your own
  without `column_range` needs scales with a `low` and a `high`, else the table raises a
  `TypeError`.
- **A cell's own background wins.** On a `RecordTableView`, a `CellStyle` of `cell_styles`
  with a `background` keeps it. A `CellStyle` without one, for example with a mark only, takes
  the column's color.
- **The text is black or white,** whichever reads better on the color.

The study does not save the scales: the app sets them.

Qt and the web color the cell. Textual colors the text of a small table's cell, as for
`cell_styles`, and the whole cell in a large table. Qt and Textual show a selected row of a
large table in the selection's colors.

### A color legend

A `ColorLegendView` shows the colors of its `scale` in a bar, with round values under the
bar. Its `title` goes over the bar:

```python
import composeui as cui


@cui.define_view
class ResultsView(cui.VerticalView):
    legend: cui.ColorLegendView = cui.child(
        cui.ColorLegendView, scale=cui.ColorScale.diverging(), title="Stress (MPa)"
    )
```

| Qt | Textual | Web |
| --- | --- | --- |
| ![The legend labels the stress scale in MPa](../images/guide/color-legend-qt.png) | ![The terminal labels the same stress scale](../images/guide/color-legend-textual.png) | ![The browser shows the same stress scale in MPa](../images/guide/color-legend-web.png) |

The bar runs from the color of `low` to the color of `high`: the scale's own, else the
legend's `low` and `high` fields. Without a range, the legend shows no values. Set `low`
and `high` when the values are known, for example `legend.low, legend.high = -2.0, 5.0`. When
all the values are equal, the legend shows one value, with 6 significant digits, or rounded to a
whole number from a million.

`value_format` sets how the legend writes its values, such as `"{:.3g}"` for 3 significant digits
or `"{:.1f} MPa"` for one decimal and a unit. By default, the legend writes the digits that tell
the values apart. A format with too few digits can write the same text under two ticks.

A colored table fills the legend of a column with its scale and the range it uses, and
fills it again when the range changes:

```python
# in a view with a `table` and a `legend`
self.table.fill_legend("temperature", self.legend)  # a column's field, or its name
```

The study does not save `scale`, `low`, `high`, or `value_format`: the app sets them.

What each backend shows:

- **Qt** paints the bar with a gradient, and the values under ticks.
- **Textual** colors a row of cells, and writes the values under them. A value that would
  touch or overlap the one before it is left out.
- **The web** shows the bar as a CSS gradient, and the values under it.
