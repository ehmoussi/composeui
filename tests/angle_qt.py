"""The Qt widget of `tests.angle`, which only the Qt backend imports."""

from __future__ import annotations

from typing import Union

from qtpy.QtWidgets import QDial
from typing_extensions import override

from composeui.qtcore.qtrenderer import QtWidgetRenderer
from tests.angle import AngleRow, AngleView


class QtAngle(QtWidgetRenderer[Union[AngleView, AngleRow], QDial]):
    def __init__(self, view: Union[AngleView, AngleRow]) -> None:
        super().__init__(view)
        self._refresh_dispatcher["value"] = self._refresh_value

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = QDial()
            self._rendered_object.setRange(0, 360)
            self._connect(
                self._rendered_object.valueChanged,
                self._update_value,
                self._view.value_changed.call_callbacks,
            )
            self.refresh()

    @staticmethod
    def _refresh_value(_view: Union[AngleView, AngleRow], dial: QDial, value: int) -> None:
        dial.setValue(value)

    def _update_value(self, value: int) -> None:
        with self.stop_refresh():
            self._view.value = value
