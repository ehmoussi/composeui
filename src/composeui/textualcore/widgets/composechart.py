from __future__ import annotations

import contextlib
import math
from typing import TYPE_CHECKING, Any, Protocol, cast

import attrs
from textual.color import Color
from textual_plotext import PlotextPlot
from typing_extensions import assert_never, override

from composeui.core.backend import series_color
from composeui.core.chartcolors import is_dashed
from composeui.core.view import (
    Axis,
    BarMode,
    BarSeries,
    ChartRegion,
    ChartView,
    HistogramSeries,
    LineSeries,
    LineStyle,
    ScatterSeries,
)
from composeui.textualcore.widgets.composechartfill import use_quick_fill
from composeui.textualcore.widgets.composechartimage import ImageSaving
from composeui.textualcore.widgets.composeenlarge import Enlargeable

if TYPE_CHECKING:
    from collections.abc import Iterable

    from textual.app import RenderResult

    class _PlotDefaults(Protocol):
        xside: list[str]
        yside: list[str]
        #: plotext's scales: linear, then log
        xscale: list[str]
        yscale: list[str]

    class _PlotMonitor(Protocol):
        default: _PlotDefaults
        #: each signal's values, and the side of its axis
        x: list[list[Any]]
        y: list[list[Any]]
        xside: list[str]
        yside: list[str]
        #: by the axis' side: the lines across it, the scale, the limits and the ticks given
        vcoord: list[list[float]]
        hcoord: list[list[float]]
        xscale: list[str]
        yscale: list[str]
        xlim: list[list[float | None]]
        ylim: list[list[float | None]]
        xticks: list[list[float] | None]
        yticks: list[list[float] | None]

    class _PlotFigure(Protocol):
        _active: _PlotFigure
        monitor: _PlotMonitor

    from composeui.core.view import AnySeries, ReferenceLine, Series


use_quick_fill()

#: the columns that a time axis' label takes, with room around it
_TIME_LABEL_WIDTH = 18

#: the rows that each tick of a y axis takes, and the columns between two ticks' texts along x
_ROWS_PER_TICK, _TICK_GAP = 2.5, 3

#: plotext's name of a y axis' side, by whether it is the second y axis
_SIDES = {False: "left", True: "right"}


def _ticks_along(
    shown: tuple[float, float], width: int, *, is_log: bool
) -> tuple[list[float], list[str]]:
    """Get the most ticks of an x axis whose texts fill at most half its width, 2 at least."""

    def with_texts(count: int) -> tuple[list[float], list[str]]:
        ticks = ChartView.number_ticks(*shown, count, is_log=is_log)
        return ticks, ChartView.number_texts(ticks, is_log=is_log)

    counts = range(max(width // _TICK_GAP // 2, 2), 2, -1)
    # half: plotext's own spacing, and room between the texts
    fitting = (
        (ticks, texts)
        for ticks, texts in map(with_texts, counts)
        if sum(len(text) + _TICK_GAP for text in texts) <= width // 2
    )
    return next(fitting, with_texts(2))


def _on_side(signals: list[list[Any]], sides: list[str], side: str) -> list[Any]:
    """Get the values of plotext's signals on an axis' side."""
    return [
        value for signal, values in enumerate(signals) if sides[signal] == side for value in values
    ]


def _plotted_range(
    values: list[Any], limits: list[float | None], *, is_log: bool
) -> tuple[float, float] | None:
    """Get the range that plotext shows on an axis, as values, not their logs.

    At the axis' limits, which plotext takes as logs on a log axis, else as plotext fits these
    values: from the lowest to the highest, around a lone value. None without any.
    """
    numbers = [value for value in values if isinstance(value, (int, float))]
    scaled = [
        math.log10(value) if is_log else value
        for value in numbers
        if math.isfinite(value) and (value > 0 or not is_log)
    ]
    if len(scaled) == 0 and None in limits:
        return None
    low, high = min(scaled, default=0.0), max(scaled, default=0.0)
    if low == high:
        # plotext's, which it gives from the larger for a value under 0
        low, high = sorted((0.5 * low, 1.5 * low)) if low != 0 else (-1.0, 1.0)
    low, high = (fit if limit is None else limit for limit, fit in zip(limits, (low, high)))
    return (10.0**low, 10.0**high) if is_log else (low, high)


def _area_points(xs: list[float], ys: list[float]) -> tuple[list[float], list[float]]:
    """Get the points of the area under a line: each gap at the x of the point before it.

    plotext fills at a gap too, a dot at the level it fills to: at that x, the area covers it.
    """
    area_xs: list[float] = []
    area_ys: list[float] = []
    last_x: float | None = None
    for x, y in zip(xs, ys):
        if math.isfinite(y):
            last_x = x
        if last_x is not None:  # a gap before the first point has none under it
            area_xs.append(last_x)
            area_ys.append(y)
    return area_xs, area_ys


class ComposeChart(ImageSaving, Enlargeable, PlotextPlot):
    """A chart drawn with plotext's characters: no zoom or hover in a terminal.

    With the `report` extra, its key `s` asks where to save its image, which
    `image_path_chosen` emits.
    """

    DEFAULT_CSS = """
    ComposeChart {
        height: 20;
        min-height: 10;
    }
    """

    def __init__(self) -> None:
        super().__init__()
        self.chart_title = ""
        self.x = Axis()
        self.y = Axis()
        self.y2 = Axis()
        self.series: list[AnySeries] = []
        #: the keys of the series not drawn
        self.hidden_series: list[str] = []
        self.reference_lines: list[ReferenceLine] = []
        self.categories: list[str] = []
        self.bar_mode = BarMode.GROUPED
        #: whether the bars lie along the bottom axis, which then shows `y`, and the left
        #: one `x`, its first category at the top
        self.horizontal = False
        #: the series that the legend leaves out, by index (see `render`)
        self._unnamed: set[int] = set()
        #: the one series to draw, None for all of them
        self._alone: int | None = None
        #: the part that the app shows, None for all the data
        self.chart_region: ChartRegion | None = None

    @override
    def render(self) -> RenderResult:
        # the figure afresh at each render, from the attributes: building a figure with a
        # log scale takes the log of its data in place, so building it twice would take
        # the log of the logs. In the theme's colors too, its series' stepped for it
        self._unnamed = set()
        self._fill_figure()
        # plotext can't name a series that the axes' bounds leave out: it raises as it looks
        # for the color of a cell drawn. Such a series has no name then, as one without data
        with contextlib.suppress(IndexError):
            return super().render()
        self._unnamed = {index for index in range(len(self.series)) if not self._shows(index)}
        self._fill_figure()
        return super().render()

    def _shows(self, index: int) -> bool:
        """Tell whether a series draws a cell: plotext raises for one named that doesn't."""
        self._alone = index
        self._fill_figure()
        try:
            super().render()
        except IndexError:
            return False
        finally:
            self._alone = None
        return True

    def _drawn_series(self) -> list[tuple[int, AnySeries]]:
        """Get the series to draw, each with its index."""
        return [
            (index, curve)
            for index, curve in enumerate(self.series)
            if (self._alone is None or index == self._alone) and not self._is_left_out(curve)
        ]

    def _label(self, index: int) -> str | None:
        """Get a series' name in the legend, None to leave it out."""
        return None if index in self._unnamed else self.series[index].name

    def _marker(self, index: int) -> str:
        """Get what draws a line or dots, in the plot and in the legend.

        Past the palette, around again in larger dots: a terminal has no dashes. A line that
        the app wants solid keeps the fine ones.
        """
        curve = self.series[index]
        is_solid = isinstance(curve, LineSeries) and curve.style is LineStyle.SOLID
        return "•" if is_dashed(index) and not is_solid else "braille"

    def _fill_figure(self) -> None:
        """Give plotext the chart's title, labels and series: the bars, then what is over them."""
        plt = self.plt
        plt.clear_figure()
        plt.title(self.chart_title)
        is_dark = self.app.current_theme.dark if self.is_mounted else False
        colors = [
            Color.parse(curve.color or series_color(index, is_dark=is_dark)).rgb
            for index, curve in enumerate(self.series)
        ]
        if self.horizontal:
            self._fill_horizontal_figure(colors)
            return
        plt.xlabel(self.x.label)
        plt.ylabel(self.y.label)
        has_y2 = ChartView.has_y2(self.series, self.reference_lines)
        if has_y2:
            # plotext labels a side, as its stub doesn't say
            plt.ylabel(self.y2.label, yside="right")  # type: ignore[call-arg]
        # a log scale only on an axis with values: plotext fails to draw the ticks of one
        # without any, e.g. an empty chart's
        lines = self._drawn_lines()
        xs, _ys = self._extent(on_y2=False)
        xs += [line.value + self._offset for line in lines if line.vertical]
        x_log = self._x_log and len(xs) > 0
        if x_log:
            plt.xscale("log")
        # an x axis of categories has no bounds: `_plot_bars` gives it their own range after
        x_limits = self._limits(self.x, xs, is_log=x_log)
        if x_limits is not None:
            plt.xlim(*x_limits)
        if ChartView.is_x_time(self.x, self.categories) and len(xs) > 0:
            # plotext takes dates as text: the ticks at round times, as many as fit
            shown = self._shown_xs(xs)
            ticks, labels = ChartView.time_ticks(
                min(shown), max(shown), self.size.width // _TIME_LABEL_WIDTH
            )
            plt.xticks(ticks, labels)
        for on_y2 in (False, True):
            axis, ys = self._y_shown(on_y2=on_y2), self._y_values(lines, on_y2=on_y2)
            y_log = axis.is_log and len(ys) > 0
            if y_log:
                plt.yscale("log", yside=_SIDES[on_y2])
            y_limits = self._limits(axis, ys, is_log=y_log)
            if y_limits is not None:
                # plotext bounds a side, which its stub types as a number
                plt.ylim(*y_limits, yside=_SIDES[on_y2])  # type: ignore[arg-type]
        self._plot_bars(colors)
        self._plot_histograms(colors)
        self._plot_curves(colors)
        self._plot_reference_lines()
        self._show_x_region(is_log=x_log)
        self._number_ticks()

    def _fill_horizontal_figure(self, colors: list[tuple[int, int, int]]) -> None:
        """Give plotext the bars along its x axis, which shows `y`, and their lines.

        A horizontal chart has bars alone, on `y` (see `ChartView.horizontal`).
        """
        plt = self.plt
        plt.xlabel(self.y.label)
        plt.ylabel(self.x.label)
        lines = self._drawn_lines()
        places, values = self._extent(on_y2=False)
        places += [self._place(line.value) for line in lines if line.vertical]
        values += [line.value for line in lines if not line.vertical]
        # a log scale only on an axis with values, as `_fill_figure` does
        is_log = self.y.is_log and len(values) > 0
        if is_log:
            plt.xscale("log")
        axis = self._y_shown(on_y2=False)
        limits = self._limits(axis, values, is_log=is_log)
        if limits is not None:
            plt.xlim(*limits)
        self._plot_bars(colors)
        self._plot_histograms(colors)
        self._show_x_region(is_log=False)
        ink = Color.parse(self.app.theme_variables["foreground"]).rgb if self.is_mounted else None
        # the range shown, at the axis' bounds: a label past them isn't drawn
        values = self._shown(axis, values)
        for line in lines:
            color = Color.parse(line.color).rgb if line.color is not None else ink
            if line.vertical:
                # at an x: across the bars, labeled over it at its right end
                place = self._place(line.value)
                self.plt.hline(place, color)
                if line.label != "" and len(values) > 0:
                    self._write_label(line.label, max(values), place, color)
            else:
                # at a y: down the chart, labeled at its top, left of it
                self.plt.vline(line.value, color)
                if line.label != "" and len(places) > 0:
                    self._write_label(line.label, line.value, max(places), color)
        self._number_ticks()

    def _number_ticks(self) -> None:
        """Give each number axis round ticks, written as the web writes them.

        plotext's own split the range in even parts, such as 0.83 and 0.67, and write 1e-8
        as 0.0000000. An axis whose ticks the chart set, of categories or times, keeps them.
        """
        width, height = self.size
        # what plotext draws, read before it draws it, to find its range as it will;
        # textual-plotext's types leave out this state
        monitor = self._monitor
        default = monitor.default
        for index, side in enumerate(default.xside):
            if monitor.xticks[index] is not None:
                continue  # its own, of times or categories: no need to read the points
            values = [
                *_on_side(monitor.x, monitor.xside, side),
                *monitor.vcoord[index],
            ]
            is_log = monitor.xscale[index] == default.xscale[1]
            shown = _plotted_range(values, monitor.xlim[index], is_log=is_log)
            if shown is not None:
                self.plt.xticks(*_ticks_along(shown, width, is_log=is_log), xside=index + 1)
        for index, side in enumerate(default.yside):
            if monitor.yticks[index] is not None:
                continue
            values = [
                *_on_side(monitor.y, monitor.yside, side),
                *monitor.hcoord[index],
            ]
            is_log = monitor.yscale[index] == default.yscale[1]
            shown = _plotted_range(values, monitor.ylim[index], is_log=is_log)
            if shown is not None:
                count = max(int(height // _ROWS_PER_TICK), 2)
                ticks = ChartView.number_ticks(*shown, count, is_log=is_log)
                texts = ChartView.number_texts(ticks, is_log=is_log)
                self.plt.yticks(ticks, texts, yside=index + 1)

    @property
    def _region_drawn(self) -> ChartRegion:
        region = self.chart_region or ChartRegion()
        return region.drawn(x_log=self._x_log, y_log=self.y.is_log)

    def _show_x_region(self, *, is_log: bool) -> None:
        """Show the region's x range, over the axis' bounds and the categories' own range."""
        shown = self.x_range
        if shown is None:
            return
        low, high = sorted(self._place(x) for x in shown)
        limits = self.plt.ylim if self.horizontal else self.plt.xlim
        limits(*((math.log10(low), math.log10(high)) if is_log else (low, high)))

    def _shown_xs(self, xs: list[float]) -> list[float]:
        """Get the ends of the x range shown, where plotext draws them; `xs` while it fits them."""
        shown = self.x_range
        if shown is not None:
            return [x + self._offset for x in shown]
        return xs if len(self.categories) > 0 else self._shown(self.x, xs)

    @property
    def x_range(self) -> tuple[float, float] | None:
        """Get the region's x range; None while the axis fits its data."""
        return self._region_drawn.x

    def y_range(self, *, on_y2: bool) -> tuple[float, float] | None:
        """Get the region's range of a y axis, the second one's in proportion of the first's.

        None while the axis fits its data.
        """
        shown = self._region_drawn.y
        if shown is None or not on_y2:
            return shown
        lines = self._drawn_lines()
        fits = [
            self._shown(self._y_axis(on_y2=side), self._y_values(lines, on_y2=side))
            for side in (False, True)
        ]
        if any(len(values) == 0 or min(values) == max(values) for values in fits):
            return None
        (low, high), (low2, high2) = (
            [math.log10(end) if axis.is_log else end for end in (min(values), max(values))]
            for axis, values in zip((self.y, self.y2), fits)
        )
        scale = (high2 - low2) / (high - low)
        ends = (math.log10(end) if self.y.is_log else end for end in shown)
        low2, high2 = (low2 + (end - low) * scale for end in ends)
        return (10**low2, 10**high2) if self.y2.is_log else (low2, high2)

    def _y_shown(self, *, on_y2: bool) -> Axis:
        """Get a y axis bounded at the region's range, if any, rather than at its own bounds."""
        axis, shown = self._y_axis(on_y2=on_y2), self.y_range(on_y2=on_y2)
        if shown is None:
            return axis
        return attrs.evolve(axis, minimum=shown[0], maximum=shown[1])

    def _place(self, x: float) -> float:
        """Get where plotext draws an x: from 1 with categories, and horizontal, upside down.

        Horizontal, the first category is at the top, and the smallest x without them.
        """
        count = len(self.categories)
        if not self.horizontal:
            return x + self._offset
        return count - x if count > 0 else -x

    @property
    def _x_log(self) -> bool:
        return ChartView.is_x_log(self.x, self.categories, self.series)

    def _y_axis(self, *, on_y2: bool) -> Axis:
        return self.y2 if on_y2 else self.y

    @property
    def _offset(self) -> int:
        """Get where plotext draws the first category: it counts them from 1."""
        return 1 if len(self.categories) > 0 else 0

    def _drawn_lines(self) -> list[ReferenceLine]:
        return ChartView.drawn_lines(
            self.reference_lines,
            x_log=self._x_log,
            y_log=self.y.is_log,
            y2_log=self.y2.is_log,
        )

    def _y_values(self, lines: list[ReferenceLine], *, on_y2: bool) -> list[float]:
        """Get the values plotext gets on a y axis: its series' and the lines across it."""
        _xs, ys = self._extent(on_y2=on_y2)
        return ys + [line.value for line in lines if not line.vertical and line.is_on_y2 == on_y2]

    @staticmethod
    def _shown(axis: Axis, values: list[float]) -> list[float]:
        """Get the ends of the range an axis with bounds shows; `values` without bounds."""
        if not axis.has_bounds or len(values) == 0:
            return values
        return list(axis.bounded(min(values), max(values)))

    @staticmethod
    def _limits(axis: Axis, values: list[float], *, is_log: bool) -> tuple[float, float] | None:
        """Get the limits of an axis with bounds, as plotext takes them: a log axis' logs.

        None without bounds, which leaves plotext fitting the values, or without values.
        """
        if not axis.has_bounds or len(values) == 0:
            return None
        low, high = axis.bounded(min(values), max(values))
        return (math.log10(low), math.log10(high)) if is_log else (low, high)

    def _is_left_out(self, curve: Series) -> bool:
        """Tell whether `curve` is hidden, with no place to keep: one in a stack is a gap."""
        is_stacked = self.bar_mode is BarMode.STACKED and curve.is_bars
        return curve.key in self.hidden_series and not is_stacked

    def _name_stacked(
        self,
        index: int,
        starts: list[float],
        ends: list[float],
        tops: list[float],
        color: tuple[int, int, int],
    ) -> None:
        """Name a stacked series in the legend by one point in a bar, which it then covers.

        The point is in the range shown, in the bar that shows most: plotext can't name a series
        drawn out of it, and stops.
        """
        label, curve = self._label(index), self.series[index]
        if label is None or curve.key in self.hidden_series:
            return
        # not the axes' own bounds: a bound past the values shows a range beside it
        low, high = self._ends_shown(0, vertical=self.horizontal, is_log=self._x_log)
        if self.horizontal:
            low, high = -high, -low  # upside down (see `_place`)
        if self.x_range is not None:
            low, high = self.x_range
        elif len(self.categories) > 0:
            low, high = -math.inf, math.inf
        # never a log axis: `ChartView` refuses a stack on one
        bottom, top = self._ends_shown(int(curve.on_y2), vertical=not self.horizontal, is_log=False)
        drawn = [
            (max(start, low), min(end, high), max(min(to, 0), bottom), min(max(to, 0), top), to)
            for start, end, to in zip(starts, ends, tops)
        ]
        # at an end of the axis that it only touches, plotext draws a line of a bar, none of a bin
        is_bar = isinstance(curve, BarSeries)
        shown = [
            ((right - left) * (head - foot), to != 0, (left + right) / 2, (foot + head) / 2)
            for left, right, foot, head, to in drawn
            if left < right and (foot < head or (foot == head and (is_bar or foot == to)))
        ]
        if len(shown) == 0:
            return
        _area, has_height, x, y = max(shown)
        place = self._place(x)
        bar_marker = "sd" if has_height else " "  # as plotext draws a bar without a height
        self.plt.scatter(
            [y if self.horizontal else place],
            [place if self.horizontal else y],
            label=label,
            color=color,
            marker=bar_marker if is_bar else "braille",
            yside=_SIDES[curve.on_y2],
        )

    @property
    def _monitor(self) -> _PlotMonitor:
        """Get what plotext was given to draw."""
        figure = cast("_PlotFigure", self.plt)
        return figure._active.monitor  # noqa: SLF001 (plotext keeps no other copy of it)

    def _ends_shown(self, side: int, *, vertical: bool, is_log: bool) -> tuple[float, float]:
        """Get the limits given to one of plotext's axes, as values, infinite without one."""
        monitor = self._monitor
        low, high = (monitor.ylim if vertical else monitor.xlim)[side]
        low, high = -math.inf if low is None else low, math.inf if high is None else high
        return (10.0**low, 10.0**high) if is_log else (low, high)

    def _drawing_order(self, indexes: Iterable[int]) -> list[int]:
        """Get the bars or the histograms to draw, in order.

        plotext has no bar's base: stacked, it draws each from 0 to where it ends, the stack's
        last first, which the others then cover down to their own ends. Its legend follows the
        order it draws in: `_name_stacked` names a stack's series before, in their own order.
        """
        order = list(indexes)
        return order[::-1] if self.bar_mode is BarMode.STACKED else order

    def _label_and_marker(self, index: int, marker: str | None) -> tuple[str | None, str | None]:
        """Get what names a bar series in the legend as it is drawn, and what draws it.

        One in a stack is named before (`_name_stacked`). A gap in it is drawn blank: it covers
        the values stacked on it, which plotext draws from 0.
        """
        if self.series[index].key in self.hidden_series:
            return None, " "
        return None if self.bar_mode is BarMode.STACKED else self._label(index), marker

    def _points(self, curve: Series) -> tuple[list[float], list[float]]:
        """Get the points of a line or of dots as plotext draws them, in its values.

        No points when none has both an x and a y to draw: plotext fails to draw a series of
        gaps alone, and to name one without points in its legend.
        """
        y_log = self._y_axis(on_y2=curve.on_y2).is_log
        x, y = ChartView.drawn_points(curve, x_log=self._x_log, y_log=y_log)
        if not any(math.isfinite(a) and math.isfinite(b) for a, b in zip(x, y)):
            return [], []
        if isinstance(curve, LineSeries) and curve.step:
            x, y = ChartView.step_points(x, y)
        return [value + self._offset for value in x], y

    def _plot_curves(self, colors: list[tuple[int, int, int]]) -> None:
        plt = self.plt
        for index, curve in self._drawn_series():
            if isinstance(curve, (BarSeries, HistogramSeries)):
                continue
            if isinstance(curve, ScatterSeries):
                draw, fill, fill_color = plt.scatter, False, None
            elif isinstance(curve, LineSeries):
                draw, fill, fill_color = plt.plot, curve.fill, curve.fill_color
            else:
                assert_never(curve)
            x, y = self._points(curve)
            if len(x) == 0:
                continue  # not drawn, nor named (see `_points`)
            side = _SIDES[curve.on_y2]
            # down to y = 0, e.g. a shape; on a log axis, to the bottom, where plotext stops: its 0
            # there is the log of 1
            base = -math.inf if self._y_axis(on_y2=curve.on_y2).is_log else 0
            marker = self._marker(index)
            if fill and fill_color is not None:
                color = Color.parse(fill_color).rgb
                area = _area_points(x, y)
                draw(*area, color=color, marker="braille", fillx=base, yside=side)
            # plotext leaves a gap at a NaN itself
            draw(x, y, label=self._label(index), color=colors[index], marker=marker, yside=side)
            if fill and fill_color is None:
                # over the line, which it holds too: the line's cells would cut its edge
                area = _area_points(x, y)
                draw(*area, color=colors[index], marker=marker, fillx=base, yside=side)

    def _bars(self, curve: Series) -> tuple[list[float], list[float]]:
        """Get the bars of `curve` that are drawn, as its own y axis shows them.

        Stacked, where each ends, past the values before it (see `_plot_bars`).
        """
        y_log = self._y_axis(on_y2=curve.on_y2).is_log
        xs, heights = ChartView.bars_of(curve, self.categories, y_log=y_log)
        if self.bar_mode is BarMode.STACKED:
            index = next(index for index, other in enumerate(self.series) if other is curve)
            bases = ChartView.stack_bases(self.series, self.categories)[index]
            heights = [base + height for base, height in zip(bases, heights)]
        return xs, heights

    def _base(self, *, on_y2: bool) -> float:
        """Get where the bars of a y axis rise from: 0, or on a log axis, from below them.

        A log axis has no 0: from the power of 10 under the lowest bar.
        """
        if not self._y_axis(on_y2=on_y2).is_log:
            return 0.0
        drawn = [
            height
            for curve in self.series
            if curve.is_bars and curve.on_y2 == on_y2
            for height in self._bars(curve)[1]
        ]
        return 10.0 ** ChartView.log_base(drawn)

    def _bins(self, curve: HistogramSeries) -> tuple[list[float], list[float]]:
        """Get the outline of a histogram's bins, in plotext's values: steps along their tops.

        It rises from the base at the first bin's start, and falls back to it at the last
        one's end and around a bin left out (a NaN).
        """
        starts, tops = self._bars(curve)
        ends = ChartView.bin_ends(curve, y_log=self._y_axis(on_y2=curve.on_y2).is_log)
        base = self._base(on_y2=curve.on_y2)
        xs: list[float] = []
        ys: list[float] = []
        for index, (start, end, top) in enumerate(zip(starts, ends, tops)):
            if index == 0 or start != ends[index - 1]:
                if index > 0:
                    xs.append(ends[index - 1])
                    ys.append(base)
                xs.append(start)
                ys.append(base)
            xs.extend((start, end))
            ys.extend((top, top))
        if len(xs) > 0:
            xs.append(ends[-1])
            ys.append(base)
        return [self._place(x) for x in xs], ys

    def _extent(self, *, on_y2: bool) -> tuple[list[float], list[float]]:
        """Get the x the series reach, and the y of those of a y axis, in plotext's values."""
        count = len(self.categories)
        xs: list[float] = [0.5, count + 0.5] if count > 0 else []
        ys: list[float] = []
        for curve in self.series:
            if self._is_left_out(curve):
                continue
            if isinstance(curve, HistogramSeries):
                x, y = self._bins(curve)
            elif isinstance(curve, BarSeries):
                x, y = self._bars(curve)
                x = [self._place(value) for value in x]
            else:
                x, y = self._points(curve)
            xs.extend(value for value in x if math.isfinite(value))
            if curve.on_y2 == on_y2:
                ys.extend(value for value in y if math.isfinite(value))
        return xs, ys

    def _write_label(
        self,
        label: str,
        x: float,
        y: float,
        color: tuple[int, int, int] | None,
        yside: str = _SIDES[False],
    ) -> None:
        """Write a reference line's label, which ends at `x`, on the chart's own background.

        plotext writes a text on white else, where a dark theme's text doesn't read.
        """
        paper = self.background_colors[1].rgb if self.is_mounted else None
        self.plt.text(label, x, y, color, paper, alignment="right", yside=yside)

    def _plot_reference_lines(self) -> None:
        """Draw the reference lines, each labeled at its end, solid: a terminal has no dashes."""
        lines = self._drawn_lines()
        if len(lines) == 0:
            return
        offset = self._offset
        # the theme's text, the axes' own
        ink = Color.parse(self.app.theme_variables["foreground"]).rgb if self.is_mounted else None
        for line in lines:
            # among the lines of its own y axis: the label of one stands at the end of the range
            xs, ys = self._extent(on_y2=line.is_on_y2)
            xs += [other.value + offset for other in lines if other.vertical]
            ys += [
                other.value
                for other in lines
                if not other.vertical and other.is_on_y2 == line.is_on_y2
            ]
            # the range shown, at the axes' bounds: a label past them isn't drawn
            xs = self._shown_xs(xs)
            ys = self._shown(self._y_shown(on_y2=line.is_on_y2), ys)
            color = Color.parse(line.color).rgb if line.color is not None else ink
            if line.vertical:
                x = line.value + offset
                self.plt.vline(x, color)
                if line.label != "" and len(ys) > 0:
                    # at its top, left of it (now, after the data)
                    self._write_label(line.label, x, max(ys), color)
            else:
                side = _SIDES[line.is_on_y2]
                if not line.is_on_y2:
                    self.plt.hline(line.value, color)
                else:
                    # plotext draws its own horizontal line at the left axis' y only: a
                    # line across what the chart shows, at the right axis' y; without any
                    # x, across plotext's own range
                    self.plt.plot(
                        [min(xs), max(xs)] if len(xs) > 0 else [0, 1],
                        [line.value] * 2,
                        color=color,
                        marker="braille",
                        yside=side,
                    )
                if line.label != "" and len(xs) > 0:
                    # over it, at its right end
                    self._write_label(line.label, max(xs), line.value, color, yside=side)

    def _plot_bars(self, colors: list[tuple[int, int, int]]) -> None:
        """Draw the bar series, each in its slot of the group of bars at an x."""
        count = len(self.categories)
        bars = {
            index: self._bars(curve)
            for index, curve in self._drawn_series()
            if isinstance(curve, BarSeries)
        }
        xs = sorted({x for bar_xs, _heights in bars.values() for x in bar_xs})
        # the categories' axis: down the left side when horizontal
        ticks, limits = (
            (self.plt.yticks, self.plt.ylim)
            if self.horizontal
            else (self.plt.xticks, self.plt.xlim)
        )
        if count > 0:
            xs = [float(category) for category in range(count)]
            ticks([self._place(x) for x in xs], self.categories)
            limits(0.5, count + 0.5)
        elif self.horizontal and len(xs) > 0:
            # upside down: plotext's own ticks would show the x negated
            ticks([self._place(x) for x in xs], [f"{x:g}" for x in xs])
        if len(xs) == 0:
            return
        # plotext takes a bar's width as a share of the average room between the x
        spread = (xs[-1] - xs[0]) / (len(xs) - 1) if len(xs) > 1 else 1.0
        slots = ChartView.bar_slots(self.series, self.categories, self.bar_mode)
        if self.bar_mode is BarMode.STACKED:
            for index, (bar_xs, ends) in bars.items():
                offset, width = slots[index]
                starts = [x + offset - width / 2 for x in bar_xs]
                self._name_stacked(index, starts, [x + width for x in starts], ends, colors[index])
        for index in self._drawing_order(bars):
            bar_xs, bar_heights = bars[index]
            curve = self.series[index]
            base = self._base(on_y2=curve.on_y2)
            offset, width = slots[index]
            heights = dict(zip(bar_xs, bar_heights))
            label, marker = self._label_and_marker(index, None)
            self.plt.bar(
                [self._place(x + offset) for x in xs],
                # plotext draws numbers only: no bar is a bar from the base to itself
                [heights.get(x, base) for x in xs],
                label=label,
                color=colors[index],
                marker=marker,
                minimum=base,
                width=width / spread,
                orientation="horizontal" if self.horizontal else "vertical",
                yside=_SIDES[curve.on_y2],
                reset_ticks=False,  # the categories', or plotext's own of a numeric axis
            )

    def _plot_histograms(self, colors: list[tuple[int, int, int]]) -> None:
        """Draw the histograms, each the outline of its bins, filled down to the base.

        A histogram that overlays another is its outline alone: a terminal can't show one
        through another.
        """
        histograms = {
            index: curve
            for index, curve in self._drawn_series()
            if isinstance(curve, HistogramSeries)
        }
        if len(histograms) == 0:
            return
        if self.horizontal:
            # upside down: plotext's own ticks would show the x negated
            edges = sorted(
                {
                    x
                    for curve in self.series
                    if curve.is_bars
                    for x in [
                        *self._bars(curve)[0],
                        *(ChartView.bin_ends(curve) if isinstance(curve, HistogramSeries) else []),
                    ]
                }
            )
            self.plt.yticks([self._place(x) for x in edges], [f"{x:g}" for x in edges])
        overlaid = ChartView.overlaid(self.series, self.bar_mode)[1:]
        if self.bar_mode is BarMode.STACKED:
            for index, curve in histograms.items():
                starts, tops = self._bars(curve)
                self._name_stacked(index, starts, ChartView.bin_ends(curve), tops, colors[index])
        for index in self._drawing_order(histograms):
            curve = histograms[index]
            places, tops = self._bins(curve)
            if len(places) == 0:
                continue  # not drawn, nor named (see `_points`)
            is_filled = index not in overlaid
            label, marker = self._label_and_marker(index, "braille")
            if self.horizontal:
                self.plt.plot(
                    tops,
                    places,
                    label=label,
                    color=colors[index],
                    marker=marker,
                    filly=is_filled,
                )
            else:
                self.plt.plot(
                    places,
                    tops,
                    label=label,
                    color=colors[index],
                    marker=marker,
                    fillx=is_filled,
                    yside=_SIDES[curve.on_y2],
                )
