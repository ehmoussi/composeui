"""Tell a user that the app needs cookies, when the browser's never come back to the server.

The session's id is in a cookie. Without it, the page's first post finds no session, and its
answer reloads the page, which gets a new session: without end, each session counting in
`max_sessions`. A browser can refuse the cookies, and a proxy can take them out. So `routes.py`
builds a session for a page only once the browser gave back a cookie that the server signed.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.responses import HTMLResponse, PlainTextResponse

from composeui.core.translation import T
from composeui.webcore.stale import RELOAD_TEXT, notice_html

if TYPE_CHECKING:
    from starlette.requests import Request
    from starlette.responses import Response

    from composeui.webcore.stale import NoticeLook

_NO_STORE = {"Cache-Control": "no-store"}

NEEDED_HEADING = T("This app needs cookies")
NEEDED_MESSAGE = T(
    "Allow cookies for this site, then reload the page. If they are already allowed, a proxy"
    " between your browser and the app may remove them."
)


def cookies_needed_page(request: Request, link: str) -> Response:
    """Get the page that says so to a browser, whose button loads the app at `link`."""
    html = notice_html(request, NEEDED_HEADING, NEEDED_MESSAGE, link=link, link_text=RELOAD_TEXT)
    return HTMLResponse(html, headers=_NO_STORE)


def cookies_needed_text(request: Request) -> Response:
    """Get the same as a text, for a client that shows no page, such as a script's check."""
    look: NoticeLook = request.app.state.notice_look
    text = f"{look.translate(NEEDED_HEADING)}\n\n{look.translate(NEEDED_MESSAGE)}"
    return PlainTextResponse(text, headers=_NO_STORE)
