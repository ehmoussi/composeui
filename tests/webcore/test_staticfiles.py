"""Tests of the static files: compressed once, kept by the browser at their current address."""

from __future__ import annotations

import gzip
import mimetypes
import re
import sys
from pathlib import Path

import pytest

pytest.importorskip("starlette")
# Starlette's test client: httpx2, which needs Python 3.11, or httpx before it
pytest.importorskip("httpx2" if sys.version_info >= (3, 11) else "httpx")

from typing import TYPE_CHECKING

import composeui.webcore

if TYPE_CHECKING:
    from starlette.testclient import TestClient

_STYLESHEET = (Path(composeui.webcore.__file__).parent / "static" / "app.css").read_bytes()


def _stylesheet_address(client: TestClient) -> str:
    """Get the stylesheet's address that the page names, with its content's digest."""
    match = re.search(r'"(/_composeui/static/app\.css\?v=[0-9a-f]+)"', client.get("/").text)
    assert match is not None
    return match.group(1)


def test_a_static_file_is_compressed_once_for_all_its_requests(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Compressing a script again at each download held every session: 150 ms for vtk.js."""
    compressed: list[int] = []
    compress = gzip.compress

    def counted(data: bytes, compresslevel: int = 9, *, mtime: float = 0) -> bytes:
        compressed.append(len(data))
        return compress(data, compresslevel, mtime=mtime)

    monkeypatch.setattr(gzip, "compress", counted)
    address = _stylesheet_address(client)

    # the page's address, then the file's own: two requests of one file
    responses = [
        client.get(url, headers={"Accept-Encoding": "gzip"})
        for url in (address, address.split("?")[0])
    ]

    assert compressed == [len(_STYLESHEET)]
    for response in responses:
        assert response.headers["Content-Encoding"] == "gzip"
        assert response.num_bytes_downloaded < len(_STYLESHEET) / 4
        assert response.content == _STYLESHEET  # compressed once, not twice


def test_a_browser_without_gzip_gets_the_file_as_it_is(client: TestClient) -> None:
    response = client.get(_stylesheet_address(client), headers={"Accept-Encoding": "identity"})

    assert "Content-Encoding" not in response.headers
    assert response.content == _STYLESHEET
    # a cache between the two keeps each encoding apart
    assert response.headers["Vary"] == "Accept-Encoding"


def test_only_the_address_of_the_current_content_is_kept_without_asking_again(
    client: TestClient,
) -> None:
    """An older page's address, kept for a year, would hold the new content under it."""
    address = _stylesheet_address(client)

    current = client.get(address)

    assert current.headers["Cache-Control"] == "public, max-age=31536000, immutable"
    path = address.split("?")[0]
    for other in (path, f"{path}?v=0123456789abcdef"):  # no version, an older version
        response = client.get(other)
        assert response.headers["Cache-Control"] == "no-cache"
        # asked again, the browser keeps the copy it has
        again = client.get(other, headers={"If-None-Match": response.headers["ETag"]})
        assert again.status_code == 304
        assert again.content == b""


def test_the_stylesheet_s_font_is_kept_without_asking_again(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The stylesheet names the font by its content, as the page names the stylesheet."""
    match = re.search(rb"url\((hanken-grotesk\.woff2\?v=[0-9a-f]+)\)", _STYLESHEET)
    assert match is not None
    # a system without a table of media types, as Windows: Python's own doesn't know a font
    monkeypatch.setattr(mimetypes, "guess_type", lambda *_args, **_kwargs: (None, None))

    response = client.get(f"/_composeui/static/{match.group(1).decode()}")

    assert response.status_code == 200
    assert response.headers["Content-Type"] == "font/woff2"
    assert response.headers["Cache-Control"] == "public, max-age=31536000, immutable"


def test_a_range_of_a_static_file_comes_as_it_is_on_disk(client: TestClient) -> None:
    """A range of compressed bytes would be a range of another file than the one asked."""
    response = client.get(
        _stylesheet_address(client), headers={"Accept-Encoding": "gzip", "Range": "bytes=0-9"}
    )

    assert response.status_code == 206
    assert "Content-Encoding" not in response.headers
    assert response.content == _STYLESHEET[:10]
