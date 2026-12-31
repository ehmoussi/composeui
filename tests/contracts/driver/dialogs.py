"""The dialogs: what a driver does to them, as the user does."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional, Protocol, Union

if TYPE_CHECKING:
    from composeui.core.view import BlankDialogView, DialogView, OkCancelDialogView, View


#: the keys of the views that these actions work
VIEWS = frozenset({"content_dialog", "dialog", "form_dialog", "blank_dialog"})


class DialogsDriver(Protocol):
    def shown_dialog(self, view: DialogView) -> Optional[tuple[str, str]]:
        """Read the title and the text of `view`'s dialog; None while it is closed.

        Open, it is over the whole app, which waits for its answer.
        """
        ...

    def dialog_message(self, view: Union[BlankDialogView[Any], OkCancelDialogView]) -> str:
        """Read the message above the buttons of `view`'s dialog, of its own checks; "" for none."""
        ...

    def dialog_buttons(self, view: View) -> list[str]:
        """Read the texts of the answering buttons that `view`'s dialog shows.

        Its rejecting and accepting buttons, not its own: a message's accepting one alone. A
        blank dialog's are its own.
        One in the color of a danger ends with ``" (danger)"``, then one that can't be pressed
        with ``" (off)"``. In no order: Qt places them as the platform does.
        """
        ...

    async def click_answer(self, view: View, text: str) -> None:
        """Click the answering button `text` of `view`'s dialog, maybe one that is off."""
        ...

    async def press_enter(self, view: DialogView) -> None:
        """Press Enter in `view`'s dialog, a message or a question just opened."""
        ...

    async def press_escape(self, view: View) -> None:
        """Press Escape in `view`'s dialog, open."""
        ...
