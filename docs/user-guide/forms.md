# Forms

This page covers the fields of a form, and the checks of what the user enters. The
[first example](building-views.md) of "Building views" is a form with a check.

## Forms and their fields

A `FormView` shows its rows one above the other, with their labels aligned. A
`GroupFormView` is a form in a box with a `title`. It can be a row of another form. On the web, a
group puts its fields in as many columns as fit, each at least 11rem wide, and in one column on a
phone. To choose the columns, put the fields in a
[grid](laying-out-views.md#form-fields-in-a-narrow-panel).

| View | Web | Qt | Textual |
| --- | --- | --- | --- |
| Form | ![The pipe form has Name, Radius, Material, and Insulated fields](../images/guide/form-feedback-web.png) | ![The pipe form has Name, Radius, Material, and Insulated fields, on Qt](../images/guide/form-feedback-qt.png) | ![The pipe form has Name, Radius, Material, and Insulated fields, in a terminal](../images/guide/form-feedback-textual.png) |
| Group form | ![A group form titled Room details holds a name and a capacity](../images/widgets/GroupFormView-web.png) | ![A group form titled Room details holds a name and a capacity, on Qt](../images/widgets/GroupFormView-qt.png) | ![A group form titled Room details holds a name and a capacity, in a terminal](../images/widgets/GroupFormView-textual.png) |

Each field has two views:

| View | Shows | Example | On the web |
| --- | --- | --- | --- |
| `InputView` | Only the field, anywhere | A search field in a toolbar | ![A standalone text field](../images/widgets/InputView-web.png) |
| `FormInputView` | A row of a form: its `label`, if any, its field, and the message of its check | Most form fields | ![A text field with a Room details label](../images/widgets/FormInputView-web.png) |

On the web, a script of your own can
[draw the field of a row](javascript-widgets.md#draw-the-field-of-a-form-row) that ComposeUI lacks.

A row's `label` is one of these:

- **`None`, the default.** The row has no label. On Qt, its field takes the whole width of the
  form, for example a text area under a heading.
- **A text, such as `"Name"`.** The label shows before the field. An empty text `""` keeps the
  label's place: on Qt, the field lines up with the fields of the other rows.
- **A `FormLabel`, for a label with help.** `FormLabel("Name", help="As on the door")` shows
  a "?" button beside the label (see [Help on a form row](#help-on-a-form-row)). Help
  needs a label to show beside: a row without a label has no help.

Code can change `label` at any time, for example from `None` to a text.

The fields:

| Field | Its value | What the user does |
| --- | --- | --- |
| `InputView` | `text` | Types a line of text |
| `PasswordInputView` | `text`, which no study holds (see [Password](../widgets/text-number-and-date-fields.md#password)) | Types a text that dots replace |
| `TextAreaView` | `text`, with its lines (see [Text area](../widgets/text-number-and-date-fields.md#text-area)) | Types several lines of text |
| `FloatInputView` | `value`, a `float` or `None`, from `minimum` to `maximum`, with `decimals` and a [`unit`](#a-numbers-unit) (see [Decimal numbers](#decimal-numbers)) | Types a decimal number |
| `IntInputView` | `value`, an `int` or `None`, with a [`unit`](#a-numbers-unit) (see [Integer input](../widgets/text-number-and-date-fields.md#integer-input)) | Types a whole number |
| `ParsedInputView` | `value`, read from `text` by the app's `parse` (see [Text read by the app](../widgets/text-number-and-date-fields.md#text-read-by-the-app)) | Types a value in the app's format, such as "4 GB" |
| `DateInputView` | `value`, a `datetime.date` or `None` (see [Date input](../widgets/text-number-and-date-fields.md#date-input)) | Types or picks a date |
| `DateRangeInputView` | `value`, a pair of dates, either `None` (see [Date range](../widgets/text-number-and-date-fields.md#date-range)) | Types or picks the first and the last day |
| `FilePathInputView` | `text`, and `path` (see [File path input](../widgets/file-and-folder-paths.md#file-path-input)) | Types or picks a file |
| `FolderPathInputView` | `text`, and `path` (see [Folder path input](../widgets/file-and-folder-paths.md#folder-path-input)) | Types or picks a folder |
| `SavePathInputView` | `text`, and `path` (see [Save path input](../widgets/file-and-folder-paths.md#save-path-input)) | Types or picks a file to save |
| `CheckBoxView` | `is_checked`, with its `text` beside the box | Checks or unchecks the box (`toggled`) |
| `SwitchView` | `is_checked`, with its `text` beside the switch (see [Switch](../widgets/choices.md#switch)) | Turns the switch on or off (`toggled`) |
| `RadioGroupView` | `value`, one of `values` (see [Choices in a row or a column](#choices-in-a-row-or-a-column)) | Picks one of a few choices |
| `ComboBoxView` | `value`, one of `values` (see [Drop-down list with a search](../widgets/choices.md#drop-down-list-with-a-search)) | Picks one choice in a drop-down list |
| `CheckListView` | `selected`, some of `values` (see [Choices of several values](../widgets/choices.md#choices-of-several-values)) | Checks several choices in a list |
| `MultiComboBoxView` | `selected`, some of `values` | Checks several choices in a drop-down list |
| `SliderView` | `value`, from `minimum` to `maximum` by `step` (see [Slider](../widgets/text-number-and-date-fields.md#slider)) | Drags a handle |
| `FloatSliderView` | `value`, a decimal number from `minimum` to `maximum` by `step` (see [Decimal slider](../widgets/text-number-and-date-fields.md#decimal-slider)) | Drags a handle |
| `RangeSliderView` | `value`, a pair of ends from `minimum` to `maximum` by `step` (see [Range slider](../widgets/text-number-and-date-fields.md#range-slider)) | Drags two handles |
| `FloatRangeSliderView` | `value`, a pair of decimal ends | Drags two handles |
| `FileUploadView` | `files`, which the study does not save (see [File upload](../widgets/file-upload.md)) | Gives the app a file (`uploaded`) |

Each field has its row view, for example `FormFloatInputView`, or `FormDateInputView` for a
date. The [widget catalog](../widgets.md#form-rows) lists every row view.

A row shows in any view, such as a `SidebarView` or a `VerticalView`, as a form shows it:
its label, its field, and its message. A `FormView` adds what concerns its rows together:
on Qt, it lines up their labels, and its [checks](#check-a-form) compare their values.

A form shows its other views too, such as a table or a `HorizontalView` of buttons. Each one
shows in its place between the rows, as wide as the form. The checks of the form run on its
rows only.

- **The text fields** emit `text_edited` on each change that the user types, and
  [`editing_finished`](#the-end-of-an-edit) once the user is done with the field.
  `text_changed` also reports a path or a date that the user picks, and on Qt a step of the arrows
  of an `IntInputView`. Text or a value that code sets emits neither signal. A typed change also
  emits `text_changed`, and each callback gets the text typed. On Qt, an `IntInputView` emits
  `text_changed` only for a text that changes its `value`. A lone `-`, or a 0 typed before the
  number, emits `text_edited` only. A date field's `value` can still hold the last valid date, as
  the text typed may not be a date yet. The order of the two signals differs between the backends:
  do not rely on it.
- **On the web, `text_edited` and `text_changed` can skip texts.** A text, number or parsed field
  of one line sends each key at once, but one text at a time: while the app answers, the keys
  wait, and the last text goes next. A callback can then get `"a"` and `"abc"`, not `"ab"`. When
  the last answer took more than 100 ms, such as for a slow callback or a heavy page, the field
  waits until the user stops typing for 300 ms. A text area, a text editor, a date field and a
  path field always wait for that pause. Leaving the field, or an action such as a click, sends
  the text at once. Enter does too, except in a text area or a text editor, where it starts a new
  line.
- **A slow callback** of `text_edited` runs several times while the user types one word, and holds
  the page's other answers meanwhile. Connect it to `editing_finished` to run it once, or [run it
  in a task](tasks.md#run-the-latest-call-only).
- **A date range** has no text signals. `value_changed` gives the pair of dates, the start
  and the end, either one `None`.
- **A file upload** gives each file as an `UploadedFile`: its `name`, its `size`, and the
  `path` to read it from. The study does not save the file.
- **A check box** shows other views only while it is checked, with `shows`:
  `self.show_raw_data.shows(self.table)`. It sets their `is_visible` at once, and again
  each time the box changes: as the user clicks it, as code sets `is_checked`, and as a
  study opens or New starts one. It follows the box as a
  [reactive method](reactive-methods.md#helpers-that-follow-their-inputs) does: in a
  signal's callbacks, the views change once the callbacks are done.
- **A choice** maps each label to its value: `values = {"Steel": Material.STEEL}`. `value`
  is `None` or one of `values`. `value_changed` reports the user's choice. A `None` value
  selects nothing, unless `None` is one of `values`: then it selects that choice, such as
  the "All" of a filter, `{"All regions": None, "North": "north"}`.
- **A [`LabelView`](../widgets/basic-widgets.md#label)** shows read-only text, for example a result.
- **The [status bar](main-view.md#the-status-bar)** of the main view shows a short message, for
  example the result of a form. A [notification](main-view.md#notifications) shows an error above
  the page until the user closes it.

### The end of an edit

A text, number, date or path field emits `editing_finished` once after an edit: when the user
presses Enter, or leaves the field. The rule is the same on every backend:

- **An edit is needed.** A field that the user only visits does not emit it, also when the user
  presses Enter in it, and when code changed its text. To run a search again on the same text, give
  the user a button.
- **Any edit counts,** also a text typed then undone, and on Qt a step of the arrows of an
  `IntInputView`. On Textual, the same text typed over itself is not an edit.
- **In a text area or a text editor,** Enter starts a new line: only leaving the field ends
  the edit.
- **A date or a path picked with the field's button** is not an edit of the text. Connect a check of
  a date to `value_changed`, and a check of a path to `path_picked` too.

So a required field that the user passes over shows no error yet. Run
[the form's checks](#check-a-form) before the app acts on its values. A form dialog runs them on OK.

### Help on a form row

The help of a row says what to enter. Give the row a `FormLabel` with its `help` as `label`.
A "?" button beside the label shows it. A click, a tap, or the keyboard opens it. Textual
shows the help as a hint under the label.

```python
import composeui as cui


@cui.define_view
class RoomForm(cui.FormView):
    name: cui.FormInputView = cui.child(
        cui.FormInputView, label=cui.FormLabel("Room name", help="Use the name on the room's door.")
    )
```

The "?" button's name for screen readers is `help_button_text`, "Help" by default. A
`FormLabel` doesn't change: to change the help, give the row a new one. A row without help
takes its label as a text, such as `label="Room name"`.

| Web | Qt | Textual |
| --- | --- | --- |
| ![The help button reveals a hint beside the room name field](../images/guide/form-help-web.png) | ![A question mark beside the room name holds the hint, on Qt](../images/guide/form-help-qt.png) | ![The hint shows under the room name, in a terminal](../images/guide/form-help-textual.png) |

### Decimal numbers

In a `FloatInputView`, the user types a point or a comma for the decimals: "1.5" and "1,5" both give
1.5. The rule is the same on every backend and in every language of the system. When the user
presses Enter or leaves the field, a number typed with a comma shows with a point.

- **Thousands.** The field takes no separator of thousands: "1,500" gives 1.5, not 1500.
- **Exponents.** "2e-3" gives 0.002.
- **Text that isn't a number.** The field never gives the app "nan", "inf", a number with
  underscores, such as "1_000", or a number too large, such as "1e999": `value` is `None`. The
  text stays in the field, and the field [refuses it](#values-that-a-field-refuses). Qt lets the
  user type no letter but the "e" of an exponent. The app's code can still set `value` to
  `float("nan")` or `float("inf")`.
- **Another window.** The user can go to another window with a number half typed, such as "7e", and
  finish it once back: the field shows no message, and emits no `editing_finished` meanwhile. A
  `DateInputView` does the same on Textual and the web, and an `IntInputView` on the web.

### A number's unit

A `FloatInputView` or an `IntInputView` shows its `unit` in the field, at its right, such as
"MHz" or "°C". Their row views have it too:

```python
import composeui as cui


@cui.define_view
class AntennaForm(cui.FormView):
    frequency: cui.FormFloatInputView = cui.child(
        cui.FormFloatInputView, label="Frequency", unit="MHz", value=868.0
    )
    azimuth: cui.FormIntInputView = cui.child(
        cui.FormIntInputView, label="Azimuth", unit="°", minimum=0, maximum=359
    )
```

- **Not in the value.** The user types the number only. `value`, `text_changed` and
  `text_edited` never hold the unit.
- **Text of the app.** Mark the unit with `T("...")` to translate it. A study does not save
  `unit`. Code that changes it, for example after a choice between MHz and GHz, changes the
  text shown only: it does not convert `value`.
- **On each backend.** Qt and Textual draw the unit in the placeholder's color, against the
  field's right edge. On Qt, it shows before the arrows of an `IntInputView`'s spin box. The
  web shows it in the field's frame. On every backend, the text that the user types stops
  before the unit, and a click on the unit puts the focus in the field. On Qt and the web, a
  screen reader reads the unit as the field's description.
- **In a narrow field.** Textual keeps room for 5 characters of the number and the cursor. When
  they do not fit, it removes the field's margins. If they still do not fit, it hides the unit
  until the field is wider.

To read a value with its unit, such as "4 GB" or "4096 MB", use a
[`ParsedInputView`](../widgets/text-number-and-date-fields.md#text-read-by-the-app).

### Choices in a row or a column

A `RadioGroupView` and a `CheckListView` lay out their choices as their `orientation` says:
`Orientation.HORIZONTAL` puts them side by side, and `Orientation.VERTICAL` one above the other.
Their row views have it too:

```python
import composeui as cui


@cui.define_view
class MeshForm(cui.VerticalView):
    element: cui.FormRadioGroupView[str] = cui.child(
        cui.FormRadioGroupView,
        label="Element",
        values={"Linear": "linear", "Quadratic": "quadratic"},
        value="linear",
        orientation=cui.Orientation.VERTICAL,
    )
    groups: cui.FormCheckListView[str] = cui.child(
        cui.FormCheckListView,
        label="Groups",
        values={"Inlet": "inlet", "Outlet": "outlet", "Wall": "wall"},
        orientation=cui.Orientation.HORIZONTAL,
    )
```

- **The defaults.** A radio group is side by side, and a check list one above the other.
- **Side by side.** The choices wrap onto the next line when the row is full, on every backend.
  A check list keeps its search field and its check-all box above its choices.
- **In code.** Code can change `orientation` at any time: the choices move, and the user's choice
  stays. A study does not save `orientation`.
- **On each backend.** Qt and the web lay out the same boxes either way. Textual shows a
  `RadioSet` either way, and a check list side by side as `Checkbox`es instead of its
  `SelectionList`.

## Check a form

A check is a function without arguments. It returns an error message, or `None` when the
value is good:

- **A row's own check.** `row.set_validator(check, *signals)` runs `check` each time one of
  the signals emits, and shows its message under the row's field. It does not run at once:
  call `run_validator()` to show the error before the first edit. A check on `editing_finished`
  runs only [after an edit](#the-end-of-an-edit), so not on a required field left empty.
- **A check of several rows.** `form.add_validator(check, *signals, rows=(...))` checks the
  values of several rows together. The form shows the messages of the failing checks at its
  end, and marks the fields of `rows` as invalid.
- **Before an action.** `form.check()` runs every check of the form and its nested forms
  now, also of the rows inside its other views, such as tabs or a column. Then
  `form.is_valid` tells whether they all pass.
- **The field's own check.** A number, date or parsed field checks its text without a check of the
  app's: see [Values that a field refuses](#values-that-a-field-refuses).

| Web | Qt | Textual |
| --- | --- | --- |
| ![The Name field in the pipe form shows A name is required](../images/guide/form-feedback-web.png) | ![The Name field in the pipe form shows A name is required, on Qt](../images/guide/form-feedback-qt.png) | ![The Name field in the pipe form shows A name is required, in a terminal](../images/guide/form-feedback-textual.png) |

In a [form dialog](../widgets/dialogs.md#form-dialogs), OK stays disabled while a
check fails, or while a field refuses its value.
[`src/examples/heatsink/study.py`](../../src/examples/heatsink/study.py) checks the
range of each field, and has two checks of several rows: the fins fit on the base, and the
component fits on it.

### Values that a field refuses

A number or date field refuses a value out of its `minimum` and `maximum`, and a text that isn't a
number or a date. A `ParsedInputView` refuses a text that its `parse` can't read. The rule is the
same on every backend: the text stays in the field, the field shows as invalid, and the message of
its form row says why.

```python
import composeui as cui


@cui.define_view
class FinsForm(cui.FormView):
    count: cui.FormIntInputView = cui.child(
        cui.FormIntInputView, label="Fins", minimum=5, maximum=200, value=7
    )
    gap: cui.FormFloatInputView = cui.child(
        cui.FormFloatInputView,
        label="Gap",
        minimum=0.5,
        invalid_text="Leave at least {minimum} mm for the air",
    )


form = FinsForm()
form.count.value = 3
print(form.count.log_message)  # At least 5
print(form.is_valid)  # False
form.count.value = 6
print(form.is_valid)  # True
form.gap.value = 0.2
print(form.gap.log_message)  # Leave at least 0.5 mm for the air
```

- **When.** The message shows once the user presses Enter or leaves the field, not while they type.
  The message goes as soon as the value is good. When code sets the value or a limit, the message
  follows at once.
- **What the app gets.** `value` is the number or the date typed, also out of the limits: read
  `form.is_valid` before the app uses it. For a text that can't be read, `value` is `None`. A date
  field keeps its last date until the user has finished.
- **The message.** ComposeUI writes it in the main view's language, such as "At least 5" or "Not a
  date". The row's `invalid_text` replaces it, for each reason that the field has to refuse its
  value. It can hold `{minimum}` and `{maximum}`: another name in braces raises a `ValueError`. Mark
  it with `T("...")` to translate it.
- **With a check of the app's.** The row's own check comes first, once it has run. The field's
  message shows while that check gives none.
- **An empty field** is not refused: add a check for a required one.
- **A hidden or disabled row** doesn't make the form fail, as the user can't change its value.
  A hidden row doesn't show its message either.
- **Outside a form row,** such as in an `IntInputView`, the field shows as invalid without a
  message. Use the row view, such as `FormIntInputView`, to say why.
- **In a study.** A study saves the value, not the message. A value out of the limits shows its
  message as the study opens.
- **With an `attrs` validator.** A subclass of a field's view can declare the field again with one,
  such as `value: Optional[int] = attrs.field(default=80, validator=attrs.validators.ge(10))` in a
  subclass of `IntInputView`. The view then never holds a refused
  value: the widget shows the last good one again, and the log has the error, but the user gets no
  message. A text being typed stays until the user leaves the field or presses Enter. Prefer
  `minimum`, `maximum` or a check, which tell the user what is wrong.
