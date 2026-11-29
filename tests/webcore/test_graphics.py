"""Tests of the web map and mesh view."""

from __future__ import annotations

import json
import struct
import sys
from typing import TYPE_CHECKING, Any

import pytest

pytest.importorskip("starlette")
# Starlette's test client: httpx2, which needs Python 3.11, or httpx before it
pytest.importorskip("httpx2" if sys.version_info >= (3, 11) else "httpx")

from composeui.core._views.meshes import mesh_surface
from composeui.core.chartcolors import SERIES_COLORS
from composeui.core.view import CellType, Mesh, MeshCamera, MeshView, OtherCells
from composeui.webcore._renderers import graphics
from composeui.webcore.webapplication import WebApplication
from tests.maps import MapMainView
from tests.webcore.support import _Browser, _element, _find, _widget_id

if TYPE_CHECKING:
    from collections.abc import Iterator

    from starlette.testclient import TestClient

    from examples.beam import BeamMainView


def test_map_http_updates_events_and_tile_attribution() -> None:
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
        assert spec["points"] == [[-73.98, 40.73]]
        assert spec["tiles"] is False
        assert "OpenStreetMap contributors" not in figure.text
        response = client.post(
            f"/_composeui/widget/{widget}",
            data={"event": "viewport", "latitude": "48.86", "longitude": "2.35", "zoom": "12"},
        )
        assert response.is_success
        center = view.map.center
        assert center is not None
        assert center.latitude == 48.86
        assert center.longitude == 2.35
        assert view.map.zoom == 12
        assert "Zoom 12" in response.text
        assert _find(response.text, widget) is None
        response = client.post(
            f"/_composeui/widget/{widget}",
            data={"event": "click", "latitude": "48.86", "longitude": "2.35"},
        )
        assert "Clicked 48.86, 2.35" in response.text
        view.map.tiles = True
        response = client.get("/")
        assert "© OpenStreetMap contributors" in response.text
        assert 'href="https://www.openstreetmap.org/copyright"' in response.text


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
    from examples.beam import BeamMainView  # noqa: PLC0415 (NumPy's)

    return BeamMainView()


@pytest.fixture
def beam_client(beam: BeamMainView) -> Iterator[TestClient]:
    with _Browser(WebApplication(build_main_view=lambda: beam).create_starlette_app()) as client:
        client.get("/")
        yield client


def _mesh_spec(client: TestClient, view: MeshView) -> dict[str, Any]:
    figure = _element(client.get("/").text, _widget_id(view.renderer))
    attributes = next(attrs for _tag, attrs in figure.descendants if "data-mesh" in attrs)
    spec = attributes["data-mesh"]
    assert spec is not None
    result: dict[str, Any] = json.loads(spec)
    return result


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
    assert figure.text == hostile + hostile  # the caption, then the description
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
    fitted = MeshView.fitted_camera(beam.beam.mesh)
    assert spec["camera"] == {
        "position": list(fitted.position),
        "focal_point": list(fitted.focal_point),
        "view_up": list(fitted.view_up),
    }
    assert spec["enabled"] is True
    beam.beam.other_cells = OtherCells.SHOWN
    beam.beam.edges = False
    beam.beam.is_enabled = False
    spec = _mesh_spec(beam_client, beam.beam)
    assert [(part["opacity"], part["edges"]) for part in spec["parts"]] == [(1, False)] * 3
    assert spec["enabled"] is False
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


def _decode(body: bytes) -> tuple[Any, list[tuple[Any, Any, Any, Any]]]:
    """Get the points and each part's triangles, their cells, edges and segments."""
    import numpy as np  # noqa: PLC0415 (the mesh extra's)

    (length,) = struct.unpack("<I", body[:4])
    header = json.loads(body[4 : 4 + length])
    offset = 4 + length
    assert offset % 4 == 0

    def take(dtype: str, count: int, width: int) -> Any:
        nonlocal offset
        array = np.frombuffer(body, dtype=dtype, count=count * width, offset=offset)
        offset += array.nbytes
        return array.reshape(count, width) if width > 1 else array

    points = take("<f4", header["points"], 3)
    parts = [
        (take("<u4", t, 3), take("<u4", t, 1), take("<u4", e, 2), take("<u4", s, 2))
        for t, e, s in header["parts"]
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
    response = beam_client.get(f"/_composeui/widget/{widget}/mesh", params={"version": version})
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/octet-stream"
    assert response.headers["cache-control"] == "private, max-age=31536000, immutable"
    assert response.headers["x-content-type-options"] == "nosniff"
    points, ((group, group_cells, group_edges, _), (other, other_cells, other_edges, _)) = _decode(
        response.content
    )
    assert sorted(map(tuple, points.tolist())) == sorted(map(tuple, pair.points.tolist()))
    # a cube each, its face against the other shown: 6 squares, 2 triangles each
    assert (len(group), len(other)) == (12, 12)
    assert points[group][..., 0].min() == 1
    assert points[other][..., 0].max() == 1
    assert (group_cells.tolist(), other_cells.tolist()) == ([1] * 12, [0] * 12)
    # the squares' sides; the other cells draw none
    assert (len(group_edges), len(other_edges)) == (12, 0)
    assert points[group_edges][..., 0].min() == 1
    # the group alone: the other cells hidden
    beam.beam.other_cells = OtherCells.HIDDEN
    version = _mesh_spec(beam_client, beam.beam)["version"]
    response = beam_client.get(f"/_composeui/widget/{widget}/mesh", params={"version": version})
    _, ((alone, _, _, _),) = _decode(response.content)
    assert len(alone) == 12
    # the whole mesh: one part, the face the cubes share inside it
    beam.beam.shown_groups = []
    version = _mesh_spec(beam_client, beam.beam)["version"]
    response = beam_client.get(f"/_composeui/widget/{widget}/mesh", params={"version": version})
    _, ((whole, whole_cells, whole_edges, _),) = _decode(response.content)
    assert (len(whole), len(whole_edges)) == (20, 20)
    assert sorted(whole_cells.tolist()) == [0] * 10 + [1] * 10


def test_the_geometry_is_made_once_for_its_version(
    beam: BeamMainView, beam_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A page load, or another tab, asks again: a large mesh's surfaces take a while."""
    made: list[object] = []
    make = mesh_surface

    def counted(mesh: Mesh, numbers: Any) -> Any:
        made.append(numbers)
        return make(mesh, numbers)

    monkeypatch.setattr(graphics, "mesh_surface", counted)
    widget = _widget_id(beam.beam.renderer)
    version = _mesh_spec(beam_client, beam.beam)["version"]
    address = f"/_composeui/widget/{widget}/mesh"
    first = beam_client.get(address, params={"version": version}).content
    assert len(made) == 3  # two groups and the other cells
    assert beam_client.get(address, params={"version": version}).content == first
    assert len(made) == 3


def test_the_geometry_route_answers_only_its_session_s_mesh_at_its_version(
    beam: BeamMainView, beam_client: TestClient
) -> None:
    widget = _widget_id(beam.beam.renderer)
    version = _mesh_spec(beam_client, beam.beam)["version"]
    label = _widget_id(beam.controls.camera.renderer)
    for address, params in [
        (f"/_composeui/widget/{widget}/mesh", {"version": "0" * 16}),
        (f"/_composeui/widget/{widget}/mesh", {}),
        (f"/_composeui/widget/{label}/mesh", {"version": version}),
    ]:
        assert beam_client.get(address, params=params).status_code == 404
    # another browser, without the session's cookie; not entered: its lifespan would stop the app's
    stranger = _Browser(beam_client.app)
    address = f"/_composeui/widget/{widget}/mesh"
    assert stranger.get(address, params={"version": version}).status_code == 404
    address = f"/_composeui/widget/{widget}/mesh"
    assert beam_client.get(address, params={"version": version}).status_code == 200
    beam.beam.mesh = None
    assert beam_client.get(address, params={"version": version}).status_code == 404


_MOVED = {"position": "30,-20,25.5", "focal_point": "10,2,2", "view_up": "0,0,1"}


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
    fitted = MeshView.fitted_camera(beam.beam.mesh)
    assert json.loads(str(attributes["data-mesh"]))["camera"]["position"] == list(fitted.position)
