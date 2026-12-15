from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from textual.containers import Horizontal
from textual.widgets import Static
from typing_extensions import override

if TYPE_CHECKING:
    from textual.app import ComposeResult
    from textual.widget import Widget


class ComposeStatusZones(Horizontal):
    """The zones of a status bar, side by side."""

    # the progress bar is half as long as Textual's own: it leaves the message its room
    DEFAULT_CSS: ClassVar[str] = """
    ComposeStatusZones {
        width: auto;
        height: auto;
        & > * { margin-left: 2; }
        & > ProgressBar Bar { width: 16; }
    }
    """


class ComposeStatusBar(Horizontal):
    """A line at the bottom of the screen: a message, then the zones docked on its right."""

    # the message keeps some columns when the zones take the line: they are cut first
    DEFAULT_CSS: ClassVar[str] = """
    ComposeStatusBar {
        dock: bottom;
        height: auto;
        & > .status-bar--message { width: 1fr; min-width: 20; }
        /* beside zones, a message that wraps would move the page as it comes and goes */
        &.-with-zones > .status-bar--message {
            height: 1;
            text-wrap: nowrap;
            text-overflow: ellipsis;
        }
    }
    """

    def __init__(self) -> None:
        super().__init__()
        self.message = Static(markup=False, classes="status-bar--message")
        self._zones: tuple[Widget, ...] = ()

    def dock_zones(self, *zones: Widget) -> None:
        """Show `zones` at the right of the message; before the bar is mounted."""
        self._zones = zones
        self.set_class(len(zones) > 0, "-with-zones")

    @override
    def compose(self) -> ComposeResult:
        yield self.message
        yield from self._zones
