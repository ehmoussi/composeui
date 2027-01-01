# File upload

`FileUploadView` lets the user give the app a file, such as a dataset to explore. It shows a
button and the file's name. It has no text field: the user can pick a file, but cannot type a
path of the server. Use it for a public app. Use a
[file path input](file-and-folder-paths.md#file-path-input) when the user names a file that stays
where it is.

| Web | Qt | Textual |
| --- | --- | --- |
| ![The browser offers a CSV chooser](../images/guide/file-upload-web.png) | ![The Qt window offers a CSV chooser](../images/guide/file-upload-qt.png) | ![The terminal offers a CSV chooser](../images/guide/file-upload-textual.png) |

```python
import composeui as cui


@cui.define_view
class ExplorerView(cui.MainView):
    upload: cui.FileUploadView = cui.child(cui.FileUploadView, extensions={"CSV": (".csv",)})
    summary: cui.LabelView = cui.child(cui.LabelView)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.upload.uploaded.connect(self._show_file)

    def _show_file(self, file: cui.UploadedFile) -> None:
        self.summary.text = f"{file.name}: {file.size:,} bytes"
```

`uploaded` gives an `UploadedFile`, and `file` holds the last one (`None` before the first):

- **`name`** is the user's name for the file. Show it, but do not use it to build a path.
- **`size`** is its size in bytes.
- **`media_type`** is its type, such as `text/csv`, or an empty text when it is not known. The
  browser sends this type: it is not a check of the content.
- **`path`** is the file to read.
- **`is_temporary`** tells whether `path` is a copy that the session owns.

`clear()` empties the view. The file is not part of a study, so New and Open keep it, and a saved
study holds no path to it. A session keeps it when it's saved and opened again (see
[What a session keeps](../user-guide/saving-and-loading-state.md#what-a-session-keeps)).
`extensions`, `browse_text`, `empty_text`, and `uploading_text` set the file types and the texts. To
take several files at once, see [Several files at once](#several-files-at-once).

What each backend does:

- **Qt** shows a `QPushButton` that opens its file dialog, and a `QLabel`. `path` is the user's own
  file, without a copy.
- **Textual** shows a button that opens the file picker of `textual-fspicker`, and a label. `path`
  is the user's own file, without a copy.
- **The web** shows a button that opens the browser's file picker. The browser uploads the file, and
  each session keeps its own copy. While the file goes, the button takes no click, and
  `uploading_text` shows beside it. A click elsewhere on the page does not wait for a long upload:
  the app sees the new file only in `uploaded`. `WebSettings.max_upload_size` limits the size (see
  [How the web differs from a window](../user-guide/web-backend.md#how-the-web-differs-from-a-window)). A
  [notification](../user-guide/main-view.md#notifications) says why a file is refused.

## Several files at once

Set `multiple=True` to let the user give several files in one choice. Use it for files that go
together, such as the `.shp`, `.shx`, and `.dbf` files of a shapefile, or for many files to read
in one go.

```python
import composeui as cui


@cui.define_view
class ShapesView(cui.MainView):
    shapes: cui.FileUploadView = cui.child(
        cui.FileUploadView, extensions={"Shapefile": (".shp", ".shx", ".dbf")}, multiple=True
    )
    summary: cui.LabelView = cui.child(cui.LabelView)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.shapes.files_uploaded.connect(self._show_files)

    def _show_files(self, files: tuple[cui.UploadedFile, ...]) -> None:
        self.summary.text = ", ".join(file.name for file in files)
```

- **`files_uploaded` gives the files of one choice,** as a tuple, in the order given. `files`
  holds them, and `file` is the first one. With `multiple`, `uploaded` never emits: one callback
  gets the whole choice. Without `multiple`, `files_uploaded` emits too, with one file.
- **The files keep their folder and their names where they can,** so a file can name another
  file beside it. Qt and Textual give the user's own files. Textual's picker gives the files of
  one folder. Qt's dialog shows one folder at a time, but some systems' dialogs also show a
  search or the recent files, which can mix folders. The web keeps the files of each choice in a
  folder of their own, under their own names. On the web, a name that some system cannot hold,
  such as `a:b.shp`, or a name that hides the file, such as `.roads.shp`, becomes the name that
  one upload gets.
- **On the web, a choice is kept whole, or refused whole.** A file of a type that `extensions`
  does not give refuses the choice. So do two names that one folder cannot hold apart, such as
  `Roads.shp` and `roads.shp`. A notification says why, and the view keeps its previous files.
- **On the web, the limits apply to the whole choice.** `max_upload_size` limits the size of the
  files together, and a choice holds at most 100 files.
- **`files_text`** shows beside the button while the view holds several files: `{count} files`
  by default.

What each backend does:

- **Qt** opens `QFileDialog.getOpenFileNames`.
- **Textual** opens the picker of `textual-fspicker`, with marks. Space or Ctrl+click marks the
  file under the cursor, and a ✓ shows before it. Open gives the marked files. Without marks,
  Open gives the file named in the field, as for one file. Another folder, a name typed in the
  field, or Enter on a file drops the marks. Some terminals do not send Ctrl with a click: Space
  always works.
- **The web** opens the browser's file picker, which takes several files. The page does not send
  a choice that is too large or holds too many files.

## Files dropped on an area

Set `drop_area=True` to show the view as an area that takes the files the user drops on it, with
the button inside. Use it for the first step of a task, such as the files of a new study. On the
web, the area is a row: an icon, its texts, and the button at its end, or under the texts in a
narrow area, such as on a phone. Its texts already say what to drop, so it shows no `empty_text`,
only the files' names once it holds some.

| Web | Qt | Textual |
| --- | --- | --- |
| ![An outlined upload area contains a Choose files button](../images/guide/file-drop-area-web.png) | ![An outlined upload area contains a Choose files button, on Qt](../images/guide/file-drop-area-qt.png) | ![A Choose files button, without an area, in a terminal](../images/guide/file-drop-area-textual.png) |

```python
import composeui as cui


@cui.define_view
class NewStudyView(cui.MainView):
    files: cui.FileUploadView = cui.child(
        cui.FileUploadView,
        extensions={"Study": (".comm", ".med", ".zip")},
        multiple=True,
        drop_area=True,
        drop_text="Drop the study's files here",
        drop_hint_text=".comm and .med files, their folder, or a .zip",
        browse_text="Choose files",
    )
    summary: cui.LabelView = cui.child(cui.LabelView)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.files.files_uploaded.connect(self._show_files)

    def _show_files(self, files: tuple[cui.UploadedFile, ...]) -> None:
        self.summary.text = ", ".join(file.name for file in files)
```

- **A drop gives what a choice gives.** The view emits `uploaded` and `files_uploaded`, and
  shows the file's name or how many files, as after a click on the button.
- **A folder gives its files of `extensions`,** and those of its folders, in the order of their
  names. The hidden files and folders, whose names start with a dot, stay out. The other files
  of the folder stay out too. Without `extensions`, a folder gives all its files that are not
  hidden.
- **A file of another type refuses the drop,** as it refuses a choice. More than one file
  refuses the drop without `multiple`, and so do a folder that gives no file and a folder
  that can't be read.
- **A folder is read up to 10 000 files and folders,** hidden ones included, on every backend.
  A larger folder, such as a whole disk, would take minutes to read: the view stops reading it
  and refuses the drop. On the web, the reading also stops once the files kept pass a limit of
  a choice, 100 files or `max_upload_size`, and the notification names the limit.
- **The files go without their folders.** A drop gives a list of files, as a choice does. On
  the web, two files of the same name, from two folders, refuse the drop.
- **`drop_text`** is the area's text, and **`drop_hint_text`** shows below it, such as the
  types that the area takes. An empty `drop_hint_text` shows nothing.

What each backend does:

- **Qt** takes the files and folders dropped from the file manager. A drag that the view refuses
  shows a cursor that says so, and drops nothing. Qt reads a folder as the drag enters the view.
- **Textual** shows the button alone, without the area or its texts. Many terminals paste the
  paths of the files dropped on them. When the button has the focus, the view takes these paths,
  quoted or as `file://` URLs. It ignores any other text that is pasted.
- **The web** takes the files dropped from the computer, and the files of a folder when the
  browser gives them. The page sends them as it sends a choice, with the same limits. A
  notification says why a drop is refused. On a page with an area, a file dropped beside the
  area does nothing: without an area, the browser would open the file instead of the page.

## When the copy is deleted

The session keeps its copy while the view holds the file. After the view's next upload, after
`clear()`, or after the app replaces the view on a page not shown yet, the session deletes the copy
once the main view's [jobs](../user-guide/threads.md) are over. When another view shows the file's
path, such as a view that the app gave the files to, a path field or a table's path cell, the copy
stays until the session ends. The copies of a choice of several files stay and go together. So a job
can read a large file, even if the user uploads another one before the job opens it. If that job's
result no longer matters, cancel it, or start the next one with `Task.start_latest`, so that the
copy goes sooner.

While a job runs, each replaced copy stays on the disk. A thread that the app starts itself is not
a job: the session can delete the file that this thread reads.

The copies that stay add up. When an app copies the path of each upload to another view, such as a
table that lists them, every replaced copy stays until the session ends, and many large uploads can
fill the disk. The limit is `WebSettings.min_free_disk`, the space that uploads leave free (see
[The web backend](../user-guide/web-backend.md)).

The end of the session deletes every copy, also while a job reads it. A server that stops ends
its sessions. A server that crashes, or that the system kills, leaves the copies in the temporary
folder, until an app starts again: the start removes them.
