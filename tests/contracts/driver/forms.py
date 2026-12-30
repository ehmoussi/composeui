"""The forms: what a driver reads of them and does to them, as the user does."""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional, Protocol

if TYPE_CHECKING:
    from composeui.core.view import LogType, View


#: the keys of the views that these actions work; a group's title is its `frame_title`
VIEWS = frozenset({"form", "form_label", "group_form"})


class FormsDriver(Protocol):
    def form_texts(self, view: View) -> list[str]:
        """Read what `view`, a form or a layout of rows, shows, in the order the user reads it.

        Its labels, messages, text boxes and buttons: a box or a button that the user can't use
        ends with ``" (off)"``. It leaves out an empty text box, a row's help and a
        group's title, not an empty label or message: it must not take room.
        """
        ...

    async def read_help(self, view: View) -> Optional[str]:
        """Read the help of `view`, a form row, as the user does; None for none.

        On Qt and the web, it clicks the "?" button beside the label.
        """
        ...

    def message_type(self, view: View) -> LogType:
        """Tell what the color of the message of `view`, a form row, says that it is."""
        ...
