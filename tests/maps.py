"""A map and its observable events, shared by renderer and browser tests."""

from __future__ import annotations

import attrs
from typing_extensions import override

from composeui.core.colorscale import ColorScale
from composeui.core.hexagons import HexagonGrid
from composeui.core.view import (
    OPEN_STREET_MAP,
    ButtonView,
    LabelView,
    MainView,
    MapArea,
    MapMarker,
    MapPoint,
    MapView,
    SelectionMode,
    child,
    define_view,
)

#: the pixels across a degree of longitude at zoom 12
PIXELS_PER_DEGREE = 256 * 2**12 / 360


@define_view
class MapMainView(MainView):
    app_title = "Maps"
    extension = ".maps"

    map: MapView = child(
        MapView,
        title="Pickup locations",
        background=None,
        center=MapPoint(latitude=40.73, longitude=-73.98),
        zoom=11,
        points=[MapPoint(latitude=40.73, longitude=-73.98)],
    )
    result: LabelView = child(LabelView, text="No map event")
    move: ButtonView = child(ButtonView, text="Move map")
    clear: ButtonView = child(ButtonView, text="Clear points")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.map.clicked.connect(self._clicked)
        self.map.viewport_changed.connect(self._moved)
        self.move.clicked.connect(self._move)
        self.clear.clicked.connect(self._clear)

    def _clicked(self, latitude: float, longitude: float) -> None:
        self.result.text = f"Clicked {latitude:.2f}, {longitude:.2f}"

    def _moved(self) -> None:
        center = self.map.center
        assert center is not None
        self.result.text = (
            f"Zoom {self.map.zoom:.0f}; center {center.latitude:.5f}, {center.longitude:.5f}"
        )

    def _move(self) -> None:
        self.map.center = MapPoint(latitude=48.86, longitude=2.35)
        self.map.zoom = 12
        self.map.points = [MapPoint(latitude=48.86, longitude=2.35)]

    def _clear(self) -> None:
        self.map.points = []
        self.result.text = "Points cleared"


@define_view
class AutoMapMainView(MapMainView):
    map: MapView = child(MapView, title="Pickup locations", background=None)

    @override
    def _move(self) -> None:
        self.map.points = [
            MapPoint(latitude=48.85, longitude=2.34),
            MapPoint(latitude=48.87, longitude=2.36),
        ]


@define_view
class ColoredMapMainView(MainView):
    """A map of two opaque markers, the one at its center red, of radius 16, the other green.

    The one at the center has a text on hover that looks like markup, and must show as text.
    """

    app_title = "Colored map"
    extension = ".maps"

    map: MapView = child(
        MapView,
        title="Depths",
        background=None,
        center=MapPoint(latitude=48.86, longitude=2.35),
        zoom=12,
        points=[
            MapMarker(latitude=48.86, longitude=2.35, value=0, radius=16, text="<b>Paris</b>"),
            MapMarker(latitude=48.87, longitude=2.36, value=1),
        ],
        color_scale=ColorScale(("#ff0000", "#00ff00")),
        legend_title="Depth (km)",
        point_opacity=1,
    )


@define_view
class SelectingMapMainView(MainView):
    """A map whose opaque points the user selects, at 40 pixels from each other.

    Two of them are at the center, "low" under "top"; "far" is on their right, and the point on
    their left has no key. The buttons change the selection and the points as an app does.
    """

    app_title = "Selecting map"
    extension = ".maps"

    map: MapView = child(
        MapView,
        title="Stations",
        background=None,
        center=MapPoint(latitude=48.86, longitude=2.35),
        zoom=12,
        points=[
            MapMarker(latitude=48.86, longitude=2.35, value=1, radius=10, text="Low", key="low"),
            MapMarker(latitude=48.86, longitude=2.35, value=0, radius=6, text="Top", key="top"),
            MapMarker(latitude=48.86, longitude=2.35 + 40 / PIXELS_PER_DEGREE, value=0, key="far"),
            MapMarker(latitude=48.86, longitude=2.35 - 40 / PIXELS_PER_DEGREE, value=0),
        ],
        color_scale=ColorScale(("#ff0000", "#00ff00"), low=0, high=1),
        point_opacity=1,
        selection_mode=SelectionMode.MULTIPLE,
    )
    result: LabelView = child(LabelView, text="Selected: none")
    select_low: ButtonView = child(ButtonView, text="Select low")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.map.selection_changed.connect(self._show)
        self.select_low.clicked.connect(self._select_low)

    def _show(self) -> None:
        self.result.text = f"Selected: {', '.join(map(str, self.map.selected_keys)) or 'none'}"

    def _select_low(self) -> None:
        self.map.selected_keys = ["low"]


@define_view
class ChangingMapMainView(ColoredMapMainView):
    """The colored map, whose points and settings the app changes while the page shows it."""

    result: LabelView = child(LabelView, text="No map event")
    points: ButtonView = child(ButtonView, text="New points")
    london: ButtonView = child(ButtonView, text="Go to London")
    fit: ButtonView = child(ButtonView, text="Fit the points")
    paris: ButtonView = child(ButtonView, text="Add Paris first")
    streets: ButtonView = child(ButtonView, text="Streets")
    faint: ButtonView = child(ButtonView, text="Faint points")
    invert: ButtonView = child(ButtonView, text="Invert the values")
    shift: ButtonView = child(ButtonView, text="Shift the points")
    lock: ButtonView = child(ButtonView, text="Lock")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.map.can_enlarge = True
        self.map.selection_mode = SelectionMode.MULTIPLE
        self.map.clicked.connect(self._clicked)
        self.map.viewport_changed.connect(self._moved)
        self.points.clicked.connect(self._change_points)
        self.london.clicked.connect(self._go_to_london)
        self.fit.clicked.connect(self._fit)
        self.paris.clicked.connect(self._add_paris)
        self.streets.clicked.connect(self._toggle_streets)
        self.faint.clicked.connect(self._fade)
        self.invert.clicked.connect(self._invert)
        self.shift.clicked.connect(self._shift)
        self.lock.clicked.connect(self._toggle_lock)

    def _clicked(self, latitude: float, longitude: float) -> None:
        self.result.text = f"Clicked {latitude:.2f}, {longitude:.2f}"

    def _moved(self) -> None:
        center = self.map.center
        assert center is not None
        self.result.text = f"Center {center.latitude:.3f}, {center.longitude:.3f}"

    def _change_points(self) -> None:
        """Show one point alone, in London, the red of the scale's lowest value."""
        self.map.color_scale = ColorScale(("#ff0000", "#00ff00"), low=0, high=1)
        self.map.points = [
            MapMarker(latitude=51.5, longitude=0, value=0, radius=16, text="London", key="london")
        ]

    def _add_paris(self) -> None:
        paris = MapMarker(latitude=48.86, longitude=2.35, value=1, key="paris")
        self.map.points = [paris, *self.map.points]

    def _go_to_london(self) -> None:
        self.map.center = MapPoint(latitude=51.5, longitude=0)
        self.map.zoom = 12

    def _fit(self) -> None:
        self.map.center = self.map.zoom = None

    def _fade(self) -> None:
        self.map.point_opacity = 0.5

    def _invert(self) -> None:
        """Give the other values and radii to the points, at the same places."""
        self.map.points = [
            attrs.evolve(point, value=1 - point.value, radius=19 - point.radius, text="Inverted")
            for point in self.map.points
            if isinstance(point, MapMarker) and point.value is not None
        ]

    def _shift(self) -> None:
        """Move the points 100 pixels to the right, with the same colors, radii and texts."""
        self.map.points = [
            attrs.evolve(point, longitude=point.longitude + 100 / PIXELS_PER_DEGREE)
            for point in self.map.points
        ]

    def _toggle_streets(self) -> None:
        self.map.background = OPEN_STREET_MAP if self.map.background is None else None

    def _toggle_lock(self) -> None:
        self.map.is_enabled = not self.map.is_enabled


#: hexagons of about 100 pixels, on the map of `HexagonsMapMainView`
HEXAGONS = HexagonGrid(width=2514, latitude=48.86)
#: one of a row half a hexagon to the east of the others
HEXAGON = HEXAGONS.cell(48.88, 2.35)
_BOX = HEXAGONS.areas({HEXAGON: 0})[0].polygons.boxes[0]


@define_view
class HexagonsMapMainView(MainView):
    """A map that shows two hexagons side by side: green in its center, and red to its east."""

    app_title = "Hexagons map"
    extension = ".maps"

    map: MapView = child(
        MapView,
        title="Pickups",
        background=None,
        center=MapPoint(latitude=(_BOX[1] + _BOX[3]) / 2, longitude=(_BOX[0] + _BOX[2]) / 2),
        zoom=12,
        areas=HEXAGONS.areas(
            {HEXAGON: 2000, HEXAGON + 1: 1},
            text="Pickups: {:,}",
        ),
        area_color_scale=ColorScale(("#ff0000", "#00ff00")),
        area_opacity=1,
        selection_mode=SelectionMode.SINGLE,
    )
    result: LabelView = child(LabelView, text="Selected: none")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.map.area_clicked.connect(self._show)

    def _show(self, area: MapArea) -> None:
        self.result.text = f"Selected: {area.value:.0f} pickups"


def square(west: float, east: float, half_height: float = 0.02) -> list[tuple[float, float]]:
    """Get a ring around the latitude 48.86, from `west` to `east`, in pixels from 2.35."""
    left, right = 2.35 + west / PIXELS_PER_DEGREE, 2.35 + east / PIXELS_PER_DEGREE
    south, north = 48.86 - half_height, 48.86 + half_height
    return [(left, south), (right, south), (right, north), (left, north), (left, south)]


@define_view
class AreasMapMainView(MainView):
    """A map of opaque areas that the user selects, and a point without a value in one of them.

    From its center, in pixels: "west" is red from -100 to 0, with a hole from -60 to -20, and an
    island from 120 to 160. "east" is green from 0 to 100, with the point at 50. An area without
    a value, a key or a text goes from -160 to -100.
    """

    app_title = "Areas map"
    extension = ".maps"

    map: MapView = child(
        MapView,
        title="Districts",
        background=None,
        center=MapPoint(latitude=48.86, longitude=2.35),
        zoom=12,
        areas=[
            MapArea(
                polygons=[[square(-100, 0), square(-60, -20, 0.01)], [square(120, 160)]],
                value=0,
                text="<b>West</b>",
                key="west",
            ),
            MapArea(polygons=[[square(0, 100)]], value=1, text="East", key="east"),
            MapArea(polygons=[[square(-160, -100)]]),
        ],
        area_color_scale=ColorScale(("#ff0000", "#00ff00")),
        area_legend_title="Bikes",
        area_opacity=1,
        points=[
            MapMarker(
                latitude=48.86, longitude=2.35 + 50 / PIXELS_PER_DEGREE, radius=8, text="Station"
            )
        ],
        point_opacity=1,
        selection_mode=SelectionMode.MULTIPLE,
    )
    result: LabelView = child(LabelView, text="Selected: none")
    swap: ButtonView = child(ButtonView, text="Swap the values")
    turn: ButtonView = child(ButtonView, text="Turn the areas")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.map.selection_changed.connect(self._show)
        self.swap.clicked.connect(self._swap)
        self.turn.clicked.connect(self._turn)

    def _swap(self) -> None:
        """Give the value 0 to the areas of value 1, and 1 to those of value 0."""
        self.map.areas = [
            area if area.value is None else attrs.evolve(area, value=1 - area.value)
            for area in self.map.areas
        ]

    def _turn(self) -> None:
        """Give the areas in the opposite order."""
        self.map.areas = self.map.areas[::-1]

    def _show(self) -> None:
        self.result.text = f"Selected: {', '.join(map(str, self.map.selected_keys)) or 'none'}"
