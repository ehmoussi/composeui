"""Tests for the services of an app: work that no session owns, which every session uses."""

from __future__ import annotations

import contextlib
import logging
import threading
from typing import TYPE_CHECKING, Any, Callable

import pytest

from composeui.core import jobs as jobs_module
from composeui.core import services as services_module
from composeui.core.jobs import Job, JobCanceledError
from composeui.core.services import RunningServices, ServiceContext, ServiceError, service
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
    from collections.abc import Generator, Iterator

    from composeui.core.jobs import Jobs
    from composeui.core.model import Model
    from composeui.core.services import Service

#: seconds a test waits at most for a thread
_TIMEOUT = 30.0


@contextlib.contextmanager
def _running(*services: Service[Any]) -> Generator[RunningServices]:
    running = RunningServices(services)
    running.start()
    try:
        yield running
    finally:
        running.stop()


class _Asked:
    """A session's job that asks a service, and what it got."""

    def __init__(self, ask: Callable[[Job[Any, Any]], object]) -> None:
        self.main_view = MainView()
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

    with _running(_jobs_of):
        asked = [
            _Asked(lambda job: _jobs_of.relay(job, lambda jobs: jobs.start(count, "alice"))),
            _Asked(lambda job: _jobs_of.relay(job, lambda jobs: jobs.start(count, "bob"))),
        ]
        for each in asked:
            each.wait()

    assert [each.results for each in asked] == [["alice done"], ["bob done"]]
    assert [each.progress for each in asked] == [[1, 2], [1, 2]]


def test_a_relay_that_starts_nothing_gives_none() -> None:
    with _running(_jobs_of):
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

    with _running(_jobs_of):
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

    with _running(counter):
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

    with _running(_jobs_of):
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

    with _running(_jobs_of):
        try:
            error = _Asked(lambda job: _jobs_of.relay(job, start)).error()
        finally:
            release.set()

    assert isinstance(error, ServiceError)
    assert "ended without a result" in str(error)


def test_a_relay_refuses_a_job_that_the_service_doesn_t_run() -> None:
    session = MainView()
    foreign: Job[None, None] = session.jobs.start(lambda _job: None)

    with _running(_jobs_of):
        error = _Asked(lambda job: _jobs_of.relay(job, lambda _jobs: foreign)).error()
    session.jobs.wait()

    assert isinstance(error, ValueError)
    assert "must return a job" in str(error)


def test_a_service_is_asked_in_a_job_with_its_own_job_only() -> None:
    other: Job[None, None] = MainView().jobs.start(lambda _job: None)

    with _running(_jobs_of):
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

    with _running(_jobs_of, station):
        asked = _Asked(lambda job: station.relay(job, lambda jobs: jobs.start(ask))).wait()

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
    with contextlib.closing(_runs_model()()) as model, _running(_jobs_of):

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

    with contextlib.closing(build_model()) as session, _running(runs):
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

    with caplog.at_level(logging.ERROR, logger="COMPOSEUI"), _running(poller):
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

    with _running(slow):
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

    with caplog.at_level(logging.ERROR, logger="COMPOSEUI"), _running(station):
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
        asked = _Asked(lambda job: runs.relay(job, lambda jobs: jobs.start(work)))
        assert started.wait(_TIMEOUT)
        running.stop()
        error = asked.error()
        late = _Asked(lambda job: runs.call(job, lambda _jobs: None)).error()

    assert events == ["closed, running jobs: False", "stopping: True"]
    assert str(error) == str(late) == "The service runs has stopped"


def test_a_service_starts_again_after_a_stop_and_only_then() -> None:
    values = iter(["first", "second"])

    @service
    def numbered(_context: ServiceContext) -> Iterator[str]:
        yield next(values)

    answers: list[object] = []
    for _ in range(2):  # as a server that starts again does
        with _running(numbered):
            with pytest.raises(RuntimeError, match="already running"):
                RunningServices([numbered]).start()
            answers += _Asked(lambda job: numbered.call(job, str.upper)).wait().results

    assert answers == ["FIRST", "SECOND"]


def test_a_service_not_given_to_the_app_says_so() -> None:
    @service
    def forgotten(_context: ServiceContext) -> Iterator[str]:
        yield "unused"

    error = _Asked(lambda job: forgotten.call(job, str.upper)).error()

    assert isinstance(error, ServiceError)
    assert "pass it to run(services=[...])" in str(error)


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
        asked = _Asked(lambda job: _jobs_of.call(job, block))
        try:
            assert stuck.wait(_TIMEOUT)
            running.stop()
            error = asked.error()
            assert jobs_started[0].is_canceled
            # the next run shares nothing with the thread left behind
            with _running(_jobs_of):
                fresh = _Asked(lambda job: _jobs_of.call(job, lambda jobs: jobs.is_running)).wait()
        finally:
            release.set()
        threads[0].join(_TIMEOUT)

    assert str(error) == "The service _jobs_of has stopped"
    assert closed == ["other"]
    assert fresh.results == [False]
    assert "The service _jobs_of doesn't stop" in caplog.text


def test_errors_as_a_service_ends_are_logged(caplog: pytest.LogCaptureFixture) -> None:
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

    with caplog.at_level(logging.ERROR, logger="COMPOSEUI"), _running(untidy):
        _Asked(lambda job: untidy.call(job, str.upper)).wait()

    assert "the callback fails" in caplog.text
    assert "the end fails" in caplog.text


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
            asked = _Asked(lambda job: slow.call(job, str.upper))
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

    with caplog.at_level(logging.WARNING, logger="COMPOSEUI"), _running(station):
        refused = _Asked(lambda job: station.call(job, str.upper)).error()  # it waits to retry

    assert "can't start" in str(refused)
    assert "doesn't stop" not in caplog.text  # its thread ended in time


def test_a_job_started_before_the_app_runs_waits_for_the_service() -> None:
    services = RunningServices([_jobs_of])
    services.expect()  # as a desktop app does once built
    asking, answered = threading.Event(), threading.Event()

    def ask(job: Job[bool]) -> bool:
        asking.set()
        try:
            return _jobs_of.call(job, lambda jobs: jobs.is_running)
        finally:
            answered.set()

    asked = _Asked(ask)
    assert asking.wait(_TIMEOUT)
    assert not answered.wait(0.2)  # neither refused nor answered: it waits
    services.start()
    try:
        asked.wait()
        services.expect()  # as the app that a reload builds does: the service goes on
        again = _Asked(lambda job: _jobs_of.call(job, lambda jobs: jobs.is_running)).wait()
    finally:
        services.stop()

    services.expect()
    unanswered = _Asked(lambda job: _jobs_of.call(job, lambda jobs: jobs.is_running))
    services.stop()  # the app failed to start

    assert asked.results == again.results == [False]
    assert str(unanswered.error()) == "The service _jobs_of has stopped"


def test_an_error_that_comes_once_the_session_stopped_waiting_is_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    started, release = threading.Event(), threading.Event()

    def fail(_jobs: Jobs) -> None:
        started.set()
        assert release.wait(_TIMEOUT)
        msg = "the run can't stop"
        raise ValueError(msg)

    with caplog.at_level(logging.ERROR, logger="COMPOSEUI"), _running(_jobs_of):
        asked = _Asked(lambda job: _jobs_of.call(job, fail))
        try:
            assert started.wait(_TIMEOUT)
            asked.job.cancel()
            assert isinstance(asked.error(), JobCanceledError)
        finally:
            release.set()
        _Asked(lambda job: _jobs_of.call(job, lambda _jobs: None)).wait()  # after it

    assert "the run can't stop" in caplog.text
