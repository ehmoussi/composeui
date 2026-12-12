"""The page's scripts and stylesheet, compressed once and kept by the browser.

`GZipMiddleware` would compress a file again at each download, on the event loop that every
session shares: 150 ms for vtk.js, while every other request waits. So each file is
compressed once, in a thread, at its first request, and its bytes stay in memory.

The page names each file by its content (`?v=` in `page.py`). An address that names the
content served is kept by the browser for a year, without asking again. Any other address
(an older page's, or none) is asked again each time, so a browser never keeps new content
under an older name.
"""

from __future__ import annotations

import gzip
import hashlib
import mimetypes
from pathlib import Path
from typing import TYPE_CHECKING

import attrs
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers, QueryParams
from starlette.responses import Response
from starlette.staticfiles import NotModifiedResponse, StaticFiles
from typing_extensions import override

if TYPE_CHECKING:
    from starlette.types import Scope

#: the media types that Python's own table lacks, for a system without one of its own (Windows)
_MEDIA_TYPES = {".woff2": "font/woff2"}
#: a year: the browser keeps the file without asking again
IMMUTABLE = "public, max-age=31536000, immutable"


def static_digest(content: bytes) -> str:
    """Get the short digest of a static file's content, which its address names."""
    return hashlib.sha256(content).hexdigest()[:16]


@attrs.frozen
class _File:
    """A static file's bytes, as on disk and compressed."""

    content: bytes
    compressed: bytes
    digest: str
    media_type: str


class CompressedStaticFiles(StaticFiles):
    """Serve a folder's files, each compressed once, with a long cache for its current address.

    Only the files directly in the folder are kept in memory: a request of another name, or
    of a range of bytes, goes to `StaticFiles` as it is.
    """

    def __init__(self, directory: Path) -> None:
        super().__init__(directory=directory)
        self._directory = directory
        self._names = frozenset(path.name for path in directory.iterdir() if path.is_file())
        self._files: dict[str, _File] = {}

    @override
    async def get_response(self, path: str, scope: Scope) -> Response:
        headers = Headers(scope=scope)
        if path not in self._names or scope["method"] not in {"GET", "HEAD"} or "range" in headers:
            return await super().get_response(path, scope)
        file = self._files.get(path)
        if file is None:
            file = await run_in_threadpool(self._load, path)
        return self._answer(file, scope, headers)

    def _load(self, name: str) -> _File:
        """Read and compress a file, and keep it.

        Requests that come while a first one compresses compress too, each in its own thread:
        no lock to wait on, for at most 0.2 s of a thread's work each (vtk.js), only while the
        server starts. The first file kept is the one that every later request gets.
        """
        content = (self._directory / name).read_bytes()
        file = _File(
            content=content,
            # level 9: once per file, off the event loop, for the fewest bytes
            compressed=gzip.compress(content, compresslevel=9, mtime=0),
            digest=static_digest(content),
            media_type=_MEDIA_TYPES.get(Path(name).suffix)
            or mimetypes.guess_type(name)[0]
            or "text/plain",
        )
        return self._files.setdefault(name, file)

    def _answer(self, file: _File, scope: Scope, headers: Headers) -> Response:
        """Answer the file, compressed when the browser takes gzip, or 304 if it has it."""
        version = QueryParams(scope["query_string"]).get("v")
        response_headers = {
            "Cache-Control": IMMUTABLE if version == file.digest else "no-cache",
            # weak: the plain and the compressed bytes are the same file
            "ETag": f'W/"{file.digest}"',
            "Vary": "Accept-Encoding",
        }
        tags = headers.get("if-none-match", "").split(",")
        if f'"{file.digest}"' in {tag.strip().removeprefix("W/") for tag in tags}:
            return NotModifiedResponse(Headers(response_headers))
        body = file.content
        if "gzip" in headers.get("accept-encoding", ""):
            body = file.compressed
            response_headers["Content-Encoding"] = "gzip"
        response_headers["Content-Length"] = str(len(body))
        return Response(body, headers=response_headers, media_type=file.media_type)
