"""Tests of the Textual forms and their rows."""

from __future__ import annotations

import pytest

pytest.importorskip("textual")
pytest.importorskip("textual_fspicker")

from typing import Any

from textual.widget import Widget

from composeui.core.registry import RendererType
from composeui.core.renderer import RendererContainer
from composeui.textualcore._renderers.navigation import TextualMainRenderer
from composeui.textualcore.textualrenderer import TextualWidgetRenderer
from composeui.textualcore.widgets.composeslider import ComposeSlider
from tests.knob import KnobFormMainView


def _textual_part(row: Any, part: str) -> Widget:
    """Get the widget of one of a form row's parts: "label", "field" or "log"."""
    assert isinstance(row.renderer, RendererContainer)
    renderer = row.renderer.get_renderer(part)
    assert isinstance(renderer, TextualWidgetRenderer)
    assert isinstance(renderer.widget, Widget)
    return renderer.widget


@pytest.mark.asyncio
async def test_a_row_drawn_by_a_script_on_the_web_shows_composeui_s_field() -> None:
    view = KnobFormMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    angle = view.form.angle
    slider = _textual_part(angle, "field")
    assert isinstance(slider, ComposeSlider)

    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        slider.focus()
        await pilot.press("end")
        assert (angle.value, view.status.text) == (100, "Angle of 100")
        assert angle.log_message == "At most 90 deg"

        # the fields that only the script shows: nothing to show here, and no error
        angle.unit = "rad"
        view.gain.unit = "%"
        angle.value = 37
        await pilot.pause()
        assert "37" in str(slider.render())
