"""What every family needs, on Textual."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, Optional

from textual.widget import Widget
from textual.widgets import Label, OptionList
from typing_extensions import override

from composeui.core.renderer import RendererContainer
from composeui.core.view import MainView, View
from composeui.testing.textual import TextualTools
from composeui.textualcore._renderers.actions import TextualActionRenderer
from composeui.textualcore.textualrenderer import TextualWidgetRenderer
from tests.contracts.driver import check_worked, skip_unless_shown
from tests.textualcore.support import _widget as _any_widget

if TYPE_CHECKING:
    from collections.abc import Callable
    from contextlib import AbstractAsyncContextManager

    from textual.dom import DOMNode


class TextualBase(TextualTools):
    @override
    def open(
        self, view: View, *, build: Callable[[], View] | None = None
    ) -> AbstractAsyncContextManager[None]:
        assert isinstance(view, MainView)
        skip_unless_shown(view, self.backend)
        return super().open(view, build=build)

    async def wait_until(self, condition: Callable[[], bool]) -> None:
        assert self._pilot is not None
        for _ in range(200):  # a slow runner takes longer: until it holds, 10 s at most
            if condition():
                return
            await self._pilot.pause(0.05)
        assert condition()

    async def _pick_listed(self, text: str) -> None:
        assert self._pilot is not None
        await self._pick_in(self._pilot.app.screen.query_one(OptionList), text)

    async def _pick_in(self, listed: OptionList, text: str) -> None:
        (place,) = [i for i, option in enumerate(listed.options) if str(option.prompt) == text]
        for _ in listed.options:  # down from the first entry, past the disabled ones
            if listed.highlighted == place:
                break
            await self._press("down")
        assert listed.highlighted == place
        await self._press("enter")

    def tooltip(self, view: View, *, part: Literal["field", "label", "log"] = "field") -> str:
        renderer = view.renderer
        if isinstance(renderer, RendererContainer):
            renderer = renderer.get_renderer(part)
        if isinstance(renderer, TextualActionRenderer):
            widget: Optional[Widget] = renderer.button
        else:
            assert isinstance(renderer, TextualWidgetRenderer)
            widget = renderer.widget
        assert widget is not None
        return "" if widget.tooltip is None else str(widget.tooltip)

    def row_label(self, view: View) -> Optional[str]:
        renderer = view.renderer
        assert isinstance(renderer, RendererContainer)  # a form row's
        label = renderer.get_renderer("label")
        assert isinstance(label, TextualWidgetRenderer)
        widget = label.widget
        assert isinstance(widget, Label)
        # its first line: the help, if any, is a hint under it
        return str(widget.render()).split("\n")[0] if widget.display else None

    async def tab_through(self, views: list[View]) -> list[View]:
        assert self._pilot is not None
        shown = {_widget(view): view for view in views}
        first = _widget(views[0])
        await self._focus(first)
        reached = [views[0]]
        for _ in range(1000):  # a widget can keep Tab, such as a text area
            await self._press("tab")
            focused = self._pilot.app.screen.focused
            if focused is None or focused is first:  # back at the start of the screen
                return reached
            around: Optional[DOMNode] = focused
            while isinstance(around, Widget) and around not in shown:
                around = around.parent
            if isinstance(around, Widget) and shown[around] is not reached[-1]:
                reached.append(shown[around])
        msg = "Tab never comes back to the first field"
        raise AssertionError(msg)

    async def _click(self, widget: Widget) -> None:
        await self.click(widget)


def _widget(view: View) -> Widget:
    """Find the widget of a view that the drivers work."""
    check_worked(view)
    return _any_widget(view)
