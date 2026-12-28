"""A map and its observable events, shared by renderer and browser tests."""

from __future__ import annotations

from typing_extensions import override

from composeui.core.colorscale import ColorScale
from composeui.core.view import (
    ButtonView,
    LabelView,
    MainView,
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
        tiles=False,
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
    map: MapView = child(MapView, title="Pickup locations", tiles=False)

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
        tiles=False,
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
        tiles=False,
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

    def _toggle_streets(self) -> None:
        self.map.tiles = not self.map.tiles

    def _toggle_lock(self) -> None:
        self.map.is_enabled = not self.map.is_enabled
