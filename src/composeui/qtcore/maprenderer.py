"""The map renderer, loaded only when an application uses a map."""

from __future__ import annotations

from typing import TYPE_CHECKING

from typing_extensions import Protocol, override

from composeui.core._views.graphics import map_marks
from composeui.core.renderer import ViewLike
from composeui.core.view import MapPoint, MapView
from composeui.qtcore.qtrenderer import _QWIDGETSIZE_MAX, QtWidgetRenderer
from composeui.qtcore.widgets.qmap import QMap

if TYPE_CHECKING:
    from composeui.core.colorscale import ColorScale
    from composeui.core.signal import Signal, SignalNoArgs


class MapViewLike(ViewLike, Protocol):
    title: str
    center: MapPoint | None
    zoom: float | None
    points: list[MapPoint]
    color_scale: ColorScale
    legend_title: str
    value_format: str
    height: int
    tiles: bool
    user_agent: str
    clicked: Signal[float, float]
    viewport_changed: SignalNoArgs


class QtMapRenderer(QtWidgetRenderer[MapViewLike, QMap]):
    def __init__(self, view: MapViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "title": self._refresh_title,
                "center": self._refresh_center,
                "zoom": self._refresh_zoom,
                "points": self._refresh_points,
                "color_scale": self._refresh_color_scale,
                "legend_title": self._refresh_legend_title,
                "value_format": self._refresh_value_format,
                "height": self._refresh_height,
                "tiles": self._refresh_tiles,
                "user_agent": self._refresh_user_agent,
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            widget = self._rendered_object = QMap(self._view.user_agent, tiles=self._view.tiles)
            self._connect(widget.viewport_moved, self._viewport_moved)
            widget.point_clicked.connect(self._view.clicked.emit)
            self._connect(widget.map.resized, self._resize)
            self.refresh()

    @staticmethod
    def _refresh_title(_view: MapViewLike, widget: QMap, value: str) -> None:
        widget.title.setText(value)
        widget.title.setVisible(bool(value))
        widget.map.setAccessibleName(value)

    @staticmethod
    def _refresh_center(view: MapViewLike, widget: QMap, value: MapPoint | None) -> None:
        QtMapRenderer._fit(widget, view.points, value, view.zoom)

    @staticmethod
    def _refresh_zoom(view: MapViewLike, widget: QMap, value: float | None) -> None:
        QtMapRenderer._fit(widget, view.points, view.center, value)

    @staticmethod
    def _refresh_points(view: MapViewLike, widget: QMap, value: list[MapPoint]) -> None:
        QtMapRenderer._draw(widget, value, view.color_scale, view.value_format)
        QtMapRenderer._fit(widget, value, view.center, view.zoom)

    @staticmethod
    def _refresh_color_scale(view: MapViewLike, widget: QMap, value: ColorScale) -> None:
        QtMapRenderer._draw(widget, view.points, value, view.value_format)

    @staticmethod
    def _refresh_legend_title(_view: MapViewLike, widget: QMap, value: str) -> None:
        widget.legend.set_title(value)

    @staticmethod
    def _refresh_value_format(view: MapViewLike, widget: QMap, value: str) -> None:
        QtMapRenderer._draw(widget, view.points, view.color_scale, value)

    @staticmethod
    def _draw(widget: QMap, points: list[MapPoint], scale: ColorScale, value_format: str) -> None:
        """Give the canvas the points in runs of one color and radius, and show the legend if any.

        The canvas fills each run as one shape: a change of color per point would cost a fill
        per point. The points' texts follow the same order.
        """
        marks = map_marks(points, scale)
        runs: dict[tuple[str, float], list[int]] = {}
        for index, (color, radius) in enumerate(zip(marks.colors, marks.radii)):
            runs.setdefault((color, radius), []).append(index)
        order = [index for run in runs.values() for index in run]
        root = widget.root
        # the texts first: the points' change draws them again, and finds the one hovered
        root.setProperty("texts", [marks.texts[i] for i in order] if any(marks.texts) else [])
        root.setProperty("points", [[points[i].latitude, points[i].longitude] for i in order])
        root.setProperty(
            "runs", [[color, radius, len(run)] for (color, radius), run in runs.items()]
        )
        widget.legend.setVisible(marks.legend is not None)
        if marks.legend is not None:
            widget.legend.show_scale(scale, *marks.legend, value_format)

    @staticmethod
    def _fit(
        widget: QMap, points: list[MapPoint], center: MapPoint | None, zoom: float | None
    ) -> None:
        position, span_x, span_y = MapView.point_bounds(points, center)
        widget.root.setProperty("latitude", position.latitude)
        widget.root.setProperty("longitude", position.longitude)
        widget.root.setProperty(
            "zoom",
            zoom
            if zoom is not None
            else MapView.fitted_zoom(span_x, span_y, widget.map.width(), widget.map.height()),
        )

    def _resize(self) -> None:
        widget = self._rendered_object
        assert widget is not None
        view = self._view
        self._fit(widget, view.points, view.center, view.zoom)

    @staticmethod
    def _refresh_height(_view: MapViewLike, widget: QMap, value: int) -> None:
        widget.map.setFixedHeight(value)

    @override
    def _grow(self, *, grows: bool) -> None:
        widget = self._rendered_object
        assert widget is not None
        if grows:
            widget.map.setMaximumHeight(_QWIDGETSIZE_MAX)
        else:
            self._refresh_height(self._view, widget, self._view.height)

    def _configure(self, view: MapViewLike, widget: QMap, user_agent: str, *, tiles: bool) -> None:
        widget.configure(user_agent, tiles=tiles)
        self._refresh_center(view, widget, view.center)
        self._refresh_zoom(view, widget, view.zoom)
        self._refresh_points(view, widget, view.points)

    def _refresh_tiles(self, view: MapViewLike, widget: QMap, value: bool) -> None:
        self._configure(view, widget, view.user_agent, tiles=value)

    def _refresh_user_agent(self, view: MapViewLike, widget: QMap, value: str) -> None:
        self._configure(view, widget, value, tiles=view.tiles)

    def _viewport_moved(self, latitude: float, longitude: float, zoom: float) -> None:
        with self.stop_refresh():
            self._view.center = MapPoint(
                latitude=latitude,
                longitude=longitude,
            )
            self._view.zoom = zoom
        self._view.viewport_changed.emit()
