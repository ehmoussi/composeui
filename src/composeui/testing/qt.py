"""The tools of Qt, with pytest-qt."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, ClassVar, TypeVar

from qtpy.QtCore import QCoreApplication, QEvent, Qt
from qtpy.QtWidgets import QApplication, QWidget
from typing_extensions import override

from composeui.core.application import _add_reference_to_signals
from composeui.core.registry import RendererType
from composeui.qtcore.qtrenderer import QtWidgetRenderer
from composeui.testing.base import Tools

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    import pytest
    from pytestqt.qtbot import QtBot
    from qtpy.QtCore import QPoint

    from composeui.core.view import MainView, View


__all__ = ["QtTools"]

TWidget = TypeVar("TWidget", bound=QWidget)


class QtTools(Tools):
    """Shows a view in a Qt window and works its widget with pytest-qt."""

    backend: ClassVar[RendererType] = RendererType.QT

    def __init__(self, request: pytest.FixtureRequest) -> None:
        super().__init__(request)
        self._qtbot: QtBot = request.getfixturevalue("qtbot")
        self._window: QWidget | None = None

    @property
    def qtbot(self) -> QtBot:
        """The bot of pytest-qt, for a gesture that these tools don't have."""
        return self._qtbot

    async def press(self, widget: QWidget, *keys: Qt.Key) -> None:
        """Press `keys` in `widget`, which takes the focus first, unless it is disabled."""
        if widget.isEnabled():
            self._focus(widget)
            while (proxy := widget.focusProxy()) is not None:
                widget = proxy  # it takes the keys in place of the widget that holds it
        for key in keys:
            self._qtbot.keyClick(widget, key)

    async def click(self, widget: QWidget, place: QPoint | None = None) -> None:
        """Click `widget`, at `place` if given, else in its middle: a part there gets the click."""
        where = widget.rect().center() if place is None else place
        part = widget.childAt(where)
        if part is not None:
            widget, where = part, part.mapFrom(widget, where)
        self._qtbot.mouseClick(widget, Qt.MouseButton.LeftButton, pos=where)

    def _focus(self, widget: TWidget) -> TWidget:
        self._activate(widget.window())
        widget.setFocus()
        self._qtbot.waitUntil(widget.hasFocus)
        return widget

    def _activate(self, window: QWidget) -> None:
        """Make `window` the active one, which gets the keys."""
        # offscreen, a pop-up's activation can come once it's closed, and leaves it active: take
        # it now. `waitActive` takes a window whose pop-up is active as active
        QCoreApplication.processEvents()
        # a pop-up open gets the keys without being the active window
        if window not in (QApplication.activeWindow(), QApplication.activePopupWidget()):
            window.activateWindow()
            self._qtbot.waitUntil(lambda: QApplication.activeWindow() is window)

    @override
    @asynccontextmanager
    async def by_code(self) -> AsyncGenerator[None, None]:
        yield
        QCoreApplication.processEvents()
        # what `deleteLater` deletes: the app's own event loop does it too, `processEvents` doesn't
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    @override
    def widget(self) -> QWidget:
        assert self._view is not None
        return widget_of(self._view)

    @override
    @asynccontextmanager
    async def _open(self, main_view: MainView) -> AsyncGenerator[None, None]:
        _add_reference_to_signals(main_view, None)  # as an app does
        main_view.render(RendererType.QT)
        self._main_view = main_view
        self._window = window = widget_of(main_view)
        self._qtbot.addWidget(window)
        window.show()
        # active, for a field to take the focus and lose it
        with self._qtbot.waitActive(window):
            window.activateWindow()
        try:
            yield
        finally:
            window.close()


def widget_of(view: View) -> QWidget:
    """Get the widget that shows `view`."""
    assert isinstance(view.renderer, QtWidgetRenderer)
    widget = view.renderer.qt_object
    assert isinstance(widget, QWidget)
    return widget
