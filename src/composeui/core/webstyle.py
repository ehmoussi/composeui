"""The look of the web app: its theme, and stylesheets of its own.

Pass a `WebStyle` to `composeui.core.application.run` as ``web_style``. The other backends
ignore it.
"""

from __future__ import annotations

from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Optional

import attrs

# also given here, where they were first: an app that imports them from here keeps working
from composeui.core.theme import Palette, Theme

if TYPE_CHECKING:
    from collections.abc import Iterable

__all__ = ["Palette", "Theme", "WebStyle"]


def _names(names: Iterable[str]) -> tuple[str, ...]:
    return tuple(names)


def _check_stylesheets(instance: WebStyle, _attribute: object, value: tuple[str, ...]) -> None:
    if value and instance.folder is None:
        msg = "stylesheets are files of the folder: pass folder too"
        raise ValueError(msg)
    for name in value:
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts or "\\" in name or path.suffix != ".css":
            msg = f"a stylesheet is a .css file of the folder, by its relative path: {name!r}"
            raise ValueError(msg)


@attrs.frozen(kw_only=True)
class WebStyle:
    """The look of the web app: its `theme`, then `stylesheets` of its own.

    The web server serves `folder` at ``/_composeui/style/files/``: the stylesheets, and the fonts
    and images they name by a relative ``url(...)``. Its hidden files, and any file
    outside it, are not served. The stylesheets load after ComposeUI's, in their order, so
    their rules win over its. They select the parts of the page by their ``data-cui``
    attribute, such as ``[data-cui="header"]``: ComposeUI's classes are not part of the API.
    The server checks them as it starts. A missing file, an ``@import``, or a ``url(...)`` that
    names an address or a file the folder doesn't serve stops it: the page's policy would block
    them.
    """

    theme: Theme = attrs.field(factory=Theme)
    folder: Optional[Path] = attrs.field(default=None, converter=attrs.converters.optional(Path))
    stylesheets: tuple[str, ...] = attrs.field(
        default=(), converter=_names, validator=_check_stylesheets
    )
