from __future__ import annotations

import functools
import time
from typing import TYPE_CHECKING, Final

from qtpy.QtCore import QEvent, QObject, QPoint, Qt, QTimer
from qtpy.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from typing_extensions import override

from composeui.core.view import NodeMark
from composeui.qtcore.theme import theme_color

if TYPE_CHECKING:
    from collections.abc import Callable

    from qtpy.QtWidgets import QWidget

#: a `NodeMark`'s color, as a log's warning and error are colored: in the theme, and without
#: one; a queued mark's gray in both
_MARK_COLORS: Final = {
    NodeMark.DONE: ("success", "green"),
    NodeMark.WARNING: ("warning", "orange"),
    NodeMark.ERROR: ("error", "red"),
    NodeMark.RUNNING: ("info", "royalblue"),
    NodeMark.QUEUED: (None, "gray"),
}
#: how long a running mark shows each turn of its circle, in milliseconds
_FRAME_MS: Final = 100
#: the turns of a running mark's circle, each 30 degrees further
_FRAMES: Final = 12


def running_frame() -> int:
    """Get the turn that a running mark shows now: every running mark shows the same."""
    return int(time.monotonic() * 1000 / _FRAME_MS) % _FRAMES


def mark_icon(mark: NodeMark, frame: int = 0) -> QIcon:
    """Draw `mark` in a circle, as the web's icons are: a check, a "!", a cross or a clock.

    A running mark is an open circle, turned by `frame` (see `running_frame`).
    """
    name, plain = _MARK_COLORS[mark]
    return _drawn_mark(mark, frame, plain if name is None else theme_color(name, plain))


@functools.cache
def _drawn_mark(mark: NodeMark, frame: int, color: str) -> QIcon:
    """Draw `mark` in `color`: once for each, as a tree may show many."""
    size = 32  # scaled down sharp, on a high-density screen too
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(color), 3)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    if mark is NodeMark.RUNNING:
        # Qt's angles in 16ths of a degree, counterclockwise: the gap turns clockwise
        start = (90 - frame * 360 // _FRAMES) * 16
        painter.drawArc(3, 3, 26, 26, start, 270 * 16)
        painter.end()
        return QIcon(pixmap)
    painter.drawEllipse(3, 3, 26, 26)
    if mark is NodeMark.DONE:
        painter.drawPolyline([QPoint(10, 16), QPoint(14, 20), QPoint(22, 12)])
    elif mark is NodeMark.WARNING:
        painter.drawLine(16, 10, 16, 17)
        painter.drawPoint(16, 22)
    elif mark is NodeMark.QUEUED:
        painter.drawLine(16, 16, 16, 9)
        painter.drawLine(16, 16, 21, 19)
    else:
        painter.drawLine(11, 11, 21, 21)
        painter.drawLine(21, 11, 11, 21)
    painter.end()
    return QIcon(pixmap)


class QMarkAnimation(QObject):
    """Turn the running marks of a widget while it shows, calling `set_running`'s step.

    The step redraws the marks on each turn. The timer runs only while there is a step
    and the widget shows, so a hidden page or a tab behind another costs nothing.
    """

    def __init__(self, widget: QWidget) -> None:
        super().__init__(widget)
        self._widget = widget
        self._step: Callable[[], None] | None = None
        self._timer = QTimer(self)
        self._timer.setInterval(_FRAME_MS)
        self._timer.timeout.connect(self._turn)
        widget.installEventFilter(self)

    def set_running(self, step: Callable[[], None] | None) -> None:
        """Turn the widget's running marks with `step`, shown or not; None without any."""
        self._step = step
        self._update()

    def _turn(self) -> None:
        # the timer stops as the step goes
        assert self._step is not None
        self._step()

    def _update(self) -> None:
        if self._step is not None and self._widget.isVisible():
            # started again if running: a restyled table draws its marks' turn anyway
            self._timer.start()
        else:
            self._timer.stop()

    @override
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self._widget and event.type() in (QEvent.Type.Show, QEvent.Type.Hide):
            self._update()
        return False
