"""Markdown that scrolls its text under a most height, with the keys of a scrolling container."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from markdown_it import MarkdownIt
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

    def __init__(self) -> None:
        super().__init__(parser_factory=_make_parser)

    def set_most_lines(self, lines: int | None) -> None:
        """Show `lines` lines of the text at most, and scroll the rest; None: all of it."""
        self.styles.max_height = lines
        self.styles.overflow_y = "hidden" if lines is None else "auto"
        self.can_focus = lines is not None


def _make_parser() -> MarkdownIt:
    """Make the parser that Textual uses, except that it reads raw HTML as text.

    Textual shows none of the tags that its own parser finds: `Vec<int>` would show as `Vec`.
    """
    return MarkdownIt("gfm-like", {"html": False})
