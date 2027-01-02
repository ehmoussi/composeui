# Laying out views

This page covers how to place views in rows, columns, and grids, how to frame them, and how much
room they take. To split the window into pages, see
[Organizing the window](../widgets/organizing-the-window.md), and into tabs or panes,
[Tabs, panes, and a list of views](../widgets/tabs-and-panes.md).

## Rows, columns, and grids

- **A main view, a page, and a form put their view fields one above the other,** in the
  order of the fields.
- **A `HorizontalView` puts its view fields side by side.** Each field takes a share of the width,
  from its `stretch`: `cui.field(cui.TableView, stretch=3)` (see
  [Child views](building-views.md#child-views)). A button keeps the
  width of its text (`default_stretch = 0`). On Textual, a `ComboBoxView` with `stretch=0` is as
  wide as its longest choice, and a `MultiComboBoxView` as its open list, also while it is closed.
  Both are at most as wide as their row, and keep these widths directly in a column with
  `stretch=0`. When no view takes a share, `align` packs them at the start, the middle
  (`Align.CENTER`), or the end of the row, and the views that don't fit the row go on the next line,
  for example a row of buttons on a phone. When a view takes a share, a row narrower than 42rem
  stacks its views on the web, unless it holds only [form fields](#form-fields-in-a-narrow-panel).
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

| Layout | Web | Qt | Textual |
| --- | --- | --- | --- |
| Row | ![Apply and Reset sit in one row](../images/widgets/HorizontalView-web.png) | ![Apply and Reset sit in one row, on Qt](../images/widgets/HorizontalView-qt.png) | ![Apply and Reset sit in one row, in a terminal](../images/widgets/HorizontalView-textual.png) |
| Column | ![A room name and its Inspect button sit in one column](../images/widgets/VerticalView-web.png) | ![A room name and its Inspect button sit in one column, on Qt](../images/widgets/VerticalView-qt.png) | ![A room name and its Inspect button sit in one column, in a terminal](../images/widgets/VerticalView-textual.png) |
| Grid | ![Room and capacity labels align with their input fields](../images/widgets/GridView-web.png) | ![Room and capacity labels align with their input fields, on Qt](../images/widgets/GridView-qt.png) | ![Room and capacity labels align with their input fields, in a terminal](../images/widgets/GridView-textual.png) |

For panes that the user resizes, see
[Resizable panes](../widgets/tabs-and-panes.md#resizable-panes).

### Form fields in a narrow panel

On the web, a grid, or a row where a view takes a share, stacks its views in one column when it is
narrower than 42rem (672 pixels). It does so on a phone and in a panel of a large screen. A table
or a chart then stays wide enough to read.

A grid or a row that holds only form fields, such as `FormFloatInputView`, needs less room. Below
42rem, it puts its fields in as many columns as fit, each at least 11rem wide (176 pixels), and
never more columns than its own. For example, this grid of four columns puts its fields in two
columns in a panel of 450 pixels beside a chart, and in one column on a phone, in the page's card:

```python
import composeui as cui


@cui.define_view
class Dimensions(cui.GridView):
    width: cui.FormFloatInputView = cui.grid_cell(
        (0, 0), cui.FormFloatInputView, label="Width (mm)", value=60
    )
    depth: cui.FormFloatInputView = cui.grid_cell(
        (0, 1), cui.FormFloatInputView, label="Depth (mm)", value=60
    )
    height: cui.FormFloatInputView = cui.grid_cell(
        (0, 2), cui.FormFloatInputView, label="Height (mm)", value=30
    )
    power: cui.FormFloatInputView = cui.grid_cell(
        (0, 3), cui.FormFloatInputView, label="Power (W)", value=60
    )
```

- **The order.** While a grid is narrower than 42rem, its fields follow each other row by row, and
  its spans and empty cells don't apply. A grid of two or three columns puts each field in its cell
  as soon as its columns all fit. From 42rem, every grid does. A row puts as many fields on each
  line as fit, and gives them their shares from 42rem.
- **A hidden field.** It leaves its place to the fields after it. Once a grid puts each field in its
  cell, the hidden field's cell stays empty.
- **A wide field.** A `FormDateRangeInputView`, a `FormFileUploadView` with a `drop_area`, and a
  field that spans all the columns take a line of their own. A grid that holds one of the first two
  keeps its cells only from 42rem.
- **Any other view.** A button, a label, a table, or a form in the grid or the row makes it stack
  in one column. Put it outside the grid of fields.
- **A group.** A [`GroupFormView`](forms.md#forms-and-their-fields) also puts its fields in as many
  columns as fit, at any width, in a box with a title.

Qt and Textual keep the columns of a grid and a row at any width.

## Frame a layout

Set `frame=Frame(title=...)` on a `VerticalView`, `HorizontalView`, or `GridView` to draw a
border around its content. Use `Frame()` for a border without a title, or leave out `frame`
for no border.

| Web | Qt | Textual |
| --- | --- | --- |
| ![The Results legend labels the No results yet content](../images/guide/frame-web.png) | ![The Results frame contains the No results yet label](../images/guide/frame-qt.png) | ![The terminal border labels the Results group](../images/guide/frame-textual.png) |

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

The tones are `NEUTRAL` (gray), `INFO`, `SUCCESS`, `WARNING`, and `ERROR`, as for a table cell's
[badge](../widgets/tables.md#how-cells-and-headers-look). The views inside the frame keep their own
colors, and so does a frame inside it. The tint follows the theme and its light or dark scheme. To
show a tone only while it applies, such as an error, set the layout's `is_visible` to `False` the
rest of the time.

`Frame(card=True)` marks the frame as a card, such as for the sections of a page that has no card
around its content (see
[Sections without a page card](../widgets/organizing-the-window.md#sections-without-a-page-card)).
On the web, the page and its boxes are on one surface, and a card is drawn as any other frame: to
give cards a look of their own, select `[data-cui-card]` in a
[web stylesheet](apps-look.md#change-the-look-of-the-web-app). Qt and Textual draw a card
frame as any other frame.

Qt uses a `QGroupBox`. Textual draws a border with the title on its top edge. The web uses a
`<fieldset>` with a `<legend>` for the title. On the web, grids and rows with stretch stack
when the width inside the frame is less than 42rem, except those of
[form fields](#form-fields-in-a-narrow-panel). To change the web border,
select `[data-cui-frame]` in a [web stylesheet](apps-look.md#change-the-look-of-the-web-app).

With a tone, the frame's border is the tone's color, and its background a tenth of it over the
page's, on Qt and the web. `NEUTRAL` takes the theme's gray colors on the web, and on Qt the
text's color, faint. Qt draws the frame with a stylesheet, with its title above the border as
the style draws a plain frame's. On Textual, the background is the color's muted variant
(`$error-muted`), and `base_300` for `NEUTRAL`.

The theme's colors change the tones on each backend (see
[Give the app its own colors](apps-look.md#give-the-app-its-own-colors)). To change one
tone only, select it in the app's stylesheets:

- **Qt:** `QGroupBox[cuiTone="neutral"] { background-color: #eef2ff; }` in a
  [`QtStyle` stylesheet](apps-look.md#change-the-look-of-the-qt-app).
- **The web:** `[data-cui-tone="neutral"] { background-color: #eef2ff; }` in a
  [web stylesheet](apps-look.md#change-the-look-of-the-web-app).

The tone's name is in lowercase: `neutral`, `info`, `success`, `warning`, or `error`. Textual
has no stylesheet of the app's.

## Fill the window's height

Declare a view with `fill=True` to make it take the height that the other views
leave in the window. Only the view scrolls, not the page, for example a solver's log under its
buttons:

```python
import composeui as cui


@cui.define_view
class RunView(cui.MainView):
    run: cui.ButtonView = cui.child(cui.ButtonView, text="Run")
    log: cui.ConsoleView = cui.field(cui.ConsoleView, fill=True)
```

- **Where.** `fill` applies to a field of a main view, a page, a tab, or a `VerticalView`, at
  most one per column. In a `HorizontalView`, it applies to each field that fills the row. The
  other views keep their own heights.
- **Which views.** A `ConsoleView`, a `TextEditorView`, a `MeshView`, an `ImageView`, a
  `SplitterView`, a `TabView`, a `VerticalView`, or a `HorizontalView` where a view takes a
  share of the width. Another view, or a second `fill` in the same column, raises a `TypeError`
  when the view is shown.
- **Its height.** The view gives up its own `height`. An image grows to the height, in its
  proportions.
- **Panes and tabs.** The panes of a `SplitterView` that fills are as tall as it. On Qt and the
  web, a view of this list in a pane fills its pane. In a `TabView` that fills, a tab's field
  with `fill` fills the tab.
- **Rows and columns.** A `HorizontalView` or a `VerticalView` passes its height on only when
  its own field has `fill`, down to the view that fills. In a row that fills, each view with
  `fill` is as tall as the row. A row or a column that doesn't fill ignores the `fill` of its
  views.
- **A short window.** Under a least height (16rem on the web, 8 rows on Textual), the view keeps
  it, and the page scrolls.
- **A least height of the app's.** Give a `Fill` in place of `True`, for example for a log that
  needs more lines: `cui.field(cui.ConsoleView, fill=cui.Fill(minimum_height=600))`. The view is
  then never shorter than 600 pixels. This height is the whole view's, with a console's search
  bar. Textual shows a row for 16 pixels. In a shorter window, the page scrolls. On Textual, when
  the view is in tabs, a row, or a column, these scroll.

Qt gives the view the column's spare height, and Textual the rows that are left. The web makes
each element from the window down to the view a column that grows. On the web, a row that fills
and stacks on a narrow screen keeps at least 16rem for each view that fills, and the page
scrolls.

For example, a list of runs beside the chosen run, whose log fills the window under the run's
outcome:

```python
import composeui as cui


@cui.define_view
class ChosenRun(cui.VerticalView):
    outcome: cui.LabelView = cui.child(cui.LabelView, text="Finished")
    log: cui.ConsoleView = cui.field(cui.ConsoleView, fill=True)


@cui.define_view
class RunsRow(cui.HorizontalView):
    runs: cui.TableView = cui.child(cui.TableView, headers=["Run"])
    run: ChosenRun = cui.field(ChosenRun, fill=True)


@cui.define_view
class RunsView(cui.MainView):
    row: RunsRow = cui.field(RunsRow, fill=True)
```

## Enlarge a view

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
