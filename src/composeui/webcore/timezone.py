"""The time zone of the user's browser, which the main views are built with (`MainView.time_zone`).

No header of a request gives it, and a session builds its main view at the page's first
load, before any script runs. So each page's script keeps the browser's time zone in a
cookie (`page.js`), and a browser that comes without it gets a page that only does that, then
loads the address again.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Final
from urllib.parse import urlencode
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from starlette.responses import HTMLResponse

from composeui.webcore.page import get_time_zone_page

if TYPE_CHECKING:
    from starlette.requests import Request
    from starlette.responses import Response

    from composeui.webcore.stale import NoticeLook

#: the cookie that `page.js` sets, holding an IANA name, such as ``Europe/Paris``, or nothing
#: when the browser knows none. Not in the signed cookie, which no script can read or write:
#: a wrong one only shows its own browser other hours
TIME_ZONE_COOKIE: Final = "cui-time-zone"
#: the query of a page's address that goes on without the browser's time zone: a browser
#: without scripts or cookies would get the page that asks for it at each load
WITHOUT_TIME_ZONE_QUERY: Final = "cui-without-time-zone"
#: an IANA name: no ``.``, so no other file or module than a time zone's
_NAME = re.compile(r"[A-Za-z0-9_+/-]{1,64}")


def browser_time_zone(request: Request) -> ZoneInfo | None:
    """Get the time zone that the request's browser gives; None without one that is known."""
    name = request.cookies.get(TIME_ZONE_COOKIE, "")
    if _NAME.fullmatch(name) is None:
        return None
    try:
        return ZoneInfo(name)
    except (ValueError, OSError, ZoneInfoNotFoundError):
        # ``/etc/passwd``; ``America``, a folder of time zones; a name that no time zone has
        return None


def ask_time_zone(request: Request) -> Response | None:
    """Answer a page's load with the page that asks for the time zone; None if it isn't needed.

    Only to a client that asks for HTML, as each browser does for a page: a script's check of
    the server gets the app.
    """
    if (
        TIME_ZONE_COOKIE in request.cookies
        or WITHOUT_TIME_ZONE_QUERY in request.query_params
        or "text/html" not in request.headers.get("accept", "")
    ):
        return None
    look: NoticeLook = request.app.state.notice_look
    query = urlencode([*request.query_params.multi_items(), (WITHOUT_TIME_ZONE_QUERY, "")])
    html = get_time_zone_page(
        look.title, look.language, icon=look.icon, without_url=f"{request.url.path}?{query}"
    )
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})
