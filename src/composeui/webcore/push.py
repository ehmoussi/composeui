"""The stream through which the server tells a page that it has something to ask for.

`GET /_composeui/events` stays open. It carries no content: it says that something changed, and
the page then asks `/_composeui/jobs`, as it does by itself without a stream. So the order of the
answers, the lost answers and the failed posts work alike with and without one.

A page opens it when its poller says so (`wants_stream`): while other sessions' changes reach
it, or while a job runs for long. The page goes on asking by itself until the stream's first
message, and again once the stream ends or stays silent, so a proxy that holds the stream back
only costs its speed.

The event loop alone touches a stream, but for `PageStream.tell` and `PageStreams.tell_followers`,
which any thread calls. A stream holds its session weakly: it neither keeps nor wakes it.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import signal
import sys
import threading
import weakref
from collections import Counter
from typing import TYPE_CHECKING, Any

from starlette.concurrency import run_in_threadpool
from starlette.responses import Response
from typing_extensions import Self, override
from uvicorn.server import HANDLED_SIGNALS

from composeui.core._sharedwrites import SHARED_WRITES
from composeui.core.jobs import DisplayDelay

if TYPE_CHECKING:
    from collections.abc import Callable
    from types import FrameType

    from starlette.types import Receive, Scope, Send

    from composeui.core.jobs import Jobs
    from composeui.webcore.session import WebSession

#: the streams of one browser at once. Over HTTP/1.1, a browser opens 6 connections to a server, for
#: all its tabs: the others stay free for the clicks and the files
STREAMS_PER_BROWSER = 3
#: the streams of a server at once, or half of the files that the process can open if that is less:
#: each takes one, and the server answers nobody without one left. The pages past it ask by
#: themselves
STREAMS_PER_SERVER = 1000
#: seconds between two messages that only say that the stream works: under the time after which
#: proxies end a silent answer (60 s for nginx). `page.js` waits twice as long (`STREAM_SILENCE_MS`)
BEAT_SECONDS = 15.0
#: the most seconds that a stream lasts. The page then asks by itself for a moment, as it does
#: without streams: that renews its cookie, and a login proxy sees a request again
LONGEST_SECONDS = 3600.0
#: seconds that a job runs before its page opens a stream: a shorter one is over in a few asks
LONG_RUN_SECONDS = 2.0
#: the least seconds from the last message to the one of a job's end, when no other job runs
END_GAP = 0.1
#: the least seconds between two messages about the other sessions' writes: each costs the page's
#: queries again. It grows with the pages that follow, for about `_FOLLOW_ASKS` asks a second in all
#: while the writes go on, up to a little more than the time between two asks of a page without a
#: stream (`FOLLOW_POLL_MS`), as a message costs too: so the streams never cost more than these asks
FOLLOW_GAP, MOST_FOLLOW_GAP = 0.5, 2.5
_FOLLOW_ASKS = 100
#: seconds from a write to its message: the writes meanwhile take the same one
_WRITES_TOGETHER = 0.02
#: seconds from the message of a page to the next page's: 1,000 pages ask over 2.5 s, not together
_TURN = 0.0025

OPENED, CHANGED, BEAT = "stream-opened", "stream-changed", "stream-beat"


def wants_stream(jobs: Jobs) -> bool:
    """Tell whether a page that shows what `jobs` change should open a stream."""
    return jobs.follows_others or jobs._runs_since(LONG_RUN_SECONDS)  # noqa: SLF001 (the poller follows the jobs)


def _job_gap(jobs: Jobs) -> float:
    """Get the least seconds between two messages about `jobs`.

    The page's own wait between two asks (`DisplayDelay`): a job that reports all the time costs
    as many asks with a stream as without.
    """
    wait = jobs._least_running_wait()  # noqa: SLF001 (the poller follows the jobs)
    return END_GAP if wait is None else wait


def _most_streams() -> int:
    """Get how many streams a server of this process can keep open (`STREAMS_PER_SERVER`)."""
    if sys.platform == "win32":  # windows only
        return STREAMS_PER_SERVER  # its sockets have no such limit
    import resource  # noqa: PLC0415 (not on Windows)  # posix only

    files, _ = resource.getrlimit(resource.RLIMIT_NOFILE)  # posix only
    return STREAMS_PER_SERVER if files < 0 else min(STREAMS_PER_SERVER, files // 2)  # posix only


class PageStreams:
    """The streams open on a server. Made with the app, used on its event loop.

    Each says that it works every `beat` seconds, and lasts `longest` seconds.
    """

    def __init__(self, beat: float = BEAT_SECONDS, longest: float = LONGEST_SECONDS) -> None:
        self.beat, self.longest = beat, longest
        self.most = _most_streams()
        # in the order that they opened
        self._streams: dict[PageStream, None] = {}
        self._of_browser: Counter[str] = Counter()
        self._loop: asyncio.AbstractEventLoop | None = None
        #: a message about the other sessions' writes is on its way to the streams. A write that
        #: finds it True was made before the pages ask, so they see it too
        self._is_telling = False
        #: when they can be told of a write again, by the loop's clock
        self._next_round = 0.0
        #: by signal, what handled it before, and what does now
        self._handlers: dict[int, tuple[Any, Any]] = {}

    @classmethod
    def for_ends(cls, *, idle: float | None, cookie: float) -> Self:
        """Make those of a server whose sessions go to disk after `idle` seconds without a use.

        A beat counts as a use of the session, and the end of a stream lets the page renew its
        cookie, which lasts `cookie` seconds: each comes well before.
        """
        beat = BEAT_SECONDS if idle is None else min(BEAT_SECONDS, max(idle / 3, 1.0))
        return cls(beat, min(LONGEST_SECONDS, cookie / 3))

    def __len__(self) -> int:
        return len(self._streams)

    def add(self, stream: PageStream) -> bool:
        """Count a stream that opens; False if its browser has its share, or the server is full."""
        if (
            len(self._streams) >= self.most
            or self._of_browser.get(stream.browser, 0) >= STREAMS_PER_BROWSER
        ):
            return False
        if len(self._streams) == 0:
            self._loop = asyncio.get_running_loop()
            self._is_telling, self._next_round = False, 0.0
            SHARED_WRITES.add(self.tell_followers)
            self._watch_stop()
        self._streams[stream] = None
        self._of_browser[stream.browser] += 1
        return True

    def remove(self, stream: PageStream) -> None:
        del self._streams[stream]
        self._of_browser[stream.browser] -= 1
        if self._of_browser[stream.browser] == 0:
            del self._of_browser[stream.browser]
        if len(self._streams) == 0:
            SHARED_WRITES.remove(self.tell_followers)
            self._forget_stop()

    def tell_followers(self) -> None:
        """Tell each page that follows the other sessions that one of them wrote."""
        loop = self._loop
        assert loop is not None  # a listener once a stream is open
        if self._is_telling:
            return
        self._is_telling = True
        # closed: the server stopped as a job wrote, and no page is left
        with contextlib.suppress(RuntimeError):
            loop.call_soon_threadsafe(self._plan_round)

    def _plan_round(self) -> None:
        # not before a page can be told again: a round walks every stream
        loop = asyncio.get_running_loop()
        loop.call_at(max(loop.time() + _WRITES_TOGETHER, self._next_round), self._tell_followers)

    def _tell_followers(self) -> None:
        self._is_telling = False  # first: a write from now on needs another message
        now = asyncio.get_running_loop().time()
        followers = [stream for stream in self._streams if stream.follows_others()]
        gap = min(max(FOLLOW_GAP, len(followers) / _FOLLOW_ASKS), MOST_FOLLOW_GAP)
        self._next_round = now + gap
        turn = min(_TURN, gap / max(len(followers), 1))  # all told before the next round
        for place, stream in enumerate(followers):
            stream.tell_at(now + place * turn, gap=FOLLOW_GAP)

    def _watch_stop(self) -> None:
        """End the streams once the server is asked to stop: it waits for its answers' end.

        uvicorn tells no answer that it stops. Its handlers of the signals still run, after this.
        """
        if threading.current_thread() is not threading.main_thread():
            return  # a server in a thread, as a test's: no signal stops it
        for number in HANDLED_SIGNALS:
            before = signal.getsignal(number)
            if callable(before):  # else the process ends at once, or ignores it
                stop = functools.partial(self._stop, before)
                signal.signal(number, stop)
                self._handlers[number] = (before, stop)

    def _stop(self, before: Callable[..., Any], number: int, frame: FrameType | None) -> None:
        loop = self._loop
        assert loop is not None  # set before the handler
        loop.call_soon_threadsafe(self.end_all)
        before(number, frame)

    def _forget_stop(self) -> None:
        for number, (before, stop) in self._handlers.items():
            if signal.getsignal(number) is stop:  # else another one came after
                signal.signal(number, before)
        self._handlers.clear()

    def end_all(self) -> None:
        """End every stream, as the server stops."""
        for stream in self._streams:
            stream.end()


class PageStream(Response):
    """The open answer of one page: a server-sent events stream, one named event per message."""

    def __init__(
        self,
        streams: PageStreams,
        browser: str,
        session: WebSession,
        check: Callable[[], bool],
    ) -> None:
        super().__init__(
            headers={
                "Content-Type": "text/event-stream",
                "Cache-Control": "no-store",
                # nginx would else keep the messages until they fill its buffer
                "X-Accel-Buffering": "no",
            }
        )
        del self.headers["Content-Length"]  # no body, says `Response`: it has no end
        self._streams = streams
        #: what the browser's share is counted by
        self.browser = browser
        self._session = weakref.ref(session)
        self._watchers = session.watchers
        #: tells, in a thread, whether the page still needs the stream, and counts a use of the
        #: session if the page's own asks would
        self._check = check
        # both made as the answer starts: a route runs in a thread, without a loop, and Python
        # 3.9 ties an event to the loop of its thread
        self._loop: asyncio.AbstractEventLoop | None = None
        self._wake: asyncio.Event | None = None
        #: when to say that something changed, by the loop's clock; None for nothing to say
        self._due: float | None = None
        self._said_at = float("-inf")
        #: `tell` ran since the last message. A change that finds it True was made before the page
        #: asks, so the page sees it too
        self._is_told = False
        #: the gap that it asked for
        self._told_gap = 0.0
        #: how many of the session's jobs had ended at the last `tell`
        self._ended = session.main_view.jobs._ended  # noqa: SLF001 (the poller follows the jobs)
        self._is_over = False

    def follows_others(self) -> bool:
        """Tell whether the other sessions' writes reach this page's session."""
        session = self._session()
        return session is not None and session.main_view.jobs.follows_others

    def tell(self) -> None:
        """Say soon that the session changed. Called under the session's lock, by any thread."""
        session, loop = self._session(), self._loop
        assert session is not None  # it calls this
        assert loop is not None  # watched once started
        jobs = session.main_view.jobs
        # the end doesn't wait for a longer gap that the app chose for the jobs' progress
        gap = END_GAP if session.has_ended else _job_gap(jobs)
        ended = jobs._ended  # noqa: SLF001 (the poller follows the jobs)
        if ended != self._ended:  # nor the end of one for the longer wait of those left
            self._ended, gap = ended, min(gap, DisplayDelay().longest)
        if self._is_told and gap >= self._told_gap:
            return
        self._is_told, self._told_gap = True, gap
        with contextlib.suppress(RuntimeError):  # closed: the server stopped
            loop.call_soon_threadsafe(self._tell, gap)

    def _tell(self, gap: float) -> None:
        self.tell_at(asyncio.get_running_loop().time(), gap=gap)

    def _wake_up(self) -> None:
        assert self._wake is not None  # a stream counted by `PageStreams` has started
        self._wake.set()

    def tell_at(self, moment: float, *, gap: float) -> None:
        """Say that something changed at `moment`, `gap` seconds after the last time at least."""
        moment = max(moment, self._said_at + gap)
        self._due = moment if self._due is None else min(moment, self._due)
        self._wake_up()

    def end(self) -> None:
        self._is_over = True
        self._wake_up()

    @override
    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        self._loop, self._wake = asyncio.get_running_loop(), asyncio.Event()
        if not self._streams.add(self):
            await Response(status_code=204, headers={"Cache-Control": "no-store"})(
                scope, receive, send
            )
            return
        self._watchers.add(self.tell)
        leaving = asyncio.ensure_future(self._wait_leaving(receive))
        try:
            await send({"type": "http.response.start", "status": 200, "headers": self.raw_headers})
            await self._say(send, OPENED)
            await self._run(send, self._wake)
            await send({"type": "http.response.body", "body": b""})
        finally:
            leaving.cancel()
            self._streams.remove(self)
            self._watchers.discard(self.tell)

    async def _wait_leaving(self, receive: Receive) -> None:
        while (await receive())["type"] != "http.disconnect":
            pass
        self.end()

    async def _say(self, send: Send, event: str) -> None:
        # the data that `hx-sse` needs to take the message: the page reads the name alone
        message = f"event: {event}\ndata:\n\n".encode()
        await send({"type": "http.response.body", "body": message, "more_body": True})

    async def _run(self, send: Send, wake: asyncio.Event) -> None:
        loop = asyncio.get_running_loop()
        beat_at = loop.time() + self._streams.beat
        ends_at = loop.time() + self._streams.longest
        while True:
            until = beat_at if self._due is None else min(beat_at, self._due)
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(wake.wait(), max(until - loop.time(), 0))
            wake.clear()
            if self._is_over:
                return
            now = loop.time()
            if self._due is not None and now >= self._due:
                # first: a change from now on needs another message
                self._due, self._is_told, self._said_at = None, False, now
                await self._say(send, CHANGED)
                if self._has_lost_session():
                    return  # the page's ask tells it where its session went
            if now >= beat_at:
                beat_at = now + self._streams.beat
                if now >= ends_at or not await run_in_threadpool(self._check):
                    return  # the page asks by itself again
                await self._say(send, BEAT)

    def _has_lost_session(self) -> bool:
        session = self._session()
        return session is None or session.has_ended
