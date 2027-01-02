"""Answer the requests of a page that an older version of ComposeUI served.

After an upgrade that changes the backend's addresses, a tab left open sends its requests to
addresses that the server no longer serves. htmx shows no 404: a click would do nothing
until the user reloads. So an address not found, asked by a page of another version, reloads
that page, once: the page that comes back names this version, and a 404 of this version stays
a 404. A page before this check names no version: it reloads too.

Save posts a form, which the browser follows: it gets a page that says the study wasn't saved,
never a page that looks as if it was. The same page answers a study's download that a job holds up,
or of a study that can't be saved.

A reload says why (`RELOADED_HEADER`), and the reloaded page says so (`reloaded_notice`), with
whether its last action was lost: the server did nothing of a post that it answered this way.

A page whose post, or whose own asks, got no answer says so too, without a reload
(`connection_notice`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable, Optional
from urllib.parse import urlsplit

import attrs
from markupsafe import Markup
from starlette.datastructures import URL, Headers
from starlette.requests import Request
from starlette.responses import HTMLResponse, Response

from composeui.core.translation import T, Translate, no_translation
from composeui.webcore.markup import Html
from composeui.webcore.page import (
    PAGE_VERSION,
    RELOADED_HEADER,
    STALE_HEADER,
    VERSION_HEADER,
    ReloadReason,
    follow_stopped_notice,
    get_notice_page,
)

if TYPE_CHECKING:
    from starlette.types import ASGIApp, Message, Receive, Scope, Send

    from composeui.webcore.style import StyleFiles

#: the statuses of an address that the server doesn't serve, or not for that method
_NOT_SERVED = frozenset({404, 405})
_NO_STORE = {"Cache-Control": "no-store"}

#: the server keeps the work of a session that it still has, or not, if its page is outdated
NOT_SAVED_MESSAGE = T(
    "Your study wasn't saved. Go back to the app and check your work before you save it again."
)
UPDATED_HEADING = T("The app was updated")
#: e.g. a session woken from the disk, which shows a new page, or another tab's
OUTDATED_HEADING = T("This page is out of date")
#: no session: the work went with it
ENDED_HEADING = T("Your session ended")
ENDED_MESSAGE = T("Your study wasn't saved, and its unsaved changes are lost.")
#: a job holds the data that Save copies, and waits for the page (`EndlessWaitError`)
BUSY_HEADING = T("The app is busy")
BUSY_MESSAGE = T(
    "Your study wasn't saved: the app is still writing its data. Try again in a moment."
)
#: a field holds a value that a study can't (`UnsavableStateError`)
NOT_DOWNLOADED_HEADING = T("The study wasn't downloaded")
#: a page that can't load, or a file that can't be sent (`DatabaseVersionError`)
OUTDATED_DATABASE_HEADING = T("The data was updated")
BACK_TEXT = T("Back to the app")
#: a page that followed other sessions' changes, whose session went to disk or ended
FOLLOW_STOPPED_MESSAGE = T("This page no longer shows the other users' changes.")
RELOAD_TEXT = T("Reload")
#: a post that the server answered with a reload: it did nothing of it
ACTION_LOST_MESSAGE = T("Your last action wasn't done: do it again.")
#: a post that never came; the user may have acted since, so it isn't always the last one
ACTION_MISSED_MESSAGE = T(
    "One of your actions didn't reach the server: check, then do it again if needed."
)
#: the network or the server failed: the page can't tell whether the server got the post
NO_ANSWER_MESSAGE = T("The server doesn't answer. Your last action may not have been done.")
#: the page's own asks failed for a while: the user did nothing that can be lost
NOT_UP_TO_DATE_MESSAGE = T(
    "No answer from the server for a while. What you see may be out of date."
)
CLOSE_TEXT = T("Close")


@attrs.frozen
class NoticeLook:
    """What a notice page takes from the app: its title, language, icon and translation.

    The server's, not a session's: a notice has no session, or not the page's.
    """

    title: str = "ComposeUI"
    language: str = "en"
    #: the address of the app's icon, or None without one
    icon: Optional[str] = None
    translate: Translate = no_translation


def reload_response(reason: ReloadReason) -> Response:
    """Get the answer that reloads the page, for `reason`, which the reloaded page says."""
    headers = {**_NO_STORE, "HX-Refresh": "true", STALE_HEADER: "true"}
    return Response(headers={**headers, RELOADED_HEADER: reason.value})


def reloaded_notice(translate: Translate) -> Markup:
    """Get what a page says once reloaded for a `ReloadReason`, in a template.

    `page.js` shows its heading for the reason: in a modal dialog when a post was answered
    with the reload, as the user's last action wasn't done, else in a toast in a corner. Each
    text of the server, translated here.
    """
    headings = Html(
        '<span data-reason="{ended}">{ended_text}</span>'
        '<span data-reason="{outdated}">{outdated_text}</span>'
        '<span data-reason="{updated}">{updated_text}</span>'
    ).format(
        ended=ReloadReason.ENDED.value,
        ended_text=translate(ENDED_HEADING),
        outdated=ReloadReason.OUTDATED.value,
        outdated_text=translate(OUTDATED_HEADING),
        updated=ReloadReason.UPDATED.value,
        updated_text=translate(UPDATED_HEADING),
    )
    close = translate(CLOSE_TEXT)
    # an alert dialog of its own, never `data-dialog`: closing it posts nothing to the app
    return Html(
        '<template id="cui-reloaded">'
        '<div class="toast toast-end z-50" data-cui="reloaded">'
        '<div role="status" class="alert alert-info alert-soft text-sm">'
        "{headings}"
        '<button type="button" class="btn btn-ghost btn-xs" data-close-reloaded>{close}</button>'
        "</div></div>"
        '<dialog class="modal" data-cui="reloaded" role="alertdialog"'
        ' aria-labelledby="cui-reloaded-heading" aria-describedby="cui-reloaded-action">'
        '<div class="modal-box">'
        '<h2 id="cui-reloaded-heading" class="text-lg font-bold">{headings}</h2>'
        '<p id="cui-reloaded-action" class="py-4">{action_lost}</p>'
        '<div class="modal-action">'
        '<button type="button" class="btn btn-primary" autofocus data-close-reloaded>{close}'
        "</button></div></div></dialog></template>"
    ).format(headings=headings, close=close, action_lost=translate(ACTION_LOST_MESSAGE))


def connection_notice(translate: Translate, *, oob: bool = False) -> Markup:
    """Get what the page says, in a toast, of a server that doesn't answer.

    `page.js` shows a copy with one of the three messages: the first while a post gets no
    answer, the second while the page's own asks get none, the third once the server says that
    a post never came. With `oob`, swapped in, as the language changes.
    """
    return Html(
        '<div id="cui-connection" hidden{swap}>'
        '<div class="toast toast-end z-50" data-cui="connection">'
        '<div role="status" class="alert alert-warning alert-soft text-sm">'
        '<span data-notice="no-answer">{no_answer}</span>'
        '<span data-notice="not-up-to-date">{not_up_to_date}</span>'
        '<span data-notice="missed">{missed}</span>'
        '<button type="button" class="btn btn-ghost btn-xs" data-close-connection>{close}</button>'
        "</div></div></div>"
    ).format(
        swap=Markup(' hx-swap-oob="true"') if oob else "",
        no_answer=translate(NO_ANSWER_MESSAGE),
        not_up_to_date=translate(NOT_UP_TO_DATE_MESSAGE),
        missed=translate(ACTION_MISSED_MESSAGE),
        close=translate(CLOSE_TEXT),
    )


def back_link(request: Request) -> str:
    """Get the address of the page that sent `request`, if of this origin; else the home page.

    Its path alone: a page's address never takes the user to another site.
    """
    referer = request.headers.get("referer")
    if referer is not None:
        parts = urlsplit(referer)
        own = URL(scope=request.scope)
        if (parts.scheme, parts.netloc) == (own.scheme, own.netloc) and _is_own_path(parts.path):
            return parts.path
    return "/"


def _is_own_path(path: str) -> bool:
    # "//host" and "/\host" are another host's address for a browser, which also drops tabs
    # and line breaks in an address: "/<tab>/host" too. A browser sends a `Referer`
    # percent-encoded, so its path has no space or control character of its own.
    return (
        path.startswith("/")
        and not path.startswith(("//", "/\\"))
        and path.isascii()
        and path.isprintable()
        and " " not in path
    )


def follow_stopped_response(request: Request) -> Response:
    """Get the notice that replaces the jobs' poller once it can no longer follow the others.

    Its link reloads the page that asked, which opens its session, or a new one if it ended.
    """
    look: NoticeLook = request.app.state.notice_look
    notice = follow_stopped_notice(
        look.translate(FOLLOW_STOPPED_MESSAGE), back_link(request), look.translate(RELOAD_TEXT)
    )
    return HTMLResponse(notice, headers=_NO_STORE)


def notice_html(request: Request, heading: str, message: str, *, link: str, link_text: str) -> str:
    """Get a page of the app's look that tells the user what happened, each text translated."""
    look: NoticeLook = request.app.state.notice_look
    style_files: StyleFiles = request.app.state.style_files
    return get_notice_page(
        look.title,
        look.language,
        heading=look.translate(heading),
        message=look.translate(message),
        link=link,
        link_text=look.translate(link_text),
        icon=look.icon,
        style_links=style_files.links,
    )


def notice_response(request: Request, heading: str, message: str) -> Response:
    """Get the page telling that a request did nothing, with a link back to the app.

    409: it conflicts with the server's state, such as an ended session, a new version, a
    database that a job holds, one that another process upgraded, or a study that can't be saved.
    """
    html = notice_html(request, heading, message, link=back_link(request), link_text=BACK_TEXT)
    return HTMLResponse(html, status_code=409, headers=_NO_STORE)


def _stale_answer(scope: Scope) -> Callable[[], Response] | None:
    """Get what answers `scope`'s request if its address isn't served; None to keep the 404.

    A request of the page's own scripts names the page's version: htmx's always
    (`HX-Request`), the scripts' fetches with `VERSION_HEADER`. A form's post is the
    browser's navigation.
    """
    headers = Headers(scope=scope)
    version = headers.get(VERSION_HEADER)
    if headers.get("hx-request") == "true" or version is not None:
        if version == PAGE_VERSION:
            return None  # a page of this version: reloading it would ask the same again
        return lambda: reload_response(ReloadReason.UPDATED)
    if scope["method"] == "POST" and headers.get("sec-fetch-mode") == "navigate":
        request = Request(scope)
        return lambda: notice_response(request, UPDATED_HEADING, NOT_SAVED_MESSAGE)
    return None


class StalePageMiddleware:
    """Answer a page of another version whose address isn't served, as `_stale_answer` says.

    Inside `SameOriginMiddleware`: only the app's own pages get here with a post.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        answer = _stale_answer(scope)
        if answer is None:
            await self.app(scope, receive, send)
            return
        is_replaced = False

        async def send_or_replace(message: Message) -> None:
            nonlocal is_replaced
            if message["type"] == "http.response.start" and message["status"] in _NOT_SERVED:
                is_replaced = True
                response = answer()
                # e.g. a session that the route built: the reloaded page uses it, rather than
                # leave it for `session_ttl` and build another
                response.raw_headers.extend(
                    (name, value) for name, value in message["headers"] if name == b"set-cookie"
                )
                await response(scope, receive, send)
            elif not is_replaced:  # the not-found answer's body is dropped
                await send(message)

        await self.app(scope, receive, send_or_replace)
