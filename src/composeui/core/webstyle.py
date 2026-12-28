"""The look of the web app: its theme, and stylesheets of its own.

Pass a `WebStyle` to `composeui.core.application.run` as ``web_style``. The other backends
ignore it.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import attrs

from composeui.core._stylesheets import check_names, names

# also given here, where they were first: an app that imports them from here keeps working
from composeui.core.theme import Palette, Theme

__all__ = ["Palette", "Theme", "WebStyle"]


def _check_stylesheets(instance: WebStyle, _attribute: object, value: tuple[str, ...]) -> None:
    check_names(value, instance.folder, ".css")


@attrs.frozen(kw_only=True)
class WebStyle:
    """The look of the web app: its `theme`, then `stylesheets` of its own.

    The web server serves `folder` at ``/_composeui/style/files/``: the stylesheets, and the fonts
    and images they name by a relative ``url(...)``. Its hidden files, and any file
    outside it, are not served. The stylesheets load after ComposeUI's, in their order, so
    their rules win over its. They select the parts of the page by their ``data-cui``
    attribute, such as ``[data-cui="header"]``: ComposeUI's classes are not part of the API.
    The server checks them as it starts. A missing file, an ``@import``, or a ``url(...)`` that
    names an address or a file the folder doesn't serve stops it: by default,
    the page's policy would block them.
    """

    theme: Theme = attrs.field(factory=Theme)
    folder: Optional[Path] = attrs.field(default=None, converter=attrs.converters.optional(Path))
    stylesheets: tuple[str, ...] = attrs.field(
        default=(), converter=names, validator=_check_stylesheets
    )
