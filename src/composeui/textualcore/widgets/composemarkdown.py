"""Markdown that scrolls its text under a most height, with the keys of a scrolling container."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from textual.containers import ScrollableContainer
from textual.widgets import Markdown

if TYPE_CHECKING:
    from textual.binding import BindingType


class ComposeMarkdown(Markdown):
    """A `Markdown`, as tall as its text, or no taller than its most lines (`set_most_lines`).

    Capped, it scrolls the rest of its text, and takes the focus, so that the keys of a
    scrolling container scroll it.
    """

    BINDINGS: ClassVar[list[BindingType]] = [*ScrollableContainer.BINDINGS]

    def set_most_lines(self, lines: int | None) -> None:
        """Show `lines` lines of the text at most, and scroll the rest; None: all of it."""
        self.styles.max_height = lines
        self.styles.overflow_y = "hidden" if lines is None else "auto"
        self.can_focus = lines is not None
