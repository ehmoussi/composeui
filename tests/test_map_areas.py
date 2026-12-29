"""The areas of a map: their geometry, their GeoJSON, their values and their selection."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

import attrs
import pytest

from composeui.core._views.graphics import area_marks
from composeui.core._views.mapareas import MAP_LATITUDE_LIMIT, area_at
from composeui.core.colorscale import ColorScale, LogSpacing
from composeui.core.geojson import areas_of
from composeui.core.view import MapArea, MapPoint, MapView, SelectionMode
from tests.maps import AreasMapMainView

if TYPE_CHECKING:
    from pathlib import Path


def _box(west: float, south: float, east: float, north: float) -> list[tuple[float, float]]:
    return [(west, south), (east, south), (east, north), (west, north), (west, south)]


def _feature(geometry: object, **properties: object) -> dict[str, Any]:
    return {"type": "Feature", "properties": properties, "geometry": geometry}


def _collection(*features: object) -> dict[str, Any]:
    return {"type": "FeatureCollection", "features": list(features)}


_SQUARE = {"type": "Polygon", "coordinates": [_box(0, 0, 1, 1)]}


def test_a_place_is_in_an_area_but_not_in_its_hole_and_in_the_last_of_two() -> None:
    ring = MapArea(polygons=[[_box(0, 0, 10, 10), _box(4, 4, 6, 6)], [_box(20, 0, 30, 10)]])
    over = MapArea(polygons=[[_box(8, 0, 12, 10)]])
    areas = [ring, over]
    assert area_at(areas, 5, 2) == 0
    assert area_at(areas, 5, 5) is None  # the hole
    assert area_at(areas, 5, 25) == 0  # the island
    assert area_at(areas, 5, 15) is None
    assert area_at(areas, 5, 9) == 1
    assert area_at(areas, 11, 2) is None


def test_the_sides_of_an_area_are_straight_on_the_map_not_in_degrees() -> None:
    triangle = MapArea(polygons=[[[(0, 0), (80, 80), (0, 80)]]])
    # halfway down the map between 0 and 80 is the latitude 57, not 40
    assert area_at([triangle], 50, 40) is None
    assert area_at([triangle], 60, 40) == 0


@pytest.mark.parametrize(
    "polygon",
    [
        [_box(170, 0, 190, 10), _box(178, 4, 182, 6)],
        [_box(-190, 0, -170, 10), _box(-182, 4, -178, 6)],
        [
            [(170, 0), (-170, 0), (-170, 10), (170, 10)],
            [(178, 4), (-178, 4), (-178, 6), (178, 6)],
        ],
        [_box(170, 0, 190, 10), _box(-182, 4, -178, 6)],
    ],
    ids=["past 180", "past -180", "wrapped", "a hole a turn away"],
)
def test_an_area_across_the_date_line_is_cut_in_two(polygon: list[Any]) -> None:
    area = MapArea(polygons=[polygon])
    assert sorted(area.polygons.boxes) == [(-180, 0, -170, 10), (170, 0, 180, 10)]
    assert area_at([area], 5, -175) == 0
    assert area_at([area], 5, 175) == 0
    assert area_at([area], 5, 179) is None  # the hole, on each side
    assert area_at([area], 5, -179) is None
    assert area_at([area], 5, 0) is None


def test_the_date_line_cuts_a_side_where_the_map_draws_it() -> None:
    area = MapArea(polygons=[[[(170, 0), (-170, 60), (170, 60)]]])
    # halfway down the map between 0 and 60 is the latitude 35, not 30
    norths = {round(y, 2) for piece in area.polygons.pieces for x, y in piece[0] if abs(x) == 180}
    assert norths == {35.26, 60}


def test_a_hole_on_one_side_of_the_date_line_stays_on_this_side() -> None:
    area = MapArea(polygons=[[_box(170, 0, 190, 10), _box(172, 4, 174, 6)]])
    assert sorted(len(piece) for piece in area.polygons.pieces) == [1, 2]
    assert area_at([area], 5, 173) is None
    assert area_at([area], 5, -173) == 0


def test_an_area_around_a_pole_stays_in_one_piece_up_to_the_map_s_edge() -> None:
    polar = MapArea(polygons=[[[(-180, -90), (180, -90), (180, -70), (0, -65), (-180, -70)]]])
    assert len(polar.polygons.pieces) == 1
    assert area_at([polar], -80, 120) == 0
    assert area_at([polar], -60, 120) is None
    assert polar.polygons.boxes[0][1] == -MAP_LATITUDE_LIMIT
    # without the sides down to the pole, no cut closes it
    ring = ((0, -65), (120, -70), (-120, -70))
    assert MapArea(polygons=[[ring]]).polygons.pieces == ((ring,),)


@pytest.mark.parametrize(
    ("polygons", "message"),
    [
        ([], "3 points or more"),
        ([[[(0, 0), (1, 1), (0, 0)]]], "3 points or more"),
        ([[[(650000, 6860000), (650010, 6860000), (650000, 6860010)]]], "in degrees"),
        ([[[(0, 0), (1, float("nan")), (1, 1)]]], "in degrees"),
    ],
    ids=["none", "a line", "in meters", "NaN"],
)
def test_an_area_refuses_polygons_that_no_map_shows(polygons: list[Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        MapArea(polygons=polygons)


def test_an_area_reads_an_altitude_a_missing_value_and_a_numpy_key() -> None:
    np = pytest.importorskip("numpy")
    ring = [(0, 0, 35), (1, 0, 35), (1, 1, 35)]
    area = MapArea(polygons=[[ring]], value=float("nan"), key=np.int64(3))
    assert area.polygons.pieces == ((((0, 0), (1, 0), (1, 1)),),)
    assert area.value is None
    assert type(area.key) is int


def test_an_area_refuses_an_infinite_value() -> None:
    with pytest.raises(ValueError, match="MapArea of value inf"):
        MapArea(polygons=[[_box(0, 0, 1, 1)]], value=float("inf"))


def test_areas_of_reads_the_polygons_of_a_file_and_joins_the_values(tmp_path: Path) -> None:
    islands = {"type": "MultiPolygon", "coordinates": [[_box(2, 0, 3, 1)], [_box(4, 0, 5, 1)], []]}
    mixed = {
        "type": "GeometryCollection",
        "geometries": [{"type": "Point", "coordinates": [0, 0]}, _SQUARE],
    }
    path = tmp_path / "districts.geojson"
    content = _collection(
        _feature(_SQUARE, code="01", nom="Été", rank=1.0),
        _feature(islands, code="02", nom=None),
        _feature({"type": "Point", "coordinates": [0, 0]}, code="03", nom="A point"),
        _feature(None, code="04", nom="No place"),
        _feature(mixed, nom="No code"),
    )
    path.write_text("\ufeff" + json.dumps(content, ensure_ascii=False), encoding="utf-8")
    areas = areas_of(path, key="code", text="nom", values={"01": 5, "03": 1})
    read = [(area.key, area.text, area.value, len(area.polygons.pieces)) for area in areas]
    assert read == [("01", "Été", 5, 1), ("02", "", None, 2), (None, "No code", None, 1)]
    # a whole number written with a decimal point
    assert areas_of(str(path), key="rank", values={1: 5})[0].key == 1


def test_areas_of_names_the_areas_by_the_id_of_their_features() -> None:
    feature = {**_feature(_SQUARE), "id": 7}
    assert [area.key for area in areas_of(feature)] == [7]
    assert areas_of(_collection(), values={"a": 1}) == []
    assert areas_of(_feature({"type": "Polygon", "coordinates": []})) == []


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("{", r"areas\.geojson"),
        ("[" * 1000, "nested too deep"),
        ("[]", "FeatureCollection"),
        (json.dumps({"type": "FeatureCollection"}), "FeatureCollection"),
        (json.dumps(_SQUARE), "FeatureCollection"),
        (json.dumps(_collection(_feature(_SQUARE), 3)), "feature 2"),
        (json.dumps(_collection(_feature({"type": "Polygon"}))), "feature 1: 'coordinates'"),
        (
            json.dumps(_collection(_feature({"type": "Polygon", "coordinates": [[1, 2, 3]]}))),
            "feature 1",
        ),
    ],
)
def test_areas_of_refuses_a_damaged_file(tmp_path: Path, content: str, message: str) -> None:
    path = tmp_path / "areas.geojson"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        areas_of(path)


def test_areas_of_refuses_a_property_or_values_of_no_area() -> None:
    content = _collection(_feature(_SQUARE, code="75101"))
    with pytest.raises(ValueError, match=r"'insee': their properties are \['code'\]"):
        areas_of(content, key="insee")
    with pytest.raises(ValueError, match=r"such as '75101'.* such as 75101"):
        areas_of(content, key="code", values={75101: 3})
    assert areas_of(content, key="code", values={})[0].value is None


def test_a_new_value_keeps_the_polygons_of_an_area() -> None:
    area = MapArea(polygons=[[_box(0, 0, 1, 1)]], value=1)
    assert attrs.evolve(area, value=2).polygons is area.polygons


def test_a_map_colors_the_areas_with_a_value_on_their_own_scale() -> None:
    main_view = AreasMapMainView()
    marks = area_marks(main_view.map.areas, main_view.map.area_color_scale)
    assert marks.colors == ["#ff0000", "#00ff00", "#9ca3af"]
    assert marks.legend == (0, 1)
    plain = area_marks([attrs.evolve(main_view.map.areas[0], value=None)], ColorScale.sequential())
    assert (plain.colors, plain.legend) == (["#2563eb"], None)
    # by the logarithm, from the lowest value over 0
    areas = [attrs.evolve(main_view.map.areas[0], value=value) for value in (0, 1, 10, 100)]
    log = area_marks(areas, ColorScale(("#000000", "#ffffff"), spacing=LogSpacing()))
    assert log.colors == ["#000000", "#000000", "#808080", "#ffffff"]
    assert log.legend == (1, 100)


def test_a_click_where_no_point_is_selects_the_area() -> None:
    view = AreasMapMainView().map
    clicked: list[str] = []
    view.area_clicked.connect(lambda area: clicked.append(area.text))
    signals: list[str] = []
    view.clicked.connect(lambda: signals.append("clicked"))
    view.selection_changed.connect(lambda: signals.append("selection_changed"))
    view.area_clicked.connect(lambda: signals.append("area_clicked"))
    view.click_at(48.86, 2.36, None)
    assert signals == ["clicked", "selection_changed", "area_clicked"]
    view.click_at(48.86, 2.34, None)  # the hole
    assert view.selected_keys == ["east"]
    view.click_at(48.86, 2.36, view.points[0])  # a point without a key, over the area
    assert view.selected_keys == ["east"]
    view.click_at(48.86, 2.31, None)  # the area without a key
    assert view.selected_keys == ["east"]
    view.click_at(48.86, 2.36, None)
    assert view.selected_keys == []
    assert clicked == ["East", "", "East"]


def test_a_click_on_an_area_selects_nothing_without_a_selection_mode() -> None:
    view = MapView(areas=[MapArea(polygons=[[_box(0, 0, 1, 1)]], key="a")])
    clicked: list[object] = []
    view.area_clicked.connect(lambda area: clicked.append(area.key))
    view.click_at(0.5, 0.5, None)
    assert clicked == ["a"]
    assert view.selected_keys == []


def test_a_study_keeps_the_areas_selected_and_not_the_areas(tmp_path: Path) -> None:
    main_view = AreasMapMainView()
    main_view.map.selected_keys = ["east"]
    main_view.save_state(tmp_path / "study.maps")
    loaded = AreasMapMainView()
    loaded.map.areas = []
    loaded.load_state(tmp_path / "study.maps")
    assert loaded.map.selected_keys == ["east"]
    assert loaded.map.areas == []


def _bounds(
    *boxes: tuple[float, float, float, float], points: tuple[float, ...] = (), **center: Any
) -> tuple[float, float]:
    """Get the longitude at the middle of a map, and the width it shows, in degrees."""
    areas = [MapArea(polygons=[[_box(*box)]]) for box in boxes]
    marks = [MapPoint(latitude=0, longitude=longitude) for longitude in points]
    middle, width, _height = MapView.point_bounds(
        marks, center.get("center"), center.get("world_longitude"), areas
    )
    return round(middle.longitude, 6), round(width * 360, 6)


def test_the_map_fits_its_areas_and_its_points() -> None:
    assert _bounds((10, 0, 20, 10)) == (15, 10)
    assert _bounds((10, 0, 20, 10), points=(40,)) == (25, 30)
    assert _bounds((170, 0, 190, 10)) == (-180, 20)
    # a wide area holds a narrow one: the gap starts at the end of the wide one
    assert _bounds((0, 0, 100, 10), (10, 0, 20, 10)) == (50, 100)
    assert _bounds((-180, 0, 180, 10)) == (0, 360)
    assert _bounds((-180, 0, -90, 10), (-90, 0, 45, 10), (45, 0, 180, 10)) == (0, 360)
    assert _bounds((5, 5, 5, 5)) == (5, 0)  # a file can hold an area without a surface
    around = MapPoint(latitude=0, longitude=0)
    assert _bounds((10, 0, 20, 10), center=around) == (0, 40)


def test_a_map_of_areas_of_the_world_centers_on_the_longitude_chosen() -> None:
    # the areas leave 40 degrees empty around the opposite of 160
    assert _bounds((0, 0, 200, 10), (200, 0, 320, 10), world_longitude=160) == (160, 320)
    # an area holds the opposite of 90: only the whole world shows it
    assert _bounds((0, 0, 200, 10), (200, 0, 320, 10), world_longitude=90) == (90, 360)


def test_the_height_of_a_map_of_areas_holds_their_north_and_south() -> None:
    area = MapArea(polygons=[[_box(0, 0, 1, 60)]])
    _center, _width, height = MapView.point_bounds([], None, None, [area])
    assert height == pytest.approx(0.2096, abs=1e-4)


def test_a_map_refuses_an_opacity_of_its_areas_outside_0_to_1() -> None:
    with pytest.raises(ValueError, match="area_opacity"):
        MapView(area_opacity=1.1)


def test_a_map_selects_a_point_and_an_area_of_the_same_key_together() -> None:
    view = AreasMapMainView().map
    view.selection_mode = SelectionMode.SINGLE
    view.click_at(48.86, 2.36, None)
    view.click_at(48.86, 2.349, None)
    assert view.selected_keys == ["west"]
