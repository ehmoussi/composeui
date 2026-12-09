"""The app's `QtStyle` on Qt: its stylesheets as one, and the fonts of its folder."""

from __future__ import annotations

import functools
import os
import posixpath
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING
from urllib.parse import unquote

from qtpy.QtCore import QObject, Qt, Slot
from qtpy.QtGui import QFontDatabase

from composeui.core._stylesheets import COMMENT, IMPORT, SCHEME, URL

if TYPE_CHECKING:
    import re
    from collections.abc import Callable, Iterator

    from qtpy.QtWidgets import QApplication

    from composeui.core.qtstyle import QtStyle

#: the font files that the app loads from the style's folder
_FONT_SUFFIXES = frozenset({".ttf", ".otf"})


def read_stylesheets(style: QtStyle) -> str:
    """Get the style's stylesheets as one, each ``url(...)`` an absolute path.

    Raise `ValueError` for what Qt couldn't load: it would leave it out without a word, and
    the app would look half styled.
    """
    if style.folder is None:
        return ""  # a stylesheet is a file of the folder: none without it
    folder = _folder(style.folder)
    sheets = []
    for name in style.stylesheets:
        path = _file(folder, name)
        if path is None:
            msg = f"the stylesheet {name} isn't a file of {style.folder}"
            raise ValueError(msg)
        text = COMMENT.sub("", path.read_text(encoding="utf-8"))
        if IMPORT.search(text):
            msg = f"{name}: @import is refused, list the stylesheet in QtStyle instead"
            raise ValueError(msg)
        sheets.append(URL.sub(functools.partial(_absolute, folder, name), text))
    return "\n".join(sheets)


def _folder(path: Path) -> Path:
    folder = path.resolve()
    if not folder.is_dir():
        msg = f"the style's folder {path} isn't a folder"
        raise ValueError(msg)
    return folder


def _absolute(folder: Path, stylesheet: str, match: re.Match[str]) -> str:
    """Get the ``url(...)`` of `match` as the absolute path of its file in `folder`.

    Qt reads a relative path from the process's current folder, not from the stylesheet's.
    """
    url = unquote(match["url"])
    if SCHEME.match(url) or url.startswith("/"):
        msg = f"{stylesheet}: url({url}) is refused: name a file of the folder, by its path"
        raise ValueError(msg)
    path = _file(folder, posixpath.normpath(posixpath.join(posixpath.dirname(stylesheet), url)))
    if path is None:
        msg = f"{stylesheet}: url({url}) isn't a file of the folder"
        raise ValueError(msg)
    return f'url("{path.as_posix()}")'


def _file(folder: Path, name: str) -> Path | None:
    """Get the file of `folder` named `name`; None for a hidden file or one out of it."""
    parts = PurePosixPath(name).parts
    if any(part.startswith(".") for part in parts) or "\\" in name or "\0" in name:
        return None  # a hidden file, a way out of the folder, or no file's name
    path = (folder / name).resolve()
    if not path.is_relative_to(folder) or not path.is_file():
        return None
    return path


def load_fonts(style: QtStyle) -> None:
    """Give the app each font file of the style's folder; raise `ValueError` for a bad one."""
    if style.folder is None:
        return
    for path in _font_files(_folder(style.folder)):
        if QFontDatabase.addApplicationFont(str(path)) == -1:
            msg = f"the font {path} isn't a font that Qt can load"
            raise ValueError(msg)


def _font_files(folder: Path) -> Iterator[Path]:
    """Get the font files of `folder`, but its hidden ones, in the order of their names."""
    for root, folders, files in os.walk(folder):
        # never into a hidden folder: the app's own folder can hold a .venv of 1 s to walk
        folders[:] = sorted(name for name in folders if not name.startswith("."))
        for name in sorted(files):
            if not name.startswith(".") and Path(name).suffix.lower() in _FONT_SUFFIXES:
                yield Path(root, name)


class AppStylesheet(QObject):
    """The app's stylesheet without a theme, a child of the app.

    Qt reads a ``palette(...)`` color once: the stylesheet is set again as the system's color
    scheme, and so its palette, changes.
    """

    def __init__(self, app: QApplication, stylesheet: str) -> None:
        super().__init__(app)
        self._app = app
        self._stylesheet = stylesheet
        self.rules = OwnRules()
        hints = app.styleHints()
        hints.colorSchemeChanged.connect(self.show_scheme)
        self.show_scheme(hints.colorScheme())

    @Slot(Qt.ColorScheme)
    def show_scheme(self, _scheme: Qt.ColorScheme) -> None:
        """Set the stylesheet again, for the palette of the scheme."""
        self.set_stylesheet()

    @property
    def has_stylesheet(self) -> bool:
        """Tell whether the app has a stylesheet of its own."""
        return self._stylesheet != ""

    def set_stylesheet(self) -> None:
        """Set ComposeUI's rules, then the app's stylesheet, which wins over them."""
        self._app.setStyleSheet(self.rules.made() + self._stylesheet)


class OwnRules:
    """ComposeUI's rules of the app's stylesheet, made again with each color scheme.

    Only once a view needs them, e.g. a frame of a tone: an app with a stylesheet draws each
    widget slower. They come before the app's stylesheet, whose rules win over them.
    """

    def __init__(self) -> None:
        self._makers: list[Callable[[], str]] = []

    def add(self, make: Callable[[], str]) -> bool:
        """Add the rules that `make` makes, unless they are in; get whether they were added."""
        if make in self._makers:
            return False
        self._makers.append(make)
        return True

    def made(self) -> str:
        """Get the rules, in the current palette and theme."""
        return "".join(make() for make in self._makers)
