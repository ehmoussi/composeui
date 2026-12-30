"""The status bar and the logs, on Qt."""

from __future__ import annotations

from typing import TYPE_CHECKING

from qtpy.QtWidgets import (
    QLabel,
    QProgressBar,
    QStatusBar,
)

from tests.contracts.driver import check_worked
from tests.contracts.qtdriver.base import QtBase, _label, _widget
from tests.contracts.support import status_groups

if TYPE_CHECKING:
    from composeui.core.view import MainView, View


class QtContent(QtBase):
    def status_message(self, view: View) -> str:
        bar = _widget(view)
        assert isinstance(bar, QStatusBar)
        return bar.currentMessage()

    def status_zones(self, view: MainView) -> list[str]:
        for group in status_groups(view):
            check_worked(group)
        bar = _widget(view.status_bar)
        zones = [
            (label.x(), label.text()) for label in bar.findChildren(QLabel) if label.isVisible()
        ]
        zones += [
            (progress.x(), str(progress.value()))
            for progress in bar.findChildren(QProgressBar)
            if progress.isVisible()
        ]
        return [shown for _x, shown in sorted(zones)]

    def log_text(self, view: View) -> str:
        return _label(view).text()
