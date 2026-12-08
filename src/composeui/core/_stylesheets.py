"""What the backends' styles share: the names of their stylesheets, and what a stylesheet loads."""

from __future__ import annotations

import re
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
IMPORT = re.compile(r"@import\b", re.IGNORECASE)
URL = re.compile(r"""url\(\s*(?P<quote>['"]?)(?P<url>.*?)(?P=quote)\s*\)""", re.IGNORECASE)
#: an address's scheme, e.g. ``https:``, or a drive's letter on Windows
SCHEME = re.compile(r"[a-zA-Z][a-zA-Z0-9+.-]*:")


def names(values: Iterable[str]) -> tuple[str, ...]:
    """Get the stylesheets' names as a tuple, whatever iterable lists them."""
    return tuple(values)


def check_names(values: tuple[str, ...], folder: Path | None, suffix: str) -> None:
    """Raise `ValueError` for a stylesheet that isn't a `suffix` file of `folder` by its path."""
    if values and folder is None:
        msg = "stylesheets are files of the folder: pass folder too"
        raise ValueError(msg)
    for name in values:
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts or "\\" in name or path.suffix != suffix:
            msg = f"a stylesheet is a {suffix} file of the folder, by its relative path: {name!r}"
            raise ValueError(msg)
