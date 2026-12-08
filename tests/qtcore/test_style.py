"""Tests of the app's `QtStyle` on Qt: its stylesheets, the files they name, its fonts."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from qtpy.QtCore import Qt
from qtpy.QtGui import QColor, QFontDatabase, QImage, QPalette
from qtpy.QtWidgets import QApplication, QLabel, QPushButton

from composeui.core.qtstyle import QtStyle
from composeui.core.theme import Palette, Theme
from composeui.qtcore.style import AppStylesheet, load_fonts, read_stylesheets

if TYPE_CHECKING:
    from collections.abc import Callable

    from pytestqt.qtbot import QtBot

    from composeui.qtcore.theme import AppTheme

_GREEN = "#00ff00"


def _style(folder: Path, stylesheet: str, name: str = "app.qss") -> QtStyle:
    """Write `stylesheet` in `folder` with an image, and get its style."""
    (folder / "img").mkdir(parents=True, exist_ok=True)
    image = QImage(8, 8, QImage.Format.Format_RGB32)
    image.fill(QColor(_GREEN))
    image.save(str(folder / "img" / "dot.png"))
    (folder / name).parent.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(stylesheet, encoding="utf-8")
    return QtStyle(folder=folder, stylesheets=[name])


def _shown_button(qtbot: QtBot) -> QPushButton:
    button = QPushButton("Run")
    qtbot.addWidget(button)
    button.resize(80, 30)
    button.show()
    return button


@pytest.mark.parametrize("name", ["app.qss", "qss/app.qss"])
def test_an_app_s_stylesheet_comes_after_its_theme_s_and_shows_files_of_its_folder(
    qtbot: QtBot,
    themed: Callable[..., AppTheme],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
) -> None:
    # from the stylesheet's own folder, as a browser reads a CSS file's
    image = "img/dot.png" if name == "app.qss" else "../img/dot.png"
    style = _style(
        tmp_path / "style",
        "/* a comment's url(https://example.com/x.png) is no file to load */\n"
        f'QPushButton {{ border: none; border-radius: 0; background-image: url("{image}"); }}',
        name,
    )
    # run from another folder: Qt would read a relative path from it
    monkeypatch.chdir(tmp_path)

    themed(Theme(radius_field="0.5rem"), read_stylesheets(style))
    button = _shown_button(qtbot)

    # the app's square corners, over the theme's round ones, show the image to the corner
    assert button.grab().toImage().pixelColor(0, 0) == QColor(_GREEN)


@pytest.mark.parametrize("has_theme", [False, True])
def test_the_app_s_stylesheet_takes_the_palette_of_each_color_scheme(
    qtbot: QtBot, themed: Callable[..., AppTheme], *, has_theme: bool
) -> None:
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    stylesheet = "QLabel { background: palette(highlight); }"
    if has_theme:
        themed(Theme(light=Palette(primary="#1d4ed8"), dark=Palette(primary="#93c5fd")), stylesheet)
    else:
        AppStylesheet(app, stylesheet)
    label = QLabel("Done")
    qtbot.addWidget(label)
    label.resize(60, 20)
    label.show()

    def background() -> str:
        return label.grab().toImage().pixelColor(2, 2).name()  # off the text

    shown = background()
    if not has_theme:
        # as the system gives its palette of the scheme: offscreen, Qt has none to change
        palette = app.palette()
        palette.setColor(QPalette.ColorRole.Highlight, QColor("#93c5fd"))
        app.setPalette(palette)
        assert background() == shown  # Qt read the color once
    app.styleHints().colorSchemeChanged.emit(Qt.ColorScheme.Dark)

    assert shown != "#93c5fd"
    assert background() == "#93c5fd"


@pytest.mark.parametrize(
    ("stylesheet", "message"),
    [
        ('@import "other.qss";', "@import is refused"),
        ("QWidget { image: url(https://example.com/x.png); }", "is refused"),
        ("QWidget { image: url(/etc/x.png); }", "is refused"),
        ("QWidget { image: url(C:/x.png); }", "is refused"),
        ("QWidget { image: url(../x.png); }", "isn't a file of the folder"),
        ("QWidget { image: url(.hidden/x.png); }", "isn't a file of the folder"),
        ("QWidget { image: url(img/missing.png); }", "isn't a file of the folder"),
        ("QWidget { image: url(:/qt-project.org/x.png); }", "isn't a file of the folder"),
    ],
)
def test_a_stylesheet_that_qt_could_not_load_stops_the_app(
    tmp_path: Path, stylesheet: str, message: str
) -> None:
    style = _style(tmp_path / "style", stylesheet)
    (tmp_path / "x.png").write_bytes(b"")
    (tmp_path / "style" / ".hidden").mkdir()
    (tmp_path / "style" / ".hidden" / "x.png").write_bytes(b"")

    with pytest.raises(ValueError, match=re.escape(message)):
        read_stylesheets(style)


def _hidden_stylesheet(folder: Path) -> None:
    folder.mkdir()
    (folder / ".app.qss").write_text("QLabel { color: red; }")


@pytest.mark.parametrize(
    ("name", "make", "message"),
    [
        ("app.qss", lambda _folder: None, "isn't a folder"),
        ("app.qss", lambda folder: folder.write_text(""), "isn't a folder"),
        ("app.qss", lambda folder: folder.mkdir(), "isn't a file of"),
        (".app.qss", _hidden_stylesheet, "isn't a file of"),
    ],
)
def test_a_missing_stylesheet_or_folder_stops_the_app(
    tmp_path: Path, name: str, make: Callable[[Path], object], message: str
) -> None:
    folder = tmp_path / "style"
    make(folder)
    with pytest.raises(ValueError, match=re.escape(message)):
        read_stylesheets(QtStyle(folder=folder, stylesheets=[name]))


def _cmr10() -> Path:
    """Get a font file that no system has, which matplotlib holds."""
    matplotlib = pytest.importorskip("matplotlib")
    return Path(matplotlib.get_data_path()) / "fonts" / "ttf" / "cmr10.ttf"


def test_the_app_takes_the_fonts_of_its_folder_but_its_hidden_ones(
    qtbot: QtBot, tmp_path: Path
) -> None:
    folder = tmp_path / "style"
    (folder / "fonts").mkdir(parents=True)
    shutil.copy(_cmr10(), folder / "fonts" / "cmr10.ttf")
    # loaded, they would fail: a hidden file, or a hidden folder's, is none of the style's
    (folder / ".broken.ttf").write_bytes(b"no font")
    (folder / ".cache").mkdir()
    (folder / ".cache" / "broken.otf").write_bytes(b"no font")

    load_fonts(QtStyle(folder=folder))
    label = QLabel("Done")
    qtbot.addWidget(label)
    label.setStyleSheet('QLabel { font-family: "cmr10"; }')
    label.ensurePolished()

    assert "cmr10" in QFontDatabase.families()
    assert label.fontInfo().family() == "cmr10"


@pytest.mark.usefixtures("qtbot")  # Qt's fonts need its app
def test_a_font_file_that_qt_can_not_load_stops_the_app(tmp_path: Path) -> None:
    (tmp_path / "broken.ttf").write_bytes(b"no font")

    with pytest.raises(ValueError, match="isn't a font that Qt can load"):
        load_fonts(QtStyle(folder=tmp_path))


@pytest.mark.usefixtures("qtbot")  # Qt's fonts need its app
def test_a_style_without_a_folder_reads_no_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # read, the folder where the app runs would stop it
    (tmp_path / "broken.ttf").write_bytes(b"no font")
    monkeypatch.chdir(tmp_path)

    load_fonts(QtStyle())

    assert read_stylesheets(QtStyle()) == ""


#: a Qt app that reports its stylesheet and its label's font family, then quits
_STYLED_APP = textwrap.dedent(
    """
    import os
    from qtpy.QtCore import QTimer
    from qtpy.QtWidgets import QApplication, QLabel

    from composeui.core.qtstyle import QtStyle
    from composeui.core.theme import Theme
    from composeui.core.view import MainView
    from composeui.qtcore.qtapplication import QtApplication


    def report():
        app = QApplication.instance()
        label = QLabel("Done")
        label.ensurePolished()
        print(label.fontInfo().family(), "QLabel { font-family" in app.styleSheet())
        app.quit()


    class StyledApplication(QtApplication):
        def render(self, backend):
            super().render(backend)
            QTimer.singleShot(0, report)  # once the window shows


    theme = Theme(font="cmr10") if os.environ["THEME"] else None
    style = QtStyle(folder="style", stylesheets=["app.qss"])
    StyledApplication(build_main_view=MainView, theme=theme, style=style).run()
    """
)


@pytest.mark.parametrize("has_theme", [False, True])
def test_an_app_given_a_style_shows_its_window_in_its_stylesheets_and_fonts(
    tmp_path: Path, *, has_theme: bool
) -> None:
    (tmp_path / "style").mkdir()
    shutil.copy(_cmr10(), tmp_path / "style" / "cmr10.ttf")
    (tmp_path / "style" / "app.qss").write_text('QLabel { font-family: "cmr10"; }')
    script = tmp_path / "app.py"
    script.write_text(_STYLED_APP)
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "THEME": "1" if has_theme else ""}

    shown = subprocess.run(  # noqa: S603 (a command the test builds, no user input)
        [sys.executable, str(script)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    ).stdout

    assert shown.split() == ["cmr10", "True"]
