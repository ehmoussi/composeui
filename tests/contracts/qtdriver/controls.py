"""The check boxes and the sliders, on Qt."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from qtpy.QtCore import Qt
from qtpy.QtWidgets import (
    QAbstractButton,
)

from composeui.qtcore.widgets.qrangeslider import QRangeSlider
from composeui.qtcore.widgets.qvalueslider import QValueSlider
from tests.contracts.qtdriver.base import QtBase, _drawn, _widget

if TYPE_CHECKING:
    from composeui.core.view import View


class QtControls(QtBase):
    async def toggle(self, view: View) -> None:
        button = _button(view)
        button.setFocus()
        self._qtbot.waitUntil(button.hasFocus)
        self._qtbot.keyClick(button, Qt.Key.Key_Space)

    def is_checked(self, view: View) -> bool:
        return _button(view).isChecked()

    def check_box_text(self, view: View) -> str:
        return _drawn(_button(view).text())

    async def slide(self, view: View, end: Literal["start", "end"]) -> None:
        slider = _slider(view)
        slider.setFocus()
        self._qtbot.waitUntil(slider.hasFocus)
        self._qtbot.keyClick(slider, Qt.Key.Key_Home if end == "start" else Qt.Key.Key_End)

    def slider_text(self, view: View) -> str:
        return _slider(view).shown_text()


def _button(view: View) -> QAbstractButton:
    button = _widget(view)
    assert isinstance(button, QAbstractButton)
    return button


def _slider(view: View) -> QValueSlider | QRangeSlider:
    slider = _widget(view)
    assert isinstance(slider, (QValueSlider, QRangeSlider))
    return slider
