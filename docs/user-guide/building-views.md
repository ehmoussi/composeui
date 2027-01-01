# Building views

This page covers how to define views, compose them, and structure an app. The first example is a
small form, with its layout and its checks:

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

[Laying out views](laying-out-views.md) explains the row of the button, and [Forms](forms.md) the
fields and the check of the name. [The main view](main-view.md) explains `app_title`, `extension`,
and the status bar.

## Define a view

- **`@define_view` makes an `attrs` class of a view.** A field set with a view is a child
  view. A plain field of a ComposeUI view, such as `text` or `value`, is state that the
  renderer shows. The fields are keyword-only.
- **A plain field that you add holds data of your own.** No widget shows it by itself. See
  [Data of a view](#data-of-a-view).
- **A class variable configures the class,** such as `app_title`, `extension`, or `align`.
  It is not a field, so the state does not save it.
- **`__attrs_post_init__` wires the view once it is built.** Call
  `super().__attrs_post_init__()` first, then set values and connect signals.
- **`T("...")` and `self.tr("...")` mark a text for translation.** Later examples of this
  guide write their text so, for example `cui.Column("radius", cui.T("Radius"))`. Until the
  app has catalogs, the text shows as written. See
  [Translating the app](translation.md).

### Change a default in a subclass

To give a field of a view another default, declare the field again in a subclass, with its type:

```python
from typing import Optional

import composeui as cui


@cui.define_view
class AgeInput(cui.IntInputView):
    maximum: Optional[int] = 120


print(AgeInput().maximum)  # 120
```

- **Without the type,** `maximum = 120` raises a `TypeError` as Python reads the class. The message
  gives the type to write. A method or a property with the name of a field raises it too.
- **Without `@cui.define_view`,** a class that gives its fields a default raises a `TypeError` when
  the app builds the view.
- **A class variable needs no type.** It is not a field: each view of the class has the same value.
  Examples are the `app_title` of a main view, the `route` and `width` of a page, and the
  `align` of a row.

## Data of a view

A view can keep data that no widget shows, such as a count or the id of the record being edited.
Declare it as a field, and change it as any other field. A
[reactive method](reactive-methods.md) that reads it runs again:

```python
import composeui as cui


@cui.define_view
class CounterView(cui.MainView):
    count: int = 0
    add: cui.ButtonView = cui.child(cui.ButtonView, text="Add")
    total: cui.LabelView = cui.child(cui.LabelView)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.add.clicked.connect(self._add_one)

    def _add_one(self) -> None:
        self.count += 1

    @cui.reactive
    def show_total(self) -> None:
        self.total.text = f"Total: {self.count}"


if __name__ == "__main__":
    cui.run(CounterView)
```

- **A study saves the field,** as it saves the other fields. Tag the field with
  [`OMIT`](saving-and-loading-state.md#what-a-session-keeps) to leave it out:
  `attrs.field(default=None, metadata={cui.OMIT: True})`. Do so for a value that a study can't
  hold, such as a dataframe. Without the tag, the app logs a warning as it starts,
  and Save fails as long as the field holds such a value.
- **A list or a dict changes by a new one,** as in any field of a view. See
  [Views are reactive](core-concepts.md#views-are-reactive). The view copies it each time that you
  set it, so keep a list of hundreds of thousands of items as an array or a dataframe, or in the
  model.
- **A child view is not data.** Once the view is shown, don't set another view in its place: the
  screen would keep the old one. This raises `MissingRefreshAttributeFunctionError`. Change the
  fields of the child view, or show and hide it with `is_visible`. To show a view per record, use a
  [list of views](../widgets/tabs-and-panes.md#a-list-of-views).

Keep the data that the whole app works on, such as the rows of a database, in the
[model](#structure-an-app). The [application.py](../../src/examples/earthquakes/application.py)
example keeps the sequences that its pages show in a field of its main view.

## Child views

`child` declares a view inside another view. Each view builds its own child views:

- `cui.child(PipeForm)` builds the view with its defaults.
- `cui.child(cui.FormInputView, label="Name")` builds it with these fields. Each view gets
  its own copy of the arguments, so a list among them is never shared.

Use the arguments of `child` to set a few fields where the view is declared. Use a subclass with
an `__attrs_post_init__`, as `NameRow` does, when the view also needs code: signals, checks,
or text built from other fields.

To give the view a share of its parent's room, or to leave it out of a study, use `field`:
`cui.field(PipeForm, stretch=3)`. To set fields of the view too, give it `child`:
`cui.field(cui.child(cui.TableView, headers=["Pipe"]), stretch=3)`. Its options work together:

- **`stretch`** is the view's share of a [row](laying-out-views.md#rows-columns-and-grids)'s width.
- **`fill`** makes the view [fill the height](laying-out-views.md#fill-the-windows-height) that the
  others leave.
- **`omit`** leaves the view out of a [study](saving-and-loading-state.md#what-a-session-keeps).

`field` declares a view only: data keeps the `field` of `attrs`. The options set the metadata
`STRETCH`, `FILL` and `OMIT` of the field. For another option of `attrs`, such as `init=False`,
write the metadata yourself:
`attrs.field(default=cui.child(PipeForm), init=False, metadata={cui.STRETCH: 3})`.

A field that is not a view, such as a signal of your own or a list, takes `Factory` from `attrs`:
`names: list[str] = Factory(list)`. [Structure an app](#structure-an-app) shows one for a signal.

A subclass gives a field of its base another default by declaring the field again, such as
a table's [`row_menu`](../widgets/table-rows.md#a-menu-on-each-row):
`row_menu: Optional[cui.Menu] = cui.child(StudyMenu)`. The field keeps the checks, hooks, converter,
and tags of the base's field, such as the [`OMIT`](saving-and-loading-state.md#what-a-session-keeps)
tag, or a hook that freezes the field once the view is built:

- **A tag** that the new declaration gives is added to the base's. To remove a tag such as
  `OMIT`, set it to `False`: `metadata={cui.OMIT: False}`, or `cui.field(cui.LabelView, omit=False)`
  for a view.
- **A check** (`validator`) that it gives runs after the base's. The base's check always runs.
- **A hook** (`on_setattr`) or a converter that it gives replaces the base's.
- **The field keeps its place** among the base's fields. A page shows a view field declared
  again where the base shows it, and Open sets a table's `selection_mode` before the
  `selected_rows` that it limits.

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
  [Forms and their fields](forms.md#forms-and-their-fields)).
- **Actions.** A toolbar's action shows its tooltip on its button. On the web, its shortcut
  follows, as in "Run the solver (Alt+Shift+G)".
- **Texts.** Mark the text with `T("...")` to translate it. A study does not save `tooltip`.

Qt shows the widget's own tooltip. Textual shows a tooltip under the mouse only, and none for a
dialog. The web gives the view's element a `title`, which the browser shows and which a screen
reader reads as the view's description. The tooltip of a main view or of a `Menu` shows nowhere.

## Compose views from mixins

You can compose a view by mixing traits. For example, `FormFloatInputView` combines
`FormRowView` and `FloatInputMixin`. The mixins of `composeui.core.view` are the building
blocks, such as `InputMixin`, `FloatInputMixin`, `CheckBoxMixin`, and `TableMixin`. The
[API reference](../api/view.md) lists them all.

Larger views have sections of their own:

- `PageView` and `Router` for an app split into [pages](../widgets/organizing-the-window.md#pages).
- `TabView` for [tabs](../widgets/tabs-and-panes.md#tabs).
- `SplitterView` for [resizable panes](../widgets/tabs-and-panes.md#resizable-panes).
- `ToolBar` for a [toolbar](../widgets/menus-and-toolbars.md#toolbars), and `Ribbon` for a
  [ribbon](../widgets/menus-and-toolbars.md#ribbon) of tabs.
- `DialogView` for [dialogs](../widgets/dialogs.md).
- `SidebarView` for a [sidebar](../widgets/organizing-the-window.md#sidebar).
- `ListView` for [a list of views](../widgets/tabs-and-panes.md#a-list-of-views), and `Menu`
  for [menus](../widgets/menus-and-toolbars.md#menus).
- `TableView`, `RecordTableView`, and `SourceTableView` for [tables](../widgets/tables.md)
  ([Choose a table](../widgets/tables.md#choose-a-table)).
- `ChartView` for [charts](../widgets/charts.md), `PieChartView` for
  [pie charts](../widgets/pie-charts-and-heatmaps.md#pie-charts), `HeatmapView` for
  [heatmaps](../widgets/pie-charts-and-heatmaps.md#heatmaps), `MapView` for
  [maps](../widgets/maps.md), and `MeshView` for [3D meshes](../widgets/meshes.md).
- `DrawingView` for a [diagram of shapes](../widgets/showing-results.md#drawing).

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

## What to read next

These pages cover the rest of an app's views:

<!-- Keep the bookmarks of the sections that this page held next to their links. -->

- [Laying out views](laying-out-views.md)
  - <a id="lay-out-views" name="lay-out-views"></a>
    [Rows, columns, and grids](laying-out-views.md#rows-columns-and-grids)
  - <a id="frame-a-layout" name="frame-a-layout"></a>
    [Frame a layout](laying-out-views.md#frame-a-layout)
  - <a id="fill-the-window-s-height" name="fill-the-window-s-height"></a>
    <a id="fill-the-windows-height" name="fill-the-windows-height"></a>
    [Fill the window's height](laying-out-views.md#fill-the-windows-height)
  - <a id="enlarge-a-view" name="enlarge-a-view"></a>
    [Enlarge a view](laying-out-views.md#enlarge-a-view)
- [Forms](forms.md)
  - <a id="forms-and-their-fields" name="forms-and-their-fields"></a>
    [Forms and their fields](forms.md#forms-and-their-fields)
  - <a id="a-number-s-unit" name="a-number-s-unit"></a>
    <a id="a-numbers-unit" name="a-numbers-unit"></a>
    [A number's unit](forms.md#a-numbers-unit)
  - <a id="choices-in-a-row-or-a-column" name="choices-in-a-row-or-a-column"></a>
    [Choices in a row or a column](forms.md#choices-in-a-row-or-a-column)
  - <a id="check-a-form" name="check-a-form"></a>
    [Check a form](forms.md#check-a-form)
- <a id="the-main-view" name="the-main-view"></a>
  [The main view](main-view.md)
  - <a id="the-status-bar" name="the-status-bar"></a>
    [The status bar](main-view.md#the-status-bar)
  - <a id="status-bar-zones" name="status-bar-zones"></a>
    [Status bar zones](main-view.md#status-bar-zones)
  - <a id="notifications" name="notifications"></a>
    [Notifications](main-view.md#notifications)
  - <a id="system-notifications" name="system-notifications"></a>
    [System notifications](main-view.md#system-notifications)
  - <a id="the-app-s-icon" name="the-app-s-icon"></a>
    <a id="the-apps-icon" name="the-apps-icon"></a>
    [The app's icon](main-view.md#the-apps-icon)
  - <a id="command-line-options-of-your-own" name="command-line-options-of-your-own"></a>
    [Command-line options of your own](main-view.md#command-line-options-of-your-own)
- <a id="saving-and-loading-state" name="saving-and-loading-state"></a>
  [Saving and loading state](saving-and-loading-state.md)
  - <a id="what-a-study-leaves-out" name="what-a-study-leaves-out"></a>
    [What a study leaves out](saving-and-loading-state.md#what-a-study-leaves-out)
  - <a id="what-a-session-keeps" name="what-a-session-keeps"></a>
    [What a session keeps](saving-and-loading-state.md#what-a-session-keeps)
  - <a id="react-to-new-open-and-a-restore" name="react-to-new-open-and-a-restore"></a>
    [React to New, Open and a restore](saving-and-loading-state.md#react-to-new-open-and-a-restore)
  - <a id="a-main-view-with-arguments" name="a-main-view-with-arguments"></a>
    [A main view with arguments](saving-and-loading-state.md#a-main-view-with-arguments)
  - <a id="unsaved-changes" name="unsaved-changes"></a>
    [Unsaved changes](saving-and-loading-state.md#unsaved-changes)
  - <a id="autosave" name="autosave"></a>
    [Autosave](saving-and-loading-state.md#autosave)
  - <a id="versions-of-the-state" name="versions-of-the-state"></a>
    [Versions of the state](saving-and-loading-state.md#versions-of-the-state)
