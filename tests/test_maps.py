"""Map coordinates and the state saved independently of a renderer."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from composeui.core._views.graphics import (
    MAP_NO_VALUE_COLOR,
    MAP_POINT_COLOR,
    MAP_POINT_RADIUS,
    map_marks,
    selected_indexes,
)
from composeui.core._views.mapareas import area_at
from composeui.core._views.mapbackground import country_polygons
from composeui.core.colorscale import ColorScale, LogSpacing
from composeui.core.model import InvalidStateError
from composeui.core.registry import RendererType
from composeui.core.view import (
    OPEN_STREET_MAP,
    MapArea,
    MapMarker,
    MapPoint,
    MapView,
    SelectionMode,
    TileServer,
)
from composeui.core.webwidget import PageNeeds
from tests.maps import MapMainView

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from composeui.core._views.mapareas import MapKey


@pytest.mark.parametrize(
    ("latitude", "longitude"), [(90, 0), (0, 181), (float("nan"), 0), (0, float("inf"))]
)
def test_maps_refuse_coordinates_outside_web_mercator(latitude: float, longitude: float) -> None:
    with pytest.raises(ValueError, match="must be"):
        MapPoint(latitude=latitude, longitude=longitude)


@pytest.mark.parametrize("value", [float("inf"), float("-inf")])
def test_map_markers_refuse_an_infinite_value(value: float) -> None:
    with pytest.raises(ValueError, match="finite value"):
        MapMarker(latitude=0, longitude=0, value=value)


@pytest.mark.parametrize("radius", [0, -1, float("nan"), float("inf")])
def test_map_markers_refuse_a_radius_that_is_not_positive(radius: float) -> None:
    with pytest.raises(ValueError, match="positive number of pixels"):
        MapMarker(latitude=0, longitude=0, radius=radius)


def test_a_marker_without_a_number_has_no_value() -> None:
    assert MapMarker(latitude=0, longitude=0, value=float("nan")).value is None


def test_a_marker_keeps_a_numpy_key_as_a_number_that_a_study_can_save() -> None:
    np = pytest.importorskip("numpy")
    marker = MapMarker(latitude=0, longitude=0, key=np.int64(7))
    assert json.dumps(marker.key) == "7"


def test_a_marker_refuses_a_key_that_a_study_cannot_name() -> None:
    with pytest.raises(TypeError):
        MapMarker(latitude=0, longitude=0, key=1.5)  # type: ignore[arg-type]  # ty: ignore[invalid-argument-type]


def _marker(key: MapKey | None) -> MapMarker:
    return MapMarker(latitude=0, longitude=0, key=key)


@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        (None, []),
        # a second click on the point selected keeps it, as in a table
        (SelectionMode.SINGLE, [["a"], [2]]),
        (SelectionMode.MULTIPLE, [["a"], [], ["a"], ["a", 2]]),
    ],
)
def test_clicks_select_points_by_their_key(
    mode: SelectionMode | None, expected: list[list[MapKey]]
) -> None:
    view = MapView(selection_mode=mode)
    changes: list[Sequence[MapKey]] = []
    clicked: list[MapPoint] = []
    view.selection_changed.connect(lambda keys: changes.append(list(keys)))
    view.point_clicked.connect(clicked.append)
    points: list[MapPoint] = [_marker("a"), _marker("a"), _marker("a"), _marker(2)]
    # neither has a key: the click selects nothing, and tells the point all the same
    points += [_marker(None), MapPoint(latitude=0, longitude=0)]
    for point in points:
        view.click_at(0, 0, point)
    view.click_at(0, 0, None)  # beside the points: the selection stays
    assert changes == expected
    assert view.selected_keys == (expected[-1] if expected else [])
    assert clicked == points


def test_the_app_sets_the_selection_without_a_signal_and_new_points_keep_it() -> None:
    view = MapView(selection_mode=SelectionMode.MULTIPLE, points=[_marker("a"), _marker("b")])
    changes: list[Sequence[MapKey]] = []
    view.selection_changed.connect(changes.append)
    view.selected_keys = ("b", "b", "gone")
    assert view.selected_keys == ["b", "gone"]
    assert selected_indexes(view.points, view.selected_keys) == [1]
    view.points = [_marker("gone"), MapPoint(latitude=0, longitude=0), _marker("gone")]
    assert view.selected_keys == ["b", "gone"]
    assert selected_indexes(view.points, view.selected_keys) == [0, 2]
    assert changes == []


def test_a_map_that_selects_a_single_point_holds_one_key() -> None:
    view = MapView(selected_keys=["a", "b"])
    view.selection_mode = SelectionMode.SINGLE
    assert view.selected_keys == ["a"]
    with pytest.raises(ValueError, match="selects a single point"):
        view.selected_keys = ["a", "b"]
    assert view.selected_keys == ["a"]


def test_a_study_keeps_the_keys_that_the_map_still_selects(tmp_path: Path) -> None:
    original = MapMainView()
    original.map.selected_keys = [3, "b"]
    path = tmp_path / "selection.maps"
    original.save_state(path)
    several = MapMainView()
    several.load_state(path)
    assert several.map.selected_keys == [3, "b"]
    single = MapMainView()
    single.map.selection_mode = SelectionMode.SINGLE
    single.load_state(path)
    assert single.map.selected_keys == [3]


def test_a_study_whose_key_is_no_text_or_integer_is_refused(tmp_path: Path) -> None:
    view = MapMainView()
    view.map.selected_keys = ["b"]
    path = tmp_path / "damaged.maps"
    view.save_state(path)
    path.write_text(path.read_text(encoding="utf-8").replace('"b"', "[1]"), encoding="utf-8")
    with pytest.raises(InvalidStateError):
        view.load_state(path)
    assert view.map.selected_keys == ["b"]


def test_a_map_without_values_shows_its_points_in_one_color_and_no_legend() -> None:
    points = [
        MapPoint(latitude=0, longitude=0),
        MapMarker(latitude=1, longitude=1, radius=8, text="Pickup"),
    ]

    marks = map_marks(points, ColorScale.sequential())

    assert marks.colors == [MAP_POINT_COLOR, MAP_POINT_COLOR]
    assert marks.radii == [MAP_POINT_RADIUS, 8]
    assert marks.texts == ["", "Pickup"]
    assert marks.legend is None


def test_a_map_colors_its_values_from_the_lowest_to_the_highest() -> None:
    scale = ColorScale(("#000000", "#ffffff"))
    points = [
        MapMarker(latitude=0, longitude=0, value=30),
        MapMarker(latitude=0, longitude=1, value=10),
        MapMarker(latitude=0, longitude=2, value=20),
        MapMarker(latitude=0, longitude=3),
        MapPoint(latitude=0, longitude=4),
    ]

    marks = map_marks(points, scale)

    assert marks.colors == [
        "#ffffff",
        "#000000",
        "#808080",
        MAP_NO_VALUE_COLOR,
        MAP_NO_VALUE_COLOR,
    ]
    assert marks.legend == (10, 30)


def test_a_map_colors_its_values_on_the_scale_s_own_range() -> None:
    scale = ColorScale(("#000000", "#ffffff"), low=0, high=40)
    points = [
        MapMarker(latitude=0, longitude=0, value=10),
        MapMarker(latitude=0, longitude=1, value=50),
    ]

    marks = map_marks(points, scale)

    assert marks.colors == ["#404040", "#ffffff"]
    assert marks.legend == (0, 40)


@pytest.mark.parametrize("zoom", [-1, 20, float("nan"), float("inf")])
def test_maps_refuse_invalid_zoom(zoom: float) -> None:
    view = MapView()
    with pytest.raises(ValueError, match="must be"):
        view.zoom = zoom


@pytest.mark.parametrize("opacity", [-0.1, 1.1, float("nan")])
def test_maps_refuse_an_opacity_outside_0_to_1(opacity: float) -> None:
    view = MapView()
    with pytest.raises(ValueError, match="must be"):
        view.point_opacity = opacity


@pytest.mark.parametrize("longitude", [-181, 181, float("nan")])
def test_maps_refuse_a_longitude_of_the_world_out_of_range(longitude: float) -> None:
    view = MapView()
    with pytest.raises(ValueError, match="must be"):
        view.world_longitude = longitude


@pytest.mark.parametrize("automatic", [False, True])
def test_map_state_restores_the_viewport_but_not_data_or_tile_settings(
    tmp_path: Path, automatic: bool
) -> None:
    original = MapMainView()
    center = MapPoint(latitude=48.86, longitude=2.35)
    original.map.center = None if automatic else center
    original.map.zoom = None if automatic else 12
    original.map.points = [center]
    original.map.background = OPEN_STREET_MAP
    original.map.user_agent = "Other app"
    original.map.height = 500
    original.map.point_opacity = 1
    original.map.world_longitude = 160
    path = tmp_path / "map.json"
    original.save_state(path)
    saved = json.loads(path.read_text())["views"]
    assert "points" not in saved["map"]
    assert "point_opacity" not in saved["map"]
    assert "world_longitude" not in saved["map"]
    restored = MapMainView()
    restored.load_state(path)
    assert restored.map.center == (None if automatic else center)
    assert restored.map.zoom == (None if automatic else 12)
    assert restored.map.points == [MapPoint(latitude=40.73, longitude=-73.98)]
    assert restored.map.background is None
    assert restored.map.user_agent != "Other app"
    assert restored.map.height == 400


@pytest.mark.parametrize(
    ("coordinates", "override", "expected"),
    [
        ([], None, (0, 0, 1, 1)),
        ([], (40, -74), (40, -74, 1, 1)),
        ([(10, 179)], None, (10, 179, 0, 0)),
        ([(10, 179), (10, 179)], None, (10, 179, 0, 0)),
        ([(0, -10), (0, 10)], None, (0, 0, 20 / 360, 0)),
        ([(10, 179), (10, -179)], None, (10, -180, 2 / 360, 0)),
        ([(0, 0), (60, 0)], None, (35.264389682754654, 0, 0, 0.20960035913949132)),
        ([(0, 10), (60, 20)], (0, 0), (0, 0, 40 / 360, 0.41920071827898264)),
        ([(85.05112878, -1), (85.05112878, 1)], None, (85.05112878, 0, 2 / 360, 0)),
    ],
)
def test_map_bounds_follow_mercator_and_the_shortest_longitude_arc(
    coordinates: list[tuple[float, float]],
    override: tuple[float, float] | None,
    expected: tuple[float, float, float, float],
) -> None:
    points = [MapPoint(latitude=lat, longitude=lon) for lat, lon in coordinates]
    override_center = (
        None if override is None else MapPoint(latitude=override[0], longitude=override[1])
    )
    center, span_x, span_y = MapView.point_bounds(points, override_center)
    assert (center.latitude, center.longitude, span_x, span_y) == pytest.approx(expected)


@pytest.mark.parametrize(
    ("longitudes", "world_longitude", "expected"),
    [
        # more than half of the world: the longitude chosen, and all the points around it
        ([-80, 0, 100, 140], 160, (160, 320 / 360)),
        ([-80, 0, 100, 140], -180, (-180, 1)),
        ([-80, 0, 100, 140], None, (30, 220 / 360)),
        # less than half of the world: the points alone, also across the date line
        ([-80, 0, 99], 160, (9.5, 179 / 360)),
        ([10, 20], 160, (15, 10 / 360)),
        ([170, -170], 0, (-180, 20 / 360)),
        ([], 160, (160, 1)),
    ],
)
def test_a_map_of_the_world_centers_on_the_longitude_chosen(
    longitudes: list[float], world_longitude: float | None, expected: tuple[float, float]
) -> None:
    points = [MapPoint(latitude=10, longitude=longitude) for longitude in longitudes]
    center, span_x, _span_y = MapView.point_bounds(points, None, world_longitude)
    assert (center.longitude, span_x) == pytest.approx(expected)


def test_the_center_chosen_wins_over_the_longitude_of_the_world() -> None:
    points = [MapPoint(latitude=0, longitude=longitude) for longitude in (-80, 0, 100, 140)]
    chosen = MapPoint(latitude=5, longitude=20)
    assert MapView.point_bounds(points, chosen, 160) == MapView.point_bounds(points, chosen)


@pytest.mark.parametrize(
    ("span_x", "span_y", "width", "height", "expected"),
    [
        (0, 0, 640, 400, 12),
        (1 / 8, 0, 1088, 100, 5),
        (0, 1 / 8, 100, 576, 4),
        (1 / 8, 1 / 8, 1088, 576, 4),
        (1, 1, 1, 1, 0),
        (1e-12, 1e-12, 640, 400, 19),
    ],
)
def test_fitted_zoom_leaves_padding_and_respects_zoom_limits(
    span_x: float, span_y: float, width: int, height: int, expected: float
) -> None:
    assert MapView.fitted_zoom(span_x, span_y, width, height) == pytest.approx(expected)


def test_terminal_omits_the_map_without_losing_other_views() -> None:
    pytest.importorskip("textual")
    view = MapMainView()
    view.render(RendererType.TEXTUAL)
    assert view.map.renderer is None
    assert view.move.renderer is not None


def test_a_map_colors_by_the_logarithm_from_its_lowest_value_over_0() -> None:
    scale = ColorScale(("#000000", "#ffffff"), spacing=LogSpacing())
    points = [
        MapMarker(latitude=0, longitude=index, value=value)
        for index, value in enumerate([0, 1, 10, 100])
    ]
    marks = map_marks(points, scale)
    assert marks.colors == ["#000000", "#000000", "#808080", "#ffffff"]
    assert marks.legend == (1, 100)

    # none over 0: as a map without values
    marks = map_marks(points[:1], scale)
    assert (marks.colors, marks.legend) == ([MAP_POINT_COLOR], None)


@pytest.mark.parametrize(
    "address",
    [
        "https://tiles.example.org/tiles.png",
        "https://tiles.example.org/{z}/{x}.png",
        "https://tiles.example.org/{z}/{x}/{y}/{y}.png",
        "https://{s}.example.org/{z}/{x}/{y}.png",
        "https://{z}.example.org/{x}/{y}.png",
        "https://tiles.example.org{z}/{x}/{y}.png",
        "https://tiles.example.org./{z}/{x}/{y}.png",
        "https://tile\u017f.example.org/{z}/{x}/{y}.png",
        "https://tiles.example.org/{z}/{x}/{y}\u00a0.png",
        "https://tiles.example.org/{z}/{x}/{-y}.png",
        "tiles.example.org/{z}/{x}/{y}.png",
        "file:///tiles/{z}/{x}/{y}.png",
    ],
)
def test_an_address_that_gives_no_tile_is_refused(address: str) -> None:
    with pytest.raises(ValueError, match="isn't the address of tiles"):
        TileServer(address, attribution="© Example")


def test_a_tile_server_names_the_site_that_the_app_agrees_to() -> None:
    server = TileServer(
        "http://Tiles.example.org:8080/maps/{z}/{y}/{x}.jpg?key=a1", attribution="© Example"
    )
    assert server.site == "http://tiles.example.org:8080"
    assert PageNeeds(data_from=[server.site]).data_from == (server.site,)


def test_the_countries_of_a_map_hold_the_land_and_not_the_sea() -> None:
    land = MapArea(polygons=country_polygons())
    paris, chukotka, atlantic = (48.86, 2.35), (67.5, -179), (40, -40)
    assert area_at([land], *paris) == 0
    assert area_at([land], *chukotka) == 0  # past the date line
    assert area_at([land], *atlantic) is None


def test_an_attribution_opens_only_a_page_of_the_web() -> None:
    with pytest.raises(ValueError, match="attribution_url"):
        TileServer(
            "https://tiles.example.org/{z}/{x}/{y}.png",
            attribution="© Example",
            attribution_url="javascript:alert(1)",
        )
