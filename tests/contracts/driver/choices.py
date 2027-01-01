"""The radio groups, lists and trees: what a driver does to them, as the user does."""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional, Protocol

if TYPE_CHECKING:
    from composeui.core.view import View


#: the keys of the views that these actions work
VIEWS = frozenset({"check_list", "combobox", "multi_combobox", "radio_group", "tree"})


class ChoicesDriver(Protocol):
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

    async def check_all(self, view: View) -> None:
        """Click the check-all box of `view`'s list, opened first in a drop-down list."""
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
