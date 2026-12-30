"""What the user reads around a map or a mesh, and does on a map, on every backend that shows them.

The drawing itself, its shapes and its colors, is for each backend's own tests.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from composeui.core.colorscale import ColorScale
from composeui.core.view import (
    CellType,
    FieldLocation,
    MainView,
    MapMarker,
    MapPoint,
    MapView,
    Mesh,
    MeshField,
    MeshView,
    SelectionMode,
    child,
    define_view,
)

if TYPE_CHECKING:
    from tests.contracts.driver import Driver

#: a text that a toolkit could take for its own markup: HTML's, or a shortcut's letter
_PLAIN = "R&D <b>fan</b>"
_PARIS = MapMarker(latitude=48.86, longitude=2.35, value=0, radius=10, key="paris")
#: about 40 pixels to the east of Paris at the map's zoom, and 40 to the south
_EAST = MapMarker(latitude=48.86, longitude=2.3637, value=10, radius=10, key="east")
_SOUTH = MapPoint(latitude=48.851, longitude=2.35)


@define_view
class _StationsMainView(MainView):
    stations: MapView = child(
        MapView,
        title="Stations",
        background=None,
        center=MapPoint(latitude=48.86, longitude=2.35),
        zoom=12,
        points=[_PARIS, _EAST],
        color_scale=ColorScale(("#ff0000", "#00ff00")),
        legend_title="Bikes",
        selection_mode=SelectionMode.MULTIPLE,
    )


@pytest.mark.asyncio
async def test_a_map_shows_its_title_and_the_values_of_its_points_colors(driver: Driver) -> None:
    view = _StationsMainView()
    async with driver.open(view):
        assert driver.figure_title(view.stations) == "Stations"
        assert driver.color_legend(view.stations) == ["Bikes", "0", "2", "4", "6", "8", "10"]

        async with driver.by_code():
            view.stations.title = view.stations.legend_title = _PLAIN
            view.stations.value_format = "{:.1f}"
        assert driver.figure_title(view.stations) == _PLAIN
        ticks = ["0.0", "2.0", "4.0", "6.0", "8.0", "10.0"]
        assert driver.color_legend(view.stations) == [_PLAIN, *ticks]

        async with driver.by_code():
            view.stations.title = ""
            view.stations.points = [_SOUTH]  # without a value
        assert driver.figure_title(view.stations) == ""
        assert driver.color_legend(view.stations) == []


@pytest.mark.asyncio
async def test_a_click_on_a_map_gives_its_place_and_selects_the_point_there(
    driver: Driver,
) -> None:
    view = _StationsMainView()
    places: list[tuple[float, float]] = []
    points: list[MapPoint] = []
    selections: list[list[object]] = []
    view.stations.clicked.connect(lambda latitude, longitude: places.append((latitude, longitude)))
    view.stations.point_clicked.connect(points.append)
    view.stations.selection_changed.connect(lambda keys: selections.append(list(keys)))
    async with driver.open(view):
        await driver.click_map(view.stations, _EAST)
        await driver.click_map(view.stations, _SOUTH)  # no point there
        await driver.click_map(view.stations, _PARIS)
        assert places == [
            (pytest.approx(place.latitude, abs=0.001), pytest.approx(place.longitude, abs=0.001))
            for place in (_EAST, _SOUTH, _PARIS)
        ]
        assert points == [_EAST, _PARIS]
        assert selections == [["east"], ["east", "paris"]]

        await driver.click_map(view.stations, _EAST)  # selected: it leaves the selection
        assert selections[2:] == [["paris"]]

        async with driver.by_code():
            view.stations.is_enabled = False
        await driver.click_map(view.stations, _EAST)
        assert len(places) == 4


@pytest.mark.asyncio
async def test_the_app_selects_a_point_and_moves_a_map_without_a_signal(driver: Driver) -> None:
    view = _StationsMainView()
    told: list[str] = []
    view.stations.selection_changed.connect(lambda _keys: told.append("selection"))
    view.stations.viewport_changed.connect(lambda: told.append("viewport"))
    async with driver.open(view):
        async with driver.by_code():
            view.stations.selected_keys = ["paris"]
            view.stations.center = MapPoint(latitude=48.86, longitude=2.36)
            view.stations.zoom = 13
        assert told == []

        # the user's click on the point that the app selected deselects it, and is told
        await driver.click_map(view.stations, _PARIS)
        assert view.stations.selected_keys == []
        assert told == ["selection"]


@define_view
class _BeamMainView(MainView):
    beam: MeshView = child(MeshView, title="Beam", description="A beam clamped at its left end")


def _triangle() -> Mesh:
    """Get a triangle with the number of each point as its field "Deflection (mm)"."""
    return Mesh(
        [[0, 0, 0], [1, 0, 0], [0, 1, 0]],
        {CellType.TRIANGLE: [[0, 1, 2]]},
        fields={"Deflection (mm)": MeshField([0, 1, 2], on=FieldLocation.POINTS)},
    )


@pytest.mark.asyncio
async def test_a_mesh_shows_its_title_its_description_and_the_values_of_its_field(
    driver: Driver,
) -> None:
    pytest.importorskip("numpy")  # the mesh extra's
    view = _BeamMainView()
    async with driver.open(view):
        assert driver.figure_title(view.beam) == "Beam"
        assert driver.mesh_description(view.beam) == "A beam clamped at its left end"
        assert driver.color_legend(view.beam) == []

        async with driver.by_code():
            view.beam.title = view.beam.description = _PLAIN
            view.beam.mesh = _triangle()
            view.beam.shown_field = "Deflection (mm)"
            view.beam.value_format = "{:.1f}"
        assert driver.figure_title(view.beam) == _PLAIN
        assert driver.mesh_description(view.beam) == _PLAIN
        ticks = ["0.0", "0.5", "1.0", "1.5", "2.0"]
        assert driver.color_legend(view.beam) == ["Deflection (mm)", *ticks]

        async with driver.by_code():
            view.beam.title = ""
            view.beam.shown_field = None
        assert driver.figure_title(view.beam) == ""
        assert driver.color_legend(view.beam) == []
