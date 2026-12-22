# Running work in threads

A slow operation can freeze the app if it runs on the main thread. Use a `Job` or a `Task`
to run the function in a worker thread instead. For example, a simulation app runs its solver in
a thread, and the user can still read the previous results.

Each main view has its jobs in `main_view.jobs`. `main_view.jobs.start(solve, case)` calls
`solve(job, case)` in a thread: the function always gets its `Job` first, then your arguments. It
uses the `job` to report its progress and to stop when the user cancels.

## Job or task: which should you use?

A `Job` represents one run. A `Task` is an object you keep: it starts new jobs for the same
function and tracks their progress and results. To choose, ask what should happen if the user
triggers the action again while a run is in progress.

| What should happen? | Use | Example |
| --- | --- | --- |
| Start another independent run. | `jobs.start(...)` | [Export two different files](#independent-exports-with-jobs). |
| Refuse the new run. It is not queued. | `task.start(...)` | [Ignore a second click on **Import**](#reusable-loading-tasks). |
| Replace the previous request. Ignore its progress and outcome. | `task.start_latest(...)` | [Update search results as the user types](#run-the-latest-call-only). |

## Independent exports with jobs

Use `jobs.start(...)` when both exports matter. The second export can start before the
first one finishes. Connect `finished` to each job so both completions appear in the
log. Update the view in the callback, not in the export function.

```python
import csv

import composeui as cui


def export_rows(job: cui.Job[str], path: str, rows: tuple[tuple[str, ...], ...]) -> str:
    with open(path, "w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        for row in rows:
            job.raise_if_canceled()
            writer.writerow(row)
    return path


@cui.define_view
class ExportView(cui.MainView):
    log: cui.ConsoleView = cui.child(cui.ConsoleView)

    def export(self, path: str, rows: tuple[tuple[str, ...], ...]) -> None:
        job = self.jobs.start(export_rows, path, rows)
        job.finished.connect(self.show_export)

    def show_export(self, path: str) -> None:
        self.log.append(f"Exported {path}\n")


main_view = ExportView()
main_view.export("stock.csv", (("Pipe", "12"),))
main_view.export("orders.csv", (("Valve", "3"),))
main_view.jobs.wait()  # Only for a main view with no toolkit.
```

Use a different destination for each export. The jobs can finish in either order.

- **Errors.** Connect `failed` to show an error, for example in a
  [notification](main-view.md#notifications). See [How jobs behave](#how-jobs-behave)
  for which exceptions it emits.
- **Callbacks** connected to the signals of a job get the `main_view` and `model` that they
  ask for, as for any signal.
- **Running or not.** `jobs.is_running` tells whether any job runs. `jobs.running_changed`
  emits it when it changes, for example to disable a Run button.
- **From another view.** A view that is not the main view runs its work with
  `self.build_task(work)` (see [A task of another view](#a-task-of-another-view)).

[`src/examples/taskview.py`](../../src/examples/taskview.py) runs 25 jobs at once, and cancels
them.

## Progress and canceling

- **Progress.** In the function, `job.report_progress(value)` reports a value of your
  choice, such as a count, a percentage, or a message. `job.progress` emits each value
  in the order of the reports, before `finished` or `failed`. Connect it as `finished`
  and `failed` are. Its callbacks can ask for `main_view` and `model` too.
  - Annotate the function's job as `Job[ResultT, ProgressT]`: the second type is the type
    of the values, and of the callbacks' argument. `Job[ResultT]` is a job without
    progress: its `ProgressT` is `None`.
  - A dropped job emits none of the values that still wait.
  - On Qt and Textual, the values reported while the main thread is busy come to it
    together. `job.progress` emits each one, and the reactive methods that they change run
    once after them, not once per value. So a job can report often, such as after each file
    that it copies.
  - `job.call_on_main_thread(callback)` runs a callback in order with progress reports,
    before the job's outcome. It uses the same [thread as the job's signals](#how-jobs-behave).
    A dropped job does not run pending callbacks.
- **Canceling.** `job.cancel()`, or `jobs.cancel()` for all the jobs, asks the functions to
  stop. Python cannot stop a thread, so each function checks `job.is_canceled`, or waits with
  `job.sleep(seconds)`, which returns False once the job is canceled. The function still
  finishes, and `finished` emits what it returned.
  - `job.raise_if_canceled()` raises `JobCanceledError` once the job is canceled. Call it
    where the function can stop without a result, also in the helpers it calls. The job then
    fails with `JobCanceledError`, which is logged as information only.

![The task view groups progress, the Cancel action, metrics, and task rows](../images/taskview-web.png)

To report rows processed, connect a callback right after starting the job:

```python
import composeui as cui


def process(job: cui.Job[int, int], count: int) -> int:
    for completed in range(1, count + 1):
        if job.is_canceled:
            return completed - 1
        # Process one row here.
        job.report_progress(completed)
    return count


def show_progress(completed: int, *, main_view: cui.MainView) -> None:
    main_view.status_bar.show_message(f"Processed {completed} rows")


main_view = cui.MainView()
job = main_view.jobs.start(process, 3)
job.progress.connect(show_progress)
main_view.jobs.wait()  # Only for a main view with no toolkit; apps use their event loop.
```

## Run an external program

In the [function of a job](#running-work-in-threads), `job.run_process(command)` runs a program,
such as a solver, and waits for it to exit. It returns the exit code of the program. Canceling the
job stops the program. To show the output of the program, pass `on_output=job.report_progress`,
and append each value to a [`ConsoleView`](../widgets/text-editor-and-console.md#console).

This app runs a small solver, a Python script that prints its residuals. For your program, replace
the list that `run_process` gets with its command, such as `["my_solver", "case.inp"]`:

```python
import sys

import composeui as cui

SOLVER = """
import time

for step in range(1, 11):
    print(f"Step {step}: residual {0.5 ** step:.1e}", flush=True)
    time.sleep(0.5)
"""


def run_solver(job: cui.Job[int, str]) -> int:  # in its thread
    return job.run_process([sys.executable, "-c", SOLVER], on_output=job.report_progress)


@cui.define_view
class SolverView(cui.MainView):
    app_title = "Solver"
    has_file_menu = False  # nothing to save

    start: cui.ButtonView = cui.child(cui.ButtonView, text="Run")
    stop: cui.ButtonView = cui.child(cui.ButtonView, text="Stop")
    output: cui.ConsoleView = cui.child(cui.ConsoleView)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.solver = self.jobs.task(run_solver, asks_before_close=True)
        self.solver.disables(self.start)  # while the solver runs
        self.solver.cancel_with(self.stop)
        self.solver.progress_reported.connect(self.output.append)
        self.solver.finished.connect(self._show_exit_code)
        self.solver.failed.connect(self._show_error)
        self.start.clicked.connect(self.solver.start)

    def _show_exit_code(self, exit_code: int) -> None:
        self.output.append(f"The solver ended with the code {exit_code}\n")

    def _show_error(self, error: Exception) -> None:
        self.output.append(f"The solver stopped: {error}\n")


if __name__ == "__main__":
    cui.run(SolverView)
```

Save it as `solver.py`, and run it with `composeui run solver.py`. Then open http://127.0.0.1:8000
in a browser, or add `--backend qt` for a window or `--backend textual` for a terminal. The app
keeps one [task](#reusable-loading-tasks), so a second click can't start the solver twice. A
program that the user stops, or that cannot start, emits `failed`, not `finished`.
[Disable views while a task runs](#disable-views-while-a-task-runs) explains `disables` and
`cancel_with`.

With `asks_before_close`, closing the window on Qt or quitting on Textual during a run first asks
"A calculation is running. Stop it?". On the web, closing the tab does not ask, as the run goes on:
see [Ask before a calculation is stopped](#ask-before-a-calculation-is-stopped).

- **Output.** `on_output` gets the output and the errors of the program as text, in the
  thread of the job, in the order that the program sends them. Without `on_output`, the output
  is read and dropped.
- **Buffering.** Many programs keep their output in a buffer when it goes to a pipe, not to a
  terminal, and send it in blocks of a few kilobytes. The console then shows it late, and after
  the errors. For a Python program, pass `env={**os.environ, "PYTHONUNBUFFERED": "1"}`: `env`
  replaces the whole environment. For many C programs on Linux, put `stdbuf -oL` before the
  command, so that each line is sent.
- **Errors apart.** With `on_errors`, `on_output` gets the output only, and `on_errors` the
  errors, also in the thread of the job. Use it for a program that writes data, such as CSV,
  on its output and warnings on its errors. The order between the output and the errors is
  then lost: the text of each comes as it's read.
- **Encoding.** The text is decoded from `encoding`, UTF-8 by default. A character whose bytes
  come in two reads arrives whole. A byte that the encoding can't decode shows as "�". On
  Windows, many programs write in the code page of the system: pass
  `encoding=locale.getpreferredencoding(False)`, or `"oem"` for a console tool. An unknown
  encoding raises `LookupError` before the program starts.
- **Options.** `cwd` and `env` set the folder and the environment of the program, as for
  `subprocess.Popen`. The program reads no input.
- **Stopping.** `run_process` stops the program in these cases:
  - When the job is canceled, it raises `JobCanceledError`.
  - After `timeout` seconds, it raises `subprocess.TimeoutExpired`.
  - When `on_output` or `on_errors` raises, the error goes on.

  The text that the program writes as it stops still reaches `on_output` and `on_errors`,
  unless one of them raised.
- **The programs that it starts.** On Linux and macOS, the program runs in a session of its
  own, with the programs that it starts, such as the processes of an MPI run. When it exits or
  is stopped, the programs left in the session get SIGTERM, then SIGKILL after `grace` seconds
  (5 by default). So a program that saves its work on SIGTERM has `grace` seconds to save.
- **When the app exits** while the program runs, Python stops the program as the job would.
  The web server also stops the programs as it stops, after Ctrl+C or SIGTERM. A signal that
  ends a Qt or Textual app before Python exits leaves the program running: SIGTERM, SIGKILL,
  or Ctrl+C on Qt.
- **On the web,** the input of a user can reach the command. `run_process` uses no shell, so
  each item of the list stays one argument. A program can still read an argument that starts
  with `-` as an option: check the input first. Each session can start a program. To limit
  how many run at once, see
  [A limit on the jobs that run at once](#a-limit-on-the-jobs-that-run-at-once).
- **On Windows,** only the program that `run_process` started is stopped. The programs that
  it started go on, and `run_process` waits at most 2 seconds for the output that they still
  write.

The [Heat sink solver](../examples-guide.md#heat-sink-solver) example,
[`heatsink/monitor.py`](../../src/examples/heatsink/monitor.py), writes a solver's input file from a
form, and draws the residuals that it reads in the output.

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
- **Errors.** A task follows the [rules of a job](#how-jobs-behave) for failures and
  programming errors. After a programming error, `error` and `result` are `None`,
  `has_result` is false, and the task can start a new run.
- **Not study data.** Create the task in `__attrs_post_init__`, as an attribute of the instance,
  not as a view field. The [study](core-concepts.md#studies) then does not save it. New and Open
  keep the same task, and clear its state with the jobs of the study.

### A task of another view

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

### Run the latest call only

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

### Show a task's state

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

### Disable views while a task runs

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

### Ask before a calculation is stopped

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

### Repeat a task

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
  `every`, and every 300 ms during a run. A run then shows on the page at most one `every`
  after it starts. A session that goes to disk (`session_idle`) or ends starts no more runs.
  When a session comes back from disk, its `loaded` callbacks start its tasks again: start a
  repeating task there, not only from a button.
- **Without a toolkit.** `jobs.wait()` emits the outcome of the run in progress. A later call
  starts a run that is due. To wait for a later run, give `wait` a condition that the run
  makes true, such as `jobs.wait(until=lambda: len(values) == 3)` for a `finished` callback
  that keeps the values in a list. Then `wait` also waits for the timer.

The [Vélib' example](../../src/examples/velib.py) reads a live feed every minute with a
repeating task.

## Data shared by the sessions

`@shared_data`, from `composeui.core.shared`, loads data once per process, for every session
that asks for it. Use it for data that every user reads, such as a large CSV file of a
dashboard. On the web, 4 sessions then read the file once and keep one copy of its columns.
The examples of this section read their data with Polars (`pip install polars`).

Give it a function that takes only its job. Then pass the decorated function to `jobs.task`, as
any function of a job:

```python
import polars as pl

import composeui as cui

DATA_URL = "https://s3-us-west-2.amazonaws.com/streamlit-demo-data/uber-raw-data-sep14.csv.gz"


@cui.shared_data
def read_pickups(_job: cui.Job[pl.DataFrame]) -> pl.DataFrame:
    return pl.read_csv(DATA_URL)


@cui.define_view
class PickupsView(cui.DashboardView):
    status: cui.LabelView = cui.child(cui.LabelView)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.loader = self.jobs.task(read_pickups)
        self.loader.show_state(self.status)
        self.loader.start()
```

- **One load.** The first job starts the load in a thread of its own. The jobs that start
  meanwhile wait for it, and each gets its progress (`job.report_progress`). The jobs that
  start later get the value at once.
- **No arguments.** The function takes only its job, so a session's input can't reach it.
  Put fixed values, such as the file's address, in the function. Never load the private data
  of a user with it. A function that takes other arguments raises `TypeError`.
- **Read-only.** Each session gets a value that its changes can't spread from:
  - a Polars frame or series: a clone, which shares the columns, so it costs almost nothing.
  - a pandas frame or series: a copy that shares the columns, only when pandas' copy-on-write
    is on. It is always on from pandas 3. Before, set `pd.options.mode.copy_on_write = True`.
  - a NumPy array: a read-only view, without a copy. The arrays that it is a view of become
    read-only too, also an array that the app keeps: a later write to it raises `ValueError`.
    A memory-mapped file (`numpy.load(path, mmap_mode="r")`) stays in its file. An array over
    memory that can be written, such as a `bytearray` or a file opened with `mmap_mode="r+"`,
    is refused.
  - a lazy Polars frame, a PyArrow table or a chunked array: the value itself.
  - an immutable value, such as a number, a string, a date, `None`, an enum member, or a
    `tuple` or a `frozenset` of them: the value itself.
  - a `tuple`, a named tuple or a frozen `attrs` class of the values above: a copy of the
    container, whose items are each shared by their own rule. See
    [Several frames in one value](#several-frames-in-one-value).

  Any other value fails the jobs with `SharedDataError`, with the reason: for example a list,
  a dict, a pandas frame without copy-on-write, or a column of Python objects that a session
  could change, such as lists. A refused value leaves the app's arrays as they were before the
  load.
- **Canceled.** A job canceled stops waiting and raises `JobCanceledError`. When no job waits
  for the load any longer, its own job is canceled: the load reads `job.is_canceled` to stop
  early. Its value isn't kept, and the next job loads again.
- **Failures.** A load that fails fails every job that waits for it. Each job gets its own copy
  of the exception, whose traceback goes on into the load. The failure isn't kept: the next job
  loads again.
- **No main thread.** The load runs for every session, so `job.call_on_main_thread` raises
  `CalledInJobError` in it.
- **Until the process ends.** The value stays for the life of the process. On the web,
  `--reload` starts a new process. On Qt and Textual, a reload runs the modules of the
  program's folder again, which makes a new value. A `@shared_data` of a module outside that
  folder keeps its value. `read_pickups.forget()` drops the value, so that the next job loads
  again. The sessions keep their copies. A test that changes the data calls it.

The [Uber pickups example](../../src/examples/uberpickupsframe.py) and the
[first dashboard](../../src/examples/uberdashboard.py) read their CSV file this way.

Data that the sessions query in SQL, or write, goes in a
[database shared by every session](sqlite-model.md#a-database-shared-by-every-session) instead.
Its `fill` runs once in the same way.

### Several frames in one value

A load can return several frames in a frozen `attrs` class, a `tuple` or a named tuple, such as
a catalogue and the sequences computed from it:

```python
import attrs
import polars as pl

import composeui as cui


@attrs.frozen(eq=False)  # == on a frame doesn't give a bool
class Catalogue:
    earthquakes: pl.DataFrame
    sequences: pl.DataFrame


@cui.shared_data
def read_catalogue(_job: cui.Job[Catalogue]) -> Catalogue:
    earthquakes = pl.DataFrame({"magnitude": [5.1, 6.3]})
    return Catalogue(earthquakes, earthquakes.filter(pl.col("magnitude") > 6))
```

Each session gets its own copy of the container, and each item in it is shared by its own rule:
a frame is a clone, an array a read-only view, and an immutable value the value itself.
Containers can hold containers, up to 100 deep around a frame or an array.

- **A copy only where a session could change something.** A container of immutable values only
  is the value itself, such as a tuple of numbers or a frozen `attrs` class of strings. A frozen
  `attrs` class without slots, or with a `functools.cached_property`, is copied for each
  session, even without a frame: a session could keep a value in it.
- **The copy runs none of the class's code.** Its fields are set as they are in the loaded
  instance: its `__init__`, its validators and its `__attrs_post_init__` don't run again. A
  cached property keeps its value in each session's instance.
- **Only the fields are shared.** An instance that holds an attribute outside its fields when
  the load ends is refused, such as a cached property read during the load. Read it in the
  session's job instead. A class with a `__new__` of its own is refused too.
- **Each item is copied once.** A frame held in two fields is one clone in each session's copy.
  A container that holds a frame is copied for each session with all its items: put a large
  tuple of numbers in a field of its own, not in the tuple of a frame.
- **Other tuples are refused.** A subclass of `tuple` other than a named tuple can't be copied:
  it is refused when it holds a value to copy, such as a frame, an array, or a frozen `attrs`
  class without slots. A subclass of `tuple` or `frozenset` whose instances can hold attributes,
  such as one without `__slots__`, is refused too.
- **Shared as they are in a `frozenset`.** A `frozenset`, or an array or a column of Python
  objects, holds immutable values only: a frozen `attrs` class there needs slots (the default of
  `attrs.frozen`) and no cached property.

## Services of the app

A service, from `composeui.core.services`, is work of the whole app: it starts with the app and
stops with it. Every session uses the same one, and no session ends it. Use it for a connection
that the sessions share, for one poller of a server, or for computations that go on after their
browser is closed.

Decorate a generator function with `@service`. What comes before its `yield` opens the service,
and what comes after closes it. Pass it to `run` as `services=[...]`:

```python
from collections.abc import Iterator

import composeui as cui


def compute(job: cui.Job[str, int]) -> str:
    for step in range(1, 6):
        job.sleep(1.0)
        job.raise_if_canceled()
        job.report_progress(step)
    return "The computation is over"


class Computations:
    """The computations of every session."""

    def __init__(self, jobs: cui.Jobs) -> None:
        self._jobs = jobs

    def start(self) -> cui.Job[str, int]:
        return self._jobs.start(compute)


@cui.service
def computations(context: cui.ServiceContext) -> Iterator[Computations]:
    yield Computations(context.jobs)


def ask(job: cui.Job[str, int]) -> str:
    return computations.relay(job, Computations.start)


@cui.define_view
class ComputeView(cui.MainView):
    start: cui.ButtonView = cui.child(cui.ButtonView, text="Compute")
    status: cui.LabelView = cui.child(cui.LabelView)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.asking = self.jobs.task(ask)
        self.asking.show_state(self.status)
        self.asking.finished.connect(self.notify)
        self.start.clicked.connect(self.asking.start)


if __name__ == "__main__":
    cui.run(ComputeView, services=[computations])
```

A session's job reaches the value that the service yields with two methods. Each takes the job and
a function of the value:

- **`relay(job, function)`** starts a job of the service and waits for its outcome. The function
  returns the job that it started. The session's job reports its progress, then returns its result
  or raises its error. When the function returns `None`, there was nothing to start, and the
  result is `None`.
- **`call(job, function)`** runs a short function and returns its result, such as the state of a
  computation or the cancel of one.

The rules of a service:

- **A thread of its own.** The setup, the functions of `relay` and `call`, and the callbacks of
  the service's jobs run on the thread of the service, one at a time. Never use the value
  elsewhere, for example a value kept by a session. A function that takes long holds back the
  service: start a job in it.
- **Jobs of its own.** `context.jobs` starts the jobs of the service. For repeated work, start a
  task with `every=` before the `yield`, as in [Repeat a task](#repeat-a-task).
  `context.main_view` is for code that takes a main view to start its jobs. Nobody sees this main
  view: it shows no message and no dialog.
- **A session that ends.** When a session ends, or its job is canceled, the session stops waiting.
  The service's job goes on. Keep its result in a
  [shared database](sqlite-model.md#a-database-shared-by-every-session), where a later session
  finds it.
- **Telling the sessions.** The service writes to a shared database, and each session shows the
  change within 2 seconds. Do not connect a session's callback to a signal of the value: the
  callback would change the session's views from another thread.
- **A model for the service.** Build a model in the setup and close it at the end, with
  `contextlib.closing`. Pass it to `context.use_model` before you connect to its signals. The
  service then follows what the sessions write, within 2 seconds.
- **Not in a transaction.** In a transaction of a database, `relay` and `call` raise
  `RuntimeError`: the service could need the same database, and both would wait for ever. Call
  them after the transaction.
- **One result for all.** When several sessions wait for the same job of the service, they get the
  same result object. Return a value that nobody changes.
- **In a job only.** `relay` and `call` wait, so they raise `RuntimeError` outside the function of
  the job that they get. A service's job can ask another service.
- **The start.** The app does not wait for the setup: its window or its pages show at once. The
  jobs that ask the service wait until the setup ends. To ask it as the app opens, start the job
  in a `loaded` callback, not in `__attrs_post_init__`: the web also builds a main view of its own
  before it serves. Its job would wait, then ask the service for a page that no session shows.
- **A setup that fails.** The app logs the error, and tries again after 1 second, then after a
  wait that doubles, up to 1 minute. Meanwhile, the jobs that ask get a `ServiceError`.
- **The stop.** On the web, the service stops after the sessions. The app cancels the service's
  jobs, and drops their results. A canceled job goes on until it next looks whether it was
  canceled: `run_process` stops its program at once, but a command run in another way goes on
  to its end. The service waits for the threads of its jobs. Then the function goes on after
  its `yield`, so that it closes nothing that a job still uses. The services have 5 seconds to
  end. Then the app stops the programs that jobs still run with `run_process`, those of the
  sessions' jobs included, which can take their `grace`, and waits 1 second more. The app logs a
  service that takes longer, or whose jobs still run, and ends without it. The app logs an error
  that the function raises after its `yield`. A long setup can read `context.is_stopping`, and
  raise to leave early.
- **An end that does not come.** After a crash, or when the system kills the app, nothing after
  the `yield` runs. It is the same for a Qt app that Ctrl+C stops, and for a Qt or Textual app
  that receives SIGTERM, and for a service whose job doesn't end in time. At its start, the
  service must find what the previous run left, such as the computations that still run on
  another computer.
- **One per app.** Each app runs its own services, and its sessions share them. Serve the app with
  one process, as `run` does: each process would run its own.
- **In a test.** A test has no `run`: start the services in a `with` block, as in
  [Test a service](testing.md#test-a-service). At its end, the block raises `ServiceError` for a
  service whose setup still fails, or whose function failed after its `yield`. On the web, the
  test client starts them while it is open as a context manager (`with TestClient(...)`). To test
  the value that the service yields alone, give it the jobs of a main view that nobody shows:
  `Computations(MainView().jobs)`. `Jobs.wait` waits for them.
- **`--reload`.** A change starts the services again in a new process. On Qt, an app with services
  does not keep its window on a reload.

The [Vélib' example](../../src/examples/velib.py) reads a live feed in a service, and its
sessions share the readings and the alarms.

For data that is loaded once and needs no end, use [`@shared_data`](#data-shared-by-the-sessions).

## A limit on the jobs that run at once

`JobSlots`, from `composeui.core.jobs`, lets at most a number of jobs run a block at once. The
other jobs wait in line, in the order that they came. Use it for heavy work, such as a solver:
on the web, each session can start one, and 10 users would run 10 solvers at once.

Make it at the level of a module, so that every session of the process shares it. In the
function of a job, run the heavy work in `slot(job)`:

```python
import sys

import composeui as cui

SOLVER = "print('Done')"
SOLVER_RUNS = cui.JobSlots(4)  # At most 4 solvers at once, for every session.


def run_solver(job: cui.Job[int, str], command: list[str]) -> int:  # in its thread
    def show_place(place: int) -> None:
        job.report_progress(f"Waiting for a solver: place {place} in the line\n")

    with SOLVER_RUNS.slot(job, on_wait=show_place):
        return job.run_process(command, on_output=job.report_progress)


@cui.define_view
class SolverView(cui.MainView):
    output: cui.ConsoleView = cui.child(cui.ConsoleView)

    def run(self) -> None:
        job = self.jobs.start(run_solver, [sys.executable, "-c", SOLVER])
        job.progress.connect(self.output.append)


main_view = SolverView()
main_view.run()
main_view.jobs.wait()  # Only for a main view with no toolkit.
assert main_view.output.text == "Done\n"
```

- **In line.** When no slot is free, the job waits behind the jobs that came before it. A job
  that gets a slot at once doesn't wait.
- **Moving ahead.** `move_ahead(job, can_pass=...)` moves a waiting job ahead of the waiting
  jobs ahead of it for which `can_pass` is true. The job takes the place of the first of them,
  and they move back one place each, through their own places. The other jobs keep their
  places. For example, a user's urgent run passes the waiting runs of the same session only,
  never those of other users:

  ```python
  # `session_runs` holds the jobs that this session started
  SOLVER_RUNS.move_ahead(job, can_pass=lambda other: other in session_runs)
  ```

  The jobs whose place changes get it through their `on_wait`. `move_ahead` returns `False`
  and changes nothing when the job doesn't wait, such as a job that holds a slot or ended, or
  when it passes no job. `can_pass` runs in the calling thread, outside the line's lock.
- **Its place.** While the job waits, `on_wait` gets its place in the line, from 1, each time
  the place changes. It runs in the thread of the job: report the place with
  `job.report_progress`. Without `on_wait`, the job waits without a report.
- **Canceled.** A job canceled before it gets a slot raises `JobCanceledError`, also with a
  slot free. A job canceled while it waits leaves the line, and the jobs behind it move up.
  New, Open and closing the app cancel the jobs, and so does a session that ends on the web:
  their jobs leave the line too.
- **Freed.** The slot is free again when the block ends, also when it raises. Code before or
  after the block, such as preparing the files of a run, takes no slot. A job canceled in the
  block keeps its slot until the block ends, as its work may still run: `job.run_process`
  stops its program, other code reads `job.is_canceled`.
- **One slot per job.** A job that asks for a second slot raises `RuntimeError`, also from
  `on_wait` while it waits: without a slot left, it would wait for itself. Call `slot` in the
  function of its job only. Called on the main thread, it raises `RuntimeError`, as the app
  would freeze.
- **Per process.** The limit holds for the jobs of one process. On Qt and Textual, a process
  has one user, and the limit holds for the jobs of that user. On the web, nothing limits the
  share of one session: a user who starts many jobs can fill the line, and the jobs of the
  other users wait behind them.
- **Reload.** On Qt and Textual, a reload runs the modules of the program's folder again, which
  makes a new `JobSlots`. The jobs of the old one that still run don't count in the new one.

## How jobs behave

These rules hold for every job, and for the jobs of a task.

- **Where callbacks run.** Qt and Textual deliver job signals and callbacks on the UI thread.
  On the web, after the main view renders, they run on the job's thread under the session
  lock. This prevents a request and a job callback from changing the same session at the
  same time. Callbacks queued before rendering run as part of rendering.
- **Work and callbacks.** Call `jobs.start`, `jobs.cancel`, and `jobs.drop` from app setup
  or a callback. They raise `CalledInJobError` from the function of a job. To start another
  job, return what it needs, and start it from the callback that gets it. `job.cancel()`
  works from any thread.
- **Failures.** When a job fails, `failed` emits the exception. Connect it to show the
  error and clear the progress indicator. Do this in the callback, not in the job function.
  - A `RefusedError` (`composeui.core.model`) logs a warning with its message, without a
    traceback. Raise it for an expected refusal, for example of bad input or of a rule of
    the app.
  - A `JobCanceledError` (`composeui.core.jobs`) logs its message as information, without a
    traceback. Raise it from a function that stops without a result because it was canceled.
  - Another exception logs an error with its traceback, even when a `failed` callback
    shows it. Do not turn an unexpected error into a `RefusedError` to hide its traceback.
  - A `ValueError`, a `KeyError`, or an I/O error follows this path too, because external
    data can cause it.
- **Programming errors.** An uncaught `CalledInJobError`, `AssertionError`,
  `AttributeError`, `NameError`, `NotImplementedError`, or `TypeError` leaves the function
  of the job. The job chooses by the type of the exception, not by its cause.
  An uncaught `SystemExit` or `KeyboardInterrupt`, for example from `sys.exit` in the work,
  follows the same path.
  - Python reports its traceback through `threading.excepthook`. `failed` does not emit
    it, and a [task](#reusable-loading-tasks) does not keep it as its `error`.
  - The job no longer counts as running. Its task, if any, goes back to idle and emits
    `changed`. The other jobs go on.
  - Without a toolkit, `jobs.wait()` runs this clean-up. It does not raise the error again.
  - A dropped job reports its programming errors too.
- **New, Open, and closing the app** cancel the running jobs and drop their results,
  because the results belong to the study replaced. Open drops the jobs once the views' state
  in the file is checked, before the model's data changes. So an Open that fails still stops
  the jobs.
- **As the app ends,** Qt and Textual wait for the functions of the canceled jobs, 5 seconds
  at most, before the model closes: a function can still read it. Check `job.is_canceled` in a
  long function, or it delays the end of the process. After 5 seconds, the app logs a warning and
  ends without it. When the user closes the window on Qt, the tasks emit no `changed`: the app
  has ended. `MainView.close`, as the Exit action, emits it.
- **On the web,** while any job runs, the page asks the server every 300 ms for the changes
  of the jobs. It stops once they are over.
- **Tests.** When no toolkit shows a main view, its jobs emit their results when the test
  calls `main_view.jobs.wait()`, on the thread of the test (see
  [Test the jobs](testing.md#test-the-jobs)).
