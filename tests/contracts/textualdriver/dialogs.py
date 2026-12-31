"""The dialogs, on Textual."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional, Union

from textual.widgets import Button

from composeui.core.view import BlankDialogView
from composeui.textualcore._renderers.dialogs import (
    TextualBlankDialogRenderer,
    TextualDialogRenderer,
)
from tests.contracts.driver import check_worked
from tests.contracts.textualdriver.base import TextualBase, _widget

if TYPE_CHECKING:
    from textual.widget import Widget

    from composeui.core.view import DialogView, OkCancelDialogView, View
    from composeui.textualcore.widgets.composedialog import ComposeDialog
    from composeui.textualcore.widgets.composeformdialog import ComposeFormDialog


class TextualDialogs(TextualBase):
    def shown_dialog(self, view: DialogView) -> Optional[tuple[str, str]]:
        assert self._pilot is not None
        screen = _screen(view)
        if screen is None or screen not in self._pilot.app.screen_stack:
            return None
        assert self._pilot.app.screen is screen
        return _shown_text(screen.title_label), _shown_text(screen.text_label)

    def dialog_message(self, view: Union[BlankDialogView[Any], OkCancelDialogView]) -> str:
        log = _widget(view.log_view)
        assert log.screen is _screen(view)
        return _shown_text(log)

    def dialog_buttons(self, view: View) -> list[str]:
        return [
            text
            + (" (danger)" if button.variant == "error" else "")
            + (" (off)" if button.is_disabled else "")
            for text, button in _answers(view).items()
        ]

    async def click_answer(self, view: View, text: str) -> None:
        await self._click(_answers(view)[text])

    async def press_enter(self, view: DialogView) -> None:
        await self._press_in(view, "enter")

    async def press_escape(self, view: View) -> None:
        await self._press_in(view, "escape")

    async def _press_in(self, view: View, key: str) -> None:
        assert self._pilot is not None
        assert self._pilot.app.screen is _screen(view)
        await self._press(key)
        async with self.by_code():  # the answer comes in a message, once the screen is closed
            pass


def _screen(view: View) -> Union[ComposeDialog, ComposeFormDialog, None]:
    """Get the screen of `view`'s dialog; None for a message or a question that is closed."""
    check_worked(view)
    renderer = view.renderer
    if isinstance(renderer, TextualBlankDialogRenderer):
        assert renderer.form_screen is not None
        return renderer.form_screen
    assert isinstance(renderer, TextualDialogRenderer)
    return renderer.screen


def _answers(view: View) -> dict[str, Button]:
    """Get the answering buttons shown, by their text."""
    screen = _screen(view)
    assert screen is not None
    buttons = (
        list(screen.query(Button))
        if isinstance(view, BlankDialogView)
        else [screen.reject_button, screen.accept_button]
    )
    return {str(button.label): button for button in buttons if button.display}


def _shown_text(label: Widget) -> str:
    return str(label.render()) if label.display else ""
