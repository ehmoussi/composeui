"""The areas of a map, and what they share with its points: a value and a key."""

from __future__ import annotations

import functools
import math
import operator
from typing import TYPE_CHECKING, Any, Optional, Union

import attrs

from composeui.core._views.base import CONVERTER

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence


#: the latitude of a Web Mercator map's edges, north and south, in degrees
MAP_LATITUDE_LIMIT = 85.05112878


def _to_map_value(value: Optional[float]) -> Optional[float]:
    """Get a value as a float, or None for None and NaN: a dataframe's missing value."""
    if value is None:
        return None
    number = float(value)
    return None if math.isnan(number) else number


def _check_map_value(item: Any, _attribute: attrs.Attribute[Any], value: Optional[float]) -> None:
    if value is not None and math.isinf(value):
        msg = (
            f"Cannot color a {type(item).__name__} of value {value}: give a finite value, or None."
        )
        raise ValueError(msg)


#: what tells a map's marker or area from the others, such as a record's id
MapKey = Union[str, int]


def _structure_map_key(data: Any, _type: object) -> MapKey:
    if not isinstance(data, (str, int)):
        msg = f"Cannot read {data!r} as a map's key: it must be a text or an integer."
        raise TypeError(msg)
    return data


CONVERTER.register_structure_hook(MapKey, _structure_map_key)


def _to_map_key(key: Optional[MapKey]) -> Optional[MapKey]:
    """Get a key as a string or an int, also from NumPy's, which JSON doesn't take."""
    if key is None:
        return None
    return str(key) if isinstance(key, str) else operator.index(key)


#: the longitude of the date line, from the west, and how far a turn of the world is, in degrees
_DATE_LINE = 180
_TURN = 360
#: the latitude of the north pole
_POLE = 90
#: the least points of a ring
_RING_POINTS = 3
#: a closed line, each point as its longitude and its latitude, the first one not repeated
_Ring = tuple[tuple[float, float], ...]


def mercator_y(latitude: float) -> float:
    """Get how far a latitude is down a Web Mercator map, from 0 at its top to 1."""
    return 0.5 - math.asinh(math.tan(math.radians(latitude))) / (2 * math.pi)


def mercator_latitude(y: float) -> float:
    """Get the latitude at `y` down a Web Mercator map (`mercator_y`)."""
    return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y))))


def _to_ring(points: Iterable[Iterable[float]]) -> _Ring:
    """Read a ring's points, which can also have an altitude; empty for less than 3 points."""
    ring: list[tuple[float, float]] = []
    for longitude, latitude, *_altitude in points:
        x, y = float(longitude), float(latitude)
        if not (abs(x) <= _TURN and abs(y) <= _POLE):  # also refuses NaN
            msg = (
                f"Cannot draw an area through the longitude {x} and the latitude {y}: give them"
                " in this order, in degrees (WGS 84)."
            )
            raise ValueError(msg)
        ring.append((x, max(-MAP_LATITUDE_LIMIT, min(MAP_LATITUDE_LIMIT, y))))
    if len(ring) > 1 and ring[0] == ring[-1]:
        ring.pop()
    return tuple(ring) if len(ring) >= _RING_POINTS else ()


def _unrolled(ring: _Ring) -> _Ring:
    """Get a ring that crosses the date line in one piece, its longitudes past 180 or -180.

    A side longer than half of the world goes the other way round. A ring round a pole, which no
    shift closes, stays as it is. So does a side as long as the world, which a file cut at the date
    line has along a pole, and a ring already past 180 or -180.
    """
    if any(abs(x) > _DATE_LINE for x, _y in ring):
        return ring
    shift = 0.0
    unrolled: list[tuple[float, float]] = []
    previous = ring[0][0]
    for x, y in (*ring, ring[0]):
        if _DATE_LINE < x - previous < _TURN:
            shift -= _TURN
        elif -_TURN < x - previous < -_DATE_LINE:
            shift += _TURN
        unrolled.append((x + shift, y))
        previous = x
    return tuple(unrolled[:-1]) if shift == 0 else ring


def _beyond(ring: _Ring, longitude: float, side: int) -> _Ring:
    """Cut a ring along a meridian; keep what is east of it, with a `side` of 1, or west, -1."""
    kept: list[tuple[float, float]] = []
    if not ring:
        return ring
    x0, y0 = ring[-1]
    for x, y in ring:
        if (x0 - longitude) * side * (x - longitude) * side < 0:
            # the side is straight on the map, not in degrees of latitude
            top, bottom = mercator_y(y0), mercator_y(y)
            cut = top + (bottom - top) * (longitude - x0) / (x - x0)
            kept.append((longitude, mercator_latitude(cut)))
        if (x - longitude) * side >= 0:
            kept.append((x, y))
        x0, y0 = x, y
    # only a side along the meridian: nothing to fill
    return tuple(kept) if any(x != longitude for x, _y in kept) else ()


def _worlds(rings: list[_Ring]) -> list[tuple[_Ring, ...]]:
    """Cut a polygon at the date line, so that each piece is between -180 and 180."""
    outer, *holes = [_unrolled(ring) for ring in rings]
    west, east = min(x for x, _y in outer), max(x for x, _y in outer)
    # a hole of a polygon unrolled, beside it
    middle = (west + east) / 2
    placed = [outer]
    for hole in holes:
        xs = [x for x, _y in hole]
        turn = _TURN * round((middle - (min(xs) + max(xs)) / 2) / _TURN)
        placed.append(tuple((x + turn, y) for x, y in hole) if turn else hole)
    if west >= -_DATE_LINE and east <= _DATE_LINE:
        return [tuple(placed)]
    pieces: list[tuple[_Ring, ...]] = []
    first = math.floor((west + _DATE_LINE) / _TURN)
    for world in range(first, math.ceil((east + _DATE_LINE) / _TURN)):
        turn = _TURN * world
        cut = [
            _beyond(_beyond(ring, turn - _DATE_LINE, 1), turn + _DATE_LINE, -1) for ring in placed
        ]
        pieces.append(tuple(tuple((x - turn, y) for x, y in ring) for ring in cut if ring))
    return pieces


@attrs.frozen
class MapPolygons:
    """The polygons of a `MapArea`, checked and cut at the date line.

    An area across the date line has a piece on each side, as GeoJSON asks.
    """

    #: each polygon's rings, its outline and then its holes, between the longitudes -180 and 180
    pieces: tuple[tuple[_Ring, ...], ...]
    #: the west, south, east and north of each piece
    boxes: tuple[tuple[float, float, float, float], ...]


#: how far the rows of a grid of hexagons are apart, for hexagons of width 1
_ROW_STEP = math.sqrt(3) / 2


@functools.lru_cache(maxsize=4096)
def _hexagon_latitudes(columns: int, row: int) -> tuple[float, float, float, float]:
    """Get the latitudes of the corners of a row's hexagons, from the north."""
    middle, radius = row * _ROW_STEP, 1 / math.sqrt(3)
    north, upper, lower, south = (
        # beyond the edge of the map for its first and last rows, which keep their shape
        mercator_latitude((middle + down) / columns)
        for down in (-radius, -radius / 2, radius / 2, radius)
    )
    return north, upper, lower, south


@attrs.frozen
class MapHexagon:
    """The outline of a `MapArea` that is a cell of a grid of hexagons over the world.

    It has the `pieces` and the `boxes` of a `MapPolygons`, computed from its number: a web page
    gets the number alone, and computes the corners itself (`hexagonOf` in `maps.js`).
    """

    #: how many hexagons go round the world
    columns: int
    #: the row, from the north, times `columns`, plus the column, from the west
    cell: int

    @property
    def is_in_world(self) -> bool:
        """Whether the grid has a cell of this number."""
        return self.cell >= 0 and self.cell // self.columns * _ROW_STEP <= self.columns + 1

    @property
    def is_cut(self) -> bool:
        """Whether the date line cuts it: it then has a piece on each side."""
        row, column = divmod(self.cell, self.columns)
        return column == 0 and row % 2 == 0

    @property
    def pieces(self) -> tuple[tuple[_Ring, ...], ...]:
        """Get its polygons, as `MapPolygons.pieces`."""
        west, x, east = self._longitudes()
        north, upper, lower, south = _hexagon_latitudes(self.columns, self.cell // self.columns)
        ring = ((x, north), (east, upper), (east, lower), (x, south), (west, lower), (west, upper))
        return tuple(_worlds([ring])) if self.is_cut else ((ring,),)

    @property
    def boxes(self) -> tuple[tuple[float, float, float, float], ...]:
        """Get the box of each of its polygons, as `MapPolygons.boxes`."""
        if self.is_cut:
            return _boxes(self.pieces)
        west, _x, east = self._longitudes()
        north, _upper, _lower, south = _hexagon_latitudes(self.columns, self.cell // self.columns)
        return ((west, south, east, north),)

    def _longitudes(self) -> tuple[float, float, float]:
        """Get the longitudes of its west side, of its center and of its east side."""
        row, column = divmod(self.cell, self.columns)
        # odd rows are half a hexagon to the east
        left = column + (row & 1) / 2 - 0.5
        scale = _TURN / self.columns
        return (
            left * scale - _DATE_LINE,
            (left + 0.5) * scale - _DATE_LINE,
            (left + 1) * scale - _DATE_LINE,
        )


def hexagon_at(columns: int, longitude: float, down: float) -> int:
    """Get the `MapHexagon.cell` of a place, `down` the map (`mercator_y`): the nearest center's."""
    x = (longitude + _DATE_LINE) / _TURN * columns
    y = down * columns / _ROW_STEP
    row = round(y)
    shift = (row & 1) / 2
    column = round(x - shift)
    past = y - row
    if past > 1 / 3 or past < -1 / 3:  # past its sides, between its corners and the next row's
        next_row = row + (1 if past > 0 else -1)
        next_shift = (next_row & 1) / 2
        next_column = round(x - next_shift)
        # the squares of the distances, a row 3 / 4 of the square of a column
        if (x - next_column - next_shift) ** 2 + 0.75 * (y - next_row) ** 2 < (
            x - column - shift
        ) ** 2 + 0.75 * past * past:
            row, column = next_row, next_column
    return row * columns + column % columns


#: the outlines of an area
MapOutline = Union[MapPolygons, MapHexagon]


def outlines_differ(outlines: Sequence[MapOutline], others: Sequence[MapOutline]) -> bool:
    """Tell whether areas have other outlines, without a look at each point of their polygons.

    `attrs.evolve(area, value=...)` keeps an area's outline, the same object. A grid makes its
    hexagons again for each new count: two numbers tell that they are the same.
    """
    return len(outlines) != len(others) or any(
        new is not old and not (isinstance(new, MapHexagon) and new == old)
        for new, old in zip(outlines, others)
    )


def _boxes(
    pieces: Iterable[tuple[_Ring, ...]],
) -> tuple[tuple[float, float, float, float], ...]:
    return tuple(
        (
            min(x for x, _y in outer),
            min(y for _x, y in outer),
            max(x for x, _y in outer),
            max(y for _x, y in outer),
        )
        for outer, *_holes in pieces
    )


def _to_polygons(
    polygons: Union[MapOutline, Iterable[Iterable[Iterable[Iterable[float]]]]],
) -> MapOutline:
    """Read the coordinates of a GeoJSON ``MultiPolygon``; keep polygons already read."""
    if isinstance(polygons, (MapPolygons, MapHexagon)):
        return polygons
    pieces: list[tuple[_Ring, ...]] = []
    for polygon in polygons:
        rings = [_to_ring(ring) for ring in polygon]
        if rings and rings[0]:
            pieces += _worlds([ring for ring in rings if ring])
    if not pieces:
        msg = "Cannot make a map's area without a polygon of 3 points or more."
        raise ValueError(msg)
    return MapPolygons(tuple(pieces), _boxes(pieces))


@attrs.frozen(kw_only=True)
class MapArea:
    """A region of a map, such as a town or a plot of land, that a value colors.

    All arguments are keyword-only. `areas_of` reads the areas of a GeoJSON file. To change the
    value of an area, use ``attrs.evolve(area, value=...)``, which keeps its polygons without
    reading them again. `HexagonGrid.areas` makes the areas of a grid of hexagons.
    """

    #: the coordinates of a GeoJSON ``MultiPolygon``: a list of polygons, each a list of rings,
    #: its outline and then its holes, each a list of points, as their longitude and latitude
    polygons: MapOutline = attrs.field(converter=_to_polygons, repr=False)
    #: the number that `MapView.area_color_scale` colors; None, or NaN: none
    value: Optional[float] = attrs.field(
        default=None, converter=_to_map_value, validator=_check_map_value
    )
    #: the plain text shown while the pointer is over the area; "": none
    text: str = ""
    #: what `MapView.selected_keys` names the area by, e.g. a town's code; areas of the same key
    #: are selected together; None: the area can't be selected
    key: Optional[MapKey] = attrs.field(default=None, converter=_to_map_key)


def area_at(areas: Sequence[MapArea], latitude: float, longitude: float) -> Optional[int]:
    """Get the index of the area at a place, the last of the list if several are; None: none."""
    down = mercator_y(latitude)
    for index in range(len(areas) - 1, -1, -1):
        if _surrounds(areas[index].polygons, latitude, longitude, down):
            return index
    return None


def _surrounds(outline: MapOutline, latitude: float, longitude: float, down: float) -> bool:
    """Check that a place is in an area, `down` being `mercator_y` of its latitude."""
    if isinstance(outline, MapHexagon):  # as the point was counted, without its corners
        return outline.cell == hexagon_at(outline.columns, longitude, down)
    return any(
        west <= longitude <= east
        and south <= latitude <= north
        and _holds(polygon, longitude, down)
        for polygon, (west, south, east, north) in zip(outline.pieces, outline.boxes)
    )


def _holds(polygon: tuple[_Ring, ...], longitude: float, down: float) -> bool:
    """Check that a place is in a polygon and not in its holes: its sides above it are odd.

    The sides are straight on the map, not in degrees of latitude.
    """
    is_inside = False
    for ring in polygon:
        x0, y0 = ring[-1]
        for x, y in ring:
            if (x0 > longitude) != (x > longitude):
                top = mercator_y(y0)
                if top + (mercator_y(y) - top) * (longitude - x0) / (x - x0) < down:
                    is_inside = not is_inside
            x0, y0 = x, y
    return is_inside
