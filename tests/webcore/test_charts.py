"""Tests of the web chart."""

from __future__ import annotations

import datetime
import itertools
import json
import math
import re
import sys
from typing import TYPE_CHECKING, Any

import pytest
from typing_extensions import override

pytest.importorskip("starlette")
# Starlette's test client: httpx2, which needs Python 3.11, or httpx before it
pytest.importorskip("httpx2" if sys.version_info >= (3, 11) else "httpx")

import attrs

from composeui.core import chartimage
from composeui.core.chartcolors import OVERLAID_OPACITY
from composeui.core.colorscale import ColorScale
from composeui.core.registry import RendererType
from composeui.core.view import (
    Axis,
    BarMode,
    ChartRegion,
    ChartView,
    DragMode,
    HeatmapView,
    LineStyle,
    PieChartView,
    Scale,
    Series,
    Slice,
)
from composeui.webcore._renderers.charts import (
    WebChartRenderer,
    WebHeatmapRenderer,
    WebPieChartRenderer,
)
from composeui.webcore.changes import collect_dirty
from composeui.webcore.chartpoints import CHART_MAX_POINTS
from composeui.webcore.order import LOST_HEADER, PAGE_HEADER, SHOWN_HEADER
from composeui.webcore.session import WebSession
from composeui.webcore.webapplication import WebApplication
from composeui.webcore.webrenderer import (
    UnsupportedEventError,
    render_dirty,
)
from tests.batman import BatmanMainView
from tests.charts import ChartPagesMainView
from tests.colorscales import ColorsMainView
from tests.heatmaps import PICKUPS, HeatmapsMainView
from tests.leftpages import LeftPagesMainView
from tests.piecharts import PiesMainView
from tests.pipechart import MEASUREMENTS, PipeChartMainView

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from starlette.testclient import TestClient

    from composeui.core.view import AnySeries


from tests.webcore.support import (
    _Browser,
    _element,
    _page_tag,
    _show_pages,
    _swapped,
    _widget_id,
)


@pytest.fixture
def chart_views() -> list[PipeChartMainView]:
    """Each session's main view, kept by `chart_client`'s app."""
    return []


@pytest.fixture
def chart_client(chart_views: list[PipeChartMainView]) -> Iterator[TestClient]:
    class ChartApp(WebApplication[PipeChartMainView]):
        def __init__(self) -> None:
            super().__init__(build_main_view=PipeChartMainView)

        @override
        def setup_session(self, main_view: PipeChartMainView) -> None:
            chart_views.append(main_view)

    with _Browser(ChartApp().create_starlette_app()) as client:
        yield client


def _chart_spec(markup: str, chart: ChartView) -> dict[str, Any]:
    """Get what a figure gives the page to draw, with its points if it brings all of them."""
    plot = _element(markup, f"{_widget_id(chart.renderer)}-plot")
    spec: dict[str, Any] = json.loads(plot.attributes["data-chart"] or "")
    points = _sent_change(markup, chart)
    for series, is_whole in zip(spec["series"], points.pop("whole", [])):
        series["whole"] = is_whole
    return {**spec, **points}


def _sent_change(markup: str, chart: ChartView) -> dict[str, Any]:
    """Get what an answer brings of a chart's points: all of them, or what changed."""
    part = _element(markup, f"{_widget_id(chart.renderer)}-points")
    content: dict[str, Any] = json.loads(part.attributes["data-chart-points"] or "{}")
    return content


def _sent(chart: ChartView) -> dict[str, Any]:
    """Get what a page that loads gets of a chart to draw."""
    assert isinstance(chart.renderer, WebChartRenderer)
    return _chart_spec(chart.renderer.to_html(), chart)


def _chart_version(chart: ChartView) -> str | None:
    """Get the version of the chart's shape that its figure gives the page."""
    assert isinstance(chart.renderer, WebChartRenderer)
    plot = _element(chart.renderer.to_html(), f"{_widget_id(chart.renderer)}-plot")
    return plot.attributes["data-chart-version"]


def test_a_chart_keeps_its_version_while_only_its_points_change() -> None:
    chart = ChartView(series=[Series.line("Residual", [0, 1], [8, 4])])
    chart.render(RendererType.WEB)
    first = _chart_version(chart)

    chart.series = [Series.line("Residual", [0, 1, 2], [8, 4, 2])]
    # the page takes the new points in place
    assert _chart_version(chart) == first

    chart.series = [*chart.series, Series.line("Error", [0, 1, 2], [1, 1, 1])]
    # the page draws it again
    assert _chart_version(chart) not in {first, None}


def _answer_to(change: Callable[[], None]) -> str:
    """Get what an answer brings after a `change`."""
    with collect_dirty() as dirty:
        change()
        return render_dirty(dirty)


def _live_chart() -> ChartView:
    """Get a chart whose points changed once: the next answers bring only what changes."""
    chart = ChartView(series=[Series.line("Residual", range(6), [9, 8, 7, 6, 5.5, 4])])
    chart.render(RendererType.WEB)
    assert isinstance(chart.renderer, WebChartRenderer)
    chart.renderer.to_html()  # the page
    _answer_to(lambda: _add_point(chart))
    return chart


def _add_point(chart: ChartView) -> None:
    (line,) = chart.series
    count = len(line.x)
    chart.series = [Series.line(line.name, [*line.x, count], [*line.y, 1 / count])]


def _points_numbers(markup: str, chart: ChartView) -> tuple[int, int | None]:
    """Get the number of the points that an answer gives, and the one that they start from."""
    attributes = _element(markup, f"{_widget_id(chart.renderer)}-points").attributes
    start = attributes.get("data-from")
    return int(attributes["data-number"] or ""), None if start is None else int(start)


def test_a_point_added_to_a_chart_is_sent_alone() -> None:
    chart = _live_chart()

    added = _answer_to(lambda: _add_point(chart))

    assert _sent_change(added, chart) == {
        "changes": [{"drop": 0, "keep": 7, "add": [[7], [1 / 7]]}],
        "whole": [False],
    }
    number, start = _points_numbers(added, chart)
    assert start == number - 1
    # not the figure
    assert "<figure" not in added


def test_a_line_that_starts_to_turn_back_is_sent_again_in_the_order_of_its_points() -> None:
    chart = _live_chart()
    (line,) = chart.series

    def turn_back() -> None:
        chart.series = [Series.line(line.name, [*line.x, 2], [*line.y, 1])]

    turned = _sent_change(_answer_to(turn_back), chart)

    assert turned["pairs"] == [[[*line.x, 2], [*line.y, 1]]]


def test_a_log_axis_set_on_a_live_chart_takes_out_the_points_it_cannot_show() -> None:
    chart = _live_chart()
    (line,) = chart.series
    zero = [0, *line.y[1:]]
    _answer_to(lambda: setattr(chart, "series", [Series.line(line.name, line.x, zero)]))

    figure = _answer_to(lambda: setattr(chart, "y", Axis(scale=Scale.LOG)))

    sent = _sent_change(figure, chart)
    assert sent["changes"][0]["set"] == [[1, 0, None]]


def test_a_page_that_loads_gets_all_the_points_of_a_live_chart() -> None:
    chart = _live_chart()
    added = _answer_to(lambda: _add_point(chart))
    assert isinstance(chart.renderer, WebChartRenderer)

    page = chart.renderer.to_html()

    assert len(_sent_change(page, chart)["data"][0]) == 8
    # under the same number: the next change goes on from either
    assert _points_numbers(page, chart) == (_points_numbers(added, chart)[0], None)


def test_a_figure_that_keeps_its_points_comes_without_them() -> None:
    chart = _live_chart()
    number, _start = _points_numbers(_answer_to(lambda: _add_point(chart)), chart)

    titled = _answer_to(lambda: setattr(chart, "title", "Convergence"))

    assert "Convergence" in titled
    assert _sent_change(titled, chart) == {}
    assert _points_numbers(titled, chart) == (number, number)


def test_a_title_changed_before_another_tab_loads_still_comes_with_the_next_answer() -> None:
    chart = _live_chart()
    assert isinstance(chart.renderer, WebChartRenderer)

    chart.title = "Convergence"
    chart.renderer.to_html()  # the other tab's page
    added = _answer_to(lambda: _add_point(chart))

    assert "Convergence" in added
    assert "<figure" not in _answer_to(lambda: _add_point(chart))


def test_points_that_change_the_figure_come_in_it() -> None:
    """A time to the minute writes the times of the axis in another way."""
    day = datetime.datetime(2026, 11, 1, tzinfo=datetime.timezone.utc)
    chart = ChartView(x=Axis(scale=Scale.TIME), series=[Series.line("Load", [day], [1])])
    chart.render(RendererType.WEB)
    assert isinstance(chart.renderer, WebChartRenderer)
    chart.renderer.to_html()

    def add() -> None:
        later = day + datetime.timedelta(minutes=5)
        chart.series = [Series.line("Load", [day, later], [1, 2])]

    figure = _answer_to(add)

    assert _chart_spec(figure, chart)["x"]["time"] == "minute"
    assert _chart_spec(figure, chart)["data"][1] == [1, 2]


def test_the_first_value_of_an_empty_series_keeps_the_chart() -> None:
    """A study whose points all have their x from the start: only gaps, then a value."""
    chart = ChartView(series=[Series.line("Max", [1, 2, 3], [math.nan] * 3)])
    chart.render(RendererType.WEB)
    first = _chart_version(chart)
    assert _sent(chart)["series"][0]["whole"] is True

    chart.series = [Series.line("Max", [1, 2, 3], [math.nan, 4.7, math.nan])]

    assert _chart_version(chart) == first
    assert _sent(chart)["series"][0]["whole"] is False


def test_a_chart_sends_all_its_points_to_a_page_that_lacks_some_also_when_disabled(
    chart_views: list[PipeChartMainView], chart_client: TestClient
) -> None:
    chart_client.get("/")
    (main_view,) = chart_views
    chart = main_view.chart
    chart.is_enabled = False
    url = f"/_composeui/widget/{_widget_id(chart.renderer)}"

    asked = chart_client.post(url, data={"event": "points"})

    assert _sent_change(asked.text, chart).keys() == {"pairs", "whole"}
    assert chart_client.post(url, data={"event": "click", "x": "1", "y": "1"}).status_code == 400
    chart.is_visible = False
    assert chart_client.post(url, data={"event": "points"}).status_code == 400


def test_the_answer_after_a_lost_one_brings_all_the_points(
    chart_views: list[PipeChartMainView], chart_client: TestClient
) -> None:
    chart_client.get("/")
    (main_view,) = chart_views
    chart = main_view.chart
    url = f"/_composeui/widget/{_widget_id(main_view.buttons.add.renderer)}"

    def add(shown: str, lost: str) -> dict[str, Any]:
        headers = {PAGE_HEADER: "a" * 32, SHOWN_HEADER: shown, LOST_HEADER: lost}
        answer = chart_client.post(url, data={"event": "click"}, headers=headers)
        return _sent_change(answer.text, chart)

    add("0", "")
    assert "changes" in add("1", "")
    assert "data" in add("2", "2")
    assert "changes" in add("3", "")


def test_a_chart_built_again_with_its_page_takes_a_new_number_for_its_points() -> None:
    """Another tab can still show the page as it was, with other points under the last number."""
    main_view = LeftPagesMainView()
    chart = main_view.router.pipe.flow
    chart.series = [Series.line("Flow", [1, 10], [1, 2])]
    session = WebSession(main_view, kept_pages=2)
    assert isinstance(chart.renderer, WebChartRenderer)
    number, _start = _points_numbers(chart.renderer.to_html(), chart)

    _show_pages(session, "pump", "help")
    chart.series = [Series.line("Flow", [1, 10], [3, 4])]
    _show_pages(session, "pipe")

    assert isinstance(chart.renderer, WebChartRenderer)
    assert _points_numbers(chart.renderer.to_html(), chart)[0] > number
    session.close()


def test_a_histogram_keeps_its_version_until_its_bins_change() -> None:
    chart = ChartView(
        series=[Series.histogram("Durations", [0, 10, 20], [6, 9])], y=Axis(scale=Scale.LOG)
    )
    chart.render(RendererType.WEB)
    first = _chart_version(chart)

    chart.series = [Series.histogram("Durations", [0, 10, 20], [6, 12])]
    # the page takes the new heights in place
    assert _chart_version(chart) == first

    chart.series = [Series.histogram("Durations", [0, 10, 30], [6, 12])]
    # the page draws it again
    assert _chart_version(chart) not in {first, None}

    # an empty bin isn't sent on a log axis: the ends sent are other ones
    chart.series = [Series.histogram("Durations", [0, 10, 20], [6, 0])]
    assert _chart_version(chart) not in {first, None}


@pytest.mark.parametrize(
    "series",
    [
        [Series.line("TE", [0, 1], [8, 4]), Series.line("TM", [0, 1], [2, 3])],
        [Series.line("TE", [0, 1], [8, 4]), Series.histogram("TM", [0, 1, 2], [2, 3])],
    ],
)
def test_a_hidden_series_is_sent_as_hidden_to_the_chart_the_page_keeps(
    series: list[AnySeries],
) -> None:
    chart = ChartView(title="Modes", series=series)
    chart.render(RendererType.WEB)
    assert isinstance(chart.renderer, WebChartRenderer)
    first = _chart_version(chart)

    chart.hidden_series = ["TE", "a key of no series"]

    markup = chart.renderer.to_html()
    assert [sent.get("hidden", False) for sent in _chart_spec(markup, chart)["series"]] == [
        True,
        False,
    ]
    assert _chart_version(chart) == first
    plot = _element(markup, f"{_widget_id(chart.renderer)}-plot")
    assert plot.attributes["aria-label"] == "Modes: TM"


def test_the_chart_sends_its_series_for_the_page_to_draw(
    chart_views: list[PipeChartMainView], chart_client: TestClient
) -> None:
    page = chart_client.get("/").text
    (main_view,) = chart_views
    chart = main_view.chart
    figure = _element(page, _widget_id(chart.renderer))
    assert figure.tag == "figure"
    assert _chart_spec(page, chart) == {
        "title": "Pressure Drop",
        "x": {"label": "Flow Rate (L/s)", "unit": "L/s", "log": False},
        "y": {"label": "Pressure Drop (kPa)", "unit": "kPa", "log": False},
        "series": [],
        # the pump's, in the theme's text color
        "lines": [
            {
                "value": 20,
                "label": "Pump: 20 kPa",
                "vertical": False,
                "color": None,
                "style": "dashed",
            }
        ],
        "pairs": [],
    }

    chart.series = [
        Series.line("Pressure", [0, 1, 2], [1, math.nan, math.inf]),
        Series.line("Temperature", [0, 1, 2], [5, 6, 7], step=True, style=LineStyle.DOTTED),
    ]
    markup = chart_client.get(f"/_composeui/widget/{_widget_id(chart.renderer)}").text
    spec = _chart_spec(markup, chart)
    # uPlot's columns, the x shared; no NaN in JSON: a gap is null
    assert spec["data"] == [[0, 1, 2], [1, None, None], [5, 6, 7]]
    assert spec["series"] == [
        # the theme's colors, no fill; the temperature in steps, dotted, and in whole degrees
        {
            "name": "Pressure",
            "key": "Pressure",
            "kind": "line",
            "color": None,
            "fill": False,
            "fill_color": None,
            "step": False,
            "style": None,
            "whole": False,
        },
        {
            "name": "Temperature",
            "key": "Temperature",
            "kind": "line",
            "color": None,
            "fill": False,
            "fill_color": None,
            "step": True,
            "style": "dotted",
            "whole": True,
        },
    ]
    plot = _element(markup, f"{_widget_id(chart.renderer)}-plot")
    assert plot.attributes["role"] == "img"
    assert plot.attributes["aria-label"] == (
        "Pressure Drop: Pressure, Temperature against Flow Rate (L/s); Pump: 20 kPa"
    )

    chart.series = [
        Series.line("Model", [2, 0, 1], [4, 0, 1]),  # in its order, which the page joins
        Series.line("Measured", [0.5], [0.4]),
    ]
    spec = _chart_spec(
        chart_client.get(f"/_composeui/widget/{_widget_id(chart.renderer)}").text, chart
    )
    # each series by its own x, joined by the page
    assert spec["pairs"] == [[[2, 0, 1], [4, 0, 1]], [[0.5], [0.4]]]


def test_each_series_is_sent_with_how_it_is_drawn(
    chart_views: list[PipeChartMainView], chart_client: TestClient
) -> None:
    chart_client.get("/")
    (main_view,) = chart_views
    main_view.add_curve()
    main_view.add_measurements()
    chart = main_view.chart

    spec = _chart_spec(
        chart_client.get(f"/_composeui/widget/{_widget_id(chart.renderer)}").text, chart
    )
    assert [series["kind"] for series in spec["series"]] == ["line", "scatter"]
    assert len(spec["pairs"][1][0]) == len(MEASUREMENTS)  # the measured flow rates, their own x

    with collect_dirty() as dirty:
        chart.series = [
            Series.scatter(curve.name, curve.x, curve.y, color=curve.color)
            for curve in chart.series
        ]
        spec = _chart_spec(render_dirty(dirty), chart)
    assert [series["kind"] for series in spec["series"]] == ["scatter", "scatter"]


def test_a_long_series_is_thinned_keeping_its_peaks_and_gaps() -> None:
    count = 100_000
    y = [math.sin(index / 50) for index in range(count)]
    y[500], y[70_000] = 5.0, -5.0  # spikes the thinning must keep
    y[30_000] = math.nan
    chart = ChartView(series=[Series.line("Signal", range(count), y)])
    chart.render(RendererType.WEB)
    assert isinstance(chart.renderer, WebChartRenderer)

    spec = _sent(chart)

    xs, ys = spec["data"]
    assert len(xs) <= CHART_MAX_POINTS
    assert xs == sorted(xs)
    assert max(ys, key=lambda v: -math.inf if v is None else v) == 5.0
    assert min(ys, key=lambda v: math.inf if v is None else v) == -5.0
    assert ys[xs.index(30_000)] is None  # the gap stays a gap


def test_a_long_series_with_many_small_gaps_keeps_each_gap_to_its_own_room() -> None:
    count = 100_000
    y = [math.nan if index % 10 == 0 else math.sin(index / 9000) for index in range(count)]
    chart = ChartView(series=[Series.line("Signal", range(count), y)])
    chart.render(RendererType.WEB)
    assert isinstance(chart.renderer, WebChartRenderer)

    xs, ys = _sent(chart)["data"]

    assert len(xs) <= CHART_MAX_POINTS
    gaps = [index for index, value in enumerate(ys) if value is None]
    assert len(gaps) > 100
    # from the point before to the one after: wider, the gaps would take the place of the line
    assert all(xs[index + 1] - xs[index - 1] == 2 for index in gaps[1:])


def _sent_points(chart: ChartView) -> tuple[list[float], list[float | None]]:
    """Get the points that the page gets of a chart's only series."""
    chart.render(RendererType.WEB)
    assert isinstance(chart.renderer, WebChartRenderer)
    sent = _sent(chart)
    # the page orders the points of a line whose x are not ascending
    xs, ys = sent["data"] if "data" in sent else sent["pairs"][0]
    return xs, ys


def test_every_dot_and_bar_is_sent_however_many() -> None:
    x = list(range(CHART_MAX_POINTS * 2))
    y = [index * 7919 % len(x) for index in x]

    for series in (Series.scatter("Runs", x, y), Series.bars("Runs", y, x=x)):
        assert _sent_points(ChartView(series=[series])) == (x, y)


@pytest.mark.parametrize(
    ("scale", "far", "close"),
    [
        # a solver's results: many tiny steps, then a few long ones
        (Scale.LINEAR, [1 + i / 2 for i in range(200)], [i / 100_000 for i in range(100_000)]),
        # far apart on a log axis alone
        (Scale.LOG, [10.0**k for k in range(-9, 0)], [1 + i / 100 for i in range(100_000)]),
    ],
    ids=["linear", "log"],
)
def test_a_long_line_with_uneven_x_keeps_its_points_far_apart(
    scale: Scale, far: list[float], close: list[float]
) -> None:
    x = sorted([*far, *close])
    chart = ChartView(x=Axis(scale=scale), series=[Series.line("Run", x, range(len(x)))])

    xs, _ys = _sent_points(chart)

    assert len(xs) <= CHART_MAX_POINTS
    assert set(far) <= set(xs)


def test_a_line_that_goes_back_is_sent_whole_in_the_order_of_its_points() -> None:
    turns = [math.tau * index / 500 for index in range(CHART_MAX_POINTS * 2)]
    x, y = [math.cos(turn) for turn in turns], [turn * math.sin(turn) for turn in turns]

    assert _sent_points(ChartView(series=[Series.line("Path", x, y)])) == (x, y)


@pytest.mark.parametrize("power", [1, 2, -1])
def test_a_wide_gap_of_a_long_line_takes_its_place_in_the_data(power: int) -> None:
    # a small gap before each wide one, at each place in a bucket of points; also within one, where
    # the x are close
    y = [float(index % 5) for index in range(CHART_MAX_POINTS * 10)]
    starts = range(1000, len(y) - 100, 211)
    for start in starts:
        y[start - 7] = math.nan
        y[start : start + 100] = [math.nan] * 100

    x = [float(math.copysign(index ** abs(power), power)) for index in range(len(y))]
    xs, ys = _sent_points(ChartView(series=[Series.line("Load", x, y)]))

    assert len(xs) <= CHART_MAX_POINTS
    sent = dict(zip(xs, ys))
    assert [sent.get(x[start - 1]) for start in starts] == [y[start - 1] for start in starts]
    assert all(sent.get(x[start], 0) is None for start in starts)
    assert [sent.get(x[start + 100]) for start in starts] == [y[start + 100] for start in starts]


def test_a_long_line_toward_the_smaller_x_is_thinned_in_the_order_of_its_points() -> None:
    x = list(range(CHART_MAX_POINTS * 5, 0, -1))
    y = [value % 7 for value in x]
    y[1000] = 100

    xs, ys = _sent_points(ChartView(series=[Series.line("Path", x, y)]))

    assert len(xs) <= CHART_MAX_POINTS
    assert xs == sorted(xs, reverse=True)
    assert (x[1000], 100) in zip(xs, ys)


def test_a_point_of_a_line_without_x_is_a_gap() -> None:
    line = Series.line("Path", [math.nan, 1, 2, math.nan, 3], [9, 1, 2, 9, 3])

    assert _sent_points(ChartView(series=[line])) == ([1, 2, 2, 3], [1, 2, None, 3])


def test_a_long_line_with_gaps_and_uneven_x_sends_no_more_points() -> None:
    steps = [0.1 if index // 40 % 2 == 1 else 1.9 for index in range(CHART_MAX_POINTS * 8)]
    y = [math.nan if index % 4 == 0 else index % 7 for index in range(len(steps))]
    line = Series.line("Run", itertools.accumulate(steps), y)

    xs, _ys = _sent_points(ChartView(series=[line]))

    assert 0 < len(xs) <= CHART_MAX_POINTS


def test_a_histogram_is_sent_with_where_its_bins_end_and_how_opaque_over_another() -> None:
    main_view = ChartPagesMainView()
    main_view.render(RendererType.WEB)
    main_view.router.navigate(main_view.router.chart.route)  # built once it shows
    durations = main_view.router.chart.durations
    assert isinstance(durations.renderer, WebChartRenderer)

    spec = _chart_spec(durations.renderer.to_html(), durations)

    before, after = spec["series"]
    assert (before["kind"], after["kind"]) == ("histogram", "histogram")
    # each bin from its x to its end; no group of bars, so no slot nor step
    assert spec["data"] == [[0, 10, 20, 40], [6, 9, 5, 1.5], [3, 7, 7, 3]]
    assert before["ends"] == after["ends"] == [10, 20, 40, 80]
    assert (before["opacity"], after["opacity"]) == (OVERLAID_OPACITY, OVERLAID_OPACITY)
    assert "offset" not in before
    assert "bar_step" not in spec

    durations.bar_mode = BarMode.STACKED
    stacked = _sent(durations)
    assert stacked["series"][1]["bases"] == [6, 9, 5, 1.5]
    assert "opacity" not in stacked["series"][1]  # none shows through


def test_a_histogram_s_bins_are_never_thinned() -> None:
    count = CHART_MAX_POINTS * 2
    chart = ChartView(series=[Series.histogram("Fine", range(count + 1), [1, 9] * (count // 2))])
    chart.render(RendererType.WEB)
    assert isinstance(chart.renderer, WebChartRenderer)

    spec = _sent(chart)

    # a bin left out would be a hole
    assert len(spec["data"][0]) == len(spec["series"][0]["ends"]) == count


def test_a_long_stack_keeps_each_bar_on_its_own_base() -> None:
    heights = [1, 5, 9, 5, 6, 20] * CHART_MAX_POINTS
    chart = ChartView(
        series=[Series.bars("Load", [3, *heights], x=[8, *([7] * len(heights))])],
        bar_mode=BarMode.STACKED,
    )
    chart.render(RendererType.WEB)
    assert isinstance(chart.renderer, WebChartRenderer)

    spec = _sent(chart)

    # by ascending x, each bar at 7 on those before it
    assert spec["data"] == [[7] * len(heights) + [8], [*heights, 3]]
    assert spec["series"][0]["bases"] == [0, *itertools.accumulate(heights[:-1]), 0]


def test_a_new_series_list_swaps_the_figure(
    chart_views: list[PipeChartMainView], chart_client: TestClient
) -> None:
    chart_client.get("/")
    (main_view,) = chart_views
    add = main_view.buttons.add

    response = chart_client.post(
        f"/_composeui/widget/{_widget_id(add.renderer)}", data={"event": "click"}
    )

    figure = _swapped(response.text, _widget_id(main_view.chart.renderer))
    assert figure.tag == "figure"
    spec = _chart_spec(response.text, main_view.chart)
    assert spec["series"] == [
        {
            "name": "D = 50 mm",
            "key": "D = 50 mm",
            "kind": "line",
            "color": None,
            "fill": False,
            "fill_color": None,
            "step": False,
            "style": None,
            "whole": False,
        }
    ]


def test_the_page_loads_the_chart_script_only_from_its_own_script(
    client: TestClient, chart_client: TestClient
) -> None:
    """No tag loads the chart library with the page: its script does, once a chart shows."""
    for page in (client.get("/").text, chart_client.get("/").text):
        assert re.findall(r"<script src=\"[^\"]*uPlot", page) == []
    (address,) = re.findall(
        r'"(/_composeui/static/uPlot\.iife\.min\.js[^"]*)"', client.get("/").text
    )
    assert chart_client.get(address).is_success


def test_a_bar_chart_sends_its_categories_and_each_series_bars() -> None:
    main_view = ChartPagesMainView()
    main_view.render(RendererType.WEB)
    main_view.router.navigate(main_view.router.chart.route)  # built once it shows
    energy = main_view.router.chart.energy
    assert isinstance(energy.renderer, WebChartRenderer)

    markup = energy.renderer.to_html()

    spec = _chart_spec(markup, energy)
    assert spec["categories"] == ["Kitchen", "Bedroom", "Office"]
    # each series' bars by their categories' indexes; no cooling in the bedroom
    assert spec["pairs"] == [[[0, 1, 2], [120, 80, 95]], [[0, 2], [30, 45]]]
    assert spec["series"] == [
        {
            "name": "Heating",
            "key": "Heating",
            "kind": "bar",
            "color": None,
            "fill": False,
            "fill_color": None,
            "step": False,
            "style": None,
            "whole": True,
            "offset": pytest.approx(-0.2),
            "width": 0.4,
        },
        {
            "name": "Cooling",
            "key": "Cooling",
            "kind": "bar",
            "color": None,
            "fill": False,
            "fill_color": None,
            "step": False,
            "style": None,
            # its gap aside
            "whole": True,
            "offset": pytest.approx(0.2),
            "width": 0.4,
        },
    ]
    plot = _element(markup, f"{_widget_id(energy.renderer)}-plot")
    assert plot.attributes["aria-label"] == "Energy: Heating, Cooling for Kitchen, Bedroom, Office"


def test_a_line_over_bars_is_sent_with_the_slots_of_the_bars_alone() -> None:
    main_view = ChartPagesMainView()
    main_view.render(RendererType.WEB)
    main_view.router.navigate(main_view.router.chart.route)  # built once it shows
    orders = main_view.router.chart.orders
    assert isinstance(orders.renderer, WebChartRenderer)

    spec = _sent(orders)

    shop, target, online = spec["series"]
    assert [series["kind"] for series in spec["series"]] == ["bar", "line", "bar"]
    # only the bars share a category's room
    assert (shop["offset"], shop["width"]) == (pytest.approx(-0.2), 0.4)
    assert (online["offset"], online["width"]) == (pytest.approx(0.2), 0.4)
    assert "offset" not in target
    assert spec["bar_step"] == 1
    assert spec["categories"] == ["Jan", "Feb", "Mar"]
    assert spec["data"] == [[0, 1, 2], [120, 140, 90], [100, 110, 125], [80, 95, 130]]
    assert _chart_spec(orders.renderer.to_html(), orders) == spec
    plot = _element(orders.renderer.to_html(), f"{_widget_id(orders.renderer)}-plot")
    assert plot.attributes["aria-label"] == "Orders: Shop, Target, Online for Jan, Feb, Mar"


def test_a_series_on_the_second_y_axis_is_sent_with_that_axis() -> None:
    main_view = ChartPagesMainView()
    main_view.render(RendererType.WEB)
    main_view.router.navigate(main_view.router.chart.route)  # built once it shows
    sales = main_view.router.chart.sales
    assert isinstance(sales.renderer, WebChartRenderer)

    spec = _sent(sales)

    assert spec["y2"] == {"label": "Revenue (k€)", "unit": "k€", "log": True}
    assert [series.get("on_y2") for series in spec["series"]] == [None, True]
    # month 3's 0 a gap of the right axis' log, not of the left's
    assert spec["data"] == [[1, 2, 3], [120, 150, 90], [3.2, 41, None]]
    # no break-even on a log axis
    assert [(line["label"], line.get("on_y2")) for line in spec["lines"]] == [
        ("Minimum", None),
        ("Target", True),
    ]

    # nothing left at the right: no axis there, and month 3's revenue on the left's
    sales.series = [attrs.evolve(series, on_y2=False) for series in sales.series]
    sales.reference_lines = sales.reference_lines[:1]
    spec = _sent(sales)
    assert "y2" not in spec
    assert not any("on_y2" in series for series in spec["series"])
    assert spec["data"][2] == [3.2, 41, 0]


def test_an_axis_is_sent_with_its_bounds_but_one_of_categories() -> None:
    main_view = ChartPagesMainView()
    main_view.render(RendererType.WEB)
    main_view.router.navigate(main_view.router.chart.route)  # built once it shows
    page = main_view.router.chart
    assert isinstance(page.load.renderer, WebChartRenderer)
    assert isinstance(page.orders.renderer, WebChartRenderer)
    page.orders.x = attrs.evolve(page.orders.x, minimum=1, maximum=2)

    load = _sent(page.load)
    orders = _sent(page.orders)

    assert (load["x"]["minimum"], load["x"]["maximum"]) == (0, 10)
    assert load["y"]["minimum"] == 0
    assert "maximum" not in load["y"]  # its top fits the data
    assert "minimum" not in orders["x"]  # the categories' own range


def test_a_time_axis_is_sent_with_how_precise_its_times_are() -> None:
    main_view = ChartPagesMainView()
    main_view.render(RendererType.WEB)
    main_view.router.navigate(main_view.router.chart.route)  # built once it shows
    visits = main_view.router.chart.visits
    assert isinstance(visits.renderer, WebChartRenderer)

    spec = _sent(visits)
    first = (datetime.date(2026, 11, 1) - datetime.date(1970, 1, 1)).days * 86400

    assert spec["x"]["time"] == "day"  # dates alone
    assert spec["pairs"][0][0][:2] == [first, first + 86400]  # seconds since 1970, in UTC
    # a time of day: shown with its hours and minutes
    visits.series = [*visits.series, Series.scatter("Visit", [first + 9 * 3600], [1])]
    assert _sent(visits)["x"]["time"] == "minute"
    visits.x = attrs.evolve(visits.x, scale=Scale.LINEAR)
    assert "time" not in _sent(visits)["x"]


def test_stacked_bars_are_sent_with_their_bases_and_each_axis_its_stacks_reach() -> None:
    main_view = ChartPagesMainView()
    main_view.render(RendererType.WEB)
    main_view.router.navigate(main_view.router.chart.route)  # built once it shows
    balance = main_view.router.chart.balance
    assert isinstance(balance.renderer, WebChartRenderer)

    spec = _sent(balance)

    heating, cooling, solar, target, visits = spec["series"]
    # by the points sent: the cooling's at the kitchen and the office alone
    assert spec["pairs"][1][0] == [0, 2]
    assert cooling["bases"] == [120, 95]
    assert (heating["bases"], solar["bases"], visits["bases"]) == ([0, 0, 0],) * 3
    assert "bases" not in target
    # each stack in its axis' slot
    assert (heating["offset"], visits["offset"]) == (pytest.approx(-0.2), pytest.approx(0.2))
    assert (spec["y"]["stack"], spec["y2"]["stack"]) == ([-60, 150], [0, 5])
    balance.bar_mode = BarMode.GROUPED
    assert "stack" not in _sent(balance)["y"]


def test_bars_without_categories_are_sent_at_their_x_on_a_linear_axis() -> None:
    main_view = ChartPagesMainView()
    main_view.render(RendererType.WEB)
    main_view.router.navigate(main_view.router.chart.route)  # built once it shows
    ages = main_view.router.chart.ages
    assert isinstance(ages.renderer, WebChartRenderer)

    spec = _sent(ages)

    assert "categories" not in spec
    assert spec["x"]["log"] is False  # bars: never a log axis, even when asked
    assert spec["data"] == [[10, 20, 40], [4, 6, 5]]
    # the smallest step between two x, which a bar takes its share of
    assert spec["bar_step"] == 10
    assert (spec["series"][0]["offset"], spec["series"][0]["width"]) == (0, 8)


def test_a_horizontal_chart_is_sent_as_one_and_swapped_when_it_stands() -> None:
    main_view = ChartPagesMainView()
    main_view.render(RendererType.WEB)
    main_view.router.navigate(main_view.router.chart.route)  # built once it shows
    pickups = main_view.router.chart.pickups
    assert isinstance(pickups.renderer, WebChartRenderer)

    spec = _sent(pickups)

    # the axes as they are, which the page lays out: the x down the side
    assert spec["horizontal"] is True
    assert (spec["x"]["label"], spec["y"]["label"]) == ("Station", "Pickups (k)")
    with collect_dirty() as dirty:
        pickups.horizontal = False
        spec = _chart_spec(render_dirty(dirty), pickups)
    assert "horizontal" not in spec


def test_a_chart_without_bars_sends_no_bar_step() -> None:
    main_view = ChartPagesMainView()
    main_view.render(RendererType.WEB)
    main_view.router.navigate(main_view.router.chart.route)  # built once it shows
    chart = main_view.router.chart.chart
    assert isinstance(chart.renderer, WebChartRenderer)

    assert "bar_step" not in _sent(chart)


def test_a_log_axis_sends_only_what_it_can_show() -> None:
    main_view = ChartPagesMainView()
    main_view.render(RendererType.WEB)
    page = main_view.router.chart
    main_view.router.navigate(page.route)  # its charts are built once it shows
    chart, energy = page.chart, page.energy
    assert isinstance(chart.renderer, WebChartRenderer)
    assert isinstance(energy.renderer, WebChartRenderer)
    chart.series = [Series.line("Decay", [0, 1, 10, 100], [5, -1, 10, 100])]
    chart.x = attrs.evolve(chart.x, scale=Scale.LOG)
    chart.y = attrs.evolve(chart.y, scale=Scale.LOG)
    energy.series = [Series.bars("Heating", [1000, 0, 50])]
    energy.x = attrs.evolve(energy.x, scale=Scale.LOG)
    energy.y = attrs.evolve(energy.y, scale=Scale.LOG)

    spec = _sent(chart)
    assert (spec["x"]["log"], spec["y"]["log"]) == (True, True)
    # no x of 0 on a log axis: left out; a y of -1: a gap
    assert spec["data"] == [[1, 10, 100], [None, 10, 100]]
    bars = _sent(energy)
    assert (bars["x"]["log"], bars["y"]["log"]) == (False, True)  # x: its categories
    assert bars["data"] == [[0, 2], [1000, 50]]  # no bar of 0 on a log axis


def test_the_chart_s_corner_downloads_its_image_at_the_zoom_asked(
    chart_views: list[PipeChartMainView],
    chart_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pytest.importorskip("matplotlib")
    page = chart_client.get("/").text
    (main_view,) = chart_views
    main_view.add_curve()
    chart_id = _widget_id(main_view.chart.renderer)
    tag = _page_tag(page)
    figure = _element(page, chart_id)
    links = [element for element in figure.descendants if element[0] == "a"]
    ((_, link),) = links
    assert link["href"] == f"/_composeui/widget/{chart_id}/image?format=pdf&session={tag}"
    assert "download" in link
    assert (
        "select",
        {
            "class": "select select-xs join-item w-auto",
            "aria-label": "Image format",
            "data-chart-format": None,
        },
    ) in figure.descendants
    drawn: list[chartimage.ImageOptions] = []
    draw = chartimage.chart_image_bytes

    def chart_image_bytes(
        chart: ChartView, image_format: str, options: chartimage.ImageOptions
    ) -> bytes:
        drawn.append(options)
        return draw(chart, image_format, options)

    monkeypatch.setattr(chartimage, "chart_image_bytes", chart_image_bytes)

    response = chart_client.get(
        f"/_composeui/widget/{chart_id}/image",
        params={
            "session": tag,
            "format": "svg",
            "x_min": 0.5,
            "x_max": "1.5",
            "y2_min": 1,
            "y2_max": 100,
        },
    )

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/svg+xml"
    assert response.headers["content-disposition"] == (
        "attachment; filename=\"Pressure Drop.svg\"; filename*=UTF-8''Pressure%20Drop.svg"
    )
    assert "Flow Rate (L/s)" in response.text
    (options,) = drawn
    assert (options.x_range, options.y_range, options.y2_range) == ((0.5, 1.5), None, (1, 100))
    bad = chart_client.get(
        f"/_composeui/widget/{chart_id}/image", params={"session": tag, "format": "jpg"}
    )
    assert bad.status_code == 400
    assert (
        chart_client.get(
            f"/_composeui/widget/{chart_id}/image",
            params={"session": tag, "x_min": "a", "x_max": "1"},
        ).status_code
        == 400
    )
    infinite = chart_client.get(
        f"/_composeui/widget/{chart_id}/image",
        params={"session": tag, "x_min": "-inf", "x_max": "1"},
    )
    assert infinite.status_code == 400
    assert (
        chart_client.get(
            f"/_composeui/widget/{_widget_id(main_view.buttons.add.renderer)}/image",
            params={"session": tag},
        ).status_code
        == 404
    )
    # a link that names no session's page, which a redirect would save as the file
    untagged = chart_client.get(f"/_composeui/widget/{chart_id}/image", follow_redirects=False)
    assert untagged.status_code == 404
    # nor one of another session's page, such as one before a wake, whose ids may be others'
    other = chart_client.get(f"/_composeui/widget/{chart_id}/image", params={"session": "0" * 32})
    assert other.status_code == 404


def test_without_matplotlib_the_page_draws_the_chart_s_png(
    chart_views: list[PipeChartMainView],
    chart_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(chartimage, "is_available", lambda: False)
    page = chart_client.get("/").text
    (main_view,) = chart_views
    chart_id = _widget_id(main_view.chart.renderer)
    figure = _element(page, chart_id)

    tags = [tag for tag, _ in figure.descendants]
    assert "select" not in tags
    assert "a" not in tags
    (button,) = [
        attributes
        for tag, attributes in figure.descendants
        if tag == "button" and "data-chart-png" in attributes
    ]
    assert button["data-chart-png"] == "Pressure Drop.png"
    address = f"/_composeui/widget/{chart_id}/image"
    assert chart_client.get(address, params={"session": _page_tag(page)}).status_code == 404


def test_only_ordered_finite_ranges_reach_an_enabled_chart() -> None:
    view = BatmanMainView()
    view.render(RendererType.WEB)
    chart = view.chart
    assert isinstance(chart.renderer, WebChartRenderer)
    ranges: list[tuple[float, float]] = []
    chart.range_selected.connect(lambda low, high: ranges.append((low, high)))
    valid = {"low": "-0.5", "high": "2"}
    chart.renderer.dispatch("range", valid)
    for form in (
        {},
        {"low": "bad", "high": "2"},
        {"low": "-inf", "high": "2"},
        {"low": "1", "high": "inf"},
        {"low": "2", "high": "2"},
        {"low": "3", "high": "2"},
    ):
        with pytest.raises(UnsupportedEventError):
            chart.renderer.dispatch("range", form)
    chart.is_enabled = False
    with pytest.raises(UnsupportedEventError):
        chart.renderer.dispatch("range", valid)
    assert ranges == [(-0.5, 2)]


def _given_region(view: ChartView | HeatmapView) -> dict[str, Any]:
    """Get the region that the view's figure gives the page, with its number."""
    assert isinstance(view.renderer, (WebChartRenderer, WebHeatmapRenderer))
    plot = _element(view.renderer.to_html(), f"{_widget_id(view.renderer)}-plot")
    region: dict[str, Any] = json.loads(plot.attributes["data-chart-region"] or "")
    return region


def _line_chart() -> ChartView:
    return ChartView(series=[Series.line("Load", [1, 10], [1, 2])])


def _pickups_heatmap() -> HeatmapView:
    return HeatmapView(grid=PICKUPS)


#: what makes a new view with a region for each run of a test, which changes it
_REGION_VIEWS = [
    pytest.param(_line_chart, id="chart"),
    pytest.param(_pickups_heatmap, id="heatmap"),
]


@pytest.mark.parametrize("new_view", _REGION_VIEWS)
def test_the_region_that_the_user_zoomed_into_reaches_the_view(
    new_view: Callable[[], ChartView | HeatmapView],
) -> None:
    view = new_view()
    view.render(RendererType.WEB)
    renderer = view.renderer
    assert isinstance(renderer, (WebChartRenderer, WebHeatmapRenderer))
    regions: list[ChartRegion | None] = []
    view.region_changed.connect(lambda: regions.append(view.region))
    x, y = {"x_min": "1", "x_max": "2"}, {"y_min": "0.5", "y_max": "1.5"}
    number = {"number": str(_given_region(view)["number"])}

    with collect_dirty() as dirty:
        renderer.dispatch("region", {**number, **x, **y})
        renderer.dispatch("region", {**number, **y})
        renderer.dispatch("region", number)  # a double click
    assert dirty == {}  # the page shows it already
    assert regions == [ChartRegion((1, 2), (0.5, 1.5)), ChartRegion(y=(0.5, 1.5)), None]

    for form in (
        {"x_min": "bad", "x_max": "2"},
        {"x_min": "-inf", "x_max": "2"},
        {"x_min": "2", "x_max": "1"},
        {"y_min": "1", "y_max": "1"},
    ):
        with pytest.raises(UnsupportedEventError):
            renderer.dispatch("region", {**number, **form})
    view.is_enabled = False
    with pytest.raises(UnsupportedEventError):
        renderer.dispatch("region", {**number, **x})
    assert len(regions) == 3


def test_the_app_s_region_is_sent_and_wins_over_the_user_s_late_one() -> None:
    chart = ChartView(series=[Series.line("Load", [1, 10], [1, 2])])
    chart.render(RendererType.WEB)
    renderer = chart.renderer
    assert isinstance(renderer, WebChartRenderer)
    told: list[bool] = []
    chart.region_changed.connect(lambda: told.append(True))
    version, shown = _chart_version(chart), _given_region(chart)
    assert (shown["x"], shown["y"]) == (None, None)

    with collect_dirty() as dirty:
        chart.region = ChartRegion(x=(2, 4))
    assert list(dirty.values()) == [renderer]
    # the page moves its chart there, without drawing it again
    first = _given_region(chart)
    assert (first["x"], first["y"], _chart_version(chart)) == ([2, 4], None, version)
    assert first["number"] != shown["number"]

    # zoomed before the page showed the app's: the number of the one before
    late = {"number": str(shown["number"]), "x_min": "5", "x_max": "6"}
    renderer.dispatch("region", late)
    assert (chart.region, told) == (ChartRegion(x=(2, 4)), [])
    # the same region again: the user may have zoomed since
    chart.region = ChartRegion(x=(2, 4))
    assert _given_region(chart)["number"] != first["number"]
    # what a log axis can't show is left out
    chart.region = ChartRegion(x=(0, 4), y=(1, 2))
    chart.x = attrs.evolve(chart.x, title="Time")
    chart.y = attrs.evolve(chart.y, scale=Scale.LOG)  # another scale clears its range
    assert (_given_region(chart)["x"], _given_region(chart)["y"]) == ([0, 4], None)
    log = ChartView(x=chart.y, series=chart.series, region=ChartRegion(x=(0, 4)))
    log.render(RendererType.WEB)
    assert _given_region(log)["x"] is None


def _tools(view: ChartView | HeatmapView | PieChartView) -> dict[str, dict[str, str | None]]:
    """Get the attributes of the buttons and the links over the view's figure, by their names."""
    assert isinstance(view.renderer, (WebChartRenderer, WebHeatmapRenderer, WebPieChartRenderer))
    figure = _element(view.renderer.to_html(), _widget_id(view.renderer))
    return {
        attributes.get("aria-label") or "": attributes  # Enlarge shows its text
        for tag, attributes in figure.descendants
        if tag in {"button", "a"}
    }


@pytest.mark.parametrize("new_view", _REGION_VIEWS)
def test_the_toolbar_shows_what_a_drag_does_and_the_user_changes_it(
    new_view: Callable[[], ChartView | HeatmapView],
) -> None:
    view = new_view()
    view.render(RendererType.WEB)
    renderer = view.renderer
    assert isinstance(renderer, (WebChartRenderer, WebHeatmapRenderer))
    plot_id = f"{_widget_id(renderer)}-plot"

    def shown() -> tuple[str | None, str | None, str | None]:
        tools = _tools(view)
        drag = _element(renderer.to_html(), plot_id).attributes["data-chart-drag"]
        return drag, tools["Zoom"]["aria-pressed"], tools["Pan"]["aria-pressed"]

    assert list(_tools(view)) == ["Zoom", "Pan", "Reset View", "Save Image"]
    assert shown() == ("zoom", "true", "false")  # what a drag does by itself on the web
    assert "disabled" in _tools(view)["Reset View"]

    with collect_dirty() as dirty:
        renderer.dispatch("drag_mode", {"mode": "pan"})
    # drawn again: an answer on its way may hold the figure of the mode before
    assert list(dirty.values()) == [renderer]
    assert (view.drag_mode, shown()) == (DragMode.PAN, ("pan", "false", "true"))
    view.region = ChartRegion(x=(1, 2))
    assert "disabled" not in _tools(view)["Reset View"]
    for mode in ({}, {"mode": "turn"}):
        with pytest.raises(UnsupportedEventError):
            renderer.dispatch("drag_mode", mode)

    view.is_enabled = False
    with pytest.raises(UnsupportedEventError):
        renderer.dispatch("drag_mode", {"mode": "zoom"})
    plot = _element(renderer.to_html(), plot_id).attributes
    assert "data-chart-disabled" in plot  # no gesture
    disabled = [name for name, tool in _tools(view).items() if "disabled" in tool]
    assert disabled == ["Zoom", "Pan", "Reset View"]  # the image stays
    assert view.drag_mode is DragMode.PAN


def _one_slice_pie() -> PieChartView:
    return PieChartView(slices=[Slice("A", 1)])


@pytest.mark.parametrize("new_view", [*_REGION_VIEWS, pytest.param(_one_slice_pie, id="pie")])
def test_a_figure_without_its_toolbar_keeps_only_enlarge(
    new_view: Callable[[], ChartView | HeatmapView | PieChartView],
) -> None:
    view = new_view()
    view.can_enlarge = True
    view.render(RendererType.WEB)
    assert "Save Image" in _tools(view)

    view.show_toolbar = False

    assert isinstance(view.renderer, (WebChartRenderer, WebHeatmapRenderer, WebPieChartRenderer))
    figure = _element(view.renderer.to_html(), _widget_id(view.renderer))
    tools = [attributes for tag, attributes in figure.descendants if tag in {"button", "a"}]
    assert ["data-enlarge" in tool for tool in tools] == [True]


def test_a_click_on_the_chart_reaches_the_view() -> None:
    main_view = BatmanMainView()
    main_view.render(RendererType.WEB)
    chart = main_view.chart
    assert isinstance(chart.renderer, WebChartRenderer)

    with collect_dirty() as dirty:
        chart.renderer.dispatch("click", {"x": "0", "y": "0.5"})
        message = _swapped(render_dirty(dirty), _widget_id(main_view.message.renderer))
    assert message.text == "I'm Batman"
    for form in ({"x": "a", "y": "0"}, {"x": "nan", "y": "0"}, {}):
        with pytest.raises(UnsupportedEventError):
            chart.renderer.dispatch("click", form)
    chart.is_enabled = False
    with pytest.raises(UnsupportedEventError):
        chart.renderer.dispatch("click", {"x": "0", "y": "0"})


def test_a_click_in_the_legend_hides_and_shows_its_series() -> None:
    main_view = BatmanMainView()
    main_view.render(RendererType.WEB)
    chart = main_view.chart
    assert isinstance(chart.renderer, WebChartRenderer)
    chart.series = [Series.line(name, [0, 1], [1, 2]) for name in ("TE", "TM", "RHCP")]
    chart.hidden_series = ["TM", "LHCP"]
    toggles: list[tuple[str, bool, list[str]]] = []
    chart.series_toggled.connect(
        lambda key, is_hidden: toggles.append((key, is_hidden, chart.hidden_series))
    )

    # several at once, with Ctrl held; the TM alone is hidden already
    chart.renderer.dispatch("series", {"hidden": '{"TE": true, "TM": true, "RHCP": true}'})
    chart.renderer.dispatch("series", {"hidden": '{"TM": false}'})

    hidden = ["TM", "LHCP", "TE", "RHCP"]
    assert toggles == [
        ("TE", True, hidden),
        ("RHCP", True, hidden),
        ("TM", False, ["LHCP", "TE", "RHCP"]),
    ]
    # a series that a stale page still shows: nothing changes, and the page gets the chart
    with collect_dirty() as dirty:
        chart.renderer.dispatch("series", {"hidden": '{"Gone": true}'})
        assert _swapped(render_dirty(dirty), _widget_id(chart.renderer)).tag == "figure"
    assert chart.hidden_series == ["LHCP", "TE", "RHCP"]
    crafted = ("TE", '["TE"]', '{"TE": "false"}', "[" * 100_000)
    for form in ({}, *({"hidden": hidden} for hidden in crafted)):
        with pytest.raises(UnsupportedEventError):
            chart.renderer.dispatch("series", form)
    version = _chart_version(chart)
    assert "data-chart-disabled" not in chart.renderer.to_html()
    chart.is_enabled = False
    with pytest.raises(UnsupportedEventError):
        chart.renderer.dispatch("series", {"hidden": '{"TE": false}'})
    # the page stops the click, on the chart that it keeps
    assert "data-chart-disabled" in chart.renderer.to_html()
    assert _chart_version(chart) == version
    assert chart.hidden_series == ["LHCP", "TE", "RHCP"]


def test_a_series_sends_its_own_color_and_fill() -> None:
    main_view = BatmanMainView()
    main_view.render(RendererType.WEB)
    assert isinstance(main_view.chart.renderer, WebChartRenderer)

    spec = _sent(main_view.chart)

    assert [(series["color"], series["fill"]) for series in spec["series"]] == [
        ("#ffd700", True),
        ("#ffd700", True),
        ("#000000", True),
        ("#000000", True),
    ]


def test_the_chart_s_plot_is_as_tall_as_its_view_says() -> None:
    chart = ChartView(title="Pressure")
    chart.render(RendererType.WEB)
    assert isinstance(chart.renderer, WebChartRenderer)
    plot_id = f"{_widget_id(chart.renderer)}-plot"
    assert _element(chart.renderer.to_html(), plot_id).attributes["class"] == "h-72 w-full"

    with collect_dirty() as dirty:
        chart.height = 420
        plot = _element(render_dirty(dirty), plot_id)  # the figure swapped, at its height

    assert plot.attributes["style"] == "height: 420px"
    assert plot.attributes["class"] == "w-full"


def test_a_long_series_s_bucket_of_gaps_only_stays_a_gap() -> None:
    count = 100_000
    y = [math.sin(index / 50) for index in range(count)]
    y[40_000:41_000] = [math.nan] * 1000  # a whole bucket, and more
    chart = ChartView(series=[Series.line("Signal", range(count), y)])
    chart.render(RendererType.WEB)
    assert isinstance(chart.renderer, WebChartRenderer)

    xs, ys = _sent(chart)["data"]

    gap = [y for x, y in zip(xs, ys) if 40_000 <= x < 41_000]
    assert gap != []
    assert all(y is None for y in gap)


def test_a_color_legend_is_a_gradient_of_its_scale_with_round_ticks_under_it() -> None:
    views: list[ColorsMainView] = []

    class ColorsApp(WebApplication[ColorsMainView]):
        @override
        def setup_session(self, main_view: ColorsMainView) -> None:
            views.append(main_view)

    app = ColorsApp(build_main_view=ColorsMainView)
    with _Browser(app.create_starlette_app()) as client:
        page = client.get("/").text
        (view,) = views
        temperature_id = _widget_id(view.legends.temperature.renderer)
        stress_id = _widget_id(view.legends.stress.renderer)
        legend = _element(page, temperature_id)
        assert "Temperature (K)" in legend.text
        (bar,) = [attrs for _, attrs in legend.descendants if "data-color-bar" in attrs]
        assert bar.get("role") == "img"
        assert bar.get("aria-label") == "Temperature (K), 0 to 10"
        gradient = bar.get("style") or ""
        assert gradient.startswith("background: linear-gradient(to right, #440154 0%, ")
        assert gradient.endswith(", #fde725 100%)")
        assert _ticks(page) == [
            ("0.000", "0"),
            ("20.000", "2"),
            ("40.000", "4"),
            ("60.000", "6"),
            ("80.000", "8"),
            ("100.000", "10"),
        ]
        assert _element(page, stress_id).text == ""  # no title, no range yet

        view.legends.stress.low = -2
        view.legends.stress.high = 2
        view.legends.stress.title = "<Stress>"
        fragment = client.get(f"/_composeui/widget/{stress_id}").text
        assert _element(fragment, stress_id).text.startswith("<Stress>")  # escaped, as text
        assert [text for _, text in _ticks(fragment)] == ["-2", "-1", "0", "1", "2"]
        view.legends.stress.value_format = "{:.1f} <MPa>"
        fragment = client.get(f"/_composeui/widget/{stress_id}").text
        legend = _element(fragment, stress_id)
        assert "-2.0 <MPa>" in legend.text  # escaped, as text
        (bar,) = [attrs for _, attrs in legend.descendants if "data-color-bar" in attrs]
        assert bar.get("aria-label") == "<Stress>, -2.0 <MPa> to 2.0 <MPa>"
        view.legends.stress.scale = ColorScale(["#000000", "#ffffff"], bands=2)
        fragment = client.get(f"/_composeui/widget/{stress_id}").text
        assert "(to right, #000000 0%, #000000 50%, #ffffff 50%, #ffffff 100%)" in fragment


def _ticks(markup: str) -> list[tuple[str, str]]:
    """Get the place, in percent, and the text of each tick of the legends in `markup`."""
    return re.findall(r'style="left: ([0-9.]+)%">([^<]*)</span>', markup)


def _pie_html(main_view: PiesMainView, name: str) -> tuple[str, str]:
    """Get a pie chart's HTML and its widget's id."""
    renderer = getattr(main_view.pies, name).renderer
    assert isinstance(renderer, WebPieChartRenderer)
    return renderer.to_html(), renderer.widget_id


def test_the_pie_chart_is_an_svg_of_its_slices_in_the_series_colors_and_a_legend() -> None:
    main_view = PiesMainView()
    main_view.render(RendererType.WEB)

    html, pie_id = _pie_html(main_view, "expenses")

    figure = _element(html, pie_id)
    assert figure.tag == "figure"
    paths = [
        attributes
        for tag, attributes in figure.descendants
        if tag == "path" and "style" in attributes  # not the toolbar's icon
    ]
    fills = [re.search(r"fill: ([^;]+);", path["style"] or "") for path in paths]
    assert [fill.group(1) if fill else None for fill in fills] == [
        "var(--cui-series-0)",
        "var(--cui-series-1)",
        "var(--cui-series-2)",
        # the rest: a gray between the theme's text and background
        "color-mix(in oklab, var(--color-base-content) 35%, var(--color-base-100))",
    ]
    # clockwise from the top: Rent from the top, by the right, to the bottom, in the ring
    assert paths[0]["d"] == (
        "M 0.00000 -1.00000 A 1 1 0 0 1 1.00000 0.00000 A 1 1 0 0 1 0.00000 1.00000"
        " L 0.00000 0.50000 A 0.5 0.5 0 0 0 0.50000 0.00000"
        " A 0.5 0.5 0 0 0 0.00000 -0.50000 Z"
    )
    shown = [
        "Rent: 500 (50%)",
        "Food: 250 (25%)",
        "Transport: 100 (10%)",
        "Other: 150 (15%)",
    ]
    assert re.findall(r"<title>(.*?)</title>", html) == shown  # on hover
    legend = [attributes for tag, attributes in figure.descendants if tag == "li"]
    assert len(legend) == 4
    for text in shown:
        assert text in figure.text
    (svg,) = [
        attributes
        for tag, attributes in figure.descendants
        if tag == "svg" and "role" in attributes  # not the toolbar's icon
    ]
    assert svg["aria-label"] == (
        "Expenses: Rent 500 (50%), Food 250 (25%), Transport 100 (10%), Other 150 (15%)"
    )
    assert "width: 18rem; height: 18rem" in (svg["style"] or "")
    assert "Expenses" in figure.text

    votes, votes_id = _pie_html(main_view, "votes")
    styles = {
        tag: attributes["style"] or ""
        for tag, attributes in reversed(_element(votes, votes_id).descendants)
        if "style" in attributes  # not the toolbar's icon
    }
    assert "height: 160px" in styles["svg"]
    assert "fill: #228833;" in styles["path"]  # the first slice's


def test_a_pie_chart_shows_a_whole_turn_and_its_text_as_set() -> None:
    main_view = PiesMainView()
    main_view.render(RendererType.WEB)
    pie = main_view.pies.votes
    hostile = '<b>"&amp;</b>'
    pie.title = ""
    pie.slices = [Slice(hostile, 3)]

    html, pie_id = _pie_html(main_view, "votes")

    figure = _element(html, pie_id)
    (path,) = [
        attributes
        for tag, attributes in figure.descendants
        if tag == "path" and "style" in attributes  # not the toolbar's icon
    ]
    # a whole turn in two halves, by the bottom: one arc from a point to itself draws none
    assert path["d"] == (
        "M 0.00000 -1.00000 A 1 1 0 0 1 0.00000 1.00000 A 1 1 0 0 1 0.00000 -1.00000 L 0 0 Z"
    )
    assert "figcaption" not in [tag for tag, _ in figure.descendants]
    assert "b" not in [tag for tag, _ in figure.descendants]
    assert figure.text.count(f"{hostile}: 3 (100%)") == 2  # its hover and its legend


def test_the_pie_chart_s_corner_downloads_its_whole_image() -> None:
    pytest.importorskip("matplotlib")
    views: list[PiesMainView] = []

    class PiesApp(WebApplication[PiesMainView]):
        def __init__(self) -> None:
            super().__init__(build_main_view=PiesMainView)

        @override
        def setup_session(self, main_view: PiesMainView) -> None:
            views.append(main_view)

    with _Browser(PiesApp().create_starlette_app()) as client:
        page = client.get("/").text
        (main_view,) = views
        pie_id = _widget_id(main_view.pies.expenses.renderer)
        figure = _element(page, pie_id)
        # a form whose select names the format: the browser downloads with no script
        (form,) = [attributes for tag, attributes in figure.descendants if tag == "form"]
        assert (form["method"], form["action"]) == ("get", f"/_composeui/widget/{pie_id}/image")
        (select,) = [attributes for tag, attributes in figure.descendants if tag == "select"]
        assert select["name"] == "format"
        # its hidden fields name its session, which the route checks
        hidden = {
            str(attributes["name"]): str(attributes["value"])
            for tag, attributes in figure.descendants
            if tag == "input" and attributes["type"] == "hidden"
        }
        assert hidden == {"session": _page_tag(page)}

        # a pie has no zoom: a range changes nothing
        response = client.get(
            f"/_composeui/widget/{pie_id}/image",
            params={**hidden, "format": "svg", "x_min": 1, "x_max": 2},
        )

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/svg+xml"
    assert 'filename="Expenses.svg"' in response.headers["content-disposition"]
    assert "Other: 150 (15%)" in response.text


def test_without_matplotlib_the_pie_chart_has_no_image(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(chartimage, "is_available", lambda: False)
    main_view = PiesMainView()
    main_view.render(RendererType.WEB)

    html, pie_id = _pie_html(main_view, "expenses")

    tags = [tag for tag, _ in _element(html, pie_id).descendants]
    assert "form" not in tags
    assert "select" not in tags


@pytest.fixture
def heatmap_views() -> list[HeatmapsMainView]:
    """Each session's main view, kept by `heatmap_client`'s app."""
    return []


@pytest.fixture
def heatmap_client(heatmap_views: list[HeatmapsMainView]) -> Iterator[TestClient]:
    class HeatmapApp(WebApplication[HeatmapsMainView]):
        def __init__(self) -> None:
            super().__init__(build_main_view=HeatmapsMainView)

        @override
        def setup_session(self, main_view: HeatmapsMainView) -> None:
            heatmap_views.append(main_view)

    with _Browser(HeatmapApp().create_starlette_app()) as client:
        yield client


def _heatmap_spec(markup: str, heatmap: HeatmapView) -> dict[str, Any]:
    plot = _element(markup, f"{_widget_id(heatmap.renderer)}-plot")
    spec: dict[str, Any] = json.loads(plot.attributes["data-chart"] or "")
    return spec


def test_a_heatmap_sends_its_cells_colored_for_the_page_to_draw_and_its_legend(
    heatmap_views: list[HeatmapsMainView], heatmap_client: TestClient
) -> None:
    page = heatmap_client.get("/").text
    (main_view,) = heatmap_views
    pickups, sweep = main_view.heatmaps.pickups, main_view.heatmaps.sweep

    spec = _heatmap_spec(page, pickups)

    assert spec["heatmap"] is True
    assert spec["columns"] == {
        "edges": [-0.5, 0.5, 1.5, 2.5, 3.5],
        "texts": ["0h", "6h", "12h", "18h"],
        "named": True,
    }
    assert spec["rows"]["texts"] == ["Mon", "Tue", "Wed"]
    assert spec["titles"] == ["Hour", "Day", "Pickups"]
    assert spec["colors"] == HeatmapView.cell_colors(PICKUPS, pickups.color_scale)
    assert spec["colors"][1][1] is None  # the empty cell
    assert spec["texts"][1] == ["50", "", "70", "80"]
    assert spec["inks"][2] == ["#ffffff", "#ffffff", "#ffffff", "#000000"]  # 100 on yellow
    figure = _element(page, _widget_id(pickups.renderer))
    (plot,) = [attrs for _, attrs in figure.descendants if "data-chart" in attrs]
    assert plot["aria-label"] == "Pickups: Pickups by Day by Hour"
    assert plot["style"] == "height: 300px"
    (bar,) = [attrs for _, attrs in figure.descendants if "data-color-bar" in attrs]
    assert bar["aria-label"] == "Pickups, 0 to 100"
    numbers = _heatmap_spec(page, sweep)
    assert numbers["columns"] == {"edges": [0.5, 1.5, 3.0, 5.0], "texts": ["1", "2", "4"]}
    assert numbers["titles"] == ["Length (m)", "Load (kN)", "Stress (MPa)"]
    assert "inks" not in numbers  # values not shown

    pickups.value_color = "#ff0000"
    pickups.grid = attrs.evolve(PICKUPS, rows=["Mon", "<Tue>", "Wed"])
    fragment = heatmap_client.get(f"/_composeui/widget/{_widget_id(pickups.renderer)}").text

    spec = _heatmap_spec(fragment, pickups)
    assert spec["rows"]["texts"] == ["Mon", "<Tue>", "Wed"]
    assert "<Tue>" not in fragment  # escaped in the attribute
    assert {ink for row in spec["inks"] for ink in row} == {"#ff0000", None}


def test_a_click_on_a_heatmap_s_cell_emits_the_cell() -> None:
    main_view = HeatmapsMainView()
    main_view.render(RendererType.WEB)
    pickups = main_view.heatmaps.pickups
    assert isinstance(pickups.renderer, WebHeatmapRenderer)
    clicked: list[tuple[int, int]] = []
    pickups.clicked.connect(lambda column, row: clicked.append((column, row)))

    pickups.renderer.dispatch("click", {"x": "2.9", "y": "1.2"})
    pickups.renderer.dispatch("click", {"x": "9", "y": "0"})  # past the cells

    assert clicked == [(3, 1)]
    for form in ({"x": "a", "y": "0"}, {"x": "nan", "y": "0"}, {"x": "0", "y": "inf"}, {}):
        with pytest.raises(UnsupportedEventError):
            pickups.renderer.dispatch("click", form)
    pickups.is_enabled = False
    with pytest.raises(UnsupportedEventError):
        pickups.renderer.dispatch("click", {"x": "0", "y": "0"})


def test_a_heatmap_s_corner_downloads_its_image_at_the_zoom_asked(
    heatmap_views: list[HeatmapsMainView],
    heatmap_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pytest.importorskip("matplotlib")
    page = heatmap_client.get("/").text
    (main_view,) = heatmap_views
    heatmap_id = _widget_id(main_view.heatmaps.pickups.renderer)
    tag = _page_tag(page)
    figure = _element(page, heatmap_id)
    (link,) = [attributes for tag, attributes in figure.descendants if tag == "a"]
    assert link["href"] == f"/_composeui/widget/{heatmap_id}/image?format=pdf&session={tag}"
    drawn: list[chartimage.ImageOptions] = []
    draw = chartimage.chart_image_bytes

    def chart_image_bytes(
        chart: HeatmapView, image_format: str, options: chartimage.ImageOptions
    ) -> bytes:
        drawn.append(options)
        return draw(chart, image_format, options)

    monkeypatch.setattr(chartimage, "chart_image_bytes", chart_image_bytes)

    response = heatmap_client.get(
        f"/_composeui/widget/{heatmap_id}/image",
        params={
            "session": tag,
            "format": "svg",
            "x_min": 0.5,
            "x_max": 2.5,
            "y_min": -0.5,
            "y_max": 1.5,
        },
    )

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/svg+xml"
    assert 'filename="Pickups.svg"' in response.headers["content-disposition"]
    (options,) = drawn
    assert (options.x_range, options.y_range) == ((0.5, 2.5), (-0.5, 1.5))


def test_without_matplotlib_a_heatmap_has_no_image_to_download(
    heatmap_views: list[HeatmapsMainView],
    heatmap_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(chartimage, "is_available", lambda: False)
    page = heatmap_client.get("/").text
    (main_view,) = heatmap_views
    heatmap_id = _widget_id(main_view.heatmaps.pickups.renderer)

    figure = _element(page, heatmap_id)

    assert "a" not in [tag for tag, _ in figure.descendants]
    buttons = [attributes for tag, attributes in figure.descendants if tag == "button"]
    assert [button["aria-label"] for button in buttons] == ["Zoom", "Pan", "Reset View"]


def test_the_place_zoomed_into_stays_once_its_page_is_built_again_but_for_the_app_s() -> None:
    """The browser keeps it under the chart's id and the number of the region it was given."""
    main_view = LeftPagesMainView()
    chart = main_view.router.pipe.flow
    chart.series = [Series.line("Flow", [1, 10], [1, 2])]
    session = WebSession(main_view, kept_pages=2)
    chart.region = ChartRegion(x=(2, 4))
    given = _given_region(chart)
    chart_id = _widget_id(chart.renderer)
    zoom = {"number": str(given["number"]), "x_min": "5", "x_max": "6"}
    session.handle_event(chart_id, "region", zoom)

    _show_pages(session, "pump", "help", "pipe")
    again = _given_region(chart)
    assert (again["number"], again["x"]) == (given["number"], [5, 6])

    _show_pages(session, "pump", "help")
    chart.region = ChartRegion(x=(1, 3))  # the app's, while the page is freed
    _show_pages(session, "pipe")
    assert _given_region(chart)["number"] != given["number"]
    session.handle_event(chart_id, "region", zoom)  # late: zoomed on the page before
    assert chart.region == ChartRegion(x=(1, 3))
    session.close()
