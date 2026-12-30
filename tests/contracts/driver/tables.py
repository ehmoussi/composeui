"""The tables: what a driver does to them, as the user does."""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional, Protocol

if TYPE_CHECKING:
    from composeui.core.view import View


#: the keys of the views that these actions work
VIEWS = frozenset({"source_table", "table"})


class TablesDriver(Protocol):
    def cell_look(
        self, view: View, position: int, column: int
    ) -> tuple[Optional[str], Optional[str]]:
        """Read the background and the text's color of a cell of `view`'s table, as #rrggbb.

        The cell at `position` among the rows shown, in `column`; None for a color of the
        theme's.
        """
        ...

    def row_texts(self, view: View, position: int) -> list[str]:
        """Read what the user sees of a row of `view`'s large table, from left to right.

        The row's position if it shows, then its cells, whose text has no space.
        """
        ...

    def table_texts(self, view: View) -> list[str]:
        """Read `view`'s table: its header and first rows, then its filters and its count."""
        ...

    async def open_row_menu(self, view: View, position: int) -> None:
        """Open the menu of a row of `view`'s table, at `position` among those shown, by key.

        The row is selected first, as the user's click does: the key opens the menu of the
        row with the cursor.
        """
        ...

    def menu_entries(self, view: View) -> list[tuple[str, bool]]:
        """Read the entries of the row menu that `view`'s table shows; [] while none shows.

        Each one's text, and whether it is enabled; the separators left out.
        """
        ...

    async def pick_menu_entry(self, view: View, text: str) -> None:
        """Pick the entry `text` of the row menu that `view`'s table shows."""
        ...

    async def click_row(self, view: View, position: int, *, extends: bool = False) -> None:
        """Click a row of `view`'s table to select it, with Shift down if it `extends`.

        The row at `position` among the rows shown, on its first cell, a plain one. Not the row
        clicked just before: on Textual, two quick clicks are a double click.
        """
        ...

    async def click_cell(self, view: View, position: int, column: int) -> None:
        """Click the widget of a cell of `view`'s table, such as a link.

        The cell at `position` among the rows shown, in `column`.
        """
        ...

    async def type_cell(self, view: View, position: int, column: int, text: str) -> None:
        """Type `text` over the text of a cell of `view`'s table, then Enter.

        The cell at `position` among the rows shown, in `column`, an editable one. The row's
        first cell is a plain one, which a click selects.
        """
        ...
