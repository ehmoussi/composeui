"""Tests of the web routes: a widget's fragment, its events, and compressed responses.

Each route that acts answers what its request changed, whatever it changed.
"""

from __future__ import annotations

import sys

import pytest

pytest.importorskip("starlette")
# Starlette's test client: httpx2, which needs Python 3.11, or httpx before it
pytest.importorskip("httpx2" if sys.version_info >= (3, 11) else "httpx")

import re
import threading
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

import anyio
import anyio.to_thread
from attrs import Factory
from starlette.responses import Response, StreamingResponse
from starlette.routing import Mount, Route
from typing_extensions import override

from composeui.core.application import WebSettings
from composeui.core.view import (
    ActionView,
    ImageView,
    MainView,
    Menu,
    PickFileAction,
    child,
    define_view,
)
from composeui.webcore.order import PAGE_HEADER
from composeui.webcore.page import ANSWER_HEADER
from composeui.webcore.webapplication import WebApplication, _GZipMiddleware
from tests.pages import PagesMainView
from tests.webcore.support import _Browser, _Element, _element, _field_id, _find, _widget_id

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Sequence

    if sys.version_info >= (3, 11):
        import httpx2 as httpx
    else:
        import httpx
    from starlette.routing import BaseRoute
    from starlette.testclient import TestClient
    from starlette.types import Receive, Scope, Send

    from composeui.core.jobs import Job
    from composeui.core.view import View
    from tests.hello import HelloMainView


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
    pytest.param("/_composeui/state", "POST", _open_after_asking, id="open-after-asking"),
    pytest.param("/_composeui/state/download", "POST", _save, id="save"),
    pytest.param("/_composeui/log-out", "POST", _log_out, id="log-out"),
    pytest.param("/_composeui/jobs", "GET", _job_then(_jobs_poll), id="jobs-poll"),
    pytest.param("/_composeui/jobs", "GET", _job_then(_follow_poll), id="follow-poll"),
    pytest.param("/_composeui/widget/{widget_id}", "GET", _job_then(_fragment), id="fragment"),
]
#: the routes that only read, and what they send: no view that code changed
_READING = {
    ("/", "GET"): "a page's load: the whole page, as it now is",
    ("/{route}", "GET"): "a page's load: the whole page, as it now is",
    ("/_composeui/reload", "GET"): "whether the server restarted, for `--reload`",
    ("/_composeui/widget/{widget_id}/image", "GET"): "a chart's image, for a report",
    ("/_composeui/widget/{widget_id}/picture", "GET"): "an image view's file",
    ("/_composeui/widget/{widget_id}/mesh", "GET"): "a mesh's geometry",
    ("/_composeui/widget/{widget_id}/mesh-field", "GET"): "a mesh's field",
    ("/_composeui/widget/{widget_id}/mesh-deformation", "GET"): "a mesh's deformation",
    ("/_composeui/widget/{widget_id}/csv", "GET"): "a table's CSV, as a link does",
    ("/_composeui/widget/{widget_id}/text", "GET"): "a console's text, as a link does",
    ("/_composeui/download/{ticket}", "GET"): "a file that a post or a job kept",
    ("/_composeui/open/{ticket}", "GET"): "an address that a post or a job kept",
    ("/_composeui/state", "GET"): "the study, as a link does: it fires no Save",
    ("/_composeui/icon/{name}", "GET"): "an icon",
    ("/_composeui/style/theme.css", "GET"): "the app's colors",
    ("/_composeui/style/files/{name:path}", "GET"): "the app's style files",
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
