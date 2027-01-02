"""Tests of the stream that tells a page when to ask (`GET /_composeui/events`).

They run the app itself on the test's loop: the test client reads an answer whole, and this one
has no end. What the page does with it is in `tests/test_browser.py`.
"""

from __future__ import annotations

import sys

import pytest

pytest.importorskip("starlette")
# Starlette's test client: httpx2, which needs Python 3.11, or httpx before it
pytest.importorskip("httpx2" if sys.version_info >= (3, 11) else "httpx")

import asyncio
import contextlib
import gzip
import signal
import threading
import time
import tracemalloc
from typing import TYPE_CHECKING, Any, cast
from unittest import mock

from composeui.core._sharedwrites import SHARED_WRITES
from composeui.core.application import WebSettings
from composeui.core.jobs import DisplayDelay, Job
from composeui.core.view import ButtonView, LabelView, MainView, child, define_view
from composeui.webcore import push
from composeui.webcore.push import PageStreams
from composeui.webcore.webapplication import WebApplication
from tests.webcore.support import _Browser, _page_tag, _session_of
from tests.webcore.test_routes import _BookApp, _BookMainView

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Generator, Mapping
    from pathlib import Path

    from starlette.applications import Starlette
    from starlette.types import Message

    from composeui.webcore.session import WebSession

OPENED, CHANGED, BEAT = push.OPENED, push.CHANGED, push.BEAT
#: seconds that a test waits for a message, or for the end, before it fails
_PATIENCE = 10.0


class _Stream:
    """The open answer of a page, as its server sends it."""

    def __init__(self) -> None:
        self.status = 0
        self.headers: dict[str, str] = {}
        self.events = asyncio.Queue[tuple[str, float]]()
        self.is_over = False
        self._is_read = False
        self._started = asyncio.Event()
        self._left = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

    async def open(self, browser: _Browser, headers: Mapping[str, str]) -> None:
        scope = {
            "type": "http",
            "method": "GET",
            "path": "/_composeui/events",
            "raw_path": b"/_composeui/events",
            "root_path": "",
            "query_string": b"",
            "scheme": "http",
            "server": ("localhost", 80),
            "headers": [
                (name.lower().encode(), value.encode())
                for name, value in {
                    "Host": browser.base_url.host,
                    "Cookie": "; ".join(f"{name}={value}" for name, value in _cookies(browser)),
                    "Accept-Encoding": "gzip",
                    "Sec-Fetch-Site": "same-origin",
                    **headers,
                }.items()
            ],
        }
        self._task = asyncio.ensure_future(browser.app(scope, self._receive, self._send))
        await asyncio.wait_for(self._started.wait(), _PATIENCE)

    async def _receive(self) -> Message:
        if not self._is_read:
            self._is_read = True
            return {"type": "http.request", "body": b"", "more_body": False}
        await self._left.wait()
        return {"type": "http.disconnect"}

    async def _send(self, message: Message) -> None:
        if message["type"] == "http.response.start":
            self.status = message["status"]
            self.headers = {name.decode(): value.decode() for name, value in message["headers"]}
            self._started.set()
            return
        for line in message.get("body", b"").decode().splitlines():
            if line.startswith("event: "):
                await self.events.put((line[len("event: ") :], time.monotonic()))
        self.is_over = not message.get("more_body", False)

    async def next(self) -> str:
        """Get the next message's name."""
        name, _ = await asyncio.wait_for(self.events.get(), _PATIENCE)
        return name

    async def next_at(self) -> float:
        """Get when the next message, of a change, was sent."""
        name, moment = await asyncio.wait_for(self.events.get(), _PATIENCE)
        assert name == CHANGED
        return moment

    async def end(self) -> None:
        """Wait until the server ends it."""
        assert self._task is not None
        await asyncio.wait_for(asyncio.shield(self._task), _PATIENCE)
        assert self.is_over

    async def leave(self) -> None:
        """Close the page."""
        self._left.set()
        assert self._task is not None
        await asyncio.wait_for(self._task, _PATIENCE)


def _cookies(browser: _Browser) -> list[tuple[str, str]]:
    return [(cookie.name, str(cookie.value)) for cookie in browser.cookies.jar]


@contextlib.asynccontextmanager
async def _open(browser: _Browser, **headers: str) -> AsyncGenerator[_Stream]:
    """Open the stream of `browser`'s page while the block runs."""
    stream = _Stream()
    await stream.open(browser, {name.replace("_", "-"): value for name, value in headers.items()})
    try:
        yield stream
    finally:
        await stream.leave()


def _streams(browser: _Browser) -> PageStreams:
    streams = cast("Starlette", browser.app).state.page_streams
    assert isinstance(streams, PageStreams)
    return streams


@contextlib.contextmanager
def _book(path: Path, *, browsers: int = 1) -> Generator[list[tuple[_Browser, _BookMainView]]]:
    """Open the page of each of the `browsers` of an app whose sessions share a file."""
    app = _BookApp(path / "book.sqlite").create_starlette_app()
    with _Browser(app) as first, contextlib.ExitStack() as stack:
        pages = [first, *(stack.enter_context(_Browser(app)) for _ in range(browsers - 1))]
        for page in pages:
            page.get("/")
        yield [(page, cast("_BookMainView", _session_of(app, page).main_view)) for page in pages]


@define_view
class _RunMainView(MainView):
    """A job that reports when the test says so, and ends when it says so."""

    run: ButtonView = child(ButtonView, text="Run")
    step: LabelView = child(LabelView, text="idle")


class _Run:
    """A job of a page, which the test drives."""

    def __init__(self, main_view: _RunMainView) -> None:
        self.main_view = main_view
        self._ends = threading.Event()
        self.job: Job[Any, Any] | None = None

    def start(self, *, delay: DisplayDelay | None = None) -> None:
        task = self.main_view.build_task(lambda _job: self._ends.wait(_PATIENCE))
        if delay is not None:
            task.display_delay = delay
        task.start()
        self.job = task._job  # noqa: SLF001 (what reports, as the task's function would)

    def report(self, text: str) -> None:
        """Report from another thread, as the job does."""
        job = self.job
        assert job is not None
        thread = threading.Thread(
            target=job.call_on_main_thread,
            args=(lambda: setattr(self.main_view.step, "text", text),),
        )
        thread.start()
        thread.join()

    def end(self) -> None:
        self._ends.set()


@contextlib.contextmanager
def _run_page() -> Generator[tuple[_Browser, _Run, WebSession]]:
    app = WebApplication(build_main_view=_RunMainView).create_starlette_app()
    with _Browser(app) as browser:
        browser.get("/")
        session = _session_of(app, browser)
        run = _Run(cast("_RunMainView", session.main_view))
        try:
            yield browser, run, session
        finally:
            run.end()


@pytest.mark.asyncio
async def test_a_page_hears_of_another_sessions_write_and_sees_it_as_it_asks(
    tmp_path: Path,
) -> None:
    with _book(tmp_path, browsers=2) as ((_, writer), (reader, _)):
        async with _open(reader) as stream:
            assert await stream.next() == OPENED
            writer.add.clicked.emit()
            assert await stream.next() == CHANGED
            assert "Ada" in reader.get("/_composeui/jobs?follow").text
            # told at once: nothing may hold it back
            assert stream.headers["content-type"].startswith("text/event-stream")
            assert stream.headers["cache-control"] == "no-store"
            assert stream.headers["x-accel-buffering"] == "no"  # else nginx keeps the messages
            assert "content-length" not in stream.headers


@pytest.mark.asyncio
async def test_an_open_stream_holds_no_compressor(tmp_path: Path) -> None:
    """It would take about 80 KiB for each open page."""
    with _book(tmp_path) as ((browser, _),):
        tracemalloc.start()
        try:
            async with _open(browser) as stream:
                assert await stream.next() == OPENED
                held = tracemalloc.take_snapshot().filter_traces(
                    [tracemalloc.Filter(inclusive=True, filename_pattern=gzip.__file__)]
                )
        finally:
            tracemalloc.stop()

    assert sum(trace.size for trace in held.traces) < 10_000


@pytest.mark.asyncio
async def test_writes_close_together_are_told_once_and_later_ones_half_a_second_apart(
    tmp_path: Path,
) -> None:
    with _book(tmp_path, browsers=2) as ((_, writer), (reader, _)):
        async with _open(reader) as stream:
            assert await stream.next() == OPENED
            for _ in range(5):
                writer.add.clicked.emit()
            first = await stream.next_at()
            for _ in range(2):  # the message of the first waits already as the second is made
                writer.add.clicked.emit()
                await asyncio.sleep(0.1)
            second = await stream.next_at()
            assert second - first >= push.FOLLOW_GAP * 0.9


@pytest.mark.asyncio
async def test_the_pages_hear_of_a_write_by_turns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A thousand pages would else ask at once."""
    monkeypatch.setattr(push, "_TURN", 0.15)
    with _book(tmp_path, browsers=3) as pages:
        async with contextlib.AsyncExitStack() as stack:
            streams = [await stack.enter_async_context(_open(page)) for page, _ in pages]
            for stream in streams:
                assert await stream.next() == OPENED
            pages[0][1].add.clicked.emit()
            told = [await stream.next_at() for stream in streams]

    assert told[1] - told[0] >= 0.1
    assert told[2] - told[1] >= 0.1


@pytest.mark.asyncio
async def test_many_pages_hear_less_often_while_the_writes_go_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Else the more pages follow, the more the server works, until it answers nobody in time."""
    monkeypatch.setattr(push, "_FOLLOW_ASKS", 2)
    with _book(tmp_path, browsers=2) as ((first, writer), (second, _)):
        async with _open(first) as stream, _open(second) as other:
            assert (await stream.next(), await other.next()) == (OPENED, OPENED)
            writer.add.clicked.emit()
            told = await stream.next_at()
            writer.add.clicked.emit()
            assert await stream.next_at() - told >= 0.9  # 2 pages, 2 asks a second


@pytest.mark.asyncio
async def test_a_page_that_follows_nobody_hears_of_no_write(tmp_path: Path) -> None:
    with _book(tmp_path) as ((reader, writer),), _run_page() as (browser, run, _):
        run.start()
        async with _open(browser) as stream, _open(reader) as follower:
            assert (await stream.next(), await follower.next()) == (OPENED, OPENED)
            writer.add.clicked.emit()
            assert await follower.next() == CHANGED
            await asyncio.sleep(0.1)
            assert stream.events.empty()


@pytest.mark.asyncio
async def test_a_page_hears_of_what_its_job_reports_and_of_its_end() -> None:
    with _run_page() as (browser, run, _):
        run.start(delay=DisplayDelay(first=0.3, longest=0.3))
        async with _open(browser) as stream:
            assert await stream.next() == OPENED
            run.report("half")
            first = await stream.next_at()
            assert "half" in browser.get("/_composeui/jobs").text
            run.report("three quarters")
            run.report("nearly")
            second = await stream.next_at()
            assert second - first >= 0.3 * 0.9
            assert "nearly" in browser.get("/_composeui/jobs").text
            run.end()
            assert await stream.next() == CHANGED
            assert "hx-get" not in browser.get("/_composeui/jobs").text


@pytest.mark.asyncio
async def test_a_page_hears_of_a_job_as_often_as_the_app_says_and_of_its_end_at_once() -> None:
    with _run_page() as (browser, run, _):
        run.start(delay=DisplayDelay(first=60.0, longest=60.0))
        async with _open(browser) as stream:
            assert await stream.next() == OPENED
            run.report("half")
            assert await stream.next() == CHANGED
            run.report("nearly")  # told in a minute
            await asyncio.sleep(0.5)
            assert stream.events.empty()
            run.end()
            assert await stream.next() == CHANGED
            assert "nearly" in browser.get("/_composeui/jobs").text


@pytest.mark.asyncio
async def test_a_page_hears_of_a_jobs_end_without_the_long_wait_of_another() -> None:
    with _run_page() as (browser, slow, _):
        quick = _Run(slow.main_view)
        slow.start(delay=DisplayDelay(first=60.0, longest=60.0))
        quick.start()
        try:
            async with _open(browser) as stream:
                assert await stream.next() == OPENED
                quick.report("half")
                told = await stream.next_at()
                quick.end()
                assert await stream.next_at() - told < 5  # the other ends by itself after 10 s
        finally:
            quick.end()


@pytest.mark.asyncio
async def test_a_browser_opens_three_streams_and_another_browser_its_own(tmp_path: Path) -> None:
    """A browser opens six connections to one server: its tabs' streams leave some free."""
    with _book(tmp_path, browsers=2) as ((browser, _), (other, _)):
        async with contextlib.AsyncExitStack() as stack:
            first = await stack.enter_async_context(_open(browser))
            tabs = [await stack.enter_async_context(_open(browser)) for _ in range(2)]
            assert [tab.status for tab in (first, *tabs)] == [200, 200, 200]
            async with _open(browser) as fourth, _open(other) as others:
                assert (fourth.status, others.status) == (204, 200)
            await first.leave()
            async with _open(browser) as again:
                assert again.status == 200


@pytest.mark.asyncio
async def test_a_server_leaves_connections_free_for_the_other_requests(tmp_path: Path) -> None:
    """Each stream takes one of the files that the process can open: without one, none answers."""
    with _book(tmp_path, browsers=2) as ((browser, _), (other, _)):
        _streams(browser).most = 1
        async with _open(browser) as stream:
            async with _open(other) as refused:
                assert (stream.status, refused.status) == (200, 204)
            await stream.leave()
            async with _open(other) as again:
                assert again.status == 200


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no such limit")
@pytest.mark.parametrize(("files", "most"), [(256, 128), (1_000_000, 1000), (-1, 1000)])
def test_a_server_opens_streams_for_half_of_its_files_at_most(
    files: int, most: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("resource.getrlimit", lambda _what: (files, files))
    assert PageStreams().most == most


@pytest.mark.asyncio
async def test_only_a_page_of_the_session_opens_its_stream(tmp_path: Path) -> None:
    with _book(tmp_path) as ((browser, _),):
        tag = _page_tag(browser.get("/").text)
        async with (
            _open(browser, X_ComposeUI_Session=tag) as own,
            _open(browser, X_ComposeUI_Session="another") as ended,
            _open(browser, Cookie="") as stranger,
            _open(browser, Sec_Fetch_Site="same-site") as foreign,
            _open(browser, Sec_Fetch_Site="cross-site") as attacker,
        ):
            statuses = [page.status for page in (own, ended, stranger, foreign, attacker)]
            assert statuses == [200, 204, 204, 403, 403]


@pytest.mark.asyncio
async def test_a_page_that_closes_leaves_nothing_of_its_stream(tmp_path: Path) -> None:
    with (
        _book(tmp_path) as ((browser, main_view),),
        mock.patch.object(PageStreams, "tell_followers") as told,
    ):
        session = _session_of(cast("Starlette", browser.app), browser)
        before = signal.getsignal(signal.SIGINT)
        async with _open(browser) as stream:
            assert await stream.next() == OPENED
            assert len(_streams(browser)) == 1
            main_view.add.clicked.emit()
            told.assert_called_once()
        assert len(_streams(browser)) == 0
        assert session.watchers == set()
        assert signal.getsignal(signal.SIGINT) is before
        main_view.add.clicked.emit()
        told.assert_called_once()


@pytest.mark.asyncio
async def test_a_session_that_ends_tells_its_page_at_once_and_ends_its_stream() -> None:
    with _run_page() as (browser, run, session):
        run.start(delay=DisplayDelay(first=60.0, longest=60.0))
        async with _open(browser) as stream:
            assert await stream.next() == OPENED
            run.report("half")
            assert await stream.next() == CHANGED
            session.close()
            assert await stream.next() == CHANGED
            await stream.end()


@pytest.mark.asyncio
async def test_a_stream_says_that_it_works_until_its_page_needs_it_no_more() -> None:
    """No event tells that New dropped the page's last job."""
    with _run_page() as (browser, run, session):
        _streams(browser).beat = 0.05
        run.start()
        async with _open(browser) as stream:
            assert await stream.next() == OPENED
            with session.lock:  # a session at work: nothing waits for it
                assert [await stream.next() for _ in range(3)] == [BEAT] * 3
            run.main_view.jobs.drop()
            await stream.end()


@pytest.mark.asyncio
async def test_a_stream_ends_after_a_while_for_the_page_to_renew_its_cookie(tmp_path: Path) -> None:
    with _book(tmp_path) as ((browser, _),):
        _streams(browser).beat = 0.05
        _streams(browser).longest = 0.1
        async with _open(browser) as stream:
            await stream.end()


@pytest.mark.parametrize("is_live", [True, False])
@pytest.mark.asyncio
async def test_an_open_stream_keeps_its_session_as_the_pages_asks_would(
    tmp_path: Path, *, is_live: bool
) -> None:
    """Following the others is no use of the session, unless the app says so."""
    with (
        _book(tmp_path) as ((browser, _),),
        mock.patch.object(_BookMainView, "keeps_live", return_value=is_live),
    ):
        store = cast("Starlette", browser.app).state.sessions
        _streams(browser).beat = 0.05
        (entry,) = store._entries.values()  # noqa: SLF001 (when the session was last used)
        last_seen = entry.last_seen
        async with _open(browser) as stream:
            assert await stream.next() == OPENED
            assert await stream.next() == BEAT
        assert (entry.last_seen > last_seen) == is_live


@pytest.mark.asyncio
async def test_an_open_stream_keeps_the_session_of_a_job_until_it_leaves_the_memory() -> None:
    """The page's own asks, which it replaces, are the user's while the job runs."""
    with _run_page() as (browser, run, _):
        store = cast("Starlette", browser.app).state.sessions
        _streams(browser).beat = 0.05
        run.start()
        (entry,) = store._entries.values()  # noqa: SLF001 (when the session was last used)
        last_seen = entry.last_seen
        async with _open(browser) as stream:
            assert (await stream.next(), await stream.next()) == (OPENED, BEAT)
            assert entry.last_seen > last_seen
            store._entries.clear()  # noqa: SLF001 (as it goes to disk, or expires)
            await stream.end()


def test_a_server_beats_as_its_sessions_settings_need() -> None:
    settings = WebSettings(session_idle=6.0)
    app = WebApplication(build_main_view=_RunMainView, settings=settings).create_starlette_app()

    assert app.state.page_streams.beat == 2.0


@pytest.mark.parametrize(
    ("idle", "cookie", "beat", "longest"),
    [
        (None, 14 * 86400.0, push.BEAT_SECONDS, push.LONGEST_SECONDS),
        (6.0, 600.0, 2.0, 200.0),  # before the session goes to disk, and its cookie ends
        (0.0, float("inf"), 1.0, push.LONGEST_SECONDS),
    ],
)
def test_a_stream_beats_before_its_session_sleeps_and_ends_before_its_cookie(
    idle: float | None, cookie: float, beat: float, longest: float
) -> None:
    streams = PageStreams.for_ends(idle=idle, cookie=cookie)

    assert (streams.beat, streams.longest) == (beat, longest)


@pytest.fixture
def stop_asked() -> Generator[list[int]]:
    """Take the signals that stop a server, as uvicorn's own handlers do."""
    asked: list[int] = []
    before = signal.signal(signal.SIGTERM, lambda number, _frame: asked.append(number))
    yield asked
    signal.signal(signal.SIGTERM, before)


@pytest.mark.asyncio
async def test_a_server_that_stops_ends_the_streams_and_still_stops(
    tmp_path: Path, stop_asked: list[int]
) -> None:
    """It waits for its answers to end, and uvicorn tells none that it stops."""
    with _book(tmp_path) as ((browser, _),):
        async with _open(browser) as stream:
            assert await stream.next() == OPENED
            signal.raise_signal(signal.SIGTERM)
            await stream.end()

    assert stop_asked == [signal.SIGTERM]


@pytest.mark.usefixtures("stop_asked")
@pytest.mark.asyncio
async def test_the_last_stream_leaves_a_signal_handler_that_came_after_it(tmp_path: Path) -> None:
    def newer(_number: int, _frame: object) -> None: ...

    with _book(tmp_path) as ((browser, _),):
        async with _open(browser):
            signal.signal(signal.SIGTERM, newer)
        assert signal.getsignal(signal.SIGTERM) is newer


def test_a_server_in_a_thread_streams_without_touching_the_signals(tmp_path: Path) -> None:
    """Python lets the main thread alone set them."""
    opened: list[str] = []

    async def read(browser: _Browser) -> None:
        async with _open(browser) as stream:
            opened.append(await stream.next())

    with _book(tmp_path) as ((browser, _),):
        thread = threading.Thread(target=lambda: asyncio.run(read(browser)))
        thread.start()
        thread.join()

    assert opened == [OPENED]


def _poller_of(browser: _Browser) -> str:
    text: str = browser.get("/").text
    start = text.index('<div id="cui-jobs"')
    return text[start : text.index(">", start)]


def test_a_page_opens_a_stream_to_follow_the_others_or_for_a_job_that_lasts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _book(tmp_path) as ((browser, _),):
        assert "data-stream" in _poller_of(browser)
    with _run_page() as (browser, run, _):
        assert "data-stream" not in _poller_of(browser)
        run.start()
        assert "data-stream" not in _poller_of(browser)  # over in a few asks, maybe
        monkeypatch.setattr(push, "LONG_RUN_SECONDS", 0.0)
        assert "data-stream" in _poller_of(browser)


def test_a_write_as_the_server_stops_is_no_error() -> None:
    """A job can still write once the loop of the pages is closed."""
    streams = PageStreams()
    loop = asyncio.new_event_loop()
    loop.close()
    streams._loop = loop  # noqa: SLF001 (that of the streams that the stop cut)

    SHARED_WRITES.add(streams.tell_followers)
    try:
        SHARED_WRITES.tell()
    finally:
        SHARED_WRITES.remove(streams.tell_followers)
