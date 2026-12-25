"""The rules of the jobs on every backend: what the backend's main thread runs for them."""

from __future__ import annotations

import contextlib
import functools
import threading
import time
from typing import TYPE_CHECKING

import pytest

from composeui.core import jobs
from composeui.core.sqlitemodel import (
    DatabaseModel,
    SqliteDatabase,
    SqliteTable,
    per_session,
    shared,
    table,
)
from composeui.core.view import CheckBoxView, InputView, MainView, child, define_view

if TYPE_CHECKING:
    from composeui.core.jobs import Job
    from tests.contracts.support import Driver


class _Runs(SqliteTable):
    create = "CREATE TABLE run(name TEXT NOT NULL);"

    def add(self, name: str) -> None:
        with self.connection() as db:
            db.execute("INSERT INTO run VALUES (?)", (name,))

    def names(self) -> list[str]:
        return self.fetch_column("SELECT name FROM run ORDER BY rowid")


@define_view
class _RunsView(MainView):
    names: InputView = child(InputView)  # saved in the study
    shows_all: CheckBoxView = child(CheckBoxView, text="All")


@pytest.mark.asyncio
async def test_the_app_shows_another_thread_s_write_to_a_shared_database_and_stays_saved(
    driver: Driver,
) -> None:
    class Data(SqliteDatabase):  # its own: the process keeps one per class
        runs = table(_Runs)

    class Model(DatabaseModel):
        data = shared(Data)

    def write() -> None:
        with contextlib.closing(Model()) as other:
            other.data.runs.add("solver")

    main_view = _RunsView()
    with contextlib.closing(Model()) as model:
        main_view.jobs.set_model(model)

        def show() -> None:
            main_view.names.text = ", ".join(model.data.runs.names())

        model.data.runs.changed.connect(show)
        async with driver.open(main_view):
            async with driver.by_code():
                main_view._mark_saved()  # noqa: SLF001 (as the app's start does)
                writer = threading.Thread(target=write)
                writer.start()
                writer.join()
            await driver.wait_until(lambda: main_view.names.text == "solver")

            assert not main_view.has_unsaved_changes()  # the write wasn't the user's


@pytest.mark.asyncio
async def test_a_repeating_task_runs_again_and_keeps_its_result_until_the_next_run(
    driver: Driver,
) -> None:
    main_view = MainView()
    runs: list[int] = []
    second_run, release, third_run = threading.Event(), threading.Event(), threading.Event()

    def work(job: Job[int], start: int) -> int:
        runs.append(start)  # one run at a time: in the order they ran
        if len(runs) == 2:
            second_run.set()
            assert release.wait(10)
        elif len(runs) == 3:
            # held until the cancel: its result would replace the one the test reads
            third_run.set()
            assert not job.sleep(10)
        return start + len(runs)

    task = main_view.jobs.task(work, every=0.05)
    try:
        async with driver.open(main_view):
            async with driver.by_code():
                task.start(10)
            # the timer posts the next run to the backend's main thread, which starts it
            await driver.wait_until(second_run.is_set)

            assert task.is_running
            assert task.result == 11  # the run before's, until this one's outcome

            async with driver.by_code():
                release.set()
            await driver.wait_until(third_run.is_set)

            assert task.result == 12  # the second run's, while the third one runs

            async with driver.by_code():
                task.cancel()
            await driver.wait_until(lambda: not task.is_running)

            assert not task.is_repeating
            assert runs == [10, 10, 10]  # again with its arguments, and none after the cancel
    finally:
        release.set()


@pytest.mark.asyncio
async def test_a_job_that_holds_a_lock_never_waits_for_a_callback_that_wants_it(
    driver: Driver,
) -> None:
    class Data(SqliteDatabase):
        runs = table(_Runs)

    class Model(DatabaseModel):
        data = per_session(Data)

    main_view = _RunsView()
    lock = threading.Lock()  # the app's own, e.g. of a file that both write
    holds_lock, clicked = threading.Event(), threading.Event()
    called: list[object] = []

    with contextlib.closing(Model()) as model:

        def work(job: Job[str, int]) -> str:
            with lock:
                holds_lock.set()
                assert clicked.wait(10)  # the click's callback runs, and wants the lock
                model.data.runs.add("solver")
                job.report_progress(1)
                job.call_on_main_thread(lambda: called.append("handed over"))
            return "finished"

        def click() -> None:
            clicked.set()
            # a job that waits for this callback keeps the lock
            has_lock = lock.acquire(timeout=10)
            called.append("clicked" if has_lock else "the job kept the lock")
            if has_lock:
                lock.release()

        main_view.shows_all.toggled.connect(lambda _checked: click())
        model.data.runs.changed.connect(lambda: called.append("changed"))
        async with driver.open(main_view):
            async with driver.by_code():
                job = main_view.jobs.start(work)
                job.progress.connect(called.append)
                job.finished.connect(called.append)
            assert holds_lock.wait(10)
            await driver.toggle(main_view.shows_all)
            await driver.wait_until(lambda: called[-1:] == ["finished"])

    # in the order the job gave them, once the click is over
    assert called == ["clicked", "changed", 1, "handed over", "finished"]


@pytest.mark.asyncio
async def test_a_job_that_reports_too_fast_waits_for_its_callbacks_and_loses_none(
    driver: Driver, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(jobs, "_WAITING_LIMIT", 2)
    monkeypatch.setattr(jobs, "_WAITING_LOW", 1)
    monkeypatch.setattr(jobs, "_ROOM_WAIT", 60)  # the job goes on once it has room
    main_view = _RunsView()
    handed_over: list[int] = []
    called: list[int] = []
    waiting: list[int] = []
    is_connected, all_handed_over = threading.Event(), threading.Event()

    def work(job: Job[None, int]) -> None:
        assert is_connected.wait(30)
        for value in range(100):
            handed_over.append(value)
            job.report_progress(value)
        all_handed_over.set()

    def show(value: int) -> None:
        if value == 0:
            deadline = time.monotonic() + 30
            while len(handed_over) < 3:  # the job reached the limit
                assert time.monotonic() < deadline
                time.sleep(0.001)
            # time for a job that doesn't wait to hand over all the others
            all_handed_over.wait(0.5)
        waiting.append(len(handed_over) - len(called))
        called.append(value)

    async with driver.open(main_view):
        async with driver.by_code():
            job = main_view.jobs.start(work)
            job.progress.connect(show)
            is_connected.set()
        await driver.wait_until(lambda: not main_view.jobs.is_running)

    assert called == list(range(100))
    assert max(waiting) <= 5  # not the 100 of a job that doesn't wait


@pytest.mark.asyncio
async def test_a_job_that_the_main_thread_waits_for_goes_on_and_waits_a_moment_now_and_then(
    driver: Driver, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(jobs, "_WAITING_LIMIT", 20)
    monkeypatch.setattr(jobs, "_WAITING_LOW", 10)
    monkeypatch.setattr(jobs, "_ROOM_WAIT", 0.3)
    monkeypatch.setattr(jobs, "_STUCK_SECONDS", 0.5)
    main_view = _RunsView()
    called: list[object] = []
    durations: list[float] = []
    clicked, all_handed_over = threading.Event(), threading.Event()

    def work(job: Job[None, int]) -> None:
        assert clicked.wait(10)
        start = time.monotonic()
        for value in range(200):
            job.report_progress(value)
        durations.append(time.monotonic() - start)
        all_handed_over.set()

    def click() -> None:  # it waits for what the job holds
        clicked.set()
        # 0.3 s for every 20 reports or so, not for each one, which would take 54 s
        called.append("clicked" if all_handed_over.wait(30) else "the job waits")

    main_view.shows_all.toggled.connect(lambda _checked: click())
    async with driver.open(main_view):
        async with driver.by_code():
            main_view.jobs.start(work).progress.connect(called.append)
        await driver.toggle(main_view.shows_all)
        await driver.wait_until(lambda: not main_view.jobs.is_running)

    assert called == ["clicked", *range(200)]
    assert durations[0] > 1  # not at once: what waits would have no limit


@pytest.mark.asyncio
async def test_a_job_far_ahead_of_its_callbacks_sees_that_it_was_canceled(
    driver: Driver, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(jobs, "_WAITING_LIMIT", 20)
    monkeypatch.setattr(jobs, "_WAITING_LOW", 10)
    main_view = _RunsView()
    called: list[int] = []
    called_at_the_end: list[int] = []
    clicked, is_ahead, saw_cancel = threading.Event(), threading.Event(), threading.Event()

    def work(job: Job[None]) -> None:
        def slow() -> None:
            called.append(1)
            if len(called) == 20:  # the job waits for room by then
                job.cancel()
            saw_cancel.wait(0.02)

        assert clicked.wait(10)
        for _ in range(300):
            job.call_on_main_thread(slow)
        is_ahead.set()
        while not job.is_canceled:
            job.call_on_main_thread(lambda: None)
        called_at_the_end.append(len(called))
        saw_cancel.set()

    def click() -> None:  # it keeps the main thread until the job is far ahead
        clicked.set()
        assert is_ahead.wait(30)

    main_view.shows_all.toggled.connect(lambda _checked: click())
    async with driver.open(main_view):
        async with driver.by_code():
            main_view.jobs.start(work)
        await driver.toggle(main_view.shows_all)
        await driver.wait_until(lambda: not main_view.jobs.is_running)

    assert called_at_the_end[0] < 250  # not once almost all were called


@pytest.mark.asyncio
async def test_a_callback_that_hands_over_past_the_limit_does_not_wait_for_itself(
    driver: Driver, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(jobs, "_WAITING_LIMIT", 2)
    monkeypatch.setattr(jobs, "_WAITING_LOW", 1)
    monkeypatch.setattr(jobs, "_ROOM_WAIT", 60)
    main_view = _RunsView()
    called: list[int] = []
    may_end = threading.Event()

    def work(job: Job[None]) -> None:
        def hand_over_more() -> None:
            for value in range(5):
                job.call_on_main_thread(functools.partial(called.append, value))
            job.call_on_main_thread(may_end.set)

        job.call_on_main_thread(hand_over_more)
        assert may_end.wait(60)

    try:
        async with driver.open(main_view):
            async with driver.by_code():
                main_view.jobs.start(work)
            await driver.wait_until(lambda: not main_view.jobs.is_running)
    finally:
        may_end.set()

    assert called == list(range(5))
