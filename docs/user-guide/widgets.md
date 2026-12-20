# Widgets

This page covers the small views: a label, a button, the inputs that need more than the
[table of fields](building-views.md#forms-and-their-fields), and the views that show a result.
The larger views have sections of their own: [tables](tables.md#a-table-of-records),
[charts](charts.md), [maps](maps.md), [dialogs](organizing-the-window.md#dialogs), and the
views that organize the window, from [pages](organizing-the-window.md#pages) to the
[sidebar](organizing-the-window.md#sidebar). The [widget catalog](../widgets.md) lists every
view.

## Label

A `LabelView` shows read-only `text`, for example a caption or a result. Code sets the text.
The user cannot edit it. On every backend, each line break (`\n`) in the text starts a new line,
and a line too long for the page wraps to the next line. A word longer than a line, such as a
path, breaks where the line ends.

![The read-only label says No pipe yet](../images/guide/label-web.png)

```python
from composeui.core.view import LabelView, child

summary: LabelView = child(LabelView, text="No pipe yet")
```

Its `role` (`TextRole`) says what the text is, and each backend shows the role in its own way:

- **`BODY`,** the default, is ordinary text.
- **`TITLE`** and **`SUBTITLE`** name a part of a page.
- **`CAPTION`** and **`MUTED`** are secondary text. A caption is smaller on Qt and the web.
- **`ERROR`,** **`WARNING`**, and **`SUCCESS`** report a result.

```python
from composeui.core.view import LabelView, TextRole, child

heading: LabelView = child(LabelView, text="Results", role=TextRole.TITLE)
```

Qt shows a `QLabel`, Textual a `Label`, and the web a line of text. On the web, a title is an
`<h2>` heading and a subtitle an `<h3>`. A terminal has one text size, so Textual shows a title
in bold and a subtitle in bold and a muted color. For several lines with headings and links, use
a [Markdown view](#markdown). The state saves neither the `text` nor the `role`: the app's code
sets them.

## Buttons

A `ButtonView` is a button that the user clicks (`clicked`), for example under a form to
submit it. `text` names it.

| Qt | Textual | Web |
| --- | --- | --- |
| ![Apply filters is a desktop push button](../images/widgets/ButtonView-qt.png) | ![Apply filters appears as a focused terminal button](../images/widgets/ButtonView-textual.png) | ![Apply filters appears as a primary button](../images/widgets/ButtonView-web.png) |

Its `variant` (`ButtonVariant`) tells the actions apart:

- **`PRIMARY`,** the default, is the main action of the page, for example to submit its form.
- **`SECONDARY`** is an action beside the main one.
- **`DANGER`** is an action that destroys something, for example to remove rows.

In a [`HorizontalView`](building-views.md#lay-out-views), a button keeps the width of its text.

Qt shows a `QPushButton`: a primary button is the default button, and a danger button has
red text. Textual and the web color the button by its variant.

### A button with an icon

The `icon` of a button is the path of an image file, shown before its text. With
`icon_only`, the button shows the icon alone, for example a plus that adds a row. The text
still names the button: the tooltip shows it, unless the button has a `tooltip`, and a screen
reader reads it. So give such a button a text too.

```python
from composeui.core.view import ButtonVariant, ButtonView, MainView, child, define_view


@define_view
class RowsView(MainView):
    add: ButtonView = child(ButtonView, text="Add a row", icon="icons/plus.svg", icon_only=True)
    remove: ButtonView = child(
        ButtonView, text="Remove", icon="icons/trash.svg", variant=ButtonVariant.DANGER
    )
```

- **An SVG takes the color of the text,** on Qt and the web: only its shape counts, so the
  icon follows the theme and the red of a danger button. Another image shows as it is.
- **A file that can't be read shows the text,** also with `icon_only`.
- **Textual shows the text,** as a terminal shows no image.
- **The app's code sets the icon,** so `icon` and `icon_only` are not study data: they are
  never saved, loaded, or reset.

## Switch

A `SwitchView` is a check box drawn as a switch: a track with a knob. Use it for a setting
that applies as soon as the user turns it on or off, such as live updates. Use a check box
for an option that the app reads later, for example when the user submits a form.

| Check box | Switch |
| --- | --- |
| ![A checked box labeled Live updates](../images/guide/checkbox-web.png) | ![The Live updates switch is on](../images/guide/switch-web.png) |

```python
from attrs import field

from composeui.core.application import Application
from composeui.core.reactivity import reactive
from composeui.core.view import OMIT, LabelView, MainView, SwitchView, child, define_view


@define_view
class MonitorView(MainView):
    live: SwitchView = child(SwitchView, text="Live updates")
    status: LabelView = field(factory=LabelView, metadata={OMIT: True})

    @reactive
    def show_status(self) -> None:
        self.status.text = "Live" if self.live.is_checked else "Paused"


app = Application(build_main_view=MonitorView)
main_view = app.main_view
assert main_view.status.text == "Paused"
main_view.live.is_checked = True
assert main_view.status.text == "Live"
```

A switch has the fields and the signal of a `CheckBoxView`: `text` beside it, `is_checked`,
and `toggled` when the user turns it on or off. The state saves `is_checked`. A switch has no
form row of its own.

Qt shows a `QCheckBox` that it paints as a switch, in the palette's colors. Textual shows a
`Checkbox` whose button is a switch, and the web daisyUI's toggle, which a screen reader reads
out as a switch.

## Help on a form row

The help of a row says what to enter. Give the row a `FormLabel` with its `help` as `label`.
A "?" button beside the label shows it. A click, a tap, or the keyboard opens it. Textual
shows the help as a hint under the label.

```python
from composeui.core.view import FormInputView, FormLabel, FormView, child, define_view


@define_view
class RoomForm(FormView):
    name: FormInputView = child(
        FormInputView, label=FormLabel("Room name", help="Use the name on the room's door.")
    )
```

The "?" button's name for screen readers is `help_button_text`, "Help" by default. A
`FormLabel` doesn't change: to change the help, give the row a new one. A row without help
takes its label as a text, such as `label="Room name"`.

![The help button reveals a hint beside the room name field](../images/guide/form-help-web.png)

## Text area

A `TextAreaView` takes several lines of text, for example a comment. Its `text` holds the
lines, separated by `"\n"`. In a form, use `FormTextAreaView`.

![A labeled text area holds two lines about a room](../images/widgets/FormTextAreaView-web.png)

- **Enter** starts a new line. The field emits `editing_finished` when it loses the focus after
  a change.
- **Tab** goes to the next field, and does not go into the text.

Qt shows a `QPlainTextEdit`, Textual a `TextArea`, and the web a `<textarea>`. Each one
is four lines high.

The comment of [`src/examples/pipeform.py`](../../src/examples/pipeform.py) is a text area.

## Text editor

A `TextEditorView` is a box where the user edits the text of a file, for example a solver's
input file. On the web, the user changes a value in the file they uploaded, and doesn't upload
it again. To edit a file, read it into `text`. To give the file to a program, write `text` to it:

```python
from pathlib import Path

from composeui.core.view import (
    FileUploadView,
    MainView,
    TextEditorView,
    UploadedFile,
    child,
    define_view,
)


@define_view
class StudyView(MainView):
    upload: FileUploadView = child(FileUploadView, extensions={"Command file": (".comm",)})
    commands: TextEditorView = child(TextEditorView, export_filename="study.comm")

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.upload.uploaded.connect(self._edit_file)

    def _edit_file(self, file: UploadedFile) -> None:
        self.commands.text = file.path.read_text(encoding="utf-8")
        self.commands.export_filename = file.name

    def write_input(self, folder: Path) -> None:
        (folder / "study.comm").write_text(self.commands.text, encoding="utf-8")
```

| Qt | Web |
| --- | --- |
| ![The study editor shows command text](../images/guide/text-editor-qt.png) | ![The browser shows the same study commands in the editor](../images/guide/text-editor-web.png) |

- **The text as in a file.** The text shows in a fixed-width font, with the numbers of its
  lines on its left. A long line scrolls sideways rather than wrapping, also in a dialog, except
  on the web on a phone (see below).
- **The bar.** A bar above the text shows `export_filename` and the caret's line and column,
  "Line 4, column 12" (`texts["position"]`), to find the line that a solver's error names.
- **Indents.** Tab inserts four spaces. On Qt and Textual, Escape moves the focus out of the
  editor. On the web, Escape, then Tab, moves it out. In a dialog, that Escape keeps the dialog
  open, and the next one closes it.
- **Read only.** Set `is_read_only` to show a file that the user reads but doesn't change,
  such as a solver's output. The user still selects, copies, searches and saves the text, and
  Tab moves the focus out. `is_read_only` isn't saved with the study.
- **Study data.** `text` is saved, loaded, and reset with the study, as a text area's is. Its
  signals are a text area's: `text_changed`, `text_edited`, and `editing_finished`, which the
  editor emits when it loses the focus after a change.
- **Save or copy the text.** The user saves the text to a file, named `export_filename`
  (`text.txt` by default) at first, or copies the whole text. `export_text(path)` writes the
  text in UTF-8, and the status bar says so. On Qt and Textual, "Save as" calls it. On the web,
  the browser downloads the text, so `export_text` doesn't run and the status bar says nothing.
  `texts["save"]` and `texts["copy"]` name the controls, "Save as" and "Copy all" by default.
- **Height.** `height` sets the height of the text in pixels, such as
  `child(TextEditorView, height=600)`. Textual makes it a number of rows, of about 16 pixels each.
  Without a height, Qt and Textual give the text the height that the other views leave, and the
  web shows 24rem, which the user can resize. The web keeps at least 8rem. A study does not save
  the height. To give the editor the window's height on every backend, see
  [Fill the window's height](building-views.md#fill-the-windows-height).
- **Enlarge.** With `can_enlarge=True`, the user enlarges the editor to the whole window to read
  or edit a long file, then puts it back. In the text, the first Escape keeps its role (see
  "Indents"), and a second Escape puts the editor back. In a read-only text, or in an empty
  search, one Escape puts it back. On Textual, the `f` key enlarges the editor from its Copy and
  Save buttons, or from a read-only text: the search and an editable text type it. See
  [Enlarge a view](building-views.md#enlarge-a-view).
- **Search the text.** The user searches the text, as in a [console](#console): every match
  is highlighted, the current one darker, and the count says which one it is. Enter shows the
  next match, and the matches follow the user's edits.
- **Colors of the syntax.** With a `language`, the editor colors the text's syntax: comments,
  strings, numbers, keywords, built-in names, functions, and operators. `language` is the name
  of a [Pygments](https://pygments.org/languages/) lexer, such as `"python"` for a `.comm`
  file, or a lexer of the app's own. The `pyside6`, `tui` and `web` extras install Pygments. An
  unknown name raises `pygments.util.ClassNotFound` as soon as the app sets it. A text longer
  than 50 000 characters shows plain: the editor colors the whole text again after each edit,
  which then takes too long. A read-only text is colored once each time it is set, up to
  1 000 000 characters. A lexer for a format that Pygments doesn't know is a few lines,
  such as one for a Code_Aster `.export` file:

  ```python
  from pygments.lexer import RegexLexer
  from pygments.token import Keyword, Number, Text

  from composeui.core.view import TextEditorView


  class ExportLexer(RegexLexer):
      tokens = {
          "root": [
              (r"^[PFR]\b", Keyword),
              (r"\b\d+\b", Number),
              (r"\S+", Text),
              (r"\s+", Text),
          ]
      }


  export = TextEditorView(text="P ncpus 2", export_filename="study.export", language=ExportLexer())
  ```

What each backend shows:

- **Qt** shows a `QPlainTextEdit`. The current line's number is darker than the others. The bar
  holds a search field, a "Copy all" button, and a "Save as…" button, which opens a save
  dialog. A window opens with the focus in the text.
- **Textual** shows a `TextArea`. The bar is one row: a search field and the "Copy all" and
  "Save as…" buttons. Ctrl+F goes to the search field, Enter shows the next match, and Escape
  clears the field. The terminal must allow the copy.
- **The web** shows a `<textarea>` in a frame, which takes the focus ring as a whole. The
  search field's Shift+Enter shows the previous match. The colors come from the server after a
  pause in typing: until then, the text typed shows plain. The "Copy all" and "Save as" buttons
  copy and save the text that the field shows, an edit not sent yet included. To write to the
  clipboard, the web needs a secure page (HTTPS or `localhost`). On a phone, the long lines
  wrap on several rows, each line's number beside its first row. In a narrow frame, such as on
  a phone or in a dialog, the bar hides the caret's place and the buttons' labels.

## Integer input

An `IntInputView` takes a whole number between its `minimum` and `maximum`, for example
an hour of the day. Its [`unit`](building-views.md#a-numbers-unit) shows at its right, such as
"h".

| Qt | Textual | Web |
| --- | --- | --- |
| ![The number 12 has spin buttons beside it](../images/widgets/IntInputView-qt.png) | ![The number 12 appears in a terminal text field](../images/widgets/IntInputView-textual.png) | ![The number 12 appears in a browser field](../images/widgets/IntInputView-web.png) |

- **Qt** shows a spin box, which keeps the number in range.
- **The other backends** show a text field for digits. They do not refuse a number out of
  range (Textual marks it), so validate the number.

## Text read by the app

A `ParsedInputView` takes a value that the user types in the app's own format, for example a
memory typed as "4 GB" or "4096 MB". The app gives two functions:

- **`parse`** reads a text into a value. It raises `ValueError` for a text that it can't read.
- **`format`** writes a value as text. `parse` must read that text back.

![The input displays a numeric value with its GB unit](../images/guide/parsed-input-web.png)

```python
from __future__ import annotations

from typing import Optional

from composeui.core.view import FormView, FormParsedInputView, child, define_view


def memory_mb(text: str) -> int:
    number, factor = text.strip().upper(), 1
    if number.endswith("GB"):
        number, factor = number[:-2], 1000
    elif number.endswith("MB"):
        number = number[:-2]
    return int(number) * factor  # int() raises ValueError, e.g. for "4 XB"


def memory_text(value: int) -> str:
    return f"{value // 1000} GB" if value % 1000 == 0 else f"{value} MB"


@define_view
class LimitsForm(FormView):
    memory: FormParsedInputView[int] = child(
        FormParsedInputView, label="Memory", parse=memory_mb, format=memory_text, value=4096
    )

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.memory.set_validator(self._check_memory, self.memory.editing_finished)

    def _check_memory(self) -> Optional[str]:
        if self.memory.value is None:
            return "Type a memory, e.g. 4 GB" if self.memory.text.strip() else "Required"
        return None if self.memory.value >= 128 else "At least 128 MB"
```

The view keeps the `text` as the user types it. `value` is what `parse` reads from the text:
`None` while the field is empty, or while `parse` can't read the text. Each read of `value`
runs `parse` again, so keep `parse` quick. Set `value`, or give it when the view is built, and
the field shows the text that `format` writes.

When the user finishes editing, the field writes the value again with `format`: "4gb" becomes
"4 GB". A text that `parse` can't read stays in the field, so the user sees what to fix. Check
`value` with [a row's own check](building-views.md#check-a-form), and `text` to tell an empty
field from a text that the app can't read. The view has no `minimum` or `maximum`: check the
range too.

A study saves the `text`, not `value`, and reads `value` from it when it loads. Give `parse`
and `format` when the view is built: they can't change after.

Every backend shows a text field: a `QLineEdit` on Qt, an `Input` on Textual, and a text field
on the web.

## Date input

A `DateInputView` takes a `datetime.date`, for example the first day of a booking, or no
date (`None`).

| Qt | Textual | Web |
| --- | --- | --- |
| ![A date field has a calendar button](../images/widgets/DateInputView-qt.png) | ![The date is typed in a terminal field](../images/widgets/DateInputView-textual.png) | ![A calendar icon sits at the end of the field](../images/widgets/DateInputView-web.png) |

The user types the date in the format that `date_format` gives (`dd`, `MM`, `yyyy`).
ISO 8601 is always understood. The catalogs translate `date_format` as text, so the format
follows the main view's language: "MM/dd/yyyy" in English, "dd/MM/yyyy" in French.

The user can also pick the date from a calendar beside the field:

- **Qt** shows its own calendar. It names the months and days in the system's language.
- **The web** shows [Cally](https://wicky.nillia.ms/cally/), in the colors of the theme and in
  the page's language.
- **Textual** shows ComposeUI's own calendar. It names the months and days with the view's
  `month_names` and `day_names`.

The calendar offers only the dates from `minimum` to `maximum`. But not every backend
refuses a typed date out of range, so validate the date. `value_changed` reports the dates
that the user enters.

### Date range

A `DateRangeInputView` takes a range of dates, for example the days of the trips to show. Its
`value` is a pair: the first and the last day. Either can be `None`, for a range open on that
side. It shows two date fields, each typed or picked as a [date input](#date-input)'s, named by
`start_text` ("Start") and `end_text` ("End").

![The first date is September 1, 2014, and the end date is empty](../images/guide/date-range-web.png)

```python
import datetime

from composeui.core.view import DateRangeInputView

days = DateRangeInputView(
    minimum=datetime.date(2014, 9, 1),
    maximum=datetime.date(2014, 9, 30),
    value=(datetime.date(2014, 9, 1), None),
)
# an end set before the start: the start moves to it
first = datetime.date(2014, 8, 31)
assert DateRangeInputView.with_end(days.value, 1, first) == (first, first)
```

- **An end set past the other.** When the user types or picks a date past the other end, the
  other end moves to it, as the user means the date set (`with_end`).
- **In code.** A `value` that ends before it starts raises `ValueError`. `value_changed`
  reports the user's changes only, with both ends.
- **The limits.** As for a date input, the calendars offer only the dates from `minimum` to
  `maximum`, but not every backend refuses a date typed out of them: validate the range.

Qt shows two of its date fields, with a dash between them, as Textual does with its own. The
web shows two daisyUI fields, each with its Cally calendar.
## Drop-down list with a search

With `has_search`, a `ComboBoxView` opens its list with a search field, for a long list of
`values`, such as the groups of a mesh. The list shows only the choices whose label holds the
text of the search, in any case.

![The Mesh group search for 0012 shows matching group names](../images/guide/searchable-choice-web.png)

```python
from composeui.core.view import FormView, FormComboBoxView, child, define_view


@define_view
class GroupForm(FormView):
    group: FormComboBoxView[str] = child(
        FormComboBoxView,
        label="Mesh group",
        values={f"GROUP_{index:05}": f"GROUP_{index:05}" for index in range(5000)},
        has_search=True,
    )


form = GroupForm()
assert len(form.group.shown.options) == 100  # the first 100 choices
assert form.group.shown.more == "4900 more: refine the search"
form.group.search = "0012"
assert form.group.shown.options[0] == ("GROUP_00012", "GROUP_00012")
```

- **The choices shown.** The list shows at most `max_shown` choices (100), in the order of
  `values`. A line under them says how many more the search finds: `more_text`
  ("{count} more: refine the search"). `shown` gives the choices that the open list shows and
  that line, `""` for none.
- **The choice.** `value` and `value_changed` work as for a list without a search (see
  [Forms and their fields](building-views.md#forms-and-their-fields)). A click on a choice, or
  Enter, picks it and closes the list. Before an arrow key, Enter picks the current choice if the
  list shows it, else the first one. Enter counts all the text typed, also on the web, where the
  list can still show the choices of an older text. The line of how many more is not a choice.
- **The search.** `search` holds the text of the search field. Code can set it too. A study does
  not save it, but a session keeps it (see
  [Saving and loading state](building-views.md#saving-and-loading-state)). `search_text` is the
  field's placeholder ("Search").
- **The opening.** `opened` reports each time the user opens the list. Use it for an app that
  checks its choices only then, such as whether each machine answers. The callback can change
  `values` while the list is open: the list shows the new ones. Only a list with a search
  reports its opening: the web can't tell when a `<select>` opens.

What each backend shows, with `has_search`:

- **Qt** shows a `QComboBox` whose list is a pop-up of its own: a search field above a
  `QListWidget`. The arrow keys in the search field move in the list, and Escape closes it.
- **Textual** shows a `Select`. While its list is open, the keys typed edit the search, and
  Backspace erases its last character. The line of the `Select` then shows the search in place
  of the choice. The arrow keys and Enter work the list as usual.
- **The web** shows a daisyUI dropdown with a search field above a list of buttons, in place of a
  `<select>`. It is open while the focus is in it. The arrow keys move from the search field
  through the choices, Tab leaves the list, and Escape closes it.

## Choices of several values

A `CheckListView` and a `MultiComboBoxView` pick several of their `values`, for example the bases
that a dashboard shows. A check list shows a check box per choice. A multi-combobox shows the
same list in a drop-down list, for a long list or a narrow sidebar.

![The Bases field shows Unter above the selected Morning, Noon, and Evening choices](../images/guide/multiple-choices-web.png)

```python
from composeui.core.view import (
    CheckListView,
    FormView,
    FormMultiComboBoxView,
    child,
    define_view,
)


@define_view
class Filters(FormView):
    bases: FormMultiComboBoxView[str] = child(
        FormMultiComboBoxView,
        label="Bases",
        values={"Unter": "B02512", "Hinter": "B02598", "Weiter": "B02617"},
        selected=["B02512"],
    )
    hours: CheckListView[int] = child(
        CheckListView, values={"Morning": 9, "Noon": 12, "Evening": 19}, has_search=True
    )


filters = Filters()
assert filters.bases.summary == "Unter"
filters.hours.search = "n"  # "Morning", "Noon" and "Evening" hold it
assert filters.hours.check_all(is_checked=True)
assert filters.hours.selected == [9, 12, 19]
```

- **The choice.** `values` maps each label to its value, as for a
  [choice of one](building-views.md#forms-and-their-fields). `selected` holds the values chosen,
  in the order of `values`, each once. A value that is not one of `values` raises `ValueError`.
  New `values` drop the selected values that they no longer hold. `selected_changed` reports the
  user's changes.
- **The check-all box.** It checks or unchecks all the choices shown. It shows partly checked
  while only some of them are checked, and a click then checks them all. Set `has_check_all` to
  `False` to hide it. `check_all(is_checked=...)` does the same from code.
- **The search.** With `has_search`, a search field shows only the choices whose label holds its
  text, in any case. The check-all box then acts on the choices shown only. A study doesn't
  save the search, but a session keeps it (see
  [Saving and loading state](building-views.md#saving-and-loading-state)).
- **What the closed list shows.** A multi-combobox shows its `summary`: the label of the choice,
  `check_all_text` ("All") while all are chosen, `count_text` ("{count} selected") for several,
  and `empty_text` ("None") for none.
- **In a study.** A study saves `selected` by the keys of the values, as it saves a choice of one.
  Open leaves out a value that is gone, and warns of it (see
  [Versions of the state](building-views.md#versions-of-the-state)).
- **In a row.** A check list's choices are one above the other. With
  `orientation=Orientation.HORIZONTAL`, they are side by side (see
  [Choices in a row or a column](building-views.md#choices-in-a-row-or-a-column)).

Each has its row view: `FormCheckListView` and `FormMultiComboBoxView`.

- **Qt** shows a check list as `QCheckBox`es, under a search field and a check-all box. Past ten
  choices, the list scrolls. A multi-combobox is a button with the list in its menu.
- **Textual** shows a `SelectionList`, or `Checkbox`es side by side. The check-all box shows a
  dash while partly checked. A multi-combobox is a collapsible, titled with its summary.
- **The web** shows daisyUI check boxes. A multi-combobox is a daisyUI dropdown, which stays open
  while the focus is in it, also when the app changes the choice as the user checks a box.
  Escape closes it.

## File path input

A `FilePathInputView` takes the path of a file, for example a data file or a template file
for the app to read. The user types the path, or picks the file with the "…" button beside
the field.

| Qt | Web |
| --- | --- |
| ![The Measurements field has a browse button and a reload button](../images/guide/file-path-qt.png) | ![The Measurements field offers browsing and reloading](../images/guide/file-path-web.png) |

```python
from composeui.core.view import FormView, FormFilePathInputView, child, define_view


@define_view
class DataForm(FormView):
    measurements: FormFilePathInputView = child(
        FormFilePathInputView,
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

[`src/examples/markdownviewer.py`](../../src/examples/markdownviewer.py) opens a Markdown file
with a file path input, and reads the file again when the user presses reload.

### Files on the server

On the web, the "…" button uploads a copy of the file. A copy is not always what the app
needs: a study file can refer to other files beside it, or the files are on the server
already. Give the field `server_roots`, the folders whose files the web lists:

```python
from pathlib import Path

from composeui.core.view import FormView, FormFilePathInputView, child, define_view

STUDIES = Path.home() / "studies"


@define_view
class StudyForm(FormView):
    study: FormFilePathInputView = child(
        FormFilePathInputView,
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
- **The row's message.** When the user leaves the field or picks a path outside the roots, a
  form row shows `outside_roots_text` under the field. The row's own check (`set_validator`)
  runs only for a path inside the roots. Without one, the row's message is the roots' alone:
  the next check clears a message that the app wrote. A form dialog's OK refuses the row
  while the message shows. A field outside a form, such as a `FilePathInputView`, shows no
  message: its `path` is `None`.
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

from composeui.core.view import FormView, FormFilePathInputView, child, define_view

STUDIES = Path.home() / "studies"


@define_view
class MeshForm(FormView):
    mesh: FormFilePathInputView = child(
        FormFilePathInputView,
        label="Mesh",
        extensions={"MED": (".med",)},
        server_roots=(STUDIES,),
        base_folder=STUDIES / "beam",
    )
```

![The Mesh field holds the relative path inputs/model.med](../images/guide/relative-path-web.png)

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

from composeui.core.view import FormView, FormFilePathInputView, child, define_view


def linux_mount_text(text: str) -> str:
    # C:\studies becomes /mnt/c/studies; a Linux path stays as it is
    windows = PureWindowsPath(text)
    if not windows.drive.endswith(":"):
        return text
    return "/".join(["/mnt", windows.drive[0].lower(), *windows.parts[1:]])


@define_view
class StudyForm(FormView):
    study: FormFilePathInputView = child(
        FormFilePathInputView, label="Study", normalize_text=linux_mount_text
    )
```

The field still shows the text as the user typed it. `path`, the check of the roots and
`base_folder` read the rewritten text. After a pick, the field holds the path that the dialog
gave, and `path` reads it through `normalize_text` too: return a path of the system as it is.

## File upload

`FileUploadView` lets the user give the app a file, such as a dataset to explore. It shows a
button and the file's name. It has no text field: the user can pick a file, but cannot type a
path of the server. Use it for a public app. Use a [file path input](#file-path-input) when the
user names a file that stays where it is.

| Textual | Web |
| --- | --- |
| ![The terminal offers a CSV chooser](../images/guide/file-upload-textual.png) | ![The browser offers a CSV chooser](../images/guide/file-upload-web.png) |

```python
from composeui.core.view import (
    FileUploadView,
    LabelView,
    MainView,
    UploadedFile,
    child,
    define_view,
)


@define_view
class ExplorerView(MainView):
    upload: FileUploadView = child(FileUploadView, extensions={"CSV": (".csv",)})
    summary: LabelView = child(LabelView)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.upload.uploaded.connect(self._show_file)

    def _show_file(self, file: UploadedFile) -> None:
        self.summary.text = f"{file.name}: {file.size:,} bytes"
```

`uploaded` gives an `UploadedFile`, and `file` holds the last one (`None` before the first):

- **`name`** is the user's name for the file. Show it, but do not use it to build a path.
- **`size`** is its size in bytes.
- **`media_type`** is its type, such as `text/csv`, or an empty text when it is not known. The
  browser sends this type: it is not a check of the content.
- **`path`** is the file to read.
- **`is_temporary`** tells whether `path` is a copy that the session owns.

`clear()` empties the view. The file is not part of a study, so New and Open keep it, and a
saved study holds no path to it. A session keeps it when it's saved and opened again (see
[Saving and loading state](building-views.md#saving-and-loading-state)). `extensions`,
`browse_text`, `empty_text`, and `uploading_text` set the file types and the texts. To take
several files at once, see
[Several files at once](#several-files-at-once).

What each backend does:

- **Qt** shows a `QPushButton` that opens its file dialog, and a `QLabel`. `path` is the user's own
  file, without a copy.
- **Textual** shows a button that opens the file picker of `textual-fspicker`, and a label. `path`
  is the user's own file, without a copy.
- **The web** shows a button that opens the browser's file picker. The browser uploads the file, and
  each session keeps its own copy. While the file goes, the button takes no click, and
  `uploading_text` shows beside it. A click elsewhere on the page does not wait for a long upload:
  the app sees the new file only in `uploaded`. A main view's `max_upload_size` limits the size (see
  [How the web differs from a window](running-the-app.md#how-the-web-differs-from-a-window)). A
  [notification](building-views.md#notifications) says why a file is refused.

### Several files at once

Set `multiple=True` to let the user give several files in one choice. Use it for files that go
together, such as the `.shp`, `.shx`, and `.dbf` files of a shapefile, or for many files to read
in one go.

```python
from composeui.core.view import (
    FileUploadView,
    LabelView,
    MainView,
    UploadedFile,
    child,
    define_view,
)


@define_view
class ShapesView(MainView):
    shapes: FileUploadView = child(
        FileUploadView, extensions={"Shapefile": (".shp", ".shx", ".dbf")}, multiple=True
    )
    summary: LabelView = child(LabelView)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.shapes.files_uploaded.connect(self._show_files)

    def _show_files(self, files: tuple[UploadedFile, ...]) -> None:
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

### Files dropped on an area

Set `drop_area=True` to show the view as an area that takes the files the user drops on it, with
the button inside. Use it for the first step of a task, such as the files of a new study. On the
web, the area is a row: an icon, its texts, and the button at its end. Its texts already say what
to drop, so it shows no `empty_text`, only the files' names once it holds some.

![An outlined upload area contains a Choose files button](../images/guide/file-drop-area-web.png)

```python
from composeui.core.view import (
    FileUploadView,
    LabelView,
    MainView,
    UploadedFile,
    child,
    define_view,
)


@define_view
class NewStudyView(MainView):
    files: FileUploadView = child(
        FileUploadView,
        extensions={"Study": (".comm", ".med", ".zip")},
        multiple=True,
        drop_area=True,
        drop_text="Drop the study's files here",
        drop_hint_text=".comm and .med files, their folder, or a .zip",
        browse_text="Choose files",
    )
    summary: LabelView = child(LabelView)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.files.files_uploaded.connect(self._show_files)

    def _show_files(self, files: tuple[UploadedFile, ...]) -> None:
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

### When the copy is deleted

The session keeps its copy while the view holds the file. After the view's next upload, after
`clear()`, or after the app replaces the view on a page not shown yet, the session deletes the copy
once the main view's [jobs](threads.md) are over. When another view shows the file's path, such as
a view that the app gave the files to, a path field or a table's path cell, the copy stays until the
session ends. The copies of a choice of several files stay and go together. So a job can read a
large file, even if the user uploads another one before the job opens it. If that job's result no
longer matters, cancel it, or start the next one with `Task.start_latest`, so that the copy goes
sooner.

While a job runs, each replaced copy stays on the disk. A thread that the app starts itself is not
a job: the session can delete the file that this thread reads.

The copies that stay add up. When an app copies the path of each upload to another view, such as a
table that lists them, every replaced copy stays until the session ends, and many large uploads can
fill the disk. The limit is the main view's `min_free_disk`, the space that uploads leave free (see
[Web backend](running-the-app.md#web-backend)).

The end of the session deletes every copy, also while a job reads it. A server that stops ends
its sessions. A server that crashes, or that the system kills, leaves the copies in the temporary
folder, until an app starts again: the start removes them.

## Folder path input

A `FolderPathInputView` takes the path of a folder, for example where the app writes its
results. The user types the path, or picks the folder with the "…" button beside the field.

![The Results folder field has an ellipsis button](../images/guide/folder-path-web.png)

```python
from pathlib import Path

from composeui.core.view import FormView, FormFolderPathInputView, child, define_view


@define_view
class OutputForm(FormView):
    results: FormFolderPathInputView = child(
        FormFolderPathInputView,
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

![The Report field has an ellipsis button for choosing a PDF path](../images/guide/save-path-web.png)

```python
from pathlib import Path

from composeui.core.view import FormView, FormSavePathInputView, child, define_view


@define_view
class ReportForm(FormView):
    report: FormSavePathInputView = child(
        FormSavePathInputView,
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
  [`write_file`](organizing-the-window.md#replacing-a-file), which asks when the user saves.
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

## Download

A `DownloadView` is a button that gives the user a file that the app makes, for example a
report. The web downloads the file in the browser. Qt and Textual ask where to save it.

![The two-pipe summary has an Export CSV button](../images/guide/download-web.png)

`content` is a function of the app that makes the file. ComposeUI calls it at each click, so the
file holds what the app shows at that moment: rows that the user added after the app started are
in it. Set `content` to the function, not to its result:

```python
from composeui.core.view import DownloadView, LabelView, VerticalView, child, define_view


@define_view
class ResultsView(VerticalView):
    summary: LabelView = child(LabelView, text="2 pipes")
    export: DownloadView = child(DownloadView, text="Export CSV", filename="pipes.csv")

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.export.content = self.pipes_csv

    def pipes_csv(self) -> bytes:
        return b"name,length\nFeed,12.5\nDrain,8.0\n"
```

- **`content`** makes the file. It returns the bytes, or the `Path` of a file that the app wrote.
  ComposeUI reads that file when the user saves it, and never deletes it. For a large file, it can
  return a `StreamContent` (see [Large files](#large-files)). To name the file at the click, it
  returns a `DownloadedFile` (see below). While `content` is `None`, a click gives nothing.
- **`filename`** is the name offered for the file. Only its last part counts: a folder before it
  is dropped.
- **`media_type`** says what the file holds, such as `"text/csv"`. When it is `None`, the type
  comes from the extension of `filename`.
- **`in_job`** runs `content` in a [job](threads.md), for a file that takes a while to make. The
  button stays disabled until the file is made. New and Open drop the job, and give no file.

If `content` raises an exception, with or without a job, an error notification says why. A
programming error, such as a `TypeError`, goes up instead, as it does in any
[job](threads.md#how-jobs-behave).

To name the file at the click, for example after the run that the page shows, `content` returns
a `DownloadedFile` instead. Its name and its media type replace `filename` and `media_type`:

```python
from composeui.core.view import (
    DownloadedFile,
    DownloadView,
    LabelView,
    VerticalView,
    child,
    define_view,
)


@define_view
class RunView(VerticalView):
    run: LabelView = child(LabelView, text="run-1")
    log: DownloadView = child(DownloadView, text="Download the log")

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.log.content = self.run_log

    def run_log(self) -> DownloadedFile:
        return DownloadedFile(f"{self.run.text}.log", b"Run ended.\n", "text/plain")
```

In a job, `content` can't read the views, as the user can change them meanwhile. Set `prepare`
to a function that reads them at the click, on the main thread. It returns a tuple, which
ComposeUI passes to `content` as its arguments. To refuse the click, `prepare` raises a
`ValueError` or an `OSError`: an error notification then shows the error's text, and no file is
made. Set `enabled_if` to the condition that the button needs, such as a selected row:

```python
from composeui.core.view import (
    DownloadedFile,
    DownloadView,
    TableView,
    VerticalView,
    child,
    define_view,
)


@define_view
class HistoryView(VerticalView):
    runs: TableView = child(TableView, headers=["Run"], rows=[["run-1"], ["run-2"]])
    archive: DownloadView = child(DownloadView, text="Download the run", in_job=True)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.archive.prepare = self.selected_run
        self.archive.content = self.run_archive
        self.archive.enabled_if = lambda: bool(self.runs.selected_rows)

    def selected_run(self) -> tuple[str]:
        if not self.runs.selected_rows:
            raise ValueError("Select a run")
        return (self.runs.rows[self.runs.selected_rows[0]][0],)

    def run_archive(self, run: str) -> DownloadedFile:
        # in the job: it reads no view
        return DownloadedFile(f"{run}.zip", run.encode(), "application/zip")
```

The button is then enabled only while the condition is true and no file is being made.
ComposeUI checks the condition again when a view field or a task's state that it reads changes. With
`enabled_if`, the button owns its `is_enabled`: the app doesn't set it.

It is a [button](#buttons) too: its `variant` is `SECONDARY` by default, and `clicked` emits
before the file is made. A study saves none of its own fields: the app's code sets them.

To give a file without a button, call the main view's `download(filename, content, media_type)`,
for example from a job's `finished` callback, not from the job function. While no backend
shows the main view, as in a test, `main_view.downloads` keeps the files (see
[Test a download](testing.md#test-a-download)).

What each backend does with the file:

- **The web** downloads it in the browser: the page stays. The session keeps the file until the
  page fetches it, for 10 minutes at most, then 1 minute more. It keeps 16 files at most, and
  256 MiB of bytes. Past these limits, the oldest file goes. Only the page of the same session can
  fetch it.
- **Qt** shows its save dialog, with `filename` as the name. Qt asks before it replaces a file.
- **Textual** shows the save picker of `textual-fspicker`, with `filename` as the name. It
  replaces a file that exists without asking.

On Qt and Textual, a file that comes while a dialog is open waits for that dialog. The file is
written beside the target first, then replaces it, so a failed write leaves the target as it was.
The status bar says when the file is saved, and a notification why it can't be.

### Large files

`content` can return a file of any size in two ways: a `Path` of a file that the app writes in a
job, or a `StreamContent` that writes the file as the user receives it.

**A file written first.** Write the file in a job, and return its `Path`:

```python
import csv
import tempfile
from pathlib import Path

from composeui.core.view import DownloadView, TableView, VerticalView, child, define_view

#: where the app writes its exports
EXPORTS = Path("exports")


@define_view
class RunsView(VerticalView):
    runs: TableView = child(TableView, headers=["Run", "Result"])
    export: DownloadView = child(
        DownloadView, text="Export CSV", filename="runs.csv", in_job=True
    )

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.export.prepare = self.shown_runs
        self.export.content = self.runs_csv

    def shown_runs(self) -> tuple[list[str], list[list[str]]]:
        # at the click, on the main thread: a change sets new lists, so these stay as they are
        return (self.runs.headers, self.runs.rows)

    def runs_csv(self, headers: list[str], rows: list[list[str]]) -> Path:
        # in the job: it reads no view. A file of its own, as another session can export too
        EXPORTS.mkdir(exist_ok=True)
        with tempfile.NamedTemporaryFile(
            "w", newline="", encoding="utf-8", suffix=".csv", dir=EXPORTS, delete=False
        ) as file:
            writer = csv.writer(file)
            writer.writerow(headers)
            writer.writerows(rows)
        return Path(file.name)
```

The job writes the file on the disk, in a thread of its own. Then the web sends the file from the
disk in pieces, and Qt and Textual copy it: it is never whole in memory. The user's download
starts once the file is written. The user gets it as `filename`, `runs.csv`. ComposeUI never
deletes the file: the app writes each export to a new file in a folder of its own, as another
session can export at the same time, and deletes the old files, for example by their age.

**A file written as it is sent.** For an export of many gigabytes, such as the rows of a large
Parquet dataset, writing the file first takes as much disk, and the user waits for the whole file.
Return a `StreamContent` instead. Its `write` function writes the file to the binary file that it
gets, in order:

```python
import csv
import io
from pathlib import Path
from typing import BinaryIO

from composeui.core.view import (
    DownloadView,
    InputView,
    StreamContent,
    VerticalView,
    child,
    define_view,
)

#: a large file of measures: sensor, time, value
MEASURES = Path("measures.csv")


@define_view
class MeasuresView(VerticalView):
    sensor: InputView = child(InputView, placeholder="Sensor")
    export: DownloadView = child(DownloadView, text="Export CSV", filename="sensor.csv")

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.export.content = self.sensor_csv

    def sensor_csv(self) -> StreamContent:
        sensor = self.sensor.text  # read at the click: `write` runs later

        def write(sink: BinaryIO) -> None:
            text = io.TextIOWrapper(sink, encoding="utf-8", newline="", write_through=True)
            writer = csv.writer(text)
            with MEASURES.open(newline="", encoding="utf-8") as measures:
                writer.writerows(row for row in csv.reader(measures) if row[0] == sensor)
            text.detach()  # the file stays open: ComposeUI closes it

        return StreamContent(write)
```

`write` gets a file that accepts `write` and nothing that seeks. PyArrow's
`pyarrow.csv.CSVWriter` and `pyarrow.parquet.ParquetWriter` write to it, for example. Follow
these rules:

- **Read the views in `content`, not in `write`.** `content` runs at the click, in order with the
  user's other changes. `write` runs later, on a thread of its own, once the user saves the file,
  while the user goes on working. Give `write` only the values that it needs. It must not read or
  change a view or the model.
- **Keep the source as it is.** `write` reads the source while the file is sent: a source that
  changes meanwhile gives a file that holds parts of both.
- **Let the errors through.** When the user no longer wants the file, for example after a cancel
  of the browser's download, the next `write` to the file raises. `write` then stops. An error of
  `write` ends the file too.

What each backend does:

- **The web** runs `write` when the browser fetches the file, once: a second fetch of the same
  file fails. The browser receives the file as `write` writes it. When the browser reads slowly,
  `write` waits, so the server holds about 1 MiB of the file at most. An error before the first
  bytes gives a failed download. An error after them breaks the connection, and the browser shows
  a failed download, not a short file. The browser can't resume the download, and doesn't know the
  file's size. At most `WebSettings.max_download_streams` files (8 by default) are written at
  once on the server, and `max_session_download_streams` (2 by default) for one browser; the next
  wait for one to end. A session's end stops its files. A server
  that stops, or restarts with `--reload`, waits for the files being sent for
  `WebSettings.shutdown_timeout` seconds (5 by default), then stops them: the browser shows a
  failed download.

  The web sends the file in pieces of 256 KiB. A `write` that takes long to write one, for
  example one that filters most rows out, sends nothing meanwhile. A proxy in front of the app
  can then end the download at its read timeout, 60 seconds in nginx (`proxy_read_timeout`).
- **Qt and Textual** run `write` in a job, after the save dialog. The file is written beside the
  target, then replaces it. New, Open and closing the app cancel the job, and leave the target as
  it was.

A plain generator can't give a file in pieces. In Python, calling a generator runs none of its
code: its code runs only as its pieces are read, and it can read the views long after the click.
See [Downloads on the web](../technical-guide/web-file-transfers.md#downloads-on-the-web)
for the design.

## Slider

A `SliderView` picks a whole number when the user drags a handle, for example a number of
workers. The number goes from `minimum` to `maximum` by `step`. The handle stops only on a
step. The value shows beside the track, so the row is no taller than the other rows.
`value_changed` reports the user's moves. A drag reports its value once the handle rests for
150 ms (`DRAG_REPORT_DELAY_MS`), and on release: the app's work on each step, such as a dashboard
drawn again, would make the handle lag. A key or a click reports at once.

| Qt | Textual | Web |
| --- | --- | --- |
| ![A track and a handle set 40 on Qt](../images/widgets/SliderView-qt.png) | ![A terminal slider displays the selected whole number](../images/widgets/SliderView-textual.png) | ![A filled track and a handle set 40 on the web](../images/widgets/SliderView-web.png) |

Qt shows a horizontal `QSlider`, Textual ComposeUI's own slider, which the arrow keys
move, and the web a range input.

A slider takes at most 2,147,483,647 steps from `minimum` to `maximum`, as many as Qt's sliders
count. A range of more steps raises `ValueError`. To widen a range that way, set a larger `step`
first, then the new `maximum`. This applies to every slider, the range sliders too.

The track is filled up to the handle. Set `is_filled` to `False` when the value is
a position and not an amount, for example a balance from -1 to 1. The track then shows the same
on both sides of the handle. On Qt, a style that never fills the track, such as `Windows`, looks
the same with both values.

A study saves `value`, `minimum`, `maximum`, and `step`, not `is_filled`. So a study opens with
the range that it was saved with, even when the app sets the range from its data.

### Decimal slider

A `FloatSliderView` is a slider for a decimal number, for example an opacity from 0 to 1. It has
the same fields and signal as a `SliderView`, as `float` values.

![The opacity slider shows 0.5](../images/guide/decimal-slider-web.png)

```python
from composeui.core.view import FloatSliderView

opacity = FloatSliderView(minimum=0.0, maximum=1.0, step=0.1, value=0.5)
assert FloatSliderView.value_at(3, opacity.minimum, opacity.step) == 0.3
```

The steps are exact: three steps of `0.1` give `0.3`, not `0.30000000000000004`. Every value shows
with the same number of decimals: the larger of those of `step` and `minimum`. A `value` that is not
on a step shows at its nearest step. A `nan` or infinite number raises `ValueError`.

### Range slider

A `RangeSliderView` picks a range of whole numbers with two handles, for example the hours
to show. Its `value` is a pair, the low and the high end, from `minimum` to `maximum` by
`step`. A `FloatRangeSliderView` does the same with decimal numbers, with the exact steps of a
[decimal slider](#decimal-slider).

| Whole number | Decimal |
| --- | --- |
| ![The range covers hour 8 to hour 18](../images/guide/integer-range-web.png) | ![The distance ranges from 2.5 to 12.0](../images/guide/decimal-range-web.png) |

```python
from composeui.core.view import FloatRangeSliderView, RangeSliderView

hours = RangeSliderView(minimum=0, maximum=23, value=(8, 18))
distance = FloatRangeSliderView(minimum=0.0, maximum=30.0, step=0.5, value=(2.5, 12.0))
assert distance.value == (2.5, 12.0)
```

- **The handles.** A handle stops on the other: the two never cross. On one another, a press on
  them takes the one that can move away from the end that they are near: the low one in the
  upper half of the track. The ends show beside the track, as a slider's value does.
  `value_changed` reports the user's moves, with both ends: a drag's once the handle rests, as a
  [slider](#slider) does.
- **In code.** A `value` whose low end is above its high end raises `ValueError`, as does a
  decimal end that is not finite. Each end shows at its nearest step.
- **The keys.** On Qt and Textual, a click moves the nearest handle, and the arrow keys move
  the last one pressed, the low one at first. Home moves the low one to the start, and End the
  high one to the end. On the web, each handle is a range input of its own, which the Tab key
  reaches: its keys move it, End as far as the other handle.

Qt paints the two handles on the style's groove, and Textual draws them on ComposeUI's own
slider. The web stacks two range inputs on one track, named by `low_text` ("From") and
`high_text` ("To").

## Progress bar

A `ProgressBarView` shows how far a long task has gone: `value` steps out of `maximum`.
While `maximum` is `None`, the bar shows only that the task runs.

| Qt | Textual | Web |
| --- | --- | --- |
| ![A filled bar shows the work at 65 percent](../images/widgets/ProgressBarView-qt.png) | ![The terminal bar shows completed and remaining work](../images/widgets/ProgressBarView-textual.png) | ![The browser draws a blue progress bar](../images/widgets/ProgressBarView-web.png) |

The bar shows the task that runs now, not the study. A study doesn't save its `value` and
`maximum`: Open keeps them, and New sets them back to the values of the app's code. A reload and
an idle web session keep them. To show what a study holds, such as the runs that it saved, use a
[metric](#metric), whose `value` a study saves, or set the bar in a callback of `loaded`.

Qt shows a `QProgressBar`, Textual a `ProgressBar`, and the web a `<progress>` bar.

[`src/examples/taskview.py`](../../src/examples/taskview.py) follows tasks that run in
[threads](threads.md) with a progress bar
(`uv run python -m examples.taskview`, or `--backend qt`, or `textual`).

## Metric

A `MetricView` shows a figure to read at a glance, for example the number of jobs running.
It shows its `label` and its `value` in large type. A badge shows the change since some
point: `delta` is the change, and `delta_text` says the point, for example "since
yesterday". A rise shows green and a fall red, by default. To show a row of metrics, put
them in a `HorizontalView`.

![Completed tasks shows 42 with a change since yesterday](../images/guide/metric-web.png)

Set `delta_format` to a Python number format, such as `".1f"` for one decimal place:

```python
from composeui.core.view import MetricView

metric = MetricView(
    label="Completed tasks",
    value="42",
    delta=1 / 3,
    delta_text="since yesterday",
    delta_format=".1f",
)
```

The badge shows `↑ 0.3 since yesterday`. Use `",.2f"` for thousands separators and two
decimal places, or `".1%"` to show `0.125` as `12.5%`. The default, `".15g"`, keeps up to
15 significant digits. The format applies to the change's magnitude; its original sign
still sets the arrow, and the color with `better`, even if rounding shows zero. The app
supplies `value` and `delta`; the view does not calculate the change. Set `delta=None` to
hide the badge. An invalid format raises `ValueError` when the view is created or the
format is assigned. The format can have at most 64 characters, with width and precision at
most 1,000. These limits prevent excessive memory use when the view formats the change.

Set `better` to say which way the figure is better. The default, `Better.HIGHER`, means
that a higher figure is better: a rise is green and a fall is red. Set `better=Better.LOWER`
for a figure that is better when lower, such as the number of failed tasks:

```python
from composeui.core.view import Better, MetricView

failed = MetricView(label="Failed tasks", value="3", delta=2, better=Better.LOWER)
```

The badge shows `↑ 2` in red. `Better.NEITHER` keeps the badge gray, for a figure such as a
temperature. [`src/examples/taskview.py`](../../src/examples/taskview.py) shows its failed tasks
this way.

A study saves `value` and `delta`. It does not save `delta_format`, the texts or `better`: they
are part of the app's code, not of the user's data.

Qt and Textual show the value in bold, and the web as a daisyUI stat.

## Log message

A `LogView` shows a message to the user in the page, for example the error of an import.
Set its `log_message`, and its `log_type` (`LogType`: `ERROR`, the default, `WARNING`, or
`INFO`):

```python
from composeui.core.view import LogType

main_view.import_log.log_message = "The file has no column named radius."
main_view.import_log.log_type = LogType.WARNING
```

![The warning says the file has no column named radius](../images/guide/log-message-web.png)

The view hides while `log_message` is empty. An error shows in red and a warning in orange. A
[check of a row](building-views.md#check-a-form) writes the same two fields of the row, and the row
shows its message under its field.

The message is study data: a study saves and opens it, and New resets it. This fits a message
about the study, such as the error of an import or of a check. For a message of the app, such
as the status of a run, tag the two fields `UI_TEXT` in a subclass. A study then never saves
or opens them. New still sets them back to their first value, as it does with each text of the
views:

```python
import attrs

from composeui.core.view import UI_TEXT, LogType, LogView, define_view


@define_view
class StatusView(LogView):
    log_message: str = attrs.field(default="", metadata={UI_TEXT: True})
    log_type: LogType = attrs.field(default=LogType.INFO, metadata={UI_TEXT: True})
```

Qt shows a `QLabel`, Textual a `Label`, and the web a paragraph that screen readers read
when it changes (`aria-live="polite"`).

A new message replaces the last one. To show a stream of output, such as the output of a
process, use a [console](#console).

## Expander

An `ExpanderView` is a collapsible section, for example the details of a record with its
Edit and Delete buttons. The view fields of a subclass are its content, one above the
other. They show only while `is_expanded` is true. The user clicks the `title` to expand
or collapse the section (`toggled`). Whether it's expanded is layout: a study doesn't save it,
and New and Open leave it as it is. A session keeps it (see
[Saving and loading state](building-views.md#saving-and-loading-state)).

![The expanded Room details section reveals a sentence about the windows](../images/widgets/ExpanderView-web.png)

Qt shows a header button with an arrow, Textual a `Collapsible`, and the web a `<details>`
element.

## Tree

A `TreeView` shows `nodes` in a tree, for example the buildings, floors, and rooms of a site.
Each node is a `TreeNode` with its `label` and `children`.

| Qt | Textual | Web |
| --- | --- | --- |
| ![Study 1 expands to show Monte Carlo completed and Sobol failed](../images/guide/tree-qt.png) | ![Terminal marks show Monte Carlo completed and Sobol failed](../images/guide/tree-textual.png) | ![The expanded study shows the two marked analyses](../images/guide/tree-web.png) |

A path identifies a node: the `key`s from its top-level node down to it, for example
`("Building A", "Floor 1")`. The key of a node is its label, unless you give one.

The user expands and collapses the nodes (`expanded`, `toggled`), and selects one node
(`selected`, `selection_changed`). When code sets new `nodes`, the tree keeps the expanded
and selected paths that are still in them.

A node can also show the kind and the state of what it stands for, as a study tree does:

```python
from composeui.core.view import NodeMark, TreeNode

TreeNode(
    "Study 1",
    [TreeNode("Monte Carlo", mark=NodeMark.DONE), TreeNode("Sobol", mark=NodeMark.ERROR)],
    icon="icons/study.svg",
    is_bold=True,
)
```

- **`icon`** is the path of an image file before the label, as the `icon` of an action is
  (see [Toolbars](organizing-the-window.md#toolbars)). Qt and the web show it, a terminal does
  not. The app's code sets it, so it is never saved or loaded: build the nodes again from
  the model after a load.
- **`mark`** is a `NodeMark` after the label: `DONE` (a green check), `WARNING` (an orange
  "!"), `ERROR` (a red cross), `RUNNING` (a blue circle that turns) or `QUEUED` (a gray
  clock). The tree's `done_text`, `warning_text`, `error_text`, `running_text`, and
  `queued_text` name the marks. Qt shows the name as the mark's tooltip and gives it to screen
  readers after the label. The web gives it to screen readers as the node's description.
- **`is_bold`** and **`is_underlined`** style the label.

Qt shows the marks in a second column of the `QTreeWidget`, Textual as a colored glyph
(✓, !, ✗, ◌, ◷), and the web as an icon in the node's button. On Qt and the web, a running
mark turns as it does in a table (see
[Running and queued cells](tables.md#running-and-queued-cells)). On Textual, unlike a table's, a
tree's running mark turns, as a spinner (⠋⠙⠹…), while the app animates fully. With
`TEXTUAL_ANIMATIONS=basic` or `none`, it stands still.

On the web, a label that is too long for the tree ends in an ellipsis.

By default, the web shows every node, Qt gives the tree the spare height of its column, and
Textual shows 20 lines at most. Set `max_height`, in pixels, for another limit, for example
`max_height=300`. The tree then scrolls its other nodes, under its search field if it has one.
On Textual, a line is about 16 pixels. On the web, the tree keeps its scroll when the user
selects or expands a node, and shows the nodes of a new search from the top. A study does not
save `max_height`.

[`src/examples/pipecatalogue.py`](../../src/examples/pipecatalogue.py) shows its pipes in a
tree, under their material. It builds the tree again from the database whenever the pipes
change.

### Searching a tree

With `has_search`, a `TreeView` shows a search field above its nodes, for a large tree such as
the parts of an assembly. The tree then shows only the nodes whose label holds the text of the
search, in any case, with the nodes under them and the nodes above them:

```python
from composeui.core.view import TreeNode, TreeView

site = TreeView(
    nodes=[
        TreeNode("Building A", [TreeNode("Floor 1", [TreeNode("Room 101")])]),
        TreeNode("Building B", [TreeNode("Lobby")]),
    ],
    has_search=True,
)
site.search = "room"
assert site.found is not None
assert site.found.opened == {("Building A",), ("Building A", "Floor 1")}
assert ("Building B",) not in site.found.shown
```

- **What the search shows.** `found` gives the paths of the nodes shown (`shown`) and of the
  nodes above those found (`opened`), as a `TreeFound`. It is `None` without a search field or
  without text in it. The tree shows the nodes of `opened` expanded. A node that the search finds
  shows its children as the user left them. When the search finds no node, the tree shows
  `no_match_text` ("No node matches the search") instead.
- **The user's tree stays.** The search changes neither `expanded` nor `selected`, and emits
  neither `toggled` nor `selection_changed`. When the user empties the search, the tree shows
  the nodes expanded and selected as before. While the search lasts, the arrow of a node in
  `opened` does nothing, and a selected node that the search hides stays selected.
- **The search.** `search` holds the text of the search field. Code can set it too. A study
  does not save it, but a session keeps it (see
  [Saving and loading state](building-views.md#saving-and-loading-state)). The tree searches
  once the user pauses typing, as a table does, or at once on Enter. A button in the field
  empties it. Escape empties it too on Qt and Textual, and on the web in the browsers that clear
  a search field on Escape, such as Chrome. `search_text` is the field's placeholder ("Search"), and
  `clear_search_text` names the button ("Clear the search").

Qt shows a `QLineEdit` above the `QTreeWidget` and hides the items that the search does not
find. Textual shows an `Input` and a button above its `Tree`, which it builds again with only
the nodes found. The web shows a search field above the nodes, and disables the arrow of each
node in `opened`.

## Markdown

A `MarkdownView` shows read-only Markdown `text`, for example a help page or the summary of
a report. Its links open in the browser. The view never reads raw HTML in the text as
markup: Qt and the web show it as text, and Textual leaves out its tags.

![A Markdown heading and two list items render as formatted text](../images/widgets/MarkdownView-web.png)

By default, the web and Textual show the whole text, and Qt gives the view the spare height of
its column. Set `max_height`, in pixels, to keep a long text short, for example
`max_height=300`. The view then scrolls the rest of its text, with the mouse, or with the keys
once it has the focus. A new `text` shows from its top. On Textual, a line is about 16 pixels.
A study does not save `max_height`.

[`src/examples/pipeform.py`](../../src/examples/pipeform.py) has a help page.
[`src/examples/markdownviewer.py`](../../src/examples/markdownviewer.py) shows a Markdown file
(`uv run python -m examples.markdownviewer --markdown README.md --backend qt`).

## Image

An `ImageView` shows an image, for example a logo or a figure that an analysis made. Its `image`
is a file's `Path` or a file's content as `bytes`. `show_figure` shows a Matplotlib figure, as a
PNG image at the figure's own size:

```python
from pathlib import Path

from matplotlib.figure import Figure

from composeui.core.view import ImageView, MainView, child, define_view


@define_view
class ReportMainView(MainView):
    logo: ImageView = child(ImageView, image=Path("logo.png"), description="The lab's logo")
    curve: ImageView = child(ImageView, description="Pressure over time")

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        figure = Figure(figsize=(6, 3))
        figure.add_subplot().plot([0, 1, 2], [3, 1, 2])
        self.curve.show_figure(figure)
```

| Qt | Textual without pixel graphics | Web |
| --- | --- | --- |
| ![Qt shows the Matplotlib curve for pressure over time](../images/guide/image-qt.png) | ![The terminal shows the description Pressure over time](../images/guide/image-textual.png) | ![The browser shows the same Matplotlib curve](../images/guide/image-web.png) |

Set `image` again to show another image. `show_figure` draws the figure once: call it again after
the figure changes. A file is read each time the image shows, so set `image` again after the file
changes.

- **Size.** An image shows at its own size, and shrinks to the width that it has. It keeps its
  proportions. `height` sets its height in pixels, and can make it grow.
- **Description.** `description` says what the image shows, for a screen reader. Without an image,
  or with one that the backend cannot draw, the view shows this text.
- **Saved state.** A study saves none of `image`, `height`, and `description`. A study can come
  from a user, so it must not name a file for the app to show. To show an image again after a
  study opens, set it in `MainView.loaded`.

Qt shows the image in a `QLabel`, and reads the types that its plugins have, such as PNG, JPEG, and
SVG. The web shows an `<img>` of PNG, JPEG, GIF, WebP, BMP, ICO, or SVG, and only the session that
shows the image can get it. It does not serve any other type of file, whatever its name.

Textual shows the `description`, unless all of these are true. Then it draws the image in pixels:

- The app has the `terminal-images` extra, which installs
  [`textual-image`](https://github.com/lnqs/textual-image).
- Python is 3.12 or later.
- The terminal supports Sixel or Kitty graphics. `textual-image` asks the terminal when the app
  starts.
- Pillow can read the image: an SVG shows its `description`.

The other terminals show the `description`. They show no image in characters, because a figure
is hard to read that way. For a chart in any terminal, use a [`ChartView`](charts.md).

[`src/examples/figureviewer.py`](../../src/examples/figureviewer.py) shows a logo from a file, and
a Matplotlib figure that a slider redraws in a [task](threads.md).

## Drawing

A `DrawingView` shows a diagram made of lines, shapes, and text. To update the diagram, set a
new `shapes` list. Each backend draws the shapes itself, without an image.

| Qt | Textual | Web |
| --- | --- | --- |
| ![A beam has a point load labeled F = 25 kN](../images/guide/drawing-qt.png) | ![Terminal characters draw the beam and its load](../images/guide/drawing-textual.png) | ![The web draws the same beam and load](../images/guide/drawing-web.png) |

```python
from composeui.core.view import (
    ArrowShape,
    DrawingView,
    LineShape,
    MainView,
    PolygonShape,
    TextAnchor,
    TextShape,
    child,
    define_view,
)


@define_view
class BeamMainView(MainView):
    app_title = "Beam"
    extension = ".beam"

    beam: DrawingView = child(
        DrawingView,
        bounds=(-1, -1, 11, 3),
        description="A beam with a point load",
        shapes=[
            LineShape((0, 0), (10, 0)),
            PolygonShape([(0, 0), (-0.3, -0.5), (0.3, -0.5)], fill=True),
            ArrowShape((4, 2), (4, 0), color="#dc2626"),
            TextShape((4, 2.4), "F = 25 kN", anchor=TextAnchor.MIDDLE),
        ],
    )
```

The shapes are drawn in order, the later ones on top. A point is an `(x, y)` pair:

| Shape | What it draws | Required | Optional |
| --- | --- | --- | --- |
| `LineShape` | A straight line | `start`, `end` | `color`, `style`, `weight` |
| `PolylineShape` | Connected lines that stay open | `points`, at least 2 | `color`, `style`, `weight` |
| `PolygonShape` | A closed shape through its points | `points`, at least 3 | `color`, `style`, `fill`, `fill_color`, `fill_pattern`, `weight` |
| `CircleShape` | A circle, with a radius in the coordinates of the drawing | `center`, `radius`, above 0 | `color`, `style`, `fill`, `fill_color`, `fill_pattern`, `weight` |
| `ArrowShape` | A straight line with a head at its end | `start`, `end`, which has the head | `color`, `style`, `weight` |
| `TextShape` | A text at a position | `position`, `text` | `color`, `anchor`, `role` |
| `DimensionShape` | A measurement: a line with a tick at each end and a label | `start`, `end`, `text` | `color`, `style`, `weight`, `role` |

- **`color`** is `#rrggbb`. Without a color, the shape has the theme's text color. A shape's
  `color` overrides the color of its role.
- **`fill`** gives the inside of a shape the shape's `color`, or its `fill_color` if you set one,
  such as a pale area in a dark outline.
- **`fill_pattern`** is a `FillPattern`: `SOLID` (the default), `HATCHED` (lines that rise to
  the right), `BACK_HATCHED` (lines that fall to the right), or `CROSS_HATCHED` (both). It applies
  only with `fill`. The lines of a hatch have the `fill_color`, or else the `color`. The shapes
  under a hatch show between its lines. To hatch a pale area, put a solid shape under a hatched
  one.
- **Shapes that share an edge,** such as the layers of a section, need one `color` for their
  lines. Give each shape its own `fill_color`. A line is centered on its shape's edge, so on a
  shared edge, the later shape's line covers the earlier shape's line. In two colors, one shape
  seems to step over the other. In one color, the shared edge is one line.
- **`style`** is a [`LineStyle`](charts.md#reference-lines).
- **`anchor`** is a `TextAnchor` (`START`, `MIDDLE`, or `END`). It says which part of the text
  stands at its position.
- **`weight`** is a `LineWeight` (`LIGHT`, `NORMAL`, or `HEAVY`). It says how heavy a line is.
- **`role`** is a [`TextRole`](#label), as on a label.
- **A `DimensionShape`** has a `LineWeight.LIGHT` line by default. Its label stands on the right
  of the line that goes from `start` to `end`, so it is below the line when `start` is on the
  left. On a sloped or vertical line, the text starts at the label's position and runs away from
  the line.
- **Invalid values.** A value that is not finite, a radius of 0 or less, a bad color, or too few
  points raise a `ValueError` when the app makes the shape.

The view has these fields:

- **`bounds`** is the area shown: `(x_min, y_min, x_max, y_max)`. Without it, the view fits the
  shapes. Set it when a shape moves, so that the scale stays the same. Each minimum must be
  below its maximum. The view shows only this area. A text that starts inside it can run past
  its edge.
- **`description`** says what the drawing shows, for a screen reader and for Textual. Without
  it, the text of the shapes is used.
- **`height`** is the height on screen, in pixels (a terminal row is about 16 pixels). Without
  it, Qt fills the room that the layout gives, Textual takes 16 rows, and the web is at most 288
  pixels high. On a narrow page, the web makes the drawing smaller than its height.

The y axis goes up, and both axes have one scale, so a circle stays round. When the view changes
size, these things keep their size on screen: a text, the width of the lines, the head of an
arrow, the ticks of a dimension, with the distance of its label from its line, and the lines of a
hatch, with the distance between them. A study saves the shapes and the bounds, but not the
`height`. A shape's text is the app's data: translate it before making the shape.

Qt paints the shapes on a `QWidget`, and the web shows them as SVG. Textual draws them with colored
braille characters. It writes the text over them, and the description on the last row. Textual
differs in five ways:

- **Each line is solid.** Textual ignores `style`.
- **A line's weight is its width or its look.** `HEAVY` is two dots wide. `LIGHT` is dimmed, as
  a terminal has nothing thinner than a dot.
- **A character has one color.** Where lines of two colors cross, the last shape's color shows.
  The dots of a hatch next to a line take the line's color: a thin hatched shape can show only
  its line's color.
- **A text does not cover another text.** Textual moves it to the nearest free row.
- **A hatch covers what is under it.** As a character has one color, Textual clears the dots
  between the lines of a hatch. A solid shape under a hatched one does not show.

## Console

A `ConsoleView` shows plain text that the app adds to as it comes, for example the output of a
solver that a [job](threads.md) runs. To show one message to the user, such as an error, use a
[log message](#log-message) instead.

| Qt | Textual | Web |
| --- | --- | --- |
| ![The completed solver output shows Step 1 and Done](../images/guide/console-qt.png) | ![The terminal console shows the same solver output](../images/guide/console-textual.png) | ![The browser console shows Step 1 and Done](../images/guide/console-web.png) |

Call `append` with the new text, such as the output of a program that the job reports as its
progress (see [Run an external program](threads.md#run-an-external-program)):

```python
import sys

from composeui.core.jobs import Job
from composeui.core.view import ConsoleView, MainView, child, define_view

SOLVER = "print('Step 1'); print('50%', end='\\r'); print('Done')"


def run_solver(job: Job[int, str], command: list[str]) -> int:
    return job.run_process(command, on_output=job.report_progress)


@define_view
class SolverView(MainView):
    output: ConsoleView = child(ConsoleView, max_lines=5_000)

    def run(self) -> None:
        self.output.clear()
        job = self.jobs.start(run_solver, [sys.executable, "-c", SOLVER])
        job.progress.connect(self.output.append)


main_view = SolverView()
main_view.run()
main_view.jobs.wait()  # Only for a main view with no toolkit.
assert main_view.output.text == "Step 1\nDone\n"
```

- **Lines.** "\n" ends a line. "\r" starts the line again: the next text replaces it, as a
  terminal shows a progress line. "\r\n" ends the line. `job.run_process` keeps each "\r" of
  the output.
- **The last lines.** The view keeps the last `max_lines` lines (10,000 by default) and drops
  the oldest. `lines` holds them, and `last_line` the line being written. `line_count` counts
  the lines ended since the view was built, the dropped ones too.
- **Replace and clear.** `text` holds the lines, then the line being written. Set it to
  replace them, or call `clear`.
- **The text as it is.** The view never reads the text as markup: a tag shows as text.
- **Scrolling.** The view scrolls to its end as text comes. When the user scrolls up to read,
  it stays there, until the user scrolls back to the end. A change of the console's size, such as
  with the window's, does not change whether it follows its end.
- **Height.** `height` sets the height of the text in pixels, such as
  `child(ConsoleView, height=480)`. Textual makes it a number of rows, of about 16 pixels each.
  Without a height, Qt and Textual give the text the height that the other views leave, and the
  web shows about 22 lines. A study never saves the height. To give the console the window's
  height on every backend, see
  [Fill the window's height](building-views.md#fill-the-windows-height).
- **Enlarge.** With `can_enlarge=True`, the user enlarges the console to the whole window to read
  a long text, then puts it back. The console goes on adding text meanwhile, and keeps its search.
  See [Enlarge a view](building-views.md#enlarge-a-view).
- **Show a line.** `show_line(number, level)` scrolls to a line and marks it across the
  console, in the theme's color of `level`: a `LogType`, `INFO` by default. Use it for a button
  such as "Go to the error":

  ```python
  from composeui.core.view import ConsoleView, LogType, find_in_lines

  output = ConsoleView()
  output.append("Step 1\nERROR: no convergence\nStep 2\n")
  (line, _start, _end), *_others = find_in_lines(output.lines, "error")
  output.show_line(output.first_line + line, LogType.ERROR)
  assert output.mark == (1, LogType.ERROR)
  ```

  - `number` counts the lines as `line_count` does. It goes from `first_line`, the oldest line
    kept, to `line_count`, the line being written. The line `first_line + i` is `lines[i]`.
    A line dropped already, or not written yet, raises `ValueError`.
  - The console then stops following its end, even when the line is in the last screen. It
    follows it again when the user scrolls back to the end.
  - The mark stays on its line as lines come. It goes when the line is dropped or the text is
    replaced. A new call moves it. `mark` holds the line and its level.
  - A session keeps the mark. The web scrolls to it again when the page loads again.
- **Show only some lines.** `line_filter` takes a line's text and tells whether the console
  shows the line, such as for a check box "Errors only". `None`, the default, shows all the
  lines:

  ```python
  from composeui.core.view import ConsoleView


  def is_error(line: str) -> bool:
      return line.startswith("ERROR")


  output = ConsoleView(line_filter=is_error)
  output.append("Step 1\nERROR: no convergence\nStep 2\n")
  assert [output.lines[number - output.first_line] for number in output.shown_numbers] == [
      "ERROR: no convergence"
  ]
  output.line_filter = None  # All the lines again.
  assert output.text == "Step 1\nERROR: no convergence\nStep 2\n"
  ```

  - The view keeps the lines that the filter hides, within `max_lines`. `lines`, `text`, and
    `line_count` hold all the lines. When the filter changes, the console shows the lines kept
    again, through the new filter.
  - The filter decides when a line ends, and for the line being written.
    `shown_numbers` holds the numbers of the lines kept that the console shows.
  - Search and Copy all take the lines shown. The file saved takes the whole text.
  - A line that `show_line` marks and the filter hides shows its mark when the filter shows the
    line.
  - A study never saves the filter.
- **Not study data.** The text is the app's output: a study never saves, loads, or resets it.
  A session keeps it, with its colors, when it's saved and opened again (see
  [Saving and loading state](building-views.md#saving-and-loading-state)).
- **Save or copy the output.** The user saves the text to a file, named `export_filename`
  (`output.txt` by default) at first, or copies the text shown to the clipboard. In code,
  `export_text(path)` writes it in UTF-8. The status bar says when it's saved, and a notification
  why it can't be.
  `texts["save"]` and `texts["copy"]` name the controls, "Save output" and "Copy all" by
  default.
- **Search the output.** The user searches the text: plain text, in any case. Every match is
  highlighted, the current one darker, and the count says which one it is: "2 of 5", or "No
  match" (`texts["matches"]` and `texts["no_match"]`). Typing shows the first match, and
  Enter the next. New lines keep the current match, or the next one if it went with the
  oldest lines. `find_in_lines` finds the matches as the search does.
- **Colors.** The view removes the escape sequences of a terminal from the text, such as
  the ANSI codes that color a solver's output: the text reads, searches, copies, and saves
  as plain text. With `ansi_colors`, the view shows the colors and the bold, italic, and
  underlined text that those codes ask for: 16, 256, or 24-bit colors. `line_styles` and
  `last_line_styles` give each line's styled parts, as `TextStyle`s.

  ```python
  from composeui.core.view import ConsoleView, TextStyle

  output = ConsoleView(ansi_colors=True)
  output.append("\x1b[1;31mFAILED\x1b[0m test_beam\n")
  assert output.text == "FAILED test_beam\n"  # the codes are gone from the text
  assert output.line_styles[0] == ((0, 6, TextStyle(foreground="#cd3131", is_bold=True)),)
  ```

The user selects and copies the text on each backend. What each backend shows:

- **Qt** shows a read-only `QPlainTextEdit` in a fixed-width font, and wraps a long line.
  - A "Save output…" button above the text opens a save dialog.
  - A "Copy all" button copies the text.
  - A search field above the text finds the matches. Shift+Enter shows the previous match, and
    Escape clears the field.
- **Textual** shows a `Log`, and scrolls sideways for a long line.
  - The key `s` saves the text. The footer shows the key while the console has the focus.
  - The key `c` copies the text through the terminal, which must allow it.
  - `/` shows a search field, and Escape hides it. `n` and `N` show the next and the previous
    match.
- **The web** shows a box of preformatted text, and wraps a long line. A change sends only the
  new lines.
  - A "Save output" link above the text downloads it.
  - A "Copy all" button copies the text. After a successful copy, it briefly shows "Copied"
    (`texts["copied"]`). To write to the clipboard, the web needs a secure page (HTTPS or
    `localhost`). If the clipboard is unavailable, the button selects the text for Ctrl+C.
    It also selects the text if the clipboard refuses the copy while the button has focus.
  - A search field above the text finds the matches. Shift+Enter shows the previous match.

## The File menu and picking a file

The standard File menu (`FileMenu`) provides study commands:

- **Qt and Textual:** New, Open, Save, Save As, and Exit. Save writes into the study's file.
  Save As asks for a file.
- **The web:** New, Open, and Save in the page header. Open uploads a study. Save downloads
  it instead of writing into the original file. There is no Save As or Exit.

| Qt | Textual | Web |
| --- | --- | --- |
| ![The File menu lists New, Open, Save, Save As, and Exit](../images/widgets/FileMenu-qt.png) | ![The footer lists the File menu keyboard shortcuts](../images/widgets/FileMenu-textual.png) | ![The page header holds New, Open, and Save buttons](../images/widgets/FileMenu-web.png) |

See [Saving and loading state](building-views.md#saving-and-loading-state) and
[Unsaved changes](building-views.md#unsaved-changes). To leave out the File menu, set
`has_file_menu = False` on the `MainView`.

A `PickFileAction` is a menu or toolbar action that picks a file for the app to read (not a
study). `extensions` names the types that it offers, for example
`{"Markdown": (".md",)}`. `file_picked` emits the path of the file. On the web, the browser
uploads the file. The path is then a copy, which is deleted once the callbacks have run.

[`src/examples/markdownviewer.py`](../../src/examples/markdownviewer.py) has no File menu. It
opens Markdown files with a [file path input](#file-path-input) instead of a
`PickFileAction`.
