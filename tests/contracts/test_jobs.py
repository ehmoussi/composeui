"""The rules of the jobs on every backend: what the backend's main thread runs for them."""

from __future__ import annotations

import contextlib
import threading
from typing import TYPE_CHECKING

import pytest

from composeui.core.sqlitemodel import DatabaseModel, SqliteDatabase, SqliteTable, shared, table
from composeui.core.view import InputView, MainView, child, define_view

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
