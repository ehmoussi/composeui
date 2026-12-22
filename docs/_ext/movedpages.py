"""Send the readers of a page's old address to its new one, at the same section.

GitHub Pages can't redirect. The build writes a small page at the old address instead, which a
browser leaves at once. Search engines follow it too.
"""

from __future__ import annotations

import json
import posixpath
from html import escape
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

if TYPE_CHECKING:
    from sphinx.application import Sphinx

#: the new page of each published address, both without `.html`
MOVED_PAGES = {
    "user-guide/charts": "widgets/charts",
    "user-guide/maps": "widgets/maps",
    "user-guide/meshes": "widgets/meshes",
    "user-guide/organizing-the-window": "widgets/organizing-the-window",
    "user-guide/tables": "widgets/tables",
    "user-guide/widgets": "widgets/basic-widgets",
}

# the script keeps the section of the address, which a refresh drops: it is for a browser
# without JavaScript
_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>This page has moved</title>
<link rel="canonical" href="{canonical}">
<script>location.replace({script_target} + location.search + location.hash);</script>
<noscript><meta http-equiv="refresh" content="0; url={target}"></noscript>
</head>
<body><p>This page has moved to <a href="{target}">{target}</a>.</p></body>
</html>
"""


def write_moved_pages(site: Path, base_url: str) -> None:
    """Write a page at each old address of the built `site`, published at `base_url`."""
    for old, new in MOVED_PAGES.items():
        target = posixpath.relpath(f"{new}.html", posixpath.dirname(old))
        page = site / f"{old}.html"
        page.parent.mkdir(parents=True, exist_ok=True)
        text = _PAGE.format(
            target=escape(target),
            script_target=json.dumps(target).replace("</", "<\\/"),
            canonical=escape(f"{base_url}{new}.html"),
        )
        page.write_text(text, encoding="utf-8")


def _write(app: Sphinx, exception: Optional[Exception]) -> None:
    if exception is None and app.builder.format == "html":
        write_moved_pages(Path(app.outdir), app.config.html_baseurl)


def setup(app: Sphinx) -> dict[str, Any]:
    app.connect("build-finished", _write)
    return {"parallel_read_safe": True, "parallel_write_safe": True}
