# Data and services shared by the sessions

Some data and work belong to the whole app, not to one session: a large file that every user
reads, or a connection that every session uses. The examples of this page start their work with a
[task](tasks.md). [Running work in threads](threads.md) explains the jobs, their progress, and how
they are canceled.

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

The [world earthquakes example](../../src/examples/earthquakes/dashboard.py) reads its Parquet
file this way.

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
  task with `every=` before the `yield`, as in [Repeat a task](tasks.md#repeat-a-task).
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
  canceled: `run_program` and `call_in_process` stop their process at once, but a command run in
  another way goes on to its end. The service waits for the threads of its jobs. Then the
  function goes on after its `yield`, so that it closes nothing that a job still uses. The
  services have 5 seconds to end. Then the app stops the processes that jobs still run with
  `run_program` or `call_in_process`, those of the sessions' jobs included, and waits 1 second
  more. These processes can take the `grace` of `run_program`, or 5 seconds. The app logs a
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
  [Test a service](testing-services-and-models.md#test-a-service). At its end, the block raises
  `ServiceError` for a service whose setup still fails, or whose function failed after its `yield`.
  On the web, the test client starts them while it is open as a context manager
  (`with TestClient(...)`). To test the value that the service yields alone, give it the jobs of a
  main view that nobody shows: `Computations(MainView().jobs)`. `Jobs.wait` waits for them.
- **`--reload`.** A change starts the services again in a new process. On Qt, an app with services
  does not keep its window on a reload.

The [Vélib' example](../../src/examples/velib.py) reads a live feed in a service, and its
sessions share the readings and the alarms.

For data that is loaded once and needs no end, use [`@shared_data`](#data-shared-by-the-sessions).
