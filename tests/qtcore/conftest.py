"""Fixtures shared by the Qt tests."""

from __future__ import annotations

import gc
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from pytestqt.qtbot import QtBot

    from composeui.core.theme import Theme
    from composeui.qtcore.theme import AppTheme


@pytest.fixture(autouse=True)
def _collect_between_tests() -> Iterator[None]:
    """Destroy the windows tests leave to the garbage collector only between tests, hidden.

    Collected while pyqtgraph paints (its items paint in Python, where a collection can
    run), a window's widgets die under a painter, which crashes.
    """
    gc.collect()
    gc.disable()
    yield
    # pytest loads this file without the pyside6 extra too, whose absence skips the tests
    from qtpy.QtWidgets import QApplication  # noqa: PLC0415 (its backend only)

    # a window or a dialog a test leaves shown, which the collection may not destroy yet,
    # takes the pointer's moves of the next tests, and a modal one blocks their windows
    for widget in QApplication.topLevelWidgets():
        if widget.isVisible():
            widget.hide()
    gc.enable()
    gc.collect()


@pytest.fixture
def themed(qtbot: QtBot) -> Iterator[Callable[..., AppTheme]]:
    """Give a function that shows the app in a theme and a stylesheet, until the test ends.

    The app's look and its stylesheets' owners go with the test, also an `AppStylesheet`
    that the test makes itself.
    """
    # pytest loads this file without the pyside6 extra too, whose absence skips the tests
    from qtpy.QtCore import QEvent  # noqa: PLC0415 (its backend only)
    from qtpy.QtGui import QPalette  # noqa: PLC0415 (its backend only)
    from qtpy.QtWidgets import QApplication  # noqa: PLC0415 (its backend only)

    from composeui.qtcore.style import AppStylesheet  # noqa: PLC0415 (its backend only)
    from composeui.qtcore.theme import AppTheme, apply_theme  # noqa: PLC0415 (its backend only)

    app = QApplication.instance()
    assert isinstance(app, QApplication)
    style, palette, font = app.style().name(), QPalette(app.palette()), app.font()
    stylesheet = app.styleSheet()

    def show(theme: Theme, stylesheet: str = "") -> AppTheme:
        return apply_theme(app, theme, stylesheet)

    yield show
    for child in app.children():
        if isinstance(child, (AppTheme, AppStylesheet)):
            child.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.setStyle(style)
    app.setPalette(palette)
    app.setFont(font)
    app.setStyleSheet(stylesheet)
