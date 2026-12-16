"""A widget that its key `f` enlarges to the whole screen, and puts back (`EnlargeMixin`)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar, Protocol

from textual.actions import SkipAction
from textual.binding import Binding
from textual.widget import Widget
from typing_extensions import override

if TYPE_CHECKING:
    from textual.binding import BindingsMap, BindingType
    from textual.screen import Screen

#: the key enlarging the widget that has the focus, or one around it, and putting it back
ENLARGE_KEY = "f"


class Grow(Protocol):
    """Give a widget all the rows it gets (`grows`), or its own height again."""

    def __call__(self, *, grows: bool) -> None: ...


class Enlargeable(Widget):
    """A widget that Textual can maximize: its key `f` enlarges it over the whole screen.

    The same key, or Escape, puts it back: Textual hides the other widgets meanwhile, without
    moving them. Escape goes first to what the widget holds, e.g. a search with text
    (`takes_escape`). The key shows in the footer, by what it does now, once
    `set_can_enlarge` allows it. Taken away while enlarged, the widget puts itself back:
    Textual would keep drawing it. `grow` gives a widget with a height of its own all the
    rows it gets while enlarged, then its own height again.
    """

    DEFAULT_CSS = """
    Enlargeable.-maximized {
        width: 1fr;
        height: 1fr;
        max-height: 100%;
    }
    """
    BINDINGS: ClassVar[list[BindingType]] = [Binding("escape", "restore", show=False)]

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._can_enlarge = False
        self._enlarge_texts = ("", "")
        self._grow: Grow | None = None
        #: whether it was enlarged when the screen last changed which widget is
        self._was_maximized = False
        self._mounted_screen: Screen[object] | None = None

    @property
    @override
    def allow_maximize(self) -> bool:
        return self._can_enlarge

    def set_can_enlarge(self, *, shown: bool, grow: Grow) -> None:
        """Let the key enlarge the widget (`shown`), or no longer, which puts it back."""
        self._can_enlarge = shown
        self._grow = grow
        if not shown and self.is_maximized:
            self.screen.minimize()
        self._show_enlarge_key()

    def set_enlarge_text(self, text: str) -> None:
        """Name the key by what it does while the widget is in its place."""
        self._enlarge_texts = (text, self._enlarge_texts[1])
        self._show_enlarge_key()

    def set_restore_text(self, text: str) -> None:
        """Name the key by what it does while the widget is enlarged."""
        self._enlarge_texts = (self._enlarge_texts[0], text)
        self._show_enlarge_key()

    def action_toggle_enlarge(self) -> None:
        if self.is_maximized:
            self.screen.minimize()
        else:
            self.screen.maximize(self, container=False)

    def action_restore(self) -> None:
        """Put the widget back: Escape, once nothing in it took the key."""
        if not self.is_maximized:
            raise SkipAction
        self.screen.minimize()

    def on_mount(self) -> None:
        self._mounted_screen = self.screen
        self.watch(self.screen, "maximized", self._on_maximized, init=False)

    def on_unmount(self) -> None:
        # already out of its screen, which it can't find any more
        if self._mounted_screen is not None and self._mounted_screen.maximized is self:
            self._mounted_screen.minimize()

    def _on_maximized(self) -> None:
        is_maximized = self.is_maximized
        if is_maximized != self._was_maximized and self._grow is not None:
            self._grow(grows=is_maximized)
        self._was_maximized = is_maximized
        self._show_enlarge_key()

    def _show_enlarge_key(self) -> None:
        bindings: BindingsMap = self._bindings
        bindings.key_to_bindings.pop(ENLARGE_KEY, None)
        if self._can_enlarge:
            enlarge, restore = self._enlarge_texts
            text = restore if self.is_maximized else enlarge
            bindings.bind(ENLARGE_KEY, "toggle_enlarge", text)
        self.refresh_bindings()


def takes_escape(screen: Screen[object]) -> bool:
    """Tell whether Escape has a use in the widget that `screen` enlarges, before it goes back."""
    escape = screen.active_bindings.get("escape")
    enlarged = screen.maximized
    return (
        escape is not None and enlarged is not None and enlarged in escape.node.ancestors_with_self
    )


def put_back_inside(widget: Widget) -> None:
    """Put back the widget enlarged in `widget`, if any, as `widget` is hidden or switched.

    Textual draws an enlarged widget whatever its parents show, e.g. another page.
    """
    if not widget.is_attached:
        return
    screen = widget.screen
    enlarged = screen.maximized
    if enlarged is not None and (enlarged is widget or widget in enlarged.ancestors):
        screen.minimize()
