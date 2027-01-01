"""What every family needs, on Textual."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any, Literal, Optional

from textual.widgets import (
    Label,
    OptionList,
)

from composeui.core.application import _add_reference_to_signals
from composeui.core.registry import RendererType
from composeui.core.renderer import RendererContainer
from composeui.textualcore._renderers.actions import TextualActionRenderer
from composeui.textualcore._renderers.navigation import (
    TextualMainRenderer,
)
from composeui.textualcore.textualrenderer import TextualWidgetRenderer
from tests.contracts.driver import check_worked, skip_unless_shown
from tests.textualcore.support import _click_laid_out
from tests.textualcore.support import _widget as _any_widget

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Callable

    from textual.pilot import Pilot
    from textual.widget import Widget

    from composeui.core.view import MainView, View


class TextualBase:
    backend = RendererType.TEXTUAL

    def __init__(self) -> None:
        self._pilot: Optional[Pilot[Any]] = None
        self._main_view: Optional[MainView] = None

    @asynccontextmanager
    async def open(self, main_view: MainView) -> AsyncGenerator[None, None]:
        skip_unless_shown(main_view, self.backend)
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

    @asynccontextmanager
    async def by_code(self) -> AsyncGenerator[None, None]:
        assert self._pilot is not None
        yield
        # a renderer can show the code's value after the screen's next refresh
        # (`call_after_refresh`), which its timer brings late on a slow machine: the wait's own
        # callback runs after the renderer's
        await self._pilot.pause()
        await self._pilot.app.screen.wait_for_refresh()
        await self._pilot.pause()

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
            if focused in shown:
                reached.append(shown[focused])
        msg = "Tab never comes back to the first field"
        raise AssertionError(msg)

    async def _focus(self, widget: Widget) -> None:
        assert self._pilot is not None
        # `focus()` only asks the app to focus it later: a key could come first, and an input's
        # `Focus`, which selects all its text, after it. `set_focus` posts `Focus` now, and the
        # pause waits for the messages already posted to each widget.
        self._pilot.app.screen.set_focus(widget)
        await self._pilot.pause()

    async def _click(self, widget: Widget) -> None:
        """Click `widget`, once it takes a click, maybe disabled, and wait for what that does."""
        assert self._pilot is not None
        await _click_laid_out(self._pilot, widget)
        # it comes in messages: a list opened is laid out after them
        async with self.by_code():
            pass

    async def _press(self, *keys: str) -> None:
        assert self._pilot is not None
        await self._pilot.press(*keys)
        # a key's `Changed` comes in a message handled after it
        await self._pilot.pause()


def _widget(view: View) -> Widget:
    """Find the widget of a view that the drivers work."""
    check_worked(view)
    return _any_widget(view)
