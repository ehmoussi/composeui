"""The texts, images, consoles, metrics and messages: what a driver does, as the user does."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, Optional, Protocol

if TYPE_CHECKING:
    from pathlib import Path

    from composeui.core.view import MainView, View


#: the keys of the views that these actions work
VIEWS = frozenset(
    {
        "console",
        "drawing",
        "image",
        "label",
        "log",
        "markdown",
        "metric",
        "notification_bar",
        "progress_bar",
        "status_bar",
        "status_zones",
    }
)


class ContentDriver(Protocol):
    def notification_message(self, view: View) -> str:
        """Read the message that `view`, a notification bar, shows; "" when it takes no room."""
        ...

    async def close_notification(self, view: View) -> None:
        """Click the button that closes the message of `view`, maybe a disabled one."""
        ...

    def status_message(self, view: View) -> str:
        """Read the message that `view`, a status bar, shows; "" for none."""
        ...

    def status_zones(self, view: MainView) -> list[str]:
        """Read the zones shown in `view`'s status bar: a text, or a progress bar's value."""
        ...

    def log_text(self, view: View) -> str:
        """Read the message that `view`, a log, shows; "" for none."""
        ...

    def label_text(self, view: View) -> str:
        """Read the text that `view`, a label, shows."""
        ...

    def markdown_blocks(self, view: View) -> list[tuple[str, str]]:
        """Read the headings, list items and paragraphs that `view`, a Markdown text, shows.

        Each one is its kind, such as "h1", "item" or "text", then its text.
        """
        ...

    def image_text(self, view: View) -> str:
        """Read the text that `view`, an image that can't be drawn, shows in place of a picture."""
        ...

    def drawing_text(self, view: View) -> str:
        """Read the text that describes `view`, a drawing that has one.

        A screen reader reads it, and a terminal shows as much of it as its line holds.
        """
        ...

    def progress(self, view: View) -> Optional[tuple[int, int]]:
        """Read the steps done and the steps in all of `view`'s bar; None for an unknown length."""
        ...

    def metric_texts(self, view: View) -> list[str]:
        """Read the texts that `view`, a metric, shows: its label, its value, then its badge."""
        ...

    def badge_color(self, view: View) -> Literal["green", "red", "gray"]:
        """Read the color of the badge that `view`, a metric, shows."""
        ...

    def console_text(self, view: View) -> str:
        """Read the text that `view`, a console, shows, its lines scrolled out of sight too."""
        ...

    def marked_lines(self, view: View) -> list[str]:
        """Read the lines that `view`, a console, marks across its width."""
        ...

    def styled_parts(self, view: View) -> list[tuple[str, str]]:
        """Read the parts of `view`'s text, a console's, with colors or a style of their own.

        Each one is its text, then its look, such as "#cd3131 on #0dbc79 bold italic underline".
        """
        ...

    async def save_console(self, view: View, folder: Path) -> Path:
        """Save the text of `view`, a console, in `folder`, under the name it offers.

        Returns the file's path.
        """
        ...
