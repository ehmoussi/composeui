from __future__ import annotations

from typing import TYPE_CHECKING

from textual.containers import Vertical
from textual.widgets import Label
from typing_extensions import override

if TYPE_CHECKING:
    from textual.app import ComposeResult


class ComposeMetric(Vertical):
    """A metric: its label, its value in bold, then its change as a badge.

    A terminal has one font size; the value stands out by its weight alone.
    """

    DEFAULT_CSS = """
    ComposeMetric {
        height: auto;
        width: 1fr;
    }
    ComposeMetric > .metric--label {
        color: $text-muted;
    }
    ComposeMetric > .metric--value {
        text-style: bold;
    }
    ComposeMetric > .metric--badge {
        padding: 0 1;
        background: $surface-lighten-1;
        &.-good {
            color: $text-success;
            background: $success-muted;
        }
        &.-bad {
            color: $text-error;
            background: $error-muted;
        }
    }
    """

    def __init__(self) -> None:
        super().__init__()
        self.label = Label(classes="metric--label", markup=False)
        self.value = Label(classes="metric--value", markup=False)
        self.badge = Label(classes="metric--badge", markup=False)
        self.badge.display = False

    @override
    def compose(self) -> ComposeResult:
        yield self.label
        yield self.value
        yield self.badge

    def set_delta(self, badge: str, sign: int) -> None:
        """Show `badge`, green for a `sign` of 1, red for -1, gray for 0; an empty one hides it."""
        self.badge.update(badge)
        self.badge.display = badge != ""
        self.badge.set_class(sign > 0, "-good")
        self.badge.set_class(sign < 0, "-bad")
