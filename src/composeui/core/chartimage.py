"""A chart as a report's figure, drawn by matplotlib alike on every backend, or with none.

A screen chart follows its window and theme; a report's figure has its page's size and
fonts, and a light background. So the figure is drawn from the data of a `ChartView`, a
`PieChartView` or a `HeatmapView`, e.g. by a batch run writing a report's figures:

    save_chart_image(chart, Path("pressure.pdf"), ImageOptions(width_mm=80))

It needs the `report` extra (matplotlib), imported only by these functions. Without it
they raise an `ImportError` naming the extra, and `is_available` is False.
"""

from __future__ import annotations

import contextlib
import datetime
import importlib.util
import io
import math
import threading
from typing import TYPE_CHECKING, Any, Literal, Union

import attrs
from typing_extensions import assert_never

from composeui.core._views.charts import SECONDS_PER_DAY
from composeui.core.chartcolors import OVERLAID_OPACITY
from composeui.core.view import (
    BarMode,
    BarSeries,
    ChartView,
    ColorLegendView,
    HeatmapView,
    HistogramSeries,
    LineSeries,
    LineStyle,
    PieChartView,
    ScatterSeries,
)

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence
    from pathlib import Path

    from matplotlib.artist import Artist
    from matplotlib.axes import Axes
    from matplotlib.container import Container
    from matplotlib.figure import Figure
    from matplotlib.text import Annotation, Text

    from composeui.core.view import ReferenceLine

#: a view that draws a report's figure
ChartLike = Union[ChartView, PieChartView, HeatmapView]

__all__ = ["ImageOptions", "chart_figure", "save_chart_image"]


#: the formats of an image, by its file's suffix: vector ones, then PNG, a raster
FORMATS = ("pdf", "svg", "eps", "png")
MEDIA_TYPES = {
    "pdf": "application/pdf",
    "svg": "image/svg+xml",
    "eps": "application/postscript",
    "png": "image/png",
}
#: Okabe and Ito's colors, told apart with color blindness too, the yellow last: it is
#: faint on white
SERIES_COLORS = (
    "#0072B2",
    "#D55E00",
    "#009E73",
    "#CC79A7",
    "#E69F00",
    "#56B4E9",
    "#000000",
    "#F0E442",
)
#: a dash pattern, a marker and a hatch per series: printed in black and white, a figure
#: still tells its series apart. A line with a style of its own has that style's pattern
LINE_STYLES: tuple[Any, ...] = (
    "-",
    (0, (5, 2)),
    (0, (5, 2, 1, 2)),
    (0, (1, 1.5)),
    (0, (8, 2, 2, 2)),
    (0, (3, 1, 1, 1, 1, 1)),
)
MARKERS = ("o", "s", "^", "D", "v", "P", "X", "*")
HATCHES = ("", "//", "..", "xx", "\\\\", "oo", "--", "++")
#: a reference line's color, unless it has its own: the axes'
REFERENCE_LINE_COLOR = "#333333"
#: the series a legend lists inside the axes; more, and it goes beside them
_INSIDE_LEGEND_MAX = 3
_MM_PER_INCH = 25.4


@attrs.frozen
class ImageOptions:
    """How a chart's image looks: its size, fonts and range."""

    #: an A4 page's text width
    width_mm: float = 160
    height_mm: float = 100
    #: the resolution of a PNG; a vector image has none
    dpi: int = 300
    #: points, as the report's body text
    font_size: float = 9
    #: a report usually captions its figures itself
    show_title: bool = False
    #: the region shown, e.g. the one the user zoomed into; None: all the data (a
    #: heatmap's: all its cells)
    x_range: tuple[float, float] | None = None
    y_range: tuple[float, float] | None = None
    #: the second y axis' (`ChartView.y2`), if the chart shows it
    y2_range: tuple[float, float] | None = None


#: an image for a report's page, in its body text's font size
DEFAULT_OPTIONS = ImageOptions()


def is_available() -> bool:
    """Check whether matplotlib, the `report` extra, is installed."""
    return importlib.util.find_spec("matplotlib") is not None


def _require() -> None:
    if not is_available():
        msg = (
            "A chart's image is drawn by matplotlib: install composeui's `report` extra"
            " (pip install 'composeui[report]')."
        )
        raise ImportError(msg)


#: held while a block depends on Matplotlib's global settings, which every thread shares
#: (reentrant: a block can call `chart_figure`, which enters `image_style` again)
_STYLE_LOCK = threading.RLock()


@contextlib.contextmanager
def image_style(options: ImageOptions = DEFAULT_OPTIONS) -> Iterator[None]:
    """Draw and save figures with the options' fonts while the block runs.

    Text stays text in a vector image: TrueType fonts in a PDF or EPS, ``<text>`` in an
    SVG. So its labels can still be edited or searched. Matplotlib's global settings are
    left as they were: wrap a `chart_figure` saved with `Figure.savefig` in it too. One
    thread at a time runs such a block: an export of another thread waits for it to end.
    """
    _require()
    import matplotlib as mpl  # noqa: PLC0415 (an optional dependency, loaded when used)

    size = options.font_size
    with (
        _STYLE_LOCK,
        mpl.rc_context(
            {
                "pdf.fonttype": 42,
                "ps.fonttype": 42,
                "svg.fonttype": "none",
                "font.size": size,
                "axes.titlesize": size * 1.1,
                "axes.labelsize": size,
                "xtick.labelsize": size * 0.9,
                "ytick.labelsize": size * 0.9,
                "legend.fontsize": size * 0.9,
                "figure.facecolor": "white",
                "axes.facecolor": "white",
                "savefig.facecolor": "white",
                "axes.edgecolor": "#333333",
                "axes.grid": True,
                "grid.color": "#e5e5e5",
                "grid.linewidth": 0.5,
                "axes.axisbelow": True,
            }
        ),
    ):
        yield


def chart_figure(chart: ChartLike, options: ImageOptions = DEFAULT_OPTIONS) -> Figure:
    """Draw `chart` as a report's figure, which app code can add to before saving it.

    `chart` is a `ChartView`, a `PieChartView` or a `HeatmapView`. Save it in `image_style`
    for its text to stay text, or with `save_chart_image`. A pie chart has no zoom: its
    figure shows every slice, whatever the options' ranges.
    """
    _require()
    if isinstance(chart, PieChartView):
        return _pie_figure(chart, options)
    if isinstance(chart, HeatmapView):
        return _heatmap_figure(chart, options)
    return _series_figure(chart, options)


def _series_figure(chart: ChartView, options: ImageOptions) -> Figure:
    """Draw a chart's series over its axes, with its reference lines and its legend."""
    from matplotlib.dates import (  # noqa: PLC0415 (an optional dependency, loaded when used)
        AutoDateLocator,
        ConciseDateFormatter,
    )
    from matplotlib.figure import Figure  # noqa: PLC0415 (an optional dependency, loaded when used)

    with image_style(options):
        figure = Figure(
            figsize=(options.width_mm / _MM_PER_INCH, options.height_mm / _MM_PER_INCH),
            dpi=options.dpi,
            layout="constrained",
        )
        axes = figure.add_subplot()
        # each y axis' own, by whether it is the second: the same without a second one
        sides = {False: axes, True: axes}
        if ChartView.has_y2(chart.series, chart.reference_lines):
            sides[True] = right = axes.twinx()
            right.set_ylabel(_plain(chart.y2.label))
            right.grid(visible=False)  # the first axis' lines alone
        handles = _draw_series(sides, chart)
        labels = _draw_reference_lines(sides, chart)
        if options.show_title and chart.title:
            axes.set_title(_plain(chart.title))
        # horizontal, the x down the left side, the y along the bottom
        axes.set_xlabel(_plain(chart.y.label if chart.horizontal else chart.x.label))
        axes.set_ylabel(_plain(chart.x.label if chart.horizontal else chart.y.label))
        # the app's bounds, then the user's zoom over them
        if len(chart.categories) == 0:
            scale = _x_scale(chart)
            bounds = chart.x.bounded(*(value / scale for value in _x_range(axes, chart)))
            _set_x_range(axes, chart, *(value * scale for value in bounds))
        _set_y_range(axes, chart, *chart.y.bounded(*_y_range(axes, chart)))
        if sides[True] is not axes:  # without a second y axis, its bounds bound nothing
            sides[True].set_ylim(*chart.y2.bounded(*sides[True].get_ylim()))
        if options.x_range is not None:
            _set_x_range(axes, chart, *(value * _x_scale(chart) for value in options.x_range))
        if options.y_range is not None:
            _set_y_range(axes, chart, *options.y_range)
        if options.y2_range is not None:
            sides[True].set_ylim(*options.y2_range)
        _hide_labels_past(sides, labels, chart)
        if ChartView.is_x_time(chart.x, chart.categories):
            # in UTC, as the times were given (see `Scale.TIME`)
            locator = AutoDateLocator(tz=datetime.timezone.utc)
            axes.xaxis.set_major_locator(locator)
            axes.xaxis.set_major_formatter(ConciseDateFormatter(locator, tz=datetime.timezone.utc))
        _add_legend(figure, axes, handles, is_inside=sides[True] is axes)
        if not chart.horizontal:
            _space_names(figure, axes, chart.categories)
    return figure


#: the colorbar's height, a share of the axes'
_COLORBAR_FRACTION = 0.06
#: the RGBA of an empty cell: none, the figure's white shows
_EMPTY_CELL = (0.0, 0.0, 0.0, 0.0)


def _heatmap_figure(heatmap: HeatmapView, options: ImageOptions) -> Figure:
    """Draw a heatmap's cells in the colors `HeatmapView.cell_colors` gives, and its legend.

    Its values written as the screen writes them, where they fit, and its legend a bar
    under the axes, with the ticks of `ColorLegendView.marks`.
    """
    import matplotlib.cm as mcm  # noqa: PLC0415 (an optional dependency, loaded when used)
    import matplotlib.colors as mcolors  # noqa: PLC0415 (an optional dependency, loaded when used)
    from matplotlib.figure import Figure  # noqa: PLC0415 (an optional dependency, loaded when used)

    grid, scale = heatmap.grid, heatmap.color_scale
    with image_style(options):
        figure = Figure(
            figsize=(options.width_mm / _MM_PER_INCH, options.height_mm / _MM_PER_INCH),
            dpi=options.dpi,
            layout="constrained",
        )
        axes = figure.add_subplot()
        axes.grid(visible=False)  # the cells' own edges
        colors = HeatmapView.cell_colors(grid, scale)
        if len(grid.columns) > 0 and len(grid.rows) > 0:
            rgba = [
                [_EMPTY_CELL if color is None else mcolors.to_rgba(color) for color in row]
                for row in colors
            ]
            axes.pcolormesh(grid.column_edges(), grid.row_edges(), rgba)
            _label_cells(axes, heatmap)
        if grid.has_named_rows:
            axes.invert_yaxis()  # the first row at the top
        if options.x_range is not None:
            axes.set_xlim(*options.x_range)
        if options.y_range is not None:
            low, high = options.y_range
            axes.set_ylim(*((high, low) if grid.has_named_rows else (low, high)))
        if options.show_title and heatmap.title:
            axes.set_title(_plain(heatmap.title))
        axes.set_xlabel(_plain(heatmap.x.label))
        axes.set_ylabel(_plain(heatmap.y.label))
        span = HeatmapView.color_range(grid, scale)
        marks = ColorLegendView.marks(scale, *(span or (None, None)))
        bar = figure.colorbar(
            mcm.ScalarMappable(
                norm=mcolors.Normalize(0, 1),
                cmap=mcolors.ListedColormap(scale.table(scale.bands or 256)),
            ),
            ax=axes,
            location="bottom",
            fraction=_COLORBAR_FRACTION,
            ticks=[position for position, _text in marks],
        )
        bar.ax.set_xticklabels([text for _position, text in marks])
        if heatmap.legend_title != "":
            bar.set_label(_plain(heatmap.legend_title))
        if grid.has_named_columns and len(grid.rows) > 0:  # else no cell, and no name
            _space_names(figure, axes, [str(label) for label in grid.columns])
        if heatmap.show_values:
            _write_values(figure, axes, heatmap, colors)
    return figure


def _space_names(figure: Figure, axes: Axes, names: Sequence[str]) -> None:
    """Leave out the names along the bottom that would touch: one in 2 or more stays.

    Measured once the figure is laid out, so call it once the rest is drawn.
    """
    low, high = sorted(axes.get_xlim())
    shown = [index for index in range(len(names)) if low <= index <= high]
    if len(shown) <= 1:
        return
    figure.draw_without_rendering()  # the layout, which places the axes
    labels = axes.get_xticklabels()
    (first, _), (second, _) = axes.transData.transform([(0, 0), (1, 0)])
    boxes = [labels[index].get_window_extent() for index in shown]
    # half a line between two names, a space or so
    room = max(box.width for box in boxes) + max(box.height for box in boxes) / 2
    step = ChartView.name_step(room, second - first, len(shown))
    # not `set_xticks`, which would widen the range to all the names, over the user's zoom
    axes.set_xticklabels(
        [_plain(name) if index % step == 0 else "" for index, name in enumerate(names)]
    )


def _label_cells(axes: Axes, heatmap: HeatmapView) -> None:
    """Name each column and row at its cell's middle; numbers are left to matplotlib."""
    grid = heatmap.grid
    if grid.has_named_columns:
        axes.set_xticks(range(len(grid.columns)), [_plain(str(label)) for label in grid.columns])
    if grid.has_named_rows:
        axes.set_yticks(range(len(grid.rows)), [_plain(str(label)) for label in grid.rows])
    axes.tick_params(length=0)


def _write_values(
    figure: Figure, axes: Axes, heatmap: HeatmapView, colors: list[list[str | None]]
) -> None:
    """Write each value at its cell's middle, in the color that reads on it, if it fits.

    A value wider or taller than its cell is left out, as on screen: measured once the
    figure is laid out, so call it last.
    """
    grid = heatmap.grid
    columns, rows = grid.column_edges(), grid.row_edges()
    written: list[tuple[Text, tuple[float, float, float, float]]] = []
    for row_index, (row, row_colors) in enumerate(zip(grid.values, colors)):
        for column_index, (value, color) in enumerate(zip(row, row_colors)):
            text = HeatmapView.value_text(value, heatmap.value_format)
            if color is not None and text != "":
                cell = (
                    columns[column_index],
                    rows[row_index],
                    columns[column_index + 1],
                    rows[row_index + 1],
                )
                artist = axes.text(
                    (cell[0] + cell[2]) / 2,
                    (cell[1] + cell[3]) / 2,
                    _plain(text),
                    ha="center",
                    va="center",
                    color=HeatmapView.value_ink(color, heatmap.value_color),
                    clip_on=True,
                )
                written.append((artist, cell))
    figure.draw_without_rendering()  # the layout, which places the axes
    for artist, (left, bottom, right, top) in written:
        box = artist.get_window_extent()
        (x0, y0), (x1, y1) = axes.transData.transform([(left, bottom), (right, top)])
        if box.width > abs(x1 - x0) or box.height > abs(y1 - y0):
            artist.remove()


#: the color of a pie's rest (`PieChartView.max_slices`): a gray, no part of the palette
REST_COLOR = "#BBBBBB"


def _pie_figure(chart: PieChartView, options: ImageOptions) -> Figure:
    """Draw a pie chart: its slices clockwise from the top, their shares in the legend."""
    from matplotlib.figure import Figure  # noqa: PLC0415 (an optional dependency, loaded when used)
    from matplotlib.patches import Wedge  # noqa: PLC0415 (an optional dependency, loaded when used)

    with image_style(options):
        figure = Figure(
            figsize=(options.width_mm / _MM_PER_INCH, options.height_mm / _MM_PER_INCH),
            dpi=options.dpi,
            layout="constrained",
        )
        axes = figure.add_subplot()
        axes.set_aspect("equal")
        axes.set_axis_off()
        axes.set_xlim(-1.05, 1.05)
        axes.set_ylim(-1.05, 1.05)
        handles: list[Artist | Container] = []
        for drawn in PieChartView.drawn_slices(chart.slices, chart.max_slices, chart.other_text):
            color = drawn.color or (
                REST_COLOR if drawn.is_rest else SERIES_COLORS[drawn.index % len(SERIES_COLORS)]
            )
            # matplotlib's angles go counterclockwise from the right
            wedge = Wedge(
                (0, 0),
                1,
                90 - drawn.end * 360,
                90 - drawn.start * 360,
                width=1 - chart.hole,
                facecolor=color,
                # printed in black and white, a figure still tells its slices apart
                hatch=None if drawn.is_rest else HATCHES[drawn.index % len(HATCHES)] or None,
                edgecolor="white",
                linewidth=0.8,
                label=f"{drawn.name}: {drawn.text}",
            )
            axes.add_patch(wedge)
            handles.append(wedge)
        if options.show_title and chart.title:
            axes.set_title(_plain(chart.title))
        if len(handles) > 0:
            _fill_legend(figure, handles, loc="outside right upper")
    return figure


def _x_range(axes: Axes, chart: ChartView) -> tuple[float, float]:
    """Get the range of the chart's x axis, its lowest value first: down the side horizontal."""
    low, high = sorted(axes.get_ylim() if chart.horizontal else axes.get_xlim())
    return low, high


def _set_x_range(axes: Axes, chart: ChartView, low: float, high: float) -> None:
    if chart.horizontal:
        axes.set_ylim(high, low)  # the first value at the top
    else:
        axes.set_xlim(low, high)


def _y_range(axes: Axes, chart: ChartView) -> tuple[float, float]:
    """Get the range of the chart's y axis: along the bottom horizontal."""
    low, high = axes.get_xlim() if chart.horizontal else axes.get_ylim()
    return low, high


def _set_y_range(axes: Axes, chart: ChartView, low: float, high: float) -> None:
    if chart.horizontal:
        axes.set_xlim(low, high)
    else:
        axes.set_ylim(low, high)


def _draw_series(sides: dict[bool, Axes], chart: ChartView) -> list[Artist | Container]:
    """Draw each series as its kind, on its y axis (`sides`, by whether it is the second).

    Matplotlib draws the lines and dots over the bars of the same axis. A hidden series
    (`ChartView.hidden_series`) is left out, and keeps its color and its place. Returns what
    the legend names, in the series' order.
    """
    handles: list[Artist | Container] = []
    x_log = ChartView.is_x_log(chart.x, chart.categories, chart.series)
    _lay_out_axes(sides, chart, x_log=x_log)
    slots = ChartView.bar_slots(chart.series, chart.categories, chart.bar_mode)
    is_stacked = chart.bar_mode is BarMode.STACKED
    bases = ChartView.stack_bases(chart.series, chart.categories) if is_stacked else {}
    overlaid = ChartView.overlaid(chart.series, chart.bar_mode)
    scale = _x_scale(chart)
    for index, series in enumerate(chart.series):
        if series.key in chart.hidden_series:
            continue
        axes = sides[series.on_y2]
        y_log = chart.y2.is_log if series.on_y2 else chart.y.is_log
        color = series.color or SERIES_COLORS[index % len(SERIES_COLORS)]
        if isinstance(series, (BarSeries, HistogramSeries)):
            xs, heights = ChartView.bars_of(series, chart.categories, y_log=y_log)
            widths: float | list[float]
            if isinstance(series, HistogramSeries):
                # a bar across each bin, from where it starts to where it ends
                ends = ChartView.bin_ends(series, y_log=y_log)
                places = [x * scale for x in xs]
                widths = [(end - x) * scale for x, end in zip(xs, ends)]
                align = "edge"
            else:
                # a bar across its slot, around its middle
                offset, width = slots[index]
                places = [(x + offset) * scale for x in xs]
                widths = width * scale
                align = "center"
            style: dict[str, Any] = {
                "color": color,
                "hatch": HATCHES[index % len(HATCHES)],
                # a histogram over others: each shows through
                "alpha": OVERLAID_OPACITY if index in overlaid else None,
                "edgecolor": "white",
                "linewidth": 0.5,
                "label": series.name,
                "align": align,
            }
            if chart.horizontal:
                bars = axes.barh(places, heights, left=bases.get(index, 0), height=widths, **style)
            else:
                bars = axes.bar(places, heights, bottom=bases.get(index, 0), width=widths, **style)
            handles.append(bars)
            continue
        x, y = ChartView.drawn_points(series, x_log=x_log, y_log=y_log)
        x = [value * scale for value in x]
        if isinstance(series, ScatterSeries):
            handles += axes.plot(
                x,
                y,
                linestyle="none",
                marker=MARKERS[index % len(MARKERS)],
                markersize=4,
                markeredgewidth=0.5,
                markeredgecolor="white",
                color=color,
                label=series.name,
            )
        elif isinstance(series, LineSeries):
            handles += _draw_line(axes, series, index, (x, y), color=color)
        else:
            assert_never(series)
    shown = (series for series in chart.series if series.key not in chart.hidden_series)
    for handle, series in zip(handles, shown):
        handle.set_label(series.name)  # one without a name got one of matplotlib's own
    return handles


def _draw_line(
    axes: Axes,
    series: LineSeries,
    index: int,
    points: tuple[list[float], list[float]],
    *,
    color: str,
) -> list[Any]:
    """Draw a line, the series at `index` of its chart, and get its handles for the legend."""
    x, y = points
    if series.step:  # as `step_points`: matplotlib would hold the y of a point without an x
        y = [value if math.isfinite(at) else math.nan for at, value in zip(x, y)]
    # a NaN is a gap in a matplotlib line too; its path simplification keeps what
    # shows at the figure's resolution, so a long series needs no thinning
    handles = axes.plot(
        x,
        y,
        linestyle=(
            LINE_STYLES[index % len(LINE_STYLES)]
            if series.style is None
            else _style_dashes(series.style)
        ),
        linewidth=1.2,
        color=color,
        label=series.name,
        # each value held until the next point
        drawstyle="steps-post" if series.step else "default",
    )
    # a line can't show a point alone between two gaps: a dot, out of the legend
    lone = _lone_points(x, y, is_step=series.step)
    if len(lone) > 0:
        axes.plot(
            [x[at] for at in lone],
            [y[at] for at in lone],
            linestyle="none",
            marker="o",
            markersize=3,
            color=color,
        )
    if series.fill:  # down to 0, e.g. a shape
        _fill_area(axes, series, x, y, color=series.fill_color or color)
    return handles


def _fill_area(
    axes: Axes, series: LineSeries, x: list[float], y: list[float], *, color: str
) -> None:
    """Fill between a line and 0, below each part of a line whose x turn back too."""
    import numpy as np  # noqa: PLC0415 (matplotlib's: the core imports without it)
    from matplotlib.patches import PathPatch  # noqa: PLC0415 (the report extra's)
    from matplotlib.path import Path  # noqa: PLC0415 (the report extra's)

    from composeui.core._chartarea import area_outlines, turns_back  # noqa: PLC0415 (NumPy)

    if series.step:  # matplotlib's own steps leave out the value held up to a gap
        x, y = ChartView.step_points(x, y)
    if not turns_back(np.asarray(x, dtype=float)):
        axes.fill_between(x, y, 0, color=color, linewidth=0)
        return
    xs, ys = area_outlines(np.asarray(x, dtype=float), np.asarray(y, dtype=float), 0)
    is_gap = np.isnan(xs)
    codes = np.full(len(xs), Path.LINETO, dtype=Path.code_type)
    codes[:1] = codes[1:][is_gap[:-1]] = Path.MOVETO  # none of a line with gaps alone
    outlines = Path(np.column_stack([xs, ys])[~is_gap], codes[~is_gap])
    axes.add_patch(PathPatch(outlines, facecolor=color, linewidth=0, zorder=1))


def _lone_points(xs: list[float], ys: list[float], *, is_step: bool) -> list[int]:
    """Get the indexes of a line's points with a gap, or no point, on each side.

    A step line holds each value until the next x: only a point without one can be alone.
    """
    drawn = [math.isfinite(x) and math.isfinite(y) for x, y in zip(xs, ys)]
    sides = zip([False, *drawn], drawn, [*drawn[1:], False])
    return [
        index
        for index, (before, is_drawn, after) in enumerate(sides)
        if is_drawn
        and not before
        and not after
        and not (is_step and index + 1 < len(xs) and math.isfinite(xs[index + 1]))
    ]


def _lay_out_axes(sides: dict[bool, Axes], chart: ChartView, *, x_log: bool) -> None:
    """Give the axes their scales and categories: horizontal, the x down the left side."""
    axes = sides[False]
    if x_log:
        axes.set_xscale("log")
    if chart.y.is_log:
        if chart.horizontal:
            axes.set_xscale("log")
        else:
            axes.set_yscale("log")
    if chart.y2.is_log:
        sides[True].set_yscale("log")
    if len(chart.categories) > 0:
        if chart.horizontal:
            axes.set_yticks(
                range(len(chart.categories)), [_plain(name) for name in chart.categories]
            )
        else:
            axes.set_xticks(
                range(len(chart.categories)), [_plain(name) for name in chart.categories]
            )
        axes.grid(visible=False, axis="y" if chart.horizontal else "x")
    if chart.horizontal:
        axes.invert_yaxis()  # the first x at the top


def _style_dashes(style: LineStyle) -> Any:
    """Get a line's dash pattern in `style`: a series' own, or a reference line's."""
    if style is LineStyle.SOLID:
        return "-"
    if style is LineStyle.DASHED:
        return (0, (5, 3))
    if style is LineStyle.DOTTED:
        return (0, (1, 2))
    if style is LineStyle.DASH_DOT:
        return (0, (5, 2, 1, 2))
    assert_never(style)


def _draw_reference_lines(
    sides: dict[bool, Axes], chart: ChartView
) -> list[tuple[ReferenceLine, Annotation]]:
    """Draw the chart's reference lines, labeled inside the axes, at their ends.

    Returns each line with its label, which `_hide_labels_past` hides once the range is
    set: matplotlib doesn't clip it.
    """
    labels: list[tuple[ReferenceLine, Annotation]] = []
    x_log = ChartView.is_x_log(chart.x, chart.categories, chart.series)
    lines = ChartView.drawn_lines(
        chart.reference_lines, x_log=x_log, y_log=chart.y.is_log, y2_log=chart.y2.is_log
    )
    for line in lines:
        axes = sides[line.is_on_y2]
        color = line.color or REFERENCE_LINE_COLOR
        style = _style_dashes(line.style)
        value = line.value * _x_scale(chart) if line.vertical else line.value
        # not in the legend, which names the series: its label is beside it
        if line.vertical != chart.horizontal:  # upright: at an x, or at a y horizontal
            axes.axvline(value, color=color, linestyle=style, linewidth=1)
            # at its top, left of it (now, after the data): the x in data, the y in the
            # axes' share
            label = axes.annotate(
                _plain(line.label),
                (value, 1),
                xycoords=axes.get_xaxis_transform(),
                xytext=(-3, -3),
                textcoords="offset points",
                ha="right",
                va="top",
                color=color,
            )
        else:
            axes.axhline(value, color=color, linestyle=style, linewidth=1)
            # at its right end, over it
            label = axes.annotate(
                _plain(line.label),
                (1, value),
                xycoords=axes.get_yaxis_transform(),
                xytext=(-3, 2),
                textcoords="offset points",
                ha="right",
                va="bottom",
                color=color,
            )
        labels.append((line, label))
    return labels


def _hide_labels_past(
    sides: dict[bool, Axes], labels: list[tuple[ReferenceLine, Annotation]], chart: ChartView
) -> None:
    """Hide the label of a reference line past the range shown, e.g. the axis' bounds."""
    for line, label in labels:
        axes = sides[line.is_on_y2]
        is_upright = line.vertical != chart.horizontal
        low, high = sorted(axes.get_xlim() if is_upright else axes.get_ylim())
        value = line.value * _x_scale(chart) if line.vertical else line.value
        label.set_visible(low <= value <= high)


def _x_scale(chart: ChartView) -> float:
    """Get matplotlib's x of the chart's 1: on a time axis, its days rather than seconds."""
    return 1 / SECONDS_PER_DAY if ChartView.is_x_time(chart.x, chart.categories) else 1.0


def _add_legend(
    figure: Figure, axes: Axes, handles: list[Artist | Container], *, is_inside: bool
) -> None:
    """Name the series, in their order, beside the axes when there are more than a few.

    Not `is_inside` (two y axes): beside them too. The place matplotlib finds in `axes`
    avoids what `axes` draws alone, not what the other y axis draws.
    """
    if len(handles) == 0:
        return
    if is_inside and len(handles) <= _INSIDE_LEGEND_MAX:
        _fill_legend(axes, handles)
    else:
        _fill_legend(figure, handles, loc="outside right upper")


def _fill_legend(
    owner: Axes | Figure,
    handles: list[Artist | Container],
    *,
    loc: Literal["best", "outside right upper"] = "best",
) -> None:
    """Show the legend of `owner`, which names each of `handles` by its label.

    One without a name is left out. matplotlib would leave out a name that starts with ``_``
    too: the legend is made with other names, then each entry gets its own.
    """
    handles = [handle for handle in handles if handle.get_label() != ""]
    if len(handles) == 0:
        return  # some versions of matplotlib refuse a legend of nothing
    legend = owner.legend(handles=handles, labels=["name"] * len(handles), loc=loc, frameon=False)
    for text, handle in zip(legend.get_texts(), handles):
        text.set_text(_plain(str(handle.get_label())))


def _plain(text: str) -> str:
    """Get `text` as a text that matplotlib shows as it is.

    matplotlib reads what is between two ``$`` as math.
    """
    return text.replace("$", r"\$")


def save_figure(figure: Figure, path: Path, options: ImageOptions = DEFAULT_OPTIONS) -> None:
    """Save `figure` to `path`, in the format its suffix names (see `FORMATS`)."""
    image_format = _format_of(path.suffix.lstrip("."))
    with image_style(options):
        figure.savefig(path, format=image_format, dpi=options.dpi)


def save_chart_image(
    chart: ChartLike,
    path: Path,
    options: ImageOptions = DEFAULT_OPTIONS,
) -> None:
    """Save `chart`'s figure to `path`, in the format its suffix names (see `FORMATS`)."""
    _format_of(path.suffix.lstrip("."))  # before drawing a figure it can't save
    save_figure(chart_figure(chart, options), path, options)


def chart_image_bytes(
    chart: ChartLike,
    image_format: str,
    options: ImageOptions = DEFAULT_OPTIONS,
) -> bytes:
    """Get `chart`'s figure as a file of `image_format`'s (see `FORMATS`), e.g. to send."""
    image_format = _format_of(image_format)
    figure = chart_figure(chart, options)
    buffer = io.BytesIO()
    with image_style(options):
        figure.savefig(buffer, format=image_format, dpi=options.dpi)
    return buffer.getvalue()


def image_name(title: str, image_format: str, untitled: str = "chart") -> str:
    """Get a file name for the image of a chart or a mesh view of `title`.

    The name keeps the title's letters, digits, spaces, "-" and "_", as any file system can
    hold it. Without a title, the name is `untitled`.
    """
    stem = "".join(
        character if character.isalnum() or character in " -_" else "_" for character in title
    ).strip()
    return f"{stem or untitled}.{image_format}"


def _format_of(image_format: str) -> str:
    image_format = image_format.lower()
    if image_format not in FORMATS:
        msg = f"Cannot save a chart's image as {image_format!r}: choose one of {FORMATS}."
        raise ValueError(msg)
    return image_format
