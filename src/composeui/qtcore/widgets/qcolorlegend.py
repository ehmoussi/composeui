"""A color scale's legend: its title, its colors in a bar, and its ticks under the bar."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from qtpy.QtCore import QPointF, QRectF, QSize, Qt
from qtpy.QtGui import QColor, QLinearGradient, QPainter
from qtpy.QtWidgets import QSizePolicy, QVBoxLayout, QWidget
from typing_extensions import override

from composeui.core.view import ColorLegendView
from composeui.qtcore.widgets.qplaintext import plain_label

if TYPE_CHECKING:
    from qtpy.QtGui import QPaintEvent

    from composeui.core.colorscale import ColorScale

#: the bar's height, in text lines; a tick's line under it, a third of a line
_BAR_LINES = 1.2
_TICK_LINES = 0.35
#: the bar's width at the least, in text lines
_MIN_WIDTH_LINES = 12


class QColorBar(QWidget):
    """A bar of a scale's colors from left to right, its ticks' texts under it.

    `set_scale` gives the scale's stops (`ColorScale.stops`) and the ticks: where each falls,
    from 0 to 1, and its text.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.stops: list[tuple[float, str]] = []
        self.marks: list[tuple[float, str]] = []
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_scale(self, stops: list[tuple[float, str]], marks: list[tuple[float, str]]) -> None:
        self.stops, self.marks = stops, marks
        self.updateGeometry()
        self.update()

    def bar_rect(self) -> QRectF:
        """Get the bar's place: the widget's width, but half a tick's text at each end."""
        line = self.fontMetrics().height()
        margin = max(
            (self.fontMetrics().horizontalAdvance(text) / 2 for _, text in self.marks),
            default=0.0,
        )
        return QRectF(margin, 0, max(self.width() - 2 * margin, 1), line * _BAR_LINES)

    @override
    def sizeHint(self) -> QSize:
        line = self.fontMetrics().height()
        ticks = line * (_TICK_LINES + 1) if len(self.marks) > 0 else 0
        return QSize(line * _MIN_WIDTH_LINES, round(line * _BAR_LINES + ticks))

    @override
    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    @override
    def paintEvent(self, event: QPaintEvent) -> None:
        if len(self.stops) == 0:  # never: a scale has two colors at least
            return  # pragma: no cover
        painter = QPainter(self)
        bar = self.bar_rect()
        # a rectangle per pair of stops: a gradient of Qt keeps one color per place, and two
        # stops at one place make the sharp edge between two bands
        for (start, first), (end, last) in zip(self.stops, self.stops[1:]):
            left, right = (bar.left() + place * bar.width() for place in (start, end))
            gradient = QLinearGradient(left, 0, right, 0)
            gradient.setColorAt(0, QColor(first))
            gradient.setColorAt(1, QColor(last))
            painter.fillRect(QRectF(left, bar.top(), right - left, bar.height()), gradient)
        line = self.fontMetrics().height()
        painter.setPen(self.palette().windowText().color())
        tick = line * _TICK_LINES
        for position, text in self.marks:
            x = bar.left() + position * bar.width()
            painter.drawLine(QPointF(x, bar.bottom()), QPointF(x, bar.bottom() + tick))
            width = self.fontMetrics().horizontalAdvance(text)
            place = QRectF(x - width / 2, bar.bottom() + tick, width, line)
            painter.drawText(place, Qt.AlignmentFlag.AlignCenter, text)
        painter.end()


class QColorLegend(QWidget):
    """A color scale's legend: its title over the bar of its colors (`QColorBar`)."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.title = plain_label()
        self.title.setVisible(False)
        layout.addWidget(self.title)
        self.bar = QColorBar()
        layout.addWidget(self.bar)

    def set_title(self, title: str) -> None:
        """Show `title` over the bar; an empty one hides it."""
        self.title.setText(title)
        self.title.setVisible(title != "")

    def show_scale(
        self, scale: ColorScale, low: float | None, high: float | None, value_format: str = ""
    ) -> None:
        """Show the colors of `scale`, and its ticks from `low` to `high` (see `range`).

        The ticks are written in `value_format`, or with the digits that tell them apart.
        """
        marks = ColorLegendView.marks(scale, low, high, value_format)
        self.bar.set_scale(scale.stops(), marks)
