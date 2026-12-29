"""Count geographic points in the hexagons of a grid, which a map draws as its areas."""

from __future__ import annotations

import math
import operator
from collections import Counter
from typing import TYPE_CHECKING, Any, Optional

import attrs

from composeui.core._views.mapareas import (
    MAP_LATITUDE_LIMIT,
    MapArea,
    MapHexagon,
    hexagon_at,
    mercator_y,
)

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

__all__ = ["HexagonGrid"]

#: the length of the equator, in meters (WGS 84)
_EQUATOR = 2 * math.pi * 6_378_137
#: the least hexagons round the world: a wider one would go over the date line twice
_FEWEST_COLUMNS = 4
#: the least width of a hexagon, in meters: a page's numbers hold the cells of such a grid exactly
_LEAST_WIDTH = 1


@attrs.frozen(kw_only=True)
class HexagonGrid:
    """A grid of equal hexagons over a map, to count more points than a map can show one by one.

    `cell` gives the number of the hexagon that holds a place, and `areas` the hexagons to give to
    `MapView.areas`, colored by the value of each cell, such as its count of points. The hexagons
    stay in place: the same `width` and `latitude` always give the same cells, which a database
    can keep. `cells` gives those of many points, and `count` how many points each one holds.

    A Web Mercator map stretches the world away from the equator. All the hexagons have the same
    size on the map, so `width` is true at `latitude` only, such as that of the city shown.
    """

    def _check_size(self, _attribute: attrs.Attribute[Any], width: float) -> None:
        # first: `columns` reads the latitude, whose field comes after
        if not abs(self.latitude) <= MAP_LATITUDE_LIMIT:
            msg = (
                f"Cannot make hexagons at the latitude {self.latitude}: a map holds latitudes up"
                f" to {MAP_LATITUDE_LIMIT}."
            )
            raise ValueError(msg)
        if not (math.isfinite(width) and width >= _LEAST_WIDTH):
            msg = f"Cannot make hexagons {width} meters wide: give {_LEAST_WIDTH} meter or more."
            raise ValueError(msg)
        if self.columns < _FEWEST_COLUMNS:
            msg = f"Cannot make hexagons {width} meters wide: the world holds too few of them."
            raise ValueError(msg)

    #: from one side of a hexagon to the opposite one, in meters
    width: float = attrs.field(converter=float, validator=_check_size)
    #: where the hexagons have this width, in degrees
    latitude: float = attrs.field(converter=float)

    @property
    def columns(self) -> int:
        """How many hexagons go round the world: a whole number, so that they meet."""
        return round(_EQUATOR * math.cos(math.radians(self.latitude)) / self.width)

    def cell(self, latitude: float, longitude: float) -> int:
        """Get the number of the hexagon that holds a place, given in degrees."""
        _check_place(latitude, longitude)
        return hexagon_at(self.columns, longitude, mercator_y(latitude))

    def cells(self, latitudes: Iterable[float], longitudes: Iterable[float]) -> list[int]:
        """Get the `cell` of each point, from their latitudes and their longitudes."""
        # a list for each: `zip` would leave out the end of the longer one without a word
        ys, xs = list(latitudes), list(longitudes)
        if len(ys) != len(xs):
            msg = f"Cannot place points of {len(ys)} latitudes and {len(xs)} longitudes."
            raise ValueError(msg)
        for latitude, longitude in zip(ys, xs):
            _check_place(latitude, longitude)
        # once for each latitude: many points share one, once rounded
        downs = {latitude: mercator_y(latitude) for latitude in set(ys)}
        columns = self.columns
        return [hexagon_at(columns, x, downs[y]) for y, x in zip(ys, xs)]

    def count(self, latitudes: Iterable[float], longitudes: Iterable[float]) -> dict[int, int]:
        """Count the points in each cell that has one, from their latitudes and longitudes."""
        return dict(Counter(self.cells(latitudes, longitudes)))

    def areas(self, values: Mapping[int, Optional[float]], *, text: str = "{:,}") -> list[MapArea]:
        """Get a map's area for each cell of `values`, colored by its value.

        The cell is the area's `key`. `text` formats the value into the text shown on hover, such
        as ``"{:,} pickups"``; "" shows none. A cell whose value is None or NaN has no text.
        """
        areas = []
        columns = self.columns
        for cell, value in values.items():
            number = operator.index(cell)
            hexagon = MapHexagon(columns, number)
            if not hexagon.is_in_world:
                msg = f"Cannot draw the cell {number}: it is not one of {self}."
                raise ValueError(msg)
            areas.append(
                MapArea(
                    polygons=hexagon,
                    value=value,
                    text="" if value is None or math.isnan(value) else text.format(value),
                    key=number,
                )
            )
        return areas


def _check_place(latitude: float, longitude: float) -> None:
    if not (abs(latitude) <= MAP_LATITUDE_LIMIT and abs(longitude) <= 180):  # noqa: PLR2004 (degrees)
        msg = (
            f"Cannot place the latitude {latitude} and the longitude {longitude} in a hexagon: a"
            f" map holds latitudes up to {MAP_LATITUDE_LIMIT} and longitudes up to 180."
        )
        raise ValueError(msg)
