"""Work of the whole app, outside any session: opened as it starts, closed as it stops."""

from __future__ import annotations

import contextlib
import functools
import logging
import queue
import threading
import time
from typing import TYPE_CHECKING, Any, Callable, Generic, Union

import attrs
from typing_extensions import TypeVar, assert_never, overload

from composeui.core._views.base import set_references
from composeui.core._views.main import MainView
from composeui.core.jobs import TURNS, Job, Jobs, current_job, stop_running_processes
from composeui.core.shared import own_copy

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from composeui.core.model import Model

__all__ = ["Service", "ServiceContext", "ServiceError", "service"]

LOGGER = logging.getLogger("COMPOSEUI")

ValueT = TypeVar("ValueT")
R = TypeVar("R")
ProgressT = TypeVar("ProgressT", default=None)

#: seconds between two looks of a waiting job at whether it was canceled
_POLL = 0.1
#: seconds before a setup that failed runs again, doubled after each failure in a row
_FIRST_RETRY = 1.0
_LONGEST_RETRY = 60.0
#: seconds the services have, together, to end as the app stops
_STOP_SECONDS = 5.0
#: and after the programs that they still ran are stopped
_LAST_STOP_SECONDS = 1.0


class ServiceError(RuntimeError):
    """A service can't answer: it isn't running, its setup failed, or it stopped meanwhile."""


class ServiceContext:
    """What a service's function gets: the jobs of the service, and how it follows a model.

    The service's thread is the main thread of its jobs: it runs their callbacks, such as
    those of ``finished``, one at a time, and the functions that the sessions give the service.
    """

    def __init__(self, main_view: MainView, stopping: threading.Event) -> None:
        #: a main view that no one sees, for code that asks for one to start jobs. Nothing
        #: shows its messages (`MainView.notify`) or dialogs, and it isn't translated
        self.main_view = main_view
        self._stopping = stopping

    @property
    def jobs(self) -> Jobs:
        """The jobs of the service, which no session ends (`MainView.jobs`)."""
        return self.main_view.jobs

    @property
    def is_stopping(self) -> bool:
        """Whether the app stops: read it in a long setup, to leave it early."""
        return self._stopping.is_set()

    def use_model(self, model: Model) -> None:
        """Follow `model`, which the service built: call it before connecting to its signals.

        The callbacks asking for ``model`` get it. The `changed` signals of its `shared`
        databases then also emit for the writes of the sessions, within 2 seconds. Close
        the model at the end of the service's function.
        """
        set_references(self.main_view, self.main_view, model)
        self.jobs.set_model(model)
        for signal in model.signals:
            signal.set_main_view(self.main_view)
            signal.set_model(model)


class Service(Generic[ValueT]):
    """Work of the whole app, with a thread of its own: see `service`.

    Pass it to `composeui.core.application.run`, as ``services=[...]``. The app has one,
    whatever the number of sessions. A session's job uses the value that the service yields
    with `call` and `relay`, never directly: the value belongs to the service's thread.
    """

    def __init__(self, setup: Callable[[ServiceContext], Iterator[ValueT]]) -> None:
        self.__name__: str = getattr(setup, "__name__", "service")
        self.__doc__ = setup.__doc__
        self._block = contextlib.contextmanager(setup)
        self._lock = threading.Lock()
        # the run of the app started last: a stopped one refuses the calls
        self._run: _Run[ValueT] | None = None

    def call(self, job: Job[Any, Any], function: Callable[[ValueT], R]) -> R:
        """Call ``function(value)`` on the service's thread, and return its result.

        Call it in a job's thread, with its `job`. What `function` raises is raised here.
        Keep `function` short, as it holds back the service's other work: start a job in it
        for long work, with `relay`. While the service starts, the job waits. Raises
        `ServiceError` if the service can't answer, and `JobCanceledError` once the job is
        canceled. A function already given to the service still runs.
        """

        def act(value: ValueT, _jobs: Jobs, call: _Call[R, Any]) -> None:
            call.messages.put(_Result(function(value)))

        return self._ask(job, act)

    @overload
    def relay(
        self, job: Job[Any, ProgressT], function: Callable[[ValueT], Job[R, ProgressT]]
    ) -> R: ...
    @overload
    def relay(
        self, job: Job[Any, ProgressT], function: Callable[[ValueT], Job[R, ProgressT] | None]
    ) -> R | None: ...
    def relay(
        self, job: Job[Any, ProgressT], function: Callable[[ValueT], Job[R, ProgressT] | None]
    ) -> R | None:
        """Start a job of the service with ``function(value)``, and wait for its outcome here.

        `function` returns the job that it started with the service's jobs: `job` reports its
        progress, and gets its result or its error. It can return None when there is nothing
        to do, which is then the result. When the session ends, or `job` is canceled, the
        wait stops, and the service's job goes on. Raises as `call` does.
        """

        def act(value: ValueT, jobs: Jobs, call: _Call[R | None, ProgressT]) -> None:
            started = function(value)
            if started is None:
                call.messages.put(_Result(None))
                return
            if not jobs._runs(started):  # noqa: SLF001 (the service runs its jobs)
                msg = (
                    f"The function given to {self.__name__}.relay must return a job that it"
                    " started with the service's jobs, not one that is over or a session's"
                )
                raise ValueError(msg)
            started.progress.connect(call.report)
            started.finished.connect(lambda result: call.messages.put(_Result(result)))
            # a copy: two sessions can wait for the same job
            started.failed.connect(lambda error: call.messages.put(_Error(own_copy(error))))
            # last: without an outcome, e.g. after a bug or at the stop
            over = ServiceError(f"The job of the service {self.__name__} ended without a result")
            started._when_over(lambda: call.messages.put(_Error(over)))  # noqa: SLF001 (the service runs its jobs)

        return self._ask(job, act)

    def _ask(
        self, job: Job[Any, ProgressT], act: Callable[[ValueT, Jobs, _Call[R, ProgressT]], None]
    ) -> R:
        """Have the service's thread run `act`, and wait in `job` for what it answers."""
        if current_job() is not job:
            msg = (
                f"A call to the service {self.__name__} waits for its answer: make it in a job's"
                " function, with that job"
            )
            raise RuntimeError(msg)
        if getattr(TURNS, "held", 0) > 0:
            msg = (
                f"A call to the service {self.__name__} in a transaction of a database"
                " could wait for ever for a thread that waits for it: make it after"
            )
            raise RuntimeError(msg)
        run = self._run
        if run is None:
            msg = (
                f"The service {self.__name__} isn't running: pass it to run(services=[...]), and"
                " ask it once the app runs, e.g. from the main view's loaded"
            )
            raise ServiceError(msg)
        call: _Call[R, ProgressT] = _Call()
        try:
            run.give(call, act, job)
            return call.wait(job)
        finally:
            run.forget(call)

    def _expect(self) -> _Run[ValueT]:
        """Have the calls wait for a start to come (`RunningServices.expect`).

        One that already runs stays: a reload builds the changed app, whose module of the
        service may not be run again, while the previous app still runs.
        """
        with self._lock:
            run = self._run
            return (
                run if run is not None and run.has_started and not run.is_over else self._next_run()
            )

    def _start(self) -> _Run[ValueT]:
        """Start the service's thread, for an app that runs (`RunningServices.start`)."""
        with self._lock:
            run = self._next_run()
            run.thread.start()
            return run

    def _next_run(self) -> _Run[ValueT]:
        """Get the run to start: the one that the calls already wait for, or a new one."""
        run = self._run
        if run is None or run.is_over:
            run = self._run = _Run(self.__name__, self._block)
        elif run.has_started:
            msg = f"The service {self.__name__} is already running in this process"
            raise RuntimeError(msg)
        return run


def service(setup: Callable[[ServiceContext], Iterator[ValueT]]) -> Service[ValueT]:
    """Make a function the work of the whole app: its setup, a ``yield``, then its end.

    For example, one connection to a server, polled once for every session::

        @service
        def weather(context: ServiceContext) -> Iterator[Station]:
            with contextlib.closing(Station.connect()) as station:
                reading = context.jobs.task(read, every=10)
                reading.start(station)
                yield station


        run(AppView, services=[weather])

    The function runs on a thread of its own. Its setup never holds back the app's start: one
    that fails is logged, and runs again after a wait. Once the app stops, the jobs of the
    service are dropped, and the function goes on after its ``yield``. It has a few seconds
    to end. The sessions' jobs use the value yielded with `Service.call` and
    `Service.relay`.
    """
    return Service(setup)


@attrs.frozen
class _Result(Generic[R]):
    """The answer to a call."""

    value: R


@attrs.frozen
class _Error:
    """What the call raises."""

    error: BaseException


@attrs.frozen
class _Progress(Generic[ProgressT]):
    """A progress value of the job that a call relays."""

    value: ProgressT


class _Call(Generic[R, ProgressT]):
    """A call that a session's job waits for: the service's thread answers by messages."""

    def __init__(self) -> None:
        self.messages: queue.SimpleQueue[_Result[R] | _Error | _Progress[ProgressT]] = (
            queue.SimpleQueue()
        )
        #: whether its job still reads the messages
        self.is_waited = True

    def report(self, value: ProgressT) -> None:
        if self.is_waited:  # else they would pile up until the service's job ends
            self.messages.put(_Progress(value))

    def wait(self, job: Job[Any, ProgressT]) -> R:
        """Wait for the answer in `job`'s thread, reporting the progress."""
        while True:
            job.raise_if_canceled()  # at each turn: progress can come without a pause
            try:
                message = self.messages.get(timeout=_POLL)
            except queue.Empty:
                continue
            if isinstance(message, _Progress):
                job.report_progress(message.value)
            elif isinstance(message, _Result):
                return message.value
            elif isinstance(message, _Error):
                raise message.error
            else:
                assert_never(message)


@attrs.frozen
class _Starting:
    """The app starts, or the first setup runs: the calls wait."""


@attrs.frozen
class _Ready(Generic[ValueT]):
    """The service answers the calls."""

    value: ValueT
    jobs: Jobs


@attrs.frozen
class _Failed:
    """The last setup failed, and runs again later: the calls are refused meanwhile."""

    error: Exception


@attrs.frozen
class _Stopped:
    """The app stops, or its service was abandoned: final, and the calls are refused."""


_Phase = Union[_Starting, _Ready[ValueT], _Failed, _Stopped]


class _Run(Generic[ValueT]):
    """A service from a start of the app to its stop; another start makes another one."""

    def __init__(
        self,
        name: str,
        block: Callable[[ServiceContext], contextlib.AbstractContextManager[ValueT]],
    ) -> None:
        self.name = name
        self._block = block
        self._stopping = threading.Event()
        self._condition = threading.Condition()
        # both change under the condition
        self._phase: _Phase[ValueT] = _Starting()
        self._calls: set[_Call[Any, Any]] = set()
        # a daemon: a stuck service doesn't hold the process
        self.thread = threading.Thread(
            target=self._work, name=f"composeui-service-{name}", daemon=True
        )

    @property
    def has_started(self) -> bool:
        return self.thread.ident is not None

    @property
    def is_over(self) -> bool:
        with self._condition:
            return isinstance(self._phase, _Stopped)

    def give(
        self,
        call: _Call[R, ProgressT],
        act: Callable[[ValueT, Jobs, _Call[R, ProgressT]], None],
        job: Job[Any, Any],
    ) -> None:
        """Queue `act` for the service's thread, once it is ready; wait for it in `job`."""
        while True:
            with self._condition:
                phase = self._phase
                if isinstance(phase, _Ready):
                    self._calls.add(call)
                    answer = functools.partial(_answer, call, act, phase)
                    phase.jobs._post(answer)  # noqa: SLF001 (the service runs its jobs)
                    return
                if isinstance(phase, _Failed):
                    msg = f"The service {self.name} can't start: {phase.error}"
                    raise ServiceError(msg) from phase.error
                if isinstance(phase, _Stopped):
                    raise self._stopped_error()
                if not isinstance(phase, _Starting):
                    assert_never(phase)
                self._condition.wait(_POLL)
            job.raise_if_canceled()

    def forget(self, call: _Call[Any, Any]) -> None:
        call.is_waited = False
        with self._condition:
            self._calls.discard(call)

    def cancel(self) -> None:
        """Ask the service to stop, without waiting."""
        self._stopping.set()
        with self._condition:
            if isinstance(self._phase, _Ready):
                # wakes its thread
                self._phase.jobs._post(_do_nothing)  # noqa: SLF001 (the service runs its jobs)

    def cancel_jobs(self) -> None:
        """Cancel its jobs, when its thread is stuck in a callback and can't."""
        with self._condition:
            if isinstance(self._phase, _Ready):
                self._phase.jobs._cancel_from_outside()  # noqa: SLF001 (the service runs its jobs)

    def _stopped_error(self) -> ServiceError:
        return ServiceError(f"The service {self.name} has stopped")

    def become(self, phase: _Phase[ValueT]) -> None:
        """Change the phase, unless it is stopped, and tell the jobs that wait."""
        with self._condition:
            if isinstance(self._phase, _Stopped):  # e.g. abandoned
                return
            self._phase = phase
            if isinstance(phase, _Stopped):
                for call in self._calls:
                    call.messages.put(_Error(self._stopped_error()))
            self._condition.notify_all()

    def _work(self) -> None:
        """Run the service in its thread until it is canceled, its setup again if it fails."""
        wait = _FIRST_RETRY
        try:
            while not self._stopping.is_set():
                error = self._serve()
                if error is None:
                    return
                LOGGER.error(
                    "The service %s can't start, next try in %g s", self.name, wait, exc_info=error
                )
                self.become(_Failed(error))
                self._stopping.wait(wait)
                wait = min(2 * wait, _LONGEST_RETRY)
        finally:  # also for an exception that isn't an error, such as `sys.exit`
            self.become(_Stopped())

    def _serve(self) -> Exception | None:
        """Open the service, answer until it is canceled, and close it; return why it can't open."""
        main_view = MainView()
        is_open = False
        try:
            with self._block(ServiceContext(main_view, self._stopping)) as value:
                is_open = True
                self.become(_Ready(value, main_view.jobs))
                main_view.jobs._serve(self._stopping.is_set)  # noqa: SLF001 (the service runs its jobs)
                # before the end of the function, which closes what the calls use
                self.become(_Stopped())
                _drop(main_view.jobs)
        except Exception as error:
            if not is_open:
                return error
            LOGGER.exception("The service %s failed as it stopped", self.name)
        finally:
            _drop(main_view.jobs)  # those of a setup that failed too
        return None


def _answer(
    call: _Call[R, ProgressT],
    act: Callable[[ValueT, Jobs, _Call[R, ProgressT]], None],
    ready: _Ready[ValueT],
) -> None:
    """Run what a session's job asked, on the service's thread."""
    try:
        act(ready.value, ready.jobs, call)
    except BaseException as error:  # the job that asked raises it in its thread
        if not call.is_waited:
            LOGGER.exception("A function given to a service failed, after its job stopped waiting")
        call.messages.put(_Error(error))


def _drop(jobs: Jobs) -> None:
    """Drop the jobs of a service that ends, whatever the app's callbacks raise."""
    try:
        jobs.drop()
    except Exception:
        LOGGER.exception("A callback of a service's jobs failed as it stopped")


def _do_nothing() -> None:
    """Wake the thread of a service."""


class RunningServices:
    """The services of an app, started together and stopped together.

    A backend's application starts them as its app runs, and calls `stop` once its sessions are
    over, in a `finally`: it does nothing for services not started. A server that starts again
    starts them again.
    """

    def __init__(self, services: Sequence[Service[Any]]) -> None:
        self._services = services
        self._runs: list[_Run[Any]] = []

    def __len__(self) -> int:
        return len(self._services)

    def expect(self) -> None:
        """Have the calls wait for `start`: an app's jobs can start before it runs."""
        self._runs = [each._expect() for each in self._services]  # noqa: SLF001 (its own module's)

    def start(self) -> None:
        """Start them, without waiting for their setups."""
        for each in self._services:
            run = each._start()  # noqa: SLF001 (its own module's)
            if run not in self._runs:  # else expected
                self._runs.append(run)

    def cancel(self) -> None:
        """Ask the services to stop, without waiting."""
        for run in self._runs:
            run.cancel()

    def stop(self) -> None:
        """Stop the services, and wait for them a few seconds; log those that don't end."""
        self.cancel()
        self._join(_STOP_SECONDS)
        if any(run.thread.is_alive() for run in self._runs):
            for run in self._runs:
                run.cancel_jobs()
            # e.g. a program that ignores the signal to stop
            stop_running_processes()
            self._join(_LAST_STOP_SECONDS)
        for run in self._runs:
            if run.thread.is_alive():
                LOGGER.warning("The service %s doesn't stop: the app goes on without it", run.name)
            run.become(_Stopped())  # also one that never started
        self._runs.clear()

    def _join(self, seconds: float) -> None:
        deadline = time.monotonic() + seconds
        for run in self._runs:
            if run.has_started:
                run.thread.join(max(deadline - time.monotonic(), 0))
