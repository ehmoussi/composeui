"""Tests for `DatabaseModel`, its `per_session` database, and the study files saving it."""

from __future__ import annotations

import contextlib
import json
import os
import sqlite3
import struct
import subprocess
import sys
import threading
import tracemalloc
import zipfile
from functools import partial
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Callable, ClassVar

import attrs
import pytest
from attrs import Factory
from hypothesis import given, settings
from hypothesis import strategies as st
from typing_extensions import override

from composeui.core import sqlitemodel
from composeui.core._files import scratch_directory
from composeui.core.application import ModelApplication
from composeui.core.jobs import Job
from composeui.core.model import InvalidStateError, RefusedError
from composeui.core.sqlitemodel import (
    DatabaseModel,
    SqliteDatabase,
    SqliteTable,
    per_session,
    table,
    unique_name,
)
from composeui.core.study import StudyOpening, StudySaving, new_study, open_study, save_study
from composeui.core.view import ButtonView, MainView, TableView, define_view

# its studies are the hello app's, a web app: the web extra
pytest.importorskip("composeui.webcore.webapplication")
from tests.hello import HelloMainView

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping
    from pathlib import Path

    from composeui.core.jobs import Job


@attrs.define
class Run:
    id: int
    radius: float


@attrs.define
class MeasuredRun:
    id: int
    radius: float
    stress: float


class Runs(SqliteTable):
    create = "CREATE TABLE run(id INTEGER PRIMARY KEY, radius REAL NOT NULL);"

    def add(self, radius: float) -> None:
        with self.connection() as db:
            db.execute("INSERT INTO run(radius) VALUES (?)", (radius,))

    def radii(self) -> list[float]:
        return [run.radius for run in self.fetch(Run, "SELECT * FROM run ORDER BY id")]


class RunsDatabase(SqliteDatabase):
    def __init__(self) -> None:
        super().__init__()
        self.runs = self.add_table(Runs)


class RunsModel(DatabaseModel):
    study = per_session(RunsDatabase)


class MeasuredRuns(SqliteTable):
    create = (
        "CREATE TABLE run(id INTEGER PRIMARY KEY, radius REAL NOT NULL,"
        " stress REAL NOT NULL DEFAULT 0);"
    )


def _add_stress(db: sqlite3.Connection) -> None:
    db.execute("ALTER TABLE run ADD COLUMN stress REAL NOT NULL DEFAULT 0")


class MeasuredRunsDatabase(SqliteDatabase):
    """`RunsDatabase`'s next version: its runs gained a stress."""

    schema_version = 2
    migrations = MappingProxyType({1: _add_stress})

    def __init__(self) -> None:
        super().__init__()
        self.runs = self.add_table(MeasuredRuns)


class MeasuredRunsModel(DatabaseModel):
    study = per_session(MeasuredRunsDatabase)


App = ModelApplication[HelloMainView, RunsModel]


@pytest.fixture
def app() -> Iterator[App]:
    app = App(build_main_view=HelloMainView, build_model=RunsModel)
    yield app
    app.model.close()


def _save(app: ModelApplication[HelloMainView, Any], path: Path) -> None:
    """Save as the File menu does, `path` being the file the user picks."""
    app.main_view.file_view.filepath = path
    app.main_view.file_menu.save.triggered.emit()


def test_a_committed_write_of_the_model_is_an_unsaved_change(app: App, tmp_path: Path) -> None:
    main_view = app.main_view
    main_view._mark_saved()  # noqa: SLF001 (as the app's start does)

    app.model.study.runs.radii()
    with contextlib.suppress(ValueError), app.model.study.runs.connection() as db:
        db.execute("INSERT INTO run(radius) VALUES (1)")
        raise ValueError  # rolled back
    assert not main_view.has_unsaved_changes()
    app.model.study.runs.add(80.0)
    assert main_view.has_unsaved_changes()
    _save(app, tmp_path / "a.hello")
    assert not main_view.has_unsaved_changes()


def test_save_as_saves_the_study_where_the_user_picks(app: App, tmp_path: Path) -> None:
    app.model.study.runs.add(80.0)
    path = tmp_path / "copy.hello"
    app.main_view.file_view.filepath = path

    app.main_view.file_menu.save_as.triggered.emit()

    other = App(build_main_view=HelloMainView, build_model=RunsModel)
    _open(other, path)
    assert other.model.study.runs.radii() == [80.0]
    other.model.close()


def _open(app: ModelApplication[HelloMainView, Any], path: Path) -> None:
    app.main_view.file_view.filepath = path
    app.main_view.file_menu.open_file.triggered.emit()


def test_a_saved_study_opens_with_its_views_and_its_rows(app: App, tmp_path: Path) -> None:
    app.main_view.form.name.text = "Bob"
    app.model.study.runs.add(80.0)
    app.model.study.runs.add(50.0)
    path = tmp_path / "study.hello"
    _save(app, path)
    other = App(build_main_view=HelloMainView, build_model=RunsModel)
    # what a view refreshing from the rows would see of the views
    names_seen: list[str] = []
    other.model.study.runs.changed.connect(
        lambda: names_seen.append(other.main_view.form.name.text)
    )

    _open(other, path)

    assert other.model.study.runs.radii() == [80.0, 50.0]
    assert other.main_view.form.name.text == "Bob"
    assert other.main_view.state_filepath == path
    assert names_seen == ["Bob"]  # told once the study's views are in place too
    # the user's file is the study, not the scratch database the model works on
    app.model.study.runs.add(20.0)
    _open(other, path)
    assert other.model.study.runs.radii() == [80.0, 50.0]
    other.model.close()


@pytest.mark.parametrize("loaded_raises", [False, True])
def test_a_study_with_rows_warns_of_the_values_that_it_leaves_out(
    app: App, tmp_path: Path, *, loaded_raises: bool
) -> None:
    app.model.study.runs.add(80.0)
    path, edited = tmp_path / "saved.hello", tmp_path / "study.hello"
    _save(app, path)
    with zipfile.ZipFile(path) as saved, zipfile.ZipFile(edited, "w") as archive:
        for member in saved.namelist():
            content = saved.read(member)
            if member.endswith(".json"):
                data = json.loads(content)
                # a colour that the app no longer offers
                data["views"]["form"]["colour"]["value"] = "Mauve"
                content = json.dumps(data).encode()
            archive.writestr(member, content)
    other = App(build_main_view=HelloMainView, build_model=RunsModel)
    if loaded_raises:

        def fail() -> None:
            raise RuntimeError

        other.main_view.loaded.connect(fail)

    with pytest.raises(RuntimeError) if loaded_raises else contextlib.nullcontext():
        open_study(other.main_view, other.model, edited)

    assert other.model.study.runs.radii() == [80.0]
    assert other.main_view.notification.message == (
        "Opened study.hello, but 1 value no longer fits this version of the app and was left"
        " out. Save under another name to keep the original file."
    )
    other.model.close()


def test_a_dropped_worker_cannot_write_into_the_study_that_replaced_its_own() -> None:
    model = RunsModel()
    main_view = MainView()
    started, release = threading.Event(), threading.Event()
    threads: list[threading.Thread] = []
    errors: list[Exception] = []

    def work(_job: Job[None, None]) -> None:
        threads.append(threading.current_thread())
        started.set()
        assert release.wait(30)
        try:
            model.study.runs.add(1.0)
        except RefusedError as error:
            errors.append(error)

    job = main_view.jobs.start(work)
    assert started.wait(30)  # running, not only started: a busy runner starts the thread late
    job.finished.connect(lambda _result: errors.append(RuntimeError("the outcome was emitted")))
    main_view.jobs.drop()
    new_study(main_view, model)

    release.set()
    threads[0].join(30)

    assert model.study.runs.radii() == []
    assert [type(error) for error in errors] == [RefusedError]
    model.close()


def test_a_replaced_run_cannot_write_into_the_study_that_replaced_its_own() -> None:
    model = RunsModel()
    main_view = MainView()
    started, release = threading.Event(), threading.Event()
    threads: list[threading.Thread] = []
    errors: list[Exception] = []

    def work(_job: Job[None, None], *, writes: bool) -> None:
        if not writes:
            return
        threads.append(threading.current_thread())
        started.set()
        assert release.wait(30)
        try:
            model.study.runs.add(1.0)
        except RefusedError as error:
            errors.append(error)

    task = main_view.jobs.task(work, debounce=0)
    task.start_latest(writes=True)
    assert started.wait(30)
    task.start_latest(writes=False)
    new_study(main_view, model)

    release.set()
    threads[0].join(30)

    assert model.study.runs.radii() == []
    assert [type(error) for error in errors] == [RefusedError]
    model.close()


@pytest.mark.parametrize("signal", ["running_changed", "changed"])
@pytest.mark.parametrize("opens", [False, True], ids=["new", "open"])
def test_a_job_that_the_end_of_another_starts_cannot_write_into_the_next_study(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, opens: bool, signal: str
) -> None:
    path = tmp_path / "study"
    saved = RunsModel()
    saved.study.runs.add(2.0)
    save_study(MainView(), saved, path)
    saved.close()
    model, main_view = RunsModel(), MainView()
    release = threading.Event()
    errors: list[Exception] = []

    def write(_job: Job[None, None]) -> None:
        assert release.wait(30)
        try:
            model.study.runs.add(1.0)
        except RefusedError as error:
            errors.append(error)

    is_running_once_loaded: list[bool] = []

    def start_next(*_args: object) -> None:
        if len(is_running_once_loaded) == 0 and not main_view.jobs.is_running:
            main_view.jobs.start(write)

    task = main_view.jobs.task(write)
    task.start()
    if signal == "changed":
        task.changed.connect(start_next)
    else:
        main_view.jobs.running_changed.connect(start_next)
    main_view.loaded.connect(lambda: is_running_once_loaded.append(main_view.jobs.is_running))

    def then_write(replace: Callable[[], None]) -> None:
        replace()
        release.set()  # the jobs write as soon as the new data is in place
        over = threading.Event()
        main_view.jobs.after_workers(over.set)
        assert over.wait(30)

    read = model._read_apart  # noqa: SLF001 (what an Open calls)

    def read_apart(data_path: Path, check: Callable[[], None]) -> Callable[[], None]:
        replace = read(data_path, check)
        assert replace is not None
        return partial(then_write, replace)

    monkeypatch.setattr(model, "_read_apart", read_apart)
    monkeypatch.setattr(model, "new", partial(then_write, model.new))
    if opens:
        open_study(main_view, model, path)
    else:
        new_study(main_view, model)

    assert is_running_once_loaded == [False]
    assert model.study.runs.radii() == ([2.0] if opens else [])
    assert [type(error) for error in errors] == [RefusedError, RefusedError]
    model.close()


@pytest.mark.parametrize("opens", [False, True], ids=["new", "open"])
def test_each_new_and_open_tells_once_that_it_stopped_the_jobs(tmp_path: Path, opens: bool) -> None:
    path = tmp_path / "study"
    model, main_view = RunsModel(), MainView()
    save_study(main_view, model, path)
    release = threading.Event()
    task = main_view.jobs.task(lambda _job: release.wait(30))
    told: list[object] = []
    main_view.jobs.running_changed.connect(told.append)
    task.changed.connect(lambda: told.append("changed"))

    for _ in range(2):
        task.start()
        told.clear()
        if opens:
            open_study(main_view, model, path)
        else:
            new_study(main_view, model)
        assert told == [False, "changed"]

    release.set()
    model.close()


def test_new_empties_the_tables_and_resets_the_views(app: App) -> None:
    app.main_view.form.name.text = "Bob"
    app.model.study.runs.add(80.0)
    changes: list[None] = []
    app.model.study.runs.changed.connect(lambda: changes.append(None))

    app.main_view.file_menu.new.triggered.emit()

    assert app.model.study.runs.radii() == []
    assert app.main_view.form.name.text == ""
    assert changes == [None]  # the views showing the runs refresh


def test_a_block_that_raises_writes_nothing(app: App) -> None:
    changes: list[None] = []
    app.model.study.runs.changed.connect(lambda: changes.append(None))

    def add_then_fail() -> None:
        with app.model.study.connection():
            app.model.study.runs.add(80.0)  # joins the outer block, so it's undone with it
            raise RuntimeError

    with pytest.raises(RuntimeError):
        add_then_fail()

    assert app.model.study.runs.radii() == []
    assert changes == []
    app.model.study.runs.add(50.0)
    assert app.model.study.runs.radii() == [50.0]
    assert changes == [None]


@pytest.mark.parametrize(
    ("size", "limit", "expected_counts"),
    [
        (2, None, [2, 4, 5]),
        (2, 3, [2, 3]),
        (2, 4, [2, 4]),
        (2, 0, []),
        (2, 10, [2, 4, 5]),
        (10, None, [5]),
    ],
)
@pytest.mark.parametrize("named", [False, True])
def test_batch_inserts_read_only_the_requested_rows_and_commit_together(
    app: App,
    size: int,
    limit: int | None,
    expected_counts: list[int],
    *,
    named: bool,
) -> None:
    consumed: list[int] = []
    changes: list[None] = []
    app.model.study.runs.changed.connect(lambda: changes.append(None))

    def rows() -> Iterator[Any]:
        for radius in range(5):
            consumed.append(radius)
            yield {"radius": radius} if named else (radius,)

    sql = (
        "INSERT INTO run(radius) VALUES (:radius)"
        if named
        else "INSERT INTO run(radius) VALUES (?)"
    )
    counts: list[int] = []
    for count in app.model.study.runs.insert_batches(sql, rows(), batch_size=size, limit=limit):
        counts.append(count)
        # Progress describes submitted rows, not an intermediate commit.
        with app.model.study.runs.reading() as db:
            assert db.execute("SELECT COUNT(*) FROM run").fetchone()[0] == 0
        assert changes == []

    expected_rows = 5 if limit is None else min(5, limit)
    assert counts == expected_counts
    assert consumed == list(range(expected_rows))
    assert app.model.study.runs.radii() == list(range(expected_rows))
    assert changes == ([None] if expected_rows else [])


@pytest.mark.parametrize(("size", "limit"), [(0, None), (-1, None), (2, -1)])
def test_invalid_batch_options_do_not_consume_rows(app: App, size: int, limit: int | None) -> None:
    rows = iter([(1,)])
    with pytest.raises(ValueError, match=r"batch_size|limit"):
        list(
            app.model.study.runs.insert_batches(
                "INSERT INTO run(radius) VALUES (?)", rows, batch_size=size, limit=limit
            )
        )
    assert next(rows) == (1,)
    assert app.model.study.runs.radii() == []


def test_empty_batch_input_writes_nothing(app: App) -> None:
    assert list(app.model.study.runs.insert_batches("INSERT INTO run(radius) VALUES (?)", [])) == []
    assert app.model.study.runs.radii() == []


@pytest.mark.parametrize("stop", ["close", "constraint", "input"])
def test_incomplete_batch_inserts_roll_back_previous_batches(app: App, stop: str) -> None:
    changes: list[None] = []
    app.model.study.runs.changed.connect(lambda: changes.append(None))

    def rows() -> Iterator[tuple[float | None]]:
        yield (1.0,)
        if stop == "input":
            msg = "input failed"
            raise RuntimeError(msg)
        yield (None,)

    with contextlib.closing(
        app.model.study.runs.insert_batches(
            "INSERT INTO run(radius) VALUES (?)",
            rows(),
            batch_size=1,
        )
    ) as batches:
        assert next(batches) == 1
        if stop == "constraint":
            with pytest.raises(RefusedError, match="NOT NULL"):
                next(batches)
        elif stop == "input":
            with pytest.raises(RuntimeError, match="input failed"):
                next(batches)

    assert app.model.study.runs.radii() == []
    assert changes == []
    app.model.study.runs.add(2.0)
    assert app.model.study.runs.radii() == [2.0]
    assert changes == [None]


@pytest.mark.parametrize("rollback", [False, True])
@pytest.mark.parametrize("supply_db", [False, True])
def test_batch_inserts_join_the_callers_transaction(
    app: App,
    *,
    rollback: bool,
    supply_db: bool,
) -> None:
    changes: list[None] = []
    app.model.study.runs.changed.connect(lambda: changes.append(None))

    def insert() -> None:
        with app.model.study.runs.connection() as connection:
            app.model.study.runs.add(10.0)
            assert list(
                app.model.study.runs.insert_batches(
                    "INSERT INTO run(radius) VALUES (?)",
                    [(20.0,), (30.0,)],
                    db=connection if supply_db else None,
                    batch_size=1,
                )
            ) == [1, 2]
            with app.model.study.runs.reading() as db:
                assert db.execute("SELECT COUNT(*) FROM run").fetchone()[0] == 0
            if rollback:
                msg = "outer transaction failed"
                raise RuntimeError(msg)

    if rollback:
        with pytest.raises(RuntimeError, match="outer transaction failed"):
            insert()
    else:
        insert()
    assert app.model.study.runs.radii() == ([] if rollback else [10.0, 20.0, 30.0])
    assert changes == ([] if rollback else [None])


@pytest.mark.parametrize("stop", ["finish", "close", "constraint"])
def test_batch_inserts_leave_a_supplied_connection_under_caller_control(
    app: App, stop: str
) -> None:
    with contextlib.closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE run(radius REAL NOT NULL)")
        rows = [(1.0,), (None if stop == "constraint" else 2.0,)]
        with contextlib.closing(
            app.model.study.runs.insert_batches(
                "INSERT INTO run(radius) VALUES (?)",
                rows,
                db=db,
                batch_size=1,
            )
        ) as batches:
            assert next(batches) == 1
            if stop == "finish":
                assert list(batches) == [2]
            elif stop == "constraint":
                with pytest.raises(sqlite3.IntegrityError, match="NOT NULL"):
                    next(batches)

        assert db.in_transaction
        assert db.execute("SELECT radius FROM run").fetchall() == (
            [(1.0,), (2.0,)] if stop == "finish" else [(1.0,)]
        )
        db.rollback()
        assert db.execute("SELECT radius FROM run").fetchall() == []
    assert app.model.study.runs.radii() == []


class Parts(SqliteTable):
    create = """
        CREATE TABLE part(id INTEGER PRIMARY KEY, name TEXT NOT NULL);
        CREATE TABLE use(part_id INTEGER NOT NULL REFERENCES part(id));
        CREATE TABLE removed(name TEXT NOT NULL);
        CREATE TRIGGER part_removed AFTER DELETE ON part
        BEGIN INSERT INTO removed(name) VALUES (old.name); END;
    """


class PartsDatabase(SqliteDatabase):
    def __init__(self) -> None:
        super().__init__()
        self.parts = self.add_table(Parts)


class PartsModel(DatabaseModel):
    study = per_session(PartsDatabase)


def _started(model: PartsModel, tmp_path: Path) -> None:
    """Leave `model` on the database it's built with."""


def _new(model: PartsModel, _tmp_path: Path) -> None:
    model.new()


def _opened(model: PartsModel, tmp_path: Path) -> None:
    path = tmp_path / "data.sqlite"
    model.save_data(path)
    model.open_data(path)


def _opened_with_other_pages(model: PartsModel, tmp_path: Path) -> None:
    """Open a study's database as another tool may write it: its pages of 8 KiB."""
    path = tmp_path / "data.sqlite"
    model.save_data(path)
    other = sqlite3.connect(path)
    try:
        other.execute("PRAGMA page_size = 8192")
        other.execute("VACUUM")  # rewritten in pages of the new size
    finally:
        other.close()
    model.open_data(path)


@pytest.mark.parametrize("start", [_started, _new, _opened, _opened_with_other_pages])
def test_every_database_keeps_the_models_settings(
    start: Callable[[PartsModel, Path], None], tmp_path: Path
) -> None:
    model = PartsModel()
    start(model, tmp_path)

    with pytest.raises(RefusedError), model.study.parts.connection() as db:
        db.execute("INSERT INTO use(part_id) VALUES (1)")  # foreign keys are enforced
    with model.study.parts.connection() as db:
        db.execute("INSERT INTO part(id, name) VALUES (1, 'bolt')")
        db.execute("INSERT OR REPLACE INTO part(id, name) VALUES (1, 'screw')")
        # the replaced row went through the delete trigger (recursive triggers are on)
        assert [row["name"] for row in db.execute("SELECT name FROM removed")] == ["bolt"]
        # trusted again once an opened database's schema is checked: the app's own
        (trusted,) = db.execute("PRAGMA trusted_schema").fetchone()
        assert trusted == 1
        # read apart during a write (`SqliteDatabase.reading`)
        assert tuple(db.execute("PRAGMA journal_mode").fetchone()) == ("wal",)
    model.close()


def test_closing_a_model_waits_for_no_write_running_whose_end_closes_it() -> None:
    model = PartsModel()
    writing, done = threading.Event(), threading.Event()
    connections: list[sqlite3.Connection] = []
    written: list[int] = []

    def write() -> None:  # as a job's long write, e.g. filling a table
        with model.study.parts.connection() as db:
            connections.append(db)
            writing.set()
            done.wait(30)
            # closed under this statement, the connection can crash the whole process
            written.append(db.execute("INSERT INTO part(name) VALUES ('bolt')").rowcount)

    writer = threading.Thread(target=write)
    writer.start()
    assert writing.wait(5)
    closing = threading.Thread(target=model.close)  # as closing the app does
    closing.start()
    closing.join(10)  # a close that waited for the write would wait for `done`
    is_closed = not closing.is_alive()
    done.set()
    writer.join(5)

    assert is_closed
    assert written == [1]
    with pytest.raises(sqlite3.ProgrammingError, match="closed database"):
        connections[0].execute("SELECT 1")


# a model in a program of its own, which ends as its last line does
_EXIT_PROGRAM = """\
import faulthandler
import logging
import sqlite3
import threading
from composeui.core import sqlitemodel
from composeui.core.sqlitemodel import DatabaseModel, SqliteDatabase, SqliteTable, per_session
from composeui.core.view import MainView

class Runs(SqliteTable):
    create = "CREATE TABLE run(id INTEGER PRIMARY KEY, radius REAL NOT NULL);"

class RunsDatabase(SqliteDatabase):
    def __init__(self):
        super().__init__()
        self.runs = self.add_table(Runs)

class RunsModel(DatabaseModel):
    study = per_session(RunsDatabase)

# a hang shows its threads' stacks, before the test's timeout
faulthandler.dump_traceback_later(50, exit=True)
logging.basicConfig()  # as an app's often goes: a job's failure would be written
sqlitemodel.EXIT_WAIT_SECONDS = 0.1
sqlitemodel.INTERRUPTED_WAIT_SECONDS = 0.1
model = RunsModel()
main_view = MainView()
"""


def _run_exit_program(
    tmp_path: Path, body: str, *, head: str = ""
) -> subprocess.CompletedProcess[str]:
    """Run `head`, `_EXIT_PROGRAM` then `body`, with its temporary files in `tmp_path`."""
    script = tmp_path / "program.py"
    script.write_text(head + _EXIT_PROGRAM + body, encoding="utf-8")
    files = tmp_path / "temporary"
    files.mkdir()
    return subprocess.run(  # noqa: S603 (the test's own program)
        [sys.executable, str(script)],
        env={**os.environ, "TMPDIR": str(files), "TEMP": str(files), "TMP": str(files)},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


@pytest.mark.parametrize(
    "access",
    ["model.study.runs.connection()", "model.study.reading()"],
    ids=["turn", "reader"],
)
def test_python_exits_during_a_job_s_statement_once_it_s_interrupted(
    tmp_path: Path, access: str
) -> None:
    # the statement runs until Python's exit interrupts it, then the job asks for another turn
    result = _run_exit_program(
        tmp_path,
        """\
# the exit's wait ends once the job's statement stops: a slow runner stops it after 0.1 s
sqlitemodel.INTERRUPTED_WAIT_SECONDS = 30
running = threading.Event()

def started():
    running.set()
    return 1

def count(job):
    try:
        with ACCESS as db:
            db.create_function("started", 0, started)
            db.execute(
                "WITH RECURSIVE n(i) AS (SELECT started() UNION ALL SELECT i + 1 FROM n)"
                " SELECT count(*) FROM n"
            ).fetchone()
    except sqlite3.OperationalError:
        with model.study.runs.connection():
            pass

main_view.jobs.start(count)
assert running.wait(30)
""".replace("ACCESS", access),
    )

    # closed under the statement, the connection crashed the process
    assert (result.returncode, result.stderr) == (0, "")
    # closed once the statement is over, the database's file is removed
    assert list((tmp_path / "temporary").rglob("composeui-*.sqlite*")) == []


@pytest.mark.parametrize(
    "work",
    [
        # no statement runs, which an interrupt would stop
        "with model.study.runs.connection():\n        held.set()\n        threading.Event().wait()",
        # e.g. a job opening a study: it uses its new database outside a turn
        "made = RunsModel()\n    held.set()\n    threading.Event().wait()",
    ],
    ids=["turn-held", "made-by-the-job"],
)
def test_python_exits_leaving_open_a_database_that_a_job_s_thread_may_still_use(
    tmp_path: Path, work: str
) -> None:
    result = _run_exit_program(
        tmp_path,
        f"""\
held = threading.Event()

def hold(job):
    {work}

main_view.jobs.start(hold)
assert held.wait(30)
""",
    )

    assert (result.returncode, result.stderr) == (0, "")
    # the process's end releases it, and the next start removes its file
    assert len(list((tmp_path / "temporary").rglob("composeui-*.sqlite"))) > 0


def test_python_s_exit_waits_for_a_job_s_write_that_ends_meanwhile(tmp_path: Path) -> None:
    location = tmp_path / "runs.sqlite"
    result = _run_exit_program(
        tmp_path,
        """\
import time
from pathlib import Path
from composeui.core.sqlitemodel import shared

class SharedRunsModel(DatabaseModel):
    kept = shared(RunsDatabase, location=Path(__file__).with_name("runs.sqlite"))

sqlitemodel.EXIT_WAIT_SECONDS = 30
sqlitemodel.INTERRUPTED_WAIT_SECONDS = 0  # the first wait alone keeps the write
shared_model = SharedRunsModel()
writing = threading.Event()

def write(job):
    with shared_model.kept.runs.connection() as db:
        db.execute("INSERT INTO run(radius) VALUES (1.5)")
        writing.set()
        # it commits once Python's exit started: kept only if the exit waits for it
        while not sqlitemodel._Exit.started:
            time.sleep(0.01)
        time.sleep(1)  # else the process's end, which doesn't wait, would cut it

main_view.jobs.start(write)
assert writing.wait(30)
""",
    )

    assert (result.returncode, result.stderr) == (0, "")
    with contextlib.closing(sqlite3.connect(location)) as db:
        assert db.execute("SELECT radius FROM run").fetchall() == [(1.5,)]


@pytest.mark.parametrize(
    "access",
    ["model.study.runs.connection()", "model.study.reading()"],
    ids=["turn", "reader"],
)
def test_python_s_exit_refuses_a_query_of_the_main_thread_also_while_a_job_s_thread_waits(
    tmp_path: Path, access: str
) -> None:
    # registered before the model's module, so it runs once the model's databases are closed:
    # a job's thread asking waits for the process's end, the main thread doesn't
    result = _run_exit_program(
        tmp_path,
        "",
        head="""\
import atexit
import sys
import threading
import time

def write():
    from composeui.core.model import RefusedError
    from composeui.core.sqlitemodel import _refuse_at_exit

    def ask():
        with ACCESS:
            pass

    def waits(thread):
        frame = sys._current_frames().get(thread.ident)
        while frame is not None and frame.f_code is not _refuse_at_exit.__code__:
            frame = frame.f_back
        return frame is not None

    job = threading.Thread(target=ask, daemon=True)
    job.start()
    # first, a job's thread that waits: it holds no lock that the main thread's query takes
    while not waits(job):
        time.sleep(0.01)
    try:
        with ACCESS:
            pass
    except RefusedError as error:
        print(error)

atexit.register(write)
""".replace("ACCESS", access),
    )

    assert (result.returncode, result.stdout) == (
        0,
        "The app is exiting: its database takes no more queries.\n",
    )


def test_a_closed_model_reads_nothing_more_apart_as_its_connection() -> None:
    model = PartsModel()
    model.close()
    model.close()  # e.g. by its app and by its web session: the second closes nothing more

    for connection in (model.study.parts.connection, model.study.parts.reading):
        with pytest.raises(sqlite3.ProgrammingError, match="closed database"), connection():
            pass


def test_a_saved_study_s_data_leaves_no_journal_beside_it(tmp_path: Path) -> None:
    model = PartsModel()
    path = tmp_path / "data.sqlite"
    model.save_data(path)
    model.close()

    saved = sqlite3.connect(path)
    try:
        assert saved.execute("PRAGMA journal_mode").fetchone() == ("delete",)
    finally:
        saved.close()
    assert [file.name for file in tmp_path.iterdir()] == ["data.sqlite"]


def test_a_study_of_an_older_version_is_brought_up_to_date(app: App, tmp_path: Path) -> None:
    app.model.study.runs.add(80.0)
    path = tmp_path / "study.hello"
    _save(app, path)
    newer = ModelApplication(build_main_view=HelloMainView, build_model=MeasuredRunsModel)

    _open(newer, path)

    runs = newer.model.study.runs.fetch(MeasuredRun, "SELECT * FROM run")
    assert runs == [MeasuredRun(id=1, radius=80.0, stress=0.0)]
    newer.model.close()


def _newer_study(path: Path) -> None:
    newer = ModelApplication(build_main_view=HelloMainView, build_model=MeasuredRunsModel)
    _save(newer, path)
    newer.model.close()


def _views_only(path: Path) -> None:
    HelloMainView().save_state(path)


def _archive(
    views: bytes, data: bytes, compression: int = zipfile.ZIP_STORED
) -> Callable[[Path], None]:
    def write(path: Path) -> None:
        with zipfile.ZipFile(path, "w", compression) as archive:
            archive.writestr("views.json", views)
            archive.writestr("study.sqlite", data)

    return write


def _forged(
    views: bytes,
    *,
    declared: int | None = None,
    method: int | None = None,
    flags: int = 0,
    version: int | None = None,
) -> Callable[[Path], None]:
    """Write an archive whose `views.json` lies about its size, method, flags or version.

    Its entries say so twice, in its local header and in the central directory.
    """

    def write(path: Path) -> None:
        _archive(views, b"", zipfile.ZIP_DEFLATED)(path)
        data = bytearray(path.read_bytes())
        local, central = data.find(b"PK\x03\x04"), data.find(b"PK\x01\x02")
        if declared is not None:
            struct.pack_into("<I", data, local + 22, declared)
            struct.pack_into("<I", data, central + 24, declared)
        if method is not None:
            struct.pack_into("<H", data, local + 8, method)
            struct.pack_into("<H", data, central + 10, method)
        if version is not None:  # needed to extract it, in tenths: 64 for 6.4
            struct.pack_into("<H", data, local + 4, version)
            struct.pack_into("<H", data, central + 6, version)
        struct.pack_into("<H", data, local + 6, flags)
        struct.pack_into("<H", data, central + 8, flags)
        path.write_bytes(data)

    return write


def _misplaced(*, size: int = 0, offset: int = 0) -> Callable[[Path], None]:
    """Write an archive whose end record says its directory is `size` or `offset` larger.

    Larger, its directory starts before the file; its offset larger, its members do.
    """

    def write(path: Path) -> None:
        _archive(b"{}", b"")(path)
        data = bytearray(path.read_bytes())
        end = data.rfind(b"PK\x05\x06")
        directory_size, directory_offset = struct.unpack_from("<II", data, end + 12)
        struct.pack_into("<II", data, end + 12, directory_size + size, directory_offset + offset)
        path.write_bytes(data)

    return write


@pytest.mark.parametrize(
    ("write", "reason"),
    [
        (_newer_study, "it was saved by a newer version of the application"),
        (_views_only, "it isn't a valid .hello file"),
        (lambda path: path.write_bytes(b"PK\x03\x04 damaged"), "it isn't a valid .hello file"),
        (_archive(b"{}", b"not a database"), "its data isn't a valid database"),
        (_archive(b"not json", b""), "it isn't a valid .hello file"),
        (_archive(b"[" * 100_000, b""), "it isn't a valid .hello file"),
        (
            _archive(json.dumps({"form": {"age": {"value": "abc"}}}).encode(), b""),
            "it doesn't match this application",
        ),
        # a method `zipfile` unpacks whole (bzip2), or can't unpack (9, Deflate64)
        (_archive(b"{}", b"", zipfile.ZIP_BZIP2), "it isn't a valid .hello file"),
        (_forged(b"{}", method=9), "it isn't a valid .hello file"),
        (_forged(b"{}", flags=0x1), "it isn't a valid .hello file"),  # encrypted
        (_forged(b"{}", version=64), "it isn't a valid .hello file"),  # newer than zipfile
        # its directory, or its members, before the file's start: reading seeks there
        (_misplaced(size=10_000), "it isn't a valid .hello file"),
        (_misplaced(offset=100_000), "it isn't a valid .hello file"),
    ],
)
def test_a_study_that_does_not_fit_changes_nothing_and_says_why(
    app: App, tmp_path: Path, write: Callable[[Path], None], reason: str
) -> None:
    app.main_view.form.name.text = "Bob"
    app.model.study.runs.add(80.0)
    path = tmp_path / "study.hello"
    write(path)

    _open(app, path)

    assert app.main_view.notification.message == f"Can't open 'study.hello': {reason}."
    assert app.model.study.runs.radii() == [80.0]
    assert app.main_view.form.name.text == "Bob"
    assert app.main_view.state_filepath is None


@pytest.mark.parametrize("flag", [0x1, 0x20, 0x40], ids=["encrypted", "patched", "strong"])
def test_a_study_whose_members_zipfile_won_t_read_is_refused(
    app: App, tmp_path: Path, flag: int
) -> None:
    """Hypothesis found "patched": `zipfile` raises `NotImplementedError` as it reads one."""
    app.main_view.form.name.text = "Ada"
    path = tmp_path / "study.hello"
    _save(app, path)
    data = bytearray(path.read_bytes())
    # each member's flags, in the archive's directory
    at = data.find(b"PK\x01\x02")
    while at != -1:
        data[at + 8] |= flag
        at = data.find(b"PK\x01\x02", at + 1)
    path.write_bytes(data)

    with pytest.raises(InvalidStateError, match="valid"):
        open_study(app.main_view, app.model, path)


def test_an_archive_with_a_member_s_name_it_can_t_decode_is_refused(
    app: App, tmp_path: Path
) -> None:
    path = tmp_path / "saved.hello"
    _save(app, path)
    data = bytearray(path.read_bytes())
    at = data.find(b"PK\x01\x02")
    data[at + 9] |= 0x08  # the bit that says the name is UTF-8
    data[at + 46] = 0x80  # the name's first byte, which no UTF-8 text starts with
    path.write_bytes(data)

    with pytest.raises(InvalidStateError, match="valid"):
        open_study(app.main_view, app.model, path)


def test_a_damaged_study_opens_or_is_refused_leaving_the_study_as_it_was(
    app: App, tmp_path: Path
) -> None:
    app.main_view.form.name.text = "Ada"
    app.model.study.runs.add(80.0)
    _save(app, tmp_path / "saved.hello")
    saved = (tmp_path / "saved.hello").read_bytes()
    path = tmp_path / "damaged.hello"
    # half the bytes changed in the archive's directory and end record, at its end
    at = st.integers(0, len(saved) - 1) | st.integers(len(saved) - 100, len(saved) - 1)

    @settings(max_examples=500)  # cheap examples, many: few bytes break the archive
    @given(
        st.lists(st.tuples(at, st.integers(0, 255)), max_size=4),
        st.integers(0, len(saved)),
        st.binary(max_size=8),
    )
    def open_damaged(changes: list[tuple[int, int]], kept: int, added: bytes) -> None:
        data = bytearray(saved)
        for index, byte in changes:
            data[index] = byte
        path.write_bytes(bytes(data[:kept]) + added)
        views, radii = app.main_view.state_data(), app.model.study.runs.radii()
        try:
            open_study(app.main_view, app.model, path)
        except InvalidStateError:
            assert (app.main_view.state_data(), app.model.study.runs.radii()) == (views, radii)

    open_damaged()


def test_an_archive_lying_about_its_size_is_refused_before_it_is_unpacked(
    app: App, tmp_path: Path
) -> None:
    """A zip bomb: 64 MiB of views in a few kilobytes, said to be 2 bytes."""
    path = tmp_path / "study.hello"
    _forged(b" " * (64 * 1024 * 1024), declared=2)(path)
    assert path.stat().st_size < 1024 * 1024

    tracemalloc.start()
    try:
        _open(app, path)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()

    assert (
        app.main_view.notification.message
        == "Can't open 'study.hello': it isn't a valid .hello file."
    )
    assert peak < 8 * 1024 * 1024


#: a query that never ends: the numbers counted up from 1, none of them kept
_ENDLESS = (
    "WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n) SELECT x FROM n WHERE x < 0"
)


def _study_with(app: App, path: Path, script: str, *, version: int = 1) -> None:
    """Save a study, its database changed by `script` as a forged file's would be."""
    _save(app, path)
    with zipfile.ZipFile(path) as archive:
        views = archive.read("views.json")
        data = path.with_suffix(".sqlite")
        data.write_bytes(archive.read("study.sqlite"))
    db = sqlite3.connect(data)
    db.executescript(f"{script}; PRAGMA user_version = {version};")
    db.close()
    _archive(views, data.read_bytes())(path)


@pytest.mark.parametrize(
    "script",
    [
        # a view that never ends, in place of the table the app queries
        f"DROP TABLE run; CREATE VIEW run(id, radius) AS {_ENDLESS}",
        f"CREATE VIEW forever AS {_ENDLESS}",  # an object the app doesn't have
        "CREATE TRIGGER rewrite AFTER INSERT ON run BEGIN UPDATE run SET radius = 0; END",
        "CREATE INDEX by_radius ON run(radius)",
        "ALTER TABLE run ADD COLUMN extra TEXT",
    ],
)
def test_a_database_not_made_as_a_new_one_is_refused(app: App, tmp_path: Path, script: str) -> None:
    app.model.study.runs.add(80.0)
    path = tmp_path / "study.hello"
    _study_with(app, path, script)

    _open(app, path)

    message = "Can't open 'study.hello': its data doesn't match this application."
    assert app.main_view.notification.message == message
    assert app.model.study.runs.radii() == [80.0]


def _read_forever(db: sqlite3.Connection) -> None:
    db.execute("SELECT count(*) FROM forever")


class _SlowMigrationDatabase(RunsDatabase):
    """A database whose migration queries a view of the file, which may never end."""

    schema_version = 2
    migrations = MappingProxyType({1: _read_forever})
    open_time_limit = 0.2


class _SlowMigrationModel(DatabaseModel):
    study = per_session(_SlowMigrationDatabase)


def test_opening_a_database_is_cut_after_its_time_limit(app: App, tmp_path: Path) -> None:
    path = tmp_path / "study.hello"
    _study_with(app, path, f"CREATE VIEW forever AS {_ENDLESS}")
    slow = ModelApplication(build_main_view=HelloMainView, build_model=_SlowMigrationModel)
    opening = threading.Thread(target=_open, args=(slow, path), daemon=True)

    opening.start()
    opening.join(10)

    assert not opening.is_alive()
    message = "Can't open 'study.hello': its data isn't a valid database."
    assert slow.main_view.notification.message == message
    slow.model.close()


def test_a_job_s_writes_are_told_on_the_main_thread(app: App) -> None:
    threads: list[threading.Thread] = []
    app.model.study.runs.changed.connect(lambda: threads.append(threading.current_thread()))

    def write(_job: Job[None], model: RunsModel) -> None:
        model.study.runs.add(80.0)
        model.study.runs.add(50.0)

    app.main_view.jobs.start(write, app.model)
    app.main_view.jobs.wait()

    assert app.model.study.runs.radii() == [80.0, 50.0]
    assert threads == [threading.current_thread()] * 2


def test_opening_a_study_drops_the_jobs_before_it_replaces_the_rows(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "study.hello"
    _save(app, path)
    jobs = app.main_view.jobs
    # a job writing to the model, as long as it isn't canceled
    jobs.start(lambda job: job.sleep(60))
    running_as_replaced: list[bool] = []
    open_data = RunsModel.open_data

    def replace_rows(model: RunsModel, data_path: Path) -> None:
        running_as_replaced.append(jobs.is_running)
        open_data(model, data_path)

    monkeypatch.setattr(RunsModel, "open_data", replace_rows)

    _open(app, path)

    assert running_as_replaced == [False]


def test_the_migration_of_a_study_s_database_runs_on_the_main_thread(
    app: App, tmp_path: Path
) -> None:
    """The migration is the app's code, which may read its views."""
    app.model.study.runs.add(80.0)
    path = tmp_path / "study.hello"
    _save(app, path)
    threads: list[threading.Thread] = []

    def migrate(db: sqlite3.Connection) -> None:
        threads.append(threading.current_thread())
        _add_stress(db)

    class Database(MeasuredRunsDatabase):
        migrations = MappingProxyType({1: migrate})

    class NewerModel(DatabaseModel):
        study = per_session(Database)

    newer = NewerModel()
    opening = StudyOpening(HelloMainView(), newer, path)
    reading = threading.Thread(target=opening.read)
    reading.start()
    reading.join()
    assert threads == []
    opening.finish(path.name)
    opening.release()

    assert threads == [threading.current_thread()]
    assert newer.study.runs.fetch_column("SELECT radius FROM run") == [80.0]
    newer.close()


def test_a_study_s_database_read_then_canceled_changes_nothing_and_leaves_no_file(
    app: App, tmp_path: Path
) -> None:
    app.model.study.runs.add(80.0)
    path = tmp_path / "study.hello"
    _save(app, path)
    app.model.study.runs.add(50.0)
    files = set(scratch_directory().iterdir())

    opening = StudyOpening(app.main_view, app.model, path)
    reading = threading.Thread(target=opening.read)
    reading.start()
    reading.join()
    assert len(set(scratch_directory().iterdir()) - files) > 1  # the database read, already
    opening.release()  # as an Open canceled does
    del opening

    assert set(scratch_directory().iterdir()) == files
    assert app.model.study.runs.radii() == [80.0, 50.0]


class _CanceledError(Exception):
    pass


@pytest.mark.parametrize("saves", [False, True], ids=["open", "save"])
def test_a_large_database_stops_being_copied_or_checked_once_canceled(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, saves: bool
) -> None:
    """At each step: a copy of 200 MiB takes seconds, which the user would wait for."""
    monkeypatch.setattr(sqlitemodel, "_PAGES_AT_ONCE", 1)
    with app.model.study.connection(changing=app.model.study.runs) as db:
        db.executemany("INSERT INTO run (radius) VALUES (?)", [(float(n),) for n in range(6000)])
    path = tmp_path / "study.hello"
    _save(app, path)
    saved, files = path.read_bytes(), set(scratch_directory().iterdir())
    app.model.study.runs.add(50.0)
    radii = app.model.study.runs.radii()
    steps = 0
    in_integrity_check: list[int] = []
    check_database = sqlitemodel._Engine._check  # noqa: SLF001 (to count its steps)

    def check_counted(engine: sqlitemodel._Engine, db: sqlite3.Connection) -> None:
        before = steps
        check_database(engine, db)
        in_integrity_check.append(steps - before)

    monkeypatch.setattr(sqlitemodel._Engine, "_check", check_counted)  # noqa: SLF001 (as above)

    def check() -> None:
        nonlocal steps
        steps += 1
        if 0 < stop <= steps:
            raise _CanceledError

    def run() -> int:
        nonlocal steps
        steps = 0
        if saves:
            StudySaving(app.main_view, app.model, tmp_path / "other", pins=True).write(check)
            return steps
        opening = StudyOpening(app.main_view, app.model, path)
        try:
            opening.read(check)
        finally:
            opening.release()
        return steps

    stop = -1
    count = run()
    assert count > 20
    assert saves or in_integrity_check[0] > 0
    for stop in range(1, count + 1):  # noqa: B007 (which `check` reads)
        with pytest.raises(_CanceledError):
            run()

    assert path.read_bytes() == saved
    assert set(scratch_directory().iterdir()) == files
    assert app.model.study.runs.radii() == radii


@pytest.mark.parametrize("name", ["data_writer", "data_reader"])
def test_a_database_model_refuses_a_writer_or_a_reader_of_the_app_s(name: str) -> None:
    """Save would leave out what it writes, and Open would refuse the file."""
    with pytest.raises(TypeError, match="override save_data and open_data"):
        type("Extended", (RunsModel,), {name: lambda *_args: None})


def test_a_failed_save_leaves_the_previous_study_whole(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app.model.study.runs.add(80.0)
    path = tmp_path / "study.hello"
    _save(app, path)
    saved = path.read_bytes()
    app.model.study.runs.add(50.0)

    def full_disk(*_: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr("composeui.core.sqlitemodel._PinnedDatabase.write", full_disk)

    _save(app, path)

    message = app.main_view.notification.message
    assert message == "Can't save to study.hello: [Errno 28] No space left on device."
    assert path.read_bytes() == saved
    assert [file.name for file in tmp_path.iterdir()] == ["study.hello"]


def test_what_is_written_during_a_save_is_not_in_the_file_and_counts_as_unsaved(
    app: App, tmp_path: Path
) -> None:
    app.model.study.runs.add(80.0)
    path = tmp_path / "study.hello"
    saving = StudySaving(app.main_view, app.model, path, pins=True)
    app.model.study.runs.add(50.0)  # as by a job, while the file is written
    saving.write()
    saving.finish()

    assert app.main_view.has_unsaved_changes()
    assert app.model.study.runs.radii() == [80.0, 50.0]
    other = App(build_main_view=HelloMainView, build_model=RunsModel)
    _open(other, path)
    assert other.model.study.runs.radii() == [80.0]
    other.model.close()


class _NotedRunsModel(RunsModel):
    """A model that saves more than its database."""

    @override
    def save_data(self, path: Path) -> None:
        self.study.runs.add(1.0)
        super().save_data(path)


def test_save_calls_the_save_data_that_an_app_extends(tmp_path: Path) -> None:
    app = App(build_main_view=HelloMainView, build_model=_NotedRunsModel)
    path = tmp_path / "study.hello"
    _save(app, path)

    other = App(build_main_view=HelloMainView, build_model=RunsModel)
    _open(other, path)
    assert other.model.study.runs.radii() == [1.0]
    other.model.close()
    app.model.close()


class Tags(SqliteTable):
    create = """
        CREATE TABLE tag(
            name TEXT NOT NULL UNIQUE CONSTRAINT named CHECK (name != '')
        );
    """
    refusals: ClassVar[Mapping[str, str]] = {"named": "a tag needs a name"}

    def add(self, name: str) -> None:
        with self.connection() as db:
            db.execute("INSERT INTO tag(name) VALUES (?)", (name,))

    def rename(self, old_name: str, new_name: str) -> None:
        with self.connection() as db:
            db.execute("UPDATE tag SET name = ? WHERE name = ?", (new_name, old_name))

    def add_unique(self, base: str) -> str:
        with self.connection() as db:
            name = unique_name(db, "tag", "name", base)
            db.execute("INSERT INTO tag(name) VALUES (?)", (name,))
        return name

    def names(self) -> list[str]:
        return self.fetch_column("SELECT name FROM tag ORDER BY name")


class TagsDatabase(SqliteDatabase):
    tags = table(Tags)


class TagsModel(DatabaseModel):
    study = per_session(TagsDatabase)


@define_view
class TagsMainView(MainView):
    app_title = "Tags"
    extension = ".tags"

    add: ButtonView = Factory(ButtonView)
    table: TableView = Factory(TableView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.status_bar.timeout = 0
        self.table.editable_columns = [0]
        self.add.clicked.connect(self._add)
        self.table.cell_edited.connect(self._rename)

    def _add(self, model: TagsModel) -> None:
        with self.table.refusing(self.tr("Can't add the tag: {error}")):
            model.study.tags.add("")

    def _rename(self, row: int, column: int, text: str, model: TagsModel) -> None:
        with self.table.refusing(self.tr("Can't rename the tag: {error}")):
            model.study.tags.rename(self.table.rows[row][column], text)

    def show_tags(self, model: TagsModel) -> None:
        self.table.rows = [[name] for name in model.study.tags.names()]


TagsApp = ModelApplication[TagsMainView, TagsModel]


@pytest.fixture
def tags_app() -> Iterator[TagsApp]:
    app = TagsApp(build_main_view=TagsMainView, build_model=TagsModel)
    app.model.study.tags.add("red")
    app.model.study.tags.add("blue")
    app.main_view.table.rows = [["blue"], ["red"]]
    yield app
    app.model.close()


def test_a_refusal_says_why_in_the_apps_language(
    tags_app: TagsApp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    catalog = {
        "Can't rename the tag: {error}": "Impossible de renommer l'étiquette : {error}",
        "a tag needs a name": "une étiquette doit avoir un nom",
    }
    (tmp_path / "fr.json").write_text(json.dumps(catalog), encoding="utf-8")
    monkeypatch.setattr(TagsMainView, "translations_dir", tmp_path)
    main_view = tags_app.main_view
    main_view.set_language("fr")

    main_view.table.emit_cell_edited(1, 0, "")

    assert main_view.notification.message == (
        "Impossible de renommer l'étiquette : une étiquette doit avoir un nom"
    )
    assert tags_app.model.study.tags.names() == ["blue", "red"]
    # the refusal's text follows the language too
    main_view.set_language("en")
    assert main_view.notification.message == "Can't rename the tag: a tag needs a name"


def test_a_refusal_no_key_names_shows_sqlites_message(tags_app: TagsApp) -> None:
    main_view = tags_app.main_view

    main_view.table.emit_cell_edited(1, 0, "blue")

    assert main_view.notification.message == (
        "Can't rename the tag: UNIQUE constraint failed: tag.name"
    )


def test_a_refusal_outside_an_edit_only_says_why(tags_app: TagsApp) -> None:
    main_view = tags_app.main_view

    main_view.add.clicked.emit()

    assert main_view.notification.message == "Can't add the tag: a tag needs a name"
    assert tags_app.model.study.tags.names() == ["blue", "red"]


def test_a_table_s_changed_signal_gives_a_view_s_method_the_model() -> None:
    def setup_model(main_view: TagsMainView, model: TagsModel) -> None:
        model.study.tags.add("red")
        # no lambda to hand it the model, nor a first call of its own
        model.study.tags.changed.connect(main_view.show_tags, now=True)

    app = TagsApp(build_main_view=TagsMainView, build_model=TagsModel, setup_model=setup_model)
    assert app.main_view.table.rows == [["red"]]
    app.model.study.tags.add("blue")
    assert app.main_view.table.rows == [["blue"], ["red"]]
    app.model.close()


def test_a_unique_name_numbers_the_base_past_the_names_taken_whatever_their_case() -> None:
    model = TagsModel()
    model.study.tags.add("Tag")
    model.study.tags.add("tag 2")

    assert [model.study.tags.add_unique("Tag") for _ in range(2)] == ["Tag 3", "Tag 4"]
    assert model.study.tags.add_unique("Label") == "Label"
    model.close()


class Notes(SqliteTable):
    create = "CREATE TABLE note(text TEXT NOT NULL);"


class NotedTagsDatabase(TagsDatabase):
    """Its tables declared by its class and its base's."""

    notes = table(Notes)


class NotedTagsModel(DatabaseModel):
    study = per_session(NotedTagsDatabase)


def test_each_model_builds_the_tables_its_classes_declare() -> None:
    model, other = NotedTagsModel(), NotedTagsModel()
    model.study.tags.add("red")

    assert (type(model.study.tags), type(model.study.notes)) == (Tags, Notes)
    assert other.study.tags.names() == []
    # a new study creates them again
    model.new()
    assert model.study.tags.names() == []
    assert model.study.notes.fetch_column("SELECT count(*) FROM note") == [0]
    model.close()
    other.close()


class _ThirdVersionDatabase(MeasuredRunsDatabase):
    """A version whose migration from the second one is missing: e.g. forgotten."""

    schema_version = 3


class _ThirdVersionModel(DatabaseModel):
    study = per_session(_ThirdVersionDatabase)


@pytest.mark.parametrize(
    ("script", "version", "reason"),
    [
        # an index whose entries aren't its rows': e.g. a file cut short, then patched
        (
            "CREATE INDEX by_radius ON run(radius); PRAGMA writable_schema = ON;"
            " UPDATE sqlite_master SET sql = 'CREATE INDEX by_radius ON run(id)'"
            " WHERE name = 'by_radius'",
            1,
            "its data is damaged",
        ),
        ("SELECT 1", 0, "its data doesn't match this application"),  # no study's version
    ],
)
def test_a_database_damaged_or_of_no_version_is_refused(
    app: App, tmp_path: Path, script: str, version: int, reason: str
) -> None:
    app.model.study.runs.add(80.0)
    path = tmp_path / "study.hello"
    _study_with(app, path, script, version=version)

    _open(app, path)

    assert app.main_view.notification.message == f"Can't open 'study.hello': {reason}."
    assert app.model.study.runs.radii() == [80.0]


def test_a_study_a_migration_can_t_bring_up_to_date_is_refused(app: App, tmp_path: Path) -> None:
    path = tmp_path / "study.hello"
    _save(app, path)  # of the first version
    third = ModelApplication(build_main_view=HelloMainView, build_model=_ThirdVersionModel)

    _open(third, path)

    reason = "its data (version 1) can't be brought up to date"
    assert third.main_view.notification.message == f"Can't open 'study.hello': {reason}."
    third.model.close()


def test_a_block_raising_inside_another_undoes_both(app: App) -> None:
    def add_then_fail_inside() -> None:
        with app.model.study.connection():
            app.model.study.runs.add(80.0)
            with app.model.study.connection():
                app.model.study.runs.add(50.0)
                raise RuntimeError

    with pytest.raises(RuntimeError):
        add_then_fail_inside()

    assert app.model.study.runs.radii() == []


def test_a_model_closed_while_a_query_reads_closes_once_it_s_over() -> None:
    model = PartsModel()
    with model.study.parts.reading() as db:
        model.close()
        (count,) = db.execute("SELECT count(*) FROM part").fetchone()  # still readable

    assert count == 0
    with (
        pytest.raises(sqlite3.ProgrammingError, match="closed database"),
        model.study.parts.reading(),
    ):
        pass


def test_a_reader_that_fails_to_open_leaves_the_model_reading(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model = PartsModel()
    connect = sqlite3.connect

    def fail_once(*_args: Any, **_kwargs: Any) -> sqlite3.Connection:
        monkeypatch.setattr("composeui.core.sqlitemodel.sqlite3.connect", connect)
        msg = "unable to open database file"  # e.g. its file gone meanwhile
        raise sqlite3.OperationalError(msg)

    monkeypatch.setattr("composeui.core.sqlitemodel.sqlite3.connect", fail_once)
    with pytest.raises(sqlite3.OperationalError), model.study.parts.reading():
        pass
    with model.study.parts.reading() as db:
        (count,) = db.execute("SELECT count(*) FROM part").fetchone()

    assert count == 0
    model.close()


class _DefaultJournalDatabase(RunsDatabase):
    """A database keeping SQLite's default journal: no `journal_mode` among its pragmas."""

    pragmas = MappingProxyType({"foreign_keys": "ON"})


class _DefaultJournalModel(DatabaseModel):
    study = per_session(_DefaultJournalDatabase)


def test_a_model_without_a_journal_setting_keeps_sqlite_s_default(tmp_path: Path) -> None:
    model = _DefaultJournalModel()
    model.save_data(tmp_path / "data.sqlite")
    model.open_data(tmp_path / "data.sqlite")

    with model.study.runs.connection() as db:
        (journal,) = db.execute("PRAGMA journal_mode").fetchone()

    assert journal == "delete"
    model.close()


class _BadPragmaDatabase(RunsDatabase):
    pragmas = MappingProxyType({"journal_mode": "WAL; DROP TABLE run"})


class _BadPragmaModel(DatabaseModel):
    study = per_session(_BadPragmaDatabase)


def test_a_model_s_pragma_that_isn_t_a_setting_is_refused() -> None:
    with pytest.raises(ValueError, match="Not a pragma setting"):
        _BadPragmaModel()


def test_a_study_larger_than_its_limit_is_refused_before_it_is_unpacked(
    app: App, tmp_path: Path
) -> None:
    path = tmp_path / "study.hello"
    _save(app, path)

    with pytest.raises(InvalidStateError, match="its data takes more than"):
        open_study(app.main_view, app.model, path, max_size=10)  # e.g. the web's limit


class _OldStudyModel(DatabaseModel):
    """A model opening the studies saved before its database had a field's name."""

    study = per_session(RunsDatabase, data_name="data.sqlite")


@pytest.mark.parametrize(
    ("model_type", "member"), [(RunsModel, "study.sqlite"), (_OldStudyModel, "data.sqlite")]
)
def test_a_study_names_its_database_after_the_field_unless_told_otherwise(
    model_type: type[DatabaseModel], member: str, tmp_path: Path
) -> None:
    app = ModelApplication(build_main_view=HelloMainView, build_model=model_type)
    path = tmp_path / "study.hello"
    try:
        _save(app, path)
    finally:
        app.model.close()

    with zipfile.ZipFile(path) as archive:
        assert sorted(archive.namelist()) == [member, "views.json"]


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"runs": table(Runs)}, r"declares tables \(runs\): declare them in a SqliteDatabase"),
        (
            {"study": per_session(RunsDatabase), "other": per_session(TagsDatabase)},
            r"several per_session databases \(study, other\): a study holds one",
        ),
    ],
)
def test_a_model_declaring_tables_or_several_study_databases_is_refused(
    fields: dict[str, object], message: str
) -> None:
    with pytest.raises(TypeError, match=message):
        type("Refused", (DatabaseModel,), fields)
