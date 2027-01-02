"""Tests of the web sessions: their life, their expiry, and their storage while idle."""

from __future__ import annotations

import contextlib
import errno
import itertools
import json
import logging
import math
import re
import sys
import threading
import time
import types
from concurrent.futures import ThreadPoolExecutor
from html import unescape
from typing import TYPE_CHECKING, Any, Optional, Protocol, cast
from unittest import mock

import pytest
from typing_extensions import override

pytest.importorskip("starlette")
# Starlette's test client: httpx2, which needs Python 3.11, or httpx before it
pytest.importorskip("httpx2" if sys.version_info >= (3, 11) else "httpx")

import attrs
from attrs import Factory
from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import (
    Bundle,
    RuleBasedStateMachine,
    invariant,
    multiple,
    rule,
)
from starlette.testclient import TestClient

from composeui.core._views.base import made_signals, set_references
from composeui.core.application import WebSettings
from composeui.core.model import Model
from composeui.core.sqlitemodel import DatabaseModel, SqliteDatabase, SqliteTable, shared, table
from composeui.core.study import UNSAVABLE_MESSAGE
from composeui.core.view import (
    ConsoleView,
    DialogView,
    FileUploadView,
    FormIntInputView,
    InputView,
    LabelView,
    ListSource,
    ListView,
    MainView,
    PageView,
    Router,
    SourceTableView,
    UploadedFile,
    VerticalView,
    View,
    child,
    define_view,
)
from composeui.webcore import session as session_module
from composeui.webcore import webapplication
from composeui.webcore.page import (
    FOLLOW_POLL_MS,
    RELOADED_HEADER,
    SESSION_TAG_FIELD,
    SESSION_TAG_HEADER,
    TAB_HEADER,
    ReloadReason,
    jobs_poller,
)
from composeui.webcore.rendertarget import PageLock, call_in_session
from composeui.webcore.session import (
    Hibernation,
    SessionEndedError,
    SessionFolder,
    SessionStore,
    WebSession,
)
from composeui.webcore.sessionfolder import FolderInUseError
from composeui.webcore.webapplication import (
    MAX_COOKIE_AGE,
    WebApplication,
    WebModelApplication,
)
from composeui.webcore.webrenderer import UnsupportedEventError
from tests.console import RunMainView
from tests.datafiles import DataFileMainView
from tests.hello import HelloMainView, NameRowView
from tests.leftpages import LeftPagesMainView
from tests.pages import PagesMainView

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Mapping
    from pathlib import Path

    if sys.version_info >= (3, 11):
        import httpx2 as httpx
    else:
        import httpx
    from markupsafe import Markup
    from starlette.applications import Starlette

    from composeui.core.jobs import Job, Jobs
    from composeui.core.registry import RendererType

from tests.webcore.support import (
    _MAIN_VIEW_TYPES,
    LOCAL_SERVER,
    _action_id,
    _Browser,
    _Clock,
    _count,
    _element,
    _field_id,
    _find,
    _HelloApp,
    _Note,
    _open_tab,
    _page_tag,
    _part,
    _pick_file,
    _session_of,
    _swapped,
    _type_name,
    _widget_id,
)


def test_a_closed_session_runs_none_of_its_jobs_callbacks() -> None:
    main_view = DataFileMainView()
    session = WebSession(main_view)
    started, release, threads = threading.Event(), threading.Event(), list[threading.Thread]()
    called: list[object] = []

    def work(job: Job[None, int]) -> None:
        threads.append(threading.current_thread())
        started.set()
        assert release.wait(30)
        job.report_progress(1)
        job.call_on_main_thread(lambda: called.append("handed over"))

    job = main_view.jobs.start(work)
    job.progress.connect(called.append)
    job.finished.connect(lambda _result: called.append("finished"))
    job.failed.connect(called.append)
    assert started.wait(30)  # running, not only started: a busy runner starts the thread late
    session.close()
    release.set()
    threads[0].join(30)

    assert not threads[0].is_alive()
    assert called == []


@define_view
class _OwnerColumn(VerticalView):
    owner: InputView = Factory(InputView)


@define_view
class _ProjectPage(PageView):
    route = "project"
    page_title = "Project"

    name: InputView = Factory(InputView)
    project: LabelView = Factory(LabelView)
    owner: _OwnerColumn = Factory(_OwnerColumn)


@define_view
class _BannerColumn(VerticalView):
    """A banner of the app, after views that the window and the first page show too."""

    note: InputView = Factory(InputView)
    heading: Optional[LabelView] = None
    project: Optional[LabelView] = None
    owner: Optional[_OwnerColumn] = None
    banner: Optional[LabelView] = None


@define_view
class _BannerPage(PageView):
    route = "banner"
    page_title = "Banner"

    name: InputView = Factory(InputView)
    confirm: DialogView = child(DialogView, title="Confirm", text="Sure?")
    column: _BannerColumn = Factory(_BannerColumn)


@define_view
class _BannerRouter(Router):
    project: _ProjectPage = Factory(_ProjectPage)
    banner: _BannerPage = Factory(_BannerPage)


@define_view
class _BannerMainView(MainView):
    app_title = "Banner"
    extension = ".banner"

    heading: LabelView = Factory(LabelView)
    router: _BannerRouter = Factory(_BannerRouter)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        project, column = self.router.project, self.router.banner.column
        column.heading, column.project = self.heading, project.project
        column.owner = project.owner
        project.name.text_changed.connect(self._show_name)

    def _show_name(self, name: str) -> None:
        self.heading.text = f"Heading {name}"
        self.router.project.project.text = f"Project {name}"
        self.router.project.owner.owner.text = f"Owner {name}"


@define_view
class _HeadedMainView(MainView):
    app_title = "Headed"
    extension = ".headed"

    banner: Optional[LabelView] = None


def test_a_session_refuses_a_view_that_another_one_shows() -> None:
    banner = LabelView(text="Maintenance tonight")
    first = WebSession(_HeadedMainView(banner=banner))

    with pytest.raises(ValueError, match="A LabelView is shown in another web session"):
        WebSession(_HeadedMainView(banner=banner))

    first.close()


def test_a_page_with_a_view_of_another_session_stays_not_built() -> None:
    banner = LabelView(text="Maintenance tonight")
    other = WebSession(_HeadedMainView(banner=banner))
    main_view = _BannerMainView()
    router, page = main_view.router, main_view.router.banner
    page.column.banner = banner
    session = WebSession(main_view)
    renderers = dict(session.renderers)

    for _try in range(2):  # the page shown again raises again, not half a page
        with pytest.raises(ValueError, match="A LabelView is shown in another web session"):
            router.navigate("banner")

        assert session.renderers == renderers
        assert (page.name.renderer, page.column.note.renderer) == (None, None)
    page.confirm.open()  # the dialogs of a page not built open whatever page is shown
    assert "Sure?" in session.page_html()
    # the first page goes on, with the views that the other page holds too
    name_id = _widget_id(router.project.name.renderer)
    answer = session.handle_event(name_id, "change", {"value": "A"})
    assert answer is not None
    assert all(text in answer[0] for text in ("Heading A", "Project A", "Owner A"))

    router.project.is_enabled = False
    owner_id = _widget_id(router.project.owner.owner.renderer)
    with pytest.raises(UnsupportedEventError):  # still disabled with its page
        session.handle_event(owner_id, "change", {"value": "B"})

    page.column.banner = LabelView(text="Maintenance over")
    router.navigate("banner")
    assert "Maintenance over" in session.page_html()
    other.close()
    session.close()


def _left_pages_app(kept_pages: int | None = 2) -> tuple[Starlette, list[LeftPagesMainView]]:
    """Get a server that frees the widgets of the pages left, and each session's main view."""
    views: list[LeftPagesMainView] = []

    class LeftPagesApp(WebApplication[LeftPagesMainView]):
        @override
        def setup_session(self, main_view: LeftPagesMainView) -> None:
            views.append(main_view)

    settings = WebSettings(kept_pages=kept_pages)
    app = LeftPagesApp(build_main_view=LeftPagesMainView, settings=settings)
    return app.create_starlette_app(), views


def _built(router: Router) -> list[str]:
    """Get the routes of the pages whose widgets the session holds."""
    return [page.route for page in router.pages if page.content_views[0].renderer is not None]


def test_a_session_keeps_the_widgets_of_the_last_pages_shown() -> None:
    main_view = LeftPagesMainView()
    router = main_view.router
    session = WebSession(main_view, kept_pages=3)
    main_view.router.pipe.name.text = "Feed"
    built = []

    for route in ("pump", "inner", "help", "pump", "about"):
        assert session.open_route(route)
        session.page_html()
        built.append(_built(router))

    assert built == [
        ["pipe", "pump"],
        ["pipe", "pump", "inner"],
        ["pump", "inner", "help"],
        ["pump", "inner", "help"],  # shown again: the last of the three
        ["pump", "help", "about"],
    ]
    # no widget of the pages freed stays in the session
    freed = [view for page in (router.pipe, router.inner) for view in page.content_views]
    held = {id(renderer._view) for renderer in session.renderers.values()}  # noqa: SLF001 (what each shows)
    assert not any(id(view) in held for view in freed)
    assert session.open_route("pipe")
    assert 'value="Feed"' in session.page_html()  # the views are as they were
    session.close()


def test_a_session_keeps_every_page_without_a_limit() -> None:
    main_view = LeftPagesMainView()
    session = WebSession(main_view, kept_pages=None)

    for route in ("pump", "inner", "help", "about"):
        assert session.open_route(route)
        session.page_html()

    assert _built(main_view.router) == ["pipe", "pump", "inner", "help", "about"]
    session.close()


def test_a_server_frees_the_pages_past_its_settings() -> None:
    web, views = _left_pages_app(kept_pages=2)
    with _Browser(web) as client:
        for route in ("pipe", "pump", "help"):
            client.get(f"/{route}")

        assert _built(views[0].router) == ["pump", "help"]


@pytest.mark.parametrize("kept_pages", [1, 0, -1])
def test_a_server_keeps_the_page_shown_and_the_one_left_at_least(kept_pages: int) -> None:
    with pytest.raises(ValueError, match=f"kept_pages={kept_pages} is below 2"):
        WebSettings(kept_pages=kept_pages)


def test_the_page_that_the_browser_shows_acts_until_it_gets_another() -> None:
    """A click whose callback goes through pages: posts of the page clicked are on their way."""
    main_view = LeftPagesMainView()
    router = main_view.router
    session = WebSession(main_view, kept_pages=2)
    session.page_html()

    def go_on(_text: str) -> None:
        router.navigate("pump")
        router.navigate("help")

    router.pipe.name.text_changed.connect(go_on)
    name_id = _widget_id(router.pipe.name.renderer)
    session.handle_event(name_id, "change", {"value": "Feed"})
    assert _built(router) == ["pipe", "pump", "help"]

    length_id = _field_id(router.pipe.length)
    answer = session.handle_event(length_id, "change", {"value": "12"})

    assert answer is not None
    assert router.pipe.length.text == "12"
    assert _built(router) == ["pump", "help"]  # the browser now shows the help
    session.close()


@pytest.mark.parametrize("asked", ["poll", "fragment"])
def test_the_page_that_a_job_brought_acts_until_the_browser_gets_another(asked: str) -> None:
    """A job's callback navigates: its page comes with the next answer, whatever asked for it."""
    main_view = LeftPagesMainView()
    router = main_view.router
    session = WebSession(main_view, kept_pages=2)
    session.page_html()
    call_in_session(session, lambda: router.navigate("pump"))
    if asked == "poll":
        session.poll_jobs()
    else:  # a status bar whose message timed out
        session.fragment(_widget_id(main_view.status_bar.renderer))

    def go_on(_text: str) -> None:
        router.navigate("help")
        router.navigate("about")

    first, second = router.pump.slots.first, router.pump.slots.second
    assert first is not None
    assert second is not None
    second_id = _widget_id(second.renderer)
    first.text_changed.connect(go_on)
    session.handle_event(_widget_id(first.renderer), "change", {"value": "Feed"})

    session.handle_event(second_id, "change", {"value": "12"})  # on its way as the answer left

    assert second.text == "12"
    session.close()


def test_the_pages_left_stay_while_an_upload_to_one_arrives() -> None:
    main_view = LeftPagesMainView()
    router, photo = main_view.router, main_view.router.pipe.photo
    session = WebSession(main_view, kept_pages=2)
    photo_id = _widget_id(photo.renderer)
    arriving, release = threading.Event(), threading.Event()

    def upload() -> None:
        with session.held():  # as its route does, until its body arrived
            arriving.set()
            assert release.wait(30)
            _pick_file(session, photo_id, "photo.txt", b"photo")

    uploading = threading.Thread(target=upload)
    uploading.start()
    try:
        assert arriving.wait(30)
        for route in ("pump", "help", "about"):
            with session.held():  # a request of its own, which frees them alone
                assert session.open_route(route)
                session.page_html()
        assert _built(router) == ["pipe", "pump", "help", "about"]
    finally:
        release.set()
        uploading.join(30)

    assert photo.file is not None
    assert photo.file.name == "photo.txt"
    assert _built(router) == ["help", "about"]  # freed as the upload's own answer went out
    session.close()


def test_a_post_to_a_page_freed_reloads_its_tab() -> None:
    """A second tab of the session shows a page that the first one left."""
    web, views = _left_pages_app()
    with _Browser(web) as client:
        client.get("/pipe")
        router = views[0].router
        name_id, photo_id, readings_id, unbuilt = (
            _widget_id(router.pipe.name.renderer),
            _widget_id(router.pipe.photo.renderer),
            _widget_id(router.pipe.readings.renderer),
            "cui-100000-input",
        )
        for route in ("pump", "help"):
            client.get(f"/{route}")
        assert _built(router) == ["pump", "help"]

        event = client.post(f"/_composeui/widget/{name_id}", data={"event": "change", "value": "A"})
        fragment = client.get(f"/_composeui/widget/{name_id}")
        upload = client.post(f"/_composeui/widget/{photo_id}/file", files={"file": ("a.txt", b"a")})
        several = client.post(
            f"/_composeui/widget/{photo_id}/file",
            files=[("file", ("a.txt", b"a")), ("file", ("b.txt", b"b"))],
        )
        refused = client.post(
            f"/_composeui/widget/{photo_id}/file", files={"too_large": (None, "a.txt")}
        )
        for answer in (event, fragment, upload, several, refused):
            assert answer.headers["hx-refresh"] == "true"
            assert answer.headers[RELOADED_HEADER] == ReloadReason.OUTDATED.value
        assert router.pipe.name.text == ""
        # a link, which htmx doesn't follow, and an id that the session never gave
        assert client.get(f"/_composeui/widget/{readings_id}/csv").status_code == 404
        assert client.post(f"/_composeui/widget/{unbuilt}", data={"event": "x"}).status_code == 404


@pytest.mark.parametrize("number", ["abc", "", "-1", "1_0", "\u0661\u0660", "0", "9" * 5000])
def test_a_widget_id_that_no_session_gives_names_none(number: str) -> None:
    main_view = LeftPagesMainView()
    session = WebSession(main_view, kept_pages=2)
    for route in ("pump", "help"):
        session.open_route(route)
        session.page_html()

    assert session.handle_event(f"cui-{number}-input", "change", {"value": "A"}) is None
    session.close()


def test_a_save_action_of_a_page_freed_says_that_nothing_was_saved() -> None:
    main_view = LeftPagesMainView()
    session = WebSession(main_view, kept_pages=2)
    name_id = _widget_id(main_view.router.pipe.name.renderer)
    for route in ("pump", "help"):
        session.open_route(route)
        session.page_html()

    assert not session.trigger_save(name_id)

    assert "wasn't saved" in main_view.notification.message
    session.close()


def test_a_job_of_the_app_s_build_ends_only_once_its_session_is_built(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    main_view = HelloMainView()
    release, ended = threading.Event(), threading.Event()
    job = main_view.jobs.start(lambda _job: release.wait(30))
    job.finished.connect(lambda _result: ended.set())
    ended_early: list[bool] = []

    def read_as_the_job_ends(jobs: Jobs, *, oob: bool = False) -> Markup:
        release.set()
        # it can't: its end changes the running jobs, which the poller reads
        ended_early.append(ended.wait(0.5))
        return jobs_poller(jobs, oob=oob)

    monkeypatch.setattr("composeui.webcore.session.jobs_poller", read_as_the_job_ends)
    try:
        WebSession(main_view)
    finally:
        release.set()

    assert ended_early == [False]
    assert ended.wait(30)


def test_a_closed_session_starts_no_run_of_its_repeating_task(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    main_view = DataFileMainView()
    session = WebSession(main_view)
    jobs = main_view.jobs
    runs: list[int] = []
    posted, release, delivered = threading.Event(), threading.Event(), threading.Event()
    post = jobs._post  # noqa: SLF001 (held, then let through, as a busy session's lock would)

    def held(callback: Callable[[], None]) -> None:
        posted.set()
        assert release.wait(30)
        post(callback)
        delivered.set()

    monkeypatch.setattr(jobs, "_post", held)
    task = jobs.task(lambda _job: runs.append(1), every=0.01)
    try:
        with session.lock:
            task.start()
        assert posted.wait(30)  # the next run is on its way to the session
        heard: list[bool] = []
        task.changed.connect(lambda: heard.append(True))
        session.close()
    finally:
        release.set()
    assert delivered.wait(30)

    assert runs == [1]
    assert not task.is_running
    assert heard == []  # the app's code runs in no other session's request


class _Guestbook(Model):
    def __init__(self) -> None:
        self.names: list[str] = []


class _ClosedGuestbook(_Guestbook):
    def __init__(self) -> None:
        super().__init__()
        self.is_closed = False

    @override
    def close(self) -> None:
        self.is_closed = True


def test_a_session_s_model_closes_with_it() -> None:
    models: list[_ClosedGuestbook] = []
    views: list[HelloMainView] = []

    class GuestbookApp(WebModelApplication[HelloMainView, _ClosedGuestbook]):
        @override
        def setup_session(self, main_view: HelloMainView) -> None:
            views.append(main_view)

    def build_model() -> _ClosedGuestbook:
        models.append(_ClosedGuestbook())
        return models[-1]

    app = GuestbookApp(build_main_view=HelloMainView, build_model=build_model)
    with _Browser(app.create_starlette_app()) as browser:
        browser.get("/")
        (view,) = views
        session_model = models[-1]
        exit_id = _action_id(view.file_menu.exit_app)
        browser.post(f"/_composeui/widget/{exit_id}", data={"event": "triggered"})

    assert session_model.is_closed


class _Signatures(SqliteTable):
    create = "CREATE TABLE signature(name TEXT NOT NULL);"

    def add(self, name: str) -> None:
        with self.connection() as db:
            db.execute("INSERT INTO signature VALUES (?)", (name,))

    def names(self) -> list[str]:
        return self.fetch_column("SELECT name FROM signature ORDER BY rowid")


class _SharedBook(SqliteDatabase):
    signatures = table(_Signatures)


class _SharedGuestbook(DatabaseModel):
    book: _SharedBook


def _guestbook_server() -> tuple[Starlette, list[HelloMainView]]:
    """Get a server whose sessions sign a shared book, and each session's main view."""
    views: list[HelloMainView] = []

    # a database of its own: the process keeps one per class, with its rows, past the test
    class OwnBook(_SharedBook):
        pass

    class Guestbook(_SharedGuestbook):
        book = shared(OwnBook)

    class GuestbookApp(WebModelApplication[HelloMainView, _SharedGuestbook]):
        @override
        def setup_session(self, main_view: HelloMainView) -> None:
            views.append(main_view)

    def show_signatures(main_view: HelloMainView, model: _SharedGuestbook) -> None:
        def show() -> None:
            main_view.summary.text = ", ".join(model.book.signatures.names())

        model.book.signatures.changed.connect(show)

    app = GuestbookApp(
        build_main_view=HelloMainView, build_model=Guestbook, setup_model=show_signatures
    )
    name = app.main_view.form.name

    @app.connect(view=name, signals=[name.editing_finished])
    def sign(*, view: NameRowView, model: _SharedGuestbook) -> None:
        model.book.signatures.add(view.text)

    return app.create_starlette_app(), views


def test_a_browser_s_write_to_a_shared_database_shows_in_another_s_page_as_it_follows() -> None:
    web, views = _guestbook_server()
    with _Browser(web) as alice, _Browser(web) as bob:
        alice.get("/")
        poller = _element(bob.get("/").text, "cui-jobs").attributes
        alice_view, bob_view = views
        shown = bob_view.summary.text

        field_id = _field_id(alice_view.form.name)
        alice.post(f"/_composeui/widget/{field_id}", data={"value": "Alice", "event": "change"})
        assert bob_view.summary.text == shown  # the write ran no code of bob's session

        # what bob's page asks for, every FOLLOW_POLL_MS, with no job running
        assert poller["hx-trigger"] == f"load delay:{FOLLOW_POLL_MS}ms"
        polled = bob.get(str(poller["hx-get"])).text
        assert _swapped(polled, _widget_id(bob_view.summary.renderer)).text == "Alice"
        assert _element(polled, "cui-jobs").attributes["hx-get"] == poller["hx-get"]  # on


def test_a_browser_s_write_to_a_shared_database_shows_in_another_s_next_event() -> None:
    web, views = _guestbook_server()
    with _Browser(web) as alice, _Browser(web) as bob:
        alice.get("/")
        bob.get("/")
        alice_view, bob_view = views
        field_id = _field_id(alice_view.form.name)
        alice.post(f"/_composeui/widget/{field_id}", data={"value": "Alice", "event": "change"})

        # bob picks a style, which writes nothing: its answer has the write, before any poll
        style_id = _field_id(bob_view.form.style)
        answer = bob.post(
            f"/_composeui/widget/{style_id}", data={style_id: "FORMAL", "event": "change"}
        ).text
        assert _swapped(answer, _widget_id(bob_view.summary.renderer)).text == "Alice"


def test_a_browser_s_write_to_a_shared_database_shows_in_another_s_page_loaded_again() -> None:
    web, views = _guestbook_server()
    with _Browser(web) as alice, _Browser(web) as bob:
        alice.get("/")
        bob.get("/")
        alice_view, bob_view = views
        field_id = _field_id(alice_view.form.name)
        alice.post(f"/_composeui/widget/{field_id}", data={"value": "Alice", "event": "change"})

        page = bob.get("/").text  # e.g. bob's reload: the page shows what changed since
        assert _element(page, _widget_id(bob_view.summary.renderer)).text == "Alice"


@define_view
class _WatchedHelloMainView(HelloMainView):
    """A main view whose page users watch, if `watched`: its session stays while it follows."""

    watched: bool = attrs.field()

    @override
    def build_initial_view(self) -> _WatchedHelloMainView:
        return _WatchedHelloMainView(watched=self.watched)

    @override
    def keeps_live(self) -> bool:
        return self.watched


class _FollowingBook(_SharedBook):
    pass


class _FollowingModel(_SharedGuestbook):
    """A session's model that follows the others' writes, and records that it's released."""

    book = shared(_FollowingBook)

    def __init__(self) -> None:
        super().__init__()
        self.is_released = False

    @override
    def close(self) -> None:
        super().close()
        self.is_released = True


class _FollowingApp(WebModelApplication[HelloMainView, _FollowingModel]):
    """The hello app whose sessions follow a shared database, and keep it if `watched`."""

    def __init__(self, settings: WebSettings, *, watched: bool = False) -> None:
        super().__init__(
            build_main_view=lambda: _WatchedHelloMainView(watched=watched),
            build_model=_FollowingModel,
            settings=settings,
        )
        self.models: list[_FollowingModel] = []

    @override
    def setup_model(self, main_view: HelloMainView, model: _FollowingModel) -> None:
        self.models.append(model)


def _assert_stopped_following(text: str, headers: Mapping[str, str]) -> None:
    """Check that the page stops asking and says so, rather than reload into a new session."""
    notice = _element(text, "cui-jobs")
    assert "hx-get" not in notice.attributes
    assert notice.text == "This page no longer shows the other users' changes.Reload"
    assert ("a", {"class": "link", "href": "/"}) in notice.descendants
    assert "hx-refresh" not in headers


def _follow_url(page: str) -> str:
    """Get the address that the page's poller asks while it only follows other sessions."""
    url = _element(page, "cui-jobs").attributes["hx-get"]
    assert url is not None
    assert url.endswith("?follow")
    return url


@pytest.mark.parametrize("watched", [False, True])
def test_a_page_that_follows_other_sessions_keeps_its_session_only_if_the_app_says_so(
    *, watched: bool
) -> None:
    """Its asks aren't the user's: an open page doesn't keep its session for ever."""
    app = _FollowingApp(WebSettings(session_ttl=10.0), watched=watched)
    clock = _Clock()
    with (
        mock.patch.object(session_module, "time", clock),
        _Browser(app.create_starlette_app()) as browser,
    ):
        url = _follow_url(browser.get("/").text)
        clock.now = 8.0
        assert browser.get(url).status_code == 200
        clock.now = 12.0  # 10 s after the page, 4 s after the last ask
        followed = browser.get(url)
        if not watched:
            _wait_until_released(app.models[0])  # a thread closes it
        ended = app.models[0].is_released  # the server's stop ends it too

    if watched:
        assert followed.status_code == 200
        assert not ended
    else:
        _assert_stopped_following(followed.text, followed.headers)
        assert ended


def test_a_page_that_follows_other_sessions_never_wakes_its_session_on_disk() -> None:
    app = _FollowingApp(_IDLE)
    clock = _Clock()
    with (
        mock.patch.object(session_module, "time", clock),
        _Browser(app.create_starlette_app()) as browser,
    ):
        url = _follow_url(browser.get("/").text)
        clock.now += 1.0
        _wait_until_released(app.models[0])
        followed = browser.get(url)

    _assert_stopped_following(followed.text, followed.headers)
    assert len(app.models) == 1  # not built again


def test_a_server_leaves_the_pages_asks_for_other_sessions_changes_out_of_its_access_log(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A page asks every 2 seconds while it's open: the log would hold little else."""
    access = logging.getLogger("uvicorn.access")
    monkeypatch.setattr(access, "filters", [])  # none left for the other tests
    _FollowingApp(WebSettings()).create_starlette_app()

    with caplog.at_level(logging.INFO, logger="uvicorn.access"):
        # as uvicorn logs each request: client, method, path, HTTP version, status
        for path in ["/_composeui/jobs?follow", "/_composeui/jobs"]:
            access.info('%s - "%s %s HTTP/%s" %d', "127.0.0.1:50000", "GET", path, "1.1", 200)
        for status in [200, 204, 403]:  # opened, for no page, and for another site's
            path = "/_composeui/events"
            access.info('%s - "%s %s HTTP/%s" %d', "127.0.0.1:50000", "GET", path, "1.1", status)

    assert [record.getMessage() for record in caplog.records] == [
        '127.0.0.1:50000 - "GET /_composeui/jobs HTTP/1.1" 200',  # while jobs run: logged
        '127.0.0.1:50000 - "GET /_composeui/events HTTP/1.1" 403',
    ]


def test_a_session_that_ends_as_its_page_asks_is_neither_followed_nor_kept() -> None:
    """E.g. Exit in another tab, or a save to disk, between the ask's look-up and its answer."""
    store = SessionStore(lambda: (HelloMainView(), None), ttl=60.0, max_sessions=1)
    created = store.get_or_create(None)
    assert created is not None
    session_id, _session = created
    session = store.peek(session_id)
    assert session is not None
    store.drop(session_id)

    with pytest.raises(SessionEndedError):  # rather than a notification that no page shows
        session.save(None, studies_opened=session.studies_opened - 1)
    with pytest.raises(SessionEndedError):
        session.follow()
    store.visit(session_id)  # the ask's count of a use, once the session is gone: nothing

    store.close_all()


def test_a_page_of_an_ended_session_stops_following_the_session_after_it() -> None:
    """A tab of a session before, on its cookie's newer session: not the views it shows."""
    app = _FollowingApp(WebSettings())
    with _Browser(app.create_starlette_app()) as browser:
        url = _follow_url(browser.get("/").text)
        followed = browser.get(url, headers={SESSION_TAG_HEADER: "an older page"})

    _assert_stopped_following(followed.text, followed.headers)


def test_each_browser_gets_its_own_model() -> None:
    models: list[_Guestbook] = []

    def build_model() -> _Guestbook:
        models.append(_Guestbook())
        return models[-1]

    class GuestbookApp(WebModelApplication[HelloMainView, _Guestbook]):
        @override
        def setup_session(self, main_view: HelloMainView) -> None:
            views.append(main_view)

    views: list[HelloMainView] = []
    app = GuestbookApp(build_main_view=HelloMainView, build_model=build_model)
    name = app.main_view.form.name

    @app.connect(view=name, signals=[name.editing_finished])
    def sign(*, view: NameRowView, main_view: HelloMainView, model: _Guestbook) -> None:
        model.names.append(view.text)
        main_view.summary.text = ", ".join(model.names)

    def sign_as(client: TestClient, view: HelloMainView, text: str) -> str:
        """Enter `text` as the name; return the summary as the browser now shows it."""
        field_id = _field_id(view.form.name)
        response = client.post(
            f"/_composeui/widget/{field_id}", data={"value": text, "event": "change"}
        )
        assert response.status_code == 200
        return _element(client.get("/").text, _widget_id(view.summary.renderer)).text

    web = app.create_starlette_app()
    with _Browser(web) as alice, _Browser(web) as bob:
        alice.get("/")
        bob.get("/")
        alice_view, bob_view = views

        assert sign_as(alice, alice_view, "Alice") == "Alice"
        assert sign_as(bob, bob_view, "Bob") == "Bob"
        assert sign_as(alice, alice_view, "Ada") == "Alice, Ada"
    # one per session, and none for the template
    assert [model.names for model in models] == [["Alice", "Ada"], ["Bob"]]


def test_a_request_without_a_live_session_reloads_the_page(
    main_view: HelloMainView, app: _HelloApp
) -> None:
    field_id = _field_id(main_view.form.name)
    # e.g. after a server restart: the browser's cookie points at no session any more
    with _Browser(app.create_starlette_app()) as stale:
        posted = stale.post(f"/_composeui/widget/{field_id}", data={"value": "x", "event": "input"})
        fetched = stale.get(f"/_composeui/widget/{field_id}")
        uploaded = stale.post("/_composeui/state", files={"file": ("s.hello", b"{}")})
        picked = stale.post(f"/_composeui/widget/{field_id}/file", files={"file": ("a.txt", b"a")})
        polled = stale.get("/_composeui/jobs")
        # the study's download link isn't htmx: it is sent to the page, which starts a session
        state = stale.get("/_composeui/state", follow_redirects=False)
        # a view's file, as its link names the ended session: not found, as a redirect
        # would save the page as the file
        files = [
            stale.get(
                f"/_composeui/widget/{field_id}/{name}",
                params={"session": "0" * 32},
                follow_redirects=False,
            )
            for name in ("image", "csv", "text")
        ]
        ticket = stale.get("/_composeui/download/any", follow_redirects=False)
        # Save: the app's page would look as if the study was saved
        saved = stale.post("/_composeui/state/download", follow_redirects=False)

    for response in (posted, fetched, uploaded, picked, polled):
        assert response.status_code == 200
        assert response.headers["hx-refresh"] == "true"
        assert response.headers["x-composeui-stale"] == "true"  # each request gets it again
        assert response.headers["x-composeui-reloaded"] == "ended"  # the reloaded page says so
        assert response.text == ""
    assert state.status_code == 303
    assert state.headers["location"] == "/"
    assert [response.status_code for response in files] == [404, 404, 404]
    # followed by the page's script, never by the user: a redirect would save the page
    assert ticket.status_code == 404
    assert saved.status_code == 409
    assert "content-disposition" not in saved.headers
    assert "Your session ended" in saved.text
    assert "Your study wasn&#39;t saved" in saved.text


def test_a_session_is_built_once_and_kept_across_reloads(app: _HelloApp) -> None:
    with _Browser(app.create_starlette_app()) as client:
        client.get("/")
        _type_name(client, app.session_views[0], "Bob")

        page = client.get("/").text

    assert len(app.session_views) == 1
    assert 'value="Bob"' in page


#: every session is already idle for too long by its next request
_SHORT_LIVED = WebSettings(session_ttl=0.0)


def test_an_idle_session_expires() -> None:
    app = _HelloApp(_SHORT_LIVED)
    with _Browser(app.create_starlette_app()) as client:
        client.get("/")
        expired_view = app.session_views[0]

        response = client.post(
            f"/_composeui/widget/{_field_id(expired_view.form.name)}",
            data={"value": "x", "event": "input"},
        )
        client.get("/")

    assert response.headers["hx-refresh"] == "true"
    assert expired_view.form.name.text == ""
    assert len(app.session_views) == 2  # the reload started a fresh session


def test_a_browser_keeps_its_id_across_its_sessions_for_its_browser_ttl() -> None:
    year = 365 * 24 * 3600
    app = _HelloApp(WebSettings(session_ttl=0.0, browser_ttl=year))
    server = app.create_starlette_app()
    other = _Browser(server)  # without a lifespan of its own: one server runs
    with _Browser(server) as browser:
        poll = browser.get("/_composeui/jobs")
        page = browser.get("/")
        browser.get("/")
        other.get("/")

    first, second, others = (view.browser_id for view in app.session_views)
    assert "set-cookie" not in poll.headers  # a request that builds no session
    assert f"Max-Age={year};" in page.headers["set-cookie"]
    assert first == second  # its session expired, its id stays
    assert others != first


@pytest.mark.parametrize(
    ("session_ttl", "cookie_age"),
    [
        (30 * 24 * 3600.0, 30 * 24 * 3600),
        # a session that never ends: the cookie lasts as long as a browser keeps one
        (math.inf, MAX_COOKIE_AGE),
    ],
)
def test_the_cookie_lasts_a_session_ttl_longer_than_the_browser_ttl(
    session_ttl: float, cookie_age: int
) -> None:
    app = _HelloApp(WebSettings(session_ttl=session_ttl, browser_ttl=3600.0))
    with _Browser(app.create_starlette_app()) as browser:
        page = browser.get("/")

    assert f"Max-Age={cookie_age};" in page.headers["set-cookie"]


def test_an_answer_that_changes_nothing_renews_the_cookie_once_it_is_a_minute_old() -> None:
    """A page used without a reload keeps its session, however long; no cache keeps a cookie."""
    clock = _Clock()
    app = _HelloApp(WebSettings(session_ttl=math.inf))
    with (
        mock.patch.object(webapplication, "time", clock),
        _Browser(app.create_starlette_app()) as browser,
    ):
        browser.get("/")
        clock.now = 59.0
        early = browser.get("/_composeui/jobs")
        clock.now = 60.0
        static = browser.get("/_composeui/static/page.js")
        poll = browser.get("/_composeui/jobs")
        after = browser.get("/_composeui/jobs")
        clock.now = 120.0
        follow = browser.get("/_composeui/jobs?follow")  # no use of the session
        with mock.patch.object(HelloMainView, "keeps_live", return_value=True):
            live = browser.get("/_composeui/jobs?follow")
        clock.now = MAX_COOKIE_AGE + 30.0  # past the first cookie's life, not the renewed one's
        browser.get("/")

    assert "set-cookie" not in early.headers
    assert "set-cookie" not in static.headers
    assert f"Max-Age={MAX_COOKIE_AGE};" in poll.headers["set-cookie"]
    assert "set-cookie" not in after.headers
    assert "set-cookie" not in follow.headers
    assert "set-cookie" in live.headers
    assert len(app.session_views) == 1


def test_a_cookie_that_lasts_a_few_minutes_is_renewed_sooner() -> None:
    """One of less than a minute would else end before its first renewal."""
    clock = _Clock()
    app = _HelloApp(WebSettings(session_ttl=600.0, browser_ttl=600.0))
    with (
        mock.patch.object(webapplication, "time", clock),
        _Browser(app.create_starlette_app()) as browser,
    ):
        browser.get("/")
        clock.now = 5.0
        early = browser.get("/_composeui/jobs")
        clock.now = 6.0
        late = browser.get("/_composeui/jobs")

    assert "set-cookie" not in early.headers
    assert "set-cookie" in late.headers


def test_a_late_answer_doesn_t_put_back_another_user_s_cookie() -> None:
    """Else the browser loses the session of its new user; the first one's goes on.

    The server remembers the cookies replaced last only: past them, one is renewed as any.
    """
    clock = _Clock()
    app = _HelloApp(WebSettings(user_header="Remote-User"))
    server = app.create_starlette_app()
    with (
        mock.patch.object(webapplication, "time", clock),
        mock.patch.object(webapplication, "_MAX_REPLACED_COOKIES", 1),
        _Browser(server) as browser,
    ):
        late = _Browser(server, headers={"Remote-User": "ada"})  # its request left before

        def change_user() -> None:
            browser.get("/", headers={"Remote-User": "ada"})
            late.cookies.update(browser.cookies)
            browser.get("/", headers={"Remote-User": "bob"})

        change_user()
        clock.now = 60.0
        remembered = late.get("/_composeui/jobs")
        browser.cookies.clear()
        first = dict(late.cookies)
        change_user()
        late.cookies.clear()
        late.cookies.update(first)
        forgotten = late.get("/_composeui/jobs")

    assert "hx-refresh" not in remembered.headers  # ada's session goes on
    assert "set-cookie" not in remembered.headers
    assert "set-cookie" in forgotten.headers


@define_view
class _BrowserNamedMainView(HelloMainView):
    """The hello app, its name field filled with its browser's id as it is built."""

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.form.name.text = self.browser_id


def test_new_builds_the_initial_view_for_the_session_s_own_browser() -> None:
    server = WebApplication(build_main_view=_BrowserNamedMainView).create_starlette_app()
    with _Browser(server) as browser:
        browser.get("/")
        main_view = _session_of(server, browser).main_view
        assert isinstance(main_view, _BrowserNamedMainView)
        browser.post(
            f"/_composeui/widget/{_action_id(main_view.file_menu.new)}", data={"event": "triggered"}
        )

    assert main_view.form.name.text == main_view.browser_id


def test_a_session_outlives_the_server_s_clock_stepping_back(
    client: TestClient, main_view: HelloMainView, monkeypatch: pytest.MonkeyPatch
) -> None:
    # the cookie was signed at the page's load; then the clock steps back, e.g. at a sync
    stepped_back = time.time() - 5
    monkeypatch.setattr(time, "time", lambda: stepped_back)

    response = client.post(
        f"/_composeui/widget/{_field_id(main_view.form.name)}",
        data={"value": "Alice", "event": "input"},
    )

    assert "hx-refresh" not in response.headers  # no reload into a new session
    assert main_view.form.name.text == "Alice"


def test_a_session_that_expires_cancels_its_jobs() -> None:
    canceled = threading.Event()

    def work(job: Job[None, None]) -> None:
        if not job.sleep(30):
            canceled.set()

    class WorkingApp(_HelloApp):
        @override
        def setup_session(self, main_view: HelloMainView) -> None:
            super().setup_session(main_view)
            main_view.jobs.start(work)

    with _Browser(WorkingApp(_SHORT_LIVED).create_starlette_app()) as client:
        client.get("/")
        client.get("/_composeui/jobs")  # finds the session expired, and starts no other

    assert canceled.wait(10)


class _HeldModel(Model):
    """A session's model whose `close` waits until the test lets it go."""

    def __init__(self) -> None:
        super().__init__()
        self.is_closing = threading.Event()
        self.may_close = threading.Event()
        self.is_closed = False

    @override
    def close(self) -> None:
        self.is_closing.set()
        assert self.may_close.wait(10)
        self.is_closed = True


@pytest.mark.parametrize("asks_for_it", [False, True], ids=["another-s", "its-own"])
def test_a_request_doesn_t_wait_for_the_end_of_an_expired_session(*, asks_for_it: bool) -> None:
    clock, models = _Clock(), [_HeldModel(), _HeldModel()]
    building = iter(models)
    with mock.patch.object(session_module, "time", clock):
        store = SessionStore(lambda: (HelloMainView(), next(building)), ttl=10, max_sessions=2)
        try:
            first = store.get_or_create(None)
            assert first is not None
            clock.now = 6.0
            created = store.get_or_create(None)
            assert created is not None
            if asks_for_it:
                clock.now = 9.8
                store.get("another")  # checks them all: the next request, its own only
            clock.now = 10.2  # the first one expired

            found = store.get(first[0] if asks_for_it else created[0])
            assert models[0].is_closing.wait(10)

            assert found is (None if asks_for_it else created[1])
            assert not models[0].is_closed
            assert store.get(created[0]) is created[1]  # nor do the next requests
        finally:
            for model in models:
                model.may_close.set()
        store.close_all()
    assert all(model.is_closed for model in models)


def test_a_browser_s_new_session_waits_for_the_end_of_its_expired_one() -> None:
    """Its model may still hold what the new one needs, such as the user's file."""
    clock, models, built = _Clock(), [_HeldModel(), _HeldModel(), _HeldModel()], []
    building = iter(models)
    threads, waiting = _watched_threading()

    def build() -> tuple[MainView, Model]:
        built.append(models[0].is_closed)
        return HelloMainView(), next(building)

    with (
        mock.patch.object(session_module, "time", clock),
        mock.patch.object(session_module, "threading", threads),
    ):
        store = SessionStore(build, ttl=10, max_sessions=2)
        created = store.get_or_create(None)
        assert created is not None
        clock.now = 10.0
        assert store.get_or_create(created[0], "another user") is not None  # finds it expired
        assert models[0].is_closing.wait(10)
        assert not waiting.is_set()

        coming_back = threading.Thread(target=store.get_or_create, args=(created[0],))
        coming_back.start()
        try:
            assert waiting.wait(10)
            assert len(built) == 2
        finally:
            for model in models:
                model.may_close.set()
            coming_back.join(10)
        store.close_all()
    assert built == [False, False, True]


@pytest.mark.parametrize("error", [RuntimeError, SystemExit])
def test_an_expired_session_whose_model_fails_to_close_still_lets_the_next_ones_close(
    caplog: pytest.LogCaptureFixture, error: type[BaseException]
) -> None:
    class Failing(Model):
        @override
        def close(self) -> None:
            msg = "the disk is gone"
            raise error(msg)

    clock, last = _Clock(), _CountedModel()
    models = iter([Failing(), last])
    with mock.patch.object(session_module, "time", clock):
        store = SessionStore(lambda: (HelloMainView(), next(models)), ttl=10, max_sessions=2)
        assert store.get_or_create(None) is not None
        assert store.get_or_create(None) is not None
        clock.now = 10.0

        assert store.get("another") is None  # no error of the first one's
        store.wait_for_ends()

    assert last.closes == 1  # after the one that failed
    assert "the disk is gone" in caplog.text


@pytest.mark.parametrize("stop", ["close_all", "save_all", "keep_all"])
def test_the_server_stops_once_the_expired_sessions_are_closed(stop: str, tmp_path: Path) -> None:
    """Its process would else end while a model writes, or its folder go to another server."""
    clock, model = _Clock(), _HeldModel()
    saved = {
        "close_all": None,
        "save_all": tmp_path,
        "keep_all": SessionFolder(tmp_path, max_saved=1),
    }[stop]
    threads, waiting = _watched_threading()
    with (
        mock.patch.object(session_module, "time", clock),
        mock.patch.object(session_module, "threading", threads),
    ):
        store = SessionStore(lambda: (HelloMainView(), model), ttl=10, max_sessions=1, saved=saved)
        assert store.get_or_create(None) is not None
        clock.now = 10.0
        store.get("another")
        assert model.is_closing.wait(10)

        stopping = threading.Thread(target=getattr(store, stop))
        stopping.start()
        try:
            assert waiting.wait(10)
            if stop == "keep_all":
                with pytest.raises(FolderInUseError):
                    SessionStore(
                        lambda: (HelloMainView(), None), ttl=10, max_sessions=1, saved=saved
                    )
        finally:
            model.may_close.set()
            stopping.join(10)
    assert not stopping.is_alive()
    assert model.is_closed


def test_a_full_server_refuses_new_sessions_but_keeps_its_own() -> None:
    """Requests without a cookie, which anyone can send, can't push out a user's session."""
    app = _HelloApp(WebSettings(max_sessions=2))
    web = app.create_starlette_app()
    with _Browser(web) as alice, _Browser(web) as bob, _Browser(web) as carol:
        alice.get("/")
        bob.get("/")
        alice_view, bob_view = app.session_views

        refused = carol.get("/")
        refused_page = carol.get("/results")  # a page's address too

        assert refused.status_code == 503
        assert refused_page.status_code == 503
        assert len(app.session_views) == 2  # no main view built for it
        _type_name(alice, alice_view, "Alice")  # the live sessions still work
        assert alice_view.form.name.text == "Alice"
        # Exit ends Bob's session, which leaves room for Carol's
        bob.post(
            f"/_composeui/widget/{_action_id(bob_view.file_menu.exit_app)}",
            data={"event": "triggered"},
        )
        assert carol.get("/").status_code == 200
        assert len(app.session_views) == 3


class _ReleasedModel(Model):
    """A session's model, which records that the store released it."""

    def __init__(self) -> None:
        super().__init__()
        self.is_released = False

    @override
    def close(self) -> None:
        self.is_released = True


class _CountedModel(Model):
    """A session's model, which counts how many times it's closed."""

    def __init__(self) -> None:
        super().__init__()
        self.closes = 0

    @override
    def close(self) -> None:
        self.closes += 1


class _SessionStoreMachine(RuleBasedStateMachine):
    """A store of 3 sessions in memory and 1 on disk, used in any order.

    Idle 5 seconds, a session goes to disk; 10 seconds, it ends. The sessions as it
    should keep them: each live one with when it was last used, and each one on disk with
    the name it held and when it was last used.
    """

    TTL, MOST, IDLE, MOST_SAVED = 10.0, 3, 5.0, 1
    ids = Bundle("ids")

    def __init__(self) -> None:
        super().__init__()
        self.clock = _Clock()
        self.patched = mock.patch.object(session_module, "time", self.clock)
        self.patched.start()
        self.store = SessionStore(
            lambda: (HelloMainView(), _ReleasedModel()),
            ttl=self.TTL,
            max_sessions=self.MOST,
            hibernation=Hibernation(self.IDLE, self.MOST_SAVED),
        )
        self.live: dict[str, tuple[WebSession, float]] = {}
        self.on_disk: dict[str, tuple[str, float]] = {}
        #: the sessions freed: ended, or saved to disk
        self.freed: list[WebSession] = []
        self.made: set[str] = set()

    def _expire(self) -> None:
        for session_id, (session, used) in list(self.live.items()):
            if self.clock.now - used >= self.TTL:
                del self.live[session_id]
                self.freed.append(session)
        for session_id, (_name, used) in list(self.on_disk.items()):
            if self.clock.now - used >= self.TTL:
                del self.on_disk[session_id]

    # the user's name: one a new session doesn't have, which only its saved state brings back
    @rule(target=ids, name=st.sampled_from(["Alice", "Bob"]))
    def create(self, name: str) -> Any:
        self._expire()
        created = self.store.get_or_create(None)
        if len(self.live) >= self.MOST:  # full: refused, the live ones kept
            assert created is None
            return multiple()
        assert created is not None
        session_id, session = created
        assert session_id not in self.live
        assert isinstance(session.main_view, HelloMainView)
        session.main_view.form.name.text = name
        self.live[session_id] = (session, self.clock.now)
        self.made.add(session_id)
        return session_id

    @rule(session_id=st.one_of(ids, st.just("forged")))
    def get(self, session_id: str) -> None:
        self._expire()
        got = self.store.get(session_id)
        if session_id in self.live:  # the same session, its idle time from now
            session = self.live[session_id][0]
            assert got is session
            self.live[session_id] = (session, self.clock.now)
        elif session_id in self.on_disk and len(self.live) < self.MOST:
            # built again, with the user's name, and in memory
            assert got is not None
            assert isinstance(got.main_view, HelloMainView)
            assert got.main_view.form.name.text == self.on_disk.pop(session_id)[0]
            self.live[session_id] = (got, self.clock.now)
        else:  # ended, never made, or no room to wake it
            assert got is None

    # a page's request: its cookie's session, else a new one
    @rule(target=ids, session_id=st.one_of(ids, st.just("forged")))
    def get_or_create(self, session_id: str) -> Any:
        self._expire()
        found = self.store.get_or_create(session_id)
        if session_id in self.live:  # the same session, its idle time from now
            session = self.live[session_id][0]
            assert found == (session_id, session)
            self.live[session_id] = (session, self.clock.now)
            return multiple()
        if session_id in self.on_disk:
            # woken, if there's room; else refused, never replaced by a new session
            if len(self.live) >= self.MOST:
                assert found is None
                return multiple()
            assert found is not None
            assert found[0] == session_id
            assert isinstance(found[1].main_view, HelloMainView)
            assert found[1].main_view.form.name.text == self.on_disk.pop(session_id)[0]
            self.live[session_id] = (found[1], self.clock.now)
            return multiple()
        # ended, or never made: a new one, if there's room
        if len(self.live) >= self.MOST:
            assert found is None
            return multiple()
        assert found is not None
        new_id, session = found
        assert new_id not in self.made
        self.live[new_id] = (session, self.clock.now)
        self.made.add(new_id)
        return new_id

    # a page's ask for other sessions' changes (`follows_only`): no use, and nothing woken
    @rule(session_id=st.one_of(ids, st.just("forged")))
    def peek(self, session_id: str) -> None:
        self._expire()
        got = self.store.peek(session_id)
        if session_id in self.live:  # as it is, its idle time unchanged
            assert got is self.live[session_id][0]
        else:  # ended, never made, or on disk, where it stays
            assert got is None

    # that ask counted, for a page that keeps its session (`MainView.keeps_live`)
    @rule(session_id=st.one_of(ids, st.just("forged")))
    def visit(self, session_id: str) -> None:
        self._expire()
        self.store.visit(session_id)
        if session_id in self.live:  # its idle time from now; one on disk isn't woken
            self.live[session_id] = (self.live[session_id][0], self.clock.now)

    @rule(session_id=ids)
    def drop(self, session_id: str) -> None:
        self.store.drop(session_id)
        if session_id in self.live:
            self.freed.append(self.live.pop(session_id)[0])

    @rule()
    def hibernate(self) -> None:
        self._expire()
        idle = [
            session_id
            for session_id, (_session, used) in self.live.items()
            if self.clock.now - used >= self.IDLE
        ]
        self.store.hibernate_idle()
        saved = [session_id for session_id in idle if not self.store.is_at_hand(session_id)]
        # those idle, while there's room on disk; the others still in memory
        assert len(saved) == min(len(idle), self.MOST_SAVED - len(self.on_disk))
        assert all(self.store.is_at_hand(session_id) for session_id in self.live.keys() - idle)
        for session_id in saved:
            session, used = self.live.pop(session_id)
            assert isinstance(session.main_view, HelloMainView)
            self.on_disk[session_id] = (session.main_view.form.name.text, used)
            self.freed.append(session)

    # mostly less than the timeout: sessions used, then idle, then used again
    @rule(seconds=st.sampled_from([1.0, 4.0, 6.0, 9.0, 10.0]))
    def wait(self, seconds: float) -> None:
        self.clock.now += seconds

    @invariant()
    def freed_sessions_alone_are_released(self) -> None:
        # dropped or saved at once; expired once the store is used again
        self._expire()
        self.store.get("forged")  # used: it drops the expired ones
        self.store.wait_for_ends()  # each closed in a thread

        def released(session: WebSession) -> bool:
            assert isinstance(session.model, _ReleasedModel)
            return session.model.is_released

        assert all(released(session) for session in self.freed)
        assert not any(released(session) for session, _used in self.live.values())
        # on disk until they expire, then gone
        for session_id in self.made:
            assert self.store.is_at_hand(session_id) is (session_id not in self.on_disk)

    @override
    def teardown(self) -> None:
        self.store.close_all()
        self.patched.stop()


TestASessionStoreUsedInAnyOrder = _SessionStoreMachine.TestCase
TestASessionStoreUsedInAnyOrder.settings = settings(max_examples=100, stateful_step_count=20)


def test_a_store_saves_its_idle_sessions_while_it_has_room_and_wakes_them_as_they_were() -> None:
    """A run of `_SessionStoreMachine` pinned: Hypothesis's CI profile may not draw it."""
    machine = _SessionStoreMachine()
    try:
        alice = machine.create("Alice")
        bob = machine.create("Bob")
        machine.wait(6.0)
        machine.hibernate()  # one of them: the disk has room for one
        machine.freed_sessions_alone_are_released()
        carol = machine.create("Carol")
        machine.create("Dave")
        machine.get(alice)  # not woken: the memory is full
        machine.get(bob)
        machine.drop(carol)
        machine.get(alice)  # woken as it was
        machine.get(bob)
        machine.wait(6.0)
        machine.hibernate()
        machine.wait(4.0)
        machine.freed_sessions_alone_are_released()  # expired on disk too
    finally:
        machine.teardown()


def test_a_store_s_asks_that_aren_t_the_user_s_neither_keep_nor_wake_its_sessions() -> None:
    """A run of `_SessionStoreMachine` pinned: a page following other sessions asks so."""
    machine = _SessionStoreMachine()
    try:
        alice = machine.create("Alice")
        bob = machine.create("Bob")
        machine.wait(6.0)
        machine.peek(alice)  # no use: idle still
        machine.visit(bob)  # counted, e.g. a page that the users watch
        machine.hibernate()  # alice alone
        machine.peek(alice)  # on disk: not woken
        machine.visit(alice)  # nor kept from expiring
        machine.wait(4.0)
        machine.freed_sessions_alone_are_released()  # alice expired on disk, bob live
    finally:
        machine.teardown()


@define_view
class _Runs(ListView[str]):
    """A console per run: in a list, the views that a session doesn't keep."""

    @override
    def build_item(self, item: str) -> View:
        return ConsoleView()


@define_view
class _HoldingMainView(MainView):
    """A session holding, on demand, each thing that a study doesn't save."""

    console: ConsoleView = Factory(ConsoleView)
    upload: FileUploadView = Factory(FileUploadView)
    notes: SourceTableView = Factory(SourceTableView)
    question: DialogView = Factory(DialogView)
    runs: _Runs = Factory(_Runs)


@define_view
class _KeptByTheAppMainView(_HoldingMainView):
    """A session that the app keeps in memory, e.g. holding an object a callback built."""

    @override
    def can_hibernate(self) -> bool:
        return False


def _hold_nothing(_session: WebSession, _stack: contextlib.ExitStack, _tmp_path: Path) -> None:
    pass


def _hold_a_job(session: WebSession, stack: contextlib.ExitStack, _tmp_path: Path) -> None:
    may_end = threading.Event()
    jobs = session.main_view.jobs

    def end() -> None:
        may_end.set()
        for _ in range(200):  # until its thread is over
            if not jobs.has_workers:
                return
            time.sleep(0.05)

    stack.callback(end)
    jobs.start(lambda _job: may_end.wait(10))


def _hold_a_repeating_task(
    session: WebSession, stack: contextlib.ExitStack, _tmp_path: Path
) -> None:
    jobs = session.main_view.jobs
    task = jobs.task(lambda _job: None, every=60.0)
    stack.callback(task.cancel)
    task.start()
    for _ in range(200):  # until its run is over: it only waits for the next one
        if not jobs.has_workers and not task.is_running:
            return
        time.sleep(0.05)


def _hold_a_download(session: WebSession, _stack: contextlib.ExitStack, _tmp_path: Path) -> None:
    session.main_view.download("report.txt", b"made by the app")


def _hold_a_question(session: WebSession, _stack: contextlib.ExitStack, _tmp_path: Path) -> None:
    assert isinstance(session.main_view, _HoldingMainView)
    session.main_view.question.open()


def _hold_an_upload(session: WebSession, _stack: contextlib.ExitStack, tmp_path: Path) -> None:
    assert isinstance(session.main_view, _HoldingMainView)
    path = tmp_path / "data.csv"
    path.write_text("a\n1\n")
    session.main_view.upload.take_file(UploadedFile("data.csv", 4, "text/csv", path))


def _hold_a_new_source(session: WebSession, _stack: contextlib.ExitStack, _tmp_path: Path) -> None:
    assert isinstance(session.main_view, _HoldingMainView)
    session.main_view.notes.source = ListSource(_Note, {"text": "Note"}, [_Note("from a file")])


def _hold_output(session: WebSession, _stack: contextlib.ExitStack, _tmp_path: Path) -> None:
    assert isinstance(session.main_view, _HoldingMainView)
    session.main_view.console.append("solver started\n")


def _hold_output_in_a_list(
    session: WebSession, _stack: contextlib.ExitStack, _tmp_path: Path
) -> None:
    assert isinstance(session.main_view, _HoldingMainView)
    runs = session.main_view.runs
    runs.items = ["first run"]
    run = runs.item_views[0]
    assert isinstance(run, ConsoleView)
    run.append("solver started\n")


def _hold_a_request(session: WebSession, stack: contextlib.ExitStack, _tmp_path: Path) -> None:
    stack.enter_context(session.held())  # e.g. an upload still arriving


@pytest.mark.parametrize(
    ("main_view_type", "hold", "is_kept"),
    [
        (_HoldingMainView, _hold_nothing, False),
        (_HoldingMainView, _hold_a_job, True),
        # waking emits `loaded`, which starts it again
        (_HoldingMainView, _hold_a_repeating_task, False),
        (_HoldingMainView, _hold_a_download, True),
        (_HoldingMainView, _hold_a_question, True),
        (_HoldingMainView, _hold_an_upload, False),
        (_HoldingMainView, _hold_a_new_source, True),
        (_HoldingMainView, _hold_output, False),
        (_HoldingMainView, _hold_output_in_a_list, True),
        (_HoldingMainView, _hold_a_request, True),
        (_KeptByTheAppMainView, _hold_nothing, True),
    ],
)
def test_an_idle_session_stays_in_memory_while_it_holds_what_a_study_doesn_t(
    main_view_type: type[_HoldingMainView],
    hold: Callable[[WebSession, contextlib.ExitStack, Path], None],
    is_kept: bool,
    tmp_path: Path,
) -> None:
    clock = _Clock()
    with mock.patch.object(session_module, "time", clock):
        store = SessionStore(
            lambda: (main_view_type(), None),
            ttl=60.0,
            max_sessions=1,
            hibernation=Hibernation(5.0, 10),
        )
        created = store.get_or_create(None)
        assert created is not None
        session_id, session = created
        with contextlib.ExitStack() as stack:
            hold(session, stack, tmp_path)
            clock.now += 6.0
            store.hibernate_idle()
            kept = store.is_at_hand(session_id)
        store.close_all()

    assert kept is is_kept


def test_a_session_is_idle_from_the_end_of_its_last_long_request() -> None:
    clock = _Clock()
    with mock.patch.object(session_module, "time", clock):
        store = SessionStore(
            lambda: (HelloMainView(), None),
            ttl=60.0,
            max_sessions=1,
            hibernation=Hibernation(5.0, 10),
        )
        created = store.get_or_create(None)
        assert created is not None
        session_id, session = created
        with session.held():  # e.g. a large upload
            clock.now += 6.0
        store.hibernate_idle()
        kept = store.is_at_hand(session_id)
        clock.now += 5.0
        store.hibernate_idle()
        saved = not store.is_at_hand(session_id)
    store.close_all()

    assert kept
    assert saved


def test_a_session_doesn_t_expire_while_a_long_request_holds_it() -> None:
    clock = _Clock()
    with mock.patch.object(session_module, "time", clock):
        store = SessionStore(lambda: (HelloMainView(), None), ttl=60.0, max_sessions=2)
        created = store.get_or_create(None)
        assert created is not None
        session_id, session = created
        with session.held():  # e.g. a large download
            clock.now += 61.0
            store.get_or_create(None)  # another session's request: the store drops the idle
        clock.now += 59.0  # idle from the download's end
        kept = store.get(session_id)
    store.close_all()

    assert kept is session


def _watched_threading() -> tuple[types.SimpleNamespace, threading.Event]:
    """Get a `threading` for the store whose events say when a request waits on one."""
    waiting = threading.Event()

    class WatchedEvent(threading.Event):
        @override
        def wait(self, timeout: float | None = None) -> bool:
            waiting.set()
            return super().wait(timeout)

    watched = types.SimpleNamespace(
        Lock=threading.Lock, Event=WatchedEvent, Thread=threading.Thread
    )
    return watched, waiting


class _SlowSavedModel(Model):
    """A model with data, whose save waits for the test."""

    data_name = "data.txt"

    def __init__(self) -> None:
        super().__init__()
        self.saving = threading.Event()
        self.may_save = threading.Event()
        self.saves = 0
        self.is_closed = False

    @override
    def save_data(self, path: Path) -> None:
        self.saves += 1
        self.saving.set()
        assert self.may_save.wait(10)
        path.write_text("data")

    @override
    def open_data(self, path: Path) -> None:
        assert path.read_text() == "data"

    @override
    def close(self) -> None:
        self.is_closed = True


def test_a_request_during_the_save_of_an_idle_session_keeps_it_in_memory() -> None:
    watched, waiting = _watched_threading()
    clock = _Clock()
    model = _SlowSavedModel()
    with (
        mock.patch.object(session_module, "time", clock),
        mock.patch.object(session_module, "threading", watched),
    ):
        store = SessionStore(
            lambda: (HelloMainView(), model),
            ttl=60.0,
            max_sessions=1,
            hibernation=Hibernation(5.0, 10),
        )
        created = store.get_or_create(None)
        assert created is not None
        session_id, session = created
        clock.now += 6.0
        sweep = threading.Thread(target=store.hibernate_idle)
        sweep.start()
        assert model.saving.wait(10)
        got: list[WebSession | None] = []
        request = threading.Thread(target=lambda: got.append(store.get(session_id)))
        request.start()
        assert waiting.wait(10)  # the request waits for the save
        model.may_save.set()
        sweep.join(10)
        request.join(10)
        store.hibernate_idle()  # used just now: not idle any more

    assert got == [session]
    assert store.is_at_hand(session_id)
    assert not model.is_closed
    store.close_all()
    assert model.is_closed


def test_two_requests_for_a_session_on_disk_build_it_once() -> None:
    watched, waiting = _watched_threading()
    clock = _Clock()
    builds: list[HelloMainView] = []
    may_build = threading.Event()

    def build() -> tuple[MainView, Model | None]:
        if len(builds) > 0:  # the wake's
            assert may_build.wait(10)
        builds.append(HelloMainView())
        return builds[-1], None

    with (
        mock.patch.object(session_module, "time", clock),
        mock.patch.object(session_module, "threading", watched),
    ):
        store = SessionStore(build, ttl=60.0, max_sessions=1, hibernation=Hibernation(5.0, 10))
        created = store.get_or_create(None)
        assert created is not None
        session_id, _session = created
        clock.now += 6.0
        store.hibernate_idle()
        got: list[WebSession | None] = []
        first = threading.Thread(target=lambda: got.append(store.get(session_id)))
        first.start()
        second = threading.Thread(target=lambda: got.append(store.get(session_id)))
        second.start()
        assert waiting.wait(10)  # one waits for the other's wake
        may_build.set()
        first.join(10)
        second.join(10)
        store.close_all()

    assert len(builds) == 2
    assert len(got) == 2
    assert got[0] is got[1] is not None


def test_an_idle_session_that_fails_to_save_stays_in_memory_and_isn_t_tried_again(
    caplog: pytest.LogCaptureFixture,
) -> None:
    class FailingModel(_SlowSavedModel):
        @override
        def save_data(self, path: Path) -> None:
            self.saves += 1
            raise OSError(errno.ENOSPC, "No space left on device", str(path))

    clock = _Clock()
    model = FailingModel()
    with mock.patch.object(session_module, "time", clock):
        store = SessionStore(
            lambda: (HelloMainView(), model),
            ttl=60.0,
            max_sessions=1,
            hibernation=Hibernation(5.0, 10),
        )
        created = store.get_or_create(None)
        assert created is not None
        session_id, session = created
        clock.now += 6.0
        with caplog.at_level(logging.ERROR, logger="COMPOSEUI"):
            store.hibernate_idle()
        clock.now += 6.0
        store.hibernate_idle()

        assert store.get(session_id) is session
    store.close_all()
    assert model.saves == 1
    assert "Can't save an idle session" in caplog.text


class _UnopenableModel(_SlowSavedModel):
    """A model whose data saves, then fails to open, e.g. a file the disk lost."""

    @override
    def save_data(self, path: Path) -> None:
        path.write_text("data")

    @override
    def open_data(self, path: Path) -> None:
        msg = f"can't open {path.name}"
        raise RuntimeError(msg)


@pytest.mark.parametrize(("fails_to", "is_kept"), [("build", True), ("open", False)])
def test_a_session_that_fails_to_wake_keeps_its_save_while_the_save_may_still_open(
    fails_to: str, *, is_kept: bool
) -> None:
    """The app's code failing, maybe for a while, leaves the save for the next request.

    A save that fails to open is gone: its next request starts anew, rather than fail again.
    """
    clock = _Clock()
    models: list[_SlowSavedModel] = []
    builds: list[None] = []

    def build() -> tuple[MainView, Model | None]:
        builds.append(None)
        if len(builds) == 2 and fails_to == "build":  # e.g. a database the app can't reach
            msg = "can't open data.txt"
            raise RuntimeError(msg)
        model = _UnopenableModel() if fails_to == "open" else _SlowSavedModel()
        model.may_save.set()
        models.append(model)
        return HelloMainView(), model

    with mock.patch.object(session_module, "time", clock):
        store = SessionStore(build, ttl=60.0, max_sessions=1, hibernation=Hibernation(5.0, 10))
        created = store.get_or_create(None)
        assert created is not None
        session_id, _session = created
        clock.now += 6.0
        store.hibernate_idle()

        with pytest.raises(RuntimeError, match=r"can't open data\.txt"):
            store.get(session_id)
        retried = store.get(session_id)
    store.close_all()
    assert (retried is not None) is is_kept
    assert all(model.is_closed for model in models)  # the woken one's too


@pytest.mark.parametrize("signal", ["loaded", "session_restored"])
def test_a_session_whose_callback_raises_as_it_wakes_keeps_its_work(
    caplog: pytest.LogCaptureFixture, signal: str
) -> None:
    clock = _Clock()

    def build() -> tuple[MainView, Model | None]:
        main_view = HelloMainView()

        def fail() -> None:
            if main_view.form.name.text == "Bob":  # the woken study's, not the start's
                raise RuntimeError

        getattr(main_view, signal).connect(fail)
        return main_view, None

    with mock.patch.object(session_module, "time", clock):
        store = SessionStore(build, ttl=60.0, max_sessions=1, hibernation=Hibernation(5.0, 10))
        created = store.get_or_create(None)
        assert created is not None
        session_id, session = created
        assert isinstance(session.main_view, HelloMainView)
        session.main_view._mark_saved()  # noqa: SLF001 (as the app's start does)
        session.main_view.form.name.text = "Bob"
        clock.now += 6.0
        store.hibernate_idle()
        assert not store.is_at_hand(session_id)

        woken = store.get(session_id)
        again = store.get(session_id)
    store.close_all()
    assert woken is not None
    assert again is woken  # its next request finds it
    assert isinstance(woken.main_view, HelloMainView)
    assert woken.main_view.form.name.text == "Bob"  # the user's work, not a new session
    assert woken.main_view.has_unsaved_changes()
    assert "raised" in caplog.text


def test_a_session_on_disk_keeps_its_uploads_until_the_server_stops() -> None:
    clock = _Clock()
    with mock.patch.object(session_module, "time", clock):
        store = SessionStore(
            lambda: (DataFileMainView(), None),
            ttl=60.0,
            max_sessions=1,
            hibernation=Hibernation(5.0, 10),
        )
        created = store.get_or_create(None)
        assert created is not None
        session_id, session = created
        assert isinstance(session.main_view, DataFileMainView)
        measurements = session.main_view.form.measurements
        _pick_file(session, _part(measurements, "field").widget_id, "first.csv", b"first")
        path = measurements.path
        assert path is not None
        clock.now += 6.0
        store.hibernate_idle()
        on_disk = not store.is_at_hand(session_id)
        woken = store.get(session_id)
        clock.now += 6.0
        store.hibernate_idle()  # to disk again, as the server stops
        store.close_all()

    assert on_disk
    assert woken is not None
    assert isinstance(woken.main_view, DataFileMainView)
    assert woken.main_view.form.measurements.path == path
    assert not path.exists()


def test_a_woken_session_keeps_its_fields_ids_and_refuses_the_old_page_s_downloads() -> None:
    """A wake builds the views again: those in fields take their ids back.

    The page from before the wake names its session, which ended: its download link reads
    nothing, even where the woken session gives the id to a view (`RenderTarget.resource_url`).
    """
    views: list[RunMainView] = []

    class RunApp(WebApplication[RunMainView]):
        @override
        def setup_session(self, main_view: RunMainView) -> None:
            main_view.output.export_filename = "run.log"
            views.append(main_view)

    # the server's sweep runs at this interval on the real clock: the test sweeps itself
    web = RunApp(
        build_main_view=RunMainView, settings=WebSettings(session_idle=60.0)
    ).create_starlette_app()
    clock = _Clock()

    def text_link(page: str, view: RunMainView) -> str:
        output = _element(page, _widget_id(view.output.renderer))
        (link,) = [attributes for tag, attributes in output.descendants if tag == "a"]
        return str(link["href"])

    with mock.patch.object(session_module, "time", clock), _Browser(web) as browser:
        old_page = browser.get("/").text
        old_link = text_link(old_page, views[0])
        clock.now += 61.0
        web.state.sessions.hibernate_idle()
        new_page = browser.get("/").text  # woken
        stale = browser.get(old_link)
        fresh = browser.get(text_link(new_page, views[1]))

    asleep, woken = views

    def ids(main_view: RunMainView) -> list[str]:
        return [_widget_id(view.renderer) for view in (main_view.run, main_view.output)]

    assert ids(woken) == ids(asleep)
    assert not any(widget_id.startswith("cui-0") for widget_id in ids(woken))  # fields' own
    assert stale.status_code == 404
    assert fresh.text == "Ready <ok>\n"


@define_view
class _NotedRunMainView(RunMainView):
    """A main view whose note a session may add: the app's own has none."""

    note: Optional[LabelView] = None


def test_the_sessions_of_an_app_give_a_field_the_same_id_whatever_fields_each_fills() -> None:
    """The app numbers its fields once: a field that one session fills shifts no other's id."""
    views: list[_NotedRunMainView] = []

    class NotedApp(WebApplication[_NotedRunMainView]):
        @override
        def setup_session(self, main_view: _NotedRunMainView) -> None:
            if len(views) == 0:
                main_view.note = LabelView(text="Note")
            views.append(main_view)

    web = NotedApp(build_main_view=_NotedRunMainView).create_starlette_app()
    with _Browser(web) as first, _Browser(web) as second:
        first.get("/")
        second.get("/")
    noted, plain = views

    assert noted.note is not None
    assert plain.note is None
    # a field under the main view's children, numbered after them
    assert _action_id(noted.file_menu.save) == _action_id(plain.file_menu.save)


#: sessions saved to disk once idle: the sweep's interval too, on the real clock
_IDLE = WebSettings(session_idle=0.05)


@define_view
class _OwnedHelloMainView(HelloMainView):
    owner: str = attrs.field()

    @override
    def build_initial_view(self) -> _OwnedHelloMainView:
        return _OwnedHelloMainView(owner=self.owner)


class _IdleGuestbookApp(WebModelApplication[HelloMainView, _ReleasedModel]):
    """The hello app with a model, its sessions saved to disk once idle on the test's clock."""

    def __init__(
        self,
        build_model: Callable[[], _ReleasedModel] = _ReleasedModel,
        settings: WebSettings = _IDLE,
        *,
        build_main_view: Callable[[], HelloMainView] = HelloMainView,
    ) -> None:
        super().__init__(
            build_main_view=build_main_view, build_model=build_model, settings=settings
        )
        self.session_views: list[HelloMainView] = []
        self.models: list[_ReleasedModel] = []

    @override
    def setup_model(self, main_view: HelloMainView, model: _ReleasedModel) -> None:
        main_view.status_bar.timeout = 0
        self.session_views.append(main_view)
        self.models.append(model)


class _Releasable(Protocol):
    """A test's model that records that the store released it."""

    is_released: bool


def _wait_until_released(model: _Releasable) -> None:
    """Wait until the server's sweep saves the model's session to disk, which frees it."""
    for _ in range(200):
        if model.is_released:
            return
        time.sleep(0.05)


def _wait_until_saved(app: _IdleGuestbookApp) -> None:
    _wait_until_released(app.models[0])


@pytest.mark.parametrize("persistent", [False, True])
def test_an_idle_session_goes_to_disk_and_its_page_reloads_into_it_as_it_was(
    tmp_path: Path, persistent: bool
) -> None:
    app = _IdleGuestbookApp(build_main_view=lambda: _OwnedHelloMainView(owner="Ann"))
    server = app.create_starlette_app(saved_sessions=tmp_path if persistent else None)
    clock = _Clock()
    with (
        mock.patch.object(session_module, "time", clock),
        _Browser(server) as browser,
    ):
        page = browser.get("/").text
        tag = re.search(rf'name="{SESSION_TAG_FIELD}" value="([0-9a-f]+)"', page)
        assert tag is not None
        _type_name(browser, app.session_views[0], "Bob")
        clock.now += 1.0
        _wait_until_saved(app)
        assert app.models[0].is_released
        # Save of that page: the session that wakes is its own, with a new page, not lost
        saved = browser.post("/_composeui/state/download", data={SESSION_TAG_FIELD: tag[1]})
        # the page that the saved session served, as it posts its next event
        response = browser.post(
            f"/_composeui/widget/{_field_id(app.session_views[0].form.name)}",
            data={"value": "Bobby", "event": "input"},
            headers={SESSION_TAG_HEADER: tag[1]},
        )
        reloaded = browser.get("/").text

    assert saved.status_code == 409
    assert "This page is out of date" in saved.text
    assert response.headers["hx-refresh"] == "true"
    assert 'value="Bob"' in reloaded
    assert len(app.session_views) == 2  # built again, and opened
    assert app.session_views[1].browser_id == app.session_views[0].browser_id
    # the greeting, a passing message: not saved, so no timer it lost leaves it shown
    assert app.session_views[0].status_bar.message == "Hello, Bob!"
    assert app.session_views[1].status_bar.message == ""


class _UnclosableModel(_ReleasedModel):
    """A model that fails to close, e.g. a database that another program locked."""

    @override
    def close(self) -> None:
        super().close()
        msg = "the database is locked"
        raise RuntimeError(msg)


def test_a_model_that_fails_to_close_leaves_its_session_on_disk_and_the_server_saving(
    caplog: pytest.LogCaptureFixture,
) -> None:
    app = _IdleGuestbookApp(_UnclosableModel)
    web = app.create_starlette_app()
    clock = _Clock()
    # one server's lifespan, so one sweep: Bob's browser starts none of its own
    bob = _Browser(web)
    with mock.patch.object(session_module, "time", clock), _Browser(web) as alice:
        alice.get("/")
        _type_name(alice, app.session_views[0], "Alice")
        clock.now += 1.0
        with caplog.at_level(logging.ERROR, logger="COMPOSEUI"):
            _wait_until_saved(app)
            reopened = alice.get("/").text
            bob.get("/")
            clock.now += 1.0
            _wait_until_released(app.models[-1])  # the sweep saves Bob's too
            saved = app.models[-1].is_released  # before the server stops, which releases them

    assert 'value="Alice"' in reopened
    assert saved
    assert "Can't save the idle sessions to disk." in caplog.text


def test_a_full_server_keeps_a_session_on_disk_for_its_browser() -> None:
    """A browser whose session waits on disk gets no new session that would take its cookie.

    Even when a slot frees just after the server found none: e.g. the sweep saves another
    session then. Its lookup and a new session are one decision.
    """
    app = _IdleGuestbookApp(settings=attrs.evolve(_IDLE, max_sessions=1))
    web = app.create_starlette_app()
    store: SessionStore = web.state.sessions
    clock = _Clock()
    lookup = store.get

    def get_then_free_a_slot(session_id: Any) -> WebSession | None:
        found = lookup(session_id)
        if found is None:  # the sweep saves Bob's session meanwhile
            clock.now += 1.0
            store.hibernate_idle()
        return found

    bob = _Browser(web)
    with mock.patch.object(session_module, "time", clock), _Browser(web) as alice:
        alice.get("/")
        _type_name(alice, app.session_views[0], "Alice")
        clock.now += 1.0
        _wait_until_saved(app)
        bob.get("/")  # takes the only room in memory
        with mock.patch.object(store, "get", get_then_free_a_slot):
            refused = alice.get("/")
        clock.now += 1.0
        store.hibernate_idle()  # Bob's session to disk: room for Alice's
        reopened = alice.get("/").text

    assert refused.status_code == 503
    assert len(app.session_views) == 3  # Alice's, Bob's, then Alice's woken
    assert 'value="Alice"' in reopened


def test_a_session_used_while_another_is_saved_stays_in_memory() -> None:
    clock = _Clock()
    models: list[_SlowSavedModel] = []

    def build() -> tuple[MainView, Model | None]:
        models.append(_SlowSavedModel())
        return HelloMainView(), models[-1]

    with mock.patch.object(session_module, "time", clock):
        store = SessionStore(build, ttl=60.0, max_sessions=2, hibernation=Hibernation(5.0, 10))
        first = store.get_or_create(None)
        second = store.get_or_create(None)
        assert first is not None
        assert second is not None
        clock.now += 6.0
        sweep = threading.Thread(target=store.hibernate_idle)
        sweep.start()
        assert models[0].saving.wait(10)  # the first one's save
        used = store.get(second[0])  # a click on the second one's page
        models[0].may_save.set()
        models[1].may_save.set()
        sweep.join(10)

        assert used is second[1]
        assert not store.is_at_hand(first[0])
        assert store.is_at_hand(second[0])
    store.close_all()


@define_view
class _NotesMainView(MainView):
    """A large table whose source the app gives on a signal, not in the study."""

    notes: SourceTableView = Factory(SourceTableView)

    def _show_notes(self) -> None:
        self.notes.source = ListSource(_Note, {"text": "Note"}, [_Note("from the study")])


@define_view
class _LoadedNotesMainView(_NotesMainView):
    """The notes given again on each `loaded`, as a study opens."""

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.loaded.connect(self._show_notes)


@define_view
class _RestoredNotesMainView(_NotesMainView):
    """The notes given again on `session_restored`, as the session wakes."""

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.session_restored.connect(self._show_notes)


class _IdleNotesApp(WebModelApplication[_NotesMainView, _ReleasedModel]):
    """Notes served, their sessions saved to disk once idle on the test's clock."""

    def __init__(self, build_main_view: Callable[[], _NotesMainView]) -> None:
        super().__init__(
            build_main_view=build_main_view,
            build_model=_ReleasedModel,
            settings=_IDLE,
        )
        self.session_views: list[_NotesMainView] = []
        self.models: list[_ReleasedModel] = []

    @override
    def setup_model(self, main_view: _NotesMainView, model: _ReleasedModel) -> None:
        self.session_views.append(main_view)
        self.models.append(model)


@pytest.mark.parametrize(
    ("build_main_view", "loads_by"),
    [
        (_LoadedNotesMainView, "wake"),
        (_LoadedNotesMainView, "new"),
        (_LoadedNotesMainView, "saved"),
        (_RestoredNotesMainView, "wake"),
    ],
)
def test_a_session_whose_table_source_a_study_gives_again_goes_to_disk_again(
    build_main_view: Callable[[], _NotesMainView], loads_by: str
) -> None:
    app = _IdleNotesApp(build_main_view)
    clock = _Clock()
    with (
        mock.patch.object(session_module, "time", clock),
        _Browser(app.create_starlette_app()) as browser,
    ):
        browser.get("/")
        if loads_by == "wake":
            clock.now += 1.0
            _wait_until_released(app.models[0])
            browser.get("/")  # opens the study: a new source
        elif loads_by == "saved":  # the app starts a new study once this one is saved
            menu = app.session_views[0].file_menu
            app.session_views[0].saved.connect(menu.new.triggered.emit)
            browser.post("/_composeui/state/download", data={"trigger": _action_id(menu.save)})
        else:
            new = app.session_views[0].file_menu.new
            browser.post(f"/_composeui/widget/{_action_id(new)}", data={"event": "triggered"})
        clock.now += 1.0
        _wait_until_released(app.models[-1])
        saved = app.models[-1].is_released  # before the server stops, which releases them all

    assert saved


_STARTS = itertools.count()


@define_view
class _NumberedMainView(MainView):
    """A main view whose field starts with another value at each build, as a date would."""

    number: FormIntInputView = attrs.Factory(lambda: FormIntInputView(value=next(_STARTS)))


def test_a_session_saved_while_idle_keeps_a_value_that_its_field_starts_with() -> None:
    clock = _Clock()
    with mock.patch.object(session_module, "time", clock):
        store = SessionStore(
            lambda: (_NumberedMainView(), None),
            ttl=60.0,
            max_sessions=1,
            hibernation=Hibernation(5.0, 10),
        )
        created = store.get_or_create(None)
        assert created is not None
        session_id, session = created
        assert isinstance(session.main_view, _NumberedMainView)
        started = session.main_view.number.value
        clock.now += 6.0
        store.hibernate_idle()
        woken = store.get(session_id)
    store.close_all()

    assert woken is not session
    assert woken is not None
    assert isinstance(woken.main_view, _NumberedMainView)
    assert woken.main_view.number.value == started


def test_a_failed_session_setup_closes_its_model_and_a_retry_owns_its_own() -> None:
    models: list[_CountedModel] = []
    failures = [True, True, True, False]

    def build_model() -> _CountedModel:
        models.append(_CountedModel())
        return models[-1]

    def setup_model(_main_view: HelloMainView, _model: _CountedModel) -> None:
        if failures.pop(0):
            msg = "the setup failed"
            raise RuntimeError(msg)

    class App(WebModelApplication[HelloMainView, _CountedModel]):
        pass

    app = App(build_main_view=HelloMainView, build_model=build_model, setup_model=setup_model)
    with TestClient(
        app.create_starlette_app(), base_url=LOCAL_SERVER, raise_server_exceptions=False
    ) as client:
        for _ in range(3):
            assert client.get("/").status_code == 500
        assert [model.closes for model in models] == [1, 1, 1]
        assert client.get("/").status_code == 200
        assert models[-1].closes == 0
    assert [model.closes for model in models] == [1, 1, 1, 1]


class _UnrenderableMainView(HelloMainView):
    @override
    def render(self, renderer_type: RendererType) -> None:
        msg = "no renderer for it"
        raise RuntimeError(msg)


@pytest.mark.parametrize("has_model", [True, False])
def test_a_session_failing_to_render_closes_its_model_if_it_has_one(*, has_model: bool) -> None:
    model = _CountedModel() if has_model else None
    store = SessionStore(lambda: (_UnrenderableMainView(), model), ttl=10.0, max_sessions=1)
    with pytest.raises(RuntimeError, match="no renderer"):
        store.get_or_create(None)
    assert model is None or model.closes == 1


def test_a_failed_setup_of_a_session_without_a_model_keeps_its_own_error() -> None:
    class App(WebApplication[HelloMainView]):
        @override
        def setup_session(self, main_view: HelloMainView) -> None:
            msg = "the setup failed"
            raise RuntimeError(msg)

    app = App(build_main_view=HelloMainView)
    with (
        TestClient(app.create_starlette_app(), base_url=LOCAL_SERVER) as client,
        pytest.raises(RuntimeError, match="the setup failed"),
    ):
        client.get("/")


def test_a_session_used_expires_its_timeout_after_its_last_use() -> None:
    clock = _Clock()
    with mock.patch.object(session_module, "time", clock):
        store = SessionStore(lambda: (HelloMainView(), None), ttl=10, max_sessions=1)
        created = store.get_or_create(None)
        assert created is not None
        session_id, session = created

        clock.now = 9
        assert store.get(session_id) is session
        clock.now = 18  # 18 seconds since it was made, 9 since it was used
        assert store.get(session_id) is session
        clock.now = 28
        assert store.get(session_id) is None


def test_a_session_expired_since_the_last_check_of_all_is_never_served() -> None:
    clock = _Clock()
    with mock.patch.object(session_module, "time", clock):
        store = SessionStore(lambda: (HelloMainView(), None), ttl=10, max_sessions=2)
        created = store.get_or_create(None)
        assert created is not None
        session_id, _session = created

        clock.now = 9.8
        store.get("forged")  # another request: it checks every session, all still in time
        clock.now = 10.2  # expired, before the next check of all
        assert store.get(session_id) is None


def test_a_full_store_gives_an_expired_session_s_place_before_the_next_check_of_all() -> None:
    clock = _Clock()
    with mock.patch.object(session_module, "time", clock):
        store = SessionStore(lambda: (HelloMainView(), None), ttl=10, max_sessions=1)
        assert store.get_or_create(None) is not None

        clock.now = 9.8
        store.get("forged")  # another request: it checks every session, all still in time
        clock.now = 10.2  # the one session expired, before the next check of all
        assert store.get_or_create(None) is not None


def test_a_saved_session_wakes_in_an_expired_one_s_place_before_the_next_check_of_all() -> None:
    clock = _Clock()
    with mock.patch.object(session_module, "time", clock):
        store = SessionStore(
            lambda: (HelloMainView(), None),
            ttl=10,
            max_sessions=2,
            hibernation=Hibernation(5.0, 1),
        )
        saved = store.get_or_create(None)
        assert saved is not None
        assert store.get_or_create(None) is not None  # expires at 10 s
        clock.now = 1.0
        assert store.get(saved[0]) is saved[1]  # expires at 11 s
        clock.now = 6.0
        store.hibernate_idle()  # the first one only: the disk has room for one
        assert not store.is_at_hand(saved[0])
        assert store.get_or_create(None) is not None  # the memory is full

        clock.now = 9.5
        store.get("forged")  # another request: it checks every session, all still in time
        clock.now = 10.2  # the other one of time 0 expired, before the next check of all
        assert store.get(saved[0]) is not None  # woken in its place
        assert store.is_at_hand(saved[0])


class _MovingClock(_Clock):
    """A clock that moves on by `step` at each reading: the time that a request takes."""

    def __init__(self) -> None:
        super().__init__()
        self.step = 0.0

    @override
    def monotonic(self) -> float:
        self.now += self.step
        return self.now


def test_a_request_decides_whether_a_saved_session_wakes_at_the_time_it_came() -> None:
    """A full store that frees a place as the request goes on never wakes a dropped session."""
    clock = _MovingClock()
    with mock.patch.object(session_module, "time", clock):
        store = SessionStore(
            lambda: (HelloMainView(), None),
            ttl=10,
            max_sessions=2,
            hibernation=Hibernation(5.0, 1),
        )
        saved = store.get_or_create(None)
        assert saved is not None
        assert store.get_or_create(None) is not None
        clock.now = 6.0
        store.hibernate_idle()  # the first one only: the disk has room for one
        assert not store.is_at_hand(saved[0])
        assert store.get_or_create(None) is not None  # the memory is full
        clock.now = 9.5
        store.get("forged")  # another request: it checks every session, all still in time

        # in time as the request comes, both sessions of time 0 expired as it goes on
        clock.now, clock.step = 9.98, 0.01
        assert store.get(saved[0]) is None  # no room to wake it, as it came
        clock.step = 0.0

        assert not store.is_at_hand(saved[0])  # still on disk, until it expires


def test_a_saved_session_opens_only_under_an_id_the_server_makes(
    app: _HelloApp, tmp_path: Path
) -> None:
    saved = tmp_path / "saved"
    saved.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "study").write_text("{}")
    sessions: SessionStore = app.create_starlette_app(saved_sessions=saved).state.sessions

    # e.g. a cookie signed with the key, and so trusted: still never a path elsewhere
    assert sessions.get("../outside") is None
    assert (outside / "study").exists()
    # an id the server could have made, but saved by none: e.g. a crashed process's
    assert sessions.get("a" * 43) is None
    sessions.drop("a" * 43)  # e.g. by two requests at once, each told it closed
    assert app.session_views == []


class _SlowGreetingApp(_HelloApp):
    """A greeting whose message times out while the request that showed it still runs."""

    def __init__(self) -> None:
        super().__init__()
        self.messages_seen_by_the_request: list[str] = []
        self.timer_waiting = threading.Event()

    @override
    def setup_session(self, main_view: HelloMainView) -> None:
        super().setup_session(main_view)
        main_view.status_bar.timeout = 0.05

        # connected after the greeting, so it runs once "Hello, ...!" is shown
        def slow_callback(_text: str) -> None:
            assert self.timer_waiting.wait(10)
            self.messages_seen_by_the_request.append(main_view.status_bar.message)

        main_view.form.name.text_edited.connect(slow_callback)


def test_a_message_timer_waits_for_the_request_holding_the_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _SlowGreetingApp()
    starlette_app = app.create_starlette_app()
    with _Browser(starlette_app) as client:
        client.get("/")
        main_view = app.session_views[0]
        session = _session_of(starlette_app, client)
        lock = session.lock

        class WatchedLock:
            def __enter__(self) -> None:
                if not lock.acquire(blocking=False):
                    if isinstance(threading.current_thread(), threading.Timer):
                        app.timer_waiting.set()  # the timer found the request holding the lock
                    lock.acquire()

            def __exit__(self, *_exc: object) -> None:
                lock.release()

        monkeypatch.setattr(session, "lock", WatchedLock())

        _type_name(client, main_view, "Bob")

        # the timer couldn't touch the tree mid-request: the clear waited for the lock
        assert app.messages_seen_by_the_request == ["Hello, Bob!"]
        deadline = time.monotonic() + 2
        while main_view.status_bar.message and time.monotonic() < deadline:
            time.sleep(0.01)
        assert main_view.status_bar.message == ""


def test_a_page_of_an_ended_session_reloads_rather_than_act_on_the_new_one(
    app: _HelloApp, main_view: HelloMainView, client: TestClient
) -> None:
    ended_tag = _page_tag(client.get("/").text)
    client.post(
        f"/_composeui/widget/{_action_id(main_view.file_menu.exit_app)}",
        data={"event": "triggered"},
    )
    current_tag = _page_tag(client.get("/").text)  # e.g. another tab: the cookie's new session
    _, new_view = app.session_views
    # an id that the ended page shows names a view of the new session: a field's id is the same
    field_id = _field_id(new_view.form.name)
    save_id = _action_id(new_view.file_menu.save)
    saves = _count(new_view.file_menu.save.triggered)

    stale = client.post(
        f"/_composeui/widget/{field_id}",
        data={"value": "x", "event": "input"},
        headers={SESSION_TAG_HEADER: ended_tag},
    )
    # Save's form, which carries no header
    stale_save = client.post(
        "/_composeui/state/download",
        data={"trigger": save_id, SESSION_TAG_FIELD: ended_tag},
        follow_redirects=False,
    )
    current = client.post(
        f"/_composeui/widget/{field_id}",
        data={"value": "y", "event": "input"},
        headers={SESSION_TAG_HEADER: current_tag},
    )
    current_save = client.post(
        "/_composeui/state/download", data={"trigger": save_id, SESSION_TAG_FIELD: current_tag}
    )

    assert stale.headers["hx-refresh"] == "true"
    # the cookie's session lives on: it may be the page's, woken from the disk
    assert stale.headers["x-composeui-reloaded"] == "outdated"
    # never the cookie's session's page, which would look saved
    assert stale_save.status_code == 409
    assert "This page is out of date" in stale_save.text
    assert "hx-refresh" not in current.headers
    assert "attachment" in current_save.headers["content-disposition"]
    assert new_view.form.name.text == "y"
    assert len(saves) == 1


def _views_under(view: View) -> Iterator[View]:
    yield view
    for child_view in view.children_views:
        yield from _views_under(child_view)


@pytest.mark.parametrize("main_view_type", _MAIN_VIEW_TYPES)
def test_a_session_makes_only_the_signals_something_connects(
    main_view_type: type[MainView], tmp_path: Path
) -> None:
    """A view's signal is made on its first read: walking the views must not read them all."""
    view = main_view_type()
    session = WebSession(view)  # built, wired and rendered
    session.page_html()
    view.set_language("fr")
    view.save_state(tmp_path / f"study{view.extension}")
    view.reset_state()

    unconnected = [
        f"{type(each).__name__}.{name}"
        for each in _views_under(view)
        for name, signal in made_signals(each)
        # what the test checks is internal: no public API tells a signal's callbacks
        if len(signal._callbacks) == 0  # noqa: SLF001
    ]
    assert unconnected == []
    session.close()


#: each tab of a browser has a session of its own, which its address names
_PER_TAB = WebSettings(session_per_tab=True)


def test_each_tab_of_a_browser_has_a_session_of_its_own_that_its_reload_and_save_keep() -> None:
    app = _HelloApp(_PER_TAB)
    with _Browser(app.create_starlette_app()) as browser:
        first_address, first_tab = _open_tab(browser)
        _type_name(browser, app.session_views[0], "Bob", first_tab)
        second_address, second_tab = _open_tab(browser)  # the same cookie
        reloaded = browser.get(first_address).text
        second = browser.get(second_address).text
        # Save's form, which carries no header: its fields as the page wrote them, and its
        # button's
        save_form = _element(reloaded, "cui-save").descendants
        fields = {field["name"] or "": field.get("value") or "" for _, field in save_form}
        save = _action_id(app.session_views[0].file_menu.save)
        saved = browser.post("/_composeui/state/download", data={**fields, "trigger": save})

    assert first_tab != second_tab
    assert len(app.session_views) == 2
    assert 'value="Bob"' in reloaded
    assert 'value="Bob"' not in second
    assert saved.status_code == 200
    assert "attachment" in saved.headers["content-disposition"]


def test_with_a_session_per_tab_an_address_of_no_page_keeps_no_session() -> None:
    """A browser asks for addresses of its own, such as its icon's, which no tab shows."""
    app = _HelloApp(WebSettings(session_per_tab=True, max_sessions=1))
    with _Browser(app.create_starlette_app()) as browser:
        icon = browser.get("/favicon.ico")
        built_for_icon = len(app.session_views)
        nowhere = browser.get("/nowhere")
        page = browser.get("/")

    assert (icon.status_code, nowhere.status_code) == (404, 404)
    assert built_for_icon == 0  # no route has a dot: the icon's costs no session
    assert page.status_code == 200  # the session built for /nowhere left its place


@pytest.mark.parametrize("main_view_type", [HelloMainView, PagesMainView])
def test_with_a_session_per_tab_a_client_without_cookies_is_told_and_keeps_no_session(
    main_view_type: type[MainView],
) -> None:
    """A client that keeps no cookie, such as a script's check of the server, reads `/`.

    It comes to its tab's address without the cookie that ties the tab to its browser. A
    page with no router is shown at `/`, one with a router at its first page's address.
    """
    app = WebApplication(
        build_main_view=main_view_type,
        settings=WebSettings(session_per_tab=True, max_sessions=1),
    )
    web = app.create_starlette_app()
    with _Browser(web) as client, _Browser(web) as browser:
        answers = [client.get("/", follow_redirects=False)]
        while answers[-1].status_code == 303 and len(answers) < 10:  # urllib's limit
            client.cookies.clear()
            answers.append(client.get(answers[-1].headers["location"], follow_redirects=False))
        # the server kept no session for the client: the one place is free for a browser
        _open_tab(browser)

    assert [answer.status_code for answer in answers] == [303, 200]
    assert "needs cookies" in answers[-1].text
    assert "set-cookie" not in answers[-1].headers


def test_with_a_session_per_tab_a_client_without_cookies_leaves_no_session_on_disk() -> None:
    """A new tab's session goes to disk before the client comes back without the cookie."""
    app = _IdleGuestbookApp(settings=WebSettings(session_idle=0.05, session_per_tab=True))
    clock = _Clock()
    web = app.create_starlette_app()
    with (
        mock.patch.object(session_module, "time", clock),
        _Browser(web) as browser,
        _Browser(web) as client,
    ):
        address = browser.get("/", follow_redirects=False).headers["location"]
        clock.now += 1.0
        _wait_until_saved(app)
        answer = client.get(address, follow_redirects=False)  # without the browser's cookie
        # the browser that made it, with its cookie, finds no session to wake
        later = browser.get(address, follow_redirects=False)

    assert answer.status_code == 200
    assert "needs cookies" in answer.text
    assert later.status_code == 303


def test_with_a_session_per_tab_a_tab_woken_by_its_browser_stays_its_own() -> None:
    """A new tab's session goes to disk before its browser follows the redirect to it."""
    app = _IdleGuestbookApp(settings=WebSettings(session_idle=0.05, session_per_tab=True))
    clock = _Clock()
    web = app.create_starlette_app()
    with (
        mock.patch.object(session_module, "time", clock),
        _Browser(web) as browser,
        _Browser(web) as client,
    ):
        address = browser.get("/", follow_redirects=False).headers["location"]
        clock.now += 1.0
        _wait_until_saved(app)
        _, tab = _open_tab(browser, address)  # woken by its browser, which shows its page
        # e.g. the address in a proxy's log, read by a script that keeps no cookie
        copied = client.get(address, follow_redirects=False)
        reloaded = browser.get(address, follow_redirects=False)

    assert copied.status_code == 303  # a session of its own
    assert reloaded.status_code == 200  # the tab's session is still there
    assert f'data-session-tab="{tab}"' in reloaded.text


def test_with_a_session_per_tab_exit_ends_its_tab_s_session_only() -> None:
    app = _HelloApp(_PER_TAB)
    with _Browser(app.create_starlette_app()) as browser:
        _, first_tab = _open_tab(browser)
        _, second_tab = _open_tab(browser)
        first, second = app.session_views
        exited = browser.post(
            f"/_composeui/widget/{_action_id(first.file_menu.exit_app)}",
            data={"event": "triggered"},
            headers={TAB_HEADER: first_tab},
        )
        stale = browser.post(
            f"/_composeui/widget/{_field_id(first.form.name)}",
            data={"value": "x", "event": "input"},
            headers={TAB_HEADER: first_tab},
        )
        _type_name(browser, second, "Bob", second_tab)

    assert exited.headers["hx-redirect"] == "/"
    assert stale.headers["hx-refresh"] == "true"
    assert stale.headers["x-composeui-reloaded"] == "ended"
    assert second.form.name.text == "Bob"


def test_with_a_session_per_tab_an_idle_session_wakes_at_its_tab_s_address() -> None:
    app = _IdleGuestbookApp(settings=WebSettings(session_idle=0.05, session_per_tab=True))
    clock = _Clock()
    with (
        mock.patch.object(session_module, "time", clock),
        _Browser(app.create_starlette_app()) as browser,
    ):
        address, tab = _open_tab(browser)
        _type_name(browser, app.session_views[0], "Bob", tab)
        clock.now += 1.0
        _wait_until_saved(app)
        woken = browser.get(address)

    assert str(woken.url) == address
    assert 'value="Bob"' in woken.text
    assert f'data-session-tab="{tab}"' in woken.text  # its requests still name it
    assert len(app.session_views) == 2  # built again, and opened


def test_save_tells_the_user_simply_and_the_log_which_field_can_t_be_saved(
    caplog: pytest.LogCaptureFixture,
) -> None:
    main_view = HelloMainView()
    set_references(main_view, main_view, None)  # as an application does
    session = WebSession(main_view)
    main_view.form.name.text = cast("Any", b"Ada")  # which no study holds
    assert session.save(_widget_id(main_view.file_menu.save.renderer)) is None
    told = session.poll_jobs().body
    assert UNSAVABLE_MESSAGE in unescape(told)
    assert "form.name.text can't be saved: bytes isn't" in caplog.text
    session.close()


@define_view
class _SlowOpenMainView(MainView):
    """Its Open, once the file is read, waits for the test."""

    extension = ".slow"

    name: InputView = child(InputView)
    file: FileUploadView = child(FileUploadView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.is_opening = threading.Event()
        self.go_on = threading.Event()
        self.loaded.connect(self._wait_opened)

    def _wait_opened(self) -> None:
        if self.state_filepath is not None:  # not as the session starts
            self.is_opening.set()
            assert self.go_on.wait(30)


class _Asked:
    """A session's lock that tells when a request asks for it."""

    def __init__(self, lock: PageLock) -> None:
        self._lock = lock
        self.asked = threading.Event()

    def __enter__(self) -> None:
        self.asked.set()
        self._lock.acquire()

    def __exit__(self, *_error: object) -> None:
        self._lock.release()


@pytest.mark.parametrize("sent", ["value", "file", "save"])
def test_what_was_sent_before_a_study_opened_is_not_done_on_that_study(sent: str) -> None:
    """Its route read it while the study was opening: it is about the study before."""
    starlette_app = WebApplication(build_main_view=_SlowOpenMainView).create_starlette_app()
    study = json.dumps({"name": {"text": "Zoe"}}).encode()
    with _Browser(starlette_app) as client:
        client.get("/")
        client.get("/")  # with the cookie that the first one gave
        session = _session_of(starlette_app, client)
        main_view = session.main_view
        assert isinstance(main_view, _SlowOpenMainView)
        widget_id = _widget_id((main_view.file if sent == "file" else main_view.name).renderer)

        def change() -> httpx.Response:
            if sent == "save":
                trigger = {"trigger": _action_id(main_view.file_menu.save)}
                response: httpx.Response = client.post("/_composeui/state/download", data=trigger)
            elif sent == "file":
                files = {"file": ("late.txt", b"late")}
                response = client.post(f"/_composeui/widget/{widget_id}/file", files=files)
            else:
                data = {"event": "input", "value": "Late"}
                response = client.post(f"/_composeui/widget/{widget_id}", data=data)
            return response

        with ThreadPoolExecutor(2) as pool:
            try:
                opening = pool.submit(
                    client.post,
                    "/_composeui/state",
                    files={"file": ("zoe.slow", study)},
                    data={"trigger": _action_id(main_view.file_menu.open_file)},
                )
                assert main_view.is_opening.wait(30)
                with mock.patch.object(session, "lock", _Asked(session.lock)) as lock:
                    late = pool.submit(change)
                    assert lock.asked.wait(30)  # the route has the change, and waits
                    main_view.go_on.set()
                    answer = late.result(30)
                opening.result(30)
            finally:
                main_view.go_on.set()

        if sent == "save":
            assert answer.status_code == 204  # no file
            poll = client.get("/_composeui/jobs")
            assert "A study was opened: your last action was not done." in poll.text
            assert change().status_code == 200
            return
        assert main_view.name.text == "Zoe"
        assert main_view.file.file is None
        assert "A study was opened: your last action was not done." in answer.text
        assert _find(answer.text, widget_id) is not None  # as the study has it
        change()
        assert (
            (main_view.file.file is not None) if sent == "file" else (main_view.name.text == "Late")
        )
