# File and folder paths

These fields take the path of a file to read, of a folder, or of a file to write. For a file that
the user sends from their own computer, see [File upload](file-upload.md).

## File path input

A `FilePathInputView` takes the path of a file, for example a data file or a template file
for the app to read. The user types the path, or picks the file with the "…" button beside
the field.

| Web | Qt | Textual |
| --- | --- | --- |
| ![The Measurements field offers browsing and reloading](../images/guide/file-path-web.png) | ![The Measurements field has a browse button and a reload button](../images/guide/file-path-qt.png) | ![The Measurements field offers browsing and reloading, in a terminal](../images/guide/file-path-textual.png) |

```python
import composeui as cui


@cui.define_view
class DataForm(cui.FormView):
    measurements: cui.FormFilePathInputView = cui.child(
        cui.FormFilePathInputView,
        label="Measurements",
        extensions={"CSV": (".csv",)},
        has_reload=True,
    )
```

- **`text`** holds the path as the user typed it. `path` reads it as a `Path`, or `None` while
  the field is empty.
- **`extensions`** names the file types that the "…" button offers. On the web, the backend
  refuses a file of another type.
- **`path_picked`** emits the path of a file that the user picks with the "…" button. A typed
  path comes through the signals of any text field: `text_edited` and `editing_finished`.
- **`upload_folder`** keeps the file that the web uploads in a folder of the app, such as the
  study's folder, as the web's entry below says.
- **`has_reload`** adds a reload button beside the "…" button. It emits
  `reload_clicked`, for example to read the file again after it changed.
- **`browse_text`** and **`reload_text`** name the two buttons in a tooltip and for a screen
  reader. The catalogs translate them.

The state saves `text`, but not `has_reload`, `extensions`, `server_roots`, `restrict_to_roots`,
`base_folder`, `normalize_text`, or `upload_folder`, which the app sets.

What the "…" button opens:

- **Qt** shows its file dialog, in the folder of the field's path.
- **Textual** shows the file picker of `textual-fspicker`, in the folder of the field's path.
- **The web** shows the browser's file picker. The browser cannot give the page a path, so it
  uploads the file. The session keeps a copy, and the field shows the path of that copy. The
  session deletes the copy after the field's next upload, once the main view's jobs are over, or
  when the session ends. A copy whose path another view shows, such as a field where the app
  copied it, stays until the session ends. With `server_roots`, the web lists the server's files
  instead (see [Files on the server](#files-on-the-server)).
- **The web, with `upload_folder`,** puts the uploaded file in that folder, under the name the
  user gave, reduced to letters, digits, `.`, `_` and `-`. When a file has that name already,
  the upload gets a number, such as `data-1.csv`: it never replaces a file. The field shows the
  file's path, relative to `base_folder` when it is in it. The file is the app's: the session never
  deletes it. When the folder can't take the file, for example because it doesn't exist, the field
  keeps its path, and the status bar says why. Qt and Textual ignore `upload_folder`: the user picks
  a file of their own.

The file path input of [`src/examples/gallery.py`](../../src/examples/gallery.py) reads its file
again when the user presses reload, and says in a notification why it can't.

### Files on the server

On the web, the "…" button uploads a copy of the file. A copy is not always what the app
needs: a study file can refer to other files beside it, or the files are on the server
already. Give the field `server_roots`, the folders whose files the web lists:

```python
from pathlib import Path

import composeui as cui

STUDIES = Path.home() / "studies"


@cui.define_view
class StudyForm(cui.FormView):
    study: cui.FormFilePathInputView = cui.child(
        cui.FormFilePathInputView,
        label="Study",
        extensions={"Code_Aster": (".export",)},
        server_roots=(STUDIES,),
        # Qt and Textual keep to the roots too
        restrict_to_roots=True,
    )
```

- **What the web lists.** The "…" button opens a dialog with the folders and the files of
  `extensions` in a folder. The dialog starts in the folder of the field's file, else in the
  only root. A folder's item shows its files, and "Parent folder" goes up, as far as a root. With
  several roots, the dialog starts with the list of the roots.
- **Only the roots.** The dialog shows nothing outside the roots. It leaves out hidden items,
  whose name starts with a dot, and items that a symbolic link leads out of the roots to. A
  root that does not exist is left out. A folder of more than 2,000 items is listed only in
  part: the dialog asks the user to type the file's path.
- **The path picked.** A file's item puts the file's path on the server in the field, and
  `path_picked` emits it. The web copies nothing, so the files beside it stay beside it.
- **A typed path.** The user can still type any path of the server. On the web, `path` is
  `None` for a path outside the roots, symbolic links followed. Read `path`, not `text`.
- **The row's message.** When the user types a path outside the roots and leaves the field, or picks
  one, a form row shows `outside_roots_text` under the field. The row's own check (`set_validator`)
  runs only for a path inside the roots. Without one, the row's message is the roots' alone: the
  next check clears a message that the app wrote. A form dialog's OK refuses the row while the
  message shows. A field outside a form, such as a `FilePathInputView`, shows no message: its `path`
  is `None`.
- **Qt and Textual** open their dialogs in the first root while the field is empty. The user
  can leave the roots: the app runs on the user's own machine. With `restrict_to_roots`,
  Qt and Textual keep to the roots as the web does, for a path typed or picked. Set it when
  the app serves the same folders to the users of each backend.
- **The texts** of the dialog are `parent_folder_text`, `cancel_text`, `unreadable_folder_text`,
  and `partial_folder_text`, and the row's message is `outside_roots_text`. The catalogs
  translate them.

Every user of a web app sees the names of the folders and files in the roots. Give only the
folders that every user may see.

The checks of the field are in `composeui.core.view`, for the app's own paths, such as a
table's path cells. `is_within_roots(path, roots)` tells whether a path is in one of the
roots, symbolic links and `..` followed. `path_of_text(text, base_folder)` reads a typed text
as the field does, and `text_of_path(path, base_folder)` writes a path as the field shows it.

### Relative paths

A relative path, such as `inputs/model.med`, names a file from the process's working folder.
A study often names its files from its own folder instead, and the app starts elsewhere. Give
the field `base_folder`, the folder that a relative path starts from:

```python
from pathlib import Path

import composeui as cui

STUDIES = Path.home() / "studies"


@cui.define_view
class MeshForm(cui.FormView):
    mesh: cui.FormFilePathInputView = cui.child(
        cui.FormFilePathInputView,
        label="Mesh",
        extensions={"MED": (".med",)},
        server_roots=(STUDIES,),
        base_folder=STUDIES / "beam",
    )
```

| Web | Qt | Textual |
| --- | --- | --- |
| ![The Mesh field holds the relative path inputs/model.med](../images/guide/relative-path-web.png) | ![The Mesh field holds the relative path inputs/model.med, on Qt](../images/guide/relative-path-qt.png) | ![The Mesh field holds the relative path inputs/model.med, in a terminal](../images/guide/relative-path-textual.png) |

- **`text` keeps the relative path.** `path` reads it from `base_folder`: "inputs/model.med"
  reads as `~/studies/beam/inputs/model.med`. An absolute path reads as it is.
- **A picked path inside `base_folder`** shows relative to it, and one outside it shows whole.
  `path_picked` emits the whole path in both cases.
- **The roots check the whole path.** On the web, or with `restrict_to_roots`, `path` is `None`
  for a relative path that leads out of `server_roots`, with `..` or a symbolic link.
- **The "…" button** opens its dialog in `base_folder` while the field is empty, rather than
  in the first root. On the web, `base_folder` must be inside the roots, else the dialog opens
  as it would without it.
- **When `base_folder` changes,** the field keeps its text, and `path` reads it from the new
  folder.

`FolderPathInputView` and `SavePathInputView` take `base_folder` too. The state does not save
it: the app sets it, for example from the study that it opens.

### Typed text rewritten

Give the field `normalize_text`, a function that rewrites the typed text before `path` reads
it. For example, an app under WSL reads a Windows path as the path of its Linux mount:

```python
from pathlib import PureWindowsPath

import composeui as cui


def linux_mount_text(text: str) -> str:
    # C:\studies becomes /mnt/c/studies; a Linux path stays as it is
    windows = PureWindowsPath(text)
    if not windows.drive.endswith(":"):
        return text
    return "/".join(["/mnt", windows.drive[0].lower(), *windows.parts[1:]])


@cui.define_view
class StudyForm(cui.FormView):
    study: cui.FormFilePathInputView = cui.child(
        cui.FormFilePathInputView, label="Study", normalize_text=linux_mount_text
    )
```

The field still shows the text as the user typed it. `path`, the check of the roots and
`base_folder` read the rewritten text. After a pick, the field holds the path that the dialog
gave, and `path` reads it through `normalize_text` too: return a path of the system as it is.

## Folder path input

A `FolderPathInputView` takes the path of a folder, for example where the app writes its
results. The user types the path, or picks the folder with the "…" button beside the field.

| Web | Qt | Textual |
| --- | --- | --- |
| ![The Results folder field has an ellipsis button](../images/guide/folder-path-web.png) | ![The Results folder field has an ellipsis button, on Qt](../images/guide/folder-path-qt.png) | ![The Results folder field has an ellipsis button, in a terminal](../images/guide/folder-path-textual.png) |

```python
from pathlib import Path

import composeui as cui


@cui.define_view
class OutputForm(cui.FormView):
    results: cui.FormFolderPathInputView = cui.child(
        cui.FormFolderPathInputView,
        label="Results folder",
        server_roots=(Path.home() / "studies",),
    )
```

- **`text`** holds the path as the user typed it. `path` reads it as a `Path`, or `None` while
  the field is empty.
- **`path_picked`** emits the path of a folder that the user picks with the "…" button. A typed
  path comes through the signals of any text field: `text_edited` and `editing_finished`.
- **`browse_text`** names the "…" button in a tooltip and for a screen reader. The catalogs
  translate it.

The state saves `text`, but not `server_roots` or `base_folder`, which the app sets.

What the "…" button opens:

- **Qt** shows its folder dialog (`QFileDialog.getExistingDirectory`), in the field's folder,
  else in the first of `server_roots`.
- **Textual** shows the folder picker of `textual-fspicker` (`SelectDirectory`), in the same
  folder.
- **The web.** The browser cannot give the page a folder's path. On the web, without `server_roots`,
  the field has no "…" button: the user types the path. With `server_roots`, the button
  lists the server's folders in them, as a file field lists its files (see
  [Files on the server](#files-on-the-server)). A folder's item shows its folders, and
  "Choose this folder" puts the folder shown in the field. On the web, `path` is `None` for
  a path typed outside the roots.

## Save path input

A `SavePathInputView` takes the path of a file to save, for example a report that the app
writes. The file may not exist yet. The user types the path, or picks it with the "…"
button beside the field.

| Web | Qt | Textual |
| --- | --- | --- |
| ![The Report field has an ellipsis button for choosing a PDF path](../images/guide/save-path-web.png) | ![The Report field has an ellipsis button for choosing a PDF path, on Qt](../images/guide/save-path-qt.png) | ![The Report field has an ellipsis button for choosing a PDF path, in a terminal](../images/guide/save-path-textual.png) |

```python
from pathlib import Path

import composeui as cui


@cui.define_view
class ReportForm(cui.FormView):
    report: cui.FormSavePathInputView = cui.child(
        cui.FormSavePathInputView,
        label="Report",
        extensions={"PDF": (".pdf",)},
        server_roots=(Path.home() / "studies",),
    )
```

- **`text`** holds the path as the user typed it. `path` reads it as a `Path`, with the first of
  `extensions` added when the name has none of them: "report" reads as `report.pdf`.
  `path` is `None` while the field is empty.
- **`path_picked`** emits the path that the user picks with the "…" button. A typed path comes
  through the signals of any text field: `text_edited` and `editing_finished`.
- **`confirms_overwrite`** (on by default) makes the user agree to replace a file that exists
  before picking it. `is_replace_agreed` remembers it. A path typed in the field is not
  asked about: write the file with the main view's
  [`write_file`](dialogs.md#replacing-a-file), which asks when the user saves.
- **`browse_text`** ("Save as"), `file_name_text`, `save_text`, `replace_question_text`, and
  `replace_text` name the button and the texts of the dialog. The catalogs translate them.

The state saves `text`, but not `extensions`, `confirms_overwrite`, `server_roots`, or
`base_folder`, which the app sets.

What the "…" button opens:

- **Qt** shows its save dialog, on the field's path, else in the first of `server_roots`. It
  asks before it replaces a file. When the first extension, added to the name typed, names
  a file that exists, the field asks too.
- **Textual** shows the save picker of `textual-fspicker`, on the same path. Before it replaces a
  file, the field asks in a dialog of its own; Escape keeps the file.
- **The web.** The browser cannot give the page a path. On the web, without `server_roots`, the
  field has no "…" button: the user types the path. With `server_roots`, the button lists the
  server's folders in them and their files of `extensions` (see
  [Files on the server](#files-on-the-server)). A file's item puts its name in the "File name" box.
  "Save", or Enter in the box, picks the folder shown with that name. The dialog asks there before
  it replaces a file, and refuses a name that is not a file's, such as one with a separator, or a
  folder's. On the web, `path` is `None` for a path typed outside the roots.
