from __future__ import annotations

import functools
import math
from typing import TYPE_CHECKING

from textual.color import Color
from textual_fspicker import FileSave, Filters
from textual_fspicker.path_filters import Filter
from textual_plotext import PlotextPlot
from typing_extensions import override

from composeui.core import chartimage
from composeui.core.chartcolors import series_color
from composeui.core.signal import Signal
from composeui.core.view import Axis, BarMode, ChartKind, ChartView

if TYPE_CHECKING:
    from pathlib import Path

    from textual.app import RenderResult

    from composeui.core.view import ReferenceLine, Series


#: the key saving the chart's image
SAVE_IMAGE_KEY = "s"
#: the formats the save dialog offers, the vector ones first, by its filters' names
_IMAGE_FILTERS = {"PDF": "pdf", "SVG": "svg", "PNG": "png"}


#: the columns that a time axis' label takes, with room around it
_TIME_LABEL_WIDTH = 18

#: plotext's name of a y axis' side, by whether it is the second y axis
_SIDES = {False: "left", True: "right"}


def _has_suffix(path: Path, suffix: str) -> bool:
    return path.suffix.lower() == suffix


class ComposeChart(PlotextPlot):
    """A chart drawn with plotext's characters: no zoom or hover in a terminal.

    With the `report` extra, its key `s` asks where to save its image, which
    `image_path_chosen` emits.
    """

    can_focus = True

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
        self.series: list[Series] = []
        self.reference_lines: list[ReferenceLine] = []
        self.categories: list[str] = []
        self.bar_mode = BarMode.GROUPED
        #: whether the bars lie along the bottom axis, which then shows `y`, and the left
        #: one `x`, its first category at the top
        self.horizontal = False
        self.image_name = "chart.pdf"
        self.image_path_chosen: Signal[Path] = Signal()
        self.set_save_image_text("Save Image")

    def set_save_image_text(self, text: str) -> None:
        """Describe the key saving the chart's image, e.g. in the app's footer."""
        self._bindings.key_to_bindings.pop(SAVE_IMAGE_KEY, None)
        self._bindings.bind(SAVE_IMAGE_KEY, "save_image", text)
        self.refresh_bindings()

    @override
    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if action == "save_image":
            return chartimage.is_available()  # matplotlib draws the image
        # Textual asks a widget about its own bindings only
        return super().check_action(action, parameters)  # pragma: no cover

    def action_save_image(self) -> None:
        filters = Filters(
            *(
                Filter(name, functools.partial(_has_suffix, suffix=f".{suffix}"))
                for name, suffix in _IMAGE_FILTERS.items()
            )
        )
        dialog = FileSave(filters=filters, default_file=self.image_name)
        self.app.push_screen(dialog, self._image_path_chosen)

    def _image_path_chosen(self, path: Path | None) -> None:
        if path is None:
            return
        if path.suffix.lstrip(".").lower() not in chartimage.FORMATS:
            path = path.with_name(f"{path.name}.pdf")
        self.image_path_chosen.emit(path)

    @override
    def render(self) -> RenderResult:
        # the figure afresh at each render, from the attributes: building a figure with a
        # log scale takes the log of its data in place, so building it twice would take
        # the log of the logs. In the theme's colors too, its series' stepped for it
        self._fill_figure()
        return super().render()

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
            shown = self._shown(self.x, xs)
            ticks, labels = ChartView.time_ticks(
                min(shown), max(shown), self.size.width // _TIME_LABEL_WIDTH
            )
            plt.xticks(ticks, labels)
        for on_y2 in (False, True):
            axis, ys = self._y_axis(on_y2=on_y2), self._y_values(lines, on_y2=on_y2)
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
        limits = self._limits(self.y, values, is_log=is_log)
        if limits is not None:
            plt.xlim(*limits)
        self._plot_bars(colors)
        self._plot_histograms(colors)
        ink = Color.parse(self.app.theme_variables["foreground"]).rgb if self.is_mounted else None
        # the range shown, at the axis' bounds: a label past them isn't drawn
        values = self._shown(self.y, values)
        for line in lines:
            color = Color.parse(line.color).rgb if line.color is not None else ink
            if line.vertical:
                # at an x: across the bars, labeled over it at its right end
                place = self._place(line.value)
                self.plt.hline(place, color)
                if line.label != "" and len(values) > 0:
                    self.plt.text(line.label, max(values), place, color, alignment="right")
            else:
                # at a y: down the chart, labeled at its top, left of it
                self.plt.vline(line.value, color)
                if line.label != "" and len(places) > 0:
                    self.plt.text(line.label, line.value, max(places), color, alignment="right")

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

    def _points(self, curve: Series) -> tuple[list[float], list[float]]:
        """Get the points of a line or of dots as plotext draws them, in its values.

        No points when none has both an x and a y to draw: plotext fails to draw a series of
        gaps alone, and to name one without points in its legend.
        """
        y_log = self._y_axis(on_y2=curve.on_y2).is_log
        x, y = ChartView.drawn_points(curve, x_log=self._x_log, y_log=y_log)
        if not any(math.isfinite(a) and math.isfinite(b) for a, b in zip(x, y)):
            return [], []
        if curve.step and curve.kind is ChartKind.LINE:
            x, y = ChartView.step_points(x, y)
        return [value + self._offset for value in x], y

    def _plot_curves(self, colors: list[tuple[int, int, int]]) -> None:
        plt = self.plt
        for index, curve in enumerate(self.series):
            if curve.is_bars:
                continue
            draw = plt.scatter if curve.kind is ChartKind.SCATTER else plt.plot
            x, y = self._points(curve)
            if len(x) == 0:
                continue  # not drawn, nor named (see `_points`)
            side = _SIDES[curve.on_y2]
            # plotext fills in the color of the line: an area of its own, under the line
            if curve.fill and curve.fill_color is not None:
                draw(
                    x,
                    y,
                    color=Color.parse(curve.fill_color).rgb,
                    marker="braille",
                    fillx=True,
                    yside=side,
                )
            # plotext leaves a gap at a NaN itself
            draw(
                x,
                y,
                label=curve.name,
                color=colors[index],
                marker="braille",
                # down to y = 0, e.g. a shape
                fillx=curve.fill and curve.fill_color is None,
                yside=side,
            )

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
        return 10.0 ** math.floor(math.log10(min(drawn))) if len(drawn) > 0 else 1.0

    def _bins(self, curve: Series) -> tuple[list[float], list[float]]:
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
            if curve.kind is ChartKind.HISTOGRAM:
                x, y = self._bins(curve)
            elif curve.kind is ChartKind.BAR:
                x, y = self._bars(curve)
                x = [self._place(value) for value in x]
            else:
                x, y = self._points(curve)
            xs.extend(value for value in x if math.isfinite(value))
            if curve.on_y2 == on_y2:
                ys.extend(value for value in y if math.isfinite(value))
        return xs, ys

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
            if len(self.categories) == 0:
                xs = self._shown(self.x, xs)
            ys = self._shown(self._y_axis(on_y2=line.is_on_y2), ys)
            color = Color.parse(line.color).rgb if line.color is not None else ink
            if line.vertical:
                x = line.value + offset
                self.plt.vline(x, color)
                if line.label != "" and len(ys) > 0:
                    # at its top, left of it (now, after the data)
                    self.plt.text(line.label, x, max(ys), color, alignment="right")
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
                    self.plt.text(
                        line.label, max(xs), line.value, color, alignment="right", yside=side
                    )

    def _plot_bars(self, colors: list[tuple[int, int, int]]) -> None:
        """Draw the bar series, each in its slot of the group of bars at an x."""
        count = len(self.categories)
        bars = {
            index: self._bars(curve)
            for index, curve in enumerate(self.series)
            if curve.kind is ChartKind.BAR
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
        # plotext has no bar's base: stacked, each bar from 0 to where it ends, the stack's
        # last first, which the others then cover down to their own ends
        order = list(bars)
        if self.bar_mode is BarMode.STACKED:
            order.reverse()
        for index in order:
            bar_xs, bar_heights = bars[index]
            curve = self.series[index]
            base = self._base(on_y2=curve.on_y2)
            offset, width = slots[index]
            heights = dict(zip(bar_xs, bar_heights))
            self.plt.bar(
                [self._place(x + offset) for x in xs],
                # plotext draws numbers only: no bar is a bar from the base to itself
                [heights.get(x, base) for x in xs],
                label=curve.name,
                color=colors[index],
                minimum=base,
                width=width / spread,
                orientation="horizontal" if self.horizontal else "vertical",
                yside=_SIDES[curve.on_y2],
                reset_ticks=False,  # the categories', or plotext's own of a numeric axis
            )

    def _plot_histograms(self, colors: list[tuple[int, int, int]]) -> None:
        """Draw the histograms, each the outline of its bins, filled down to the base.

        Stacked, the stack's last first, which the others then cover down to their own
        tops, as `_plot_bars` does. A histogram that overlays another is its outline alone:
        a terminal can't show one through another.
        """
        histograms = [
            index for index, curve in enumerate(self.series) if curve.kind is ChartKind.HISTOGRAM
        ]
        if len(histograms) == 0:
            return
        if self.horizontal:
            # upside down: plotext's own ticks would show the x negated
            edges = sorted(
                {
                    x
                    for curve in self.series
                    if curve.is_bars
                    for x in [*self._bars(curve)[0], *ChartView.bin_ends(curve)]
                }
            )
            self.plt.yticks([self._place(x) for x in edges], [f"{x:g}" for x in edges])
        overlaid = ChartView.overlaid(self.series, self.bar_mode)[1:]
        if self.bar_mode is BarMode.STACKED:
            histograms.reverse()
        for index in histograms:
            curve = self.series[index]
            places, tops = self._bins(curve)
            if len(places) == 0:
                continue  # not drawn, nor named (see `_points`)
            is_filled = index not in overlaid
            if self.horizontal:
                self.plt.plot(
                    tops,
                    places,
                    label=curve.name,
                    color=colors[index],
                    marker="braille",
                    filly=is_filled,
                )
            else:
                self.plt.plot(
                    places,
                    tops,
                    label=curve.name,
                    color=colors[index],
                    marker="braille",
                    fillx=is_filled,
                    yside=_SIDES[curve.on_y2],
                )
