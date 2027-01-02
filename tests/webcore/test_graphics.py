"""Tests of the web map and mesh view."""

from __future__ import annotations

import itertools
import json
import math
import struct
import sys
import threading
import weakref
from typing import TYPE_CHECKING, Any, Optional, Union, cast

import attrs
import pytest

pytest.importorskip("starlette")
# Starlette's test client: httpx2, which needs Python 3.11, or httpx before it
pytest.importorskip("httpx2" if sys.version_info >= (3, 11) else "httpx")

from composeui.core._views import meshes
from composeui.core._views.graphics import MapMarks, map_marks
from composeui.core.application import WebSettings
from composeui.core.chartcolors import SERIES_COLORS
from composeui.core.colorscale import ColorScale, SymlogSpacing
from composeui.core.hexagons import HexagonGrid
from composeui.core.view import (
    OPEN_STREET_MAP,
    ButtonView,
    CameraPreset,
    CameraSide,
    CellType,
    CountryOutlines,
    FieldLocation,
    LabelView,
    MainView,
    MapArea,
    MapBackground,
    MapMarker,
    MapPoint,
    MapView,
    Mesh,
    MeshCamera,
    MeshField,
    MeshPick,
    MeshView,
    OtherCells,
    PageView,
    Router,
    TileServer,
    UndeformedEdges,
    UndeformedSurface,
    child,
    define_view,
)
from composeui.core.webwidget import PageNeeds
from composeui.webcore._renderers import graphics
from composeui.webcore.order import LOST_HEADER, PAGE_HEADER, SHOWN_HEADER
from composeui.webcore.rendertarget import call_in_session
from composeui.webcore.session import WebSession
from composeui.webcore.webapplication import WebApplication
from tests.leftpages import LeftPagesMainView
from tests.maps import (
    HEXAGON,
    HEXAGONS,
    AreasMapMainView,
    ColoredMapMainView,
    HexagonsMapMainView,
    MapMainView,
    SelectingMapMainView,
    square,
)
from tests.skinnedmesh import skinned_cubes
from tests.webcore.support import _Browser, _element, _find, _session_of, _show_pages, _widget_id

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Sequence

    if sys.version_info >= (3, 11):
        import httpx2 as httpx
    else:
        import httpx
    from starlette.applications import Starlette
    from starlette.testclient import TestClient

    from tests.beam import BeamMainView


def test_map_http_updates_the_viewport_and_shows_the_tile_attribution() -> None:
    view = MapMainView()
    app = WebApplication(build_main_view=lambda: view)
    with _Browser(app.create_starlette_app()) as client:
        response = client.get("/")
        widget = _widget_id(view.map.renderer)
        figure = _element(response.text, widget)
        attributes = next(attrs for _tag, attrs in figure.descendants if "data-map" in attrs)
        data_map = attributes["data-map"]
        assert data_map is not None
        spec = json.loads(data_map)
        assert _map_part(response.text, widget, "places")[0] == [[-73.98, 40.73]]
        assert spec["tiles"] is None
        move = {"event": "viewport", "number": str(spec["number"]), "zoom": "12"}
        assert "OpenStreetMap contributors" not in figure.text
        response = client.post(
            f"/_composeui/widget/{widget}",
            data={**move, "latitude": "48.86", "longitude": "2.35"},
        )
        assert response.is_success
        center = view.map.center
        assert center is not None
        assert center.latitude == 48.86
        assert center.longitude == 2.35
        assert view.map.zoom == 12
        assert "Zoom 12" in response.text
        assert _find(response.text, widget) is None
        view.map.background = OPEN_STREET_MAP
        response = client.get("/")
        assert "© OpenStreetMap contributors" in response.text
        assert 'href="https://www.openstreetmap.org/copyright"' in response.text


_EXAMPLE_TILES = "https://tiles.example.org/{z}/{x}/{y}.png?key=a1"


def test_a_map_shows_the_tiles_and_the_attribution_of_the_app_s_server() -> None:
    view = MapMainView()
    view.map.background = TileServer(_EXAMPLE_TILES, attribution="© <b>Example</b>")
    settings = WebSettings(page_needs=PageNeeds(data_from=["https://tiles.example.org"]))
    app = WebApplication(build_main_view=lambda: view, settings=settings)
    with _Browser(app.create_starlette_app()) as client:
        text = client.get("/").text
        spec = _map_spec(text, _widget_id(view.map.renderer))
        assert (spec["tiles"], spec["countries"]) == (_EXAMPLE_TILES, False)
        assert "© &lt;b&gt;Example&lt;/b&gt;" in text


@pytest.mark.parametrize(
    ("background", "has_countries"), [(CountryOutlines(), True), (None, False)]
)
def test_a_map_without_a_tile_server_asks_no_tile(
    background: MapBackground | None, has_countries: bool
) -> None:
    view = MapMainView()
    view.map.background = background
    app = WebApplication(build_main_view=lambda: view)
    with _Browser(app.create_starlette_app()) as client:
        spec = _map_spec(client.get("/").text, _widget_id(view.map.renderer))
        assert (spec["tiles"], spec["countries"]) == (None, has_countries)


def test_a_map_asks_no_tile_of_a_server_that_the_app_did_not_agree_to(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("composeui.webcore.pagefiles._REFUSED", set())
    view = MapMainView()
    view.map.background = TileServer(
        "https://refused.example.org/{z}/{x}/{y}.png", attribution="© Example"
    )
    app = WebApplication(build_main_view=lambda: view)
    with _Browser(app.create_starlette_app()) as client:
        text = client.get("/").text
        spec = _map_spec(text, _widget_id(view.map.renderer))
        assert spec["tiles"] is None
        assert spec["countries"]
        assert "© Example" not in text
    assert "page_needs=cui.PageNeeds(data_from=['https://refused.example.org'])" in caplog.text


def _map_part(text: str, widget: str, name: str) -> tuple[Any, int]:
    """Get a part of the map that `text` brings, such as its points' places, and its number."""
    attributes = _element(text, f"{widget}-{name}").attributes
    return json.loads(attributes["data-content"] or ""), int(attributes["data-number"] or "")


def _parts_in(text: str, widget: str) -> set[str]:
    """Get the names of the parts of the map that `text` brings."""
    return {
        name
        for name in ("outlines", "places", "marks")
        if _find(text, f"{widget}-{name}") is not None
    }


def _map_spec(text: str, widget: str) -> dict[str, Any]:
    figure = _element(text, widget)
    attributes = next(attrs for _tag, attrs in figure.descendants if "data-map" in attrs)
    data_map = attributes["data-map"]
    assert data_map is not None
    spec: dict[str, Any] = json.loads(data_map)
    return spec


def test_the_app_s_viewport_of_a_map_wins_over_the_user_s_late_move() -> None:
    view = MapMainView()
    told: list[bool] = []
    view.map.viewport_changed.connect(lambda: told.append(True))
    app = WebApplication(build_main_view=lambda: view)
    with _Browser(app.create_starlette_app()) as client:
        client.get("/")
        widget = _widget_id(view.map.renderer)

        def shown_number() -> int:
            number: int = _map_spec(client.get("/").text, widget)["number"]
            return number

        def move(number: int) -> None:
            data = {"event": "viewport", "latitude": "10", "longitude": "20", "zoom": "5"}
            response = client.post(
                f"/_composeui/widget/{widget}", data={**data, "number": str(number)}
            )
            assert response.is_success

        first = shown_number()
        # new points keep the number: the page keeps the viewport that the user moved to
        view.map.points = [MapPoint(latitude=1, longitude=2)]
        assert shown_number() == first
        view.map.center = None
        second = shown_number()
        assert second != first
        view.map.zoom = None
        third = shown_number()
        assert third != second
        # moved before the page showed the app's viewport
        move(second)
        assert (view.map.center, view.map.zoom, told) == (None, None, [])
        move(third)
        assert (view.map.center, view.map.zoom) == (MapPoint(latitude=10, longitude=20), 5)
        assert told == [True]


@define_view
class _EquatorMap(MapView):
    """The app keeps the equator in the middle."""

    center: Optional[MapPoint] = attrs.field(
        default=None,
        converter=lambda center: None if center is None else attrs.evolve(center, latitude=0),
    )


@define_view
class _EquatorMainView(MainView):
    map: _EquatorMap = child(_EquatorMap, background=None)


def test_a_map_s_page_shows_the_center_that_the_app_s_converter_gives() -> None:
    view = _EquatorMainView()
    told: list[bool] = []
    view.map.viewport_changed.connect(lambda: told.append(True))
    app = WebApplication(build_main_view=lambda: view)
    with _Browser(app.create_starlette_app()) as client:
        number = _map_spec(client.get("/").text, _widget_id(view.map.renderer))["number"]
        widget = _widget_id(view.map.renderer)
        # the app takes back the second move, whose longitude changes by the page's rounding
        for longitude in ("20", "20.000000000000004"):
            data = {"event": "viewport", "latitude": "10", "longitude": longitude, "zoom": "5"}
            answer = client.post(
                f"/_composeui/widget/{widget}", data={**data, "number": str(number)}
            ).text
            spec = _map_spec(answer, widget)
            # another number: the page moves its map to it
            assert spec["number"] != number
            assert (spec["latitude"], spec["longitude"], spec["zoom"]) == (0, 20, 5)
            number = spec["number"]
        assert told == [True]


@define_view
class _PlacesPage(PageView):
    route = "places"
    page_title = "Places"

    map: MapView = child(MapView, title="Places", background=None)


@define_view
class _OtherPage(PageView):
    route = "other"
    page_title = "Other"

    note: LabelView = child(LabelView, text="Nothing here")


@define_view
class _MorePage(_OtherPage):
    route = "more"
    page_title = "More"


@define_view
class _LeftMapRouter(Router):
    places: _PlacesPage = child(_PlacesPage)
    other: _OtherPage = child(_OtherPage)
    more: _MorePage = child(_MorePage)


@define_view
class _LeftMapMainView(MainView):
    app_title = "Left map"
    extension = ".maps"

    router: _LeftMapRouter = child(_LeftMapRouter)


def test_the_app_s_viewport_of_a_map_wins_once_its_page_is_built_again() -> None:
    """The user moved the map on the page before: its post can arrive after."""
    main_view = _LeftMapMainView()
    places = main_view.router.places.map
    session = WebSession(main_view, kept_pages=1)
    widget = _widget_id(places.renderer)
    places.zoom = 3  # the app's: a number that a new renderer doesn't start from
    first = _map_spec(session.page_html(), widget)["number"]
    move = {"number": str(first), "latitude": "10", "longitude": "20", "zoom": "5"}
    session.handle_event(widget, "viewport", move)
    moved = (MapPoint(latitude=10, longitude=20), 5)
    assert (places.center, places.zoom) == moved

    assert _map_spec(_show_pages(session, "other", "more", "places"), widget)["number"] == first

    _show_pages(session, "other", "more")
    assert places.renderer is None
    places.zoom = 8  # the app's, while the page is freed
    assert _map_spec(_show_pages(session, "places"), widget)["number"] != first
    session.handle_event(widget, "viewport", move)
    assert (places.center, places.zoom) == (moved[0], 8)
    session.close()


def test_a_map_built_again_never_gives_its_outlines_a_number_that_another_tab_has() -> None:
    main_view = _LeftMapMainView()
    places = main_view.router.places.map
    session = WebSession(main_view, kept_pages=1)
    widget = _widget_id(places.renderer)
    numbers = {_outlines(session.page_html(), widget)[1]}
    places.areas = AreasMapMainView().map.areas
    numbers.add(_outlines(session.page_html(), widget)[1])

    _show_pages(session, "other", "more")
    assert places.renderer is None
    places.areas = places.areas[1:]  # while the page is freed
    text = _show_pages(session, "places")
    assert _outlines(text, widget)[1] == _map_spec(text, widget)["parts"]["outlines"]
    number = _outlines(text, widget)[1]
    assert number not in numbers
    _show_pages(session, "other", "more")
    assert places.renderer is None
    assert _outlines(_show_pages(session, "places"), widget)[1] == number  # the same outlines
    session.close()


def test_a_map_built_again_numbers_the_points_changed_while_its_page_was_freed() -> None:
    main_view = _LeftMapMainView()
    places = main_view.router.places.map
    session = WebSession(main_view, kept_pages=1)
    widget = _widget_id(places.renderer)
    places.points = [MapMarker(latitude=48.86, longitude=2.35, value=1)]
    old = _map_spec(session.page_html(), widget)["parts"]

    _show_pages(session, "other", "more")
    assert places.renderer is None
    places.points = _revalued(places.points)  # while the page is freed
    marks = _map_spec(_show_pages(session, "places"), widget)["parts"]
    assert marks == old  # one value alone takes the same color
    _show_pages(session, "other", "more")
    assert places.renderer is None
    places.points = [*places.points, *_shifted(places.points)]
    new = _map_spec(_show_pages(session, "places"), widget)["parts"]
    assert new["places"] != old["places"]
    assert new["marks"] != old["marks"]
    assert new["outlines"] == old["outlines"]
    session.close()


def test_a_map_on_a_page_not_shown_reads_its_new_points_only_once_shown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    read: list[int] = []

    def count_marks(points: Sequence[MapPoint], scale: ColorScale) -> MapMarks:
        read.append(len(points))
        return map_marks(points, scale)

    monkeypatch.setattr(graphics, "map_marks", count_marks)
    main_view = _LeftMapMainView()
    places = main_view.router.places.map
    session = WebSession(main_view, kept_pages=3)
    widget = _widget_id(places.renderer)
    session.page_html()
    _show_pages(session, "other")
    read.clear()
    points = [MapMarker(latitude=48.86, longitude=2.35, value=1)] * 7
    call_in_session(session, lambda: setattr(places, "points", points))  # as a job does
    session.poll_jobs()
    assert places.renderer is not None
    assert read == []
    text = _show_pages(session, "places")
    assert read == [7]
    assert len(_map_part(text, widget, "places")[0]) == 7
    session.close()


def test_map_sends_its_points_colors_radii_and_texts_and_shows_the_legend() -> None:
    view = MapMainView()
    view.map.points = [
        MapMarker(latitude=40.73, longitude=-73.98, value=10, radius=8, text="Deep"),
        MapMarker(latitude=40.74, longitude=-73.99, value=30),
        MapMarker(latitude=40.75, longitude=-73.97),
    ]
    view.map.color_scale = ColorScale(("#000000", "#ffffff"))
    view.map.legend_title = "Depth (km)"
    view.map.value_format = "{:.0f} km"
    view.map.point_opacity = 0.8
    app = WebApplication(build_main_view=lambda: view)
    with _Browser(app.create_starlette_app()) as client:
        response = client.get("/")
        widget = _widget_id(view.map.renderer)
        spec = _map_spec(response.text, widget)
        # gray: a point without a value among others with one
        assert _map_part(response.text, widget, "marks")[0] == {
            "colors": ["#000000", "#ffffff", "#9ca3af"],
            "radii": [8, 3, 3],
            "texts": ["Deep", "", ""],
        }
        assert spec["opacity"] == 0.8
        figure = _element(response.text, widget)
        assert any("data-map-legend" in attrs for _tag, attrs in figure.descendants)
        assert "Depth (km)" in figure.text
        assert "10 km" in figure.text
        assert "30 km" in figure.text
        view.map.points = [MapMarker(latitude=40.73, longitude=-73.98, value=1)]
        marks, _number = _map_part(client.get("/").text, widget, "marks")
        assert marks == {"colors": ["#808080"], "radii": None, "texts": None}
        view.map.points = [MapPoint(latitude=40.73, longitude=-73.98)]
        response = client.get("/")
        figure = _element(response.text, widget)
        marks, _number = _map_part(response.text, widget, "marks")
        assert marks == {"colors": None, "radii": None, "texts": None}
        assert not any("data-map-legend" in attrs for _tag, attrs in figure.descendants)
        assert "Depth (km)" not in figure.text


def test_map_of_the_world_moves_to_the_longitude_chosen() -> None:
    view = MapMainView()
    view.map.center = view.map.zoom = None
    view.map.points = [MapPoint(latitude=0, longitude=lon) for lon in (-80, 0, 100, 140)]
    app = WebApplication(build_main_view=lambda: view)
    with _Browser(app.create_starlette_app()) as client:
        text = client.get("/").text
        widget = _widget_id(view.map.renderer)
        assert _map_spec(text, widget)["longitude"] == pytest.approx(30)
        view.map.world_longitude = 160
        spec = _map_spec(client.get("/").text, widget)
        assert spec["longitude"] == pytest.approx(160)
        assert spec["span"][0] == pytest.approx(320 / 360)


@pytest.mark.parametrize(
    "data",
    [
        {"event": "unknown"},
        {"event": "click", "latitude": "nan", "longitude": "0"},
        {"event": "click", "latitude": "0", "longitude": "181"},
        {"event": "click", "latitude": "text", "longitude": "0"},
        {"event": "viewport", "latitude": "0", "longitude": "0", "zoom": "20"},
        {"event": "viewport", "latitude": "0", "longitude": "0", "zoom": "nan"},
    ],
)
def test_map_refuses_invalid_browser_events(data: dict[str, str]) -> None:
    view = MapMainView()
    with _Browser(WebApplication(build_main_view=lambda: view).create_starlette_app()) as client:
        client.get("/")
        widget = _widget_id(view.map.renderer)
        assert client.post(f"/_composeui/widget/{widget}", data=data).status_code == 400
        assert view.result.text == "No map event"


#: a ring around the points of `SelectingMapMainView`
_AROUND = [(2.3, 48.8), (2.4, 48.8), (2.4, 48.9), (2.3, 48.9)]


def _selected_indexes(text: str, widget: str, kind: str = "points") -> list[int]:
    selected: dict[str, list[int]] = json.loads(
        _element(text, f"{widget}-selected").attributes["data-map-selected"] or ""
    )
    return selected[kind]


def test_a_click_on_a_point_selects_it_and_sends_the_selection_alone() -> None:
    view = SelectingMapMainView()

    def drop_the_first() -> None:
        view.map.points = view.map.points[1:]

    app = WebApplication(build_main_view=lambda: view)
    with _Browser(app.create_starlette_app()) as client:
        text = client.get("/").text
        widget = _widget_id(view.map.renderer)
        assert _selected_indexes(text, widget) == []
        longitude, latitude = _map_part(text, widget, "places")[0][2]
        click = {"event": "click", "latitude": "48.861", "longitude": "2.36", "point": "2"}
        click |= {"point_latitude": str(latitude), "point_longitude": str(longitude)}
        text = client.post(f"/_composeui/widget/{widget}", data=click).text
        assert view.map.selected_keys == ["far"]
        assert "Selected: far" in text
        assert _selected_indexes(text, widget) == [2]
        assert _find(text, widget) is None  # not the map, which would lose its tiles
        # new points bring the whole map, with the point selected at its new index
        view.map.clicked.connect(drop_the_first)
        beside = {"event": "click", "latitude": "48.9", "longitude": "2.4"}
        text = client.post(f"/_composeui/widget/{widget}", data=beside).text
        assert len(_map_part(text, widget, "places")[0]) == 3
        assert _selected_indexes(text, widget) == [1]


@pytest.mark.parametrize(
    "point",
    [
        {},
        {"point": "0", "point_latitude": "48.86"},
        {"point": "0", "point_latitude": "48.86", "point_longitude": "2.36"},
        {"point": "4", "point_latitude": "48.86", "point_longitude": "2.35"},
        {"point": "-1", "point_latitude": "48.86", "point_longitude": "2.35"},
    ],
    ids=["none", "without its place", "moved since", "gone", "not an index"],
)
def test_a_click_on_no_point_of_the_map_now_selects_none(point: dict[str, str]) -> None:
    view = SelectingMapMainView()
    clicks: list[tuple[float, float]] = []
    view.map.clicked.connect(lambda latitude, longitude: clicks.append((latitude, longitude)))
    if point:  # the user aimed at a point, not at the area under it
        view.map.areas = [attrs.evolve(AreasMapMainView().map.areas[1], polygons=[[_AROUND]])]
    app = WebApplication(build_main_view=lambda: view)
    with _Browser(app.create_starlette_app()) as client:
        client.get("/")
        click = {"event": "click", "latitude": "48.86", "longitude": "2.35", **point}
        widget = _widget_id(view.map.renderer)
        assert client.post(f"/_composeui/widget/{widget}", data=click).is_success
        assert view.map.selected_keys == []
        assert clicks == [(48.86, 2.35)]


def test_a_map_sends_its_areas_apart_from_its_points_with_a_legend_of_their_own() -> None:
    view = AreasMapMainView()
    view.map.area_opacity = 0.4
    app = WebApplication(build_main_view=lambda: view)
    with _Browser(app.create_starlette_app()) as client:
        text = client.get("/").text
        widget = _widget_id(view.map.renderer)
        spec = _map_spec(text, widget)
        outlines, number = _outlines(text, widget)
        assert spec["parts"]["outlines"] == number
        # the island of the first area, and its hole
        assert [[len(polygon) for polygon in area] for area in outlines] == [[2, 1], [1], [1]]
        assert outlines[1][0][0][0] == list(view.map.areas[1].polygons.pieces[0][0][0])
        assert spec["area_colors"] == ["#ff0000", "#00ff00", "#9ca3af"]
        assert spec["area_texts"] == ["<b>West</b>", "East", ""]
        assert spec["area_opacity"] == 0.4
        assert _map_part(text, widget, "marks")[0]["colors"] is None  # the point stays blue
        assert text.count("data-map-legend") == 1
        assert "Bikes" in _element(text, widget).text
        view.map.points = [MapMarker(latitude=48.86, longitude=2.35, value=3)]
        view.map.legend_title = "Docks"
        text = client.get("/").text
        assert text.count("data-map-legend") == 2
        shown = _element(text, widget).text
        assert shown.index("Bikes") < shown.index("Docks")
        view.map.areas = [attrs.evolve(area, value=None, text="") for area in view.map.areas]
        text = client.get("/").text
        spec = _map_spec(text, widget)
        assert (spec["area_colors"], spec["area_texts"]) == (None, None)
        assert "Bikes" not in _element(text, widget).text


def _outlines(text: str, widget: str) -> tuple[list[Any], int]:
    content, number = _map_part(text, widget, "outlines")
    return content["areas"], number


def test_a_map_sends_its_hexagons_by_their_numbers_and_the_others_by_their_corners() -> None:
    view = HexagonsMapMainView()
    # one that the date line cuts, and one of another grid
    cut = HEXAGON // HEXAGONS.columns // 2 * 2 * HEXAGONS.columns
    other = HexagonGrid(width=5000, latitude=0)
    view.map.areas = [
        *view.map.areas,
        *HEXAGONS.areas({cut: 3}),
        *other.areas({other.cell(48.86, 2.35): 4}),
        MapArea(polygons=[[square(-160, -100)]]),
    ]
    app = WebApplication(build_main_view=lambda: view)
    with _Browser(app.create_starlette_app()) as client:
        text = client.get("/").text
        widget = _widget_id(view.map.renderer)
        outlines, _number = _outlines(text, widget)
        assert _map_part(text, widget, "outlines")[0]["columns"] == HEXAGONS.columns
        assert outlines[:2] == [HEXAGON, HEXAGON + 1]
        # each polygon by its corners
        assert [[len(ring) for (ring,) in area] for area in outlines[2:]] == [[4, 4], [6], [4]]


def test_new_values_of_the_areas_leave_out_their_outlines_and_new_areas_bring_them() -> None:
    view = AreasMapMainView()
    app = WebApplication(build_main_view=lambda: view)
    with _Browser(app.create_starlette_app()) as client:
        first = client.get("/").text
        widget = _widget_id(view.map.renderer)
        outlines, number = _outlines(first, widget)

        def click(button: ButtonView) -> str:
            url = f"/_composeui/widget/{_widget_id(button.renderer)}"
            response: httpx.Response = client.post(url, data={"event": "click"})
            return response.text

        text = click(view.swap)
        spec = _map_spec(text, widget)
        assert spec["area_colors"] == ["#00ff00", "#ff0000", "#9ca3af"]
        assert spec["parts"]["outlines"] == number
        assert _find(text, f"{widget}-outlines") is None

        text = click(view.turn)
        turned, next_number = _outlines(text, widget)
        assert turned == outlines[::-1]
        assert _map_spec(text, widget)["parts"]["outlines"] == next_number != number
        assert _find(click(view.swap), f"{widget}-outlines") is None
        view.map.areas = view.map.areas[:1]
        assert len(_outlines(client.get("/").text, widget)[0]) == 1


def _shifted(points: Sequence[MapPoint]) -> list[MapPoint]:
    return [attrs.evolve(point, latitude=point.latitude + 0.01) for point in points]


def _named(points: Sequence[MapPoint]) -> list[MapPoint]:
    return [attrs.evolve(point, key="a") for point in points if isinstance(point, MapMarker)]


def _revalued(points: Sequence[MapPoint]) -> list[MapPoint]:
    return [attrs.evolve(point, value=5) for point in points if isinstance(point, MapMarker)]


@pytest.mark.parametrize(
    ("change", "parts"),
    [
        (lambda view: setattr(view, "point_opacity", 0.2), set()),
        (lambda view: setattr(view, "title", "Depths of today"), set()),
        (lambda view: setattr(view, "points", _named(view.points)), set()),
        (lambda view: setattr(view, "points", _revalued(view.points)), {"marks"}),
        (lambda view: setattr(view, "color_scale", ColorScale(("#000000", "#ffffff"))), {"marks"}),
        (lambda view: setattr(view, "points", _shifted(view.points)), {"places"}),
        (lambda view: setattr(view, "points", view.points[:1]), {"places", "marks"}),
    ],
    ids=["opacity", "title", "keys", "values", "scale", "places", "fewer"],
)
def test_a_change_of_a_map_brings_only_the_part_of_its_points_that_it_changes(
    change: Callable[[MapView], None], parts: set[str]
) -> None:
    view = ColoredMapMainView()
    view.map.clicked.connect(lambda: change(view.map))
    app = WebApplication(build_main_view=lambda: view)
    with _Browser(app.create_starlette_app()) as client:
        first = client.get("/").text
        widget = _widget_id(view.map.renderer)
        assert _parts_in(first, widget) == {"outlines", "places", "marks"}
        old = _map_spec(first, widget)["parts"]
        data = {"event": "click", "latitude": "0", "longitude": "0"}
        text = client.post(f"/_composeui/widget/{widget}", data=data).text
        assert _parts_in(text, widget) == parts
        # each part's number changes with it alone
        new = _map_spec(text, widget)["parts"]
        assert {name for name, number in new.items() if number != old[name]} == parts
        assert all(_map_part(text, widget, name)[1] == new[name] for name in parts)
        page = client.get("/").text
        assert _map_part(page, widget, "places")[0] == [
            [point.longitude, point.latitude] for point in view.map.points
        ]
        assert len(_map_part(page, widget, "marks")[0]["colors"]) == len(view.map.points)


def test_new_values_at_the_same_places_change_the_legend_and_not_the_fit() -> None:
    view = ColoredMapMainView()
    view.map.center = view.map.zoom = None
    changes = [_revalued, _shifted]
    view.map.clicked.connect(lambda: setattr(view.map, "points", changes.pop(0)(view.map.points)))
    app = WebApplication(build_main_view=lambda: view)
    with _Browser(app.create_starlette_app()) as client:
        first = client.get("/").text
        widget = _widget_id(view.map.renderer)

        def click() -> str:
            url = f"/_composeui/widget/{widget}"
            data = {"event": "click", "latitude": "0", "longitude": "0"}
            response: httpx.Response = client.post(url, data=data)
            return response.text

        fitted = _map_spec(first, widget)["latitude"]
        text = click()
        assert _map_spec(text, widget)["latitude"] == fitted
        assert "5" in _element(text, widget).text
        assert _map_spec(click(), widget)["latitude"] == pytest.approx(fitted + 0.01, abs=1e-4)


def test_a_new_count_of_the_same_hexagons_leaves_out_their_outlines() -> None:
    view = HexagonsMapMainView()
    # the same cells, then their numbers in a finer grid, where they are elsewhere
    grids = [HEXAGONS, HexagonGrid(width=2000, latitude=48.86)]

    def count_again() -> None:
        view.map.areas = grids.pop(0).areas({HEXAGON: 1, HEXAGON + 1: 2000})

    view.map.clicked.connect(count_again)
    app = WebApplication(build_main_view=lambda: view)
    with _Browser(app.create_starlette_app()) as client:
        text = client.get("/").text
        widget = _widget_id(view.map.renderer)
        _hexagons, number = _outlines(text, widget)

        def click() -> str:
            url = f"/_composeui/widget/{widget}"
            data = {"event": "click", "latitude": "0", "longitude": "0"}
            response: httpx.Response = client.post(url, data=data)
            return response.text

        text = click()
        assert _map_spec(text, widget)["area_colors"] == ["#ff0000", "#00ff00"]
        assert _map_spec(text, widget)["parts"]["outlines"] == number
        assert _find(text, f"{widget}-outlines") is None
        assert _outlines(click(), widget)[1] != number


def test_the_answer_after_a_lost_one_brings_the_parts_it_brought_but_not_the_others() -> None:
    view = AreasMapMainView()
    app = WebApplication(build_main_view=lambda: view)
    with _Browser(app.create_starlette_app()) as client:
        client.get("/")
        widget = _widget_id(view.map.renderer)

        def click(button: ButtonView, shown: str, lost: str, page: str = "a") -> str:
            url = f"/_composeui/widget/{_widget_id(button.renderer)}"
            headers = {PAGE_HEADER: page * 32, SHOWN_HEADER: shown, LOST_HEADER: lost}
            response: httpx.Response = client.post(url, data={"event": "click"}, headers=headers)
            return response.text

        click(view.turn, "0", "")
        text = click(view.swap, "1", "1")
        assert _map_spec(text, widget)["parts"]["outlines"] == _outlines(text, widget)[1]
        text = click(view.swap, "2", "")
        assert _find(text, f"{widget}-outlines") is None
        text = click(view.swap, "3", "3")
        assert _find(text, f"{widget}-outlines") is None
        # nor does the points' part, which only the answer that changed it brings
        view.map.points = _shifted(view.map.points)
        assert _parts_in(click(view.swap, "4", ""), widget) == {"places"}
        assert _parts_in(click(view.swap, "5", "5"), widget) == {"places"}
        assert _parts_in(click(view.swap, "6", ""), widget) == set()
        # a page that the server forgot can have lost anything
        text = click(view.swap, "3", "3", page="b")
        assert _map_spec(text, widget)["parts"]["outlines"] == _outlines(text, widget)[1]


def test_a_map_sends_its_parts_to_a_page_that_asks_also_when_disabled() -> None:
    view = AreasMapMainView()
    view.map.is_enabled = False
    app = WebApplication(build_main_view=lambda: view)
    with _Browser(app.create_starlette_app()) as client:
        shown = client.get("/").text
        widget = _widget_id(view.map.renderer)
        text = client.post(f"/_composeui/widget/{widget}", data={"event": "parts"}).text
        for part in ("outlines", "places", "marks"):
            assert _map_part(text, widget, part) == _map_part(shown, widget, part)


def test_a_map_without_a_center_fits_its_areas() -> None:
    view = MapView(areas=[MapArea(polygons=[[[(10, 0), (20, 0), (20, 10), (10, 10)]]])])
    main_view = MapMainView(map=view)
    app = WebApplication(build_main_view=lambda: main_view)
    with _Browser(app.create_starlette_app()) as client:
        spec = _map_spec(client.get("/").text, _widget_id(view.renderer))
        assert spec["longitude"] == pytest.approx(15)
        assert spec["span"][0] == pytest.approx(10 / 360)
        # again for other areas, then around the center that the app gives
        view.areas = [MapArea(polygons=[[[(40, 0), (60, 0), (60, 10), (40, 10)]]])]
        spec = _map_spec(client.get("/").text, _widget_id(view.renderer))
        assert spec["longitude"] == pytest.approx(50)
        assert spec["span"][0] == pytest.approx(20 / 360)
        view.center = MapPoint(latitude=5, longitude=40)
        spec = _map_spec(client.get("/").text, _widget_id(view.renderer))
        assert spec["longitude"] == 40
        assert spec["span"][0] == pytest.approx(40 / 360)


def test_a_click_on_an_area_selects_it_and_sends_the_selection_alone() -> None:
    view = AreasMapMainView()
    app = WebApplication(build_main_view=lambda: view)
    with _Browser(app.create_starlette_app()) as client:
        client.get("/")
        widget = _widget_id(view.map.renderer)
        click = {"event": "click", "latitude": "48.86", "longitude": "2.36"}
        text = client.post(f"/_composeui/widget/{widget}", data=click).text
        assert view.map.selected_keys == ["east"]
        assert _selected_indexes(text, widget, "areas") == [1]
        assert _selected_indexes(text, widget) == []
        assert _find(text, widget) is None  # not the map, which would lose its tiles


def test_map_refuses_events_when_disabled() -> None:
    view = MapMainView()
    view.map.is_enabled = False
    with _Browser(WebApplication(build_main_view=lambda: view).create_starlette_app()) as client:
        client.get("/")
        widget = _widget_id(view.map.renderer)
        response = client.post(
            f"/_composeui/widget/{widget}",
            data={"event": "click", "latitude": "40.73", "longitude": "-73.98"},
        )
        assert response.status_code == 400
        assert view.result.text == "No map event"


def _pair() -> Mesh:
    """Get two unit cubes side by side along x, a group each."""
    return Mesh(
        [(x, y, z) for x in range(3) for y in range(2) for z in range(2)],
        {CellType.HEXAHEDRON: [[0, 4, 6, 2, 1, 5, 7, 3], [4, 8, 10, 6, 5, 9, 11, 7]]},
        {"left": [0], "right": [1]},
    )


@pytest.fixture
def beam() -> BeamMainView:
    pytest.importorskip("numpy")  # the mesh extra's: the map's tests run without it
    from tests.beam import BeamMainView  # noqa: PLC0415 (NumPy's)

    return BeamMainView()


@pytest.fixture
def beam_client(beam: BeamMainView) -> Iterator[TestClient]:
    with _Browser(WebApplication(build_main_view=lambda: beam).create_starlette_app()) as client:
        client.get("/")
        yield client


def _fielded_pair() -> Mesh:
    """Get `_pair` and a line along its edge, with a field on its points and one on its cells.

    The points' field is the point's x, then 0, as a displacement along x; the cells' is the
    cell's number; the corners' is the cell's number times 100, plus the corner's point.
    """
    pair = _pair()
    import numpy as np  # noqa: PLC0415 (the mesh extra's)

    x = pair.points[:, 0]
    cells = {**pair.cells, CellType.LINE: np.array([[0, 4]])}
    corners = [
        100 * cell + point
        for cell, points in enumerate(row for indices in cells.values() for row in indices)
        for point in points.tolist()
    ]
    return Mesh(
        pair.points,
        cells,
        {name: list(numbers) for name, numbers in pair.groups.items()},
        {
            "Displacement": MeshField(
                np.column_stack([x, np.zeros_like(x)]).astype("float32"),  # as most solvers'
                on=FieldLocation.POINTS,
            ),
            "Cell": MeshField([0, 1, 2], on=FieldLocation.CELLS),
            "Corner": MeshField(corners, on=FieldLocation.CORNERS),
        },
    )


def _mesh_spec(client: TestClient, view: MeshView) -> dict[str, Any]:
    return _spec_in(client.get("/").text, view)


def _spec_in(page: str, view: MeshView) -> dict[str, Any]:
    """Get what `page` gives its script of the mesh of `view`."""
    figure = _element(page, _widget_id(view.renderer))
    attributes = next(attrs for _tag, attrs in figure.descendants if "data-mesh" in attrs)
    spec = attributes["data-mesh"]
    assert spec is not None
    result: dict[str, Any] = json.loads(spec)
    return result


def _save_image_buttons(client: TestClient, widget: str) -> list[bool]:
    """Tell whether each Save Image button of the mesh view `widget` is disabled."""
    return [
        "disabled" in attributes
        for _tag, attributes in _element(client.get("/").text, widget).descendants
        if "data-mesh-png" in attributes
    ]


def test_a_mesh_view_gives_its_page_how_to_draw_it_and_escapes_its_texts(
    beam: BeamMainView, beam_client: TestClient
) -> None:
    hostile = '"><script>alert(1)</script>'
    beam.beam.title = hostile
    beam.beam.description = hostile
    widget = _widget_id(beam.beam.renderer)
    page = beam_client.get("/").text
    assert "<script>alert" not in page
    figure = _element(page, widget)
    # the caption, the button that saves the image, then the description
    assert figure.text == hostile + "Save Image" + hostile
    region = next(attrs for _tag, attrs in figure.descendants if attrs.get("role") == "region")
    assert region["aria-label"] == hostile
    description = _element(page, str(region["aria-describedby"]))
    assert description.text == hostile
    assert "height:600px" in str(region["style"])

    spec = _mesh_spec(beam_client, beam.beam)
    light, dark = SERIES_COLORS[False], SERIES_COLORS[True]
    assert [part["colors"] for part in spec["parts"]] == [
        [light[0], dark[0]],
        [light[1], dark[1]],
        ["#a0a0a0", "#707070"],
    ]
    assert [(part["opacity"], part["edges"]) for part in spec["parts"]] == [
        (1, True),
        (1, True),
        (0.2, False),
    ]
    assert spec["enabled"] is True
    assert (spec["edge_width"], spec["edge_color"]) == (1, "#404040")
    assert _save_image_buttons(beam_client, widget) == [False]
    beam.beam.other_cells = OtherCells.SHOWN
    beam.beam.edges = False
    beam.beam.edge_width = 3
    beam.beam.edge_color = "#ff0000"
    beam.beam.is_enabled = False
    spec = _mesh_spec(beam_client, beam.beam)
    # its Save Image too, as on Qt, where the view's widget disables its children
    assert _save_image_buttons(beam_client, widget) == [True]
    assert [(part["opacity"], part["edges"]) for part in spec["parts"]] == [(1, False)] * 3
    assert spec["enabled"] is False
    assert (spec["edge_width"], spec["edge_color"]) == (3, "#ff0000")
    beam.beam.other_cells = OtherCells.HIDDEN
    beam.beam.shown_groups = []
    assert len(_mesh_spec(beam_client, beam.beam)["parts"]) == 1


def test_the_geometry_s_version_follows_the_surfaces_only(
    beam: BeamMainView, beam_client: TestClient
) -> None:
    """What the surfaces are made of, not how they are drawn: the page fetches them again."""
    view = beam.beam
    versions = [_mesh_spec(beam_client, view)["version"]]
    view.edges = False
    view.edge_width = 3
    view.title = "Another title"
    view.height = 300
    view.camera = MeshCamera(position=(1, 2, 3), focal_point=(0, 0, 0))
    assert _mesh_spec(beam_client, view)["version"] == versions[0]
    view.shown_groups = ["fixed"]
    versions.append(_mesh_spec(beam_client, view)["version"])
    view.other_cells = OtherCells.HIDDEN
    versions.append(_mesh_spec(beam_client, view)["version"])
    view.mesh = _pair()
    versions.append(_mesh_spec(beam_client, view)["version"])
    view.shown_groups = []
    versions.append(_mesh_spec(beam_client, view)["version"])
    # without groups, the other cells are the mesh: the same surfaces
    view.other_cells = OtherCells.SHOWN
    assert _mesh_spec(beam_client, view)["version"] == versions[-1]
    assert len(set(versions)) == len(versions)
    view.mesh = None
    assert _mesh_spec(beam_client, view)["version"] is None


def _decode(body: bytes) -> tuple[Any, list[tuple[Any, Any, Any]]]:
    """Get the points and each part's triangles, edges and segments.

    Each array as the page reads it: the differences between rows, column after column, the
    first byte of all, then the second, up to the fourth.
    """
    import numpy as np  # noqa: PLC0415 (the mesh extra's)

    (length,) = struct.unpack("<I", body[:4])
    header = json.loads(body[4 : 4 + length])
    offset = 4 + length
    assert offset % 4 == 0

    def take(dtype: str, count: int, width: int) -> Any:
        nonlocal offset
        length = count * width
        ranks = [body[offset + rank * length : offset + (rank + 1) * length] for rank in range(4)]
        offset += 4 * length
        steps = [int.from_bytes(step, "little") for step in zip(*ranks)]
        columns = [steps[column * count : (column + 1) * count] for column in range(width)]
        sums = [[total % 2**32 for total in itertools.accumulate(column)] for column in columns]
        array = np.array(sums, dtype="<u4").T.copy().view(dtype)
        return array.reshape(count, width) if width > 1 else array.reshape(-1)

    points = take("<f4", header["points"], 3)
    parts = [
        (take("<u4", t, 3), take("<u4", e, 2), take("<u4", s, 2))
        for t, e, s, _quads in header["parts"]
    ]
    assert offset == len(body)
    return points, parts


def test_the_geometry_route_gives_each_part_s_surface(
    beam: BeamMainView, beam_client: TestClient
) -> None:
    beam.beam.mesh = pair = _pair()
    beam.beam.shown_groups = ["right"]
    widget = _widget_id(beam.beam.renderer)
    version = _mesh_spec(beam_client, beam.beam)["version"]
    response = beam_client.get(
        f"/_composeui/widget/{widget}/data/geometry", params={"version": version}
    )
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/octet-stream"
    assert response.headers["cache-control"] == "private, max-age=31536000, immutable"
    assert response.headers["x-content-type-options"] == "nosniff"
    points, ((group, group_edges, _), (other, other_edges, _)) = _decode(response.content)
    assert sorted(map(tuple, points.tolist())) == sorted(map(tuple, pair.points.tolist()))
    # a cube each, its face against the other shown: 6 squares, 2 triangles each
    assert (len(group), len(other)) == (12, 12)
    assert points[group][..., 0].min() == 1
    assert points[other][..., 0].max() == 1
    # the squares' sides; the other cells draw none
    assert (len(group_edges), len(other_edges)) == (12, 0)
    assert points[group_edges][..., 0].min() == 1
    # the group alone: the other cells hidden
    beam.beam.other_cells = OtherCells.HIDDEN
    version = _mesh_spec(beam_client, beam.beam)["version"]
    response = beam_client.get(
        f"/_composeui/widget/{widget}/data/geometry", params={"version": version}
    )
    _, ((alone, _, _),) = _decode(response.content)
    assert len(alone) == 12
    # the whole mesh: one part, the face the cubes share inside it
    beam.beam.shown_groups = []
    version = _mesh_spec(beam_client, beam.beam)["version"]
    response = beam_client.get(
        f"/_composeui/widget/{widget}/data/geometry", params={"version": version}
    )
    _, ((whole, whole_edges, _),) = _decode(response.content)
    assert (len(whole), len(whole_edges)) == (20, 20)


def _check_outdated(response: httpx.Response) -> None:
    """Check an answer for a version that its view no longer shows: no error, and not kept."""
    assert response.status_code == 204
    assert response.headers["cache-control"] == "no-store"


def test_the_geometry_route_gives_the_points_and_the_faces_to_the_last_bit(
    beam: BeamMainView, beam_client: TestClient
) -> None:
    # as float32: signs that change, a zero of each sign, the smallest and the largest numbers
    points = [
        [0.1, -0.0, 3e38],
        [-1 / 3, 0.0, -3e38],
        [1e-45, 7.7, 1.5],
        [-5e-39, -7.7, 1 + 2**-23],
    ]
    # numbers of points that go down as well as up from a face to the next
    triangles = [[3, 1, 2], [0, 3, 1], [2, 0, 3]]
    beam.beam.mesh = mesh = Mesh(points, {CellType.TRIANGLE: triangles})
    beam.beam.shown_groups = []
    # a camera of its own: these points have no fit
    beam.beam.camera = MeshCamera(position=(1, 2, 3), focal_point=(0, 0, 0))
    widget = _widget_id(beam.beam.renderer)
    version = _mesh_spec(beam_client, beam.beam)["version"]
    response = beam_client.get(
        f"/_composeui/widget/{widget}/data/geometry", params={"version": version}
    )
    shown, ((shown_triangles, _edges, _segments),) = _decode(response.content)
    assert shown.tobytes() == mesh.points.astype("<f4").tobytes()
    assert shown_triangles.tolist() == triangles


@pytest.mark.parametrize("offset", [0, 6_860_000])
def test_the_geometry_route_keeps_the_details_of_a_mesh_far_from_the_origin(
    beam: BeamMainView, beam_client: TestClient, offset: float
) -> None:
    points = [[offset + x, y, 0.1] for x, y in ((0.1, 0.2), (0.3, 0.2), (0.3, 0.7))]
    beam.beam.mesh = Mesh(points, {CellType.TRIANGLE: [[0, 1, 2]]})
    beam.beam.shown_groups = []
    widget = _widget_id(beam.beam.renderer)
    version = _mesh_spec(beam_client, beam.beam)["version"]
    response = beam_client.get(
        f"/_composeui/widget/{widget}/data/geometry", params={"version": version}
    )
    shown, _parts = _decode(response.content)
    (length,) = struct.unpack("<I", response.content[:4])
    middle = json.loads(response.content[4 : 4 + length])["middle"]
    for place, point in zip(shown.tolist(), points):
        assert [a + b for a, b in zip(place, middle)] == pytest.approx(point, rel=0, abs=1e-7)


def test_the_geometry_route_answers_for_a_mesh_without_cells(
    beam: BeamMainView, beam_client: TestClient
) -> None:
    beam.beam.mesh = Mesh([[1, 2, 3]], {})
    beam.beam.shown_groups = []
    widget = _widget_id(beam.beam.renderer)
    version = _mesh_spec(beam_client, beam.beam)["version"]
    response = beam_client.get(
        f"/_composeui/widget/{widget}/data/geometry", params={"version": version}
    )
    points, _parts = _decode(response.content)
    assert len(points) == 0


def test_the_geometry_route_answers_only_its_session_s_mesh_at_its_version(
    beam: BeamMainView, beam_client: TestClient
) -> None:
    widget = _widget_id(beam.beam.renderer)
    version = _mesh_spec(beam_client, beam.beam)["version"]
    label = _widget_id(beam.controls.camera.renderer)
    address = f"/_composeui/widget/{widget}/data/geometry"
    _check_outdated(beam_client.get(address, params={"version": "0" * 16}))
    _check_outdated(beam_client.get(address))
    label_address = f"/_composeui/widget/{label}/data/geometry"
    assert beam_client.get(label_address, params={"version": version}).status_code == 404
    # another browser, without the session's cookie; not entered: its lifespan would stop the app's
    stranger = _Browser(beam_client.app)
    assert stranger.get(address, params={"version": version}).status_code == 404
    assert beam_client.get(address, params={"version": version}).status_code == 200
    other_address = f"/_composeui/widget/{widget}/data/other"
    assert beam_client.get(other_address, params={"version": version}).status_code == 404
    beam.beam.mesh = None
    _check_outdated(beam_client.get(address, params={"version": version}))


_MOVED = {"move": "3", "position": "30,-20,25.5", "focal_point": "10,2,2", "view_up": "0,0,1"}


def test_a_user_s_camera_sets_the_view_s_and_is_not_sent_back(
    beam: BeamMainView, beam_client: TestClient
) -> None:
    widget = _widget_id(beam.beam.renderer)
    response = beam_client.post(f"/_composeui/widget/{widget}", data={"event": "camera", **_MOVED})
    assert response.status_code == 200
    assert beam.beam.camera == MeshCamera(position=(30, -20, 25.5), focal_point=(10, 2, 2))
    assert "Camera at (30.0, -20.0, 25.5)" in response.text
    assert _find(response.text, widget) is None  # the page shows it already


@pytest.mark.parametrize(
    "fields",
    [
        {"position": "30,-20"},
        {"position": "30,-20,25.5,1"},
        {"focal_point": "10,2,nan"},
        {"view_up": "0,0,inf"},
        {"view_up": "up"},
        {"view_up": ""},
        {"position": "10,2,2"},
        {"view_up": "-20,22,-23.5"},  # along the line it looks on
        {"move": ""},
        {"move": "-1"},
        {"move": "\u00b2"},
        {"move": "1" * 16},
    ],
)
def test_a_camera_post_that_isn_t_a_camera_is_refused(
    beam: BeamMainView, beam_client: TestClient, fields: dict[str, str]
) -> None:
    widget = _widget_id(beam.beam.renderer)
    data = {"event": "camera", **_MOVED, **fields}
    assert beam_client.post(f"/_composeui/widget/{widget}", data=data).status_code == 400
    assert beam.beam.camera is None
    assert beam.controls.camera.text == "Rotate the beam to see the camera here"


def test_a_disabled_mesh_view_refuses_the_user_s_camera(
    beam: BeamMainView, beam_client: TestClient
) -> None:
    beam.beam.is_enabled = False
    widget = _widget_id(beam.beam.renderer)
    data = {"event": "camera", **_MOVED}
    assert beam_client.post(f"/_composeui/widget/{widget}", data=data).status_code == 400
    assert beam.beam.camera is None


def _click(client: TestClient, view: MeshView, **fields: str) -> httpx.Response:
    """Post a click on the first face of the first part, with `fields` in place of its own."""
    data = {"event": "click", "version": _mesh_spec(client, view)["version"]}
    data = {**data, "part": "0", "face": "0", "point": "4", **fields}
    response: httpx.Response = client.post(
        f"/_composeui/widget/{_widget_id(view.renderer)}", data=data
    )
    return response


def _face_cells(client: TestClient, view: MeshView, part: int, triangles: Any) -> list[int]:
    """Get the cell of each triangle of a part: what a click on it gives the app."""
    picks: list[MeshPick] = []
    view.clicked.connect(picks.append)
    for face, points in enumerate(triangles.tolist()):
        fields = {"part": str(part), "face": str(face), "point": str(points[0])}
        assert _click(client, view, **fields).is_success
    view.clicked.disconnect()
    return [pick.cell for pick in picks]


def test_a_click_names_the_cell_of_each_face_that_the_page_has(
    beam: BeamMainView, beam_client: TestClient
) -> None:
    view = beam.beam
    pair = _pair()
    view.mesh, view.shown_groups = pair, ["right"]
    picks: list[MeshPick] = []
    view.clicked.connect(picks.append)
    spec = _mesh_spec(beam_client, view)
    address = f"/_composeui/widget/{_widget_id(view.renderer)}/data/geometry"
    points, parts = _decode(beam_client.get(address, params={"version": spec["version"]}).content)
    for part, group in enumerate(["right", None]):
        triangles = parts[part][0]
        for face in (0, len(triangles) // 2, len(triangles) - 1):
            point = int(triangles[face][0])
            assert _click(
                beam_client, view, part=str(part), face=str(face), point=str(point)
            ).is_success
            pick = picks.pop()
            assert (pick.cell, pick.group) == (1 - part, group)
            assert pick.groups == tuple(
                name for name, cells in pair.groups.items() if pick.cell in cells.tolist()
            )
            assert pair.points[pick.point].tolist() == points[point].tolist()


@pytest.mark.parametrize(
    "fields",
    [
        {"part": "2"},
        {"part": "-1"},
        {"face": "12"},
        {"face": "1.0"},
        {"face": ""},
        {"face": "9" * 5000},
        {"point": "12"},
        {"point": "\u0664"},  # a digit four that `int` takes
        {"point": "0"},  # the other cube's
    ],
)
def test_a_click_on_a_face_that_the_mesh_lacks_is_refused(
    beam: BeamMainView, beam_client: TestClient, fields: dict[str, str]
) -> None:
    beam.beam.mesh, beam.beam.shown_groups = _pair(), ["right"]
    picks: list[MeshPick] = []
    beam.beam.clicked.connect(picks.append)
    assert _click(beam_client, beam.beam, **fields).status_code == 400
    assert picks == []


def test_a_click_on_an_image_that_the_view_no_longer_shows_picks_nothing(
    beam: BeamMainView, beam_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # nor makes the new image before the page asks for it
    monkeypatch.delattr(graphics, "_geometry")
    picks: list[MeshPick] = []
    beam.beam.clicked.connect(picks.append)
    version = _mesh_spec(beam_client, beam.beam)["version"]
    beam.beam.mesh = _pair()
    assert _click(beam_client, beam.beam, version=version).is_success
    beam.beam.mesh = None
    assert _click(beam_client, beam.beam, version=version).is_success
    assert picks == []


def test_a_click_makes_the_surfaces_again_without_holding_the_session(
    beam: BeamMainView, beam_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    view = beam.beam
    view.mesh, view.shown_groups = _pair(), ["right"]
    # the server keeps the last geometry only, and the browser each one: no request for it
    session = _session_of(cast("Starlette", beam_client.app), beam_client)
    was_free: list[bool] = []
    make = graphics._geometry  # noqa: SLF001 (its time is what the session would wait)

    def try_lock() -> None:
        was_free.append(session.lock.acquire(blocking=False))
        if was_free[-1]:
            session.lock.release()

    def made(*args: Any) -> Any:
        other = threading.Thread(target=try_lock)
        other.start()
        other.join()
        return make(*args)

    monkeypatch.setattr(graphics, "_geometry", made)
    results = graphics._MeshResults  # noqa: SLF001 (what keeps the last geometry)
    find = results.places_drawn

    def found_then_replaced(self: Any, source: Any) -> Any:
        places = find(self, source)
        self._geometry = None  # the app showed another mesh meanwhile, then this one again
        return places

    monkeypatch.setattr(results, "places_drawn", found_then_replaced)
    picks: list[MeshPick] = []
    view.clicked.connect(picks.append)
    assert _click(beam_client, view).is_success
    assert [pick.group for pick in picks] == ["right"]
    assert was_free == [True]


@pytest.mark.parametrize(
    "change", ["disabled", "mesh", "gone", "opened", "opened without it", "ended", "leaving"]
)
def test_a_click_acts_on_what_the_view_is_once_the_surfaces_are_made(
    beam: BeamMainView, beam_client: TestClient, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    view = beam.beam
    view.mesh, view.shown_groups = _pair(), ["right"]
    session = _session_of(cast("Starlette", beam_client.app), beam_client)
    beam.controls.fit.clicked.connect(beam.close)  # as Exit
    exit_id = _widget_id(beam.controls.fit.renderer)
    other_tab = _Browser(beam_client.app)
    other_tab.cookies.update(beam_client.cookies)
    make = graphics._geometry  # noqa: SLF001 (what the session's lock is free during)

    def made(*args: Any) -> Any:
        if change == "disabled":
            view.is_enabled = False
        elif change == "mesh":
            view.mesh = None
        elif change == "gone":  # as a list that drops its record's view
            assert isinstance(view.renderer, graphics.WebMeshRenderer)
            session.drop(view.renderer)
        elif change.startswith("opened"):
            session.studies_opened += 1  # as the Open of another tab does
            if change == "opened without it":
                assert isinstance(view.renderer, graphics.WebMeshRenderer)
                session.drop(view.renderer)
        elif change == "ended":
            url, data = f"/_composeui/widget/{exit_id}", {"event": "click"}
            other = threading.Thread(target=lambda: other_tab.post(url, data=data))
            other.start()
            other.join(timeout=10)  # it would wait for ever if this work held the session
            assert session.has_ended
        else:  # Exit's answer, which drops the session, is on its way
            session.handle_event(exit_id, "click", {})
            assert session.is_leaving
        return make(*args)

    monkeypatch.setattr(graphics, "_geometry", made)
    picks: list[MeshPick] = []
    view.clicked.connect(picks.append)
    answer = _click(beam_client, view)
    refusals = {"disabled": 400, "gone": 404, "opened without it": 404}
    assert answer.status_code == refusals.get(change, 200)
    assert ("your last action was not done" in answer.text) == (change == "opened")
    reason = answer.headers.get("x-composeui-reloaded")
    assert reason == ("ended" if change in {"ended", "leaving"} else None)
    assert picks == []


def test_the_text_of_a_place_is_that_of_the_image_that_the_page_shows(
    beam: BeamMainView, beam_client: TestClient
) -> None:
    view = beam.beam
    view.mesh, view.shown_groups, view.shown_field = _fielded_pair(), ["right"], "Cell"

    def shown() -> dict[str, str]:
        spec = _mesh_spec(beam_client, view)
        return {"version": spec["version"], "field": (spec["field"] or {"version": ""})["version"]}

    def ask(client: TestClient, query: dict[str, str]) -> httpx.Response:
        place = {"part": "0", "face": "0", "point": "4"}
        response: httpx.Response = client.get(
            f"/_composeui/widget/{_widget_id(view.renderer)}/place-text", params={**place, **query}
        )
        assert response.headers["cache-control"] == "no-store"
        return response

    first = shown()
    answer = ask(beam_client, first)
    assert (answer.status_code, answer.headers["content-type"]) == (
        200,
        "text/plain; charset=utf-8",
    )
    assert answer.text.splitlines()[::2] == ["Cell: 1", "Cell: 1"]  # its number, its value
    assert ask(beam_client, {**first, "face": "12"}).status_code == 400
    assert ask(beam_client, {**first, "point": "1.5"}).status_code == 400
    # a point of the mesh that isn't the cell's
    others = [p for p in range(12) if ask(beam_client, {**first, "point": str(p)}).is_error]
    assert len(others) == 4
    assert ask(_Browser(beam_client.app), first).status_code == 404
    # a 2D cell on a 3D one, which has the value
    view.mesh, view.shown_groups = skinned_cubes(), []
    assert ask(beam_client, {**shown(), "point": "0"}).text.splitlines()[2] == "Cell: 1 (cell 0)"
    view.mesh, view.shown_groups = _fielded_pair(), ["right"]
    # another field, then other surfaces: what the page asked for is no more
    view.shown_field = None
    _check_outdated(ask(beam_client, first))
    second = shown()
    assert ask(beam_client, second).text.splitlines()[0] == "Cell: 1"
    view.shown_groups = []
    _check_outdated(ask(beam_client, second))
    view.mesh = None
    _check_outdated(ask(beam_client, second))
    label = _widget_id(beam.controls.camera.renderer)
    assert beam_client.get(f"/_composeui/widget/{label}/place-text").status_code == 404


def test_a_disabled_mesh_view_refuses_a_click(beam: BeamMainView, beam_client: TestClient) -> None:
    picks: list[MeshPick] = []
    beam.beam.clicked.connect(picks.append)
    beam.beam.is_enabled = False
    assert _click(beam_client, beam.beam).status_code == 400
    assert picks == []


_FROM_ABOVE = MeshCamera(position=(0, 0, 9), focal_point=(0, 0, 0), view_up=(0, 1, 0))


@define_view
class _FixedCamera(MeshView):
    """The app always looks from the same place."""

    camera: Union[MeshCamera, CameraPreset, CameraSide, None] = attrs.field(
        default=None,
        converter=lambda camera: None if camera is None else _FROM_ABOVE,
    )


@define_view
class _FixedCameraMainView(MainView):
    mesh: _FixedCamera = child(
        _FixedCamera, mesh=Mesh([[0, 0, 0], [1, 0, 0]], {CellType.LINE: [[0, 1]]})
    )


def test_a_mesh_s_page_shows_the_camera_that_the_app_s_converter_gives() -> None:
    view = _FixedCameraMainView()
    told: list[bool] = []
    view.mesh.camera_changed.connect(lambda: told.append(True))
    app = WebApplication(build_main_view=lambda: view)
    with _Browser(app.create_starlette_app()) as client:
        client.get("/")
        widget = _widget_id(view.mesh.renderer)
        for _ in range(2):  # the second move too, which the app takes back
            answer = client.post(
                f"/_composeui/widget/{widget}", data={"event": "camera", **_MOVED}
            ).text
            attributes = next(
                attrs
                for _tag, attrs in _element(answer, widget).descendants
                if "data-mesh" in attrs
            )
            spec = json.loads(str(attributes["data-mesh"]))
            # with the move that it answers, else the page takes it for an older one
            assert (spec["camera"]["position"], spec["move"]) == ([0, 0, 9], 3)
        assert told == [True]


def test_a_camera_set_by_code_is_sent_to_the_page_and_reported_as_no_move(
    beam: BeamMainView, beam_client: TestClient
) -> None:
    widget = _widget_id(beam.beam.renderer)
    beam_client.post(f"/_composeui/widget/{widget}", data={"event": "camera", **_MOVED})
    fit = _widget_id(beam.controls.fit.renderer)
    response = beam_client.post(f"/_composeui/widget/{fit}", data={"event": "click"})
    assert beam.beam.camera is None
    assert "Fitted to the beam" in response.text
    attributes = next(
        attrs for _tag, attrs in _element(response.text, widget).descendants if "data-mesh" in attrs
    )
    spec = json.loads(str(attributes["data-mesh"]))
    assert spec["camera"] is None
    assert spec["fit"] is not None


def test_a_mesh_view_gives_its_page_the_fit_of_the_cells_it_draws_or_its_own_camera(
    beam: BeamMainView, beam_client: TestClient
) -> None:
    view = beam.beam
    whole = _mesh_spec(beam_client, view)
    assert whole["camera"] is None
    # the beam's center, seen from the side of +x, -y and +z
    assert view.mesh is not None
    bounds = view.mesh.bounds()
    assert bounds is not None
    assert whole["fit"]["focal_point"] == [bounds[1] / 2, 2, 2]
    assert [math.copysign(1, value) for value in whole["fit"]["direction"]] == [1, -1, 1]
    # the fixed end alone, at x from 0 to 1
    view.shown_groups = ["fixed"]
    view.other_cells = OtherCells.HIDDEN
    fixed = _mesh_spec(beam_client, view)["fit"]
    assert fixed["focal_point"] == [0.5, 2, 2]
    view.camera = CameraPreset.TOP
    top = _mesh_spec(beam_client, view)["fit"]
    assert (top["focal_point"], top["direction"], top["view_up"]) == (
        [0.5, 2, 2],
        [0, 0, 1],
        [0, 1, 0],
    )
    view.camera = MeshCamera(position=(30, -20, 25.5), focal_point=(10, 2, 2))
    own = _mesh_spec(beam_client, view)
    assert own["fit"] is None
    assert own["camera"] == {
        "position": [30, -20, 25.5],
        "focal_point": [10, 2, 2],
        "view_up": [0, 0, 1],
    }
    view.camera = None
    view.other_cells = OtherCells.TRANSPARENT
    assert _mesh_spec(beam_client, view)["fit"] == whole["fit"]


def test_a_mesh_view_fits_its_groups_again_from_the_side_the_user_turned_it_to(
    beam: BeamMainView, beam_client: TestClient
) -> None:
    view = beam.beam
    widget = _widget_id(view.renderer)
    beam_client.post(f"/_composeui/widget/{widget}", data={"event": "camera", **_MOVED})
    view.shown_groups = ["fixed"]
    view.other_cells = OtherCells.HIDDEN
    view.fit_camera()
    assert view.camera == CameraSide(direction=(20, -22, 23.5))
    spec = _mesh_spec(beam_client, view)
    assert spec["camera"] is None
    # the fixed end's center, from the user's side, the user's way up
    assert spec["fit"]["focal_point"] == [0.5, 2, 2]
    sight = (20, -22, 23.5)
    length = math.hypot(*sight)
    assert spec["fit"]["direction"] == pytest.approx([value / length for value in sight])
    assert spec["fit"]["view_up"] == [0, 0, 1]
    # the side stays: the loaded end, at the beam's other end, is fitted from it too
    view.shown_groups = ["load"]
    load = _mesh_spec(beam_client, view)["fit"]
    assert load["focal_point"][0] > 1
    assert load["direction"] == spec["fit"]["direction"]


def _legend_label(client: TestClient, view: MeshView) -> str | None:
    """Get the label of the color bar of a mesh view's legend; None without a legend."""
    figure = _element(client.get("/").text, _widget_id(view.renderer))
    bars = [attrs for _tag, attrs in figure.descendants if "data-color-bar" in attrs]
    return None if len(bars) == 0 else str(bars[0]["aria-label"])


def test_a_mesh_view_s_field_gives_its_page_its_colors_and_a_legend_named_by_its_component(
    beam: BeamMainView, beam_client: TestClient
) -> None:
    view = beam.beam
    view.mesh = _fielded_pair()
    assert _mesh_spec(beam_client, view)["field"] is None
    assert _legend_label(beam_client, view) is None
    view.shown_field = "Displacement"
    view.color_scale = ColorScale(["#000000", "#ffffff"])
    field = _mesh_spec(beam_client, view)["field"]
    assert field["on"] == "points"
    assert len(field["table"]) == 256
    assert (field["table"][0], field["table"][-1]) == ("#000000", "#ffffff")
    assert field["nan_colors"] == ["#a0a0a0", "#707070"]
    assert _legend_label(beam_client, view) == "Displacement (Magnitude), 0 to 2"
    view.shown_component = 1
    assert _legend_label(beam_client, view) == "Displacement (Y), 0 to 0"
    view.field_range = (-1, 4)
    assert _legend_label(beam_client, view) == "Displacement (Y), -1 to 4"
    view.value_format = "{:.1f}"
    assert _legend_label(beam_client, view) == "Displacement (Y), -1.0 to 4.0"
    # the image that the page saves too
    marks = _mesh_spec(beam_client, view)["image"]["legend"]["marks"]
    assert marks[-1] == [1.0, "4.0"]
    # another spacing sends other positions, and bands a color each
    first = _mesh_spec(beam_client, view)["field"]
    view.color_scale = ColorScale(["#000000", "#ffffff"], spacing=SymlogSpacing())
    spaced = _mesh_spec(beam_client, view)["field"]
    view.color_scale = ColorScale(["#000000", "#ffffff"], spacing=SymlogSpacing(), bands=2)
    spec = _mesh_spec(beam_client, view)
    assert len({first["version"], spaced["version"], spec["field"]["version"]}) == 3
    assert spec["field"]["table"] == ["#000000", "#ffffff"]
    assert spec["image"]["legend"]["stops"] == [
        [0, "#000000"],
        [0.5, "#000000"],
        [0.5, "#ffffff"],
        [1, "#ffffff"],
    ]
    # a component the field lacks: the cells in grey, without a legend
    view.shown_component = 2
    assert _mesh_spec(beam_client, view)["field"]["on"] == "cells"
    assert _legend_label(beam_client, view) is None


def test_a_mesh_view_s_legend_escapes_the_field_s_name(
    beam: BeamMainView, beam_client: TestClient
) -> None:
    hostile = '"><script>alert(1)</script>'
    pair = _pair()
    beam.beam.mesh = Mesh(
        pair.points, pair.cells, fields={hostile: MeshField([1, 2], on=FieldLocation.CELLS)}
    )
    beam.beam.shown_field = hostile
    assert "<script>alert" not in beam_client.get("/").text
    assert _legend_label(beam_client, beam.beam) == hostile + ", 1 to 2"


def _field_body(client: TestClient, view: MeshView) -> tuple[Any, Any]:
    """Get the geometry and the field's positions that the page fetches at their versions."""
    import numpy as np  # noqa: PLC0415 (the mesh extra's)

    widget = _widget_id(view.renderer)
    spec = _mesh_spec(client, view)
    geometry = client.get(
        f"/_composeui/widget/{widget}/data/geometry", params={"version": spec["version"]}
    )
    response = client.get(
        f"/_composeui/widget/{widget}/data/field", params={"version": spec["field"]["version"]}
    )
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/octet-stream"
    assert response.headers["cache-control"] == "private, max-age=31536000, immutable"
    return _decode(geometry.content), np.frombuffer(response.content, dtype="<f4")


def test_the_field_route_gives_a_position_per_point_in_the_geometry_s_order(
    beam: BeamMainView, beam_client: TestClient
) -> None:
    beam.beam.mesh = _fielded_pair()
    beam.beam.shown_field = "Displacement"
    beam.beam.shown_component = 0
    (points, _parts), positions = _field_body(beam_client, beam.beam)
    # x from 0 to 2
    assert positions.tolist() == (points[:, 0] / 2).tolist()


def test_the_field_route_gives_a_position_per_triangle_then_segment_of_each_part(
    beam: BeamMainView, beam_client: TestClient
) -> None:
    beam.beam.mesh = _fielded_pair()
    beam.beam.shown_field = "Cell"
    beam.beam.shown_groups = ["right"]
    (_points, parts), positions = _field_body(beam_client, beam.beam)
    expected: list[float] = []
    for part, (triangles, _edges, segments) in enumerate(parts):
        cells = _face_cells(beam_client, beam.beam, part, triangles)
        # the line, cell 2, lies in the other cells
        expected += [cell / 2 for cell in cells] + [1.0] * len(segments)
    assert [len(segments) for *_, segments in parts] == [0, 1]
    assert positions.tolist() == expected


def test_the_field_route_gives_each_triangle_and_segment_its_cell_s_values_at_its_corners(
    beam: BeamMainView, beam_client: TestClient
) -> None:
    import numpy as np  # noqa: PLC0415 (the mesh extra's)

    beam.beam.mesh = _fielded_pair()
    beam.beam.shown_field = "Corner"
    beam.beam.field_range = (0.0, 1000.0)
    beam.beam.shown_groups = []  # one part: the faces of both cubes, and the line
    (points, parts), positions = _field_body(beam_client, beam.beam)
    # the mesh's number of each point of the geometry: its x, y and z of 0 to 2, 0 or 1
    numbers = (points @ [4, 2, 1]).round().astype(int)
    ((triangles, _edges, segments),) = parts
    cells = _face_cells(beam_client, beam.beam, 0, triangles)
    expected = [100 * cell + numbers[point] for row, cell in zip(triangles, cells) for point in row]
    # the line, cell 2
    expected += [200 + numbers[point] for point in segments.reshape(-1)]
    assert positions.tolist() == (np.array(expected) / 1000).astype("<f4").tolist()
    # the points between the cubes, 4 to 7, on faces of both: each face with its own cube's values
    shared = {value for value in expected if value % 100 in range(4, 8)}
    assert shared == {4, 5, 6, 7, 104, 105, 106, 107, 204}


def test_the_skin_of_3d_cells_is_drawn_in_their_place_and_takes_their_values(
    beam: BeamMainView, beam_client: TestClient
) -> None:
    view = beam.beam
    view.mesh = skinned_cubes()
    view.shown_groups = []
    version = _mesh_spec(beam_client, view)["version"]
    view.shown_field = "Cell"
    (_points, ((triangles, _edges, _segments),)), positions = _field_body(beam_client, view)
    cells = _face_cells(beam_client, view, 0, triangles)
    # a quad in two triangles at each of the 10 places
    assert sorted(cells) == [cell for cell in range(2, 12) for _ in range(2)]
    # the left cube's value wins over its skin's; the right cube has none: its skin's
    shown = dict(zip(cells, positions.tolist()))
    assert shown == {cell: 0.0 if cell < 7 else 1.0 for cell in range(2, 12)}
    assert positions[-1] == 0.5  # the line's
    view.shown_field = "Corner"
    (_points, _parts), positions = _field_body(beam_client, view)
    assert positions.reshape(-1)[:60].reshape(20, 3).tolist() == [
        [0.0 if cell < 7 else 1.0] * 3 for cell in cells
    ]
    # a field sends no surface again
    assert _mesh_spec(beam_client, view)["version"] == version
    # the skin's group draws the places of the block's, in its own color
    view.shown_groups = ["skin", "block"]
    (_points, parts), _positions = _field_body(beam_client, view)
    assert [len(triangles) for triangles, *_rest in parts] == [20, 0, 0]
    # the block not shown: its values color no cell, and the other cells keep their faces
    view.shown_groups = ["skin"]
    view.shown_field = "Cell"
    view.field_range = (1, 3)
    (_points, parts), positions = _field_body(beam_client, view)
    assert [len(triangles) for triangles, *_rest in parts] == [20, 20]
    assert positions[:20].tolist() == [1.0] * 20


def test_a_change_of_field_changes_the_field_s_version_but_not_the_geometry_s(
    beam: BeamMainView, beam_client: TestClient
) -> None:
    view = beam.beam
    view.mesh = mesh = _fielded_pair()
    view.shown_field = "Displacement"
    widget = _widget_id(view.renderer)
    first = _mesh_spec(beam_client, view)
    versions = [first["field"]["version"]]
    # the same surfaces, another field's values
    reversed_cells = Mesh(
        mesh.points,
        mesh.cells,
        {name: list(numbers) for name, numbers in mesh.groups.items()},
        {"Cell": MeshField([2, 1, 0], on=FieldLocation.CELLS)},
    )
    changes: list[Callable[[], None]] = [
        lambda: setattr(view, "shown_component", 0),
        lambda: setattr(view, "field_range", (0, 1)),
        lambda: setattr(view, "shown_field", "Cell"),
        lambda: setattr(view, "mesh", reversed_cells),
    ]
    for change in changes:
        change()
        spec = _mesh_spec(beam_client, view)
        assert spec["version"] == first["version"]
        versions.append(spec["field"]["version"])
    assert len(set(versions)) == len(versions)
    address = f"/_composeui/widget/{widget}/data/field"
    _check_outdated(beam_client.get(address, params={"version": versions[0]}))
    assert beam_client.get(address, params={"version": versions[-1]}).status_code == 200
    stranger = _Browser(beam_client.app)
    assert stranger.get(address, params={"version": versions[-1]}).status_code == 404
    view.shown_field = None
    assert _mesh_spec(beam_client, view)["field"] is None
    _check_outdated(beam_client.get(address, params={"version": versions[-1]}))
    label = _widget_id(beam.controls.camera.renderer)
    address = f"/_composeui/widget/{label}/data/field"
    assert beam_client.get(address, params={"version": versions[-1]}).status_code == 404


def _deformation_body(client: TestClient, view: MeshView) -> tuple[Any, Any]:
    """Get the geometry's points and the displacements that the page fetches at their versions."""
    import numpy as np  # noqa: PLC0415 (the mesh extra's)

    widget = _widget_id(view.renderer)
    spec = _mesh_spec(client, view)
    geometry = client.get(
        f"/_composeui/widget/{widget}/data/geometry", params={"version": spec["version"]}
    )
    response = client.get(
        f"/_composeui/widget/{widget}/data/deformation",
        params={"version": spec["deformation"]["version"]},
    )
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/octet-stream"
    assert response.headers["cache-control"] == "private, max-age=31536000, immutable"
    points, _parts = _decode(geometry.content)
    return points, np.frombuffer(response.content, dtype="<f4").reshape(-1, 3)


def test_the_deformation_route_gives_a_displacement_per_point_in_the_geometry_s_order(
    beam: BeamMainView, beam_client: TestClient
) -> None:
    import numpy as np  # noqa: PLC0415 (the mesh extra's)

    beam.beam.mesh = _fielded_pair()
    beam.beam.deformation = "Displacement"
    beam.beam.deformation_scale = 10
    # the right cube's points only: not the mesh's order
    beam.beam.shown_groups = ["right"]
    beam.beam.other_cells = OtherCells.HIDDEN
    assert _mesh_spec(beam_client, beam.beam)["deformation"]["scale"] == 10
    points, displacement = _deformation_body(beam_client, beam.beam)
    assert sorted(set(points[:, 0].tolist())) == [1, 2]
    # x along x, in the plane: the page multiplies it by the scale
    expected = np.column_stack([points[:, 0], np.zeros(len(points)), np.zeros(len(points))])
    assert displacement.tolist() == expected.tolist()


def test_a_change_of_deformation_scale_keeps_the_versions_and_another_field_changes_its_own(
    beam: BeamMainView, beam_client: TestClient
) -> None:
    import numpy as np  # noqa: PLC0415 (the mesh extra's)

    view = beam.beam
    view.mesh = mesh = _fielded_pair()
    view.deformation = "Displacement"
    widget = _widget_id(view.renderer)
    address = f"/_composeui/widget/{widget}/data/deformation"
    first = _mesh_spec(beam_client, view)
    # the scale alone: the page moves the points by the values it has
    view.deformation_scale = 3
    spec = _mesh_spec(beam_client, view)
    assert (spec["version"], spec["deformation"]) == (
        first["version"],
        {"version": first["deformation"]["version"], "scale": 3},
    )
    # the same surfaces, other values: another version
    view.mesh = Mesh(
        mesh.points,
        mesh.cells,
        {name: list(numbers) for name, numbers in mesh.groups.items()},
        {"Displacement": MeshField(np.ones((len(mesh.points), 3)), on=FieldLocation.POINTS)},
    )
    spec = _mesh_spec(beam_client, view)
    assert spec["version"] == first["version"]
    assert spec["deformation"]["version"] != first["deformation"]["version"]
    params = {"version": first["deformation"]["version"]}
    _check_outdated(beam_client.get(address, params=params))
    params = {"version": spec["deformation"]["version"]}
    assert beam_client.get(address, params=params).status_code == 200
    stranger = _Browser(beam_client.app)
    assert stranger.get(address, params=params).status_code == 404
    label = _widget_id(beam.controls.camera.renderer)
    label_address = f"/_composeui/widget/{label}/data/deformation"
    assert beam_client.get(label_address, params=params).status_code == 404
    # no field that moves the points: none to fetch
    for name in [None, "Missing"]:
        view.deformation = name
        assert _mesh_spec(beam_client, view)["deformation"] is None
        _check_outdated(beam_client.get(address, params=params))


def test_a_mesh_view_gives_its_page_the_fit_of_the_deformed_mesh(
    beam: BeamMainView, beam_client: TestClient
) -> None:
    view = beam.beam
    mesh = _fielded_pair()
    back = MeshField(-mesh.fields["Displacement"].values, on=FieldLocation.POINTS)
    view.mesh = Mesh(mesh.points, mesh.cells, fields={**mesh.fields, "Back": back})
    undeformed = _mesh_spec(beam_client, view)["fit"]
    assert undeformed["focal_point"] == [1, 0.5, 0.5]
    # the displacement is x along x: the two cubes go from 0 to 2 + scale * 2
    view.deformation_scale = 1
    view.deformation = "Displacement"
    assert _mesh_spec(beam_client, view)["fit"]["focal_point"] == [2, 0.5, 0.5]
    view.deformation_scale = 4
    assert _mesh_spec(beam_client, view)["fit"]["focal_point"] == [5, 0.5, 0.5]
    # another field, at the same scale
    view.deformation = "Back"
    assert _mesh_spec(beam_client, view)["fit"]["focal_point"] == [-3, 0.5, 0.5]
    view.deformation = None
    assert _mesh_spec(beam_client, view)["fit"] == undeformed


def test_a_mesh_view_gives_its_page_how_to_draw_the_mesh_before_its_deformation_and_fits_both(
    beam: BeamMainView, beam_client: TestClient
) -> None:
    view = beam.beam
    view.mesh = _fielded_pair()
    view.deformation = "Displacement"
    # x along x, turned back: the two cubes go from -4 to 0, and were from 0 to 2
    view.deformation_scale = -3
    alone = _mesh_spec(beam_client, view)
    assert alone["undeformed"] is None
    assert alone["fit"]["focal_point"] == [-2, 0.5, 0.5]
    view.undeformed = UndeformedEdges()
    beside = _mesh_spec(beam_client, view)
    assert beside["undeformed"] == {
        "shape": "edges",
        "opacity": 1,
        "colors": ["#a0a0a0", "#707070"],  # in the light theme, and the dark one
    }
    assert beside["fit"]["focal_point"] == [-1, 0.5, 0.5]
    view.undeformed = UndeformedSurface(opacity=0.4)
    beside = _mesh_spec(beam_client, view)
    assert (beside["undeformed"]["shape"], beside["undeformed"]["opacity"]) == ("surface", 0.4)


def test_a_mesh_view_at_the_user_s_camera_lets_go_of_the_mesh_that_it_fitted_before(
    beam: BeamMainView, beam_client: TestClient
) -> None:
    """A session of a large mesh would keep the old one in memory, as no fit replaces it."""
    view = beam.beam
    view.mesh = _fielded_pair()
    assert _mesh_spec(beam_client, view)["fit"] is not None
    old = weakref.ref(view.mesh.points)
    view.camera = MeshCamera(position=(30, -20, 25), focal_point=(10, 2, 2))
    view.mesh = _pair()
    assert _mesh_spec(beam_client, view)["fit"] is None
    assert old() is None


def test_a_field_asked_while_its_surfaces_are_made_waits_for_them_rather_than_make_them_again(
    beam: BeamMainView, beam_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The page asks for the surfaces and the field at once: a large mesh's take a while."""
    import numpy as np  # noqa: PLC0415 (the mesh extra's)

    view = beam.beam
    view.mesh = _fielded_pair()
    view.shown_field = "Displacement"
    spec = _mesh_spec(beam_client, view)
    renderer = view.renderer
    assert isinstance(renderer, graphics.WebMeshRenderer)
    make_geometry = renderer.data_at("geometry", spec["version"])
    make_field = renderer.data_at("field", spec["field"]["version"])
    assert make_geometry is not None
    assert make_field is not None
    made: list[str] = []
    entered, release = threading.Event(), threading.Event()
    make_surfaces = graphics._geometry  # noqa: SLF001 (what the routes make, held below)

    def held(*arguments: Any) -> Any:
        made.append(threading.current_thread().name)
        if threading.current_thread().name == "geometry":  # held until the field is asked
            entered.set()
            release.wait(timeout=30)
        return make_surfaces(*arguments)

    monkeypatch.setattr(graphics, "_geometry", held)
    bodies: dict[str, bytes] = {}
    geometry = threading.Thread(
        target=lambda: bodies.update(geometry=make_geometry()), name="geometry"
    )
    field = threading.Thread(target=lambda: bodies.update(field=make_field()), name="field")
    geometry.start()
    try:
        assert entered.wait(timeout=30)
        field.start()
        # time for the field's request to make the surfaces if it didn't wait for them
        field.join(timeout=0.5)
        assert field.is_alive()
    finally:
        release.set()
        geometry.join(timeout=30)
        if field.ident is not None:
            field.join(timeout=30)
    assert made == ["geometry"]
    _decoded, positions = _field_body(beam_client, view)
    assert np.frombuffer(bodies["field"], dtype="<f4").tolist() == positions.tolist()


@pytest.fixture
def left_mesh(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[WebSession, MeshView, list[str]]]:
    """Get a mesh on a page that its session frees, and what the server makes of it, in order."""
    pytest.importorskip("numpy")
    made: list[str] = []

    def count(module: Any, name: str) -> None:
        make = getattr(module, name)

        def counted(*arguments: Any) -> Any:
            made.append(name.lstrip("_"))
            return make(*arguments)

        monkeypatch.setattr(module, name, counted)

    count(graphics, "_geometry")
    count(meshes, "field_coloring")
    count(meshes, "mesh_displacement")
    count(graphics, "mesh_fit")
    main_view = LeftPagesMainView()
    view = main_view.router.pipe.part
    view.mesh = _fielded_pair()
    view.shown_field, view.deformation = "Displacement", "Displacement"
    session = WebSession(main_view, kept_pages=2)
    yield session, view, made
    session.close()


def _fetch_mesh(
    session: WebSession, view: MeshView, *, with_geometry: bool = True
) -> list[bytes | None]:
    """Show the page of the mesh, and ask for its geometry, field and deformation, as it does."""
    spec = _spec_in(_show_pages(session, "pipe"), view)
    widget_id = _widget_id(view.renderer)
    return [
        *([session.widget_data(widget_id, "geometry", spec["version"])] if with_geometry else []),
        session.widget_data(widget_id, "field", spec["field"]["version"]),
        session.widget_data(widget_id, "deformation", spec["deformation"]["version"]),
    ]


@pytest.mark.parametrize(
    ("asked", "times"),
    [
        # a page that opens asks for the three at once, which arrive in any order
        (["Displacement", "deformation", "geometry"], 1),
        (["geometry", "deformation", "Displacement", "Cell", "Displacement"], 1),
        # sent, the geometry leaves the server: a browser without its cache asks again
        (["geometry", "geometry"], 2),
        # a browser that has it from another session never asks: gone at the next step
        (["Displacement", "Cell", "geometry"], 2),
        (["deformation", "deformation", "geometry"], 2),
        # a field on the corners reads it at each step: kept while that field shows
        (["Corner", "geometry", "Corner", "geometry", "Corner"], 1),
        (["geometry", "Corner", "Corner"], 1),
        # also beside a deformation, whose requests come between the field's
        (["geometry", "Corner", "deformation", "Corner", "deformation", "Corner"], 1),
        (["Corner", "geometry", "Displacement", "Corner", "Corner"], 2),
    ],
)
def test_the_server_keeps_a_geometry_until_the_page_has_it_or_while_a_corner_field_reads_it(
    left_mesh: tuple[WebSession, MeshView, list[str]], asked: list[str], times: int
) -> None:
    """The geometry is most of what a session of a large mesh takes, and long to make again."""
    session, view, made = left_mesh
    view.shown_field = next((name for name in asked if name[0].isupper()), None)
    answers: dict[str, bytes | None] = {}
    for name in asked:
        if name[0].isupper():
            view.shown_field = name
        spec = _spec_in(_show_pages(session, "pipe"), view)
        widget_id = _widget_id(view.renderer)
        if name == "geometry":
            answer = session.widget_data(widget_id, "geometry", spec["version"])
        elif name == "deformation":
            answer = session.widget_data(widget_id, "deformation", spec["deformation"]["version"])
        else:
            answer = session.widget_data(widget_id, "field", spec["field"]["version"])
        assert answer is not None
        # the same content each time, kept or made again
        assert answers.setdefault(name, answer) == answer
    assert made.count("geometry") == times


def test_what_the_server_made_of_a_mesh_outlives_its_widget_for_the_same_mesh_alone(
    left_mesh: tuple[WebSession, MeshView, list[str]],
) -> None:
    """A large mesh's surfaces, fit, colors and displacements take seconds to make again."""
    session, view, made = left_mesh
    _geometry, *before = _fetch_mesh(session, view)
    each = ["field_coloring", "geometry", "mesh_displacement", "mesh_fit"]
    assert sorted(made) == each

    _show_pages(session, "pump", "help")
    assert view.renderer is None
    # without the geometry, which the browser has
    assert _fetch_mesh(session, view, with_geometry=False) == before
    assert sorted(made) == each

    session.handle_event(_widget_id(view.renderer), "camera", _MOVED)  # no fit to make since
    _show_pages(session, "pump", "help")
    assert view.mesh is not None
    old = weakref.ref(view.mesh.points)
    view.mesh = _pair()
    _show_pages(session, "pipe")
    assert old() is None  # what was made of it goes, the mesh with it


def test_a_geometry_made_while_its_page_is_freed_serves_the_page_shown_again(
    left_mesh: tuple[WebSession, MeshView, list[str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The user leaves a large mesh's page before its surfaces arrived, and comes back."""
    session, view, made = left_mesh
    version = _spec_in(_show_pages(session, "pipe"), view)["version"]
    widget_id = _widget_id(view.renderer)
    entered, release = threading.Event(), threading.Event()
    make = graphics._geometry  # noqa: SLF001 (what the route makes, held below)

    def held(*arguments: Any) -> Any:
        entered.set()
        assert release.wait(30)
        return make(*arguments)

    monkeypatch.setattr(graphics, "_geometry", held)
    bodies: list[bytes | None] = []
    asking = threading.Thread(
        target=lambda: bodies.append(session.widget_data(widget_id, "geometry", version))
    )
    asking.start()
    try:
        assert entered.wait(30)
        _show_pages(session, "pump", "help", "pipe")
    finally:
        release.set()
        asking.join(30)

    spec = _spec_in(_show_pages(session, "pipe"), view)
    assert session.widget_data(widget_id, "field", spec["field"]["version"]) is not None
    assert made.count("geometry") == 1
    assert bodies == [session.widget_data(widget_id, "geometry", version)]
