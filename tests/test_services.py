"""Tests for the services of an app: work that no session owns, which every session uses."""

from __future__ import annotations

import contextlib
import logging
import threading
import time
import unittest
from typing import TYPE_CHECKING, Any, Callable

import pytest

from composeui.core import jobs as jobs_module
from composeui.core import services as services_module
from composeui.core.application import Application
from composeui.core.jobs import Job, JobCanceledError, owned_by
from composeui.core.services import (
    RunningServices,
    ServiceContext,
    ServiceError,
    running_services,
    service,
)
from composeui.core.sqlitemodel import (
    DatabaseModel,
    SqliteDatabase,
    SqliteTable,
    per_session,
    shared,
    table,
)
from composeui.core.view import MainView

if TYPE_CHECKING:
    from collections.abc import Generator, Iterator, Sequence

    from composeui.core.jobs import Jobs
    from composeui.core.model import Model
    from composeui.core.services import Service

#: seconds a test waits at most for a thread
_TIMEOUT = 30.0


@contextlib.contextmanager
def _running(*services: Service[Any]) -> Generator[RunningServices]:
    """Run `services` in the block, for a test that stops them before its end."""
    running = RunningServices(services)
    running.start()
    try:
        yield running
    finally:
        running.stop()


def _timeout_note(jobs: Jobs, *, names_a_service: bool = True) -> str:
    """Get what `Jobs.wait` says once it names a service that no one started, or no longer."""
    deadline = time.monotonic() + _TIMEOUT / 3  # before the waits of the tests' services
    while True:  # until the job's thread is in the call, or out of it
        with pytest.raises(TimeoutError) as raised:
            jobs.wait(0.05)
        note = str(raised.value)
        if ("no one started" in note) is names_a_service or time.monotonic() > deadline:
            return note


def _session_of(running: RunningServices) -> MainView:
    """Build a session's main view of the app that runs `running`, as a web app does."""
    with owned_by(running):
        return MainView()


class _Asked:
    """A session's job that asks a service, and what it got; of no app without `main_view`."""

    def __init__(
        self, ask: Callable[[Job[Any, Any]], object], main_view: MainView | None = None
    ) -> None:
        self.main_view = MainView() if main_view is None else main_view
        self.results: list[object] = []
        self.errors: list[Exception] = []
        self.progress: list[object] = []
        self.job: Job[Any, Any] = self.main_view.jobs.start(ask)
        self.job.finished.connect(self.results.append)
        self.job.failed.connect(self.errors.append)
        self.job.progress.connect(self.progress.append)

    def wait(self) -> _Asked:
        self.main_view.jobs.wait(_TIMEOUT)
        return self

    def error(self) -> Exception:
        self.wait()
        assert self.results == []
        (error,) = self.errors
        return error


def _sleep(job: Job[None]) -> None:
    job.sleep(_TIMEOUT)


@service
def _jobs_of(context: ServiceContext) -> Iterator[Jobs]:
    yield context.jobs


def test_a_job_of_the_service_gives_its_progress_and_result_to_the_session_that_asked() -> None:
    def count(job: Job[str, int], name: str) -> str:
        for step in (1, 2):
            job.report_progress(step)
        return f"{name} done"

    with running_services(_jobs_of):
        asked = [
            _Asked(lambda job: _jobs_of.relay(job, lambda jobs: jobs.start(count, "alice"))),
            _Asked(lambda job: _jobs_of.relay(job, lambda jobs: jobs.start(count, "bob"))),
        ]
        for each in asked:
            each.wait()

    assert [each.results for each in asked] == [["alice done"], ["bob done"]]
    assert [each.progress for each in asked] == [[1, 2], [1, 2]]


def test_a_relay_that_starts_nothing_gives_none() -> None:
    with running_services(_jobs_of):
        asked = _Asked(lambda job: _jobs_of.relay(job, lambda _jobs: None)).wait()

    assert asked.results == [None]


def test_every_session_waiting_for_one_job_gets_its_error() -> None:
    release = threading.Event()
    joined: list[Job[None, None]] = []
    both_joined = threading.Event()

    def fail(_job: Job[None]) -> None:
        assert release.wait(_TIMEOUT)
        msg = "no connection"
        raise OSError(msg)

    def join(jobs: Jobs) -> Job[None, None]:
        joined.append(joined[0] if len(joined) > 0 else jobs.start(fail))
        if len(joined) == 2:
            both_joined.set()
        return joined[0]

    with running_services(_jobs_of):
        asked = [_Asked(lambda job: _jobs_of.relay(job, join)) for _ in range(2)]
        try:
            assert both_joined.wait(_TIMEOUT)
        finally:
            release.set()
        errors = [each.error() for each in asked]

    assert [str(error) for error in errors] == ["no connection"] * 2
    assert errors[0] is not errors[1]  # raised in two threads: one would gather both's frames


def test_a_call_runs_on_the_service_s_thread_and_raises_its_errors_in_the_job() -> None:
    threads: list[threading.Thread] = []

    @service
    def counter(_context: ServiceContext) -> Iterator[dict[str, int]]:
        threads.append(threading.current_thread())
        yield {"runs": 3}

    def read(counts: dict[str, int]) -> int:
        threads.append(threading.current_thread())
        return counts["runs"]

    def refuse(_counts: dict[str, int]) -> None:
        msg = "nothing to stop"
        raise ValueError(msg)

    with running_services(counter):
        read_by = _Asked(lambda job: counter.call(job, read)).wait()
        refused = _Asked(lambda job: counter.call(job, refuse)).error()

    assert read_by.results == [3]
    assert threads[0] is threads[1]
    assert isinstance(refused, ValueError)
    assert str(refused) == "nothing to stop"


def test_a_session_that_stops_waiting_leaves_the_service_s_job_running() -> None:
    started, release = threading.Event(), threading.Event()
    done: list[str] = []

    def work(job: Job[str, int]) -> str:
        started.set()
        while not release.wait(0.01):
            job.report_progress(1)  # faster than the session looks at its cancel
        job.report_progress(2)  # no one waits for it any more
        return "kept"

    def start(jobs: Jobs) -> Job[str, int]:
        job: Job[str, int] = jobs.start(work)
        job.finished.connect(done.append)
        return job

    with running_services(_jobs_of):
        asked = _Asked(lambda job: _jobs_of.relay(job, start))
        try:
            assert started.wait(_TIMEOUT)
            asked.job.cancel()  # as the end of its session does
            assert isinstance(asked.error(), JobCanceledError)
        finally:
            release.set()
        other = _Asked(lambda job: _jobs_of.call(job, lambda jobs: jobs.is_running))
        while other.wait().results == [True]:
            other = _Asked(lambda job: _jobs_of.call(job, lambda jobs: jobs.is_running))

    assert done == ["kept"]


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
@pytest.mark.parametrize("ends", ["bug", "drop"])
def test_a_job_that_ends_without_an_outcome_doesn_t_leave_the_session_waiting(ends: str) -> None:
    release = threading.Event()

    def work(_job: Job[None]) -> None:
        if ends == "bug":
            raise AttributeError  # a programming error: no `failed`
        assert release.wait(_TIMEOUT)

    def start(jobs: Jobs) -> Job[None, None]:
        job: Job[None, None] = jobs.start(work)
        if ends == "drop":
            # by a callback that runs once the session waits
            other: Job[None, None] = jobs.start(lambda _job: None)
            other.finished.connect(lambda _result: jobs.drop())
        return job

    with running_services(_jobs_of):
        try:
            error = _Asked(lambda job: _jobs_of.relay(job, start)).error()
        finally:
            release.set()

    assert isinstance(error, ServiceError)
    assert "ended without a result" in str(error)


def test_a_relay_refuses_a_job_that_the_service_doesn_t_run() -> None:
    session = MainView()
    foreign: Job[None, None] = session.jobs.start(lambda _job: None)

    with running_services(_jobs_of):
        error = _Asked(lambda job: _jobs_of.relay(job, lambda _jobs: foreign)).error()
    session.jobs.wait()

    assert isinstance(error, ValueError)
    assert "must return a job" in str(error)


def test_a_service_is_asked_in_a_job_with_its_own_job_only() -> None:
    other: Job[None, None] = MainView().jobs.start(lambda _job: None)

    with running_services(_jobs_of):
        # on the main thread, it would freeze the app; on the service's, it would wait for itself
        with pytest.raises(RuntimeError, match="in a job's function"):
            _jobs_of.call(other, lambda _jobs: None)
        error = _Asked(
            lambda job: _jobs_of.call(job, lambda _jobs: _jobs_of.call(job, lambda _jobs: None))
        ).error()

    assert "in a job's function" in str(error)


def test_a_service_s_job_asks_another_service() -> None:
    @service
    def station(context: ServiceContext) -> Iterator[Jobs]:
        yield context.jobs

    def ask(job: Job[bool]) -> bool:
        return _jobs_of.call(job, lambda jobs: jobs.is_running)

    # an app's: its services' jobs ask its services too
    with Application(build_main_view=MainView, services=[_jobs_of, station]) as app:
        asked = _Asked(
            lambda job: station.relay(job, lambda jobs: jobs.start(ask)), app.main_view
        ).wait()

    assert asked.results == [False]


class _Runs(SqliteTable):
    create = "CREATE TABLE run(name TEXT NOT NULL);"

    def add(self, name: str) -> None:
        with self.connection() as db:
            db.execute("INSERT INTO run VALUES (?)", (name,))

    def names(self) -> list[str]:
        return self.fetch_column("SELECT name FROM run ORDER BY rowid")


class _Data(SqliteDatabase):
    runs = table(_Runs)


class _RunsModel(DatabaseModel):
    study = per_session(_Data)
    data: _Data


def _runs_model() -> type[_RunsModel]:
    """Get a model sharing a database of its own: the process keeps one per class."""

    class Data(_Data):
        pass

    class RunsModel(_RunsModel):
        data = shared(Data)

    return RunsModel


@pytest.mark.parametrize("database", ["data", "study"])
def test_a_service_is_not_asked_inside_a_transaction_that_it_could_wait_for(database: str) -> None:
    with contextlib.closing(_runs_model()()) as model, running_services(_jobs_of):

        def ask_inside(job: Job[None]) -> None:
            with getattr(model, database).connection():
                _jobs_of.call(job, lambda _jobs: None)

        def ask_after(job: Job[str]) -> str:
            with getattr(model, database).connection():
                pass
            return _jobs_of.call(job, lambda _jobs: "answered")

        error = _Asked(ask_inside).error()
        asked = _Asked(ask_after).wait()

    assert isinstance(error, RuntimeError)
    assert "in a transaction" in str(error)
    assert asked.results == ["answered"]


def test_a_service_follows_the_sessions_writes_and_gives_its_callbacks_the_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(jobs_module, "FOLLOW_SECONDS", 0.05)
    build_model = _runs_model()
    ready, told = threading.Event(), threading.Event()
    seen: list[tuple[list[str], bool]] = []

    @service
    def runs(context: ServiceContext) -> Iterator[None]:
        with contextlib.closing(build_model()) as model:
            context.use_model(model)

            def follow(*, main_view: MainView, model: Model) -> None:
                assert isinstance(model, _RunsModel)
                seen.append((model.data.runs.names(), main_view is context.main_view))
                told.set()

            model.data.runs.changed.connect(follow)
            ready.set()
            yield

    with contextlib.closing(build_model()) as session, running_services(runs):
        assert ready.wait(_TIMEOUT)
        session.data.runs.add("solver")
        assert told.wait(_TIMEOUT)

    assert seen == [(["solver"], True)]


def test_a_service_s_repeated_work_runs_without_a_session_past_a_callback_s_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    looks: list[int] = []
    third = threading.Event()

    def look(_job: Job[int]) -> int:
        return len(looks) + 1

    def keep(count: int) -> None:
        looks.append(count)
        if count == 1:
            msg = "the first look fails"
            raise ValueError(msg)
        if count == 3:
            third.set()

    @service
    def poller(context: ServiceContext) -> Iterator[None]:
        task = context.jobs.task(look, every=0.01)
        task.finished.connect(keep)
        task.start()
        yield

    with caplog.at_level(logging.ERROR, logger="COMPOSEUI"), running_services(poller):
        assert third.wait(_TIMEOUT)

    assert looks[:3] == [1, 2, 3]
    assert "the first look fails" in caplog.text


def test_a_job_waits_for_the_setup_and_can_stop_waiting() -> None:
    opening, release = threading.Event(), threading.Event()

    @service
    def slow(_context: ServiceContext) -> Iterator[str]:
        opening.set()
        assert release.wait(_TIMEOUT)
        yield "ready"

    with running_services(slow):
        try:
            assert opening.wait(_TIMEOUT)
            canceled = _Asked(lambda job: slow.call(job, str.upper))
            canceled.job.cancel()
            assert isinstance(canceled.error(), JobCanceledError)
            patient = _Asked(lambda job: slow.call(job, str.upper))
        finally:
            release.set()
        patient.wait()

    assert patient.results == ["READY"]


def test_a_setup_that_fails_is_logged_and_tried_again_until_it_works(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(services_module, "_FIRST_RETRY", 0.01)
    monkeypatch.setattr(services_module, "_LONGEST_RETRY", 0.01)
    is_up, has_opened = threading.Event(), threading.Event()
    left: list[Job[None, None]] = []

    @service
    def station(context: ServiceContext) -> Iterator[str]:
        left.append(context.jobs.start(_sleep))
        if not is_up.is_set():
            msg = "no route to the station"
            raise OSError(msg)
        has_opened.set()
        yield "sunny"

    with caplog.at_level(logging.ERROR, logger="COMPOSEUI"), running_services(station):
        refused = _Asked(lambda job: station.call(job, str.upper)).error()
        is_up.set()
        assert has_opened.wait(_TIMEOUT)
        asked = _Asked(lambda job: station.call(job, str.upper)).wait()
        while len(asked.errors) > 0:  # the setup is over, not yet told
            asked = _Asked(lambda job: station.call(job, str.upper)).wait()

    assert isinstance(refused, ServiceError)
    assert str(refused) == "The service station can't start: no route to the station"
    assert isinstance(refused.__cause__, OSError)
    assert asked.results == ["SUNNY"]
    assert "The service station can't start" in caplog.text
    assert left[0].is_canceled  # the failed setup's job doesn't outlive it


@service
def _broken(_context: ServiceContext) -> Iterator[str]:
    msg = "no 'cluster' in the settings"
    raise KeyError(msg)
    yield "never"


@pytest.mark.parametrize("block", ["running_services", "app"])
def test_a_block_ends_with_the_error_of_a_setup_that_fails_above_the_test_s_own(
    block: str,
) -> None:
    app = Application(build_main_view=MainView, services=[_broken])
    services: contextlib.AbstractContextManager[object] = (
        running_services(_broken) if block == "running_services" else app
    )
    # the jobs of a main view of no app ask the block, the app's jobs its own service
    main_view = MainView() if block == "running_services" else app.main_view
    refused: list[Exception] = []

    def run_one() -> None:  # e.g. a run that the broken service would end
        refused.append(_Asked(lambda job: _broken.call(job, str.upper), main_view).error())
        msg = f"the run didn't end: {refused[0]}"
        raise TimeoutError(msg)

    with pytest.raises(ServiceError) as raised, services:
        run_one()

    assert "can't start" in str(refused[0])  # its setup failed before the block's end
    assert str(raised.value) == "The service _broken can't start: \"no 'cluster' in the settings\""
    assert isinstance(raised.value.__context__, TimeoutError)  # the test's, shown above it
    assert not raised.value.__suppress_context__


def test_a_block_that_ends_well_raises_each_failure_from_the_first() -> None:
    @service
    def untidy(_context: ServiceContext) -> Iterator[str]:
        yield "open"
        msg = "the end fails"
        raise ValueError(msg)

    def ask_both() -> None:
        _Asked(lambda job: untidy.call(job, str.upper)).wait()
        assert "can't start" in str(_Asked(lambda job: _broken.call(job, str.upper)).error())

    with pytest.raises(ServiceError) as raised, running_services(_broken, untidy):
        ask_both()

    assert str(raised.value) == (
        "The service _broken can't start: \"no 'cluster' in the settings\";"
        " The service untidy failed as it stopped: the end fails"
    )
    assert isinstance(raised.value.__cause__, KeyError)


def _skip() -> None:
    msg = "e.g. a tool the test needs is missing"
    raise pytest.skip.Exception(msg)  # as pytest.skip does: ty reads no parameter in it


def _skip_unittest() -> None:
    msg = "e.g. a tool the test needs is missing"
    raise unittest.SkipTest(msg)


def _fail() -> None:
    msg = "the test's own failure"
    raise pytest.fail.Exception(msg)  # as pytest.fail does


@pytest.mark.parametrize(
    ("end", "ends_with"),
    [
        (_skip, pytest.skip.Exception),
        (_skip_unittest, unittest.SkipTest),
        (_fail, pytest.fail.Exception),
    ],
)
def test_a_block_skipped_or_failed_by_pytest_ends_so_whatever_its_services(
    end: Callable[[], None], ends_with: type[BaseException]
) -> None:
    def end_once_it_failed() -> None:
        assert "can't start" in str(_Asked(lambda job: _broken.call(job, str.upper)).error())
        end()

    with pytest.raises(ends_with), running_services(_broken):
        end_once_it_failed()


def test_a_setup_that_the_stop_makes_leave_ends_the_block_without_error() -> None:
    opening = threading.Event()

    @service
    def long(context: ServiceContext) -> Iterator[str]:
        opening.set()
        deadline = time.monotonic() + _TIMEOUT
        while not context.is_stopping and time.monotonic() < deadline:  # a long setup
            time.sleep(0.01)
        msg = "left early, as the stop asks"
        raise RuntimeError(msg)
        yield "never"

    with running_services(long):
        assert opening.wait(_TIMEOUT)  # the block ends during the setup, and raises nothing


def test_a_block_stops_a_stuck_service_once(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(services_module, "_STOP_SECONDS", 0.1)
    monkeypatch.setattr(services_module, "_LAST_STOP_SECONDS", 0.1)
    stuck, release = threading.Event(), threading.Event()
    threads: list[threading.Thread] = []

    def block(_jobs: Jobs) -> None:
        threads.append(threading.current_thread())
        stuck.set()
        assert release.wait(_TIMEOUT)

    with caplog.at_level(logging.WARNING, logger="COMPOSEUI"):
        try:
            with running_services(_jobs_of):
                asked = _Asked(lambda job: _jobs_of.call(job, block))
                assert stuck.wait(_TIMEOUT)
            error = asked.error()
        finally:
            release.set()
        threads[0].join(_TIMEOUT)

    assert str(error) == "The service _jobs_of has stopped"
    assert caplog.text.count("The service _jobs_of doesn't stop") == 1


def test_a_block_waits_for_the_threads_of_the_service_s_jobs_then_ends_its_function() -> None:
    events: list[str] = []
    events_lock = threading.Lock()
    started, canceled = threading.Event(), threading.Event()
    release, ended = threading.Event(), threading.Event()

    def check(job: Job[None]) -> None:
        started.set()
        assert not job.sleep(_TIMEOUT)
        canceled.set()
        assert release.wait(_TIMEOUT)  # as a command that goes on after the cancel
        with events_lock:
            events.append("job over")

    @service
    def checks(context: ServiceContext) -> Iterator[None]:
        context.jobs.start(check)
        yield None
        with events_lock:
            events.append("function ends")
        ended.set()

    def release_late() -> None:
        assert canceled.wait(_TIMEOUT)
        # the job holds the function's end, unless the stop doesn't wait for it
        ended.wait(0.5)
        release.set()

    releasing = threading.Thread(target=release_late)
    releasing.start()
    try:
        with running_services(checks):
            assert started.wait(_TIMEOUT)
        with events_lock:
            left = list(events)
    finally:
        release.set()
        releasing.join(_TIMEOUT)

    assert left == ["job over", "function ends"]


def test_a_block_leaves_a_service_s_job_that_doesn_t_end_and_says_so(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(services_module, "_STOP_SECONDS", 0.1)
    monkeypatch.setattr(services_module, "_LAST_STOP_SECONDS", 0.1)
    join = services_module._join  # noqa: SLF001 (the stop's wait)

    def join_once_waiting(runs: Sequence[services_module._Run[Any]], seconds: float) -> None:
        # the stop's limit counts from the service's wait for its jobs, however late it comes
        deadline = time.monotonic() + _TIMEOUT
        while not runs[0].waits_for_jobs and time.monotonic() < deadline:
            time.sleep(0.01)
        join(runs, seconds)

    monkeypatch.setattr(services_module, "_join", join_once_waiting)
    started, release, ended = threading.Event(), threading.Event(), threading.Event()
    threads: list[threading.Thread] = []

    def check(job: Job[None]) -> None:
        threads.append(threading.current_thread())
        started.set()
        assert not job.sleep(_TIMEOUT)
        assert release.wait(_TIMEOUT)  # as a command that ignores the stop

    @service
    def checks(context: ServiceContext) -> Iterator[None]:
        context.jobs.start(check)
        yield None
        ended.set()

    with caplog.at_level(logging.WARNING, logger="COMPOSEUI"):
        try:
            with running_services(checks):
                assert started.wait(_TIMEOUT)
            is_ended = ended.is_set()
        finally:
            release.set()
        assert ended.wait(_TIMEOUT)  # once the job is over
        threads[0].join(_TIMEOUT)
        for thread in threading.enumerate():
            if thread.name == "composeui-service-checks":
                thread.join(_TIMEOUT)

    assert not is_ended  # its value stays open for the job
    text = "The jobs of the service checks still run after the stop: the app goes on without them"
    assert caplog.text.count(text) == 1
    assert "doesn't stop" not in caplog.text


def test_a_setup_that_fails_tries_again_at_once_and_the_block_waits_for_its_job(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(services_module, "_FIRST_RETRY", 0.01)
    events: list[str] = []
    events_lock = threading.Lock()
    tries: list[int] = []
    retried, release, block_over = threading.Event(), threading.Event(), threading.Event()

    def check(_job: Job[None]) -> None:
        assert release.wait(_TIMEOUT)  # as a command that goes on after the cancel
        with events_lock:
            events.append("job over")

    @service
    def checks(context: ServiceContext) -> Iterator[None]:
        tries.append(len(tries))
        if len(tries) == 1:
            context.jobs.start(check)
        else:  # the job of the first try still runs
            retried.set()
        msg = "no route to the machine"
        raise OSError(msg)
        yield None

    def release_late() -> None:
        assert retried.wait(_TIMEOUT)
        # the job holds the block's end, unless the block doesn't wait for it
        block_over.wait(0.5)
        release.set()

    releasing = threading.Thread(target=release_late)
    releasing.start()
    try:
        with pytest.raises(ServiceError, match="can't start"), running_services(checks):
            assert retried.wait(_TIMEOUT)
        with events_lock:
            events.append("block over")
        block_over.set()
    finally:
        release.set()
        releasing.join(_TIMEOUT)

    assert events == ["job over", "block over"]


def test_the_job_of_a_setup_that_failed_doesn_t_hold_the_end_of_the_next_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(services_module, "_FIRST_RETRY", 0.01)
    events: list[str] = []
    events_lock = threading.Lock()
    tries: list[int] = []
    ready, release, ended = threading.Event(), threading.Event(), threading.Event()

    def check(_job: Job[None]) -> None:
        assert release.wait(_TIMEOUT)  # as a read on a connection that the setup lost
        with events_lock:
            events.append("job over")

    @service
    def checks(context: ServiceContext) -> Iterator[None]:
        tries.append(len(tries))
        if len(tries) == 1:
            context.jobs.start(check)
            msg = "the connection is lost"
            raise OSError(msg)
        ready.set()
        yield None
        with events_lock:
            events.append("function ends")
        ended.set()

    def release_late() -> None:
        # the job holds the function's end, if the service waits for it there
        ended.wait(_TIMEOUT)
        release.set()

    releasing = threading.Thread(target=release_late)
    releasing.start()
    try:
        with running_services(checks):
            assert ready.wait(_TIMEOUT)
        with events_lock:
            events.append("block over")
    finally:
        release.set()
        releasing.join(_TIMEOUT)

    assert events == ["function ends", "job over", "block over"]


def test_the_stop_cancels_a_job_that_a_callback_of_the_drop_starts() -> None:
    started = threading.Event()
    seen: list[str] = []

    def first(job: Job[None]) -> None:
        started.set()
        assert not job.sleep(_TIMEOUT)

    def late(job: Job[None]) -> None:
        is_canceled = not job.sleep(_TIMEOUT)
        # dropped: its writes to a database are refused
        seen.append(f"canceled: {is_canceled}, dropped: {job.is_dropped}")

    @service
    def checks(context: ServiceContext) -> Iterator[None]:
        def start_again(running: bool) -> None:
            if not running:  # each time: none emits after the function's end
                seen.append("started")
                context.jobs.start(late)

        context.jobs.running_changed.connect(start_again)
        context.jobs.start(first)
        yield None

    with running_services(checks):
        assert started.wait(_TIMEOUT)

    assert seen == ["started", "canceled: True, dropped: True"]


def test_the_stop_ends_the_service_s_jobs_then_its_function_and_wakes_who_waits() -> None:
    events: list[str] = []
    started = threading.Event()

    def work(job: Job[None]) -> None:
        started.set()
        assert not job.sleep(_TIMEOUT)

    @service
    def runs(context: ServiceContext) -> Iterator[Jobs]:
        try:
            yield context.jobs
        finally:
            events.append(f"closed, running jobs: {context.jobs.is_running}")
            events.append(f"stopping: {context.is_stopping}")

    with _running(runs) as running:
        asked = _Asked(
            lambda job: runs.relay(job, lambda jobs: jobs.start(work)), _session_of(running)
        )
        assert started.wait(_TIMEOUT)
        running.stop()
        error = asked.error()
        late = _Asked(lambda job: runs.call(job, lambda _jobs: None), _session_of(running)).error()

    assert events == ["closed, running jobs: False", "stopping: True"]
    assert str(error) == str(late) == "The service runs has stopped"


def test_a_service_starts_again_after_a_stop_and_only_then() -> None:
    values = iter(["first", "second"])

    @service
    def numbered(_context: ServiceContext) -> Iterator[str]:
        yield next(values)

    answers: list[object] = []
    for _ in range(2):  # as a server that starts again does
        with running_services(numbered):
            # a job of no app wouldn't know which block to ask
            with (
                pytest.raises(RuntimeError, match="Another block of running_services runs"),
                running_services(numbered),
            ):
                pass
            answers += _Asked(lambda job: numbered.call(job, str.upper)).wait().results

    assert answers == ["FIRST", "SECOND"]


def test_each_app_runs_its_own_service_which_the_other_apps_don_t_touch() -> None:
    @service
    def numbered(_context: ServiceContext) -> Iterator[object]:
        yield object()  # its run's own

    def ask(job: Job[object]) -> object:
        return numbered.call(job, lambda value: value)

    unstarted = Application(
        build_main_view=MainView, services=[numbered]
    )  # as a test without its block
    waiting = _Asked(ask, unstarted.main_view)
    try:
        assert "the service numbered" in _timeout_note(waiting.main_view.jobs)
        with Application(build_main_view=MainView, services=[numbered]) as first:
            with Application(build_main_view=MainView, services=[numbered]) as second:
                answers = [_Asked(ask, app.main_view).wait().results for app in (first, second)]
            after_second = _Asked(ask, first.main_view).wait().results
        # the other apps' blocks didn't serve it
        assert "the service numbered" in _timeout_note(waiting.main_view.jobs)
    finally:
        waiting.job.cancel()
        waiting.main_view.jobs.wait(_TIMEOUT)

    assert answers[0] != answers[1]
    assert after_second == answers[0]  # the end of the second app's block left the first's running


def test_an_app_that_runs_again_refuses_a_second_start_and_starts_new_runs() -> None:
    opened = iter(range(2))

    @service
    def numbered(_context: ServiceContext) -> Iterator[int]:
        yield next(opened)

    app = Application(build_main_view=MainView, services=[numbered])
    answers: list[object] = []
    for _ in range(2):  # as a web server that starts again does
        with app:
            with pytest.raises(RuntimeError, match="already run"), app:
                pass
            answers += (
                _Asked(lambda job: numbered.call(job, lambda n: n), app.main_view).wait().results
            )

    assert answers == [0, 1]


def test_an_app_in_a_with_block_runs_its_services_and_a_call_made_as_it_is_built_waits() -> None:
    asking, answered, release = threading.Event(), threading.Event(), threading.Event()
    results: list[bool] = []
    started: list[Job[bool]] = []

    def ask(job: Job[bool]) -> bool:
        asking.set()
        is_running = _jobs_of.call(job, lambda jobs: jobs.is_running)
        answered.set()
        assert release.wait(_TIMEOUT)  # the job goes on, waiting for something else
        return is_running

    def build() -> MainView:
        main_view = MainView()
        started.append(main_view.jobs.start(ask))
        started[0].finished.connect(results.append)
        return main_view

    app = Application(build_main_view=build, services=[_jobs_of])
    try:
        assert asking.wait(_TIMEOUT)
        # neither refused nor answered, it waits; a test without the block is told why
        note = _timeout_note(app.main_view.jobs)
        assert "waiting for the service _jobs_of, which no one started" in note
        with app:
            assert answered.wait(_TIMEOUT)
            with pytest.raises(TimeoutError) as raised:
                app.main_view.jobs.wait(0.05)
            assert "no one started" not in str(raised.value)  # no longer its wait
            release.set()
            app.main_view.jobs.wait(_TIMEOUT)
    finally:
        release.set()
        started[0].cancel()  # else, after a failure, it would wait for ever
    after = _Asked(lambda job: _jobs_of.call(job, lambda jobs: jobs.is_running), app.main_view)

    assert results == [False]
    assert str(after.error()) == "The service _jobs_of has stopped"


def test_the_timeout_names_a_service_until_it_starts_not_until_its_setup_ends() -> None:
    opening, release = threading.Event(), threading.Event()

    @service
    def slow(_context: ServiceContext) -> Iterator[str]:
        opening.set()
        assert release.wait(_TIMEOUT)
        yield "ready"

    app = Application(build_main_view=MainView, services=[slow])
    asked = _Asked(lambda job: slow.call(job, str.upper), app.main_view)
    try:
        assert "waiting for the service slow" in _timeout_note(asked.main_view.jobs)
        with app:
            assert opening.wait(_TIMEOUT)
            # started, its setup held: no longer "no one started"
            note = _timeout_note(asked.main_view.jobs, names_a_service=False)
            assert "no one started" not in note
            release.set()
            asked.wait()
    finally:
        release.set()
        asked.job.cancel()  # else, after a failure, it would wait for ever

    assert asked.results == ["READY"]


def test_a_service_that_no_one_runs_for_the_job_says_what_to_do() -> None:
    @service
    def forgotten(_context: ServiceContext) -> Iterator[str]:
        yield "unused"

    app = Application(build_main_view=MainView)
    of_the_app = _Asked(lambda job: forgotten.call(job, str.upper), app.main_view).error()
    of_no_app = _Asked(lambda job: forgotten.call(job, str.upper)).error()

    assert isinstance(of_the_app, ServiceError)
    assert "isn't one of this app's: pass it to `run(services=[...])`" in str(of_the_app)
    assert isinstance(of_no_app, ServiceError)
    assert "In a test, run the job in `with running_services(...)`" in str(of_no_app)


def test_a_job_of_an_app_without_the_service_asks_a_test_s_block() -> None:
    # e.g. a test that gives an app built without it a service of its own
    app = Application(build_main_view=MainView)
    with running_services(_jobs_of):
        asked = _Asked(lambda job: _jobs_of.call(job, lambda jobs: jobs.is_running), app.main_view)

        assert asked.wait().results == [False]


def test_an_app_s_job_asks_its_app_s_service_before_a_test_s_block() -> None:
    @service
    def numbered(_context: ServiceContext) -> Iterator[object]:
        yield object()  # its run's own

    def ask(job: Job[object]) -> object:
        return numbered.call(job, lambda value: value)

    with (
        running_services(numbered),
        Application(build_main_view=MainView, services=[numbered]) as app,
    ):
        of_the_app = _Asked(ask, app.main_view).wait().results
        of_the_block = _Asked(ask).wait().results
        again = _Asked(ask, app.main_view).wait().results

    assert of_the_app != of_the_block
    assert again == of_the_app


def test_the_timeout_names_each_service_that_no_one_started_once() -> None:
    @service
    def other(_context: ServiceContext) -> Iterator[None]:
        yield

    app = Application(build_main_view=MainView, services=[_jobs_of, other])  # never started
    jobs = app.main_view.jobs
    asked = [
        jobs.start(lambda job: _jobs_of.call(job, lambda _jobs: None)),
        jobs.start(lambda job: _jobs_of.call(job, lambda _jobs: None)),
        jobs.start(lambda job: other.call(job, lambda _value: None)),
    ]
    try:
        note = _timeout_note(jobs)
        deadline = time.monotonic() + _TIMEOUT / 3
        while "other" not in note and time.monotonic() < deadline:  # until all three wait
            note = _timeout_note(jobs)
    finally:
        for job in asked:
            job.cancel()
        jobs.wait(_TIMEOUT)

    assert "waiting for the service _jobs_of, the service other, which no one started" in note
    assert "start them with" in note


def test_services_that_can_t_all_start_leave_none_running(monkeypatch: pytest.MonkeyPatch) -> None:
    @service
    def last(_context: ServiceContext) -> Iterator[None]:
        yield

    start = threading.Thread.start

    def start_but_the_last(thread: threading.Thread) -> None:
        if thread.name == "composeui-service-last":
            msg = "can't start new thread"
            raise RuntimeError(msg)
        start(thread)

    app = Application(build_main_view=MainView, services=[_jobs_of, last])
    with monkeypatch.context() as patch:
        patch.setattr(threading.Thread, "start", start_but_the_last)
        with pytest.raises(RuntimeError, match="can't start new thread"), app:
            pass
    refused = _Asked(lambda job: _jobs_of.call(job, lambda jobs: jobs.is_running), app.main_view)

    assert str(refused.error()) == "The service _jobs_of has stopped"


def test_a_stuck_service_is_left_behind_and_the_others_end(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(services_module, "_STOP_SECONDS", 0.1)
    monkeypatch.setattr(services_module, "_LAST_STOP_SECONDS", 0.1)
    stuck, release = threading.Event(), threading.Event()
    closed: list[str] = []
    jobs_started: list[Job[None, None]] = []
    threads: list[threading.Thread] = []

    @service
    def other(_context: ServiceContext) -> Iterator[None]:
        yield
        closed.append("other")

    def block(jobs: Jobs) -> None:
        jobs_started.append(jobs.start(_sleep))
        threads.append(threading.current_thread())
        stuck.set()
        assert release.wait(_TIMEOUT)

    with caplog.at_level(logging.WARNING, logger="COMPOSEUI"), _running(_jobs_of, other) as running:
        asked = _Asked(lambda job: _jobs_of.call(job, block), _session_of(running))
        try:
            assert stuck.wait(_TIMEOUT)
            running.stop()
            error = asked.error()
            assert jobs_started[0].is_canceled
            # the next run shares nothing with the thread left behind
            with running_services(_jobs_of):
                fresh = _Asked(lambda job: _jobs_of.call(job, lambda jobs: jobs.is_running)).wait()
        finally:
            release.set()
        threads[0].join(_TIMEOUT)

    assert str(error) == "The service _jobs_of has stopped"
    assert closed == ["other"]
    assert fresh.results == [False]
    assert "The service _jobs_of doesn't stop" in caplog.text


def test_errors_as_a_service_ends_are_logged_and_its_own_ends_the_block(
    caplog: pytest.LogCaptureFixture,
) -> None:
    @service
    def untidy(context: ServiceContext) -> Iterator[str]:
        task = context.jobs.task(_sleep)
        task.start()

        def fail() -> None:
            msg = "the callback fails"
            raise ValueError(msg)

        task.changed.connect(fail)
        yield "open"
        msg = "the end fails"
        raise ValueError(msg)

    with (
        caplog.at_level(logging.ERROR, logger="COMPOSEUI"),
        pytest.raises(ServiceError) as raised,
        running_services(untidy),
    ):
        _Asked(lambda job: untidy.call(job, str.upper)).wait()

    assert "the callback fails" in caplog.text  # a callback's, not the service's own
    assert "The service untidy failed as it stopped" in caplog.text  # all that a backend says
    assert str(raised.value) == "The service untidy failed as it stopped: the end fails"
    assert isinstance(raised.value.__cause__, ValueError)


def test_a_service_stopped_before_its_setup_ends_never_answers_and_still_closes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(services_module, "_STOP_SECONDS", 0.1)
    monkeypatch.setattr(services_module, "_LAST_STOP_SECONDS", 0.1)
    opening, release, closed = threading.Event(), threading.Event(), threading.Event()

    @service
    def slow(_context: ServiceContext) -> Iterator[str]:
        opening.set()
        assert release.wait(_TIMEOUT)
        yield "too late"
        closed.set()

    with _running(slow) as running:
        try:
            assert opening.wait(_TIMEOUT)
            asked = _Asked(lambda job: slow.call(job, str.upper), _session_of(running))
            running.stop()
            error = asked.error()
        finally:
            release.set()
        assert closed.wait(_TIMEOUT)

    assert str(error) == "The service slow has stopped"


def test_the_stop_doesn_t_wait_for_the_next_try_of_a_setup(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(services_module, "_FIRST_RETRY", _TIMEOUT)

    @service
    def station(_context: ServiceContext) -> Iterator[str]:
        msg = "no route to the station"
        raise OSError(msg)
        yield "never"

    refused: list[BaseException] = []
    with (
        caplog.at_level(logging.WARNING, logger="COMPOSEUI"),
        pytest.raises(ServiceError, match="can't start"),
        running_services(station),
    ):
        refused.append(_Asked(lambda job: station.call(job, str.upper)).error())  # waits to retry

    assert "can't start" in str(refused[0])
    assert "doesn't stop" not in caplog.text  # its thread ended in time


def test_an_app_stopped_before_it_runs_refuses_the_calls_that_wait_until_it_starts() -> None:
    running = RunningServices([_jobs_of])
    waiting = _Asked(
        lambda job: _jobs_of.call(job, lambda jobs: jobs.is_running), _session_of(running)
    )
    assert "the service _jobs_of" in _timeout_note(waiting.main_view.jobs)

    running.stop()  # as a backend does after a start that failed
    refused = waiting.error()
    running.start()  # as a server started again: new runs
    try:
        answered = _Asked(
            lambda job: _jobs_of.call(job, lambda jobs: jobs.is_running), _session_of(running)
        ).wait()
    finally:
        running.stop()

    assert str(refused) == "The service _jobs_of has stopped"
    assert answered.results == [False]


def test_an_error_that_comes_once_the_session_stopped_waiting_is_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    started, release = threading.Event(), threading.Event()

    def fail(_jobs: Jobs) -> None:
        started.set()
        assert release.wait(_TIMEOUT)
        msg = "the run can't stop"
        raise ValueError(msg)

    with caplog.at_level(logging.ERROR, logger="COMPOSEUI"), running_services(_jobs_of):
        asked = _Asked(lambda job: _jobs_of.call(job, fail))
        try:
            assert started.wait(_TIMEOUT)
            asked.job.cancel()
            assert isinstance(asked.error(), JobCanceledError)
        finally:
            release.set()
        _Asked(lambda job: _jobs_of.call(job, lambda _jobs: None)).wait()  # after it

    assert "the run can't stop" in caplog.text
