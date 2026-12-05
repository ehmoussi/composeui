"""A notification bar, bordered and colored by its kind in the app's theme."""

from __future__ import annotations

from typing import ClassVar

from textual.containers import Horizontal

from composeui.core.view import LogType


class ComposeNotificationBar(Horizontal):
    """A bordered line of a message, its ``-message`` child, and a close button."""

    # an error in its theme's color, as a log's
    DEFAULT_CSS: ClassVar[str] = """
    ComposeNotificationBar {
        height: auto;
        border: round gray;
        &.-error { border: round $error; & > .-message { color: $text-error; } }
        &.-warning { border: round $warning; & > .-message { color: $text-warning; } }
    }
    """

    def show_kind(self, kind: LogType) -> None:
        """Take the look of `kind`, in place of the last one."""
        for member in LogType:
            self.set_class(member is kind, f"-{member.name.lower()}")
