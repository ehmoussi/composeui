from __future__ import annotations

from qtpy.QtCore import QEvent, Qt
from qtpy.QtGui import QKeyEvent
from qtpy.QtWidgets import QMenu
from typing_extensions import override


class QActionMenu(QMenu):
    """A menu that Escape closes, also while it is disabled: Qt then ignores its keys."""

    @override
    def event(self, event: QEvent) -> bool:
        if (
            not self.isEnabled()
            and isinstance(event, QKeyEvent)
            and event.type() == QEvent.Type.KeyPress
            and event.key() == Qt.Key.Key_Escape
        ):
            self.close()
            return True
        return super().event(event)
