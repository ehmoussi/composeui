"""Tests of the web application: a main view and a model per session, and its options."""

from __future__ import annotations

import contextlib
import json
import logging
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from typing_extensions import override

pytest.importorskip("starlette")
# Starlette's test client: httpx2, which needs Python 3.11, or httpx before it
pytest.importorskip("httpx2" if sys.version_info >= (3, 11) else "httpx")

from composeui.core.application import ModelApplication, WebSettings
from composeui.core.client import ClientCapabilities
from composeui.core.model import InvalidStateError, Model
from composeui.core.services import ServiceContext, service
from composeui.core.sqlitemodel import DatabaseModel, SqliteDatabase, SqliteTable, per_session
from composeui.core.study import new_study, open_study, save_study
from composeui.core.view import (
    MainView,
    define_view,
)
from composeui.webcore.changes import collect_dirty
from composeui.webcore.webapplication import WebApplication, WebModelApplication
from examples.pipecatalogue import (
    Material,
    Pipe,
    PipeCatalogueMainView,
    PipeCatalogueModel,
)
from tests.hello import HelloMainView, NameRowView
from tests.tables import (
    SortedRoomsMainView,
)
from tests.translated import Size, TranslatedMainView

if TYPE_CHECKING:
    import argparse
    from collections.abc import Generator, Iterator

    from starlette.applications import Starlette
    from starlette.testclient import TestClient

    from composeui.core.jobs import Job

from tests.webcore.support import (
    _Browser,
    _element,
    _field_id,
    _HelloApp,
    _part,
    _selected,
    _swapped,
    _type_name,
    _widget_id,
)


def test_the_web_application_imports_neither_narwhals_nor_urllib_request() -> None:
    """Narwhals and urllib.request take about 95 ms to import: an app that uses them pays."""
    code = (
        "import sys\n"
        "import composeui.webcore.webapplication\n"
        "loaded = [m for m in ('narwhals', 'urllib.request') if m in sys.modules]\n"
        "assert not loaded, f'the web application imported {loaded}'\n"
    )
    subprocess.run([sys.executable, "-c", code], check=True)  # noqa: S603 (a command the code builds, no user input)


def test_each_browser_gets_its_own_main_view(app: _HelloApp) -> None:
    web = app.create_starlette_app()
    with _Browser(web) as alice, _Browser(web) as bob:
        alice.get("/")
        bob.get("/")
        alice_view, bob_view = app.session_views

        _type_name(alice, alice_view, "Alice")

        assert alice_view.form.name.text == "Alice"
        assert bob_view.form.name.text == ""
        assert 'value="Alice"' in alice.get("/").text
        assert 'value="Alice"' not in bob.get("/").text


def test_app_connect_refuses_a_view_outside_the_main_view(app: _HelloApp) -> None:
    name = NameRowView()  # e.g. built by the program, never put in the main view

    with pytest.raises(ValueError, match="isn't part of the app's main view"):
        app.connect(view=name, signals=[name.text_edited])


def test_app_connect_reacts_in_each_browser_on_its_own_views(app: _HelloApp) -> None:
    name = app.main_view.form.name

    @app.connect(view=name, signals=[name.text_edited])
    def echo(_text: str, *, view: NameRowView, main_view: HelloMainView) -> None:
        # connected after the view's own summary update, so it has the last word
        main_view.summary.text = f"Echo: {view.text}"

    web = app.create_starlette_app()
    with _Browser(web) as alice, _Browser(web) as bob:
        alice.get("/")
        bob.get("/")
        alice_view, bob_view = app.session_views

        def type_name(client: TestClient, view: HelloMainView, text: str) -> str:
            """Type `text` as the name; return the summary as swapped into the page."""
            field_id = _field_id(view.form.name)
            response = client.post(
                f"/_composeui/widget/{field_id}", data={"value": text, "event": "input"}
            )
            assert response.status_code == 200
            return _swapped(response.text, _widget_id(view.summary.renderer)).text

        assert type_name(alice, alice_view, "Alice") == "Echo: Alice"
        assert bob_view.summary.text != "Echo: Alice"
        assert type_name(bob, bob_view, "Bob") == "Echo: Bob"
        assert alice_view.summary.text == "Echo: Alice"
    assert app.main_view.summary.text != "Echo: Alice"  # the template is never wired


class _Signatures(SqliteTable):
    create = "CREATE TABLE signature(id INTEGER PRIMARY KEY, name TEXT NOT NULL);"

    def sign(self, name: str) -> None:
        with self.connection() as db:
            db.execute("INSERT INTO signature(name) VALUES (?)", (name,))

    def names(self) -> list[str]:
        with self.connection() as db:
            return [row["name"] for row in db.execute("SELECT name FROM signature ORDER BY id")]


class _GuestbookDatabase(SqliteDatabase):
    def __init__(self) -> None:
        super().__init__()
        self.signatures = self.add_table(_Signatures)


class _SignedGuestbook(DatabaseModel):
    study = per_session(_GuestbookDatabase)


def test_a_saved_study_brings_its_database_to_another_browser() -> None:
    class GuestbookApp(WebModelApplication[HelloMainView, _SignedGuestbook]):
        @override
        def setup_session(self, main_view: HelloMainView) -> None:
            main_view.status_bar.timeout = 0
            views.append(main_view)

    def show_signatures(main_view: HelloMainView, model: _SignedGuestbook) -> None:
        # whatever changes the signatures, an upload included, the summary follows
        def show() -> None:
            main_view.summary.text = ", ".join(model.study.signatures.names())

        model.study.signatures.changed.connect(show)

    views: list[HelloMainView] = []
    # nothing but its session keeps a model
    app = GuestbookApp(
        build_main_view=HelloMainView, build_model=_SignedGuestbook, setup_model=show_signatures
    )
    name = app.main_view.form.name

    @app.connect(view=name, signals=[name.editing_finished])
    def sign(*, view: NameRowView, model: _SignedGuestbook) -> None:
        model.study.signatures.sign(view.text)

    def sign_as(client: TestClient, view: HelloMainView, text: str) -> None:
        field_id = _field_id(view.form.name)
        response = client.post(
            f"/_composeui/widget/{field_id}", data={"value": text, "event": "change"}
        )
        assert response.status_code == 200

    web = app.create_starlette_app()
    with _Browser(web) as alice, _Browser(web) as bob:
        alice.get("/")
        bob.get("/")
        alice_view, bob_view = views
        sign_as(alice, alice_view, "Alice")
        sign_as(alice, alice_view, "Ada")
        saved = alice.get("/_composeui/state")
        assert saved.headers["content-type"] == "application/zip"

        open_file = {"trigger": _widget_id(bob_view.file_menu.open_file.renderer)}
        response = bob.post(
            "/_composeui/state", files={"file": ("study.hello", saved.content)}, data=open_file
        )

        assert bob_view.form.name.text == "Ada"
        assert bob_view.summary.text == "Alice, Ada"
        assert "Alice, Ada" in response.text  # the model's signal changed it as the study opened
        sign_as(bob, bob_view, "Bob")
        assert bob_view.summary.text == "Alice, Ada, Bob"
        # the views' state alone isn't a study of this app: it would lose the signatures
        views_only = json.dumps(HelloMainView().state_data()).encode()
        bob.post("/_composeui/state", files={"file": ("study.hello", views_only)}, data=open_file)
        # Bob's signature is unsaved: opened once he agrees to discard it
        discard_id = _widget_id(bob_view.discard_changes.renderer)
        response = bob.post(f"/_composeui/widget/{discard_id}", data={"event": "accept"})
        assert "isn&#39;t a valid .hello file" in response.text
        sign_as(bob, bob_view, "Eve")
        assert bob_view.summary.text == "Alice, Ada, Bob, Eve"


class _SigningBrowser:
    """A browser on an app whose name field signs a guestbook with 1000 times its text.

    Such a database compresses well: its study's file stays far below 128 KiB.
    """

    def __init__(self, browser: _Browser, view: HelloMainView) -> None:
        self.view = view
        self._browser = browser

    def sign_and_save(self, text: str) -> bytes:
        field = f"/_composeui/widget/{_field_id(self.view.form.name)}"
        self._browser.post(field, data={"value": text, "event": "change"})
        save = {"trigger": _widget_id(self.view.file_menu.save.renderer)}
        response = self._browser.post("/_composeui/state/download", data=save)
        content: bytes = response.content
        assert len(content) < 128 * 1024
        return content

    def open_in_place(self, study: bytes) -> str:
        """Open `study` over the study shown, saved or not; get the notification."""
        self.view._mark_saved()  # noqa: SLF001 (opened without asking to discard the signatures)
        open_file = {"trigger": _widget_id(self.view.file_menu.open_file.renderer)}
        files = {"file": ("s.hello", study)}
        self._browser.post("/_composeui/state", files=files, data=open_file)
        return self.view.notification.message


@contextlib.contextmanager
def _signing_browser(settings: WebSettings | None = None) -> Generator[_SigningBrowser, None, None]:
    views: list[HelloMainView] = []

    class GuestbookApp(WebModelApplication[HelloMainView, _SignedGuestbook]):
        @override
        def setup_session(self, main_view: HelloMainView) -> None:
            views.append(main_view)

    app = GuestbookApp(
        build_main_view=HelloMainView, build_model=_SignedGuestbook, settings=settings
    )
    name = app.main_view.form.name

    @app.connect(view=name, signals=[name.editing_finished])
    def sign(*, view: NameRowView, model: _SignedGuestbook) -> None:
        model.study.signatures.sign(view.text * 1000)

    with _Browser(app.create_starlette_app()) as browser:
        browser.get("/")
        yield _SigningBrowser(browser, views[0])


def test_save_warns_of_data_that_unpacks_into_more_than_open_takes() -> None:
    with _signing_browser(WebSettings(max_study_size=128 * 1024)) as signing:
        view = signing.view
        small = signing.sign_and_save("a" * 1000)
        assert not view.has_unsaved_changes()
        assert signing.open_in_place(small) == ""

        large = signing.sign_and_save("a" * 2000)
        assert "its data takes 2.9 MiB once unpacked, and the limit is 2.5 MiB" in (
            view.notification.message
        )
        assert view.has_unsaved_changes()
        assert signing.open_in_place(large) == (
            "Can't open 's.hello': its data takes more than 2.5 MiB once unpacked."
        )


def test_a_server_of_one_user_opens_again_data_of_any_size(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("composeui.core.client._Current.capabilities", None)  # restored after
    settings = WebSettings(client=ClientCapabilities.local(), max_study_size=1)
    with _signing_browser(settings) as signing:
        study = signing.sign_and_save("a" * 1000)
        assert not signing.view.has_unsaved_changes()
        assert signing.view.notification.message == ""
        signing.view.form.name.text = "Eve"

        assert signing.open_in_place(study) == ""
        assert signing.view.form.name.text == "a" * 1000


def test_open_leaves_the_disk_s_room_once_the_data_is_unpacked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The file itself fits: only its data, about 1 MiB, passes the room left."""
    settings = WebSettings(max_study_size=2 * WebSettings().max_study_size)
    with _signing_browser(settings) as signing:
        study = signing.sign_and_save("a" * 1000)
        signing.view.form.name.text = "Eve"
        usage = shutil.disk_usage(tempfile.gettempdir())
        free = settings.min_free_disk + 512 * 1024
        monkeypatch.setattr(shutil, "disk_usage", lambda _path: usage._replace(free=free))

        assert signing.open_in_place(study) == (
            "Can't open 's.hello': the server has no room for it right now."
        )
        assert signing.view.form.name.text == "Eve"

        free = settings.min_free_disk + 4 * 1024 * 1024
        signing.open_in_place(study)
        assert signing.view.form.name.text == "a" * 1000


def test_an_upload_that_leaves_values_out_names_the_user_s_file(app: _HelloApp) -> None:
    study = HelloMainView().file_data()
    study["views"]["form"]["colour"]["value"] = "Mauve"  # a colour that the app no longer offers
    web = app.create_starlette_app()
    with _Browser(web) as browser:
        browser.get("/")
        (view,) = app.session_views
        open_file = {"trigger": _widget_id(view.file_menu.open_file.renderer)}
        upload = json.dumps(study).encode()
        browser.post("/_composeui/state", files={"file": ("mine.hello", upload)}, data=open_file)

    # not the server's copy, and no advice to save under another name: Save downloads
    assert view.notification.message == (
        "Opened mine.hello, but 1 value no longer fits this version of the app and was left out."
    )


@pytest.mark.parametrize(
    "callback", ["raises", "refuses", "starts a new study", "opens another study"]
)
def test_an_upload_s_study_takes_the_user_s_file_name_unless_loaded_drops_it(
    app: _HelloApp, callback: str, tmp_path: Path
) -> None:
    upload = json.dumps(HelloMainView().file_data()).encode()
    other = tmp_path / "other.hello"
    HelloMainView().save_state(other)
    web = app.create_starlette_app()
    with _Browser(web) as browser:
        browser.get("/")
        (view,) = app.session_views

        def act() -> None:
            if callback == "raises":
                raise RuntimeError
            if callback == "refuses":
                msg = "the results folder is missing"
                raise InvalidStateError(msg)
            if view.state_filepath not in (None, other):  # once
                if callback == "starts a new study":
                    new_study(view, None)
                else:
                    open_study(view, None, other)

        view.loaded.connect(act)
        open_file = {"trigger": _widget_id(view.file_menu.open_file.renderer)}
        raises = callback in ("raises", "refuses")
        with pytest.raises(RuntimeError) if raises else contextlib.nullcontext():
            # the test client raises the server's error
            browser.post(
                "/_composeui/state", files={"file": ("mine.hello", upload)}, data=open_file
            )

    # Save downloads the study as the user's file, not the server's copy; and the study
    # that the callback put in its place as that one
    assert view.notification.message == ""  # open, not refused
    expected = {"starts a new study": None, "opens another study": other}
    assert view.state_filepath == expected.get(callback, Path("mine.hello"))


def test_a_state_file_that_leaves_values_out_warns_each_new_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    study = HelloMainView().file_data()
    study["views"]["form"]["colour"]["value"] = "Mauve"  # a colour that the app no longer offers
    state_file = tmp_path / "mine.hello"
    state_file.write_text(json.dumps(study))
    served: list[Starlette] = []
    monkeypatch.setattr("sys.argv", ["hello", "-f", str(state_file)])
    # the server itself is out of scope: keep the app it would serve
    monkeypatch.setattr(
        "composeui.webcore.webapplication.uvicorn.run",
        lambda app, **_: served.append(app),
    )
    app = _HelloApp()
    app.run()

    with _Browser(served[0]) as browser:
        browser.get("/")

    # opened before the session renders, without the advice all the same: Save downloads
    (view,) = app.session_views
    assert view.notification.message == (
        "Opened mine.hello, but 1 value no longer fits this version of the app and was left out."
    )


def test_a_state_file_opens_in_every_new_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    study = HelloMainView()
    study.form.name.text = "Bob"
    state_file = tmp_path / "study.hello"
    study.save_state(state_file)
    served: list[Starlette] = []
    monkeypatch.setattr("sys.argv", ["hello", "-f", str(state_file)])
    # the server itself is out of scope: keep the app it would serve
    monkeypatch.setattr(
        "composeui.webcore.webapplication.uvicorn.run",
        lambda app, **_: served.append(app),
    )
    app = _HelloApp()

    app.run()

    with _Browser(served[0]) as alice, _Browser(served[0]) as bob:
        pages = [alice.get("/").text, bob.get("/").text]
    assert [view.form.name.text for view in app.session_views] == ["Bob", "Bob"]
    assert all('value="Bob"' in page for page in pages)


@pytest.mark.parametrize("with_study", [False, True])
def test_each_new_session_emits_loaded_once_with_or_without_a_study(
    with_study: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    argv = ["hello"]
    if with_study:
        study = HelloMainView()
        study.form.name.text = "Bob"
        state_file = tmp_path / "study.hello"
        study.save_state(state_file)
        argv += ["-f", str(state_file)]
    monkeypatch.setattr("sys.argv", argv)
    served: list[Starlette] = []
    monkeypatch.setattr(
        "composeui.webcore.webapplication.uvicorn.run",
        lambda app, **_: served.append(app),
    )
    names: list[str] = []

    class LoadedApp(_HelloApp):
        @override
        def setup_session(self, main_view: HelloMainView) -> None:
            super().setup_session(main_view)
            main_view.loaded.connect(lambda: names.append(main_view.form.name.text))

    app = LoadedApp()
    app.run()

    with _Browser(served[0]) as alice, _Browser(served[0]) as bob:
        alice.get("/")
        bob.get("/")
    assert names == (["Bob", "Bob"] if with_study else ["", ""])  # once per session


def test_a_study_with_the_model_s_data_opens_in_every_new_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # an archive of the views' state and the database, not the views' JSON alone
    study = ModelApplication(
        build_main_view=PipeCatalogueMainView,
        build_model=PipeCatalogueModel,
        setup_model=PipeCatalogueMainView.connect_model,
    )
    study.model.study.pipes.add(Pipe("Main line", Material.STEEL, 50.0, 5.0, 6.0))
    study_file = tmp_path / "plant.pipes"
    save_study(study.main_view, study.model, study_file)
    study.model.close()
    served: list[Starlette] = []
    monkeypatch.setattr("sys.argv", ["pipecatalogue", "-f", str(study_file)])
    monkeypatch.setattr(
        "composeui.webcore.webapplication.uvicorn.run",
        lambda app, **_: served.append(app),
    )
    views: list[PipeCatalogueMainView] = []

    class CatalogueApp(WebModelApplication[PipeCatalogueMainView, PipeCatalogueModel]):
        @override
        def setup_session(self, main_view: PipeCatalogueMainView) -> None:
            views.append(main_view)

    app = CatalogueApp(
        build_main_view=PipeCatalogueMainView,
        build_model=PipeCatalogueModel,
        setup_model=PipeCatalogueMainView.connect_model,
    )

    app.run()

    with _Browser(served[0]) as alice, _Browser(served[0]) as bob:
        pages = [alice.get("/").text, bob.get("/").text]
    assert [[pipe.name for pipe in view.catalogue.browser.pipes.items] for view in views] == [
        ["Main line"],
        ["Main line"],
    ]
    assert all("Main line" in page for page in pages)


@define_view
class _GreetedMainView(HelloMainView):
    """The hello app, greeting a name of its own command-line option."""

    @override
    @classmethod
    def add_arguments(cls, parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--greet", metavar="NAME")

    @override
    def apply_arguments(self, args: argparse.Namespace) -> None:
        if args.greet is not None:
            self.form.name.text = args.greet


def test_an_app_s_own_options_apply_to_every_new_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    served: list[Starlette] = []
    monkeypatch.setattr("sys.argv", ["hello", "--greet", "Ada", "--port", "8001"])
    monkeypatch.setattr(
        "composeui.webcore.webapplication.uvicorn.run",
        lambda app, **_: served.append(app),
    )
    views: list[_GreetedMainView] = []

    class GreetedApp(WebApplication[_GreetedMainView]):
        @override
        def setup_session(self, main_view: _GreetedMainView) -> None:
            views.append(main_view)

    GreetedApp(build_main_view=_GreetedMainView).run()

    with _Browser(served[0]) as alice, _Browser(served[0]) as bob:
        pages = [alice.get("/").text, bob.get("/").text]
    assert [view.form.name.text for view in views] == ["Ada", "Ada"]
    assert all('value="Ada"' in page for page in pages)


def test_an_app_shows_the_results_of_its_load_after_the_first_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pl = pytest.importorskip("polars")
    from examples.earthquakes import (  # noqa: PLC0415 (optional example dependency)
        application,
        dashboard,
    )

    served: list[Starlette] = []
    views: list[application.EarthquakesApplication] = []
    release, finished = threading.Event(), threading.Event()
    read = application.read_earthquakes

    def read_after_render(job: Job[Any]) -> Any:
        assert release.wait(20)
        return read(job)

    def setup(
        view: application.EarthquakesApplication, model: application.EarthquakesModel
    ) -> None:
        view.connect_model(model)
        views.append(view)
        view.jobs.running_changed.connect(lambda running: None if running else finished.set())

    monkeypatch.setattr(application, "read_earthquakes", read_after_render)
    monkeypatch.setattr(sys, "argv", ["earthquakes"])
    monkeypatch.setattr(
        "composeui.webcore.webapplication.uvicorn.run", lambda app, **_: served.append(app)
    )
    WebModelApplication(
        build_main_view=application.EarthquakesApplication,
        build_model=application.EarthquakesModel,
        setup_model=setup,
    ).run()
    sample = pl.read_parquet(dashboard.SAMPLE)
    latest = sample["Place"][-1]  # the first row of the table

    with _Browser(served[0]) as client:
        try:
            assert "Loading the catalogue" in client.get("/").text
        finally:
            release.set()
        assert finished.wait(20)
        updates = client.get("/_composeui/jobs").text
        assert "Strongest magnitude" in updates
        assert f"{sample.height:,}" in updates  # the count of events loaded
        page = client.get("/overview").text
        (view,) = views
        table = _element(page, _widget_id(view.pages.overview.table.renderer))
        assert latest in table.text
        status = _element(page, _widget_id(view.status.renderer))
        assert "hidden" in status.attributes


def test_a_web_server_that_stops_stops_the_programs_that_jobs_run(app: _HelloApp) -> None:
    # uvicorn ends on SIGTERM by sending it again once stopped: Python's exit can't stop them
    main_view = MainView()
    started = threading.Event()
    exit_codes: list[int] = []

    def work(job: Job[int]) -> int:
        sleeper = "print('ready', flush=True); import time; time.sleep(60)"
        return job.run_program([sys.executable, "-c", sleeper], on_output=lambda _: started.set())

    main_view.jobs.start(work).finished.connect(exit_codes.append)
    try:
        with _Browser(app.create_starlette_app()):
            assert started.wait(20)
        # the program stopped, its job ends on its own: it would sleep 60 s
        main_view.jobs.wait(timeout=20)
    finally:
        main_view.jobs.cancel()
        main_view.jobs.wait(timeout=20)

    (exit_code,) = exit_codes
    assert exit_code != 0


def test_a_web_server_that_stops_interrupts_a_closed_session_s_write_once_it_waited(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # uvicorn ends on SIGTERM by sending it again once stopped: the write would be cut there
    monkeypatch.setattr("composeui.core.sqlitemodel.EXIT_WAIT_SECONDS", 0.05)
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))  # where the session's database goes
    sessions: list[tuple[HelloMainView, _SignedGuestbook]] = []
    running, stop, ended = threading.Event(), threading.Event(), threading.Event()
    errors: list[str] = []

    def started() -> int:
        running.set()
        return 1

    def count(_job: Job[None]) -> None:
        try:
            with sessions[0][1].study.signatures.connection() as db:
                db.create_function("started", 0, started)
                db.create_function("going", 0, lambda: not stop.is_set())
                # endless, unless interrupted: the test's end stops it too
                db.execute(
                    "WITH RECURSIVE n(i) AS (SELECT started() UNION ALL"
                    " SELECT i + 1 FROM n WHERE going()) SELECT count(*) FROM n"
                ).fetchone()
        except sqlite3.OperationalError as error:
            errors.append(str(error))
        finally:
            ended.set()

    app = WebModelApplication(
        build_main_view=HelloMainView,
        build_model=_SignedGuestbook,
        setup_model=lambda main_view, model: sessions.append((main_view, model)),
    )
    try:
        with _Browser(app.create_starlette_app()) as browser:
            browser.get("/")
            sessions[0][0].jobs.start(count)
            assert running.wait(20)
        # closed under its write, the database's file stayed as long as the write went on
        assert list(tmp_path.rglob("composeui-*.sqlite*")) == []
    finally:
        stop.set()
        ended.wait(20)  # a web session's jobs have no `Jobs.wait`

    assert errors == ["interrupted"]


class _ShapesApp(WebApplication[TranslatedMainView]):
    def __init__(self) -> None:
        super().__init__(build_main_view=TranslatedMainView)
        self.session_views: list[TranslatedMainView] = []

    @override
    def setup_session(self, main_view: TranslatedMainView) -> None:
        self.session_views.append(main_view)


def test_every_session_shows_the_language_asked_on_the_command_line(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    served: list[Starlette] = []
    monkeypatch.setattr("sys.argv", ["shapes", "--language", "fr"])
    monkeypatch.setattr(
        "composeui.webcore.webapplication.uvicorn.run",
        lambda app, **_: served.append(app),
    )
    app = _ShapesApp()

    app.run()

    with _Browser(served[0]) as client:
        page = client.get("/").text
    view = app.session_views[0]
    assert '<html lang="fr">' in page
    size = _element(page, _field_id(view.shape.size))
    assert [attributes["value"] for tag, attributes in size.descendants if tag == "option"] == [
        "SMALL",
        "LARGE",
    ]
    assert size.text == "PetiteGrande"
    assert _selected(size) == ["LARGE"]
    assert _element(page, _widget_id(_part(view.shape.size, "label"))).text == (
        "Taille de la forme"
    )

    # back to the text as written, e.g. from a language menu
    with collect_dirty() as dirty:
        view.set_language("en")

    combobox = _part(view.shape.size, "field")
    assert combobox.widget_id in dirty
    assert "Large</option>" in combobox.to_html()
    assert view.shape.size.value is Size.LARGE


@pytest.mark.parametrize(
    ("app_setting", "operator_setting", "is_taken"),
    [(True, "on", True), (False, "on", False), (True, "off", False)],
)
def test_a_web_app_refuses_regular_expressions_when_it_or_its_operator_says_so(
    monkeypatch: pytest.MonkeyPatch, operator_setting: str, *, app_setting: bool, is_taken: bool
) -> None:
    monkeypatch.setenv("COMPOSEUI_FILTER_PATTERNS", operator_setting)

    rooms = WebApplication(
        build_main_view=SortedRoomsMainView, settings=WebSettings(filter_patterns=app_setting)
    ).main_view.rooms
    assert rooms.filter_takes_pattern(0) is is_taken
    assert (rooms.filter_error(0, "/^k/") is None) is is_taken


@pytest.mark.parametrize(
    ("options", "settings", "error"),
    [
        (["--local", "--host", "10.0.0.7"], WebSettings(), "--host 10.0.0.7 serves other"),
        # a name isn't looked up: it may lead to another computer's address
        (["--local", "--host", "mypc.lan"], WebSettings(), "--host mypc.lan serves other"),
        (
            ["--host", "192.168.1.5"],
            WebSettings(client=ClientCapabilities.local()),
            "--host 192.168.1.5 serves other",
        ),
        # the parser takes it, but too late for the main view already built
        (["--loc"], WebSettings(), "write --local in full"),
    ],
    ids=["local-option", "name", "local-settings", "abbreviated"],
)
def test_a_server_of_one_user_refuses_what_would_serve_others(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    options: list[str],
    settings: WebSettings,
    error: str,
) -> None:
    """Other computers would reach a server that opens paths and takes files of any size."""
    monkeypatch.setattr("composeui.core.client._Current.capabilities", None)  # restored after
    monkeypatch.setattr("sys.argv", ["hello", *options])
    served: list[object] = []
    monkeypatch.setattr(
        "composeui.webcore.webapplication.uvicorn.run", lambda *args, **_: served.append(args)
    )

    with pytest.raises(SystemExit):
        WebApplication(build_main_view=HelloMainView, settings=settings).run()

    assert error in capsys.readouterr().err
    assert served == []


@pytest.mark.parametrize(
    ("settings", "variable"),
    [
        (WebSettings(user_header="Remote-User"), ""),
        (WebSettings(allowed_hosts=("app.example.org",)), ""),
        (WebSettings(), "app.example.org"),
    ],
    ids=["login-proxy", "allowed-hosts", "allowed-hosts-variable"],
)
def test_a_server_of_one_user_refuses_the_settings_of_a_server_behind_a_proxy(
    monkeypatch: pytest.MonkeyPatch, settings: WebSettings, variable: str
) -> None:
    """Refused as the app is built: it may be served without `run`, by its Starlette app."""
    monkeypatch.setattr("composeui.core.client._Current.capabilities", None)  # restored after
    monkeypatch.setattr("sys.argv", ["hello", "--local"])
    monkeypatch.setenv("COMPOSEUI_ALLOWED_HOSTS", variable)

    with pytest.raises(ValueError, match="a server of one user"):
        WebApplication(build_main_view=HelloMainView, settings=settings)


@pytest.mark.parametrize("host", ["127.0.0.1", "127.0.0.2", "::1", "localhost", "LOCALHOST."])
def test_a_server_of_one_user_serves_this_computer(
    monkeypatch: pytest.MonkeyPatch, host: str
) -> None:
    monkeypatch.setattr("composeui.core.client._Current.capabilities", None)  # restored after
    monkeypatch.setattr("sys.argv", ["hello", "--local", "--host", host])
    hosts: list[str] = []

    def serve(_: object, **server: str) -> None:
        hosts.append(server["host"])

    monkeypatch.setattr("composeui.webcore.webapplication.uvicorn.run", serve)

    WebApplication(build_main_view=HelloMainView).run()

    assert hosts == [host]


def test_a_web_app_refuses_a_subclass_that_sets_a_setting_as_a_class_variable() -> None:
    """A setting that moved to `WebSettings` stops the app, rather than being ignored."""
    with pytest.raises(
        TypeError, match=r"PublicApp sets filter_patterns, which moved to WebSettings"
    ):

        class PublicApp(WebApplication[SortedRoomsMainView]):
            filter_patterns = False


class _LoggedModel(Model):
    """A session's model that logs its close, and then fails to."""

    def __init__(self, events: list[str]) -> None:
        self._events = events

    @override
    def close(self) -> None:
        self._events.append("session closed")
        msg = "the model can't close"
        raise OSError(msg)


@service
def _greeter(_context: ServiceContext) -> Iterator[str]:
    yield "hello"


class _GreeterApp(WebApplication[HelloMainView]):
    """An app whose sessions ask its service as they open."""

    def __init__(self) -> None:
        super().__init__(build_main_view=HelloMainView, services=[_greeter])
        self.answers: list[str] = []

    @override
    def setup_session(self, main_view: HelloMainView) -> None:
        job: Job[str, None] = main_view.jobs.start(lambda job: _greeter.call(job, str.upper))
        job.finished.connect(self.answers.append)


@service
def _broken(_context: ServiceContext) -> Iterator[str]:
    msg = "no route to the station"
    raise OSError(msg)
    yield "never"


def test_a_server_whose_service_fails_logs_it_and_stops_without_raising(
    caplog: pytest.LogCaptureFixture,
) -> None:
    app = WebApplication(build_main_view=HelloMainView, services=[_broken])

    with caplog.at_level(logging.ERROR, logger="COMPOSEUI"), _Browser(app.create_starlette_app()):
        deadline = time.monotonic() + 10
        while "can't start" not in caplog.text and time.monotonic() < deadline:
            time.sleep(0.01)  # until its thread logs the failed setup

    assert "The service _broken can't start" in caplog.text  # and the server's stop didn't raise


def test_a_second_server_of_the_app_refused_leaves_the_first_one_s_service_running() -> None:
    app = _GreeterApp()
    first, second = app.create_starlette_app(), app.create_starlette_app()

    with _Browser(first) as browser:
        # its services are the app's, which the first server runs
        with pytest.raises(RuntimeError, match="already run"), _Browser(second):
            pass
        browser.get("/")
        deadline = time.monotonic() + 10
        while len(app.answers) == 0 and time.monotonic() < deadline:  # its session's job ends
            browser.get("/_composeui/jobs")

    assert app.answers == ["HELLO"]


def test_a_server_s_sessions_share_its_service_which_stops_after_them_and_starts_again() -> None:
    events: list[str] = []

    @service
    def greeter(_context: ServiceContext) -> Iterator[str]:
        events.append("service opened")
        yield "hello"
        events.append("service closed")

    views: list[HelloMainView] = []

    def setup(main_view: HelloMainView, _model: Model) -> None:
        views.append(main_view)
        job: Job[str, None] = main_view.jobs.start(lambda job: greeter.call(job, str.upper))
        job.finished.connect(events.append)

    app = WebModelApplication(
        build_main_view=HelloMainView,
        build_model=lambda: _LoggedModel(events),
        setup_model=setup,
        services=[greeter],
    )
    web = app.create_starlette_app()

    def serve(sessions: int) -> None:
        with _Browser(web) as first:  # the server runs while it is open
            for browser in [first, *(_Browser(web) for _ in range(sessions - 1))]:
                browser.get("/")
                answers = len(views)
                deadline = time.monotonic() + 10
                while events.count("HELLO") < answers and time.monotonic() < deadline:
                    browser.get("/_composeui/jobs")  # until its session's job ends

    with pytest.raises(OSError, match="can't close"):  # what the stop of a session raises
        serve(sessions=1)
    first_run = events.copy()
    events.clear()
    views.clear()
    with pytest.raises(OSError, match="can't close"):
        serve(sessions=2)

    assert first_run == ["service opened", "HELLO", "session closed", "service closed"]
    assert events[:3] == ["service opened", "HELLO", "HELLO"]
    assert events[-1] == "service closed"


@pytest.mark.parametrize("name", ["max_upload_size", "max_study_size", "min_free_disk"])
@pytest.mark.parametrize("value", [None, -1])
def test_the_web_settings_refuse_a_limit_that_limits_nothing(name: str, value: int | None) -> None:
    limits: dict[str, Any] = {name: value}
    with pytest.raises((TypeError, ValueError), match=name):
        WebSettings(**limits)
