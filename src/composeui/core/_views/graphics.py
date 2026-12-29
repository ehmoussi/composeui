"""The map and the drawing views, and the shapes a drawing holds."""

from __future__ import annotations

import enum
import math
import operator
from collections.abc import Sequence
from itertools import accumulate
from typing import (
    TYPE_CHECKING,
    Any,
    ClassVar,
    Optional,
    Union,
    cast,
)

import attrs
from typing_extensions import assert_never

from composeui.core._views.base import (
    _COLOR_PATTERN,
    OMIT,
    UI_TEXT,
    EnlargeMixin,
    ItemList,
    View,
    _check_height,
    _check_value_format,
    _fixed,
    define_view,
    emit_if_made,
    leave_out,
    notify_renderer,
)
from composeui.core._views.charts import LineStyle
from composeui.core._views.content import TextRole
from composeui.core._views.mapareas import (
    MAP_LATITUDE_LIMIT,
    MapArea,
    MapKey,
    _check_map_value,
    _to_map_key,
    _to_map_value,
    area_at,
    mercator_latitude,
    mercator_y,
)
from composeui.core._views.mapbackground import OPEN_STREET_MAP, MapBackground
from composeui.core._views.tables import SelectionMode
from composeui.core.colorscale import ColorScale
from composeui.core.signal import Signal, SignalNoArgs

if TYPE_CHECKING:
    from collections.abc import Iterable


@attrs.frozen(kw_only=True)
class MapPoint:
    """A geographic position, given as latitude and longitude in degrees.

    Both arguments are keyword-only. Latitude is limited to the range of a Web Mercator map.
    """

    latitude: float = attrs.field(
        converter=float,
        validator=[
            attrs.validators.ge(-MAP_LATITUDE_LIMIT),
            attrs.validators.le(MAP_LATITUDE_LIMIT),
        ],
    )
    longitude: float = attrs.field(
        converter=float, validator=[attrs.validators.ge(-180), attrs.validators.le(180)]
    )


def _check_map_radius(_point: MapMarker, _attribute: attrs.Attribute[Any], radius: float) -> None:
    if not (math.isfinite(radius) and radius > 0):
        msg = f"Cannot draw a MapMarker of radius {radius}: give a positive number of pixels."
        raise ValueError(msg)


#: the radius of a map's point, in pixels
MAP_POINT_RADIUS = 3.0


@attrs.frozen(kw_only=True)
class MapMarker(MapPoint):
    """A map's point that carries data: a value that the map colors, a radius, a text on hover.

    All arguments are keyword-only. A `value` of None or NaN takes no color of the map's
    `color_scale`. The user can select a point that has a `key` (`MapView.selection_mode`).
    """

    #: the number that the map's color scale colors; None, or NaN: none
    value: Optional[float] = attrs.field(
        default=None, converter=_to_map_value, validator=_check_map_value
    )
    #: the radius of the point, in pixels at every zoom
    radius: float = attrs.field(
        default=MAP_POINT_RADIUS, converter=float, validator=_check_map_radius
    )
    #: the plain text shown while the pointer is over the point; "": none
    text: str = ""
    #: what `MapView.selected_keys` names the point by, e.g. a record's id; points of the same
    #: key are selected together; None: the point can't be selected
    key: Optional[MapKey] = attrs.field(default=None, converter=_to_map_key)


#: the color of a map's points, or of its areas, when none has a value
MAP_POINT_COLOR = "#2563eb"
#: the color of a point, or of an area, without a value when others have one
MAP_NO_VALUE_COLOR = "#9ca3af"


@attrs.frozen
class MapMarks:
    """What a backend draws of a map's points: the color, radius and text of each, the legend."""

    #: each point's color, as #rrggbb, in the order of the points
    colors: list[str]
    #: each point's radius, in pixels, in the order of the points
    radii: list[float]
    #: each point's text on hover, "" for none, in the order of the points
    texts: list[str]
    #: the range of the colors' legend; None: no point has a value, and the map shows none
    legend: Optional[tuple[float, float]]


def map_marks(points: Sequence[MapPoint], scale: ColorScale) -> MapMarks:
    """Get the colors of a map's points, by their values on `scale`, their radii and texts.

    A scale without its own `low` or `high` takes the lowest or the highest value. Without a
    range, such as for a `LogSpacing` and no value over 0, no point takes a color of the scale.
    """
    values: list[Optional[float]] = []
    radii: list[float] = []
    texts: list[str] = []
    for point in points:
        if isinstance(point, MapMarker):
            values.append(point.value)
            radii.append(point.radius)
            texts.append(point.text)
        else:
            values.append(None)
            radii.append(MAP_POINT_RADIUS)
            texts.append("")
    colors, legend = _value_colors(values, scale)
    return MapMarks(colors, radii, texts, legend)


@attrs.frozen
class AreaMarks:
    """What a backend draws of a map's areas: the color and the text of each, the legend."""

    #: each area's color, as #rrggbb, in the order of the areas
    colors: list[str]
    #: each area's text on hover, "" for none, in the order of the areas
    texts: list[str]
    #: the range of the colors' legend; None: no area has a value, and the map shows none
    legend: Optional[tuple[float, float]]


def area_marks(areas: Sequence[MapArea], scale: ColorScale) -> AreaMarks:
    """Get the colors of a map's areas, by their values on `scale`, and their texts."""
    colors, legend = _value_colors([area.value for area in areas], scale)
    return AreaMarks(colors, [area.text for area in areas], legend)


def _value_colors(
    values: list[Optional[float]], scale: ColorScale
) -> tuple[list[str], Optional[tuple[float, float]]]:
    """Get the color of each value on `scale`, and the range of the legend: None without a range."""
    known = [value for value in values if value is not None]
    if not known:
        return [MAP_POINT_COLOR] * len(values), None
    try:
        low, high = scale.range(scale.usable_low(min(known), known), max(known))
    except ValueError:  # no value on the scale, e.g. none over 0 for a logarithm
        return [MAP_POINT_COLOR] * len(values), None
    try:
        import numpy as np  # noqa: PLC0415 (optional: an array colors 10 times faster)
    except ImportError:  # pragma: no cover (NumPy is in every test environment)
        colors = scale.colors_of(values, low=low, high=high)
    else:
        array = np.array([math.nan if value is None else value for value in values], dtype=float)
        colors = scale.colors_of(array, low=low, high=high)
    return [color or MAP_NO_VALUE_COLOR for color in colors], (low, high)


def _to_map_keys(keys: Sequence[MapKey]) -> list[MapKey]:
    """Get the keys as a list, each once: a table's `selected_ids` too."""
    unique = dict.fromkeys(str(k) if isinstance(k, str) else operator.index(k) for k in keys)
    # fixed here: the hook that fixes the lists of the fields runs before this converter
    return cast("list[MapKey]", _fixed(list(unique), "MapView.selected_keys"))


def selected_indexes(
    items: Union[Sequence[MapPoint], Sequence[MapArea]], keys: Sequence[MapKey]
) -> list[int]:
    """Get the indexes of the points, or the areas, that a map marks as selected, in order."""
    if len(keys) == 0:
        return []
    selected = set(keys)
    return [
        index
        for index, item in enumerate(items)
        if isinstance(item, (MapMarker, MapArea)) and item.key in selected
    ]


#: what the log says of saved keys that a map no longer takes
_KEYS_LEFT_OUT = "Cannot restore all of %s.selected_keys: %d of the %d saved are kept"


def _symmetric_span(xs: Sequence[float], center: float) -> float:
    """Get the width around `center` that holds `xs`, all fractions of the world's width."""
    return 2 * max(abs((x - center + 0.5) % 1 - 0.5) for x in xs)


def _span_around(ranges: Sequence[tuple[float, float]], center: float) -> float:
    """Get the width around `center` that holds `ranges`, all fractions of the world's width."""
    opposite = (center + 0.5) % 1
    if any(left < opposite < right for left, right in ranges):
        return 1.0
    return _symmetric_span([x for ends in ranges for x in ends], center)


@define_view
class MapView(EnlargeMixin, View):
    """An interactive map of points and areas, over the streets or over the countries.

    Qt uses Qt Location, and the web uses deck.gl. Textual does not render this view.
    With ``center=None`` and ``zoom=None``, the map fits its points and areas and follows new data
    and widget sizes. Each explicit value overrides its automatic value. A user pan or
    zoom sets both values; new points then keep that viewport. Reset both to None to fit
    again. The study saves these settings, but not the points, the areas or the background.
    `world_longitude` is the longitude at the middle of a map that fits points spread over more
    than half of the world.

    A `MapMarker` carries a value: `color_scale` gives it its color, and a legend under the map
    shows the scale, with `legend_title` over it and its values in `value_format`. A map whose
    points have no value shows them in blue, without a legend. A marker also sets its radius,
    and a text that shows while the pointer is over it. The points are translucent, unless
    `point_opacity` is 1.

    `areas` are regions, such as towns, drawn under the points. `area_color_scale` colors each
    `MapArea` by its value, and a legend of their own shows the scale. For more points than a map
    can show one by one, `composeui.core.hexagons.HexagonGrid` counts them in hexagons, as areas.

    `point_clicked` emits the point that the user clicks, and `area_clicked` the area. With a
    `selection_mode`, the click also selects it by its `key`. The map draws the selected points
    opaque, in a ring, over the others, and the selected areas with a dark outline.
    `selected_keys` holds their keys, and `selection_changed` emits them when the user changes
    them. The keys stay when new `points` or `areas` don't hold them, and the study saves them.
    """

    _renderer_key = "map"
    MAX_ZOOM: ClassVar[int] = 19

    def _reconcile_mode(
        self, attribute: attrs.Attribute[Any], mode: Optional[SelectionMode]
    ) -> Optional[SelectionMode]:
        """Keep only the first selected key when the map comes to select a single point."""
        if mode is SelectionMode.SINGLE and len(self.selected_keys) > 1:
            self.selected_keys = self.selected_keys[:1]
        return cast("Optional[SelectionMode]", notify_renderer(self, attribute, mode))

    def _check_selected_keys(
        self, _attribute: attrs.Attribute[Any], keys: Sequence[MapKey]
    ) -> None:
        if self.selection_mode is SelectionMode.SINGLE and len(keys) > 1:
            msg = (
                f"Cannot set {type(self).__name__}.selected_keys to {keys}: the map selects a"
                " single point or area."
            )
            raise ValueError(msg)

    def loadable(self, name: str, value: Any) -> Any:
        """Get the part of a saved field (`name`) that the map still takes.

        A map that now selects a single point keeps the first of the keys saved.
        """
        if (
            name == "selected_keys"
            and self.selection_mode is SelectionMode.SINGLE
            and len(value) > 1
        ):
            leave_out(_KEYS_LEFT_OUT, type(self).__name__, 1, len(value))
            return value[:1]
        return value

    def click_at(self, latitude: float, longitude: float, point: Optional[MapPoint]) -> None:
        """Do what the user's click on the map does, on `point`, or on none of its points.

        The backends call it. Without a point, the click is on the area there, if any.
        """
        self.clicked.emit(latitude, longitude)
        if point is None:
            index = area_at(self.areas, latitude, longitude)
            if index is not None:
                area = self.areas[index]
                if area.key is not None:
                    self._select(area.key)
                emit_if_made(self, "area_clicked", area)
            return
        if isinstance(point, MapMarker) and point.key is not None:
            self._select(point.key)
        emit_if_made(self, "point_clicked", point)

    def _select(self, key: MapKey) -> None:
        """Select what has the `key` as a click does: with MULTIPLE, a second one deselects."""
        mode = self.selection_mode
        if mode is None:
            return
        keys = list(self.selected_keys)
        if mode is SelectionMode.SINGLE:
            selected = [key]
        elif mode is SelectionMode.MULTIPLE:
            selected = [kept for kept in keys if kept != key]
            if len(selected) == len(keys):
                selected.append(key)
        else:
            assert_never(mode)
        if selected != keys:
            self.selected_keys = selected
            emit_if_made(self, "selection_changed", self.selected_keys)

    title: str = attrs.field(default="", metadata={UI_TEXT: True})
    #: None fits the points and the areas; otherwise the center to keep
    center: Optional[MapPoint] = attrs.field(default=None)
    #: None fits the points and the areas; otherwise an OpenStreetMap zoom level from 0 to 19
    zoom: Optional[float] = attrs.field(
        default=None,
        converter=attrs.converters.optional(float),
        validator=attrs.validators.optional(
            attrs.validators.and_(attrs.validators.ge(0), attrs.validators.le(MAX_ZOOM))
        ),
    )
    #: the longitude at the middle of the map when its points and areas spread over more than half
    #: of the world, or when it has none, e.g. 160 for the Pacific; None: their middle
    world_longitude: Optional[float] = attrs.field(
        default=None,
        converter=attrs.converters.optional(float),
        validator=attrs.validators.optional(
            attrs.validators.and_(attrs.validators.ge(-180), attrs.validators.le(180))
        ),
        metadata={OMIT: True},
    )
    #: the points, of which each `MapMarker` carries data
    points: list[MapPoint] = attrs.field(factory=list[MapPoint], metadata={OMIT: True})
    #: the colors of the points' values; without its own range, from the lowest to the highest
    color_scale: ColorScale = attrs.field(factory=ColorScale.sequential, metadata={OMIT: True})
    #: what the values tell, e.g. "Depth (km)", over the legend
    legend_title: str = attrs.field(default="", metadata={UI_TEXT: True})
    #: how the legend writes the values, e.g. "{:.0f}"; "": the digits that tell them apart
    value_format: str = attrs.field(
        default="", validator=[_check_value_format], metadata={OMIT: True}
    )
    #: the areas, such as towns or plots of land, drawn under the points
    areas: list[MapArea] = attrs.field(factory=list[MapArea], metadata={OMIT: True})
    #: the colors of the areas' values; without its own range, from the lowest to the highest
    area_color_scale: ColorScale = attrs.field(factory=ColorScale.sequential, metadata={OMIT: True})
    #: what the areas' values tell, e.g. "Bikes", over their legend
    area_legend_title: str = attrs.field(default="", metadata={UI_TEXT: True})
    #: how the areas' legend writes the values, as `value_format`
    area_value_format: str = attrs.field(
        default="", validator=[_check_value_format], metadata={OMIT: True}
    )
    #: the opacity of every area: 0 is invisible, and 1 hides the streets
    area_opacity: float = attrs.field(
        default=0.55,
        converter=float,
        validator=attrs.validators.and_(attrs.validators.ge(0), attrs.validators.le(1)),
        metadata={OMIT: True},
    )
    #: how many points or areas a click selects; None: none, and the app alone sets `selected_keys`
    selection_mode: Optional[SelectionMode] = attrs.field(
        default=None, on_setattr=_reconcile_mode, metadata={OMIT: True}
    )
    #: the keys of the points and areas selected, in the order they were selected, also of those
    #: that the map doesn't hold
    selected_keys: Sequence[MapKey] = attrs.field(
        factory=list[MapKey],
        converter=_to_map_keys,
        validator=_check_selected_keys,
        on_setattr=[attrs.setters.convert, attrs.setters.validate, notify_renderer],
    )
    #: the opacity of every point: 0 is invisible, and 1 gives the colors of the legend
    point_opacity: float = attrs.field(
        default=0.55,
        converter=float,
        validator=attrs.validators.and_(attrs.validators.ge(0), attrs.validators.le(1)),
        metadata={OMIT: True},
    )
    height: int = attrs.field(default=400, validator=attrs.validators.ge(1), metadata={OMIT: True})
    #: what the map draws under its areas and points: the tiles of a server, or the countries,
    #: without any network request; None: nothing
    background: Optional[MapBackground] = attrs.field(
        default=OPEN_STREET_MAP, metadata={OMIT: True}
    )
    #: identifies the native app to the tile server; the web uses the browser's identity
    user_agent: str = attrs.field(
        default="ComposeUI (+https://github.com/ehmoussi/composeui)", metadata={OMIT: True}
    )
    #: the user clicked the map, on a point or not: the latitude, then the longitude
    clicked: Signal[float, float] = attrs.Factory(Signal[float, float])
    #: the user clicked a point, or within a few pixels of it: after `clicked`, and after
    #: `selection_changed` if the click selected it
    point_clicked: Signal[MapPoint] = attrs.Factory(Signal[MapPoint])
    #: the user clicked an area, where no point is: after `clicked`, and after
    #: `selection_changed` if the click selected it
    area_clicked: Signal[MapArea] = attrs.Factory(Signal[MapArea])
    #: the user changed `selected_keys`
    selection_changed: Signal[Sequence[MapKey]] = attrs.Factory(Signal[Sequence[MapKey]])
    #: the user panned or zoomed; center and zoom already hold the new viewport
    viewport_changed: SignalNoArgs = attrs.Factory(SignalNoArgs)

    @staticmethod
    def point_bounds(
        points: list[MapPoint],
        center: Optional[MapPoint],
        world_longitude: Optional[float] = None,
        areas: Sequence[MapArea] = (),
    ) -> tuple[MapPoint, float, float]:
        """Get the center and spans as fractions of the Web Mercator world.

        With no center override, use the shortest longitude arc across the date line. Without
        points and `areas`, or when this arc is more than half of the world, center on
        `world_longitude`. With an override, use spans symmetric around that center.
        """
        boxes = [box for area in areas for box in area.polygons.boxes]
        if not points and not boxes:
            return center or MapPoint(latitude=0, longitude=world_longitude or 0), 1.0, 1.0
        # the west and the east of each point and area
        ranges = [(x, x) for x in ((point.longitude + 180) / 360 % 1 for point in points)]
        ranges += [
            (left, left + (east - west) / 360)
            for west, _south, east, _north in boxes
            for left in ((west + 180) / 360 % 1,)
        ]
        ranges.sort()
        ys = [mercator_y(point.latitude) for point in points]
        ys += [mercator_y(y) for _west, south, _east, north in boxes for y in (south, north)]
        if center is None:
            # Remove the largest longitude gap so points across the date line stay together.
            rights = accumulate((right for _left, right in ranges), max)
            next_lefts = [*(left for left, _right in ranges[1:]), ranges[0][0] + 1]
            gaps = [left - right for right, left in zip(rights, next_lefts)]
            gap_index = max(range(len(gaps)), key=gaps.__getitem__)
            if gaps[gap_index] > 0:
                span_x = 1 - gaps[gap_index]
                middle_x = (ranges[(gap_index + 1) % len(ranges)][0] + span_x / 2) % 1
            else:  # areas all around the world
                span_x, middle_x = 1.0, 0.5
            if world_longitude is not None and span_x > 1 / 2:
                middle_x = (world_longitude + 180) / 360
                span_x = _span_around(ranges, middle_x)
            middle_y = (min(ys) + max(ys)) / 2
            center = (
                points[0]
                if points and span_x == 0 and min(ys) == max(ys)
                else MapPoint(
                    latitude=max(
                        -MAP_LATITUDE_LIMIT,
                        min(
                            MAP_LATITUDE_LIMIT,
                            mercator_latitude(middle_y),
                        ),
                    ),
                    longitude=middle_x * 360 - 180,
                )
            )
            return center, span_x, max(ys) - min(ys)
        center_x = (center.longitude + 180) / 360
        center_y = mercator_y(center.latitude)
        return (
            center,
            _span_around(ranges, center_x),
            2 * max(abs(y - center_y) for y in ys),
        )

    @staticmethod
    def fitted_zoom(span_x: float, span_y: float, width: int, height: int) -> float:
        """Fit Mercator spans in pixel dimensions with 32 pixels of padding on each side.

        Clamp the zoom to 0 through 19; use 12 for a single location.
        """
        if span_x == 0 and span_y == 0:
            return 12.0
        scales = [
            max(1, size - 64) / (256 * span)
            for span, size in ((span_x, width), (span_y, height))
            if span > 0
        ]
        return max(0.0, min(float(MapView.MAX_ZOOM), math.log2(min(scales))))


def _to_point(value: Iterable[float]) -> tuple[float, float]:
    x, y = value
    return float(x), float(y)


def _to_polyline_points(values: Iterable[Iterable[float]]) -> list[tuple[float, float]]:
    return ItemList((_to_point(value) for value in values), "PolylineShape.points")


def _to_polygon_points(values: Iterable[Iterable[float]]) -> list[tuple[float, float]]:
    return ItemList((_to_point(value) for value in values), "PolygonShape.points")


def _check_point(shape: Any, attribute: attrs.Attribute[Any], point: tuple[float, float]) -> None:
    if not all(math.isfinite(value) for value in point):
        msg = f"Cannot draw a {type(shape).__name__} with the {attribute.name} {point}."
        raise ValueError(msg)


def _check_points(
    shape: Any, attribute: attrs.Attribute[Any], points: list[tuple[float, float]]
) -> None:
    for point in points:
        _check_point(shape, attribute, point)


def _check_shape_color(shape: Any, _attribute: attrs.Attribute[Any], color: Optional[str]) -> None:
    if color is not None and _COLOR_PATTERN.fullmatch(color) is None:
        msg = f"Cannot color a {type(shape).__name__} {color!r}: give it as #rrggbb."
        raise ValueError(msg)


def _check_radius(shape: Any, _attribute: attrs.Attribute[Any], radius: float) -> None:
    if not (math.isfinite(radius) and radius > 0):
        msg = f"Cannot draw a {type(shape).__name__} of radius {radius}: it must be positive."
        raise ValueError(msg)


class TextAnchor(enum.Enum):
    """Which end of a `TextShape` stands at its position, across the text."""

    START = enum.auto()
    MIDDLE = enum.auto()
    END = enum.auto()


class LineWeight(enum.Enum):
    """How heavy a line of a `DrawingView` is, which each backend shows in its own way."""

    #: e.g. a dimension or a construction line
    LIGHT = enum.auto()
    NORMAL = enum.auto()
    #: e.g. what the diagram is about
    HEAVY = enum.auto()


class FillPattern(enum.Enum):
    """How a filled shape of a `DrawingView` is painted inside.

    A hatch's lines and their spacing keep their size on screen, as the shapes' lines do.
    """

    SOLID = enum.auto()
    #: lines rising to the right: /
    HATCHED = enum.auto()
    #: lines falling to the right: \
    BACK_HATCHED = enum.auto()
    #: both, crossing
    CROSS_HATCHED = enum.auto()


@attrs.frozen
class LineShape:
    """A straight line of a `DrawingView`, from `start` to `end`."""

    start: tuple[float, float] = attrs.field(converter=_to_point, validator=[_check_point])
    end: tuple[float, float] = attrs.field(converter=_to_point, validator=[_check_point])
    #: as #rrggbb, the same in every theme; None: the theme's text color
    color: Optional[str] = attrs.field(default=None, validator=[_check_shape_color])
    #: a terminal draws each solid
    style: LineStyle = LineStyle.SOLID
    #: how heavy its line is
    weight: LineWeight = LineWeight.NORMAL


@attrs.frozen
class PolylineShape:
    """Lines of a `DrawingView` joining its points in order, at least 2."""

    points: list[tuple[float, float]] = attrs.field(
        converter=_to_polyline_points, validator=[attrs.validators.min_len(2), _check_points]
    )
    #: as #rrggbb, the same in every theme; None: the theme's text color
    color: Optional[str] = attrs.field(default=None, validator=[_check_shape_color])
    #: a terminal draws each solid
    style: LineStyle = LineStyle.SOLID
    #: how heavy its line is
    weight: LineWeight = LineWeight.NORMAL


@attrs.frozen
class PolygonShape:
    """A closed shape of a `DrawingView` through its points, at least 3."""

    points: list[tuple[float, float]] = attrs.field(
        converter=_to_polygon_points, validator=[attrs.validators.min_len(3), _check_points]
    )
    #: as #rrggbb, the same in every theme; None: the theme's text color
    color: Optional[str] = attrs.field(default=None, validator=[_check_shape_color])
    #: a terminal draws each solid
    style: LineStyle = LineStyle.SOLID
    #: whether its inside is filled
    fill: bool = False
    #: how heavy its line is
    weight: LineWeight = LineWeight.NORMAL
    #: with `fill`, its inside's color, as #rrggbb, e.g. a pale area in a dark outline; None:
    #: its `color`
    fill_color: Optional[str] = attrs.field(default=None, validator=[_check_shape_color])
    #: with `fill`, how its inside is painted: solid, or hatched in its fill's color on what
    #: is behind it
    fill_pattern: FillPattern = FillPattern.SOLID


@attrs.frozen
class CircleShape:
    """A circle of a `DrawingView`, its radius in the drawing's coordinates."""

    center: tuple[float, float] = attrs.field(converter=_to_point, validator=[_check_point])
    radius: float = attrs.field(converter=float, validator=[_check_radius])
    #: as #rrggbb, the same in every theme; None: the theme's text color
    color: Optional[str] = attrs.field(default=None, validator=[_check_shape_color])
    #: a terminal draws each solid
    style: LineStyle = LineStyle.SOLID
    #: whether its inside is filled
    fill: bool = False
    #: how heavy its line is
    weight: LineWeight = LineWeight.NORMAL
    #: with `fill`, its inside's color, as #rrggbb, e.g. a pale area in a dark outline; None:
    #: its `color`
    fill_color: Optional[str] = attrs.field(default=None, validator=[_check_shape_color])
    #: with `fill`, how its inside is painted: solid, or hatched in its fill's color on what
    #: is behind it
    fill_pattern: FillPattern = FillPattern.SOLID


@attrs.frozen
class ArrowShape:
    """A line of a `DrawingView` with a head at `end`, the same size at any scale."""

    start: tuple[float, float] = attrs.field(converter=_to_point, validator=[_check_point])
    end: tuple[float, float] = attrs.field(converter=_to_point, validator=[_check_point])
    #: as #rrggbb, the same in every theme; None: the theme's text color
    color: Optional[str] = attrs.field(default=None, validator=[_check_shape_color])
    #: a terminal draws each solid
    style: LineStyle = LineStyle.SOLID
    #: how heavy its line is
    weight: LineWeight = LineWeight.NORMAL


@attrs.frozen
class TextShape:
    """A text of a `DrawingView` at a position, the same size at any scale.

    It is the app's data, as a series' name: the app translates it before making the shape.
    """

    position: tuple[float, float] = attrs.field(converter=_to_point, validator=[_check_point])
    text: str
    #: as #rrggbb, the same in every theme; None: the theme's text color
    color: Optional[str] = attrs.field(default=None, validator=[_check_shape_color])
    #: which part of the text stands at `position`
    anchor: TextAnchor = TextAnchor.START
    #: what it is: each backend shows a title or a caption in its own way. `color` goes first
    role: TextRole = TextRole.BODY


#: past about 10 degrees from level (the sine of it), a centered label would cross its line
_DIMENSION_CENTERED_LEAN = 0.17


@attrs.frozen
class DimensionShape:
    """A measurement of a `DrawingView`: a line with a tick at each end and a label.

    The ticks and the label's distance from the line stay the same size at any scale. The
    label stands on the right of the line going from `start` to `end`: below it when `start`
    is on the left.
    """

    start: tuple[float, float] = attrs.field(converter=_to_point, validator=[_check_point])
    end: tuple[float, float] = attrs.field(converter=_to_point, validator=[_check_point])
    #: the measure shown, e.g. "6 m"
    text: str
    #: of its line, its ticks and its text, as #rrggbb, the same in every theme; None: the
    #: theme's text color
    color: Optional[str] = attrs.field(default=None, validator=[_check_shape_color])
    #: a terminal draws each solid
    style: LineStyle = LineStyle.SOLID
    #: how heavy its lines are
    weight: LineWeight = LineWeight.LIGHT
    #: what its text is: each backend shows a title or a caption in its own way
    role: TextRole = TextRole.BODY

    def across(self) -> tuple[float, float]:
        """Get the unit vector from the line toward its label, on a surface, y going down.

        A line without a direction has its label below.
        """
        # halved: between -1e308 and 1e308, the side overflows
        dx, dy = self.end[0] / 2 - self.start[0] / 2, self.end[1] / 2 - self.start[1] / 2
        distance = math.hypot(dx, dy)
        return (dy / distance, dx / distance) if distance > 0 else (0.0, 1.0)

    def label(self) -> TextShape:
        """Get its text at the line's middle, anchored so that it clears the line."""
        across_x, _across_y = self.across()
        anchor = TextAnchor.MIDDLE
        if abs(across_x) > _DIMENSION_CENTERED_LEAN:
            anchor = TextAnchor.START if across_x > 0 else TextAnchor.END
        return TextShape(
            (self.start[0] / 2 + self.end[0] / 2, self.start[1] / 2 + self.end[1] / 2),
            self.text,
            self.color,
            anchor,
            self.role,
        )


#: a shape of a `DrawingView`
Shape = Union[
    LineShape, PolylineShape, PolygonShape, CircleShape, ArrowShape, TextShape, DimensionShape
]

#: a drawing's area without shapes
_EMPTY_BOUNDS = (0.0, 0.0, 1.0, 1.0)
#: the room around shapes fitted to the view, as a share of their longer side
_FIT_MARGIN = 0.08
#: an arrow head's width on each side of its line, as a share of its length
_ARROW_HEAD_SIDE = 0.4


def _is_drawable(bounds: tuple[float, float, float, float]) -> bool:
    """Check that an area has a size a float holds: the renderers divide by its sides."""
    x_min, y_min, x_max, y_max = bounds
    return (
        x_min < x_max
        and y_min < y_max
        and math.isfinite(x_max - x_min)
        and math.isfinite(y_max - y_min)
    )


def _check_bounds(
    view: View,
    _attribute: attrs.Attribute[Any],
    bounds: Optional[tuple[float, float, float, float]],
) -> None:
    if bounds is None:
        return
    if not _is_drawable(bounds):
        msg = (
            f"Cannot set {type(view).__name__}.bounds to {bounds}:"
            " give finite x_min, y_min, x_max, y_max, each minimum below its maximum."
        )
        raise ValueError(msg)


def _extent_points(shape: Shape) -> list[tuple[float, float]]:
    """Get the points that a shape's extent reaches."""
    if isinstance(shape, (LineShape, ArrowShape, DimensionShape)):
        return [shape.start, shape.end]
    if isinstance(shape, (PolylineShape, PolygonShape)):
        return shape.points
    if isinstance(shape, CircleShape):
        (x, y), radius = shape.center, shape.radius
        return [(x - radius, y - radius), (x + radius, y + radius)]
    return [shape.position]


@attrs.frozen
class DrawingPlacement:
    """Where a drawing's area stands on a surface: one scale, centered, y flipped."""

    scale: float
    left: float
    top: float
    x_min: float
    y_max: float

    def point(self, point: tuple[float, float]) -> tuple[float, float]:
        """Get the surface's position of a point of the drawing, y going down."""
        return (
            self.left + (point[0] - self.x_min) * self.scale,
            self.top + (self.y_max - point[1]) * self.scale,
        )


@define_view
class DrawingView(View):
    """A diagram of lines, shapes and text that scales with the view.

    Assign a new `shapes` list to redraw it, e.g. when a slider moves. The shapes are in the
    drawing's own coordinates, y going up, with one scale for both axes: a circle stays
    round. A text, the lines' width, an arrow's head and a dimension's ticks keep their size
    on screen.

    Qt and the web draw it exactly. A terminal draws it with braille characters, the text
    readable over them, and its description below.
    """

    _renderer_key = "drawing"

    shapes: list[Shape] = attrs.field(factory=list[Shape])
    #: the only area shown: x_min, y_min, x_max, y_max, e.g. fixed so that a moving shape doesn't
    #: rescale the rest; None: fitted to the shapes
    bounds: Optional[tuple[float, float, float, float]] = attrs.field(
        default=None, validator=[_check_bounds]
    )
    #: what it shows, for a screen reader and a terminal; empty: the shapes' text
    description: str = attrs.field(default="", metadata={UI_TEXT: True})
    #: its height on screen, in pixels (a terminal's rows of about 16); None: the backend's
    #: own. The app's layout, not a study's
    height: Optional[int] = attrs.field(
        default=None, validator=[_check_height], metadata={OMIT: True}
    )

    @staticmethod
    def shown_bounds(
        shapes: list[Shape], bounds: Optional[tuple[float, float, float, float]]
    ) -> tuple[float, float, float, float]:
        """Get the area drawn: `bounds`, or the shapes' extent and a margin."""
        if bounds is not None:
            return bounds
        points = [point for shape in shapes for point in _extent_points(shape)]
        if len(points) == 0:
            return _EMPTY_BOUNDS
        xs, ys = [x for x, _y in points], [y for _x, y in points]
        # one lone point, or a single text, still gets an area
        margin = max(max(xs) - min(xs), max(ys) - min(ys)) * _FIT_MARGIN or 1.0
        fitted = (min(xs) - margin, min(ys) - margin, max(xs) + margin, max(ys) + margin)
        # at 1e20, a margin is lost to rounding; between -1e308 and 1e308, the side overflows
        return fitted if _is_drawable(fitted) else _EMPTY_BOUNDS

    @staticmethod
    def in_bounds(point: tuple[float, float], bounds: tuple[float, float, float, float]) -> bool:
        """Check that a point stands in the area: a text or an arrow's head is drawn only so."""
        return bounds[0] <= point[0] <= bounds[2] and bounds[1] <= point[1] <= bounds[3]

    @staticmethod
    def placement(
        bounds: tuple[float, float, float, float], width: float, height: float
    ) -> DrawingPlacement:
        """Fit an area in a surface of `width` by `height`, keeping its proportions."""
        x_min, y_min, x_max, y_max = bounds
        scale = min(width / (x_max - x_min), height / (y_max - y_min))
        return DrawingPlacement(
            scale=scale,
            left=(width - (x_max - x_min) * scale) / 2,
            top=(height - (y_max - y_min) * scale) / 2,
            x_min=x_min,
            y_max=y_max,
        )

    @staticmethod
    def arrow_head(
        tail: tuple[float, float], tip: tuple[float, float], length: float
    ) -> tuple[tuple[float, float], tuple[float, float]]:
        """Get the back corners of a head of `length` at `tip`, on a surface's coordinates.

        A line without a direction has its head pointing right.
        """
        dx, dy = tip[0] - tail[0], tip[1] - tail[1]
        distance = math.hypot(dx, dy)
        ux, uy = (dx / distance, dy / distance) if distance > 0 else (1.0, 0.0)
        back_x, back_y = tip[0] - ux * length, tip[1] - uy * length
        side = length * _ARROW_HEAD_SIDE
        return (back_x - uy * side, back_y + ux * side), (back_x + uy * side, back_y - ux * side)

    @staticmethod
    def shown_description(description: str, shapes: list[Shape]) -> str:
        """Get what describes the drawing: `description`, or the text of its shapes."""
        return description or ", ".join(
            shape.text
            for shape in shapes
            if isinstance(shape, (TextShape, DimensionShape)) and shape.text
        )
