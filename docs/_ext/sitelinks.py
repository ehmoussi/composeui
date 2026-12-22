"""Check the links to the site by its full address, which Sphinx doesn't check.

The README, the changelog, `llms.txt`, the users' skill and the guides link to the site's
pages by their address. Each must reach a page of the built site and its anchor. The built
pages' ids differ from GitHub's for a heading with an apostrophe: `row's` gives `row-s`. A
broken link is a warning, which `make docs` makes an error. So is a link to the old address of
a page that moved (`movedpages.py`): it names the new address instead.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from movedpages import MOVED_PAGES
from sphinx.util import logging

if TYPE_CHECKING:
    from sphinx.application import Sphinx

LOGGER = logging.getLogger(__name__)

#: the files outside `docs/` that link to the site, from the repository's root
OUTSIDE_FILES = ("README.md", "CHANGELOG.md", "docs/_site/llms.txt")
#: a link to the site, of the latest docs or of the stable ones, checked against the latest's
SITE_LINK = re.compile(r"https://ehmoussi\.github\.io/composeui/(?:stable/)?([^\s)`\"'<>]*)")


def linking_files(root: Path) -> list[Path]:
    """Get the files under the repository's `root` that link to the site by its address."""
    docs = root / "docs"
    guides = sorted(
        path for path in docs.rglob("*.md") if path.relative_to(docs).parts[0] != "_build"
    )
    return [root / name for name in OUTSIDE_FILES] + guides


def broken_links(root: Path, site: Path) -> list[str]:
    """List each link of the `linking_files` under `root` that the built `site` lacks."""
    pages: dict[Path, str] = {}
    broken = []
    for file in linking_files(root):
        lines = file.read_text(encoding="utf-8").splitlines()
        for number, line in enumerate(lines, start=1):
            for match in SITE_LINK.finditer(line):
                # a link that ends a sentence
                address = match[1].rstrip(".,;:")
                path, _, anchor = address.partition("#")
                page = site / (path.partition("?")[0] or "index.html")
                if page.is_dir():
                    page /= "index.html"
                # the page at the old address leads to the new one, which the link names instead;
                # the stable site keeps the old page until the next release
                old = path.partition("?")[0].removesuffix(".html")
                moved = None if match[0].endswith(f"/stable/{match[1]}") else MOVED_PAGES.get(old)
                problem = f"moved to {moved}.html" if moved else _problem(page, anchor, pages)
                if problem is not None:
                    name = file.relative_to(root).as_posix()
                    broken.append(f"{name}:{number}: {address}: {problem}")
    return broken


def _problem(page: Path, anchor: str, pages: dict[Path, str]) -> Optional[str]:
    """Say why the site lacks `page` or its `anchor`, or None when it has them."""
    if not page.is_file():
        return "no such page"
    if not anchor:
        return None
    if page not in pages:
        pages[page] = page.read_text(encoding="utf-8")
    if f'id="{anchor}"' not in pages[page]:
        return "no such anchor"
    return None


def _check(app: Sphinx, exception: Optional[Exception]) -> None:
    if exception is not None or app.builder.format != "html":
        return
    for link in broken_links(Path(app.srcdir).parent, Path(app.outdir)):
        LOGGER.warning("a link to the site has no target: %s", link)


def setup(app: Sphinx) -> dict[str, Any]:
    app.connect("build-finished", _check)
    return {"parallel_read_safe": True, "parallel_write_safe": True}
