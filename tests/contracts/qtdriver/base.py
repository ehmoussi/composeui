"""What every family needs, on Qt."""

from __future__ import annotations

import re
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Literal, Optional, TypeVar

from qtpy.QtCore import QCoreApplication, QEvent, Qt
from qtpy.QtWidgets import (
    QApplication,
    QLabel,
    QWidget,
)

from composeui.core.application import _add_reference_to_signals
from composeui.core.registry import RendererType
from composeui.core.renderer import RendererContainer
from composeui.qtcore.qtrenderer import QtWidgetRenderer
from composeui.qtcore.widgets.qformlabel import QFormLabel
from tests.contracts.driver import check_worked, skip_unless_shown
from tests.qtcore.support import _widget as _any_widget

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Callable

    from pytestqt.qtbot import QtBot

    from composeui.core.view import MainView, View


TWidget = TypeVar("TWidget", bound=QWidget)


class QtBase:
    backend = RendererType.QT

    def __init__(self, qtbot: QtBot) -> None:
        self._qtbot = qtbot
        self._window: Optional[QWidget] = None
        self._main_view: Optional[MainView] = None

    @asynccontextmanager
    async def open(self, main_view: MainView) -> AsyncGenerator[None, None]:
        skip_unless_shown(main_view, self.backend)
        _add_reference_to_signals(main_view, None)  # as an app does
        main_view.render(RendererType.QT)
        self._main_view = main_view
        self._window = window = _any_widget(main_view)
        self._qtbot.addWidget(window)
        window.show()
        # active, for a field to take the focus and lose it
        with self._qtbot.waitActive(window):
            window.activateWindow()
        yield

    @asynccontextmanager
    async def by_code(self) -> AsyncGenerator[None, None]:
        yield
        QCoreApplication.processEvents()
        # what `deleteLater` deletes: the app's own event loop does it too, `processEvents` doesn't
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    async def wait_until(self, condition: Callable[[], bool]) -> None:
        self._qtbot.waitUntil(condition, timeout=10_000)

    def tooltip(self, view: View, *, part: Literal["field", "label", "log"] = "field") -> str:
        renderer = view.renderer
        if isinstance(renderer, RendererContainer):
            renderer = renderer.get_renderer(part)
        assert isinstance(renderer, QtWidgetRenderer)
        widget = renderer.qt_object  # an action's `QAction`, which its toolbar button shows
        assert widget is not None
        return str(widget.toolTip())

    def row_label(self, view: View) -> Optional[str]:
        renderer = view.renderer
        assert isinstance(renderer, RendererContainer)  # a form row's
        label = renderer.get_renderer("label")
        assert isinstance(label, QtWidgetRenderer)
        widget = label.qt_object
        assert isinstance(widget, QFormLabel)
        return str(widget.text_label.text()) if widget.isVisible() else None

    async def tab_through(self, views: list[View]) -> list[View]:
        shown = {_widget(view): view for view in views}
        first = self._focus(_widget(views[0]))
        reached = [views[0]]
        for _ in range(1000):  # a widget can keep Tab, such as a text area
            self._qtbot.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
            focused = QApplication.focusWidget()
            if focused is None or focused is first:  # back at the start of the window
                return reached
            if focused in shown:
                reached.append(shown[focused])
        msg = "Tab never comes back to the first field"
        raise AssertionError(msg)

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


def _label(view: View) -> QLabel:
    label = _widget(view)
    assert isinstance(label, QLabel)
    return label


def _drawn(text: str) -> str:
    """Get `text` as Qt draws it: it takes a ``&`` for the mark of a shortcut's letter."""
    return re.sub("&(.?)", r"\1", text)


def _widget(view: View) -> QWidget:
    """Find the widget of a view that the drivers work."""
    check_worked(view)
    return _any_widget(view)
