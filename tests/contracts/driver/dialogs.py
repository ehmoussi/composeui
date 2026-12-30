"""The dialogs: what a driver does to them, as the user does."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from composeui.core.view import View


#: the keys of the views that these actions work
VIEWS = frozenset({"content_dialog"})


class DialogsDriver(Protocol):
    def dialog_buttons(self, view: View) -> list[str]:
        """Read the texts of the answering buttons that `view`'s dialog shows.

        Its rejecting and accepting buttons, not its own: a message's accepting one alone.
        In no order: Qt places them as the platform does.
        """
        ...

    async def press_escape(self, view: View) -> None:
        """Press Escape in `view`'s dialog, open."""
        ...
