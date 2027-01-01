"""Tests of the Textual chart."""

from __future__ import annotations

import attrs
import pytest

pytest.importorskip("textual")
pytest.importorskip("textual_fspicker")

import importlib
import math
import re
from typing import TYPE_CHECKING, Any, Protocol, cast

from hypothesis import example, given
from hypothesis import strategies as st
from rich.style import Style
from rich.text import Text
from textual.app import App, ComposeResult
from textual.widget import Widget
from textual.widgets import Input
from typing_extensions import override

from composeui.core import chartimage
from composeui.core.chartcolors import REST_COLORS, SERIES_COLORS, series_color
from composeui.core.colorscale import ColorScale
from composeui.core.registry import RendererType
from composeui.core.view import (
    AnySeries,
    Axis,
    BarMode,
    BarSeries,
    ChartRegion,
    HeatmapGrid,
    HeatmapView,
    LineStyle,
    ReferenceLine,
    Scale,
    Series,
)
from composeui.textualcore._renderers.charts import MIN_HEATMAP_ROWS
from composeui.textualcore._renderers.navigation import TextualMainRenderer
from composeui.textualcore.textualrenderer import PIXELS_PER_ROW, TextualWidgetRenderer
from composeui.textualcore.theme import DARK_THEME, LIGHT_THEME
from composeui.textualcore.widgets import composechartfill
from composeui.textualcore.widgets.composechart import ComposeChart
from composeui.textualcore.widgets.composechartfill import fill_data, plotext_fill
from composeui.textualcore.widgets.composecolorlegend import ComposeColorLegend
from composeui.textualcore.widgets.composeheatmap import ComposeHeatmap
from composeui.textualcore.widgets.composepiechart import ComposePie, ComposePieChart
from tests.batman import BatmanMainView
from tests.charts import ChartPagesMainView
from tests.colorscales import ColorsMainView
from tests.growth import growth
from tests.heatmaps import PICKUPS, HeatmapsMainView
from tests.piecharts import PiesMainView
from tests.pipechart import MEASUREMENTS, PipeChartMainView
from tests.textualcore.support import _app_of, _names, _wait_until, _widget

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from textual.pilot import Pilot

    from composeui.core.chartimage import ImageOptions
    from composeui.core.view import ChartView


class _PlotMonitor(Protocol):
    marker: list[list[str]]
    label: list[str | None]
    lines: list[bool]
    x: list[list[float]]
    y: list[list[float]]
    xscale: list[str]
    yscale: list[str]
    #: by the y axis' side: the left's, then the right's
    ylabel: list[str | None]
    #: each plot's y axis: "left" or "right"
    yside: list[str]
    #: by the y axis' side: the ticks given, and their labels
    yticks: list[list[float] | None]
    ylabels: list[list[str] | None]
    #: by the x axis' side: the bottom's, then the top's
    xlabels: list[list[str] | None]
    #: each text drawn, such as a reference line's label
    text: list[str]
    hcoord: list[list[float]]
    vcoord: list[list[float]]
    #: the ranges drawn, by side: the bottom's then the top's, the left's then the right's
    xlim: list[list[float]]
    ylim: list[list[float]]
    hcolors: list[list[tuple[int, int, int]]]
    color: list[list[tuple[int, int, int]]]
    fillx: list[float | bool]


class _PlotFigure(Protocol):
    _active: _PlotFigure
    monitor: _PlotMonitor


def _plot_monitor(chart: ComposeChart) -> _PlotMonitor:
    # textual-plotext's stubs omit the private state these rendering checks inspect.
    figure = cast("_PlotFigure", chart.plt)
    return figure._active.monitor  # noqa: SLF001 (plotext has no public monitor API)


def _y_tick_labels(plotted: _PlotMonitor) -> dict[float, str]:
    """Get the label of each tick given to the left y axis."""
    return dict(zip(plotted.yticks[0] or [], plotted.ylabels[0] or []))


@pytest.mark.asyncio
async def test_a_series_fill_color_paints_its_area_under_a_line_of_its_own_color() -> None:
    view = PipeChartMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    assert isinstance(view.chart.renderer, TextualWidgetRenderer)
    chart = view.chart.renderer.widget
    assert isinstance(chart, ComposeChart)

    async with app.run_test(size=(120, 60)) as pilot:
        await pilot.pause()
        view.chart.series = [
            Series.line("Load", [0, 1], [1, 1], color="#6096dd", fill=True, fill_color="#e2ebf7")
        ]
        await pilot.pause()
        text = chart.render().plain  # type: ignore[union-attr]
        plotted = _plot_monitor(chart)
        area, line = (0xE2, 0xEB, 0xF7), (0x60, 0x96, 0xDD)
        assert [colors[0] for colors in plotted.color] == [area, line]
        assert [fill is not False for fill in plotted.fillx] == [True, False]  # the line is last
        assert text.count("Load") == 1  # one entry in the legend


@pytest.mark.asyncio
async def test_a_line_past_the_colors_has_a_mark_of_its_own_in_the_plot_and_the_legend() -> None:
    view = PipeChartMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    assert isinstance(view.chart.renderer, TextualWidgetRenderer)
    chart = view.chart.renderer.widget
    assert isinstance(chart, ComposeChart)
    count = len(SERIES_COLORS[False])

    async with app.run_test(size=(120, 60)) as pilot:
        await pilot.pause()
        view.chart.series = [
            *(Series.line(f"Run {index}", [0, 1], [index, index]) for index in range(count)),
            # each in rows of its own
            Series.line("Late", [0, 1], [2 * count, 2 * count]),
            Series.line("Target", [0, 1], [3 * count, 3 * count], style=LineStyle.SOLID),
            Series.line("Forecast", [0, 1], [4 * count, 4 * count], style=LineStyle.DASHED),
            Series.scatter("Measured", [0, 1], [5 * count, 5 * count]),
        ]
        await pilot.pause()
        text = chart.render().plain  # type: ignore[union-attr]
        assert text.count("•• Late") == 1
        assert "•••" in text  # in the plot: a legend's mark is two dots
        assert "•• Forecast" in text
        assert "•• Measured" in text
        # in fine dots (braille): the first line, and one past the colors that the app wants solid
        assert re.search(r"[\u2801-\u28ff]{2} Run 0", text) is not None
        assert re.search(r"[\u2801-\u28ff]{2} Target", text) is not None


@pytest.mark.asyncio
async def test_a_scatter_series_is_plotted_as_dots() -> None:
    view = PipeChartMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    assert isinstance(view.chart.renderer, TextualWidgetRenderer)
    chart = view.chart.renderer.widget
    assert isinstance(chart, ComposeChart)

    async with app.run_test(size=(120, 60)) as pilot:
        await pilot.pause()
        view.add_curve()
        view.add_measurements()
        await pilot.pause()
        chart.render()  # plotext's figure of the view now, not of the last paint
        plotted = _plot_monitor(chart)
        assert plotted.label == ["D = 50 mm", "Measured, D = 50 mm"]
        assert plotted.lines == [True, False]  # a line, then dots
        assert len(plotted.x[1]) == len(MEASUREMENTS)
        view.chart.series = [
            Series.scatter(curve.name, curve.x, curve.y, color=curve.color)
            for curve in view.chart.series
        ]
        await pilot.pause()
        chart.render()  # plotext's figure of the view now, not of the last paint
        assert _plot_monitor(chart).lines == [False, False]


@pytest.mark.asyncio
async def test_a_bar_chart_plots_a_bar_per_series_in_each_category() -> None:
    view = ChartPagesMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    energy = view.router.chart.energy
    assert isinstance(energy.renderer, TextualWidgetRenderer)
    chart = energy.renderer.widget
    assert isinstance(chart, ComposeChart)

    async with app.run_test(size=(120, 60)) as pilot:
        view.router.current_route = "chart"
        await pilot.pause()
        text = chart.render().plain  # type: ignore[union-attr]
        for name in ("Heating", "Cooling", "Kitchen", "Bedroom", "Office", "Energy"):
            assert name in text
        assert "120" in text  # the tallest bar's height, on the y axis


@pytest.mark.asyncio
async def test_a_line_is_plotted_over_the_bars_of_the_same_categories() -> None:
    view = ChartPagesMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    orders = view.router.chart.orders
    assert isinstance(orders.renderer, TextualWidgetRenderer)
    chart = orders.renderer.widget
    assert isinstance(chart, ComposeChart)

    async with app.run_test(size=(120, 150)) as pilot:
        view.router.current_route = "chart"
        await pilot.pause()
        text = chart.render().plain  # type: ignore[union-attr]
        for name in ("Shop", "Online", "Target", "Jan", "Feb", "Mar"):
            assert name in text
        plotted = _plot_monitor(chart)
        # plotext counts the categories from 1: the line stands at them, over the bars,
        # which alone share a category's room
        assert plotted.x[-1] == [1, 2, 3]
        assert plotted.y[-1] == [100, 110, 125]
        assert plotted.x[0][1:3] == pytest.approx([0.6, 1.0])  # the shop's bar of January
        assert plotted.x[3][1:3] == pytest.approx([1.0, 1.4])  # the online one beside it

        # no bars to name the categories: the line and dots still stand at them
        orders.series = [Series.scatter("Target", [0, 1, 2], [100, 110, 125])]
        await pilot.pause()
        text = chart.render().plain  # type: ignore[union-attr]
        for name in ("Jan", "Feb", "Mar"):
            assert name in text
        assert _plot_monitor(chart).x == [[1, 2, 3]]


@pytest.mark.asyncio
async def test_a_series_on_the_second_y_axis_is_plotted_against_an_axis_at_the_right() -> None:
    view = ChartPagesMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    sales = view.router.chart.sales
    assert isinstance(sales.renderer, TextualWidgetRenderer)
    chart = sales.renderer.widget
    assert isinstance(chart, ComposeChart)

    async with app.run_test(size=(120, 200)) as pilot:
        view.router.current_route = "chart"
        await pilot.pause()
        chart.render()  # plotext's figure of the view now, not of the last paint
        plotted = _plot_monitor(chart)
        assert plotted.ylabel == ["Units", "Revenue (k€)"]
        assert plotted.yscale == ["linear", "log"]
        # the bars at the left; the revenue, then the target, at the right as their logs:
        # month 3's 0 a gap, and no break-even
        assert plotted.yside == ["left"] * 3 + ["right"] * 2
        assert plotted.y[3] == [
            pytest.approx(math.log10(3.2)),
            pytest.approx(math.log10(41)),
            pytest.approx(math.nan, nan_ok=True),
        ]
        assert plotted.y[4] == [pytest.approx(math.log10(200))] * 2
        assert plotted.hcoord == [[100], []]  # the minimum, at the left
        assert "Target" in chart.render().plain  # type: ignore[union-attr]

        # nothing left at the right: the revenue on the left's linear axis
        sales.series = [attrs.evolve(curve, on_y2=False) for curve in sales.series]
        sales.reference_lines = sales.reference_lines[:1]
        await pilot.pause()
        chart.render()  # plotext's figure of the view now, not of the last paint
        plotted = _plot_monitor(chart)
        assert plotted.ylabel == ["Units", None]
        assert plotted.yside == ["left"] * 4
        assert plotted.y[3] == [3.2, 41, 0]


@pytest.mark.asyncio
async def test_a_time_axis_shows_dates_in_utc() -> None:
    view = ChartPagesMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    visits = view.router.chart.visits
    assert isinstance(visits.renderer, TextualWidgetRenderer)
    chart = visits.renderer.widget
    assert isinstance(chart, ComposeChart)

    async with app.run_test(size=(120, 200)) as pilot:
        view.router.current_route = "chart"
        await pilot.pause()
        text = chart.render().plain  # type: ignore[union-attr]

        # round days, as many as fit, as the times were given
        labels = re.findall(r"2026-11-\d\d", text)
        assert labels == sorted(labels)
        assert 2 <= len(labels) <= 120 // 18
        assert "Release" in text


@pytest.mark.asyncio
async def test_stacked_bars_are_plotted_to_where_each_ends() -> None:
    view = ChartPagesMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    balance = view.router.chart.balance
    assert isinstance(balance.renderer, TextualWidgetRenderer)
    chart = balance.renderer.widget
    assert isinstance(chart, ComposeChart)

    async with app.run_test(size=(120, 200)) as pilot:
        view.router.current_route = "chart"
        await pilot.pause()
        chart.render()
        plotted = _plot_monitor(chart)

        # a point per name first, in the legend's order, which the stack then covers
        assert [label for label in plotted.label if label is not None] == [
            "Heating",
            "Cooling",
            "Solar",
            "Guests",
            "Target",
        ]
        # plotext has no base: each bar from 0 to its end, the stack's last first, which
        # the others then cover
        ends = [max(rectangle, key=abs) for rectangle in plotted.y[4:16]]
        assert ends[3:12] == [-40, -20, -60, 150, 0, 140, 120, 80, 95]


@pytest.mark.asyncio
async def test_a_hidden_series_is_not_plotted_the_others_keeping_their_places() -> None:
    view = ChartPagesMainView()
    app = _app_of(view)
    page = view.router.chart

    async with app.run_test(size=(120, 200)) as pilot:
        view.router.current_route = "chart"
        await pilot.pause()
        orders, balance = _widget(page.orders), _widget(page.balance)
        assert isinstance(orders, ComposeChart)
        assert isinstance(balance, ComposeChart)
        orders.render()
        shown = _plot_monitor(orders)
        online = shown.label.index("Online")
        online_at, online_color = shown.x[online], shown.color[online]

        page.orders.hidden_series = ["Shop", "Target"]
        page.balance.hidden_series = ["Cooling", "Target"]
        await pilot.pause()
        text = str(orders.render())
        assert ("Online" in text, "Shop" in text, "Target" in text) == (True, False, False)
        plotted = _plot_monitor(orders)
        online = plotted.label.index("Online")
        assert (plotted.x[online], plotted.color[online]) == (online_at, online_color)

        # in a stack, a gap: blank over what is stacked on it, each bar drawn from 0
        text = str(balance.render())
        assert ("Heating" in text, "Cooling" in text, "Target" in text) == (True, False, False)
        stacked = _plot_monitor(balance)
        blank = [
            max(rectangle, key=abs)
            for rectangle, markers in zip(stacked.y, stacked.marker)
            if set(markers) == {" "}
        ]
        assert 150 in blank  # the cooling's end in the kitchen


def _legend_marks(text: str, names: list[str]) -> dict[str, str]:
    """Get the mark beside each of `names` that the legend shows."""
    marks = {name: re.search(rf"(\S*) +{name}\b", text) for name in names}
    return {name: mark.group(1)[-2:] for name, mark in marks.items() if mark is not None}


@pytest.mark.asyncio
async def test_the_legend_names_each_series_of_a_stack_that_the_axes_show() -> None:
    """Plotext stops the app for the name of a series drawn out of the range shown."""
    chart = ComposeChart()

    class ChartApp(App[None]):
        @override
        def compose(self) -> ComposeResult:
            yield chart

    years = [2020.0, 2021.0, 2022.0, 2023.0]
    wind = Series.bars("Wind", [2, 1, 3, 2], x=years)
    solar = Series.bars("Solar", [3, 4, 5], x=years[1:])
    solar_from_0 = Series.bars("Solar", [0, 3, 4, 5], x=years)
    both = {"Solar": "██", "Wind": "██"}
    async with ChartApp().run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        chart.bar_mode = BarMode.STACKED
        for first, x, y, marks in (
            (solar, Axis("Year"), Axis(), both),
            (solar_from_0, Axis("Year"), Axis(), both),
            # the first year out of the range shown
            (solar, Axis("Year", minimum=2020.5), Axis(), both),
            (solar_from_0, Axis("Year", minimum=2020.5), Axis(), both),
            # both past the range shown, from 4 to 5
            (Series.bars("Solar", [9] * 4, x=years), Axis("Year"), Axis(maximum=5), both),
            # a bar that only touches the end of the axis is a line there
            (solar, Axis("Year"), Axis(minimum=-4, maximum=0), both),
            # nothing in the range shown
            (solar, Axis("Year", minimum=2019, maximum=2020.45), Axis(), {"Wind": "██"}),
        ):
            stack: list[AnySeries] = [first, wind]
            chart.x, chart.y, chart.series = x, y, stack
            assert _legend_marks(str(chart.render()), ["Solar", "Wind"]) == marks

        # zoomed past the first year, then as horizontal bars
        stack = [solar_from_0, wind]
        chart.x, chart.series = Axis("Year"), stack
        chart.chart_region = ChartRegion(x=(2020.5, 2023.5))
        assert _legend_marks(str(chart.render()), ["Solar", "Wind"]) == both
        chart.chart_region = None
        chart.horizontal = True
        assert _legend_marks(str(chart.render()), ["Solar", "Wind"]) == both


@pytest.mark.asyncio
async def test_histograms_are_plotted_as_the_outlines_of_their_bins() -> None:
    view = ChartPagesMainView()
    app = _app_of(view)
    durations = view.router.chart.durations
    chart = _widget(durations)
    assert isinstance(chart, ComposeChart)

    async with app.run_test(size=(120, 200)) as pilot:
        view.router.current_route = "chart"
        await pilot.pause()
        chart.render()
        plotted = _plot_monitor(chart)

        # up from 0 at the first bin's start, along each bin's top, down at the last's end
        assert plotted.x[0] == [0, 0, 10, 10, 20, 20, 40, 40, 80, 80]
        assert plotted.y[0] == [0, 6, 6, 9, 9, 5, 5, 1.5, 1.5, 0]
        assert plotted.label == ["Before", "After"]
        # a terminal can't show one through another: the one over the first, its outline.
        # plotext fills down to 0, and keeps False for no fill
        assert [fill is not False for fill in plotted.fillx] == [True, False]

        durations.bar_mode = BarMode.STACKED
        chart.render()
        plotted = _plot_monitor(chart)  # a new figure at each render
        # a point in each first, for the names in the legend's order, which the stack then covers
        assert plotted.label == ["Before", "After", None, None]
        # plotext has no base: each to its top, the stack's last first, the others over it
        assert plotted.y[2] == [0, 9, 9, 16, 16, 12, 12, 4.5, 4.5, 0]
        assert [fill is not False for fill in plotted.fillx[2:]] == [True, True]

        # the point in the range shown, inside a bin: plotext can't name a series out of it
        x, durations.x = durations.x, attrs.evolve(durations.x, minimum=42, maximum=70)
        text = str(chart.render())
        assert ("Before" in text, "After" in text) == (True, True)
        durations.x = x

        # not the first one's name, under the range shown
        y, durations.y = durations.y, attrs.evolve(durations.y, minimum=12)
        text = str(chart.render())
        assert ("Before" in text, "After" in text) == (False, True)
        durations.y = y

        # down to 0 around a bin without a height
        durations.bar_mode = BarMode.GROUPED
        durations.series = [Series.histogram("Gaps", [0, 10, 20, 40], [6, math.nan, 5])]
        chart.render()
        plotted = _plot_monitor(chart)
        assert plotted.x[0] == [0, 0, 10, 10, 20, 20, 40, 40]
        assert plotted.y[0] == [0, 6, 6, 0, 0, 5, 5, 0]

        durations.series = [Series.histogram("None", [0, 10], [math.nan])]  # no bin to draw
        chart.render()
        assert _plot_monitor(chart).x == []

        durations.series = [Series.histogram("Gaps", [0, 10, 20, 40], [6, math.nan, 5])]
        # horizontal: the bins down the left side, the first at the top, labeled at their edges
        durations.horizontal = True
        chart.render()
        plotted = _plot_monitor(chart)
        assert plotted.x[0] == [0, 6, 6, 0, 0, 5, 5, 0]
        assert plotted.y[0] == [0, 0, -10, -10, -20, -20, -40, -40]
        assert _y_tick_labels(plotted) == {0: "0", -10: "10", -20: "20", -40: "40"}


@pytest.mark.asyncio
async def test_horizontal_bars_are_plotted_along_the_x_axis_the_first_category_at_the_top() -> None:
    view = ChartPagesMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    pickups = view.router.chart.pickups
    assert isinstance(pickups.renderer, TextualWidgetRenderer)
    chart = pickups.renderer.widget
    assert isinstance(chart, ComposeChart)

    async with app.run_test(size=(120, 200)) as pilot:
        view.router.current_route = "chart"
        await pilot.pause()
        text = chart.render().plain  # type: ignore[union-attr]
        plotted = _plot_monitor(chart)

        for name in ("Station", "Pickups (k)", "North", "South", "Goal", "Split"):
            assert name in text
        # from 0 along x, each bar in its slot down y: plotext's y goes up, so the first
        # station at its top, 3
        assert [max(bar) for bar in plotted.x] == [40, 65, 30, 25, 50, 20]
        assert [min(bar) for bar in plotted.x] == [0] * 6
        assert (min(plotted.y[0]), max(plotted.y[0])) == pytest.approx((3.0, 3.4))
        assert (min(plotted.y[3]), max(plotted.y[3])) == pytest.approx((2.6, 3.0))
        assert plotted.ylim[0] == [0.5, 3.5]
        # each tick's label: plotext keeps them as pairs, in no order
        assert _y_tick_labels(plotted) == {3: "North", 2: "Centre", 1: "South"}

        pickups.horizontal = False
        await pilot.pause()
        chart.render()
        plotted = _plot_monitor(chart)
        assert [max(bar) for bar in plotted.y[:3]] == [40, 65, 30]  # standing again
        assert plotted.xlim[0] == [0.5, 3.5]

        # bars at numbers, upside down, labeled as they are; pickups on a bounded log axis;
        # lines without labels
        pickups.horizontal = True
        pickups.categories = []
        pickups.y = attrs.evolve(pickups.y, scale=Scale.LOG, maximum=100)
        pickups.reference_lines = [ReferenceLine(10), ReferenceLine(0.5, vertical=True)]
        await pilot.pause()
        text = chart.render().plain  # type: ignore[union-attr]
        plotted = _plot_monitor(chart)
        assert _y_tick_labels(plotted) == {0: "0", -1: "1", -2: "2"}
        assert plotted.xscale[0] == "log"
        assert plotted.xlim[0][1] == pytest.approx(2)  # the log of 100
        # the line at 10 pickups upright, at its log; the one at an x across, upside down
        assert (plotted.vcoord[0], plotted.hcoord[0]) == ([1], [-0.5])
        assert plotted.text == []  # no label

        # the lowest bar too has a length on a log axis, at a power of 10
        pickups.y = Axis(scale=Scale.LOG)
        pickups.series = [Series.bars("Pickups", [100, 1000, 300], x=[0, 1, 2])]
        await pilot.pause()
        chart.render()
        assert min(value for bar in _plot_monitor(chart).x for value in bar) == pytest.approx(1)


@pytest.mark.asyncio
async def test_an_axis_shows_the_app_s_bounds() -> None:
    view = ChartPagesMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    page = view.router.chart
    charts = {}
    for name in ("load", "sales", "orders"):
        renderer = getattr(page, name).renderer
        assert isinstance(renderer, TextualWidgetRenderer)
        assert isinstance(renderer.widget, ComposeChart)
        charts[name] = renderer.widget

    async with app.run_test(size=(120, 200)) as pilot:
        view.router.current_route = "chart"
        await pilot.pause()
        page.sales.y2 = attrs.evolve(page.sales.y2, maximum=100)
        page.orders.x = attrs.evolve(page.orders.x, minimum=1, maximum=2)
        await pilot.pause()

        text = charts["load"].render().plain  # type: ignore[union-attr]
        plotted = _plot_monitor(charts["load"])
        # from 0 to 10, and from 0 up to the maximum's line, its label at the bounds' end
        assert plotted.xlim[0] == [0, 10]
        assert plotted.ylim[0] == [0, 20]
        assert "Max: 20" in text
        assert "Late" not in text  # past the x bounds
        # a log axis takes its bounds as their logs, here the right one
        charts["sales"].render()
        assert _plot_monitor(charts["sales"]).ylim[1][1] == pytest.approx(2)
        # an x axis of categories: its own range, whatever the bounds
        charts["orders"].render()
        assert _plot_monitor(charts["orders"]).xlim[0] == [0.5, 3.5]


@pytest.mark.asyncio
async def test_a_series_that_the_bounds_leave_out_has_no_name_in_the_legend() -> None:
    view = PipeChartMainView()
    view.render(RendererType.TEXTUAL)
    chart = _widget(view.chart)
    assert isinstance(chart, ComposeChart)

    async with _app_of(view).run_test(size=(120, 60)) as pilot:
        view.chart.series = [
            Series.line("Before", [0, 1], [1, 2]),
            Series.line("Across", [0, 100], [1, 2]),  # its points are out of it, not its line
            Series.bars("Early", [1, 2], x=[0, 1]),
            Series.histogram("Within", [10, 20, 30], [1, 2]),
        ]
        view.chart.x = attrs.evolve(view.chart.x, minimum=10, maximum=30)
        await pilot.pause()

        text = str(chart.render())
        assert [name for name in ("Before", "Across", "Early", "Within") if name in text] == [
            "Across",
            "Within",
        ]
        view.chart.x = attrs.evolve(view.chart.x, minimum=None, maximum=None)
        await pilot.pause()
        text = str(chart.render())
        assert "Before" in text


@pytest.mark.asyncio
async def test_a_chart_shows_the_app_s_region_on_each_of_its_axes() -> None:
    view = ChartPagesMainView()
    view.render(RendererType.TEXTUAL)
    page = view.router.chart
    charts = {
        name: cast("ComposeChart", _widget(getattr(page, name)))
        for name in ("load", "sales", "orders", "pickups")
    }

    async with _app_of(view).run_test(size=(120, 200)) as pilot:
        view.router.current_route = "chart"
        await pilot.pause()
        # over the axes' bounds, 0 to 10 and 0 to the maximum's line
        page.load.region = ChartRegion(x=(2, 4), y=(5, 8))
        # on categories, the positions of the first two: plotext counts them from 1
        page.orders.region = ChartRegion(x=(-0.5, 1.5))
        page.pickups.region = ChartRegion(x=(0.5, 2.5), y=(10, 20))
        await pilot.pause()

        def limits(name: str) -> tuple[list[float], list[float]]:
            charts[name].render()
            plotted = _plot_monitor(charts[name])
            return plotted.xlim[0], plotted.ylim[0]

        assert limits("load") == ([2, 4], [5, 8])
        assert limits("orders")[0] == [0.5, 2.5]
        # horizontal: the values along the bottom, the first category at the top
        count = len(page.pickups.categories)
        assert limits("pickups") == ([10, 20], [count - 2.5, count - 0.5])
        page.load.region = None
        await pilot.pause()
        assert limits("load") == ([0, 10], [0, 20])


@pytest.mark.asyncio  # on Python 3.9, a Textual widget is built only where a loop runs
@pytest.mark.parametrize("scale", [Scale.LINEAR, Scale.LOG])
async def test_the_second_y_axis_follows_the_region_in_proportion(scale: Scale) -> None:
    chart = ComposeChart()
    chart.y2 = Axis(scale=scale)
    chart.series = [
        Series.line("Load", [0, 1], [0, 10]),
        Series.line("Wear", [0, 1], [1, 100], on_y2=True),
    ]
    chart.chart_region = ChartRegion(y=(0, 5))

    half = 10 if scale is Scale.LOG else 50.5  # halfway up the axis
    assert chart.y_range(on_y2=True) == pytest.approx((1, half))
    chart.series = chart.series[:1]
    assert chart.y_range(on_y2=True) is None  # nothing on it


@pytest.mark.asyncio
async def test_bars_without_categories_are_plotted_at_their_x_on_a_linear_axis() -> None:
    view = ChartPagesMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    ages = view.router.chart.ages
    assert isinstance(ages.renderer, TextualWidgetRenderer)
    chart = ages.renderer.widget
    assert isinstance(chart, ComposeChart)

    async with app.run_test(size=(120, 150)) as pilot:
        view.router.current_route = "chart"
        await pilot.pause()
        chart.render()
        plotted = _plot_monitor(chart)
        # as wide as its share of the smallest step between two x, 10, though the x are
        # uneven; on a linear axis: bars are never on a log one, even when asked
        assert [bar[1:3] for bar in plotted.x] == [[6, 14], [16, 24], [36, 44]]
        assert plotted.xscale[0] == "linear"

        # series whose bars are at other x: each where it has one, none elsewhere
        ages.series = [
            Series.bars("Women", [4, 6], x=[10, 20]),
            Series.bars("Men", [5], x=[20]),
            Series.bars("None", [math.nan], x=[30]),
        ]
        await pilot.pause()
        chart.render()
        plotted = _plot_monitor(chart)
        # at 10 and 20, the x that have a bar: the women's, the men's, then none
        assert [bar[1] for bar in plotted.y] == [4, 6, 0, 5, 0, 0]

        ages.series = [Series.bars("None", [math.nan], x=[30])]  # no bar to draw
        await pilot.pause()
        chart.render()
        assert _plot_monitor(chart).x == []


@pytest.mark.asyncio
async def test_a_log_axis_plots_what_it_can_show() -> None:
    view = ChartPagesMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    page = view.router.chart
    assert isinstance(page.chart.renderer, TextualWidgetRenderer)
    chart = page.chart.renderer.widget
    assert isinstance(chart, ComposeChart)
    assert isinstance(page.energy.renderer, TextualWidgetRenderer)
    energy = page.energy.renderer.widget
    assert isinstance(energy, ComposeChart)

    async with app.run_test(size=(120, 60)) as pilot:
        view.router.current_route = "chart"
        page.chart.series = [Series.line("Decay", [0, 1, 10, 100], [5, -1, 10, 100])]
        page.chart.x = attrs.evolve(page.chart.x, scale=Scale.LOG)
        page.chart.y = attrs.evolve(page.chart.y, scale=Scale.LOG)
        page.energy.series = [Series.bars("Heating", [1000, 0, 50])]
        page.energy.y = attrs.evolve(page.energy.y, scale=Scale.LOG)
        await pilot.pause()
        chart.render()  # plotext's figure of the view now, not of the last paint
        plotted = _plot_monitor(chart)
        # the scales of the axes at the bottom and left, those drawn
        assert (plotted.xscale[0], plotted.yscale[0]) == ("log", "log")
        assert list(plotted.x[0]) == [0, 1, 2]  # 1, 10 and 100, as their logs: no x of 0
        assert math.isnan(plotted.y[0][0])  # a y of -1: a gap
        text = energy.render().plain  # type: ignore[union-attr]
        assert "1,000" in text  # its axis, log from 10, its numbers in full
        assert _plot_monitor(energy).yscale[0] == "log"


@pytest.mark.asyncio
async def test_a_number_axis_has_round_ticks_written_in_full() -> None:
    view = ChartPagesMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    page = view.router.chart
    assert isinstance(page.chart.renderer, TextualWidgetRenderer)
    chart = page.chart.renderer.widget
    assert isinstance(chart, ComposeChart)

    async with app.run_test(size=(120, 60)) as pilot:
        view.router.current_route = "chart"
        page.chart.reference_lines = []
        page.chart.series = [Series.line("Residual", [1e-8, 1e-4, 1], [0, 0.35, 1])]
        page.chart.x = attrs.evolve(page.chart.x, scale=Scale.LOG)
        await pilot.pause()
        lines = chart.render().plain.splitlines()  # type: ignore[union-attr]
        # plotext's own: even parts, such as 0.83, and 1e-8 as 0.0000000
        # as many as the chart's size leaves room for
        left = [line.split("┤")[0].strip() for line in lines if "┤" in line]
        assert (left[0], left[-1]) == ("1", "0")
        assert set(left[1:-1]) <= {"0.2", "0.4", "0.5", "0.6", "0.8"}
        bottom = lines[next(index for index, line in enumerate(lines) if "└" in line) + 1].split()
        assert (bottom[0], bottom[-1]) == ("1e-8", "1")
        assert set(bottom) <= {"1e-8", "1e-7", "1e-6", "1e-5", "1e-4", "0.001", "0.01", "0.1", "1"}


@pytest.mark.parametrize(
    ("series", "y", "lines", "labels"),
    [
        pytest.param(
            [
                Series.line("Rate", [0, 1], [0, 1]),
                Series.line("Count", [0, 1], [1, 1000], on_y2=True),
            ],
            Axis(),
            [],
            {"right": ["200", "400", "600", "800", "1,000"]},
            id="a second y axis",
        ),
        pytest.param(
            [Series.line("Residual", [0, 1], [1e-8, 1e-2])],
            Axis(scale=Scale.LOG, minimum=1e-6, maximum=1),
            [],
            {"left": ["1e-6", "1e-5", "1e-4", "0.001", "0.01", "0.1", "1"]},
            id="the app's bounds",
        ),
        pytest.param(
            [Series.line("Rate", [3], [7])],
            Axis(),
            [],
            {"left": ["4", "5", "6", "7", "8", "9", "10"]},
            id="a lone value, plotext's 3.5 to 10.5",
        ),
        pytest.param(
            [Series.line("Rate", [3], [-7])],
            Axis(),
            [],
            {"left": ["-10", "-9", "-8", "-7", "-6", "-5", "-4"]},
            id="a lone value under 0, plotext's -3.5 to -10.5",
        ),
        pytest.param(
            [Series.line("Rate", [3], [0])],
            Axis(),
            [],
            {"left": ["-1", "-0.5", "0", "0.5", "1"]},
            id="a lone 0, plotext's -1 to 1",
        ),
        pytest.param(
            [Series.line("Residual", [1, 2], [0.5, 0.5])],
            Axis(scale=Scale.LOG),
            [],
            {"left": ["0.4", "0.5", "0.6", "0.7"]},
            id="a log value under 1, plotext's log 0.75 to 0.25 times",
        ),
        pytest.param(
            [Series.line("Rate", [0, 1], [0, 1])],
            Axis(),
            [ReferenceLine(5, vertical=True)],
            {"bottom": ["0", "0.5", "1", "1.5", "2", "2.5", "3", "3.5", "4", "4.5", "5"]},
            id="a vertical line past the series",
        ),
        pytest.param(
            [Series.line("Rate", [0, 1], [0, 1])],
            Axis(),
            [ReferenceLine(5)],
            {"left": ["0", "1", "2", "3", "4", "5"]},
            id="a line past the series",
        ),
        pytest.param(
            [Series.bars("Size", [2e-9, 1e-8], x=[1, 2])],
            Axis(),
            [],
            {"bottom": ["0", "2e-9", "4e-9", "6e-9", "8e-9", "1e-8"]},
            id="horizontal bars",
        ),
    ],
)
@pytest.mark.asyncio
async def test_each_number_axis_ticks_the_range_that_plotext_draws(
    series: list[AnySeries], y: Axis, lines: list[ReferenceLine], labels: dict[str, list[str]]
) -> None:
    view = ChartPagesMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    page = view.router.chart
    assert isinstance(page.chart.renderer, TextualWidgetRenderer)
    chart = page.chart.renderer.widget
    assert isinstance(chart, ComposeChart)

    async with app.run_test(size=(120, 60)) as pilot:
        view.router.current_route = "chart"
        page.chart.reference_lines = lines
        page.chart.y = y
        page.chart.series = series
        page.chart.horizontal = any(isinstance(item, BarSeries) for item in series)
        await pilot.pause()
        chart.render()  # plotext's figure of the view now, not of the last paint
        plotted = _plot_monitor(chart)
        shown = {
            "left": plotted.ylabels[0],
            "right": plotted.ylabels[1],
            "bottom": plotted.xlabels[0],
        }
        # in any order: plotext sorts them as it draws
        assert {side: set(shown[side] or []) for side in labels} == {
            side: set(texts) for side, texts in labels.items()
        }


@pytest.mark.parametrize(
    ("series", "lines", "named"),
    [
        pytest.param([], [], [], id="empty"),
        pytest.param([], [ReferenceLine(10, "Now", vertical=True)], [], id="a vertical line"),
        pytest.param(
            [Series.line("Rate", [1, 10], [1, 2], on_y2=True)], [], ["Rate"], id="all on y2"
        ),
        # one of nothing but values the log axis can't show, beside one it draws
        pytest.param(
            [Series.line("Activity", [1, 10], [0, -1]), Series.line("Rate", [1, 10], [1, 2])],
            [],
            ["Rate"],
            id="a series of gaps",
        ),
    ],
)
@pytest.mark.asyncio
async def test_a_chart_with_an_axis_without_values_is_plotted(
    series: list[AnySeries], lines: list[ReferenceLine], named: list[str]
) -> None:
    view = ChartPagesMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    decay = view.router.chart.decay  # log x and y axes
    assert isinstance(decay.renderer, TextualWidgetRenderer)
    chart = decay.renderer.widget
    assert isinstance(chart, ComposeChart)

    async with app.run_test(size=(120, 200)) as pilot:
        view.router.current_route = "chart"
        decay.series = series
        decay.reference_lines = lines
        await pilot.pause()

        text = chart.render().plain  # type: ignore[union-attr]
        assert "Decay" in text
        for name in named:
            assert name in text
        assert "Activity" not in text  # no point to draw, nor to name


@pytest.mark.parametrize(
    "line", [ReferenceLine(15, "Limit"), ReferenceLine(1, "Limit", vertical=True)]
)
@pytest.mark.parametrize("horizontal", [False, True])
@pytest.mark.asyncio
async def test_a_reference_line_s_label_is_on_the_chart_s_background(
    line: ReferenceLine, horizontal: bool
) -> None:
    view = ChartPagesMainView()
    app = _app_of(view)
    page = view.router.chart
    chart = _widget(page.energy)
    assert isinstance(chart, ComposeChart)

    async with app.run_test(size=(120, 60)) as pilot:
        view.router.current_route = "chart"
        page.energy.series = [Series.bars("Pickups", [10, 20])]
        page.energy.categories = ["Mon", "Tue"]
        page.energy.horizontal = horizontal
        page.energy.reference_lines = [line]
        for theme in (DARK_THEME, LIGHT_THEME):
            app.theme = theme
            await pilot.pause()
            text = chart.render()
            assert isinstance(text, Text)
            place = text.plain.index("Limit")
            style = text.get_style_at_offset(app.console, place)
            paper = chart.background_colors[1].rich_color.get_truecolor()
            assert style.bgcolor is not None
            assert style.bgcolor.get_truecolor() == paper
            assert style.color is not None
            assert style.color.get_truecolor() != paper


@pytest.mark.asyncio
async def test_reference_lines_are_plotted_labeled() -> None:
    view = ChartPagesMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    page = view.router.chart
    assert isinstance(page.chart.renderer, TextualWidgetRenderer)
    chart = page.chart.renderer.widget
    assert isinstance(chart, ComposeChart)
    assert isinstance(page.energy.renderer, TextualWidgetRenderer)
    energy = page.energy.renderer.widget
    assert isinstance(energy, ComposeChart)

    async with app.run_test(size=(120, 60)) as pilot:
        view.router.current_route = "chart"
        page.energy.reference_lines = [ReferenceLine(1, "Mine", vertical=True)]
        await pilot.pause()
        text = chart.render().plain  # type: ignore[union-attr]
        assert "Max: 4.6" in text
        assert "Now" in text
        plotted = _plot_monitor(chart)
        assert (plotted.hcoord[0], plotted.vcoord[0]) == ([4.6, 0.6], [2.3])
        assert plotted.hcolors[0] == [(208, 48, 48), (32, 128, 64)]  # their own colors
        assert "Mine" in energy.render().plain  # type: ignore[union-attr]
        # on the bedroom's bars: plotext draws the categories from 1
        assert _plot_monitor(energy).vcoord[0] == [2]


@pytest.mark.asyncio
async def test_a_step_series_is_plotted_in_steps() -> None:
    view = ChartPagesMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    jobs = view.router.chart.jobs
    assert isinstance(jobs.renderer, TextualWidgetRenderer)
    chart = jobs.renderer.widget
    assert isinstance(chart, ComposeChart)

    async with app.run_test(size=(120, 60)) as pilot:
        view.router.current_route = "chart"
        await pilot.pause()
        chart.render()
        plotted = _plot_monitor(chart)
        # each count held until the next change
        assert list(plotted.x[0]) == [0, 2, 2, 5, 5, 6, 6]
        assert list(plotted.y[0]) == [1, 1, 3, 3, 2, 2, 4]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("picked", "saved"),
    [
        ("drop", ["drop.pdf"]),  # PDF unless named
        ("drop.png", ["drop.png"]),
        (None, []),  # cancelled
    ],
)
async def test_its_key_saves_the_chart_s_image_as_it_shows(
    picked: str | None, saved: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("matplotlib")
    ranges: list[tuple[float, float] | None] = []
    save = chartimage.save_chart_image

    def save_chart_image(chart_view: ChartView, path: Path, options: ImageOptions) -> None:
        ranges.extend((options.x_range, options.y_range, options.y2_range))
        save(chart_view, path, options)

    monkeypatch.setattr(chartimage, "save_chart_image", save_chart_image)
    view = PipeChartMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    assert isinstance(view.chart.renderer, TextualWidgetRenderer)
    chart = view.chart.renderer.widget
    assert isinstance(chart, ComposeChart)

    async with app.run_test(size=(120, 60)) as pilot:
        view.add_curve()
        view.chart.region = ChartRegion(x=(0.5, 1))
        chart.focus()
        await pilot.pause()
        footer = [binding.description for (_, binding, *_rest) in app.active_bindings.values()]
        assert "Save Image" in footer

        await pilot.press("s")
        await pilot.pause()
        assert [type(screen).__name__ for screen in app.screen_stack] == ["Screen", "FileSave"]
        # as the dialog's Save button does, or Cancel
        app.screen.dismiss(None if picked is None else tmp_path / picked)
        await pilot.pause()

    assert _names(tmp_path) == saved
    assert ranges == ([(0.5, 1), None, None] if len(saved) > 0 else [])


@pytest.mark.asyncio
async def test_without_matplotlib_the_chart_has_no_key_saving_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(chartimage, "is_available", lambda: False)
    view = PipeChartMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    assert isinstance(view.chart.renderer, TextualWidgetRenderer)
    chart = view.chart.renderer.widget
    assert isinstance(chart, ComposeChart)

    async with app.run_test(size=(120, 60)) as pilot:
        chart.focus()
        await pilot.press("s")
        await pilot.pause()
        assert len(app.screen_stack) == 1


#: a dot's column, its row or a gap, and its look
_FILLED_DOTS = st.tuples(
    st.integers(-1, 4), st.integers(-3, 6) | st.just(math.nan), st.sampled_from("ab")
)


# a gap alone in its column, then on each side of the level
@example([(0, math.nan, "a")], 2)
@example([(0, math.nan, "a"), (0, -1, "a")], 2)
@example([(0, 4, "a"), (0, math.nan, "a")], 2)
# above and below the level in one column
@example([(0, 4, "a"), (0, 0, "a")], 2)
# up to the next dot, as an app's own plot can ask
@example([(0, 4, "a"), (0, 0, "a"), (0, 2, "a")], "internal")
@given(st.lists(_FILLED_DOTS), st.integers(-3, 6))
def test_the_quick_fill_gives_the_dots_of_plotexts_own(
    dots: list[tuple[int, float, str]], level: int | str
) -> None:
    xs, ys = [x for x, _y, _look in dots], [y for _x, y, _look in dots]

    # dots of several looks, then of one
    for looks in ([look for _x, _y, look in dots], ["a"] * len(dots)):
        quick = fill_data(xs, ys, level, looks, ["braille"] * len(dots))
        own = plotext_fill(xs, ys, level, looks, ["braille"] * len(dots))
        assert set(zip(*quick)) == set(zip(*own))


def test_plotexts_own_fill_is_kept_when_the_quick_one_is_loaded_again() -> None:
    importlib.reload(composechartfill)
    composechartfill.use_quick_fill()

    # up to the next dot: plotext's own fill
    filled = composechartfill.fill_data([0, 0], [4, 0], "internal", ["a", "a"])
    assert set(zip(*filled)) == {(0, y, "a") for y in range(5)}


@pytest.mark.asyncio
async def test_the_area_of_a_noisy_line_takes_a_time_in_proportion_to_its_points() -> None:
    view = PipeChartMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    assert isinstance(view.chart.renderer, TextualWidgetRenderer)
    chart = view.chart.renderer.widget
    assert isinstance(chart, ComposeChart)

    def draw(points: int) -> Callable[[], None]:
        line = Series.line("Run", range(points), [x * 7919 % 997 for x in range(points)], fill=True)

        def work() -> None:
            view.chart.series = [line]
            text = chart.render()
            assert isinstance(text, Text)
            assert text.plain.count("\N{BRAILLE PATTERN DOTS-12345678}") > 500  # full of dots

        return work

    async with app.run_test(size=(80, 60)) as pilot:
        await pilot.pause()
        # plotext's own fill looks for each dot among all those before it
        assert growth(draw, 300) < 4


@pytest.mark.asyncio
async def test_a_series_of_its_own_color_is_plotted_so_filled() -> None:
    view = BatmanMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    assert isinstance(view.chart.renderer, TextualWidgetRenderer)
    chart = view.chart.renderer.widget
    assert isinstance(chart, ComposeChart)

    async with app.run_test(size=(120, 60)) as pilot:
        await pilot.pause()
        chart.render()  # plotext's figure of the view now, not of the last paint
        plotted = _plot_monitor(chart)
        assert [colors[0] for colors in plotted.color] == [(255, 215, 0)] * 4 + [(0, 0, 0)] * 4
        # each line, then its area over it, filled down to 0; an unfilled one is False
        assert [fill is not False for fill in plotted.fillx] == [False, True] * 4


@pytest.mark.parametrize("on_y2", [False, True], ids=["left", "right"])
@pytest.mark.parametrize("fill_color", [None, "#e2ebf7"], ids=["own-color", "fill-color"])
@pytest.mark.parametrize(
    "y",
    [[math.nan, 300, 2000, math.nan, 5000, 900], [math.nan, 0.003, 0.02, math.nan, 0.05, 0.009]],
    ids=["over-1", "under-1"],
)
@pytest.mark.asyncio
async def test_a_filled_line_on_a_log_axis_is_filled_down_to_the_bottom_of_the_chart(
    y: list[float], fill_color: str | None, *, on_y2: bool
) -> None:
    view = PipeChartMainView()
    app = _app_of(view)
    chart = _widget(view.chart)
    assert isinstance(chart, ComposeChart)

    async with app.run_test(size=(120, 60)) as pilot:
        await pilot.pause()
        view.chart.reference_lines = []
        setattr(view.chart, "y2" if on_y2 else "y", Axis(scale=Scale.LOG))
        load = Series.line("Load", range(6), y, fill=True, fill_color=fill_color)
        view.chart.series = [attrs.evolve(load, on_y2=on_y2)]
        await pilot.pause()
        rows = str(chart.render()).splitlines()

    # the plot's rows between its borders, the one with the legend left out
    rows = [row[row.index("│") + 1 : row.rindex("│")] for row in rows if row.count("│") > 1]
    # an area under each part, none between, not even a dot at the gap
    assert len(rows[-1].split()) == 2
    # the axis goes from the first x, a gap, to the last
    width = len(rows[-1])
    assert width - len(rows[-1].lstrip()) == pytest.approx(width / 5, abs=2)
    assert rows[-1][-1] != " "
    # each down from its line, which goes up from its lowest point: none above it
    tops = [sum(cell != " " for cell in row) for row in rows[1:]]
    assert tops == sorted(tops)


@pytest.mark.asyncio
async def test_the_chart_is_as_tall_as_its_view_says_in_rows() -> None:
    view = PipeChartMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    assert isinstance(view.chart.renderer, TextualWidgetRenderer)
    chart = view.chart.renderer.widget
    assert isinstance(chart, ComposeChart)

    async with app.run_test(size=(120, 80)) as pilot:
        await pilot.pause()
        assert chart.size.height == 20  # its own CSS's
        # each new layout: Textual makes none while the footer builds its keys, which can last
        # longer than a pause
        view.chart.height = 480
        await _wait_until(pilot, lambda: chart.size.height == 30)  # rows of about 16 pixels
        view.chart.height = 10
        await _wait_until(pilot, lambda: chart.size.height == 5)  # enough for its axes still
        view.chart.height = None
        await _wait_until(pilot, lambda: chart.size.height == 20)


@pytest.mark.asyncio
async def test_the_chart_leaves_out_what_it_has_no_data_for() -> None:
    view = PipeChartMainView()
    view.chart.series = []
    view.chart.reference_lines = [ReferenceLine(5, vertical=True, label="Start")]
    bars = ChartPagesMainView()
    bars.router.chart.energy.series = []
    app, bars_app = _app_of(view), _app_of(bars)

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        chart = _widget(view.chart)
        assert isinstance(chart, ComposeChart)
        assert "Start" not in str(chart.render())  # a label beside no data
    async with bars_app.run_test(size=(120, 40)) as pilot:
        bars.router.current_route = "chart"
        await pilot.pause()
        energy = _widget(bars.router.chart.energy)
        assert isinstance(energy, ComposeChart)
        assert "Kitchen" not in str(energy.render())  # no bar, nor its category


@pytest.mark.asyncio
async def test_a_color_legend_colors_a_row_of_cells_with_round_ticks_under_it() -> None:
    view = ColorsMainView()
    view.render(RendererType.TEXTUAL)
    app = _app_of(view)
    temperature, stress = _widget(view.legends.temperature), _widget(view.legends.stress)
    assert isinstance(temperature, ComposeColorLegend)
    assert isinstance(stress, ComposeColorLegend)

    async with app.run_test(size=(60, 30)) as pilot:
        await pilot.pause()
        bar, ticks = temperature.bar.render().split()
        assert len(bar) == temperature.bar.size.width
        assert (_background(bar.spans[0].style), _background(bar.spans[-1].style)) == (
            "#440154",
            "#fde725",
        )
        assert ticks.plain.startswith("0")  # under the bar's first cell
        assert ticks.plain.rstrip().endswith("10")  # and its last
        assert stress.bar.size.height == 1  # no range yet: no ticks

        view.legends.stress.low = -2
        view.legends.stress.high = 2
        await _wait_until(pilot, lambda: stress.bar.size.height == 2)  # the ticks' line
        view.legends.stress.value_format = "{:.1f}"
        view.legends.stress.high = 0  # a new range keeps the format
        assert stress.bar.render().split()[1].plain.split()[-1] == "0.0"
        view.legends.stress.high = 2
        view.legends.stress.value_format = ""
        scale = view.legends.stress.scale
        view.legends.stress.scale = attrs.evolve(scale, bands=2)
        bar, ticks = stress.bar.render().split()
        assert len({_background(span.style) for span in bar.spans}) == 2  # no gradient
        assert ticks.plain.split() == ["-2", "0", "2"]
        view.legends.stress.scale = scale

        await pilot.resize_terminal(12, 30)
        await _wait_until(pilot, lambda: stress.bar.size.width == 12)
        # too narrow for every value: one that would touch the one before is left out
        assert stress.bar.render().split()[1].plain == "-2    0 1  2"  # "-1" would touch "-2"


def _background(style: str | Style) -> str:
    """Get the background color of a cell's `style`, as #rrggbb."""
    assert isinstance(style, Style)
    assert style.bgcolor is not None
    return style.bgcolor.get_truecolor().hex


def _cell(pie: ComposePie, column: int, row: int) -> tuple[str, str | None, str | None]:
    """Get a cell of the pie: its character, and its colors, the top half's and the bottom's."""
    line = pie.render().split("\n")[row]
    style = line.get_style_at_offset(pie.app.console, column)
    colors = [
        color.triplet.hex if color and color.triplet else None
        for color in (style.color, style.bgcolor)
    ]
    return line.plain[column], colors[0], colors[1]


def _square_color(chart: ComposePieChart) -> str:
    """Get the color of the legend's first square, the first slice's."""
    color = chart.legend.render().get_style_at_offset(chart.app.console, 0).color
    assert color is not None
    assert color.triplet is not None
    return color.triplet.hex


@pytest.mark.asyncio
async def test_the_pie_chart_draws_its_slices_in_half_cells() -> None:
    view = PiesMainView()
    app = _app_of(view)
    expenses, votes = _widget(view.pies.expenses), _widget(view.pies.votes)
    assert isinstance(expenses, ComposePieChart)
    assert isinstance(votes, ComposePieChart)

    async with app.run_test(size=(80, 40)) as pilot:
        await pilot.pause()
        is_dark = app.current_theme.dark
        rent, other = series_color(0, is_dark=is_dark), REST_COLORS[is_dark]
        # round: twice as many columns as rows, the center between rows 5 and 6
        assert (expenses.pie.size.width, expenses.pie.size.height) == (24, 12)
        assert _cell(expenses.pie, 20, 6) == ("▀", rent, rent)  # right of the center
        assert _cell(expenses.pie, 12, 6) == (" ", None, None)  # the hole
        assert _cell(expenses.pie, 10, 1) == ("▀", other, other)  # left of the top
        # where the edge cuts a cell: its bottom half alone at the top, its top half at the
        # bottom
        assert _cell(expenses.pie, 6, 0) == ("▄", other, None)
        assert _cell(expenses.pie, 6, 11) == ("▀", series_color(1, is_dark=is_dark), None)
        assert _square_color(expenses) == rent
        # 160 pixels: 10 rows
        assert (votes.pie.size.width, votes.pie.size.height) == (20, 10)
        assert _cell(votes.pie, 14, 5) == ("▀", "#228833", "#228833")

        # the colors of the theme shown, as it changes
        app.theme = "textual-light" if is_dark else "textual-dark"
        await pilot.pause()
        rent = series_color(0, is_dark=not is_dark)
        assert _cell(expenses.pie, 20, 6) == ("▀", rent, rent)
        assert _square_color(expenses) == rent

        view.pies.expenses.hole = 0
        view.pies.expenses.max_slices = None
        view.pies.expenses.other_text = "Rest"
        view.pies.votes.height = None
        # the new layout, which can wait for the footer, longer than a pause
        await _wait_until(pilot, lambda: votes.pie.size.height == 12)
        assert _cell(expenses.pie, 12, 6)[0] != " "  # no hole
        assert len(expenses.legend.render().plain.split("\n")) == 5
        view.pies.expenses.slices = []
        await pilot.pause()
        assert expenses.legend.render().plain == ""
        assert set(expenses.pie.render().plain) == {" ", "\n"}


@pytest.mark.asyncio
async def test_its_key_saves_the_pie_chart_s_image(tmp_path: Path) -> None:
    pytest.importorskip("matplotlib")
    view = PiesMainView()
    app = _app_of(view)
    expenses = _widget(view.pies.expenses)
    assert isinstance(expenses, ComposePieChart)

    async with app.run_test(size=(80, 40)) as pilot:
        view.pies.expenses.save_image_text = "Export"
        expenses.focus()
        await pilot.pause()
        footer = [binding.description for (_, binding, *_rest) in app.active_bindings.values()]
        assert "Export" in footer

        await pilot.press("s")
        await pilot.pause()
        assert [type(screen).__name__ for screen in app.screen_stack] == ["Screen", "FileSave"]
        assert app.screen.query_one(Input).value == "Expenses.pdf"
        app.screen.dismiss(tmp_path / "expenses.svg")
        await pilot.pause()

    assert "Rent: 500 (50%)" in (tmp_path / "expenses.svg").read_text()


def _heatmap_widgets(view: HeatmapsMainView) -> tuple[ComposeHeatmap, ComposeHeatmap]:
    pickups, sweep = _widget(view.heatmaps.pickups), _widget(view.heatmaps.sweep)
    assert isinstance(pickups, ComposeHeatmap)
    assert isinstance(sweep, ComposeHeatmap)
    return pickups, sweep


def _heatmap_lines(heatmap: ComposeHeatmap) -> list[Text]:
    """Get the lines shown: the cells in view, the labels and the titles."""
    return [heatmap.cells.line(y) for y in range(heatmap.cells.scrollable_size.height)]


def _cell_line(heatmap: ComposeHeatmap, name: str) -> Text:
    """Get the line of the cells that writes the row's `name` at their left."""
    (line,) = (line for line in _heatmap_lines(heatmap) if line.plain.lstrip().startswith(name))
    return line


def _written_values(heatmap: ComposeHeatmap) -> list[str]:
    """Get the values that the cells write, by row as shown: the text of each colored cell."""
    return [
        text
        for line in _heatmap_lines(heatmap)
        for span in line.spans
        if (text := line.plain[span.start : span.end].strip()) != ""
    ]


@pytest.mark.asyncio
async def test_a_heatmap_colors_its_cells_and_writes_the_values_that_fit() -> None:
    view = HeatmapsMainView()
    view.render(RendererType.TEXTUAL)
    app = _app_of(view)
    pickups, sweep = _heatmap_widgets(view)
    colors = HeatmapView.cell_colors(PICKUPS, view.heatmaps.pickups.color_scale)

    async with app.run_test(size=(80, 60)) as pilot:
        await pilot.pause()
        lines = [line.plain for line in _heatmap_lines(pickups)]
        assert lines[0] == "Day"  # the y title over the rows' names
        # the first row of names at the top, each named on its middle line
        assert [line.split()[0] for line in lines if line[:3] in ("Mon", "Tue", "Wed")] == [
            "Mon",
            "Tue",
            "Wed",
        ]
        assert lines[-2].split() == ["0h", "6h", "12h", "18h"]
        assert lines[-1].strip() == "Hour"
        tuesday = _cell_line(pickups, "Tue")
        # the empty cell without color: its value's span has none
        assert [_background(span.style) for span in tuesday.spans] == [
            color for color in colors[1] if color is not None
        ]
        assert tuesday.plain.split() == ["Tue", "50", "70", "80"]
        assert _written_values(pickups) == [
            "10", "20", "30", "40", "50", "70", "80", "0", "5", "15", "100",
        ]  # fmt: skip
        # numbers: the first row at the bottom, each cell as wide as its share of the axis
        sweep_lines = _heatmap_lines(sweep)
        named = [line.plain.split()[0] for line in sweep_lines if line.plain[:2] in ("10", "20")]
        assert named == ["20", "10"]
        assert _written_values(sweep) == []  # values not shown
        widths = [span.end - span.start for span in _cell_line(sweep, "20").spans]
        # the cells of 1, 2 and 4 span 1, 1.5 and 2 of the axis
        assert widths[1] / widths[0] == pytest.approx(1.5, abs=0.1)
        assert widths[2] / widths[0] == pytest.approx(2, abs=0.1)

        view.heatmaps.pickups.value_color = "#ff0000"
        view.heatmaps.pickups.value_format = "{:.0f} trips in all of the days"
        await pilot.pause()

        assert _written_values(pickups) == []  # none fits its cell now
        assert _cell_line(pickups, "Tue").plain.split() == ["Tue"]
        view.heatmaps.pickups.value_format = "{:.0f}t"
        await pilot.pause()
        span = _cell_line(pickups, "Tue").spans[0]
        assert isinstance(span.style, Style)
        assert span.style.color is not None
        assert span.style.color.get_truecolor().hex == "#ff0000"


@pytest.mark.asyncio
async def test_a_heatmap_without_titles_gives_their_lines_to_its_cells_and_spaces_its_labels() -> (
    None
):
    view = HeatmapsMainView()
    view.render(RendererType.TEXTUAL)
    app = _app_of(view)
    pickups, _sweep = _heatmap_widgets(view)
    hours = [f"{hour}h" for hour in range(30)]

    async with app.run_test(size=(80, 60)) as pilot:
        view.heatmaps.pickups.x = Axis()
        view.heatmaps.pickups.y = Axis()
        view.heatmaps.pickups.grid = HeatmapGrid([list(range(30))], columns=hours, rows=["Mon"])
        await pilot.pause()

        *cells, labels = _heatmap_lines(pickups)
        # no title's line: the cells from the first line to the labels'
        assert len(cells) == pickups.cells.size.height - 1
        assert all(len(line.spans) == 30 for line in cells)
        # 30 labels in 76 characters: those that would touch the one before are left out
        written = labels.plain.split()
        assert written[0] == "0h"
        assert 0 < len(written) < len(hours)
        assert [hour for hour in hours if hour in written] == written


@pytest.mark.asyncio
async def test_an_empty_heatmap_draws_no_cell_and_no_legend_mark() -> None:
    view = HeatmapsMainView()
    view.render(RendererType.TEXTUAL)
    app = _app_of(view)
    pickups, _sweep = _heatmap_widgets(view)

    async with app.run_test(size=(80, 60)) as pilot:
        view.heatmaps.pickups.grid = HeatmapGrid()  # values shown: none to write
        await pilot.pause()

        assert {line.plain for line in _heatmap_lines(pickups)} == {""}
        assert _written_values(pickups) == []
        assert pickups.legend.bar.marks == []


def _shown_texts(heatmap: ComposeHeatmap) -> list[str]:
    """Get the text that the screen shows of the cells, their labels and titles, line by line."""
    region = heatmap.cells.scrollable_content_region
    strips = heatmap.app.screen._compositor.render_strips()  # noqa: SLF001 (the real screen)
    return [strips[y].crop(region.x, region.right).text for y in range(region.y, region.bottom)]


def _large_grid(rows: int, columns: int) -> HeatmapGrid:
    """Get a grid whose value names its cell: 1203 in row 12, column 3."""
    return HeatmapGrid(
        [[row * 100 + column for column in range(columns)] for row in range(rows)],
        columns=[f"c{column}" for column in range(columns)],
        rows=[f"r{row}" for row in range(rows)],
    )


async def _wait_until_drawn(
    pilot: Pilot[Any], heatmap: ComposeHeatmap, *, scrollbars: tuple[bool, bool]
) -> None:
    """Wait until the screen shows the cells as they are now, with these scrollbars.

    `scrollbars` says whether the one down and the one across show. Textual places a widget
    from a timer, which a slow machine runs late.
    """

    def is_drawn() -> bool:
        width = heatmap.cells.scrollable_size.width
        lines = [line.plain[:width].ljust(width) for line in _heatmap_lines(heatmap)]
        return (
            heatmap.cells.scrollbars_enabled == scrollbars
            and lines != []
            and _shown_texts(heatmap) == lines
        )

    await _wait_until(pilot, is_drawn)


@pytest.mark.asyncio
async def test_the_keys_scroll_a_heatmap_larger_than_its_room_under_labels_that_stay() -> None:
    view = HeatmapsMainView()
    view.render(RendererType.TEXTUAL)
    app = _app_of(view)
    pickups, _sweep = _heatmap_widgets(view)

    async with app.run_test(size=(40, 60)) as pilot:
        cells = pickups.cells
        await _wait_until_drawn(pilot, pickups, scrollbars=(False, False))  # it fits
        view.heatmaps.pickups.grid = _large_grid(rows=30, columns=4)

        await _wait_until_drawn(pilot, pickups, scrollbars=(True, False))
        title, first, *_, labels, hour = _shown_texts(pickups)
        assert (title.strip(), hour.strip()) == ("Day", "Hour")
        assert first.split() == ["r0", "0", "1", "2", "3"]
        assert labels.split() == ["c0", "c1", "c2", "c3"]
        for scale in (ColorScale.diverging(), ColorScale.sequential()):
            view.heatmaps.pickups.color_scale = scale
            assert [_background(span.style) for span in cells.line(1).spans] == (
                HeatmapView.cell_colors(view.heatmaps.pickups.grid, scale)[0]
            )

        cells.focus()
        await pilot.press("down")
        await _wait_until(pilot, lambda: cells.scroll_offset.y == 1)
        await _wait_until_drawn(pilot, pickups, scrollbars=(True, False))
        assert _shown_texts(pickups)[1].split() == ["r1", "100", "101", "102", "103"]
        await pilot.press("end")
        await _wait_until(pilot, lambda: cells.scroll_offset.y == cells.max_scroll_y)
        await _wait_until_drawn(pilot, pickups, scrollbars=(True, False))
        title, *_, last, labels, hour = _shown_texts(pickups)
        assert (title.strip(), hour.strip()) == ("Day", "Hour")
        assert last.split() == ["r29", "2900", "2901", "2902", "2903"]
        assert labels.split() == ["c0", "c1", "c2", "c3"]

        await pilot.press("home")
        await _wait_until(pilot, lambda: cells.scroll_offset.y == 0)
        await pilot.press("end")
        await _wait_until(pilot, lambda: cells.scroll_offset.y == cells.max_scroll_y)
        view.heatmaps.pickups.grid = PICKUPS  # smaller: all of it, no longer scrolled

        await _wait_until_drawn(pilot, pickups, scrollbars=(False, False))
        assert _cell_line(pickups, "Mon").plain.split() == ["Mon", "10", "20", "30", "40"]


@pytest.mark.asyncio
async def test_a_wide_heatmap_scrolls_each_label_with_its_column_and_cuts_no_text() -> None:
    view = HeatmapsMainView()
    view.render(RendererType.TEXTUAL)
    app = _app_of(view)
    pickups, _sweep = _heatmap_widgets(view)
    # the first two columns share most of the axis, the 59 others are a character each
    columns = [0.0, *(1000.0 + number for number in range(60))]
    grid = HeatmapGrid([[5000.0, *range(60)]] * 2, columns=columns, rows=["a", "b"])

    async with app.run_test(size=(40, 60)) as pilot:
        view.heatmaps.pickups.value_format = "{:.0f}"
        view.heatmaps.pickups.grid = grid
        cells = pickups.cells
        await _wait_until_drawn(pilot, pickups, scrollbars=(False, True))
        colors = HeatmapView.cell_colors(grid, view.heatmaps.pickups.color_scale)[0]
        value_place = _cell_line(pickups, "a").plain.index("5000")
        labeled = set()

        for x in range(cells.max_scroll_x + 1):
            cells.scroll_to(x=x, animate=False)
            await _wait_until_drawn(pilot, pickups, scrollbars=(False, True))
            assert cells.scroll_offset.x == x
            line = _cell_line(pickups, "a")
            shown = [_background(span.style) for span in line.spans]
            assert shown == colors[-len(shown) - (cells.max_scroll_x - x) :][: len(shown)]
            # whole at its place, or not at all
            assert line.plain.find("5000") in {value_place - x, -1}
            assert {"5000", *map(str, range(10))} >= set(_written_values(pickups))
            for label in re.finditer(r"\S+", _shown_texts(pickups)[-2]):
                # whole, over its column: the last one ends the cells
                column = columns.index(float(label[0]))
                place = cells.virtual_size.width - len(columns) + column - x
                assert column < 2 or label.start() <= place < label.end()
                labeled.add(column)

        assert max(labeled) > 50
        assert _shown_texts(pickups)[-1] == "Hour".center(cells.scrollable_size.width)


@pytest.mark.asyncio
async def test_a_low_heatmap_of_long_names_still_shows_cells_and_scrolls_them() -> None:
    view = HeatmapsMainView()
    view.render(RendererType.TEXTUAL)
    app = _app_of(view)
    pickups, _sweep = _heatmap_widgets(view)
    grid = attrs.evolve(
        _large_grid(rows=1, columns=80), rows=["a name wider than all the room" * 2]
    )

    async with app.run_test(size=(40, 60)) as pilot:
        view.heatmaps.pickups.height = 1
        view.heatmaps.pickups.grid = grid
        cells = pickups.cells
        await _wait_until(pilot, lambda: cells.size.height == MIN_HEATMAP_ROWS)
        await _wait_until_drawn(pilot, pickups, scrollbars=(False, True))
        colors = HeatmapView.cell_colors(grid, view.heatmaps.pickups.color_scale)[0]

        assert _shown_texts(pickups)[1].split("…")[0] == "a name wider than all the room"[:28]
        shown = [_background(span.style) for span in cells.line(1).spans]
        assert shown == colors[: len(shown)] != []
        cells.scroll_to(x=cells.max_scroll_x, animate=False)
        await _wait_until(pilot, lambda: cells.scroll_offset.x == cells.max_scroll_x)
        assert [_background(span.style) for span in cells.line(1).spans] == colors[-len(shown) :]


@pytest.mark.parametrize("width", range(5, 13))
@pytest.mark.asyncio
async def test_a_heatmap_a_few_characters_wide_still_scrolls_to_each_cell(width: int) -> None:
    view = HeatmapsMainView()
    view.render(RendererType.TEXTUAL)
    app = _app_of(view)
    pickups, _sweep = _heatmap_widgets(view)
    grid = attrs.evolve(_large_grid(rows=9, columns=9), rows=[f"a long name {n}" for n in range(9)])
    colors = HeatmapView.cell_colors(grid, ColorScale.sequential())

    async with app.run_test(size=(40, 60)) as pilot:
        cells = pickups.cells
        cells.styles.width = width
        view.heatmaps.pickups.height = 1
        view.heatmaps.pickups.grid = grid
        await _wait_until(pilot, lambda: cells.size == (width, MIN_HEATMAP_ROWS))
        # the width comes before the event that places the cells in it
        await _wait_until(pilot, lambda: cells.line(1).spans != [])
        await _wait_until_drawn(pilot, pickups, scrollbars=(True, True))

        for row, column in ((0, 0), (8, 8)):
            cells.scroll_to(x=column, y=row, animate=False)
            await _wait_until_drawn(pilot, pickups, scrollbars=(True, True))
            shown = [_background(span.style) for span in cells.line(1).spans]
            assert shown == colors[row][cells.scroll_offset.x :][: len(shown)] != []
            assert colors[row][column] in shown


@pytest.mark.asyncio
async def test_end_and_home_scroll_the_page_around_cells_that_do_not_scroll_down() -> None:
    view = HeatmapsMainView()
    view.render(RendererType.TEXTUAL)
    app = _app_of(view)
    pickups, _sweep = _heatmap_widgets(view)

    async with app.run_test(size=(40, 24)) as pilot:
        view.heatmaps.pickups.grid = _large_grid(rows=2, columns=80)
        cells = pickups.cells
        await _wait_until_drawn(pilot, pickups, scrollbars=(False, True))
        page = next(
            node
            for node in cells.ancestors
            if isinstance(node, Widget) and node.allow_vertical_scroll
        )
        cells.focus()
        await pilot.press("end")
        await _wait_until(pilot, lambda: page.scroll_offset.y == page.max_scroll_y)
        assert page.max_scroll_y > 0
        await pilot.press("home")
        await _wait_until(pilot, lambda: page.scroll_offset.y == 0)


@pytest.mark.asyncio
async def test_a_grid_of_exactly_its_room_has_no_scrollbar_and_a_cell_more_is_reached() -> None:
    view = HeatmapsMainView()
    view.render(RendererType.TEXTUAL)
    app = _app_of(view)
    pickups, _sweep = _heatmap_widgets(view)
    cells = pickups.cells

    async with app.run_test(size=(40, 60)) as pilot:
        await _wait_until_drawn(pilot, pickups, scrollbars=(False, False))
        width, height = cells.content_size
        # exactly the room: "rNN " at the left, the titles and the labels around
        rows, columns = height - 3, width - 4
        for more_rows, more_columns, scrollbars in (
            (0, 0, (False, False)),
            (1, 0, (True, True)),
            (0, 1, (True, True)),
        ):
            view.heatmaps.pickups.grid = _large_grid(rows + more_rows, columns + more_columns)

            await _wait_until_drawn(pilot, pickups, scrollbars=scrollbars)
            cells.scroll_to(x=cells.max_scroll_x, y=cells.max_scroll_y, animate=False)
            await _wait_until_drawn(pilot, pickups, scrollbars=scrollbars)
            last = _cell_line(pickups, f"r{rows + more_rows - 1}")
            colors = HeatmapView.cell_colors(
                view.heatmaps.pickups.grid, view.heatmaps.pickups.color_scale
            )
            assert _background(last.spans[-1].style) == colors[-1][-1]


@pytest.mark.parametrize(("picked", "saved"), [("pickups.svg", ["pickups.svg"]), (None, [])])
@pytest.mark.asyncio
async def test_its_key_saves_the_heatmap_s_image(
    picked: str | None, saved: list[str], tmp_path: Path
) -> None:
    pytest.importorskip("matplotlib")
    view = HeatmapsMainView()
    view.render(RendererType.TEXTUAL)
    app = _app_of(view)
    pickups, _sweep = _heatmap_widgets(view)

    async with app.run_test(size=(80, 60)) as pilot:
        view.heatmaps.pickups.save_image_text = "Export"
        pickups.cells.focus()
        await pilot.pause()
        footer = [binding.description for (_, binding, *_rest) in app.active_bindings.values()]
        assert "Export" in footer

        await pilot.press("s")
        await pilot.pause()
        assert [type(screen).__name__ for screen in app.screen_stack] == ["Screen", "FileSave"]
        assert app.screen.query_one(Input).value == "Pickups.pdf"
        # as the dialog's Save button does, or Cancel
        app.screen.dismiss(None if picked is None else tmp_path / picked)
        await pilot.pause()

    assert _names(tmp_path) == saved


@pytest.mark.asyncio
async def test_a_heatmap_s_cells_take_the_rows_of_its_height() -> None:
    view = HeatmapsMainView()
    view.render(RendererType.TEXTUAL)
    app = _app_of(view)
    pickups, _sweep = _heatmap_widgets(view)

    async with app.run_test(size=(80, 60)) as pilot:
        await pilot.pause()
        assert pickups.cells.size.height == round(300 / PIXELS_PER_ROW)
        view.heatmaps.pickups.height = 10  # under the least
        # the new layout, which can wait for the footer, longer than a pause
        await _wait_until(pilot, lambda: pickups.cells.size.height == MIN_HEATMAP_ROWS)
