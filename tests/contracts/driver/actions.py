"""The buttons, menus, toolbars and ribbons: what a driver does to them, as the user does."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from composeui.core.view import ButtonVariant, ColorScheme, Ribbon, ThemeMenu, View


#: the keys of the views that these actions work
VIEWS = frozenset(
    {
        "action",
        "button",
        "dialog_button",
        "menu",
        "menu_button",
        "ribbon",
        "ribbon_group",
        "ribbon_tab",
        "separator",
        "theme_menu",
        "toolbar",
    }
)

#: an entry that `ActionsDriver.entries` reads: the line between two groups of entries
SEPARATOR = "---"


class ActionsDriver(Protocol):
    def button_text(self, view: View) -> str:
        """Read the text of `view`'s button, then ``" (off)"`` for one that can't be clicked.

        Of a menu button, without the mark of its list.
        """
        ...

    def button_look(self, view: View) -> ButtonVariant:
        """Read how `view`'s button, which can be clicked, stands out."""
        ...

    async def click_button(self, view: View) -> None:
        """Click `view`'s button, maybe one that can't be clicked; not a menu button."""
        ...

    async def entries(self, view: View) -> list[str]:
        """Read the entries of `view`, in order: a menu, a menu button, a toolbar or a ribbon's tab.

        A list is opened, read, then closed; [] when it doesn't open. Each entry is ``"✓ "``
        for one checked, its text, then ``" (off)"`` for one that can't be picked; `SEPARATOR`
        is a line between two entries.

        A terminal has no menu bar: Textual reads the entries of a menu that have a key, from the
        footer, which draws no line and doesn't tell the ones that can't be picked.
        """
        ...

    async def pick_entry(self, view: View, text: str) -> None:
        """Pick the entry `text` of `view` (`entries`), one that can be picked."""
        ...

    async def pick_scheme(self, view: ThemeMenu, scheme: ColorScheme) -> bool:
        """Pick the theme of `scheme`, light or dark, where the backend offers it.

        In `view` on Qt, in the command palette on Textual, in the header on the web. Returns
        whether the app hears of it: on the web, the browser alone keeps the choice.
        """
        ...

    def ribbon_tabs(self, view: Ribbon) -> list[str]:
        """Read the titles of the tabs that `view` shows, then ``" (off)"`` for a disabled one."""
        ...

    async def press_shortcut(self, keys: str) -> None:
        """Press the keys that a backend gives to an action whose shortcut is `keys`.

        ``Ctrl+`` and a letter, which is ``Alt+Shift+`` on the web.
        """
        ...
