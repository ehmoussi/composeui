"""What a Qt Location map paints under its points: its areas, and the countries under them."""

from __future__ import annotations

import functools
from typing import TYPE_CHECKING, Any

from qtpy.QtCore import QPointF, QRectF, Qt
from qtpy.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF
from qtpy.QtQuick import QQuickPaintedItem
from typing_extensions import override

from composeui.core._views.mapareas import mercator_y, outlines_differ
from composeui.core._views.mapbackground import country_polygons

if TYPE_CHECKING:
    from collections.abc import Sequence

    from composeui.core._views.mapareas import MapOutline
    from composeui.core.view import MapArea

#: the world's width in the paths' coordinates: `QPainterPath` merges the points of a smaller one
_WORLD = 2.0**20
#: the width of a map of the world at the zoom 0, in pixels
_TILE = 256
_OUTLINE = QColor("#374151")
_SELECTED_OUTLINE = QColor("#111827")
_SELECTED_EDGE = QColor("#ffffff")


_DATE_LINE = 180
#: past the southern end of the land that the map shows
_END = 85
_SEA = QColor("#eef2f6")
_LAND = QColor("#d3d9e0")
_BORDER = QColor("#ffffff")


class _QMapItem(QQuickPaintedItem):
    """What a map paints in `place`, an item of its `root`; it follows its center and its zoom.

    Qt paints a path in its own code: a canvas, as the points', runs JavaScript for each side.
    """

    def __init__(self, root: Any, place: str) -> None:
        super().__init__(root.property(place))
        self._root = root
        self.setAntialiasing(True)
        for changed in (root.latitudeChanged, root.longitudeChanged, root.zoomChanged):
            changed.connect(self.update)
        for resized in (root.widthChanged, root.heightChanged):
            resized.connect(self._fill)
        self._fill()

    def _fill(self) -> None:
        self.setSize(self._root.size())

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
        """Paint one turn of the world, of which `shown` is on the map, in the paths' units."""
        raise NotImplementedError


class QMapAreas(_QMapItem):
    """The areas of a map."""

    def __init__(self, root: Any) -> None:
        self._polygons: list[MapOutline] = []
        self._paths: list[tuple[QPainterPath, QRectF]] = []
        self._colors: list[QColor] = []
        self._selected: list[int] = []
        self._opacity = 1.0
        super().__init__(root, "areasPlace")

    def show_areas(self, areas: Sequence[MapArea], colors: Sequence[str]) -> None:
        """Paint the areas, each in its color; new values keep the paths of the same outlines."""
        polygons = [area.polygons for area in areas]
        if outlines_differ(polygons, self._polygons):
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


class QMapCountries(_QMapItem):
    """The land and the borders of the countries, on the sea."""

    def __init__(self, root: Any) -> None:
        super().__init__(root, "countriesPlace")
        self.setFillColor(_SEA)

    @override
    def _paint_world(self, painter: QPainter, shown: QRectF) -> None:
        land, borders = _countries()
        # half the time: the smooth lines over them hide the edges of the land
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, on=False)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_LAND)
        for path, box in land:
            if box.intersects(shown):
                painter.drawPath(path)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, on=True)
        painter.setPen(_pen(_BORDER, 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for path, box in borders:
            if box.intersects(shown):
                painter.drawPath(path)


@functools.lru_cache(maxsize=1)
def _countries() -> tuple[list[tuple[QPainterPath, QRectF]], list[tuple[QPainterPath, QRectF]]]:
    """Get the paths of the land, and of its coasts and borders, the same for every map."""
    land, borders = [], []
    for polygon in country_polygons():
        filled, drawn = QPainterPath(), QPainterPath()
        for ring in polygon:
            points = [_place(longitude, latitude) for longitude, latitude in ring]
            filled.addPolygon(QPolygonF(points))
            drawn.moveTo(points[0])
            for start, end, point in zip(ring, ring[1:], points[1:]):
                # not where the file cuts a country at the date line, or at the end of the map
                if abs(start[0]) == abs(end[0]) == _DATE_LINE or max(start[1], end[1]) < -_END:
                    drawn.moveTo(point)
                else:
                    drawn.lineTo(point)
        land.append((filled, filled.controlPointRect()))
        borders.append((drawn, drawn.controlPointRect()))
    return land, borders


def _place(longitude: float, latitude: float) -> QPointF:
    return QPointF((longitude + 180) / 360 * _WORLD, mercator_y(latitude) * _WORLD)


def _pen(color: QColor, width: float) -> QPen:
    """Get a pen whose width stays in pixels at every zoom."""
    pen = QPen(color, width)
    pen.setCosmetic(True)
    # a round one took more than twice as long for outlines of many points
    pen.setJoinStyle(Qt.PenJoinStyle.BevelJoin)
    return pen


def _path(polygons: MapOutline) -> tuple[QPainterPath, QRectF]:
    """Get the path of an area, its holes left empty, and its box."""
    path = QPainterPath()  # fills what an odd number of its lines surround
    for piece in polygons.pieces:
        for ring in piece:
            path.addPolygon(QPolygonF([_place(x, y) for x, y in ring]))
            path.closeSubpath()
    return path, path.controlPointRect()
