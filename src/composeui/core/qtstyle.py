"""The look of the Qt app: stylesheets of its own, and the fonts they name.

Pass a `QtStyle` to `composeui.core.application.run` as ``qt_style``. The other backends
ignore it. The colors, corners and font of every backend go to `composeui.core.theme.Theme`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import attrs

from composeui.core._stylesheets import check_names, names

__all__ = ["QtStyle"]


def _check_stylesheets(instance: QtStyle, _attribute: object, value: tuple[str, ...]) -> None:
    check_names(value, instance.folder, ".qss")


@attrs.frozen(kw_only=True)
class QtStyle:
    """The look of the Qt app: `stylesheets` of its own, from `folder`, with their fonts.

    The stylesheets are Qt style sheets (QSS). The app takes them after the stylesheet of its
    `Theme`, if it has one, in their order, so their rules win over it. They select the
    widgets by their Qt class, such as ``QPushButton``. A widget's own stylesheet still wins
    over theirs: an invalid field and a danger button keep the theme's error color. The app
    sets them again when the system's color scheme changes, so a color of ``palette(...)``
    follows it.

    A relative ``url(...)`` names a file of `folder`, from the stylesheet's own folder. The
    app loads each ``.ttf`` and ``.otf`` font file of `folder` before it starts, for a
    stylesheet's ``font-family`` or the theme's `~composeui.core.theme.Theme.font`. It checks
    the stylesheets as it starts. A missing file, an ``@import``, or a ``url(...)`` that names
    an address, an absolute path or a file out of the folder stops it.
    """

    folder: Optional[Path] = attrs.field(default=None, converter=attrs.converters.optional(Path))
    stylesheets: tuple[str, ...] = attrs.field(
        default=(), converter=names, validator=_check_stylesheets
    )
