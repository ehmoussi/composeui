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
    child,
    define_view,
)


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
