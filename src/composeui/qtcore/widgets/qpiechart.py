"""A pie chart: its title over its slices, painted, and their legend beside them."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional, cast

from qtpy.QtCore import QEvent, QPointF, QRectF, QSize, Qt
from qtpy.QtCore import Signal as QtSignal
from qtpy.QtGui import QAction, QColor, QPainter, QPainterPath, QPalette, QPen
from qtpy.QtWidgets import QSizePolicy, QToolTip, QVBoxLayout, QWidget
from typing_extensions import override

from composeui.core import chartimage
from composeui.core.chartcolors import slice_color
from composeui.core.view import PieChartView
from composeui.qtcore.widgets.qcharttoolbar import QChartToolbar
from composeui.qtcore.widgets.qplaintext import plain_label, plain_tool_tip

if TYPE_CHECKING:
    from qtpy.QtGui import QHelpEvent, QPaintEvent

    from composeui.core.view import DrawnSlice

#: the lightness (of 255) under which a background is dark
_DARK_LIGHTNESS = 128
#: the size the pie asks of its layout, in text lines: a pie and its legend beside it
_SIZE_LINES = (30, 16)
#: a legend's swatch and the gaps beside it, in text lines
_SWATCH_LINES = 0.8
_GAP_LINES = 0.5


class QPieArea(QWidget):
    """The slices of a pie, painted clockwise from the top, and their legend at the right.

    Hovering a slice shows its name, value and share.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.drawn: list[DrawnSlice] = []
        self.hole = 0.0
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_slices(self, drawn: list[DrawnSlice], hole: float) -> None:
        self.drawn, self.hole = drawn, hole
        self.updateGeometry()
        self.update()

    def legend_texts(self) -> list[str]:
        """Get the legend's lines, a slice's each, as "Rent: 1200 (40%)"."""
        return [f"{drawn.name}: {drawn.text}" for drawn in self.drawn]

    def _legend_width(self) -> float:
        metrics = self.fontMetrics()
        line = metrics.height()
        widest = max((metrics.horizontalAdvance(text) for text in self.legend_texts()), default=0)
        return line * (_SWATCH_LINES + 2 * _GAP_LINES) + widest

    def pie_rect(self) -> QRectF:
        """Get the pie's square, as tall as the widget or as the room the legend leaves.

        The pie and its legend are centered, a pixel inside the widget for the pie's edge.
        """
        legend = self._legend_width()
        side = max(min(self.height() - 2.0, self.width() - legend - 2.0), 0.0)
        return QRectF((self.width() - side - legend) / 2, (self.height() - side) / 2, side, side)

    def slice_at(self, position: QPointF) -> Optional[DrawnSlice]:
        """Get the slice at a point of the widget; None off the pie or in its hole."""
        pie = self.pie_rect()
        if pie.width() == 0:
            return None
        radius = pie.width() / 2
        x = (position.x() - pie.center().x()) / radius
        y = (pie.center().y() - position.y()) / radius
        return PieChartView.slice_at(self.drawn, x, y, self.hole)

    @override
    def sizeHint(self) -> QSize:
        line = self.fontMetrics().height()
        return QSize(line * _SIZE_LINES[0], line * _SIZE_LINES[1])

    @override
    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.ToolTip:
            help_event = cast("QHelpEvent", event)
            drawn = self.slice_at(QPointF(help_event.pos()))
            if drawn is None:
                QToolTip.hideText()
                event.ignore()
            else:
                QToolTip.showText(
                    help_event.globalPos(), plain_tool_tip(f"{drawn.name}: {drawn.text}"), self
                )
            return True
        return super().event(event)

    def _is_dark(self) -> bool:
        return bool(self.palette().color(QPalette.ColorRole.Window).lightness() < _DARK_LIGHTNESS)

    @override
    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        is_dark = self._is_dark()
        # a line of the background between neighbouring slices
        painter.setPen(QPen(self.palette().color(QPalette.ColorRole.Window), 1))
        pie = self.pie_rect()
        for drawn in self.drawn:
            painter.setBrush(QColor(slice_color(drawn, is_dark=is_dark)))
            painter.drawPath(_slice_path(pie, drawn, self.hole))
        line = self.fontMetrics().height()
        swatch = line * _SWATCH_LINES
        left = pie.right() + line * _GAP_LINES
        top = (self.height() - line * len(self.drawn)) / 2
        text_pen = self.palette().color(QPalette.ColorRole.WindowText)
        for row, (drawn, text) in enumerate(zip(self.drawn, self.legend_texts())):
            y = top + row * line
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(slice_color(drawn, is_dark=is_dark)))
            painter.drawRect(QRectF(left, y + (line - swatch) / 2, swatch, swatch))
            painter.setPen(text_pen)
            place = QRectF(left + swatch + line * _GAP_LINES, y, self.width(), line)
            painter.drawText(place, Qt.AlignmentFlag.AlignVCenter, text)
        painter.end()


def _slice_path(pie: QRectF, drawn: DrawnSlice, hole: float) -> QPainterPath:
    """Get a slice's outline: from its outer arc back along its hole's, or to the center."""
    # Qt's angles go counterclockwise from the right, in degrees
    start = 90 - drawn.start * 360
    span = -(drawn.end - drawn.start) * 360
    path = QPainterPath()
    path.arcMoveTo(pie, start)
    path.arcTo(pie, start, span)
    if hole == 0:
        path.lineTo(pie.center())
    else:
        inner = QRectF(pie)
        margin = pie.width() * (1 - hole) / 2
        inner.adjust(margin, margin, -margin, -margin)
        path.arcTo(inner, start + span, -span)
    path.closeSubpath()
    return path


class QPieChart(QWidget):
    """A pie chart: its title over its slices and their legend (`QPieArea`).

    Its context menu saves its image, with matplotlib.
    """

    #: the user asked for the chart's image, from its toolbar or its context menu
    save_image_requested = QtSignal()

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.toolbar = QChartToolbar(moves=False, saves=chartimage.is_available())
        self.toolbar.save_requested.connect(self.save_image_requested.emit)
        layout.addWidget(self.toolbar)
        self.title = plain_label()
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title.setVisible(False)
        layout.addWidget(self.title)
        self.area = QPieArea()
        layout.addWidget(self.area)
        self.save_image_action = QAction(self)
        self.save_image_action.triggered.connect(self.save_image_requested.emit)
        if chartimage.is_available():  # matplotlib draws the image
            self.setContextMenuPolicy(Qt.ContextMenuPolicy.ActionsContextMenu)
            self.addAction(self.save_image_action)

    def show_toolbar(self, *, shown: bool) -> None:
        """Show the toolbar, unless it has no button: matplotlib draws the image."""
        self.toolbar.setVisible(shown and chartimage.is_available())

    def set_title(self, title: str) -> None:
        """Show `title` over the pie; an empty one hides it."""
        self.title.setText(title)
        self.title.setVisible(title != "")
