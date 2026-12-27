"""Tests of a page that needs the database which a job holds, while the job waits for the page."""

from __future__ import annotations

import contextlib
import faulthandler
import os
import sys
import threading
import time
from typing import TYPE_CHECKING, Callable, Optional

import pytest
from _pytest.capture import CaptureManager
from typing_extensions import override

pytest.importorskip("starlette")
# Starlette's test client: httpx2, which needs Python 3.11, or httpx before it
pytest.importorskip("httpx2" if sys.version_info >= (3, 11) else "httpx")

from starlette.testclient import TestClient

from composeui.core import _turns
from composeui.core._turns import EndlessWaitError
from composeui.core.model import InvalidStateError
from composeui.core.sqlitemodel import (
    DatabaseModel,
    SqliteDatabase,
    SqliteTable,
    per_session,
    shared,
    table,
)
from composeui.core.view import (
    ButtonView,
    FileMenu,
    InputView,
    LabelView,
    MainView,
    child,
    define_view,
)
from composeui.webcore import rendertarget
from composeui.webcore.rendertarget import PageLock
from composeui.webcore.session import WebSession
from composeui.webcore.webapplication import WebModelApplication
from tests.webcore.support import LOCAL_SERVER, _action_id, _session_of, _widget_id

if TYPE_CHECKING:
    from collections.abc import Generator, Iterator
    from pathlib import Path

    from starlette.applications import Starlette

    from composeui.core.jobs import Job

#: the seconds after which a wait has failed: a test never waits so long otherwise
_LONG = 20


class _Pipes(SqliteTable):
    create = "CREATE TABLE pipe(name TEXT);"

    def add(self, name: str) -> None:
        with self.connection() as db:
            db.execute("INSERT INTO pipe VALUES (?)", (name,))

    def names(self) -> list[str]:
        return self.fetch_column("SELECT name FROM pipe ORDER BY rowid")


class _PipeDatabase(SqliteDatabase):
    pipes = table(_Pipes)


class _PipeModel(DatabaseModel):
    study = per_session(_PipeDatabase)


@define_view
class _PipeMainView(MainView):
    file_menu: FileMenu = child(FileMenu)
    add: ButtonView = child(ButtonView, text="Add")
    progress: LabelView = child(LabelView)
    note: InputView = child(InputView)


def _wait_until(is_reached: Callable[[], bool]) -> None:
    deadline = time.monotonic() + _LONG
    while not is_reached():
        assert time.monotonic() < deadline, "the wait never ended"
        time.sleep(0.005)


def _wait_for_the_page_wait() -> None:
    """Wait for a job to wait for the page that this thread holds, its transaction open."""
    waits = _turns._PAGE_WAITS  # noqa: SLF001 (no other sign of it)
    _wait_until(lambda: any(wait.holder == threading.get_ident() for wait in list(waits.values())))


@pytest.fixture(autouse=True)
def _end_if_blocked(request: pytest.FixtureRequest) -> Iterator[None]:
    """Show each thread's stack, then end the process, if a test's threads wait for one another.

    Nothing else would end them: neither the test nor the close of its session.
    """
    capture = request.config.pluginmanager.getplugin("capturemanager")
    assert isinstance(capture, CaptureManager)

    def end() -> None:
        capture.suspend_global_capture(in_=True)  # else the stacks go with the process
        faulthandler.dump_traceback(2)  # the standard error
        os._exit(1)

    timer = threading.Timer(3 * _LONG, end)
    timer.daemon = True
    timer.start()
    yield
    timer.cancel()


class _Import:
    """A job that writes a pipe, then reports its progress in the same transaction."""

    def __init__(self, session: WebSession, pipes: _Pipes) -> None:
        self.session = session
        self.pipes = pipes
        self.is_writing = threading.Event()
        #: set to have the job report: it then waits for the page, if another thread holds it
        self.may_report = threading.Event()
        #: whether the job writes again after its transaction
        self.writes_again = False
        view = session.main_view
        assert isinstance(view, _PipeMainView)
        self.view = view
        self._task = view.jobs.task(self._work, debounce=0)
        self._task.progress_reported.connect(self._show)
        with session.lock:
            self._task.start_latest(is_import=True)
        assert self.is_writing.wait(_LONG)

    def _work(self, job: Job[None, int], *, is_import: bool) -> None:
        if not is_import:
            return
        with self.pipes.connection():
            self.pipes.add("imported")
            self.is_writing.set()
            assert self.may_report.wait(_LONG)
            job.report_progress(1)
        if self.writes_again:
            self.pipes.add("written again")

    def _show(self, value: int) -> None:
        self.view.progress.text = f"{value} written"

    def replace(self) -> None:
        """Start a newer run, which does nothing: the import's outcome no longer counts."""
        with self.session.lock:
            self._task.start_latest(is_import=False)

    def wait(self) -> None:
        """Wait for the job to be over, its page free meanwhile."""
        _wait_until(lambda: not self.view.jobs.has_workers)


class _Bench:
    """The sessions and the events of a test, ended after it even if it fails."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder
        self._sessions: list[WebSession] = []
        self._events: list[threading.Event] = []

    def session(self, model: DatabaseModel) -> WebSession:
        self._sessions.append(WebSession(_PipeMainView(), model))
        return self._sessions[-1]

    def received_study(self, pipe: str) -> tuple[str, Path]:
        """Get the name and the file of a study with `pipe`, as Open receives them."""
        model = _PipeModel()
        model.study.pipes.add(pipe)
        name, study, _type = self.session(model).save_state()
        received = self._folder / "received"
        received.write_bytes(study)
        return name, received

    def event(self) -> threading.Event:
        """Get an event that the end of the test sets."""
        self._events.append(threading.Event())
        return self._events[-1]

    def start_import(self, session: WebSession, pipes: _Pipes) -> _Import:
        started = _Import(session, pipes)
        self._events.append(started.may_report)
        return started

    def end(self) -> None:
        for event in self._events:
            event.set()
        for session in self._sessions:
            jobs = session.main_view.jobs
            _wait_until(lambda jobs=jobs: not jobs.has_workers)  # type: ignore[misc]
            session.close()


@pytest.fixture
def bench(tmp_path_factory: pytest.TempPathFactory) -> Iterator[_Bench]:
    bench = _Bench(tmp_path_factory.mktemp("bench"))
    yield bench
    bench.end()


@pytest.fixture
def importing(bench: _Bench) -> _Import:
    """Give an import whose transaction is open."""
    model = _PipeModel()
    return bench.start_import(bench.session(model), model.study.pipes)


def _click_add(importing: _Import, act: Callable[[], object]) -> None:
    """Click on Add, whose callback calls `act` once the import waits for the page."""

    def on_click() -> None:
        importing.may_report.set()
        _wait_for_the_page_wait()
        act()

    importing.view.add.clicked.connect(on_click)
    importing.session.handle_event(_widget_id(importing.view.add.renderer), "click", {})


def _watch_looks(monkeypatch: pytest.MonkeyPatch, on_look: Callable[[int], None]) -> None:
    """Call `on_look` with the number of each look of this thread at what another waits for.

    A thread that waits for the database looks at its holder, then at those that it waits for.
    """
    looks = 0
    test = threading.get_ident()
    wait_of = _turns._wait_of  # noqa: SLF001 (called at each look)

    def look(thread: int) -> object:
        nonlocal looks
        if threading.get_ident() == test:
            looks += 1
            on_look(looks)
        return wait_of(thread)

    monkeypatch.setattr(_turns, "_wait_of", look)


def test_a_job_reports_in_a_transaction_while_the_page_is_free(importing: _Import) -> None:
    importing.may_report.set()

    importing.wait()

    assert importing.view.progress.text == "1 written"
    assert importing.pipes.names() == ["imported"]
    assert importing.session.lock.acquire(timeout=_LONG)  # the job let go of it
    importing.session.lock.release()


def test_a_callback_that_would_wait_for_ever_for_the_database_fails_and_the_job_goes_on(
    importing: _Import,
) -> None:
    with pytest.raises(EndlessWaitError, match="Disable the views that write"):
        _click_add(importing, lambda: importing.pipes.add("clicked"))

    importing.wait()
    assert importing.view.progress.text == "1 written"
    assert importing.pipes.names() == ["imported"]


def test_a_job_whose_callback_would_wait_for_ever_for_the_database_fails(
    importing: _Import,
) -> None:
    def add(_value: int) -> None:  # in the function of the job that reports
        importing.may_report.set()
        _wait_for_the_page_wait()
        importing.pipes.add("added")

    def work(job: Job[None, int]) -> None:
        job.report_progress(1)

    failed: list[Exception] = []
    with importing.session.lock:
        job = importing.view.jobs.start(work)
        job.progress.connect(add)
        job.failed.connect(failed.append)

    importing.wait()
    assert [type(error) for error in failed] == [EndlessWaitError]
    assert importing.pipes.names() == ["imported"]


def test_a_callback_fails_while_the_job_reads_a_second_import_after_the_first_ended(
    bench: _Bench,
) -> None:
    model = _PipeModel()
    session, pipes = bench.session(model), model.study.pipes
    is_writing, may_report = threading.Event(), bench.event()
    ended: list[object] = []

    def work(job: Job[None, int]) -> None:
        sql = "INSERT INTO pipe VALUES (?)"
        short = pipes.insert_batches(sql, [("a",)], batch_size=1)
        long = pipes.insert_batches(sql, [("b",), ("c",)], batch_size=1)
        next(short)
        next(long)
        assert list(short) == []  # it ends first
        is_writing.set()
        assert may_report.wait(_LONG)
        job.report_progress(1)
        assert list(long) == [2]

    with session.lock:
        session.main_view.jobs.start(work).finished.connect(ended.append)
    assert is_writing.wait(_LONG)

    with session.lock:
        may_report.set()
        _wait_for_the_page_wait()
        with pytest.raises(EndlessWaitError):
            pipes.names()

    _wait_until(lambda: ended == [None])  # the job went on


def test_a_callback_fails_while_a_job_that_ended_the_import_of_another_thread_holds_the_database(
    bench: _Bench,
) -> None:
    model, other_model = _PipeModel(), _PipeModel()
    session, pipes = bench.session(model), model.study.pipes
    bench.session(other_model)
    others = other_model.study.pipes
    unread = others.insert_batches("INSERT INTO pipe VALUES (?)", [("a",), ("b",)], batch_size=1)
    next(unread)  # this thread's
    is_writing, may_report = threading.Event(), bench.event()

    def work(job: Job[None, int]) -> None:
        with pipes.connection():
            pipes.add("imported")
            unread.close()  # as the collector does, in any thread
            is_writing.set()
            assert may_report.wait(_LONG)
            job.report_progress(1)

    with session.lock:
        session.main_view.jobs.start(work)
    assert is_writing.wait(_LONG)

    with session.lock:
        may_report.set()
        _wait_for_the_page_wait()
        with pytest.raises(EndlessWaitError):
            pipes.names()

    _wait_until(lambda: not session.main_view.jobs.has_workers)
    assert pipes.names() == ["imported"]
    assert others.names() == []  # not committed


def test_a_callback_reads_with_reading_while_the_job_waits_for_the_page(
    importing: _Import,
) -> None:
    read: list[int] = []

    def count() -> None:
        with importing.pipes.reading() as db:
            read.append(db.execute("SELECT count(*) FROM pipe").fetchone()[0])

    _click_add(importing, count)

    assert read == [0]  # the import isn't committed
    importing.wait()
    assert importing.view.progress.text == "1 written"


@pytest.mark.parametrize("waits_first", [False, True], ids=["before-it-reports", "as-it-waits"])
def test_a_callback_waits_for_a_replaced_run_that_leaves_the_database(
    importing: _Import, waits_first: bool
) -> None:
    read: list[str] = []

    # once replaced, its progress is no longer shown: it stops waiting for the page
    def show() -> None:
        if waits_first:
            importing.may_report.set()
            _wait_for_the_page_wait()
        importing.replace()
        importing.may_report.set()
        read.extend(importing.pipes.names())

    importing.view.add.clicked.connect(show)
    importing.session.handle_event(_widget_id(importing.view.add.renderer), "click", {})

    assert read == ["imported"]
    importing.wait()
    assert importing.view.progress.text == ""


def test_a_callback_waits_for_a_transaction_that_ends(
    bench: _Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    model = _PipeModel()
    session = bench.session(model)
    is_writing, may_end = threading.Event(), bench.event()

    def work(_job: Job[None, None]) -> None:
        with model.study.pipes.connection():
            model.study.pipes.add("imported")
            is_writing.set()
            assert may_end.wait(_LONG)

    # the transaction lasts for two looks: the callback did wait
    _watch_looks(monkeypatch, lambda looks: may_end.set() if looks == 2 else None)
    with session.lock:
        session.main_view.jobs.start(work)
    assert is_writing.wait(_LONG)

    with session.lock:
        assert model.study.pipes.names() == ["imported"]


class _TwoDatabases(DatabaseModel):
    """A session's own database, and one that `_two_databases` gives the test."""

    study = per_session(_PipeDatabase)
    book: _PipeDatabase


def _two_databases() -> _TwoDatabases:
    # of its own: the process keeps one per class, with its rows, past the test
    class Shared(_PipeDatabase):
        pass

    class Model(_TwoDatabases):
        book = shared(Shared)

    return Model()


def test_a_job_that_left_the_database_does_not_fail_the_callback_that_waited_for_it(
    bench: _Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    model = _two_databases()
    session = bench.session(model)
    is_writing, may_leave = threading.Event(), bench.event()

    def work(job: Job[None, int]) -> None:
        with model.study.pipes.connection():
            is_writing.set()
            assert may_leave.wait(_LONG)
        with model.book.pipes.connection():
            job.report_progress(1)  # waits for the page, with the other database

    def on_look(looks: int) -> None:
        if looks == 1:  # the callback has read who holds the database: the job leaves it now
            may_leave.set()
            _wait_for_the_page_wait()

    _watch_looks(monkeypatch, on_look)
    with session.lock:
        session.main_view.jobs.start(work)
    assert is_writing.wait(_LONG)

    with session.lock:
        assert model.study.pipes.names() == []


def test_a_callback_fails_when_the_database_s_job_waits_for_another_that_waits_for_the_page(
    bench: _Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    model = _two_databases()
    session = bench.session(model)
    importing = bench.start_import(session, model.book.pipes)

    copying: list[int] = []

    def copy(_job: Job[None, None]) -> None:
        copying.append(threading.get_ident())
        with model.study.pipes.connection():
            model.book.pipes.add("copied")  # waits for the import

    # the first looks find both jobs, and no wait for the page yet: the callback goes on waiting
    _watch_looks(monkeypatch, lambda looks: importing.may_report.set() if looks == 3 else None)
    with session.lock:
        session.main_view.jobs.start(copy)
        _wait_until(lambda: any(each in _turns._TURN_WAITS for each in copying))  # noqa: SLF001 (no other sign of it)
        with pytest.raises(EndlessWaitError):
            model.study.pipes.names()

    importing.wait()
    assert model.book.pipes.names() == ["imported", "copied"]


def test_another_session_waits_for_the_shared_database_of_a_job_that_waits_for_its_own_page(
    bench: _Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Shared(_PipeDatabase):
        pass

    class Model(DatabaseModel):
        study = shared(Shared)

    first_model, second_model = Model(), Model()
    first, second = bench.session(first_model), bench.session(second_model)
    importing = bench.start_import(first, first_model.study.pipes)
    job_waits, may_free_page = threading.Event(), bench.event()

    def hold_page() -> None:
        with first.lock:
            importing.may_report.set()
            _wait_for_the_page_wait()
            job_waits.set()
            may_free_page.wait(_LONG)

    threading.Thread(target=hold_page, daemon=True).start()
    assert job_waits.wait(_LONG)
    # each look finds the import, then the thread that has its page, which waits for nothing
    _watch_looks(monkeypatch, lambda looks: may_free_page.set() if looks == 3 else None)

    with second.lock:
        assert second_model.study.pipes.names() == ["imported"]


class _TwoShared(DatabaseModel):
    """Two databases that every session shares."""

    stock: _PipeDatabase
    orders: _PipeDatabase


def _two_shared() -> type[_TwoShared]:
    # of their own: the process keeps one per class, with its rows, past the test
    class Stock(_PipeDatabase):
        pass

    class Orders(_PipeDatabase):
        pass

    class Model(_TwoShared):
        stock = shared(Stock)
        orders = shared(Orders)

    return Model


class _Click(threading.Thread):
    """A click of a session's user, whose callback adds a pipe to `pipes`."""

    def __init__(self, session: WebSession, pipes: _Pipes) -> None:
        super().__init__(daemon=True)
        self._session = session
        self._pipes = pipes
        self.has_page = threading.Event()
        self.may_add = threading.Event()
        self.error: Exception | None = None

    @override
    def run(self) -> None:
        with self._session.lock:
            self.has_page.set()
            assert self.may_add.wait(_LONG)
            try:
                self._pipes.add("clicked")
            except EndlessWaitError as error:
                self.error = error


def test_two_pages_that_wait_for_the_database_of_each_other_s_import_do_not_block_the_users(
    bench: _Bench,
) -> None:
    model_type = _two_shared()
    alice, bob, carl = model_type(), model_type(), model_type()
    session, other_session = bench.session(alice), bench.session(bob)
    imports = [
        bench.start_import(session, alice.stock.pipes),
        bench.start_import(other_session, bob.orders.pipes),
    ]
    clicks = [_Click(session, alice.orders.pipes), _Click(other_session, bob.stock.pipes)]
    for click, importing in zip(clicks, imports):
        click.start()
        assert click.has_page.wait(_LONG)
        importing.may_report.set()
    # each import waits for its own page
    waits = _turns._PAGE_WAITS  # noqa: SLF001 (no other sign of it)
    _wait_until(lambda: {wait.holder for wait in list(waits.values())} >= {c.ident for c in clicks})

    for click in clicks:
        click.may_add.set()
    with bench.session(carl).lock:
        carl.stock.pipes.add("carl's")  # the page of a user who has no part in it

    for click in clicks:
        click.join(_LONG)
        assert not click.is_alive()
    for importing in imports:
        importing.wait()
        assert importing.view.progress.text == "1 written"
    assert len([click for click in clicks if click.error is not None]) == 1
    names = [*carl.stock.pipes.names(), *carl.orders.pipes.names()]
    assert sorted(names) == ["carl's", "clicked", "imported", "imported"]


def test_a_click_waits_for_the_import_of_a_page_that_waits_for_a_transaction_that_ends(
    bench: _Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    model_type = _two_shared()
    alice, bob, carl = model_type(), model_type(), model_type()
    session, other_session, last_session = (bench.session(each) for each in (alice, bob, carl))
    importing = bench.start_import(other_session, bob.orders.pipes)
    is_writing, may_end = threading.Event(), bench.event()

    def write(_job: Job[None, None]) -> None:
        with carl.stock.pipes.connection():
            is_writing.set()
            assert may_end.wait(_LONG)

    with last_session.lock:
        last_session.main_view.jobs.start(write)
    assert is_writing.wait(_LONG)
    click = _Click(other_session, bob.stock.pipes)
    click.start()
    assert click.has_page.wait(_LONG)
    importing.may_report.set()
    click.may_add.set()
    _wait_until(lambda: click.ident in _turns._TURN_WAITS)  # noqa: SLF001 (no other sign of it)
    waits = _turns._PAGE_WAITS  # noqa: SLF001 (no other sign of it)
    _wait_until(lambda: any(wait.holder == click.ident for wait in list(waits.values())))
    # each look finds the import, the click that has its page, then the job that writes
    _watch_looks(monkeypatch, lambda looks: may_end.set() if looks == 4 else None)

    with session.lock:
        assert alice.orders.pipes.names() == ["imported"]

    click.join(_LONG)
    assert click.error is None


def test_a_callback_fails_while_a_thread_of_the_app_waits_for_the_page_in_a_transaction(
    bench: _Bench,
) -> None:
    model = _PipeModel()
    session = bench.session(model)
    renderer = session.main_view.renderer
    assert renderer is not None
    called: list[str] = []

    def write() -> None:
        with model.study.pipes.connection():
            model.study.pipes.add("written")
            renderer.call_on_main_thread(lambda: called.append("told"))

    thread = threading.Thread(target=write, daemon=True)
    with session.lock:
        thread.start()
        _wait_for_the_page_wait()
        with pytest.raises(EndlessWaitError):
            model.study.pipes.names()

    thread.join(_LONG)
    assert called == ["told"]
    assert model.study.pipes.names() == ["written"]


def test_the_page_s_lock_tells_which_thread_has_it() -> None:
    lock = PageLock()

    with lock:
        with lock:
            assert lock.holder == threading.get_ident()
        assert lock.holder == threading.get_ident()  # taken twice, given back once
    assert lock.holder == 0


class _ServedModel(_PipeModel):
    """A model whose `on_save` runs before its data is saved."""

    on_save: Optional[Callable[[], None]] = None

    @override
    def save_data(self, path: Path) -> None:
        if self.on_save is not None:
            self.on_save()
        super().save_data(path)


class _Served:
    """A browser on an app, with an import whose transaction is open."""

    def __init__(self, app: Starlette, client: TestClient) -> None:
        self.app = app
        self.client = client
        client.get("/")
        self.session = _session_of(app, client)
        model = self.session.model
        assert isinstance(model, _ServedModel)
        self.model = model
        self.importing = _Import(self.session, model.study.pipes)

    def wait_for_page_as_it_saves(self) -> None:
        """Have the import wait for the page as the study is saved, unless it is over."""

        def on_save() -> None:
            if self.session.main_view.jobs.has_workers:
                self.importing.may_report.set()
                _wait_for_the_page_wait()

        self.model.on_save = on_save


@pytest.fixture
def served(tmp_path: Path) -> Iterator[_Served]:
    app = WebModelApplication(
        build_main_view=_PipeMainView,
        build_model=_ServedModel,
        setup_model=lambda _view, _model: None,
    ).create_starlette_app(saved_sessions=tmp_path)
    headers = {"Origin": LOCAL_SERVER}
    with TestClient(app, base_url=LOCAL_SERVER, headers=headers) as client:
        served = _Served(app, client)
        yield served
        served.importing.may_report.set()
        served.importing.wait()


@pytest.mark.parametrize("is_in_callback", [False, True], ids=["copy", "callback"])
def test_save_while_a_job_waits_for_the_page_asks_to_try_again_and_the_job_goes_on(
    served: _Served,
    is_in_callback: bool,
) -> None:
    importing, view = served.importing, served.importing.view
    saved: list[None] = []
    view.saved.connect(lambda: saved.append(None))
    view.note.text = "changed"  # saved with the study, unlike the text of a button
    assert view.has_unsaved_changes()
    served.wait_for_page_as_it_saves()
    if is_in_callback:  # the app's own, before the study is copied

        def check() -> None:
            view.add.text = "set by the callback"
            assert served.model.on_save is not None
            served.model.on_save()
            importing.pipes.names()

        view.file_menu.save.triggered.connect(check)
    save = {"trigger": _action_id(view.file_menu.save)}

    response = served.client.post("/_composeui/state/download", data=save)

    assert (response.status_code, response.text) == (204, "")
    polled = served.client.get("/_composeui/jobs").text
    assert "the app is still writing its data" in polled
    assert ("set by the callback" in polled) == is_in_callback  # what the callback changed before
    assert view.has_unsaved_changes()
    assert saved == []
    importing.wait()
    assert importing.pipes.names() == ["imported"]
    # the user tries again
    response = served.client.post("/_composeui/state/download", data=save)
    assert response.status_code == 200
    assert not view.has_unsaved_changes()
    assert len(saved) == 1


def test_a_download_of_the_study_while_a_job_waits_for_the_page_says_to_try_again(
    served: _Served,
) -> None:
    served.wait_for_page_as_it_saves()

    response = served.client.get("/_composeui/state")

    assert response.status_code == 409
    assert "the app is still writing its data" in response.text
    assert "Content-Security-Policy" in response.headers
    served.importing.wait()
    assert served.importing.pipes.names() == ["imported"]


@pytest.mark.parametrize("is_replaced", [False, True], ids=["running", "replaced"])
@pytest.mark.parametrize("opens", [False, True], ids=["new", "open"])
def test_new_and_open_wait_for_the_transaction_of_a_job_that_waits_for_the_page(
    served: _Served,
    bench: _Bench,
    monkeypatch: pytest.MonkeyPatch,
    opens: bool,
    is_replaced: bool,
) -> None:
    importing, session = served.importing, served.session
    name, received = bench.received_study("saved")
    importing.writes_again = True
    if is_replaced:
        importing.replace()
    has_looked = bench.event()
    waiting_for_page = _turns.waiting_for_page

    @contextlib.contextmanager
    def waiting(get_holder: Callable[[], int], is_ignored: Callable[[], bool]) -> Generator[None]:
        # the job still says that it waits as New first looks for the database
        with waiting_for_page(get_holder, is_ignored):
            yield
            assert has_looked.wait(_LONG)

    monkeypatch.setattr(rendertarget, "waiting_for_page", waiting)
    _watch_looks(monkeypatch, lambda looks: has_looked.set() if looks == 2 else None)
    menu = importing.view.file_menu

    with session.lock:
        importing.may_report.set()
        _wait_for_the_page_wait()
        if opens:
            session.load_state(_action_id(menu.open_file), name, received)
        else:
            session.handle_event(_action_id(menu.new), "triggered", {})

    importing.wait()
    assert importing.pipes.names() == (["saved"] if opens else [])
    assert importing.view.progress.text == ""


def _start_in_the_way(importing: _Import) -> Job[None, int]:
    """Start a job that takes the database before the page, which this thread holds, does."""
    writing: list[int] = []

    def write(job: Job[None, int]) -> None:
        writing.append(threading.get_ident())
        with importing.pipes.connection():
            importing.pipes.add("next")
            for value in range(3):
                job.report_progress(value)  # waits for the page

    def is_in_the_way() -> bool:
        """Tell whether the job waits for the database, or for the page with it."""
        waits = (_turns._TURN_WAITS, _turns._PAGE_WAITS)  # noqa: SLF001 (no other sign of it)
        return any(thread in each for thread in writing for each in waits)

    job = importing.view.jobs.start(write)
    _wait_until(is_in_the_way)
    return job


@pytest.mark.parametrize("opens", [False, True], ids=["new", "open"])
def test_new_and_open_drop_a_job_that_the_end_of_another_starts(
    served: _Served, bench: _Bench, opens: bool
) -> None:
    importing, view, session = served.importing, served.importing.view, served.session
    name, received = bench.received_study("saved")
    ended: list[object] = []
    running: list[bool] = []
    unsaved: list[bool] = []

    def start_next(is_running: bool) -> None:
        running.append(is_running)
        if len(running) == 3:
            # the study is new or open: another New here would ask nothing
            unsaved.append(view.has_unsaved_changes())
            view.note.text = "idle"  # what its start sets isn't the user's change
            view.jobs.start(lambda _job: importing.pipes.add("last"))
        if len(running) == 1:
            job = _start_in_the_way(importing)
            job.finished.connect(ended.append)
            job.failed.connect(ended.append)

    view.jobs.running_changed.connect(start_next)

    with session.lock:
        importing.may_report.set()
        _wait_for_the_page_wait()
        if opens:
            session.load_state(_action_id(view.file_menu.open_file), name, received)
        else:
            session.handle_event(_action_id(view.file_menu.new), "triggered", {})

    importing.wait()
    assert importing.pipes.names() == (["saved", "last"] if opens else ["last"])
    assert running[:3] == [False, True, False]  # the second one was dropped too
    assert unsaved == [False]
    assert view.note.text == "idle"
    assert not view.has_unsaved_changes()
    assert ended == []


def test_new_drops_a_job_that_the_app_starts_as_it_resets_its_views(
    served: _Served, monkeypatch: pytest.MonkeyPatch
) -> None:
    importing, view = served.importing, served.importing.view
    importing.may_report.set()
    importing.wait()
    ended: list[object] = []
    running: list[bool] = []
    reset_state = _PipeMainView.reset_state

    def reset(self: _PipeMainView) -> None:  # as an app overrides it
        reset_state(self)
        job = _start_in_the_way(importing)
        job.finished.connect(ended.append)
        job.failed.connect(ended.append)

    monkeypatch.setattr(_PipeMainView, "reset_state", reset)
    view.jobs.running_changed.connect(running.append)

    with served.session.lock:
        served.session.handle_event(_action_id(view.file_menu.new), "triggered", {})
        view.discard_changes.accept()

    importing.wait()
    assert importing.pipes.names() == []
    assert running == [True, False]
    assert ended == []


def test_a_callback_that_fails_once_the_study_is_open_does_not_tell_that_the_file_is_refused(
    served: _Served, bench: _Bench
) -> None:
    importing, view, session = served.importing, served.importing.view, served.session
    name, received = bench.received_study("saved")
    running: list[bool] = []

    def fail_once_open(is_running: bool) -> None:
        running.append(is_running)
        if len(running) == 1:
            _start_in_the_way(importing)
        if len(running) == 3:
            msg = "the app's own"
            raise InvalidStateError(msg)

    view.jobs.running_changed.connect(fail_once_open)

    with session.lock:
        importing.may_report.set()
        _wait_for_the_page_wait()
        with pytest.raises(RuntimeError, match="with the study open") as failure:
            session.load_state(_action_id(view.file_menu.open_file), name, received)

    assert isinstance(failure.value.__cause__, InvalidStateError)
    assert running == [False, True, False]
    assert view.notification.message == ""
    importing.wait()
    assert importing.pipes.names() == ["saved"]


def test_new_does_not_tell_that_no_job_runs_once_loaded_started_one(
    served: _Served, bench: _Bench
) -> None:
    importing, view = served.importing, served.importing.view
    may_end = bench.event()
    running: list[bool] = []

    def start_next(is_running: bool) -> None:
        running.append(is_running)
        if len(running) == 1:
            _start_in_the_way(importing)

    def start_the_study_s() -> None:
        view.jobs.start(lambda _job: may_end.wait(_LONG))

    view.jobs.running_changed.connect(start_next)
    view.loaded.connect(start_the_study_s)

    with served.session.lock:
        importing.may_report.set()
        _wait_for_the_page_wait()
        served.session.handle_event(_action_id(view.file_menu.new), "triggered", {})
        assert running == [False, True, True]  # dropped, in the way, the study's

    may_end.set()
    importing.wait()


def test_a_reloading_server_saves_a_session_whose_job_reports_in_a_transaction(
    served: _Served, bench: _Bench, tmp_path: Path
) -> None:
    served.model.on_save = served.importing.may_report.set

    served.app.state.sessions.save_all()

    (saved,) = (path for path in tmp_path.iterdir() if path.is_dir())
    model = _PipeModel()
    bench.session(model).open_saved(saved)
    assert model.study.pipes.names() == ["imported"]
