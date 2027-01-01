# Widgets in table cells

A cell of a [table of records](tables.md#a-table-of-records) can hold a widget, such as a check
box, a path, or a link to a page.

## Widgets in cells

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

| Web | Qt | Textual |
| --- | --- | --- |
| ![The table shows editable check boxes and choices inside its cells](../images/guide/table-cell-widgets-web.png) | ![The table shows editable check boxes and choices inside its cells, on Qt](../images/guide/table-cell-widgets-qt.png) | ![The table shows editable check boxes and choices inside its cells, in a terminal](../images/guide/table-cell-widgets-textual.png) |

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

A click on a cell's widget acts on the widget only: it doesn't select or deselect the row. The user
can then click a row's button and keep another row selected. To act on the row clicked, use the row
that `cell_clicked` emits, not `selected_rows`. A click elsewhere on the row selects it. On Qt and
the web, that includes the space of the cell beside its button or its box. On Textual, the whole
cell is the widget. A disabled widget, or one that edits a cell in a column that is not editable,
does nothing. On Qt and Textual, a click on it selects the row, but not on the web.

With `check_all=True`, the column's header starts with a check box. The box is checked when
all the shown rows are, and partly checked when only some are. A click checks every shown
row, or unchecks them all when all are checked. Each changed cell is an edit. The app does
the same with `check_all(column, is_checked=True)`. `column_checked(column)` tells whether
the shown rows are all checked (`True`), none (`False`), or some (`None`).

The study does not save `cell_widgets`: they are the app's setup.

The Study tab of [`heatsink/study.py`](../../src/examples/heatsink/study.py) marks each input
that varies with a check box. For a Monte-Carlo study, it picks the law of each input's draws
with a combobox.
[`velib.py`](../../src/examples/velib.py) acknowledges
an alarm from the button of its row. The table of [`gallery.py`](../../src/examples/gallery.py)
opens its Charts page from a link.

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
  in a new tab.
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

## Paths by the row's kind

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

| Web | Qt | Textual |
| --- | --- | --- |
| ![The Mesh input file and Results output folder share one path column](../images/guide/paths-by-kind-web.png) | ![The Mesh input file and Results output folder share one path column, on Qt](../images/guide/paths-by-kind-qt.png) | ![The Mesh input file and Results output folder share one path column, in a terminal](../images/guide/paths-by-kind-textual.png) |

- **The row's kind picks the widget.** The "Input file" row's "…" button picks a file, and
  the "Output folder" row's a folder. When the user changes the kind, the path cell's
  widget follows: the app does nothing. The path's text stays as it is.
- **A kind without a widget** shows a plain cell, which the user types in when the column is
  editable.
- **`base_folder`** applies to the widgets of the kinds that have no `base_folder` of their own.
- **`cell_widget(row, column)`** gets a cell's widget. For `path_by`, it gets the widget of the
  row's kind. For example, to read its path: `table.cell_widget(row, PATH).path(text)` gives the
  path that `text` names from `base_folder`. It is `None` for a cell without a widget.

[`heatsink/monitor.py`](../../src/examples/heatsink/monitor.py) lists a solver case's files this
way.

## A widget per row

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

| Web | Qt | Textual |
| --- | --- | --- |
| ![The two Mesh rows show mesh.med and the materials folder in their Path cells](../images/guide/widget-per-row-web.png) | ![The two Mesh rows show mesh.med and the materials folder in their Path cells, on Qt](../images/guide/widget-per-row-qt.png) | ![The two Mesh rows show mesh.med and the materials folder in their Path cells, in a terminal](../images/guide/widget-per-row-textual.png) |

- **Every backend uses it.** Qt, Textual, and the web draw each cell with the widget that
  `cell_widget` gives, and its "…" button picks a path of that kind. On the web, the list of the
  server's files opens for it, and an upload stays while a cell holds its path.
- **Set what it reads before `rows`.** The table asks `cell_widget` again when `rows` or
  `cell_widgets` change, and after the user's edit. In the example, `show_inputs` sets
  `_folders` first. A field whose name starts with `_` doesn't reach the renderer.
- **The header's check box comes from `cell_widgets`.** A check-all box (`check_all`) is a
  column's: `cell_widget` doesn't add one.

## A link's query from the record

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
