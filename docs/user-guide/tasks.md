# Tasks

A `Task` is an object that a view keeps: it starts new jobs for the same function, such as an import
that the user runs again, and tracks their progress and results. These sections show how to make
one, show its state, ask before it is stopped, show its runs sooner on the web, and repeat it. To
choose between a job and a task, see
[Job or task](threads.md#job-or-task-which-should-you-use).
[Progress and canceling](threads.md#progress-and-canceling) explains the jobs that a task runs.
For a long computation in Python, see
[Call a function in another process](threads.md#call-a-function-in-another-process).

## Reusable loading tasks

Keep one task for the **Import** button so a second click cannot start another import while
the first is in progress. Create the task and connect its signals once. On each request,
call `import_file(path)`. The `changed` callback shows progress, and `finished` or `failed`
shows the outcome.

```python
import csv

import composeui as cui


def read_rows(job: cui.Job[list[list[str]], int], path: str) -> list[list[str]]:
    rows = []
    with open(path, encoding="utf-8", newline="") as file:
        for row in csv.reader(file):
            job.raise_if_canceled()
            rows.append(row)
            job.report_progress(len(rows))
    return rows


@cui.define_view
class ImportView(cui.MainView):
    status: cui.LabelView = cui.child(cui.LabelView, text="Ready")

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.loader = self.jobs.task(read_rows)
        self.loader.changed.connect(self.show_progress)
        self.loader.finished.connect(self.show_rows)
        self.loader.failed.connect(self.show_error)

    def import_file(self, path: str) -> None:
        self.loader.start(path)

    def show_progress(self) -> None:
        if self.loader.is_running:
            self.status.text = f"Processed {self.loader.progress or 0} rows"

    def show_rows(self, rows: list[list[str]]) -> None:
        self.status.text = f"Done: {len(rows)} rows"

    def show_error(self, error: Exception) -> None:
        self.status.text = f"Failed: {error}"
```

Use `main_view.jobs.task(work)` in the main view, or
[`self.build_task(work)`](#a-task-of-another-view) in another view.

- **Its state.** These attributes are read-only.
  - `is_running` stays true until the task receives the outcome.
  - `progress` holds the last value reported, also once the run is over.
  - `result` holds the result of a run that succeeded, and `error` the exception of a run
    that failed. `progress`, `result`, and `error` are `None` while they have no value.
  - `has_result` tells a run that succeeded with a result of `None` from an idle task or a
    task that failed.
  - A run of [`start_latest`](#run-the-latest-call-only) or of a
    [repeating task](#repeat-a-task) keeps the result of the run before until its own outcome. A
    failure then clears `result` and `has_result`. To keep a result after a failure, copy it in a
    `finished` callback.
  - When such a run is canceled and raises `JobCanceledError`, as `job.raise_if_canceled()` does,
    the task keeps the result of the run before. `error` then holds the `JobCanceledError`, and
    `failed` emits.
- **Start again.** `start` clears `progress`, `result`, and `error`, emits `changed` with
  `is_running` true, and returns `True`. While the task runs, another `start` returns
  `False`: it changes nothing and starts no function. Other tasks and jobs can run at the
  same time. A `finished` or `failed` callback can start the next run. For an input that
  changes quickly, use [`start_latest`](#run-the-latest-call-only) instead.
- **Cancel and drop.** `task.cancel()` asks only the current run of this task to stop, and the
  function still returns its outcome. `jobs.cancel()` cancels every run. Call both from app
  setup or a callback: from the function of a job, they raise `CalledInJobError`. A job cancels
  itself with `job.cancel()`. New, Open, closing the app, and `jobs.drop()` clear the state of
  every task and emit `changed`, also for a task that is over. The progress and the outcome of a
  dropped run never reach the task, so they cannot overwrite a new run.
- **One callback per outcome.** Connect `finished` to show a result, and `failed` to show an
  error. Their callbacks get the result or the exception, so they read no state. `changed`
  then only shows that a run is in progress. New, Open, and `jobs.drop()` emit neither.
- **Each progress value.** `progress` holds only the last value, and `changed` also emits
  for a start, a cancel, and an outcome. To use each value once, such as a chunk of output
  that a `ConsoleView` appends, connect `progress_reported`: its callbacks get the value.
- **Callbacks and types.** The callbacks of `changed`, `progress_reported`, `finished`, and
  `failed` can ask for `main_view` and `model`. The annotations of the function give the
  types of `result`, `progress`, and the arguments of `start`.
- **Where to start.** Create and start a task from app setup or a callback. From the
  function of a job, both operations raise `CalledInJobError`.
- **Errors.** A task follows the [rules of a job](threads.md#how-jobs-behave) for failures and
  programming errors. After a programming error, `error` and `result` are `None`,
  `has_result` is false, and the task can start a new run.
- **Not study data.** Create the task in `__attrs_post_init__`, as an attribute of the instance,
  not as a view field. The [study](core-concepts.md#studies) then does not save it. New and Open
  keep the same task, and clear its state with the jobs of the study.

## A task of another view

`view.build_task(work)` builds a task in a view that is not the main view, such as a panel or a row
of a `ListView`. The jobs of the main view that holds the view run it. Build it in the view's
`__attrs_post_init__`, as a main view does. A main view can call `self.build_task(work)` too.

```python
import composeui as cui


def read_rows(_job: cui.Job[int], count: int) -> int:
    return count


@cui.define_view
class RowsPanel(cui.VerticalView):
    status: cui.LabelView = cui.child(cui.LabelView)
    rows: cui.LabelView = cui.child(cui.LabelView)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.loader = self.build_task(read_rows)
        self.loader.show_state(self.status, views=[self.rows])
        self.loader.finished.connect(self.show_rows)

    def show_rows(self, count: int) -> None:
        self.rows.text = f"{count} rows"


@cui.define_view
class PanelView(cui.MainView):
    panel: RowsPanel = cui.child(RowsPanel)


main_view = PanelView()
main_view.panel.loader.start(3)
main_view.jobs.wait()  # Only for a main view with no toolkit.
assert main_view.panel.rows.text == "3 rows"
```

- **Its main view's jobs.** The view's task can start once a main view holds the view: once
  the main view is built, or once a `ListView` builds the row. Until then, `start` and
  `start_latest` raise `RuntimeError`. `show_state`, `disables`, `cancel_with`, and the
  reactive methods follow the task before it starts.
- **A row removed.** When a `ListView` removes the view of a row, the task of the view cancels
  its run. The outcome of that run, and the task's `changed` signal, then reach no view. The
  task cannot start again. A changed record also gets a new view, unless `update_item` shows
  the change in the old one.
- **The same task.** The rules of [Reusable loading tasks](#reusable-loading-tasks) apply to
  it: New, Open, and `jobs.drop()` reset it with the other tasks.

## Run the latest call only

Connect the input to `task.start_latest(...)` so a new search replaces a pending or
running search. If the user types `cats` while the search for `cat` is still running,
the result for `cat` no longer reaches the view.

```python
import composeui as cui


def search_titles(job: cui.Job[list[str]], query: str) -> list[str]:
    matches = []
    for title in ("Cat care", "Big cats", "Bird watching"):
        job.raise_if_canceled()
        if query.casefold() in title.casefold():
            matches.append(title)
    return matches


@cui.define_view
class SearchView(cui.MainView):
    query: cui.InputView = cui.child(cui.InputView)
    results: cui.LabelView = cui.child(cui.LabelView)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.search = self.jobs.task(search_titles)
        self.query.text_changed.connect(self.search.start_latest)
        self.search.finished.connect(self.show_results)

    def show_results(self, titles: list[str]) -> None:
        self.results.text = ", ".join(titles) or "No matches"


main_view = SearchView()
for query in ("cat", "cats"):  # As the user types.
    main_view.query.text_changed.emit(query)
main_view.jobs.wait()  # Only for a main view with no toolkit.
assert main_view.results.text == "Big cats"
```

- **It waits first.** A run waits `debounce` seconds before it calls the function: 0.2 by
  default, or the `debounce` that `jobs.task(work, debounce=...)` gives. A newer call in that
  time replaces the run before the function starts. Several quick keystrokes can lead to
  just one call to the function.
- **The latest wins.** A newer call asks the current run to stop and drops its progress
  and outcome. `finished` and `failed` do not emit for a replaced run. The worker can
  check `job.is_canceled` or call `job.raise_if_canceled()` to stop early. Replacing a
  run does not undo effects such as writes to a file.
- **Its state.** `start_latest` clears `progress` and `error`, and emits `changed` with
  `is_running` true. `result` keeps the last result until the outcome of the new run, and a
  failure clears it. It returns nothing. While its run is in progress, `start` returns `False`,
  as for a run of `start`.
- **Where to start.** As with `start`, call it from app setup or a callback. From the
  function of a job, it raises `CalledInJobError`.
- **From a reactive method.** A [reactive method](reactive-methods.md#slow-work-in-a-task) can
  call `start_latest` with the fields that it reads, and another one show the result.

## Show a task's state

`task.show_state(status, views=...)` shows the state of the task in `status`, a
`LabelView`, and shows `views` only once the task has a result. It replaces a `changed`
callback that shows the loading and the error:

```python
import composeui as cui


def read_rows(_job: cui.Job[int], count: int) -> int:
    return count


@cui.define_view
class RowsView(cui.MainView):
    status: cui.LabelView = cui.child(cui.LabelView)
    chart: cui.ChartView = cui.child(cui.ChartView)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.loader = self.jobs.task(read_rows)
        self.loader.show_state(
            self.status, views=[self.chart], failed_text="Can't read the rows: {error}"
        )


main_view = RowsView()
assert main_view.status.text == "Loading..."
assert not main_view.chart.is_visible
main_view.loader.start(3)
main_view.jobs.wait()  # Only for a main view with no toolkit.
assert not main_view.status.is_visible
assert main_view.chart.is_visible
```

- **Its texts.** `status` shows `loading_text`, then `progress_text` once the run reports
  progress, or `failed_text` after a failure. By default, they are "Loading...",
  "Loading... ({progress})", and "Failed: {error}". `{progress}` and `{error}` take the
  task's `progress` and `error`, with a format if you give one, such as `{progress:,}`.
- **Translated.** The label translates the texts into the main view's language. ComposeUI's
  catalogs hold the default texts, and the app's catalogs hold the texts that it gives.
- **From now on.** It shows the state at once, also before the first run: `status` shows
  `loading_text`, and `views` are hidden. A failure, New, and `jobs.drop()` clear the
  result: `views` hide again until the next run has a result. A canceled run that raises
  `JobCanceledError` leaves the result of the run before, and `views`, as they were.
- **An opened study.** Open clears the result, but leaves `status` and `views` visible or hidden as
  they were saved, until the next run starts. A chart saved with its series is thus shown again,
  although `has_result` is false. A study saved without a result shows `loading_text`. When it does
  not hold what a view shows, such as the rows of a query, start the task in a callback of
  `loaded`.
- **No unsaved change.** To show or hide `status` and `views` is no
  [unsaved change](saving-and-loading-state.md#unsaved-changes). A result that the study holds, such
  as the series of a chart, is one.
- **As a reactive method.** It follows the state of the task as a
  [reactive method](reactive-methods.md#helpers-that-follow-their-inputs) of `status` does:
  after the event that changed the state, with the other methods.
- **With the other signals.** Connect `finished` to give the views their data. `changed`,
  `finished`, and `failed` keep their other callbacks.

The [Uber pickups example](../../src/examples/uberpickups.py) imports its CSV file in a
loading task. `show_state` shows the count of rows read or the error in a status line, and
the chart and the map once the task has a result. Its
[reactive methods](reactive-methods.md) give them their data.

For a run that the user must wait for, such as an import, `task.show_progress(dialog)` opens a
[progress dialog](../widgets/dialogs.md#progress-dialog) while it goes on.

## Disable views while a task runs

`task.disables(*views)` disables `views` while the task runs, such as the fields of its run
and its Run button. `task.cancel_with(*controls)` cancels the run when one of `controls` is
clicked: a `ButtonView`, or an `ActionView` of a menu or a toolbar, such as Stop. They replace
the callbacks that enable and disable the controls at each start and outcome:

```python
import composeui as cui


def solve(job: cui.Job[str], study: str) -> str:
    while job.sleep(0.01):  # Solve the study here, a step at a time.
        pass
    return f"{study}: stopped"


@cui.define_view
class SolverForm(cui.FormView):
    study: cui.FormInputView = cui.child(cui.FormInputView, label="Study", text="beam.comm")


@cui.define_view
class SolverView(cui.MainView):
    form: SolverForm = cui.child(SolverForm)
    run: cui.ButtonView = cui.child(cui.ButtonView, text="Run")
    stop: cui.ButtonView = cui.child(cui.ButtonView, text="Stop")

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.solver = self.jobs.task(solve)
        self.solver.disables(self.form.study, self.run)
        self.solver.cancel_with(self.stop)
        self.run.clicked.connect(lambda: self.solver.start(self.form.study.text))


main_view = SolverView()
assert not main_view.stop.is_enabled
main_view.run.clicked.emit()
assert not main_view.run.is_enabled
main_view.stop.clicked.emit()
assert not main_view.stop.is_enabled  # Asked to stop: it can't be asked again.
main_view.jobs.wait()  # Only for a main view with no toolkit.
assert main_view.run.is_enabled
assert main_view.solver.result == "beam.comm: stopped"
```

- **From now on.** The task sets `is_enabled` at once, then at each start and outcome: a
  success, a failure, or the end of a canceled run. New, Open, and `jobs.drop()` end the
  run, and the views come back too.
- **Asked to stop.** `cancel_with`'s controls are enabled only while a run is in progress, or
  while the task [repeats](#repeat-a-task), until it is asked to stop. `task.cancel()` sets
  `is_canceled`, and `changed` emits: a `changed` callback can show "Stopping..." until the run
  is over.
- **The task's views.** The task alone sets their `is_enabled`: do not set it from another
  callback or a reactive method too. For a view with a condition of its own, give it to
  `disables` as `enabled_if`. The view is then enabled only while the task is not running
  and the condition is true:

  ```python
  # in the `__attrs_post_init__` of a main view with a `form` and a `run` button
  self.solver.disables(self.run, enabled_if=lambda: self.form.study.text != "")
  ```

  The task checks the condition again each time a view field or a task's state that it reads
  changes, as a [reactive method](reactive-methods.md) does. An empty study then disables Run,
  also after a run.
- **No unsaved change.** A study does not save whether the task's views are enabled. A run is
  thus no [unsaved change](saving-and-loading-state.md#unsaved-changes) by itself. What the user
  edits during a run still is.

## Ask before a calculation is stopped

New, Open and Exit stop the jobs, and lose the result of a run in progress. For a long calculation,
build the task with `asks_before_close=True`. New, Open and Exit then ask first: "A calculation is
running. Stop it?", with Stop and Cancel. Cancel leaves the calculation running:

```python
import composeui as cui


def solve(job: cui.Job[str]) -> str:
    while job.sleep(0.01):  # Solve the study here, a step at a time.
        pass
    return "stopped"


@cui.define_view
class SolverView(cui.MainView):
    run: cui.ButtonView = cui.child(cui.ButtonView, text="Run")

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.solver = self.jobs.task(solve, asks_before_close=True)
        self.run.clicked.connect(self.solver.start)


main_view = SolverView()
main_view.run.clicked.emit()
main_view.ask_discard_changes(main_view.reset_state)  # As New does.
assert main_view.stop_run.is_visible
main_view.stop_run.accept()  # Stop
assert not main_view.solver.is_running
main_view.jobs.wait()  # Only for a main view with no toolkit.
```

- **One question.** When the study also has
  [unsaved changes](saving-and-loading-state.md#unsaved-changes), one question asks about both: "A
  calculation is running, and the study has unsaved changes. Stop the calculation and discard the
  changes?"
- **A run that ends during the question.** When its result changes the study, Stop then asks whether
  to discard the changes, in an app with a File menu.
- **Only while it runs.** Nothing asks about a run that was asked to stop, or while a task that
  [repeats](#repeat-a-task) waits for its next run.
- **Without a File menu.** On Qt and Textual, closing the app asks too, although such an app never
  asks about unsaved changes.
- **From your own action.** `main_view.ask_discard_changes(proceed)` asks in the same way. The
  question stops nothing itself: `proceed` stops the run, as `reset_state` and `close` do, or with
  `main_view.jobs.drop()`.
- **On the web,** New and Open ask. Closing the tab does not: the run goes on as long as the
  session.

## Show a run sooner on the web

On the web, the page asks the server for what a run changed. It asks 0.05 seconds after the start of
the run. Between two requests, it then waits half of the time since the start: 0.05 seconds at
least, and 0.3 seconds at most. So a short run shows soon.

Once a run has lasted 2 seconds, the server tells the page when something changed. The page then
asks only for a change, no more often than before, and asks at once when the run ends. So a run that
reports nothing costs no request. A hidden tab goes on asking by itself, with the waits above. So do
the tabs past the third of one browser, and a page behind a proxy that keeps the server's messages
(see [Deploy behind nginx](../deploying/deploying-behind-a-proxy.md#deploy-behind-nginx)).

For a run that changes the page all the time, such as a chart that follows a simulation, give the
task a `DisplayDelay` with a shorter `longest`:

```python
import composeui as cui


def simulate(job: cui.Job[None, float]) -> None:
    temperature = 20.0
    while job.sleep(0.02):
        temperature += (80.0 - temperature) * 0.01
        job.report_progress(temperature)


@cui.define_view
class SimulationView(cui.MainView):
    run: cui.ButtonView = cui.child(cui.ButtonView, text="Run")
    stop: cui.ButtonView = cui.child(cui.ButtonView, text="Stop")
    temperature: cui.LabelView = cui.child(cui.LabelView, text="20.0 °C")

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        delay = cui.DisplayDelay(longest=0.1)
        self.simulation = self.jobs.task(simulate, display_delay=delay)
        self.simulation.cancel_with(self.stop)
        self.simulation.progress_reported.connect(self.show_temperature)
        self.run.clicked.connect(self.start)

    def start(self) -> None:
        self.simulation.start()

    def show_temperature(self, value: float) -> None:
        self.temperature.text = f"{value:.1f} °C"


main_view = SimulationView()
main_view.run.clicked.emit()
main_view.jobs.wait(until=lambda: main_view.temperature.text != "20.0 °C")
main_view.stop.clicked.emit()
main_view.jobs.wait()  # Only for a main view with no toolkit.
assert not main_view.simulation.is_running
```

The page then shows about 9 values per second, instead of 3.

- **`first`** is the number of seconds from the start of the run to the first request, 0.05 by
  default. It is also the least wait between two requests, except after a cancel. It is 0.02 or
  more.
- **`growth`** is the part of the time since the start that the page waits before the next request,
  0.5 by default. With 0.25, the page asks more often at the start of a run.
- **`longest`** is the most seconds between two requests, 0.3 by default. For a calculation of
  several hours, a longer one such as 2 seconds costs the server less. It is `first` or more: for a
  `longest` below 0.05, set `first` too.
- **The same wait each time.** Give `first` and `longest` the same value.
- **Several runs at once.** Each run has its own waits. The page asks after the shortest one. A job
  that `jobs.start` runs has the default waits.
- **A wait under way.** In the first 2 seconds of a run, the page can't shorten it, unless the user
  acts. When a callback of a run starts another job, the page asks for the first time after the wait
  that the first run left, up to its `longest`.
- **After a cancel,** the page asks after 0.05 seconds, then waits up to 0.3 seconds. A longer
  `DisplayDelay` doesn't change this, and a shorter one still applies.
- **With `start_latest`,** the first request comes `first` seconds after the `debounce` wait. This
  first wait can thus be longer than `longest`.
- **The server's load.** Each request sends what changed since the one before. A short `longest`
  makes the server send a chart or a table more often, for each session.
- **Runs that the user doesn't start.** When a callback of a run starts the next one, a task
  repeats, or another session's change starts a run, the time counts from the last run that the user
  started. So 100 files read one after another cost no more requests than one long run. A run that
  the user starts, such as with a click, always shows soon.
- **On Qt and Textual,** a run's changes show at once. These backends don't use `display_delay`.

In another view, `self.build_task(work, display_delay=...)` takes it too. To change it later, set
`task.display_delay`: the next run uses it. A repeating task that waits for its next run uses its
`longest` at once.

## Repeat a task

A task built with `every` runs again and again, with the same arguments, until it stops. Use it to
poll a server, a folder, or the jobs of a cluster:

```python
from pathlib import Path

import composeui as cui

RESULTS = Path("results")


def count_results(_job: cui.Job[int], folder: Path) -> int:  # in its thread
    return len(list(folder.glob("*.rmed")))


@cui.define_view
class MonitorView(cui.MainView):
    status: cui.LabelView = cui.child(cui.LabelView, text="Not checked yet")
    stop: cui.ButtonView = cui.child(cui.ButtonView, text="Stop")

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.checker = self.jobs.task(count_results, every=30.0)
        self.checker.cancel_with(self.stop)
        self.checker.finished.connect(self.show_count)
        self.checker.failed.connect(self.show_error)
        self.loaded.connect(self.start_checking)

    def start_checking(self) -> None:
        self.checker.start(RESULTS)

    def show_count(self, count: int) -> None:
        self.status.text = f"{count} results"

    def show_error(self, error: Exception) -> None:
        self.status.text = f"Not checked: {error}"


main_view = MonitorView()
main_view.start_checking()
main_view.jobs.wait()  # Only for a main view with no toolkit.
assert main_view.status.text == "0 results"
main_view.checker.cancel()
```

`self.build_task(work, every=30.0)` builds one in another view.

- **When it runs.** `start` runs the function at once. Each next run starts `every` seconds
  after the run before ends, so two runs never overlap, and a slow server gets no requests
  in line.
- **Its state between runs.** `is_running` is true only during a run, and `is_repeating` from
  the start until the task stops. A run keeps `result` and `has_result` of the run before until
  its own outcome: [`show_state`](#show-a-tasks-state) does not show "Loading..." again at each
  run. A failure clears the result, and `error` holds the failure until a run succeeds. Until
  that run, `show_state` hides its `views` and shows the error. `finished`, `failed`,
  `progress_reported`, and `changed` emit for each run.
- **After a failure.** The next run waits `backoff` times longer (2 by default) at each failure in
  a row, up to `max_wait` seconds: ten times `every` by default. The first run that succeeds
  sets the wait back to `every`.
- **Stop.** `task.cancel()` stops the repeat: no run follows, and a run in progress still gives its
  outcome. If that run raises `JobCanceledError`, the task keeps the result of the run before, and
  `show_state` keeps its `views` visible. `cancel_with`'s controls are enabled while the task
  repeats, also between two runs. `jobs.cancel()` stops every task that repeats, during a run or
  between two. A programming error stops it too.
- **New and Open.** New, Open, and closing the app stop every repeat, as they drop the other
  jobs. Start it again in a `loaded` callback, as above, for the study that opens. The runs of
  a task started there, or by the app's start, are not a change of the user's: they give what
  the next start gives again (`has_unsaved_changes`).
- **Start again.** While the task repeats, `start` returns `False`. `start_latest` replaces the
  current run and the arguments of the next ones, and the waits start again from its run.
- **On the web.** While a task only waits, the page asks the server for its changes once each
  `every`, or each `longest` of its [`DisplayDelay`](#show-a-run-sooner-on-the-web) when that is
  longer: 0.3 seconds by default. With a `shared` database, the server tells the page instead. For a
  shorter `every`, set a shorter `longest`. During a run, the page asks as for any other run. A
  session that goes to disk (`session_idle`) or ends starts no more runs. When a session comes back
  from disk, its `loaded` callbacks start its tasks again: start a repeating task there, not only
  from a button.
- **Without a toolkit.** `jobs.wait()` emits the outcome of the run in progress. A later call
  starts a run that is due. To wait for a later run, give `wait` a condition that the run
  makes true, such as `jobs.wait(until=lambda: len(values) == 3)` for a `finished` callback
  that keeps the values in a list. Then `wait` also waits for the timer.

The [Vélib' example](../../src/examples/velib.py) reads a live feed every minute with a
repeating task.
