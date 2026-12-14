from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any

from qtpy.QtCore import QPointF, QRectF, QSize, Qt
from qtpy.QtGui import (
    QBrush,
    QColor,
    QFontMetricsF,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPolygonF,
)
from qtpy.QtWidgets import QSizePolicy, QWidget
from typing_extensions import assert_never, override

from composeui.core.view import (
    ArrowShape,
    CircleShape,
    DimensionShape,
    DrawingView,
    FillPattern,
    LineShape,
    LineWeight,
    PolygonShape,
    PolylineShape,
    TextAnchor,
    TextShape,
)
from composeui.qtcore.widgets.qpenstyle import pen_style
from composeui.qtcore.widgets.qplaintext import plain_tool_tip
from composeui.qtcore.widgets.qtextrole import role_color, role_font, role_palette_color

if TYPE_CHECKING:
    from qtpy.QtGui import QPaintEvent

    from composeui.core._views.graphics import DrawingPlacement
    from composeui.core.view import Shape

#: a line's width and an arrow head's length, in pixels at any scale
_LINE_WIDTHS = {LineWeight.LIGHT: 1.0, LineWeight.NORMAL: 2.0, LineWeight.HEAVY: 4.0}
_ARROW_HEAD_LENGTH = 11.0
#: how far a dimension's ticks reach on each side of its line, and its label stands from it
_DIMENSION_TICK = 6.0
_DIMENSION_LABEL_GAP = 14.0
_DEFAULT_HEIGHT = 288


#: how far apart a hatch's lines are, across the page, in pixels at any scale
_HATCH_SPACING = 8


def _hatch_slopes(pattern: FillPattern) -> tuple[int, ...]:
    """Get the directions of a pattern's lines, y going down: -1 rises to the right."""
    if pattern is FillPattern.SOLID:
        return ()
    if pattern is FillPattern.HATCHED:
        return (-1,)
    if pattern is FillPattern.BACK_HATCHED:
        return (1,)
    if pattern is FillPattern.CROSS_HATCHED:
        return (-1, 1)
    assert_never(pattern)


class QDrawing(QWidget):
    """A `DrawingView`'s shapes, painted to fit the widget with one scale for both axes."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.shapes: list[Shape] = []
        self.bounds: tuple[float, float, float, float] | None = None
        self.description = ""
        #: the view's `tooltip`, shown in place of the description
        self.tooltip = ""
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    @override
    def sizeHint(self) -> QSize:
        return QSize(_DEFAULT_HEIGHT * 2, _DEFAULT_HEIGHT)

    def set_drawing(self) -> None:
        """Paint the shapes again and describe them."""
        description = DrawingView.shown_description(self.description, self.shapes)
        self.setAccessibleDescription(description)
        self.setToolTip(plain_tool_tip(self.tooltip or description))
        self.update()

    @override
    def paintEvent(self, _event: QPaintEvent) -> None:
        bounds = DrawingView.shown_bounds(self.shapes, self.bounds)
        placement = DrawingView.placement(bounds, self.width(), self.height())
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setClipRect(
                QRectF(
                    _point(placement, (bounds[0], bounds[3])),
                    _point(placement, (bounds[2], bounds[1])),
                )
            )
            for shape in self.shapes:
                self._paint_shape(painter, placement, bounds, shape)
        finally:
            # a painter left open refuses the next paint of this widget
            painter.end()

    def _color(self, color: str | None) -> QColor:
        return (
            self.palette().color(QPalette.ColorRole.WindowText) if color is None else QColor(color)
        )

    def _text_color(self, shape: TextShape) -> QColor:
        """Get a text's color: its own, else its role's, else the theme's text color."""
        if shape.color is not None:
            return QColor(shape.color)
        color = role_color(shape.role)
        if color is not None:
            return QColor(color)
        palette_role = role_palette_color(shape.role)
        if palette_role == QPalette.ColorRole.NoRole:
            palette_role = QPalette.ColorRole.WindowText
        return self.palette().color(palette_role)

    def _paint_shape(
        self,
        painter: QPainter,
        placement: DrawingPlacement,
        bounds: tuple[float, float, float, float],
        shape: Shape,
    ) -> None:
        color = self._color(shape.color)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setClipping(True)
        if isinstance(shape, TextShape):
            self._paint_text_shape(painter, placement, bounds, shape)
            return
        painter.setPen(QPen(color, _LINE_WIDTHS[shape.weight], pen_style(shape.style)))
        if isinstance(shape, LineShape):
            painter.drawLine(_point(placement, shape.start), _point(placement, shape.end))
        elif isinstance(shape, ArrowShape):
            self._paint_arrow(painter, placement, bounds, shape, color)
        elif isinstance(shape, DimensionShape):
            self._paint_dimension(painter, placement, bounds, shape)
        elif isinstance(shape, PolylineShape):
            painter.drawPolyline(QPolygonF([_point(placement, p) for p in shape.points]))
        else:
            path = QPainterPath()
            if isinstance(shape, PolygonShape):
                path.addPolygon(QPolygonF([_point(placement, p) for p in shape.points]))
                path.closeSubpath()
            else:
                assert isinstance(shape, CircleShape)
                radius = shape.radius * placement.scale
                path.addEllipse(_point(placement, shape.center), radius, radius)
            if shape.fill:
                fill = self._color(shape.fill_color or shape.color)
                slopes = _hatch_slopes(shape.fill_pattern)
                if slopes:
                    self._paint_hatch(painter, path, fill, slopes)
                else:
                    painter.fillPath(path, QBrush(fill))
            painter.drawPath(path)

    def _paint_hatch(
        self, painter: QPainter, path: QPainterPath, color: QColor, slopes: tuple[int, ...]
    ) -> None:
        """Paint a shape's hatch: lines a pixel wide, as far apart at any scale and screen.

        Qt's pattern brushes are in the screen's pixels: twice as close on a HiDPI screen.
        """
        # only the part in the widget: a huge shape's lines stay few
        area = path.boundingRect().intersected(QRectF(self.rect()))
        painter.save()
        try:
            painter.setClipPath(path, Qt.ClipOperation.IntersectClip)
            # crisp lines of one color, as a solid fill's pixels are
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, on=False)
            painter.setPen(QPen(color, 1))
            left, top, right, bottom = area.left(), area.top(), area.right(), area.bottom()
            for slope in slopes:
                # the lines where x - slope * y is a multiple of the spacing: they stay in place
                # as the shape moves
                low = math.floor(min(left - slope * top, left - slope * bottom) / _HATCH_SPACING)
                high = math.ceil(max(right - slope * top, right - slope * bottom) / _HATCH_SPACING)
                for step in range(low, high + 1):
                    offset = step * _HATCH_SPACING
                    painter.drawLine(
                        QPointF(offset + slope * top, top), QPointF(offset + slope * bottom, bottom)
                    )
        finally:
            painter.restore()

    def _paint_text_shape(
        self,
        painter: QPainter,
        placement: DrawingPlacement,
        bounds: tuple[float, float, float, float],
        shape: TextShape,
        offset: tuple[float, float] = (0.0, 0.0),
    ) -> None:
        if not DrawingView.in_bounds(shape.position, bounds):
            return
        # past the edge too: a label near it stays readable
        painter.setClipping(False)
        painter.setFont(role_font(shape.role).resolve(self.font()))
        painter.setPen(self._text_color(shape))
        x, y = placement.point(shape.position)
        _paint_text(painter, (x + offset[0], y + offset[1]), shape)

    def _paint_dimension(
        self,
        painter: QPainter,
        placement: DrawingPlacement,
        bounds: tuple[float, float, float, float],
        shape: DimensionShape,
    ) -> None:
        painter.drawLine(_point(placement, shape.start), _point(placement, shape.end))
        across_x, across_y = shape.across()
        tick_x, tick_y = across_x * _DIMENSION_TICK, across_y * _DIMENSION_TICK
        # as an arrow's head: whole, or not at all
        painter.setClipping(False)
        for end in (shape.start, shape.end):
            if DrawingView.in_bounds(end, bounds):
                x, y = placement.point(end)
                painter.drawLine(QPointF(x - tick_x, y - tick_y), QPointF(x + tick_x, y + tick_y))
        offset = (across_x * _DIMENSION_LABEL_GAP, across_y * _DIMENSION_LABEL_GAP)
        self._paint_text_shape(painter, placement, bounds, shape.label(), offset)

    @staticmethod
    def _paint_arrow(
        painter: QPainter,
        placement: DrawingPlacement,
        bounds: tuple[float, float, float, float],
        shape: ArrowShape,
        color: QColor,
    ) -> None:
        tail, tip = placement.point(shape.start), placement.point(shape.end)
        left, right = DrawingView.arrow_head(tail, tip, _ARROW_HEAD_LENGTH)
        # the line stops inside the head, so that its end doesn't poke through the tip
        middle = QPointF((left[0] + right[0]) / 2, (left[1] + right[1]) / 2)
        if math.dist(tail, tip) > _ARROW_HEAD_LENGTH:
            painter.drawLine(QPointF(*tail), middle)
        if not DrawingView.in_bounds(shape.end, bounds):
            return
        painter.setClipping(False)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(color))
        painter.drawPolygon(QPolygonF([QPointF(*tip), QPointF(*left), QPointF(*right)]))


def _point(placement: DrawingPlacement, point: tuple[float, float]) -> QPointF:
    return QPointF(*placement.point(point))


def _paint_text(painter: QPainter, position: tuple[float, float], shape: TextShape) -> None:
    metrics = QFontMetricsF(painter.font())
    rect: QRectF = metrics.boundingRect(shape.text)
    shift = {TextAnchor.START: 0.0, TextAnchor.MIDDLE: 0.5, TextAnchor.END: 1.0}[shape.anchor]
    painter.drawText(
        QPointF(
            position[0] - rect.width() * shift,
            position[1] + (metrics.ascent() - metrics.descent()) / 2,
        ),
        shape.text,
    )
