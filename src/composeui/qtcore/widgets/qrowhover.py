"""The row under the pointer of a table whose click opens a row, tinted."""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable, Optional

from qtpy.QtCore import QEvent, QObject, QPoint, QRect
from qtpy.QtGui import QColor, QMouseEvent, QPainter, QPalette
from typing_extensions import override

if TYPE_CHECKING:
    from qtpy.QtWidgets import QTableView

#: the hover's share of the highlight color: the row's own look shows through
_HOVER_ALPHA = 40


class QRowHover(QObject):
    """A tint over the row under the pointer of `table`, while `set_active` says so.

    A hand cursor would say that a click opens the row, but it stays shown on Wayland once
    the table hides under the pointer: the row has a light tint of the highlight color
    instead. The table calls `paint` after painting its rows. The pointer's moves repaint a
    row only when it changes rows. Only the rows that `tints` accepts are tinted: those a
    click acts on. The table calls `follow` when they change.
    """

    def __init__(self, table: QTableView) -> None:
        super().__init__(table)
        self._table = table
        self._is_active = False
        #: where the pointer is in the viewport; None: outside it
        self._position: Optional[QPoint] = None
        #: the row under the pointer, -1 for none or one not tinted
        self.row = -1
        #: whether a row is tinted under the pointer
        self.tints: Callable[[int], bool] = _every_row
        # the rows move under a pointer that stays still
        table.verticalScrollBar().valueChanged.connect(self.follow)

    def set_active(self, *, is_active: bool) -> None:
        if is_active == self._is_active:
            return
        self._is_active = is_active
        viewport = self._table.viewport()
        # the viewport's events pass through Python only while a click opens rows
        if is_active:
            viewport.installEventFilter(self)
        else:
            viewport.removeEventFilter(self)
            self._position = None  # seen last while active: no longer followed
        # the moves without a button come only while the table asks for them
        viewport.setMouseTracking(is_active)
        self.follow()

    @override
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if isinstance(event, QMouseEvent) and event.type() == QEvent.Type.MouseMove:
            self._position = event.position().toPoint()
            self.follow()
        elif event.type() == QEvent.Type.Leave:
            self._position = None
            self.follow()
        return False

    def follow(self) -> None:
        """Tint the row under the pointer, if `tints` accepts it, and no other."""
        row = -1
        if self._position is not None:
            row = self._table.rowAt(self._position.y())
            if row >= 0 and not self.tints(row):
                row = -1
        if row != self.row:
            self._repaint(self.row)
            self.row = row
            self._repaint(row)

    def _rect(self, row: int) -> QRect:
        viewport = self._table.viewport()
        return QRect(
            0, self._table.rowViewportPosition(row), viewport.width(), self._table.rowHeight(row)
        )

    def _repaint(self, row: int) -> None:
        if row >= 0:
            self._table.viewport().update(self._rect(row))

    def paint(self) -> None:
        """Tint the row under the pointer, over the rows the table painted."""
        if self.row < 0:
            return
        color = QColor(self._table.palette().color(QPalette.ColorRole.Highlight))
        color.setAlpha(_HOVER_ALPHA)
        painter = QPainter(self._table.viewport())
        try:
            painter.fillRect(self._rect(self.row), color)
        finally:
            painter.end()


def _every_row(_row: int) -> bool:
    return True
