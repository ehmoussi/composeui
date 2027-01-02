# Dialogs

A `DialogView` is a modal message, or a confirmation with an accept button and a reject
button (`kind=DialogKind.CONFIRM`). It starts closed, and `open()` shows it. A
[form dialog](#form-dialogs) or a [content dialog](#content-dialogs) holds a form or another view,
with [buttons and checks](#buttons-and-checks-of-a-dialog) of its own. A
[blank dialog](#blank-dialog) has only the buttons that the app gives it.

| Web | Qt | Textual |
| --- | --- | --- |
| ![The browser highlights the destructive Clear action](../images/guide/dialog-web.png) | ![A confirmation asks to clear the form](../images/guide/dialog-qt.png) | ![A terminal modal asks to clear the form](../images/guide/dialog-textual.png) |

Nothing waits for the answer, because a web request cannot wait. Connect to `accepted` and
`rejected` instead. They emit once the dialog is closed.

```python
import composeui as cui


@cui.define_view
class ClearDialog(cui.DialogView):
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.kind = cui.DialogKind.CONFIRM
        self.title = "Clear the form"
        self.text = "Every field will be emptied."
        self.accept_text = "Clear"  # "OK" otherwise; the other button is `reject_text`
        self.is_destructive = True  # Enter rejects it


@cui.define_view
class AppMainView(cui.MainView):
    confirm_clear: ClearDialog = cui.child(ClearDialog)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.confirm_clear.accepted.connect(self.reset_state)
        # ... and something calls `self.confirm_clear.open()`, e.g. an action
```

Escape, or closing the window of the dialog, rejects a confirmation. It accepts a message,
which has only one answer.

When the answer must know what the dialog asked, call `ask(on_accept, on_reject=None)`
instead of `open()`, for example
`self.confirm_delete.ask(functools.partial(delete_folder, folder))`. The dialog opens. Once
the user answers, it calls `on_accept()` or `on_reject()`, before `accepted` or `rejected`
emits. It calls only one of them, and only once. A new `ask` before the answer replaces
both functions. `forget()` closes the dialog without calling either, for example when the
study closes. A [button of the dialog's own](#buttons-and-checks-of-a-dialog) that closes it
also calls neither.

A confirmation that loses something once accepted, such as deleting files, sets
`is_destructive`. The focus then goes to the reject button, so Enter rejects the dialog.
The accept button shows as dangerous: red on Qt, Textual and the web. A message and a form
dialog ignore `is_destructive`. The main view's own questions before they replace a file,
discard unsaved changes or stop a calculation are destructive.

A dialog is not study data: saving, opening, and New leave it alone. Only a
[`ColorScaleDialog`](color-scales.md#let-the-user-choose-the-colors) is an exception: a study saves
the colors that the user chose in it.

A dialog can be a field of any view: the main view, a page, a tab, a row, a column, a grid,
a splitter, an expander, a form, or a list's record. It opens over the window and takes no
room in its holder: no share of a row, no pane of a splitter, and no cell of a grid.

Qt shows a `QMessageBox`, Textual a modal screen, and the web a modal `<dialog>`, wherever
the view is in the tree. On macOS, a message box has no title: Qt shows the `title` as its
bold text, and the `text` under it. In
[`src/examples/earthquakes/application.py`](../../src/examples/earthquakes/application.py), Delete
in the menu of a sequence asks for a confirmation first.

## Form dialogs

A form dialog holds a form with OK and Cancel, for example to edit a record from its
Edit button. Its `text` shows above the form. A `FormDialogView` holds an empty `FormView`
by default. For a form of your own, subclass `TypedFormDialogView[PipeForm]`:

```python
import composeui as cui


@cui.define_view
class PipeForm(cui.FormView):
    name: cui.FormInputView = cui.child(cui.FormInputView, label="Name")


@cui.define_view
class EditPipeDialog(cui.TypedFormDialogView[PipeForm]):
    form: PipeForm = cui.child(PipeForm)


dialog = EditPipeDialog()
dialog.form.name.text = "Main pipe"
```

| Web | Qt | Textual |
| --- | --- | --- |
| ![The Name field contains Main pipe](../images/guide/form-dialog-web.png) | ![The Name field contains Main pipe, on Qt](../images/guide/form-dialog-qt.png) | ![The Name field contains Main pipe, in a terminal](../images/guide/form-dialog-textual.png) |

- **The form's type.** A `TypedFormDialogView` needs `form=...`, unless its subclass gives
  a default, as above. A type checker then refuses a form of another type, in the
  constructor or in an assignment. A subclass of `FormDialogView` with its own `form`
  works too, but a type checker reads its `form` as a `FormView`.
- **The same dialog.** Both classes have the same renderers and the same behavior.
- **OK follows the checks.** The user cannot press OK while a check of the form fails, or while a
  field [refuses its value](../user-guide/forms.md#values-that-a-field-refuses). `is_accept_enabled`
  follows the checks as they run.
- **OK runs every check.** Accepting runs every check first, even a check that the user
  has not triggered yet. The dialog stays open while a check fails. `FormView.check` runs
  all the checks, and `is_valid` tells whether they pass.
- **Every row counts.** The form checks the rows inside its other views too, such as
  [tabs](tabs-and-panes.md#tabs), a column, or an expander. When OK refuses and no failing field
  shows, the dialog shows the tab of the first failing field, or expands its section. A hidden view
  stays hidden.
- **The answer** comes through `accepted` or `rejected`.
- **The form can hold other views.** A table or a button in the form shows in the dialog.
  A click on such a button leaves the dialog open, for example to show the files of
  another folder in the table.
- **The form keeps its values.** The app reads them once the user accepts, or fills them
  before `open()`.
- **Opening checks the errors again.** A value set by code runs no check. So `open()` runs
  again each check that shows an error, and the error goes if the new value is good. The
  other checks do not run: an empty form opens without errors. To check every value at the
  opening, call `form.check()` before `open()`.

In [`src/examples/pipecatalogue.py`](../../src/examples/pipecatalogue.py), the Edit button of
each pipe changes the pipe in a form dialog.

## Content dialogs

A content dialog holds any view with OK and Cancel, for example a table to pick a file
from. Use it when the dialog shows something other than a form. Subclass
`ContentDialogView[YourView]`, and give it its `content`. `OkCancelDialogView` is the base of
`ContentDialogView` and `TypedFormDialogView`:

```python
import composeui as cui


@cui.define_view
class FolderView(cui.VerticalView):
    up: cui.ButtonView = cui.child(cui.ButtonView, text="Parent folder")
    entries: cui.TableView = cui.child(cui.TableView, headers=["Name"])


@cui.define_view
class OpenStudyDialog(cui.ContentDialogView[FolderView]):
    content: FolderView = cui.child(FolderView)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.title = "Open a study"
        self.is_accept_enabled = False  # until the user selects a row
        self.content.entries.selection_changed.connect(self._follow_selection)

    def _follow_selection(self, rows: list[int]) -> None:
        self.is_accept_enabled = len(rows) == 1

    def accept(self) -> None:
        # `selects_a_folder` and `show_selected_folder` are the app's own methods
        if self.is_accept_enabled and self.selects_a_folder():
            self.show_selected_folder()  # the dialog stays open
            return
        super().accept()  # closes the dialog, then `accepted` emits
```

| Web | Qt | Textual |
| --- | --- | --- |
| ![Open a study shows Parent folder and a list of entries](../images/guide/content-dialog-web.png) | ![The dialog shows Parent folder and a list of entries, on Qt](../images/guide/content-dialog-qt.png) | ![Open a study shows Parent folder and a list of entries, in a terminal](../images/guide/content-dialog-textual.png) |

- **The content.** Any view: a `VerticalView` of a table and buttons, tabs, or a chart.
  The dialog's `text` shows above it. A `ContentDialogView` needs `content=...`, unless its
  subclass gives a default, as above. A type checker then reads `content` as a `FolderView`.
- **OK follows the app.** The app sets `is_accept_enabled`. While it is `False`, the user
  cannot press OK, and `accept()` does nothing.
- **The buttons of the content** act without closing the dialog, for example to show the
  parent folder in the table.
- **OK can keep the dialog open.** A subclass overrides `accept()`, and calls
  `super().accept()` only to close the dialog. Above, OK on a folder shows that folder.
- **The answer** comes through `accepted` or `rejected`. Escape, Cancel, or closing the
  window of the dialog rejects it.
- **A view to read only.** When the user has nothing to answer, for example a read-only text
  editor, set `kind=DialogKind.MESSAGE`. The dialog then shows OK alone, and Escape or
  closing its window accepts it. Give OK a name such as `accept_text="Close"`. While OK is
  disabled, Escape leaves the dialog open. A form dialog is always a confirmation: it
  refuses `DialogKind.MESSAGE`.
- **The content is not study data.** As for any dialog but a
  [`ColorScaleDialog`](color-scales.md#let-the-user-choose-the-colors), saving, opening, and New
  leave it alone, the rows of a table too.

Each backend shows a content dialog as it shows a form dialog: Qt a `QDialog`, Textual a
modal screen, and the web a modal `<dialog>`, with the view above the OK and Cancel buttons.

## Blank dialog

A `BlankDialogView` holds any view, with only the buttons that the app declares, or none. Use it
when OK and Cancel do not fit, such as for a plan that the user can print or close. Its buttons are
its `DialogButtonView` fields:

```python
import composeui as cui


@cui.define_view
class PlanDialog(cui.BlankDialogView[cui.LabelView]):
    content: cui.LabelView = cui.child(cui.LabelView, text="Ground floor: 12 rooms")
    print_plan: cui.DialogButtonView = cui.child(cui.DialogButtonView, text="Print")
    close: cui.DialogButtonView = cui.child(cui.DialogButtonView, text="Close", closes=True)


@cui.define_view
class PlanMainView(cui.MainView):
    show: cui.ButtonView = cui.child(cui.ButtonView, text="Show the plan")
    plan: PlanDialog = cui.child(PlanDialog, title="Floor plan")

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.show.clicked.connect(self.plan.open)
        self.plan.print_plan.clicked.connect(self.send_to_printer)

    def send_to_printer(self) -> None:
        self.plan.show_message("Sent to the printer")
```

| Web | Qt | Textual |
| --- | --- | --- |
| ![The browser shows the text above Print and Close](../images/widgets/BlankDialogView-web.png) | ![A dialog shows a text above Print and Close](../images/widgets/BlankDialogView-qt.png) | ![A terminal modal shows the text above Print and Close](../images/widgets/BlankDialogView-textual.png) |

- **The buttons.** A click emits the button's `clicked`. The dialog stays open, unless the button
  has `closes=True`. The checks of the dialog work as in
  [Buttons and checks of a dialog](#buttons-and-checks-of-a-dialog).
- **Escape,** or closing the window of the dialog, closes it and emits `rejected`. With
  `can_dismiss=False`, it does nothing. Then give the dialog a button that closes it, or close it
  from the app.
- **The app closes it** with `forget()`, such as when its work is over, or with an answer:
  `accept()` or `reject()`.

Each backend shows a blank dialog as it shows a content dialog, without OK and Cancel. A dialog
without a button has no row of buttons.

A [progress dialog](#progress-dialog) is a blank dialog with a bar and Cancel.

## Progress dialog

A `ProgressDialogView` shows how far a long task has gone, such as an import that the user must
wait for. The app can't be used while it is open. `task.show_progress(dialog)` links it to a
[task](../user-guide/tasks.md):

```python
import composeui as cui


def read_measures(job: cui.Job[int, int]) -> int:
    for percent in range(100):
        job.raise_if_canceled()
        job.report_progress(percent)  # Read a part of the file here.
    return 12


@cui.define_view
class ImportMainView(cui.MainView):
    start: cui.ButtonView = cui.child(cui.ButtonView, text="Import")
    progress: cui.ProgressDialogView = cui.child(
        cui.ProgressDialogView, title="Import", text="Reading measures.csv"
    )

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.importing = self.jobs.task(read_measures)
        self.importing.show_progress(self.progress)
        self.start.clicked.connect(self.importing.start)
```

| Web | Qt | Textual |
| --- | --- | --- |
| ![The browser shows the bar and Cancel over the page](../images/widgets/ProgressDialogView-web.png) | ![A dialog shows a bar at 40 percent and Cancel](../images/widgets/ProgressDialogView-qt.png) | ![A terminal modal shows the bar and Cancel](../images/widgets/ProgressDialogView-textual.png) |

- **A short run shows nothing.** The dialog opens once the run has taken `delay` seconds, 0.3 by
  default. The user can still use the app until then.
- **The bar.** It shows only that the run goes on, until the run reports an `int` with
  `job.report_progress`: the steps done, out of `maximum`, 100 by default. After a value of another
  type, such as a text, it shows again only that the run goes on.
- **Cancel asks the run to stop,** as `task.cancel()` does, and so does Escape. The dialog stays
  open, with Cancel disabled, until the run is over. The work must check
  [whether it is canceled](../user-guide/threads.md): if it never does, the dialog stays open
  until the work ends.
- **Enter does not press Cancel** as the dialog opens: the user may be typing in a field at that
  moment. The Tab key moves to Cancel.
- **Several tasks can share a dialog.** It stays open until none of them runs, and Cancel asks each
  one to stop. The bar shows the last progress reported.
- **Without a task,** the app calls `open()`, sets the `value` and the `maximum` of
  `dialog.content`, a [`ProgressBarView`](basic-widgets.md#progress-bar), and calls `forget()` once
  the work is over. `rejected` emits when the user asks to stop.

Each backend shows it as a blank dialog that holds a
[`ProgressBarView`](basic-widgets.md#progress-bar). The
[widget gallery](../../src/examples/gallery.py) shows both dialogs.

For work during which the user can go on, show a
[`ProgressBarView`](basic-widgets.md#progress-bar) in the page instead.

## Dialog width

A form, content or blank dialog can need more room than it gets, such as for a table of many
columns or a chart. Each backend has its own setting for it:

```python
import composeui as cui

table = cui.TableView(
    headers=["Name", "Study", "Size", "Last used", "Computer"],
    rows=[["plate.med", "Heat sink", "120 MB", "2026-12-01", "laptop"]],
)
dialog = cui.ContentDialogView(
    title="Remove files",
    content=table,
    qt=cui.QtDialog(size=(900, 600)),
    textual=cui.TextualDialog(width=140),
    web=cui.WebDialog(width=cui.PageWidth.WIDE),
)
```

- **`qt`,** a `QtDialog`, gives the width and the height that the dialog opens at, in pixels. The
  user can then resize the dialog, which opens again at that size until the app closes. Without a
  `size`, the dialog opens at the size that its content asks for. To set only the width, give
  `None` for the height: `qt=cui.QtDialog(size=(900, None))`. The dialog is then as high as its
  content at this width, until the user resizes it.
- **`textual`,** a `TextualDialog`, gives the width of the dialog in columns, its border included.
  Its height follows its content. Without a `width`, the dialog takes 70% of the terminal, and at
  most 100 columns.
- **`web`,** a `WebDialog`, gives the most that the dialog can grow:
  - **`NARROW`,** the default, keeps the dialog at most 32rem wide.
  - **`WIDE`** lets it grow to 56rem.
  - **`FULL`** takes almost the whole width of the window.
  - **A number of pixels,** such as `cui.WebDialog(width=700)`, is the most width of the dialog.

Each setting changes nothing on the other backends. A size larger than the screen, the terminal or
the browser's window is cut to it. A table wider than its dialog scrolls sideways; on Qt, its
columns share the width and cut their long texts. A `DialogView`, a message or a question, has none
of these settings.

A subclass gives its default with the type:
`qt: cui.QtDialog = cui.QtDialog(size=(900, 600))` (see
[Change a default in a subclass](../user-guide/building-views.md#change-a-default-in-a-subclass)).
Only a [page or a main view](organizing-the-window.md#page-width) sets its `web` without the type,
and only a main view its [`qt`](../user-guide/main-view.md#the-windows-size).

## Dialog height

A form, content or blank dialog is as high as its text and its view, such as a form of five or of
forty fields. It stops at the edge of the screen or of the browser's window, and at 90% of the
terminal. Its text and its view then scroll. These parts stay shown:

- the title.
- the message of the checks. A long one scrolls too.
- the buttons, such as OK.

On Qt and Textual, a table of many rows takes the height left, and scrolls its rows itself. On the
web, the dialog scrolls the whole table: to keep its headers shown, give the table its own
[`max_height`](tables.md).

On Qt, an open dialog grows with its content, and gets lower again only at its next opening. Once
the user has resized it, it keeps the user's size.

To stop a dialog lower, give it a `max_height`, in pixels, on every backend. A terminal line is
about 16 pixels:

```python
import composeui as cui

table = cui.TableView(
    headers=["Name", "Size"],
    rows=[[f"plate-{number}.med", "120 MB"] for number in range(500)],
)
dialog = cui.ContentDialogView(title="Remove files", content=table, max_height=400)
```

A shorter content gives a lower dialog. With a very small `max_height`, the dialog keeps room for a
few lines of its content: it has at least 14 lines on Textual, and 14rem on the web. On Qt, the user
can still make the dialog higher, and a height in its [`QtDialog`](#dialog-width) comes first. A
[study](../user-guide/core-concepts.md#studies) does not save `max_height`.

## Buttons and checks of a dialog

A form or content dialog can have buttons of its own between Cancel and OK, for example
Apply, which saves the changes and leaves the dialog open. It can also check any view it
shows, not only a form. Declare each button as a `DialogButtonView` field of the dialog, and
add each check with `add_check`:

```python
from typing import Optional

import composeui as cui


@cui.define_view
class SettingsPanel(cui.VerticalView):
    folder: cui.InputView = cui.child(cui.InputView, text="results")


@cui.define_view
class SettingsDialog(cui.ContentDialogView[SettingsPanel]):
    content: SettingsPanel = cui.child(SettingsPanel)
    apply: cui.DialogButtonView = cui.child(cui.DialogButtonView, text="Apply")

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.accept_text = "Save"
        self.add_check(self._has_folder, self.content.folder.text_changed)

    def _has_folder(self) -> Optional[str]:
        return None if self.content.folder.text else "Choose an output folder."


dialog = SettingsDialog()
dialog.apply.clicked.connect(lambda: print("Applied"))  # the app's own work
dialog.accepted.connect(lambda: print("Saved"))
```

| Web | Qt | Textual |
| --- | --- | --- |
| ![The settings dialog shows the results folder and offers Apply and Save](../images/guide/dialog-buttons-web.png) | ![The settings dialog shows the results folder and offers Apply and Save, on Qt](../images/guide/dialog-buttons-qt.png) | ![The settings dialog shows the results folder and offers Apply and Save, in a terminal](../images/guide/dialog-buttons-textual.png) |

- **The buttons.** Each `DialogButtonView` field shows between Cancel and OK, in the order
  of the fields (`buttons`). A click emits its `clicked`, and the dialog stays open.
- **A button that closes.** With `closes=True`, `clicked` emits, then the dialog closes.
  Neither `accepted` nor `rejected` emits, for example for "Close without saving".
- **A button that checks.** By default (`checks=True`), a click runs every check first, as
  OK does. While a check fails, the button does nothing, and the user cannot press it
  (`is_blocked`). With `checks=False`, it acts whatever the checks say.
- **The checks.** A check returns the message to show, or `None` when it passes. It runs
  again whenever one of the signals given to `add_check` emits, and `validate` runs the
  checks now. A value set by code emits no signal, but OK and the checking buttons run the
  checks anyway. If a check failed, the next `open()` runs the checks again too.
- **The message stays in the dialog.** While a check fails, its message shows above the
  buttons (`log_view`), and the user cannot press OK. The message goes once the value is
  fixed: the dialog does not close and open again.
- **With a form.** In a form dialog, the dialog's checks come in addition to the form's. Use
  them for what the form cannot know, for example a name that another record already has.
  The form shows its own messages.

The model can still refuse what the checks let through, for example a value that only the
database checks. Do the work in the dialog's `refusing`, rather than in the view's, and
connect it to `accepting` for OK. With the `dialog` of the example above:

```python
# `save_settings` is the app's own work: it raises `RefusedError` (`composeui.core.model`) to
# refuse it
def save(dialog: SettingsDialog) -> None:
    with dialog.refusing("Can't save the settings: {error}."):
        save_settings(dialog.content.folder.text)


dialog.accepting.connect(lambda: save(dialog))
dialog.apply.clicked.connect(lambda: save(dialog))
```

- **`accepting`** emits when the user presses OK and every check passes, while the dialog
  is still open. Then the dialog closes, and `accepted` emits.
- **A refusal keeps the dialog open.** In `accepting`, or in the `clicked` of one of the
  dialog's buttons, a `RefusedError` in `refusing` shows its message above the buttons, as a
  failing check's. The dialog stays open, with the user's values. The next click, or the next
  opening, takes the message away.
- **Say a success in the dialog while it is open.** The status bar is out of sight behind
  the open dialog. After Apply, call `dialog.show_message("Saved")`: the message shows above
  the buttons as information, not as an error, and does not stop OK. It goes on the next
  click, the next run of a check, or the next opening. After OK, show "Saved" in the status
  bar from `accepted`, once the dialog is closed.

Qt shows the buttons in the dialog's `QDialogButtonBox`, Textual and the web in the row of
the dialog's buttons. In [`src/examples/pipecatalogue.py`](../../src/examples/pipecatalogue.py),
Apply in the Edit dialog saves the pipe, says so in the dialog, and leaves the dialog open.
The dialog also checks that no other pipe has the name, and shows why the database refuses a
pipe, for example a wall thicker than the radius.

## Replacing a file

The save path input's "…" button asks before the user picks a file that exists. A path
typed in the field never goes through the picker. When the user saves, write the file with
the main view's `write_file`, which asks first:

```python
import functools
from pathlib import Path

import composeui as cui


def write_report(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")


@cui.define_view
class ReportMainView(cui.MainView):
    report: cui.SavePathInputView = cui.child(cui.SavePathInputView, extensions={"Text": (".txt",)})
    save: cui.ButtonView = cui.child(cui.ButtonView, text="Save")

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.save.clicked.connect(self.save_report)

    def save_report(self) -> None:
        text = "..."  # what the user sees now, e.g. built from the views
        self.write_file(self.report, functools.partial(write_report, text=text))
```

| Web | Qt | Textual |
| --- | --- | --- |
| ![The confirmation highlights Replace and focuses Cancel](../images/guide/replace-file-web.png) | ![The confirmation highlights Replace and focuses Cancel, on Qt](../images/guide/replace-file-qt.png) | ![The confirmation highlights Replace and focuses Cancel, in a terminal](../images/guide/replace-file-textual.png) |

- **`write_file(field, write)`** calls `write(path)` at once when no file is at the field's
  path. Otherwise it asks "report.txt already exists. Replace it?", and calls `write` only on
  Replace. Cancel, or Escape, writes nothing: the file stays as it is. While the field is
  empty, nothing happens.
- **One question per file.** When the user already agreed in the field's picker to replace
  the file, `write_file` writes at once. The agreement is lost once the field holds another
  path, for example typed since. `is_replace_agreed` tells whether the user agreed.
- **The app writes the file.** `write_file` only decides when. The app chooses how, for
  example through a temporary file that then replaces the old one.
- **The data written is the data the user saw.** Give `write` the data as it is when the
  user saves, as `functools.partial` does above. The answer comes later, and the views may
  have changed by then.
- **The texts** are the field's: `browse_text` as the title, `replace_question_text`, and
  `replace_text`. A path rather than a field, `write_file(path, write)`, asks with the
  main view's texts, in its language.

Each backend shows the question as any confirmation: Qt a `QMessageBox`, Textual a modal
screen, and the web a modal `<dialog>`. In
[`src/examples/gallery.py`](../../src/examples/gallery.py), "Save" writes a file to the path of the
field beside it.
