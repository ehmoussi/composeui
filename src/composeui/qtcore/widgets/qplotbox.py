"""The view of a pyqtgraph plot: its double click fits the data again, and it tells the zoom."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pyqtgraph as pg
from qtpy.QtCore import QPointF, QRectF, Qt, QTimer
from qtpy.QtCore import Signal as QtSignal
from qtpy.QtWidgets import QApplication
from typing_extensions import assert_never, override

from composeui.core.view import DragMode

if TYPE_CHECKING:
    from collections.abc import Sequence

#: how long the mouse rests before the box tells what the user did, in ms: a drag and the
#: wheel change the ranges many times
_SETTLE_TIME = 200
#: a drag past this many pixels across both axes zooms into a rectangle, else along one
#: axis, as on the web (`FLAT_DRAG` in `charts.js`)
_FLAT_DRAG = 20


class QPlotBox(pg.ViewBox):  # type: ignore[misc,no-any-unimported]
    """A plot's view: a double click on it, or its menu's View All, undoes the user's zoom."""

    #: the user zoomed, panned, or went back to all the data, and stopped
    user_changed = QtSignal()
    #: what a drag does changed, also from the context menu: the `DragMode` now
    mode_changed = QtSignal(object)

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

    @property
    def is_zoomed(self) -> bool:
        """Whether an axis keeps a range, rather than fits the data."""
        return any(self.user_range(index) is not None for index in (0, 1))

    def set_drag_mode(self, mode: DragMode) -> None:
        """Set what a drag of the left button does."""
        if mode is DragMode.ZOOM:
            self.setMouseMode(self.RectMode)
        elif mode is DragMode.PAN:
            self.setMouseMode(self.PanMode)
        else:
            assert_never(mode)

    @override
    def setMouseMode(self, mode: int) -> None:
        super().setMouseMode(mode)
        self.mode_changed.emit(DragMode.ZOOM if mode == self.RectMode else DragMode.PAN)

    @override
    def updateScaleBox(self, p1: QPointF, p2: QPointF) -> None:
        """Draw the part that a drag zooms into: all along the axis that a flat one leaves."""
        rect = QRectF(QPointF(p1), QPointF(p2)).normalized()
        along_x, along_y = _dragged_axes(rect.width(), rect.height())
        plot = self.rect()
        if not along_x:
            rect.setLeft(plot.left())
            rect.setRight(plot.right())
        if not along_y:
            rect.setTop(plot.top())
            rect.setBottom(plot.bottom())
        super().updateScaleBox(rect.topLeft(), rect.bottomRight())

    @override
    def showAxRect(self, ax: QRectF, **options: Any) -> None:
        """Zoom into the part that a drag crossed, exactly; along one axis if it was flat."""
        rect = ax.normalized()
        pixel_width, pixel_height = self.viewPixelSize()
        along_x, along_y = _dragged_axes(rect.width() / pixel_width, rect.height() / pixel_height)
        ranges = {}
        if along_x:
            ranges["xRange"] = (rect.left(), rect.right())
        if along_y:
            ranges["yRange"] = (rect.top(), rect.bottom())
        self.setRange(**ranges, padding=0, **options)
        self.sigRangeChangedManually.emit(self.state["mouseEnabled"])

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


def _dragged_axes(width: float, height: float) -> tuple[bool, bool]:
    """Tell which axes a drag over `width` by `height` pixels zooms: x, then y."""
    along_x, along_y = width >= _FLAT_DRAG, height >= _FLAT_DRAG
    if along_x or along_y:
        return along_x, along_y
    return width >= height, width < height
