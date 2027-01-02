"""What every family needs, on Qt."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Literal, Optional

from qtpy.QtCore import Qt
from qtpy.QtWidgets import QApplication, QLabel, QWidget
from typing_extensions import override

from composeui.core.renderer import RendererContainer
from composeui.core.view import MainView, View
from composeui.qtcore.qtrenderer import QtWidgetRenderer
from composeui.qtcore.widgets.qformlabel import QFormLabel
from composeui.testing.qt import QtTools
from tests.contracts.driver import check_worked, skip_unless_shown
from tests.qtcore.support import _widget as _any_widget

if TYPE_CHECKING:
    from collections.abc import Callable
    from contextlib import AbstractAsyncContextManager


class QtBase(QtTools):
    @override
    def open(
        self, view: View, *, build: Callable[[], View] | None = None
    ) -> AbstractAsyncContextManager[None]:
        assert isinstance(view, MainView)
        skip_unless_shown(view, self.backend)
        return super().open(view, build=build)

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
        reached = self._walk(views, Qt.Key.Key_Tab)
        back = self._walk(views, Qt.Key.Key_Backtab)
        # Qt keeps the order of each way apart: one can be right without the other
        assert back[1:] == reached[:0:-1], "Shift+Tab doesn't go back as Tab goes"
        return reached

    def _walk(self, views: list[View], key: Qt.Key) -> list[View]:
        shown = {_widget(view): view for view in views}
        first = self._focus(_widget(views[0]))
        reached = [views[0]]
        for _ in range(1000):  # a widget can keep Tab, such as a table
            self._qtbot.keyClick(QApplication.focusWidget(), key)
            focused = QApplication.focusWidget()
            if focused is None or focused is first:  # back at the start of the window
                return reached
            around: Optional[QWidget] = focused
            while around is not None and around not in shown:
                around = around.parentWidget()
            if around is not None and shown[around] is not reached[-1]:
                reached.append(shown[around])
        msg = "Tab never comes back to the first field"
        raise AssertionError(msg)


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
