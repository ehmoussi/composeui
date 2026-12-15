"""The view of a pyqtgraph plot, whose double click fits the data again."""

from __future__ import annotations

from typing import Any

import pyqtgraph as pg
from qtpy.QtCore import Qt
from typing_extensions import override


class QPlotBox(pg.ViewBox):  # type: ignore[misc,no-any-unimported]
    """A plot's view: a double click on it, or its menu's View All, undoes the user's zoom."""

    @override
    def autoRange(self, *_args: object, **_options: object) -> None:
        """Fit the data, all of it, and each change of it from then on: the menu's View All.

        pyqtgraph's own fits only the part that the zoom leaves drawn (`setClipToView`), and
        stays there as the data changes.
        """
        self.enableAutoRange()

    @override
    def mouseClickEvent(self, event: Any) -> None:
        if event.button() == Qt.MouseButton.LeftButton and event.double():
            event.accept()
            self.enableAutoRange()
            return
        super().mouseClickEvent(event)
