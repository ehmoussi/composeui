"""The dialogs, on the web."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, Optional, Union

from composeui.core.view import BlankDialogView
from tests.contracts.webdriver.actions import WebActions
from tests.contracts.webdriver.base import _Part, _TreeReader, _view_id

if TYPE_CHECKING:
    from composeui.core.view import DialogView, OkCancelDialogView, View


class WebDialogs(WebActions):
    def shown_dialog(self, view: DialogView) -> Optional[tuple[str, str]]:
        reader = _TreeReader("app")
        reader.feed(self._page())
        assert reader.root is not None
        # once in the page, and in no element that hides it: the browser opens it over the page
        dialog_id = _view_id(view)
        (dialog,) = [
            part for part in reader.root.children if part.attributes.get("id") == dialog_id
        ]
        assert sum(part.attributes.get("id") == dialog_id for part in reader.root.walk()) == 1
        if "hidden" in dialog.attributes:
            return None
        return _named(dialog, "aria-labelledby"), _named(dialog, "aria-describedby")

    def dialog_message(self, view: Union[BlankDialogView[Any], OkCancelDialogView]) -> str:
        log_id = _view_id(view.log_view)
        (log,) = [
            part for part in self._element(view).walk() if part.attributes.get("id") == log_id
        ]
        return "" if "hidden" in log.attributes else log.all_text

    def dialog_buttons(self, view: View) -> list[str]:
        return [
            button.all_text
            + (" (danger)" if "btn-error" in button.classes else "")
            + (" (off)" if "disabled" in button.attributes else "")
            for button in self._answers(view)
        ]

    async def click_answer(self, view: View, text: str) -> None:
        (button,) = [button for button in self._answers(view) if button.all_text == text]
        self._click(button)

    async def press_enter(self, view: DialogView) -> None:
        # the browser focuses the element marked so as it opens the dialog: Enter presses a button
        (focused,) = [part for part in self._element(view).walk() if "autofocus" in part.attributes]
        if focused.tag == "button":
            self._click(focused)

    async def press_escape(self, view: View) -> None:
        # the browser closes the dialog, and htmx posts the `cancel` it triggers on
        dialog = self._element(view)
        if dialog.attributes.get("hx-trigger") == "cancel from:self":
            self._click(dialog)

    def _answers(self, view: View) -> list[_Part]:
        """Get the answering buttons, from the first one."""
        if isinstance(view, BlankDialogView):
            return [part for part in self._element(view).walk() if part.tag == "button"]
        return [
            part
            for part in self._element(view).walk()
            if part.tag == "button"
            and json.loads(part.attributes.get("hx-vals") or "{}").get("event")
            in ("accept", "reject")
        ]


def _named(dialog: _Part, attribute: str) -> str:
    """Read the element that an attribute of `dialog` names by its id; "" for none."""
    named = dialog.attributes.get(attribute)
    if named is None:
        return ""
    (part,) = [part for part in dialog.walk() if part.attributes.get("id") == named]
    return part.all_text
