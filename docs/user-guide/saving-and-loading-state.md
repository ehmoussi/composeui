# Saving and loading state

Save and Open in the File menu save and open the study, in a file with the `extension` of the main
view. On Qt and Textual, Save writes into the file that the study was opened from or saved to, and
asks for a file only the first time. When another app changed that file since, Save asks before it
replaces it. Save also asks before it replaces a file that Open left values out of (see
[Versions of the state](#versions-of-the-state)). Save As always asks for a file. On the web, Save
downloads the study instead, and the File menu has no Save As. `-f FILE` on the command line
opens a study at the start. Without a model, the study holds the state of the views. A model can
add its data to the study (see [A SQLite model](sqlite-model.md)).

On Qt and Textual, Save and Open don't freeze the window while they write or read the file. After
0.3 s, a dialog with Cancel shows, and the user can't use or close the app until the work ends:

- **Cancel** leaves the file of a Save as it was, or keeps the study shown. The work stops within a
  moment, also in the middle of a large file. Only the app's own code has to end first, and one step
  of an Open, which reads the state of the views at once.
- **A table of a million rows kept in the views** still freezes the window for a second or two as
  its study opens. Keep such data in a [SQLite model](sqlite-model.md).
- **What changes during a Save,** such as by a job that ends, isn't in the file, and counts as an
  unsaved change.
- **The app's code runs on the main thread,** as before: `Model.save_data`, `Model.open_data`,
  [`migrate_state`](#versions-of-the-state), the migrations of a database and the callbacks.
  ComposeUI copies and reads the database of a [SQLite model](sqlite-model.md) apart. A model with
  other data can [do the same](#write-and-read-your-own-data-without-freezing-the-window). In an app
  whose model has no data of its own, an overridden `save_state` or `load_state` is called as
  before, on the main thread, without the dialog.

On the web, the page shows such a dialog too, once Save or Open has taken 0.3 s:

- **During an Open,** the bar follows the upload, and Cancel stops it. Once the server has the file,
  nothing stops the Open.
- **During a Save,** the user can close the dialog. The Save goes on.
- **A change from another tab** that waited while the study opened is refused, as it is about the
  study before. A notification says so.

`MainView.save_state(path)` writes the state of the whole view tree as JSON, with `cattrs`,
and `MainView.load_state(path)` reads it back. They skip the `Signal` and `Renderer` fields.
A load changes the views in place, so the renderers and the signal connections stay.

The `CONVERTER` of the views writes a `datetime.date` or a `datetime.datetime` as ISO 8601
text. A datetime keeps its UTC offset and its microseconds. A field of these types needs no
hook of its own.

A study also holds these values, which JSON has no form for:

- **A number or a truth value of NumPy,** such as the `int64` that `argmax` gives. It is written as
  Python's.
- **A `set`.** It is written as a list.
- **An array of NumPy** that holds integers, floats, truth values or texts. It is written as lists.
  The app reads its text at Save only, about 0.4 s for a million numbers. Leave out of the study a
  large array that the app can compute again.

Each one opens as the type of its field, such as `np.int64`, `set[str]` or `NDArray[np.float32]`. A
field typed `Any` gets a number of Python or a list. A field typed `np.ndarray` gets the type of
number that NumPy gives to the list, such as `float64`.

A study can't hold the other values that JSON can't, such as a dataframe or an array of dates. As it
starts, the app logs a warning for each field whose type names such a value, and for a value of this
kind that a field holds already. Give the field another type, or
[leave it out of the study](#what-a-session-keeps) with `metadata={cui.OMIT: True}`, or with
[`cui.field(MyView, omit=True)`](building-views.md#child-views) for a child view.

A field can also hold a value that a file can hold, but that Open then refuses: a grid
`[[10, 20], [30, 40]]` in a field typed `list[float]`, for example. Such a study isn't saved either,
as the user could never open it again. Python doesn't check the type when your code sets the field,
but mypy finds most of these mistakes. An app that overrides `load_state`, `load_state_data` or
`state_data_from_file` can read values that the field's type refuses, so ComposeUI doesn't check
the studies of such an app.

While a field holds one of these values, `save_state` raises a `TypeError` that names the field, and
the file stays as it was. From Save, the user gets a short notification that the study can't be
saved, and the app's log names the field: `form.diameters can't be saved: …`.

Save and the autosave read the values again in a thread, so that a large table doesn't freeze the
window. A converter of your own for a field's type (`cui.CONVERTER.register_structure_hook`) then
runs in this thread too: it must not read or change a view.

When Open refuses a study, for example after the type of a field changed, the user reads that it
doesn't match the application. The app's log names the field: `form.diameters can't be opened: …`.

## Write and read your own data without freezing the window

A `Model` with data of its own names its file in `data_name`, and writes and reads it in
`save_data` and `open_data`. Both run on the main thread: with large data, the window freezes. To
avoid it, define `data_writer` and `data_reader` instead. Each one has two steps:

```python
from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
from typing_extensions import override

import composeui as cui

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


class SamplesModel(cui.Model):
    data_name = "samples.npy"

    def __init__(self) -> None:
        self.samples = np.zeros(0)

    @override
    def data_writer(self) -> Callable[[Path], None]:
        samples = self.samples.copy()  # on the main thread

        def write(path: Path) -> None:
            np.save(path, samples)  # in another thread

        return write

    @override
    def data_reader(self, path: Path) -> Callable[[], None]:
        try:
            samples = np.load(path)  # in another thread
        except ValueError as error:
            msg = "its samples can't be read"
            raise cui.InvalidStateError(msg) from error

        def replace() -> None:
            self.samples = samples  # on the main thread

        return replace
```

- **`data_writer` copies the data,** as the app can change it during the write. The copy takes as
  much memory as the data until the file is written. Data that the app replaces, and never changes
  in place, needs no copy. The [autosave](#autosave) uses `data_writer` too.
- **`data_reader` changes nothing in the model.** The user can still cancel. Check the file there:
  what `data_reader` returns must not fail. The file is gone once it has run: read the file whole.
- **A subclass or a mixin that overrides `save_data` or `open_data`** has this method called
  instead, on the main thread. Override `data_writer` or `data_reader` too to keep it out of the
  main thread.
- **A [SQLite model](sqlite-model.md) can't define them,** as ComposeUI already copies and reads its
  database this way. To add other data to its file, override `save_data` and `open_data`.
- **The steps in the thread touch no view,** as in a [job](tasks.md).
- **On the web,** a request runs the two steps, one after the other.

## What a study leaves out

A study doesn't hold all that the views show.

The text that the user reads rather than enters (labels, titles, headers, button and menu
text) is tagged `UI_TEXT`, and is not saved. This text comes from the app's code, in its
language, not from a study. Open keeps this text as it is. New sets it back to the text of
the view that `build_initial_view` gives. Tag a text field of your own views the same way:
`attrs.field(default="", metadata={UI_TEXT: True})`.

A study holds what the user enters and what the app computes from it: the values of the
fields, the rows and records of a table with its sort and its filters, and the series of a
chart. Save does not write the rest, and Open and New keep it, except where this list says
otherwise:

- **Navigation:** the [page](../widgets/organizing-the-window.md#pages) and the
  [tab](../widgets/tabs-and-panes.md#tabs) shown, and an open
  [dialog](../widgets/dialogs.md). One dialog is an exception: a study saves the
  choices that the user made in a
  [`ColorScaleDialog`](../widgets/color-scales.md#let-the-user-choose-the-colors), not whether it is
  open.
- **Layout:** the sizes of [resizable panes](../widgets/tabs-and-panes.md#resizable-panes),
  whether the [sidebar](../widgets/organizing-the-window.md#sidebar) is retracted, and whether an
  [expander](../widgets/basic-widgets.md#expander) is open.
- **The app's setup:** class variables, and what the app's code gives the views:
  - the `timeout` of the status bar's messages, and the `max_height`, `qt`, `textual` and `web`
    of a [dialog](../widgets/dialogs.md#dialog-width);
  - the `icon`, `shortcut`, `is_checkable` and `data` of an
    [action](../widgets/menus-and-toolbars.md#toolbars). A study saves whether it is checked;
  - the `variant` of a [button](../widgets/basic-widgets.md#buttons), and whether a
    [dialog's button](../widgets/dialogs.md#buttons-and-checks-of-a-dialog) closes the
    dialog or checks it first;
  - the `is_filled` of a [slider](../widgets/text-number-and-date-fields.md#slider), the `decimals`
    of a decimal number field (`FloatInputView`), the `extensions` and `has_reload` of a
    [file path input](../widgets/file-and-folder-paths.md#file-path-input), the `route` and `query`
    of a [link](../widgets/organizing-the-window.md#links-between-pages), and the `delta_format` and
    `better` of a [metric](../widgets/showing-results.md#metric);
  - the `cell_widgets` and `cell_styles` of a [table](../widgets/tables.md#a-table-of-records). A
    study saves a table's `selection_mode`, and for a `TableView` its `sortable_columns` and
    `filterable_columns`: Open leaves out the selection, the sort and the filters that no longer fit
    them (see [Versions of the state](#versions-of-the-state)). A table of records takes these
    columns from its `columns`, not from the study.

  The `header_groups` and `row_headers` of a table are `UI_TEXT`: New sets them back.
- **What the app shows now:** the main view's [`app_status`](main-view.md#the-apps-status), the
  `value` and `maximum` of a [progress bar](../widgets/basic-widgets.md#progress-bar), the `badge`
  of a
  [tab](../widgets/tabs-and-panes.md#tabs) or of a
  [page](../widgets/organizing-the-window.md#pages), and a `NotificationBar` that the app adds to a
  view of its own. They are `UI_TEXT`: Open keeps them, and New sets them back, except a page's
  badge, which New keeps. For the main view's notification, see
  [Notifications](main-view.md#notifications).
- **What a task sets:** whether the views of
  [`Task.disables` and `Task.cancel_with`](tasks.md#disable-views-while-a-task-runs) are
  enabled. A [`DownloadView`](../widgets/download.md) with `in_job` or `enabled_if` is such a
  view. New and Open end the run, and the task sets them again. A study saves the `is_enabled` of
  the other views. Whether the views of [`Task.show_state`](tasks.md#show-a-tasks-state) are
  visible is saved, but a change of it is no unsaved change.
- **The `icon` of a [tree node](../widgets/basic-widgets.md#tree):** a study holds the nodes, but
  not their icons. Open replaces the nodes, so they show no icon. Set the icons again in a callback
  of `loaded`. New sets the nodes back, with their icons.
- **A password:** the `text` of a
  [password field](../widgets/text-number-and-date-fields.md#password). New and Open set it back to
  the text that a new study has. A session leaves it out too.
- **What the app gives again:** the source and the rows of a
  [large table](../widgets/large-tables.md), and the views of a
  [list of views](../widgets/tabs-and-panes.md#a-list-of-views), which belong to the model.
- **The language** shown, which the main view or `--language` sets.
- **The message of the [status bar](main-view.md#the-status-bar),** a passing message: New and Open
  clear it.
- **The [zones](main-view.md#status-bar-zones) of the status bar,** which show what the app does
  now: New and Open leave them as they are.

## What a session keeps

A session keeps some of what a study leaves out, as it's saved and opened again: on a
[reload](running-the-app.md#reloading-the-app-on-a-change), and on the web while it's idle
(`session_idle`, see
[Keep sessions on disk](../deploying/serving-the-app.md#keep-sessions-on-disk)):

- **Where the user is:** the tab shown, the sizes of the panes, whether the sidebar is retracted
  and an expander open, the text typed in the search of a check list or a multi-combobox, a
  chart's `region` and `drag_mode`, and the files of an [upload view](../widgets/file-upload.md).
  These fields are tagged `SESSION`, with `OMIT`. The session sets them after `loaded`: the
  user's place wins over what a callback of `loaded` sets.
- **What the app shows now:** the progress bars, the badges of tabs and pages, and the
  [app's status](main-view.md#the-apps-status). These fields are tagged `SESSION`, with `UI_TEXT`.
  The session sets them before `loaded`: a callback of `loaded` that shows them again from the
  data, which may have changed meanwhile, wins.
- **The text of a [console](../widgets/text-editor-and-console.md#console),** with its colors.

It keeps no notification, which would come back without the timer that removes it, and none of the
app's setup, which the app's code gives again: a change of the code shows at the next reload. It
keeps nothing in the views of a
[list of views](../widgets/tabs-and-panes.md#a-list-of-views). Tag a field of your own views
for where the user is rather than their data:
`attrs.field(default=0, metadata={OMIT: True, SESSION: True})`. For what the app shows now, such as
a count of its own: `attrs.field(default=0, metadata={UI_TEXT: True, SESSION: True})`.

## React to New, Open and a restore

Two signals of the main view say that the state is in place: `loaded` and `session_restored`.

The main view emits `loaded` once the views and the model's data are in place: once as the
app starts, after its setup, with the study that `-f FILE` opens or with a new one, then
after each New and Open. On the web, each session emits it as it starts. Connect `loaded` to
give again what a study does not hold, from the fields that it does hold, such as a filter:

```python
from attrs import frozen

import composeui as cui


@frozen
class Reading:
    sensor: str
    value: int


class ReadingsModel(cui.Model):
    def __init__(self) -> None:
        self.readings = [Reading("A", 3), Reading("B", 8)]


@cui.define_view
class ReadingsMainView(cui.MainView):
    extension = ".readings"

    threshold: cui.SliderView = cui.child(cui.SliderView, maximum=10)
    above: cui.SourceTableView = cui.child(cui.SourceTableView)  # the readings above the threshold

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.loaded.connect(self._show_above)

    def _show_above(self, *, model: ReadingsModel) -> None:
        records = [r for r in model.readings if r.value > self.threshold.value]
        self.above.source = cui.ListSource(Reading, {"sensor": "Sensor"}, records)


if __name__ == "__main__":
    cui.run(ReadingsMainView, build_model=ReadingsModel)
```

A load sets the fields without emitting their signals, such as the slider's `value_changed`,
so a callback connected only to those does not run. On New and Open, a model reacts in
`Model.loaded`, which runs first, so a callback of `loaded` reads the data of the study.
The app's own command-line options apply after `loaded` (see
[Command-line options of your own](main-view.md#command-line-options-of-your-own)).

A callback of `loaded`, or the model's `loaded`, that raises leaves the study open, after New, Open,
and a restore of the [unsaved work](#autosave). Its error goes where a callback's error goes, such
as `sys.excepthook` on Qt. Open never shows it as a file that can't open: an error of a study that
doesn't fit (`InvalidStateError`) or of a file (`OSError`) from the callback comes as the cause of a
`RuntimeError`. A [reload](running-the-app.md#reloading-the-app-on-a-change) and a web session that
wakes log the error and go on, also one of `session_restored`.

When a session opens again where the user left it, the session first sets what the app showed,
such as the progress bars and the badges. Then the main view emits `loaded`. Then the session
sets where the user is, and the main view emits `session_restored`. This happens on a
[reload](running-the-app.md#reloading-the-app-on-a-change), and when a web session comes back
from disk: after `session_idle`, or after a restart with `session_folder`.
`state_filepath` is set again before `session_restored` too. Connect `session_restored` to give
again what depends on where the user was, such as a file that the user had opened, kept in a
`SESSION` field. The main view never emits it after New or Open, nor when the saved session no
longer fits the app and is dropped.

## React to a save

The main view emits `saved` once the user saved the study, with Save or Save As. Connect it for
what the app does after a save, such as a line in a log:

```python
import composeui as cui


@cui.define_view
class NotesMainView(cui.MainView):
    extension = ".notes"

    note: cui.FormInputView = cui.child(cui.FormInputView, label="Note")

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.saved.connect(self._log_save)

    def _log_save(self) -> None:
        print(f"Saved the note: {self.note.text}")


if __name__ == "__main__":
    cui.run(NotesMainView)
```

- **`saved` or `triggered`.** `triggered` of the `file_menu.save` and `file_menu.save_as` actions
  says what the user chose, not that the study is saved. The user can cancel the file dialog. The
  disk can be full. On the web, a job can hold the database. The main view emits `saved` only when
  the study is saved.
- **On the web,** the study is saved once its file is ready to download. The server can't know
  whether the browser kept the file. A study larger than Open takes is downloaded, but not saved
  (see [How the web differs from a window](web-backend.md#how-the-web-differs-from-a-window)).
- **What saves without the signal.** The [autosave](#autosave), a
  [reload](running-the-app.md#reloading-the-app-on-a-change), a web session that the server saves to
  disk, and a call of `save_study` or `MainView.save_state` by the app's code don't emit `saved`.
- **What a callback changes.** The study's file is already made. A change of the study in a callback
  of `saved` is not in the file, so the study has unsaved changes again.
- **A callback that raises.** The study is saved all the same. On the web, ComposeUI logs the error
  and sends the file. On Qt, the error goes to `sys.excepthook`. On Textual, it ends the app, as an
  error of a callback of the action does.

## A main view with arguments

A main view can take its configuration from the code that starts the app.

If your main view's constructor needs arguments, pass `run` a function that supplies them.
ComposeUI calls that function at startup on Qt and Textual, and for each new session on the web.

For New, Open, and session restore, also override `MainView.build_initial_view`. Use the
current instance's configuration to return a separate view of the same class with its
starting values. ComposeUI uses this view to check saved state without changing the running
view, to start a new study, and to compare starting values across a reload. Do not reuse
child views from the running app. In the example, `OMIT` keeps `owner` out of the saved state.

```python
from __future__ import annotations

from attrs import field

import composeui as cui


@cui.define_view
class OwnedMainView(cui.MainView):
    owner: str = field(metadata={cui.OMIT: True})
    number: cui.FormIntInputView = cui.child(cui.FormIntInputView)

    def build_initial_view(self) -> OwnedMainView:
        return OwnedMainView(owner=self.owner)


if __name__ == "__main__":
    cui.run(lambda: OwnedMainView(owner="Ann"))
```

## Unsaved changes

New, Open and Exit ask before they lose the changes of the study: "The study has unsaved
changes. Discard them?", with Discard and Cancel. Cancel leaves the study as it is. The changes
are those since the study was last saved, opened, or started. An app without a File menu
(`has_file_menu = False`) never asks about changes, as the user can't save.

A change is what Save would write differently: a field of the study, or the model's data. A
field changed back to its saved value is no change. UI text, a dialog, a notification, and the tab
shown are not changes (see the list above). The status bar's message and zones are not changes
either. A choice in a `ColorScaleDialog` is one, as a study saves it. While a field holds a value
that a study can't hold, such as a dataframe, the study counts as changed.

A model tells its changes with `Model.data_version`. `DatabaseModel` counts its committed writes,
but not those of the jobs that the study's start started (see below). It does not compare the
data: a write that puts a value back is a change too. A model of your own with data changes
`data_version` as its data changes.

What the app does on its own as the study starts is not a change: its setup, the callbacks of
`loaded` and `session_restored`, its command-line options, and the jobs they start, such as a
download of the data a chart shows. The next start gives the same again. A session restored
with changes not saved still has them. A job's result is the user's change when the user started
the job, such as with a button, or when the user changed the study before the result arrived.
A callback of such a job must set the fields of the views, on the main thread. ComposeUI doesn't
see an object changed in place, such as a record: the study can then have unsaved changes.

- **`has_unsaved_changes()`** tells whether the study has changes.
- **`ask_discard_changes(proceed)`** calls `proceed()` at once when nothing is lost, else once the
  user agrees. Call it before an action of your own replaces the study. It asks about unsaved
  changes, and about a run of a task built with `asks_before_close` (see
  [Ask before a calculation is stopped](tasks.md#ask-before-a-calculation-is-stopped)).

```python
from pathlib import Path

import composeui as cui

EXAMPLE = Path("example.pipe")


@cui.define_view
class ExamplesMenu(cui.Menu):
    open_example: cui.ActionView = cui.child(cui.ActionView, text="Open the example")


@cui.define_view
class PipeMainView(cui.MainView):
    extension = ".pipe"

    examples: ExamplesMenu = cui.child(ExamplesMenu, title="Examples")

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.examples.open_example.triggered.connect(self._open_example)

    def _open_example(self) -> None:
        # Cancel opens nothing
        self.ask_discard_changes(lambda: cui.open_study(self, None, EXAMPLE))
```

Each backend asks in its own way:

- **Qt** asks also when the user closes the window. A
  [reload](running-the-app.md#reloading-the-app-on-a-change) restarts without a question, and
  keeps the changes unsaved.
- **Textual** asks on Ctrl+Q, as on Exit.
- **The web** asks on New and Open. The browser sends the file to open first: a file of
  another type, or a file that is too large, is refused before the question. A closed tab does
  not close the session, so nothing asks. An idle session that the server saves keeps its
  changes unsaved.

## Autosave

On Qt and Textual, a main view with `autosave = True` saves the unsaved work to a folder of
the app's own. When the app ends without a clean close, such as a crash, the next start
offers to restore that work. The app's code calls nothing:

```python
import composeui as cui


@cui.define_view
class PipeMainView(cui.MainView):
    extension = ".pipe"
    autosave = True
```

- **When it saves.** Every `autosave_interval` seconds, 60 by default, while the study has
  [unsaved changes](#unsaved-changes) that the last autosave does not hold. An idle app writes
  nothing. The log says "Autosaved the unsaved work in" and the folder at each autosave. A
  thread writes the views' state, and copies the data of a `DatabaseModel`, so the window does
  not wait. The first autosave copies the data. A later one copies the data of a
  `DatabaseModel` only after a committed write, also a write of a job that the study's start
  started, which `data_version` does not count. The data of a model of your own is copied by
  its `save_data`, on the main thread, or by its `data_writer`: at each autosave, unless the model
  changes its `data_version`. While a field holds a value that a study can't hold, or that Open
  would refuse, the autosave writes nothing, and a notification says once that the study can't be
  saved.
- **What it is not.** An autosave is not the user's save: the study keeps its unsaved
  changes, and its file name. Save, New, and Open delete the autosave, and a clean close
  deletes the folder. A clean close is Exit, or the window closed, after the user saved or
  discarded the changes.
- **When it opens.** At the next start after an unclean end, unless `-f FILE` names a
  study, the app starts with a new study and asks: "The app closed without saving. Restore the
  unsaved work of", the time, with Restore and Discard.
  - **Restore** opens the work. The study has unsaved changes, so New, Open, and Exit ask.
    Save writes into the study file that was open, if any. It asks first when that file
    changed since it was opened, or when values were left out of it (see
    [Versions of the state](#versions-of-the-state)).
  - **Discard** deletes the work.
  - **Closing the question,** such as with Escape, keeps the work for the next start.

  Work that no longer opens, such as one of a newer version of the app, is moved aside in its
  folder, and a notification says why.
- **Where it is.** In a folder of the app's own, in a `composeui` folder of the user's data
  directory: `~/.local/share/composeui` on Linux (`$XDG_DATA_HOME`),
  `~/Library/Application Support/composeui` on macOS, and `%LOCALAPPDATA%\composeui` on
  Windows. The environment variable `COMPOSEUI_AUTOSAVE_DIR` names another directory. Each
  running app has a folder of its own in it, so two windows of the same app do not write over
  each other.
- **The app's folder** is named after the main view's module and class. For an app that runs
  as a script (`python app.py`, `composeui run app.py`), it is named after the class and the
  path of the script's file: a script moved after a crash does not find its work. Set
  `app_id = "pipes"` on the main view to give the folder a fixed name. A script without a
  file, such as `python -c`, does not autosave unless it sets `app_id`.

Autosave is off by default: a form that must start empty must not open old values. The web
does not autosave, and neither does an app under `--reload`, which saves the study itself
between two runs of the code. `composeui run app.py` reloads by default: run
`composeui run --no-reload app.py`, or `python app.py`, to autosave.

## Versions of the state

A study file holds the state of the views, and two versions: the version of ComposeUI's
file format, and the app's `state_version`, 1 by default.

A file opens in any version of the app while the views can read its fields. When it has a
field that the views do not have, the views skip that field. When it does not have a field of
the views, that field takes its value in a new study, as New gives it, not the value of the
study open before. So most changes need no new version:

- **No new version** for a new field, or a field that you remove. Older and newer versions
  of the app open each other's files.
- **A new version** for a renamed or moved field, or a field whose value changes its form.
  Without it, an older file loses the field's value with no message, or Open refuses the
  file.

Open leaves out a saved value that the views no longer take, rather than refuse the study:

- **A choice** that a view no longer offers.
- **A sort or a filter** on a column that a table no longer sorts or filters, and a filter whose
  text no longer fits its column.
- **The selected rows** that a table no longer has, and those after the first in a table that
  selects one row. A table's selection counts as one value.
- **A slider's value** out of its limits. The slider then has the nearest limit.

Open logs each value that it leaves out. After `loaded`, it shows a warning in the
[notification bar](main-view.md#notifications) with their count, such as "Opened study.pipe, but 1
value no longer fits this version of the app and was left out. Save under another name to keep the
original file." On the web, where Save downloads the study, the warning ends after "left out". The
warning stays until the user closes it, or until the next New or Open.

On Qt and Textual, Save then asks before it replaces the file, which would lose these values.
After New, Open, or a Save into that file, Save no longer asks, and a Save into that file clears
the warning. A reload and a restore of the unsaved work keep the question.

A reload, a web session that wakes, and a restore of the
[unsaved work](#autosave) leave values out in the same way. Their warning names the
study's file. A study without a file tells of them in the log only.

Raise `state_version` only for a change of the second kind. A raised version has two
effects:

- **Older versions of the app refuse the new files,** and a notification says why. An older
  version cannot read the changed field. It would show the study without that value, and a
  Save would then lose the value for good. Open also refuses a file of a newer ComposeUI
  file format.
- **The new version upgrades the older files** in `MainView.migrate_state`, which you
  override. It gets the state of an older file, as a `dict`, and the version that saved it.
  It returns the state as the views save it now:

```python
from typing import Any

import composeui as cui


@cui.define_view
class PipeMainView(cui.MainView):
    extension = ".pipe"
    state_version = 2  # version 1 named this field `name`

    label: cui.InputView = cui.child(cui.InputView)

    def migrate_state(self, data: Any, version: int) -> Any:
        if version < 2:
            data["label"] = data.pop("name")
        return data
```

When the upgrade fails, for example on a key that the file does not have, Open refuses the
file. A file saved before ComposeUI wrote the versions opens as version 1.
