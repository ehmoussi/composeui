"""The width of Textual's check boxes and radio buttons whose text is empty.

Textual draws a space on each side of the text, and the focus on them, also when the text is
empty. But then it leaves no room for them: it cuts the button, and doesn't show the focus.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from textual.widgets import Checkbox
from typing_extensions import override

if TYPE_CHECKING:
    from textual.content import Content
    from textual.geometry import Size


def missing_width(label: Content) -> int:
    """Get the width of the spaces that Textual draws but doesn't count."""
    return 0 if label else 2


class WholeCheckbox(Checkbox):
    """A `Checkbox` as wide as what it draws."""

    @override
    def get_content_width(self, container: Size, viewport: Size) -> int:
        return super().get_content_width(container, viewport) + missing_width(self.label)
