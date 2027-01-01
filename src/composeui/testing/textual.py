"""The tools of Textual, with its pilot."""

from __future__ import annotations

import time
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any, ClassVar

from textual.widget import Widget
from typing_extensions import override

from composeui.core.application import _add_reference_to_signals
from composeui.core.registry import RendererType
from composeui.testing.base import Tools
from composeui.textualcore._renderers.navigation import TextualMainRenderer
from composeui.textualcore.textualrenderer import TextualWidgetRenderer

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    import pytest
    from textual.pilot import Pilot

    from composeui.core.view import MainView, View


__all__ = ["TextualTools"]


class TextualTools(Tools):
    """Shows a view in a terminal without a screen and works its widget with Textual's pilot."""

    backend: ClassVar[RendererType] = RendererType.TEXTUAL

    def __init__(self, request: pytest.FixtureRequest) -> None:
        super().__init__(request)
        self._pilot: Pilot[Any] | None = None

    @property
    def pilot(self) -> Pilot[Any]:
        """Textual's pilot of the app shown, for a gesture that these tools don't have."""
        assert self._pilot is not None, "open a view first"
        return self._pilot

    async def press(self, widget: Widget, *keys: str) -> None:
        """Press `keys` in `widget`, which takes the focus first, unless it is disabled."""
        await self._focus(widget)
        await self._press(*keys)

    async def click(self, widget: Widget) -> None:
        """Click the middle of `widget`, once it takes a click, and wait for what that does."""
        await click_laid_out(self.pilot, widget)
        # it comes in messages: a list opened is laid out after them
        async with self.by_code():
            pass

    async def _focus(self, widget: Widget) -> None:
        # `focus()` only asks the app to focus it later: a key could come first, and an input's
        # `Focus`, which selects all its text, after it. `set_focus` posts `Focus` now, and the
        # pause waits for the messages already posted to each widget.
        self.pilot.app.screen.set_focus(widget)
        await self.pilot.pause()

    async def _press(self, *keys: str) -> None:
        await self.pilot.press(*keys)
        # a key's `Changed` comes in a message handled after it
        await self.pilot.pause()

    @override
    @asynccontextmanager
    async def by_code(self) -> AsyncGenerator[None, None]:
        yield
        # a renderer can show the code's value after the screen's next refresh
        # (`call_after_refresh`), which its timer brings late on a slow machine: the wait's own
        # callback runs after the renderer's
        await self.pilot.pause()
        await self.pilot.app.screen.wait_for_refresh()
        await self.pilot.pause()

    @override
    def widget(self) -> Widget:
        assert self._view is not None
        return widget_of(self._view)

    @override
    @asynccontextmanager
    async def _open(self, main_view: MainView) -> AsyncGenerator[None, None]:
        _add_reference_to_signals(main_view, None)  # as an app does
        main_view.render(RendererType.TEXTUAL)
        self._main_view = main_view
        assert isinstance(main_view.renderer, TextualMainRenderer)
        app = main_view.renderer.app
        assert app is not None
        async with app.run_test() as pilot:
            await pilot.pause()
            self._pilot = pilot
            yield


def widget_of(view: View) -> Widget:
    """Get the widget that shows `view`."""
    assert isinstance(view.renderer, TextualWidgetRenderer)
    widget = view.renderer.widget
    assert isinstance(widget, Widget)
    return widget


async def click_laid_out(pilot: Pilot[Any], widget: Widget) -> None:
    """Click the middle of `widget` once its screen has laid it out, e.g. on a screen just pushed.

    The widget's region is empty until then: the click would land on the screen's corner
    instead, on a slow machine. A part of the widget there gets the click, as a user's. A
    button pressed less than 0.2 s ago keeps its `-active` class and ignores the click: a timer
    removes it, late on a slow machine.
    """
    end = time.monotonic() + 10
    while (part := _part_in_the_middle(pilot, widget)) is None or part.has_class("-active"):
        assert time.monotonic() < end, f"{widget} takes no click"
        await pilot.pause(0.02)
    assert widget in part.ancestors_with_self, f"{part} covers {widget}"
    await pilot.click(widget, offset=_middle(widget))


def _middle(widget: Widget) -> tuple[int, int]:
    return widget.region.width // 2, widget.region.height // 2


def _part_in_the_middle(pilot: Pilot[Any], widget: Widget) -> Widget | None:
    """Get what a click in the middle of `widget` reaches, None until it is laid out."""
    if widget.region.area == 0:
        return None
    part, _region = pilot.app.get_widget_at(*(widget.region.offset + _middle(widget)))
    return part
