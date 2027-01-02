"""Work run in threads, its results given back on the main thread (see `Jobs`)."""

from __future__ import annotations

import atexit
import codecs
import collections
import contextlib
import enum
import functools
import heapq
import itertools
import logging
import math
import operator
import os
import queue
import selectors
import signal
import subprocess
import threading
import time
import weakref
from typing import IO, TYPE_CHECKING, Any, Callable, Generic, Optional, overload

import attrs
from typing_extensions import (
    Concatenate,
    ParamSpec,
    TypeVar,
    TypeVarTuple,
    Unpack,
    assert_never,
)

from composeui.core._functionprocess import FunctionProcess
from composeui.core.model import DatabaseVersionError, RefusedError
from composeui.core.reactivity import Source, batch, check_change, follow
from composeui.core.renderer import MainRenderer
from composeui.core.signal import Signal, SignalNoArgs
from composeui.core.translation import T

if TYPE_CHECKING:
    from collections.abc import Generator, Iterable, Iterator, Mapping, Sequence

    from composeui.core.model import Model
    from composeui.core.renderer import Renderer, RendererContainer
    from composeui.core.services import RunningServices
    from composeui.core.view import (
        ActionView,
        ButtonView,
        LabelView,
        MainView,
        ProgressDialogView,
        View,
    )

__all__ = [
    "CalledInJobError",
    "DisplayDelay",
    "Job",
    "JobCanceledError",
    "JobSlots",
    "Jobs",
    "Task",
]

LOGGER = logging.getLogger("COMPOSEUI")

R = TypeVar("R")
ProgressT = TypeVar("ProgressT", default=None)
P = ParamSpec("P")
Ts = TypeVarTuple("Ts")
# what a function called in another process returns and yields (`Job.call_in_process`)
ReturnT = TypeVar("ReturnT")
YieldT = TypeVar("YieldT")

#: the job a thread runs, in a job's thread (see `Jobs.start`)
_CURRENT = threading.local()


class _HeldTurns(threading.local):
    def __init__(self) -> None:
        #: an item per turn on a database that this thread holds (`sqlitemodel`), which another
        #: thread that it waits for could need; another thread can take one out
        self.held: list[object] = []


TURNS = _HeldTurns()
#: the services of the app building a main view on this thread (`owned_by`)
_OWNER = threading.local()

#: seconds between two looks of a job waiting for a slot at whether it was canceled
_SLOT_POLL = 0.1

#: seconds between two looks of an app, or of a web page, at what other sessions changed, such
#: as the writes of another thread on a shared database (`Jobs.follows_others`)
FOLLOW_SECONDS = 2.0

#: the least seconds of `DisplayDelay.first`: a page that asks more often keeps the server busy
_LEAST_DISPLAY_DELAY = 0.02

#: seconds between two looks of `Jobs.wait` at its `until()` while no result comes
_UNTIL_POLL = 0.05

#: seconds that the jobs' threads have, together, to end as a Qt or Textual app ends
_CLOSE_SECONDS = 5.0


class CalledInJobError(RuntimeError):
    """A job's function tried to start or change jobs instead of using a main-thread callback."""


#: the errors of a bug in the app's code: they escape a job, rather than fail it (see `Jobs`)
PROGRAMMING_ERRORS = (
    CalledInJobError,
    AssertionError,
    AttributeError,
    NameError,
    NotImplementedError,
    TypeError,
)


class JobCanceledError(Exception):
    """Raised by a job's function that stops because it was canceled, without a result.

    The job fails with it, as with any exception, but it's logged as information only:
    the user asked for it.
    """


@contextlib.contextmanager
def owned_by(services: RunningServices) -> Iterator[None]:
    """Give the jobs of the main views built in the block, on this thread, the app's `services`.

    For the app as it builds a main view: a job that the main view starts as it is built
    finds them (`composeui.core.services.Service.call`).
    """
    previous = getattr(_OWNER, "services", None)
    _OWNER.services = services
    try:
        yield
    finally:
        _OWNER.services = previous


def current_job() -> Job[Any, Any] | None:
    """Get the job whose function runs on this thread; None on any other thread."""
    job: Job[Any, Any] | None = getattr(_CURRENT, "job", None)
    return job


def _as_main_thread(callback: Callable[[], None]) -> None:
    """Call `callback` as the main thread does, wherever the backend runs it.

    The web backend runs it in the job's thread, under the session's lock: there, the
    callback may start jobs, as on the main thread of a toolkit.
    """
    job = current_job()
    _CURRENT.job = None
    try:
        with _without_the_user():
            callback()
    finally:
        _CURRENT.job = job


@contextlib.contextmanager
def _without_the_user() -> Iterator[None]:
    """Tell `Jobs._new_job` that a job, a timer or another session starts the block's jobs."""
    was_without = _runs_without_the_user()
    _CURRENT.without_the_user = True
    try:
        yield
    finally:
        _CURRENT.without_the_user = was_without


def _runs_without_the_user() -> bool:
    """Tell whether this thread runs a block of `_without_the_user`."""
    without: bool = getattr(_CURRENT, "without_the_user", False)
    return without


def _call_logged(callback: Callable[[], None]) -> None:
    """Call `callback` of a service, logging what it raises."""
    try:
        callback()
    except Exception:
        LOGGER.exception("A callback of a service failed")


def _check_main_thread(method: str) -> None:
    """Raise `CalledInJobError` in a job's thread: `Jobs` is only changed on the main one."""
    if current_job() is not None:
        msg = (
            f"{method} must be called on the main thread, not by a job's function: call it"
            " from a callback of the job's finished signal instead"
        )
        raise CalledInJobError(msg)


@attrs.frozen
class DisplayDelay:
    """How long a web page waits, while a task runs, before it asks for what the run changed.

    The page asks after `first` seconds, then waits longer as the run goes on, up to `longest`. So a
    short run shows soon, and a long one costs few requests. Once the run has lasted 2 seconds,
    the server tells the page when something changed: the page then asks for a change only, no
    more often than these waits. For a run that the user doesn't start, such as one that the end
    of another run starts, or a repeating task's next one, the time counts from the last run
    that the user started. Qt and Textual show each change at once: they don't use it.
    """

    #: seconds from the start of a run to the first request, 0.02 or more, and the least
    #: seconds between two requests, except after a cancel
    first: float = 0.05
    #: the part of the time since the start to wait before the next request: 0.5 for a half
    growth: float = 0.5
    #: the most seconds between two requests, e.g. 0.1 for a chart that changes all the time
    longest: float = 0.3

    def __attrs_post_init__(self) -> None:
        # written so that a NaN is refused too
        if not self.first >= _LEAST_DISPLAY_DELAY:
            msg = f"first must be {_LEAST_DISPLAY_DELAY} seconds or more, not {self.first}"
            raise ValueError(msg)
        if not 0 <= self.growth < math.inf:
            msg = f"growth must be a number that is 0 or more, not {self.growth}"
            raise ValueError(msg)
        if not self.first <= self.longest < math.inf:
            msg = f"longest ({self.longest} s) must be a number, first ({self.first} s) or more"
            raise ValueError(msg)

    def after(self, elapsed: float) -> float:
        """Get the seconds to wait before the next request, `elapsed` seconds after the start.

        Before the start (`elapsed` below 0), the first request comes `first` seconds after it.
        """
        if elapsed < 0:
            return self.first - elapsed
        return min(max(self.first, elapsed * self.growth), self.longest)


#: once a job is canceled, from its cancel: most stop at once, e.g. the process of
#: `Job.run_program`
_DELAY_AFTER_CANCEL = DisplayDelay(growth=1.0)


class Job(Generic[R, ProgressT]):
    """A function running in a thread of its own, started by `Jobs.start`.

    The function gets its job first: it calls `sleep`, or reads `is_canceled`, to stop
    early once canceled. Its result, or what it raised, is emitted on the main thread.
    Programming errors instead escape the worker after dispatching cleanup; see `Jobs`.
    """

    def __init__(self, hand_over: Callable[[Job[Any, Any], Callable[[], None]], None]) -> None:
        # `Jobs._hand_over`, giving a callback to the main thread
        self._hand_over = hand_over
        #: the function's return value, on the main thread
        self.finished = Signal[R]()
        #: a non-programming exception, on the main thread (logged too; see `Jobs`)
        self.failed = Signal[Exception]()
        #: progress values reported by the worker, on the main thread
        self.progress = Signal[ProgressT]()
        self._canceled = threading.Event()
        # when its function starts: at once, or for `Task.start_latest`, after its wait for a
        # newer call
        self._starts_at = time.monotonic()
        # from when a page's waits grow (`DisplayDelay`) once it started: the start of the
        # user's last job, itself or one before it (`Jobs._new_job`)
        self._waits_grow_from = self._starts_at
        # when `cancel` was first called, None before
        self._canceled_at: float | None = None
        # its task's, if one runs it (`Jobs._new_job`)
        self._display_delay = DisplayDelay()
        # set by `Jobs.drop`: its outcome no longer counts, though its thread goes on
        self._dropped = False
        # set before `_canceled` when a newer run replaces it (`Task.start_latest`)
        self._superseded = False
        # called on the main thread once it is over, or dropped (`_when_over`)
        self._over: list[Callable[[], None]] = []
        # started with the study (`starting_study`): what it gives isn't the user's change
        self._is_the_study_s = False
        # set by its thread while it waits for what may never come, such as a service that
        # no one started: `Jobs.wait` names it
        self._waits_for: str | None = None
        # the services of the app of its main view, which its calls ask (`Jobs._services`)
        self._services: RunningServices | None = None
        # the process of its calls (`call_in_process`), from the first one to the job's end
        self._function_process: FunctionProcess | None = None

    @property
    def is_dropped(self) -> bool:
        """Tell whether New, Open or closing the app forgot the job, whose thread may go on."""
        return self._dropped

    @property
    def _is_ignored(self) -> bool:
        """Whether its callbacks aren't called any more: dropped, or replaced by a newer run."""
        return self._dropped or self._superseded

    @property
    def is_canceled(self) -> bool:
        return self._canceled.is_set()

    def _when_over(self, callback: Callable[[], None]) -> None:
        """Call `callback` on the main thread once the jobs forget this one, after its outcome.

        Also without an outcome, e.g. once dropped or after a programming error.
        """
        self._over.append(callback)

    def _tell_over(self) -> None:
        callbacks, self._over = self._over, []
        for callback in callbacks:
            callback()

    def cancel(self) -> None:
        """Ask the function to stop; it still finishes, as soon as it notices."""
        if self._canceled_at is None:
            self._canceled_at = time.monotonic()
        self._canceled.set()

    def _display_wait(self) -> float:
        """Get the seconds that a page waits before it asks again what this job changed."""
        now = time.monotonic()
        grows_from = self._starts_at if now < self._starts_at else self._waits_grow_from
        wait = self._display_delay.after(now - grows_from)
        if self._canceled_at is not None:
            wait = min(wait, _DELAY_AFTER_CANCEL.after(now - self._canceled_at))
        return wait

    def sleep(self, seconds: float) -> bool:
        """Wait `seconds`, in the job's thread; False if it was canceled meanwhile."""
        return not self._canceled.wait(seconds)

    def raise_if_canceled(self) -> None:
        """Raise `JobCanceledError` if the job was canceled: the function stops there."""
        if self._canceled.is_set():
            msg = "canceled"
            raise JobCanceledError(msg)

    def call_on_main_thread(self, callback: Callable[[], None]) -> None:
        """Call `callback` on the main thread, e.g. to show how far the function has gone.

        Called in order, before the job's outcome is emitted; not at all once the job is
        dropped (New, Open, closing the app). Without a toolkit, `Jobs.wait` calls it.
        """
        self._hand_over(self, callback)

    def report_progress(self, value: ProgressT) -> None:
        """Emit `progress` on the main thread, in order and before the job's outcome.

        Pass a count, percentage, message, or another application-defined value.
        Dropped jobs do not emit queued progress, as with `call_on_main_thread`. On Qt and
        Textual, the values reported while the main thread is busy are emitted together,
        each one, and the reactive methods that they change run once after them.
        """
        self.call_on_main_thread(functools.partial(self.progress.emit, value))

    def run_program(  # noqa: PLR0913 (the options of a process, each by its name)
        self,
        command: Sequence[str | os.PathLike[str]],
        *,
        cwd: str | os.PathLike[str] | None = None,
        env: Mapping[str, str] | None = None,
        on_output: Callable[[str], object] | None = None,
        on_errors: Callable[[str], object] | None = None,
        timeout: float | None = None,
        grace: float = 5.0,
        encoding: str = "utf-8",
    ) -> int:
        """Run `command` and wait for it to exit; return its exit code.

        `on_output` gets the output and the errors of the process as text, decoded from
        `encoding`, in this thread: ``on_output=job.report_progress`` shows them in a
        `ConsoleView`. With `on_errors`, `on_output` gets the output only, and `on_errors`
        the errors, in the order they're read. A byte that `encoding` can't decode gives the
        replacement character. Once the job is canceled, the process is stopped and
        `JobCanceledError` raised; after `timeout` seconds, `subprocess.TimeoutExpired`. An
        error of `on_output` or `on_errors` stops it too.

        On POSIX, the process runs in a session of its own, with the processes it starts.
        When it exits or is stopped, what's left of them gets SIGTERM, then SIGKILL after
        `grace` seconds. On Windows, only the process started is stopped: the processes
        it started go on. A process still running as Python exits is stopped too.
        """
        self.raise_if_canceled()
        # a character's bytes can come in two reads; an unknown encoding starts nothing
        decoder = codecs.getincrementaldecoder(encoding)
        process = subprocess.Popen(  # noqa: S603 (the app's own command)
            list(command),
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT if on_errors is None else subprocess.PIPE,
            start_new_session=True,  # POSIX only: Windows has no session
        )
        with _RUNNING_LOCK:
            _RUNNING[process] = grace
        streams = [
            (stream, target)
            for stream, target in [(process.stdout, on_output), (process.stderr, on_errors)]
            if stream is not None
        ]
        output = _PROCESS_OUTPUT(streams, decoder)
        started = time.monotonic()
        try:
            output.start()
            while process.poll() is None:
                self.raise_if_canceled()
                _raise_past(timeout, started, command)
                output.pass_output(_PROCESS_POLL)
        except (JobCanceledError, subprocess.TimeoutExpired):
            _end_process(process, grace, output)
            raise
        except BaseException:
            _stop(process, grace)  # e.g. `on_output` failed: it isn't called again
            output.close()
            raise
        _end_process(process, grace, output)
        return process.returncode

    @overload
    def call_in_process(
        self,
        function: Callable[[Unpack[Ts]], Generator[YieldT, None, ReturnT]],
        *args: Unpack[Ts],
        on_progress: Callable[[YieldT], object] | None = None,
    ) -> ReturnT: ...

    @overload
    def call_in_process(
        self, function: Callable[[Unpack[Ts]], ReturnT], *args: Unpack[Ts]
    ) -> ReturnT: ...

    def call_in_process(
        self,
        function: Callable[[Unpack[Ts]], Any],
        *args: Unpack[Ts],
        on_progress: Callable[[Any], object] | None = None,
    ) -> Any:
        """Call ``function(*args)`` in another process and wait for it; return its result.

        For a long computation in Python, which would slow the app down in the job's thread.
        The job's first call starts the process. Its next calls use the same one, which ends
        with the job. Call it in the job's function, in its thread.

        `function` is defined at the level of a module that the process can import, not in the
        app's main file. Its arguments and its result are pickled. An exception that it raises
        is raised here, its traceback in the process as its cause. What it prints goes to the
        app's errors.

        A generator function reports its progress: `on_progress` gets each value that it yields,
        in this thread, e.g. ``on_progress=job.report_progress``. The call returns what the
        generator returns.

        Once the job is canceled, the process is stopped and `JobCanceledError` raised, as
        `run_program` does. An error of `on_progress` stops it too. A process that ends before
        its result raises `ChildProcessError`.
        """
        if current_job() is not self:
            msg = "Job.call_in_process must be called in the function of its job, in its thread"
            raise RuntimeError(msg)
        self.raise_if_canceled()
        process = self._function_process
        if process is None:
            process = self._function_process = FunctionProcess()
            with _RUNNING_LOCK:
                _RUNNING[process.process] = _FUNCTION_GRACE
        elif process.is_calling:
            msg = "The job's process already runs a function: on_progress can't call another one"
            raise RuntimeError(msg)
        try:
            return process.call(
                function,
                args,
                on_progress=on_progress or _ignore_progress,
                raise_if_canceled=self.raise_if_canceled,
            )
        finally:
            if process.is_calling:  # canceled, `on_progress` failed, or the process is gone
                self._function_process = None
                _stop(process.process, _FUNCTION_GRACE)
                process.close()

    def _end_function_process(self) -> None:
        """End the process of `call_in_process`, if any: the job's function is over."""
        process, self._function_process = self._function_process, None
        if process is not None:
            process.finish()
            _stop(process.process, _FUNCTION_GRACE)
            process.close()


class Task(Generic[R, P, ProgressT]):
    """A reusable worker with read-only loading state, built by `View.build_task` or `Jobs.task`.

    `changed` emits on the main thread when a run starts, reports progress, finishes,
    fails, or is dropped. After it, `progress_reported` emits each progress value,
    `finished` a run's result, and `failed` its exception, as a `Job`'s do. Their callbacks
    can ask for ``main_view`` and ``model``.
    Starting an already running task does nothing; `start_latest` replaces the run instead.
    Dropping the owner's jobs resets the task and discards queued progress and outcomes,
    as with ordinary jobs. Its state is an input of the `reactive` methods that read it.

    With `every`, a started task repeats: each run starts `every` seconds after the one
    before ends, with the same arguments, until `cancel`, `Jobs.cancel`, New, Open or closing
    the app. A run keeps the last result until its own outcome. A failure clears it. A
    canceled run that raises `JobCanceledError` leaves it. After a failure, the wait grows by
    `backoff` times at each failure in a row, up to `max_wait` seconds (ten times `every` if
    None), and a success sets it back to `every`. The three are fixed as the task is built.

    With `asks_before_close`, e.g. for a long calculation, New, Open and Exit ask the user
    before they stop a run (`MainView.ask_discard_changes`), unless it was asked to stop.

    On the web, `display_delay` says how soon and how often the page shows what a run changes.
    """

    def __init__(  # noqa: PLR0913 (the options of a task, each by its name)
        self,
        jobs: Jobs | None,
        work: Callable[Concatenate[Job[R, ProgressT], P], R],
        *,
        debounce: float = 0.2,
        every: float | None = None,
        backoff: float = 2.0,
        max_wait: float | None = None,
        asks_before_close: bool = False,
        display_delay: DisplayDelay | None = None,
    ) -> None:
        if every is not None and not 0 < every < math.inf:  # nor NaN
            msg = f"every must be more than 0 seconds, and finite, not {every}"
            raise ValueError(msg)
        if backoff < 1:
            msg = f"backoff must be 1 or more, not {backoff}"
            raise ValueError(msg)
        if every is not None and max_wait is not None and max_wait < every:
            msg = f"max_wait ({max_wait} s) must be every ({every} s) or more"
            raise ValueError(msg)
        # None until the main view holding the task's view has its jobs (`Jobs._adopt`)
        self._jobs = jobs
        self._work = work
        #: seconds `start_latest` waits for a newer call before it runs the work
        self.debounce = debounce
        #: whether New, Open and Exit ask the user before they stop a run
        self.asks_before_close = asks_before_close
        #: how long a web page waits before it asks for what a run changed: a run in progress
        #: keeps the one that it started with
        self.display_delay = display_delay or DisplayDelay()
        # read-only: a repeat in progress counts on them, checked here
        self._every = every
        self._backoff = backoff
        self._max_wait = max_wait
        # the arguments of the runs while the task repeats, else None
        self._repeat_args: tuple[tuple[Any, ...], dict[str, Any]] | None = None
        # whether the repeat started with the study (`starting_study`): its runs are too
        self._repeat_is_the_study_s = False
        # the failures in a row of the repeat's runs
        self._failures = 0
        # the next run in the timer, while the task waits for it
        self._due: _Due | None = None
        # changed each time the next run is scheduled or the repeat stops: a due run that the
        # timer had already posted then sees it isn't the current one any more
        self._generation = 0
        self._name: str = getattr(work, "__name__", "task")
        name, reference = self._name, weakref.ref(self)
        self._source = Source(lambda paths: paths.get(id(reference()), name))
        self.changed = SignalNoArgs()
        self.changed.connect(self._source.changed)
        #: each progress value of the current run, on the main thread, once
        self.progress_reported = Signal[ProgressT]()
        #: the result of a run that succeeded, on the main thread
        self.finished = Signal[R]()
        #: the exception of a run that failed, on the main thread
        self.failed = Signal[Exception]()
        self._job: Job[R, ProgressT] | None = None
        self._progress: ProgressT | None = None
        self._result: R | None = None
        self._error: Exception | None = None
        # set the views of `disables`, `cancel_with` and `show_state`: New and Open set the
        # fields to the study's (`View._leave_to_task`), then `Jobs._set_views` calls these
        self._setters: list[Callable[[], None]] = []
        #: what `show_progress` made, for each dialog
        self._openers: list[_ProgressOpener] = []
        # whether the views of `show_state` are visible as the study opened saved them, until
        # the next run: the study may hold the result that they show
        self._is_shown_as_saved = False
        self._reset()

    @property
    def is_running(self) -> bool:
        """Get whether this task is waiting for its current run's outcome."""
        self._source.read()
        return self._job is not None

    @property
    def every(self) -> float | None:
        """Get the seconds from a run's end to the next run's start; None runs once."""
        return self._every

    @property
    def backoff(self) -> float:
        """Get how many times longer the wait gets after each failure in a row."""
        return self._backoff

    @property
    def max_wait(self) -> float | None:
        """Get the longest wait after failures, in seconds; None for ten times `every`."""
        return self._max_wait

    @property
    def is_repeating(self) -> bool:
        """Get whether this task, with `every`, repeats its runs: from its start to its stop."""
        self._source.read()
        return self._repeat_args is not None

    @property
    def is_canceled(self) -> bool:
        """Get whether the current run was asked to stop; False once it is over."""
        self._source.read()
        return self._job is not None and self._job.is_canceled

    @property
    def progress(self) -> ProgressT | None:
        """Get the last progress value, or None before the run reports one."""
        self._source.read()
        return self._progress

    @property
    def result(self) -> R | None:
        """Get the last result, or None before success or after a failure; see `has_result`.

        A canceled run that raises `JobCanceledError` leaves it.
        """
        self._source.read()
        return self._result

    @property
    def error(self) -> Exception | None:
        """Get the run's exception, or None before failure."""
        self._source.read()
        return self._error

    @property
    def has_result(self) -> bool:
        """Get whether `result` holds the result of a run that succeeded, including None."""
        self._source.read()
        return self._has_result

    def start(self, *args: P.args, **kwargs: P.kwargs) -> bool:
        """Start the worker with fresh state; return False if it is already running.

        A task with `every` then repeats the run with these arguments, and returns False
        while it repeats.
        """
        _check_main_thread("Task.start")
        check_change(self._source, f"starts the task {self._name}")
        # not `is_running`: a reactive method starting it doesn't read its state
        if self._job is not None or self._repeat_args is not None:
            return False
        jobs = self._bound_jobs()
        self._reset()
        if self.every is not None:
            self._start_repeat(jobs, args, kwargs)
        try:
            self._run(jobs, self._work, args, kwargs)
        except BaseException:
            self.changed.emit()
            raise
        self.changed.emit()
        return True

    def start_latest(self, *args: P.args, **kwargs: P.kwargs) -> None:
        """Start the worker with these arguments, replacing a run still going on.

        For inputs that change quickly, e.g. a slider's value: the run waits `debounce`
        seconds before it calls the work, and a newer call cancels it and drops its outcome.
        So an obsolete result never replaces the latest. The last result stays until the
        new run's outcome, and a failure clears it. A task with `every` then repeats the run
        with these arguments, whether it repeated before or not.
        """
        _check_main_thread("Task.start_latest")
        check_change(self._source, f"starts the task {self._name}")
        jobs = self._bound_jobs()
        old, progress, error = self._job, self._progress, self._error
        job = jobs._new_job(self._work, self.display_delay, self.debounce)  # noqa: SLF001 (shared job lifecycle)
        self._job = job
        self._progress = None
        self._error = None
        job.progress.connect(self._report_progress)
        job.finished.connect(self._finish)
        job.failed.connect(self._fail)
        work = functools.partial(_debounced, self._work, self.debounce)
        try:
            jobs._start_job(job, work, args, kwargs)  # noqa: SLF001 (shared job lifecycle)
        except BaseException:
            # no thread: the run before goes on, its outcome still the task's, and the
            # repeat as it was, its next run included
            self._job, self._progress, self._error = old, progress, error
            raise
        self._is_shown_as_saved = False
        if old is not None:
            jobs._forget(old)  # noqa: SLF001 (shared job lifecycle)
        if self.every is not None:
            self._unschedule()
            self._start_repeat(jobs, args, kwargs)
        self.changed.emit()

    def _bound_jobs(self) -> Jobs:
        """Get the jobs that run this task; raise if its view is in no main view."""
        if self._jobs is None:
            msg = (
                f"The task {self._name} can't start yet: its view isn't in a main view. Start"
                " it once the main view is built, e.g. from a signal's callback or from the"
                " main view's loaded signal"
            )
            raise RuntimeError(msg)
        return self._jobs

    def cancel(self) -> None:
        """Ask the current run to stop; it still emits its outcome, as with `Job.cancel`.

        `changed` emits, `is_canceled` then true until the outcome. A repeating task
        stops repeating: no run follows. Raises `CalledInJobError` in a job's thread: a job
        cancels itself with `Job.cancel`.
        """
        _check_main_thread("Task.cancel")
        check_change(self._source, f"cancels the task {self._name}")
        job = self._job
        was_repeating = self._repeat_args is not None
        self._stop_repeat()
        if job is not None and not job.is_canceled:
            job.cancel()
            self.changed.emit()
        elif was_repeating:
            self.changed.emit()

    def disables(self, *views: View, enabled_if: Callable[[], bool] | None = None) -> None:
        """Disable `views` while this task runs, from now on, e.g. the fields of its run.

        The task sets their `is_enabled` at each start and outcome, a failure or a
        cancel's included, and when New or Open drop the run. It owns `is_enabled`: for a
        view with a condition of its own, e.g. a field to fill first, give `enabled_if`.
        The views are then enabled only while the task isn't running and it returns True,
        checked again each time a view field or a task's state that it read changes.
        A study doesn't save whether they are enabled: a run is no unsaved change.
        """
        for view in views:
            view._leave_to_task("is_enabled")  # noqa: SLF001 (what a study holds of a view)

        def update(view: View) -> None:
            view.is_enabled = not self.is_running and (enabled_if is None or enabled_if())

        def update_all() -> None:
            for view in views:
                update(view)

        self._setters.append(update_all)
        self.changed.connect(update_all, now=True)
        if enabled_if is not None:
            for view in views:
                # as a reactive method of `view`: the condition's reads are its inputs
                follow(view, "disables", functools.partial(update, view))

    def cancel_with(self, *controls: ButtonView | ActionView) -> None:
        """Cancel the run when one of `controls` is clicked or triggered, from now on.

        A button, or a menu's or a toolbar's action, e.g. Stop. Each is enabled only while
        a run goes on, or the task repeats, until it is asked to stop. A study doesn't save
        whether they are enabled.
        """
        from composeui.core.view import ActionView  # noqa: PLC0415 (it imports this module)

        def update() -> None:
            for control in controls:
                control.is_enabled = (self.is_running or self.is_repeating) and not self.is_canceled

        for control in controls:
            control._leave_to_task("is_enabled")  # noqa: SLF001 (what a study holds of a view)
            signal = control.triggered if isinstance(control, ActionView) else control.clicked
            signal.connect(self.cancel)
        self._setters.append(update)
        self.changed.connect(update, now=True)

    def show_state(
        self,
        status: LabelView,
        *,
        views: Iterable[View] = (),
        loading_text: str = T("Loading..."),
        progress_text: str = T("Loading... ({progress})"),
        failed_text: str = T("Failed: {error}"),
    ) -> None:
        """Show this task's state in `status`, and `views` only once it has a result, from now on.

        `status` shows while there is no result: `loading_text`, `progress_text` once the run
        reports progress, or `failed_text` after a failure. A failure, New and Open clear the
        result. After a failure and New, the views hide again, until the next run's. A run that is
        canceled and raises `JobCanceledError` leaves the result of the run before, and the views,
        as they were. A study saves whether `status` and the views are visible: Open leaves them as
        saved until the next run, although the task has no result then. To show or hide them is no
        unsaved change.
        """
        views = list(views)
        for view in (status, *views):
            view._leave_to_task("is_visible")  # noqa: SLF001 (what a study holds of a view)

        def show_state() -> None:
            has_result = self.has_result  # read first: the input that runs this again
            if not self._is_shown_as_saved:
                status.is_visible = not has_result
                for view in views:
                    view.is_visible = has_result
            if self.error is not None:
                status.text = status.tr(failed_text).format(error=self.error)
            elif self.progress is not None:
                status.text = status.tr(progress_text).format(progress=self.progress)
            else:
                status.text = status.tr(loading_text)

        self._is_shown_as_saved = False  # a study opened before knows nothing of these views
        self._setters.append(show_state)
        # as a reactive method of `status`: the task's state is its input
        follow(status, "show_state", show_state)

    def show_progress(
        self, dialog: ProgressDialogView, *, delay: float = 0.3, maximum: int = 100
    ) -> None:
        """Open `dialog` while this task runs, from now on, e.g. an import the user waits for.

        The app can't be used meanwhile. The dialog opens once a run has taken `delay` seconds,
        so that a short run shows nothing, and closes with the run. Its Cancel asks the run to
        stop, as `cancel` does. Its bar only shows that the run goes on, until the run reports
        an `int` (`Job.report_progress`): the steps done, out of `maximum`. Tasks can share a
        dialog: it stays open until none of them runs, and its Cancel asks each to stop.
        """
        dialog.rejected.connect(self.cancel)
        opener = _ProgressOpener(self, dialog, delay, maximum)
        self._openers.append(opener)
        self.changed.connect(opener.update, now=True)

    def _set_views(self) -> None:
        """Set the views of `disables`, `cancel_with` and `show_state` for this task's state."""
        for set_views in self._setters:
            set_views()

    def _reset(self) -> None:
        self._job = None
        self._progress = None
        self._result = None
        self._error = None
        self._has_result = False
        self._is_shown_as_saved = False
        self._stop_repeat()

    def _run(
        self,
        jobs: Jobs,
        work: Callable[..., object],
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
    ) -> None:
        """Start a run of `work`, the task's state left as it is: `start` resets it first."""
        job = jobs._new_job(self._work, self.display_delay)  # noqa: SLF001 (shared job lifecycle)
        if self._repeat_args is not None:
            job._is_the_study_s = self._repeat_is_the_study_s  # noqa: SLF001 (shared job lifecycle)
        self._job = job
        self._progress = None
        job.progress.connect(self._report_progress)
        job.finished.connect(self._finish)
        job.failed.connect(self._fail)
        try:
            jobs._start_job(job, work, args, kwargs)  # noqa: SLF001 (shared job lifecycle)
        except BaseException:
            self._job = None  # no thread: the task can start again
            self._stop_repeat()
            raise

    def _start_repeat(self, jobs: Jobs, args: tuple[Any, ...], kwargs: dict[str, Any]) -> None:
        """Repeat the runs with these arguments, from the run that starts now."""
        self._repeat_args = (args, kwargs)
        # started with the study, each run is the study's: what it gives isn't the user's change
        self._repeat_is_the_study_s = threading.get_ident() in jobs._starting_study  # noqa: SLF001 (the jobs' own bookkeeping)
        self._failures = 0

    def _stop_repeat(self) -> None:
        """Stop repeating: no run follows, not even one the timer posted already."""
        self._repeat_args = None
        self._unschedule()

    def _unschedule(self) -> None:
        """Take the next run out of the timer; one already posted is ignored once it comes."""
        self._generation += 1
        if self._due is not None:
            _TIMER.unschedule(self._due)
            self._due = None

    def _schedule_next(self, *, failed: bool) -> None:
        """Have the next run start after the wait, once the run before is over."""
        if self._repeat_args is None:  # stopped, e.g. by `Jobs.cancel`
            return
        assert self.every is not None  # repeating
        jobs = self._bound_jobs()
        self._failures = self._failures + 1 if failed else 0
        wait = repeat_wait(self.every, self.backoff, self.max_wait, self._failures)
        self._unschedule()
        self._due = _TIMER.schedule(
            time.monotonic() + wait,
            functools.partial(_post_due, weakref.ref(jobs), weakref.ref(self), self._generation),
        )

    def _run_due(self, generation: int) -> None:
        """Start the next run, on the main thread, unless it isn't the current one any more."""
        if generation != self._generation or self._repeat_args is None or self._jobs is None:
            return  # e.g. canceled, or started again, as the timer posted it
        self._due = None
        args, kwargs = self._repeat_args
        try:
            self._run(self._jobs, self._work, args, kwargs)
        finally:
            self.changed.emit()

    def _report_progress(self, value: ProgressT) -> None:
        self._progress = value
        self.changed.emit()
        self.progress_reported.emit(value)

    def _finish(self, result: R) -> None:
        self._job = None
        self._result = result
        self._has_result = True
        self._error = None  # a repeating task's failure before
        # before the signals: their callbacks may cancel the task
        self._schedule_next(failed=False)
        self.changed.emit()
        self.finished.emit(result)

    def _fail(self, error: Exception) -> None:
        # a run that the user stopped is no failure of the data shown: it stays. Another job's
        # cancel can reach a run too, e.g. a service's: a failure, as this one wasn't canceled
        job, self._job = self._job, None
        was_stopped = job is not None and job.is_canceled and isinstance(error, JobCanceledError)
        if not was_stopped:
            # else the next start, which clears the error, would show the result from before it
            self._result = None
            self._has_result = False
        self._error = error
        self._schedule_next(failed=True)
        self.changed.emit()
        self.failed.emit(error)


class _ProgressOpener:
    """What opens and closes the dialog of `Task.show_progress`, as its task's runs go."""

    def __init__(
        self, task: Task[Any, ..., Any], dialog: ProgressDialogView, delay: float, maximum: int
    ) -> None:
        # weak: the task holds this, by its `changed`
        self._task = weakref.ref(task)
        self._dialog = dialog
        self._delay = delay
        self._maximum = maximum
        #: the opening in the timer, while a run hasn't taken `delay` seconds yet
        self._due: _Due | None = None
        #: changed each time an opening is scheduled or forgotten: one that the timer had
        #: already posted then sees it isn't the current one any more
        self._generation = 0

    def update(self) -> None:
        """Show the task's state: called at each change of it."""
        task, dialog = self._task(), self._dialog
        assert task is not None  # its own signal calls this
        if not task.is_running:
            self.close()
            return
        dialog._runs.add(self._can_cancel)  # noqa: SLF001 (the dialog's runs, which only this keeps)
        progress = task.progress
        has_steps = isinstance(progress, int)
        dialog.content.value = progress if isinstance(progress, int) else 0
        dialog.content.maximum = self._maximum if has_steps else None
        if dialog.is_visible:
            self._show_cancel()  # a newer run can have replaced the one canceled
        elif self._due is None:
            jobs = task._bound_jobs()  # noqa: SLF001 (shared task lifecycle)
            self._due = _TIMER.schedule(
                time.monotonic() + self._delay,
                functools.partial(
                    _post_opening, weakref.ref(jobs), weakref.ref(self), self._generation
                ),
            )

    def close(self) -> None:
        """Close the dialog with the run, unless another task's still needs it."""
        self._forget_opening()
        runs = self._dialog._runs  # noqa: SLF001 (the dialog's runs, which only this keeps)
        runs.discard(self._can_cancel)
        if len(runs) == 0:
            self._dialog.forget()

    def _forget_opening(self) -> None:
        self._generation += 1
        if self._due is not None:
            _TIMER.unschedule(self._due)
            self._due = None

    def open_due(self, generation: int) -> None:
        """Open the dialog, on the main thread, unless its run ended meanwhile."""
        task = self._task()
        if generation != self._generation or task is None:
            return
        self._due = None
        self._dialog.open()
        self._show_cancel()

    def _show_cancel(self) -> None:
        """Enable Cancel while a run of the dialog can still be asked to stop."""
        self._dialog.cancel.is_enabled = any(
            can_cancel()
            for can_cancel in self._dialog._runs  # noqa: SLF001 (the dialog's runs, which only this keeps)
        )

    def _can_cancel(self) -> bool:
        task = self._task()
        return task is not None and not task.is_canceled


def _post_opening(
    jobs: weakref.ReferenceType[Jobs],
    opener: weakref.ReferenceType[_ProgressOpener],
    generation: int,
) -> None:
    """Have the main thread open the dialog of `opener`, if its jobs and it are still there."""
    owner, due = jobs(), opener()
    # a main view freed while its task ran: no test can see that nothing then happens
    if owner is not None and due is not None:  # pragma: no branch
        owner._post(functools.partial(due.open_due, generation))  # noqa: SLF001 (the task's own timer)


class JobSlots:
    """A limit on the jobs that run a block at once, the others waiting in the order they came.

    Make it at a module's level: the sessions of a web server share the process, so they
    share it too, e.g. to run 4 calculations at once for all users. See `slot`, and
    `move_ahead` to change the order of the line.
    """

    def __init__(self, limit: int) -> None:
        if limit < 1:
            # no job would ever get a slot
            msg = f"JobSlots needs a limit of 1 or more, not {limit}"
            raise ValueError(msg)
        self._limit = limit
        self._lock = threading.Lock()
        # the jobs waiting for a slot, the first one first, and the jobs holding one
        self._waiting: collections.deque[_Waiter] = collections.deque()
        self._waiters: dict[Job[Any, Any], _Waiter] = {}
        # those of them with an `on_wait`, woken each time the line moves up
        self._reporters: set[_Waiter] = set()
        self._holders: set[Job[Any, Any]] = set()

    @contextlib.contextmanager
    def slot(
        self, job: Job[Any, Any], *, on_wait: Callable[[int], None] | None = None
    ) -> Iterator[None]:
        """Run the block once `job` gets a slot: in its function, in its thread.

        While no slot is free, the job waits behind the jobs that came before it, and
        `on_wait` gets its place in the line, from 1, each time the place changes, in the
        job's thread: e.g. to report it (`Job.report_progress`). A job canceled before it gets
        a slot raises `JobCanceledError`, also with a slot free. The slot is free again once
        the block ends, also when it raises. A job takes one slot at a time: asking for a
        second one, also from `on_wait`, raises `RuntimeError`.
        """
        if current_job() is not job:
            # the main thread waiting would freeze the app, or a web session's requests
            msg = "JobSlots.slot must be called in the function of its job, in its thread"
            raise RuntimeError(msg)
        with self._lock:
            # also from `on_wait`, while it waits: with a slot left, the job would take two;
            # without, it would wait for itself
            if job in self._holders or job in self._waiters:
                msg = "The job already holds or waits for a slot: it can't ask for a second one"
                raise RuntimeError(msg)
            self._take(_Waiter(job, on_wait or _ignore_place, threading.Condition(self._lock)))
        try:
            yield
        finally:
            with self._lock:
                self._holders.discard(job)
                self._wake_first()

    def move_ahead(self, job: Job[Any, Any], *, can_pass: Callable[[Job[Any, Any]], bool]) -> bool:
        """Move `job`, waiting for a slot, ahead of the waiting jobs ahead of it that it can pass.

        `job` takes the place of the first waiting job ahead of it for which `can_pass` is true,
        and those jobs move back one place each, through the places of those jobs only. The
        other jobs keep their places: e.g. a session's run passes the runs of its session only.
        The jobs whose place changes get it through their `on_wait`. Return `False`, and change
        nothing, when `job` doesn't wait, e.g. it holds a slot or ended, or when it passes no
        job.
        """
        with self._lock:
            ahead = (
                [each.job for each in self._ahead_of(self._waiters[job])]
                if job in self._waiters
                else []
            )
        # outside the lock: `can_pass` may take a session's lock, as `on_wait` does
        passable = {other for other in ahead if can_pass(other)}
        with self._lock:
            # the line moved meanwhile: the jobs gone are passed no more, the jobs come keep
            # their places
            waiter = self._waiters.get(job)
            if waiter is None:
                return False
            places = [
                index for index, each in enumerate(self._ahead_of(waiter)) if each.job in passable
            ]
            if not places:
                return False
            places.append(self._waiting.index(waiter))
            moved = [self._waiting[index] for index in places]
            for index, each in zip(places, [moved[-1], *moved[:-1]]):
                self._waiting[index] = each
            for each in self._reporters:
                each.wake.notify()
            # `job` may be first now, with a slot that the previous first didn't take yet
            self._wake_first()
        return True

    def _ahead_of(self, waiter: _Waiter) -> Iterator[_Waiter]:
        """Return the waiting jobs ahead of `waiter`, the first one first, under the lock."""
        return itertools.takewhile(lambda each: each is not waiter, self._waiting)

    def _take(self, waiter: _Waiter) -> None:
        """Wait, under the lock, until `waiter` is first and a slot is free, then take it.

        A wake-up only says that the line moved: the loop reads the line again before it
        waits, so a wake-up sent while `on_wait` runs, outside the lock, is not missed.
        """
        job = waiter.job
        self._waiting.append(waiter)
        self._waiters[job] = waiter
        if waiter.on_wait is not _ignore_place:
            self._reporters.add(waiter)
        reported = 0
        taken = False
        try:
            while True:
                is_free = self._waiting[0] is waiter and len(self._holders) < self._limit
                # a job that reports nothing doesn't count its place, which costs the line
                silent = waiter.on_wait is _ignore_place
                place = 0 if is_free or silent else self._waiting.index(waiter) + 1
                if place not in {0, reported}:
                    reported = place
                    # outside the lock: on the web, a report takes a session's lock
                    self._lock.release()
                    try:
                        waiter.on_wait(place)
                    finally:
                        self._lock.acquire()
                elif job.is_canceled:
                    msg = "The job stopped waiting for a slot: it was canceled"
                    raise JobCanceledError(msg)
                elif is_free:
                    break
                else:
                    waiter.wake.wait(_SLOT_POLL)
            self._waiting.popleft()
            self._holders.add(job)
            taken = True
        finally:
            if not taken:
                self._waiting.remove(waiter)
            del self._waiters[job]
            self._reporters.discard(waiter)
            # the jobs behind it moved up: every job reporting its place looks again, those
            # ahead finding the same one, and the first one takes a slot left free, e.g. by
            # this job canceled
            for each in self._reporters:
                each.wake.notify()
            self._wake_first()

    def _wake_first(self) -> None:
        """Wake the first job waiting if a slot is free, under the lock: its turn came."""
        if self._waiting and len(self._holders) < self._limit:
            self._waiting[0].wake.notify()


class _HandOver(enum.Enum):
    """Where the jobs' results go: queued until the main view is rendered, then to it.

    Nowhere once the app has ended.
    """

    #: queued, for `Jobs.wait`, or for the renderer once the main view has one
    QUEUED = enum.auto()
    #: queued, for a web session's main view built and not rendered yet: a message's timer
    #: queues its clear there too, rather than run it beside the session's build
    AWAITING_SESSION = enum.auto()
    #: to the main view's renderer (`Jobs.hand_over_to`)
    HANDED_OVER = enum.auto()
    #: ignored: the app has ended, and its toolkit deletes what took them (`Jobs._close`)
    CLOSED = enum.auto()


class _Waiter:
    """A job waiting for a slot of `JobSlots`, woken alone when its turn or place changes."""

    __slots__ = ("job", "on_wait", "wake")

    def __init__(
        self, job: Job[Any, Any], on_wait: Callable[[int], None], wake: threading.Condition
    ) -> None:
        self.job = job
        self.on_wait = on_wait
        #: on the slots' lock
        self.wake = wake


def _ignore_place(_place: int) -> None:
    """Report nothing: a job given to `JobSlots.slot` without `on_wait` waits silently."""


def _ignore_progress(_value: object) -> None:
    """Drop a value that a function called in a process yielded, without `on_progress`."""


@contextlib.contextmanager
def starting_study(jobs: Jobs) -> Iterator[None]:
    """Tag the jobs this thread starts in the block as the study's start's.

    The app's start, New, Open and a restore start the study. What their jobs give is what
    the next start gives again, not the user's change (`MainView.has_unsaved_changes`).
    """
    blocks = jobs._starting_study  # noqa: SLF001 (the jobs' own bookkeeping)
    thread = threading.get_ident()
    blocks[thread] = blocks.get(thread, 0) + 1
    try:
        yield
    finally:
        blocks[thread] -= 1
        if blocks[thread] == 0:
            del blocks[thread]


def _debounced(
    work: Callable[Concatenate[Job[R, ProgressT], P], R],
    delay: float,
    job: Job[R, ProgressT],
    /,
    *args: P.args,
    **kwargs: P.kwargs,
) -> R | None:
    """Call `work` after `delay` seconds, unless a newer run replaced this one meanwhile."""
    if not job.sleep(delay) and job._superseded:  # noqa: SLF001 (shared job lifecycle)
        return None  # dropped: nobody gets it
    return work(job, *args, **kwargs)


def repeat_wait(every: float, backoff: float, max_wait: float | None, failures: int) -> float:
    """Get the seconds before a repeating task's next run, after `failures` in a row."""
    longest = 10 * every if max_wait is None else max_wait
    try:
        wait = every * backoff**failures
    except OverflowError:  # many failures in a row: the longest wait long since
        return longest
    return min(wait, max(longest, every))


#: a run in the timer: when it's due, a number keeping the order of equal times, and the call
#: that posts it
_Due = tuple[float, int, Callable[[], None]]


# The repeats of `Task` and this timer are modelled in specs/RepeatingTasks.tla, which
# `make specs` checks: change the spec with them, in the same commit.
class _Timer:
    """One thread for the process, starting the next run of each repeating task when it's due.

    It keeps the runs due in a heap, the first one due first, and sleeps until it. One thread
    for all the tasks: a web server runs a task per session.
    """

    def __init__(self) -> None:
        self._heap: list[_Due] = []
        self._condition = threading.Condition()
        self._order = itertools.count()
        self._thread: threading.Thread | None = None

    def schedule(self, due: float, post: Callable[[], None]) -> _Due:
        """Call `post` once `time.monotonic` reaches `due`, in a thread of its own."""
        entry = (due, next(self._order), post)
        with self._condition:
            heapq.heappush(self._heap, entry)
            if self._thread is None:
                # a daemon: closing the app doesn't wait for it
                self._thread = threading.Thread(
                    target=self._loop, name="composeui-repeat", daemon=True
                )
                self._thread.start()
            self._condition.notify()  # it may now have to wake sooner
        return entry

    def unschedule(self, entry: _Due) -> None:
        """Forget `entry`, unless it was posted already."""
        with self._condition:
            with contextlib.suppress(ValueError):  # posted already
                self._heap.remove(entry)
                heapq.heapify(self._heap)
            self._condition.notify()

    def _loop(self) -> None:
        while True:
            post = self._next()
            # in a thread of its own: a web session's post waits for the session's lock, which
            # a long request holds, and the other tasks' runs mustn't wait for it
            try:
                threading.Thread(target=post, name="composeui-repeat-post", daemon=True).start()
            except RuntimeError:  # pragma: no cover (no thread left)
                LOGGER.exception("A repeating task's next run couldn't start")

    def _next(self) -> Callable[[], None]:
        """Wait for the first run due, and take it out of the heap."""
        with self._condition:
            while True:
                now = time.monotonic()
                if self._heap and self._heap[0][0] <= now:
                    return heapq.heappop(self._heap)[2]
                # a longer wait than the platform's most, 49 days on Windows, would raise: it
                # then looks at the time again
                self._condition.wait(
                    min(self._heap[0][0] - now, threading.TIMEOUT_MAX) if self._heap else None
                )


_TIMER = _Timer()


def _post_due(
    jobs: weakref.ReferenceType[Jobs],
    task: weakref.ReferenceType[Task[Any, Any, Any]],
    generation: int,
) -> None:
    """Have the main thread start `task`'s next run, if its jobs and it are still there."""
    owner, due = jobs(), task()
    # a main view freed while its task waited: no test can see that nothing then happens
    if owner is not None and due is not None:  # pragma: no branch
        owner._post(functools.partial(due._run_due, generation))  # noqa: SLF001 (the task's own timer)


#: a stream of a process, with the callback its text goes to
_Stream = tuple[IO[bytes], Optional[Callable[[str], object]]]
#: a text read, with the callback it goes to
_Part = tuple[Optional[Callable[[str], object]], str]


class _SelectedOutput:  # posix only
    """The output of a process, read in the job's thread as it comes.

    Once the process's session is gone, all that it wrote is in the pipes already: the rest
    of the output is read without waiting for another thread, which a busy machine can hold.
    """

    def __init__(
        self, streams: list[_Stream], decoder: Callable[..., codecs.IncrementalDecoder]
    ) -> None:
        self._selector = selectors.DefaultSelector()
        for stream, target in streams:
            # what the selector gives back: its file is only known to have a number
            self._selector.register(
                stream, selectors.EVENT_READ, (stream, target, decoder(errors="replace"))
            )

    def start(self) -> None:
        """Nothing to start: the job's thread reads."""

    def pass_output(self, wait: float) -> None:
        """Give its callback the text that came, waiting up to `wait` seconds for some."""
        _give(self._read(wait))

    def finish(self) -> None:
        """Give its callback the rest of the text, once the process's session is gone."""
        parts: list[_Part] = []
        # a process that left the session can hold a pipe and write on: what the session
        # left is at the start of the pipe, which holds less than these reads take
        for _ in range(_OUTPUT_END_READS):
            parts.extend(self._read(0.0))
        _give(parts)

    def close(self) -> None:
        """Close the pipes still open."""
        for key in list(self._selector.get_map().values()):
            self._unregister(key.data[0])
        self._selector.close()

    def _read(self, wait: float) -> list[_Part]:
        """Read each pipe that has text or its end, waiting up to `wait` seconds for one."""
        parts = []
        for key, _ in self._selector.select(wait):
            stream, target, decoder = key.data
            # what the process has written, without waiting for a whole chunk
            data = os.read(key.fd, _OUTPUT_CHUNK)
            parts.append((target, decoder.decode(data, final=data == b"")))
            if data == b"":
                self._unregister(stream)
        return parts

    def _unregister(self, stream: IO[bytes]) -> None:
        """Stop reading `stream`, and close it."""
        self._selector.unregister(stream)
        stream.close()


class _ThreadedOutput:  # windows only
    """The output of a process, read by a thread per pipe: Windows can't select a pipe."""

    def __init__(
        self, streams: list[_Stream], decoder: Callable[..., codecs.IncrementalDecoder]
    ) -> None:
        # the text of both streams, with the callback it goes to, in the order it's read
        self._output: queue.SimpleQueue[_Part] = queue.SimpleQueue()
        self._readers = [
            threading.Thread(
                target=_read_output,
                args=(stream, decoder(errors="replace"), target, self._output),
                name="composeui-output",
                daemon=True,
            )
            for stream, target in streams
        ]

    def start(self) -> None:
        """Start the threads that read."""
        for reader in self._readers:
            reader.start()

    def pass_output(self, wait: float) -> None:
        """Give its callback the text read so far, waiting up to `wait` seconds for some."""
        parts = []
        try:
            if wait > 0:
                parts.append(self._output.get(timeout=wait))
            while True:
                parts.append(self._output.get_nowait())
        except queue.Empty:
            pass
        _give(parts)

    def finish(self) -> None:
        """Give its callback the rest of the text, once the process is stopped."""
        # what's left is a pipe's buffer, unless a process that the stopped one started
        # holds the output: it isn't waited for
        deadline = time.monotonic() + _OUTPUT_END_WAIT
        for reader in self._readers:
            reader.join(max(deadline - time.monotonic(), 0.0))
        self.pass_output(0.0)

    def close(self) -> None:
        """Nothing to close: each thread closes its pipe at its end."""


def _read_output(  # windows only
    stream: IO[bytes],
    decoder: codecs.IncrementalDecoder,
    target: Callable[[str], object] | None,
    output: queue.SimpleQueue[_Part],
) -> None:
    """Put the text that `stream` gives in `output`, for `target`, until its end.

    In a thread of its own.
    """
    with stream:
        # what the process has written, without waiting for a whole chunk
        while data := os.read(stream.fileno(), _OUTPUT_CHUNK):
            output.put((target, decoder.decode(data)))
    output.put((target, decoder.decode(b"", final=True)))


def _give(parts: list[_Part]) -> None:
    """Give each text of `parts` to its callback."""
    # each text that follows one for the same callback goes with it, in one call
    for target, texts in itertools.groupby(parts, key=operator.itemgetter(0)):
        text = "".join(text for _, text in texts)
        if text != "" and target is not None:
            target(text)


def _raise_past(
    timeout: float | None, started: float, command: Sequence[str | os.PathLike[str]]
) -> None:
    """Raise `subprocess.TimeoutExpired` once `timeout` seconds have passed since `started`."""
    if timeout is not None and time.monotonic() - started > timeout:
        raise subprocess.TimeoutExpired(list(command), timeout)


def _end_process(
    process: subprocess.Popen[bytes],
    grace: float,
    output: _SelectedOutput | _ThreadedOutput,
) -> None:
    """Stop `process` if it runs, and give its callbacks the rest of its output."""
    try:
        _stop(process, grace)
        output.finish()
    finally:
        output.close()


def _stop(process: subprocess.Popen[bytes], grace: float) -> None:
    """Stop `process`, which a job runs, and forget it."""
    _STOP_PROCESSES({process: grace})
    with _RUNNING_LOCK:
        _RUNNING.pop(process, None)


def stop_running_processes() -> None:
    """Stop the processes that jobs still run, e.g. as Python exits: the jobs' threads can't.

    The web backend calls it as its server stops too: uvicorn ends on SIGTERM without
    Python's exit.
    """
    with _RUNNING_LOCK:
        running = dict(_RUNNING)
    _STOP_PROCESSES(running)


def _kill(running: Mapping[subprocess.Popen[bytes], float]) -> None:
    """Kill each process of `running` unless it exited, and wait for it."""
    for process in running:
        process.kill()
        process.wait()


def _signal_group(process: subprocess.Popen[bytes], number: int) -> bool:  # posix only
    """Send signal `number` to the group of `process`; False when none of it is left."""
    try:
        os.killpg(process.pid, number)
    except (ProcessLookupError, PermissionError):  # macOS: a group of zombies refuses
        return False
    return True


def _stop_sessions(running: Mapping[subprocess.Popen[bytes], float]) -> None:  # posix only
    """Stop each process of `running` and what's left of its group, at once.

    Each group gets SIGTERM, then SIGKILL after the grace time that `running` gives.
    """
    started = time.monotonic()
    left = [process for process in running if _signal_group(process, signal.SIGTERM)]
    pause = _FIRST_STOP_POLL  # longer each time: most processes end at once
    while len(left) > 0:
        time.sleep(pause)
        pause = min(pause * 2, _PROCESS_POLL)
        elapsed = time.monotonic() - started
        stopping = []
        for process in left:
            if elapsed >= running[process]:
                _signal_group(process, signal.SIGKILL)
            else:
                process.poll()  # a zombie process started would else stay in the group
                if _signal_group(process, 0):
                    stopping.append(process)
        left = stopping
    _kill(running)


# how the processes that jobs run stop, with the processes they started where it can
_STOP_PROCESSES = _stop_sessions if os.name == "posix" else _kill
#: the processes of `Job.run_program` and `Job.call_in_process`, with their grace time
_RUNNING: dict[subprocess.Popen[bytes], float] = {}
_RUNNING_LOCK = threading.Lock()
# a job's thread is a daemon: Python doesn't wait for it to stop its process
atexit.register(stop_running_processes)
#: seconds between two checks of a process running, and the most between two of one stopping
_PROCESS_POLL = 0.05
#: seconds that the process of `Job.call_in_process` has to end after SIGTERM, on POSIX
_FUNCTION_GRACE = 5.0
#: seconds before the first check of a process stopping
_FIRST_STOP_POLL = 0.001
#: the most bytes of a process's output read at once
_OUTPUT_CHUNK = 65536
#: on POSIX, the most reads of a pipe once its process's session is gone: more than a pipe
#: holds (1 MiB on Linux, unless enlarged, 64 KiB on macOS)
_OUTPUT_END_READS = 16
#: on Windows, seconds to read the rest of a process's output, once it's stopped
_OUTPUT_END_WAIT = 2.0
# how the output of a process run by `Job.run_program` is read
_PROCESS_OUTPUT = _SelectedOutput if os.name == "posix" else _ThreadedOutput


class Jobs:
    """The jobs of a main view (`MainView.jobs`): functions run in threads.

    A job's function runs in a thread, so that the app stays responsive. It must not touch
    a view, because a toolkit's widgets belong to the main thread. It returns its result
    instead, and its job's `finished` emits the result on the main thread. There,
    callbacks update the views. Like the callbacks of any signal, they get the `main_view`
    and `model` they ask for. `Job.report_progress` emits the job's `progress` signal on
    the main thread. `Job.call_on_main_thread` hands it an arbitrary callback instead.
    A `DatabaseModel`'s database hands it the `changed` signals of the job's writes.

    `task` configures a reusable worker with progress, result and error state. Its
    ``changed`` signal shows the loading state, and its ``finished`` and ``failed``
    signals the outcome of each run.

    Call `start`, `cancel` and `drop` on the main thread, e.g. from a callback. Never call
    them from a job's function: the jobs aren't locked, as the main thread alone changes
    them. `Job.cancel` is the exception: any thread can call it. Called from a job's
    function, they raise `CalledInJobError`. To start another job, return what it needs
    instead, and start it from the callback that gets it.

    Uncaught `CalledInJobError`, `AssertionError`, `AttributeError`, `NameError`,
    `NotImplementedError` and `TypeError` escape the worker to Python's thread exception
    handler. Cleanup is dispatched to the main thread, without emitting `failed` or
    setting a task's `error`. The affected task returns to its idle state.

    New, Open and closing the app cancel the jobs running, and drop their results: the
    results belong to the study replaced. As a Qt or Textual app ends, it waits a few seconds
    for the functions canceled, before its model closes.
    """

    def __init__(self, main_view: MainView) -> None:
        self._main_view = weakref.ref(main_view)
        # those of the app that built the main view, if one did (`owned_by`)
        self._services: RunningServices | None = getattr(_OWNER, "services", None)
        self._model: weakref.ReferenceType[Model] | None = None
        #: True as the first job starts, False once the last one is over
        self.running_changed = Signal[bool]()
        self.running_changed.set_main_view(main_view)
        # the jobs started and not over yet: only changed on the main thread
        self._running: set[Job[Any, Any]] = set()
        #: how many ended, for a page to hear of each end without the wait of the others
        self._ended = 0
        #: the jobs whose outcome won't be emitted, while their threads go on
        self._forgotten: weakref.WeakSet[Job[Any, Any]] = weakref.WeakSet()
        #: where `drop` leaves its signals for later (`_replacing_study`); None to emit them
        self._late_signals: list[Callable[[], None]] | None = None
        #: the jobs' threads not yet over, dropped jobs' included, and what waits for them
        self._workers = 0
        self._after_workers: list[Callable[[], None]] = []
        self._workers_lock = threading.Lock()
        # weak: a list's row view, gone, takes its tasks along
        self._tasks: weakref.WeakValueDictionary[int, Task[Any, Any, Any]] = (
            weakref.WeakValueDictionary()
        )
        # the results handed back while the main view isn't rendered, for `wait`, or for its
        # renderer once it has one (`hand_over_to`)
        self._results: queue.SimpleQueue[Callable[[], None]] = queue.SimpleQueue()
        # where the results go: the jobs' threads queue theirs until the renderer has the
        # queued ones, so none waits forever or overtakes one queued before it
        self._delivery = _HandOver.QUEUED
        self._results_lock = threading.Lock()
        # what the jobs handed to a toolkit whose main thread hasn't called it yet, each with
        # a drain posted; the first drain to run calls all those waiting
        self._waiting: collections.deque[tuple[Job[Any, Any], Callable[[], None]]] = (
            collections.deque()
        )
        #: the blocks starting a study (`starting_study`), by thread: Textual's Open runs on a
        #: worker, while the main thread starts jobs of its own
        self._starting_study: dict[int, int] = {}
        # when the last job that the user started did, or will: those that the jobs' ends, a
        # timer or another session start follow it
        self._user_started_at = time.monotonic()

    @property
    def is_running(self) -> bool:
        return len(self._running) > 0

    def set_model(self, model: Model) -> None:
        """Give `model` to the callbacks asking for it (the app does)."""
        self._model = weakref.ref(model)
        self.running_changed.set_model(model)
        for task in self._live_tasks():
            for task_signal in (task.changed, task.progress_reported, task.finished, task.failed):
                task_signal.set_model(model)

    def task(  # noqa: PLR0913 (the options of a task, each by its name)
        self,
        work: Callable[Concatenate[Job[R, ProgressT], P], R],
        *,
        debounce: float = 0.2,
        every: float | None = None,
        backoff: float = 2.0,
        max_wait: float | None = None,
        asks_before_close: bool = False,
        display_delay: DisplayDelay | None = None,
    ) -> Task[R, P, ProgressT]:
        """Build a reusable task for `work`, without starting it; call on the main thread.

        `debounce` is the seconds `Task.start_latest` waits for a newer call. With `every`,
        the task repeats its runs, `every` seconds apart, with `backoff` and `max_wait` after
        failures (see `Task`). With `asks_before_close`, New, Open and Exit ask before they
        stop a run. On the web, `display_delay` says how soon and how often the page shows
        what a run changes.
        """
        _check_main_thread("Jobs.task")
        task = Task(
            self,
            work,
            debounce=debounce,
            every=every,
            backoff=backoff,
            max_wait=max_wait,
            asks_before_close=asks_before_close,
            display_delay=display_delay,
        )
        self._adopt(task)
        return task

    def _adopt(self, task: Task[Any, Any, Any]) -> None:
        """Run `task` from now on: a view's, built before its main view had these jobs."""
        task._jobs = self  # noqa: SLF001 (shared task lifecycle)
        name = task._name  # noqa: SLF001 (shared task lifecycle)
        self._bind_signal(task.changed, f"{name}.changed")
        self._bind_signal(task.progress_reported, f"{name}.progress_reported")
        self._bind_signal(task.finished, f"{name}.finished")
        self._bind_signal(task.failed, f"{name}.failed")
        self._tasks[id(task)] = task

    def _release(self, task: Task[Any, Any, Any]) -> None:
        """Forget `task`, of a list's row view removed: its run's outcome reaches no view.

        Its state is reset without `changed`, which would update the row's views.
        """
        job = task._job  # noqa: SLF001 (shared task lifecycle)
        task._reset()  # noqa: SLF001 (shared task lifecycle)
        task._jobs = None  # noqa: SLF001 (shared task lifecycle)
        self._tasks.pop(id(task), None)
        for opener in task._openers:  # noqa: SLF001 (shared task lifecycle)
            opener.close()  # the dialog can be the main view's, which stays
        if job is not None:  # a task's run is running until its outcome resets it
            self._forget(job)
            if not self.is_running:
                self.running_changed.emit(False)  # noqa: FBT003 (the signal's argument)

    def _live_tasks(self) -> list[Task[Any, Any, Any]]:
        """Get the tasks still held, by their views or the app, in the order they came."""
        return list(self._tasks.values())

    def _runs_to_ask_about(self) -> dict[Task[Any, ..., Any], Job[Any, Any]]:
        """Get the runs, by their task that `asks_before_close`, that weren't asked to stop."""
        jobs = {task: task._job for task in self._live_tasks() if task.asks_before_close}  # noqa: SLF001 (shared task lifecycle)
        return {task: job for task, job in jobs.items() if job is not None and not job.is_canceled}

    def _display_waits(self) -> list[float]:
        """Get how long a page waits before it asks again, for each job and task that needs it.

        A repeating task's next run starts `every` seconds after the one before: a page that
        asks once a wait shows its start at most one wait late.
        """
        waits = [job._display_wait() for job in self._running]  # noqa: SLF001 (the jobs' own bookkeeping)
        waits.extend(
            max(task.every, task.display_delay.longest)
            for task in self._live_tasks()
            if task.every is not None and task._repeat_args is not None  # noqa: SLF001 (shared task lifecycle)
        )
        return waits

    def _runs_since(self, seconds: float) -> bool:
        """Tell whether a job has run for `seconds` or more."""
        now = time.monotonic()
        return any(now - job._starts_at >= seconds for job in self._running)  # noqa: SLF001 (the jobs' own bookkeeping)

    def _least_running_wait(self) -> float | None:
        """Get the shortest wait of the jobs running (`_display_waits`), or None if none runs."""
        waits = [job._display_wait() for job in self._running]  # noqa: SLF001 (the jobs' own bookkeeping)
        return min(waits, default=None)

    @property
    def repeat_every(self) -> float | None:
        """Get the shortest `Task.every` of the tasks repeating, or None if none repeats."""
        waits = [
            task.every
            for task in self._live_tasks()
            if task.every is not None and task._repeat_args is not None  # noqa: SLF001 (shared task lifecycle)
        ]
        return min(waits, default=None)

    @property
    def follows_others(self) -> bool:
        """Tell whether other sessions' changes reach this one, e.g. a shared database's writes.

        The session takes them with `_catch_up`: at its requests on the web, where its page
        asks for them, and every `FOLLOW_SECONDS` on Qt and Textual.
        """
        model = None if self._model is None else self._model()
        return model is not None and model._follows_others()  # noqa: SLF001 (its session's model)

    def start(
        self,
        work: Callable[Concatenate[Job[R, ProgressT], P], R],
        *args: P.args,
        **kwargs: P.kwargs,
    ) -> Job[R, ProgressT]:
        """Run ``work(job, *args, **kwargs)`` in a thread; call it on the main thread.

        Connect to the job's signals right away: its outcome is emitted on the main
        thread, so no sooner than the code calling `start` is done. Raises
        `CalledInJobError` in a job's thread.
        """
        _check_main_thread("Jobs.start")
        job = self._new_job(work, DisplayDelay())
        self._start_job(job, work, args, kwargs)
        return job

    def _bind_signal(self, signal: Signal[Unpack[Ts]], name: str) -> None:
        signal.set_name(name)
        main_view = self._main_view()
        model = None if self._model is None else self._model()
        # Jobs and tasks are created while their main view lives.
        if main_view is not None:  # pragma: no branch
            signal.set_main_view(main_view)
        if model is not None:
            signal.set_model(model)

    def _new_job(
        self,
        work: Callable[Concatenate[Job[R, ProgressT], P], R],
        display_delay: DisplayDelay,
        starts_in: float = 0.0,
    ) -> Job[R, ProgressT]:
        job: Job[R, ProgressT] = Job(self._hand_over)
        job._display_delay = display_delay  # noqa: SLF001 (its jobs)
        job._starts_at += starts_in  # noqa: SLF001 (its jobs)
        # else short jobs one after another would each have the page ask as soon as the first:
        # many more requests, for as long as they go on
        if not _runs_without_the_user():
            self._user_started_at = job._starts_at  # noqa: SLF001 (its jobs)
        # not after its own start: the user's last job can still wait for a newer call
        job._waits_grow_from = min(self._user_started_at, job._starts_at)  # noqa: SLF001 (its jobs)
        job._services = self._services  # noqa: SLF001 (its jobs)
        job._is_the_study_s = threading.get_ident() in self._starting_study  # noqa: SLF001 (set by the jobs for the study's job)
        name = getattr(work, "__name__", "job")
        self._bind_signal(job.finished, f"{name}.finished")
        self._bind_signal(job.failed, f"{name}.failed")
        self._bind_signal(job.progress, f"{name}.progress")
        return job

    def _start_job(
        self,
        job: Job[R, ProgressT],
        work: Callable[..., object],
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
    ) -> None:
        self._running.add(job)
        if len(self._running) == 1:
            self.running_changed.emit(True)  # noqa: FBT003 (the signal's argument)
        with self._workers_lock:
            self._workers += 1
        # a daemon: an app that ends waits for it a few seconds only (`_close`)
        thread = threading.Thread(target=self._work, args=(job, work, args, kwargs), daemon=True)
        try:
            thread.start()
        except BaseException:  # e.g. no thread left: the job never runs, nor ends
            self._worker_ended()
            self._running.discard(job)
            if not self.is_running:
                self.running_changed.emit(False)  # noqa: FBT003 (the signal's argument)
            raise

    def _work_apart(self, work: Callable[[], None]) -> None:
        """Call `work`, of no job, in a thread that the app's end waits for (`_close`).

        New and Open don't drop it. Not a daemon: Python waits for it past `_CLOSE_SECONDS`, as
        a file that the user saves must be whole.
        """
        with self._workers_lock:
            self._workers += 1

        def run() -> None:
            try:
                work()
            finally:
                self._worker_ended()

        try:
            threading.Thread(target=run).start()
        except BaseException:
            self._worker_ended()
            raise

    @property
    def has_workers(self) -> bool:
        """Tell whether a job's thread is still alive, a dropped job's included."""
        with self._workers_lock:
            return self._workers > 0

    def after_workers(self, callback: Callable[[], None]) -> None:
        """Call `callback` once every job's thread has ended: now if none is alive.

        On the last thread's end otherwise: `callback` touches no view.
        """
        with self._workers_lock:
            if self._workers > 0:
                self._after_workers.append(callback)
                return
        callback()

    def _work(
        self,
        job: Job[Any, Any],
        work: Callable[..., object],
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
    ) -> None:
        try:
            self._run(job, work, args, kwargs)
        finally:
            try:
                job._end_function_process()  # noqa: SLF001 (the jobs' own bookkeeping)
            finally:
                self._worker_ended()

    def _worker_ended(self) -> None:
        """Count a job's thread as over, and call `after_workers`' callbacks if it was the last."""
        with self._workers_lock:
            self._workers -= 1
            callbacks: list[Callable[[], None]] = []
            if self._workers == 0:
                callbacks, self._after_workers = self._after_workers, []
        for callback in callbacks:
            callback()

    def _forget(self, job: Job[Any, Any]) -> None:
        """Cancel `job`, replaced or its task released: its progress and outcome won't be emitted.

        Its debounced work (`Task.start_latest`) doesn't run.
        """
        job._superseded = True  # noqa: SLF001 (the jobs' own bookkeeping)
        self._forgotten.add(job)
        job.cancel()
        self._running.discard(job)
        job._tell_over()  # noqa: SLF001 (the jobs' own bookkeeping)

    def cancel(self) -> None:
        """Cancel every job running; each still finishes, as soon as it notices.

        The tasks that repeat stop too, also those waiting for their next run, whose
        ``changed`` emits. Raises `CalledInJobError` in a job's thread: a job cancels itself
        with `Job.cancel`.
        """
        _check_main_thread("Jobs.cancel")
        self._cancel_runs()
        for task in self._live_tasks():
            if task._repeat_args is not None:  # noqa: SLF001 (shared task lifecycle)
                task._stop_repeat()  # noqa: SLF001 (shared task lifecycle)
                if task._job is None:  # noqa: SLF001 (shared task lifecycle)
                    task.changed.emit()  # a run's outcome emits it, else

    def _cancel_runs(self) -> None:
        """Cancel every job running, and nothing else: no signal emits.

        For a web session that ends: its app's code mustn't run in another session's request,
        and its posts, a repeating task's next run included, do nothing once it has ended.
        """
        for job in self._running:
            job.cancel()

    def _cancel_from_outside(self) -> None:
        """Cancel the jobs of a service whose thread is stuck, from another thread."""
        for job in self._running.copy():  # at once, as its thread may go on
            job.cancel()

    def drop(self) -> None:
        """Cancel every job running and forget it: its result won't be emitted.

        Reset all tasks, including completed ones, before emitting their ``changed``.
        Raises `CalledInJobError` in a job's thread.
        """
        _check_main_thread("Jobs.drop")
        was_running = self.is_running
        tasks = self._drop_runs()
        if self._late_signals is None:
            self._tell_dropped(tasks, was_running=was_running)
        elif was_running:  # else told by the drop that `_replacing_study` starts with
            self._late_signals.append(
                functools.partial(self._tell_dropped, tasks, was_running=was_running)
            )

    def _tell_dropped(self, tasks: list[Task[Any, Any, Any]], *, was_running: bool) -> None:
        if was_running and not self.is_running:  # told late, a callback before can start a job
            self.running_changed.emit(False)  # noqa: FBT003 (the signal's argument)
        for task in tasks:
            # unless a callback before removed its list's row: its widgets may be deleted
            if task._jobs is self:  # noqa: SLF001 (shared task lifecycle)
                task.changed.emit()

    @contextlib.contextmanager
    def _replacing_study(self, mark: Callable[[], None]) -> Iterator[contextlib.ExitStack[Any]]:
        """Drop the jobs before the block replaces the study's data and views.

        A callback of their end can start another job, for the study replaced: it is dropped too,
        without a signal, as its callback could start one again. What is given emits these
        signals once it ends, for the caller to emit them with the study in place. It calls
        `mark` first, so that their callbacks don't find the changes of the study replaced. They
        emit at once when the block fails.
        """
        self.drop()
        signals: contextlib.ExitStack[Any] = contextlib.ExitStack()
        with contextlib.ExitStack() as failed:
            failed.push(signals)
            late: list[Callable[[], None]] = []
            outer, self._late_signals = self._late_signals, late
            try:
                if self.is_running:
                    self.drop()
                yield signals
            finally:
                self._late_signals = outer
                for tell in reversed(late):  # the last added is called first
                    signals.callback(tell)
            failed.pop_all()
            if len(late) > 0:  # `mark` reads the whole study
                signals.callback(mark)

    def _drop_runs(self) -> list[Task[Any, Any, Any]]:
        """Drop the jobs and reset the tasks, without a signal; return the tasks."""
        # also a run replaced by a newer one: its thread can go on, and write into the next study
        for job in (*self._running, *self._forgotten):
            job._dropped = True  # noqa: SLF001 (the jobs' own bookkeeping)
        self._cancel_runs()  # the tasks' reset below stops their repeats
        dropped = list(self._running)
        self._running.clear()
        for job in dropped:
            job._tell_over()  # noqa: SLF001 (the jobs' own bookkeeping)
        tasks = self._live_tasks()
        for task in tasks:
            task._reset()  # noqa: SLF001 (reset all tasks before notifying their callbacks)
        return tasks

    def _close(self) -> None:
        """Drop the jobs for good as a Qt or Textual app ends, and wait for their threads.

        Call it on the main thread once the event loop has ended, before the model closes: a
        job may still read it. What the threads hand over from now on is ignored, as the
        toolkit deletes what took it. An error that a thread writes as Python exits can abort
        the process, so it waits for them, `_CLOSE_SECONDS` at most. No signal emits: the
        app's code would change views no longer shown.
        """
        with self._results_lock:
            self._delivery = _HandOver.CLOSED
        self._drop_runs()
        are_over = threading.Event()
        self.after_workers(are_over.set)
        if not are_over.wait(_CLOSE_SECONDS):
            LOGGER.warning("Jobs still run after they were canceled: the app ends without them")

    @batch()
    def _show_as_saved(self) -> None:
        """Leave the views of `Task.show_state` as the study just opened has them.

        Until each task's next run: a task that a callback started during the load shows its own.
        """
        for task in self._live_tasks():
            is_idle = task._job is None and not task._has_result  # noqa: SLF001 (shared task lifecycle)
            task._is_shown_as_saved = is_idle  # noqa: SLF001 (same)

    @batch()
    def _set_views(self) -> None:
        """Set the views as the tasks' state says, e.g. enabled, once a study is loaded."""
        for task in self._live_tasks():
            # a method of `Task` that only its jobs call: not for apps
            task._set_views()  # noqa: SLF001

    def wait(self, timeout: float = 10.0, *, until: Callable[[], bool] | None = None) -> None:
        """Wait for every job to be over, and emit the results here: for a main view not rendered.

        Use it for a main view that no toolkit shows, e.g. in a test. Its jobs' results wait
        for this call, which emits them on its own thread, as a toolkit would on its main one.
        It also emits the tables' ``changed`` of a `shared` database that another session
        wrote to, as a web session's request does: before each result, and before it returns.
        With `until`, it emits the results one by one and returns once `until()` is true,
        e.g. ``until=lambda: not task.is_running``, the other jobs still running: the results
        that come after it wait for a later call. While no result comes, it checks `until()`
        every 50 ms: a job's thread can make it true, e.g. by setting an event.
        Raises `TimeoutError` if jobs are still running, or `until()` is still false, after
        `timeout` seconds. The error names each service that a job waits for and that no one
        started.
        """
        main_view = self._main_view()
        if main_view is not None and main_view.renderer is not None:
            msg = "Jobs.wait is for a main view no toolkit shows: its event loop emits them"
            raise RuntimeError(msg)
        deadline = time.monotonic() + timeout
        self._catch_up()
        # with `until`, also wait with no job running: a repeating task's next run can still
        # come, and make it true
        while True:
            # read before the condition: the last check comes after the deadline
            remaining = deadline - time.monotonic()
            if until() if until is not None else not self._has_results_to_come():
                break
            pause = remaining if until is None else min(remaining, _UNTIL_POLL)
            try:
                emit = self._results.get(timeout=max(pause, 0))
            except queue.Empty:
                if until is not None:
                    if remaining > 0:
                        continue  # no result to emit, but a job's thread may have made it true
                    msg = f"The condition is still false after {timeout} s"
                else:
                    msg = f"{len(self._running)} jobs still running after {timeout} s"
                raise TimeoutError(msg + self._waiting_note()) from None
            self._catch_up()
            emit()
        self._catch_up()

    def _waiting_note(self) -> str:
        """Say what the jobs wait for that may never come, for `wait`'s `TimeoutError`."""
        waiting = {job._waits_for for job in self._running}  # noqa: SLF001 (its jobs)
        waits_for = sorted(what for what in waiting if what is not None)
        if len(waits_for) == 0:
            return ""
        them = "it" if len(waits_for) == 1 else "them"
        return (
            f", waiting for {', '.join(waits_for)}, which no one started: in a test, start"
            f" {them} with the app's `with` block, or a web app's test client"
        )

    def _runs(self, job: Job[Any, Any]) -> bool:
        """Tell whether `job` is one of these jobs, and not over yet; on the main thread."""
        return job in self._running

    def _serve(self, is_over: Callable[[], bool]) -> None:
        """Be the main thread of these jobs until `is_over()`, read after each callback.

        For a service, whose main view no toolkit shows (`composeui.core.services`). It calls
        what the jobs hand over, and emits the sessions' writes to the service's databases.
        `_post` wakes it to read `is_over()` again. What a callback raises is logged: the
        service goes on, as a toolkit's event loop does.
        """
        while not is_over():
            wait = FOLLOW_SECONDS if self.follows_others else None
            try:
                callback = self._results.get(timeout=wait)
            except queue.Empty:
                callback = None
            if is_over():
                return
            _call_logged(self._catch_up)  # first: what the callback reads is up to date
            if callback is not None:
                _call_logged(callback)
            callback = None  # not kept while nothing comes: it holds a job and its result

    def _catch_up(self) -> None:
        """Emit, here, the changes other sessions made since the last call.

        `Model._take_others_changes` gives them, e.g. a shared database's writes: each session
        takes them on its own thread, at its own requests, and a write calls no other session's
        code. They aren't the user's changes: a study without unsaved changes stays so. Call it
        outside a `batch`: the reactive methods that it runs are over as the study is taken as
        saved.
        """
        model = None if self._model is None else self._model()
        changes = [] if model is None else model._take_others_changes()  # noqa: SLF001 (its session's model)
        if len(changes) > 0:
            with _without_the_user():
                self._keep_saved(functools.partial(self._call_all, changes))

    @batch()
    def _call_all(self, callbacks: Sequence[Callable[[], None]]) -> None:
        """Call each of `callbacks`, the reactive methods running once after them all."""
        for callback in callbacks:
            # a callback of `changed` reads an outdated database: the next ones still run
            with contextlib.suppress(DatabaseVersionError):
                self._call_telling(callback)

    def _call_telling(self, callback: Callable[[], None]) -> None:
        """Call `callback`, on the main thread, and tell the user of a `DatabaseVersionError`."""
        try:
            callback()
        except DatabaseVersionError:
            self._tell_outdated()
            raise

    def _tell_outdated(self) -> None:
        main_view = self._main_view()
        if main_view is not None:  # pragma: no branch (a callback runs while the app is shown)
            main_view._tell_outdated()  # noqa: SLF001 (the main view's, for its backends and jobs)

    def _has_results_to_come(self) -> bool:
        """Get whether a job runs, or a result is on its way or queued, for `wait`."""
        return self.is_running or not self._results.empty()

    def _run(
        self,
        job: Job[R, ProgressT],
        work: Callable[..., object],
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
    ) -> None:
        """Run `work` in the job's thread, and hand its outcome to the main thread."""
        _CURRENT.job = job  # for the thread's life: a thread of its own per job
        try:
            result = work(job, *args, **kwargs)
        except PROGRAMMING_ERRORS:
            self._on_main_thread(job, functools.partial(self._abort, job))
            raise
        except Exception as error:  # the app's code: whatever it raises, the job is over
            name = getattr(work, "__name__", "job")
            if isinstance(error, RefusedError):
                LOGGER.warning("The job %s was refused: %s", name, error)
            elif isinstance(error, JobCanceledError):
                LOGGER.info("The job %s stopped: %s", name, error)
            else:
                LOGGER.exception("The job %s failed", name)
            self._on_main_thread(job, functools.partial(self._end, job, job.failed, error))
        except BaseException:
            # e.g. `sys.exit` in the work: no outcome to emit, but the job is over
            self._on_main_thread(job, functools.partial(self._abort, job))
            raise
        else:
            self._on_main_thread(job, functools.partial(self._end, job, job.finished, result))

    def _on_main_thread(self, job: Job[Any, Any], callback: Callable[[], None]) -> None:
        """Have `callback`, of `job`, called on the main thread, after those before it."""
        callback = functools.partial(self._call_telling, callback)
        main_view = self._main_view()
        if main_view is None:
            return  # the app is gone
        with self._results_lock:
            renderer = main_view.renderer if self._is_handed_over() else None
            if renderer is None:
                self._queue_result(callback)
                return
            # the web calls each one at once, in the job's thread: drained, a job's callback
            # could run in another's, inside its transaction. Textual, drained, calls them at
            # once too until its loop runs: the few callbacks of the app's start can
            drained = isinstance(renderer, MainRenderer) and renderer.draws_on_main_thread
            if drained:
                self._waiting.append((job, callback))
        # outside the lock: a web session's renderer takes the session's lock
        renderer.post_on_main_thread(
            functools.partial(_as_main_thread, self._drain if drained else callback)
        )

    def _post(self, callback: Callable[[], None]) -> None:
        """Have `callback`, of no job, called on the main thread, without waiting for it.

        E.g. a repeating task's next run. Queued as the jobs' results are until the main view
        is rendered.
        """
        main_view = self._main_view()
        with self._results_lock:
            # none once the app is gone: nothing then reads the queue
            rendered = main_view is not None and self._is_handed_over()
            renderer = None if main_view is None or not rendered else main_view.renderer
            if renderer is None:
                self._queue_result(callback)
                return
        # outside the lock: a web session's renderer takes the session's lock
        renderer.post_on_main_thread(functools.partial(_as_main_thread, callback))

    def _queue_result(self, callback: Callable[[], None]) -> None:
        """Queue `callback` until the main view is rendered; ignore it once the app has ended."""
        if self._delivery is not _HandOver.CLOSED:
            self._results.put(callback)

    def _drain(self) -> None:
        """Call, in order, all that the jobs handed over and the main thread hasn't called yet.

        A burst of progress reports is called by the first of its drains, the others find
        nothing left: the reactive methods run once after it. A study's job's callback runs
        alone: its reactive methods must have run before `_deliver` takes the study as saved.
        Each callback is taken from the queue as it's called: one that raises leaves the
        next to the next drain, and a nested event loop's drain (a modal dialog) goes on in
        order.
        """
        while True:
            callback = self._take_waiting(study=True)
            if callback is not None:
                callback()
                continue
            callback = self._take_waiting(study=False)
            if callback is None:
                return  # none left
            with batch():
                while callback is not None:
                    callback()
                    callback = self._take_waiting(study=False)

    def _take_waiting(self, *, study: bool) -> Callable[[], None] | None:
        """Take the first callback waiting if its job is the study's, or isn't if not `study`."""
        with self._results_lock:
            if len(self._waiting) == 0:
                return None
            job, callback = self._waiting[0]
            if job._is_the_study_s != study:  # noqa: SLF001 (the jobs' own bookkeeping)
                return None
            self._waiting.popleft()
            return callback

    def _await_session(self) -> None:
        """Take the main view as a web session's, built and not rendered yet."""
        self._delivery = _HandOver.AWAITING_SESSION

    def _takes_message_clears(self) -> bool:
        """Tell whether a message's timer gives its clear to `_post`, not to the renderer.

        For a web session's main view, built and not rendered yet, and once the app has ended:
        its toolkit deletes what its renderer calls.
        """
        hand_over = self._delivery
        if hand_over is _HandOver.QUEUED:
            return False
        if hand_over is _HandOver.AWAITING_SESSION:
            return True
        if hand_over is _HandOver.HANDED_OVER:
            return False
        if hand_over is _HandOver.CLOSED:
            return True
        assert_never(hand_over)

    def _is_handed_over(self) -> bool:
        """Tell whether the results go to the main view's renderer, no longer queued."""
        hand_over = self._delivery
        if hand_over is _HandOver.QUEUED:
            return False
        if hand_over is _HandOver.AWAITING_SESSION:
            return False
        if hand_over is _HandOver.HANDED_OVER:
            return True
        if hand_over is _HandOver.CLOSED:
            return False
        assert_never(hand_over)

    def hand_over_to(self, renderer: Renderer[Any, Any] | RendererContainer[Any]) -> None:
        """Hand the results queued before the main view was rendered to `renderer`, its own.

        In order, before any later one: a job started as the app is built, e.g. by
        `setup_model`, may be over before its main view is shown. `MainView.render` calls it.
        """
        while True:
            with self._results_lock:
                if self._results.empty():
                    self._delivery = _HandOver.HANDED_OVER
                    return
                callback = self._results.get()
            renderer.call_on_main_thread(callback)

    def _hand_over(self, job: Job[Any, Any], callback: Callable[[], None]) -> None:
        self._on_main_thread(job, functools.partial(self._call, job, callback))

    def _call(self, job: Job[Any, Any], callback: Callable[[], None]) -> None:
        """Call a job's `callback`, on the main thread; unless the job was dropped."""
        if job in self._running:
            self._deliver(job, callback)

    def _end(self, job: Job[Any, Any], signal: Signal[Any], outcome: object) -> None:
        """Emit the outcome of a job, on the main thread; unless it was dropped."""
        if job not in self._running:
            return
        self._running.discard(job)
        self._ended += 1
        try:
            if isinstance(outcome, DatabaseVersionError):
                # first: a callback of `failed` can show a message of its own instead
                self._tell_outdated()
            self._deliver(job, functools.partial(signal.emit, outcome))
        finally:  # a callback that raises leaves the jobs over all the same
            job._tell_over()  # noqa: SLF001 (the jobs' own bookkeeping)
            if not self.is_running:
                self.running_changed.emit(False)  # noqa: FBT003 (the signal's argument)

    def _deliver(self, job: Job[Any, Any], deliver: Callable[[], None]) -> None:
        """Call `deliver`, what `job` gives the main thread.

        A job started with the study gives what the next start gives again, not the user's
        change.
        """
        if job._is_the_study_s:  # noqa: SLF001 (the jobs' own bookkeeping)
            self._keep_saved(deliver)
        else:
            deliver()

    def _keep_saved(self, deliver: Callable[[], None]) -> None:
        """Call `deliver`, whose changes aren't the user's.

        A study without unsaved changes before is taken as saved after. The jobs that its
        callbacks start are the study's too.
        """
        main_view = self._main_view()
        keeping_saved = (
            contextlib.nullcontext() if main_view is None else main_view._keeping_saved()  # noqa: SLF001 (the main view's study, which only the core and backends keep)
        )
        with keeping_saved, starting_study(self):
            deliver()

    def _abort(self, job: Job[Any, Any]) -> None:
        """Clear a programming error's runtime state without emitting a business failure."""
        if job not in self._running:
            return
        self._running.discard(job)
        self._ended += 1
        try:
            for task in self._live_tasks():
                if task._job is job:  # noqa: SLF001 (shared job lifecycle)
                    task._reset()  # noqa: SLF001 (shared job lifecycle)
                    task.changed.emit()
        finally:
            job._tell_over()  # noqa: SLF001 (the jobs' own bookkeeping)
            if not self.is_running:
                self.running_changed.emit(False)  # noqa: FBT003 (the signal's argument)
