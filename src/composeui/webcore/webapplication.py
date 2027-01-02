"""The application classes of the web backend."""

from __future__ import annotations

import argparse
import asyncio
import base64
import contextlib
import functools
import importlib.abc
import importlib.util
import json
import logging
import math
import os
import secrets
import sys
import tempfile
import threading
import time
import types
from collections import OrderedDict, deque
from contextvars import ContextVar
from http import HTTPStatus
from pathlib import Path
from typing import (
    TYPE_CHECKING,
    Any,
    Callable,
    Generic,
    Literal,
    NamedTuple,
    TypeVar,
    cast,
    overload,
)

import anyio
import anyio.to_thread
import attrs
import itsdangerous
import uvicorn
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers, MutableHeaders
from starlette.middleware import Middleware
from starlette.middleware.gzip import GZipMiddleware, GZipResponder
from starlette.middleware.sessions import SessionMiddleware
from starlette.requests import HTTPConnection
from starlette.routing import Mount, Route
from typing_extensions import override

from composeui.core._files import hold_scratch, scratch_directory
from composeui.core._json import read_json
from composeui.core._views.base import made_signals, view_fields
from composeui.core._views.tables import FILTER_PATTERNS_VARIABLE
from composeui.core.application import (
    Application,
    WebSettings,
    _add_reference_to_signals,
    take_allowed_hosts,
)
from composeui.core.backend import RunningServices
from composeui.core.client import ClientCapabilities
from composeui.core.jobs import owned_by, starting_study, stop_running_processes
from composeui.core.model import DatabaseVersionError
from composeui.core.reactivity import start_reactions
from composeui.core.registry import RendererType
from composeui.core.reload import has_change_events
from composeui.core.study import open_named_study
from composeui.core.translation import CATALOGS_DIR, translator
from composeui.core.view import View
from composeui.webcore._renderers.navigation import INTERNAL_ROUTE, check_routes
from composeui.webcore.headers import SecurityHeadersMiddleware, page_policy
from composeui.webcore.hosts import HostCheckMiddleware, is_ip_address, is_loopback
from composeui.webcore.icons import icon_url
from composeui.webcore.limits import BodySizeLimitMiddleware
from composeui.webcore.order import DuplicatePostError
from composeui.webcore.origin import SameOriginMiddleware
from composeui.webcore.page import FOLLOW_QUERY
from composeui.webcore.push import PageStreams
from composeui.webcore.rendertarget import FieldIds
from composeui.webcore.routes import (
    SESSION_SCOPE,
    chart_image,
    console_text,
    download,
    duplicate_post,
    ended_session,
    freed_widget,
    homepage,
    icon,
    jobs_poll,
    log_out,
    mesh_deformation,
    mesh_field,
    mesh_geometry,
    mesh_text,
    open_url,
    outdated_database,
    page,
    page_events,
    picture,
    reload_poll,
    state_download,
    state_save,
    state_upload,
    table_csv,
    table_selection,
    widget_event,
    widget_file,
    widget_fragment,
)
from composeui.webcore.session import (
    FreedWidgetError,
    Hibernation,
    SessionEndedError,
    SessionFolder,
    SessionStore,
    WebSession,
)
from composeui.webcore.stale import NoticeLook, StalePageMiddleware
from composeui.webcore.staticfiles import CompressedStaticFiles
from composeui.webcore.streaming import StreamPlaces
from composeui.webcore.style import StyleFiles, style_file, theme
from composeui.webcore.uploads import study_limit, upload_limit
from composeui.webcore.users import UserHeaderMiddleware, UserHeaders
from composeui.webcore.widgetfiles import web_widget_file

if TYPE_CHECKING:
    import datetime
    from collections.abc import AsyncIterator, Iterable, Sequence

    from starlette.types import ASGIApp, Message, Receive, Scope, Send
    from typing_extensions import TypeVarTuple, Unpack

    from composeui.core.application import _ConnectDecorator, _ConnectModelDecorator
    from composeui.core.model import Model
    from composeui.core.services import Service
    from composeui.core.signal import Signal
    from composeui.core.view import MainView
    from composeui.core.webstyle import WebStyle

    Ts = TypeVarTuple("Ts")


MainViewT = TypeVar("MainViewT", bound="MainView")
ModelT = TypeVar("ModelT", bound="Model")
ViewT = TypeVar("ViewT", bound="View")

#: attribute names leading from a main view to one of its views or signals
_AttributePath = tuple[str, ...]

#: environment variable naming the program a reloaded server process runs again
_RELOAD_ENTRY_VARIABLE = "COMPOSEUI_WEB_ENTRY"
#: environment variables of a ``--reload`` server's processes: the directory where they
#: leave their sessions to the next, and the key signing the sessions' cookies, which
#: the next must take too
_SAVED_SESSIONS_VARIABLE = "COMPOSEUI_WEB_SAVED_SESSIONS"
_SIGNING_VARIABLE = "COMPOSEUI_WEB_COOKIE_SIGNING"
#: environment variable telling watchfiles whether to poll the files, rather than wait for
#: the system to report their changes
_FORCE_POLLING_VARIABLE = "WATCHFILES_FORCE_POLLING"
#: the option that says that the server serves its user alone, on their own computer:
#: nothing in a request can tell, nor the address the server listens on, behind a proxy
LOCAL_OPTION = "--local"
_LOCAL_HELP = (
    "Serve only you, on a computer that only you use: the app works as on the desktop, and "
    "takes files of any size. Never on a shared server, nor behind a proxy such as nginx."
)
#: set while `create_reloaded_starlette_app` runs the program: the apps it ran, unserved
_RELOADED_APPS: ContextVar[list[WebApplication[Any]] | None] = ContextVar(
    "composeui_web_reloaded_apps", default=None
)


class _Connection(NamedTuple):
    """A `connect` made against the template, replayed on every session's main view."""

    view: _AttributePath
    signals: tuple[_AttributePath, ...]
    callback: Callable[..., None]


def _attribute_paths(main_view: MainView) -> dict[int, _AttributePath]:
    """Map the id of every view and signal under `main_view` to its attribute path."""
    paths: dict[int, _AttributePath] = {id(main_view): ()}
    views: deque[tuple[View, _AttributePath]] = deque([(main_view, ())])
    while len(views) > 0:
        view, path = views.popleft()
        for field in view_fields(type(view)):
            child = getattr(view, field.name)
            if isinstance(child, View):
                paths[id(child)] = (*path, field.name)
                views.append((child, (*path, field.name)))
        # a signal `connect` names is made already, by the read naming it
        for name, signal in made_signals(view):
            paths[id(signal)] = (*path, name)
    return paths


def _resolve(main_view: MainView, path: _AttributePath) -> object:
    return functools.reduce(getattr, path, cast("object", main_view))


def create_starlette_app(  # noqa: PLR0913 (each sets a part of the server)
    sessions: SessionStore,
    *,
    max_upload_size: int | None,
    max_study_size: int | None,
    cookie_ttl: float,
    secret_key: str | None = None,
    reloading: bool = False,
    stream_places: StreamPlaces | None = None,
    page_streams: PageStreams | None = None,
    style: WebStyle | None = None,
    user_headers: UserHeaders | None = None,
    logout_url: str | None = None,
    notice_look: NoticeLook | None = None,
    services: RunningServices | None = None,
    allowed_hosts: Iterable[str] = (),
) -> Starlette:
    """Create the Starlette app serving one main view per browser session.

    `max_upload_size` and `max_study_size` set the largest file of the route of file uploads and
    of Open (None: no limit), `stream_places` the downloads written at once (`StreamContent`),
    and `page_streams` the streams that tell the pages when to ask. The pages load `style`,
    checked here: `ValueError` if a stylesheet is missing or names what the page couldn't load.
    `secret_key` signs the session cookie, a new one by default. A ``--reload`` server's process
    (`reloading`) saves the sessions as it stops (`SessionStore.save_all`), and its pages
    reload once another process serves (`reload_poll`). The cookie lasts `cookie_ttl`
    seconds after the last answer that set it (`_SessionMiddleware`), at most
    `MAX_COOKIE_AGE`: it holds the session's id and
    the browser's (`browser_id`). With `user_headers`, each request must name its user
    there, and each user gets sessions of their own (`MainView.user`). With `logout_url`,
    the route of Log out sends the page there (`MainView.log_out`). The server runs `services`,
    the app's, for all its sessions. It answers only a request for ``localhost``, an IP
    address or a name of `allowed_hosts` (`HostCheckMiddleware`). Each response carries the
    page's security policy, opened to the `page_needs` of `sessions`.
    """
    style_files = StyleFiles(style)
    # after the origin check, which refuses another site's request whoever its user
    users = [] if user_headers is None else [Middleware(UserHeaderMiddleware, headers=user_headers)]
    app = Starlette(
        routes=[
            Route("/", homepage),
            # the backend's own addresses, under one segment that no page takes
            Mount(
                f"/{INTERNAL_ROUTE}",
                routes=[
                    Route("/reload", reload_poll),
                    Route("/widget/{widget_id}", widget_event, methods=["POST"]),
                    Route("/widget/{widget_id}", widget_fragment, methods=["GET"]),
                    Route("/widget/{widget_id}/image", chart_image, methods=["GET"]),
                    Route("/widget/{widget_id}/picture", picture, methods=["GET"]),
                    Route("/widget/{widget_id}/mesh", mesh_geometry, methods=["GET"]),
                    Route("/widget/{widget_id}/mesh-field", mesh_field, methods=["GET"]),
                    Route(
                        "/widget/{widget_id}/mesh-deformation", mesh_deformation, methods=["GET"]
                    ),
                    Route("/widget/{widget_id}/mesh-text", mesh_text, methods=["GET"]),
                    Route("/widget/{widget_id}/file", widget_file, methods=["POST"]),
                    Route("/widget/{widget_id}/csv", table_csv, methods=["GET"]),
                    Route("/widget/{widget_id}/selection", table_selection, methods=["GET"]),
                    Route("/widget/{widget_id}/text", console_text, methods=["GET"]),
                    Route("/download/{ticket}", download, methods=["GET"]),
                    Route("/open/{ticket}", open_url, methods=["GET"]),
                    Route("/state", state_download, methods=["GET"]),
                    Route("/state", state_upload, methods=["POST"]),
                    Route("/state/download", state_save, methods=["POST"]),
                    Route("/log-out", log_out, methods=["POST"]),
                    Route("/icon/{name}", icon),
                    Route("/jobs", jobs_poll),
                    Route("/events", page_events, methods=["GET"]),
                    Route("/style/theme.css", theme, methods=["GET"]),
                    Route("/style/files/{name:path}", style_file, methods=["GET"]),
                    Route("/widget-files/{key}/{name:path}", web_widget_file, methods=["GET"]),
                    Mount(
                        "/static",
                        app=CompressedStaticFiles(Path(__file__).parent / "static"),
                        name="static",
                    ),
                ],
            ),
            # last: a page's address takes any first segment the others leave
            Route("/{route:path}", page),
        ],
        middleware=[
            # outermost: every response, a refusal too, carries them
            Middleware(SecurityHeadersMiddleware, policy=page_policy(sessions.page_needs)),
            # before any other: a request for another site's name reaches nothing of the app
            Middleware(HostCheckMiddleware, allowed_hosts=allowed_hosts),
            # before a route reads the body: Starlette would spool an upload of any size
            Middleware(
                BodySizeLimitMiddleware,
                max_upload_size=max_upload_size,
                max_study_size=max_study_size,
            ),
            # a request another origin sent is refused before it reaches a session
            Middleware(SameOriginMiddleware),
            # a page of an older version, whose addresses changed, reloads
            Middleware(StalePageMiddleware),
            *users,
            # A per-process signing key is enough: sessions live in this process only,
            # so a cookie from before a restart has no session left to point at anyway;
            # a `--reload` server's processes share one, as their sessions outlive them,
            # and so do the servers of a session folder, which holds it (`folder_key`).
            # `same_site="lax"`: cross-site POSTs carry no session cookie, a layer under
            # `SameOriginMiddleware`, which also refuses other ports and subdomains.
            Middleware(
                _SessionMiddleware,
                secret_key=secret_key or sessions.secret_key or secrets.token_urlsafe(32),
                # e.g. an endless `session_ttl` (`math.inf`): a whole number of seconds
                max_age=math.ceil(min(cookie_ttl, MAX_COOKIE_AGE)),
                same_site="lax",
            ),
            # a chart's points shrink several times. Level 1, not Starlette's 9: below 128 KiB, it
            # runs on the event loop, which every session waits for, and above, it takes a
            # thread. A page of 8 charts of 4,000 points (860 KiB) took 139 ms at 9, 77 ms at 6
            # and 22 ms at 1, for 3% more bytes than 6 (20% at 1,000 points). The extra bytes
            # cost only their own session
            Middleware(_GZipMiddleware, minimum_size=1024, compresslevel=1),
        ],
        exception_handlers={
            DuplicatePostError: duplicate_post,
            FreedWidgetError: freed_widget,
            SessionEndedError: ended_session,
            DatabaseVersionError: outdated_database,
        },
        lifespan=_lifespan(
            sessions, RunningServices(()) if services is None else services, reloading=reloading
        ),
    )
    app.state.sessions = sessions
    #: the headers that name each request's user, or None without a login
    app.state.user_headers = user_headers
    #: the login proxy's logout address (`WebSettings.logout_url`), or None without one
    app.state.logout_url = logout_url
    #: the app's theme and stylesheets, which its pages load
    app.state.style_files = style_files
    #: what a page that tells the user a post did nothing takes from the app (`stale.py`)
    app.state.notice_look = NoticeLook() if notice_look is None else notice_look
    #: the places of the downloads written at once (`StreamResponse`)
    app.state.stream_places = StreamPlaces() if stream_places is None else stream_places
    #: the streams that tell the open pages when to ask (`push.py`)
    app.state.page_streams = PageStreams() if page_streams is None else page_streams
    #: this process of a `--reload` server, which its pages name: None for another server
    app.state.reload_instance = secrets.token_urlsafe(8) if reloading else None
    _hide_steady_polls()
    return app


class _SteadySigner(itsdangerous.TimestampSigner):
    """A cookie's signer whose clock never goes back, within its process.

    itsdangerous refuses a cookie signed later than its check, by the clock: once the
    system's clock steps back, e.g. at a time sync, every cookie signed before would be
    refused until the clock caught up. Its page would reload into a new session, its
    unsaved work out of reach. The latest second seen is the time instead.
    """

    def __init__(self, secret_key: str) -> None:
        super().__init__(secret_key)
        self._latest = 0
        self._lock = threading.Lock()

    @override
    def get_timestamp(self) -> int:
        with self._lock:
            self._latest = max(self._latest, int(time.time()))
            return self._latest

    @overload
    @override
    def unsign(
        self,
        signed_value: str | bytes,
        max_age: int | None = None,
        return_timestamp: Literal[False] = False,
    ) -> bytes: ...

    @overload
    @override
    def unsign(
        self,
        signed_value: str | bytes,
        max_age: int | None = None,
        return_timestamp: Literal[True] = True,
    ) -> tuple[bytes, datetime.datetime]: ...

    @override
    def unsign(
        self,
        signed_value: str | bytes,
        max_age: int | None = None,
        return_timestamp: bool = False,
    ) -> tuple[bytes, datetime.datetime] | bytes:
        """Check a cookie as itsdangerous does, but take one signed later than now.

        As one that another process signed before the clock stepped back, e.g. a server
        whose sessions outlive it (`session_folder`): the key still proves it, and the
        session's own idle time still ends it.
        """
        value, signed = super().unsign(signed_value, return_timestamp=True)
        age = self.get_timestamp() - int(signed.timestamp())
        if max_age is not None and age > max_age:
            msg = f"Signature age {age} > {max_age} seconds"
            raise itsdangerous.SignatureExpired(msg, payload=value, date_signed=signed)
        return (value, signed) if return_timestamp else value


#: seconds after which an answer renews the cookie, so that it lasts from the browser's last
#: request: no later than a hundredth of its life
_COOKIE_RENEWAL = 60.0
#: how many replaced cookies the server remembers: the oldest are forgotten first
_MAX_REPLACED_COOKIES = 10_000


class _SessionMiddleware(SessionMiddleware):
    """Starlette's session cookie, signed by `_SteadySigner`, set once changed or to renew it.

    The tabs of a browser share the cookie. An answer gives it only when the request changed
    what it holds, or to renew it while its session goes on. Never what another answer
    replaced meanwhile, such as another user's. A long upload of one tab would else bring
    back the session that Exit in another tab ended, and the browser would lose the new one.
    Starlette gives it with each answer before 1.0, and later only once changed: the cookie
    then ends under a page used for long without a reload.
    """

    def __init__(self, app: ASGIApp, /, secret_key: str, **options: Any) -> None:
        super().__init__(app, secret_key, **options)
        self.signer = _SteadySigner(secret_key)
        #: what each cookie that an answer replaced held. The event loop alone uses it
        self._replaced: OrderedDict[str, None] = OrderedDict()

    @override
    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        cookie = HTTPConnection(scope).cookies.get(self.session_cookie)
        held, age = ("{}", 0.0) if cookie is None else self._read(cookie)
        scope["session"] = read_json(held)

        async def send_with_cookie(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                # as `_read` gives it, to compare them
                holds = json.dumps(scope["session"], sort_keys=True)
                if holds != held:
                    self._replace(held)
                    headers.append("Set-Cookie", self._cookie(holds))
                elif self._renews(held, age, headers, scope.get(SESSION_SCOPE)):
                    headers.append("Set-Cookie", self._cookie(holds))
            await send(message)

        await self.app(scope, receive, send_with_cookie)

    def _read(self, cookie: str) -> tuple[str, float]:
        """Get what `cookie` holds, as JSON, and its age in seconds; nothing if refused."""
        try:
            data, signed = self.signer.unsign(cookie, max_age=self.max_age, return_timestamp=True)
        except itsdangerous.BadSignature:
            return "{}", 0.0
        age = self.signer.get_timestamp() - signed.timestamp()
        # signed: the server wrote it
        return json.dumps(read_json(base64.b64decode(data)), sort_keys=True), age

    def _replace(self, held: str) -> None:
        """Remember that the browser's cookie doesn't hold `held` any more."""
        self._replaced[held] = None
        if len(self._replaced) > _MAX_REPLACED_COOKIES:
            self._replaced.popitem(last=False)

    def _renews(
        self, held: str, age: float, headers: MutableHeaders, session: WebSession | None
    ) -> bool:
        """Tell whether an answer that changed nothing gives the cookie again, to last longer.

        Not one that a cache may keep, such as a static file, for other browsers too.
        """
        assert self.max_age is not None  # `create_starlette_app` gives one
        return (
            session is not None
            and not session.is_over
            and age >= min(_COOKIE_RENEWAL, self.max_age / 100)
            and held not in self._replaced
            and "no-store" in headers.get("cache-control", "")
        )

    def _cookie(self, holds: str) -> str:
        value = self.signer.sign(base64.b64encode(holds.encode("utf-8"))).decode("utf-8")
        return (
            f"{self.session_cookie}={value}; path={self.path}; Max-Age={self.max_age}; "
            f"{self.security_flags}"
        )


if sys.version_info < (3, 10):  # pragma: no cover (only Python 3.9 runs it)
    #: the size of the body, or of the piece of a stream, that a thread compresses: Starlette's
    _THREAD_MINIMUM_SIZE = 128 * 1024

    class _ThreadGZipResponder(GZipResponder):
        """Compress a large body in a thread, as Starlette does since 1.4.

        No version from 1.4 runs on Python 3.9: the last one that does compresses every body on
        the event loop, which all the sessions share. A mesh of 12 MB held them for 0.3 s.
        """

        #: what the thread made of the body that `send_with_compression` is sending
        _compressed: bytes | None = None

        def __init__(self, middleware: _GZipMiddleware) -> None:
            super().__init__(middleware.app, middleware.minimum_size, middleware.compresslevel)
            self._threads = middleware.threads

        @override
        async def send_with_compression(self, message: Message) -> None:
            body = message.get("body", b"")
            if len(body) >= _THREAD_MINIMUM_SIZE:
                compress = functools.partial(
                    super().apply_compression, body, more_body=message.get("more_body", False)
                )
                self._compressed = await anyio.to_thread.run_sync(compress, limiter=self._threads)
            await super().send_with_compression(message)

        @override
        def apply_compression(self, body: bytes, *, more_body: bool) -> bytes:
            compressed, self._compressed = self._compressed, None
            if compressed is not None:
                return compressed
            return super().apply_compression(body, more_body=more_body)


#: the paths whose answers `_GZipMiddleware` leaves as they are
_NOT_COMPRESSED = ("/_composeui/download/", "/_composeui/static/", "/_composeui/events")


class _GZipMiddleware(GZipMiddleware):
    """Compress the answers but the app's downloads and static files.

    The downloads are at `/_composeui/download/{ticket}`: sent as they are. A download can be
    large, or written as it's sent (`StreamContent`): compressing it would take the event
    loop's time, which every session shares, piece after piece.

    The static files (`/_composeui/static/`) come compressed once (`CompressedStaticFiles`).

    Nor a page's stream (`/_composeui/events`): its messages are a few bytes, and what compresses
    an answer stays in memory as long as it is open, about 80 KiB.
    """

    def __init__(self, app: ASGIApp, *, minimum_size: int, compresslevel: int) -> None:
        super().__init__(app, minimum_size, compresslevel)
        if sys.version_info < (3, 10):  # pragma: no cover (only Python 3.9 runs it)
            #: the threads of `_ThreadGZipResponder`, apart from those of the routes, which can all
            #: wait for a slow callback: as many as Starlette's
            self.threads = anyio.CapacityLimiter(40)

    @override
    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["path"].startswith(_NOT_COMPRESSED):
            await self.app(scope, receive, send)
        elif (  # pragma: no cover (only Python 3.9 runs it)
            sys.version_info < (3, 10)
            and scope["type"] == "http"
            and "gzip" in Headers(scope=scope).get("accept-encoding", "")
        ):
            await _ThreadGZipResponder(self)(scope, receive, send)
        else:
            await super().__call__(scope, receive, send)


#: the arguments of uvicorn's access log record, in order: the path has its query
_ACCESS_FIELDS = ("client", "method", "path", "http_version", "status")


def _is_logged(record: logging.LogRecord) -> bool:
    """Tell whether uvicorn logs a request: not a page's ask that it makes while it's open.

    Every page of a ``--reload`` server asks every second whether it restarted
    (`reload_poll`). A page that follows other sessions asks for their changes every 2 seconds
    without a stream (`follows_only`), and opens its stream again each time that its tab shows
    again. They would flood the access log. The answer that reloads the page stays: once per
    restart, it shows the page followed. So does a stream refused to another site.
    """
    args = record.args
    if not isinstance(args, tuple) or len(args) != len(_ACCESS_FIELDS):
        return True
    path = str(args[_ACCESS_FIELDS.index("path")])
    if path == f"/_composeui/jobs?{FOLLOW_QUERY}":
        return False
    status = args[_ACCESS_FIELDS.index("status")]
    if path == "/_composeui/events":
        return status == HTTPStatus.FORBIDDEN
    return path.split("?", maxsplit=1)[0] != "/_composeui/reload" or status != HTTPStatus.NO_CONTENT


def _hide_steady_polls() -> None:
    """Keep the pages' steady asks out of uvicorn's access log, once its logging is set up."""
    access = logging.getLogger("uvicorn.access")
    if _is_logged not in access.filters:
        access.addFilter(_is_logged)


LOGGER = logging.getLogger("COMPOSEUI")

#: the longest that a browser keeps a cookie, in seconds: 400 days (RFC 6265bis)
MAX_COOKIE_AGE = 400 * 24 * 3600
#: the longest and the shortest wait between two looks for idle sessions to save, in seconds
_MAX_SWEEP_INTERVAL = 30.0
_MIN_SWEEP_INTERVAL = 0.01


def _lifespan(
    sessions: SessionStore, services: RunningServices, *, reloading: bool
) -> Callable[[Starlette], contextlib.AbstractAsyncContextManager[None]]:
    """Get the server's lifespan: its services run, and idle sessions are saved to disk.

    A session goes to disk once idle for `WebSettings.session_idle`. Once the server stops,
    the sessions are closed, their uploads removed, or kept in `WebSettings.session_folder`,
    or a ``--reload`` server's saved for its next process. The services stop then, as no
    session uses them. The programs that jobs still run are stopped. A server started again
    takes its session folder again.
    """

    @contextlib.asynccontextmanager
    async def lifespan(_app: Starlette) -> AsyncIterator[None]:
        if sessions.keeps_sessions:
            # held since the app was made, or taken again after a stop
            sessions.open_folder()
        stopping = asyncio.Event()
        sweeper = None
        if sessions.hibernation is not None:
            # not 0, even for a `session_idle` of 0: the sweep would never wait
            interval = max(
                min(sessions.hibernation.idle / 2, _MAX_SWEEP_INTERVAL), _MIN_SWEEP_INTERVAL
            )
            sweeper = asyncio.ensure_future(_sweep(sessions, interval, stopping))
        started = False
        try:
            services.start()
            started = True
            yield
        finally:
            stopping.set()
            try:
                if sweeper is not None:
                    # not canceled: the session it's saving would be left half saved
                    await sweeper
                if reloading:
                    sessions.save_all()
                elif sessions.keeps_sessions:
                    sessions.keep_all()
                else:
                    sessions.close_all()
            finally:  # also when an app's model fails to close
                if started:  # else they may be another server's of the same app, which runs
                    await run_in_threadpool(services.stop)
                # uvicorn ends on SIGTERM by sending it again: Python's exit then doesn't run
                stop_running_processes()
                # the closed sessions' jobs end their writes: the process's end would cut them
                # (imported here: an app without a database doesn't load the module to start)
                from composeui.core.sqlitemodel import wait_for_closed_writes  # noqa: PLC0415

                await run_in_threadpool(wait_for_closed_writes)

    return lifespan


async def _sweep(sessions: SessionStore, interval: float, stopping: asyncio.Event) -> None:
    """Save the idle sessions every `interval` seconds, until `stopping` is set."""
    while not stopping.is_set():
        with contextlib.suppress(asyncio.TimeoutError):
            await asyncio.wait_for(stopping.wait(), interval)
        if not stopping.is_set():
            try:
                # saving reads the views and writes files: off the event loop
                await run_in_threadpool(sessions.hibernate_idle)
            except Exception:
                # e.g. an app's model failing to close: the next sessions are still saved
                LOGGER.exception("Can't save the idle sessions to disk.")


def _has_watchfiles() -> bool:
    """Tell whether watchfiles is installed, for uvicorn's reloader watches with it then."""
    return importlib.util.find_spec("watchfiles") is not None


def _asks_local(arguments: Sequence[str]) -> bool:
    """Tell whether the command line `arguments` hold `LOCAL_OPTION`, written in full."""
    # the program's name, as the app's own parser gives it, in an error such as ``--local=1``
    parser = argparse.ArgumentParser(
        prog=Path(sys.argv[0]).name, add_help=False, allow_abbrev=False
    )
    parser.add_argument(LOCAL_OPTION, action="store_true")
    return bool(parser.parse_known_args(arguments)[0].local)


def _entry_point() -> str:
    """Name the program that started this server, so another process can run it again."""
    main = sys.modules["__main__"]
    spec = getattr(main, "__spec__", None)
    if spec is not None:  # `python -m package.module`
        return f"module:{spec.name}"
    path = getattr(main, "__file__", None)
    if path is not None:  # `python script.py`
        return f"path:{Path(path).resolve()}"
    msg = "--reload re-runs the program serving the app: start it as a script or with -m"
    raise ValueError(msg)


def create_reloaded_starlette_app() -> Starlette:
    """Build the app of the program named by `_RELOAD_ENTRY_VARIABLE`: ``--reload``'s factory.

    uvicorn's reloader serves from a new process, started again after every change. That
    process doesn't run the program that started the server. So this function runs the
    program again, with the command line the process inherited (``-f``, ``--debug``,
    ...). It keeps the app whose `run` the program reaches, instead of serving it. So an
    app built inline, connected or configured by the program's `main()` comes back just
    as it was.
    """
    # first: the programs that the app starts, as soon as it runs, inherit the environment,
    # and may show it to a user. The next process gets the key from the reloader's.
    secret_key = os.environ.pop(_SIGNING_VARIABLE)
    kind, _, name = os.environ[_RELOAD_ENTRY_VARIABLE].partition(":")
    spec = (
        importlib.util.find_spec(name)
        if kind == "module"
        else importlib.util.spec_from_file_location("__main__", name)
    )
    if spec is None or not isinstance(spec.loader, importlib.abc.InspectLoader):
        msg = f"can't find {name} to run it again"
        raise RuntimeError(msg)
    code = spec.loader.get_code(spec.name)
    # none only for a compiled extension, which Python can't start as a program
    assert code is not None
    # as its process's `__main__`, for good, not in a scratch module like `runpy`'s:
    # its classes' string annotations (`from __future__ import annotations`) are
    # resolved later, through `sys.modules[cls.__module__]`, when sessions are served
    program = types.ModuleType("__main__")
    program.__spec__ = spec
    program.__file__ = spec.origin
    program.__loader__ = spec.loader
    program.__package__ = spec.parent
    sys.modules["__main__"] = program
    apps: list[WebApplication[Any]] = []
    token = _RELOADED_APPS.set(apps)
    try:
        exec(code, program.__dict__)  # noqa: S102 (runs the app's file, as python does)
    finally:
        _RELOADED_APPS.reset(token)
    if len(apps) == 0:
        msg = f"{name} didn't run a WebApplication"
        raise RuntimeError(msg)
    saved_sessions = Path(os.environ[_SAVED_SESSIONS_VARIABLE])
    # in the supervisor's folder: kept until this process ends, if the supervisor is killed
    hold_scratch(saved_sessions.parent)
    return apps[0].create_starlette_app(saved_sessions=saved_sessions, secret_key=secret_key)


class WebApplication(Application[MainViewT]):
    """The web app: it serves the main view over HTTP, one `MainView` per browser session.

    `main_view` is only a template, for the command line (e.g. ``-f``'s extension check).
    Every session gets its own instance from `build_main_view`. So
    ``connect(view=app.main_view..., ...)`` doesn't wire the template. It records where
    the view and the signals sit in the template. Every new session then connects the
    callback to its own view and signals, with its own `view` and `main_view`. Connect
    before serving: a session already open keeps the connections it was built with.
    The server keeps to `settings`: how long sessions live, and how many it serves. The
    pages take the look of `style`, ComposeUI's without one.
    """

    backend = RendererType.WEB

    @override
    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        # these were class variables before `WebSettings`: one set in a subclass would now be
        # ignored without a word, e.g. `filter_patterns = False` that a public app relies on
        moved = sorted(set(vars(cls)) & {field.name for field in attrs.fields(WebSettings)})
        if moved:
            msg = (
                f"{cls.__name__} sets {', '.join(moved)}, which moved to WebSettings: pass "
                f"settings=WebSettings(...) to the app, or web_settings=WebSettings(...) to run"
            )
            raise TypeError(msg)

    def __init__(
        self,
        *,
        build_main_view: Callable[[], MainViewT],
        settings: WebSettings | None = None,
        style: WebStyle | None = None,
        services: Sequence[Service[Any]] = (),
    ) -> None:
        #: the server's limits: `filter_patterns` is read here, the others as it starts
        self.settings = WebSettings() if settings is None else settings
        if _asks_local(sys.argv[1:]):
            # now: the app builds its main view, which takes the client, before it parses
            self.settings = attrs.evolve(self.settings, client=ClientCapabilities.local())
        #: the pages' look, checked as the server starts
        self.style = style
        self._build_main_view = build_main_view
        self._connections: list[_Connection] = []
        # a mistyped name stops the app here, not at a first request
        named_hosts = (*self.settings.allowed_hosts, *take_allowed_hosts())
        if not self.settings.client.multi_user and (
            named_hosts or self.settings.user_header is not None
        ):
            # here, not as it parses: an app may serve `create_starlette_app` without `run`
            msg = (
                f"a server of one user ({LOCAL_OPTION} or WebSettings.client) answers this"
                " computer only: leave out user_header, allowed_hosts and"
                " COMPOSEUI_ALLOWED_HOSTS, which serve other users"
            )
            raise ValueError(msg)
        if not self.settings.filter_patterns:
            # the only switch that the tables read, and a reloaded server process inherits it
            os.environ[FILTER_PATTERNS_VARIABLE] = "off"
        super().__init__(build_main_view=build_main_view, services=services)
        self._parser.add_argument(
            "--host",
            metavar="HOST",
            help="Host to serve on. The server answers a name given here (see allowed_hosts).",
            default="127.0.0.1",
        )
        self._parser.add_argument(
            "--port", metavar="PORT", help="Port to serve on.", type=int, default=8000
        )
        self._parser.add_argument(
            "--reload",
            help="Restart the server when a Python file under the current directory changes.",
            action="store_true",
        )
        self._parser.add_argument(LOCAL_OPTION, help=_LOCAL_HELP, action="store_true")

    @override
    def connect(
        self, *, view: ViewT, signals: Sequence[Signal[Unpack[Ts]]]
    ) -> _ConnectDecorator[ViewT, MainViewT, Unpack[Ts]]:
        return cast("_ConnectDecorator[ViewT, MainViewT, Unpack[Ts]]", self._record(view, signals))

    def _record(
        self, view: View, signals: Sequence[Signal[Unpack[Ts]]]
    ) -> Callable[[Callable[..., None]], Callable[..., None]]:
        """Return a decorator recording a connection, replayed on every new session."""
        paths = _attribute_paths(self.main_view)
        for target in (view, *signals):
            if id(target) not in paths:
                msg = f"{target!r} isn't part of the app's main view"
                raise ValueError(msg)
        view_path = paths[id(view)]
        signal_paths = tuple(paths[id(s)] for s in signals)

        def wrapper(callback: Callable[..., None]) -> Callable[..., None]:
            self._connections.append(_Connection(view_path, signal_paths, callback))
            return callback

        return wrapper

    @override
    def _start_reactions(self) -> None:
        """Run none on `main_view`, a template: each session runs its own's."""

    @override
    def _client(self) -> ClientCapabilities:
        return self.settings.client

    @override
    def _parse_arguments(self) -> argparse.Namespace:
        args = super()._parse_arguments()
        settings = self.settings
        if args.local and settings.client.multi_user:
            # the parser takes ``--loc``, which `_asks_local` read too late
            self._parser.error(f"write {LOCAL_OPTION} in full")
        if not settings.client.multi_user and not is_loopback(args.host):
            # the server of one user, who reaches it from their own computer
            self._parser.error(
                f"--host {args.host} serves other computers: a server of one user"
                f" ({LOCAL_OPTION} or WebSettings.client) serves only this one"
            )
        return args

    def setup_session(self, main_view: MainViewT) -> None:
        """Wire a new session's main view; override to connect app-level behavior."""

    def create_starlette_app(
        self, *, saved_sessions: Path | None = None, secret_key: str | None = None
    ) -> Starlette:
        """Create the Starlette app, building a fresh main view for each new session.

        A page whose route takes one of the backend's addresses stops it here, before
        serving, rather than failing every request. A ``--reload`` server's process gets
        `saved_sessions`, the directory where its processes leave their sessions to the
        next, and `secret_key`, which they all sign the sessions' cookies with.
        """
        check_routes(self.main_view)
        settings = self.settings
        # the cookie holds the session's id and the browser's: a session would end with it, as at
        # 14 days before, whatever `session_ttl` said
        cookie_ttl = max(settings.browser_ttl, settings.session_ttl)
        sessions = SessionStore(
            self._new_session,
            ttl=settings.session_ttl,
            max_sessions=settings.max_sessions,
            # a `--reload` server keeps its sessions in a directory of its own
            saved=saved_sessions
            if saved_sessions is not None or settings.session_folder is None
            else SessionFolder(settings.session_folder, settings.max_saved_sessions),
            hibernation=None
            if settings.session_idle is None
            else Hibernation(settings.session_idle, settings.max_saved_sessions),
            logout_url=settings.logout_url,
            per_tab=settings.session_per_tab,
            # the template's: the same numbers for each session, whatever opens first
            field_ids=FieldIds(self.main_view),
            kept_pages=settings.kept_pages,
            page_needs=settings.page_needs,
            settings=settings,
        )
        try:
            return create_starlette_app(
                sessions,
                max_upload_size=upload_limit(settings),
                max_study_size=study_limit(settings),
                cookie_ttl=cookie_ttl,
                stream_places=StreamPlaces(
                    self.settings.max_download_streams,
                    self.settings.max_session_download_streams,
                ),
                page_streams=PageStreams.for_ends(
                    idle=settings.session_idle,
                    cookie=max(settings.browser_ttl, settings.session_ttl),
                ),
                secret_key=secret_key,
                reloading=saved_sessions is not None,
                style=self.style,
                user_headers=None
                if settings.user_header is None
                else UserHeaders(
                    settings.user_header, settings.user_name_header, settings.user_email_header
                ),
                logout_url=settings.logout_url,
                notice_look=self._notice_look(),
                services=self._running_services,
                allowed_hosts=(
                    *settings.allowed_hosts,
                    *take_allowed_hosts(),
                    *self._served_name(),
                ),
            )
        except BaseException:
            # e.g. a stylesheet missing: the app fixed, the server made again takes it
            if sessions.keeps_sessions:
                sessions.close_folder()
            raise

    def _served_name(self) -> tuple[str, ...]:
        """Get the name that ``--host`` serves on, which its users open: none for an address."""
        if self._args is None or is_ip_address(self._args.host):
            return ()
        return (self._args.host,)

    def _notice_look(self) -> NoticeLook:
        """Get what a notice page takes from the app: the template main view's look.

        In the server's language (``--language``), not a session's: a notice has none.
        """
        main_view = self.main_view
        directories = [d for d in (main_view.translations_dir, CATALOGS_DIR) if d is not None]
        return NoticeLook(
            title=main_view.title,
            language=main_view.language,
            icon=None if main_view.app_icon is None else icon_url(str(main_view.app_icon)),
            translate=translator(main_view.language, directories),
        )

    @override
    def run(self) -> None:
        """Build and serve the app."""
        super().run()
        assert self._args is not None
        reloaded_apps = _RELOADED_APPS.get()
        if reloaded_apps is not None:  # the program is run again by the reloader's process
            reloaded_apps.append(self)
            return
        # the same for each process of a `--reload` server, which uvicorn configures
        server = {
            "host": self._args.host,
            "port": self._args.port,
            # a download being written would hold the server up until it's sent: past it, it's
            # canceled, and its writer stops at its next write
            "timeout_graceful_shutdown": self.settings.shutdown_timeout,
        }
        if not self._args.reload:
            uvicorn.run(self.create_starlette_app(), **server)
            return
        # uvicorn reloads only an app it can import by name, in a process of its own
        os.environ[_RELOAD_ENTRY_VARIABLE] = _entry_point()
        # uvicorn watches with watchfiles, if installed, which polls anywhere on WSL by
        # default and misses changes so, where the system reports them
        if (
            _FORCE_POLLING_VARIABLE not in os.environ
            and _has_watchfiles()
            and has_change_events(Path.cwd())
        ):
            os.environ[_FORCE_POLLING_VARIABLE] = "false"
        with tempfile.TemporaryDirectory(
            prefix="composeui-sessions-", dir=scratch_directory()
        ) as saved_sessions:
            # for the server's processes, which keep the sessions across its restarts
            os.environ[_SAVED_SESSIONS_VARIABLE] = saved_sessions
            os.environ[_SIGNING_VARIABLE] = secrets.token_urlsafe(32)
            uvicorn.run(
                f"{__name__}:{create_reloaded_starlette_app.__name__}",
                factory=True,
                reload=True,
                **server,
            )

    def _new_session(self) -> tuple[MainViewT, Model | None]:
        """Build a new session's main view, wired, and its model."""
        with owned_by(self._running_services):  # the app's, which the session's jobs ask
            main_view = self._build_main_view()
        # first: no message's timer sees the main view before the mark (see `_MessageTimer`)
        main_view.jobs._await_session()  # noqa: SLF001 (until the session renders it)
        model = self._new_session_model()
        try:
            _add_reference_to_signals(main_view, model)
            main_view.is_visible = True
            for connection in self._connections:
                self._replay(connection, main_view)
            # what the session does on its own as it starts isn't the user's change
            with starting_study(main_view.jobs):
                self.setup_session(main_view)
                if model is not None:
                    self._setup_model(main_view, model)
                if self._args is not None and self._args.language is not None:
                    main_view.set_language(self._args.language)
                start_reactions(main_view)
                # after the wiring, like Qt/Textual apps loading `-f` once everything is
                # connected
                if self._args is not None and self._args.f is not None:
                    path = self._args.f
                    # not rendered yet: Save downloads the study, as it does once rendered
                    open_named_study(main_view, model, path, path.name, saves_in_place=False)
                else:
                    main_view.loaded.emit()  # the study the session starts with is in place
                if self._args is not None:
                    main_view.apply_arguments(self._args)
            # what the user starts from: changes from now on are theirs
            main_view._mark_saved()  # noqa: SLF001
        except BaseException:
            if model is not None:  # no session owns it yet
                model.close()
            raise
        return main_view, model

    def _new_session_model(self) -> Model | None:
        """Build a new session's model: none, unless the app has one."""
        return None

    def _setup_model(self, main_view: MainViewT, model: Model) -> None:
        """Wire a new session's model, which only an app with a model has."""

    def _replay(self, connection: _Connection, main_view: MainViewT) -> None:
        """Connect `connection`'s callback to this session's own view and signals.

        `model` needs no binding: the session's signals inject their own (see
        `_add_reference_to_signals`).
        """
        available = {"view": _resolve(main_view, connection.view), "main_view": main_view}
        requested = self._requested_kwargs(connection.callback, tuple(available))
        bound = functools.partial(
            connection.callback, **{k: v for k, v in available.items() if k in requested}
        )
        for path in connection.signals:
            cast("Signal[Unpack[tuple[object, ...]]]", _resolve(main_view, path)).connect(bound)


class WebModelApplication(WebApplication[MainViewT], Generic[MainViewT, ModelT]):
    """A `WebApplication` whose every session also gets its own model from `build_model`.

    Each session has its own model, as it has its own main view. A browser only ever sees
    the fragments its own requests return. So a model shared between sessions would leave
    every other browser showing stale views, and would need its own locking. Callbacks
    asking for `model` get their session's model, whether a view's own callbacks or those
    connected through `connect`. `setup_model` wires each session's model to its main
    view.
    """

    def __init__(  # noqa: PLR0913 (the options of the app, each by its name)
        self,
        *,
        build_main_view: Callable[[], MainViewT],
        build_model: Callable[[], ModelT],
        setup_model: Callable[[MainViewT, ModelT], None] | None = None,
        settings: WebSettings | None = None,
        style: WebStyle | None = None,
        services: Sequence[Service[Any]] = (),
    ) -> None:
        self._build_model = build_model
        self._model_setup = setup_model
        super().__init__(
            build_main_view=build_main_view, settings=settings, style=style, services=services
        )

    @override
    def connect(
        self, *, view: ViewT, signals: Sequence[Signal[Unpack[Ts]]]
    ) -> _ConnectModelDecorator[ViewT, MainViewT, ModelT, Unpack[Ts]]:
        return cast(
            "_ConnectModelDecorator[ViewT, MainViewT, ModelT, Unpack[Ts]]",
            self._record(view, signals),
        )

    def setup_model(self, main_view: MainViewT, model: ModelT) -> None:
        """Wire a new session's model to its main view: calls the `setup_model` given.

        Runs after `setup_session`, e.g. to refresh views when a `SqliteTable` changes.
        """
        if self._model_setup is not None:
            self._model_setup(main_view, model)

    @override
    def _new_session_model(self) -> ModelT:
        return self._build_model()

    @override
    def _study_model(self) -> ModelT:
        """Get a model for the template main view alone, which ``-f`` is opened into first.

        Not a session's: only so a study that doesn't fit stops the app as it starts,
        rather than failing every session, each opening it into its own model. A study
        with the model's data (an archive) needs a model to be read at all.
        """
        return self._build_model()

    @override
    def _setup_model(self, main_view: MainViewT, model: Model) -> None:
        self.setup_model(main_view, cast("ModelT", model))


#: the backend's applications, for `composeui.core.application.run`
APPLICATION = WebApplication
MODEL_APPLICATION = WebModelApplication
