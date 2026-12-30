"""The check boxes and the sliders, on Textual."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from rich.text import Text
from textual.widgets import (
    Checkbox,
)

from composeui.textualcore.widgets.composerange import ComposeRangeSlider
from composeui.textualcore.widgets.composeslider import ComposeSlider
from tests.contracts.textualdriver.base import TextualBase, _widget

if TYPE_CHECKING:
    from composeui.core.view import View


class TextualControls(TextualBase):
    async def toggle(self, view: View) -> None:
        await self._focus(_checkbox(view))
        await self._press("space")

    def is_checked(self, view: View) -> bool:
        return _checkbox(view).value

    def check_box_text(self, view: View) -> str:
        return str(_checkbox(view).label)

    async def slide(self, view: View, end: Literal["start", "end"]) -> None:
        await self._focus(_slider(view))
        await self._press("home" if end == "start" else "end")

    def slider_text(self, view: View) -> str:
        # as drawn, not `shown_text()`, which can follow the value while the label stays behind
        drawn = _slider(view).render()
        assert isinstance(drawn, Text)
        return drawn.plain.lstrip("\u2500\u2501\u25cf").strip()  # the track's ─━●, then the value


def _checkbox(view: View) -> Checkbox:
    checkbox = _widget(view)
    assert isinstance(checkbox, Checkbox)
    return checkbox


def _slider(view: View) -> ComposeSlider | ComposeRangeSlider:
    slider = _widget(view)
    assert isinstance(slider, (ComposeSlider, ComposeRangeSlider))
    return slider
