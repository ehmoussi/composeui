"""The dialogs, on Textual."""

from __future__ import annotations

from typing import TYPE_CHECKING

from composeui.textualcore._renderers.dialogs import TextualFormDialogRenderer
from tests.contracts.driver import check_worked
from tests.contracts.textualdriver.base import TextualBase

if TYPE_CHECKING:
    from composeui.core.view import View
    from composeui.textualcore.widgets.composeformdialog import ComposeFormDialog


class TextualDialogs(TextualBase):
    def dialog_buttons(self, view: View) -> list[str]:
        screen = _form_screen(view)
        buttons = (screen.reject_button, screen.accept_button)
        return [str(button.label) for button in buttons if button.display]

    async def press_escape(self, view: View) -> None:
        assert self._pilot is not None
        assert self._pilot.app.screen is _form_screen(view)
        await self._press("escape")


def _form_screen(view: View) -> ComposeFormDialog:
    check_worked(view)
    renderer = view.renderer
    assert isinstance(renderer, TextualFormDialogRenderer)
    assert renderer.form_screen is not None
    return renderer.form_screen
