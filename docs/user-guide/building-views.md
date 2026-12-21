# Building views

This page covers how to define views, lay them out, check forms, structure an app, and save
its state. The first example is a small form, with its layout and its checks:

```python
import enum
from typing import Optional

import composeui as cui


class Material(enum.Enum):
    STEEL = "Steel"
    COPPER = "Copper"


@cui.define_view
class NameRow(cui.FormInputView):
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.set_validator(self._check_name, self.text_edited)
        self.run_validator()  # shows the error before the first edit

    def _check_name(self) -> Optional[str]:
        return "A name is required" if self.text == "" else None


@cui.define_view
class PipeForm(cui.FormView):
    name: NameRow = cui.child(NameRow, label="Name")
    radius: cui.FormFloatInputView = cui.child(cui.FormFloatInputView, label="Radius", minimum=0)
    material: cui.FormComboBoxView[Material] = cui.child(
        cui.FormComboBoxView,
        label="Material",
        values={material.value: material for material in Material},
        value=Material.STEEL,
    )
    insulated: cui.FormCheckBoxView = cui.child(cui.FormCheckBoxView, label="Insulated")


@cui.define_view
class FormButtons(cui.HorizontalView):
    align = cui.Align.END

    validate: cui.ButtonView = cui.child(cui.ButtonView, text="Validate")


@cui.define_view
class PipeMainView(cui.MainView):
    app_title = "Pipes"
    extension = ".pipe"

    form: PipeForm = cui.child(PipeForm)
    buttons: FormButtons = cui.child(FormButtons)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.buttons.validate.clicked.connect(self._validate)

    def _validate(self) -> None:
        self.form.check()
        if self.form.is_valid:
            self.status_bar.show_message(f"{self.form.name.text} is valid")


if __name__ == "__main__":
    cui.run(PipeMainView)
```

Save it as `pipes.py`, and run it:

```bash
composeui run pipes.py
```

Then open http://127.0.0.1:8000 in a browser. The app reloads each time that you save the file.
With the extra of another [backend](running-the-app.md#backends), add `--backend qt` or
`--backend textual`.

## Define a view

- **`@define_view` makes an `attrs` class of a view.** A field set with a view is a child
  view. A field set with a plain value, such as `text` or `value`, is state that the
  renderer shows. The fields are keyword-only.
- **A class variable configures the class,** such as `app_title`, `extension`, or `align`.
  It is not a field, so the state does not save it.
- **`__attrs_post_init__` wires the view once it is built.** Call
  `super().__attrs_post_init__()` first, then set values and connect signals.
- **`T("...")` and `self.tr("...")` mark a text for translation.** Later examples of this
  guide write their text so, for example `cui.Column("radius", cui.T("Radius"))`. Until the
  app has catalogs, the text shows as written. See
  [Translating the app](translation.md).

## Child views

`child` declares a view inside another view. Each view builds its own child views:

- `cui.child(PipeForm)` builds the view with its defaults.
- `cui.child(cui.FormInputView, label="Name")` builds it with these fields. Each view gets
  its own copy of the arguments, so a list among them is never shared.

Use the arguments of `child` to set a few fields where the view is declared. Use a subclass with
an `__attrs_post_init__`, as `NameRow` does, when the view also needs code: signals, checks,
or text built from other fields.

To give the field metadata too, such as its share of a [row](#lay-out-views), pass `child` to the
`field` of `attrs`: `attrs.field(default=cui.child(PipeForm), metadata={cui.STRETCH: 3})`.

A field that is not a view, such as a signal of your own or a list, takes `Factory` from `attrs`:
`names: list[str] = Factory(list)`. [Structure an app](#structure-an-app) shows one for a signal.

A subclass gives a field of its base another default by declaring the field again, such as
a table's [`row_menu`](tables.md#a-menu-on-each-row):
`row_menu: Optional[cui.Menu] = cui.child(StudyMenu)`. The field keeps the checks, hooks, converter,
and tags of the base's field, such as the [`OMIT`](#what-a-session-keeps) tag, or a hook
that freezes the field once the view is built:

- **A tag** that the new declaration gives is added to the base's. To remove a tag such as
  `OMIT`, set it to `False`: `metadata={OMIT: False}`.
- **A check** (`validator`) that it gives runs after the base's. The base's check always runs.
- **A hook** (`on_setattr`) or a converter that it gives replaces the base's.
- **The field keeps its place** among the base's fields. A page shows a view field declared
  again where the base shows it, and Open sets a table's `selection_mode` before the
  `selected_rows` that it limits.

## Lay out views

- **A main view, a page, and a form put their view fields one above the other,** in the
  order of the fields.
- **A `HorizontalView` puts its view fields side by side.** Each field takes a share of the width,
  from its `STRETCH` metadata:
  `attrs.field(default=cui.child(cui.TableView), metadata={cui.STRETCH: 3})`. A button keeps the
  width of its text (`default_stretch = 0`). When no view takes a share, `align` packs them at the
  start, the middle (`Align.CENTER`), or the end of the row, and the views that don't fit the row
  go on the next line, for example a row of buttons on a phone. When a view takes a share, a row
  narrower than 42rem stacks its views on the web.
- **A view shorter than its row sits at the row's top.** Set
  `vertical_align = Align.CENTER` to put it in the middle of the row's height, for example a
  line of text beside a button, or `Align.END` to put it at the bottom. On the web, the
  views that a narrow row stacks stay at the column's left.
- **A `VerticalView` puts its view fields one above the other,** for a column in a
  `HorizontalView`, for example a table above its buttons.
- **A `GridView` puts each view field in a cell.** `grid_cell` gives the cell, the view,
  and the view's fields, as `child` does: `grid_cell((1, 0), ButtonView, text="Add")`. To
  span cells, give a `GridPosition`:
  `grid_cell(GridPosition(1, 0, column_span=2), TableView, headers=["Name"])`. A field that
  needs other metadata sets its cell itself: `metadata={GRID_POSITION: (1, 0)}`.

| Row | Column | Grid |
| --- | --- | --- |
| ![Apply and Reset sit in one row](../images/widgets/HorizontalView-web.png) | ![A room name and its Inspect button sit in one column](../images/widgets/VerticalView-qt.png) | ![Room and capacity labels align with their input fields](../images/widgets/GridView-web.png) |

For panes that the user resizes, see [Resizable panes](organizing-the-window.md#resizable-panes).

### Frame a layout

Set `frame=Frame(title=...)` on a `VerticalView`, `HorizontalView`, or `GridView` to draw a
border around its content. Use `Frame()` for a border without a title, or leave out `frame`
for no border.

| Qt | Textual | Web |
| --- | --- | --- |
| ![The Results frame contains the No results yet label](../images/guide/frame-qt.png) | ![The terminal border labels the Results group](../images/guide/frame-textual.png) | ![The Results legend labels the No results yet content](../images/guide/frame-web.png) |

```python
import composeui as cui


@cui.define_view
class ResultsView(cui.VerticalView):
    summary: cui.LabelView = cui.child(cui.LabelView, text=cui.T("No results yet"))


@cui.define_view
class ReportView(cui.MainView):
    results: ResultsView = cui.child(ResultsView, frame=cui.Frame(title=cui.T("Results")))
```

Set the frame when you build the layout. A [study](core-concepts.md#studies) does not save or
restore it. A title marked
with `T(...)` follows the app's language.

Give the frame a `Tone` to tint its border and its background with a color of the theme, for
example around an error and a button that goes to it in the log:

```python
import composeui as cui


@cui.define_view
class ErrorView(cui.VerticalView):
    message: cui.LabelView = cui.child(cui.LabelView, text="The solver stopped at step 12.")
    show_log: cui.ButtonView = cui.child(cui.ButtonView, text="Show in the log")


@cui.define_view
class RunMainView(cui.MainView):
    error: ErrorView = cui.child(
        ErrorView, frame=cui.Frame(title=cui.T("Error"), tone=cui.Tone.ERROR)
    )
```

The tones are `NEUTRAL` (gray), `INFO`, `SUCCESS`, `WARNING`, and `ERROR`, as for a table
cell's [badge](tables.md#how-cells-and-headers-look). The views inside the frame keep their own
colors, and so does a frame inside it. The tint follows the theme and its light or dark scheme.
To show a tone only while it applies, such as an error, set the layout's `is_visible` to `False`
the rest of the time.

`Frame(card=True)` marks the frame as a card, such as for the sections of a page that has no
card around its content (see
[Sections without a page card](organizing-the-window.md#sections-without-a-page-card)). On the
web, the page and its boxes are on one surface, and a card is drawn as any other frame: to give
cards a look of their own, select `[data-cui-card]` in a
[web stylesheet](running-the-app.md#change-the-look-of-the-web-app). Qt and Textual draw a card
frame as any other frame.

Qt uses a `QGroupBox`. Textual draws a border with the title on its top edge. The web uses a
`<fieldset>` with a `<legend>` for the title. On the web, grids and rows with stretch stack
when the width inside the frame is less than 42rem. To change the web border,
select `[data-cui-frame]` in a [web stylesheet](running-the-app.md#change-the-look-of-the-web-app).

With a tone, the frame's border is the tone's color, and its background a tenth of it over the
page's, on Qt and the web. `NEUTRAL` takes the theme's gray colors on the web, and on Qt the
text's color, faint. Qt draws the frame with a stylesheet, with its title above the border as
the style draws a plain frame's. Textual has no info color: `INFO` takes the theme's primary
color, and each background the color's muted variant (`$error-muted`).

The theme's colors change the tones on each backend (see
[Give the app its own colors](running-the-app.md#give-the-app-its-own-colors)). To change one
tone only, select it in the app's stylesheets:

- **Qt:** `QGroupBox[cuiTone="neutral"] { background-color: #eef2ff; }` in a
  [`QtStyle` stylesheet](running-the-app.md#change-the-look-of-the-qt-app).
- **The web:** `[data-cui-tone="neutral"] { background-color: #eef2ff; }` in a
  [web stylesheet](running-the-app.md#change-the-look-of-the-web-app).

The tone's name is in lowercase: `neutral`, `info`, `success`, `warning`, or `error`. Textual
has no stylesheet of the app's.

### Fill the window's height

Give a view field the `FILL` metadata to make the view take the height that the other views
leave in the window. Only the view scrolls, not the page, for example a solver's log under its
buttons:

```python
import attrs

import composeui as cui


@cui.define_view
class RunView(cui.MainView):
    run: cui.ButtonView = cui.child(cui.ButtonView, text="Run")
    log: cui.ConsoleView = attrs.field(
        default=cui.child(cui.ConsoleView), metadata={cui.FILL: True}
    )
```

- **Where.** `FILL` applies to a field of a main view, a page, a tab, or a `VerticalView`, at
  most one per column. In a `HorizontalView`, it applies to each field that fills the row. The
  other views keep their own heights.
- **Which views.** A `ConsoleView`, a `TextEditorView`, a `MeshView`, an `ImageView`, a
  `SplitterView`, a `TabView`, a `VerticalView`, or a `HorizontalView` where a view takes a
  share of the width. Another view, or a second `FILL` in the same column, raises a `TypeError`
  when the view is shown.
- **Its height.** The view gives up its own `height`. An image grows to the height, in its
  proportions.
- **Panes and tabs.** The panes of a `SplitterView` that fills are as tall as it. On Qt and the
  web, a view of this list in a pane fills its pane. In a `TabView` that fills, a tab's field
  with `FILL` fills the tab.
- **Rows and columns.** A `HorizontalView` or a `VerticalView` passes its height on only when
  its own field has `FILL`, down to the view that fills. In a row that fills, each view with
  `FILL` is as tall as the row. A row or a column that doesn't fill ignores the `FILL` of its
  views.
- **A short window.** Under a least height (16rem on the web, 8 rows on Textual), the view keeps
  it, and the page scrolls.
- **A least height of the app's.** Give a `Fill` in place of `True`, for example for a log that
  needs more lines: `metadata={FILL: Fill(minimum_height=600)}`. The view is then never shorter
  than 600 pixels. This height is the whole view's, with a console's search bar. Textual shows a
  row for 16 pixels. In a shorter window, the page scrolls. On Textual, when the view is in tabs,
  a row, or a column, these scroll.

Qt gives the view the column's spare height, and Textual the rows that are left. The web makes
each element from the window down to the view a column that grows. On the web, a row that fills
and stacks on a narrow screen keeps at least 16rem for each view that fills, and the page
scrolls.

For example, a list of runs beside the chosen run, whose log fills the window under the run's
outcome:

```python
import attrs

import composeui as cui


@cui.define_view
class ChosenRun(cui.VerticalView):
    outcome: cui.LabelView = cui.child(cui.LabelView, text="Finished")
    log: cui.ConsoleView = attrs.field(
        default=cui.child(cui.ConsoleView), metadata={cui.FILL: True}
    )


@cui.define_view
class RunsRow(cui.HorizontalView):
    runs: cui.TableView = cui.child(cui.TableView, headers=["Run"])
    run: ChosenRun = attrs.field(default=cui.child(ChosenRun), metadata={cui.FILL: True})


@cui.define_view
class RunsView(cui.MainView):
    row: RunsRow = attrs.field(default=cui.child(RunsRow), metadata={cui.FILL: True})
```

### Enlarge a view

Set `can_enlarge=True` to let the user enlarge a view to the whole window, then put it back,
for example a chart to read its points:

```python
import composeui as cui


@cui.define_view
class ResultsView(cui.MainView):
    table: cui.TableView = cui.child(cui.TableView, headers=["Run", "Status"])
    chart: cui.ChartView = cui.child(cui.ChartView, title="Pressure", can_enlarge=True)
```

- **Which views.** A `ChartView`, a `PieChartView`, a `HeatmapView`, a `TableView`, a
  `SourceTableView`, an `ImageView`, a `MapView`, a `MeshView`, a `ConsoleView`, and a
  `TextEditorView` (`EnlargeMixin`).
- **The same view.** The enlarged view is the view itself, not a copy: its signals and its
  changes go on as before, for example a table's search or a chart's new points.
- **Back in its place.** Escape, or the same button (the same key on Textual), puts the view
  back. The other views keep their places, and the page keeps its scroll position. The view
  also goes back when its page or its tab changes, when it or a view around it is hidden, and
  when `can_enlarge` becomes false.
- **Escape in a field.** Escape goes first to the field that has the focus, such as a table's
  search, which empties its text. In a text editor, a second Escape puts the view back.
- **In a dialog.** Escape puts a view enlarged in a dialog back first. The dialog stays open, also
  at an Escape in a field of the view, and closes at an Escape once the view is in its place.
- **Texts.** `enlarge_text` and `restore_text` name the button, "Enlarge" and "Restore" by
  default, which are translated like the other texts of ComposeUI. A study does not save
  `can_enlarge`, nor whether a view is enlarged.

Qt shows an icon button at the view's top right corner, or beside the other buttons of a mesh view,
a console, or a text editor. It hides the other views of the window while the view is enlarged. It
puts the view back when the view, or a view around it, is disabled, for example by a job: Qt
disables the button and Escape with the view. Textual has no button: when the view, or a widget in
it, has the focus, the `f` key enlarges it, and the footer shows the key. A field that types the
key, such as a text editor's text, keeps it. Textual shows no map or mesh view. The web shows an
"Enlarge" button in the view's header, and draws the view over the whole window. The focus stays in
the enlarged view: Tab past its last control goes to its first, and Shift+Tab back to its last.
Drawn again while a dialog is open over it, the view goes back to its place, under the dialog.

## Tooltips

Set `tooltip` to explain a view while the pointer rests on it, for example what a button does:

```python
import composeui as cui


@cui.define_view
class SolverView(cui.MainView):
    mesh_size: cui.FormFloatInputView = cui.child(
        cui.FormFloatInputView, label="Mesh size", tooltip="The length of an element's edge"
    )
    run: cui.ButtonView = cui.child(
        cui.ButtonView, text="Run", tooltip="Run the solver on the mesh"
    )
```

- **Every view.** `tooltip` is a field of each view, empty by default. Set it again to change
  the text that shows. An empty text shows no tooltip.
- **Containers.** The tooltip of a row, a column or a form shows over the views in it that have
  none of their own, on Qt and the web.
- **Form rows.** A form row's tooltip shows on its field, not on its label. For a longer text,
  give the row's label a help, which every backend shows (see
  [Forms and their fields](#forms-and-their-fields)).
- **Actions.** A toolbar's action shows its tooltip on its button. On the web, its shortcut
  follows, as in "Run the solver (Alt+Shift+R)".
- **Texts.** Mark the text with `T("...")` to translate it. A study does not save `tooltip`.

Qt shows the widget's own tooltip. Textual shows a tooltip under the mouse only, and none for a
dialog. The web gives the view's element a `title`, which the browser shows and which a screen
reader reads as the view's description. The tooltip of a main view or of a `Menu` shows nowhere.

## Forms and their fields

A `FormView` shows its rows one above the other, with their labels aligned. A
`GroupFormView` is a form in a box with a `title`. It can be a row of another form, as the
main pipe and the incident pipe are in `pipeform.py`.

| Form | Group form |
| --- | --- |
| ![The pipe form has Name, Radius, Material, and Insulated fields](../images/guide/form-feedback-web.png) | ![The pipe form example groups the main and incident pipe dimensions](../images/pipeform-web.png) |

Each field has two views:

| View | Shows | Example | On the web |
| --- | --- | --- | --- |
| `InputView` | Only the field, anywhere | A search field in a toolbar | ![A standalone text field](../images/widgets/InputView-web.png) |
| `FormInputView` | A row of a form: its `label`, if any, its field, and the message of its check | Most form fields | ![A text field with a Room details label](../images/widgets/FormInputView-web.png) |

A row's `label` is one of these:

- **`None`, the default.** The row has no label. On Qt, its field takes the whole width of the
  form, for example a text area under a heading.
- **A text, such as `"Name"`.** The label shows before the field. An empty text `""` keeps the
  label's place: on Qt, the field lines up with the fields of the other rows.
- **A `FormLabel`, for a label with help.** `FormLabel("Name", help="As on the door")` shows
  a "?" button beside the label (see [Help on a form row](widgets.md#help-on-a-form-row)). Help
  needs a label to show beside: a row without a label has no help.

Code can change `label` at any time, for example from `None` to a text.

The fields:

| Field | Its value | What the user does |
| --- | --- | --- |
| `InputView` | `text` | Types a line of text |
| `TextAreaView` | `text`, with its lines (see [Text area](widgets.md#text-area)) | Types several lines of text |
| `FloatInputView` | `value`, a `float` or `None`, from `minimum` to `maximum`, with `decimals` and a [`unit`](#a-numbers-unit) | Types a decimal number |
| `IntInputView` | `value`, an `int` or `None`, with a [`unit`](#a-numbers-unit) (see [Integer input](widgets.md#integer-input)) | Types a whole number |
| `ParsedInputView` | `value`, read from `text` by the app's `parse` (see [Text read by the app](widgets.md#text-read-by-the-app)) | Types a value in the app's format, such as "4 GB" |
| `DateInputView` | `value`, a `datetime.date` or `None` (see [Date input](widgets.md#date-input)) | Types or picks a date |
| `DateRangeInputView` | `value`, a pair of dates, either `None` (see [Date range](widgets.md#date-range)) | Types or picks the first and the last day |
| `FilePathInputView` | `text`, and `path` (see [File path input](widgets.md#file-path-input)) | Types or picks a file |
| `FolderPathInputView` | `text`, and `path` (see [Folder path input](widgets.md#folder-path-input)) | Types or picks a folder |
| `SavePathInputView` | `text`, and `path` (see [Save path input](widgets.md#save-path-input)) | Types or picks a file to save |
| `CheckBoxView` | `is_checked`, with its `text` beside the box | Checks or unchecks the box (`toggled`) |
| `SwitchView` | `is_checked`, with its `text` beside the switch (see [Switch](widgets.md#switch)) | Turns the switch on or off (`toggled`) |
| `RadioGroupView` | `value`, one of `values` (see [Choices in a row or a column](#choices-in-a-row-or-a-column)) | Picks one of a few choices |
| `ComboBoxView` | `value`, one of `values` (see [Drop-down list with a search](widgets.md#drop-down-list-with-a-search)) | Picks one choice in a drop-down list |
| `CheckListView` | `selected`, some of `values` (see [Choices of several values](widgets.md#choices-of-several-values)) | Checks several choices in a list |
| `MultiComboBoxView` | `selected`, some of `values` | Checks several choices in a drop-down list |
| `SliderView` | `value`, from `minimum` to `maximum` by `step` (see [Slider](widgets.md#slider)) | Drags a handle |
| `FloatSliderView` | `value`, a decimal number from `minimum` to `maximum` by `step` (see [Decimal slider](widgets.md#decimal-slider)) | Drags a handle |
| `RangeSliderView` | `value`, a pair of ends from `minimum` to `maximum` by `step` (see [Range slider](widgets.md#range-slider)) | Drags two handles |
| `FloatRangeSliderView` | `value`, a pair of decimal ends | Drags two handles |
| `FileUploadView` | `files`, which the study does not save (see [File upload](widgets.md#file-upload)) | Gives the app a file (`uploaded`) |

Each field has its row view, for example `FormFloatInputView`, or `FormDateInputView` for a
date. The [widget catalog](../widgets.md#form-rows) lists every row view.

A row shows in any view, such as a `SidebarView` or a `VerticalView`, as a form shows it:
its label, its field, and its message. A `FormView` adds what concerns its rows together:
on Qt, it lines up their labels, and its [checks](#check-a-form) compare their values.

A form shows its other views too, such as a table or a `HorizontalView` of buttons. Each one
shows in its place between the rows, as wide as the form. The checks of the form run on its
rows only.

- **The text fields** emit `text_edited` on each change that the user types, and
  `editing_finished` when the user is done with the field, for example on Enter, or as a
  text area loses the focus. `text_changed` also reports a path or a date that the user
  picks. Text or a value that code sets emits neither signal. A typed change also emits
  `text_changed`, and each callback gets the text typed. On Qt, an `IntInputView` emits
  `text_changed` only for text that it takes: a lone `-` emits `text_edited` only. A date
  field's `value` can still hold the last valid date, as the text typed may not be a date
  yet. The order of the two signals differs between the backends: do not rely on it. On the
  web, `text_edited` waits until the user stops typing for 300 ms, or leaves the field. A
  callback can then get `"abc"` only, not `"a"` and `"ab"` before it.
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
- **A [`LabelView`](widgets.md#label)** shows read-only text, for example a result.
- **The [status bar](#the-status-bar)** of the main view shows a short message, for
  example the result of a form. A [notification](#notifications) shows an error above the
  page until the user closes it.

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
[`ParsedInputView`](widgets.md#text-read-by-the-app).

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
  call `run_validator()` to show the error before the first edit.
- **A check of several rows.** `form.add_validator(check, *signals, rows=(...))` checks the
  values of several rows together. The form shows the messages of the failing checks at its
  end, and marks the fields of `rows` as invalid.
- **Before an action.** `form.check()` runs every check of the form and its nested forms
  now, also of the rows inside its other views, such as tabs or a column. Then
  `form.is_valid` tells whether they all pass.
- **Bounds are not checks.** The `minimum` and `maximum` of a `FloatInputView` do not make
  a check: `form.check()` does not refuse a value out of them, such as a radius of `-1`.
  Each backend treats such text differently while the user types:
  - Qt refuses some of it, such as a minus sign when `minimum` is 0, but not a number
    over `maximum`.
  - Textual shows the field as invalid, without a message.
  - The web takes it as typed.

  To refuse the value on every backend, add a check with `set_validator`, as `NameRow`
  does.

![The Name field in the pipe form shows A name is required](../images/guide/form-feedback-web.png)

In a [form dialog](organizing-the-window.md#form-dialogs), OK stays disabled while a check fails.
[`src/examples/pipeform.py`](../../src/examples/pipeform.py) checks its name field, and has two
checks of several rows.

## Compose views from mixins

You can compose a view by mixing traits. For example, `FormFloatInputView` combines
`FormRowView` and `FloatInputMixin`. The mixins of `composeui.core.view` are the building
blocks, such as `InputMixin`, `FloatInputMixin`, `CheckBoxMixin`, and `TableMixin`. The
[API reference](../api/view.md) lists them all.

Larger views have sections of their own:

- `PageView` and `Router` for an app split into [pages](organizing-the-window.md#pages).
- `TabView` for [tabs](organizing-the-window.md#tabs).
- `SplitterView` for [resizable panes](organizing-the-window.md#resizable-panes).
- `ToolBar` for a [toolbar](organizing-the-window.md#toolbars), and `Ribbon` for a
  [ribbon](organizing-the-window.md#ribbon) of tabs.
- `DialogView` for [dialogs](organizing-the-window.md#dialogs).
- `SidebarView` for a [sidebar](organizing-the-window.md#sidebar).
- `ListView` for [a list of views](organizing-the-window.md#a-list-of-views), and `Menu` for
  [menus](organizing-the-window.md#menus).
- `TableView`, `RecordTableView`, and `SourceTableView` for [tables](tables.md).
- `ChartView` for [charts](charts.md), `PieChartView` for [pie charts](charts.md#pie-charts),
  `HeatmapView` for [heatmaps](charts.md#heatmaps), `MapView` for [maps](maps.md), and
  `MeshView` for [3D meshes](meshes.md).
- `DrawingView` for a [diagram of shapes](widgets.md#drawing).

## The main view

A subclass of `MainView` is the app. Its class variables configure it:

- **`app_title`** is the name of the app, in the title of the window.
- **`extension`** is the file type of its studies, for example `".pipe"`.
- **`has_file_menu = False`** leaves out the File menu, for an app without studies (see
  [The File menu and picking a file](widgets.md#the-file-menu-and-picking-a-file)).
- **`app_icon`** is the icon of the app (see [The app's icon](#the-apps-icon)).
- **`width`** sets the default width of the web content, also in an app without pages
  (see [Page width](organizing-the-window.md#page-width)). Qt and Textual ignore it.
- **`translations_dir`** is the folder of its catalogs (see
  [Translating the app](translation.md)).

Its view fields are the content of the window, one above the other. Its `status_bar` shows
short messages, its `notification` an error until the user closes it, and its `jobs`
[run work in threads](threads.md).

A dashboard's main view, `DashboardView`, is wide and has no File menu: see
[Dashboards from a dataframe](dashboards.md#a-dashboards-main-view).

### The status bar

The `status_bar` of the main view, a `StatusBar`, is a line at the bottom of the window. It shows
a short message to the user, for example "Saved":

```python
main_view.status_bar.show_message("Saved")
```

| Qt | Textual | Web |
| --- | --- | --- |
| ![Saved appears at the bottom of the window](../images/guide/status-qt.png) | ![The terminal status bar shows Saved](../images/guide/status-textual.png) | ![The web status bar shows Saved](../images/guide/status-web.png) |

- **The message goes after `timeout` seconds,** 3 by default. With a `timeout` of 0, it
  stays until the next message, or until `clear_message()`.
- **A new message replaces the previous one,** and its timeout starts again.
- **`message`** holds the message shown, or `""`. It is not part of a study: New and Open
  clear the message shown, and an autosave restored, a web session woken from disk, or a
  reload starts with no message. Show a message about the study opened from a callback of
  `loaded` (see [React to New, Open and a restore](#react-to-new-open-and-a-restore)): it runs
  after each New, Open and restore. A [reactive method](reactive-methods.md) shows its message
  only when a value that it reads changes with the study.

ComposeUI writes in the status bar too, for example when a file is saved or a table is
exported. It shows a failure in a [notification](#notifications). Qt shows a `QStatusBar`,
Textual a line at the bottom of the screen, and the web a footer at the bottom of the page. On
the web, the page clears the message itself after its timeout.

### Status bar zones

A zone is a view that stays in the status bar, on the right of the message: the state of the app,
the date of the last run, or the progress of a computation. The view fields of a `StatusZones`
are the zones, in the order of the fields. Make it a field of the main view, as a `ToolBar`:

```python
import composeui as cui


@cui.define_view
class RunZones(cui.StatusZones):
    state: cui.LabelView = cui.child(cui.LabelView, text="● Ready", role=cui.TextRole.SUCCESS)
    last_run: cui.LabelView = cui.child(cui.LabelView, text="No run yet", role=cui.TextRole.MUTED)
    progress: cui.ProgressBarView = cui.child(cui.ProgressBarView)


@cui.define_view
class RunView(cui.MainView):
    zones: RunZones = cui.child(RunZones)


main_view = RunView()
main_view.zones.last_run.text = "Last run: 12:03"
main_view.zones.progress.value = 40
main_view.status_bar.show_message("Saved")  # the zones stay shown
```

| Qt | Textual | Web |
| --- | --- | --- |
| ![The status bar shows Saved on the left, and a state, a date and a progress bar on the right](../images/guide/status-zones-qt.png) | ![The terminal status bar shows Saved, then a state, a date and a progress bar](../images/guide/status-zones-textual.png) | ![The web status bar shows Saved on the left, and a state, a date and a progress bar on the right](../images/guide/status-zones-web.png) |

- **The views to use.** The bar is one line: use a `LabelView` or a `ProgressBarView`. The
  `role` of a label gives its color. Set `is_visible` to `False` to hide a zone, such as the
  progress bar between two runs.
- **A zone is not part of a study.** It shows what the app does now: a change of a zone is not an
  unsaved change, and New and Open leave the zones as they are. An autosave restored starts with
  the zones as the code builds them. A reload and a web session woken from disk too, except a
  zone's progress bar, which the session keeps. To show a
  zone about the study opened, set it in a callback of `loaded`
  (see [React to New, Open and a restore](#react-to-new-open-and-a-restore)).
- **A value that changes on its own,** such as the memory used or the duration of a run: measure it
  in a task that [repeats](threads.md#repeat-a-task), and set the zone in its `finished` callback.
  The web also shows the change then.
- **On a narrow screen,** the web moves the zones to a second line when they don't fit beside the
  message. Textual keeps the bar on one line: it cuts a long message, then the last zones.

On the web, a screen reader reads out each message, but not the changes of the zones.

### Notifications

`notify` shows a message above the page, with its severity, a `LogType`, in the main view's
`notification`, a `NotificationBar`. Use it for a message that the user must not miss, such as
why a file can't be saved:

```python
import composeui as cui

main_view.notify("Can't save to study.pipe: the disk is full.", cui.LogType.ERROR)
```

![An error notification says the disk is full](../images/guide/notification-web.png)

- **A warning or an error stays** until the user closes it, the next message replaces it, or
  the app calls `main_view.clear_notification()`.
- **An information goes after `timeout` seconds,** 5 by default (`notification.timeout`). Its
  kind is `LogType.INFO`, the default of `notify`. With a `timeout` of 0, it stays too.
- **One message at a time.** A new message replaces the previous one. The same message again
  starts its timeout again.
- **The user closes it** with the button at its end. Then `notification.closed` emits. It never
  emits when the app clears the message.
- **`notification.message` and `notification.kind`** hold the message shown, or `""`, and its
  kind.
- **Not study data.** A study never saves the notification. New and Open keep it, except the warning
  of the values that Open left out (see [Versions of the state](#versions-of-the-state)), which they
  clear, and so does a Save into the file that Open left them out of. A notification doesn't count
  as an [unsaved change](#unsaved-changes). A web session saved to disk while idle, and a
  [reload](running-the-app.md#reloading-the-app-on-a-change) after a change of the code, show none,
  except a warning of the values that they leave out.

ComposeUI shows its own failures and warnings this way, for example when a study fails to open or
leaves values out, a table refuses an edit, or the model refuses a change (`refusing`). Open's
warning comes after `loaded`, so it replaces a message that a callback of `loaded` shows. Qt shows a
tinted line with an icon of its kind above the pages, Textual a bordered line above the content,
outside its scrolling, and the web an alert above the page's views, kept in view below the header as
the page scrolls. The web reads an error or a warning out at once to a screen reader, and an
information when the reader is idle.
[`src/examples/markdownviewer.py`](../../src/examples/markdownviewer.py) says in a notification why
a file can't be read.

### System notifications

`notify_system` shows a message as `notify` does. When the app's window or tab isn't the one in
front, the system also shows it. Use it for what the user waits for in another window, such as
the end of a long run:

```python
import composeui as cui

main_view.notify_system("Run 12 failed: no licence left.", cui.LogType.ERROR, title="Runs")
```

- **The bar shows it too,** with the rules of `notify`. The user sees it on coming back.
- **The title** is the app's title (`main_view.title`) when `title` is empty.
- **The same message again goes to the system again,** for example when a second run ends with
  the same text.
- **`main_view.system_notifications`** says whether the system shows them, a
  `NotificationPermission`: `GRANTED`, `DENIED`, `ASK` or `UNAVAILABLE`. Qt knows it once the
  window is made, the web once the page has loaded. Until then, and on Textual, it is
  `UNAVAILABLE`.

Qt shows the message in the system's notification area, with an icon of its kind. The icon stays
in the area until the app is in front again. A click on the message brings the window back, when
the desktop reports the click. The taskbar also shows that the window wants the user. A desktop
without a notification area, such as GNOME without an extension, shows only that:
`system_notifications` is then `UNAVAILABLE`.
Textual rings the terminal's bell when the terminal reports that it doesn't have the focus.

The web shows the browser's notification once the user allows it. A browser can refuse to ask
without a recent click, so ask from a button's callback with `ask_system_notifications`. The page
reports the permission as it loads and after the user's answer, each time with
`notification.permission_changed`. A change in the browser's settings shows at the page's next
load:

```python
import composeui as cui


@cui.define_view
class RunsMainView(cui.MainView):
    app_title = "Runs"

    allow: cui.ButtonView = cui.child(cui.ButtonView, text="Allow notifications", is_visible=False)


def build_main_view() -> RunsMainView:
    main_view = RunsMainView()
    main_view.allow.clicked.connect(main_view.ask_system_notifications)

    def show_allow(permission: cui.NotificationPermission) -> None:
        main_view.allow.is_visible = permission == cui.NotificationPermission.ASK

    main_view.notification.permission_changed.connect(show_allow)
    return main_view
```

A page served over plain HTTP, except on `localhost`, has no notifications: the browser gives them
only to a secure page. `system_notifications` is then `UNAVAILABLE`. A background tab gets the
message from the jobs' poller, which the browser can slow down to once a minute. When several
system messages come between two polls, the tab shows only the last one.

### The app's icon

A `MainView` shows its `app_icon`, an image file, as the app's icon. The default is
ComposeUI's icon. Set your own in the subclass, or set `None` for no icon:

```python
from pathlib import Path

import composeui as cui


@cui.define_view
class PipeMainView(cui.MainView):
    app_title = "Pipe Form"
    app_icon = Path(__file__).parent / "images" / "pipe.svg"
```

- **Qt** shows it as the window's icon.
- **The web** shows it in the browser tab and in the page's header, before the title.
  Without an icon, the header shows the first letter of the title in a badge.
- **Textual** shows no icon.

![The default ComposeUI icon appears beside the title in the browser header](../images/widgets/MainView-web.png)

### Command-line options of your own

A `MainView` adds command-line options with its `add_arguments` classmethod. It gets their
values in `apply_arguments`, once it is wired. On the web, this happens for every session.

```python
import argparse
from pathlib import Path

import composeui as cui


@cui.define_view
class MarkdownMainView(cui.MainView):
    document: cui.MarkdownView = cui.child(cui.MarkdownView, text="Give a file with --markdown.")

    @classmethod
    def add_arguments(cls, parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--markdown", type=Path, metavar="FILE", help="Show the Markdown FILE.")

    def apply_arguments(self, args: argparse.Namespace) -> None:
        if args.markdown is not None:
            self.document.text = args.markdown.read_text(encoding="utf-8")
```

[`src/examples/markdownviewer.py`](../../src/examples/markdownviewer.py) adds `--markdown`.

## Structure an app

Split a larger app into components: views that each do one part of the work, such as a
search bar or a history. Each component wires its own views. The main view connects the
components:

```python
from attrs import Factory

import composeui as cui


@cui.define_view
class SearchBar(cui.HorizontalView):
    query: cui.InputView = cui.child(cui.InputView, placeholder="Search...")
    search: cui.ButtonView = cui.child(cui.ButtonView, text="Search", is_enabled=False)
    searched: cui.Signal[str] = Factory(cui.Signal[str])

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.query.text_edited.connect(self._on_query_edited)
        self.search.clicked.connect(self._on_search_clicked)

    def _on_query_edited(self, text: str) -> None:
        self.search.is_enabled = text != ""

    def _on_search_clicked(self) -> None:
        self.searched.emit(self.query.text)


@cui.define_view
class LastSearch(cui.LabelView):
    def show_search(self, query: str) -> None:
        self.text = f"Last search: {query}"


@cui.define_view
class SearchMainView(cui.MainView):
    app_title = "Search"
    has_file_menu = False

    search_bar: SearchBar = cui.child(SearchBar)
    last_search: LastSearch = cui.child(LastSearch, text="No search yet")

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.search_bar.searched.connect(self.last_search.show_search)


if __name__ == "__main__":
    cui.run(SearchMainView)
```

- **A component owns its views and their callbacks.** It connects the signals of its views
  and sets their validators in its `__attrs_post_init__`. For example, `SearchBar` enables
  its button when the query has text. Keep in the component the state that only it reads.
- **A component tells the app with a signal of its own,** a `Signal` field such as
  `searched`. The component then needs no other component. The state does not save a
  signal.
- **The main view connects the components** and does the work of the whole app: the
  callback of `loaded`, the menus, the toolbars, the dialogs, and the work that reads
  several components. It does not hold the callback of each button.
- **A callback that reaches another component asks for `main_view`** (see
  [Signals inject arguments](core-concepts.md#signals-inject-arguments)). Never keep a parent
  or another component in a view field: the app reads each view field as a child view, and
  a view that holds its parent makes the app loop forever as it starts.
- **Keep the state in the views and in the model,** not in a module or class variable. On
  the web, each session builds its own main view, but all the users share a module or class
  variable.
- **Keep the data and the slow work out of the views.** Do not import a view in the
  [model](sqlite-model.md) or in the functions of the [jobs](threads.md).
- **Define each view at module level,** not in a function. With
  `from __future__ import annotations`, `attrs` and `cattrs` read the types of the fields
  from the module. A large component can have its own module. Call `run` in the program's
  module, under `if __name__ == "__main__":`.

Split by the work that a component does, not by its number of lines. When a callback of the
main view only calls a method of a component, move the connection into the component too.
To test a component alone, see [Test a component](testing.md#test-a-component).

## Saving and loading state

Save and Open in the File menu save and open the study, in a file with the `extension` of the main
view. On Qt and Textual, Save writes into the file that the study was opened from or saved to, and
asks for a file only the first time. When another app changed that file since, Save asks before it
replaces it. Save also asks before it replaces a file that Open left values out of (see
[Versions of the state](#versions-of-the-state)). Save As always asks for a file. On the web, Save
downloads the study instead, and the File menu has no Save As. `-f FILE` on the command line
opens a study at the start. Without a model, the study holds the state of the views. A model can
add its data to the study (see [A SQLite model](sqlite-model.md)).

`MainView.save_state(path)` writes the state of the whole view tree as JSON, with `cattrs`,
and `MainView.load_state(path)` reads it back. They skip the `Signal` and `Renderer` fields.
A load changes the views in place, so the renderers and the signal connections stay.

The `CONVERTER` of the views writes a `datetime.date` or a `datetime.datetime` as ISO 8601
text. A datetime keeps its UTC offset and its microseconds. A field of these types needs no
hook of its own.

### What a study leaves out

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

- **Navigation:** the [page](organizing-the-window.md#pages) and the
  [tab](organizing-the-window.md#tabs) shown, and an open
  [dialog](organizing-the-window.md#dialogs).
- **Layout:** the sizes of [resizable panes](organizing-the-window.md#resizable-panes), whether
  the [sidebar](organizing-the-window.md#sidebar) is retracted, and whether an
  [expander](widgets.md#expander) is open.
- **The app's setup:** class variables, and what the app's code gives the views:
  - the minimum size of the window (`minimum_width`, `minimum_height`), and the `timeout` of
    the status bar's messages;
  - the `icon`, `shortcut`, `is_checkable` and `data` of an
    [action](organizing-the-window.md#toolbars). A study saves whether it is checked;
  - the `variant` of a [button](widgets.md#buttons), and whether a
    [dialog's button](organizing-the-window.md#buttons-and-checks-of-a-dialog) closes the
    dialog or checks it first;
  - the `is_filled` of a [slider](widgets.md#slider), the `decimals` of a decimal number field
    (`FloatInputView`), the `extensions` and `has_reload` of a
    [file path input](widgets.md#file-path-input), the `route` and `query` of a
    [link](organizing-the-window.md#links-between-pages), and the `delta_format` and `better` of
    a [metric](widgets.md#metric);
  - the `cell_widgets` and `cell_styles` of a [table](tables.md#a-table-of-records). A study
    saves a table's `selection_mode`, and for a `TableView` its `sortable_columns` and
    `filterable_columns`: Open leaves out the selection, the sort and the filters that no
    longer fit them (see [Versions of the state](#versions-of-the-state)). A table of records
    takes these columns from its `columns`, not from the study.

  The `header_groups` and `row_headers` of a table are `UI_TEXT`: New sets them back.
- **What the app shows now:** the `value` and `maximum` of a
  [progress bar](widgets.md#progress-bar), the `badge` of a [tab](organizing-the-window.md#tabs)
  or of a [page](organizing-the-window.md#pages), and a `NotificationBar` that the app adds to a
  view of its own. They are `UI_TEXT`: Open keeps them, and New sets them back, except a page's
  badge, which New keeps. For the main view's notification, see [Notifications](#notifications).
- **What a task sets:** whether the views of
  [`Task.disables` and `Task.cancel_with`](threads.md#disable-views-while-a-task-runs) are
  enabled. A [`DownloadView`](widgets.md#download) with `in_job` or `enabled_if` is such a
  view. New and Open end the run, and the task sets them again. A study saves the `is_enabled` of
  the other views. Whether the views of [`Task.show_state`](threads.md#show-a-tasks-state) are
  visible is saved, but a change of it is no unsaved change.
- **The `icon` of a [tree node](widgets.md#tree):** a study holds the nodes, but not their
  icons. Open replaces the nodes, so they show no icon. Set the icons again in a callback of
  `loaded`. New sets the nodes back, with their icons.
- **What the app gives again:** the source and the rows of a
  [large table](tables.md#a-large-table), and the views of a
  [list of views](organizing-the-window.md#a-list-of-views), which belong to the model.
- **The language** shown, which the main view or `--language` sets.
- **The message of the [status bar](#the-status-bar),** a passing message: New and Open
  clear it.
- **The [zones](#status-bar-zones) of the status bar,** which show what the app does now: New and
  Open leave them as they are.

### What a session keeps

A session keeps some of what a study leaves out, as it's saved and opened again: on a
[reload](running-the-app.md#reloading-the-app-on-a-change), and on the web while it's idle
(`session_idle`, see
[Keep sessions on disk](running-the-app.md#keep-sessions-on-disk)):

- **Where the user is:** the tab shown, the sizes of the panes, whether the sidebar is retracted
  and an expander open, the text typed in the search of a check list or a multi-combobox, a
  chart's `region` and `drag_mode`, and the files of an [upload view](widgets.md#file-upload).
  These fields are tagged `SESSION`, with `OMIT`. The session sets them after `loaded`: the
  user's place wins over what a callback of `loaded` sets.
- **What the app shows now:** the progress bars, and the badges of tabs and pages. These fields
  are tagged `SESSION`, with `UI_TEXT`. The session sets them before `loaded`: a callback of
  `loaded` that shows them again from the data, which may have changed meanwhile, wins.
- **The text of a [console](widgets.md#console),** with its colors.

It keeps no notification, which would come back without the timer that removes it, and none of
the app's setup, which the app's code gives again: a change of the code shows at the next
reload. It keeps nothing in the views of a
[list of views](organizing-the-window.md#a-list-of-views). Tag a field of your own views for
where the user is rather than their data:
`attrs.field(default=0, metadata={OMIT: True, SESSION: True})`. For what the app shows now, such
as a count of its own: `attrs.field(default=0, metadata={UI_TEXT: True, SESSION: True})`.

### React to New, Open and a restore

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
[Command-line options of your own](#command-line-options-of-your-own)).

A callback of `loaded`, or the model's `loaded`, that raises leaves the study open, after New,
Open, and a restore of the [unsaved work](#autosave). Its error goes where a callback's error
goes, such as `sys.excepthook` on Qt. Open never shows it as a file that can't open: an error of
a study that doesn't fit (`InvalidStateError`) from the callback comes as the cause of a
`RuntimeError`. A [reload](running-the-app.md#reloading-the-app-on-a-change) and a web session
that wakes log the error and go on, also one of `session_restored`.

When a session opens again where the user left it, the session first sets what the app showed,
such as the progress bars and the badges. Then the main view emits `loaded`. Then the session
sets where the user is, and the main view emits `session_restored`. This happens on a
[reload](running-the-app.md#reloading-the-app-on-a-change), and when a web session comes back
from disk: after `session_idle`, or after a restart with `session_folder`.
`state_filepath` is set again before `session_restored` too. Connect `session_restored` to give
again what depends on where the user was, such as a file that the user had opened, kept in a
`SESSION` field. The main view never emits it after New or Open, nor when the saved session no
longer fits the app and is dropped.

### A main view with arguments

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

### Unsaved changes

New, Open and Exit ask before they lose the changes of the study: "The study has unsaved
changes. Discard them?", with Discard and Cancel. Cancel leaves the study as it is. The changes
are those since the study was last saved, opened, or started. An app without a File menu
(`has_file_menu = False`) never asks about changes, as the user can't save.

A change is what Save would write differently: a field of the study, or the model's data. A
field changed back to its saved value is no change. UI text, a dialog, a notification, and the tab
shown are not changes (see the list above). The status bar's message and zones are not changes
either.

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
  [Ask before a calculation is stopped](threads.md#ask-before-a-calculation-is-stopped)).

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

### Autosave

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
  its `save_data`, on the main thread: at each autosave, unless the model changes its
  `data_version`.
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

### Versions of the state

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

Open logs each value that it leaves out. After `loaded`, it shows a warning in the
[notification bar](#notifications) with their count, such as "Opened study.pipe, but 1 value no
longer fits this version of the app and was left out. Save under another name to keep the
original file." On the web, where Save downloads the study, the warning ends after "left out".
The warning stays until the user closes it, or until the next New or Open.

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
