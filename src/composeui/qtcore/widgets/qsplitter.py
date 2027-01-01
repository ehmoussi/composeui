from __future__ import annotations

from typing import TYPE_CHECKING

from qtpy.QtCore import Qt
from qtpy.QtCore import Signal as QtSignal
from qtpy.QtGui import QPainter, QPalette
from qtpy.QtWidgets import QSizePolicy, QSplitter, QSplitterHandle
from typing_extensions import override

if TYPE_CHECKING:
    from qtpy.QtGui import QKeyEvent, QMouseEvent, QPaintEvent

#: pixels an arrow key moves a focused handle by, as on the web
KEY_STEP = 16


class QSplitterBorder(QSplitterHandle):
    """A splitter's handle the keyboard reaches too: the arrow keys move it once focused.

    Qt's own handles take no focus, so only the mouse moves them.
    """

    def __init__(self, orientation: Qt.Orientation, parent: QComposeSplitter) -> None:
        super().__init__(orientation, parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    @override
    def keyPressEvent(self, event: QKeyEvent) -> None:
        if self.orientation() == Qt.Orientation.Vertical:
            steps = {Qt.Key.Key_Up: -KEY_STEP, Qt.Key.Key_Down: KEY_STEP}
            position = self.y()
        else:
            steps = {Qt.Key.Key_Left: -KEY_STEP, Qt.Key.Key_Right: KEY_STEP}
            position = self.x()
        step = steps.get(Qt.Key(event.key()))
        if step is None:
            super().keyPressEvent(event)
            return
        self.moveSplitter(position + step)
        self._splitter().moved_by_key.emit(self, step)

    def furthest_sizes(self, step: int) -> list[int]:
        """Get the panes' sizes with this handle as far as it goes the way of `step`.

        Up to the minimum of the pane beside it: Qt would push the panes past that one too.
        """
        splitter = self._splitter()
        sizes = splitter.sizes()
        after = splitter.indexOf(self)
        before = max(index for index in range(after) if sizes[index] > 0)  # 0: hidden
        is_across = self.orientation() == Qt.Orientation.Vertical
        # from right to left, the pane before a handle is on its right
        is_mirrored = not is_across and splitter.isRightToLeft()
        longer, shorter = (before, after) if (step > 0) != is_mirrored else (after, before)
        pane = splitter.widget(shorter)
        assert pane is not None
        minimum = pane.minimumSizeHint().expandedTo(pane.minimumSize())
        pixels = max(sizes[shorter] - (minimum.height() if is_across else minimum.width()), 0)
        sizes[longer] += pixels
        sizes[shorter] -= pixels
        return sizes

    @override
    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton:
            self._splitter().moved_by_user.emit()

    @override
    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        if self.hasFocus():  # Qt's style draws no focus on a handle
            painter = QPainter(self)
            painter.fillRect(self.rect(), self.palette().color(QPalette.ColorRole.Highlight))

    def _splitter(self) -> QComposeSplitter:
        splitter = self.splitter()
        assert isinstance(splitter, QComposeSplitter)
        return splitter


class QComposeSplitter(QSplitter):
    """A splitter whose handles the keyboard moves too, telling once the user moved one.

    `moved_by_user` reports the end of a drag, rather than each step of it as
    `splitterMoved` does, and `moved_by_key` a key's move; never a change of `setSizes`.
    """

    #: the user dropped a handle they dragged
    moved_by_user = QtSignal()
    #: the user moved this handle with a key, by these pixels
    moved_by_key = QtSignal(QSplitterHandle, int)

    def __init__(self, orientation: Qt.Orientation) -> None:
        super().__init__(orientation)
        # its panes are as tall as it: it takes a column's height to spare, as a view
        # scrolling within itself does
        policy = self.sizePolicy()
        policy.setVerticalPolicy(QSizePolicy.Policy.Expanding)
        self.setSizePolicy(policy)

    @override
    def createHandle(self) -> QSplitterHandle:
        return QSplitterBorder(self.orientation(), self)
