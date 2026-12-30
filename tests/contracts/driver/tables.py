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

        The row's position if it shows, then its cells, whose text has no space. The row is one
        of those on screen (`scroll_to`).
        """
        ...

    async def scroll_to(self, view: View, position: int) -> None:
        """Scroll `view`'s large table until its row at `position` is the first on screen."""
        ...

    def column_texts(self, view: View, column: int) -> list[str]:
        """Read the texts of a column of `view`'s table, from its first row to its last.

        Of a table short enough to show each row; [] when it shows none. Of a drop-down
        list's cell, the option picked.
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
        """Click the widget of a cell of `view`'s table, such as a link or a button.

        The cell at `position` among the rows shown, in `column`.
        """
        ...

    async def open_row(self, view: View, position: int) -> None:
        """Double-click a row of `view`'s table, on its first cell, a plain one, to open it.

        The row at `position` among the rows shown. With `activates_on_click` or
        `expands_on_click`, the first of the two clicks acts, and the second does nothing more.
        """
        ...

    async def selected_positions(self, view: View) -> list[int]:
        """Read the positions of the rows that `view`'s table shows selected, in order.

        On Textual, the focus leaves a large table first: it colors the row of the cursor,
        selected or not.
        """
        ...

    async def click_header(self, view: View, column: int) -> None:
        """Click the header of a column of `view`'s table, on its text."""
        ...

    def shown_order(self, view: View) -> Optional[tuple[int, bool]]:
        """Read the column whose header shows the order of `view`'s rows, None for none.

        And whether it shows them descending.
        """
        ...

    async def search_rows(self, view: View, text: str) -> None:
        """Type `text` over the text of the search of `view`'s table, then Enter."""
        ...

    def row_search(self, view: View) -> str:
        """Read the text that the search of `view`'s table shows."""
        ...

    def shown_count(self, view: View) -> str:
        """Read the count of the rows shown, in the bar of `view`'s table; "" for none."""
        ...

    def no_row_text(self, view: View) -> str:
        """Read what `view`'s table says when its filters hide every row; "" while it doesn't."""
        ...

    async def add_filter(
        self, view: View, header: str, text: str, *, is_pattern: bool = False
    ) -> str:
        """Type a filter of the column `header` in the bar of `view`'s table, then Enter.

        In its editor, opened first unless it already is. With its toggle on, the text is a
        regular expression (`is_pattern`). Get why the bar refuses the text, which leaves the
        editor open, or "" once it's added.
        """
        ...

    def filter_chips(self, view: View) -> list[str]:
        """Read the text of each filter that the bar of `view`'s table shows."""
        ...

    async def open_filter(self, view: View, chip: str) -> tuple[str, bool]:
        """Click the filter whose text is `chip`, in the bar of `view`'s table.

        Get the text that its editor shows, and whether its toggle shows a regular expression.
        """
        ...

    async def remove_filter(self, view: View, chip: str) -> None:
        """Click the button that removes the filter whose text is `chip`."""
        ...

    async def clear_filters(self, view: View) -> None:
        """Click the button that removes all the filters of `view`'s table: shown from two."""
        ...

    async def edit_opens(self, view: View, position: int, column: int) -> bool:
        """Double-click a cell of `view`'s table: tell whether it can be typed in.

        Then leave it as it was, with Escape.
        """
        ...

    async def check_cell(self, view: View, position: int, column: int) -> None:
        """Click the check box of a cell of `view`'s table."""
        ...

    def checked_cells(self, view: View, column: int) -> list[bool]:
        """Read whether each check box of a column of `view`'s table shows checked."""
        ...

    async def check_column(self, view: View, column: int) -> None:
        """Click the check box in the header of a column of `view`'s table."""
        ...

    def checked_column(self, view: View, column: int) -> Optional[bool]:
        """Read whether the box in a column's header shows checked, not, or partly (None)."""
        ...

    async def pick_cell(self, view: View, position: int, column: int, text: str) -> None:
        """Pick `text` in the drop-down list of a cell of `view`'s table."""
        ...

    async def expand_row(self, view: View, position: int) -> None:
        """Click the arrow of a row of `view`'s table, which shows or hides its detail."""
        ...

    def expanded_arrows(self, view: View) -> list[Optional[bool]]:
        """Read each row's arrow: whether it shows its detail as open, None without an arrow."""
        ...

    def is_detail_shown(self, view: View, detail: View) -> bool:
        """Tell whether `view`'s table shows `detail`, the view of a row's detail."""
        ...

    async def copy_rows(self, view: View) -> str:
        """Copy the rows selected in `view`'s large table, by Ctrl+C: get the text copied."""
        ...

    async def type_cell(self, view: View, position: int, column: int, text: str) -> None:
        """Type `text` over the text of a cell of `view`'s table, then Enter.

        The cell at `position` among the rows shown, in `column`, an editable one. The row's
        first cell is a plain one, which a click selects.
        """
        ...
