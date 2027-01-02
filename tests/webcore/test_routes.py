"""Tests of the web routes: a widget's fragment, its events, and compressed responses.

Each route that acts answers what its request changed, whatever it changed.
"""

from __future__ import annotations

import sys

import pytest

pytest.importorskip("starlette")
# Starlette's test client: httpx2, which needs Python 3.11, or httpx before it
pytest.importorskip("httpx2" if sys.version_info >= (3, 11) else "httpx")

import contextlib
import re
import sqlite3
import threading
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, Any, cast
from unittest import mock
from urllib.parse import urlsplit

import anyio
import anyio.to_thread
from attrs import Factory
from starlette.responses import Response, StreamingResponse
from starlette.routing import Mount, Route
from typing_extensions import override

from composeui.core.application import WebSettings
from composeui.core.sqlitemodel import (
    DatabaseModel,
    SqliteDatabase,
    SqliteSource,
    SqliteTable,
    shared,
    table,
)
from composeui.core.study import save_study
from composeui.core.view import (
    ActionView,
    ButtonView,
    ConsoleView,
    ImageView,
    MainView,
    Menu,
    PickFileAction,
    SourceColumn,
    SourceTableView,
    child,
    define_view,
)
from composeui.webcore import webapplication
from composeui.webcore.order import (
    LOST_HEADER,
    PAGE_FIELD,
    PAGE_HEADER,
    POST_HEADER,
    SHOWN_HEADER,
)
from composeui.webcore.page import ANSWER_HEADER, LEFT_HEADER, SESSION_TAG_HEADER
from composeui.webcore.rendertarget import call_in_session
from composeui.webcore.session import answering
from composeui.webcore.webapplication import WebApplication, WebModelApplication, _GZipMiddleware
from tests.hello import HelloMainView
from tests.pages import PagesMainView
from tests.webcore.support import (
    _action_id,
    _Browser,
    _Clock,
    _Element,
    _element,
    _field_id,
    _find,
    _HelloApp,
    _page_tag,
    _session_of,
    _widget_id,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterator, Sequence
    from pathlib import Path

    if sys.version_info >= (3, 11):
        import httpx2 as httpx
    else:
        import httpx
    from starlette.applications import Starlette
    from starlette.routing import BaseRoute
    from starlette.testclient import TestClient
    from starlette.types import Receive, Scope, Send

    from composeui.core.jobs import Job
    from composeui.core.view import View
    from composeui.webcore.session import WebSession


def test_unknown_widget_or_event_is_rejected(main_view: HelloMainView, client: TestClient) -> None:
    assert client.post("/_composeui/widget/cui-0-input", data={"event": "input"}).status_code == 404
    input_id = _field_id(main_view.form.name)
    assert client.post(f"/_composeui/widget/{input_id}", data={"event": "click"}).status_code == 400


def test_fetching_a_widget_returns_its_current_fragment(
    main_view: HelloMainView, client: TestClient
) -> None:
    status_bar = main_view.status_bar
    status_bar_id = _widget_id(status_bar.renderer)
    status_bar.timeout = 3.0
    status_bar.message = "Hello, Bob!"
    # what `show_message`'s timer does on the server, outside any request
    status_bar.clear_message()

    response = client.get(f"/_composeui/widget/{status_bar_id}")

    assert response.status_code == 200
    element = _element(response.text, status_bar_id)
    assert element.tag == "footer"
    assert element.text == ""
    assert "hx-get" not in element.attributes  # cleared: nothing left to fetch later
    assert "hx-swap-oob" not in element.attributes  # swapped by its own `outerHTML`
    assert client.get("/_composeui/widget/cui-0-status_bar").status_code == 404


def test_the_server_compresses_what_it_sends(client: TestClient) -> None:
    response = client.get("/", headers={"Accept-Encoding": "gzip"})

    assert response.headers["Content-Encoding"] == "gzip"


#: 1.6 MB: a thread compresses a body of 128 KiB or more
_LARGE_DRAWING = (
    b"<svg xmlns='http://www.w3.org/2000/svg'>" + b"<circle r='1.25'/>" * 90_000 + b"</svg>"
)


@define_view
class _DrawingMainView(MainView):
    drawing: ImageView = child(ImageView, image=_LARGE_DRAWING)


def _drawing_address(client: TestClient) -> str:
    match = re.search(
        r'src="(/_composeui/widget/[^"]+/picture\?version=[^"]+)"', client.get("/").text
    )
    assert match is not None
    return match.group(1)


class _HeldCompressor:
    """A `zlib` compressor that holds a large body until the test releases it."""

    def __init__(self, compressor: Any, reached: threading.Event, release: threading.Event) -> None:
        self._compressor = compressor
        self._reached = reached
        self._release = release

    def compress(self, data: bytes) -> bytes:
        if len(data) == len(_LARGE_DRAWING):
            self._reached.set()
            if not self._release.wait(10):
                msg = "no other request was answered while a large one was compressed"
                raise TimeoutError(msg)
        compressed: bytes = self._compressor.compress(data)
        return compressed

    def flush(self, *args: int) -> bytes:
        rest: bytes = self._compressor.flush(*args)
        return rest


def test_the_server_answers_the_other_requests_while_it_compresses_a_large_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Compressed on the event loop, a mesh of 12 MB held every session for 0.3 s."""
    reached, release = threading.Event(), threading.Event()
    compressobj = zlib.compressobj

    def held(*args: Any, **kwargs: Any) -> _HeldCompressor:
        return _HeldCompressor(compressobj(*args, **kwargs), reached, release)

    app = WebApplication(build_main_view=_DrawingMainView).create_starlette_app()
    with _Browser(app, {"Accept-Encoding": "gzip"}) as client, ThreadPoolExecutor(1) as executor:
        address = _drawing_address(client)
        monkeypatch.setattr(zlib, "compressobj", held)
        large = executor.submit(client.get, address)
        try:
            assert reached.wait(10)
            other = client.get("/_composeui/jobs")
            assert not large.done()
        finally:
            release.set()

        assert other.is_success
        response = large.result(10)

    assert response.headers["Content-Encoding"] == "gzip"
    assert response.num_bytes_downloaded < len(_LARGE_DRAWING) / 4
    assert response.content == _LARGE_DRAWING


def test_a_browser_without_gzip_gets_a_large_answer_as_it_is() -> None:
    app = WebApplication(build_main_view=_DrawingMainView).create_starlette_app()
    with _Browser(app, {"Accept-Encoding": "identity"}) as client:
        response = client.get(_drawing_address(client))

    assert "Content-Encoding" not in response.headers
    assert response.content == _LARGE_DRAWING


def test_an_answer_sent_in_pieces_of_any_size_is_compressed_whole() -> None:
    """The large pieces, which a thread compresses, and the small ones make one gzip."""
    pieces = [bytes([number]) * size for number, size in enumerate((200_000, 10, 300_000, 20))]
    middleware = _GZipMiddleware(
        StreamingResponse(iter(pieces)), minimum_size=1024, compresslevel=1
    )

    response = _Browser(middleware, {"Accept-Encoding": "gzip"}).get("/")

    assert response.headers["Content-Encoding"] == "gzip"
    assert response.content == b"".join(pieces)


def test_a_large_answer_leaves_while_the_routes_threads_are_all_taken() -> None:
    """The callbacks of other sessions can hold them all: the compression has its own."""

    async def answer(scope: Scope, receive: Receive, send: Send) -> None:
        threads = anyio.to_thread.current_default_thread_limiter()
        threads.total_tokens = 1
        async with threads:
            with anyio.fail_after(10):
                await Response(_LARGE_DRAWING)(scope, receive, send)

    middleware = _GZipMiddleware(answer, minimum_size=1024, compresslevel=1)

    response = _Browser(middleware, {"Accept-Encoding": "gzip"}).get("/")

    assert response.headers["Content-Encoding"] == "gzip"
    assert response.content == _LARGE_DRAWING


#: holds the job of `_ActingMainView` until the test has followed the click that started it
_RELEASE = threading.Event()


def _held(_job: Job[None, None]) -> None:
    if not _RELEASE.wait(10):
        msg = "the test didn't let the job end"
        raise TimeoutError(msg)


@define_view
class _ActsMenu(Menu):
    pick: PickFileAction = child(PickFileAction, text="Pick")
    run: ActionView = child(ActionView, text="Run")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.title = "Acts"


@define_view
class _ActingMainView(PagesMainView):
    """Acts the same way whatever the user does: a label, the page shown and the language."""

    app_title = "Acting"
    extension = ".acting"

    acts_menu: _ActsMenu = Factory(_ActsMenu)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        #: set once the job's callback acted
        self.job_acted = threading.Event()
        self.router.inputs.submit.clicked.connect(self.act)
        self.acts_menu.pick.file_picked.connect(lambda _path: self.act())
        self.acts_menu.run.triggered.connect(self._run)
        self.file_menu.open_file.triggered.connect(self.act)
        self.file_menu.save.triggered.connect(self.act)

    def act(self) -> None:
        self.router.results.total.text = "Acted"
        self.router.navigate("results")
        self.set_language("fr")

    def _run(self) -> None:
        job = self.jobs.start(_held)
        job.finished.connect(lambda _result: self.act())
        job.finished.connect(lambda _result: self.job_acted.set())

    @override
    def on_log_out(self) -> None:
        self.act()  # and stays


class _ActingApp(WebApplication[_ActingMainView]):
    def __init__(self) -> None:
        super().__init__(
            build_main_view=_ActingMainView,
            settings=WebSettings(user_header="Remote-User", logout_url="/bye"),
        )
        self.session_views: list[_ActingMainView] = []

    @override
    def setup_session(self, main_view: _ActingMainView) -> None:
        main_view.status_bar.timeout = 0
        self.session_views.append(main_view)


class _Page:
    """What a browser's page shows: its address, and the answers that it swapped in.

    It follows each answer as htmx and the page's scripts do: `HX-Redirect` and `HX-Refresh`
    load a page, `HX-Push-Url` and `HX-Replace-Url` change the address, and once Save's file
    came, the page asks for what Save's action changed.
    """

    def __init__(self, client: TestClient, app: _ActingApp) -> None:
        self.client = client
        client.headers[PAGE_HEADER] = "0" * 32
        #: the number of the next answer that swaps views
        self.next_answer = 1
        #: the app whose session's page it is
        self.app = app
        self.address = ""
        self.answers: list[str] = []
        self.load("/")

    def load(self, path: str) -> None:
        response = self.client.get(path)
        assert response.status_code == 200
        self.address = response.url.path
        self.answers = [response.text]

    def follow(self, response: httpx.Response) -> None:
        assert response.status_code == 200, response.text
        headers = response.headers
        if "hx-redirect" in headers:
            self.load(headers["hx-redirect"])
        elif headers.get("hx-refresh") == "true":
            self.load(self.address)
        elif "attachment" in headers.get("content-disposition", ""):
            self.follow(self.client.get("/_composeui/jobs"))
        else:
            # numbered whatever the route: the page shows the answers in this order
            assert headers[ANSWER_HEADER] == str(self.next_answer)
            self.next_answer += 1
            self.answers.append(response.text)
            address = headers.get("hx-push-url") or headers.get("hx-replace-url")
            if address is not None:
                self.address = urlsplit(address).path

    def shown(self, element_id: str) -> _Element:
        """Get the element as the page shows it: as the last answer that holds it swapped it."""
        for answer in reversed(self.answers):
            element = _find(answer, element_id)
            if element is not None:
                return element
        msg = f"the page shows no element with id {element_id!r}"
        raise AssertionError(msg)


def _post(page: _Page, view: View, path: str = "", **kwargs: Any) -> None:
    page.follow(page.client.post(f"/_composeui/widget/{_widget_id(view.renderer)}{path}", **kwargs))


def _click(page: _Page, main_view: _ActingMainView) -> None:
    _post(page, main_view.router.inputs.submit, data={"event": "click"})


def _pick(page: _Page, main_view: _ActingMainView) -> None:
    _post(page, main_view.acts_menu.pick, "/file", files={"file": ("notes.txt", b"notes")})


def _open(page: _Page, main_view: _ActingMainView, name: str, study: bytes) -> None:
    trigger = _widget_id(main_view.file_menu.open_file.renderer)
    files = {"file": (name, study)}
    page.follow(page.client.post("/_composeui/state", files=files, data={"trigger": trigger}))


def _acted_study(page: _Page) -> bytes:
    """Get a study as `act` leaves it, of another browser: opening it keeps what `act` did."""
    app = page.app
    # not as a context: its end would stop the app, and every session with it
    other = _Browser(page.client.app, headers=_USER)
    _click(_Page(other, app), app.session_views[-1])
    study: bytes = other.get("/_composeui/state").content
    return study


def _open_study(page: _Page, main_view: _ActingMainView) -> None:
    _open(page, main_view, "study.acting", _acted_study(page))
    assert main_view.state_filepath is not None  # opened, without a question


def _open_refused(page: _Page, main_view: _ActingMainView) -> None:
    _open(page, main_view, "study.txt", b"{}")


def _open_kept(page: _Page, main_view: _ActingMainView) -> None:
    """Name a study that the page keeps, over the limit: a refused body would show nothing."""
    trigger = _widget_id(main_view.file_menu.open_file.renderer)
    files = {"too_large": (None, "study.acting")}
    page.follow(page.client.post("/_composeui/state", files=files, data={"trigger": trigger}))
    assert "le fichier dépasse 5 Mio" in main_view.notification.message


def _open_after_asking(page: _Page, main_view: _ActingMainView) -> None:
    study = _acted_study(page)
    _post(page, main_view.router.inputs.name, data={"value": "Ada", "event": "change"})
    assert main_view.has_unsaved_changes()  # Open asks first
    _open(page, main_view, "study.acting", study)
    assert main_view.state_filepath is None
    _post(page, main_view.discard_changes, data={"event": "accept"})
    assert main_view.state_filepath is not None


def _save(page: _Page, main_view: _ActingMainView) -> None:
    trigger = _widget_id(main_view.file_menu.save.renderer)
    page.follow(page.client.post("/_composeui/state/download", data={"trigger": trigger}))


def _log_out(page: _Page, _main_view: _ActingMainView) -> None:
    page.follow(page.client.post("/_composeui/log-out"))


def _job_then(
    poll: Callable[[_Page, _ActingMainView], httpx.Response],
) -> Callable[[_Page, _ActingMainView], None]:
    """Run a job whose callback acts, then ask with `poll` until the page has its changes."""

    def steps(page: _Page, main_view: _ActingMainView) -> None:
        _post(page, main_view.acts_menu.run, data={"event": "triggered"})
        _RELEASE.set()
        for _ in range(200):  # the job's result, handed to the session at a request
            acted = main_view.job_acted.is_set()
            page.follow(poll(page, main_view))
            if acted:  # this answer followed the callback
                return
            time.sleep(0.05)
        msg = "the job's callback didn't run"
        raise AssertionError(msg)

    return steps


def _jobs_poll(page: _Page, _main_view: _ActingMainView) -> httpx.Response:
    response: httpx.Response = page.client.get("/_composeui/jobs")
    return response


def _follow_poll(page: _Page, _main_view: _ActingMainView) -> httpx.Response:
    response: httpx.Response = page.client.get("/_composeui/jobs?follow")
    return response


def _fragment(page: _Page, main_view: _ActingMainView) -> httpx.Response:
    widget_id = _widget_id(main_view.status_bar.renderer)
    response: httpx.Response = page.client.get(f"/_composeui/widget/{widget_id}")
    return response


_USER = {"Remote-User": "ada"}
#: each way a request acts: the route that answers it, and the user's steps
_ACTING = [
    pytest.param("/_composeui/widget/{widget_id}", "POST", _click, id="event"),
    pytest.param("/_composeui/widget/{widget_id}/file", "POST", _pick, id="file"),
    pytest.param("/_composeui/state", "POST", _open_study, id="open"),
    pytest.param("/_composeui/state", "POST", _open_refused, id="open-refused"),
    pytest.param("/_composeui/state", "POST", _open_kept, id="open-kept"),
    pytest.param("/_composeui/state", "POST", _open_after_asking, id="open-after-asking"),
    pytest.param("/_composeui/state/download", "POST", _save, id="save"),
    pytest.param("/_composeui/log-out", "POST", _log_out, id="log-out"),
    pytest.param("/_composeui/jobs", "GET", _job_then(_jobs_poll), id="jobs-poll"),
    pytest.param("/_composeui/jobs", "GET", _job_then(_follow_poll), id="follow-poll"),
    pytest.param("/_composeui/widget/{widget_id}", "GET", _job_then(_fragment), id="fragment"),
]
#: the routes that only read, and what they send: no view that code changed
_READING = {
    ("/", "GET"): "a page's load: the whole page, once its address set its `address_views`",
    ("/{route:path}", "GET"): "a page's load: as `/`",
    ("/_composeui/events", "GET"): "when the page should ask, which it does apart",
    ("/_composeui/reload", "GET"): "whether the server restarted, for `--reload`",
    ("/_composeui/widget/{widget_id}/image", "GET"): "a chart's image, for a report",
    ("/_composeui/widget/{widget_id}/picture", "GET"): "an image view's file",
    ("/_composeui/widget/{widget_id}/mesh", "GET"): "a mesh's geometry",
    ("/_composeui/widget/{widget_id}/mesh-field", "GET"): "a mesh's field",
    ("/_composeui/widget/{widget_id}/mesh-deformation", "GET"): "a mesh's deformation",
    ("/_composeui/widget/{widget_id}/mesh-text", "GET"): "the text where the mouse rests",
    ("/_composeui/widget/{widget_id}/csv", "GET"): "a table's CSV, as a link does",
    ("/_composeui/widget/{widget_id}/selection", "GET"): "the text of a copy, for the clipboard",
    ("/_composeui/widget/{widget_id}/text", "GET"): "a console's text, as a link does",
    ("/_composeui/download/{ticket}", "GET"): "a file that a post or a job kept",
    ("/_composeui/open/{ticket}", "GET"): "an address that a post or a job kept",
    ("/_composeui/state", "GET"): "the study, as a link does: it fires no Save",
    ("/_composeui/icon/{name}", "GET"): "an icon",
    ("/_composeui/style/theme.css", "GET"): "the app's colors",
    ("/_composeui/style/files/{name:path}", "GET"): "the app's style files",
    (
        "/_composeui/widget-files/{key}/{name:path}",
        "GET",
    ): "the files of a script of the app or of a package",
    ("/_composeui/static", "GET"): "the page's scripts and styles",
}


def _routes(routes: Sequence[BaseRoute], prefix: str = "") -> Iterator[tuple[str, str]]:
    """Give the path and method of each route, a mount's own included."""
    for route in routes:
        if isinstance(route, Mount):
            inner = getattr(route.app, "routes", None)
            if inner is None:
                yield prefix + route.path, "GET"
            else:
                yield from _routes(inner, prefix + route.path)
        elif isinstance(route, Route):
            for method in sorted((route.methods or {"GET"}) - {"HEAD"}):
                yield prefix + route.path, method


def test_each_route_either_shows_what_its_request_changed_or_only_reads() -> None:
    # a new route that acts gets a row in `_ACTING`; one that only reads, its reason here
    acting = {(param.values[0], param.values[1]) for param in _ACTING}
    routes = set(_routes(_ActingApp().create_starlette_app().routes))

    assert not acting & set(_READING)
    assert routes == acting | set(_READING)


@pytest.mark.parametrize(("path", "method", "steps"), _ACTING)
def test_a_page_shows_what_its_request_changed_whatever_the_route(
    path: str, method: str, steps: Callable[[_Page, _ActingMainView], None]
) -> None:
    """Each route that acts answers what the app's code changed: no route drops any of it."""
    del path, method  # the routes that `test_each_route_either...` checks
    _RELEASE.clear()
    app = _ActingApp()
    with _Browser(app.create_starlette_app(), headers=_USER) as client:
        page = _Page(client, app)
        main_view = app.session_views[0]
        assert page.address == "/inputs"

        steps(page, main_view)

        total = _widget_id(main_view.router.results.total.renderer)
        assert (page.address, page.shown(total).text) == ("/results", "Acted")
        assert page.shown("cui-page").attributes["data-language"] == "fr"


class _OtherTab:
    """A session's lock, which another tab's request takes just before a request, or just after.

    Before: as if the request waited for the lock while the other ran. After: as the request
    lets the lock go for the first time, whatever it still has to do.
    """

    def __init__(self, session: WebSession, ask: Callable[[], None], *, after: bool) -> None:
        self._lock = session.lock
        self._ask = ask
        self._after = after
        self._depth = 0
        self._has_asked = False
        session.lock = cast("Any", self)

    def _ask_once(self) -> None:
        if not self._has_asked:
            self._has_asked = True  # first: the other request takes this lock too
            self._ask()

    def __enter__(self) -> None:
        if not self._after:
            self._ask_once()
        self._lock.acquire()
        self._depth += 1

    def __exit__(self, *exc_info: object) -> None:
        self._depth -= 1
        is_free = self._depth == 0
        self._lock.release()
        if self._after and is_free:
            self._ask_once()


def _exit_in_another_tab(
    page: _Page,
    main_view: _ActingMainView,
    *,
    after: bool = False,
    answered: bool = True,
    tab: str | None = None,
) -> WebSession:
    """Have another tab's Exit end the session as the page's next request takes its lock.

    Without `answered`, Exit's event let the lock go, but its answer, which drops the
    session, didn't leave yet: what a request that waits for the lock finds first. `tab` is
    the id of the page whose Exit it is, if it names one.
    """
    session = _session_of(cast("Starlette", page.client.app), page.client, "ada")
    page.client.headers[SESSION_TAG_HEADER] = _page_tag(page.answers[0])
    # not as a context: its end would stop the app, and every session with it
    other = _Browser(page.client.app, headers=_USER)
    other.cookies.update(page.client.cookies)
    exit_id = _action_id(main_view.file_menu.exit_app)

    def leave() -> None:
        if answered:
            answer = other.post(f"/_composeui/widget/{exit_id}", data={"event": "triggered"})
            assert answer.headers["hx-redirect"] == "/"
        else:
            with answering(tab):
                session.handle_event(exit_id, "triggered", {})
            assert session.closed
        assert session.has_ended is answered

    _OtherTab(session, leave, after=after)
    return session


@contextlib.contextmanager
def _acting_page() -> Generator[tuple[_Page, _ActingMainView], None, None]:
    app = _ActingApp()
    with _Browser(app.create_starlette_app(), headers=_USER) as client:
        yield _Page(client, app), app.session_views[0]


def _has_acted(main_view: _ActingMainView) -> bool:
    return main_view.router.results.total.text == "Acted"


def _click_request(main_view: _ActingMainView) -> dict[str, Any]:
    url = f"/_composeui/widget/{_widget_id(main_view.router.inputs.submit.renderer)}"
    return {"method": "POST", "url": url, "data": {"event": "click"}}


def _pick_request(main_view: _ActingMainView) -> dict[str, Any]:
    url = f"/_composeui/widget/{_action_id(main_view.acts_menu.pick)}/file"
    return {"method": "POST", "url": url, "files": {"file": ("notes.txt", b"notes")}}


def _refused_request(main_view: _ActingMainView) -> dict[str, Any]:
    url = f"/_composeui/widget/{_action_id(main_view.acts_menu.pick)}/file"
    # a form with a file part, as the page sends it: the name of a file that it kept
    return {"method": "POST", "url": url, "files": {"too_large": (None, "notes.txt")}}


def _open_request(main_view: _ActingMainView) -> dict[str, Any]:
    return {
        "method": "POST",
        "url": "/_composeui/state",
        "files": {"file": ("study.acting", b"{}")},
        "data": {"trigger": _action_id(main_view.file_menu.open_file)},
    }


def _save_request(main_view: _ActingMainView) -> dict[str, Any]:
    return {
        "method": "POST",
        "url": "/_composeui/state/download",
        "data": {"trigger": _action_id(main_view.file_menu.save)},
    }


#: when the request gets the lock: once Exit's answer dropped the session, or before
_EXITS = pytest.mark.parametrize("answered", [True, False], ids=["dropped", "leaving"])


@_EXITS
@pytest.mark.parametrize(
    "request_of",
    [
        pytest.param(_click_request, id="click"),
        pytest.param(_pick_request, id="file"),
        pytest.param(_refused_request, id="file-refused"),
        pytest.param(_open_request, id="open"),
        pytest.param(lambda _view: {"method": "GET", "url": "/_composeui/jobs"}, id="jobs-poll"),
        pytest.param(
            lambda view: {
                "method": "GET",
                "url": f"/_composeui/widget/{_widget_id(view.status_bar.renderer)}",
            },
            id="fragment",
        ),
    ],
)
def test_a_request_that_waited_while_another_tab_exited_reloads_its_page(
    request_of: Callable[[_ActingMainView], dict[str, Any]], *, answered: bool
) -> None:
    with _acting_page() as (page, main_view):
        request = request_of(main_view)
        session = _exit_in_another_tab(page, main_view, answered=answered)

        answer: httpx.Response = page.client.request(**request)

        assert answer.headers["hx-refresh"] == "true"
        assert answer.headers["x-composeui-reloaded"] == "ended"  # the reloaded page says so
        assert answer.text == ""
        assert session.has_ended
        assert not _has_acted(main_view)
        assert main_view.notification.message == ""


@_EXITS
def test_a_repeated_post_that_waited_while_another_tab_exited_reloads_its_page(
    *, answered: bool
) -> None:
    with _acting_page() as (page, main_view):
        request = _click_request(main_view)
        page.client.request(**request, headers={POST_HEADER: "1"})
        session = _exit_in_another_tab(page, main_view, answered=answered)

        request["data"]["lost"] = "1"
        answer: httpx.Response = page.client.request(**request, headers={POST_HEADER: "2"})

        assert (answer.headers["hx-refresh"], answer.text) == ("true", "")
        assert session.has_ended


def test_a_session_saved_to_the_disk_while_a_request_waited_wakes_for_its_page() -> None:
    """Its page reloads, but doesn't say that the session ended: it lives on."""
    clock = _Clock()
    app = WebApplication(build_main_view=HelloMainView, settings=WebSettings(session_idle=5.0))
    with (
        mock.patch("composeui.webcore.session.time", clock),
        _Browser(app.create_starlette_app()) as client,
    ):
        client.get("/")
        session = _session_of(cast("Starlette", client.app), client)
        store = cast("Starlette", client.app).state.sessions

        def save() -> None:
            clock.now += 6.0  # behind a callback longer than `session_idle`
            store.hibernate_idle()
            assert session.has_ended

        _OtherTab(session, save, after=False)

        answer: httpx.Response = client.get("/_composeui/jobs")

        assert answer.headers["hx-refresh"] == "true"
        assert answer.headers["x-composeui-reloaded"] == "outdated"
        assert _session_of(cast("Starlette", client.app), client) is not session


def test_a_late_answer_doesn_t_put_back_the_cookie_that_another_tab_replaced() -> None:
    """Else the browser loses the session that it started after Exit, and the work in it."""
    with (
        mock.patch.object(webapplication, "_COOKIE_RENEWAL", 0.0),  # each answer renews it
        _acting_page() as (page, main_view),
    ):
        renewed = page.client.get("/_composeui/jobs")
        starlette = cast("Starlette", page.client.app)
        session = _session_of(starlette, page.client, "ada")
        other = _Browser(page.client.app, headers=_USER)
        other.cookies.update(page.client.cookies)

        def leave_and_start_again() -> None:
            exit_id = _action_id(main_view.file_menu.exit_app)
            other.post(f"/_composeui/widget/{exit_id}", data={"event": "triggered"})
            other.get("/")

        # while the upload of this tab waits
        _OtherTab(session, leave_and_start_again, after=False)
        late: httpx.Response = page.client.request(**_pick_request(main_view))

        assert "set-cookie" in renewed.headers
        assert late.headers["hx-refresh"] == "true"
        assert "set-cookie" not in late.headers
        assert len(page.app.session_views) == 2


@pytest.mark.parametrize(
    "request_of",
    [
        pytest.param(_pick_request, id="file"),
        pytest.param(_open_request, id="open"),
        pytest.param(lambda _view: {"method": "GET", "url": "/_composeui/jobs"}, id="jobs-poll"),
        pytest.param(
            lambda view: {
                "method": "POST",
                "url": f"/_composeui/widget/{_widget_id(view.router.inputs.submit.renderer)}",
                "data": {"event": "clicked"},
            },
            id="click",
        ),
        pytest.param(
            lambda view: {
                "method": "GET",
                "url": f"/_composeui/widget/{_widget_id(view.status_bar.renderer)}",
            },
            id="fragment",
        ),
    ],
)
def test_the_page_that_exits_goes_on_its_way_whatever_it_asks_meanwhile(
    request_of: Callable[[_ActingMainView], dict[str, Any]],
) -> None:
    """A reload would stop it, even on its way to the logout address, and blame the session.

    Nor can it stay: the network can have lost the answer that sent it there.
    """
    clock = _Clock()
    with (
        mock.patch("composeui.webcore.session.time", clock),
        _acting_page() as (page, main_view),
    ):
        request = request_of(main_view)
        exit_id = _action_id(main_view.file_menu.exit_app)
        gone = page.client.post(f"/_composeui/widget/{exit_id}", data={"event": "triggered"})
        # another user leaves just after
        colleague = _Browser(page.client.app, headers={"Remote-User": "bob", PAGE_HEADER: "2" * 32})
        colleague.get("/")
        next_gone = colleague.post(f"/_composeui/widget/{exit_id}", data={"event": "triggered"})

        own: httpx.Response = page.client.request(**request)
        followed = page.client.get("/_composeui/jobs?follow")
        page.client.headers[PAGE_HEADER] = "1" * 32
        other: httpx.Response = page.client.request(**request)
        page.client.headers[PAGE_HEADER] = "0" * 32
        clock.now += WebSettings().session_ttl - 1.0  # such as while a laptop is closed
        later: httpx.Response = page.client.request(**request)
        clock.now += 1.0
        too_late: httpx.Response = page.client.request(**request)

    assert gone.headers["hx-redirect"] == next_gone.headers["hx-redirect"] == "/"
    assert LEFT_HEADER not in gone.headers  # the page always follows this one
    for answer in (own, followed, later):
        assert answer.headers["hx-redirect"] == "/"
        assert answer.headers[LEFT_HEADER] == "true"
        assert "hx-refresh" not in answer.headers
    for answer in (other, too_late):
        assert "hx-redirect" not in answer.headers
        assert answer.headers["hx-refresh"] == "true"
        assert answer.headers["x-composeui-reloaded"] == "ended"


@pytest.mark.parametrize("address", ["/_composeui/jobs", "/_composeui/jobs?follow"])
def test_the_poll_that_waited_behind_its_own_page_s_exit_lets_the_page_go(address: str) -> None:
    """A reload would stop the page on its way, and say that the session ended.

    Nor does its answer renew the cookie: it can come after the next page's, whose session
    the browser would lose.
    """
    with (
        mock.patch.object(webapplication, "_COOKIE_RENEWAL", 0.0),  # each answer renews it
        _acting_page() as (page, main_view),
    ):
        own_page = page.client.headers[PAGE_HEADER]
        session = _exit_in_another_tab(page, main_view, answered=False, tab=own_page)

        answer: httpx.Response = page.client.get(address)

    assert answer.headers["hx-redirect"] == "/"
    assert answer.headers[LEFT_HEADER] == "true"
    assert "hx-refresh" not in answer.headers
    assert "set-cookie" not in answer.headers
    assert session.has_ended


def _exit_as(client: _Browser, app: _ActingApp, page: str) -> None:
    client.headers[PAGE_HEADER] = page
    client.get("/")
    exit_id = _action_id(app.session_views[-1].file_menu.exit_app)
    client.post(f"/_composeui/widget/{exit_id}", data={"event": "triggered"})


def test_a_page_that_logged_out_and_closed_goes_to_the_logout_address_for_its_user_alone() -> None:
    """Else the next user of the browser would be logged out by the page left open."""
    with _acting_page() as (page, main_view):
        main_view.file_menu.exit_app.triggered.connect(main_view.log_out)
        exit_id = _action_id(main_view.file_menu.exit_app)
        page.client.post(f"/_composeui/widget/{exit_id}", data={"event": "triggered"})

        own: httpx.Response = page.client.get("/_composeui/jobs")
        save = _save_request(main_view)
        save["data"][PAGE_FIELD] = page.client.headers[PAGE_HEADER]
        page.client.headers["Remote-User"] = "bob"
        others: list[httpx.Response] = [
            page.client.get("/_composeui/jobs"),
            page.client.get("/_composeui/jobs?follow"),
            page.client.request(**save),
        ]

    assert own.headers["hx-redirect"] == "/bye"
    assert own.headers[LEFT_HEADER] == "true"
    for answer in others:
        assert "hx-redirect" not in answer.headers
        assert "refresh" not in answer.headers


def test_the_pages_that_left_first_are_forgotten_past_the_limit_but_not_within_a_minute(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A client that ends sessions without end takes no more memory of the server."""
    monkeypatch.setattr("composeui.webcore.session._MAX_LEFT_PAGES", 1)
    clock = _Clock()
    app = _ActingApp()
    first, second, third, fourth = ("0" * 32, "1" * 32, "2" * 32, "3" * 32)
    with (
        mock.patch("composeui.webcore.session.time", clock),
        _Browser(app.create_starlette_app(), headers=_USER) as client,
    ):
        ends = [(first, 0.0), (second, 1.0), (third, 2.0), (first, 59.0), (fourth, 62.0)]
        for page, now in ends:
            clock.now = now
            _exit_as(client, app, page)

        addresses: list[str | None] = []
        for page in (first, second, third, fourth):
            client.headers[PAGE_HEADER] = page
            addresses.append(client.get("/_composeui/jobs").headers.get("hx-redirect"))

    assert addresses == ["/", None, None, "/"]


def test_a_page_that_left_is_known_for_a_minute_even_with_a_shorter_session_ttl() -> None:
    clock = _Clock()
    app = _HelloApp(WebSettings(session_ttl=10.0))
    with (
        mock.patch("composeui.webcore.session.time", clock),
        _Browser(app.create_starlette_app()) as client,
    ):
        client.headers[PAGE_HEADER] = "0" * 32
        client.get("/")
        exit_id = _action_id(app.session_views[0].file_menu.exit_app)
        client.post(f"/_composeui/widget/{exit_id}", data={"event": "triggered"})

        clock.now += 59.0  # the next page is slow
        slow: httpx.Response = client.get("/_composeui/jobs")
        clock.now += 1.0
        too_late: httpx.Response = client.get("/_composeui/jobs")

    assert slow.headers["hx-redirect"] == "/"
    assert too_late.headers["hx-refresh"] == "true"


@_EXITS
def test_save_as_its_own_page_leaves_sends_it_on_where_it_went(*, answered: bool) -> None:
    """A form's post stops the page on its way: the user would stay logged in after Log out."""
    with _acting_page() as (page, main_view):
        own_page = page.client.headers[PAGE_HEADER]
        save = _save_request(main_view)
        save["data"][PAGE_FIELD] = own_page
        if answered:
            exit_id = _action_id(main_view.file_menu.exit_app)
            page.client.post(f"/_composeui/widget/{exit_id}", data={"event": "triggered"})
        else:
            _exit_in_another_tab(page, main_view, answered=False, tab=own_page)

        answer: httpx.Response = page.client.request(**save)

    assert answer.headers["refresh"] == "0; url=/"
    assert "ended" not in answer.text


@_EXITS
def test_a_page_that_only_follows_other_sessions_stops_once_another_tab_exited(
    *, answered: bool
) -> None:
    with _acting_page() as (page, main_view):
        session = _exit_in_another_tab(page, main_view, answered=answered)

        answer: httpx.Response = page.client.get("/_composeui/jobs?follow")

        assert answer.status_code == 200
        assert "hx-get" not in answer.text  # asks no more
        assert session.has_ended


@_EXITS
def test_save_says_that_the_study_was_not_saved_once_another_tab_exited(*, answered: bool) -> None:
    with _acting_page() as (page, main_view):
        _exit_in_another_tab(page, main_view, answered=answered)

        answer: httpx.Response = page.client.request(**_save_request(main_view))

    assert answer.status_code == 409
    assert "content-disposition" not in answer.headers
    assert "Your session ended" in answer.text
    assert not _has_acted(main_view)


def test_exit_in_another_tab_cannot_close_the_model_between_save_s_action_and_its_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with _acting_page() as (page, main_view):
        session = _exit_in_another_tab(page, main_view, after=True)
        had_ended: list[bool] = []

        def noted(*args: Any, **kwargs: Any) -> None:
            had_ended.append(session.has_ended)
            save_study(*args, **kwargs)

        monkeypatch.setattr("composeui.webcore.session.save_study", noted)

        answer: httpx.Response = page.client.request(**_save_request(main_view))

    assert had_ended == [False]
    assert "attachment" in answer.headers["content-disposition"]
    assert _has_acted(main_view)
    assert session.has_ended


@_EXITS
def test_log_out_leaves_without_the_app_s_code_once_another_tab_exited(*, answered: bool) -> None:
    with _acting_page() as (page, main_view):
        _exit_in_another_tab(page, main_view, answered=answered)

        answer: httpx.Response = page.client.post("/_composeui/log-out")

    assert answer.headers["hx-redirect"] == "/bye"
    assert not _has_acted(main_view)


@_EXITS
def test_a_page_loaded_while_another_tab_exits_is_a_new_session_s(*, answered: bool) -> None:
    with _acting_page() as (page, main_view):
        ended_tag = _page_tag(page.answers[0])
        _exit_in_another_tab(page, main_view, answered=answered)

        page.load("/results?case=2")

        assert main_view.router.current_query != {"case": "2"}
        assert page.address == "/results"
        new_view = page.app.session_views[-1]
        assert new_view is not main_view
        assert new_view.router.current_query == {"case": "2"}
        assert _page_tag(page.answers[0]) != ended_tag


def test_an_app_without_pages_loaded_while_another_tab_exits_is_a_new_session_s(
    main_view: HelloMainView, client: TestClient
) -> None:
    ended_tag = _page_tag(client.get("/").text)
    session = _session_of(cast("Starlette", client.app), client)
    exit_id = _action_id(main_view.file_menu.exit_app)

    def leave() -> None:
        client.post(f"/_composeui/widget/{exit_id}", data={"event": "triggered"})

    _OtherTab(session, leave, after=False)

    page = client.get("/")

    assert page.status_code == 200
    assert session.has_ended
    assert _page_tag(page.text) != ended_tag


@_EXITS
def test_the_study_s_link_goes_to_the_page_once_another_tab_exited(*, answered: bool) -> None:
    with _acting_page() as (page, main_view):
        session = _exit_in_another_tab(page, main_view, answered=answered)

        answer: httpx.Response = page.client.get("/_composeui/state")

        assert session.has_ended
        # to the link again, which finds no session, then to a new session's page
        steps = [response.url.path for response in answer.history]
        assert steps[:3] == ["/_composeui/state", "/_composeui/state", "/"]
        assert _page_tag(answer.text) != session.page_tag


@pytest.mark.parametrize("opens", [False, True], ids=["log-out", "page-that-opens"])
def test_a_log_out_takes_its_own_page_away_not_the_one_that_asks_just_after(
    monkeypatch: pytest.MonkeyPatch, *, opens: bool
) -> None:
    monkeypatch.setattr(_ActingMainView, "on_log_out", lambda view: view.log_out())
    with _acting_page() as (page, main_view):
        session = _session_of(cast("Starlette", page.client.app), page.client, "ada")
        # not as a context: its end would stop the app, and every session with it
        other = _Browser(page.client.app, headers=_USER)
        other.cookies.update(page.client.cookies)
        polled: list[bool] = []
        had_asked: list[bool] = []
        log_out = MainView.log_out

        def noted(view: MainView) -> None:
            had_asked.append(True)
            log_out(view)

        monkeypatch.setattr(_ActingMainView, "log_out", noted)
        main_view.router.route_changed.connect(lambda _route: main_view.log_out())

        def poll() -> None:
            assert had_asked  # the log out is on its way: this answer could take it
            polled.append("hx-redirect" in other.get("/_composeui/jobs").headers)

        _OtherTab(session, poll, after=True)

        answer: httpx.Response = (
            page.client.get("/results", follow_redirects=False)
            if opens
            else page.client.post("/_composeui/log-out")
        )

    assert answer.headers["location" if opens else "hx-redirect"] == "/bye"
    assert polled == [False]


def test_the_server_answers_the_other_requests_while_exit_waits_to_end_its_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Its end waits for the session's lock, which a job's callback can hold."""
    reached, release = threading.Event(), threading.Event()
    with _acting_page() as (page, main_view), ThreadPoolExecutor(1) as executor:
        session = _session_of(cast("Starlette", page.client.app), page.client, "ada")
        close = session.close

        def held() -> None:
            reached.set()
            if not release.wait(10):
                msg = "no other request was answered while Exit ended its session"
                raise TimeoutError(msg)
            close()

        monkeypatch.setattr(session, "close", held)
        address = f"/_composeui/widget/{_action_id(main_view.file_menu.exit_app)}"
        leaving = executor.submit(page.client.post, address, data={"event": "triggered"})
        try:
            assert reached.wait(10)
            assert page.client.get("/_composeui/jobs").is_success
            assert not leaving.done()
        finally:
            release.set()

        assert leaving.result(10).headers["hx-redirect"] == "/"


def _close_in_a_job(
    page: _Page,
    main_view: _ActingMainView,
    monkeypatch: pytest.MonkeyPatch,
    *,
    logs_out: bool = False,
) -> None:
    """Have a job's callback close the app, between two requests; with `logs_out`, log out too."""

    def leave(view: _ActingMainView) -> None:
        view.close()
        if logs_out:
            view.log_out()

    monkeypatch.setattr(_ActingMainView, "act", leave)
    _RELEASE.clear()
    _post(page, main_view.acts_menu.run, data={"event": "triggered"})
    _RELEASE.set()
    assert main_view.job_acted.wait(10)


@pytest.mark.parametrize("path", ["/_composeui/jobs", "/_composeui/jobs?follow", None])
def test_a_page_leaves_a_session_that_a_job_s_callback_closed(
    path: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _acting_page() as (page, main_view):
        session = _session_of(cast("Starlette", page.client.app), page.client, "ada")
        _close_in_a_job(page, main_view, monkeypatch)

        answer: httpx.Response = page.client.get(
            path or f"/_composeui/widget/{_widget_id(main_view.status_bar.renderer)}"
        )

        assert answer.headers["hx-redirect"] == "/"
        assert session.has_ended


@pytest.mark.parametrize("address", ["/results", "/"])
def test_a_page_loaded_once_a_job_s_callback_closed_the_app_is_a_new_session_s(
    address: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _acting_page() as (page, main_view):
        _close_in_a_job(page, main_view, monkeypatch)

        page.load(address)

        assert page.app.session_views[-1] is not main_view
        assert len(page.app.session_views) == 2


def test_a_page_loaded_once_a_job_s_callback_closed_and_logged_out_goes_to_the_logout_address(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with _acting_page() as (page, main_view):
        session = _session_of(cast("Starlette", page.client.app), page.client, "ada")
        _close_in_a_job(page, main_view, monkeypatch, logs_out=True)

        answer: httpx.Response = page.client.get("/results", follow_redirects=False)

        assert answer.headers["location"] == "/bye"
        assert session.has_ended


def test_an_app_that_closes_each_session_as_it_starts_still_shows_its_page() -> None:
    """A new session in its place would close too, and send the browser on without end."""

    class _ClosingApp(WebApplication[HelloMainView]):
        @override
        def setup_session(self, main_view: HelloMainView) -> None:
            main_view.close()

    app = _ClosingApp(build_main_view=HelloMainView)
    with _Browser(app.create_starlette_app()) as client:
        assert client.get("/").status_code == 200
        assert client.get("/").status_code == 200


class _Names(SqliteTable):
    create = "CREATE TABLE name(text TEXT NOT NULL);"


class _Book(SqliteDatabase):
    names = table(_Names)


class _BookModel(DatabaseModel):
    book: _Book


@define_view
class _BookMainView(MainView):
    add: ButtonView = child(ButtonView, text="Add")
    load: ButtonView = child(ButtonView, text="Load")
    log: ConsoleView = child(ConsoleView)
    names: SourceTableView = child(SourceTableView, export_filename="names.csv")


class _BookApp(WebModelApplication[_BookMainView, _BookModel]):
    """An app whose sessions share a file, at the version that it opened."""

    def __init__(self, path: Path, settings: WebSettings | None = None) -> None:
        class OwnBook(_Book):  # the process keeps one per class
            pass

        class Model(_BookModel):
            book = shared(OwnBook, location=path)

        super().__init__(build_main_view=_BookMainView, build_model=Model, settings=settings)

    @override
    def setup_model(self, main_view: _BookMainView, model: _BookModel) -> None:
        names = model.book.names

        def add() -> None:
            main_view.add.text = "Add another"
            with names.connection() as db:
                db.execute("INSERT INTO name VALUES ('Ada')")

        def read(_result: None) -> None:
            names.fetch_column("SELECT text FROM name")

        main_view.add.clicked.connect(add)
        main_view.load.clicked.connect(
            lambda: main_view.jobs.start(lambda _job: None).finished.connect(read)
        )
        main_view.names.source = SqliteSource(
            names,
            "SELECT rowid AS id, text FROM name",
            id_column="id",
            columns=[SourceColumn("text", "Name")],
        )


@contextlib.contextmanager
def _outdated_book(
    path: Path, settings: WebSettings | None = None
) -> Generator[tuple[_Browser, WebSession, _BookMainView]]:
    """Open the page of a session, with a name in its table, then upgrade the file.

    As another process does, with a connection of its own.
    """
    with _Browser(_BookApp(path, settings).create_starlette_app()) as browser:
        browser.get("/")
        session = _session_of(cast("Starlette", browser.app), browser)
        main_view = cast("_BookMainView", session.main_view)
        main_view.add.clicked.emit()
        main_view.add.text = "Add"
        browser.get("/")
        with contextlib.closing(sqlite3.connect(path)) as db:
            db.execute("PRAGMA user_version = 2")
        yield browser, session, main_view


def _click_book(browser: _Browser, button: ButtonView) -> httpx.Response:
    answer: httpx.Response = browser.post(
        f"/_composeui/widget/{_widget_id(button.renderer)}",
        data={"event": "click"},
        headers={"HX-Request": "true"},
    )
    return answer


def _poll(browser: _Browser) -> httpx.Response:
    answer: httpx.Response = browser.get("/_composeui/jobs", headers={"HX-Request": "true"})
    return answer


_RESTART = "Another version of the app updated the data. Restart the app, or ask"


def test_a_click_refused_by_an_upgraded_database_tells_the_user_in_its_answer(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "book.sqlite"
    with _outdated_book(path) as (browser, _, main_view):
        answers = [_click_book(browser, main_view.add) for _ in range(2)]

    assert [answer.status_code for answer in answers] == [200, 200]
    assert answers[0].headers["hx-reswap"] == "none"  # the button stays
    notice = _element(answers[0].text, _widget_id(main_view.notification.renderer))
    assert notice.text.startswith(_RESTART)
    # what the callback changed before the refusal
    assert _element(answers[0].text, _widget_id(main_view.add.renderer)).text == "Add another"
    assert "content-security-policy" in answers[0].headers
    # once, for the person who runs the server: not at each request
    assert [record.message for record in caplog.records if str(path) in record.message] == [
        f"{path}: {_RESTART} the person who runs it to."
    ]


def test_a_lost_answer_s_notice_of_a_table_that_a_database_refuses_comes_again(
    tmp_path: Path,
) -> None:
    with _outdated_book(tmp_path / "book.sqlite") as (browser, session, main_view):
        browser.headers[PAGE_HEADER] = "0" * 32
        call_in_session(session, lambda: main_view.set_language("fr"))
        assert "a mis à jour les données" in _poll(browser).text

        browser.headers.update({SHOWN_HEADER: "1", LOST_HEADER: "1"})
        answer = _poll(browser)

    notice = _element(answer.text, _widget_id(main_view.notification.renderer))
    assert "a mis à jour les données" in notice.text


def test_a_page_refused_by_an_upgraded_database_says_it_in_a_page_of_its_own(
    tmp_path: Path,
) -> None:
    """A new session draws its table, whose rows can't be read."""
    with _outdated_book(tmp_path / "book.sqlite") as (browser, _, _):
        browser.cookies.clear()

        answer = browser.get("/")

    assert answer.status_code == 409
    assert _RESTART in answer.text
    assert "content-security-policy" in answer.headers


@pytest.mark.parametrize("asks", ["poll", "click", "table"])
def test_a_table_that_an_upgraded_database_refuses_leaves_out_nothing_else_of_an_answer(
    tmp_path: Path, asks: str
) -> None:
    with _outdated_book(tmp_path / "book.sqlite") as (browser, session, main_view):

        def change() -> None:  # as a job's callback does
            main_view.set_language("fr")  # the table reads its rows again as it's drawn
            main_view.load.text = "Relire"
            main_view.log.append("ligne un\n")

        call_in_session(session, change)

        if asks == "table":  # its own fragment, such as a refresh
            answer: httpx.Response = browser.get(
                f"/_composeui/widget/{_widget_id(main_view.names.renderer)}",
                headers={"HX-Request": "true"},
            )
        else:
            answer = _poll(browser) if asks == "poll" else _click_book(browser, main_view.add)

    assert answer.status_code == 200
    assert "a mis à jour les données. Redémarrez l" in answer.text
    assert _element(answer.text, _widget_id(main_view.load.renderer)).text == "Relire"
    assert "ligne un" in answer.text


@pytest.mark.filterwarnings(
    "ignore::pytest.PytestUnhandledThreadExceptionWarning"  # the job's thread reports it
)
def test_a_job_s_callback_refused_by_an_upgraded_database_tells_the_user_at_the_next_poll(
    tmp_path: Path,
) -> None:
    with _outdated_book(tmp_path / "book.sqlite") as (browser, _, main_view):
        _click_book(browser, main_view.load)
        answers = []
        for _ in range(200):
            answers.append(_poll(browser).text)
            if _RESTART in answers[-1]:
                break
            time.sleep(0.02)

    assert _RESTART in answers[-1]


def test_a_refused_click_still_leaves_the_page_that_a_job_closed(tmp_path: Path) -> None:
    """As it logs out the user whom a job logged out: the same answer says both."""
    with _outdated_book(tmp_path / "book.sqlite") as (browser, session, main_view):
        call_in_session(session, main_view.close)

        answer = _click_book(browser, main_view.add)

    assert answer.headers["hx-redirect"] == "/"


def test_a_click_whose_session_can_t_wake_on_an_upgraded_database_reloads_the_page(
    tmp_path: Path,
) -> None:
    """The page then loads as one that says why, which asks for nothing."""
    clock = _Clock()
    settings = WebSettings(session_idle=5.0)
    with (
        mock.patch("composeui.webcore.session.time", clock),
        _outdated_book(tmp_path / "book.sqlite", settings) as (browser, _, main_view),
    ):
        clock.now += 6.0
        cast("Starlette", browser.app).state.sessions.hibernate_idle()

        answer = _click_book(browser, main_view.add)
        reloaded = browser.get("/")

    assert answer.headers["hx-refresh"] == "true"
    assert reloaded.status_code == 409
    assert _RESTART in reloaded.text


def test_a_refused_click_whose_session_ends_meanwhile_reloads_the_page(tmp_path: Path) -> None:
    """E.g. by Exit in another tab, between the refusal and its answer."""
    with _outdated_book(tmp_path / "book.sqlite") as (browser, session, main_view):

        def refused_as_it_ends() -> None:
            try:
                main_view.add.clicked.emit()
            finally:
                session.close()

        main_view.load.clicked.connect(refused_as_it_ends)

        answer = _click_book(browser, main_view.load)

    assert answer.headers["hx-refresh"] == "true"


def test_an_export_refused_by_an_upgraded_database_is_no_empty_file(tmp_path: Path) -> None:
    with _outdated_book(tmp_path / "book.sqlite") as (browser, session, main_view):
        address = f"/_composeui/widget/{_widget_id(main_view.names.renderer)}/csv"
        answer = browser.get(session.resource_url(address))

    assert answer.status_code == 409
    assert _RESTART in answer.text
