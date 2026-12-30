"""A check box drawn as a switch, which Qt's widgets don't have."""

from __future__ import annotations

from typing import TYPE_CHECKING

from qtpy.QtCore import QRect, QRectF, QSize, Qt
from qtpy.QtGui import QPainter, QPalette
from qtpy.QtWidgets import QCheckBox, QStyle, QStyleOptionFocusRect
from typing_extensions import override

from composeui.qtcore.widgets.qplaintext import TITLE_FLAGS

if TYPE_CHECKING:
    from qtpy.QtCore import QPoint
    from qtpy.QtGui import QPaintEvent


class QSwitch(QCheckBox):
    """A `QCheckBox` painted as a track with a knob, then its text.

    The track and the knob take their colors from the palette: the highlight while on. The
    box's text, keys, signals and accessibility stay a `QCheckBox`'s.
    """

    def _track(self) -> QRectF:
        """Get the track's rectangle: as tall as a line of text, twice as wide."""
        height = self.fontMetrics().height()
        return QRectF(0, (self.height() - height) / 2, 2 * height, height)

    def _spacing(self) -> int:
        return self.style().pixelMetric(QStyle.PixelMetric.PM_CheckBoxLabelSpacing, None, self)

    @override
    def sizeHint(self) -> QSize:
        metrics = self.fontMetrics()
        height = metrics.height()
        text = metrics.size(Qt.TextFlag.TextShowMnemonic, self.text())
        width = 2 * height + self._spacing() + text.width()
        # a little room for the focus frame around it
        return QSize(width + 2, height + 4)

    @override
    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    @override
    def hitButton(self, pos: QPoint) -> bool:
        # the whole widget, its text included, as a check box's text is
        return self.rect().contains(pos)

    @override
    def paintEvent(self, event: QPaintEvent) -> None:
        palette = self.palette()
        group = QPalette.ColorGroup.Active if self.isEnabled() else QPalette.ColorGroup.Disabled
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        track = self._track()
        radius = track.height() / 2
        is_on = self.isChecked()
        on_off = QPalette.ColorRole.Highlight if is_on else QPalette.ColorRole.Mid
        painter.setBrush(palette.color(group, on_off))
        painter.drawRoundedRect(track, radius, radius)
        margin = 2.0
        diameter = track.height() - 2 * margin
        left = track.right() - margin - diameter if is_on else track.left() + margin
        painter.setBrush(palette.color(group, QPalette.ColorRole.Base))
        painter.drawEllipse(QRectF(left, track.top() + margin, diameter, diameter))
        start = int(track.right()) + self._spacing()
        self.style().drawItemText(
            painter,
            QRect(start, 0, self.width() - start, self.height()),
            TITLE_FLAGS,
            palette,
            self.isEnabled(),
            self.text(),
            QPalette.ColorRole.WindowText,
        )
        if self.hasFocus():
            # around the track and the text: a switch may have no text
            focus = QStyleOptionFocusRect()
            focus.initFrom(self)
            self.style().drawPrimitive(
                QStyle.PrimitiveElement.PE_FrameFocusRect, focus, painter, self
            )
        painter.end()
