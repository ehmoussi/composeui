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
from composeui.core.jobs import TURNS, Job, Jobs, current_job, owned_by, stop_running_processes
from composeui.core.shared import own_copy

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from composeui.core.model import Model

__all__ = ["Service", "ServiceContext", "ServiceError", "running_services", "service"]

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
    """A service can't answer, or failed: it isn't running, its setup failed, or it stopped.

    At the end of a test's block, it also names a service whose setup still fails, or whose
    function failed after its ``yield``.
    """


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

    Pass it to `composeui.core.application.run`, as ``services=[...]``. Each app runs its
    own, whatever the number of its sessions. A job uses the value that its app's service
    yields with `call` and `relay`, never directly: the value belongs to the service's thread.
    """

    def __init__(self, setup: Callable[[ServiceContext], Iterator[ValueT]]) -> None:
        self.__name__: str = getattr(setup, "__name__", "service")
        self.__doc__ = setup.__doc__
        self._block = contextlib.contextmanager(setup)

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
        run = self._run_for(job)
        call: _Call[R, ProgressT] = _Call()
        try:
            run.give(call, act, job)
            return call.wait(job)
        finally:
            run.forget(call)

    def _run_for(self, job: Job[Any, Any]) -> _Run[ValueT]:
        """Get the run of the service that `job` asks: its app's, else a test's block's."""
        owner = job._services  # noqa: SLF001 (the app of the job)
        run = None if owner is None else owner._run_of(self)  # noqa: SLF001 (its own module's)
        if run is None:
            with _BLOCKS_LOCK:
                block = _BLOCKS.get(self)
            run = None if block is None else block._run_of(self)  # noqa: SLF001 (its own module's)
        if run is None and owner is not None:
            msg = (
                f"The service {self.__name__} isn't one of this app's: pass it to"
                " `run(services=[...])`"
            )
            raise ServiceError(msg)
        if run is None:
            msg = (
                f"The service {self.__name__} isn't running for a job of a main view that no app"
                " built: ask it from a job of the app. In a test, run the job in"
                " `with running_services(...)`"
            )
            raise ServiceError(msg)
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

    Each app runs the function on a thread of its own. Its setup never holds back the app's
    start: one that fails is logged, and runs again after a wait. Once the app stops, it drops
    the jobs of the service, and the service waits for their threads while its value is still
    open: a job goes on until it next looks whether it was canceled (`Job.raise_if_canceled`).
    Then the function goes on after its ``yield``. The service has a few seconds for both. Then
    the app stops the processes that jobs still run (`Job.run_program`, `Job.call_in_process`),
    logs a warning, and goes on without what still runs: the end of a function whose job never ends
    doesn't run. The sessions' jobs use the value yielded with `Service.call` and `Service.relay`. A
    test, which has no `run`, starts it in the app's ``with`` block
    (`composeui.core.application.Application`), or with `running_services`.
    """
    return Service(setup)


@contextlib.contextmanager
def running_services(*services: Service[Any]) -> Iterator[None]:
    """Run `services` in the block, as `composeui.core.application.run` does in the app.

    For a test, which has no ``run``. For example::

        def test_the_station_answers() -> None:
            with running_services(weather):
                ...  # the jobs that call weather get its answers

    A job asks the services of its app, else those of the block: a job of a main view that no
    app built, such as ``MainView()``, or of an app without the service. The block doesn't wait
    for their setups: a call waits for the setup of its service. At its end, the services stop as
    they do when the app stops: the threads of their jobs are over, unless the log warns that a
    service doesn't stop or that its jobs still run. Then the block raises one `ServiceError`
    that names each service whose setup still fails, or whose function failed after its
    ``yield``. It does so also when the block raised an error of its own, which Python shows
    above it, but not over a skip or another exception that isn't an error, such as
    ``pytest.fail``. Raises `RuntimeError` for a service that another block runs: a job
    wouldn't know which one to ask.
    """
    running = RunningServices(services)
    with _BLOCKS_LOCK:
        taken = sorted({each.__name__ for each in services if each in _BLOCKS})
        if len(taken) > 0:
            msg = f"Another block of running_services runs {', '.join(taken)}"
            raise RuntimeError(msg)
        for each in services:
            _BLOCKS[each] = running
    try:
        running.start()  # which stops what it started, if it fails
        try:
            yield
        except BaseException as error:
            running.end_block(error)
            raise
        running.end_block(None)
    finally:
        with _BLOCKS_LOCK:
            for each in services:
                _BLOCKS.pop(each, None)


#: the services of the blocks of `running_services`, for the jobs of no app
_BLOCKS: dict[Service[Any], RunningServices] = {}
_BLOCKS_LOCK = threading.Lock()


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
class _Failure:
    """Why a service ends a test's block in failure: what it says, and the error."""

    text: str
    error: Exception


@attrs.frozen
class _Stopped:
    """The app stops, or its service was abandoned: final, and the calls are refused."""


_Phase = Union[_Starting, _Ready[ValueT], _Failed, _Stopped]


class _Run(Generic[ValueT]):
    """A service of an app from its start to its stop; another start makes another one."""

    def __init__(
        self,
        name: str,
        block: Callable[[ServiceContext], contextlib.AbstractContextManager[ValueT]],
        owner: RunningServices,
    ) -> None:
        self.name = name
        self._block = block
        # the services of the app: those that the service's jobs ask
        self._owner = owner
        self._stopping = threading.Event()
        self._condition = threading.Condition()
        # these change under the condition
        self._phase: _Phase[ValueT] = _Starting()
        self._calls: set[_Call[Any, Any]] = set()
        # a setup that failed and no other worked since, or the function's end that failed
        self._failure: _Failure | None = None
        # the jobs that its thread dropped, whose threads may still run: its thread's own
        self._dropped: list[Jobs] = []
        # whether its thread waits for the threads of its dropped jobs, for the stop's warning
        self._waits_for_jobs = False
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

    @property
    def failure(self) -> _Failure | None:
        with self._condition:
            return self._failure

    @property
    def waits_for_jobs(self) -> bool:
        with self._condition:
            return self._waits_for_jobs

    def give(
        self,
        call: _Call[R, ProgressT],
        act: Callable[[ValueT, Jobs, _Call[R, ProgressT]], None],
        job: Job[Any, Any],
    ) -> None:
        """Queue `act` for the service's thread, once it is ready; wait for it in `job`."""
        try:
            self._give(call, act, job)
        finally:
            job._waits_for = None  # noqa: SLF001 (what the job waits for, for `Jobs.wait`)

    def _give(
        self,
        call: _Call[R, ProgressT],
        act: Callable[[ValueT, Jobs, _Call[R, ProgressT]], None],
        job: Job[Any, Any],
    ) -> None:
        while True:
            with self._condition:
                phase = self._phase
                if isinstance(phase, _Ready):
                    self._calls.add(call)
                    answer = functools.partial(_answer, call, act, phase)
                    phase.jobs._post(answer)  # noqa: SLF001 (the service runs its jobs)
                    return
                if isinstance(phase, _Failed):
                    raise ServiceError(self._cant_start(phase.error)) from phase.error
                if isinstance(phase, _Stopped):
                    raise self._stopped_error()
                if not isinstance(phase, _Starting):
                    assert_never(phase)
                # held by an app that no one runs, e.g. a test's without its `with`: say so if
                # `Jobs.wait` stops waiting for the job
                waits_for = None if self.has_started else f"the service {self.name}"
                job._waits_for = waits_for  # noqa: SLF001 (what the job waits for, for `Jobs.wait`)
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

    def _cant_start(self, error: Exception) -> str:
        return f"The service {self.name} can't start: {error}"

    def _stopped_error(self) -> ServiceError:
        return ServiceError(f"The service {self.name} has stopped")

    def become(self, phase: _Phase[ValueT]) -> None:
        """Change the phase, unless it is stopped, and tell the jobs that wait."""
        with self._condition:
            if isinstance(self._phase, _Stopped):  # e.g. abandoned
                return
            self._phase = phase
            if isinstance(phase, _Failed):
                self._failure = _Failure(self._cant_start(phase.error), phase.error)
            elif isinstance(phase, _Ready):  # a next try worked
                self._failure = None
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
                if self._stopping.is_set():  # e.g. a long setup that the stop made leave
                    LOGGER.warning("The service %s stopped before its setup ended", self.name)
                    return
                LOGGER.error(
                    "The service %s can't start, next try in %g s", self.name, wait, exc_info=error
                )
                self.become(_Failed(error))
                self._stopping.wait(wait)
                wait = min(2 * wait, _LONGEST_RETRY)
        finally:  # also for an exception that isn't an error, such as `sys.exit`
            self.become(_Stopped())
            dropped, self._dropped = self._dropped, []
            self._wait_for(dropped)  # those of the setups that failed

    def _serve(self) -> Exception | None:
        """Open the service, answer until it is canceled, and close it; return why it can't open."""
        with owned_by(self._owner):
            main_view = MainView()
        jobs = main_view.jobs
        is_open = is_ended = False
        try:
            with self._block(ServiceContext(main_view, self._stopping)) as value:
                is_open = True
                self.become(_Ready(value, jobs))
                jobs._serve(self._stopping.is_set)  # noqa: SLF001 (the service runs its jobs)
                # before the end of the function, which closes what the calls and the jobs use
                self.become(_Stopped())
                self._end_jobs(jobs)
                self._wait_for([jobs])
                is_ended = True
        except Exception as error:
            if not is_open:
                return error
            LOGGER.exception("The service %s failed as it stopped", self.name)
            with self._condition:
                text = f"The service {self.name} failed as it stopped: {error}"
                self._failure = _Failure(text, error)
        finally:
            try:
                if is_ended:  # those that the function's end started, without their callbacks
                    jobs._drop_runs()  # noqa: SLF001 (the service runs its jobs)
                else:  # those of a setup that failed too
                    self._end_jobs(jobs)
            finally:  # waited for as the thread ends, not here: a setup's next try would wait
                self._dropped = [each for each in self._dropped if each.has_workers]
                if jobs.has_workers:
                    self._dropped.append(jobs)
        return None

    def _end_jobs(self, jobs: Jobs) -> None:
        """Drop the service's jobs: a canceled job goes on until it next looks whether it was.

        For example, until the end of a command.
        """
        try:
            _drop(jobs)
        finally:  # those that a callback of the drop started, without their callbacks
            jobs._drop_runs()  # noqa: SLF001 (the service runs its jobs)

    def _wait_for(self, dropped: list[Jobs]) -> None:
        """Wait for the threads of the `dropped` jobs, before what they use is closed.

        Without a limit: the stop gives the service a few seconds, stops the programs that the
        jobs run, then leaves the thread waiting (`_stop`).
        """
        with self._condition:
            self._waits_for_jobs = len(dropped) > 0
        for jobs in dropped:
            are_over = threading.Event()
            jobs.after_workers(are_over.set)
            are_over.wait()
        with self._condition:
            self._waits_for_jobs = False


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

    The app holds them from its build: its jobs' calls wait for `start`. A backend's
    application starts them as its app runs, and calls `stop` once its sessions are over, in a
    `finally`. A server that starts again starts them again, as new runs.
    """

    def __init__(self, services: Sequence[Service[Any]]) -> None:
        self._services = tuple(services)
        # replaced as a whole, for the jobs' threads that read it
        self._runs: dict[Service[Any], _Run[Any]] = self._new_runs()

    def __len__(self) -> int:
        return len(self._services)

    def _new_runs(self) -> dict[Service[Any], _Run[Any]]:
        return {each: _Run(each.__name__, each._block, self) for each in self._services}  # noqa: SLF001 (its own module's)

    def _run_of(self, service: Service[ValueT]) -> _Run[ValueT] | None:
        """Get the run of `service` that the calls ask, or None if the app doesn't have it."""
        run: _Run[ValueT] | None = self._runs.get(service)
        return run

    def start(self) -> None:
        """Start them, without waiting for their setups; `RuntimeError` if they already run."""
        runs = self._runs
        if any(run.has_started and not run.is_over for run in runs.values()):
            msg = "The services of this app already run: stop them before starting them again"
            raise RuntimeError(msg)
        # a server that starts again, or an app stopped before it started
        if any(run.has_started or run.is_over for run in runs.values()):
            runs = self._runs = self._new_runs()
        started: list[_Run[Any]] = []
        try:
            for run in runs.values():
                run.thread.start()
                started.append(run)
        except BaseException:  # e.g. no thread left: none of them is left running
            _stop(started)
            raise

    def cancel(self) -> None:
        """Ask the services to stop, without waiting."""
        for run in self._runs.values():
            run.cancel()

    def stop(self) -> None:
        """Stop the services, and wait for them a few seconds; log those that don't end.

        The calls then raise `ServiceError`, until a next `start`.
        """
        _stop(list(self._runs.values()))

    def end_block(self, error: BaseException | None) -> None:
        """Stop them at the end of a test's block, then raise why services failed, if they did.

        `error` is what the block raised. Nothing replaces a skip or an exception that isn't an
        error, such as ``pytest.fail``. Python shows another error above this one.
        """
        import unittest  # noqa: PLC0415 (for a test's block only, not at the app's start)

        self.stop()
        failures = [
            each for each in (run.failure for run in self._runs.values()) if each is not None
        ]
        skipped = isinstance(error, unittest.SkipTest)  # an error that pytest shows as a skip
        if len(failures) == 0 or skipped or not (error is None or isinstance(error, Exception)):
            return
        failed = ServiceError("; ".join(each.text for each in failures))
        if error is not None:  # the block's error stays shown, above it
            raise failed
        raise failed from failures[0].error


def _stop(runs: Sequence[_Run[Any]]) -> None:
    """Stop `runs`, and wait for them a few seconds; log those that don't end."""
    for run in runs:
        run.cancel()
    _join(runs, _STOP_SECONDS)
    if any(run.thread.is_alive() for run in runs):
        for run in runs:
            run.cancel_jobs()
        # e.g. a program that ignores the signal to stop
        stop_running_processes()
        _join(runs, _LAST_STOP_SECONDS)
    for run in runs:
        if run.thread.is_alive() and run.waits_for_jobs:
            LOGGER.warning(
                "The jobs of the service %s still run after the stop: the app goes on without them",
                run.name,
            )
        elif run.thread.is_alive():
            LOGGER.warning("The service %s doesn't stop: the app goes on without it", run.name)
        run.become(_Stopped())  # also one that never started


def _join(runs: Sequence[_Run[Any]], seconds: float) -> None:
    deadline = time.monotonic() + seconds
    for run in runs:
        if run.has_started:
            run.thread.join(max(deadline - time.monotonic(), 0))
