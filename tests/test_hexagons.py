"""The hexagons that count the points of a map: which one holds a point, and what they draw."""

from __future__ import annotations

import json
import math

import attrs
import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from composeui.core._views.mapareas import MAP_LATITUDE_LIMIT, MapHexagon, MapPolygons, area_at
from composeui.core.hexagons import HexagonGrid
from composeui.core.view import MapArea, MapView

_NEW_YORK = HexagonGrid(width=500, latitude=40.7)


def _outline(area: MapArea) -> MapPolygons:
    """Get the corners of a hexagon as an area of a file has them."""
    return MapPolygons(area.polygons.pieces, area.polygons.boxes)


@given(
    grid=st.builds(
        HexagonGrid,
        width=st.sampled_from([500, 70_000, 5_000_000]),
        latitude=st.sampled_from([0, 40.7, -60]),
    ),
    latitude=st.floats(-85.05, 85.05),
    longitude=st.floats(-179.99, 179.99),
)
@example(grid=_NEW_YORK, latitude=40.7589, longitude=-73.9851)
@example(grid=HexagonGrid(width=5_000_000, latitude=0), latitude=85.05, longitude=-179.99)
@example(grid=HexagonGrid(width=5_000_000, latitude=-60), latitude=-84, longitude=65)
def test_a_point_is_in_the_outline_of_its_cell(
    grid: HexagonGrid, latitude: float, longitude: float
) -> None:
    (area,) = grid.areas({grid.cell(latitude, longitude): 1})
    # the corners' own geometry, not the cell again; a point on a side is in one of the two
    drawn = [attrs.evolve(area, polygons=_outline(area))]
    nudges = [(up, right) for up in (0, 1e-7, -1e-7) for right in (0, 1e-7, -1e-7)]
    assert any(area_at(drawn, latitude + up, longitude + right) == 0 for up, right in nudges)
    assert area_at([area], latitude, longitude) == 0  # what a click finds


def test_the_hexagons_have_their_width_at_the_latitude_of_the_grid() -> None:
    (area,) = _NEW_YORK.areas({_NEW_YORK.cell(40.7, -74): 1})
    ((west, south, east, north),) = area.polygons.boxes
    meters_per_degree = 6_378_137 * math.pi / 180
    assert (east - west) * meters_per_degree * math.cos(math.radians(40.7)) == pytest.approx(
        500, rel=1e-3
    )
    assert (north - south) * meters_per_degree == pytest.approx(1000 / math.sqrt(3), rel=1e-3)


def test_a_cell_keeps_its_number() -> None:
    # an app keeps them in its database: other numbers would draw its counts elsewhere
    assert _NEW_YORK.cell(40.7589, -73.9851) == 1602243046


def test_the_hexagons_round_the_world_keep_their_count() -> None:
    # 80,150.03 and 74,898.9 of them: another rounding would move the cells of a database
    grids = [HexagonGrid(width=500, latitude=0), HexagonGrid(width=535.055, latitude=0)]
    assert [grid.columns for grid in grids] == [80_150, 74_899]


def test_a_map_fits_the_hexagons_at_its_edges() -> None:
    grid = HexagonGrid(width=5_000_000, latitude=0)
    north = grid.areas({grid.cell(85, 10): 1})
    center, _width, height = MapView.point_bounds([], None, None, north)
    assert center.latitude == pytest.approx(MAP_LATITUDE_LIMIT)  # its middle is on the edge
    assert height == pytest.approx(2 / math.sqrt(3) / grid.columns)  # the whole hexagon


def test_counting_gives_each_point_to_its_cell() -> None:
    latitudes, longitudes = [40.7, 40.8, 40.7], [-74, -73.9, -74]
    south, north = _NEW_YORK.cell(40.7, -74), _NEW_YORK.cell(40.8, -73.9)
    assert _NEW_YORK.cells(latitudes, longitudes) == [south, north, south]
    assert _NEW_YORK.count(latitudes, longitudes) == {south: 2, north: 1}
    assert _NEW_YORK.count([], []) == {}
    with pytest.raises(ValueError, match="3 latitudes and 2 longitudes"):
        _NEW_YORK.count(latitudes, longitudes[:2])


@pytest.mark.parametrize(
    ("latitude", "longitude"), [(90, 0), (0, 181), (math.nan, 0), (0, math.nan)]
)
def test_a_place_out_of_the_map_has_no_cell(latitude: float, longitude: float) -> None:
    with pytest.raises(ValueError, match="in a hexagon"):
        _NEW_YORK.cell(latitude, longitude)
    with pytest.raises(ValueError, match="in a hexagon"):
        _NEW_YORK.cells([40.7, latitude], [-74, longitude])


def test_the_areas_have_the_value_the_text_and_the_key_of_their_cells() -> None:
    cell, other = _NEW_YORK.cell(40.7, -74), _NEW_YORK.cell(40.8, -74)
    empty = _NEW_YORK.cell(40.9, -74)  # NaN: a dataframe's mean of no value
    areas = _NEW_YORK.areas({cell: 1200, other: None, empty: math.nan}, text="{:,} pickups")
    assert [(area.key, area.value, area.text) for area in areas] == [
        (cell, 1200, "1,200 pickups"),
        (other, None, ""),
        (empty, None, ""),
    ]
    assert [area.text for area in _NEW_YORK.areas({cell: 1200})] == ["1,200"]
    # a cell of a finer grid, or one of no grid
    for unknown in (-1, 10**12):
        with pytest.raises(ValueError, match=f"the cell {unknown}"):
            _NEW_YORK.areas({unknown: 1})


def test_the_cells_of_a_dataframe_give_integer_keys() -> None:
    numpy = pytest.importorskip("numpy")
    cell = _NEW_YORK.cell(40.7, -74)
    # what the keys of a pandas count are: the page's JSON takes no such number
    (area,) = _NEW_YORK.areas({numpy.int64(cell): 3})
    assert type(area.key) is int
    assert _NEW_YORK.count(numpy.array([40.7]), numpy.array([-74])) == {cell: 1}
    assert isinstance(area.polygons, MapHexagon)
    assert json.dumps(area.polygons.cell) == str(cell)


def test_a_hexagon_across_the_date_line_is_one_cell_with_a_piece_on_each_side() -> None:
    grid = HexagonGrid(width=500_000, latitude=0)
    assert grid.cell(0, 180) == grid.cell(0, -180)
    cut = next(
        area
        for latitude in (0, 4)  # one row in two has a hexagon there
        for area in grid.areas({grid.cell(latitude, 180): 1})
        if len(area.polygons.pieces) > 1
    )
    west, east = sorted((box[0], box[2]) for box in cut.polygons.boxes)
    assert west[0] == -180
    assert east[1] == 180
    # and the map fits both together
    center, span, _height = MapView.point_bounds([], None, None, [cut])
    assert abs(center.longitude) == pytest.approx(180)
    assert span == pytest.approx(1 / grid.columns)


def test_a_map_finds_the_hexagon_clicked() -> None:
    places = [(40.7, -74), (40.8, -73.9)]
    view = MapView(areas=_NEW_YORK.areas({_NEW_YORK.cell(*place): 1 for place in places}))
    clicked: list[object] = []
    view.area_clicked.connect(lambda area: clicked.append(area.key))
    for latitude, longitude in [*places, (0, 0)]:
        view.click_at(latitude, longitude, None)
    assert clicked == [_NEW_YORK.cell(*place) for place in places]


@pytest.mark.parametrize("width", [0, -500, 0.5, math.nan, math.inf])
def test_a_grid_refuses_a_width_that_makes_no_hexagon(width: float) -> None:
    with pytest.raises(ValueError, match="meters wide"):
        HexagonGrid(width=width, latitude=0)


def test_a_grid_refuses_hexagons_too_wide_for_the_world() -> None:
    with pytest.raises(ValueError, match="too few"):
        HexagonGrid(width=10_000_000, latitude=60)


@pytest.mark.parametrize("latitude", [86, 139, math.nan])
def test_a_grid_refuses_a_latitude_out_of_the_map(latitude: float) -> None:
    with pytest.raises(ValueError, match="at the latitude"):
        HexagonGrid(width=500, latitude=latitude)
