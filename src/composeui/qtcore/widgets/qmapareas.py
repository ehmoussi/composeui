"""The areas of a Qt Location map, painted over its tiles and under its points."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from qtpy.QtCore import QPointF, QRectF, Qt
from qtpy.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF
from qtpy.QtQuick import QQuickPaintedItem
from typing_extensions import override

from composeui.core._views.mapareas import mercator_y

if TYPE_CHECKING:
    from collections.abc import Sequence

    from composeui.core._views.mapareas import MapArea, MapPolygons

#: the world's width in the paths' coordinates: `QPainterPath` merges the points of a smaller one
_WORLD = 2.0**20
#: the width of a map of the world at the zoom 0, in pixels
_TILE = 256
_OUTLINE = QColor("#374151")
_SELECTED_OUTLINE = QColor("#111827")
_SELECTED_EDGE = QColor("#ffffff")


class QMapAreas(QQuickPaintedItem):
    """The areas of a map, which follows its center and its zoom.

    Qt paints a path in its own code: a canvas, as the points', runs JavaScript for each side.
    """

    def __init__(self, root: Any) -> None:
        super().__init__(root.property("areasPlace"))
        self._root = root
        self._polygons: list[MapPolygons] = []
        self._paths: list[tuple[QPainterPath, QRectF]] = []
        self._colors: list[QColor] = []
        self._selected: list[int] = []
        self._opacity = 1.0
        self.setAntialiasing(True)
        for changed in (root.latitudeChanged, root.longitudeChanged, root.zoomChanged):
            changed.connect(self.update)
        for resized in (root.widthChanged, root.heightChanged):
            resized.connect(self._fill)
        self._fill()

    def _fill(self) -> None:
        self.setSize(self._root.size())

    def show_areas(self, areas: Sequence[MapArea], colors: Sequence[str]) -> None:
        """Paint the areas, each in its color; new values keep the paths of the same polygons."""
        polygons = [area.polygons for area in areas]
        if len(polygons) != len(self._polygons) or any(
            new is not old for new, old in zip(polygons, self._polygons)
        ):
            self._polygons = polygons
            self._paths = [_path(area) for area in polygons]
        self._colors = [QColor(color) for color in colors]
        self.update()

    def show_selected(self, indexes: Sequence[int]) -> None:
        self._selected = list(indexes)
        self.update()

    def show_opacity(self, opacity: float) -> None:
        self._opacity = opacity
        self.update()

    @override
    def paint(self, painter: QPainter) -> None:
        root = self._root
        width, height = self.width(), self.height()
        world = _TILE * 2.0 ** root.property("zoom")
        center = (root.property("longitude") + 180) / 360
        # one world, as the points, the center in its middle
        clip = QRectF((width - world) / 2, 0, world, height)
        painter.setClipRect(clip)
        clip = clip.intersected(QRectF(0, 0, width, height))
        scale = world / _WORLD
        top = height / 2 - mercator_y(root.property("latitude")) * world
        for turn in (-1, 0, 1):
            left = width / 2 + (turn - center) * world
            painter.resetTransform()
            painter.translate(left, top)
            painter.scale(scale, scale)
            shown = QRectF(
                (clip.x() - left) / scale, -top / scale, clip.width() / scale, height / scale
            )
            self._paint_world(painter, shown)

    def _paint_world(self, painter: QPainter, shown: QRectF) -> None:
        painter.setOpacity(self._opacity)
        painter.setPen(_pen(_OUTLINE, 1))
        for (path, box), color in zip(self._paths, self._colors):
            if box.intersects(shown):
                painter.setBrush(color)
                painter.drawPath(path)
        painter.setOpacity(1)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        # the white edges first: a neighbor's would cover the dark line of the one before
        for pen in (_pen(_SELECTED_EDGE, 7), _pen(_SELECTED_OUTLINE, 3)):
            painter.setPen(pen)
            for index in self._selected:
                path, box = self._paths[index]
                if box.intersects(shown):
                    painter.drawPath(path)


def _pen(color: QColor, width: float) -> QPen:
    """Get a pen whose width stays in pixels at every zoom."""
    pen = QPen(color, width)
    pen.setCosmetic(True)
    # a round one took more than twice as long for outlines of many points
    pen.setJoinStyle(Qt.PenJoinStyle.BevelJoin)
    return pen


def _path(polygons: MapPolygons) -> tuple[QPainterPath, QRectF]:
    """Get the path of an area, its holes left empty, and its box."""
    path = QPainterPath()  # fills what an odd number of its lines surround
    for piece in polygons.pieces:
        for ring in piece:
            path.addPolygon(
                QPolygonF(
                    [QPointF((x + 180) / 360 * _WORLD, mercator_y(y) * _WORLD) for x, y in ring]
                )
            )
            path.closeSubpath()
    return path, path.controlPointRect()
