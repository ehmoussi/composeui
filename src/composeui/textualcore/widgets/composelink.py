"""A link that the mouse or the keyboard follows, and a breadcrumb of them."""

from __future__ import annotations

import functools
from typing import TYPE_CHECKING, ClassVar

from textual.binding import Binding
from textual.containers import HorizontalGroup
from textual.widgets import Label, Static
from typing_extensions import override

from composeui.core.backend import SignalNoArgs
from composeui.core.signal import Signal

if TYPE_CHECKING:
    from collections.abc import Sequence

    from textual.app import ComposeResult
    from textual.events import Click


class ComposeLink(Static, can_focus=True):
    """Underlined text emitting `clicked` on a click, or on Enter while it has the focus."""

    DEFAULT_CSS: ClassVar[str] = """
    ComposeLink {
        width: auto;
        color: $text-primary;
        text-style: underline;
        &:hover { text-style: bold underline; }
        &:focus { background: $block-cursor-background; color: $block-cursor-foreground; }
        &:disabled { color: $text-disabled; }
    }
    """
    BINDINGS: ClassVar[list[Binding | tuple[str, str] | tuple[str, str, str]]] = [
        Binding("enter", "follow", "Follow", show=False)
    ]

    def __init__(self, text: str = "") -> None:
        super().__init__(text, markup=False)
        self.clicked = SignalNoArgs()

    @override
    async def _on_click(self, event: Click) -> None:
        event.stop()
        self.clicked.emit()

    def action_follow(self) -> None:
        self.clicked.emit()


class ComposeBreadcrumb(HorizontalGroup):
    """The crumbs, a link each but the last, separated by angle quotes."""

    DEFAULT_CSS: ClassVar[str] = """
    ComposeBreadcrumb {
        width: auto;
        & > .-separator { color: $text-muted; }
    }
    """

    def __init__(self) -> None:
        super().__init__()
        self._crumbs: tuple[str, ...] = ()
        #: a crumb was clicked, by its index
        self.clicked: Signal[int] = Signal()

    def show_crumbs(self, crumbs: Sequence[str]) -> None:
        """Show the crumbs of the texts `crumbs`, in place of the last ones."""
        self._crumbs = tuple(crumbs)
        self.refresh(recompose=True)  # before it's mounted, its first `compose` shows them

    @override
    def compose(self) -> ComposeResult:
        for index, text in enumerate(self._crumbs):
            if index > 0:
                yield Label(" \u203a ", classes="-separator")
            if index == len(self._crumbs) - 1:
                yield Label(text, markup=False)
            else:
                link = ComposeLink(text)
                link.clicked.connect(functools.partial(self.clicked.emit, index))
                yield link
