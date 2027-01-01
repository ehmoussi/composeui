from __future__ import annotations

from textual.containers import Vertical


class ComposeList(Vertical):
    """A list's views one above the other, as tall as they are."""

    DEFAULT_CSS = """
    ComposeList {
        height: auto;
    }
    """
