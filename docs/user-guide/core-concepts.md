# Core concepts

A ComposeUI app is made of views, signals, an optional model, and studies. A backend shows
the views:

| Concept | Role |
| --- | --- |
| View (`composeui.core.view`) | A typed `attrs` class that holds the state of a part of the UI, such as `InputView`, `FormView`, or `TableView`. You compose views by nesting view fields in other views. See [Building views](building-views.md). |
| Main view | The root view, a subclass of `MainView`: the window, with its menus, its status bar, its notification, and its content. See [The main view](main-view.md). |
| Signal (`composeui.core.signal`) | An event of a view or a model, such as `clicked`. `signal.connect(callback)` calls the callback on each event, and gives it the `view`, `main_view`, or `model` that it asks for. |
| Reactive method (`composeui.core.reactivity`) | A view method decorated with `@reactive`. ComposeUI runs it again each time a view field that it read changes. See [Reactive methods](reactive-methods.md). |
| Model (`composeui.core.model`) | The app's data beside the views. It is optional. `DatabaseModel` (`composeui.core.sqlitemodel`) keeps the data in a [SQLite database](sqlite-model.md). |
| Study | One piece of the user's work, which the File menu saves in a file and opens again: the state of the views, and the data of the model, if it has data to save. See [Studies](#studies). |
| Backend | The toolkit that shows the views: Qt, Textual, or the web. `run(MainViewClass)` starts the app on the backend that `--backend` names. See [Backends](running-the-app.md#backends). |
| Jobs (`composeui.core.jobs`) | `main_view.jobs`: functions that [run in worker threads](threads.md). They report their results through signals. |
| Task | `main_view.jobs.task(work)`, or `view.build_task(work)` in another view: a job that a view runs again and again, with its state (`is_running`, `progress`, `result`), and its `changed`, `finished`, and `failed` signals. See [Reusable loading tasks](tasks.md#reusable-loading-tasks). |

A backend binds each view that it shows to a widget with a renderer. The renderer keeps the
two in sync in both directions, so the app's code never calls it. The
[technical guide](../technical-guide/architecture.md#views-and-renderers) explains renderers.

A backend leaves out a view that it cannot show, such as a `MapView` on Textual. ComposeUI
logs a warning once per backend and renderer key. See
[Adapt the views to the backend](running-the-app.md#adapt-the-views-to-the-backend).

## One import for the whole API

Import the package once, as `cui`, and write each name of the API after it:

```python
from __future__ import annotations

import composeui as cui


@cui.define_view
class OrderView(cui.VerticalView):
    place: cui.ButtonView = cui.child(cui.ButtonView, text="Place the order")
```

`composeui` holds the public names of the modules of `composeui.core` that apps use, such as
`composeui.core.view` and `composeui.core.application`. The others stay in their module,
such as `composeui.core.renderer` for a package that adds renderers. The two forms give the
same objects: `cui.FormView` is `composeui.core.view.FormView`. The
[API reference](../api/index.md) documents each name in its module. Type checkers see the
names of `cui` with their types, so `cui.FormVeiw` is an error.

A view's fields are typed with names that `attrs` reads when the class is built. If your app
uses Ruff's `TC` rules, tell Ruff that `define_view` reads its annotations at run time.
Otherwise Ruff asks you to move an import that only an annotation uses into an
`if TYPE_CHECKING:` block, and the view then fails to build:

```toml
[tool.ruff.lint.flake8-type-checking]
runtime-evaluated-decorators = ["composeui.define_view", "composeui.define_csv_row"]
```

## How ComposeUI maps to MVVM

ComposeUI follows the Model-View-ViewModel pattern, but its names are not the usual ones:

| MVVM | ComposeUI |
| --- | --- |
| Model | The model, a `Model` or a `DatabaseModel`. It knows no view. It reports its changes with signals. |
| ViewModel | The views of `composeui.core.view`. They hold the state of the UI as typed fields, and their signals and callbacks act on the model. |
| View | The widget of the backend: a Qt widget, a Textual widget, or an HTML element. Your code does not touch it. |
| Binding | The renderer. It pushes each change of a view to its widget, and copies the widget's state back. |

Each view has one widget, and views nest as their widgets do. So the views are the
widget tree of the UI, without the toolkit. One app runs on each backend without a change.

## Views are reactive

When code sets a field of a view (`view.text = "..."`), the view pushes the change to
its renderer. You do not call `update()` or `refresh()` for normal state changes. To set a field
from other fields each time they change, write a [reactive method](reactive-methods.md).

If a widget does not update, check the spelling of the field name. A type checker can
miss a typo in a view method. For example, `self.is_enable = False` creates a new
attribute that the renderer ignores. To disable the widget, set `self.is_enabled = False`.

To change a list that a view holds, such as a map's
`points` or a table's `rows`, set a new list:

```python
view.points = [*view.points, point]
view.points += [point]  # the same: it sets a new list
```

A change in place, such as `view.points.append(point)`, would reach no renderer, so it
raises a `TypeError` that names the attribute. The lists inside the list, such as each row
of `rows`, are the same. A copy, such as `list(view.points)`, is a plain list that you can
change. A large table's `selected_ids` is a sequence with no method that changes it (see
[Cells, selection, copy, and export](../widgets/large-tables.md#cells-selection-copy-and-export)).

A dict that a view holds, such as a table's `filters`, is the same. Set a new dict:

```python
view.filters = {**view.filters, 0: "Ada"}
view.filters |= {0: "Ada"}  # the same: it sets a new dict
```

A change in place, such as `view.filters[0] = "Ada"`, would also skip the checks of the
attribute, so it raises a `TypeError` too. The lists and dicts inside a dict or a list are the
same. A copy, such as `dict(view.filters)`, is a plain dict that you can change. A subclass of
`dict`, such as a `defaultdict`, keeps its own behavior, so the view does not watch it: set a
new one to change it.

This applies to any field of a view, also one that no renderer shows, such as `ActionView.data` or
[data of your own](building-views.md#data-of-a-view). To change data in place, keep it out of the
view's fields, for example in the model.

A list can hold items that do not change, such as a chart's `Series` or a drawing's shapes.
Their own lists and dicts, such as a series' `x`, raise a `TypeError` on a change in place too.
Make a new item instead, for example with `attrs.evolve(series, x=..., y=...)`.
`copy.copy(series)` and `copy.copy(series.x)`, and their `copy.deepcopy`, keep that rule.
`list(series.x)`, `series.x.copy()`, and `series.x[:]` give a plain list that you can change.

## Signals inject arguments

`Signal.connect` and `Application.connect` read the callback's parameter names. When a
callback asks for `view`, `main_view`, or `model`, it gets them:

```python
# `main_view` is injected automatically because it's a requested parameter.
def _on_name_changed(self, text: str, *, main_view: cui.MainView) -> None:
    main_view.status_bar.show_message(f"Hello, {text}!" if text else "")
```

With `signal.connect`, `view` is the view that owns the signal. It is available before an
app is built:

```python
import composeui as cui

button = cui.ButtonView(text="Click")

def on_click(*, view: cui.ButtonView) -> None:
    view.text = "Clicked"

button.clicked.connect(on_click)
button.clicked.emit()
assert button.text == "Clicked"
```

`Application.connect(view=..., signals=...)` supplies the explicit `view` instead. It need
not own those signals. The callback also gets the app's own `main_view`, and a
`ModelApplication`'s own `model`, even from a signal of another app or a standalone signal.
A standalone signal, such as a model's signal, has no owning view. If a callback asks for
`view`, `main_view`, or `model` when none is available, it uses its parameter's default.
Without a default, the call raises `ValueError`. On the web, `app.connect` refuses a view or
a signal outside the app's main view (see
[How the web differs from a window](web-backend.md#how-the-web-differs-from-a-window)).
A signal keeps its callbacks, and a callback keeps alive what it refers to. For example,
`model.changed.connect(view.show)` keeps `view` in memory until the signal is disconnected.
A signal belongs to one view: giving it to another view, as in `b.clicked = a.clicked`,
raises `ValueError`.

A callback can take fewer of the signal's arguments than the signal emits. It then gets the
first ones, or none. `connect(callback, now=True)` also calls the callback once, right away,
without the signal's arguments. Use it for a callback that reads the current state, such as
one that shows a model's rows. A callback that takes the signal's arguments needs defaults
for them, and a type check such as mypy refuses one without them.

## Studies

A study is one piece of the user's work. The File menu saves the study in a file, opens it again,
and starts a new one:

- **For a data app,** a study can keep the filters that the user chose. A colleague opens the file,
  and sees the same selection.
- **For a simulation,** a study can keep the geometry, the material, and the loads of a case. The
  user opens it again to run a variant.

A study holds the state of the views: the values of the fields, the rows of a table, the series of
a chart. It does not hold the texts of the app, its layout, or the page shown. A model can add its
data. For a `DatabaseModel`, this data is its `per_session` database. A
[shared database](sqlite-model.md#a-database-shared-by-every-session) is not in the study.

The `extension` of the main view names the file type of its studies, such as `".pipe"`:

```python
import composeui as cui


@cui.define_view
class PipeMainView(cui.MainView):
    extension = ".pipe"

    radius: cui.FormFloatInputView = cui.child(cui.FormFloatInputView, label="Radius")
```

An app without studies sets `has_file_menu = False`. A
[`DashboardView`](dashboards.md#a-dashboards-main-view) does so by default.
[Saving and loading state](saving-and-loading-state.md) says exactly what a study
holds, and how to change it.
