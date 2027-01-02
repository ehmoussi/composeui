from __future__ import annotations

import functools
import hashlib
import logging
import secrets
from typing import TYPE_CHECKING
from urllib.parse import quote, urlencode

import anyio.from_thread
from starlette.concurrency import run_in_threadpool
from starlette.responses import (
    FileResponse,
    HTMLResponse,
    PlainTextResponse,
    RedirectResponse,
    Response,
    StreamingResponse,
)
from typing_extensions import assert_never

from composeui.core import chartimage
from composeui.core._json import UnsavableStateError
from composeui.core._turns import EndlessWaitError
from composeui.core._views.navigation import ROUTE_PATH_PATTERN
from composeui.core.client import building_for_browser
from composeui.core.model import DATABASE_VERSION_MESSAGE
from composeui.core.study import UNSAVABLE_MESSAGE
from composeui.core.view import StreamContent
from composeui.webcore._renderers.graphics import OutdatedMeshError, UnknownPlaceError
from composeui.webcore.cookies import cookies_needed_page, cookies_needed_text
from composeui.webcore.icons import icon_path
from composeui.webcore.limits import read_fields
from composeui.webcore.order import (
    MISSED_HEADER,
    failed_of,
    form_order,
    page_of,
    post_of,
    report_of,
)
from composeui.webcore.origin import is_same_origin
from composeui.webcore.page import (
    ANSWER_HEADER,
    FOLLOW_QUERY,
    LEFT_HEADER,
    SAVED_COOKIE,
    SESSION_TAG_FIELD,
    SESSION_TAG_HEADER,
    STALE_HEADER,
    TAB_HEADER,
    ReloadReason,
)
from composeui.webcore.push import PageStream, PageStreams
from composeui.webcore.rendertarget import SESSION_QUERY, TAB_QUERY
from composeui.webcore.session import AddressChange, SessionEndedError, answering
from composeui.webcore.stale import (
    BUSY_HEADING,
    BUSY_MESSAGE,
    ENDED_HEADING,
    ENDED_MESSAGE,
    NOT_DOWNLOADED_HEADING,
    NOT_SAVED_MESSAGE,
    OUTDATED_DATABASE_HEADING,
    OUTDATED_HEADING,
    follow_stopped_response,
    notice_response,
    reload_response,
)
from composeui.webcore.streaming import StreamPlaces, StreamResponse
from composeui.webcore.timezone import (
    TIME_ZONE_COOKIE,
    WITHOUT_TIME_ZONE_QUERY,
    ask_time_zone,
    browser_time_zone,
)
from composeui.webcore.uploads import (
    UploadRefusal,
    receive_upload,
    study_free_disk,
    study_limit,
    upload_limit,
)
from composeui.webcore.webrenderer import UnsupportedEventError, is_index

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from contextlib import AbstractContextManager
    from pathlib import Path

    from markupsafe import Markup
    from starlette.requests import Request

    from composeui.core.client import User
    from composeui.webcore.session import Answer, SessionStore, WebSession
    from composeui.webcore.style import StyleFiles
    from composeui.webcore.users import UserHeaders

LOGGER = logging.getLogger("COMPOSEUI")

#: Every page and fragment reflects live server state: a browser reusing a cached copy
#: (or restoring the fields of one) would show values the server no longer has, e.g.
#: after a server restart.
_NO_STORE = {"Cache-Control": "no-store"}
#: Answer to a ``--reload`` server's page that another process serves: htmx reloads the page,
#: whose session that process restored, so it says nothing (`_gone_reload` for the others).
#: Each request of the page gets it again (`STALE_HEADER`).
_RELOAD = {**_NO_STORE, "HX-Refresh": "true", STALE_HEADER: "true"}
#: Answer to a request whose change the page shows only once reloaded, such as a study
#: loaded: only this request gets it, so the page reloads at once.
#: seconds the cookie of Save's answer lasts, should the page never read it (`SAVED_COOKIE`)
_SAVED_COOKIE_AGE = 3600
#: An icon's address names its content (see `icons.py`), so it never changes; an SVG
#: opened on its own runs no script and loads nothing.
_ICON_HEADERS = {
    "Cache-Control": "public, max-age=31536000, immutable",
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
    "X-Content-Type-Options": "nosniff",
}
#: as an icon's, but only this browser may keep it: an image can be private to its session
_PICTURE_HEADERS = {**_ICON_HEADERS, "Cache-Control": "private, max-age=31536000, immutable"}
#: key of the session id in Starlette's signed session cookie
SESSION_KEY = "composeui_session"
#: key of the `WebSession` that a request found, in its scope: while it goes on, the answer can
#: renew the cookie (`_SessionMiddleware`)
SESSION_SCOPE = "composeui.session"
#: key of the browser's id (`MainView.browser_id`) in the same cookie: it stays as the
#: session id changes, and it is no session's, so that an app can keep and show it
BROWSER_KEY = "composeui_browser"
#: key of the user whom the browser's id is for, in the same cookie (`_user_digest`): another
#: user of the browser gets an id of their own
BROWSER_USER_KEY = "composeui_browser_user"


def _user_digest(user: str) -> str:
    """Get what the cookie keeps of `user`: not the name, which anyone who has it reads.

    Of a fixed size too: a long name could take the cookie past what a browser keeps.
    """
    return hashlib.sha256(user.encode("utf-8")).hexdigest()


def _user(request: Request) -> User | None:
    """Get the user that the login proxy names (`WebSettings.user_header`); None without one.

    `UserHeaderMiddleware` refused the request if the headers name none.
    """
    headers: UserHeaders | None = request.app.state.user_headers
    return None if headers is None else headers.read(request.scope["headers"])


def _user_id(user: User | None) -> str | None:
    """Get the id that a session of `user` belongs to (`SessionStore`); None without a login."""
    return None if user is None else user.id


def _cookie_browser_id(request: Request, user: str | None) -> str | None:
    """Get the id of the request's browser for `user`, from its cookie; None without one."""
    digest = None if user is None else _user_digest(user)
    browser_id = request.session.get(BROWSER_KEY)
    if isinstance(browser_id, str) and request.session.get(BROWSER_USER_KEY) == digest:
        return browser_id
    return None


def _browser_id(request: Request, user: str | None) -> str:
    """Get the id of the request's browser for `user`, from its cookie, else a new one put there."""
    browser_id = _cookie_browser_id(request, user)
    if browser_id is not None:
        return browser_id
    digest = None if user is None else _user_digest(user)
    browser_id = secrets.token_urlsafe(16)
    request.session[BROWSER_KEY] = browser_id
    if digest is None:
        request.session.pop(BROWSER_USER_KEY, None)
    else:
        request.session[BROWSER_USER_KEY] = digest
    return browser_id


def _building(request: Request, user: User | None) -> AbstractContextManager[None]:
    """Give the main views built inside the request's browser, its time zone and `user`."""
    browser_id = functools.partial(_browser_id, request, _user_id(user))
    return building_for_browser(browser_id, user, browser_time_zone(request))


def _store(request: Request) -> SessionStore:
    store: SessionStore = request.app.state.sessions
    return store


def _session_id(request: Request, tab: object = None) -> object:
    """Get the id of the request's session, as it gives it, so of any type; None without one.

    The cookie's, or with a session per tab (`SessionStore.per_tab`), the tab's: Save's form
    gives it as `tab`, the page's other requests in a header (`TAB_HEADER`), and those
    that can't, such as a link's or an image's, in their address (`TAB_QUERY`).
    """
    if not _store(request).per_tab:
        return request.session.get(SESSION_KEY)
    if tab is not None:
        return tab
    return request.headers.get(TAB_HEADER) or request.query_params.get(TAB_QUERY)


#: the browser of a request without one in its cookie, with a session per tab: no session's
_NO_BROWSER = ""


def _owner(
    request: Request, *, may_make: bool = False
) -> tuple[User | None, str | None, str | None]:
    """Get the request's user, their id, and with a session per tab, the browser's id.

    A session belongs to them (`SessionStore`): with a session per tab, its id is in the
    tab's address, which the browser alone, whose cookie is signed, doesn't make it own. A
    request that may build a session (`may_make`) makes the browser's id if the cookie has
    none; another one sets no cookie, and gets no session.
    """
    user = _user(request)
    user_id = _user_id(user)
    browser = None
    if _store(request).per_tab:
        browser = (
            _browser_id(request, user_id)
            if may_make
            else (_cookie_browser_id(request, user_id) or _NO_BROWSER)
        )
    return user, user_id, browser


def _session(request: Request, tag: object = None, tab: object = None) -> WebSession | None:
    """Get the request's session; None if gone, or not the one that served its page.

    A tab left open on a page of an ended session (e.g. before the server restarted)
    shares its cookie with a newer tab: it names the newer tab's session, whose views it
    doesn't show. Its htmx requests name its own session (`SESSION_TAG_HEADER`), and Save's
    form gives it as `tag`, so it reloads, as for a session that is gone. A link names none.
    Save's form gives its `tab` too (`_session_id`).
    """
    user, user_id, browser = _owner(request)
    # a session on disk is built again, for the browser its cookie names, and its user
    with _building(request, user):
        session = _store(request).get(_session_id(request, tab), user_id, browser)
    if tag is None:
        tag = request.headers.get(SESSION_TAG_HEADER)
    if session is not None and tag is not None and tag != session.page_tag:
        return None
    request.scope[SESSION_SCOPE] = session
    return session


def _named_session(request: Request) -> WebSession | None:
    """Get the session that served the page of a link that only reads, such as a download's.

    The link names it (`RenderTarget.resource_url`): a link without the session's tag, or
    with another's, gets none. A page of a session before a wake numbers the views as its
    session did, and the counter's numbers then name other views.
    """
    tag = request.query_params.get(SESSION_QUERY)
    return None if tag is None else _session(request, tag)


async def _named_session_off_loop(request: Request) -> WebSession | None:
    """Get the session as `_named_session` does, for a route's coroutine (`_session_off_loop`)."""
    tag = request.query_params.get(SESSION_QUERY)
    return None if tag is None else await _session_off_loop(request, tag)


def _gone_reload(request: Request) -> Response:
    """Reload the page whose request has no session, saying why, unless the page ended it.

    `_session` found none, or it ended while the request waited (`ended_session`).

    Its session ended, or lives on in another page's (`ReloadReason`). `_session` woke it if
    it was on the disk: if it is still not in memory, it couldn't be.

    Not the page that ended it itself, such as by Exit: it goes where that sent it (`_leave_again`).
    A reload would stop it on its way, even to the logout address, and tell the user of an end that
    they asked for.
    """
    _, user_id, browser = _owner(request)
    left_for = _store(request).left_for(page_of(request.headers), user_id)
    if left_for is not None:
        return _leave_again(left_for)
    is_kept = _store(request).peek(_session_id(request), user_id, browser) is not None
    return reload_response(ReloadReason.OUTDATED if is_kept else ReloadReason.ENDED)


async def _session_off_loop(
    request: Request, tag: object = None, tab: object = None
) -> WebSession | None:
    """Get the request's session as `_session` does, for a route's coroutine.

    Off the event loop when it's on disk, or being saved: it's built again, or waited for. A
    save that starts between the two looks is waited for on the loop: it takes milliseconds.
    """
    _, user_id, browser = _owner(request)
    if _store(request).is_at_hand(_session_id(request, tab), user_id, browser):
        return _session(request, tag, tab)
    return await run_in_threadpool(_session, request, tag, tab)


def _session_or_new(request: Request) -> tuple[str, WebSession, bool] | None:
    """Get the request's session, or a new one; None while the server has too many.

    For a whole page, which the session then serves: whichever page asks. With the
    session's id, and whether it is new.
    """
    user, user_id, browser = _owner(request, may_make=True)
    asked = _session_id(request)
    with _building(request, user):
        found = _store(request).get_or_create(asked, user_id, browser)
    if found is None:
        return None
    session_id, session = found
    request.scope[SESSION_SCOPE] = session
    _name_session(request, session_id)  # the same, but for a new session
    return session_id, session, session_id != asked


def _name_session(request: Request, session_id: object) -> None:
    """Have the browser's cookie name its session, but for one per tab; None for no session."""
    if _store(request).per_tab:
        return
    if session_id is None:
        request.session.pop(SESSION_KEY, None)
    else:
        request.session[SESSION_KEY] = session_id


def _tab_path(request: Request, session_id: str, path: str) -> str | None:
    """Get the address of `path` in the tab of the session `session_id`; None if it's this one.

    With a session per tab, a page's address names its session (`TAB_QUERY`): a page that
    a session served at another address, such as a new one, goes there.
    """
    if not _store(request).per_tab or request.query_params.get(TAB_QUERY) == session_id:
        return None
    # the page's own query, as `LinkView.address` makes it, then the tab's
    return path + "?" + urlencode({**_page_query(request), TAB_QUERY: session_id})


def _page_query(request: Request) -> dict[str, str]:
    """Get the query of the page's address, which says what the page shows.

    Without ComposeUI's own: its tab's, and that of a browser without a time zone.
    """
    own = (TAB_QUERY, WITHOUT_TIME_ZONE_QUERY)
    return {key: value for key, value in request.query_params.items() if key not in own}


def _reload_instance(request: Request) -> str | None:
    """Get the id of this process of a ``--reload`` server; None for another server."""
    instance: str | None = request.app.state.reload_instance
    return instance


def _style_links(request: Request) -> Markup:
    """Get the page's links to the app's stylesheets."""
    files: StyleFiles = request.app.state.style_files
    return files.links


def _too_many_sessions() -> Response:
    return PlainTextResponse(
        "Too many sessions are open: try again later.", status_code=503, headers=_NO_STORE
    )


def _without_cookies(request: Request) -> Response | None:
    """Answer that the app needs cookies, if the request comes to a new tab without them.

    With a session per tab, a new session is reached at its tab's address, with the cookie
    of the browser it was made for. A client that keeps no cookie, such as a script's check
    of the server, comes back without it: a new session and another redirect each time.
    """
    store = _store(request)
    tab = request.query_params.get(TAB_QUERY)
    if tab is None or not store.per_tab:
        return None
    user_id = _user_id(_user(request))
    if _cookie_browser_id(request, user_id) is not None or not store.drop_unclaimed(tab, user_id):
        return None
    return cookies_needed_text(request)


def _before_session(request: Request) -> Response | None:
    """Answer a page's load that can't build its session yet; None to show the app.

    A session needs a cookie to come back, and the browser's time zone (`timezone.py`): a
    browser without both gets a page that asks for them, then loads the address again. If it
    can't, it comes back at an address that says so (`WITHOUT_TIME_ZONE_QUERY`), which gives
    the app if the cookie alone came back, else says that the app needs cookies: no answer
    sends it to load again without end. Only to a client that asks for HTML, as each browser
    does for a page: a script's check of the server gets the app at once (`_without_cookies`).
    """
    if "text/html" not in request.headers.get("accept", ""):
        return _without_cookies(request)
    user_id = _user_id(_user(request))
    has_cookie = _cookie_browser_id(request, user_id) is not None
    has_time_zone = TIME_ZONE_COOKIE in request.cookies
    if WITHOUT_TIME_ZONE_QUERY not in request.query_params:
        if has_cookie and has_time_zone:
            return None
        _browser_id(request, user_id)  # the cookie that must come back
        return ask_time_zone(request)
    if has_cookie and not has_time_zone:
        return None
    # the page's own address, with its tab's: it asks again for what is missing
    items = request.query_params.multi_items()
    query = urlencode([(key, value) for key, value in items if key != WITHOUT_TIME_ZONE_QUERY])
    address = f"{request.url.path}?{query}" if query else request.url.path
    if has_cookie:  # both came back, e.g. after a reload, or at an address copied elsewhere
        return RedirectResponse(address, status_code=303, headers=_NO_STORE)
    return cookies_needed_page(request, address)


def _drop_leaving(request: Request, tab: object = None) -> None:
    """Drop the request's session if an answer on its way does so (`WebSession.is_leaving`).

    Rather than wait for that answer, which may never leave: the same request, sent again,
    would find the session.
    """
    _, user_id, browser = _owner(request)
    session_id = _session_id(request, tab)
    session = _store(request).peek(session_id, user_id, browser)
    if session is not None and session.is_leaving:
        _store(request).drop(session_id)


def _loaded_again(load: Callable[[Request], Response]) -> Callable[[Request], Response]:
    """Send the browser to the same address again when the session ends while `load` waits.

    Exit in another tab ends it this way. The second load finds no session: a page starts a new
    one.
    """

    @functools.wraps(load)
    def loaded(request: Request) -> Response:
        try:
            return load(request)
        except SessionEndedError:
            _drop_leaving(request)
            query = request.url.query
            address = request.url.path + (f"?{query}" if query else "")
            return RedirectResponse(address, status_code=303, headers=_NO_STORE)

    return loaded


@_loaded_again
def homepage(request: Request) -> Response:
    """Show the app; one with pages is sent to its first page's address."""
    instead = _before_session(request)
    if instead is not None:
        return instead
    found = _session_or_new(request)
    if found is None:
        return _too_many_sessions()
    session_id, session, _ = found
    home = session.home_path()
    # a page of the router, else this one, at its tab's address
    path = _tab_path(request, session_id, "/") if home is None else session.url(home)
    if path is not None:
        return RedirectResponse(path, status_code=303, headers=_NO_STORE)
    with session.lock:  # as `page`
        session.open_home(_page_query(request))
        path = _completed_address(request, session)
        loaded = None if path is not None else _loaded_page(request, session)
    if loaded is None:
        return RedirectResponse(str(path), status_code=303, headers=_NO_STORE)
    return _page_response(request, session, *loaded)


def _completed_address(request: Request, session: WebSession) -> str | None:
    """Get where to send a page whose address leaves out what its views show; None to stay."""
    if WITHOUT_TIME_ZONE_QUERY in request.query_params:
        return None  # its address must keep it: without it, the page asks the time zone again
    return session.address_to_complete(_page_query(request))


def _no_page(request: Request, route: str) -> Response:
    """Answer an address that no page's route can be: not found, but for a final `/`.

    That one goes to the address without it, as Starlette does for its other routes.
    """
    if route.endswith("/") and ROUTE_PATH_PATTERN.fullmatch(route[:-1]) is not None:
        query = f"?{request.url.query}" if request.url.query else ""
        # the pattern takes no first "/": never another site's address
        return RedirectResponse(f"/{route[:-1]}{query}", status_code=307, headers=_NO_STORE)
    return PlainTextResponse("Not Found", status_code=404, headers=_NO_STORE)


@_loaded_again
def page(request: Request) -> Response:
    """Show the app on the page of the address's route, such as `/results/charts`.

    An address no page has is not found, rather than sent to a page: a browser asks
    for addresses of its own (e.g. `/favicon.ico`), which must not navigate. One that no
    route can be (`ROUTE_PATH_PATTERN`), such as the icon's, gets no session: with a session
    per tab, each page's load would else build one. The session made for another one ends
    there: no page holds it, and it would take one of the server's (`max_sessions`).
    """
    route = request.path_params["route"]
    if ROUTE_PATH_PATTERN.fullmatch(route) is None:
        return _no_page(request, route)
    instead = _before_session(request)
    if instead is not None:
        return instead
    asked = _session_id(request)
    found = _session_or_new(request)
    if found is None:
        return _too_many_sessions()
    session_id, session, is_new = found
    path = _tab_path(request, session_id, request.url.path)
    loaded = None
    # one hold: another tab's answer can't take the log out that the page asks for as it opens
    with session.lock:
        is_found = session.open_route(route, _page_query(request))
        if is_found and path is None:
            path = _completed_address(request, session)
            if path is None:
                loaded = _loaded_page(request, session)
    if not is_found:
        if is_new:
            _store(request).drop(session_id)
            _name_session(request, asked)
        return PlainTextResponse("Not Found", status_code=404, headers=_NO_STORE)
    if loaded is None:
        return RedirectResponse(str(path), status_code=303, headers=_NO_STORE)
    return _page_response(request, session, *loaded)


def reload_poll(request: Request) -> Response:
    """Tell a page of a ``--reload`` server whether another process of it served the page.

    Then its answer reloads the page (``HX-Refresh``), which runs the changed code. Only
    a read: the next request restores the session (`SessionStore`). A server without
    ``--reload`` reloads the page too: a tab a ``--reload`` server served, left open on
    its address, would else ask it every second, for ever.
    """
    instance = _reload_instance(request)
    if instance is not None and request.query_params.get("instance") == instance:
        return Response(status_code=204, headers=_NO_STORE)
    return Response(headers=_RELOAD)


def _nothing() -> Response:
    """Answer a page's request with nothing: the page stays as it is."""
    return Response(status_code=204, headers=_NO_STORE)


async def duplicate_post(_request: Request, _error: Exception) -> Response:
    """Answer a post sent twice with nothing: the first one's answer brings its changes."""
    return _nothing()


async def freed_widget(_request: Request, _error: Exception) -> Response:
    """Reload a page that names a widget whose page the session freed, such as another tab's."""
    return reload_response(ReloadReason.OUTDATED)


async def ended_session(request: Request, _error: Exception) -> Response:
    """Reload a page whose session ended while its request waited, such as by another tab's Exit.

    Or send the page whose own Exit it was where that sent it (`_gone_reload`).
    """
    return await run_in_threadpool(_ended_reload, request)


def _ended_reload(request: Request) -> Response:
    _drop_leaving(request)
    # one saved to the disk while the request waited lives on: it wakes, as for any request
    _session(request)
    return _gone_reload(request)


async def outdated_database(request: Request, _error: Exception) -> Response:
    """Tell the user of a `DatabaseVersionError` that the app didn't catch."""
    return await run_in_threadpool(_tell_outdated, request)


def _tell_outdated(request: Request) -> Response:
    """Answer htmx with the message and what else changed, or a page's load with a page.

    The element that asked stays as it is (`HX-Reswap`), such as a table whose rows can't be
    read. A page can't load either: building it reads the database again.
    """
    if request.headers.get("hx-request") != "true":
        return notice_response(request, OUTDATED_DATABASE_HEADING, DATABASE_VERSION_MESSAGE)
    session = request.scope.get(SESSION_SCOPE)
    if session is None:
        # its session can't wake from the disk: the page loads again, and says so (above)
        return reload_response(ReloadReason.OUTDATED)
    try:
        with _answering(request):
            answer = session.tell_outdated()
    except SessionEndedError:  # as the request was refused, such as by another tab
        return _ended_reload(request)
    response = _polled(request, session, answer)
    response.headers["HX-Reswap"] = "none"
    return response


def _leave_again(url: str) -> Response:
    """Send the page that ended its session to `url`, where the answer that ended it did.

    The network can have lost that answer: the page would stay, without a session. A page that got
    it can still be there, on its way to a slow one: it ignores this answer (`LEFT_HEADER`), which
    would else ask for the next page again.
    """
    return Response(headers={**_NO_STORE, "HX-Redirect": url, LEFT_HEADER: "true"})


def _answering(request: Request) -> AbstractContextManager[None]:
    """Give the answers that the block makes their numbers among those of the request's page."""
    return answering(page_of(request.headers), report_of(request.headers))


async def widget_event(request: Request) -> Response:
    """Dispatch a browser event to a widget; respond with every fragment it changed."""
    session = await _session_off_loop(request)
    if session is None:
        return _gone_reload(request)
    studies_opened = session.studies_opened
    with session.held(), _answering(request):
        fields = await read_fields(request)
        event = fields.pop("event", "")
        lost = fields.pop("lost", None)
        widget_id = request.path_params["widget_id"]
        try:
            # in the order the page sent its posts, waiting for its turn off any thread
            async with session.post_order.turn(request.headers):
                # view callbacks are plain sync code: keep them off the event loop
                if lost is None or session.post_order.take_over(request.headers, lost):
                    handle = functools.partial(session.handle_event, studies_opened=studies_opened)
                    result = await run_in_threadpool(handle, widget_id, event, fields)
                else:  # its answer alone was lost
                    result = await run_in_threadpool(session.show_again, widget_id, event)
        except UnsupportedEventError as e:
            return PlainTextResponse(str(e), status_code=400)
        if result is None:
            return PlainTextResponse("Unknown widget", status_code=404)
        # held still: Exit drops it, which a session being saved would ignore
        return await _widget_response(request, session, result)


# Log out's flag, and the answers that check it, are modelled in specs/LogOut.tla, which
# `make specs` checks: change the spec with them, in the same commit.
async def log_out(request: Request) -> Response:
    """Answer the user's Log out (`MainView.on_log_out`), as `widget_event` answers a click.

    Without the session that served its page, the page goes to the logout address at once:
    no app's code is left to ask first.
    """
    logout_url: str | None = request.app.state.logout_url
    if logout_url is None:
        return PlainTextResponse("Not Found", status_code=404, headers=_NO_STORE)
    session = await _session_off_loop(request)
    if session is None:
        return Response(headers={**_NO_STORE, "HX-Redirect": logout_url})
    with session.held(), _answering(request):
        try:
            async with session.post_order.turn(request.headers):
                result = await run_in_threadpool(session.log_out_clicked)
        except SessionEndedError:  # while it waited, such as by Exit in another tab
            await run_in_threadpool(_drop_leaving, request)
            return Response(headers={**_NO_STORE, "HX-Redirect": logout_url})
        return await _widget_response(request, session, result)


def _leave(
    request: Request,
    session: WebSession,
    url: str,
    number: int | None = None,
    *,
    is_page: bool = False,
) -> Response:
    """Send the page to `url`; the session ends there if the app closed it (`MainView.close`).

    A page's load (`is_page`) goes there itself; htmx's requests follow ``HX-Redirect``. The
    `number` of the answer tells the page that it got it: it would else name it as lost, and
    leave again.
    """
    if session.closed:
        # e.g. Exit: end the session; the page it lands on starts a fresh one. By its own
        # id: the request's may name another one, such as a page's load that got a new one
        own_id = request.session.get(SESSION_KEY) if session.tab is None else session.tab
        _store(request).drop(own_id)
    if is_page:
        return RedirectResponse(url, status_code=303, headers=_NO_STORE)
    headers = {**_NO_STORE, "HX-Redirect": url}
    if number is not None:
        headers[ANSWER_HEADER] = str(number)
    return Response(headers=headers)


def _loaded_page(request: Request, session: WebSession) -> tuple[str, str | None]:
    """Get the page, and where it goes instead if the app logged the user out, else None."""
    with session.lock:
        html = session.page_html(_reload_instance(request), _style_links(request))
        return html, session.take_log_out()


def _page_response(
    request: Request, session: WebSession, html: str, logout_url: str | None
) -> Response:
    """Answer a page's load with `html`, or with the logout address the app asked for.

    E.g. a job's callback logged the user out while the page reloaded.
    """
    if logout_url is not None:
        return _leave(request, session, logout_url, is_page=True)
    return HTMLResponse(html, headers=_NO_STORE)


async def _widget_response(request: Request, session: WebSession, answer: Answer) -> Response:
    """Answer a widget request with the fragments it changed, and its page."""
    if answer.leaves_to is not None:
        # off the event loop: the session's end waits for its lock, which another thread, such
        # as a job's as it ends, can hold, and every session shares the loop
        return await run_in_threadpool(_leave, request, session, answer.leaves_to, answer.number)
    return _answered(session, answer)


def _address_header(change: AddressChange) -> str:
    """Get the header that gives the page its new address.

    htmx puts it in the history as it shows another page. The page's script does it for the
    same page, whose answer then shows early as any other (`page.js`).
    """
    if change is AddressChange.NEW_ENTRY:
        return "HX-Push-Url"
    if change is AddressChange.SAME_ENTRY:
        return "HX-Replace-Url"
    if change is AddressChange.SAME_PAGE:
        return "X-ComposeUI-Address"
    assert_never(change)


def _answered(session: WebSession, answer: Answer) -> Response:
    """Send the fragments of `answer`; a navigation puts its page's address in the history."""
    headers = dict(_NO_STORE)
    if answer.number is not None:
        headers[ANSWER_HEADER] = str(answer.number)
    if answer.moved is not None:
        headers[_address_header(answer.moved.change)] = session.url(answer.moved.path)
    return HTMLResponse(answer.body, headers=headers)


#: the digits of the most files a page's `count` can say
_MAX_COUNT_DIGITS = 6
#: the page's fields that name a file it kept (or a folder it found empty), and why
_PAGE_REFUSALS = {
    "too_large": UploadRefusal.TOO_LARGE,
    "too_many": UploadRefusal.TOO_MANY,
    "one_file": UploadRefusal.ONE_FILE,
    "no_file": UploadRefusal.NO_FILE,
    "large_folder": UploadRefusal.LARGE_FOLDER,
    "folder_too_many": UploadRefusal.FOLDER_TOO_MANY,
    "folder_too_large": UploadRefusal.FOLDER_TOO_LARGE,
}


def _count(fields: Mapping[str, str]) -> int:
    """Get how many files the page kept, which its field `count` gives: one, if none."""
    count = fields.get("count", "")
    if is_index(count) and len(count) <= _MAX_COUNT_DIGITS:
        return max(int(count), 1)
    return 1


async def widget_file(request: Request) -> Response:
    """Hand an uploaded file to its action, path field or cell; respond as `widget_event` does."""
    session = await _session_off_loop(request)
    if session is None:
        return _gone_reload(request)
    with session.held(), _answering(request):
        return await _receive_file(request, session)


async def _receive_file(request: Request, session: WebSession) -> Response:
    widget_id = request.path_params["widget_id"]
    studies_opened = session.studies_opened
    settings = session.settings
    async with receive_upload(request, upload_limit(settings), settings.min_free_disk) as (
        upload,
        fields,
    ):
        # the name of a file the page kept, over a limit: a refused body shows nothing
        kept_refusal, kept_name = next(
            (
                (refusal, fields[field])
                for field, refusal in _PAGE_REFUSALS.items()
                if field in fields
            ),
            (None, None),
        )
        if upload is None and kept_name is None:
            return PlainTextResponse("No file uploaded", status_code=400)
        try:
            async with session.post_order.turn(request.headers):
                if upload is None:
                    assert kept_refusal is not None  # a form without one is answered above
                    assert kept_name is not None
                    result = await run_in_threadpool(
                        session.refuse_upload,
                        widget_id,
                        kept_name,
                        kept_refusal,
                        _count(fields),
                    )
                elif upload.refusal is not None:
                    result = await run_in_threadpool(
                        session.refuse_upload,
                        widget_id,
                        upload.files[0].filename,
                        upload.refusal,
                        len(upload.files),
                    )
                else:
                    pick = functools.partial(session.pick_files, studies_opened=studies_opened)
                    result = await run_in_threadpool(pick, widget_id, upload.files, fields)
        except UnsupportedEventError as e:
            return PlainTextResponse(str(e), status_code=400)
    if result is None:
        return PlainTextResponse("Unknown widget", status_code=404)
    return await _widget_response(request, session, result)


def widget_fragment(request: Request) -> Response:
    """Return a widget's current fragment (e.g. a status bar whose message timed out)."""
    session = _session(request)
    if session is None:
        return _gone_reload(request)
    with _answering(request):
        answer = session.fragment(request.path_params["widget_id"])
    if answer is None:
        return PlainTextResponse("Unknown widget", status_code=404)
    # what changed outside any request came along, e.g. a job's callback that logged out, or
    # closed the session
    if answer.leaves_to is not None:
        return _leave(request, session, answer.leaves_to, answer.number)
    return _answered(session, answer)


async def chart_image(request: Request) -> Response:
    """Download a chart's image as a report's figure, drawn by matplotlib at its zoom.

    A plain link, like the state's download. Without matplotlib (the `report` extra), not
    found: the page draws its PNG itself. Without its session, not found: a redirect would
    save the page as the image.
    """
    session = await _named_session_off_loop(request)
    if session is None:
        return PlainTextResponse("Not Found", status_code=404, headers=_NO_STORE)
    if not chartimage.is_available():
        return PlainTextResponse("Not Found", status_code=404)
    query = dict(request.query_params)
    image_format = query.pop("format", "pdf").lower()
    widget_id = request.path_params["widget_id"]
    try:
        # matplotlib takes a while: off the event loop
        result = await run_in_threadpool(session.chart_image, widget_id, image_format, query)
    except ValueError as error:
        return PlainTextResponse(str(error), status_code=400)
    if result is None:
        return PlainTextResponse("Unknown widget", status_code=404)
    filename, body = result
    headers = {**_NO_STORE, "Content-Disposition": _attachment(filename)}
    return Response(body, media_type=chartimage.MEDIA_TYPES[image_format], headers=headers)


async def picture(request: Request) -> Response:
    """Serve the image of one of the session's `ImageView`s, at the version its page names."""
    session = await _session_off_loop(request)
    if session is None:
        return PlainTextResponse("Not Found", status_code=404, headers=_NO_STORE)
    result = await run_in_threadpool(
        session.picture, request.path_params["widget_id"], request.query_params.get("version", "")
    )
    if result is None:
        return PlainTextResponse("Not Found", status_code=404, headers=_NO_STORE)
    content, media_type = result
    return Response(content, media_type=media_type, headers=_PICTURE_HEADERS)


async def mesh_geometry(request: Request) -> Response:
    """Serve the surfaces of one of the session's `MeshView`s, at the version its page names."""
    session = await _session_off_loop(request)
    return await _mesh_values(request, None if session is None else session.mesh_geometry)


async def mesh_field(request: Request) -> Response:
    """Serve the field of one of the session's `MeshView`s, at the version its page names."""
    session = await _session_off_loop(request)
    return await _mesh_values(request, None if session is None else session.mesh_field)


async def mesh_deformation(request: Request) -> Response:
    """Serve the deformation of one of the session's `MeshView`s, at the version its page names."""
    session = await _session_off_loop(request)
    return await _mesh_values(request, None if session is None else session.mesh_deformation)


async def mesh_text(request: Request) -> Response:
    """Serve the text of a place of one of the session's `MeshView`s, where the mouse rests.

    400 for a place that the image lacks, else as the values of the mesh. The browser keeps none.
    """
    session = await _session_off_loop(request)
    if session is None:
        return PlainTextResponse("Not Found", status_code=404, headers=_NO_STORE)
    try:
        text = await run_in_threadpool(
            session.mesh_text, request.path_params["widget_id"], request.query_params
        )
    except OutdatedMeshError:
        return Response(status_code=204, headers=_NO_STORE)
    except UnknownPlaceError:
        return PlainTextResponse("Unknown place", status_code=400, headers=_NO_STORE)
    if text is None:
        return PlainTextResponse("Not Found", status_code=404, headers=_NO_STORE)
    return PlainTextResponse(text, headers=_NO_STORE)


async def _mesh_values(
    request: Request, read: Callable[[str, str], bytes | None] | None
) -> Response:
    """Answer with what `read`, a method of the session, gives.

    404 without a session or a mesh view, 204 at a version that the view doesn't show.
    """
    if read is None:
        return PlainTextResponse("Not Found", status_code=404, headers=_NO_STORE)
    try:
        body = await run_in_threadpool(
            read, request.path_params["widget_id"], request.query_params.get("version", "")
        )
    except OutdatedMeshError:
        # the view changed since the page showed it, as when its user goes fast through the
        # steps: no error for the browser to log, and nothing for it to keep
        return Response(status_code=204, headers=_NO_STORE)
    if body is None:
        return PlainTextResponse("Not Found", status_code=404, headers=_NO_STORE)
    # its address names its content, as an image's: the browser keeps it, no one else
    return Response(body, media_type="application/octet-stream", headers=_PICTURE_HEADERS)


def _attachment(filename: str) -> str:
    """Get the `Content-Disposition` of a download named `filename`."""
    # the name's own letters, which a header's latin-1 may not have, and a fallback of
    # printable ASCII: a quote or a backslash would end its quoted text, and a control
    # character the header (uvicorn refuses it, failing the download)
    ascii_name = "".join(c if " " <= c <= "~" and c not in '"\\' else "_" for c in filename)
    # every character but letters, digits and "_.-~" encoded: RFC 5987 takes no "/" there
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename, safe='')}"


def table_csv(request: Request) -> Response:
    """Download a large table's rows shown as CSV, streamed a few windows of rows at a time.

    A plain link, like a chart's image: it only reads.
    """
    session = _named_session(request)
    if session is None:
        return PlainTextResponse("Not Found", status_code=404, headers=_NO_STORE)
    result = session.table_csv(request.path_params["widget_id"])
    if result is None:
        return PlainTextResponse("Unknown widget", status_code=404)
    filename, chunks = result
    headers = {**_NO_STORE, "Content-Disposition": _attachment(filename)}
    return StreamingResponse(chunks, media_type="text/csv; charset=utf-8", headers=headers)


def table_selection(request: Request) -> Response:
    """Get the text of a large table's selected rows, which the page puts in the clipboard.

    Streamed a few windows of rows at a time, as `table_csv`: it only reads.
    """
    session = _named_session(request)
    chunks = None if session is None else session.table_selection(request.path_params["widget_id"])
    if chunks is None:
        return PlainTextResponse("Not Found", status_code=404, headers=_NO_STORE)
    return StreamingResponse(chunks, media_type="text/plain; charset=utf-8", headers=_NO_STORE)


async def download(request: Request) -> Response:
    """Give a file that the app made (`MainView.download`) to the page of its session.

    A plain link, which the page's script follows: the ticket names the file. It runs none
    of the app's code but a `StreamContent`'s writer, made where the app gave the file,
    which the first fetch takes: a ``HEAD`` only reads its headers. Without the session,
    not found: a redirect would save the page as the file.
    """
    session = await _session_off_loop(request)
    found = (
        None
        if session is None
        else await run_in_threadpool(
            session.take_download, request.path_params["ticket"], claim=request.method == "GET"
        )
    )
    if session is None or found is None:
        return PlainTextResponse("Not Found", status_code=404, headers=_NO_STORE)
    headers = {**_NO_STORE, "Content-Disposition": _attachment(found.filename)}
    if isinstance(found.content, StreamContent):
        if request.method == "HEAD":
            head = Response(media_type=found.media_type, headers=headers)
            del head.headers["content-length"]  # unknown until written
            return head
        places: StreamPlaces = request.app.state.stream_places
        return StreamResponse(
            session, found.content, places, media_type=found.media_type, headers=headers
        )
    if isinstance(found.content, bytes):
        return Response(found.content, media_type=found.media_type, headers=headers)
    if not found.content.is_file():  # the app's file is gone
        return PlainTextResponse("Not Found", status_code=404, headers=_NO_STORE)
    return FileResponse(found.content, media_type=found.media_type, headers=headers)


async def open_url(request: Request) -> Response:
    """Send the page's new tab to a URL that the app opens (`MainView.open_url`).

    The ticket names the URL, which only the app's code gave: a link can't send the tab
    anywhere else. It runs none of the app's code, and the answers stop naming the ticket.
    """
    session = await _session_off_loop(request)
    found = (
        None
        if session is None
        else await run_in_threadpool(session.take_url, request.path_params["ticket"])
    )
    if found is None:
        return PlainTextResponse("Not Found", status_code=404, headers=_NO_STORE)
    return RedirectResponse(found.url, status_code=303, headers=_NO_STORE)


def console_text(request: Request) -> Response:
    """Download a console's text, as a plain link does: it only reads."""
    session = _named_session(request)
    if session is None:
        return PlainTextResponse("Not Found", status_code=404, headers=_NO_STORE)
    result = session.console_text(request.path_params["widget_id"])
    if result is None:
        return PlainTextResponse("Unknown widget", status_code=404)
    filename, text = result
    headers = {**_NO_STORE, "Content-Disposition": _attachment(filename)}
    return Response(text, media_type="text/plain; charset=utf-8", headers=headers)


def jobs_poll(request: Request) -> Response:
    """Return the jobs' poller and what they changed, which it fetches while they run."""
    if FOLLOW_QUERY in request.query_params:
        return _follow_poll(request)
    session = _session(request)
    if session is None:
        return _gone_reload(request)
    with _answering(request):
        missed = _missed_posts(request, session)
        answer = session.poll_jobs((missed or {}).values())
    return _polled(request, session, answer, missed)


def page_events(request: Request) -> Response:
    """Open the stream that tells a page when to ask `/_composeui/jobs` (`push.py`).

    Only for a page that follows its session in memory, as `_follow_poll`: another one gets
    nothing, and goes on asking, which tells it where its session went. The stream says nothing
    of the session, but takes one of the browser's few places: another origin's page gets none.
    """
    if not is_same_origin(request.scope):
        return PlainTextResponse("Forbidden", status_code=403, headers=_NO_STORE)
    store = _store(request)
    session_id = _session_id(request)
    _, user_id, browser = _owner(request)
    session = store.peek(session_id, user_id, browser)
    tag = request.headers.get(SESSION_TAG_HEADER)
    if session is None or (tag is not None and tag != session.page_tag):
        return _nothing()

    def check() -> bool:
        session = store.peek(session_id, user_id, browser)
        goes_on, is_use = (False, False) if session is None else session.needs_stream()
        if is_use:
            store.visit(session_id, user_id, browser)
        return goes_on

    streams: PageStreams = request.app.state.page_streams
    return PageStream(
        streams, _cookie_browser_id(request, user_id) or str(session_id), session, check
    )


def _missed_posts(request: Request, session: WebSession) -> dict[int, str] | None:
    """Get the posts that never came, if the request's page names some that got no answer.

    By number, each with the id of the widget that the page may show otherwise than the session,
    or "". They are refused from now on. So this GET acts: only for a page of this origin.
    """
    page, failed = page_of(request.headers), failed_of(request.headers)
    if page is None or not failed or not is_same_origin(request.scope):
        return None
    # the loop's: no lock protects the order of the posts
    missed = anyio.from_thread.run_sync(session.post_order.refuse_missed, page, failed)
    return {number: failed[number] for number in missed}


def _follow_poll(request: Request) -> Response:
    """Return what other sessions changed to a poller that only follows them (`follows_only`).

    Not the user's request: it neither wakes a session on disk, nor counts as a use of the
    session unless `MainView.keeps_live`. So an open page doesn't keep its session for ever.
    Without its session in memory, the page stops asking, and says so: its user's next
    request opens the session as any other's does.
    """
    store = _store(request)
    session_id = _session_id(request)
    _, user_id, browser = _owner(request)
    session = store.peek(session_id, user_id, browser)
    tag = request.headers.get(SESSION_TAG_HEADER)
    followed = None
    missed: dict[int, str] | None = None
    if session is not None and (tag is None or tag == session.page_tag):
        try:
            with _answering(request):
                missed = _missed_posts(request, session)
                followed = session.follow((missed or {}).values())
        except SessionEndedError:  # or saved to the disk, as the fetch came
            _drop_leaving(request)
    if session is None or followed is None:
        left_for = store.left_for(page_of(request.headers), user_id)
        if left_for is not None:
            return _leave_again(left_for)
        return follow_stopped_response(request)
    answer, keeps_live = followed
    if keeps_live:
        store.visit(session_id, user_id, browser)
        request.scope[SESSION_SCOPE] = session
    return _polled(request, session, answer, missed)


def _polled(
    request: Request, session: WebSession, answer: Answer, missed: dict[int, str] | None = None
) -> Response:
    """Send the `answer` of a poll, or leave if the polled changes ended the session or its login.

    A polled change that navigated, such as a job's callback, puts the page's address in
    the history too (`Answer.moved`). With `missed`, the response names the posts of the page
    that never came (`_missed_posts`).
    """
    # e.g. a job's callback logged the user out, or closed the session: the page doesn't wait
    # for a click
    if answer.leaves_to is not None:
        return _leave(request, session, answer.leaves_to, answer.number)
    response = _answered(session, answer)
    if missed is not None:
        response.headers[MISSED_HEADER] = ",".join(map(str, missed))
    return response


@_loaded_again
def state_download(request: Request) -> Response:
    """Download the session's state as a file, the web side of `MainView.save_state`.

    A plain link, not htmx (htmx can't start downloads); without a session, the
    browser is sent to the page, which starts one. While a job's transaction waits for the
    page, the browser gets a page that says to try again. When a field holds a value that a
    study can't, it gets a page with Save's message: the log alone names the field.
    """
    session = _session(request)
    if session is None:
        return RedirectResponse("/", status_code=303)
    try:
        study = session.save_state()
    except EndlessWaitError:
        return notice_response(request, BUSY_HEADING, BUSY_MESSAGE)
    except UnsavableStateError as error:
        LOGGER.error("The study can't be saved: %s", error)  # noqa: TRY400 (the field is enough)
        return notice_response(request, NOT_DOWNLOADED_HEADING, UNSAVABLE_MESSAGE)
    return _state_file(*study)


async def state_save(request: Request) -> Response:
    """Fire Save's own `triggered`, then download the state as `state_download` does.

    A form's post rather than a link: the action changes the session, which a GET must
    not (a link from another site would fire it). Without the session that served its page,
    the browser gets a page that says the study wasn't saved: sent back to the app's page,
    the user could believe it was. Whether the work is lost depends on the cookie's session:
    none, or one that didn't serve the page, such as the same session woken from the disk.
    A post that names no Save action that the page lets act, such as one disabled since,
    saves nothing (`WebSession.save`), nor does one that comes while a job holds the database and
    waits for the page: a notification says why. A session that ends while the post waits gets
    the page of an ended one. The page that ended it itself goes on where it went (`_goes_on`).
    """
    form = await read_fields(request)
    tab = form.get(TAB_QUERY)
    session = await _session_off_loop(request, form.get(SESSION_TAG_FIELD), tab)
    if session is None:
        user_id = _user_id(_user(request))
        left_for = _store(request).left_for(page_of(form_order(form)), user_id)
        if left_for is not None:
            return _goes_on(left_for)
        if await _session_off_loop(request, tab=tab) is None:
            return notice_response(request, ENDED_HEADING, ENDED_MESSAGE)
        return notice_response(request, OUTDATED_HEADING, NOT_SAVED_MESSAGE)
    order = form_order(form)
    studies_opened = session.studies_opened
    # after the page's posts sent before it, e.g. a field's value as Save took the focus
    with session.held():
        try:
            async with session.post_order.turn(order):
                study = await run_in_threadpool(
                    session.save, form.get("trigger"), studies_opened=studies_opened
                )
        except SessionEndedError:  # while it waited, such as by Exit in another tab
            await run_in_threadpool(_drop_leaving, request, tab)
            user_id = _user_id(_user(request))
            left_for = _store(request).left_for(page_of(order), user_id)
            if left_for is not None:
                return _goes_on(left_for)
            return notice_response(request, ENDED_HEADING, ENDED_MESSAGE)
        # refused, e.g. Save disabled since the page showed it: no file, and the page
        # stays (a form's post answered with no content); a notification says why
        response = (
            Response(status_code=204, headers=_NO_STORE) if study is None else _state_file(*study)
        )
    post = post_of(order)
    if post is not None:
        # the page puts off a reload while Save's answer may still come, which a reload
        # would cancel: this tells it that the answer came (`page.js`)
        page, number = post
        response.set_cookie(
            SAVED_COOKIE + page, str(number), max_age=_SAVED_COOKIE_AGE, samesite="strict"
        )
    return response


def _goes_on(url: str) -> Response:
    """Send the page that ended its session on to `url`: its form's post stopped it on its way.

    Not a redirect: the page's policy (`form-action`) lets a form's post go to no other site,
    such as the logout address.
    """
    return HTMLResponse("", headers={**_NO_STORE, "Refresh": f"0; url={url}"})


def _state_file(filename: str, body: bytes, media_type: str) -> Response:
    headers = {**_NO_STORE, "Content-Disposition": f'attachment; filename="{filename}"'}
    return Response(body, media_type=media_type, headers=headers)


async def state_upload(request: Request) -> Response:
    """Load an uploaded state file, the web side of `MainView.load_state`.

    The answer swaps the views that the study and Open's own `triggered` changed, such as the
    page shown, as an event's does: the page doesn't reload. A rejected file leaves the state
    alone and says why in the status bar. A study with unsaved changes, or a run that asks,
    first asks the user: the fragments show the question. The page keeps a file over the limit,
    and sends its name alone, as `too_large`: a refused body would show nothing.
    """
    session = await _session_off_loop(request)
    if session is None:
        return _gone_reload(request)
    limit, free_disk = study_limit(session.settings), study_free_disk(session.settings)
    with session.held(), _answering(request):
        async with receive_upload(request, limit, free_disk) as (upload, fields):
            received: Path | UploadRefusal
            if upload is None:
                if "too_large" not in fields:
                    return PlainTextResponse("No file uploaded", status_code=400)
                filename, received = fields["too_large"], UploadRefusal.TOO_LARGE
            elif len(upload.files) > 1:
                return PlainTextResponse("Open takes one file", status_code=400)
            else:
                file = upload.files[0]
                filename = file.filename
                # refused, the file is cut
                received = file.path if upload.refusal is None else upload.refusal
            try:
                async with session.post_order.turn(request.headers):
                    answer = await run_in_threadpool(
                        session.load_state, fields.get("trigger"), filename, received
                    )
            except UnsupportedEventError as e:  # e.g. Open disabled since the page showed it
                return PlainTextResponse(str(e), status_code=400)
        return await _widget_response(request, session, answer)


def icon(request: Request) -> Response:
    """Serve an icon file a view named; any other name is not found."""
    path = icon_path(request.path_params["name"])
    if path is None or not path.is_file():
        return PlainTextResponse("Not Found", status_code=404)
    return FileResponse(path, headers=_ICON_HEADERS)
