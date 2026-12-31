"""The map renderer, loaded only when an application uses a map."""

from __future__ import annotations

from typing import TYPE_CHECKING

from typing_extensions import Protocol, override

from composeui.core._views.graphics import (
    MAP_POINT_COLOR,
    MAP_POINT_RADIUS,
    area_marks,
    map_marks,
    selected_indexes,
)
from composeui.core.renderer import ViewLike
from composeui.core.view import MapPoint, MapView
from composeui.qtcore.qtrenderer import _QWIDGETSIZE_MAX, QtWidgetRenderer
from composeui.qtcore.qtslot import connect_slot
from composeui.qtcore.widgets.qmap import QMap

if TYPE_CHECKING:
    from collections.abc import Sequence

    from composeui.core._views.mapareas import MapArea, MapKey
    from composeui.core._views.mapbackground import MapBackground
    from composeui.core._views.tables import SelectionMode
    from composeui.core.colorscale import ColorScale
    from composeui.core.signal import Signal, SignalNoArgs


class MapViewLike(ViewLike, Protocol):
    title: str
    center: MapPoint | None
    zoom: float | None
    world_longitude: float | None
    points: list[MapPoint]
    color_scale: ColorScale
    legend_title: str
    value_format: str
    areas: list[MapArea]
    area_color_scale: ColorScale
    area_legend_title: str
    area_value_format: str
    area_opacity: float
    selection_mode: SelectionMode | None
    selected_keys: Sequence[MapKey]
    point_opacity: float
    height: int
    background: MapBackground | None
    user_agent: str
    clicked: Signal[float, float]
    viewport_changed: SignalNoArgs

    def click_at(self, latitude: float, longitude: float, point: MapPoint | None) -> None: ...


class QtMapRenderer(QtWidgetRenderer[MapViewLike, QMap]):
    def __init__(self, view: MapViewLike) -> None:
        super().__init__(view)
        #: the points and the scale that the canvas shows, None before any: kept, not their ids,
        #: which a new object can take once the view lets go of them
        self._drawn: tuple[list[MapPoint], ColorScale] | None = None
        #: the range of the legend shown, None when no point has a value
        self._legend: tuple[float, float] | None = None
        #: as `_drawn` and `_legend`, for the areas
        self._drawn_areas: tuple[list[MapArea], ColorScale] | None = None
        self._area_legend: tuple[float, float] | None = None
        self._refresh_dispatcher.update(
            {
                "title": self._refresh_title,
                "center": self._refresh_center,
                "zoom": self._refresh_zoom,
                "world_longitude": self._refresh_world_longitude,
                "points": self._refresh_points,
                "color_scale": self._refresh_color_scale,
                "legend_title": self._refresh_legend_title,
                "value_format": self._refresh_value_format,
                "areas": self._refresh_areas,
                "area_color_scale": self._refresh_area_color_scale,
                "area_legend_title": self._refresh_area_legend_title,
                "area_value_format": self._refresh_area_value_format,
                "area_opacity": self._refresh_area_opacity,
                # a click reads it
                "selection_mode": lambda _view, _widget, _value: None,
                "selected_keys": self._refresh_selected_keys,
                "point_opacity": self._refresh_point_opacity,
                "height": self._refresh_height,
                "background": self._refresh_background,
                "user_agent": self._refresh_user_agent,
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            widget = self._rendered_object = QMap(self._view.user_agent, self._view.background)
            self._connect(widget.viewport_moved, self._viewport_moved)
            self._connect(widget.clicked, self._clicked)
            connect_slot(widget.map.resized, widget.map, self._resize)  # by the code's height too
            self._connect(widget.left_component, self._configure_late)
            self.refresh()

    @staticmethod
    def _refresh_title(_view: MapViewLike, widget: QMap, value: str) -> None:
        widget.title.setText(value)
        widget.title.setVisible(bool(value))
        widget.map.setAccessibleName(value)

    @staticmethod
    def _refresh_center(view: MapViewLike, widget: QMap, value: MapPoint | None) -> None:
        QtMapRenderer._fit(
            widget, (view.points, view.areas), value, view.zoom, view.world_longitude
        )

    @staticmethod
    def _refresh_zoom(view: MapViewLike, widget: QMap, value: float | None) -> None:
        QtMapRenderer._fit(
            widget, (view.points, view.areas), view.center, value, view.world_longitude
        )

    @staticmethod
    def _refresh_world_longitude(view: MapViewLike, widget: QMap, value: float | None) -> None:
        QtMapRenderer._fit(widget, (view.points, view.areas), view.center, view.zoom, value)

    def _refresh_points(self, view: MapViewLike, widget: QMap, value: list[MapPoint]) -> None:
        self._draw(widget, value, view.color_scale)
        self._mark(widget, value, view.selected_keys)
        QtMapRenderer._fit(
            widget, (value, view.areas), view.center, view.zoom, view.world_longitude
        )

    def _refresh_areas(self, view: MapViewLike, widget: QMap, value: list[MapArea]) -> None:
        self._draw_areas(widget, value, view.area_color_scale)
        widget.areas.show_selected(selected_indexes(value, view.selected_keys))
        QtMapRenderer._fit(
            widget, (view.points, value), view.center, view.zoom, view.world_longitude
        )

    def _refresh_area_color_scale(self, view: MapViewLike, widget: QMap, value: ColorScale) -> None:
        self._draw_areas(widget, view.areas, value)

    @staticmethod
    def _refresh_area_legend_title(_view: MapViewLike, widget: QMap, value: str) -> None:
        widget.area_legend.set_title(value)

    def _refresh_area_value_format(self, view: MapViewLike, widget: QMap, value: str) -> None:
        if self._area_legend is not None:
            widget.area_legend.show_scale(view.area_color_scale, *self._area_legend, value)

    @staticmethod
    def _refresh_area_opacity(_view: MapViewLike, widget: QMap, value: float) -> None:
        widget.areas.show_opacity(value)

    def _draw_areas(self, widget: QMap, areas: list[MapArea], scale: ColorScale) -> None:
        """Paint the areas, and show their legend if any; those painted last stay (`_draw`)."""
        if (
            self._drawn_areas is not None
            and self._drawn_areas[0] is areas
            and self._drawn_areas[1] is scale
        ):
            return
        self._drawn_areas = (areas, scale)
        marks = area_marks(areas, scale)
        widget.show_areas(areas, marks.colors)
        self._area_legend = marks.legend
        widget.area_legend.setVisible(marks.legend is not None)
        if marks.legend is not None:
            widget.area_legend.show_scale(scale, *marks.legend, self._view.area_value_format)

    def _refresh_color_scale(self, view: MapViewLike, widget: QMap, value: ColorScale) -> None:
        self._draw(widget, view.points, value)

    @staticmethod
    def _refresh_legend_title(_view: MapViewLike, widget: QMap, value: str) -> None:
        widget.legend.set_title(value)

    def _refresh_value_format(self, view: MapViewLike, widget: QMap, value: str) -> None:
        # only the legend's ticks change, not the points
        if self._legend is not None:
            widget.legend.show_scale(view.color_scale, *self._legend, value)

    def _refresh_selected_keys(
        self, view: MapViewLike, widget: QMap, value: Sequence[MapKey]
    ) -> None:
        self._mark(widget, view.points, value)
        widget.areas.show_selected(selected_indexes(view.areas, value))

    @staticmethod
    def _mark(widget: QMap, points: list[MapPoint], keys: Sequence[MapKey]) -> None:
        widget.root.setProperty("selected", selected_indexes(points, keys))

    @staticmethod
    def _refresh_point_opacity(_view: MapViewLike, widget: QMap, value: float) -> None:
        widget.root.setProperty("pointOpacity", value)

    def _draw(self, widget: QMap, points: list[MapPoint], scale: ColorScale) -> None:
        """Give the canvas each point's color, radius and text, and show the legend if any.

        A single color or radius stands for all the points. The points and the scale drawn
        last are kept: a render's refresh of each field draws them once.
        """
        if self._drawn is not None and self._drawn[0] is points and self._drawn[1] is scale:
            return
        self._drawn = (points, scale)
        marks = map_marks(points, scale)
        root = widget.root
        root.setProperty("texts", marks.texts if any(marks.texts) else [])
        root.setProperty("colors", [MAP_POINT_COLOR] if marks.legend is None else marks.colors)
        uniform = all(radius == MAP_POINT_RADIUS for radius in marks.radii)
        root.setProperty("radii", [MAP_POINT_RADIUS] if uniform else marks.radii)
        root.setProperty("points", [[point.latitude, point.longitude] for point in points])
        self._legend = marks.legend
        widget.legend.setVisible(marks.legend is not None)
        if marks.legend is not None:
            widget.legend.show_scale(scale, *marks.legend, self._view.value_format)

    @staticmethod
    def _fit(
        widget: QMap,
        content: tuple[list[MapPoint], list[MapArea]],
        center: MapPoint | None,
        zoom: float | None,
        world_longitude: float | None,
    ) -> None:
        position, span_x, span_y = MapView.point_bounds(
            content[0], center, world_longitude, content[1]
        )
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
        self._fit(widget, (view.points, view.areas), view.center, view.zoom, view.world_longitude)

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

    def _configure(
        self, view: MapViewLike, widget: QMap, user_agent: str, background: MapBackground | None
    ) -> None:
        if not widget.configure(user_agent, background):
            return
        # a new component, without the points and the areas
        self._drawn = None
        self._drawn_areas = None
        self._refresh_center(view, widget, view.center)
        self._refresh_zoom(view, widget, view.zoom)
        self._refresh_points(view, widget, view.points)
        self._refresh_point_opacity(view, widget, view.point_opacity)
        self._refresh_areas(view, widget, view.areas)
        self._refresh_area_opacity(view, widget, view.area_opacity)

    def _refresh_background(
        self, view: MapViewLike, widget: QMap, value: MapBackground | None
    ) -> None:
        self._configure(view, widget, view.user_agent, value)

    def _refresh_user_agent(self, view: MapViewLike, widget: QMap, value: str) -> None:
        self._configure(view, widget, value, view.background)

    def _configure_late(self) -> None:
        widget = self._rendered_object
        assert widget is not None
        self._configure(self._view, widget, self._view.user_agent, self._view.background)

    def _clicked(self, latitude: float, longitude: float, index: int) -> None:
        self._view.click_at(latitude, longitude, None if index < 0 else self._view.points[index])

    def _viewport_moved(self, latitude: float, longitude: float, zoom: float) -> None:
        with self.stop_refresh():
            self._view.center = MapPoint(
                latitude=latitude,
                longitude=longitude,
            )
            self._view.zoom = zoom
        self._view.viewport_changed.emit()
