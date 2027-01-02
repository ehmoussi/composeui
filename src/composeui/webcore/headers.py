"""The headers every response carries, whatever route or middleware answers it.

- Scripts: the page runs only the app's own script files, unless the app agreed to more
  (`WebSettings.page_needs`). So text that ever got past the escaping (`Markup`) can't run as a
  script, inline or evaluated. Inline style attributes stay allowed: the renderers lay out with
  them, and they run nothing.
- Clickjacking: another site could show the app in a hidden frame. So the user's clicks
  reach it from the app's own page, which the origin check (`origin.py`) lets through. So
  no page of the app may be shown in a frame.
- No MIME sniffing: a browser keeps to the content type each response says it is. So an
  uploaded or served file can't run as a script or a page it doesn't say it is.
- Referrer: the app's addresses aren't sent to other sites, and its own requests still
  carry them, which the origin check falls back to.

A 404 also says that it is the app's own (`NOT_FOUND_HEADER`), not a proxy's.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.datastructures import MutableHeaders
from starlette.status import HTTP_404_NOT_FOUND

from composeui.core.webwidget import NO_NEEDS
from composeui.webcore.page import NOT_FOUND_HEADER

if TYPE_CHECKING:
    from starlette.types import ASGIApp, Message, Receive, Scope, Send

    from composeui.core.webwidget import PageNeeds


def page_policy(needs: PageNeeds) -> str:
    """Get the page's policy, opened to what the app agreed to (`WebSettings.page_needs`).

    Scripts stay local; maps alone fetch raster tiles from OSM, without credentials.
    """
    scripts = ["'self'", *needs.scripts_from]
    if needs.webassembly:
        scripts.append("'wasm-unsafe-eval'")
    if needs.eval:
        scripts.append("'unsafe-eval'")
    directives = [
        "default-src 'self'",
        f"script-src {' '.join(scripts)}",
        " ".join(("style-src 'self'", *needs.styles_from)),
        "style-src-attr 'unsafe-inline'",
        " ".join(("img-src 'self' data:", *needs.images_from)),
        "object-src 'none'",
        " ".join(("connect-src 'self' https://tile.openstreetmap.org", *needs.data_from)),
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ]
    if needs.fonts_from:
        directives.append(" ".join(("font-src 'self'", *needs.fonts_from)))
    if needs.frames_from:
        directives.append(" ".join(("frame-src 'self'", *needs.frames_from)))
    if needs.workers:
        directives.append("worker-src 'self' blob:")
    return "; ".join(directives)


#: the policy of an app that agreed to nothing more
POLICY = page_policy(NO_NEEDS)


class SecurityHeadersMiddleware:
    """Add the content, framing, sniffing and referrer headers to every response.

    And its own mark to a 404: outermost, it sees those of each route and middleware.
    """

    def __init__(self, app: ASGIApp, policy: str = POLICY) -> None:
        self.app = app
        self._policy = policy

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                # beside a route's own (an icon's), which can then only be stricter
                headers.append("Content-Security-Policy", self._policy)
                # the older framing header, for browsers without `frame-ancestors`
                headers["X-Frame-Options"] = "DENY"
                # kept when a route sets them (e.g. an icon's)
                headers.setdefault("X-Content-Type-Options", "nosniff")
                headers.setdefault("Referrer-Policy", "same-origin")
                if message["status"] == HTTP_404_NOT_FOUND:
                    headers[NOT_FOUND_HEADER] = "true"
            await send(message)

        await self.app(scope, receive, send_with_headers)
