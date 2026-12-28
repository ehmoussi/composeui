"""The route of the files that a script of the app or of a package uses.

They are those of a `WebWidget`, a `WebCell` or the `WebFiles` of a web renderer.

The browser asks for each one again at each page, as it can change while the server runs, and gets
it only when it changed. The address holds no version: a script names its other files by their
path beside it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from starlette.concurrency import run_in_threadpool
from starlette.responses import FileResponse, PlainTextResponse, Response
from starlette.staticfiles import NotModifiedResponse

from composeui.core._files import folder_file
from composeui.core.registry import web_widget
from composeui.core.webwidget import WIDGET_SUFFIXES
from composeui.webcore.pagefiles import page_folder

if TYPE_CHECKING:
    from starlette.requests import Request

_SCRIPTS: Final = frozenset({".js", ".mjs"})
#: the types that a system's own table can lack or have wrong, as Windows's registry: a browser
#: runs no module of another type
_MEDIA_TYPES: Final = {
    ".js": "text/javascript",
    ".mjs": "text/javascript",
    ".css": "text/css",
    ".json": "application/json",
    ".map": "application/json",
    ".woff2": "font/woff2",
}


async def web_widget_file(request: Request) -> Response:
    """Serve a file of the folder of a view's script; any other name is not found."""
    return await run_in_threadpool(_answer, request)


def _answer(request: Request) -> Response:
    key = request.path_params["key"]
    widget = web_widget(key)
    folder = page_folder(key) if widget is None else widget.folder
    path = (
        None
        if folder is None
        else folder_file(folder, request.path_params["name"], WIDGET_SUFFIXES)
    )
    if path is None:
        return PlainTextResponse("Not Found", status_code=404)
    suffix = path.suffix.lower()
    headers = {"Cache-Control": "no-cache"}
    if suffix not in _SCRIPTS:
        # an SVG opened on its own runs no script. Not a script's: a worker takes this policy
        headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'"
    response = FileResponse(
        path, headers=headers, media_type=_MEDIA_TYPES.get(suffix), stat_result=path.stat()
    )
    if request.headers.get("if-none-match") == response.headers["etag"]:
        return NotModifiedResponse(response.headers)
    return response
