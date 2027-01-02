# Architecture

This page explains how the core and the backends work together to render views and handle events.

## Project layout

```
src/composeui/
  cli.py         # the `composeui` command (`composeui run app.py`, `composeui translations`)
  core/          # toolkit-agnostic: views, signals, renderer base, application, registry
    _views/      # the views, a module per family (view.py exports them)
  qtcore/        # Qt backend via qtpy (QtApplication, qtrenderer.py, custom widgets/)
    _renderers/  # its renderers, a module per family (renderers.py maps their keys)
  textualcore/   # Textual (TUI) backend
    _renderers/  # its renderers, a module per family (renderers.py maps their keys)
  webcore/       # Web backend (Starlette + htmx + daisyUI); static/app.css is built
    _renderers/  # its renderers, a module per family (renderers.py maps their keys)
  testing/       # ready-made tests for the widgets of a package (the `testing` extra)
css/             # source of webcore/static/app.css (`make css`; tools land in css/vendor/)
js/              # the scripts' type check (`make js-check`; TypeScript lands in js/vendor/)
specs/           # TLA+ specs, checked by everystate (`make specs`; it lands in specs/vendor/)
scripts/         # the typing scan of src/ (`make type-coverage`), the scripts that write the examples' data
src/examples/    # example apps (gallery.py, earthquakes/dashboard.py, ...), also used by tests; not in the wheel
tests/           # pytest suite (pytest-qt, pytest-asyncio, Textual run_test pilot)
  qtcore/        # the Qt backend's tests, a module per family, as in _renderers/
  textualcore/   # the Textual backend's tests, a module per family, as in _renderers/
  webcore/       # the web backend's tests, a module per family or per other webcore module
  contracts/     # the rules every backend follows, each test run on each backend
docs/            # the user guide (user-guide/), the widget pages (widgets/), deploying (deploying/),
                 # the examples guide, this guide, the Sphinx site
```

## The core imports no backend

Importing `composeui.core` does not load Qt, Textual, or the web backend. When an app calls
`run`, it imports the application module for the selected backend before starting the app.
When a view needs a renderer, the registry imports the renderers module for that backend.
`tests/test_renderer_registry.py` checks that importing `composeui.core.view` loads no toolkit.

**Narwhals and a library that another thread imports.** Python lists a module in `sys.modules`
before the module has its classes. Narwhals 2.28 ignores a module until its import ends, so
ComposeUI needs that version from Python 3.10. Python 3.9 has Narwhals 2.21.0 at most, which fails
on such a module. There, `core/_narwhals.py`, from which the frame helpers import Narwhals,
imports NumPy too, which waits for an import that another thread began: Polars imports NumPy only
when it needs it, often in a job. ComposeUI does not import pandas or Polars, which are slower to
import. On Python 3.9, the app imports them when it starts.

## The registry

`composeui.core.registry` maps renderer keys to the renderers of each backend:

- Each `RendererType` is a backend: ComposeUI's three, and those of other packages, which `run`
  finds through the `composeui.backends` entry points (see
  [Add a backend from another package](extending.md#add-a-backend-from-another-package)).
  Its value is a `Backend`, which holds:
  - `renderers`: the dotted path of the module that exposes the `RENDERERS` mapping,
    `dict[str, Callable[[Any], Renderer]]`;
  - `applications`: the dotted path of the module that exposes `APPLICATION` and
    `MODEL_APPLICATION`, the application classes that `core.application.run` starts;
  - `extra` and `packages`: the extra of ComposeUI that installs the backend's dependencies, and
    their top-level modules. When the backend's import fails and one of these modules is missing,
    `run` stops and names it, with the extra if there is one.
- A view names its renderer with its `_renderer_key` class variable, for example
  `"label"`. A view of an app or of another package sets it with `define_view(renderer_key=...)`.
- `create_renderer(renderer_type, key, view)` imports the renderers module of the backend
  and looks up the key. On the web, a view defined with a `WebWidget` then gets the
  renderer of the `"web_widget"` key, which has the page call its script (see
  [Widgets of an app's own script](web-scripts.md#widgets-of-an-apps-own-script)). A view that names
  its own renderer class, such as `qt="my_app.qt_widgets:QtAngle"`, gets that class (see
  [Give a view your own Qt and Textual widgets](extending.md#give-a-view-your-own-qt-and-textual-widgets)).
  When neither the backend nor the view gives one, it looks for it in the package that the key's
  first part names, through the `composeui.renderers` entry points (see
  [Add a widget from another package](extending.md#add-a-widget-from-another-package)). When no
  package registers it either, a view with a script or a class of its own, and a form row, get the
  renderer of the view that they subclass, such as `SliderView`. `_added_fields` counts the fields
  that the class adds as data, so the renderer needs no handler for them. Without any renderer,
  `create_renderer` returns `None`, and the backend leaves the view out. A missing renderer logs a
  warning once per backend and key, until a reload. A view with a script or a class of its own that
  another view replaces logs none, unless the app runs on a package's backend and the view names a
  backend that no installed package adds.
- A renderer for the `"router"` or `"tabs"` key can set `renders_on_demand = True`. `Router` and
  `TabView` read this flag with `renders_on_demand(renderer_type, key)`. With this flag, the backend
  waits until a page or tab is first shown to render its content. Its navigation entry and dialogs
  are available before then. Qt and the web use this mode. Textual renders the content of every page
  and tab up front. See [Pages, tabs, and dialogs](web-pages-and-header.md#pages-tabs-and-dialogs)
  for the web backend.
- A Qt renderer of an app or of another package can set `needs_opengl = True`. Before the app makes
  its first widget, `prepare_opengl` loads the renderers of the packages of its views, and the
  classes that these views name with `qt`. It sets the default OpenGL format when a mesh or such a
  view needs it. The main window then gets its OpenGL surface before it shows, unless these views
  are only in dialogs. See
  [Add a widget from another package](extending.md#add-a-widget-from-another-package).

The three backends register the same keys, except for maps and meshes, which Textual omits, and for
`"web_widget"`, which only the web has.
`test_every_backend_registers_the_same_renderer_keys_except_graphical_views` checks this contract.

## Views and renderers

The views are the view-models of MVVM, and the toolkit objects are the views. The renderers
are the binding between them. See
[How ComposeUI maps to MVVM](../user-guide/core-concepts.md#how-composeui-maps-to-mvvm).

A view is an `attrs` class. `@define_view` adds the `notify_renderer` hook to the `on_setattr` of
its fields. When code sets a public attribute to a new value, the hook calls
`refresh_attribute(name, value)` on the renderer of the view, except for a field that the app
added to hold data (see below). Do not add manual `update()` or `refresh()` calls.

`composeui.core.view` is the public module of the views: it imports them and lists them in
`__all__`, and its last line sets up the `Shape` union, once every class it needs exists. Each
family of views has its module in `core/_views/`, as the three backends' renderers do: `inputs.py`,
`controls.py`, `choices.py`, `content.py`, `charts.py`, `graphics.py`, `tables.py`, `files.py`,
`forms.py`, `actions.py`, `dialogs.py`, `containers.py`, `navigation.py` and `meshes.py`.
`address.py` holds what a page's address keeps of the views (`address_views`). The
backends have no `meshes.py`: the web draws a mesh in `_renderers/graphics.py`, and Qt in
`qtcore/meshrenderer.py`, which `_renderers/graphics.py` loads only when a mesh is drawn.
`base.py` holds
`View`, `define_view`, the lazy signals, the converter `CONVERTER` and the helpers that several
families share. `main.py` holds `MainView` and the state code, which treats some views apart
(choices, record tables, charts): it imports any family, and no family imports it at run time.
The base names no concrete view: a walk of the views calls a method that `View` defines, such
as `_check_again` (a check run again in a new language) and `_keep_model` (a list's model).
`View._main_view` names `MainView`, which `attrs` resolves in `base.py`: `main.py` puts it there.

Qt uses the same families in `qtcore/_renderers/`. `qtrenderer.py` holds the base
`QtWidgetRenderer`, the shared main-thread invoker, type variables and the widget-size constant.
`renderers.py` only maps keys to renderer classes. Family modules import each other directly,
not through that mapping. `forms.py` owns `_widget_of` and the single form-row widget cache.
`containers.py` owns the shared layout and dialog-parent helpers. `navigation.py` holds the
main renderer, window, router and sidebar. `graphics.py` loads `maprenderer.py` only when a
map is rendered. An app without maps does not load Qt Quick. When you move a renderer,
preserve signal order, dialog state, and on-demand rendering of pages and tabs.

Textual uses the same families in `textualcore/_renderers/`. `textualrenderer.py` holds the
base `TextualWidgetRenderer` and shared thread and mount helpers, including `_refresh_tree`.
`renderers.py` only maps keys to renderer classes. The family modules import each other
directly, not through that mapping. `forms.py` owns `_widget_of` and the form-row widget cache,
so layouts and dialogs share one widget per row. `actions.py` keeps `_ComposeUIApp` beside
the actions: the app dispatches their events and manages their key bindings. This also keeps
the toolbar's app check and the app's action-renderer check in one module, without a cycle.
`navigation.py` holds the main renderer, router and sidebar. When you move a renderer,
preserve mount order, worker dispatch, and dialog state.

`textualcore/keyorder.py` works around a defect of Textual
([issue 6605](https://github.com/Textualize/textual/issues/6605)): keys typed while the app is
busy can act in another order. `OrderedKeysApp`, a base of `_ComposeUIApp`, gives a key, a paste
or a click only once the key or paste before it has acted. The module holds the whole workaround.
Its docstring says what to delete once Textual keeps the order:
`test_textual_alone_still_mixes_the_keys_up` (`tests/textualcore/test_keyorder.py`) fails on the
first version of Textual that keeps it.

A renderer (`composeui.core.renderer.Renderer`) binds a view to a toolkit object, its
rendered object. It syncs them in both directions:

| Method | Direction | Does |
| --- | --- | --- |
| `render()` | view to toolkit | Creates the rendered object. |
| `render_view()` | view to toolkit | Calls `render()`. On Qt, it then calls `refresh()` if `render()` didn't. |
| `refresh()` | view to toolkit | Calls every handler of `_refresh_dispatcher` with the current value of its attribute. |
| `refresh_attribute(name, value)` | view to toolkit | Calls the handler of one attribute. |
| `follow_use()` | view to toolkit | Does nothing by default. The view calls it once it holds a new `is_visible` or `is_enabled`: `refresh_attribute` runs before. A renderer that reads the views again overrides it, as Textual's does for the footer. |
| A handler of a widget signal, connected in `render()` | toolkit to view | Sets the view attribute inside `stop_refresh()`. |

`_refresh_dispatcher` maps each view attribute that the renderer cares about to its handler. When
a view attribute changes and it has no handler, `refresh_attribute` raises
`MissingRefreshAttributeFunctionError`: a backend forgot it, or the app replaced a child view (see
below).

`notify_renderer` doesn't ask the renderer to show data that an app adds to a view, such as
`count: int = 0` in a subclass of `VerticalView`. A field holds such data when these conditions
are true:

- The class that sets the renderer key doesn't have the field (`_added_fields` in
  `core/_views/base.py`). That class is the nearest one among the view's class and its bases that
  sets `_renderer_key`, here `VerticalView`. A subclass whose fields the renderer must show sets
  the same key again, as `RecordTableView` does with the key of `TableView`. Without the key, a
  forgotten handler raises no error.
- The renderer has no handler for the field.
- The field holds no view, before or after the change. A view shown can't show another child view
  in place of its own, so this change raises the error too. `notify_renderer` compares two
  views by identity: a new view equal to the old one is another view.

A form row has a renderer for each part (`RendererContainer`), which skips a field without a
handler: a form row never raises this error.

Register every handler in `__init__`: once it ends, `_refresh_dispatcher` is read-only. The
renderers that register the same methods for the same attributes then share one table.

Inside `stop_refresh()`, `is_updating_state()` is true. `notify_renderer` then does not
refresh the toolkit with the values that came from it.

When the view refuses the user's value, such as with the validator of a field, the assignment raises
the validator's error. The field's hooks note which field refused it (`note_refusal`), so
`stop_refresh()` tells it from an error of the app's code. It then logs the error, shows that field
of the view again, and raises a `GivenBackError`. So the rest of the handler doesn't run, and no
callback of the app gets the refused value. A `ValueError`, a `TypeError` or an `ArithmeticError` of
the renderer's own code in the block, such as that of `int(text)`, does the same, and shows every
field again. Two other blocks do as `stop_refresh()`, with a difference:

- `taking_text()` is for a text being typed. A refused text stays, as the user may be on the way to
  a good one. `finish_edit` then shows the view's value.
- `giving_back()` lets the widget show the new value, as a web renderer does for a selection.

What called the handler drops the `GivenBackError`, and the app goes on:

- On Qt, `QtSlot`, which `_connect` makes. It skips the next methods of the same signal.
- On Textual, `_invoke_given_back`, which `textualrenderer.py` puts around each handler of a
  message, for every widget. Textual has no hook for this: it stops a widget, and the app, at the
  first error of a handler. The message's other handlers still run, such as the one that takes the
  focus off a field. `_ComposeUIApp.run_action` drops the error of a key's action, and
  `_ComposeUIApp._handle_exception` those of a timer and of a worker.
- On the web, `WebSession._apply`. The answer brings the widget again.

A field that can refuse its value, such as a number or a date, needs two more calls. Its renderer
gives the user's text with `take_typed` inside `taking_text()`, and calls `finish_edit` when the
edit ends (`core/_views/base.py`). The view then shows or hides its message.

What a renderer does with a user's change is the same on each backend. `core/_userchanges.py` holds
these rules once, such as `take_value`, which sets the view's `value` in one of these blocks, then
emits `value_changed` if the value changed. `ChoicesChanges` and `TableChanges` are base classes
with the handlers of a choice of several values and of a table, for Qt and Textual. In the same
way, `ConsoleLines` (`core/_consolelines.py`) gives their consoles the lines to show. A backend's
renderer keeps what its toolkit asks for.

`call_on_main_thread(callback)` calls the callback directly by default. Each backend of this
repo overrides it: Qt and Textual run the callback on their main thread, and the web runs it
under the session's lock. See [A button click](#a-button-click).

## Signals

`Signal.connect` and `Application.connect` read the parameter names of a callback:

- `Signal.connect` injects `view`, the view that owns the signal, and the app's `main_view`
  and `model` when the callback asks for them. The callback gets only as many of the signal's
  arguments as it takes.
- `Application.connect` supplies its explicit `view`, which need not own the signal.

These names are part of the API: keep them exact.

A view makes each of its signals on the first read of its field, as most are never connected.
`define_view` gives each field whose default makes a signal a `_LazySignal`. A web session's page
has views by the hundred, so the signals that nothing reads cost nothing. A view keeps the
signals made in its `_signals`. A signal made after `set_references` gets the main view and the
model as it is made. `_LazySignal` gives each signal a weak reference to its owning view,
also when code supplies the signal. Callbacks connected before the signal is assigned to a
view get that owner too. A view refuses a signal that another live view owns, so a
callback's view never changes. Code that walks a view's fields uses `view_fields`,
which leaves the signals out. The core emits a signal that often has no callback, such as
`checked`, with `emit_if_made`.
`test_a_session_makes_only_the_signals_something_connects` fails if a walk reads them all.

Callback registration and owner assignment share a lock. `connect` prepares the callback
outside the lock, then gives it the current owner and registers it inside the lock.
This prevents a concurrent owner assignment from leaving the callback with an old owner.
Callbacks run outside the lock, including the immediate call from `now=True`.

## Reactive methods

`composeui.core.reactivity` runs the [reactive methods](../user-guide/reactive-methods.md) of the
views. The diagram follows `show_total` from that guide's order example, with delivery unchecked.

![The order total changes from 30 EUR to 60 EUR at batch end.](../images/reactive-methods.svg)

Field tracking starts with the first `@reactive` method or the first call to a helper that follows
its inputs:

- **The view classes wait.** `@define_view` registers each view class. When field tracking
  starts, ComposeUI sets up the registered classes. It sets up later classes as they register.
- **A field gets a descriptor.** A tracked class gets a `_FieldReader` for each public field
  except signals and `renderer`. It wraps the `__setattr__` that `attrs` gives it. The values
  stay in the instance's `__dict__` (`slots=False`).
- **Reads need no descriptor outside a batch.** `_FieldReader` has neither `__get__` nor
  `__set__` then, so reads take the value directly from `__dict__`. `_recording_reads`
  installs both methods and uses a counter under a lock to remove them when the last batch
  in any thread ends. `__get__` records the read only if `_TRACKING` holds a reaction in
  the current context.
- **Writes take a short path when possible.** If no method has read a view's fields and
  the current context is not tracking reads, the wrapper calls the normal setter without
  checking for changed inputs. It still handles child views that enter or leave the field.
  Otherwise `_set_watched` refuses a write if the running method already read that field.
  It runs the field's hooks without tracking their reads, then tells the readers if the
  value changed. `_FieldReader.__set__` only stores the value. Use `set_value` to tell the
  readers about a write that bypasses the field's hooks.
- **Batches.** `batch()` holds the methods to run in the `_PENDING` context variable, and runs
  them when the outermost batch ends. `Signal.emit`, `Renderer.stop_refresh`, the web session's
  handling of an event, New and Open (`_apply_state`, `_reset_state`), and `start_reactions`
  open one.
- **An order learned from the writes.** Each `_Reaction` takes a number when it starts, and a level,
  0 at first. When a running reaction changes a `Source`, `Source._follow` raises each reader's
  level above the writer's. `_run_all` runs the waiting reactions by level, then by number, from a
  heap. A reader waiting with a writer then runs after it, once. The levels only grow: a stale one
  delays a reaction, which costs at most the extra run of before. A reader that ran before the
  writer in the same flush runs again. `_warn_early` then emits a `ReactiveOrderWarning`, which
  Python shows once per text, when both are methods of one view, the reader starts first, and the
  writer ran once in the flush. It doesn't when the reader set a field that the writer reads
  (`_Flush.writes`), as no order helps a cycle. If a reaction needs a 101st run in one batch,
  `_run_all` stops the batch with `ReactiveLoopError`. Otherwise, when a method fails, the waiting
  methods still run. `_run_all` raises the first exception and logs any others.
- **No leaks.** A `Source` holds its readers by weak key, and a `_Reaction` its view by weak
  reference. An ended web session calls `stop_reactions` on its main view.
- **Tasks.** A `Task` has a `Source` too. Reading its state records it, its `changed` signal
  calls `Source.changed`, and `start`, `start_latest`, and `cancel` call `check_change`.

`tests/test_reactivity.py` tests each of these rules.

## Functions in another process

`Job.call_in_process` calls a Python function in a process that belongs to the job.
`core/_functionprocess.py` holds the app's side, and `core/_functionworker.py` what the process
runs.

- **Not `ProcessPoolExecutor`.** Stopping one of its processes breaks the pool: the computations of
  the other sessions fail too. Its processes run the app's main file again, and so import ComposeUI,
  about 20 MB more each. Under `composeui run`, they run `composeui.cli` instead, and don't find the
  functions of the app's file.
- **A process per job.** The first call starts it. `Jobs._work` ends it with the job's
  thread, and `_Run` of `core/shared.py` with a shared load. So no state goes from a job to
  another, a reload needs nothing, and the memory comes back. It is
  registered in `_RUNNING` with the programs of `run_program`, and stops as they do.
- **The standard library only.** The worker's file runs by its path, as importing it by its name
  would import ComposeUI. `sys.path` is set to the app's before any import: the worker finds the
  modules that the app finds, and the current folder, which `python -c` adds, can't replace a module
  of the standard library.
- **Frames on the pipes.** A call, or the kind of an answer, or its content, is a frame: its size,
  then its bytes. A line, `READY`, comes before the first frame: the app skips what Python's start
  printed before it. The worker keeps copies of the two pipes, then gives the functions an empty
  input and sends what they print to the errors. A thread of the app prints it: on Textual, a
  process that writes to the terminal would write over the app.
- **A call that has no answer ends the process.** After a cancel or an error of `on_progress`,
  `FunctionProcess.is_calling` stays true: an answer could still come, and the next call would take
  it for its own. An exception of the function is an answer: the process goes on.
- **The process that dies.** The end of the pipe says it. A process that the function forked can
  hold the pipe open: a call that waits also looks at whether its process still runs.
- **A call is sent by a thread.** Large arguments fill the pipe until the process reads them. The
  job's thread looks meanwhile at whether the job was canceled.
- **Large data is held once.** Each side drops the bytes of a call or of an answer as soon as it
  has read or sent them. The app reads 16 answers ahead at most (`_MOST_ANSWERS`): then the pipe
  fills, and the function waits at its next `yield`. `FunctionProcess.close` empties the queue, as
  the thread that reads the answers could wait for room in it.
- **The app that dies.** The worker reads its calls in a thread. When the pipe closes during a call,
  the app is gone, and the process exits, once the function lets another Python thread run. On Linux
  and macOS, it stops its group first, with the programs that the function started. When it closes
  between two calls, the process ends normally, with its `atexit` functions.

`tests/test_job_function.py` tests the life of the process, its answers and its stops.

## Shared data

`composeui.core.shared` loads a value once per process for the jobs of every session
(`shared_data`).

![Two jobs share a load. It continues while another job waits.](../images/shared-data.svg)

The state changes under one `threading.Condition`:

- **A run per load.** The first job makes a `_Run`, which runs the load in a daemon thread of
  its own, not in that job's thread. So the job that started it can be canceled while the others
  still wait. The load gets a `_LoadJob`: its progress goes to the run, and it has no main thread
  to call.
- **Each job delivers to itself.** The run only records its progress and its outcome, and
  wakes the waiters. Each waiting job reports the progress and copies the value in its own
  thread. On the web, reporting takes the session's lock: one busy session doesn't hold back the
  load or the other sessions.
- **An exception per job.** A failed load's exception, raised in every waiting thread, would
  gather all their frames, and each session's task would keep the others'. `own_copy` gives
  each job a copy, with the load's traceback. A class that can't be copied, as one whose
  `__init__` doesn't take its `args`, is raised as it is.
- **The current run alone is kept.** When its last waiter is canceled, the run is canceled and
  detached, as `forget` detaches it. A detached run gives its outcome to its own waiters only: a
  canceled load's part, or a value forgotten, is never kept.
- **Checked once.** `_sharer` checks the value as the load ends, and returns how each job gets
  it: a clone, a shallow copy, a view, or the value itself. It tells frames, arrays and NumPy
  scalars apart by the classes of the modules already in `sys.modules`, and imports a library
  only for a value of it. A module that another thread imports is there before its classes:
  until the import ends, no other thread has an instance of them, so the value is not of that
  type.
- **Containers walked without recursion.** `_Walk` walks the items of tuples and frozen `attrs`
  classes with a list of its own, as a value can nest deeper than Python's recursion limit. It
  refuses a container that holds itself. It builds, once, a function per container that holds a
  value to copy, which rebuilds the container for each job with its items' copies. A frozen
  `attrs` class whose instances have a `__dict__` or a slot outside their fields (`_Layout`,
  found once per class) is rebuilt even without one: a cached property fills such a slot, which
  no check saw. Its copy comes from `object.__new__` and `object.__setattr__`, so the app's
  validators and `__attrs_post_init__` run once, at the load. A class with a `__new__` of its own
  is refused. A copy keeps one copy per item, by id, as a value can hold a container twice: a
  copy without it would grow exponentially. A value to copy is at most 100 containers deep
  (`_MAX_DEPTH`): the copy makes two calls per container. A `frozenset`, or a column of objects,
  is checked by `_Walk.check_immutable` and shared as it is: a value that holds itself there is
  checked once.
- **Copied outside the lock.** Each job copies the value after it leaves the condition, as a
  copy of a large container takes a while.
- **Arrays read-only, then thawed on a refusal.** A NumPy array is never copied: `_Walk._freeze`
  makes it and each array it is a view of read-only, then refuses it if a view can still be made
  writeable, as NumPy allows over memory that can be written. A refused value gives each array
  its earlier flag back, the arrays it is a view of first.
- **No registry.** The value lives as long as its `SharedData`, a module's global. A reload runs
  the module again, and the old value goes with the sessions that hold it.

`tests/test_shared.py` drives each order with gated loads.

## Services

`composeui.core.services` runs the work that no session owns (`@service`). The design keeps one
rule: the service's thread is the main thread of its jobs, as a toolkit's is for a window.

- **A main view that nobody renders.** The service's jobs belong to a bare `MainView`. So `Jobs`
  and `Task` work without a change, and code that takes a main view runs in a service.
  `Jobs._serve` empties the queue of its callbacks, and blocks while the queue is empty. The
  service follows shared databases as a session does (`Jobs.follows_others`).
- **The app holds the runs.** A `Service` only describes the work: it holds no state. Each app has
  a `RunningServices`, with a `_Run` per service: its own thread, phase, and calls. So two apps of
  one process, such as two tests', share nothing. A start after a stop makes new runs: a web
  server that starts again has its own, and a stuck thread left behind shares nothing with it.
- **A job finds its app.** `owned_by` gives the jobs of the main views built in its block, on its
  thread, the app's `RunningServices`. The app builds its main view in the block. The web builds
  each session's main view there, also one woken from disk. A run builds its service's main view
  there. `Service.call` reads them from its job. A main view built on another thread, or outside
  the block, has no app. A job whose app doesn't have the service, or that no app built, asks the
  block of `running_services` that runs it, else it gets a `ServiceError`. One block at a time
  runs a service: such a job couldn't choose.
- **The phase decides.** `_Starting` makes the calls wait, `_Ready` queues them, and `_Failed` and
  `_Stopped` refuse them. The phase changes under one `threading.Condition`, with the set of the
  calls that wait. `_Stopped` is final, and gives each of these calls an error.
- **An answer by messages.** `_Call` has a queue that the service's thread fills with progress, a
  result or an error. The session's job reads it in its own thread, so a session that is busy
  never holds back the service. `Job._when_over` answers for a job that ends without an outcome.
- **The turns on a database.** `TURNS` counts those of each thread, so that a call in a
  transaction is refused, rather than wait for a thread that waits for the turn. On the web, it
  also tells `call_in_session` that a job holds a turn as it waits for the page
  ([Design of the web backend](web-backend.md), "A wait that would never end").
- **The order of the end.** The web stops the services after it closes the sessions, also when a
  session fails to close. Qt and Textual ask them to stop first, then close the autosave and the
  model, and wait for the services last. A service's thread drops its jobs (`_Run._end_jobs`), and
  drops without a signal those that a callback of the drop started. Then it waits for their
  threads (`_Run._wait_for`) before the function's end, which closes what they use. Jobs that the
  function's end starts are dropped without a signal, as their callbacks would start others. A
  setup that fails doesn't wait, so that its next try comes on time: the service's thread waits
  for those jobs, and the jobs that the function's end started, as it ends. The thread waits
  without a limit. The limit is in `_stop`: it gives the runs 5 seconds, stops the processes that
  jobs still run, then gives 1 second more. For a thread still alive, `_stop` logs one of two
  warnings: the service's jobs still run (`_Run.waits_for_jobs`), or the service doesn't stop. It
  leaves the thread, a daemon.
- **Before the app runs.** The runs exist from the app's build, in `_Starting`: a job that the
  main view starts as it is built waits for `start`. A test starts them with the app's `with`
  block. A job that waits for a service that no one started sets `Job._waits_for`, which the
  `TimeoutError` of `Jobs.wait` names. An app dropped before a job asks its services leaves
  nothing behind. A job that waits holds the runs until it is canceled.
- **A failure for the test.** A `_Run` keeps its `_Failure`: the error of its last setup, until a
  next setup works, or the error of its function after the `yield`. A setup that fails once the
  stop has come keeps none: the stop can make it leave. `RunningServices.end_block`, at the end
  of a test's block, stops the runs. Then it raises one `ServiceError` whose text joins their
  failures. After an error of the block, that error is its context, so that Python shows both,
  the block's first. After a block that ended well, the first failure's error is its cause. It
  raises nothing over a skip or an exception that isn't an `Exception`, such as `pytest.fail`. A
  backend's app calls `stop`, which only logs.
- **A start refused.** `RunningServices.start` refuses services that already run, before it starts
  any. The web's lifespan then stops nothing: the services can be another server's of the same
  app. A thread that fails to start stops those started before it.

`tests/test_services.py` drives each order with events.

## View state

`MainView.save_state` and `MainView.load_state` serialize the view tree with the `cattrs`
converter `CONVERTER` of `composeui.core.view`. A new view field must stay serializable, or
be excluded:

- Fields of the types in `_OMITTED_TYPES` (`Signal`, `Renderer`, `RendererContainer`,
  `threading.Timer`) are skipped automatically, and so are fields of a `DialogView`, a
  `LanguageMenu`, a `ThemeMenu` or `StatusZones`: what the app asks, how it shows, and what it
  does now are not [study](../user-guide/core-concepts.md#studies) data.
- Other fields that cannot be serialized, such as `Validator` fields, and the app's setup,
  such as a shortcut or a number field's `decimals`, take the `OMIT` metadata key.
- A password's `text` takes `OMIT` too, but New and Open set it back to a new study's
  (`View._start_again`). They leave the other `OMIT` fields as they are.
- A field that a study leaves out but a session keeps, such as the tab shown, takes `SESSION` with
  `OMIT`, and what the app shows now, such as a progress bar or a badge, `SESSION` with `UI_TEXT`.
  `save_reloaded_state` saves these fields apart from the study (`session_data`), for a reload and
  for an idle web session. `load_reloaded_state` sets the `UI_TEXT` ones back before the study opens
  (`load_shown_session_data`), so that a callback of `loaded` shows them anew from the data, and the
  others after it (`load_session_data`), so that the user's place wins. A `UI_TEXT` one whose
  initial value the code changed takes the new value (`_without_code_edits`), and all of them go
  back to what the app showed before when the study is dropped. A field that already shows the saved
  value stays as it is: a text that follows the language stays one. Then it emits
  `MainView.session_restored`. The app's setup is never `SESSION`: the session would set it after
  the code, and hide a change of the code at a reload. A notification isn't `SESSION` either. The
  session would show it again without the timer that removes it. A view whose content no field
  holds, such as a console's lines and their styles, gives it in `View._session_content`, and shows
  it again in `View._load_session_content`. `session_data` walks the views of fields only, not those
  of a list such as a `ListView`'s: the web keeps a session in memory while those show what it would
  lose.
- Text that the app's code sets, not the user, takes the `UI_TEXT` metadata key, and so does
  what the app shows now, such as a progress bar's `value`. See
  [Saving and loading state](../user-guide/saving-and-loading-state.md).
- **A run is no unsaved change.** `Task.disables` and `Task.cancel_with` record the `is_enabled` of
  their views from before the task (`View._leave_to_task`). A study holds that value, not the one
  that the task sets. The value isn't left out: a `DownloadView` gives itself to a task at its first
  click, and a field gone from the study would be a change too. After New and Open,
  `Jobs._set_views` sets the field again.
- **A shown result is no unsaved change by itself.** `Task.show_state` records the `is_visible` of
  its views in the same way, but only the digest that finds unsaved changes reads the recorded
  value. A study file holds what the views show, as it can hold the result too. After Open, the
  views stay as the file has them until the task's next run (`Jobs._show_as_saved`).
- **A field that a study lacks takes a new study's value.** `check_state_data` applies the
  data to a new view from `build_initial_view`. The load keeps that view (`_checked_initial`) and
  gives `_apply_state` its values for the study fields that the data lacks, in the fields' order:
  a choice and a table of records' records first, then the other fields. A view field stays the
  live view, with its renderer, and only its own fields change. A field that the view sets itself
  (`init=False`) keeps its value, unless it holds a view: a study saves and loads this view too.
- **Save refuses what Open would refuse.** `MainView.file_data` reads each value again by its
  field's type (`_check_opens`). It doesn't call `check_state_data`, which builds a new view: that
  takes 0.8 s for the gallery, on the main thread at each autosave. So it refuses nothing that Open
  takes, but Open can refuse more, such as a value that a field's validator refuses. A reload after
  an edit of the code skips the check, as the new code can give the field another type. The check
  takes about 0.6 s for a table of 200,000 records, so the File menu's Save and the autosave run it
  in their thread, before they write: `_data_to_save` lists the values and their types on the main
  thread, and the check reads no view. A table that overrides `structure_records` is checked at once
  on the main thread, as its method can read the view. The autosave tells the user of a
  refused value at its next tick, unless the study changed since: then only if it is refused again.
- **A value that no longer fits is left out.** A view that drops a saved value as it loads, such as
  a table's selection beyond its rows (`TableMixin.loadable`) or a choice no longer offered, calls
  `leave_out`, not the log. During a load (`MainView.load_state_data`), the context variable
  `_left_out` collects these values: the check's pass on a new view drops them, and the load logs
  them once it ends. `open_study` then warns of their count after `loaded`, also when a callback of
  `loaded` raises, naming the user's file (`open_named_study` for the web's upload and `-f`, which
  the web opens before the session renders). A reload, a web session's wake and a restore of the
  unsaved work warn once the user's file is back (`MainView._tell_left_out_of_study`): within a
  reload, the file opened is the scratch save. Elsewhere, `leave_out` logs at once.
- **A study read only before it changes.** A callback that isn't the user's, such as that of a job
  started with the study, leaves a study without unsaved changes so (`Jobs._keep_saved`). To know
  that the study had none, `MainView._keeping_saved` reads it whole, which takes as long as the
  study is large. `watch_writes` tells it of each write of a field, before the field changes. So
  it reads the study at the first write of a field that the study holds, and again after the
  callback. Without such a write, it reads nothing. A write that `watch_writes` doesn't hear, such
  as an object changed in place, leaves the study with unsaved changes, never the reverse.
- **Save and Open leave the main thread on Qt and Textual.** File's Save and Open give the work to
  the main view's `FileWork` (`core/_filework.py`), which does one work at a time. The main thread
  waits 0.3 s for it, so that a small study shows no dialog, then opens `MainView.file_progress`.
  Meanwhile, New, Open and Exit do nothing.
  - **A Save reads the study on the main thread** (`StudySaving`): the views' state and
    `data_version`, then the data that `Model._pin_data` pins. Its `write` runs in a thread that the
    app's exit waits for (`Jobs._work_apart`). Its `finish` marks the study saved as it was read: a
    change made meanwhile stays unsaved. When the app's code opened another study meanwhile, it
    marks nothing, else the next Save would write that study over the file.
  - **An Open changes nothing in its thread** (`StudyOpening.read`). Its `finish` puts the study in
    the model and the views on the main thread, with the dialog still shown.
  - **A long step works a part at a time.** `write_json` and `digest_json` write 5,000 values at
    once, as `json.dumps` lets no other thread run meanwhile. A database is copied 4 MiB at a time,
    and so is a member of the study's archive. Cancel stops the work between two parts. `json.loads`
    has no parts: an Open reads the views' state in one step. Nor has a Save's check of one value,
    such as a table's records.
  - **An Open fills one new study to check the file,** and loads the file with it
    (`MainView._checking_once`). Python's garbage collection waits meanwhile, as it would read all
    the values again and again.
  - **The app's code stays on the main thread:** an overridden `save_state` or `load_state`,
    `Model.save_data` and `open_data`, and the migrations of a database (`_Engine.can_read_apart`).
    A model's `data_writer` and `data_reader` are used only while no subclass overrides `save_data`
    or `open_data` alone, whose data they don't know (`Model._is_used`). The check
    of a study being saved is an exception: it runs the app's hooks of `CONVERTER` in the thread.
  - **On the web,** the request does the work at once, in its own thread.

## Temporary files and the exit

- **A folder per process.** `scratch_directory` (`core/_files.py`) gives each process a folder in
  `composeui-scratch-<uid>` (`composeui-scratch` on Windows), in the system's temporary folder. The
  SQLite model's scratch databases, a study's temporary files, the web's uploads and idle sessions,
  and a reload's state go in it. The process holds a SQLite lock on its `lock.sqlite` while it runs.
  The operating system releases the lock however the process ends.
- **A start removes a crash's files.** `Application` removes the folders that no process holds. It
  leaves a folder younger than a minute: its process locks it only once it made it. When another
  user owns `composeui-scratch-<uid>`, or may write in it, or a file is at its path, the process
  uses a folder of `mkdtemp` instead, which no start removes. A file that another user puts at that
  path doesn't stop the app.
- **Unfinished files beside the user's.** `partial_path` names a file beside its destination,
  renamed over it once complete. It first records the file's path in the process's folder. A
  start removes the files that an abandoned folder records.
- **A reload's child holds its supervisor's folder** (`hold_scratch`). If the supervisor is
  killed first, the child's files stay until the child ends.
- **The exit waits for the writes.** A connection closed during another thread's statement crashes
  the process. Each database of the SQLite model counts the turns and the readers that use it. At
  Python's exit, `_close_at_exit` refuses new uses: a job's thread waits for the process's end, and
  the main thread gets `RefusedError`. Both are refused outside the model's locks
  (`_refuse_at_exit`): a job's thread that waits holds no lock that the main thread needs. The exit
  waits `EXIT_WAIT_SECONDS` for the uses to end. It then interrupts the statements left, on the
  turns' connection and on the readers' connections, and waits `INTERRUPTED_WAIT_SECONDS`. It then
  closes each database that no thread uses, and that no other thread still running made. Python runs
  the `weakref` finalizers before: a database's finalizer is kept off Python's exit, and a close
  detaches it to run it. A web server that stops waits in the same way for the databases of the
  sessions that it closed (`wait_for_closed_writes`): uvicorn ends without Python's exit.

## A button click

An event goes from the toolkit's widget to the view, and a change goes back from the view to
the toolkit's widget. For example, a page has a `ButtonView` and a `LabelView`. A callback
connected to the button's `clicked` signal sets the label's `text` to "Done". On every backend,
one click does this:

![Each backend turns the click into the view's clicked signal. In composeui.core, the signal runs the callback, which sets the label's text, and notify_renderer calls refresh_attribute. Each backend's label handler then shows the value.](../images/button-click.svg)

1. **The button's renderer emits the view's signal.** It turns the toolkit's click into the
   `clicked` signal of the `ButtonView`.
2. **The signal runs the callback.** `Signal.emit` calls each connected callback, with the
   arguments that it injects (see [Signals](#signals)).
3. **The view notifies its renderer.** The callback sets `label.text = "Done"`.
   `notify_renderer` compares the new value with the old one, and calls
   `refresh_attribute("text", "Done")` on the label's renderer.
4. **The renderer shows the value.** The `"text"` handler of the label renderer's
   `_refresh_dispatcher` changes the toolkit's widget.

When the app has [reactive methods](#reactive-methods), they run in the same `emit`, once the
callbacks of step 2 are done, and the fields that they set take step 3 too.

Steps 2 and 3 are in `composeui.core`, and are the same on every backend. Steps 1 and 4 are
the backend's:

- **Qt.** The button is a `QPushButton`. Its Qt `clicked` signal calls
  `QtButtonRenderer._emit_clicked`, which emits the view's `clicked`. The click and the callback
  run in Qt's event loop, on the main thread. The label's `"text"` handler calls
  `QLabel.setText`. `QtWidgetRenderer.refresh_attribute` blocks the widget's signals while it
  sets the value. So the widget does not send the app's own change back to the view as an edit
  of the user.
- **Textual.** The button is a `ComposeButton`, a Textual `Button`. Its `on_button_pressed`
  emits its own `clicked` signal, which is connected to the view's. The click and the callback
  run in the app's event loop. The label's `"text"` handler calls `Label.update`.
  `TextualWidgetRenderer.refresh_attribute` goes through `call_on_main_thread`, which calls the
  handler directly on the app's own thread, and blocks the messages of the widget's class while it
  sets the value, as Qt's signals. A widget that is not mounted yet, for example on a
  screen that is not shown, gets its state when it is mounted (`_is_waiting_to_mount`).
- **The web.** The button is a `<button>` element in the browser. htmx posts the click to the
  server, and `WebButtonRenderer.dispatch` emits the view's `clicked`. No widget lives between
  two requests. So the label's `"text"` handler, `_mark_dirty`, changes nothing in the page: it
  marks the renderer dirty, and the server sends the label's fragment in its response. See
  [A button click on the web](web-backend.md#a-button-click-on-the-web).

A change can also come from another thread, for example a job's. `call_on_main_thread` hands
it over:

- **Qt.** It queues the change on Qt's main thread (`_MainThreadInvoker`).
- **Textual.** It runs the change with `App.call_from_thread`.
- **The web.** It runs the change under the session's lock. The next response, or the next
  fetch of `/_composeui/jobs`, sends the change.
