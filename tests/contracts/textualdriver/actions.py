"""The buttons, menus, toolbars and ribbons, on Textual."""

from __future__ import annotations

from typing import TYPE_CHECKING

from textual.widgets import Button

from composeui.core.view import ActionView, ButtonVariant, Menu, ToolBar
from composeui.textualcore.widgets.composemenubutton import ComposeEntriesPopup
from composeui.textualcore.widgets.composetoolbar import (
    ComposeToolbar,
    ComposeToolbarButton,
    ComposeToolbarSeparator,
)
from tests.contracts.driver import check_worked
from tests.contracts.driver.actions import SEPARATOR
from tests.contracts.support import check_entries_worked
from tests.contracts.textualdriver.base import TextualBase, _widget

if TYPE_CHECKING:
    from composeui.core.view import ColorScheme, Ribbon, ThemeMenu, View

#: the mark of a button that opens a list
_LIST_MARK = " ▾"


class TextualActions(TextualBase):
    def button_text(self, view: View) -> str:
        return _text(_button(view))

    def button_look(self, view: View) -> ButtonVariant:
        looks = {
            "primary": ButtonVariant.PRIMARY,
            "default": ButtonVariant.SECONDARY,
            "error": ButtonVariant.DANGER,
        }
        return looks[_button(view).variant]

    async def click_button(self, view: View) -> None:
        await self._click(_button(view))

    async def entries(self, view: View) -> list[str]:
        check_entries_worked(view)
        if isinstance(view, Menu):
            return self._footer_entries(view)
        if isinstance(view, ToolBar):
            bar = _widget(view)
            return [
                SEPARATOR if isinstance(part, ComposeToolbarSeparator) else _tool_text(part)
                for part in bar.query("ComposeToolbarButton, ComposeToolbarSeparator")
                if part.region.area > 0
            ]
        button = _button(view)
        if button.region.area == 0:  # hidden
            return []
        await self._click(button)
        popup = self._popup()
        if popup is None:
            return []
        entries: list[str] = []
        options = iter(popup.options.options)
        for line in range(popup.options.size.height):
            drawn = popup.options.render_line(line).text.strip()
            if set(drawn) == {"─"}:
                entries.append(SEPARATOR)
                continue
            option = next(options)
            assert drawn == str(option.prompt)
            entries.append(drawn + (" (off)" if option.disabled else ""))
        await self._press("escape")
        assert self._popup() is None
        return entries

    async def pick_entry(self, view: View, text: str) -> None:
        check_entries_worked(view)
        if isinstance(view, Menu):
            (action,) = [
                action
                for action in view.children_views
                if isinstance(action, ActionView) and action.text == text
            ]
            assert action.shortcut is not None
            await self.press_shortcut(action.shortcut)
            return
        if isinstance(view, ToolBar):
            (button,) = [
                button
                for button in _widget(view).query(ComposeToolbarButton)
                if str(button.label) == text
            ]
            assert not button.is_disabled
            await self._click(button)
            return
        await self._click(_button(view))
        popup = self._popup()
        assert popup is not None
        prompts = [str(option.prompt) for option in popup.options.options]
        await self._pick_in(popup.options, text if text in prompts else f"✓ {text}")
        # Textual closes the list, then calls back the button that opened it, from its queue
        await self.wait_until(lambda: self._popup() is None)
        async with self.by_code():
            pass

    async def pick_scheme(self, view: ThemeMenu, scheme: ColorScheme) -> bool:
        assert self._pilot is not None
        check_worked(view)
        # as the command palette does
        self._pilot.app.theme = f"textual-{scheme.value}"
        async with self.by_code():
            pass
        return True

    def ribbon_tabs(self, view: Ribbon) -> list[str]:
        bar = _widget(view)
        assert isinstance(bar, ComposeToolbar)
        for tab in view.children_views:
            check_worked(tab)
        return [_text(button) for button in bar.query(ComposeToolbarButton) if button.region.area]

    async def press_shortcut(self, keys: str) -> None:
        await self._press(keys.lower())

    def _footer_entries(self, menu: Menu) -> list[str]:
        """Read what the footer says of the keys of `menu`'s actions."""
        assert self._pilot is not None
        bindings = self._pilot.app.screen.active_bindings
        keys = [
            action.shortcut.lower()
            for action in menu.children_views
            if isinstance(action, ActionView) and action.shortcut is not None
        ]
        return [bindings[key].binding.description for key in keys if key in bindings]

    def _popup(self) -> ComposeEntriesPopup[object] | None:
        assert self._pilot is not None
        screen = self._pilot.app.screen
        return screen if isinstance(screen, ComposeEntriesPopup) else None


def _button(view: View) -> Button:
    button = _widget(view)
    assert isinstance(button, Button)
    return button


def _text(button: Button) -> str:
    text = str(button.label).removesuffix(_LIST_MARK)
    return text + (" (off)" if button.is_disabled else "")


def _tool_text(button: object) -> str:
    assert isinstance(button, ComposeToolbarButton)
    return ("✓ " if button.variant == "primary" else "") + _text(button)
