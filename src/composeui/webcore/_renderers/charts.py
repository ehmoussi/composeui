"""The web renderers of charts, pie charts and heatmaps.

The page's script draws charts and heatmaps with uPlot (`charts.js`); the server draws a pie
as an SVG. Also a color scale's legend, a gradient in HTML.
"""

from __future__ import annotations

import hashlib
import json
import math
from typing import TYPE_CHECKING, Any, Final, TypeVar

from markupsafe import Markup
from typing_extensions import Protocol, override

from composeui.core import chartimage
from composeui.core._json import read_json
from composeui.core.chartcolors import OVERLAID_OPACITY, SERIES_COLORS
from composeui.core.renderer import ViewLike
from composeui.core.view import (
    BarMode,
    ChartRegion,
    ChartView,
    ColorLegendView,
    DragMode,
    HeatmapGrid,
    HeatmapView,
    HistogramSeries,
    LineSeries,
    PieChartView,
)
from composeui.webcore.markup import Html
from composeui.webcore.rendertarget import SESSION_QUERY, TAB_QUERY
from composeui.webcore.webrenderer import UnsupportedEventError, WebRenderer, _icon

if TYPE_CHECKING:
    from collections.abc import Mapping

    from composeui.core._views.charts import GridLabel
    from composeui.core.colorscale import ColorScale
    from composeui.core.signal import Signal, SignalNoArgs
    from composeui.core.view import AnySeries, Axis, DrawnSlice, ReferenceLine, Series, Slice
    from composeui.webcore.rendertarget import RenderTarget


class ChartViewLike(ViewLike, Protocol):
    title: str
    x: Axis
    y: Axis
    y2: Axis
    series: list[AnySeries]
    hidden_series: list[str]
    reference_lines: list[ReferenceLine]
    categories: list[str]
    bar_mode: BarMode
    horizontal: bool
    save_image_text: str
    clicked: Signal[float, float]
    range_selected: Signal[float, float]
    series_toggled: Signal[str, bool]
    region: ChartRegion | None
    region_changed: SignalNoArgs
    show_toolbar: bool
    drag_mode: DragMode | None
    zoom_text: str
    pan_text: str
    reset_text: str
    height: int | None


#: the points a line sends at most, about twice a wide chart's pixels: a longer one is
#: thinned to the extremes of each bucket of its points, so its peaks stay. Dots, bars and
#: the points of a line whose x turn back are all sent
CHART_MAX_POINTS: Final = 4000
#: the widest a bucket of points is before it is split, in even shares of the x range, as many as
#: the buckets: over 1, so that a bucket of evenly spaced points, about 1 wide, stays whole
_WIDEST_BUCKET = 1.5


def _json_number(value: float) -> float | None:
    """Get `value` for JSON, which has no NaN or infinity: None, uPlot's gap."""
    return value if math.isfinite(value) else None


def _thin(
    x: list[float], y: list[float], max_points: int, *, x_log: bool = False
) -> tuple[list[float], list[float]]:
    """Keep each bucket's lowest and highest point, and its widest gap, of a long series.

    Its x only increase, or only decrease.
    """
    if len(x) <= max_points:
        return x, y
    # as far along the axis as each is drawn
    places = [math.log10(value) for value in x] if x_log else x
    # a bucket without a gap keeps two points: with few gaps, buckets of three fit. One with gaps
    # keeps five, at most ten, and the wide buckets split into at most as many again
    kept = _kept_points(places, y, _bucket_starts(places, max(1, max_points // 3)))
    for share in (5, 10, 20):
        if len(kept) > max_points:
            kept = _kept_points(places, y, _bucket_starts(places, max(1, max_points // share)))
    return [x[index] for index in kept], [y[index] for index in kept]


def _bucket_starts(places: list[float], count: int) -> list[int]:
    """Get where each bucket of the points starts: `count` equal parts, the wide ones split by x.

    With uneven x, such as a solver's adaptive step, a few points apart can cross most of the
    chart: in one bucket, they would keep only two.
    """
    starts: list[int] = []
    width = (places[-1] - places[0]) / count
    for bucket in range(count):
        start = bucket * len(places) // count
        end = (bucket + 1) * len(places) // count
        starts.append(start)
        if abs(places[end - 1] - places[start]) > _WIDEST_BUCKET * abs(width):
            columns = [(place - places[0]) // width for place in places[start:end]]
            starts += [
                start + index
                for index in range(1, len(columns))
                if columns[index] != columns[index - 1]
            ]
    return starts


def _kept_points(places: list[float], y: list[float], starts: list[int]) -> list[int]:
    """Get the indexes of the points that `_thin` keeps, in order: at most ten a bucket.

    A gap is kept with the points on each side of it, so that it takes its own room. With its
    bucket's extremes alone, it would reach from one to the other: a series with a small gap in
    each bucket would be all gaps. Of the gaps within a bucket, the widest is kept. So are those at
    its two ends: they can go on far past it.
    """
    kept: set[int] = set()
    for start, end in zip(starts, [*starts[1:], len(y)]):
        drawn = [index for index in range(start, end) if math.isfinite(y[index])]
        if len(drawn) == 0:
            kept.update((max(start - 1, 0), start))
            continue
        if drawn[0] == start > 0 and not math.isfinite(y[start - 1]):
            kept.add(start)  # where the gap of the bucket before ends
        kept.add(min(drawn, key=y.__getitem__))
        kept.add(max(drawn, key=y.__getitem__))
        if len(drawn) == end - start:
            continue
        if drawn[0] > start:
            kept.update((max(start - 1, 0), start, drawn[0]))
        if drawn[-1] < end - 1:
            kept.update((drawn[-1], drawn[-1] + 1))
        within = [(before, after) for before, after in zip(drawn, drawn[1:]) if after > before + 1]
        if len(within) > 0:
            before, after = max(within, key=lambda gap: abs(places[gap[1]] - places[gap[0]]))
            kept.update((before, before + 1, after))
    return sorted(kept)


def _chart_points(
    series: Series, categories: list[str], *, x_log: bool, y_log: bool
) -> tuple[list[float], list[float]]:
    """Get the points that the page draws of a series: bars and dots by ascending x.

    A log axis' values it can't show are left out (`ChartView.drawn_points`), and a bar
    series or a histogram gives the bars it draws (`ChartView.bars_of`). Only a line is thinned:
    each dot is a measurement that no other one stands for, and a bar left out would be a hole, or
    leave a stack's other bars without their base.
    """
    if series.is_bars:
        xs, ys = ChartView.bars_of(series, categories, y_log=y_log)
    else:
        xs, ys = ChartView.drawn_points(series, x_log=x_log, y_log=y_log)
    if isinstance(series, LineSeries):
        return _line_points(xs, ys, x_log=x_log)
    points = [(x, y) for x, y in zip(xs, ys) if math.isfinite(x)]
    if not _is_ascending([x for x, _y in points]):
        points.sort(key=lambda point: point[0])
    return [point[0] for point in points], [point[1] for point in points]


def _line_points(
    xs: list[float], ys: list[float], *, x_log: bool
) -> tuple[list[float], list[float]]:
    """Get a line's points in the order that joins them, the data's; a long one is thinned.

    Not one whose x turn back, such as a closed curve: a bucket of its points can hold any part
    of its shape, which its lowest and highest points alone don't give.
    """
    x: list[float] = []
    y: list[float] = []
    for point_x, point_y in zip(xs, ys):
        if math.isfinite(point_x):
            x.append(point_x)
            y.append(point_y)
        elif len(x) > 0:  # no place to draw it at: a gap after the point before it
            x.append(x[-1])
            y.append(math.nan)
    if _is_ascending(x) or _is_ascending(x[::-1]):
        return _thin(x, y, CHART_MAX_POINTS, x_log=x_log)
    return x, y


def _is_ascending(x: list[float]) -> bool:
    return all(before <= after for before, after in zip(x, x[1:]))


#: how precise a time axis' times are, by the format they show in (`ChartView.time_format`)
_TIME_PRECISIONS = {"%Y-%m-%d": "day", "%Y-%m-%d %H:%M": "minute", "%Y-%m-%d %H:%M:%S": "second"}


def _line_spec(series: AnySeries) -> dict[str, Any]:
    """Get how a series' line is drawn: a line's options, the others' none."""
    if isinstance(series, LineSeries):
        return {
            "fill": series.fill,
            # None: the color of its line
            "fill_color": series.fill_color,
            "step": series.step,
            # None: the page's, solid until the series' colors come around again
            "style": None if series.style is None else series.style.name.lower(),
        }
    return {"fill": False, "fill_color": None, "step": False, "style": None}


def _add_y2(spec: dict[str, Any], view: ChartViewLike, lines: list[ReferenceLine]) -> None:
    """Give the chart its second y axis, at the right, and flag `on_y2` what is on it.

    Shown only with something on it.
    """
    spec["y2"] = _axis_spec(view.y2, is_log=view.y2.is_log)
    for series, sent in zip(view.series, spec["series"]):
        if series.on_y2:
            sent["on_y2"] = True
    for line, sent in zip(lines, spec["lines"]):
        if line.is_on_y2:
            sent["on_y2"] = True


def _flag_hidden(spec: dict[str, Any], view: ChartViewLike) -> bool:
    """Flag `hidden` the series that the page doesn't draw; tell whether there is one."""
    has_hidden = False
    for series, sent in zip(view.series, spec["series"]):
        if series.key in view.hidden_series:
            sent["hidden"] = has_hidden = True
    return has_hidden


def _add_histograms(spec: dict[str, Any], view: ChartViewLike) -> None:
    """Give each histogram where its bins end, and those that overlay others their opacity.

    The ends are in the order of the bins sent, each starting at its x.
    """
    for series, sent in zip(view.series, spec["series"]):
        if isinstance(series, HistogramSeries):
            y_log = (view.y2 if series.on_y2 else view.y).is_log
            sent["ends"] = ChartView.bin_ends(series, y_log=y_log)
    for index in ChartView.overlaid(view.series, view.bar_mode):
        spec["series"][index]["opacity"] = OVERLAID_OPACITY


def _add_stacks(spec: dict[str, Any], view: ChartViewLike) -> None:
    """Give each stacked bar series its bars' bases, and each y axis its reach.

    How far the stacks of a y axis reach, which its range takes in: uPlot fits the
    series' own values.
    """
    reach: dict[bool, list[float]] = {}
    for index, bases in ChartView.stack_bases(view.series, view.categories).items():
        series = view.series[index]
        bar_xs, heights = ChartView.bars_of(series, view.categories)
        # by ascending x, as `_chart_points` sends the bars: those at the same x keep their order
        order = sorted(range(len(bar_xs)), key=bar_xs.__getitem__)
        spec["series"][index]["bases"] = [bases[bar] for bar in order]
        reach.setdefault(series.on_y2, []).extend(
            end for base, height in zip(bases, heights) for end in (base, base + height)
        )
    for on_y2, ends in reach.items():
        # no bar drawn: 0, which bars stand on anyway
        spec["y2" if on_y2 else "y"]["stack"] = [min(ends, default=0), max(ends, default=0)]


def _x_spec(view: ChartViewLike, *, is_log: bool) -> dict[str, Any]:
    """Get what the page's script draws the x axis with, e.g. how precise its times are."""
    # an x axis of categories has no bounds: they are its own
    spec = _axis_spec(view.x, is_log=is_log, is_bounded=len(view.categories) == 0)
    if ChartView.is_x_time(view.x, view.categories):
        # which the legend shows at the cursor
        time_format = ChartView.time_format(x for series in view.series for x in series.x)
        spec["time"] = _TIME_PRECISIONS[time_format]
    return spec


def _axis_spec(axis: Axis, *, is_log: bool, is_bounded: bool = True) -> dict[str, Any]:
    """Get what the page's script draws an axis with: its bounds only when it has them."""
    spec: dict[str, Any] = {"label": axis.label, "unit": axis.unit, "log": is_log}
    if is_bounded:
        spec.update(
            (name, bound)
            for name, bound in (("minimum", axis.minimum), ("maximum", axis.maximum))
            if bound is not None
        )
    return spec


def _query_range(query: Mapping[str, str], axis: str) -> tuple[float, float] | None:
    """Get an axis' range from a query's or a form's `x_min` and `x_max` (or `y_...`), if any."""
    low, high = query.get(f"{axis}_min"), query.get(f"{axis}_max")
    if low is None or high is None:
        return None
    bounds = (float(low), float(high))  # a ValueError for text that isn't a number
    if not all(math.isfinite(bound) for bound in bounds):
        msg = f"Cannot draw the {axis} range {bounds}."
        raise ValueError(msg)
    return bounds


class _RegionViewLike(ViewLike, Protocol):
    region: ChartRegion | None
    region_changed: SignalNoArgs
    show_toolbar: bool
    drag_mode: DragMode | None
    zoom_text: str
    pan_text: str
    reset_text: str


_RegionViewT = TypeVar("_RegionViewT", bound=_RegionViewLike)


def _drag_name(mode: DragMode) -> str:
    """Get a drag mode's name in the page, e.g. its icon's."""
    return mode.name.lower()


class _WebRegionRenderer(WebRenderer[_RegionViewT]):
    """A figure whose region the user changes in the page: a chart's, or a heatmap's.

    The page keeps the region that it shows, ahead of the server: it posts each change once
    the user's gesture ends. The number of a region counts those that the app set. The page
    sends its number back: a region that the user changed before the page showed the app's
    last one is dropped, as the app's comes after it.
    """

    def __init__(self, view: _RegionViewT) -> None:
        super().__init__(view)
        self._region_number = 0
        self._refresh_dispatcher["region"] = self._refresh_region
        self._refresh_dispatcher.update(
            dict.fromkeys(
                ("show_toolbar", "drag_mode", "zoom_text", "pan_text", "reset_text"),
                self._mark_dirty,
            )
        )

    def _refresh_region(
        self, view: _RegionViewT, rendered_object: str, value: ChartRegion | None
    ) -> None:
        self._region_number += 1
        self._mark_dirty(view, rendered_object, value)

    @override
    def kept_state(self) -> object | None:
        # the page keeps the user's region of this number, by the widget's id
        return self._region_number, self._view.region

    @override
    def restore_state(self, state: Any) -> None:
        number, region = state
        # one that the app set while the page was freed: the page shows it
        self._region_number = number + (self._view.region is not region)

    def _region_json(self, *, x_log: bool, y_log: bool) -> str:
        """Get the region that the page shows, with its number, as JSON.

        Apart from what the page draws: a region of the same number never moves a chart.
        """
        region = (self._view.region or ChartRegion()).drawn(x_log=x_log, y_log=y_log)
        return json.dumps(
            {"number": self._region_number, "x": region.x, "y": region.y}, separators=(",", ":")
        )

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        if event == "region" and self.is_enabled:
            self._take_region(form)
        elif event == "drag_mode" and self.is_enabled:
            self._take_drag_mode(form)
        else:
            super().dispatch(event, form)

    def _take_drag_mode(self, form: Mapping[str, str]) -> None:
        """Keep what the user made a drag do.

        The answer draws the figure again, though the page showed the mode at the click: an
        answer on its way, drawn before it, would leave the page at the other mode.
        """
        modes = {_drag_name(mode): mode for mode in DragMode}
        mode = modes.get(form.get("mode", ""))
        if mode is None:
            raise UnsupportedEventError(self, "drag_mode")
        self._view.drag_mode = mode

    @property
    def _drag_mode(self) -> DragMode:
        return self._view.drag_mode or DragMode.ZOOM

    def _tools_html(self) -> Markup:
        """Get the buttons that work the plot, before the image's, in the figure's corner.

        The page's script shows a mode, and goes back to all the data, at the click.
        """
        view = self._view
        modes = Markup("").join(
            Html(
                '<button id="{widget_id}-{name}" type="button"'
                ' class="btn btn-ghost btn-xs btn-square join-item{active}"'
                ' aria-label="{text}" title="{text}" aria-pressed="{pressed}"'
                ' data-chart-mode="{name}" hx-post="/_composeui/widget/{widget_id}"'
                ' hx-vals=\'{{"event": "drag_mode", "mode": "{name}"}}\' hx-swap="none"'
                "{disabled}>{icon}</button>"
            ).format(
                widget_id=self.widget_id,
                name=_drag_name(mode),
                active=" btn-active" if mode is self._drag_mode else "",
                text=text,
                pressed="true" if mode is self._drag_mode else "false",
                disabled=Markup("") if self.is_enabled else Markup(" disabled"),
                icon=_icon(_drag_name(mode)),
            )
            for mode, text in ((DragMode.ZOOM, view.zoom_text), (DragMode.PAN, view.pan_text))
        )
        return Html(
            '<div class="join">{modes}</div>'
            '<button id="{widget_id}-reset" type="button"'
            ' class="btn btn-ghost btn-xs btn-square" aria-label="{text}" title="{text}"'
            " data-chart-reset{disabled}>{icon}</button>"
        ).format(
            modes=modes,
            widget_id=self.widget_id,
            text=view.reset_text,
            disabled=Markup("")
            if self.is_enabled and view.region is not None
            else Markup(" disabled"),
            icon=_icon("reset"),
        )

    def _take_region(self, form: Mapping[str, str]) -> None:
        """Keep the region that the user zoomed into or moved to; neither range: all the data."""
        try:
            region = ChartRegion(_query_range(form, "x"), _query_range(form, "y"))
        except ValueError:
            raise UnsupportedEventError(self, "region") from None
        if form.get("number") != str(self._region_number):
            return
        with self.stop_refresh():
            self._view.region = region
        self._view.region_changed.emit()


class WebChartRenderer(_WebRegionRenderer[ChartViewLike]):
    """A chart the page's script draws with uPlot, from the JSON in its `data-chart`.

    The user zooms by dragging across it, flat along one axis or a rectangle, back out with a
    double click, and reads the values at the cursor in its legend. A series' legend entry
    hides or shows it, and posts it: `hidden_series` is what the page shows, after a new
    drawing too. A new `series` list swaps the figure, the page keeping the part shown (see
    `_WebRegionRenderer`). A figure of the same version, only its points or its hidden series
    changed, keeps the uPlot chart, which takes them in place (`data-chart-version`).

    A click on the plot, rather than the end of a drag, posts its point: `clicked` emits
    it. A drag with Shift posts the x range to `range_selected` and keeps the zoom.
    Its corner downloads its image as a report's figure, in the format picked beside.
    Matplotlib draws it from the view's data at the user's zoom (see `image`), the same
    file as Qt saves. Without matplotlib, the page draws a PNG of what it shows instead.
    """

    _role = "chart"
    is_labelable = False

    def __init__(self, view: ChartViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            dict.fromkeys(
                (
                    "title",
                    "x",
                    "y",
                    "y2",
                    "series",
                    "hidden_series",
                    "reference_lines",
                    "categories",
                    "bar_mode",
                    "horizontal",
                    "save_image_text",
                    "height",
                ),
                self._mark_dirty,
            )
        )

    def chart_json(self) -> str:
        """Get what the page's script draws, as JSON."""
        return self._chart_parts()[0]

    def _chart_parts(self) -> tuple[str, str]:
        """Get what the page's script draws, as JSON, and the version of most of it.

        Of all but its points and which series are hidden: a chart of the same version takes
        these in place (see `charts.js`).
        """
        view = self._view
        x_log = ChartView.is_x_log(view.x, view.categories, view.series)
        slots = ChartView.bar_slots(view.series, view.categories, view.bar_mode)
        lines = ChartView.drawn_lines(
            view.reference_lines, x_log=x_log, y_log=view.y.is_log, y2_log=view.y2.is_log
        )
        spec: dict[str, Any] = {
            "title": view.title,
            "x": _x_spec(view, is_log=x_log),
            "y": _axis_spec(view.y, is_log=view.y.is_log),
            "series": [
                {
                    "name": series.name,
                    "key": series.key,
                    "kind": series.kind.name.lower(),
                    # None: the theme's
                    "color": series.color,
                    **_line_spec(series),
                    # its hovered values shown as integers, e.g. counts
                    "whole": ChartView.is_whole(series.y),
                }
                for series in view.series
            ],
            "lines": [
                # a color of None: the theme's text
                {
                    "value": line.value,
                    "label": line.label,
                    "vertical": line.vertical,
                    "color": line.color,
                    "style": line.style.name.lower(),
                }
                for line in lines
            ],
        }
        if ChartView.has_y2(view.series, view.reference_lines):
            _add_y2(spec, view, lines)
        # a bar in its group, by its middle's offset from its x, and its width
        for index, (offset, width) in slots.items():
            spec["series"][index].update({"offset": offset, "width": width})
        if len(slots) > 0:
            # the room between two bars' x: half of it past the first and the last
            spec["bar_step"] = ChartView.bar_step(view.series, view.categories)
        if len(view.categories) > 0:
            spec["categories"] = view.categories
        if view.horizontal:
            # the x down the left side, the y along the bottom
            spec["horizontal"] = True
        points = [
            _chart_points(
                series,
                view.categories,
                x_log=x_log,
                y_log=(view.y2 if series.on_y2 else view.y).is_log,
            )
            for series in view.series
        ]
        if view.bar_mode is BarMode.STACKED:
            _add_stacks(spec, view)
        _add_histograms(spec, view)
        shared_x = points[0][0] if len(points) > 0 else []
        # the page orders the x of a line that aren't ascending
        if len(points) > 0 and _is_ascending(shared_x) and all(x == shared_x for x, _y in points):
            # uPlot's own columns: the x shared, then each series' y
            data_key = "data"
            data: list[Any] = [
                shared_x,
                *([_json_number(v) for v in y] for _x, y in points),
            ]
        else:
            # each series by its own x, joined in the browser
            data_key = "pairs"
            data = [[x, [_json_number(v) for v in y]] for x, y in points]
        # stacked bars are drawn again when their points change: nearly each change moves their
        # bases or how far they reach, which the page reads once
        is_stacked = any("bases" in sent for sent in spec["series"])
        if is_stacked:
            spec[data_key] = data
        shape = json.dumps(spec, allow_nan=False, separators=(",", ":"))
        version = hashlib.sha256(shape.encode()).hexdigest()[:16]
        has_hidden = _flag_hidden(spec, view)
        if is_stacked and not has_hidden:
            return shape, version
        spec[data_key] = data
        return json.dumps(spec, allow_nan=False, separators=(",", ":")), version

    def _description(self) -> str:
        """Describe the chart to a screen reader, which can't read its canvas."""
        view = self._view
        names = ", ".join(
            series.name for series in view.series if series.key not in view.hidden_series
        )
        if len(view.categories) > 0:
            x_label, link = ", ".join(view.categories), "for"
        else:
            x_label, link = view.x.label, "against"
        description = f"{names} {link} {x_label}" if names and x_label else names or x_label
        labels = ", ".join(line.label for line in view.reference_lines if line.label)
        description = (
            f"{description}; {labels}" if description and labels else description or labels
        )
        return f"{view.title}: {description}" if view.title and description else view.title

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        if event == "range" and self.is_enabled:
            try:
                low, high = float(form["low"]), float(form["high"])
            except (KeyError, ValueError):
                raise UnsupportedEventError(self, event) from None
            if not (math.isfinite(low) and math.isfinite(high) and low < high):
                raise UnsupportedEventError(self, event)
            self._view.range_selected.emit(low, high)
            return
        if event == "series" and self.is_enabled:
            self._toggle_series(form)
            return
        # a click on the plot (see `charts.js`), at a point in the axes' values
        if event != "click" or not self.is_enabled:
            super().dispatch(event, form)
            return
        try:
            x, y = float(form.get("x", "")), float(form.get("y", ""))
        except ValueError:
            raise UnsupportedEventError(self, event) from None
        if not (math.isfinite(x) and math.isfinite(y)):
            super().dispatch(event, form)
        self._view.clicked.emit(x, y)

    def _toggle_series(self, form: Mapping[str, str]) -> None:
        """Hide or show the series that a click in the legend did: several, with Ctrl held.

        The figure is then swapped with what the view holds: an older one, swapped in after
        the click, would show the series as they were.
        """
        try:
            posted = read_json(form.get("hidden", ""))
        except ValueError:
            posted = None
        if not isinstance(posted, dict) or not all(
            isinstance(is_hidden, bool) for is_hidden in posted.values()
        ):
            raise UnsupportedEventError(self, "series")
        self._mark_dirty(self._view, self.widget_id, self._view.hidden_series)
        # not a series that a stale page still shows
        keys = {series.key for series in self._view.series}
        hidden = self._view.hidden_series
        changes = {
            key: is_hidden
            for key, is_hidden in posted.items()
            if key in keys and is_hidden != (key in hidden)
        }
        self._view.hidden_series = [
            *(key for key in hidden if key not in changes),
            *(key for key, is_hidden in changes.items() if is_hidden),
        ]
        for key, is_hidden in changes.items():
            self._view.series_toggled.emit(key, is_hidden)

    def image(self, image_format: str, query: Mapping[str, str]) -> tuple[str, bytes]:
        """Draw the chart's image, e.g. at the zoom in `query` (`x_min`, `x_max`...).

        Returns the file's name and content; raises `ValueError` for a format or a
        range it can't draw, and `ImportError` without matplotlib.
        """
        view = self._view
        assert isinstance(view, ChartView)  # the chart renderer's only view
        options = chartimage.ImageOptions(
            x_range=_query_range(query, "x"),
            y_range=_query_range(query, "y"),
            y2_range=_query_range(query, "y2"),
        )
        content = chartimage.chart_image_bytes(view, image_format, options)
        return chartimage.image_name(view.title, image_format.lower()), content

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        view = self._view
        spec, version = self._chart_parts()
        return _figure_html(
            self._root_attributes(oob=oob),
            view.title,
            (self._tools_html() + self._save_image_html() if view.show_toolbar else Markup())
            + self._enlarge_html(),
            self.widget_id,
            spec,
            self._description(),
            view.height,
            self._region_json(
                x_log=ChartView.is_x_log(view.x, view.categories, view.series),
                y_log=view.y.is_log,
            ),
            _drag_name(self._drag_mode),
            version=version,
            is_enabled=self.is_enabled,
        )

    def _save_image_html(self) -> Markup:
        """Get the image's download, in a format picked beside it."""
        text = self._view.save_image_text
        if not chartimage.is_available():
            # no matplotlib: the page draws what it shows, as a PNG
            name = chartimage.image_name(self._view.title, "png")
            return Html(
                '<button type="button" class="btn btn-ghost btn-xs btn-square"'
                ' aria-label="{text} (PNG)" title="{text} (PNG)" data-chart-png="{name}">'
                "{icon}</button>"
            ).format(name=name, text=text, icon=_icon("save"))
        return _image_download_html(self._resource_url(_image_path(self.widget_id)), text)


def _figure_caption(title: str) -> Markup:
    """Get a figure's title, in the middle of its row; an empty span without one."""
    if title == "":
        return Markup('<span class="flex-1"></span>')
    return Html(
        '<figcaption class="min-w-0 flex-1 text-center font-semibold">{}</figcaption>'
    ).format(title)


def _image_path(widget_id: str) -> str:
    """Get the address of a figure's image in its first format, PDF."""
    return f"/_composeui/widget/{widget_id}/image?format=pdf"


def _image_download_html(url: str, text: str) -> Markup:
    """Get the download of a figure's image that matplotlib draws, in a format picked beside it.

    `url` is its address in its first format (`_image_path`), which the page's script
    changes with the format and the zoom.
    """
    options = Markup("").join(
        Html('<option value="{}">{}</option>').format(image_format, image_format.upper())
        for image_format in ("pdf", "svg", "png")
    )
    # a plain link: htmx can't start a download. The page's script adds the zoom
    return Html(
        '<div class="join">'
        '<select class="select select-xs join-item w-auto" aria-label="Image format"'
        " data-chart-format>{options}</select>"
        '<a class="btn btn-ghost btn-xs btn-square join-item" data-chart-image download'
        ' href="{url}" aria-label="{text}" title="{text}">{icon}</a></div>'
    ).format(options=options, url=url, text=text, icon=_icon("save"))


def _figure_html(  # noqa: PLR0913 (the parts of a figure, each by its name)
    root_attributes: Markup,
    title: str,
    corner: Markup,
    widget_id: str,
    spec: str,
    description: str,
    height: int | None,
    region: str,
    drag: str,
    under: Markup = Markup(),  # noqa: B008 (an immutable, empty Markup)
    version: str | None = None,
    *,
    is_enabled: bool = True,
) -> Markup:
    """Get a figure that the page's script draws from `spec`, its title and `corner` over it.

    The plot is `height` pixels tall, or the page's own height, and shows `region`, unless the
    user changed it since (see `_WebRegionRenderer`); `under` goes under it. A plot of the
    `version` shown takes the new points in place; without one, it is drawn again. `drag`
    is what a drag does. A plot that isn't `is_enabled` takes no gesture, as on Qt, nor its
    legend a click.
    """
    # the corner's controls at the end of the row, the title in the middle of the rest
    caption = _figure_caption(title)
    if height is None:
        height_attributes = Markup(' class="h-72 w-full"')
    else:
        height_attributes = Html(' class="w-full" style="height: {}px"').format(int(height))
    if version is not None:
        height_attributes += Html(' data-chart-version="{}"').format(version)
    if not is_enabled:
        height_attributes += Markup(" data-chart-disabled")
    return Html(
        # a column: a card's figures are rows of images otherwise (daisyUI's `card`)
        '<figure {root_attributes} class="flex w-full flex-col gap-2">'
        '<div class="flex w-full items-center gap-1">{caption}{corner}</div>'
        '<div id="{widget_id}-plot" data-chart="{spec}" data-chart-region="{region}"'
        ' data-chart-drag="{drag}" data-enlarge-body'
        ' role="img" aria-label="{description}"'
        "{height_attributes}></div>{under}</figure>"
    ).format(
        root_attributes=root_attributes,
        caption=caption,
        corner=corner,
        widget_id=widget_id,
        spec=spec,
        region=region,
        drag=drag,
        description=description,
        height_attributes=height_attributes,
        under=under,
    )


class PieChartViewLike(ViewLike, Protocol):
    title: str
    slices: list[Slice]
    max_slices: int | None
    other_text: str
    hole: float
    show_toolbar: bool
    save_image_text: str
    height: int | None


#: how many colors the slices take in turn: the series' of `charts.js`
_SLICE_COLORS: Final = len(SERIES_COLORS[False])
#: the rest's color: a gray between the theme's text and its background
_REST_FILL: Final = "color-mix(in oklab, var(--color-base-content) 35%, var(--color-base-100))"
#: the pie's side without a height of the view's: Tailwind's h-72
_PIE_SIDE: Final = "18rem"


class WebPieChartRenderer(WebRenderer[PieChartViewLike]):
    """A pie chart drawn by the server, an SVG of its slices, its legend beside it.

    The page runs no script for it: each slice names its value and share in a `<title>`,
    which the browser shows on hover. The slices take the theme's colors, from its CSS
    variables, in the order of the series of `charts.js`. Its corner downloads its image
    as a report's figure, the same file as Qt saves, only with matplotlib: a form that
    gets the image in the format picked.
    """

    _role = "pie_chart"
    is_labelable = False

    def __init__(self, view: PieChartViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            dict.fromkeys(
                (
                    "title",
                    "slices",
                    "max_slices",
                    "other_text",
                    "hole",
                    "show_toolbar",
                    "save_image_text",
                    "height",
                ),
                self._mark_dirty,
            )
        )

    def _drawn(self) -> list[DrawnSlice]:
        view = self._view
        return PieChartView.drawn_slices(view.slices, view.max_slices, view.other_text)

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        view = self._view
        drawn = self._drawn()
        side = _PIE_SIDE if view.height is None else f"{int(view.height)}px"
        save_image_html = (
            _image_form_html(self.widget_id, view.save_image_text, self._target)
            if view.show_toolbar and chartimage.is_available()
            else Markup()
        )
        return Html(
            '<figure {root_attributes} class="flex w-full flex-col gap-2">'
            '<div class="flex w-full items-center gap-2">{caption}{save_image_html}{enlarge}</div>'
            '<div class="flex w-full flex-wrap items-center justify-center gap-4"'
            " data-enlarge-body>"
            '<svg viewBox="-1.01 -1.01 2.02 2.02" role="img" aria-label="{description}"'
            ' style="width: {side}; height: {side}; max-width: 100%">{paths}</svg>'
            '<ul class="flex flex-col gap-1 text-sm">{legend}</ul></div></figure>'
        ).format(
            root_attributes=self._root_attributes(oob=oob),
            caption=_figure_caption(view.title),
            save_image_html=save_image_html,
            enlarge=self._enlarge_html(),
            description=self._description(drawn),
            side=side,
            paths=Markup("").join(
                Html(
                    '<path d="{d}" style="fill: {fill}; stroke: var(--color-base-100);'
                    ' stroke-width: 0.01"><title>{name}: {text}</title></path>'
                ).format(
                    d=_slice_path(part, view.hole),
                    fill=_slice_fill(part),
                    name=part.name,
                    text=part.text,
                )
                for part in drawn
            ),
            legend=Markup("").join(
                Html(
                    '<li class="flex items-center gap-2">'
                    '<span class="size-3 shrink-0 rounded-sm" style="background: {fill}"></span>'
                    "<span>{name}: {text}</span></li>"
                ).format(fill=_slice_fill(part), name=part.name, text=part.text)
                for part in drawn
            ),
        )

    def _description(self, drawn: list[DrawnSlice]) -> str:
        """Describe the pie to a screen reader: its title, then each slice's share."""
        shares = ", ".join(f"{part.name} {part.text}" for part in drawn)
        title = self._view.title
        return f"{title}: {shares}" if title and shares else title or shares

    def image(self, image_format: str, _query: Mapping[str, str]) -> tuple[str, bytes]:
        """Draw the pie's image; a pie has no zoom. See `WebChartRenderer.image`."""
        view = self._view
        assert isinstance(view, PieChartView)  # the pie renderer's only view
        content = chartimage.chart_image_bytes(view, image_format)
        return chartimage.image_name(view.title, image_format.lower()), content


def _image_form_html(widget_id: str, text: str, target: RenderTarget | None) -> Markup:
    """Get the form downloading a pie's image, in the format picked in it.

    A form that gets the image's address: the browser downloads it with no script, which
    a page of pies alone doesn't load (see `charts.js`). The route only reads.
    """
    options = Markup("").join(
        Html('<option value="{}">{}</option>').format(image_format, image_format.upper())
        for image_format in ("pdf", "svg", "png")
    )
    return Html(
        '<form class="join" method="get" action="/_composeui/widget/{widget_id}/image">'
        '<select class="select select-xs join-item w-auto" name="format"'
        ' aria-label="Image format">{options}</select>'
        "{session}{tab}"
        '<button type="submit" class="btn btn-ghost btn-xs btn-square join-item"'
        ' aria-label="{text}" title="{text}">{icon}</button></form>'
    ).format(
        widget_id=widget_id,
        options=options,
        # a form's get takes its fields, not its action's query: the page's session
        # (`RenderTarget.resource_url`), and its tab's
        session=Markup("")
        if target is None
        else Html('<input type="hidden" name="{}" value="{}">').format(
            SESSION_QUERY, target.page_tag
        ),
        tab=Markup("")
        if target is None or target.tab is None
        else Html('<input type="hidden" name="{}" value="{}">').format(TAB_QUERY, target.tab),
        text=text,
        icon=_icon("save"),
    )


def _slice_fill(part: DrawnSlice) -> str:
    """Get a slice's color: the app's, checked as #rrggbb, or the theme's."""
    if part.color is not None:
        return part.color
    if part.is_rest:
        return _REST_FILL
    return f"var(--cui-series-{part.index % _SLICE_COLORS})"


def _pie_point(turn: float, radius: float) -> str:
    """Get the point at a part of a turn, clockwise from the top, in the SVG's y down."""
    angle = 2 * math.pi * turn
    # rounded first: + 0.0 turns a -0.0 into 0, e.g. the cosine at a quarter turn
    x, y = (
        round(value, 5) + 0.0 for value in (radius * math.sin(angle), -radius * math.cos(angle))
    )
    return f"{x:.5f} {y:.5f}"


def _slice_path(part: DrawnSlice, hole: float) -> str:
    """Get a slice's outline, its arcs in two halves: a whole turn, alone, has two too."""
    middle = (part.start + part.end) / 2
    outer = (
        f"M {_pie_point(part.start, 1)} A 1 1 0 0 1 {_pie_point(middle, 1)}"
        f" A 1 1 0 0 1 {_pie_point(part.end, 1)}"
    )
    if hole == 0:
        return f"{outer} L 0 0 Z"
    radius = f"{hole:.5g} {hole:.5g}"  # as many digits as the points have, at most
    return (
        f"{outer} L {_pie_point(part.end, hole)} A {radius} 0 0 0 {_pie_point(middle, hole)}"
        f" A {radius} 0 0 0 {_pie_point(part.start, hole)} Z"
    )


class HeatmapViewLike(ViewLike, Protocol):
    title: str
    x: Axis
    y: Axis
    grid: HeatmapGrid
    color_scale: ColorScale
    legend_title: str
    show_values: bool
    value_format: str
    value_color: str | None
    save_image_text: str
    clicked: Signal[int, int]
    region: ChartRegion | None
    region_changed: SignalNoArgs
    show_toolbar: bool
    drag_mode: DragMode | None
    zoom_text: str
    pan_text: str
    reset_text: str
    height: int | None


def _labels_spec(labels: tuple[GridLabel, ...], edges: list[float]) -> dict[str, Any]:
    """Get what the page's script places a grid's columns or rows with.

    Their cells' edges, their labels' texts, and for names, that the axis names them.
    """
    spec: dict[str, Any] = {
        "edges": edges,
        "texts": [HeatmapGrid.label_text(label) for label in labels],
    }
    if any(isinstance(label, str) for label in labels):
        spec["named"] = True
    return spec


class WebHeatmapRenderer(_WebRegionRenderer[HeatmapViewLike]):
    """A heatmap the page's script draws with uPlot, from the JSON in its `data-chart`.

    The server gives each cell its color, its value's text and the color of that text
    (`HeatmapView.cell_colors`): the script paints rectangles and writes the texts that fit.
    The user zooms by dragging across it, back out with a double click, and reads the
    hovered cell's labels and value in the legend under it. A click posts its point, and
    `clicked` emits the cell under it. The scale's legend is HTML under the plot (see
    `color_legend_html`). With matplotlib, its corner downloads its image, at the user's
    zoom, as `WebChartRenderer`'s does.
    """

    _role = "heatmap"
    is_labelable = False

    def __init__(self, view: HeatmapViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            dict.fromkeys(
                (
                    "title",
                    "x",
                    "y",
                    "grid",
                    "color_scale",
                    "legend_title",
                    "show_values",
                    "value_format",
                    "value_color",
                    "save_image_text",
                    "height",
                ),
                self._mark_dirty,
            )
        )

    def heatmap_json(self) -> str:
        """Get what the page's script draws, as JSON."""
        view = self._view
        grid = view.grid
        colors = HeatmapView.cell_colors(grid, view.color_scale)
        spec: dict[str, Any] = {
            "heatmap": True,
            "title": view.title,
            "x": _axis_spec(view.x, is_log=False),
            "y": _axis_spec(view.y, is_log=False),
            "columns": _labels_spec(grid.columns, grid.column_edges()),
            "rows": _labels_spec(grid.rows, grid.row_edges()),
            # what the legend shows at the cursor, each after its title, if any
            "titles": [view.x.label, view.y.label, view.legend_title],
            "colors": colors,
            "texts": [
                [HeatmapView.value_text(value, view.value_format) for value in row]
                for row in grid.values
            ],
        }
        if view.show_values:
            spec["inks"] = [
                [
                    None if color is None else HeatmapView.value_ink(color, view.value_color)
                    for color in row
                ]
                for row in colors
            ]
        return json.dumps(spec, allow_nan=False, separators=(",", ":"))

    def _description(self) -> str:
        """Describe the heatmap to a screen reader, which can't read its canvas."""
        view = self._view
        parts = [view.legend_title, view.y.label, view.x.label]
        described = " by ".join(part for part in parts if part != "")
        return ": ".join(part for part in (view.title, described) if part != "")

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        # a click on the plot (see `charts.js`), at a point in the axes' values
        if event != "click" or not self.is_enabled:
            super().dispatch(event, form)
            return
        try:
            x, y = float(form.get("x", "")), float(form.get("y", ""))
        except ValueError:
            raise UnsupportedEventError(self, event) from None
        if not (math.isfinite(x) and math.isfinite(y)):
            super().dispatch(event, form)
        cell = self._view.grid.cell_at(x, y)
        if cell is not None:  # else between the cells' edges and the plot's
            self._view.clicked.emit(*cell)

    def image(self, image_format: str, query: Mapping[str, str]) -> tuple[str, bytes]:
        """Draw the heatmap's image, e.g. at the zoom in `query` (`x_min`, `x_max`...).

        Returns the file's name and content; raises `ValueError` for a format or a
        range it can't draw, and `ImportError` without matplotlib.
        """
        view = self._view
        assert isinstance(view, HeatmapView)  # the heatmap renderer's only view
        options = chartimage.ImageOptions(
            x_range=_query_range(query, "x"), y_range=_query_range(query, "y")
        )
        content = chartimage.chart_image_bytes(view, image_format, options)
        return chartimage.image_name(view.title, image_format.lower()), content

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        view = self._view
        span = HeatmapView.color_range(view.grid, view.color_scale)
        legend = Html('<div class="flex w-full flex-col gap-1">{}</div>').format(
            color_legend_html(view.color_scale, view.legend_title, *(span or (None, None)))
        )
        corner = self._tools_html() if view.show_toolbar else Markup()
        # matplotlib draws the image: no download without it
        if view.show_toolbar and chartimage.is_available():
            corner += _image_download_html(
                self._resource_url(_image_path(self.widget_id)), view.save_image_text
            )
        return _figure_html(
            self._root_attributes(oob=oob),
            view.title,
            corner + self._enlarge_html(),
            self.widget_id,
            self.heatmap_json(),
            self._description(),
            view.height,
            self._region_json(x_log=False, y_log=False),
            _drag_name(self._drag_mode),
            legend,
            is_enabled=self.is_enabled,
        )


class ColorLegendViewLike(ViewLike, Protocol):
    scale: ColorScale
    title: str
    low: float | None
    high: float | None
    value_format: str


class WebColorLegendRenderer(WebRenderer[ColorLegendViewLike]):
    """A bar of the scale's colors, a CSS gradient, its ticks' texts under it.

    The colors are the scale's, checked as #rrggbb, in the bar's inline style, which the
    page's policy allows (`style-src-attr`). Screen readers read the bar as an image named
    by the title and the range of the ticks.
    """

    _role = "color_legend"

    def __init__(self, view: ColorLegendViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            dict.fromkeys(("scale", "title", "low", "high", "value_format"), self._mark_dirty)
        )

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        view = self._view
        return Html('<div {root_attributes} class="flex flex-col gap-1">{legend}</div>').format(
            root_attributes=self._root_attributes(oob=oob),
            legend=color_legend_html(
                view.scale, view.title, view.low, view.high, view.value_format
            ),
        )


def color_legend_html(
    scale: ColorScale,
    title: str,
    low: float | None,
    high: float | None,
    value_format: str = "",
) -> Markup:
    """Get a scale's legend: its title, a bar of its colors, its ticks from `low` to `high`.

    The ticks are written in `value_format`, or with the digits that tell them apart.

    The caller puts them in an element of class ``flex flex-col gap-1``.
    """
    marks = ColorLegendView.marks(scale, low, high, value_format)
    title_html = (
        Html('<div class="text-sm font-semibold">{}</div>').format(title)
        if title != ""
        else Markup()
    )
    ticks = Markup("").join(
        Html(
            '<span class="absolute -translate-x-1/2 whitespace-nowrap" style="left: {}%">{}</span>'
        ).format(f"{position * 100:.3f}", text)
        for position, text in marks
    )
    # inset by half the widest tick's text: the end ticks, centered on the ends, stay inside
    inset = max((len(text) for _, text in marks), default=0) / 2
    return Html(
        "{title}"
        '<div class="flex flex-col gap-1 text-xs" style="padding-inline: {inset}ch">'
        '<div class="h-4 w-full rounded-sm" role="img" aria-label="{label}" data-color-bar'
        ' style="background: linear-gradient(to right, {colors})"></div>'
        '<div class="relative h-5">{ticks}</div></div>'
    ).format(
        title=title_html,
        inset=f"{inset:.1f}",
        label=", ".join(part for part in (title, _range_text(marks)) if part != ""),
        colors=", ".join(f"{color} {place * 100:.6g}%" for place, color in scale.stops()),
        ticks=ticks,
    )


def _range_text(marks: list[tuple[float, str]]) -> str:
    """Get the range the ticks span, e.g. "0 to 10"; empty without ticks."""
    return "" if len(marks) == 0 else f"{marks[0][1]} to {marks[-1][1]}"
