"""The chart and heatmap views and their values; a color scale's legend."""

from __future__ import annotations

import abc
import bisect
import datetime
import enum
import math
import types
from typing import (
    TYPE_CHECKING,
    Any,
    Optional,
    Union,
    cast,
    get_args,
    get_origin,
)

import attrs
from cattrs.gen import make_dict_unstructure_fn
from typing_extensions import assert_never, override

from composeui.core._views.base import (
    _COLOR_PATTERN,
    CONVERTER,
    OMIT,
    SESSION,
    UI_TEXT,
    EnlargeMixin,
    ItemList,
    View,
    _check_height,
    _check_value_format,
    define_view,
    notify_renderer,
)
from composeui.core.colorscale import ColorScale, text_color
from composeui.core.renderer import Renderer, RendererContainer
from composeui.core.signal import Signal, SignalNoArgs
from composeui.core.translation import (
    T,
    Translate,
    translate_again,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence


def _to_floats(values: Iterable[float]) -> list[float]:
    """Get `values` as a new list of floats, e.g. from a tuple or a numpy array."""
    return ItemList(map(float, values), "Series.y")


#: a value of a chart's axis: a number, or on a time axis (`Scale.TIME`) a date or a time too
ChartValue = Union[float, datetime.date]

_EPOCH = datetime.datetime(1970, 1, 1, tzinfo=datetime.timezone.utc)
#: a day of a time axis (`Scale.TIME`), whose values are seconds
SECONDS_PER_DAY = 86400


def _chart_value(value: ChartValue) -> float:
    """Get a value as a chart holds it: a date or a time as its seconds since 1970, in UTC.

    A naive time is taken as UTC, so the chart shows it as written; an aware one is shown
    at its instant, in UTC. A date is its midnight.
    """
    if isinstance(value, datetime.datetime):
        aware = value if value.tzinfo is not None else value.replace(tzinfo=datetime.timezone.utc)
        return (aware - _EPOCH).total_seconds()
    if isinstance(value, datetime.date):
        return float((value - _EPOCH.date()).days * SECONDS_PER_DAY)
    return float(value)


def _to_chart_values(values: Iterable[ChartValue]) -> list[float]:
    items = list(values)
    if any(issubclass(kind, datetime.date) for kind in set(map(type, items))):
        return ItemList(map(_chart_value, items), "Series.x")
    # many numbers at once, without a call of ours for each: a live chart gets them all again
    return ItemList(map(float, cast("list[float]", items)), "Series.x")


def _is_positive(values: list[float]) -> bool:
    """Tell whether a log axis can show all the `values`: none is 0 or less, nor a gap."""
    return all(map((0.0).__lt__, values))


class ChartKind(enum.Enum):
    """How a `Series` draws its points: its class's, which a study saves with it."""

    #: joined by a line, e.g. a result against time
    LINE = enum.auto()
    #: as dots, e.g. measurements over a model's curve
    SCATTER = enum.auto()
    #: as bars, one at each x: beside the other series' bars there, in a group
    BAR = enum.auto()
    #: as bins, e.g. a distribution: each a bar across its interval of the x axis, from
    #: its x to its end (`HistogramSeries.ends`)
    HISTOGRAM = enum.auto()


class BarMode(enum.Enum):
    """How a `ChartView` places the bars of its series at an x."""

    #: beside each other, in a group
    GROUPED = enum.auto()
    #: on top of each other, e.g. the parts of a total: the values over 0 up from it, those
    #: under 0 down. Each y axis has its own stack
    STACKED = enum.auto()


class DragMode(enum.Enum):
    """What a drag of the mouse across a chart or a heatmap does."""

    #: zoom into what the mouse crosses: along one axis when the drag is flat, else a rectangle
    ZOOM = enum.auto()
    #: move what the chart shows with the mouse
    PAN = enum.auto()


class LineStyle(enum.Enum):
    """How a line is drawn: a series', a reference line's or a shape's.

    A terminal has no dashes: it draws each without gaps.
    """

    SOLID = enum.auto()
    DASHED = enum.auto()
    DOTTED = enum.auto()
    #: dashes and dots in turn
    DASH_DOT = enum.auto()


#: the share of the room between two x that a group of bars takes
BAR_GROUP_WIDTH = 0.8


def _check_series_color(
    series: Series, _attribute: attrs.Attribute[Any], color: Optional[str]
) -> None:
    if color is not None and _COLOR_PATTERN.fullmatch(color) is None:
        msg = f"Cannot color the series {series.name!r} {color!r}: give it as #rrggbb."
        raise ValueError(msg)


@attrs.frozen
class Series(abc.ABC):
    """A layer of a `ChartView`: its points, x against y, under `name` in the legend.

    Make one with `line`, `scatter`, `bars` or `histogram`, each of its own class:
    `LineSeries`, `ScatterSeries`, `BarSeries` or `HistogramSeries`, with its kind's options
    alone. A chart draws its series over the same axes, e.g. a line over bars. A point whose
    x or y is NaN is not drawn: a line has a gap there, and shows a point without a point next
    to it as a dot.

    Its `key`, its name unless given, says which series it is from one list of series to the
    next (see `ChartView.hidden_series`). Give one to a series whose name changes, e.g. with
    a value or the language.
    """

    def _check_y(self, _attribute: attrs.Attribute[Any], y: list[float]) -> None:
        if len(y) != len(self.x):
            msg = f"Cannot make the series {self.name!r}: {len(self.x)} x for {len(y)} y."
            raise ValueError(msg)

    #: the legend's entry
    name: str
    #: on a time axis (`Scale.TIME`), seconds since 1970 in UTC; given as dates or times too
    x: list[float] = attrs.field(converter=_to_chart_values)
    y: list[float] = attrs.field(converter=_to_floats, validator=[_check_y])
    #: its color, as #rrggbb, the same in every theme, e.g. a logo's or a code's; None:
    #: the backend's theme picks it
    color: Optional[str] = attrs.field(default=None, kw_only=True, validator=[_check_series_color])
    #: whether its y are on the chart's second y axis, `ChartView.y2`, at the right
    on_y2: bool = attrs.field(default=False, kw_only=True)
    #: what `ChartView.hidden_series` names it by: its name unless given. Series of the same
    #: key are hidden together
    key: str = attrs.field(
        default=attrs.Factory(lambda series: series.name, takes_self=True), kw_only=True
    )

    @property
    @abc.abstractmethod
    def kind(self) -> ChartKind:
        """Get how it is drawn, its class's: as a line, dots, bars or bins."""

    @property
    def is_bars(self) -> bool:
        """Tell whether it is drawn as bars, standing on 0: a bar series' or a histogram's."""
        return False

    @staticmethod
    def line(  # noqa: PLR0913 (a line's options, each by its name)
        name: str,
        x: Iterable[ChartValue],
        y: Iterable[float],
        *,
        color: Optional[str] = None,
        fill: bool = False,
        step: bool = False,
        fill_color: Optional[str] = None,
        on_y2: bool = False,
        style: Optional[LineStyle] = None,
        key: Optional[str] = None,
    ) -> LineSeries:
        """Make a series drawn as a line through its points, e.g. a result against time.

        It joins the points in their order: the x can decrease, as on a closed curve.
        """
        return LineSeries(
            name,
            x,
            y,
            color=color,
            fill=fill,
            step=step,
            fill_color=fill_color,
            on_y2=on_y2,
            style=style,
            key=name if key is None else key,
        )

    @staticmethod
    def scatter(  # noqa: PLR0913 (a scatter series' options, each by its name)
        name: str,
        x: Iterable[ChartValue],
        y: Iterable[float],
        *,
        color: Optional[str] = None,
        on_y2: bool = False,
        key: Optional[str] = None,
    ) -> ScatterSeries:
        """Make a series drawn as dots, e.g. measurements over a model's curve."""
        return ScatterSeries(name, x, y, color=color, on_y2=on_y2, key=name if key is None else key)

    @staticmethod
    def bars(  # noqa: PLR0913 (a bar series' options, each by its name)
        name: str,
        values: Iterable[float],
        *,
        x: Optional[Iterable[ChartValue]] = None,
        color: Optional[str] = None,
        on_y2: bool = False,
        key: Optional[str] = None,
    ) -> BarSeries:
        """Make a series drawn as bars: a bar per value, in its chart's `categories` in order.

        With `x`, a bar at each of them instead: a category's index, or a value of the x
        axis of a chart without categories.
        """
        heights = list(values)
        return BarSeries(
            name,
            range(len(heights)) if x is None else x,
            heights,
            color=color,
            on_y2=on_y2,
            key=name if key is None else key,
        )

    @staticmethod
    def histogram(  # noqa: PLR0913 (a histogram's options, each by its name)
        name: str,
        edges: Iterable[ChartValue],
        heights: Iterable[float],
        *,
        color: Optional[str] = None,
        on_y2: bool = False,
        key: Optional[str] = None,
    ) -> HistogramSeries:
        """Make a series drawn as bins: a bar across each interval between two `edges`.

        Give at least two finite, increasing edges, and a height per bin, one fewer than
        the edges, e.g. those that `composeui.core.histogram.histogram` computes. On a time
        axis (`Scale.TIME`), the edges can be dates or times.
        """
        bounds = _to_chart_values(edges)
        values = list(heights)
        if len(values) != len(bounds) - 1:
            msg = (
                f"Cannot make the histogram {name!r}: {len(bounds)} edges for {len(values)}"
                " heights, one fewer than the edges."
            )
            raise ValueError(msg)
        return HistogramSeries(
            name,
            bounds[:-1],
            values,
            ends=bounds[1:],
            color=color,
            on_y2=on_y2,
            key=name if key is None else key,
        )


@attrs.frozen
class LineSeries(Series):
    """A `Series` drawn as a line through its points in their order, e.g. a result over time."""

    #: whether the area between its line and 0 is filled, e.g. a shape; down to the bottom of the
    #: plot on a log y axis, which has no 0
    fill: bool = attrs.field(default=False, kw_only=True)
    #: whether its line holds each value until the next point, in steps, e.g. the jobs
    #: running over time; with `fill`, a step area
    step: bool = attrs.field(default=False, kw_only=True)
    #: with `fill`, the area's color, as #rrggbb, e.g. a pale area under a strong line;
    #: None: the color of its line
    fill_color: Optional[str] = attrs.field(
        default=None, kw_only=True, validator=[_check_series_color]
    )
    #: how its line is drawn, e.g. dashed for a forecast; None: the backend's way, solid on
    #: screen until the series' colors come around again, then dashed, or in larger dots in a
    #: terminal
    style: Optional[LineStyle] = attrs.field(default=None, kw_only=True)

    @property
    @override
    def kind(self) -> ChartKind:
        return ChartKind.LINE


@attrs.frozen
class ScatterSeries(Series):
    """A `Series` drawn as dots, e.g. measurements over a model's curve."""

    @property
    @override
    def kind(self) -> ChartKind:
        return ChartKind.SCATTER


@attrs.frozen
class BarSeries(Series):
    """A `Series` drawn as bars, one at each x: beside the other series' bars there."""

    @property
    @override
    def kind(self) -> ChartKind:
        return ChartKind.BAR

    @property
    @override
    def is_bars(self) -> bool:
        return True


@attrs.frozen
class HistogramSeries(Series):
    """A `Series` drawn as bins, e.g. a distribution: a bar across each interval of x."""

    def _check_ends(self, _attribute: attrs.Attribute[Any], ends: list[float]) -> None:
        edges = [*self.x, *ends[-1:]]
        if (
            len(ends) != len(self.x)
            or len(ends) == 0
            # each bin ends where the next one starts
            or ends[:-1] != self.x[1:]
            or not all(math.isfinite(edge) for edge in edges)
            or any(not low < high for low, high in zip(edges, edges[1:]))
        ):
            msg = (
                f"Cannot make the histogram {self.name!r}: give at least two finite, increasing"
                " edges."
            )
            raise ValueError(msg)

    #: where each bin ends, the next one's x: each bin runs from its x to its end
    ends: list[float] = attrs.field(
        kw_only=True, converter=_to_chart_values, validator=[_check_ends]
    )

    @property
    @override
    def kind(self) -> ChartKind:
        return ChartKind.HISTOGRAM

    @property
    @override
    def is_bars(self) -> bool:
        return True


#: the origins of a union's type: `Union[...]`, and `X | Y` from Python 3.10
_UNIONS = (Union, getattr(types, "UnionType", Union))

#: a series of a `ChartView`, of one of the kinds: a decision on its kind names each class
AnySeries = Union[LineSeries, ScatterSeries, BarSeries, HistogramSeries]


#: the function that saves the fields of each class of `Series`, made at its first save
_SERIES_FIELDS: dict[type[Series], Callable[[Series], dict[str, Any]]] = {}


def _unstructure_series(series: Series) -> dict[str, Any]:
    """Get a series as a study saves it: its fields, and its kind, which names its class.

    The fields by their types, as cattrs does: a list of floats as it is, not point by point.
    """
    cls = type(series)
    fields = _SERIES_FIELDS.get(cls)
    if fields is None:  # two threads at once make the same function
        attrs.resolve_types(cls)
        fields = _SERIES_FIELDS[cls] = make_dict_unstructure_fn(cls, CONVERTER)
    return {**fields(series), "kind": series.kind.value}


def _is_series_type(cls: object) -> bool:
    """Tell whether a saved value of type `cls` is a series: `Series`, or a union of its classes.

    A union may hold None too, e.g. `Optional[AnySeries]`. A class of `Series` alone loads
    as cattrs loads any class.
    """
    if cls is Series:
        return True
    if get_origin(cls) not in _UNIONS:
        return False
    return all(
        isinstance(member, type) and issubclass(member, Series)
        for member in get_args(cls)
        if member is not type(None)
    )


def _structure_series(data: Optional[Mapping[str, Any]], _type: object) -> Optional[AnySeries]:
    """Get a saved series as the class its kind names; the fields of another kind are left."""
    if data is None:  # a series' optional field
        return None
    kind = ChartKind(data["kind"])
    if kind is ChartKind.LINE:
        return CONVERTER.structure(data, LineSeries)
    if kind is ChartKind.SCATTER:
        return CONVERTER.structure(data, ScatterSeries)
    if kind is ChartKind.BAR:
        return CONVERTER.structure(data, BarSeries)
    if kind is ChartKind.HISTOGRAM:
        return CONVERTER.structure(data, HistogramSeries)
    assert_never(kind)


# each class of `Series` by its base: cattrs looks a class up by its bases, before the
# factories of `main.py`
CONVERTER.register_unstructure_hook(Series, _unstructure_series)
# `Series` is abstract, and a union of its classes with the same fields cattrs doesn't tell
# apart on its own: by the kind saved, whatever the type of the field
CONVERTER.register_structure_hook_func(_is_series_type, _structure_series)


@attrs.frozen
class ReferenceLine:
    """A line across a `ChartView` at a value, e.g. a capacity ("Max: 40") or now.

    It is no series: not in the legend, but labeled beside itself. The chart's range
    takes it in, so it shows even away from the data.
    """

    def _check_color(self, _attribute: attrs.Attribute[Any], color: Optional[str]) -> None:
        if color is not None and _COLOR_PATTERN.fullmatch(color) is None:
            msg = f"Cannot color the reference line {self.label!r} {color!r}: give it as #rrggbb."
            raise ValueError(msg)

    #: where it crosses its axis: a y, or an x if `vertical` (with categories, an index;
    #: on a time axis, a date or a time too)
    value: float = attrs.field(converter=_chart_value)
    #: shown beside it, e.g. "Max: 40"; empty: none
    label: str = ""
    #: whether it stands at an x, across the y axis, rather than lying at a y
    vertical: bool = False
    #: its color, as #rrggbb, the same in every theme; None: the theme's text color
    color: Optional[str] = attrs.field(default=None, validator=[_check_color])
    #: dashed by default: told apart from the series, which are solid
    style: LineStyle = LineStyle.DASHED
    #: whether its y is on the chart's second y axis, `ChartView.y2`; not a vertical line's
    on_y2: bool = attrs.field(default=False, kw_only=True)

    @property
    def is_on_y2(self) -> bool:
        """Tell whether it lies at a y of the second y axis: a vertical one stands at an x."""
        return self.on_y2 and not self.vertical


class Scale(enum.Enum):
    """How an `Axis` places its values."""

    #: evenly, a value's distance from another by their difference
    LINEAR = enum.auto()
    #: by their logarithm, e.g. a decay over decades; it shows only values over 0
    LOG = enum.auto()
    #: as dates and times, e.g. measurements over a week: an x axis' only. Its values are
    #: seconds since 1970 in UTC, given as `datetime.date` or `datetime.datetime` too
    TIME = enum.auto()


def _to_bound(value: Optional[ChartValue]) -> Optional[float]:
    return None if value is None else _chart_value(value)


@attrs.frozen
class Axis:
    """An axis of a `ChartView`: its title, its unit and how it places its values.

    E.g. ``Axis("Time", unit="s")``, labeled "Time (s)". The chart shows the unit with
    the values the user hovers too. Assign a new one to change it:
    ``chart.y = attrs.evolve(chart.y, scale=Scale.LOG)``.

    Its range fits the chart's data, unless the app gives a bound: ``minimum=0`` starts
    it at 0, its top still fitting the data. A bound wins over what else widens the
    range, e.g. a reference line or bars standing on 0. The user's zoom still moves past
    it, and back out to it. An x axis of categories has no bounds.
    """

    title: str = ""
    #: shown after the title, as "Time (s)", and with the values the user hovers
    unit: str = attrs.field(default="", kw_only=True)
    scale: Scale = attrs.field(default=Scale.LINEAR, kw_only=True)
    #: where it starts, e.g. 0 for a load that is never negative; None: it fits the data
    minimum: Optional[float] = attrs.field(default=None, kw_only=True, converter=_to_bound)
    #: where it ends, e.g. 100 for a percentage; None: it fits the data
    maximum: Optional[float] = attrs.field(default=None, kw_only=True, converter=_to_bound)

    def __attrs_post_init__(self) -> None:
        bounds = [bound for bound in (self.minimum, self.maximum) if bound is not None]
        if not all(math.isfinite(bound) for bound in bounds):
            msg = f"Cannot bound the axis {self.title!r} at {bounds}: give finite numbers."
            raise ValueError(msg)
        if self.is_log and not all(bound > 0 for bound in bounds):
            msg = f"Cannot bound the log axis {self.title!r} at {bounds}: it shows only > 0."
            raise ValueError(msg)
        if (
            self.minimum is not None
            and self.maximum is not None
            and not self.minimum < self.maximum
        ):
            msg = f"Cannot bound the axis {self.title!r} from {self.minimum} to {self.maximum}."
            raise ValueError(msg)

    @property
    def is_time(self) -> bool:
        """Tell whether it shows dates and times (`Scale.TIME`)."""
        return self.scale is Scale.TIME

    @property
    def has_bounds(self) -> bool:
        """Tell whether the app bounds it, at one end or both."""
        return self.minimum is not None or self.maximum is not None

    def bounded(self, low: float, high: float) -> tuple[float, float]:
        """Get the range from `low` to `high`, which fit the data, at the axis' bounds.

        A bound past the data's other end leaves the axis a unit (a power of 10 on a log
        axis) on its side, rather than no range.
        """
        if self.minimum is not None:
            low = self.minimum
        if self.maximum is not None:
            high = self.maximum
        if low < high:
            return low, high
        if self.maximum is None:
            return low, low * 10 if self.is_log else low + 1
        return (high / 10 if self.is_log else high - 1), high

    @property
    def is_log(self) -> bool:
        """Tell whether it is a log axis, which shows only values over 0."""
        return self.scale is Scale.LOG

    @property
    def label(self) -> str:
        """Get its label: its title with its unit, as "Time (s)"."""
        if self.unit == "":
            return self.title
        return f"({self.unit})" if self.title == "" else f"{self.title} ({self.unit})"

    def translated(self, translate: Translate) -> Axis:
        """Get it with its title translated again; itself if `tr` didn't translate it."""
        title = translate_again(self.title, translate)
        return self if title is self.title else attrs.evolve(self, title=title)


def _to_range(
    bounds: Optional[tuple[ChartValue, ChartValue]],
) -> Optional[tuple[float, float]]:
    if bounds is None:
        return None
    low, high = bounds
    return _chart_value(low), _chart_value(high)


@attrs.frozen
class ChartRegion:
    """The part of a chart that it shows, e.g. where the user zoomed: a range of each axis.

    E.g. ``ChartRegion(x=(10, 20))``. A range left None fits the data. The ranges are the
    axes' values, not their logs: dates or times too on a time axis, and on an axis of names
    the positions, 0 the first. A second y axis follows `y` in proportion.
    """

    #: from its lower value to its higher one; None: the x axis fits the data
    x: Optional[tuple[float, float]] = attrs.field(default=None, converter=_to_range)
    #: from its lower value to its higher one; None: the y axis fits the data
    y: Optional[tuple[float, float]] = attrs.field(default=None, converter=_to_range)

    def __attrs_post_init__(self) -> None:
        for name, bounds in (("x", self.x), ("y", self.y)):
            if bounds is None:
                continue
            low, high = bounds
            if not (math.isfinite(low) and math.isfinite(high) and low < high):
                msg = f"Cannot show the {name} axis from {low} to {high}: give the lower first."
                raise ValueError(msg)

    def drawn(self, *, x_log: bool, y_log: bool) -> ChartRegion:
        """Get it without the range that a log axis can't show, one that starts at 0 or less."""
        x = None if x_log and self.x is not None and self.x[0] <= 0 else self.x
        y = None if y_log and self.y is not None and self.y[0] <= 0 else self.y
        return ChartRegion(x, y)


def _to_region(region: Optional[ChartRegion]) -> Optional[ChartRegion]:
    """Get a view's `region`: None, rather than one without a range, shows all the data."""
    return None if region == ChartRegion() else region


def _show_region(
    view: View, attribute: attrs.Attribute[Any], region: Optional[ChartRegion]
) -> Optional[ChartRegion]:
    """Push `region` to the view's renderer, the region that the view already has too.

    The user may have zoomed since, and the view not know yet: what the app sets wins.
    """
    renderer = view.renderer
    if isinstance(renderer, (Renderer, RendererContainer)) and not renderer.is_updating_state():
        renderer.refresh_attribute(attribute.name, region)
    return region


def _fit_new_bounds(view: Any, attribute: attrs.Attribute[Any], axis: Axis) -> Axis:
    """Show an axis' new bounds, or its new scale, over the user's zoom of that axis."""
    old = getattr(view, attribute.name)
    if (old.minimum, old.maximum, old.scale) != (axis.minimum, axis.maximum, axis.scale):
        region = view.region
        view.region = None if region is None else attrs.evolve(region, **{attribute.name: None})
    return axis


def _fit_turned(view: Any, _attribute: attrs.Attribute[Any], horizontal: bool) -> bool:
    """Show all the data as the chart turns: each side then shows the other axis."""
    if horizontal != view.horizontal:
        view.region = None
    return horizontal


def _check_value_axis(view: View, attribute: attrs.Attribute[Any], axis: Axis) -> None:
    if axis.is_time:
        msg = f"Cannot show {type(view).__name__}.{attribute.name} as times: only x can."
        raise ValueError(msg)
    if axis.is_log and getattr(view, "bar_mode", BarMode.GROUPED) is BarMode.STACKED:
        msg = f"Cannot make {type(view).__name__}.{attribute.name} a log axis: bars stack on 0."
        raise ValueError(msg)


def _check_bar_mode(view: View, _attribute: attrs.Attribute[Any], mode: BarMode) -> None:
    axes = [getattr(view, name) for name in ("y", "y2")]
    if mode is BarMode.STACKED and any(axis.is_log for axis in axes):
        msg = f"Cannot stack the bars of {type(view).__name__} on a log axis: they stack on 0."
        raise ValueError(msg)


def _check_horizontal(view: View, attribute: attrs.Attribute[Any], value: object) -> None:
    """Check that a horizontal chart holds what it draws: bars alone, on `y`, at numbers."""
    chart = {name: getattr(view, name) for name in ("horizontal", "x", "series", "reference_lines")}
    chart[attribute.name] = value
    if not chart["horizontal"]:
        return
    name = type(view).__name__
    for curve in chart["series"]:
        if not curve.is_bars:
            msg = f"Cannot show the series {curve.name!r} in a horizontal {name}: only bars."
            raise ValueError(msg)
        if curve.on_y2:
            msg = f"Cannot show the series {curve.name!r} on y2 in a horizontal {name}: only y."
            raise ValueError(msg)
    for line in chart["reference_lines"]:
        if line.is_on_y2:
            msg = f"Cannot show the line {line.label!r} on y2 in a horizontal {name}: only y."
            raise ValueError(msg)
    if chart["x"].is_time:
        msg = f"Cannot show {name}.x as times in a horizontal chart: only numbers."
        raise ValueError(msg)


def _check_histograms(view: View, attribute: attrs.Attribute[Any], value: object) -> None:
    """Check that a chart's histograms stand on numbers, and stacked, share their bins."""
    chart = {name: getattr(view, name) for name in ("series", "categories", "bar_mode")}
    chart[attribute.name] = value
    name = type(view).__name__
    histograms = [curve for curve in chart["series"] if isinstance(curve, HistogramSeries)]
    if len(histograms) > 0 and len(chart["categories"]) > 0:
        msg = (
            f"Cannot show the histogram {histograms[0].name!r} in a {name} of categories: its"
            " bins stand on numbers."
        )
        raise ValueError(msg)
    if chart["bar_mode"] is not BarMode.STACKED:
        return
    # a stack by y axis, on the bins of its first histogram
    firsts: dict[bool, HistogramSeries] = {}
    for curve in histograms:
        first = firsts.setdefault(curve.on_y2, curve)
        if (curve.x, curve.ends) != (first.x, first.ends):
            msg = (
                f"Cannot stack the histogram {curve.name!r} on {first.name!r} in {name}: give"
                " them the same edges."
            )
            raise ValueError(msg)


#: a time axis' round steps between two ticks, in seconds, each with its labels' format
_TIME_STEPS = (
    *((seconds, "%H:%M:%S") for seconds in (1, 2, 5, 10, 15, 30)),
    *((minutes * 60, "%m-%d %H:%M") for minutes in (1, 2, 5, 10, 15, 30)),
    *((hours * 3600, "%m-%d %H:%M") for hours in (1, 2, 3, 6, 12)),
    *((days * SECONDS_PER_DAY, "%Y-%m-%d") for days in (1, 2, 7, 14, 30, 91, 182)),
)


#: nearer to 0 than the first, or from the second, an axis writes a number with a power of 10,
#: such as 1e-8, as the web does (`numberTexts` in charts.js)
_SMALL_NUMBER, _LARGE_NUMBER = 0.001, 1e12
#: the significant digits of an axis' number: as many as a float holds, without the noise of
#: its sums, such as 0.30000000000000004
_NUMBER_DIGITS = 15
#: a log axis with fewer digits of its powers of 10 in its range takes even steps instead
_FEW_LOG_TICKS = 3
#: the finer steps that an axis tries, when none of its numbers falls in its range
_FINER_STEPS = 20


def _even_ticks(low: float, high: float, count: int) -> list[float]:
    """Get the multiples of a round step from `low` to `high`, at most `count` of them.

    The smallest step that gives no more: 1, 2 or 5 times a power of 10. Over a range
    narrower than that step, such as 0.101 to 0.149 by 0.05, the first of a finer one.
    """
    for room in ((high - low) / (more - 1) for more in range(count, count + _FINER_STEPS)):
        power = 10.0 ** math.floor(math.log10(room)) if room > 0 else 0.0
        step = next((power * digit for digit in (1, 2, 5, 10) if room <= power * digit), 0.0)
        if step == 0:
            return []  # a range narrower than the smallest float's steps
        first, last = math.ceil(low / step), math.floor(high / step)
        # rounded, as a product isn't exact, e.g. 3 * 0.1; within the range, as a division rounds
        numbers = (float(f"{index * step:.12g}") for index in range(first, last + 1))
        # once each: two can round to one, over a range as narrow as the rounding
        ticks = list(dict.fromkeys(tick for tick in numbers if low <= tick <= high))
        if len(ticks) > 0:
            return ticks[:count]
    return []  # a range narrower than its numbers' rounding


def _log_ticks(low: float, high: float, count: int) -> list[float]:
    """Get at most `count` ticks of a log axis from `low` to `high`.

    The digits of each power of 10 in the range, else its 1, 2 and 5, else the powers alone,
    else every so many powers, the same ones as the user zooms. Even steps rather than fewer
    than 3 of these, when they give more.
    """
    exponents = range(math.floor(math.log10(low)), math.ceil(math.log10(high)) + 1)
    for digits in (range(1, 10), (1, 2, 5), (1,)):
        # each written as a number, which is exact, as a product isn't
        numbers = (float(f"{digit}e{exponent}") for exponent in exponents for digit in digits)
        ticks = [tick for tick in numbers if low <= tick <= high]
        if len(ticks) <= count:
            if len(ticks) >= _FEW_LOG_TICKS:
                return ticks
            # unless they are no more, as 5 and 10 against 1 and 10
            steps = _even_ticks(low, high, count)
            return steps if len(steps) > len(ticks) else ticks
    powers = [exponent for exponent in exponents if low <= float(f"1e{exponent}") <= high]
    every = math.ceil(len(powers) / count)
    return [float(f"1e{exponent}") for exponent in powers if exponent % every == 0]


def _number_text(value: float, *, has_power: bool) -> str:
    """Get a number of an axis as text: in full, else with a power of 10, such as 1.5e-8."""
    if not has_power:
        # in decimals, as many as its significant digits need: "g" writes 5e-05 for 0.00005
        decimals = max(_NUMBER_DIGITS - 1 - math.floor(math.log10(abs(value))), 0)
        # with 3 decimals at least, as it is under 1e12
        return f"{value:,.{decimals}f}".rstrip("0").rstrip(".")
    digits, exponent = f"{value:.{_NUMBER_DIGITS - 1}e}".split("e")
    return f"{float(digits):.{_NUMBER_DIGITS}g}e{int(exponent)}"


def _is_mid_sized(size: float) -> bool:
    """Tell whether an axis writes a number of this size in full: from 0.001 to under 1e12."""
    return size == 0 or _SMALL_NUMBER <= abs(size) < _LARGE_NUMBER


#: past it, a float's digits no longer tell the whole number it is (see `ChartView.is_whole`)
_WHOLE_LIMIT = 1e15


@define_view
class ChartView(EnlargeMixin, View):
    """A chart of results, e.g. a quantity against time or a swept dimension.

    The view holds data and labels. Each backend draws its series in the same colors, in
    order, the rest in its own theme's colors and fonts, unless a series has a color of its own
    (`Series.color`). Assign a new `series`
    list to redraw it, e.g. when a job adds points. `region` is the part shown, which the
    user changes with the mouse on Qt and the web, and the app by setting it: new points
    keep it. On Qt and the web, a toolbar over it picks what a drag does (`drag_mode`), shows
    all the data again and saves its image, unless `show_toolbar` is False; hold Shift and
    drag to select an x range.
    `range_selected` emits the lower and upper x values when the user releases the button.

    Its series are layers over the same axes, each drawn as its own kind: a line, dots,
    bars or a histogram's bins. With `categories`, the x axis shows them, and a series' x
    is the index of a category: a histogram then has no place. The bars at an x stand
    beside each other, in a group, or stacked (`bar_mode`). Histograms overlay each other,
    each showing through, or stack bin by bin. A chart of bars alone can lie them along its
    y axis (`horizontal`).

    Its axes, `x` and `y`, hold their titles, units and scales (see `Axis`). They are the
    app's, as a title is: a study doesn't save them. A series or a reference line with
    `on_y2` is on a second y axis, `y2`, at the right, which shows once one is on it, e.g.
    a revenue over the orders it comes from.

    On Qt and the web, a click on a series' mark in the legend hides or shows it:
    `hidden_series` holds the keys of those hidden, and `series_toggled` emits the change. A
    hidden series keeps its color and its place, in a group of bars or a stack: the others
    don't move.

    A log axis (`Scale.LOG`) leaves out the values it can't show, those <= 0. A point
    at such an x isn't drawn, and such a y leaves a gap (see `drawn_points`). A reference
    line at such a value isn't drawn either (see `drawn_lines`). So a job's points never
    make the chart fail. An x axis that shows categories or bars is never a log axis.

    A time x axis (`Scale.TIME`) shows its values, seconds since 1970, as dates and times
    in UTC: as written, when given as naive `datetime.datetime` values.
    """

    _renderer_key = "chart"

    title: str = attrs.field(default="", metadata={UI_TEXT: True})
    x: Axis = attrs.field(
        factory=Axis,
        validator=[_check_horizontal],
        on_setattr=[attrs.setters.validate, _fit_new_bounds, notify_renderer],
        metadata={UI_TEXT: True},
    )
    y: Axis = attrs.field(
        factory=Axis,
        validator=[_check_value_axis],
        on_setattr=[attrs.setters.validate, _fit_new_bounds, notify_renderer],
        metadata={UI_TEXT: True},
    )
    #: the second y axis, at the right, of the series and reference lines with `on_y2`
    y2: Axis = attrs.field(factory=Axis, validator=[_check_value_axis], metadata={UI_TEXT: True})
    #: its layers, each of its kind's class (see `Series`)
    series: list[AnySeries] = attrs.field(
        factory=list[AnySeries], validator=[_check_horizontal, _check_histograms]
    )
    #: the keys (`Series.key`) of the series not drawn. A key of no series is kept: a series
    #: that comes back with it, e.g. once a job ends, is still hidden
    hidden_series: list[str] = attrs.field(factory=list[str])
    #: lines at values, e.g. a limit, drawn over the series
    reference_lines: list[ReferenceLine] = attrs.field(
        factory=list[ReferenceLine], validator=[_check_horizontal]
    )
    #: what the x axis shows instead of numbers, by the index each series' x names
    categories: list[str] = attrs.field(factory=list[str], validator=[_check_histograms])
    #: how the bars at an x stand: beside each other, or stacked, on linear y axes. The
    #: app's layout, not a study's
    bar_mode: BarMode = attrs.field(
        default=BarMode.GROUPED,
        validator=[_check_bar_mode, _check_histograms],
        metadata={OMIT: True},
    )
    #: whether the bars lie along the value axis, `y`, drawn at the bottom, with `x` down
    #: the left side, its first category at the top, e.g. for long names. Bars alone, on
    #: `y`. The app's layout, not a study's
    horizontal: bool = attrs.field(
        default=False,
        validator=[_check_horizontal],
        on_setattr=[attrs.setters.validate, _fit_turned, notify_renderer],
        metadata={OMIT: True},
    )
    #: the part shown, e.g. where the user zoomed or moved to; None shows all the data. Set
    #: it to zoom by code, None to zoom back out. New bounds or another scale of an axis
    #: clear its range, and `horizontal` both. Not study data, but kept with the session (`SESSION`)
    region: Optional[ChartRegion] = attrs.field(
        default=None,
        converter=_to_region,
        metadata={OMIT: True, SESSION: True},
        on_setattr=[attrs.setters.convert, attrs.setters.validate, _show_region],
    )
    #: whether buttons over it save its image, and on Qt and the web zoom, move what it shows
    #: and go back to all the data; False e.g. for the app's own buttons. The app's layout
    show_toolbar: bool = attrs.field(default=True, metadata={OMIT: True})
    #: what a drag of the mouse does, which the toolbar's buttons change; None: what the
    #: backend does by itself, `PAN` on Qt and `ZOOM` on the web. Kept with the session
    drag_mode: Optional[DragMode] = attrs.field(default=None, metadata={OMIT: True, SESSION: True})
    #: the toolbar button that makes a drag zoom
    zoom_text: str = attrs.field(default=T("Zoom"), metadata={UI_TEXT: True})
    #: the toolbar button that makes a drag move what it shows
    pan_text: str = attrs.field(default=T("Pan"), metadata={UI_TEXT: True})
    #: the toolbar button that shows all the data again
    reset_text: str = attrs.field(default=T("Reset View"), metadata={UI_TEXT: True})
    #: the action saving the chart as a report's image (see `composeui.core.chartimage`),
    #: where the backend has one: with the `report` extra installed
    save_image_text: str = attrs.field(default=T("Save Image"), metadata={UI_TEXT: True})
    #: its height on screen, in pixels (a terminal's rows of about 16), e.g. to keep a
    #: shape's proportions; None: the backend's own. The app's layout, not a study's
    height: Optional[int] = attrs.field(
        default=None, validator=[_check_height], metadata={OMIT: True}
    )
    #: the user clicked the chart at a point, as the axes' values (x, then y), e.g. to
    #: pick a curve's point; where the backend has a pointer: Qt and the web, not Textual
    clicked: Signal[float, float] = attrs.Factory(Signal[float, float])
    #: the x range selected with Shift and a drag on Qt and the web, lower value first
    range_selected: Signal[float, float] = attrs.Factory(Signal[float, float])
    #: the user hid (True) or showed a series from the legend, on Qt and the web, by its key;
    #: not emitted when `hidden_series` is set in code
    series_toggled: Signal[str, bool] = attrs.Factory(Signal[str, bool])
    #: the user zoomed, moved what the chart shows or went back to all the data, on Qt and
    #: the web: `region` is then the new part; not emitted when `region` is set in code
    region_changed: SignalNoArgs = attrs.Factory(SignalNoArgs)

    @staticmethod
    def is_x_log(x: Axis, categories: list[str], series: Sequence[Series]) -> bool:
        """Tell whether the x axis is drawn as a log axis: not one of categories or bars.

        Takes the chart's values, as a renderer refreshes each before the view holds it.
        """
        return x.is_log and len(categories) == 0 and not any(curve.is_bars for curve in series)

    @staticmethod
    def is_x_time(x: Axis, categories: list[str]) -> bool:
        """Tell whether the x axis shows dates and times: not one of categories."""
        return x.is_time and len(categories) == 0

    @staticmethod
    def time_format(values: Iterable[float]) -> str:
        """Get the `strftime` format that shows these times: the date alone if all are dates.

        Then with hours and minutes, and seconds only if some have them. NaN is no time.
        """
        seconds = [value for value in values if math.isfinite(value)]
        if all(value % SECONDS_PER_DAY == 0 for value in seconds):
            return "%Y-%m-%d"
        if all(value % 60 == 0 for value in seconds):
            return "%Y-%m-%d %H:%M"
        return "%Y-%m-%d %H:%M:%S"

    @staticmethod
    def time_text(seconds: float, time_format: str) -> str:
        """Get a time of a time axis, seconds since 1970, as text in UTC: as it was given."""
        return (_EPOCH + datetime.timedelta(seconds=seconds)).strftime(time_format)

    @staticmethod
    def time_ticks(low: float, high: float, count: int) -> tuple[list[float], list[str]]:
        """Get at most `count` (2 or more) ticks of a time axis from `low` to `high`, labeled.

        At the smallest round step, a second up to half a year, that takes no more, else at
        New Year every so many years. Each label is in UTC, with what changes at that step,
        e.g. the day.
        """
        intervals = max(count, 2) - 1
        span = max(high - low, 0)
        for step, time_format in _TIME_STEPS:
            if span / step <= intervals:
                first, last = math.ceil(low / step), math.floor(high / step)
                # within the range: a division can round, e.g. a tiny `low` down to 0
                ticks = [
                    float(tick * step)
                    for tick in range(first, last + 1)
                    if low <= tick * step <= high
                ]
                return ticks, [ChartView.time_text(tick, time_format) for tick in ticks]
        first_year = (_EPOCH + datetime.timedelta(seconds=low)).year + 1
        last_year = (_EPOCH + datetime.timedelta(seconds=high)).year
        years = math.ceil((last_year - first_year + 1) / (intervals + 1))
        ticks = [
            _chart_value(datetime.date(year, 1, 1))
            for year in range(first_year, last_year + 1)
            if year % years == 0
        ]
        return ticks, [ChartView.time_text(tick, "%Y") for tick in ticks]

    @staticmethod
    def number_ticks(low: float, high: float, count: int, *, is_log: bool) -> list[float]:
        """Get at most `count` round ticks of a number axis from `low` to `high`, or 2 for less.

        A linear axis' are steps of 1, 2 or 5 times a power of 10. A log axis' are the digits
        of each power of 10, such as 1, 2, 3 to 9, then 10, 20, else their 1, 2 and 5, else
        the powers alone, else one power in several, else steps over a range too narrow for 3
        of these. None without a range, or a log one with a number <= 0.
        """
        count = max(count, 2)
        is_shown = math.isfinite(high - low) and low < high
        if not is_shown or (is_log and low <= 0):
            return []
        return _log_ticks(low, high, count) if is_log else _even_ticks(low, high, count)

    @staticmethod
    def name_step(width: float, apart: float, count: int) -> int:
        """Get which names an axis writes so that none touch: each one, or one in this many.

        `width` is the widest name's, with its gap, `apart` the distance between two names, and
        `count` how many the axis shows, of which it always writes one.
        """
        return min(math.ceil(width / apart), count)

    @staticmethod
    def number_texts(ticks: Sequence[float], *, is_log: bool) -> list[str]:
        """Get the texts of a number axis' ticks, as the web writes them.

        In full, such as 0.001 or 100,000,000,000, else with a power of 10, such as 1e-8:
        on a log axis each number nearer to 0 than 0.001 or from 1e12, on a linear one all
        its numbers or none, by the largest, so that they compare at a glance.
        """
        largest = max((abs(tick) for tick in ticks), default=0.0)
        return [
            _number_text(tick, has_power=not _is_mid_sized(tick if is_log else largest))
            if tick != 0
            else "0"
            for tick in ticks
        ]

    @staticmethod
    def loadable_state(data: dict[str, Any]) -> dict[str, Any]:
        """Get a chart's saved state as it is saved now, from a study saved before.

        Then, the chart held a kind, which a series without one took, and a bar chart drew
        every series as bars.
        """
        if "kind" not in data:
            return data
        chart_kind = data["kind"]
        series = [
            {
                **curve,
                "kind": chart_kind
                if chart_kind == ChartKind.BAR.value or curve.get("kind") is None
                else curve["kind"],
            }
            for curve in data.get("series", [])
        ]
        return {**data, "series": series}

    @staticmethod
    def drawn_points(
        series: Series, *, x_log: bool, y_log: bool
    ) -> tuple[list[float], list[float]]:
        """Get the points of `series` its axes can show: a log axis can't show 0 or less.

        A point whose x a log x axis can't show is left out; a y a log y axis can't show
        is NaN, a gap. As they are without a log axis.
        """
        if (not x_log or _is_positive(series.x)) and (not y_log or _is_positive(series.y)):
            return series.x, series.y
        xs: list[float] = []
        ys: list[float] = []
        for x, y in zip(series.x, series.y):
            if x_log and not x > 0:
                continue
            xs.append(x)
            ys.append(math.nan if y_log and not y > 0 else y)
        return xs, ys

    @staticmethod
    def step_points(xs: list[float], ys: list[float]) -> tuple[list[float], list[float]]:
        """Get the corners of a step line through the points: each y held until the next x.

        A NaN y stays a gap, up to the next point. So does a point without an x: nothing tells
        from where its y would be held.
        """
        step_xs: list[float] = []
        step_ys: list[float] = []
        for index, (x, y) in enumerate(zip(xs, ys)):
            held = y if math.isfinite(x) else math.nan
            step_xs.append(x)
            step_ys.append(held)
            if index + 1 < len(xs):
                step_xs.append(xs[index + 1])
                step_ys.append(held if math.isfinite(xs[index + 1]) else math.nan)
        return step_xs, step_ys

    @staticmethod
    def held_value(xs: list[float], ys: list[float], x: float) -> Optional[float]:
        """Get the y a step line holds at `x`: the last point's at or before it, x in order.

        None before the first point; NaN in a gap.
        """
        held: Optional[float] = None
        for point_x, point_y in zip(xs, ys):
            if not math.isfinite(point_x):
                held = math.nan
            elif point_x > x:
                break
            else:
                held = point_y
        return held

    @staticmethod
    def drawn_lines(
        lines: list[ReferenceLine], *, x_log: bool, y_log: bool, y2_log: bool = False
    ) -> list[ReferenceLine]:
        """Get the reference lines their axes can show: a log axis can't show 0 or less."""
        return [
            line
            for line in lines
            if math.isfinite(line.value)
            and (
                line.value > 0 or not (x_log if line.vertical else y2_log if line.on_y2 else y_log)
            )
        ]

    @staticmethod
    def has_y2(series: Sequence[Series], lines: list[ReferenceLine]) -> bool:
        """Tell whether the second y axis shows: a series or a reference line is on it."""
        return any(curve.on_y2 for curve in series) or any(line.is_on_y2 for line in lines)

    @staticmethod
    def bar_heights(series: Series, category_count: int, *, y_log: bool = False) -> list[float]:
        """Get the height of a series' bar in each category, NaN where it has none.

        A point whose x isn't a category's index has no bar; the last of a category wins.
        On a log y axis, a height of 0 or less is no bar either.
        """
        heights = [math.nan] * category_count
        for x, y in zip(series.x, series.y):
            if x.is_integer() and 0 <= x < category_count:
                heights[int(x)] = math.nan if y_log and not y > 0 else y
        return heights

    @staticmethod
    def is_whole(values: Sequence[float]) -> bool:
        """Tell whether `values` are whole numbers, e.g. counts, their gaps (NaN) aside.

        A series of them shows its hovered values as integers, e.g. "45280" rather than
        "4.528e+04"; another with 4 significant digits.
        """
        # tested at once first: counts without a gap, whose every value is read
        if len(values) > 0 and all(map(float.is_integer, values)):
            return min(values) > -_WHOLE_LIMIT and max(values) < _WHOLE_LIMIT
        return all(
            math.isnan(value) or (value.is_integer() and abs(value) < _WHOLE_LIMIT)
            for value in values
        )

    @staticmethod
    def bars_of(
        series: Series, categories: list[str], *, y_log: bool = False
    ) -> tuple[list[float], list[float]]:
        """Get the bars of `series` that are drawn: the x of each, and its height.

        With `categories`, a bar per category that has one (see `bar_heights`). Without,
        a bar at each x. A NaN is no bar, nor is a height of 0 or less on a log y axis.
        """
        points: list[tuple[float, float]]
        if len(categories) > 0:
            heights = ChartView.bar_heights(series, len(categories), y_log=y_log)
            points = [(float(category), height) for category, height in enumerate(heights)]
        else:
            points = [(x, y) for x, y in zip(series.x, series.y) if math.isfinite(x)]
        drawn = [(x, y) for x, y in points if math.isfinite(y) and not (y_log and not y > 0)]
        return [x for x, _y in drawn], [y for _x, y in drawn]

    @staticmethod
    def log_base(heights: Sequence[float]) -> int:
        """Get the exponent of the power of 10 that the bars of a log axis rise from.

        The last power under the lowest of `heights`, all above 0: not equal to it, as its bar
        would have no height. 0 without any.
        """
        if len(heights) == 0:
            return 0
        lowest = min(heights)
        power = math.ceil(math.log10(lowest)) - 1
        # the log of a power of 10 can round past it
        return power if 10.0**power < lowest else power - 1

    @staticmethod
    def bar_step(series: Sequence[Series], categories: list[str]) -> float:
        """Get the room between two bars' x: 1 between categories, else the smallest step.

        The smallest difference between the x of the bar series, 1 with fewer than two x.
        """
        if len(categories) > 0:
            return 1.0
        xs = sorted(
            {
                x
                for curve in series
                if isinstance(curve, BarSeries)
                for x in curve.x
                if math.isfinite(x)
            }
        )
        return min((high - low for low, high in zip(xs, xs[1:])), default=1.0)

    @staticmethod
    def bar_slots(
        series: Sequence[Series], categories: list[str], mode: BarMode = BarMode.GROUPED
    ) -> dict[int, tuple[float, float]]:
        """Get each bar series' slot in a group of bars, by its index in `series`.

        A slot is the offset of the bar's middle from its x, and its width: the slots share
        `BAR_GROUP_WIDTH` of the room between two x, their group centered on the x. A bar
        series has a slot of its own; stacked, the bar series of a y axis share one.
        """
        bars = [index for index, curve in enumerate(series) if isinstance(curve, BarSeries)]
        if len(bars) == 0:
            return {}
        if mode is BarMode.STACKED:
            # a slot by y axis, in the order of their first bars
            units = list(dict.fromkeys(series[index].on_y2 for index in bars))
            places = {index: units.index(series[index].on_y2) for index in bars}
        else:
            places = {index: position for position, index in enumerate(bars)}
        count = len(set(places.values()))
        width = BAR_GROUP_WIDTH * ChartView.bar_step(series, categories) / count
        return {
            index: ((place - (count - 1) / 2) * width, width) for index, place in places.items()
        }

    @staticmethod
    def stack_bases(series: Sequence[Series], categories: list[str]) -> dict[int, list[float]]:
        """Get where each bar of a stack starts, by bar series, in the order `bars_of` gives.

        On the sum of the values before it at its x, on its y axis and on its side of 0: a
        value over 0 stacks up, one under 0 down. A gap adds nothing. The histograms of a y
        axis make a stack of their own, bin by bin, apart from its bars.
        """
        totals: dict[tuple[bool, bool, float, bool], float] = {}
        bases: dict[int, list[float]] = {}
        for index, curve in enumerate(series):
            if not curve.is_bars:
                continue
            bases[index] = []
            is_histogram = isinstance(curve, HistogramSeries)
            for x, height in zip(*ChartView.bars_of(curve, categories)):
                key = (curve.on_y2, is_histogram, x, height >= 0)
                bases[index].append(totals.get(key, 0.0))
                totals[key] = totals.get(key, 0.0) + height
        return bases

    @staticmethod
    def bin_ends(series: HistogramSeries, *, y_log: bool = False) -> list[float]:
        """Get where the drawn bins of a histogram end, in the order `bars_of` gives them.

        `bars_of` gives where each starts, and its height.
        """
        return [
            end
            for end, y in zip(series.ends, series.y)
            if math.isfinite(y) and not (y_log and not y > 0)
        ]

    @staticmethod
    def overlaid(series: Sequence[Series], mode: BarMode) -> list[int]:
        """Get the histograms that overlay each other, by their index in `series`.

        Each histogram of a chart that has several, unless they are stacked: a backend
        draws them so that each shows through the others.
        """
        histograms = [
            index for index, curve in enumerate(series) if isinstance(curve, HistogramSeries)
        ]
        return histograms if len(histograms) > 1 and mode is BarMode.GROUPED else []

    @staticmethod
    def bin_at(series: HistogramSeries, x: float) -> Optional[tuple[float, float, float]]:
        """Get the bin of a histogram that holds `x`: where it starts, ends, and its height.

        A bin holds its start, not its end, but the last bin. None outside the bins, or for
        a bin without a height (NaN).
        """
        for start, end, height in zip(series.x, series.ends, series.y):
            if start <= x < end or (x == end and end == series.ends[-1]):
                return None if math.isnan(height) else (start, end, height)
        return None


@attrs.frozen
class Slice:
    """A part of a `PieChartView`: its value, under `name` in the legend.

    A value that is not a number over 0, e.g. NaN or a job's 0, is not drawn.
    """

    def _check_color(self, _attribute: attrs.Attribute[Any], color: Optional[str]) -> None:
        if color is not None and _COLOR_PATTERN.fullmatch(color) is None:
            msg = f"Cannot color the slice {self.name!r} {color!r}: give it as #rrggbb."
            raise ValueError(msg)

    #: the legend's entry
    name: str
    value: float = attrs.field(converter=float)
    #: its color, as #rrggbb, the same in every theme, e.g. a party's; None: the backend's
    #: theme picks it
    color: Optional[str] = attrs.field(default=None, kw_only=True, validator=[_check_color])


@attrs.frozen
class DrawnSlice:
    """A slice as a backend draws it (see `PieChartView.drawn_slices`).

    Its place is a part of a turn, from 0 to 1, clockwise from the top: it starts at
    `start` and ends at `end`.
    """

    name: str
    value: float = attrs.field(converter=float)
    #: its part of the drawn total, from 0 to 1
    share: float = attrs.field(converter=float)
    start: float = attrs.field(converter=float)
    end: float = attrs.field(converter=float)
    #: the app's color, as #rrggbb; None: the series' color at `index`, or, for the
    #: rest, a gray
    color: Optional[str]
    #: its place among the drawn slices, which picks the series' color
    index: int
    #: whether it is the slice of the rest (`PieChartView.max_slices`)
    is_rest: bool = False

    @property
    def text(self) -> str:
        """Get its value and share as the legend and the hover show them, e.g. "1200 (40%)"."""
        return f"{_value_text(self.value)} ({_share_text(self.share)})"


def _value_text(value: float) -> str:
    # a count as it is, e.g. "45280"; else 4 significant digits, as a chart's hover
    return f"{value:.0f}" if ChartView.is_whole([value]) else f"{value:.4g}"


#: the percentage from which a share shows without a decimal: the decimal of a small share
#: tells it from its neighbours, e.g. "2.5%" and "3.4%"
_WHOLE_PERCENT = 10


def _share_text(share: float) -> str:
    """Get a share as a percentage, e.g. "40%", "2.5%"."""
    percent = share * 100
    if round(percent, 1) >= _WHOLE_PERCENT:
        return f"{percent:.0f}%"
    return f"{percent:.1f}%"


#: the smallest `PieChartView.max_slices`: with 1, the rest would be the whole pie
_MIN_SLICES = 2


def _check_max_slices(view: View, _attribute: attrs.Attribute[Any], value: Optional[int]) -> None:
    if value is not None and value < _MIN_SLICES:
        msg = f"Cannot keep {value} slices in {type(view).__name__}: keep {_MIN_SLICES} at least."
        raise ValueError(msg)


def _check_hole(view: View, _attribute: attrs.Attribute[Any], value: float) -> None:
    if not 0 <= value < 1:
        msg = f"Cannot make a hole of {value} in {type(view).__name__}: give 0 to less than 1."
        raise ValueError(msg)


@define_view
class PieChartView(EnlargeMixin, View):
    """A pie chart: the parts of a total, e.g. the expenses of a budget by category.

    Each slice's angle is its value's part of the total of the slices drawn. A slice whose
    value is not a number over 0 is not drawn, so a job's values never make the chart
    fail. The slices go clockwise from the top, in their order; past `max_slices`, the
    smallest go together in one slice, the rest, last. A `hole` makes the pie a ring, a
    donut chart.

    The legend names each slice, with its value and share. Each backend draws the slices
    in the series' colors of a chart, unless a slice has a color of its own (`Slice.color`).
    Assign a new `slices` list to redraw it, e.g. when a filter changes the total.
    """

    _renderer_key = "pie_chart"

    title: str = attrs.field(default="", metadata={UI_TEXT: True})
    slices: list[Slice] = attrs.field(factory=list[Slice])
    #: the slices drawn, the most: past it, the smallest go together in one slice, the
    #: rest, e.g. 6 for a legend that stays short; None: every slice. The app's layout,
    #: not a study's
    max_slices: Optional[int] = attrs.field(
        default=None, validator=[_check_max_slices], metadata={OMIT: True}
    )
    #: the name of the slice of the rest
    other_text: str = attrs.field(default=T("Other"), metadata={UI_TEXT: True})
    #: whether a button over it saves its image, on Qt and the web. The app's layout, not a
    #: study's
    show_toolbar: bool = attrs.field(default=True, metadata={OMIT: True})
    #: the hole's radius, as a part of the pie's, from 0 (none) to less than 1, e.g. 0.5
    #: for a donut chart. The app's layout, not a study's
    hole: float = attrs.field(
        default=0.0, converter=float, validator=[_check_hole], metadata={OMIT: True}
    )
    #: the action saving the chart as a report's image (see `composeui.core.chartimage`),
    #: where the backend has one: with the `report` extra installed
    save_image_text: str = attrs.field(default=T("Save Image"), metadata={UI_TEXT: True})
    #: its height on screen, in pixels (a terminal's rows of about 16); None: the
    #: backend's own. The app's layout, not a study's
    height: Optional[int] = attrs.field(
        default=None, validator=[_check_height], metadata={OMIT: True}
    )

    @staticmethod
    def drawn_slices(
        slices: list[Slice], max_slices: Optional[int], other_text: str
    ) -> list[DrawnSlice]:
        """Get the slices drawn: their shares and places, the rest's last.

        Takes the chart's values, as a renderer refreshes each before the view holds it.
        """
        kept = [part for part in slices if math.isfinite(part.value) and part.value > 0]
        rest: list[Slice] = []
        if max_slices is not None and len(kept) > max_slices:
            # the largest keep their slices, in their order; the first of equal ones
            ranked = sorted(range(len(kept)), key=lambda index: -kept[index].value)
            largest = set(ranked[: max_slices - 1])
            rest = [part for index, part in enumerate(kept) if index not in largest]
            kept = [part for index, part in enumerate(kept) if index in largest]
        parts = [(part.name, part.value, part.color) for part in kept]
        if len(rest) > 0:
            parts.append((other_text, math.fsum(part.value for part in rest), None))
        total = math.fsum(value for _name, value, _color in parts)
        drawn: list[DrawnSlice] = []
        start = 0.0
        for index, (name, value, color) in enumerate(parts):
            # the last ends at a whole turn, whatever the rounding
            end = 1.0 if index == len(parts) - 1 else start + value / total
            is_rest = len(rest) > 0 and index == len(parts) - 1
            drawn.append(
                DrawnSlice(name, value, value / total, start, end, color, index, is_rest=is_rest)
            )
            start = end
        return drawn

    @staticmethod
    def slice_at(drawn: list[DrawnSlice], x: float, y: float, hole: float) -> Optional[DrawnSlice]:
        """Get the slice at a point, e.g. under the pointer; None off the pie or in its hole.

        The point is from the pie's center, in its radius, `y` up.
        """
        distance = math.hypot(x, y)
        if not hole <= distance <= 1:
            return None
        # a part of a turn, clockwise from the top
        turn = (math.atan2(x, y) / (2 * math.pi)) % 1.0
        return next((part for part in drawn if part.start <= turn < part.end), None)


@define_view
class ColorLegendView(View):
    """The legend of a `ColorScale`: its colors in a bar, with values under it.

    The bar goes from `low`'s color to `high`'s, as the scale's own `low` and `high` say,
    or these fields for a scale without them. Without a range, it shows no values. A
    table colored by a scale fills them with the range it uses (`RecordTableView.fill_legend`,
    `SourceTableView.fill_legend`). The scale, its range and `value_format` are the app's: a
    study doesn't save them.
    """

    _renderer_key = "color_legend"

    #: the colors shown, from the first to the last
    scale: ColorScale = attrs.field(factory=ColorScale.sequential, metadata={OMIT: True})
    #: what the colors tell, e.g. "Temperature (K)", over the bar
    title: str = attrs.field(default="", metadata={UI_TEXT: True})
    #: the value of the first color, for a scale without its own `low`
    low: Optional[float] = attrs.field(default=None, metadata={OMIT: True})
    #: the value of the last color, for a scale without its own `high`
    high: Optional[float] = attrs.field(default=None, metadata={OMIT: True})
    #: how the values under the bar are written, e.g. "{:.3g}"; "": the digits that tell them
    #: apart
    value_format: str = attrs.field(
        default="", validator=[_check_value_format], metadata={OMIT: True}
    )

    @staticmethod
    def marks(
        scale: ColorScale, low: Optional[float], high: Optional[float], value_format: str = ""
    ) -> list[tuple[float, str]]:
        """Get the ticks under the bar: where each falls, from 0 to 1, and its text.

        The text is the value in `value_format`, or with the digits that tell it from the others.

        Take the values separately, as a renderer refreshes one before the view holds it.
        """
        try:
            low, high = scale.range(low, high)
        except ValueError:  # no range yet, e.g. a table's column without values
            return []
        ticks = scale.legend_ticks(low, high)
        # the edges of bands aren't round: 2 more digits than tell them apart
        share = 1 if scale.bands is None else _EDGE_SHARE
        return [
            (
                scale.position(tick, low=low, high=high),
                value_format.format(tick)
                if value_format != ""
                else _tick_text(tick, _nearest_step(ticks, index) * share),
            )
            for index, tick in enumerate(ticks)
        ]


#: the sizes between which a legend's only value is written as a whole number: under them,
#: 6 digits hold it; over them, a float doesn't hold each unit
_WHOLE_FROM, _WHOLE_UNDER = 10**6, 10**15
#: how closely a legend writes the edge of a band, over the distance to the next one
_EDGE_SHARE = 0.01


def _nearest_step(ticks: Sequence[float], index: int) -> float:
    """Get how far the tick at `index` is from the nearest other one; 0 for a tick alone."""
    around = [ticks[place] for place in (index - 1, index + 1) if 0 <= place < len(ticks)]
    return min((abs(tick - ticks[index]) for tick in around), default=0.0)


def _tick_text(tick: float, step: float) -> str:
    """Get a tick's text: as many digits as tell it from the next one, `step` away.

    A whole number of up to 6 digits shows whole, as ``.6g`` shows it. A tick alone, `step` 0,
    has 6 digits, or is whole from a million: the digits past them can be the rounding of its
    computation.
    """
    if tick == 0:
        return f"{tick:g}"
    if step == 0:
        is_large = _WHOLE_FROM <= abs(round(tick)) < _WHOLE_UNDER
        return f"{tick:.0f}" if is_large else f"{tick:.6g}"
    exponent = math.floor(math.log10(abs(tick)))
    digits = exponent - math.floor(math.log10(step)) + 1
    return f"{tick:.{max(digits, min(exponent + 1, 6), 1)}g}"


#: a label of a heatmap's column or row: a name, or a number at the middle of its cells
GridLabel = Union[str, float]


def _to_grid_values(values: Iterable[Iterable[Optional[float]]]) -> tuple[tuple[float, ...], ...]:
    """Get a grid's values as rows of floats, None as NaN, e.g. from a NumPy array."""
    if hasattr(values, "tolist"):  # a NumPy array: its rows of Python numbers, at once
        values = values.tolist()
    return tuple(
        tuple(math.nan if value is None else float(value) for value in row) for row in values
    )


def _to_labels(labels: Iterable[GridLabel]) -> tuple[GridLabel, ...]:
    """Get a grid's labels: names as they are, numbers as floats, e.g. from a NumPy array."""
    if hasattr(labels, "tolist"):
        labels = labels.tolist()
    return tuple(label if isinstance(label, str) else float(label) for label in labels)


def _check_labels(name: str, labels: tuple[GridLabel, ...]) -> None:
    names = [label for label in labels if isinstance(label, str)]
    if 0 < len(names) < len(labels):
        msg = f"Cannot make a HeatmapGrid of {name} that mix names and numbers."
        raise ValueError(msg)
    if len(names) > 0:
        return
    numbers = [float(label) for label in labels]
    if not all(math.isfinite(number) for number in numbers) or any(
        not low < high for low, high in zip(numbers, numbers[1:])
    ):
        msg = f"Cannot make a HeatmapGrid of {name} {list(labels)}: give finite, increasing ones."
        raise ValueError(msg)


def _edges(labels: tuple[GridLabel, ...]) -> list[float]:
    """Get where the cells of `labels` start and end, in the axis' values: one more than them.

    A name's cell is around its index, from -0.5 past it to 0.5 past it. A number's cell
    goes halfway to each of its neighbours, and as far past it on the other side at an end.
    """
    if len(labels) == 0:
        return []
    if any(isinstance(label, str) for label in labels):
        return [index - 0.5 for index in range(len(labels) + 1)]
    centers = [float(label) for label in labels]
    if len(centers) == 1:
        return [centers[0] - 0.5, centers[0] + 0.5]
    middles = [(low + high) / 2 for low, high in zip(centers, centers[1:])]
    first = centers[0] - (middles[0] - centers[0])
    last = centers[-1] + (centers[-1] - middles[-1])
    return [first, *middles, last]


@attrs.frozen
class HeatmapGrid:
    """The values of a `HeatmapView`: a row of values for each of `rows`, one per column.

    `columns` and `rows` label the cells: names, e.g. weekdays, or numbers, e.g. the
    values of a parameter, finite and increasing, at the middle of their cells. The cell
    of a number goes halfway to its neighbours: cells can differ in width. A value of
    None or NaN leaves its cell empty. `values` can be a NumPy array of rows.
    """

    def __attrs_post_init__(self) -> None:
        _check_labels("columns", self.columns)
        _check_labels("rows", self.rows)
        if len(self.values) != len(self.rows):
            msg = f"Cannot make a HeatmapGrid of {len(self.rows)} rows from {len(self.values)}."
            raise ValueError(msg)
        for index, row in enumerate(self.values):
            if len(row) != len(self.columns):
                msg = (
                    f"Cannot make a HeatmapGrid of {len(self.columns)} columns: its row {index}"
                    f" has {len(row)} values."
                )
                raise ValueError(msg)
            if any(math.isinf(value) for value in row):
                msg = f"Cannot color an infinite value of the HeatmapGrid's row {index}."
                raise ValueError(msg)

    #: the rows of values, the first one at the bottom for numbers in `rows`, at the top
    #: for names
    values: tuple[tuple[float, ...], ...] = attrs.field(default=(), converter=_to_grid_values)
    #: the cells' labels along the x axis, from left to right
    columns: tuple[GridLabel, ...] = attrs.field(default=(), converter=_to_labels)
    #: the cells' labels along the y axis: names from the top, numbers from the bottom
    rows: tuple[GridLabel, ...] = attrs.field(default=(), converter=_to_labels)

    @property
    def has_named_columns(self) -> bool:
        """Tell whether the columns are names, each at its index on the x axis."""
        return any(isinstance(label, str) for label in self.columns)

    @property
    def has_named_rows(self) -> bool:
        """Tell whether the rows are names, each at its index on the y axis, the first on top."""
        return any(isinstance(label, str) for label in self.rows)

    def column_edges(self) -> list[float]:
        """Get where the columns' cells start and end on the x axis, from left to right."""
        return _edges(self.columns)

    def row_edges(self) -> list[float]:
        """Get where the rows' cells start and end on the y axis, from the first row."""
        return _edges(self.rows)

    def value_range(self) -> Optional[tuple[float, float]]:
        """Get the lowest and the highest value; None without any, e.g. empty cells alone."""
        values = [value for row in self.values for value in row if not math.isnan(value)]
        return (min(values), max(values)) if len(values) > 0 else None

    def cell_at(self, x: float, y: float) -> Optional[tuple[int, int]]:
        """Get the column and the row of the cell at a point of the axes; None outside them.

        A cell holds its start, not its end, but the last one holds both.
        """
        column, row = _index_at(self.column_edges(), x), _index_at(self.row_edges(), y)
        return None if column is None or row is None else (column, row)

    @staticmethod
    def label_text(label: GridLabel) -> str:
        """Get a column's or a row's label as shown, e.g. at an axis' tick."""
        return label if isinstance(label, str) else f"{label:.6g}"


#: the cells from which NumPy, if installed, colors a heatmap: loading it costs more than it
#: gains on a smaller one
_MANY_CELLS = 2_000


def _index_at(edges: list[float], value: float) -> Optional[int]:
    if len(edges) == 0 or not edges[0] <= value <= edges[-1]:
        return None
    return min(bisect.bisect_right(edges, value) - 1, len(edges) - 2)


def _fit_new_cells(view: Any, _attribute: attrs.Attribute[Any], grid: HeatmapGrid) -> HeatmapGrid:
    """Show all the cells of a grid of other ones: a region of the old ones means nothing."""
    old = view.grid
    if (old.column_edges(), old.row_edges()) != (grid.column_edges(), grid.row_edges()):
        view.region = None
    return grid


def _check_grid_axis(view: View, attribute: attrs.Attribute[Any], axis: Axis) -> None:
    name = f"{type(view).__name__}.{attribute.name}"
    if axis.scale is not Scale.LINEAR:
        msg = f"Cannot show {name} as a {axis.scale.name.lower()} axis: only a linear one."
        raise ValueError(msg)
    if axis.has_bounds:
        msg = f"Cannot bound {name}: it shows the grid's cells."
        raise ValueError(msg)


def _check_value_color(view: View, _attribute: attrs.Attribute[Any], color: Optional[str]) -> None:
    if color is not None and _COLOR_PATTERN.fullmatch(color) is None:
        msg = f"Cannot write the values of {type(view).__name__} in {color!r}: give #rrggbb."
        raise ValueError(msg)


#: from it, a value is written with an exponent
_WHOLE_TEXT_LIMIT = 1e6


@define_view
class HeatmapView(EnlargeMixin, View):
    """A grid of values, each cell colored by its value, with the scale's legend under it.

    E.g. the pickups by hour and weekday, or a result over two parameters. `grid` holds
    the values and the labels of the columns and the rows (see `HeatmapGrid`): assign a new
    one to redraw it. `color_scale` colors each value, from the lowest to the highest
    unless the scale has its own range, and the legend shows the scale, titled
    `legend_title`.

    With `show_values`, each cell shows its value, in `value_format` or a short format, in
    black or white, whichever reads on its color, or in `value_color`. A value that doesn't
    fit its cell isn't shown. Hovering a cell shows its labels and its value, on Qt and the
    web, and `clicked` emits the column and the row of the cell clicked. `region` is the
    part shown, which the user changes with the mouse there, as the toolbar says
    (`drag_mode`, `show_toolbar`). Its axes, `x` and
    `y`, hold their titles and units (see `Axis`): linear, without bounds. A study saves
    nothing of it: its fields are the app's.
    """

    _renderer_key = "heatmap"

    title: str = attrs.field(default="", metadata={UI_TEXT: True})
    x: Axis = attrs.field(factory=Axis, validator=[_check_grid_axis], metadata={UI_TEXT: True})
    y: Axis = attrs.field(factory=Axis, validator=[_check_grid_axis], metadata={UI_TEXT: True})
    grid: HeatmapGrid = attrs.field(
        factory=HeatmapGrid,
        on_setattr=[attrs.setters.validate, _fit_new_cells, notify_renderer],
        metadata={OMIT: True},
    )
    #: the part shown, e.g. where the user zoomed or moved to; None shows all the cells. Set
    #: it to zoom by code, None to zoom back out. A grid of other cells clears it. Not study
    #: data, but kept with the session (`SESSION`). Textual shows all the cells
    region: Optional[ChartRegion] = attrs.field(
        default=None,
        converter=_to_region,
        metadata={OMIT: True, SESSION: True},
        on_setattr=[attrs.setters.convert, attrs.setters.validate, _show_region],
    )
    #: whether buttons over it save its image, and on Qt and the web zoom, move what it shows
    #: and go back to all the data; False e.g. for the app's own buttons. The app's layout
    show_toolbar: bool = attrs.field(default=True, metadata={OMIT: True})
    #: what a drag of the mouse does, which the toolbar's buttons change; None: what the
    #: backend does by itself, `PAN` on Qt and `ZOOM` on the web. Kept with the session
    drag_mode: Optional[DragMode] = attrs.field(default=None, metadata={OMIT: True, SESSION: True})
    #: the toolbar button that makes a drag zoom
    zoom_text: str = attrs.field(default=T("Zoom"), metadata={UI_TEXT: True})
    #: the toolbar button that makes a drag move what it shows
    pan_text: str = attrs.field(default=T("Pan"), metadata={UI_TEXT: True})
    #: the toolbar button that shows all the data again
    reset_text: str = attrs.field(default=T("Reset View"), metadata={UI_TEXT: True})
    #: the colors of the values
    color_scale: ColorScale = attrs.field(factory=ColorScale.sequential, metadata={OMIT: True})
    #: what the colors tell, e.g. "Pickups", over the legend and beside a hovered value
    legend_title: str = attrs.field(default="", metadata={UI_TEXT: True})
    #: whether each cell shows its value. The app's layout, not a study's
    show_values: bool = attrs.field(default=False, metadata={OMIT: True})
    #: how a value is written, e.g. "{:.2f}", or "{:.0%}" for a share; "": a short format
    value_format: str = attrs.field(
        default="", validator=[_check_value_format], metadata={OMIT: True}
    )
    #: the color of the values written, as #rrggbb; None: black or white, which reads on
    #: each cell
    value_color: Optional[str] = attrs.field(
        default=None, validator=[_check_value_color], metadata={OMIT: True}
    )
    #: the action saving the heatmap as a report's image, with the `report` extra installed
    save_image_text: str = attrs.field(default=T("Save Image"), metadata={UI_TEXT: True})
    #: its height on screen, in pixels (a terminal's rows of about 16); None: the
    #: backend's own. The app's layout, not a study's
    height: Optional[int] = attrs.field(
        default=None, validator=[_check_height], metadata={OMIT: True}
    )
    #: the user clicked a cell: its column, then its row, as indexes of the grid's labels;
    #: where the backend has a pointer: Qt and the web, not Textual
    clicked: Signal[int, int] = attrs.Factory(Signal[int, int])
    #: the user zoomed, moved what it shows or went back to all the cells, on Qt
    #: and the web: `region` is then the new part; not emitted when `region` is set in code
    region_changed: SignalNoArgs = attrs.Factory(SignalNoArgs)

    @staticmethod
    def color_range(grid: HeatmapGrid, scale: ColorScale) -> Optional[tuple[float, float]]:
        """Get the range the scale colors by: its own, or the grid's values'; None: no range."""
        low, high = grid.value_range() or (None, None)
        if low is not None:
            low = scale.usable_low(low, (value for row in grid.values for value in row))
        try:
            return scale.range(low, high)
        except ValueError:  # no values, and a scale without its own range
            return None

    @staticmethod
    def cell_colors(grid: HeatmapGrid, scale: ColorScale) -> list[list[Optional[str]]]:
        """Get the color of each cell, as #rrggbb, by row; None for an empty cell."""
        span = HeatmapView.color_range(grid, scale)
        if span is None:
            return [[None] * len(row) for row in grid.values]
        width = len(grid.columns)
        if width * len(grid.rows) >= _MANY_CELLS:
            try:
                import numpy as np  # noqa: PLC0415 (optional: colors many cells 10 times faster)
            except ImportError:  # pragma: no cover (NumPy is in every test environment)
                pass
            else:
                values = np.array(grid.values, dtype=float).ravel()
                colors = scale.colors_of(values, low=span[0], high=span[1])
                return [colors[start : start + width] for start in range(0, len(colors), width)]
        return [scale.colors_of(row, low=span[0], high=span[1]) for row in grid.values]

    @staticmethod
    def value_text(value: float, value_format: str) -> str:
        """Get a value as a cell writes it, in `value_format`, else short; "" for NaN."""
        if math.isnan(value):
            return ""
        if value_format != "":
            return value_format.format(value)
        if abs(round(value)) >= _WHOLE_TEXT_LIMIT:  # 999999.6 too, not 7 digits
            return f"{value:.3g}"
        if value.is_integer():  # a count, e.g.
            return f"{value + 0.0:.0f}"  # -0.0 as 0
        short = f"{value:.3g}"
        # under a million, a whole number rather than 3 digits and an exponent, e.g. 999.5
        return f"{value:.0f}" if "e" in short and abs(value) >= 1 else short

    @staticmethod
    def value_ink(cell_color: str, value_color: Optional[str]) -> str:
        """Get the color of a value written on a cell of `cell_color`."""
        return value_color if value_color is not None else text_color(cell_color)

    @staticmethod
    def cell_lines(  # noqa: PLR0913 (the fields the hover shows, each by its name)
        grid: HeatmapGrid,
        column: int,
        row: int,
        *,
        x: Axis,
        y: Axis,
        legend_title: str,
        value_format: str,
    ) -> list[str]:
        """Get what hovering a cell shows: its column's label, its row's, then its value.

        Each after its axis' or the legend's title, when it has one. An empty cell's value
        is "-".
        """
        value = HeatmapView.value_text(grid.values[row][column], value_format) or "-"
        parts = (
            (x.label, HeatmapGrid.label_text(grid.columns[column])),
            (y.label, HeatmapGrid.label_text(grid.rows[row])),
            (legend_title, value),
        )
        return [f"{title}: {text}" if title != "" else text for title, text in parts]
