"""The view of a pyqtgraph plot: its double click fits the data again, and it tells the zoom."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pyqtgraph as pg
from qtpy.QtCore import Qt, QTimer
from qtpy.QtCore import Signal as QtSignal
from qtpy.QtWidgets import QApplication
from typing_extensions import override

if TYPE_CHECKING:
    from collections.abc import Sequence

#: how long the mouse rests before the box tells what the user did, in ms: a drag and the
#: wheel change the ranges many times
_SETTLE_TIME = 200


class QPlotBox(pg.ViewBox):  # type: ignore[misc,no-any-unimported]
    """A plot's view: a double click on it, or its menu's View All, undoes the user's zoom."""

    #: the user zoomed, panned, or went back to all the data, and stopped
    user_changed = QtSignal()

    def __init__(self) -> None:
        super().__init__()
        self._settling = QTimer(self)
        self._settling.setSingleShot(True)
        self._settling.setInterval(_SETTLE_TIME)
        self._settling.timeout.connect(self._tell_change)
        # the mouse: pyqtgraph says nothing here of a range that code sets
        self.sigRangeChangedManually.connect(self.note_user_change)
        # the context menu's range of each axis
        for axis in self.menu.ctrl:
            for changed in (
                axis.autoRadio.clicked,
                axis.manualRadio.clicked,
                axis.minText.editingFinished,
                axis.maxText.editingFinished,
            ):
                changed.connect(self.note_user_change)

    def note_user_change(self, *_args: object) -> None:
        """Tell the change once the user stops (`user_changed`)."""
        self._settling.start()

    def _tell_change(self) -> None:
        if QApplication.mouseButtons() != Qt.MouseButton.NoButton:
            self._settling.start()  # the mouse rests in the middle of a drag
            return
        self.user_changed.emit()

    def user_range(self, index: int) -> tuple[float, float] | None:
        """Get the range that an axis (0 the x, 1 the y) keeps; None while it fits the data."""
        if self.autoRangeEnabled()[index] is not False:
            return None
        low, high = self.viewRange()[index]
        return float(low), float(high)

    def show_ranges(self, ranges: Sequence[tuple[float, float] | None]) -> None:
        """Show the app's range of each axis, the x's then the y's; None fits the data.

        A change of the user's not told yet is dropped: the app's comes after it.
        """
        self._settling.stop()
        for index, (name, bounds) in enumerate(zip(("xRange", "yRange"), ranges)):
            if bounds is None:
                self.enableAutoRange(axis=index)
            else:
                self.setRange(**{name: bounds}, padding=0)

    @override
    def autoRange(self, *_args: object, **_options: object) -> None:
        """Fit the data, all of it, and each change of it from then on: the menu's View All.

        pyqtgraph's own fits only the part that the zoom leaves drawn (`setClipToView`), and
        stays there as the data changes.
        """
        self.enableAutoRange()
        self.note_user_change()

    @override
    def mouseClickEvent(self, event: Any) -> None:
        if event.button() == Qt.MouseButton.LeftButton and event.double():
            event.accept()
            self.autoRange()
            return
        super().mouseClickEvent(event)
