"""A widget that a script of the app, or of a package, draws on the web page.

Give a `WebWidget` to `define_view` to show a view on the web with your own JavaScript. The
script gets the view's fields, and changes the fields that the view lets it change
(`JS_TWO_WAY`). See "Writing a JavaScript widget" in the user guide.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

import attrs

from composeui.core._files import folder_file

if TYPE_CHECKING:
    from collections.abc import Iterable

__all__ = ["JS_TWO_WAY", "WebWidget"]

#: Field metadata key for a field that the script of a `WebWidget` can change: True. The view
#: needs a signal named after the field, such as ``value_changed`` for ``value``, which emits
#: the new value
JS_TWO_WAY: Final = "js_two_way"

#: the files that the page may load of a widget's folder: scripts and what they use. Not a page
#: (.html), which would run outside the app's own
WIDGET_SUFFIXES: Final = frozenset(
    {".js", ".mjs", ".css", ".json", ".map", ".woff2", ".woff", ".ttf", ".otf"}
    | {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"}
)


def _names(names: Iterable[str]) -> tuple[str, ...]:
    return tuple(names)


def _resolved(folder: str | Path) -> Path:
    return Path(folder).resolve()


@attrs.frozen(kw_only=True)
class WebWidget:
    """The script that draws a view on the web, and the files that the script uses.

    Raise `ValueError` when the folder doesn't hold the script or a stylesheet.
    """

    #: the folder whose scripts, styles, fonts and images the page can load. Anyone who
    #: reaches the server can read them: keep nothing else in it
    folder: Path = attrs.field(converter=_resolved)
    #: the script, by its path in `folder`: a JavaScript module that exports ``mount``
    script: str
    #: the stylesheets that the page loads before it draws the widget, by their path in `folder`
    stylesheets: tuple[str, ...] = attrs.field(default=(), converter=_names)

    def __attrs_post_init__(self) -> None:
        for name, suffixes in (
            (self.script, frozenset({".js", ".mjs"})),
            *((stylesheet, frozenset({".css"})) for stylesheet in self.stylesheets),
        ):
            if folder_file(self.folder, name, suffixes) is None:
                kinds = " or ".join(sorted(suffixes))
                msg = f"{name!r} isn't a {kinds} file of the widget's folder {self.folder}"
                raise ValueError(msg)


def check_web_widget(cls: type[Any], two_way: list[str], signals: set[str]) -> None:
    """Raise `TypeError` unless the script of the view `cls` can use its fields.

    `two_way` names the fields that the script changes, and `signals` those that hold a signal.
    """
    for name in two_way:
        if name.startswith("_"):
            msg = f"{cls.__name__}.{name} is private: the page never gets it, nor changes it"
            raise TypeError(msg)
        if f"{name}_changed" not in signals:
            msg = (
                f"{cls.__name__}.{name} is JS_TWO_WAY: add the signal {name}_changed, which tells"
                " the app the values that the page sets"
            )
            raise TypeError(msg)
