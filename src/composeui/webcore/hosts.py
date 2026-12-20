"""Refuse a request whose ``Host`` names a server that this one doesn't serve (DNS rebinding).

A page of another site can point its own name at this server's address once it is loaded: its
script's requests then reach the app from the same origin for the browser, which the origin
check (`origin.py`) lets through, from the user's own computer or network. The ``Host`` header
still names that site, as the browser sent it. Such an attack needs a name that its site owns:
``localhost`` and an IP address, which no site can point elsewhere, are always served. Other
names must be in the app's list (`WebSettings.allowed_hosts`, ``COMPOSEUI_ALLOWED_HOSTS``).
"""

from __future__ import annotations

import ipaddress
import logging
import time
from typing import TYPE_CHECKING

from starlette.datastructures import Headers
from starlette.responses import PlainTextResponse

if TYPE_CHECKING:
    from collections.abc import Iterable

    from starlette.types import ASGIApp, Receive, Scope, Send

LOGGER = logging.getLogger("COMPOSEUI")

#: the name that a browser keeps for the computer itself: no site can point it elsewhere
LOCAL_NAME = "localhost"
#: the entry of `WebSettings.allowed_hosts` that serves every name
ANY_HOST = "*"
#: seconds between two refusals that the server logs: an administrator still sees the name to
#: add within seconds, and a scan of many names, or an attack, doesn't fill the log
LOG_INTERVAL = 10.0
REFUSAL = (
    "This server doesn't serve the host name of this address. Its administrator can add the"
    " name to WebSettings(allowed_hosts=...) or to the COMPOSEUI_ALLOWED_HOSTS environment"
    " variable."
)


def host_name(host: str) -> str | None:
    """Get the host name of a ``Host`` header, in lowercase, without its port; None if invalid.

    An IPv6 address comes without its brackets, e.g. ``::1`` for ``[::1]:8000``.
    """
    if host.startswith("["):
        name, bracket, port = host[1:].partition("]")
        # an address only, without a zone (``%eth0``), which a browser never sends
        if bracket == "" or "%" in name or not is_ip_address(name):
            return None
    else:
        name, colon, port = host.partition(":")
        port = colon + port
    # nothing after the name, or a port
    if port != "" and not (port[0] == ":" and port[1:].isascii() and port[1:].isdigit()):
        return None
    # ``app.example.org.`` is the same name, written whole
    return name.lower().removesuffix(".")


def is_allowed_host(host: str | None, allowed_hosts: frozenset[str]) -> bool:
    """Tell whether a request whose ``Host`` is `host` reaches the app.

    `allowed_hosts` holds names in lowercase, without a final dot, or `ANY_HOST`.
    """
    if ANY_HOST in allowed_hosts:
        return True
    name = None if host is None else host_name(host)
    if name is None:
        return False
    return name == LOCAL_NAME or name in allowed_hosts or is_ip_address(name)


def allowed_names(names: Iterable[str]) -> frozenset[str]:
    """Get `names` as `is_allowed_host` compares them: lowercase, without a final dot."""
    return frozenset(name.lower().removesuffix(".") for name in names)


def is_ip_address(name: str) -> bool:
    """Tell whether `name` is an IP address, such as ``127.0.0.1`` or ``::1``."""
    try:
        ipaddress.ip_address(name)
    except ValueError:
        return False
    return True


def is_loopback(host: str) -> bool:
    """Tell whether `host`, as ``--host`` gives it, serves this computer only.

    ``localhost``, or an address such as ``127.0.0.1`` or ``::1``: no name is looked up.
    """
    if host.lower().removesuffix(".") == LOCAL_NAME:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class HostCheckMiddleware:
    """Answer 400 to a request for a name other than ``localhost``, an IP address or one allowed."""

    def __init__(self, app: ASGIApp, allowed_hosts: Iterable[str]) -> None:
        self.app = app
        self.allowed_hosts = allowed_names(allowed_hosts)
        #: when the server last logged a refusal (`time.monotonic`), or None before the first
        self._logged_at: float | None = None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        host = Headers(scope=scope).get("host")
        if is_allowed_host(host, self.allowed_hosts):
            await self.app(scope, receive, send)
            return
        self._log(host)
        response = PlainTextResponse(REFUSAL, status_code=400)
        await response(scope, receive, send)

    def _log(self, host: str | None) -> None:
        """Log a refusal, at most one each `LOG_INTERVAL`: the administrator learns the name."""
        now = time.monotonic()
        if self._logged_at is not None and now - self._logged_at < LOG_INTERVAL:
            return
        self._logged_at = now
        name = None if host is None else host_name(host)
        if name is None:
            LOGGER.warning("Refused a request without a valid Host header: %r", host)
            return
        LOGGER.warning(
            "Refused a request for the host name %r: add it to WebSettings(allowed_hosts=...)"
            " or to COMPOSEUI_ALLOWED_HOSTS if the users open the app at that name",
            name,
        )
