"""The status bar and the logs, on Textual."""

from __future__ import annotations

from typing import TYPE_CHECKING

from textual.widgets import (
    ProgressBar,
)

from composeui.textualcore.widgets.composestatusbar import ComposeStatusBar
from tests.contracts.driver import check_worked
from tests.contracts.support import status_groups
from tests.contracts.textualdriver.base import TextualBase, _widget

if TYPE_CHECKING:
    from composeui.core.view import MainView, View


class TextualContent(TextualBase):
    def status_message(self, view: View) -> str:
        bar = _widget(view)
        assert isinstance(bar, ComposeStatusBar)
        return str(bar.message.render())

    def status_zones(self, view: MainView) -> list[str]:
        for group in status_groups(view):
            check_worked(group)
        bar = _widget(view.status_bar)
        # no width: hidden, or in a group hidden
        zones = [zone for zone in bar.query("ComposeLabel, ProgressBar") if zone.region.width > 0]
        return [
            f"{zone.progress:.0f}" if isinstance(zone, ProgressBar) else str(zone.render())
            for zone in sorted(zones, key=lambda zone: zone.region.x)
        ]

    def log_text(self, view: View) -> str:
        return str(_widget(view).render())
