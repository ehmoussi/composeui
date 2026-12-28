"""The Textual widget of `tests.angle`, which only the Textual backend imports."""

from __future__ import annotations

from typing import ClassVar

from textual.binding import Binding, BindingType
from textual.widgets import Static
from typing_extensions import override

from composeui.core.signal import Signal
from composeui.textualcore.textualrenderer import TextualWidgetRenderer
from tests.angle import AngleView


class AngleWidget(Static, can_focus=True):
    """An angle that the right key turns."""

    BINDINGS: ClassVar[list[BindingType]] = [Binding("right", "turn", "More")]

    def __init__(self) -> None:
        super().__init__()
        self.angle = 0
        self.turned: Signal[int] = Signal()

    def show_angle(self, angle: int) -> None:
        self.angle = angle
        self.update(f"{angle}°")

    def action_turn(self) -> None:
        self.show_angle(self.angle + 5)
        self.turned.emit(self.angle)


class TextualAngle(TextualWidgetRenderer[AngleView, AngleWidget]):
    def __init__(self, view: AngleView) -> None:
        super().__init__(view)
        self._refresh_dispatcher["value"] = self._refresh_value

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = AngleWidget()
            self._rendered_object.turned.connect(self._update_value)

    @staticmethod
    def _refresh_value(_view: AngleView, widget: AngleWidget, value: int) -> None:
        widget.show_angle(value)

    def _update_value(self, value: int) -> None:
        with self.stop_refresh():
            self._view.value = value
        self._view.value_changed.emit(value)
