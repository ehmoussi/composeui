"""What a driver does to a backend's widgets, as the user does."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal, NamedTuple, Optional, Protocol

from composeui.core._views.navigation import entries_place
from composeui.core.view import PageNavigation, Router

if TYPE_CHECKING:
    from collections.abc import Callable
    from contextlib import AbstractAsyncContextManager

    from composeui.core.view import MainView, View


def main_router(main_view: Optional[MainView]) -> Router:
    """Get the router of the main pages."""
    assert main_view is not None
    (router,) = [view for view in main_view.children_views if isinstance(view, Router)]
    return router


def main_rows(main_view: Optional[MainView]) -> int:
    """Count the toolbar's rows of the main pages' entries: none with a side list."""
    return 1 if entries_place(main_router(main_view)) is PageNavigation.TOOLBAR else 0


def row_part(row: Any, name: str) -> Any:
    """Get the part `name` of a form row, as a view that a driver works alone."""

    class _Part(NamedTuple):
        renderer: Any

    return _Part(row.renderer.get_renderer(name))


class Driver(Protocol):
    """Shows a main view on one backend and works its fields as the user does."""

    def open(self, main_view: MainView) -> AbstractAsyncContextManager[None]:
        """Render `main_view` and show it until the block ends."""
        ...

    def by_code(self) -> AbstractAsyncContextManager[None]:
        """Make the block's changes as code, then handle what the backend posted for them.

        A widget's report of a change by code can come late, in a message: it comes before
        the test reads what was reported.
        """
        ...

    async def wait_until(self, condition: Callable[[], bool]) -> None:
        """Handle what the backend's threads post until `condition` holds; fail after 10 s.

        For work that another thread hands the main thread, such as a repeating task's run.
        """
        ...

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

    def edits(self, text: str) -> list[str]:
        """Get the texts that typing `text` reports, each once: each key's, or the last one's."""
        ...

    async def toggle(self, view: View) -> None:
        """Check `view`'s box, or uncheck it."""
        ...

    def is_checked(self, view: View) -> bool:
        """Read whether `view`'s box shows checked."""
        ...

    async def slide(self, view: View, end: Literal["start", "end"]) -> None:
        """Move `view`'s handle to the start of the track, or to its end, by key.

        On a range, the key moves the handle on that side.
        """
        ...

    def slider_text(self, view: View) -> str:
        """Read the value that `view`'s slider shows beside its track."""
        ...

    def status_message(self, view: View) -> str:
        """Read the message that `view`, a status bar, shows; "" for none."""
        ...

    def status_zones(self, view: MainView) -> list[str]:
        """Read the zones shown in `view`'s status bar: a text, or a progress bar's value."""
        ...

    def log_text(self, view: View) -> str:
        """Read the message that `view`, a log, shows; "" for none."""
        ...

    async def pick(self, view: View, label: str) -> None:
        """Pick the choice `label` of `view`'s radio buttons or drop-down list.

        A driver that picks by keys moves from the choice that `view` shows. Of a list with
        a search, among the choices that it shows, opened first.
        """
        ...

    def chosen(self, view: View) -> Optional[str]:
        """Read the label of the choice that `view` shows picked, None for none."""
        ...

    async def search(self, view: View, text: str) -> None:
        """Replace the text of `view`'s search field with `text`.

        Of a drop-down list for one choice, in its list, opened first. Of a tree, at once, as
        Enter does: not once the user pauses.
        """
        ...

    async def open_list(self, view: View) -> None:
        """Open the list of `view`, a drop-down list with a search, as the user does."""
        ...

    def listed(self, view: View) -> list[str]:
        """Read the lines of the list of `view`, a drop-down list with a search, open or not."""
        ...

    async def check(self, view: View, label: str) -> None:
        """Check the box of the choice `label` of `view`, or uncheck it.

        Of a drop-down list, in its list, opened first.
        """
        ...

    def checks(self, view: View) -> list[tuple[str, bool]]:
        """Read the choices that `view`'s list shows: each one's label, and if it's checked."""
        ...

    def check_all_state(self, view: View) -> Optional[bool]:
        """Read whether `view`'s check-all box shows checked, unchecked, or partly (None)."""
        ...

    async def select_node(self, view: View, labels: tuple[str, ...]) -> None:
        """Select the node of `view`'s tree down `labels`, from a top-level node."""
        ...

    async def toggle_node(self, view: View, labels: tuple[str, ...]) -> None:
        """Expand the node of `view`'s tree down `labels`, or collapse it, by its arrow."""
        ...

    def selected_node(self, view: View) -> Optional[tuple[str, ...]]:
        """Read the labels down to the node that `view`'s tree shows selected, None for none."""
        ...

    def expanded_nodes(self, view: View) -> list[tuple[str, ...]]:
        """Read the labels down to each node that `view`'s tree shows expanded, in order."""
        ...

    def shown_nodes(self, view: View) -> list[tuple[str, ...]]:
        """Read the labels down to each node that `view`'s tree shows, in order."""
        ...

    def tree_note(self, view: View) -> Optional[str]:
        """Read the line that `view`'s tree shows when its search finds no node, None for none."""
        ...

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

    async def click_link(self, view: View) -> None:
        """Click `view`'s link, as a plain click: no key held."""
        ...

    def crumbs(self, view: View) -> list[tuple[str, bool]]:
        """Read the crumbs that `view`'s breadcrumb shows: each one's text, and if it's a link."""
        ...

    async def click_crumb(self, view: View, text: str) -> None:
        """Click the link of the crumb `text` of `view`'s breadcrumb."""
        ...

    def page_entries(self, router: Router) -> list[str]:
        """Read the entries of `router`'s pages that show, in order, in its toolbar or side list.

        A section's heading is ``"[Section]"``; a page's entry is its title, then its badge,
        if any, after ``"> "`` for the page shown, e.g. ``"> Results 3"``.
        """
        ...

    async def click_page_entry(self, router: Router, title: str) -> None:
        """Click the entry of `router`'s page `title`, as a plain click."""
        ...

    def inner_rows(self) -> list[list[str]]:
        """Read the rows below the main router's entries, of the routers inside the page shown.

        A toolbar's entries, as `page_entries` writes them, or the titles of the breadcrumb,
        each one that opens a list of pages followed by ``" ▾"``.
        """
        ...

    def step_separators(self) -> int:
        """Count the angle quotes between the titles that the inner pages' breadcrumb shows."""
        ...

    async def click_step(self, title: str) -> list[str]:
        """Click the `title` of a page in the breadcrumb.

        Returns the pages of the list that it opens, as `page_entries` writes them, with
        ``" (off)"`` after a disabled one; none for a title without a list.
        """
        ...

    async def pick_step_page(self, title: str) -> None:
        """Pick the page `title` in the list that `click_step` opened."""
        ...

    def tooltip(self, view: View, *, part: Literal["field", "label", "log"] = "field") -> str:
        """Read the tooltip that `view` shows under the pointer; "" for none.

        Of a form row, its `part`'s. Of an action, its toolbar button's.
        """
        ...

    def is_invalid(self, view: View) -> bool:
        """Read whether `view`'s field, outside a form row, shows as invalid."""
        ...

    def row_label(self, view: View) -> Optional[str]:
        """Read the label that `view`, a form row, shows before its field; None for none."""
        ...

    def dialog_buttons(self, view: View) -> list[str]:
        """Read the texts of the answering buttons that `view`'s dialog shows.

        Its rejecting and accepting buttons, not its own: a message's accepting one alone.
        In no order: Qt places them as the platform does.
        """
        ...

    async def press_escape(self, view: View) -> None:
        """Press Escape in `view`'s dialog, open."""
        ...
