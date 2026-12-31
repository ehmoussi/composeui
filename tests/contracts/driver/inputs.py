"""The text, number, date and path fields: what a driver does to them, as the user does."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from composeui.core.view import View


#: the keys of the views that these actions work
VIEWS = frozenset(
    {
        "date_input",
        "date_range_input",
        "file_path_input",
        "float_input",
        "folder_path_input",
        "input",
        "int_input",
        "password_input",
        "save_path_input",
        "text_area",
        "text_editor",
    }
)


class InputsDriver(Protocol):
    async def type(self, view: View, text: str, *, part: int = 0) -> None:
        """Put the focus in `view`'s field and replace its text with `text`.

        A line break of `text` is a key, as Enter. `part` is the field's text box: of a
        date range, 0 the start and 1 the end.
        """
        ...

    async def visit(self, view: View) -> None:
        """Put the focus in `view`'s field, and type nothing."""
        ...

    async def enter(self, view: View) -> None:
        """Press Enter in `view`'s field, of one line, which has the focus."""
        ...

    async def leave(self, view: View) -> None:
        """Move the focus out of `view`'s field."""
        ...

    def shown_text(self, view: View, *, part: int = 0) -> str:
        """Read the text that `view`'s field shows, in its text box `part`."""
        ...

    def hides_text(self, view: View) -> bool:
        """Read whether `view`'s field, a password's, hides its text from who sees the screen."""
        ...

    def edits(self, text: str) -> list[str]:
        """Get the texts that typing `text` reports, each once: each key's, or the last one's."""
        ...

    def is_invalid(self, view: View) -> bool:
        """Read whether `view`'s field, outside a form row, shows as invalid."""
        ...
