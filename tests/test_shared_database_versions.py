"""Tests for a `shared` database kept in a file that several versions of an app open."""

from __future__ import annotations

import contextlib
import errno
import os
import sqlite3
import subprocess
import sys
import textwrap
import threading
from contextlib import closing
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Callable, ClassVar, Optional

import pytest

from composeui.core.model import DatabaseVersionError, InvalidStateError
from composeui.core.reactivity import reactive, start_reactions
from composeui.core.sqlitemodel import DatabaseModel, SqliteDatabase, SqliteTable, shared, table
from composeui.core.view import InputView, LogType, MainView, child, define_view

if TYPE_CHECKING:
    from collections.abc import Mapping

#: seconds a test waits at most for a thread or a process
_TIMEOUT = 30.0
_CREATE = "CREATE TABLE customer(name TEXT NOT NULL);"
_CREATE_ADA = "CREATE TABLE customer(name TEXT NOT NULL); INSERT INTO customer VALUES ('Ada');"
_CREATE_WITH_EMAIL = "CREATE TABLE customer(name TEXT NOT NULL, email TEXT, phone TEXT);"


class _Customers(SqliteTable):
    create = _CREATE

    def add(self, name: str) -> None:
        with self.connection() as db:
            db.execute("INSERT INTO customer(name) VALUES (?)", (name,))

    def names(self) -> list[str]:
        return self.fetch_column("SELECT name FROM customer ORDER BY rowid")


class _Crm(SqliteDatabase):
    customers = table(_Customers)


class _CrmModel(DatabaseModel):
    crm: _Crm


class _Suppliers(SqliteTable):
    create = "CREATE TABLE supplier(name TEXT NOT NULL);"


class _SuppliedCrm(_Crm):
    suppliers = table(_Suppliers)


class _SuppliedModel(DatabaseModel):
    crm: _SuppliedCrm


@define_view
class _TotalsMainView(MainView):
    """What two tables' callbacks set, and what the method that reads both made of them."""

    first: InputView = child(InputView)
    second: InputView = child(InputView)
    total: InputView = child(InputView)
    shown: ClassVar[list[str]] = []

    @reactive
    def add_up(self) -> None:
        self.total.text = f"{self.first.text} {self.second.text}"
        self.shown.append(self.total.text)


def _old_app(path: Path, *, read_only: bool = False) -> type[_CrmModel]:
    """Get the model of the app's version 1: a class of its own, as another process's is."""

    class Crm(_Crm):
        pass

    class CrmModel(_CrmModel):
        crm = shared(Crm, location=path, read_only=read_only)

    return CrmModel


def _new_app(
    path: Path,
    migrate: Callable[[sqlite3.Connection], None],
    *,
    create: str = _CREATE_WITH_EMAIL,
    settings: Mapping[str, str] = MappingProxyType({}),
) -> type[_CrmModel]:
    """Get the model of the app's version 2, which `migrate` brings the file to."""

    class Customers(_Customers):
        pass

    Customers.create = create

    class Crm(_Crm):
        schema_version = 2
        migrations = MappingProxyType({1: migrate})
        pragmas = MappingProxyType({**SqliteDatabase.pragmas, **settings})
        customers = table(Customers)

    class CrmModel(_CrmModel):
        crm = shared(Crm, location=path)

    return CrmModel


def _add_columns(db: sqlite3.Connection) -> None:
    db.execute("ALTER TABLE customer ADD COLUMN email TEXT")
    db.execute("ALTER TABLE customer ADD COLUMN phone TEXT")


def _upgrade(path: Path, sql: str = "ALTER TABLE customer ADD COLUMN email TEXT;") -> None:
    """Upgrade the file as another process does, with a connection of its own."""
    with closing(sqlite3.connect(path)) as db:
        db.executescript(f"BEGIN; {sql} PRAGMA user_version = 2; COMMIT;")


def _make(path: Path, sql: str = _CREATE_ADA) -> None:
    """Make a file at version 1."""
    with closing(sqlite3.connect(path)) as db:
        db.executescript(f"PRAGMA journal_mode = WAL; {sql} PRAGMA user_version = 1;")


def _content(path: Path) -> tuple[int, list[tuple[Any, ...]], list[str]]:
    """Get the file's version, the customers, and their columns."""
    with closing(sqlite3.connect(path)) as db:
        (version,) = db.execute("PRAGMA user_version").fetchone()
        rows = db.execute("SELECT * FROM customer ORDER BY rowid").fetchall()
        return version, rows, [column[1] for column in db.execute("PRAGMA table_info(customer)")]


def _write_and_commit(customers: _Customers) -> None:
    with customers.connection() as db:
        db.execute("INSERT INTO customer(name) VALUES ('Eve')")
        db.commit()


def test_an_older_app_reads_and_writes_nothing_once_another_process_upgraded_the_file(
    tmp_path: Path,
) -> None:
    path = tmp_path / "crm.sqlite"
    with closing(_old_app(path)()) as model:
        model.crm.customers.add("Ada")
        _upgrade(path)

        with pytest.raises(DatabaseVersionError, match="Restart the app"):
            model.crm.customers.names()
        with pytest.raises(DatabaseVersionError):
            model.crm.customers.add("Bob")
        with pytest.raises(DatabaseVersionError):
            _write_and_commit(model.crm.customers)  # refused before its own commit

    assert _content(path) == (2, [("Ada", None)], ["name", "email"])


def test_an_older_file_put_back_under_a_running_app_is_refused(tmp_path: Path) -> None:
    """E.g. a backup: its tables aren't those that the app opened."""
    path = tmp_path / "crm.sqlite"
    with closing(_old_app(path)()) as model:
        with closing(sqlite3.connect(path)) as db:
            db.execute("PRAGMA user_version = 0")

        with pytest.raises(DatabaseVersionError):
            model.crm.customers.names()


def test_a_read_only_database_is_refused_too_once_another_process_upgraded_the_file(
    tmp_path: Path,
) -> None:
    path = tmp_path / "crm.sqlite"
    _make(path)
    with closing(_old_app(path, read_only=True)()) as model:
        assert model.crm.customers.names() == ["Ada"]
        _upgrade(path)

        with pytest.raises(DatabaseVersionError):
            model.crm.customers.names()


@pytest.mark.parametrize("reads_first", [False, True])
def test_an_upgrade_between_the_start_of_a_block_and_its_write_rolls_the_write_back(
    tmp_path: Path, *, reads_first: bool
) -> None:
    """After a read in the same transaction, SQLite itself refuses the write, as locked."""
    path = tmp_path / "crm.sqlite"
    _make(path)
    changes: list[None] = []
    with closing(_old_app(path)()) as model:
        customers = model.crm.customers
        customers.changed.connect(lambda: changes.append(None))

        def write() -> None:
            with customers.connection() as db:
                if reads_first:
                    db.execute("BEGIN")
                    assert len(db.execute("SELECT * FROM customer").fetchall()) == 1
                _upgrade(path)
                db.execute("INSERT INTO customer(name) VALUES ('Bob')")

        with pytest.raises(DatabaseVersionError):
            write()

    assert _content(path) == (2, [("Ada", None)], ["name", "email"])
    assert changes == []


def _read_across_an_upgrade(path: Path, upgrade: str, *, waits: bool = False) -> list[str]:
    """Read the customers in a block that another process upgrades the file during.

    With `waits`, in a block of `connection`, which takes its turn, rather than of `reading`.
    """
    with closing(_old_app(path)()) as model:
        customers = model.crm.customers
        with customers.connection() if waits else customers.reading() as db:
            _upgrade(path, upgrade)
            return [name for (name,) in db.execute("SELECT name FROM customer")]


@pytest.mark.parametrize("waits", [True, False])
def test_an_upgrade_between_two_queries_of_a_read_refuses_the_rows_read(
    tmp_path: Path, *, waits: bool
) -> None:
    """E.g. a column in another unit: the older app's query still runs."""
    path = tmp_path / "crm.sqlite"
    _make(path)

    with pytest.raises(DatabaseVersionError):
        _read_across_an_upgrade(path, "UPDATE customer SET name = 'Ada Lovelace';", waits=waits)


def test_a_query_that_fails_on_the_upgraded_tables_is_refused_with_its_error_as_the_cause(
    tmp_path: Path,
) -> None:
    path = tmp_path / "crm.sqlite"
    _make(path)

    with pytest.raises(DatabaseVersionError) as caught:
        _read_across_an_upgrade(path, "ALTER TABLE customer RENAME COLUMN name TO full_name;")

    assert "no such column: name" in str(caught.value.__cause__)


def test_a_block_that_fails_in_an_up_to_date_file_keeps_its_own_error(tmp_path: Path) -> None:
    path = tmp_path / "crm.sqlite"
    _make(path)

    def write_then_fail(customers: _Customers) -> None:
        with customers.connection() as db:
            db.execute("INSERT INTO customer VALUES ('Bob')")
            db.execute("SELECT missing FROM customer")

    with closing(_old_app(path)()) as model:
        with pytest.raises(sqlite3.OperationalError, match="no such column: missing"):
            write_then_fail(model.crm.customers)
        assert model.crm.customers.names() == ["Ada"]


def test_a_write_that_its_block_committed_before_an_upgrade_is_not_refused(tmp_path: Path) -> None:
    """A refusal says that nothing was written."""
    path = tmp_path / "crm.sqlite"
    _make(path)
    changes: list[None] = []
    with closing(_old_app(path)()) as model:
        customers = model.crm.customers
        customers.changed.connect(lambda: changes.append(None))
        with customers.connection() as db:
            db.execute("INSERT INTO customer(name) VALUES ('Bob')")
            db.commit()
            _upgrade(path)

    assert _content(path)[1] == [("Ada", None), ("Bob", None)]
    assert changes == [None]


def test_a_file_upgraded_while_no_session_held_it_is_refused_as_an_upgraded_one(
    tmp_path: Path,
) -> None:
    """E.g. a web server between two users: it has to restart, as with a session open."""
    path = tmp_path / "crm.sqlite"
    model_type = _old_app(path)
    model_type().close()
    _upgrade(path)

    with pytest.raises(DatabaseVersionError):
        model_type()


_KILLED = textwrap.dedent(
    """
    import os
    import sys
    from pathlib import Path

    from tests.test_shared_database_versions import _new_app


    def migrate(db):
        db.execute("ALTER TABLE customer ADD COLUMN email TEXT")
        os._exit(3)


    _new_app(Path(sys.argv[1]), migrate)()
    """
)


def test_an_app_killed_during_a_migration_leaves_a_file_that_the_next_one_upgrades(
    tmp_path: Path,
) -> None:
    path = tmp_path / "crm.sqlite"
    _make(path)

    done = subprocess.run(  # noqa: S603 (a command the code builds, no user input)
        [sys.executable, "-c", _KILLED, str(path)],
        cwd=Path(__file__).parents[1],
        capture_output=True,
        text=True,
        timeout=_TIMEOUT,
        check=False,
    )

    assert done.returncode == 3, done.stderr
    assert _content(path) == (1, [("Ada",)], ["name"])
    _new_app(path, _add_columns)().close()
    assert _content(path) == (2, [("Ada", None, None)], ["name", "email", "phone"])


def _with_script(db: sqlite3.Connection) -> None:
    db.executescript("ALTER TABLE customer ADD COLUMN email TEXT;")


def _with_its_own_transaction(db: sqlite3.Connection) -> None:
    db.executescript("BEGIN; ALTER TABLE customer ADD COLUMN email TEXT; COMMIT;")


def _with_commits(db: sqlite3.Connection) -> None:
    db.execute("ALTER TABLE customer ADD COLUMN email TEXT")
    db.commit()
    with db:
        db.execute("UPDATE customer SET email = 'ada@example.org'")


@pytest.mark.parametrize("start", [_with_script, _with_its_own_transaction, _with_commits])
def test_a_migration_that_commits_is_still_undone_whole_when_it_fails_later(
    tmp_path: Path, start: Callable[[sqlite3.Connection], None]
) -> None:
    path = tmp_path / "crm.sqlite"
    _make(path)
    fails = True

    def migrate(db: sqlite3.Connection) -> None:
        start(db)
        if fails:
            msg = "no room"
            raise OSError(msg)
        db.execute("ALTER TABLE customer ADD COLUMN phone TEXT")

    model_type = _new_app(path, migrate)
    with pytest.raises(OSError, match="no room"):
        model_type()
    assert _content(path) == (1, [("Ada",)], ["name"])

    fails = False
    model_type().close()
    assert _content(path)[::2] == (2, ["name", "email", "phone"])


def _take_back(db: sqlite3.Connection) -> None:
    db.execute("DELETE FROM customer")
    db.rollback()
    _add_columns(db)


def _end_the_transaction(db: sqlite3.Connection) -> None:
    db.execute("CREATE UNIQUE INDEX unique_name ON customer(name)")
    try:
        db.execute("INSERT OR ROLLBACK INTO customer VALUES ('Ada')")
    except sqlite3.IntegrityError:
        return


def _go_on_without_the_transaction(db: sqlite3.Connection) -> None:
    _end_the_transaction(db)
    _add_columns(db)


@pytest.mark.parametrize(
    ("migrate", "error", "message"),
    [
        (_take_back, sqlite3.DatabaseError, "not authorized"),
        (_end_the_transaction, RuntimeError, "version 1 ended the upgrade's transaction"),
        (_go_on_without_the_transaction, sqlite3.DatabaseError, "not authorized"),
    ],
)
def test_a_migration_that_rolls_back_fails_the_upgrade(
    tmp_path: Path,
    migrate: Callable[[sqlite3.Connection], None],
    error: type[Exception],
    message: str,
) -> None:
    path = tmp_path / "crm.sqlite"
    _make(path)

    with pytest.raises(error, match=message):
        _new_app(path, migrate)()

    assert _content(path) == (1, [("Ada",)], ["name"])


def test_a_migration_whose_tables_are_not_a_new_file_s_is_undone(tmp_path: Path) -> None:
    path = tmp_path / "crm.sqlite"
    _make(path)

    def forget_phone(db: sqlite3.Connection) -> None:
        db.execute("ALTER TABLE customer ADD COLUMN email TEXT")

    with pytest.raises(InvalidStateError, match="doesn't match this application"):
        _new_app(path, forget_phone)()

    assert _content(path) == (1, [("Ada",)], ["name"])


def test_two_apps_that_open_an_older_file_at_once_upgrade_it_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first one, a connection of the test, commits once the second has read the version."""
    path = tmp_path / "crm.sqlite"
    _make(path)
    waits = threading.Event()
    connect: Callable[..., sqlite3.Connection] = sqlite3.connect

    def note(statement: str) -> None:
        # what waits for the first one's write: the transaction, or a migration without one
        if statement.startswith(("BEGIN IMMEDIATE", "ALTER")):
            waits.set()

    def traced(*args: Any, **kwargs: Any) -> sqlite3.Connection:
        db = connect(*args, **kwargs)
        db.set_trace_callback(note)
        return db

    migrated: list[None] = []

    def migrate(db: sqlite3.Connection) -> None:
        migrated.append(None)
        _add_columns(db)

    model_type = _new_app(path, migrate)
    opened: list[object] = []

    def open_file() -> None:
        try:
            with closing(model_type()) as model:
                opened.append(model.crm.customers.names())
        except sqlite3.Error as error:
            opened.append(error)

    with closing(sqlite3.connect(path)) as first:
        first.execute("BEGIN IMMEDIATE")
        _add_columns(first)
        first.execute("PRAGMA user_version = 2")
        monkeypatch.setattr(sqlite3, "connect", traced)
        second = threading.Thread(target=open_file)
        second.start()
        try:
            assert waits.wait(_TIMEOUT)
        finally:
            first.commit()
            second.join(_TIMEOUT)

    assert opened == [["Ada"]]
    assert migrated == []


_RUNS = "CREATE TABLE customer(id INTEGER PRIMARY KEY, name TEXT{});"
_ORDERS = (
    "CREATE TABLE purchase(customer INTEGER REFERENCES customer(id) ON DELETE CASCADE, what TEXT);"
)
_ROWS = "INSERT INTO customer(name) VALUES ('Ada'); INSERT INTO purchase VALUES (1, 'a pen');"


def _drop_the_customers_table(db: sqlite3.Connection) -> None:
    """Make the table again, as SQLite's documentation says, for a change it can't make."""
    db.execute("PRAGMA foreign_keys = OFF")
    db.executescript(
        "CREATE TABLE made(id INTEGER PRIMARY KEY, name TEXT, email TEXT);"
        "INSERT INTO made(id, name) SELECT id, name FROM customer;"
        "DROP TABLE customer;"
        "ALTER TABLE made RENAME TO customer;"
    )


def _delete_the_customers(db: sqlite3.Connection) -> None:
    db.execute("ALTER TABLE customer ADD COLUMN email TEXT")
    db.execute("DELETE FROM customer")


def _purchases(path: Path) -> list[Optional[str]]:
    with closing(sqlite3.connect(path)) as db:
        return [what for (what,) in db.execute("SELECT what FROM purchase ORDER BY rowid")]


@pytest.mark.parametrize("orphan", ["", "INSERT INTO purchase VALUES (7, 'lost');"])
def test_a_migration_that_makes_a_table_again_keeps_the_rows_that_refer_to_it(
    tmp_path: Path, orphan: str
) -> None:
    """A row that had lost the one it refers to before doesn't stop the upgrade."""
    path = tmp_path / "crm.sqlite"
    _make(path, f"{_RUNS.format('')} {_ORDERS} {_ROWS} {orphan}")
    create = f"{_RUNS.format(', email TEXT')} {_ORDERS}"

    _new_app(path, _drop_the_customers_table, create=create)().close()

    assert _purchases(path) == (["a pen", "lost"] if orphan else ["a pen"])


@pytest.mark.parametrize("enforced", [True, False])
def test_a_migration_that_leaves_rows_without_the_row_they_refer_to_is_undone(
    tmp_path: Path, *, enforced: bool
) -> None:
    """Unless the database doesn't check its foreign keys (`pragmas`)."""
    path = tmp_path / "crm.sqlite"
    _make(path, f"{_RUNS.format('')} {_ORDERS} {_ROWS}")
    create = f"{_RUNS.format(', email TEXT')} {_ORDERS}"
    settings = {} if enforced else {"foreign_keys": "OFF"}
    model_type = _new_app(path, _delete_the_customers, create=create, settings=settings)

    if enforced:
        with pytest.raises(InvalidStateError, match="without the row they refer to, in purchase"):
            model_type()
    else:
        model_type().close()

    assert _content(path)[1] == ([(1, "Ada")] if enforced else [])
    assert _purchases(path) == ["a pen"]


def _load_in_a_job(main_view: MainView, model: _CrmModel) -> None:
    main_view.jobs.start(lambda _job: model.crm.customers.names())


def _read_as_a_job_ends(main_view: MainView, model: _CrmModel) -> None:
    def show(_result: None) -> None:
        model.crm.customers.names()

    main_view.jobs.start(lambda _job: None).finished.connect(show)


@pytest.mark.parametrize("read", [_load_in_a_job, _read_as_a_job_ends])
def test_a_job_refused_by_an_upgraded_file_tells_the_user_to_restart(
    tmp_path: Path, read: Callable[[MainView, _CrmModel], None]
) -> None:
    path = tmp_path / "crm.sqlite"
    main_view = MainView()
    with closing(_old_app(path)()) as model:
        _upgrade(path)
        read(main_view, model)
        # a callback's error goes on to the toolkit
        goes_on = read is _read_as_a_job_ends
        with pytest.raises(DatabaseVersionError) if goes_on else contextlib.nullcontext():
            main_view.jobs.wait()

    assert main_view.notification.kind is LogType.ERROR
    assert "updated the data" in main_view.notification.message


def test_an_app_that_shows_a_refused_job_its_own_way_keeps_its_message(tmp_path: Path) -> None:
    path = tmp_path / "crm.sqlite"
    main_view = MainView()
    with closing(_old_app(path)()) as model:
        _upgrade(path)
        job = main_view.jobs.start(lambda _job: model.crm.customers.names())
        job.failed.connect(lambda _error: main_view.notify("Install the update"))
        main_view.jobs.wait()

    assert main_view.notification.message == "Install the update"


def test_a_table_that_follows_the_others_tells_the_user_of_an_upgraded_file(tmp_path: Path) -> None:
    """Another session's last write comes before the upgrade, and this one reads it after."""
    path = tmp_path / "crm.sqlite"
    model_type = _old_app(path)
    main_view = MainView()
    read: list[list[str]] = []
    with closing(model_type()) as model, closing(model_type()) as other:
        main_view.jobs.set_model(model)
        model.crm.customers.changed.connect(lambda: read.append(model.crm.customers.names()))
        other.crm.customers.add("Bob")
        _upgrade(path)
        main_view.jobs.wait()

    assert read == []
    assert "updated the data" in main_view.notification.message


def test_a_table_that_reads_an_upgraded_file_leaves_the_next_tables_told(tmp_path: Path) -> None:
    """Their callbacks don't read the file, and the reactive methods run once after them all."""

    class Crm(_SuppliedCrm):
        pass

    class CrmModel(_SuppliedModel):
        crm = shared(Crm, location=tmp_path / "crm.sqlite")

    main_view = _TotalsMainView()
    start_reactions(main_view)
    main_view.shown.clear()
    with closing(CrmModel()) as model, closing(CrmModel()) as other:
        main_view.jobs.set_model(model)

        def show_customers() -> None:
            main_view.first.text = "read"
            model.crm.customers.names()

        model.crm.customers.changed.connect(show_customers)
        model.crm.suppliers.changed.connect(lambda: setattr(main_view.second, "text", "told"))
        with other.crm.customers.connection() as db:
            db.execute("INSERT INTO customer VALUES ('Bob')")
        with other.crm.suppliers.connection() as db:
            db.execute("INSERT INTO supplier VALUES ('Eve')")
        _upgrade(tmp_path / "crm.sqlite")
        main_view.jobs.wait()

    assert main_view.shown == ["read told"]
    assert "updated the data" in main_view.notification.message


@pytest.mark.parametrize("has_links", [True, False])
def test_two_apps_that_make_the_file_at_once_keep_what_the_first_one_wrote(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, has_links: bool
) -> None:
    """The other one, a connection of the test, makes it just before this one names its own."""
    path = tmp_path / "crm.sqlite"
    link = os.link

    def link_after_the_other(source: Path, target: Path) -> None:
        _make(path)
        if not has_links:  # e.g. a USB disk
            raise OSError(errno.EPERM, "Operation not permitted")
        link(source, target)

    monkeypatch.setattr(os, "link", link_after_the_other)
    with closing(_old_app(path)()) as model:
        assert model.crm.customers.names() == ["Ada"]


def test_a_file_is_made_on_a_disk_without_hard_links(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(_source: Path, _target: Path) -> None:
        raise OSError(errno.EPERM, "Operation not permitted")

    monkeypatch.setattr(os, "link", refuse)
    path = tmp_path / "crm.sqlite"
    with closing(_old_app(path)()) as model:
        model.crm.customers.add("Ada")

    assert _content(path)[1] == [("Ada",)]
    assert [file.name for file in tmp_path.iterdir()] == ["crm.sqlite"]
