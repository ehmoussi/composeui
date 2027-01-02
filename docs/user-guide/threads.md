# Running work in threads

A slow operation can freeze the app if it runs on the main thread. Use a `Job` or a `Task`
to run the function in a worker thread instead. For example, a simulation app runs its solver in
a thread, and the user can still read the previous results.

Each main view has its jobs in `main_view.jobs`. `main_view.jobs.start(solve, case)` calls
`solve(job, case)` in a thread: the function always gets its `Job` first, then your arguments. It
uses the `job` to report its progress and to stop when the user cancels.
[Tasks](tasks.md) covers the tasks, and
[Data and services shared by the sessions](shared-by-sessions.md) the data and the work that
belong to the whole app.

## Job or task: which should you use?

A `Job` represents one run. A `Task` is an object you keep: it starts new jobs for the same
function and tracks their progress and results. To choose, ask what should happen if the user
triggers the action again while a run is in progress.

| What should happen? | Use | Example |
| --- | --- | --- |
| Start another independent run. | `jobs.start(...)` | [Export two different files](#independent-exports-with-jobs). |
| Refuse the new run. It is not queued. | `task.start(...)` | [Ignore a second click on **Import**](tasks.md#reusable-loading-tasks). |
| Replace the previous request. Ignore its progress and outcome. | `task.start_latest(...)` | [Update search results as the user types](tasks.md#run-the-latest-call-only). |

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
  `self.build_task(work)` (see [A task of another view](tasks.md#a-task-of-another-view)).

[`src/examples/velib.py`](../../src/examples/velib.py) starts a job for each alarm that the user
acknowledges.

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
  - On the web, the values show at the page's next request (see
    [How jobs behave](#how-jobs-behave)). A task can
    [make the page ask more often](tasks.md#show-a-run-sooner-on-the-web).
  - `job.call_on_main_thread(callback)` runs a callback in order with progress reports,
    before the job's outcome. It uses the same [thread as the job's signals](#how-jobs-behave).
    A dropped job does not run pending callbacks.
- **Canceling.** `job.cancel()`, or `jobs.cancel()` for all the jobs, asks the functions to
  stop. Python cannot stop a thread (it can stop
  [another process](#call-a-function-in-another-process)), so each function checks
  `job.is_canceled`, or waits with
  `job.sleep(seconds)`, which returns False once the job is canceled. The function still
  finishes, and `finished` emits what it returned.
  - `job.raise_if_canceled()` raises `JobCanceledError` once the job is canceled. Call it
    where the function can stop without a result, also in the helpers it calls. The job then
    fails with `JobCanceledError`, which is logged as information only.

[`src/examples/heatsink/study.py`](../../src/examples/heatsink/study.py) computes the points of a
study in a [task](tasks.md), and stops with `job.raise_if_canceled()` when the user clicks Stop. Its
progress bar shows the points that the task writes to the model.

| Web | Qt | Textual |
| --- | --- | --- |
| ![The heat sink study's Run, Stop and Continue buttons above the bar of the points computed](../images/heatsink_study-web.png) | ![The heat sink study's Run, Stop and Continue buttons above the bar of the points computed, on Qt](../images/heatsink_study-qt.png) | ![The heat sink study's Run, Stop and Continue buttons above the bar of the points computed, in a terminal](../images/heatsink_study-textual.png) |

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

In the [function of a job](#running-work-in-threads), `job.run_program(command)` runs a program,
such as a solver, and waits for it to exit. It returns the exit code of the program. Canceling the
job stops the program. For a function in Python, see
[Call a function in another process](#call-a-function-in-another-process). To show the output of the
program, pass `on_output=job.report_progress`,
and append each value to a [`ConsoleView`](../widgets/text-editor-and-console.md#console).

This app runs a small solver, a Python script that prints its residuals. For your program, replace
the list that `run_program` gets with its command, such as `["my_solver", "case.inp"]`:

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
    return job.run_program([sys.executable, "-c", SOLVER], on_output=job.report_progress)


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
keeps one [task](tasks.md#reusable-loading-tasks), so a second click can't start the solver twice. A
program that the user stops, or that cannot start, emits `failed`, not `finished`.
[Disable views while a task runs](tasks.md#disable-views-while-a-task-runs) explains `disables` and
`cancel_with`.

With `asks_before_close`, closing the window on Qt or quitting on Textual during a run first asks
"A calculation is running. Stop it?". On the web, closing the tab does not ask, as the run goes on:
see [Ask before a calculation is stopped](tasks.md#ask-before-a-calculation-is-stopped).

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
- **Stopping.** `run_program` stops the program in these cases:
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
- **On the web,** the input of a user can reach the command. `run_program` uses no shell, so
  each item of the list stays one argument. A program can still read an argument that starts
  with `-` as an option: check the input first. Each session can start a program. To limit
  how many run at once, see
  [A limit on the jobs that run at once](#a-limit-on-the-jobs-that-run-at-once).
- **On Windows,** only the program that `run_program` started is stopped. The programs that
  it started go on, and `run_program` waits at most 2 seconds for the output that they still
  write.

The [Heat sink solver](../examples-guide.md#heat-sink-solver) example,
[`heatsink/monitor.py`](../../src/examples/heatsink/monitor.py), writes a solver's input file from a
form, and draws the residuals that it reads in the output.

## Call a function in another process

A long computation in Python shares the interpreter with the app: in a thread, it slows down the
window, or the pages of every user. In the [function of a job](#running-work-in-threads),
`job.call_in_process(solve, case)` calls `solve(case)` in another process, waits for it, and
returns its result. Canceling the job stops the computation at once.

| Your computation is | Use |
| --- | --- |
| A Python function | `job.call_in_process(solve, case)`, which returns its result. |
| A program | [`job.run_program(command)`](#run-an-external-program), which returns its exit code. |
| A program that must outlive the app, or run on a server | [ComposeUI HPC](remote-runs.md), a separate package. |

Write the computation in a module of its own, here `heat.py`, which doesn't need ComposeUI:

```python
from collections.abc import Generator


def cool_down(start: float, steps: int) -> Generator[int, None, float]:
    temperature = start
    for step in range(1, steps + 1):
        temperature -= 0.1 * (temperature - 20.0)  # A long computation, one step.
        yield step  # Its progress.
    return temperature  # Its result.
```

The app is in another file of the same folder:

```python
import composeui as cui
from heat import cool_down


def compute(job: cui.Job[float, int], start: float) -> float:  # in its thread
    return job.call_in_process(cool_down, start, 50, on_progress=job.report_progress)


@cui.define_view
class CoolingView(cui.MainView):
    has_file_menu = False  # nothing to save

    start: cui.ButtonView = cui.child(cui.ButtonView, text="Compute")
    stop: cui.ButtonView = cui.child(cui.ButtonView, text="Stop")
    status: cui.LabelView = cui.child(cui.LabelView)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.solver = self.jobs.task(compute)
        self.solver.disables(self.start)
        self.solver.cancel_with(self.stop)
        self.solver.progress_reported.connect(self._show_step)
        self.solver.finished.connect(self._show_result)
        self.start.clicked.connect(lambda: self.solver.start(90.0))

    def _show_step(self, step: int) -> None:
        self.status.text = f"Step {step}"

    def _show_result(self, temperature: float) -> None:
        self.status.text = f"{temperature:.1f} °C"


if __name__ == "__main__":
    cui.run(CoolingView)
```

- **Progress.** Write the function as a generator: `on_progress` gets each value that it yields,
  in the thread of the job, and the call returns what the function returns. Without
  `on_progress`, the values are dropped. A function that yields faster than `on_progress` takes the
  values waits for it. The app learns nothing during one long call of a library:
  yield between two calls.
- **One process per job.** The first call of a job starts the process, which takes a fraction of a
  second. The next calls of the job use it again, so a study can make one call per point. The
  process ends with the job, and gives its memory back. Each running job has its own: limit them
  with [`JobSlots`](#a-limit-on-the-jobs-that-run-at-once).
- **What it can call.** A function defined at the level of a module, not a `lambda` or a function
  defined in another one. The process imports that module, but doesn't run the main file of the
  app: a function, or the class of an argument, that the main file defines raises `TypeError`. Its
  memory stays small when the module doesn't import ComposeUI.
- **Arguments and results.** They are copied with `pickle`: numbers, texts, lists, arrays, frames,
  and `attrs` classes work. A view, a database connection, or the `job` itself does not. The
  arguments go by position: for one by its name, use `functools.partial(solve, tolerance=1e-6)`.
  Pass large data as an array, a frame, or the path of a file: the app freezes for a part of a
  second while a list of a million rows is copied.
- **Errors.** An exception of the function is raised by the call, with its traceback in the
  process as its cause. The process stays ready for the next call. An exception that `pickle` can't
  copy becomes a `RuntimeError` with its class and its text. A process that ends before its result,
  such as one that lacks memory, raises `ChildProcessError`.
- **What it prints** goes to the errors of the app (`sys.stderr`). It reads no input.
- **Stopping.** The process stops when the job is canceled, when `on_progress` raises, and when the
  app ends, also when the system kills the app. On Linux and macOS, the programs that the function
  started stop too, as with `run_program`. On Windows, they go on. After a kill of the app, a
  function in a library that lets no other Python thread run stops only once the library
  returns.
- **Packaged apps.** An app packaged in one program, such as with PyInstaller, has no Python to
  start: the call raises `RuntimeError`.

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
        return job.run_program(command, on_output=job.report_progress)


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
  block keeps its slot until the block ends, as its work may still run: `job.run_program`
  stops its program, `job.call_in_process` its process, other code reads `job.is_canceled`.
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
- **Don't wait for a job in a callback.** A callback that waits for a job, such as with
  `threading.Event.wait` or a lock that the job holds, freezes the window or the page. On the web, a
  job that reports its progress or writes to a table waits for the page: neither ever ends. Connect
  a callback to `finished` instead. For a database, see
  [Write from a job](sqlite-model.md#write-from-a-job).
- **Work and callbacks.** Call `jobs.start`, `jobs.cancel`, and `jobs.drop` from app setup
  or a callback. They raise `CalledInJobError` from the function of a job. To start another
  job, return what it needs, and start it from the callback that gets it. `job.cancel()`
  works from any thread.
- **Failures.** When a job fails, `failed` emits the exception. Connect it to show the
  error and clear the progress indicator. Do this in the callback, not in the job function.
  - A `RefusedError` (`composeui.core.model`) logs a warning with its message, without a
    traceback. Raise it for an expected refusal, for example of bad input or of a rule of
    the app.
  - A `DatabaseVersionError`, a `RefusedError` too, also shows a notification that asks to restart
    the app, before `failed` emits (see
    [A new version of the app](sqlite-model.md#a-new-version-of-the-app)).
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
    it, and a [task](tasks.md#reusable-loading-tasks) does not keep it as its `error`.
  - The job no longer counts as running. Its task, if any, goes back to idle and emits
    `changed`. The other jobs go on.
  - Without a toolkit, `jobs.wait()` runs this clean-up. It does not raise the error again.
  - A dropped job reports its programming errors too.
- **New, Open, and closing the app** cancel the running jobs and drop their results,
  because the results belong to the study replaced. Open drops the jobs once the views' state
  in the file is checked, before the model's data changes. So an Open that fails still stops
  the jobs. New and Open also drop a job that a callback starts as they stop the others, such as
  one of `running_changed`. They report the end of that job after `loaded`.
- **As the app ends,** Qt and Textual wait for the functions of the canceled jobs, 5 seconds
  at most, before the model closes: a function can still read it. Check `job.is_canceled` in a
  long function, or it delays the end of the process. After 5 seconds, the app logs a warning and
  ends without it. When the user closes the window on Qt, the tasks emit no `changed`: the app
  has ended. `MainView.close`, as the Exit action, emits it.
- **On the web,** while any job runs, the page asks the server for the changes of the jobs. It asks
  50 ms after the user starts a job, then waits longer each time, up to 300 ms. It does the same
  when a click cancels a job, such as on a Stop button. Once a job has run for 2 seconds, the server
  tells the page when to ask. The page stops once the jobs are over. A task can choose
  [its own waits](tasks.md#show-a-run-sooner-on-the-web).
- **Tests.** When no toolkit shows a main view, its jobs emit their results when the test
  calls `main_view.jobs.wait()`, on the thread of the test (see
  [Test the jobs](testing.md#test-the-jobs)).

## More about threads

These pages hold the sections that were on this page:

<!-- Keep the bookmarks of the sections that this page held next to their links. -->

- [Tasks](tasks.md)
  - <a id="reusable-loading-tasks" name="reusable-loading-tasks"></a>
    [Reusable loading tasks](tasks.md#reusable-loading-tasks)
  - <a id="a-task-of-another-view" name="a-task-of-another-view"></a>
    [A task of another view](tasks.md#a-task-of-another-view)
  - <a id="run-the-latest-call-only" name="run-the-latest-call-only"></a>
    [Run the latest call only](tasks.md#run-the-latest-call-only)
  - <a id="show-a-task-s-state" name="show-a-task-s-state"></a>
    <a id="show-a-tasks-state" name="show-a-tasks-state"></a>
    [Show a task's state](tasks.md#show-a-tasks-state)
  - <a id="disable-views-while-a-task-runs" name="disable-views-while-a-task-runs"></a>
    [Disable views while a task runs](tasks.md#disable-views-while-a-task-runs)
  - <a id="ask-before-a-calculation-is-stopped" name="ask-before-a-calculation-is-stopped"></a>
    [Ask before a calculation is stopped](tasks.md#ask-before-a-calculation-is-stopped)
  - <a id="repeat-a-task" name="repeat-a-task"></a>
    [Repeat a task](tasks.md#repeat-a-task)
- [Data and services shared by the sessions](shared-by-sessions.md)
  - <a id="data-shared-by-the-sessions" name="data-shared-by-the-sessions"></a>
    [Data shared by the sessions](shared-by-sessions.md#data-shared-by-the-sessions)
  - <a id="several-frames-in-one-value" name="several-frames-in-one-value"></a>
    [Several frames in one value](shared-by-sessions.md#several-frames-in-one-value)
  - <a id="services-of-the-app" name="services-of-the-app"></a>
    [Services of the app](shared-by-sessions.md#services-of-the-app)
