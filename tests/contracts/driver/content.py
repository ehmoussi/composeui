"""The status bar and the logs: what a driver does to them, as the user does."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from composeui.core.view import MainView, View


#: the keys of the views that these actions work
VIEWS = frozenset({"log", "status_bar", "status_zones"})


class ContentDriver(Protocol):
    def status_message(self, view: View) -> str:
        """Read the message that `view`, a status bar, shows; "" for none."""
        ...

    def status_zones(self, view: MainView) -> list[str]:
        """Read the zones shown in `view`'s status bar: a text, or a progress bar's value."""
        ...

    def log_text(self, view: View) -> str:
        """Read the message that `view`, a log, shows; "" for none."""
        ...
