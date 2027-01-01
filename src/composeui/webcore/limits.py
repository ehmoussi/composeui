"""Refuse a request body larger than any upload the app accepts, or a form of too many fields.

A route reads a file only up to its limit (`WebSettings.max_study_size`, `max_upload_size`), but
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

if TYPE_CHECKING:
    from starlette.requests import Request
    from starlette.types import ASGIApp, Message, Receive, Scope, Send


#: room around a file for the form's other fields, so a file just too large still gets the
#: route's own message
_FORM_ROOM = 1024 * 1024
#: largest request body accepted outside the routes that take a file, in bytes
MAX_BODY_SIZE = 6 * 1024 * 1024
#: the most fields of a form that `read_fields` reads: Starlette's own limit, where it has one
MAX_FORM_FIELDS = 1000
#: the routes that write a body to a file under the app's limits: file uploads, and Open
_UPLOAD_ROUTE = re.compile(r"/_composeui/widget/[^/]+/file")
_STUDY_ROUTE = "/_composeui/state"


def _with_form(max_file_size: int | None) -> int | None:
    """Get the largest request body for a file of at most `max_file_size` bytes; None: no limit."""
    return None if max_file_size is None else max_file_size + _FORM_ROOM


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
    """Answer 413 to a body over `MAX_BODY_SIZE`, or over the app's limit where a file goes.

    `max_upload_size` is the limit of the upload route, and `max_study_size` the one of Open:
    None takes a file of any size (`upload_limit`, `study_limit`).

    The app's larger limits reach no other route: their form parser would spool the body, or
    keep it in memory, under no limit of the disk.
    """

    def __init__(
        self, app: ASGIApp, max_upload_size: int | None, max_study_size: int | None
    ) -> None:
        self.app = app
        self.max_upload_body_size = _with_form(max_upload_size)
        self.max_study_body_size = _with_form(max_study_size)

    def _max_size(self, path: str) -> int | None:
        if _UPLOAD_ROUTE.fullmatch(path) is not None:
            return self.max_upload_body_size
        return self.max_study_body_size if path == _STUDY_ROUTE else MAX_BODY_SIZE

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        max_size = self._max_size(scope["path"])
        if max_size is None:
            # a server of one user: only the disk's room limits the file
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
