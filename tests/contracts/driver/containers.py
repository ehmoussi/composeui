"""The tabs, expanders, splitters, lists and layouts: what a driver does, as the user does."""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional, Protocol

if TYPE_CHECKING:
    from composeui.core.view import ExpanderView, SplitterView, TabView, View


#: the keys of the views that these actions work
VIEWS = frozenset(
    {
        "expander",
        "grid",
        "horizontal",
        "list",
        "page",
        "splitter",
        "tab_page",
        "tabs",
        "vertical",
    }
)


class ContainersDriver(Protocol):
    def shown_lines(self, view: View) -> list[list[str]]:
        """Read the labels that show in `view`, a container, from top to bottom.

        Each line holds the labels side by side, from left to right. It leaves out what the
        user doesn't see, such as the views of a tab or of a page not shown. Each label is one
        line of text, and each view side by side with others holds one label.
        """
        ...

    def frame_title(self, view: View) -> Optional[str]:
        """Read the title of the frame around `view`, a layout; "" for none, None for no frame."""
        ...

    def tabs(self, view: TabView) -> list[str]:
        """Read the tabs that `view` shows, in order.

        Each one is ``"> "`` for the tab shown, then its title, then its badge, if any, then
        ``" (off)"`` for one that can't be picked, e.g. ``"> Results 3"``.
        """
        ...

    async def click_tab(self, view: TabView, title: str) -> None:
        """Click the tab `title` of `view`, maybe one that can't be picked."""
        ...

    def expander_title(self, view: ExpanderView) -> tuple[str, bool]:
        """Read the title of `view`'s section, and whether its mark says that it is expanded."""
        ...

    async def click_expander(self, view: ExpanderView) -> None:
        """Click the title of `view`'s section, maybe a disabled one."""
        ...

    def pane_shares(self, view: SplitterView) -> list[int]:
        """Read each pane's share of `view`'s length, in percent of the panes shown; 0 if hidden."""
        ...

    async def drag_border(self, view: SplitterView, border: int, percent: int) -> None:
        """Drag a border of `view` by `percent` of the length of its panes, back if negative.

        The border before the pane `border` + 1. By 0, the user presses and releases it.
        """
        ...

    async def press_border(self, view: SplitterView, border: int, step: int) -> None:
        """Press the arrow key that moves a border of `view` by one step, back if `step` is -1."""
        ...
