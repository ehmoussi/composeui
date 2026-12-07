"""Tests of the app's `Theme` on Qt: Fusion, the palette of the color scheme, the font."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from typing import TYPE_CHECKING, cast

import pytest
from qtpy.QtCore import QEvent, Qt
from qtpy.QtGui import QColor, QPalette, QTextCharFormat
from qtpy.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton

from composeui.core.registry import RendererType
from composeui.core.theme import MIN_CONTRAST, Palette, Theme, contrast
from composeui.core.view import ButtonVariant, ButtonView, LabelView, LogType, TextRole
from composeui.qtcore.qtrenderer import QtWidgetRenderer
from composeui.qtcore.theme import apply_theme
from composeui.qtcore.widgets.qconsole import QConsoleBox
from examples.pipeform import PipeMainView
from tests.console import RunMainView
from tests.qtcore.support import _field_widget, _widget

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    from pytestqt.qtbot import QtBot

    from composeui.qtcore.theme import AppTheme

_THEME = Theme(
    light=Palette(base_200="#eef2ff", primary="#4338ca", error="#b91c1c"),
    dark=Palette(base_200="#111827", primary="#a5b4fc", error="#fca5a5"),
    font='"Inter", sans-serif',
)


@pytest.fixture
def themed(qtbot: QtBot) -> Iterator[Callable[[Theme], AppTheme]]:
    """Give a function that shows the app in a theme, until the test ends."""
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    style, palette, font = app.style().name(), QPalette(app.palette()), app.font()
    themes: list[AppTheme] = []

    def show(theme: Theme) -> AppTheme:
        themes.append(apply_theme(app, theme))
        return themes[-1]

    yield show
    for theme in themes:
        theme.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.setStyle(style)
    app.setPalette(palette)
    app.setFont(font)


def test_a_theme_draws_the_app_in_fusion_with_its_colors_and_font(
    themed: Callable[[Theme], AppTheme],
) -> None:
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    app.setStyle("Windows")  # as a native style, which leaves out some of the palette

    themed(_THEME)

    # the system's scheme is unknown offscreen: the light palette
    assert app.style().name() == "fusion"
    palette = app.palette()
    assert palette.color(QPalette.ColorRole.Window) == QColor("#eef2ff")
    assert palette.color(QPalette.ColorRole.Highlight) == QColor("#4338ca")
    # CSS's generic name names no font of the system
    assert app.font().families() == ["Inter"]


def test_a_theme_of_a_generic_font_leaves_the_app_s_font(
    themed: Callable[[Theme], AppTheme],
) -> None:
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    families = app.font().families()

    themed(Theme(font="sans-serif"))

    assert app.font().families() == families


def test_the_palette_follows_the_system_s_color_scheme(
    themed: Callable[[Theme], AppTheme],
) -> None:
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    themed(_THEME)
    hints = app.styleHints()

    # as the system reports a change: offscreen, Qt has no scheme to change
    hints.colorSchemeChanged.emit(Qt.ColorScheme.Dark)
    assert app.palette().color(QPalette.ColorRole.Window) == QColor("#111827")
    hints.colorSchemeChanged.emit(Qt.ColorScheme.Light)
    assert app.palette().color(QPalette.ColorRole.Window) == QColor("#eef2ff")


def test_a_console_s_marked_line_takes_the_theme_s_color_of_its_level_and_follows_it(
    qtbot: QtBot, themed: Callable[[Theme], AppTheme]
) -> None:
    themed(_THEME)
    view = RunMainView()
    view.render(RendererType.QT)
    qtbot.addWidget(_widget(view))
    box = _widget(view.output)
    assert isinstance(box, QConsoleBox)
    console = box.text
    view.run.clicked.emit()

    def marks() -> list[str]:
        # PySide's stubs type the field as `...`
        return [
            cast("QTextCharFormat", selection.format).background().color().name()
            for selection in console.extraSelections()
        ]

    view.output.show_line(5, LogType.ERROR)
    assert marks() == ["#b91c1c"]
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    app.styleHints().colorSchemeChanged.emit(Qt.ColorScheme.Dark)
    qtbot.waitUntil(lambda: marks() == ["#fca5a5"])  # Qt posts the palette's change


def test_an_invalid_field_a_danger_button_and_an_error_label_take_the_theme_s_error(
    qtbot: QtBot, themed: Callable[[Theme], AppTheme]
) -> None:
    themed(_THEME)
    view = PipeMainView()
    view.render(RendererType.QT)
    radius = _field_widget(view.pages.inputs.pipe_form.main_pipe.radius)
    assert isinstance(radius, QLineEdit)
    button_view = ButtonView(text="Delete", variant=ButtonVariant.DANGER)
    label_view = LabelView(text="Failed", role=TextRole.ERROR)
    widgets = []
    for each in (button_view, label_view):
        each.render(RendererType.QT)
        assert isinstance(each.renderer, QtWidgetRenderer)
        widgets.append(each.renderer.qt_object)
    button, label = widgets
    assert isinstance(button, QPushButton)
    assert isinstance(label, QLabel)
    qtbot.addWidget(button)
    qtbot.addWidget(label)

    radius.show()
    radius.setFocus()
    radius.selectAll()
    qtbot.keyClicks(radius, "300")
    qtbot.keyClick(radius, Qt.Key.Key_Return)

    assert "#b91c1c" in radius.styleSheet()
    assert "#b91c1c" in button.styleSheet()
    assert "#b91c1c" in label.styleSheet()

    app = QApplication.instance()
    assert isinstance(app, QApplication)
    app.styleHints().colorSchemeChanged.emit(Qt.ColorScheme.Dark)
    assert "#fca5a5" in radius.styleSheet()
    assert "#fca5a5" in button.styleSheet()
    label.ensurePolished()
    assert label.palette().color(QPalette.ColorRole.WindowText) == QColor("#fca5a5")

    label_view.role = TextRole.BODY
    app.styleHints().colorSchemeChanged.emit(Qt.ColorScheme.Light)
    assert label.styleSheet() == ""


@pytest.mark.parametrize("color", [None, "#ffffff"])
def test_error_text_has_contrast_on_its_background(
    qtbot: QtBot, themed: Callable[[Theme], AppTheme], color: str | None
) -> None:
    light = Palette(error=color, error_content=None if color is None else "#000000")
    themed(Theme(light=light))
    button_view = ButtonView(text="Delete", variant=ButtonVariant.DANGER)
    label_view = LabelView(text="Failed", role=TextRole.ERROR)
    for view in (button_view, label_view):
        view.render(RendererType.QT)
        assert isinstance(view.renderer, QtWidgetRenderer)
        widget = view.renderer.qt_object
        assert isinstance(widget, (QPushButton, QLabel))
        qtbot.addWidget(widget)
        widget.ensurePolished()
        palette = widget.palette()
        if isinstance(widget, QPushButton):
            text = palette.color(QPalette.ColorRole.ButtonText).name()
            background = palette.color(QPalette.ColorRole.Button).name()
            assert contrast(text, background) >= MIN_CONTRAST
            if color is not None:
                assert background == color
        else:
            text = palette.color(QPalette.ColorRole.WindowText).name()
            background = palette.color(QPalette.ColorRole.Window).name()
            assert contrast(text, background) >= MIN_CONTRAST


_THEMED_APP = textwrap.dedent(
    """
    from qtpy.QtCore import QTimer
    from qtpy.QtGui import QPalette
    from qtpy.QtWidgets import QApplication

    from composeui.core.theme import Palette, Theme
    from composeui.core.view import MainView
    from composeui.qtcore.qtapplication import QtApplication


    def report():
        app = QApplication.instance()
        window = app.palette().color(QPalette.ColorRole.Window).name()
        print(app.style().name(), window)
        app.quit()


    class ThemedApplication(QtApplication):
        def render(self, backend):
            super().render(backend)
            QTimer.singleShot(0, report)  # once the window shows


    theme = Theme(light=Palette(base_200="#eef2ff"))
    ThemedApplication(build_main_view=MainView, theme=theme).run()
    """
)


def test_an_app_given_a_theme_shows_its_window_in_it(tmp_path: Path) -> None:
    script = tmp_path / "app.py"
    script.write_text(_THEMED_APP)
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_STYLE_OVERRIDE": "Windows"}

    shown = subprocess.run(  # noqa: S603 (a command the test builds, no user input)
        [sys.executable, str(script)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    ).stdout

    # in Fusion, not in the style the environment asks for
    assert shown.split() == ["fusion", "#eef2ff"]
