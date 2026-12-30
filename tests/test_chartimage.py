"""A chart drawn by matplotlib as a report's figure, the same whatever the backend."""

from __future__ import annotations

import contextlib
import datetime
import html
import math
import re
import struct
import threading
import warnings
from typing import TYPE_CHECKING, Any, cast

import attrs
import pytest

pytest.importorskip("matplotlib")
import matplotlib as mpl
import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.colors import to_hex, to_rgba
from matplotlib.lines import Line2D
from matplotlib.patches import Wedge

from composeui.core.chartcolors import OVERLAID_OPACITY
from composeui.core.chartimage import (
    REFERENCE_LINE_COLOR,
    REST_COLOR,
    SERIES_COLORS,
    ChartLike,
    ImageOptions,
    chart_figure,
    chart_image_bytes,
    image_name,
    image_style,
    save_chart_image,
)
from composeui.core.colorscale import ColorScale
from composeui.core.view import (
    Axis,
    BarMode,
    ChartView,
    HeatmapGrid,
    HeatmapView,
    LineSeries,
    LineStyle,
    PieChartView,
    ReferenceLine,
    Scale,
    Series,
    Slice,
)
from tests.charts import ChartPagesMainView
from tests.heatmaps import PICKUPS, HeatmapsMainView
from tests.piecharts import PiesMainView
from tests.pipechart import PipeChartMainView

if TYPE_CHECKING:
    from pathlib import Path

    from matplotlib.figure import Figure


def _pipe_chart() -> ChartView:
    view = PipeChartMainView()
    view.add_curve()
    view.pipe.diameter.value = 80
    view.add_curve()
    view.add_measurements()
    return view.chart


def test_the_figure_draws_the_chart_s_series_and_labels() -> None:
    chart = _pipe_chart()

    figure = chart_figure(chart, ImageOptions(x_range=(0.5, 1.5)))

    (axes,) = figure.axes
    assert axes.get_xlabel() == "Flow Rate (L/s)"
    assert axes.get_ylabel() == "Pressure Drop (kPa)"
    assert axes.get_title() == ""  # a report captions its figure itself
    assert axes.get_xlim() == (0.5, 1.5)
    assert (axes.get_xscale(), axes.get_yscale()) == ("linear", "linear")
    # the series', not the pump's reference line, which the legend leaves out
    lines = [line for line in axes.get_lines() if not str(line.get_label()).startswith("_")]
    assert all(isinstance(line, Line2D) for line in lines)
    assert [line.get_label() for line in lines] == [series.name for series in chart.series]
    model, other, measured = lines
    assert model.get_linestyle() != other.get_linestyle()  # told apart in black and white
    assert measured.get_linestyle() == "None"
    assert measured.get_marker() == "^"  # its own marker, the third series
    # the transitional flow's gap stays a gap
    assert any(math.isnan(y) for y in np.asarray(model.get_ydata()))
    legend = axes.get_legend()
    assert legend is not None
    assert [text.get_text() for text in legend.get_texts()] == [s.name for s in chart.series]


def test_the_title_and_log_axes_are_drawn_when_asked() -> None:
    chart = ChartView(
        title="Decay",
        x=Axis(scale=Scale.LOG),
        y=Axis(scale=Scale.LOG),
        series=[Series.line("Activity", [0, 1, 10, 100], [1, 1000, -1, 10])],
    )

    (axes,) = chart_figure(chart, ImageOptions(show_title=True)).axes

    assert axes.get_title() == "Decay"
    assert (axes.get_xscale(), axes.get_yscale()) == ("log", "log")
    line, dots = axes.get_lines()
    assert list(np.asarray(line.get_xdata())) == [1, 10, 100]  # no x of 0 on a log axis
    assert math.isnan(np.asarray(line.get_ydata())[1])  # no y of -1 either: a gap
    # alone on each side of it, which the line can't show: dots in its color, not in the legend
    assert (dots.get_marker(), dots.get_linestyle()) == ("o", "None")
    assert dots.get_color() == line.get_color()
    assert np.asarray(dots.get_xydata()).tolist() == [[1, 1000], [100, 10]]
    legend = axes.get_legend()
    assert legend is not None
    assert [text.get_text() for text in legend.get_texts()] == ["Activity"]


@pytest.mark.parametrize(
    ("y", "step", "dots"),
    [
        ([], False, []),
        ([5], False, [[0, 5]]),
        ([5, 6], False, []),
        ([1, math.nan, 3, math.inf, 5, 6], False, [[0, 1], [2, 3]]),
        ([1, 2, math.nan, math.nan, 5], False, [[4, 5]]),
        ([1, math.nan, 5], True, [[2, 5]]),  # 1 is held until the next x
    ],
)
def test_a_line_s_points_without_a_point_next_to_them_are_dots(
    y: list[float], step: bool, dots: list[list[float]]
) -> None:
    chart = ChartView(series=[Series.line("Run", range(len(y)), y, step=step)])

    (axes,) = chart_figure(chart).axes

    _line, *others = axes.get_lines()
    assert [place for other in others for place in np.asarray(other.get_xydata()).tolist()] == dots


def test_a_bar_chart_draws_a_group_of_bars_per_category() -> None:
    energy = ChartPagesMainView().router.chart.energy

    (axes,) = chart_figure(energy).axes

    heating, cooling = axes.containers
    assert [bar.get_height() for bar in heating] == [120, 80, 95]
    assert [bar.get_height() for bar in cooling] == [30, 45]  # none in the bedroom
    assert [bar.get_x() + bar.get_width() / 2 for bar in heating] == pytest.approx([-0.2, 0.8, 1.8])
    assert [label.get_text() for label in axes.get_xticklabels()] == [
        "Kitchen",
        "Bedroom",
        "Office",
    ]


@pytest.mark.parametrize("kind", ["chart", "heatmap"])
def test_the_names_along_the_bottom_are_spaced_where_they_would_touch(kind: str) -> None:
    hours = [f"{hour:02}:00" for hour in range(24)]
    view: ChartView | HeatmapView = (
        ChartView(categories=hours, series=[Series.bars("Pickups", list(range(24)))])
        if kind == "chart"
        else HeatmapView(grid=HeatmapGrid([list(range(24))], columns=hours, rows=["Mon"]))
    )

    figure = chart_figure(view)

    figure.draw_without_rendering()
    labels = [label for label in figure.axes[0].get_xticklabels() if label.get_text()]
    assert [label.get_text() for label in labels] in (hours[::2], hours[::3], hours[::4])
    boxes = [label.get_window_extent() for label in labels]
    assert all(before.x1 < after.x0 for before, after in zip(boxes, boxes[1:]))

    # the part that the user zoomed into, and it alone
    zoomed = chart_figure(view, ImageOptions(x_range=(5.5, 9.5))).axes[0]
    assert zoomed.get_xlim() == (5.5, 9.5)
    assert [label.get_text() for label in zoomed.get_xticklabels()][6:10] == hours[6:10]


@pytest.mark.parametrize(
    ("width", "step"), [(20, 1), (30, 1), (31, 2), (61, 3), (1000, 5)], ids=str
)
def test_an_axis_writes_one_name_in_as_many_as_its_widest_covers(width: int, step: int) -> None:
    # 5 names, 30 apart: one is written, however wide
    assert ChartView.name_step(width, 30, 5) == step


def test_a_heatmap_without_rows_writes_no_name_at_another_place() -> None:
    grid = HeatmapGrid([], columns=["Mon", "Tue"], rows=[])

    (axes, _bar) = chart_figure(HeatmapView(grid=grid)).axes

    assert "Tue" not in [label.get_text() for label in axes.get_xticklabels()]


def test_a_line_is_drawn_over_the_bars_of_the_same_categories() -> None:
    orders = ChartPagesMainView().router.chart.orders

    (axes,) = chart_figure(orders).axes

    shop, online = axes.containers
    (target,) = axes.get_lines()
    # only the bars share a category's room: the line stands at the categories
    assert [bar.get_x() + bar.get_width() / 2 for bar in shop] == pytest.approx([-0.2, 0.8, 1.8])
    assert [bar.get_x() + bar.get_width() / 2 for bar in online] == pytest.approx([0.2, 1.2, 2.2])
    assert list(np.asarray(target.get_xdata())) == [0, 1, 2]
    assert target.get_zorder() > shop[0].get_zorder()
    legend = axes.get_legend()
    assert legend is not None
    assert [text.get_text() for text in legend.get_texts()] == ["Shop", "Target", "Online"]
    assert [label.get_text() for label in axes.get_xticklabels()] == ["Jan", "Feb", "Mar"]


def test_a_series_on_the_second_y_axis_is_drawn_against_an_axis_at_the_right() -> None:
    sales = ChartPagesMainView().router.chart.sales

    figure = chart_figure(sales, ImageOptions(y2_range=(1, 100)))

    left, right = figure.axes
    (units,) = left.containers
    assert [bar.get_height() for bar in units] == [120, 150, 90]
    assert left.get_yscale() == "linear"
    assert (right.get_ylabel(), right.get_yscale(), right.get_ylim()) == (
        "Revenue (k€)",
        "log",
        pytest.approx((1, 100)),
    )
    # on its own axis' log: month 3's 0 is a gap; the target there, the break-even nowhere
    revenue, target = right.get_lines()
    assert list(np.asarray(revenue.get_ydata())) == [3.2, 41, pytest.approx(math.nan, nan_ok=True)]
    assert list(np.asarray(target.get_ydata())) == [200, 200]
    (minimum,) = left.get_lines()
    assert list(np.asarray(minimum.get_ydata())) == [100, 100]
    # beside the plot, whose two axes each draw a part of what it shows
    assert left.get_legend() is None
    assert right.get_legend() is None
    assert [text.get_text() for text in figure.legends[0].get_texts()] == ["Units", "Revenue"]


def test_an_axis_shows_the_app_s_bounds_under_the_user_s_zoom() -> None:
    page = ChartPagesMainView().router.chart
    load = page.load

    (axes,) = chart_figure(load).axes

    assert axes.get_xlim() == (0, 10)
    bottom, top = axes.get_ylim()
    assert (bottom, top >= 20) == (0, True)  # from 0; up to the maximum's line
    # the line past the x bounds isn't drawn there, nor its label
    shown = [text.get_text() for text in axes.texts if text.get_visible()]
    assert shown == ["Max: 20"]
    # the user's zoom, past the bounds
    (zoomed,) = chart_figure(load, ImageOptions(x_range=(-5, 20))).axes
    assert zoomed.get_xlim() == (-5, 20)
    assert [text.get_text() for text in zoomed.texts if text.get_visible()] == ["Max: 20", "Late"]
    # the right axis' bounds, only with a right axis: not the left one's then
    page.sales.y2 = attrs.evolve(page.sales.y2, maximum=100)
    _left, right = chart_figure(page.sales).axes
    assert right.get_ylim()[1] == pytest.approx(100)
    load.y2 = Axis(maximum=1)
    (unchanged,) = chart_figure(load).axes
    assert unchanged.get_ylim() == (bottom, top)
    # an x axis of categories: its own range, whatever the bounds
    orders = page.orders
    (drawn,) = chart_figure(orders).axes
    orders.x = Axis(minimum=1, maximum=2)
    (bounded,) = chart_figure(orders).axes
    assert bounded.get_xlim() == drawn.get_xlim()


def test_a_time_axis_shows_dates_in_utc() -> None:
    visits = ChartPagesMainView().router.chart.visits
    first_day = (datetime.date(2026, 11, 1) - datetime.date(1970, 1, 1)).days

    figure = chart_figure(visits)

    (axes,) = figure.axes
    # matplotlib's dates are days: each bar on its day, the release at noon
    (bars,) = axes.containers
    assert [bar.get_x() + bar.get_width() / 2 for bar in bars] == pytest.approx(
        [first_day + day for day in range(7)]
    )
    trend, release = axes.get_lines()
    assert list(np.asarray(trend.get_xdata())) == pytest.approx([first_day, first_day + 6])
    assert list(np.asarray(release.get_xdata())) == pytest.approx([first_day + 3.5] * 2)
    figure.canvas.draw()
    labels = [label.get_text() for label in axes.get_xticklabels() if label.get_text()]
    assert "Nov" in labels
    assert axes.xaxis.get_major_formatter().get_offset() == "2026-Nov"


def test_stacked_bars_stand_on_the_values_before_them() -> None:
    balance = ChartPagesMainView().router.chart.balance

    left, right = chart_figure(balance).axes

    heating, cooling, solar = left.containers
    assert [bar.get_y() for bar in cooling] == [120, 95]  # on the heating
    assert [(bar.get_y(), bar.get_height()) for bar in solar] == [(0, -40), (0, -20), (0, -60)]
    # each axis' stack in its own slot, beside the other
    (visits,) = right.containers
    assert heating[0].get_x() + heating[0].get_width() == pytest.approx(visits[0].get_x())
    bottom, top = left.get_ylim()
    assert (bottom <= -60, top >= 150) == (True, True)  # the stacks' totals


def test_a_hidden_series_is_left_out_the_others_keeping_their_places_and_colors() -> None:
    balance = ChartPagesMainView().router.chart.balance
    balance.hidden_series = ["Heating"]

    figure = chart_figure(balance)

    cooling, _solar = figure.axes[0].containers
    assert [bar.get_y() for bar in cooling] == [120, 95]  # over the heating's room
    assert cooling[0].get_facecolor() == to_rgba(SERIES_COLORS[1])
    (legend,) = figure.legends
    assert [text.get_text() for text in legend.get_texts()] == [
        "Cooling",
        "Solar",
        "Target",
        "Guests",
    ]


def test_histograms_draw_a_bar_across_each_bin_each_showing_through() -> None:
    durations = ChartPagesMainView().router.chart.durations

    (axes,) = chart_figure(durations).axes

    before, after = axes.containers
    # from where each bin starts to where it ends, whatever its width
    assert [(bar.get_x(), bar.get_width()) for bar in before] == [
        (0, 10),
        (10, 10),
        (20, 20),
        (40, 40),
    ]
    assert [bar.get_height() for bar in after] == [3, 7, 7, 3]
    assert {bar.get_alpha() for bar in [*before, *after]} == {OVERLAID_OPACITY}
    assert axes.get_xlim()[1] >= 80

    durations.horizontal = True
    durations.bar_mode = BarMode.STACKED
    (axes,) = chart_figure(durations).axes
    before, after = axes.containers
    # across the bins down the left side, the after's on the before's, solid
    assert [(bar.get_y(), bar.get_height()) for bar in after] == [
        (0, 10),
        (10, 10),
        (20, 20),
        (40, 40),
    ]
    assert [bar.get_x() for bar in after] == [6, 9, 5, 1.5]
    assert {bar.get_alpha() for bar in after} == {None}


def test_horizontal_bars_lie_along_the_x_axis_the_first_category_at_the_top() -> None:
    pickups = ChartPagesMainView().router.chart.pickups
    pickups.bar_mode = BarMode.STACKED

    (axes,) = chart_figure(pickups).axes

    weekdays, weekends = axes.containers
    # from where the values before them end, in one slot of each station, down the side
    assert [(bar.get_x(), bar.get_width()) for bar in weekends] == [(40, 25), (65, 50), (30, 20)]
    assert [bar.get_y() for bar in weekdays] == pytest.approx([-0.4, 0.6, 1.6])
    assert weekdays[0].get_height() == pytest.approx(0.8)
    bottom, top = axes.get_ylim()
    assert bottom > top  # the first station at the top
    assert [label.get_text() for label in axes.get_yticklabels()] == ["North", "Centre", "South"]
    assert (axes.get_xlabel(), axes.get_ylabel()) == ("Pickups (k)", "Station")
    assert all(label.get_text().isdecimal() for label in axes.get_xticklabels())
    # the goal, a number of pickups, upright; the split, at an x, across
    goal, split = axes.lines
    assert list(np.asarray(goal.get_xdata())) == [55, 55]
    assert list(np.asarray(split.get_ydata())) == [1.5, 1.5]
    assert axes.get_xlim()[1] >= 115  # the stacks' totals
    # the user's zoom: the x's range down the side, the y's along the bottom
    zoomed = chart_figure(pickups, ImageOptions(x_range=(0.5, 2.5), y_range=(0, 60))).axes[0]
    assert (zoomed.get_ylim(), zoomed.get_xlim()) == ((2.5, 0.5), (0, 60))
    pickups.bar_mode = BarMode.GROUPED
    pickups.y = attrs.evolve(pickups.y, scale=Scale.LOG)
    assert chart_figure(pickups).axes[0].get_xscale() == "log"  # the pickups' axis


def test_bars_without_categories_stand_at_their_x_on_a_linear_axis() -> None:
    ages = ChartPagesMainView().router.chart.ages

    (axes,) = chart_figure(ages).axes

    (people,) = axes.containers
    # as wide as its share of the smallest step between two x, 10
    assert [(bar.get_x(), bar.get_width()) for bar in people] == [
        pytest.approx((6, 8)),
        pytest.approx((16, 8)),
        pytest.approx((36, 8)),
    ]
    assert axes.get_xscale() == "linear"  # bars: never a log axis, even when asked


def test_a_line_with_its_own_style_takes_it_over_its_place_s_pattern() -> None:
    styles = [LineStyle.DASHED, LineStyle.SOLID, LineStyle.DOTTED, LineStyle.DASH_DOT, None]
    chart = ChartView(
        series=[
            Series.line(f"Run {index}", [0, 1], [index, index], style=style)
            for index, style in enumerate(styles)
        ]
    )

    (axes,) = chart_figure(chart).axes

    # each line's lengths of dash and gap, in turn; None: solid
    dashed, solid, dotted, dash_dot, unstyled = (
        # matplotlib has no public call for it, nor a type
        cast("Any", line)._unscaled_dash_pattern[1]  # noqa: SLF001
        for line in axes.get_lines()
    )
    assert solid is None  # though the second line's place is dashed
    assert len(dashed) == len(dotted) == 2
    assert dashed[0] > dashed[1]  # long dashes
    assert dotted[0] < dotted[1]  # dots, shorter than their gaps
    assert len(dash_dot) == 4
    # its place's own pattern, the fifth
    assert unstyled is not None
    assert unstyled not in (dashed, dotted, dash_dot)


def test_many_series_are_named_beside_the_data() -> None:
    chart = ChartView(
        series=[Series.line(f"Run {index}", [0, 1], [index, index]) for index in range(5)]
    )

    figure = chart_figure(chart)

    assert figure.axes[0].get_legend() is None
    assert len(figure.legends) == 1


def test_a_pie_chart_draws_its_slices_clockwise_from_the_top_its_shares_in_the_legend() -> None:
    pies = PiesMainView().pies
    # a pie has no zoom: the ranges of a chart's image change nothing
    figure = chart_figure(pies.expenses, ImageOptions(x_range=(5, 6), show_title=True))

    (axes,) = figure.axes
    wedges = [patch for patch in axes.patches if isinstance(patch, Wedge)]
    # matplotlib's angles: counterclockwise from the right; Rent from the top to the bottom
    assert [(wedge.theta1, wedge.theta2) for wedge in wedges] == [
        (-90, 90),
        (-180, -90),
        (pytest.approx(-216), -180),
        (-270, pytest.approx(-216)),
    ]
    assert {wedge.r for wedge in wedges} == {1}
    assert {wedge.width for wedge in wedges} == {0.5}  # the ring the hole leaves
    assert [wedge.get_facecolor() for wedge in wedges] == [
        to_rgba(color) for color in (*SERIES_COLORS[:3], REST_COLOR)
    ]
    # told apart in black and white too, but the rest
    assert [wedge.get_hatch() for wedge in wedges] == [None, "//", "..", None]
    (legend,) = figure.legends
    assert [text.get_text() for text in legend.get_texts()] == [
        "Rent: 500 (50%)",
        "Food: 250 (25%)",
        "Transport: 100 (10%)",
        "Other: 150 (15%)",
    ]
    assert axes.get_title() == "Expenses"
    assert axes.get_xlim() == axes.get_ylim()  # round
    # a slice of the app's color, a whole pie without a hole
    votes = chart_figure(pies.votes)
    yes, _no = votes.axes[0].patches
    assert isinstance(yes, Wedge)
    assert (yes.get_facecolor(), yes.width) == (to_rgba("#228833"), 1)  # to the center
    assert votes.legends[0].get_texts()[0].get_text() == "Yes: 60 (60%)"
    # nothing drawn yet, e.g. before a job's values: no slice, no legend
    pies.votes.slices = [Slice("None yet", 0)]
    empty = chart_figure(pies.votes)
    assert (len(empty.axes[0].patches), empty.legends) == (0, [])


def test_a_pie_chart_saves_as_a_vector_image_with_its_text(tmp_path: Path) -> None:
    save_chart_image(PiesMainView().pies.votes, tmp_path / "votes.svg")

    svg = (tmp_path / "votes.svg").read_text()
    assert "Yes: 60 (60%)" in svg


def test_a_png_is_as_large_as_its_millimetres_at_its_resolution(tmp_path: Path) -> None:
    path = tmp_path / "pressure.png"

    save_chart_image(_pipe_chart(), path, ImageOptions(width_mm=50.8, height_mm=25.4, dpi=100))

    content = path.read_bytes()
    assert content.startswith(b"\x89PNG")
    width, height = struct.unpack(">II", content[16:24])
    assert (width, height) == (200, 100)  # 2 by 1 inches


def test_vector_images_keep_their_text_as_text(tmp_path: Path) -> None:
    chart = _pipe_chart()
    defaults = dict(mpl.rcParams)

    svg = chart_image_bytes(chart, "svg").decode()
    save_chart_image(chart, tmp_path / "pressure.pdf")

    assert "<text" in svg
    assert "Flow Rate (L/s)" in svg
    pdf = (tmp_path / "pressure.pdf").read_bytes()
    assert pdf.startswith(b"%PDF")
    assert b"/FontFile2" in pdf  # TrueType embedded, not outlines
    assert dict(mpl.rcParams) == defaults  # its settings were its own


def test_an_image_shows_the_app_s_texts_as_they_are() -> None:
    """Not as math between two ``$``, nor left out of the legend for its first ``_``."""
    chart = ChartView(
        title="US$ against CA$",
        x=Axis("Price ($)", unit="$"),
        y=Axis(r"$\frac$"),
        y2=Axis("$y2$"),
        series=[
            Series.line("_raw $a$", [0, 1], [0, 1]),
            Series.line("", [0, 1], [1, 2]),  # without a name
            Series.line("Right", [0, 1], [1, 2], on_y2=True),
        ],
        reference_lines=[
            ReferenceLine(1, label="$limit$"),
            ReferenceLine(0.5, label="$start$", vertical=True),
        ],
    )
    texts = _svg_texts(chart)
    assert {chart.title, "Price ($) ($)", r"$\frac$", "$y2$", "$limit$", "$start$"} <= texts
    assert {"_raw $a$", "Right"} <= texts
    assert not any(text.startswith("_child") for text in texts)

    with warnings.catch_warnings():
        warnings.simplefilter("error")  # matplotlib's, for a legend of nothing
        unnamed = chart_figure(ChartView(series=[Series.line("", [0, 1], [0, 1])]))
    assert unnamed.axes[0].get_legend() is None

    bars = Series.bars("_b", [1, 2])
    assert {"$a$", "_c", "_b"} <= _svg_texts(ChartView(categories=["$a$", "_c"], series=[bars]))
    alone = ChartView(categories=["$a$"], series=[Series.bars("One", [1])])
    assert "$a$" in _svg_texts(alone)
    lying = ChartView(categories=["$a$", "_c"], series=[bars], horizontal=True)
    assert {"$a$", "_c", "_b"} <= _svg_texts(lying)

    pie = PieChartView(title="$pie$", slices=[Slice("_a $b$", 1), Slice("c", 1)])
    assert {"$pie$", "_a $b$: 1 (50%)"} <= _svg_texts(pie)

    heatmap = HeatmapView(
        title="$map$",
        x=Axis("$x$"),
        y=Axis("$y$"),
        grid=HeatmapGrid([[0], [2]], columns=["$a$"], rows=["$r$", "b"]),
        value_format="${:.0f}$",
        show_values=True,
        legend_title="$l$",
    )
    shown = {"$map$", "$x$", "$y$", "$a$", "$r$", "$0$", "$2$", "$l$"}
    assert shown <= _svg_texts(heatmap)


def _svg_texts(chart: ChartLike) -> set[str]:
    """Get the texts that the image of `chart` shows: one read as math is in several pieces."""
    svg = chart_image_bytes(chart, "svg", ImageOptions(show_title=True)).decode()
    return {html.unescape(text) for text in re.findall(r"<text[^>]*>([^<]*)</text>", svg)}


def test_overlapping_exports_keep_their_settings_and_restore_the_global_ones() -> None:
    defaults = dict(mpl.rcParams)
    first_entered, first_may_read, first_exited, second_entered = (
        threading.Event(),
        threading.Event(),
        threading.Event(),
        threading.Event(),
    )
    sizes: dict[str, float] = {}

    def first() -> None:
        with contextlib.suppress(ValueError), image_style(ImageOptions(font_size=20)):
            first_entered.set()
            first_may_read.wait(10)
            sizes["first"] = mpl.rcParams["font.size"]
            msg = "an export that fails"
            raise ValueError(msg)
        first_exited.set()

    def second() -> None:
        with image_style(ImageOptions(font_size=30)):
            second_entered.set()
            first_exited.wait(10)  # inside its block while the first one ends, if it can be
            sizes["second"] = mpl.rcParams["font.size"]

    threads = [threading.Thread(target=first), threading.Thread(target=second)]
    threads[0].start()
    assert first_entered.wait(10)
    threads[1].start()
    second_entered.wait(0.2)  # time for the second to change the settings, if it can
    first_may_read.set()
    for thread in threads:
        thread.join(20)

    assert sizes == {"first": 20, "second": 30}
    assert dict(mpl.rcParams) == defaults


def test_an_unknown_format_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="'jpg'"):
        save_chart_image(_pipe_chart(), tmp_path / "pressure.jpg")


def test_an_image_is_named_after_its_chart_s_title() -> None:
    assert image_name("Drop / Flow: 50 mm", "pdf") == "Drop _ Flow_ 50 mm.pdf"
    assert image_name("", "png") == "chart.png"


def test_a_series_of_its_own_color_is_drawn_so_filled_down_to_0() -> None:
    chart = ChartView(
        series=[
            Series.line("Oval", [0, 1], [1, 1], color="#ffd700", fill=True),
            Series.line("Theme", [0, 1], [2, 2]),
        ]
    )

    (axes,) = chart_figure(chart).axes

    oval, theme = axes.get_lines()
    assert oval.get_color() == "#ffd700"
    assert theme.get_color() == "#D55E00"  # Okabe and Ito's second
    (filled,) = axes.collections  # the oval's alone
    np.testing.assert_allclose(np.asarray(filled.get_facecolor()), [to_rgba("#ffd700")])


def test_a_series_fill_color_paints_its_area_under_a_line_of_its_own_color() -> None:
    chart = ChartView(
        series=[
            Series.line("Load", [0, 1], [1, 1], color="#6096dd", fill=True, fill_color="#e2ebf7")
        ]
    )

    (axes,) = chart_figure(chart).axes

    (line,) = axes.get_lines()
    assert line.get_color() == "#6096dd"
    (filled,) = axes.collections
    np.testing.assert_allclose(np.asarray(filled.get_facecolor()), [to_rgba("#e2ebf7")])


def test_reference_lines_are_styled_labeled_and_in_range() -> None:
    chart = ChartPagesMainView().router.chart.chart  # its lines past its data
    chart.y = attrs.evolve(chart.y, scale=Scale.LOG)
    chart.reference_lines = [*chart.reference_lines, ReferenceLine(-1, "Never")]

    (axes,) = chart_figure(chart).axes

    _inlet, maximum, minimum, now = axes.get_lines()
    assert (list(np.asarray(maximum.get_ydata())), list(np.asarray(now.get_xdata()))) == (
        [4.6, 4.6],
        [2.3, 2.3],
    )
    assert maximum.get_color() == "#d03030"
    assert now.get_color() == REFERENCE_LINE_COLOR
    assert maximum.get_linestyle() == "-"  # solid, as asked
    assert minimum.get_linestyle() == now.get_linestyle() == "--"  # dotted, then dashed
    # shown, though past the data; -1, on a log axis, isn't drawn
    assert axes.get_ylim()[1] > 4.6
    assert [text.get_text() for text in axes.texts] == ["Max: 4.6", "Min: 0.6", "Now"]
    legend = axes.get_legend()
    assert legend is not None
    assert [text.get_text() for text in legend.get_texts()] == ["Inlet"]


def test_a_step_series_is_drawn_in_steps_its_fill_a_step_area() -> None:
    jobs = ChartPagesMainView().router.chart.jobs

    (axes,) = chart_figure(jobs).axes

    running, queued, _deadline = axes.get_lines()  # and the vertical line at 10 h
    assert running.get_drawstyle() == queued.get_drawstyle() == "steps-post"
    (area,) = axes.collections  # the running jobs', filled
    # its outline's corners: each count held until the next change, e.g. 1 from 0 to 2
    corners = {(float(x), float(y)) for x, y in np.asarray(area.get_paths()[0].vertices)}
    assert {(0, 1), (2, 1), (2, 3), (5, 3)} <= corners


def _red_of(figure: Figure) -> Any:
    """Get which pixels of `figure` are red, such as an area under a blue line."""
    canvas = FigureCanvasAgg(figure)
    canvas.draw()
    red, green, blue, _opacity = np.moveaxis(np.asarray(canvas.buffer_rgba()), 2, 0)
    return (red > 120) & (green < 60) & (blue < 60)


def _filled_at(line: LineSeries, points: list[tuple[float, float]]) -> list[bool]:
    """Tell whether the area of a chart of `line`, filled in red, holds each point."""
    figure = chart_figure(ChartView(series=[line]))
    is_red = _red_of(figure)
    (axes,) = figure.axes
    places = [axes.transData.transform(point) for point in points]
    return [bool(is_red[len(is_red) - 1 - round(row), round(column)]) for column, row in places]


@pytest.mark.parametrize("step", [False, True])
def test_a_filled_line_that_goes_back_is_filled_down_to_0_under_all_of_it(*, step: bool) -> None:
    # a loop from 1 to 3, with a gap before its last point
    x, y = [0, 2, 4, 2, 0, 5, 6], [2, 3, 2, 1, 2, math.nan, 1]
    line = Series.line("Load", x, y, color="#0000d0", fill=True, fill_color="#d00000", step=step)

    # in the loop and under it, on each side
    inside = [(x, y) for x in (1.1, 2.9) for y in (0.3, 0.8, 1.8)]
    assert all(_filled_at(line, inside))
    # not over it nor in the gap; up to a slanted side, or to the value that a step holds
    points = [(1.1, 3.05), (5.5, 0.5), (1.1, 2.3), (2.9, 2.8)]
    assert _filled_at(line, points) == [False, False, not step, step]


def test_a_filled_line_is_filled_under_the_part_that_goes_back_over_the_rest() -> None:
    line = Series.line(
        "Load", [0, 4, 2], [1, 1, 3], color="#0000d0", fill=True, fill_color="#d00000"
    )

    assert _filled_at(line, [(1, 0.5), (3, 0.5), (2.5, 1.5), (1.5, 1.5)]) == [True] * 3 + [False]


def test_a_step_line_draws_nothing_of_a_point_without_an_x() -> None:
    line = Series.line("Load", [0, math.nan, 2, 5], [1, 9, 2, 3], color="#d00000", step=True)
    figure = chart_figure(ChartView(series=[line]))
    is_red = _red_of(figure)
    (axes,) = figure.axes
    # the point before it as a dot, not a rise from 9 at the next one
    places = [axes.transData.transform(point) for point in [(0, 1), (3.5, 2), (2, 5)]]
    drawn = [is_red[len(is_red) - 1 - round(y), round(x)] for x, y in places]
    assert drawn == [True, True, False]


def test_a_filled_step_line_is_filled_up_to_its_gaps() -> None:
    y = [1, 3, math.nan, 2, math.nan]
    line = Series.line("Load", range(5), y, fill=True, fill_color="#d00000", step=True)

    points = [(0.5, 0.5), (1.5, 1.5), (3.5, 1), (2.5, 1), (0.5, 2), (3.5, 2.5)]
    assert _filled_at(line, points) == [True] * 3 + [False] * 3


def test_a_filled_line_that_goes_back_with_gaps_alone_fills_nothing() -> None:
    line = Series.line("Load", [0, 1, 0], [math.nan] * 3, fill=True, fill_color="#d00000")

    assert not _red_of(chart_figure(ChartView(series=[line]))).any()


def test_a_log_bar_chart_draws_its_bars_on_a_log_axis() -> None:
    energy = ChartPagesMainView().router.chart.energy
    energy.y = attrs.evolve(energy.y, scale=Scale.LOG)

    (axes,) = chart_figure(energy).axes

    assert axes.get_yscale() == "log"


def test_a_chart_without_series_names_none() -> None:
    (axes,) = chart_figure(ChartView(title="Empty")).axes

    assert axes.get_legend() is None


def test_without_matplotlib_drawing_an_image_says_what_to_install(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("composeui.core.chartimage.is_available", lambda: False)

    with pytest.raises(ImportError, match=r"composeui\[report\]"):
        chart_figure(_pipe_chart())


def test_a_heatmap_s_figure_paints_its_cells_writes_the_values_that_fit_and_its_legend() -> None:
    view = HeatmapsMainView().heatmaps.pickups

    figure = chart_figure(view, ImageOptions(width_mm=160, height_mm=100))

    axes, bar = figure.axes
    (mesh,) = axes.collections
    colors = HeatmapView.cell_colors(PICKUPS, view.color_scale)
    # by row, the first at the top; the empty cell without paint
    expected = [
        (0, 0, 0, 0) if color is None else to_rgba(color) for row in colors for color in row
    ]
    assert np.allclose(np.asarray(mesh.get_facecolor()), expected)
    assert axes.get_title() == ""  # by default: a report captions its figures
    assert axes.yaxis_inverted()
    assert [tick.get_text() for tick in axes.get_yticklabels()] == ["Mon", "Tue", "Wed"]
    assert [tick.get_text() for tick in axes.get_xticklabels()] == ["0h", "6h", "12h", "18h"]
    assert (axes.get_xlabel(), axes.get_ylabel()) == ("Hour", "Day")
    texts = {text.get_text(): text.get_color() for text in axes.texts}
    assert sorted(texts, key=float) == [
        "0",
        "5",
        "10",
        "15",
        "20",
        "30",
        "40",
        "50",
        "70",
        "80",
        "100",
    ]
    assert (texts["0"], texts["100"]) == ("#ffffff", "#000000")  # on dark violet, on yellow
    assert bar.get_xlabel() == "Pickups"
    assert [tick.get_text() for tick in bar.get_xticklabels()] == [
        "0",
        "20",
        "40",
        "60",
        "80",
        "100",
    ]

    # 40 columns: a cell of 4 mm, which "1" fits, not "1000"
    view.grid = HeatmapGrid([[1, 1000] * 20], columns=range(40), rows=["only"])

    narrow = chart_figure(view)

    assert {text.get_text() for text in narrow.axes[0].texts} == {"1"}


def test_a_heatmap_s_figure_shows_its_title_the_zoom_and_values_in_the_app_s_format_and_color() -> (
    None
):
    view = HeatmapsMainView().heatmaps.pickups
    view.value_format = "{:.1f}"
    view.value_color = "#ff0000"

    figure = chart_figure(
        view, ImageOptions(x_range=(0.5, 2.5), y_range=(-0.5, 1.5), show_title=True)
    )

    axes = figure.axes[0]
    assert axes.get_title() == "Pickups"
    assert axes.get_xlim() == (0.5, 2.5)
    assert axes.get_ylim() == (1.5, -0.5)  # still the first row at the top
    assert {text.get_color() for text in axes.texts} == {"#ff0000"}
    assert "10.0" in [text.get_text() for text in axes.texts]
    numbers = chart_figure(HeatmapsMainView().heatmaps.sweep).axes[0]
    assert not numbers.yaxis_inverted()  # the first row of numbers at the bottom
    assert list(numbers.texts) == []  # values not shown


def test_an_empty_heatmap_s_figure_has_its_axes_alone() -> None:
    figure = chart_figure(HeatmapView(title="Nothing yet"))

    axes, bar = figure.axes
    assert list(axes.collections) == []
    assert bar.get_xticklabels() == []  # no range: no ticks


def test_a_heatmap_s_figure_shows_the_bands_of_its_scale_in_its_legend() -> None:
    view = HeatmapsMainView().heatmaps.pickups
    view.color_scale = ColorScale.sequential(bands=4)
    figure = chart_figure(view, ImageOptions(width_mm=160, height_mm=100))
    figure.canvas.draw()
    painted = np.asarray(figure.axes[1].collections[-1].get_facecolor())
    assert [to_hex(color) for color in painted] == view.color_scale.table(4)
