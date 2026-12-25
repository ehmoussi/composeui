"""Refuse a request body larger than any upload the app accepts, or a form of too many fields.

A route reads a file only up to its limit (`MAX_STATE_SIZE`, `MainView.max_upload_size`), but
it still reads the whole body, and Starlette's form parser spools files with no limit. An upload
of many gigabytes would fill the disk, or keep the server busy, before the route could answer.

A form within that limit can still hold millions of empty fields, which take seconds to parse on
the event loop. Starlette refuses them since 1.3.1, which Python 3.9 doesn't have: `read_fields`
counts them first.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from python_multipart.multipart import parse_options_header
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException
from starlette.responses import PlainTextResponse

from composeui.webcore.session import MAX_STATE_SIZE

if TYPE_CHECKING:
    from starlette.requests import Request
    from starlette.types import ASGIApp, Message, Receive, Scope, Send


#: room around a file for the form's other fields, so a file just too large still gets the
#: route's own message
_FORM_ROOM = 1024 * 1024
#: largest request body accepted outside the route of file uploads, in bytes: a study
MAX_BODY_SIZE = MAX_STATE_SIZE + _FORM_ROOM
#: the most fields of a form that `read_fields` reads: Starlette's own limit, where it has one
MAX_FORM_FIELDS = 1000
#: the route of file uploads, the only one that writes a body to a file under the app's limits
_UPLOAD_ROUTE = re.compile(r"/_composeui/widget/[^/]+/file")


def max_upload_body_size(max_upload_size: int | None) -> int | None:
    """Get the largest request body that the route of file uploads accepts, in bytes.

    None, for no limit, when `max_upload_size` is None (`upload_limit`).
    """
    return None if max_upload_size is None else max_upload_size + _FORM_ROOM


async def read_fields(request: Request) -> dict[str, str]:
    """Get the fields of a form without a file, the last value of a name sent twice.

    A form of more than `MAX_FORM_FIELDS` raises `HTTPException` before it is parsed. A body of
    another type isn't read: the page sends a form with a file to the routes that take one only
    (`receive_upload`).
    """
    content_type, _ = parse_options_header(request.headers.get("content-type"))
    if content_type != b"application/x-www-form-urlencoded":
        return {}
    body = await request.body()
    # an older python-multipart ends a field at a ";" too; a browser sends one in a value as %3B
    if body.count(b"&") + body.count(b";") >= MAX_FORM_FIELDS:
        raise HTTPException(400, "The form has too many fields")
    form = await request.form()
    return {name: value for name, value in form.items() if isinstance(value, str)}


class BodySizeLimitMiddleware:
    """Answer 413 to a body over `MAX_BODY_SIZE`, or `max_upload_size` for the upload route.

    A `max_upload_size` of None takes an upload of any size (`upload_limit`).

    The app's larger limit reaches no other route: their form parser would spool the body, or
    keep it in memory, under no limit of the disk.
    """

    def __init__(self, app: ASGIApp, max_upload_size: int | None) -> None:
        self.app = app
        self.max_upload_body_size = max_upload_body_size(max_upload_size)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        is_upload = _UPLOAD_ROUTE.fullmatch(scope["path"]) is not None
        max_size = self.max_upload_body_size if is_upload else MAX_BODY_SIZE
        if max_size is None:
            # a server of one user: the disk's check of the upload's route still applies
            await self.app(scope, receive, send)
            return
        try:
            length = int(Headers(scope=scope).get("content-length", "0"))
        except ValueError:
            length = 0  # malformed, if the HTTP server lets it through: the body is counted
        if length > max_size:
            response = PlainTextResponse("Request body too large", status_code=413)
            await response(scope, receive, send)
            return
        received = 0

        async def limited_receive() -> Message:
            # a body without a length (chunked), or longer than it said
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > max_size:
                    # raised in the route reading the body: Starlette answers it
                    raise HTTPException(413, "Request body too large")
            return message

        await self.app(scope, limited_receive, send)
