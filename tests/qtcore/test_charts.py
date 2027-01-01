"""Tests of the Qt chart."""

from __future__ import annotations

import datetime
import itertools
import math
import re
import warnings
from typing import TYPE_CHECKING, Optional

import attrs
import numpy as np
import pyqtgraph as pg
import pytest
from pyqtgraph.graphicsItems.ViewBox.ViewBoxMenu import ViewBoxMenu
from qtpy.QtCore import QBuffer, QByteArray, QEvent, QObject, QPoint, QPointF, QRectF, Qt
from qtpy.QtGui import (
    QColor,
    QFont,
    QHelpEvent,
    QImage,
    QMouseEvent,
    QPainter,
    QPalette,
)
from qtpy.QtSvg import QSvgGenerator, QSvgRenderer
from qtpy.QtTest import QTest
from qtpy.QtWidgets import (
    QApplication,
    QFileDialog,
    QMainWindow,
    QMenu,
    QRubberBand,
    QStyleOptionGraphicsItem,
    QToolButton,
    QToolTip,
    QWidget,
)
from typing_extensions import override

from composeui.core import chartimage
from composeui.core.chartcolors import OVERLAID_OPACITY, REST_COLORS, SERIES_COLORS
from composeui.core.colorscale import ColorScale
from composeui.core.registry import RendererType
from composeui.core.view import (
    Axis,
    BarMode,
    ChartRegion,
    ChartView,
    DragMode,
    HeatmapGrid,
    HeatmapView,
    LineStyle,
    ReferenceLine,
    Scale,
    Series,
    define_view,
)
from composeui.qtcore.qtrenderer import QtWidgetRenderer
from composeui.qtcore.widgets.qchart import QChart
from composeui.qtcore.widgets.qcharttoolbar import TOOLBAR_HEIGHT
from composeui.qtcore.widgets.qcolorlegend import QColorLegend
from composeui.qtcore.widgets.qcurvepoints import nearest_branch
from composeui.qtcore.widgets.qheatmap import QHeatmap
from composeui.qtcore.widgets.qpiechart import QPieArea, QPieChart
from composeui.qtcore.widgets.qplotbox import _SETTLE_TIME, QPlotBox
from tests.charts import ChartPagesMainView
from tests.colorscales import ColorsMainView
from tests.growth import growth
from tests.heatmaps import PICKUPS, SWEEP, HeatmapsMainView
from tests.piecharts import PiesMainView
from tests.pipechart import PipeChartMainView
from tests.qtcore.support import _drag, _plot_item, _view_box, _widget

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable
    from pathlib import Path

    from numpy.typing import NDArray
    from pyqtgraph.graphicsItems.LegendItem import ItemSample
    from pytestqt.qtbot import QtBot

    from composeui.core.chartimage import ImageOptions
    from composeui.core.view import AnySeries, LineSeries, PieChartView


def _rendered_chart(qtbot: QtBot) -> tuple[PipeChartMainView, QChart]:
    view = PipeChartMainView()
    view.render(RendererType.QT)
    assert isinstance(view.renderer, QtWidgetRenderer)
    window = view.renderer.qt_object
    assert isinstance(window, QMainWindow)
    qtbot.addWidget(window)
    window.resize(900, 700)
    window.show()
    assert isinstance(view.chart.renderer, QtWidgetRenderer)
    chart = view.chart.renderer.qt_object
    assert isinstance(chart, QChart)
    return view, chart


def _legend_entries(chart: QChart) -> list[tuple[ItemSample, pg.LabelItem]]:
    """Get the mark and the name of each series in the chart's legend."""
    legend = _plot_item(chart).legend
    assert legend is not None
    return list(legend.items)


def _click_at(
    qtbot: QtBot, chart: QChart, item: ItemSample | pg.LabelItem, button: Qt.MouseButton
) -> None:
    place = chart.mapFromScene(item.sceneBoundingRect().center())
    qtbot.mouseClick(chart.viewport(), button, pos=place)


def _click_in_legend(
    qtbot: QtBot, chart: QChart, name: str, button: Qt.MouseButton = Qt.MouseButton.LeftButton
) -> None:
    """Click the mark of the series named `name` in the chart's legend."""
    ((sample, _label),) = [entry for entry in _legend_entries(chart) if entry[1].text == name]
    _click_at(qtbot, chart, sample, button)


def _drawn_names(chart: QChart) -> list[str]:
    """Get the series drawn, by their names in the legend, in its order."""
    return [label.text for sample, label in _legend_entries(chart) if sample.item.isVisible()]


def _chart_scene(chart: pg.PlotWidget) -> pg.GraphicsScene:
    scene = chart.scene()
    assert isinstance(scene, pg.GraphicsScene)
    return scene


def test_a_chart_s_title_keeps_the_spaces_that_html_would_drop(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    view.chart.title = "  Fan  2   <b>  "
    title = _plot_item(chart).titleLabel.item
    assert title.toPlainText() == "  Fan  2   <b>  "


def test_the_chart_draws_each_series_by_its_own_x_with_a_gap_for_a_missing_value(
    qtbot: QtBot,
) -> None:
    view, chart = _rendered_chart(qtbot)
    plot = _plot_item(chart)
    view.chart.series = [
        Series.line("Pressure", [0, 1, 2, 3], [1, math.nan, 3, 4]),
        Series.line("Temperature", [0, 0.5], [2, 2]),  # an x of its own
    ]

    pressure, temperature = plot.listDataItems()
    x, y = pressure.getData()
    assert list(x) == [0, 1, 2, 3]
    assert math.isnan(y[1])  # a gap: drawn with `connect="finite"`
    assert pressure.opts["connect"] == "finite"
    assert len(temperature.getData()[0]) == 2
    view.chart.series = view.chart.series[1:]
    assert len(plot.listDataItems()) == 1


def test_new_series_keep_the_user_s_zoom(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    view.add_curve()
    view_box = _view_box(chart)
    view_box.setXRange(0.5, 1.0, padding=0)  # as the mouse wheel would

    view.pipe.diameter.value = 80
    view.add_curve()

    assert len(view.chart.series) == 2
    assert view_box.viewRange()[0] == [0.5, 1.0]


def test_hovering_the_chart_shows_the_values_at_the_cursor(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    view.chart.series = [Series.line("Pressure", [0, 1, 2], [10, 20, 30.5])]
    view_box = _view_box(chart)
    qtbot.waitUntil(lambda: view_box.viewRange()[0][1] >= 2)
    assert chart.hover_text() == ""

    _chart_scene(chart).sigMouseMoved.emit(view_box.mapViewToScene(QPointF(1.05, 15)))

    qtbot.waitUntil(lambda: chart.hover_text() != "")
    lines = chart.hover_text().splitlines()
    assert lines[0].endswith(" L/s")
    assert lines[1] == "Pressure: 20.00 kPa"  # its trailing zeros kept, as on the web
    if hasattr(QFont, "Tag"):  # digits of one width, from Qt 6.7
        assert QFont.Tag("tnum") in chart._hover.textItem.font().featureTags()  # noqa: SLF001 (the chart's hover label, which only Qt draws)
    _chart_scene(chart).sigMouseMoved.emit(QPointF(-10, -10))  # off the plot
    qtbot.waitUntil(lambda: chart.hover_text() == "")


def test_the_hover_shows_the_values_of_the_series_drawn_last(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    view.chart.series = [Series.line("Pressure", [0, 1, 2], [10, 20, 30.5])]
    view_box = _view_box(chart)
    qtbot.waitUntil(lambda: view_box.viewRange()[0][1] >= 2)
    _chart_scene(chart).sigMouseMoved.emit(view_box.mapViewToScene(QPointF(1.05, 15)))
    qtbot.waitUntil(lambda: "Pressure: 20.00 kPa" in chart.hover_text().splitlines())

    view.chart.series = [Series.line("Pressure", [0, 1, 2], [10, 25, 30.5])]
    _chart_scene(chart).sigMouseMoved.emit(view_box.mapViewToScene(QPointF(0.95, 15)))

    qtbot.waitUntil(lambda: "Pressure: 25.00 kPa" in chart.hover_text().splitlines())


def test_the_hover_shows_the_point_nearest_the_cursor_of_those_at_the_same_x(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    view.chart.y2 = Axis(scale=Scale.LOG)
    view.chart.series = [
        Series.scatter("Load", [1, 1, 1, 2], [10, 20, 30, 20]),
        Series.scatter("Life", [1, 1, 2], [1, 10_000, 100], on_y2=True),
    ]
    view_box = _view_box(chart)
    qtbot.waitUntil(lambda: (chart.shown_y2_range() or (0, 0))[1] >= 10_000)
    qtbot.waitUntil(lambda: view_box.viewRange()[0][1] >= 2)

    # straight to the hover, not through the mouse's rate-limited proxy
    chart.show_hover(view_box.mapViewToScene(QPointF(1.1, 11)))
    assert chart.hover_text().splitlines()[1:] == ["Load: 10 kPa", "Life: 1"]
    # over the middle, nearer the largest life on its log axis alone
    chart.show_hover(view_box.mapViewToScene(QPointF(1.1, 23)))
    assert chart.hover_text().splitlines()[1:] == ["Load: 20 kPa", "Life: 10000"]

    # horizontal bars: along the bottom
    view.chart.y2 = Axis()
    view.chart.series = [Series.bars("Load", [10, 50, 20], x=[1, 1, 2])]
    view.chart.horizontal = True
    qtbot.waitUntil(lambda: view_box.viewRange()[0][1] >= 50)
    for load in (10, 50):
        chart.show_hover(view_box.mapViewToScene(QPointF(load, 1)))
        assert chart.hover_text().splitlines()[1:] == [f"Load: {load} kPa"]

    # in a stack, the bar under the cursor: 0 to 10, 10 to 60
    view.chart.bar_mode = BarMode.STACKED
    qtbot.waitUntil(lambda: view_box.viewRange()[0][1] >= 60)
    for place, load in ((5, 10), (15, 50), (58, 50)):
        chart.show_hover(view_box.mapViewToScene(QPointF(place, 1)))
        assert chart.hover_text().splitlines()[1:] == [f"Load: {load} kPa"]


@pytest.mark.parametrize(
    ("line", "scale", "shown"),
    [
        # two sides, whose points are not at the same x, and past the last x, the nearest point
        (
            Series.line("Load", [0, 1.9, 4, 2.1, 0], [2, 4, 2, 0, 2]),
            Scale.LINEAR,
            {(1.8, 3): "4", (1.8, 1): "0", (0.4, 3): "2", (4.1, 3): "2"},
        ),
        # where the steep side crosses the cursor's x, not where its point is
        (
            Series.line("Load", [0, 4, 4, 0], [0, 10, 3, 3]),
            Scale.LINEAR,
            {(1.9, 4.5): "0", (1.9, 3.2): "3"},
        ),
        # one side upright: its point nearest the cursor; the gap leaves the other side
        (
            Series.line("Load", [1, 1, 3, math.nan, 3, 1], [1, 4, 4, 2, 1, 1]),
            Scale.LINEAR,
            {(1, 1.4): "1", (1, 3): "4", (2.9, 3): "4", (2.9, 1.2): "1"},
        ),
        # each value held to the left of its point, up to a gap
        (
            Series.line("Load", [4, 3, 2, 1], [1, 3, math.nan, 2], step=True),
            Scale.LINEAR,
            {(3.2, 2): "1", (2.2, 2): "3", (1.5, 2): None},
        ),
        (
            Series.line("Load", [1, 10, 100, 10, 1], [10, 100, 10, 1, 10]),
            Scale.LOG,
            {(5, 60): "100", (5, 1.7): "1"},
        ),
        (Series.line("Load", [2, 1], [math.nan, math.nan]), Scale.LINEAR, {(1.5, 0.5): None}),
    ],
    ids=["loop", "steep", "upright", "step", "log", "gaps"],
)
def test_the_hover_shows_the_part_of_a_line_nearest_the_cursor(
    qtbot: QtBot, line: LineSeries, scale: Scale, shown: dict[tuple[float, float], str | None]
) -> None:
    view, chart = _rendered_chart(qtbot)
    view.chart.reference_lines = []
    view.chart.x = Axis(scale=scale)
    view.chart.y = Axis(scale=scale)
    view.chart.series = [line]
    view_box = _view_box(chart)
    view_box.setRange(xRange=(0, 5), yRange=(0, 5), padding=0)

    found = {}
    for x, y in shown:
        place = (math.log10(x), math.log10(y)) if scale is Scale.LOG else (x, y)
        chart.show_hover(view_box.mapViewToScene(QPointF(*place)))
        lines = chart.hover_text().splitlines()[1:]
        found[x, y] = lines[0].removeprefix("Load: ") if lines else None

    assert found == shown


def test_the_hover_shows_the_nearest_end_of_an_upright_side() -> None:
    # at the x of the side itself, which a place on the screen reaches only by a chance rounding
    xs, ys = np.array([3.0, 1, 1]), np.array([0.0, 0, 8])

    assert nearest_branch(xs, ys, 1, 7, holds=False) == 2
    assert nearest_branch(xs, ys, 1, 3, holds=False) == 1


def test_the_hover_shows_the_bins_of_a_stacked_histogram_with_a_gap(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    view.chart.series = [Series.histogram("Count", [0, 1, 2, 3], [10, math.nan, 30])]
    view.chart.bar_mode = BarMode.STACKED
    view_box = _view_box(chart)
    qtbot.waitUntil(lambda: view_box.viewRange()[0][1] >= 3)

    for x, shown in ((0.5, ["Count: 10 kPa"]), (1.5, []), (2.5, ["Count: 30 kPa"])):
        chart.show_hover(view_box.mapViewToScene(QPointF(x, 5)))
        assert chart.hover_text().splitlines()[1:] == shown


def test_a_step_series_holds_each_value_until_the_next_point(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    view.chart.series = [Series.line("Running", [0, 2, 5], [1, 3, 2], step=True)]
    (running,) = _plot_item(chart).listDataItems()

    x, y = running.getData()
    assert (list(x), list(y)) == ([0, 2, 2, 5, 5], [1, 1, 3, 3, 2])
    view_box = _view_box(chart)
    qtbot.waitUntil(lambda: view_box.viewRange()[0][1] >= 5)
    # nearer 5 than 2, but still holding 2's value
    _chart_scene(chart).sigMouseMoved.emit(view_box.mapViewToScene(QPointF(4, 2)))
    qtbot.waitUntil(lambda: chart.hover_text() != "")
    assert chart.hover_text().splitlines()[1] == "Running: 3 kPa"  # a count, as it is

    view.chart.series = [Series.scatter("Running", [0, 2, 5], [1, 3, 2])]  # dots: as they are
    assert len(running.getData()[0]) == 3


def test_a_line_is_drawn_in_its_own_style_else_dashed_once_the_colors_come_around(
    qtbot: QtBot,
) -> None:
    view, chart = _rendered_chart(qtbot)
    count = len(SERIES_COLORS[False])
    # past the palette: one solid as asked, then one dashed, as the backend draws it
    view.chart.series = [
        Series.line("Forecast", [0, 1], [0, 1], style=LineStyle.DOTTED),
        *(Series.line(f"Run {index}", [0, 1], [index, index]) for index in range(1, count)),
        Series.line("Target", [0, 1], [1, 1], style=LineStyle.SOLID),
        Series.line("Limit", [0, 1], [2, 2]),
    ]

    items = _plot_item(chart).listDataItems()
    assert items[0].opts["pen"].style() == Qt.PenStyle.DotLine
    assert items[1].opts["pen"].style() == Qt.PenStyle.SolidLine
    assert items[count].opts["pen"].style() == Qt.PenStyle.SolidLine
    assert items[count + 1].opts["pen"].style() == Qt.PenStyle.CustomDashLine


def test_a_line_past_the_colors_is_dashed_in_the_legend_too(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    count = len(SERIES_COLORS[False])
    view.chart.series = [
        Series.line(f"Run {index}", [0, 1], [index, index]) for index in range(count + 1)
    ]

    def dashes(index: int) -> int:
        """Count the dashes that a series' mark paints in the legend."""
        mark = QImage(24, 24, QImage.Format.Format_ARGB32)
        mark.fill(Qt.GlobalColor.transparent)
        painter = QPainter(mark)
        _legend_entries(chart)[index][0].paint(painter)
        painter.end()
        painted = "".join("x" if mark.pixelColor(x, 11).alpha() > 0 else " " for x in range(24))
        return len(painted.split())

    assert dashes(0) == 1
    assert dashes(count) == 2


def test_the_chart_follows_the_palette(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    view.chart.series = [Series.line("Pressure", [0, 1], [0, 1])]
    (curve,) = _plot_item(chart).listDataItems()
    assert curve.opts["pen"].color().name() == SERIES_COLORS[False][0]
    palette = chart.palette()
    palette.setColor(QPalette.ColorRole.Window, QColor("#202020"))
    palette.setColor(QPalette.ColorRole.WindowText, QColor("#f0f0f0"))

    chart.setPalette(palette)

    assert curve.opts["pen"].color().name() == SERIES_COLORS[True][0]
    assert chart.backgroundBrush().color().name() == "#202020"
    assert _plot_item(chart).getAxis("left").textPen().color().name() == "#f0f0f0"
    # the same series: the legend keeps its names, in the new color
    ((_sample, label),) = _legend_entries(chart)
    assert "color:#f0f0f0" in label.item.toHtml()


# on the second y axis: the plot itself takes a removed series of the first out of the legend
_INLET = Series.line("Inlet", [0, 1], [0, 1], on_y2=True)
_OUTLET = Series.line("Outlet", [0, 1], [2, 1], on_y2=True)


@pytest.mark.parametrize(
    "series",
    [
        pytest.param([_INLET, attrs.evolve(_OUTLET, name="Outlet, 2 s")], id="renamed"),
        pytest.param([_INLET, attrs.evolve(_OUTLET, color="#ff0000")], id="recolored"),
        pytest.param([_INLET, Series.scatter("Outlet", [0, 1], [2, 1], on_y2=True)], id="dots"),
        pytest.param([_INLET, Series.bars("Outlet", [2, 1], on_y2=True)], id="bars"),
        pytest.param([_INLET], id="removed"),
        pytest.param([_OUTLET, _INLET], id="reordered"),
        pytest.param([_INLET, _OUTLET, Series.line("Pump", [0, 1], [3, 3])], id="added"),
    ],
)
def test_the_legend_of_a_changed_chart_is_the_one_of_a_new_chart(
    qtbot: QtBot, series: list[AnySeries]
) -> None:
    changed_view, changed = _rendered_chart(qtbot)
    changed_view.chart.series = [_INLET, _OUTLET]
    changed.grab()  # the first legend laid out
    new_view, new = _rendered_chart(qtbot)

    changed_view.chart.series = series
    new_view.chart.series = series

    assert _legend_image(changed) == _legend_image(new)


def test_the_legend_narrows_once_the_series_of_the_longest_name_is_removed(qtbot: QtBot) -> None:
    changed_view, changed = _rendered_chart(qtbot)
    longest = Series.line("Pressure drop measured at the outlet", [0, 1], [3, 3])
    changed_view.chart.series = [_INLET, longest]
    changed.grab()  # the first legend laid out
    new_view, new = _rendered_chart(qtbot)

    changed_view.chart.series = [_INLET]
    new_view.chart.series = [_INLET]

    assert _legend_image(changed) == _legend_image(new)


def _legend_image(chart: QChart) -> QImage:
    """Get the legend's marks and names as they are painted, without the plot under them."""
    legend = _plot_item(chart).legend
    assert legend is not None
    _chart_scene(chart).prepareForPaint()
    area = legend.sceneBoundingRect()
    image = QImage(area.size().toSize(), QImage.Format.Format_ARGB32)
    image.fill(QColor("#ffffff"))
    painter = QPainter(image)
    for sample, label in legend.items:
        for item in (sample, label.item):
            painter.save()
            painter.translate(item.scenePos() - area.topLeft())
            item.paint(painter, QStyleOptionGraphicsItem(), None)
            painter.restore()
    painter.end()
    return image


def test_a_mark_in_the_legend_is_painted_again_when_nothing_under_it_is(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    view, chart = _rendered_chart(qtbot)
    _finish_paints()
    view.chart.reference_lines = []
    view.chart.series = [Series.line("Flow", [0, 1], [1, 1])]
    # no grid, from the context menu, and zoomed: the line lies far under the legend
    controls = _plot_item(chart).ctrl
    controls.xGridCheck.setChecked(False)
    controls.yGridCheck.setChecked(False)
    _view_box(chart).setRange(QRectF(0, 0, 1, 100), padding=0)
    ((sample, _label),) = _legend_entries(chart)
    colors: list[str] = []
    paint = type(sample).paint

    def note_paint(mark: ItemSample, painter: QPainter, *args: object) -> None:
        colors.append(mark.item.opts["pen"].color().name())
        paint(mark, painter, *args)

    monkeypatch.setattr(type(sample), "paint", note_paint)
    _finish_paints()
    colors.clear()

    view.chart.series = [Series.line("Flow", [0, 1], [1, 1], color="#ff0000")]

    qtbot.waitUntil(lambda: "#ff0000" in colors)


def _finish_paints() -> None:
    """Lay out and paint what is pending: later, it would paint the whole chart again."""
    for _ in range(5):
        QApplication.processEvents()


def test_a_click_in_the_legend_hides_the_series_by_the_key_it_has_now(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    view.chart.series = [Series.line("Flow", [0, 1], [0, 1], key="run 1")]
    view.chart.series = [Series.line("Flow", [0, 1], [0, 1], key="run 2")]

    _click_in_legend(qtbot, chart, "Flow")

    assert view.chart.hidden_series == ["run 2"]


def test_many_series_and_their_names_change_in_a_time_that_grows_with_them(qtbot: QtBot) -> None:
    def make_work(count: int) -> Callable[[], None]:
        view, chart = _rendered_chart(qtbot)
        times = itertools.count()

        def show_next() -> None:
            time = next(times)
            view.chart.series = [
                Series.line(f"Curve {index}, {time} s", [0, 1], [index, time])
                for index in range(count)
            ]
            assert len(chart.legend_names()) == count

        show_next()  # the items made: each run then finds them
        return show_next

    # new names fill the legend again. Its size measured at each name gives 9, once gives 4
    assert growth(make_work, 120) < 6.5


def test_a_scatter_series_is_drawn_as_dots_over_the_lines(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    view.add_curve()
    view.add_measurements()
    model, measured = _plot_item(chart).listDataItems()

    assert model.opts["symbol"] is None
    assert model.opts["pen"].color().name() == SERIES_COLORS[False][0]
    assert not measured.curve.isVisible()
    assert measured.opts["symbol"] == "o"
    assert measured.opts["symbolBrush"].color().name() == SERIES_COLORS[False][1]
    assert chart.legend_names() == ["D = 50 mm", "Measured, D = 50 mm"]

    view.chart.series = [
        Series.scatter(curve.name, curve.x, curve.y, color=curve.color)
        for curve in view.chart.series
    ]
    assert model.opts["symbol"] == "o"
    assert not model.curve.isVisible()


def _chart_page_chart(qtbot: QtBot, name: str = "energy") -> tuple[ChartPagesMainView, QChart]:
    view = ChartPagesMainView()
    view.render(RendererType.QT)
    assert isinstance(view.renderer, QtWidgetRenderer)
    window = view.renderer.qt_object
    assert isinstance(window, QMainWindow)
    qtbot.addWidget(window)
    window.resize(900, 1400)  # its charts share it, each with its toolbar
    window.show()
    view.router.current_route = "chart"
    chart_view = getattr(view.router.chart, name)
    assert isinstance(chart_view.renderer, QtWidgetRenderer)
    chart = chart_view.renderer.qt_object
    assert isinstance(chart, QChart)
    return view, chart


def test_a_bar_chart_groups_a_bar_per_series_in_each_category(qtbot: QtBot) -> None:
    view, chart = _chart_page_chart(qtbot)
    plot = _plot_item(chart)
    assert not any(isinstance(item, pg.PlotDataItem) for item in plot.items)
    heating, cooling = (item for item in plot.items if isinstance(item, pg.BarGraphItem))

    assert list(np.asarray(heating.opts["height"])) == [120, 80, 95]
    assert list(np.asarray(cooling.opts["height"])) == [30, 45]  # none in the bedroom
    # side by side in each category's group, centered on its index
    assert heating.opts["width"] == cooling.opts["width"] == pytest.approx(0.4)
    assert list(np.asarray(heating.opts["x0"])) == pytest.approx([-0.4, 0.6, 1.6])
    assert list(np.asarray(cooling.opts["x0"])) == pytest.approx([0.0, 2.0])
    assert pg.mkBrush(heating.opts["brush"]).color().name() == SERIES_COLORS[False][0]
    assert chart.legend_names() == ["Heating", "Cooling"]
    assert _axis_texts(plot.getAxis("bottom")) == ["Kitchen", "Bedroom", "Office"]

    energy = view.router.chart.energy
    # its series as curves again, over the same categories
    energy.series = [
        Series.line(curve.name, curve.x, curve.y, color=curve.color) for curve in energy.series
    ]
    assert sum(isinstance(item, pg.PlotDataItem) for item in plot.items) == 2
    assert not any(isinstance(item, pg.BarGraphItem) for item in plot.items)
    qtbot.waitUntil(lambda: _axis_texts(plot.getAxis("bottom")) == ["Kitchen", "Bedroom", "Office"])


def test_a_line_is_drawn_over_the_bars_of_the_same_categories(qtbot: QtBot) -> None:
    view, chart = _chart_page_chart(qtbot, "orders")
    plot = _plot_item(chart)
    shop, online = (item for item in plot.items if isinstance(item, pg.BarGraphItem))
    (target,) = (item for item in plot.items if isinstance(item, pg.PlotDataItem))

    # only the bars share a category's room: the line stands at the categories
    assert shop.opts["width"] == online.opts["width"] == pytest.approx(0.4)
    assert list(np.asarray(shop.opts["x0"])) == pytest.approx([-0.4, 0.6, 1.6])
    assert list(np.asarray(online.opts["x0"])) == pytest.approx([0.0, 1.0, 2.0])
    assert target.xData is not None
    assert list(target.xData) == [0, 1, 2]
    assert target.zValue() > shop.zValue()
    # each in its series' color and place in the legend, bars or not
    assert pg.mkBrush(online.opts["brush"]).color().name() == SERIES_COLORS[False][2]
    assert pg.mkPen(target.opts["pen"]).color().name() == SERIES_COLORS[False][1]
    assert chart.legend_names() == ["Shop", "Target", "Online"]
    view_box = _view_box(chart)
    qtbot.waitUntil(lambda: view_box.viewRange()[0][1] > 2)
    chart.show_hover(view_box.mapViewToScene(QPointF(1.1, 50)))
    assert chart.hover_text().splitlines() == [
        "Feb",
        "Shop: 140 k",
        "Target: 110 k",
        "Online: 95 k",
    ]

    orders = view.router.chart.orders
    # the line as bars too: its item replaced, and a third of the room each
    orders.series = [
        Series.bars(curve.name, curve.y, x=curve.x, color=curve.color) for curve in orders.series
    ]
    bars = [item for item in plot.items if isinstance(item, pg.BarGraphItem)]
    assert not any(isinstance(item, pg.PlotDataItem) for item in plot.items)
    assert [item.opts["width"] for item in bars] == [pytest.approx(0.8 / 3)] * 3
    assert chart.legend_names() == ["Shop", "Target", "Online"]


def test_a_series_on_the_second_y_axis_is_drawn_against_an_axis_at_the_right(
    qtbot: QtBot,
) -> None:
    view, chart = _chart_page_chart(qtbot, "sales")
    plot = _plot_item(chart)
    view_box = _view_box(chart)
    # laid out: pyqtgraph draws only the points within the view, as it shows them then
    qtbot.waitUntil(lambda: view_box.viewRange()[0][1] > 3)
    right = plot.getAxis("right")
    view2 = right.linkedView()
    assert isinstance(view2, pg.ViewBox)
    assert right.isVisible()
    assert (right.labelText, right.labelUnits, right.logMode) == ("Revenue", "k€", True)
    # the bars and the minimum in the plot's own view, on its linear axis
    (units,) = (item for item in plot.items if isinstance(item, pg.BarGraphItem))
    assert list(np.asarray(units.opts["height"])) == [120, 150, 90]
    assert not any(isinstance(item, pg.PlotDataItem) for item in plot.items)
    assert [item.value() for item in plot.items if isinstance(item, pg.InfiniteLine)] == [100]
    # the revenue and the target in the right's, as its logs; no break-even on a log axis
    (revenue,) = (item for item in view2.addedItems if isinstance(item, pg.PlotDataItem))
    _xs, drawn = revenue.getData()
    assert drawn is not None
    assert list(drawn) == [
        pytest.approx(math.log10(3.2)),
        pytest.approx(math.log10(41)),
        pytest.approx(math.nan, nan_ok=True),
    ]
    lines = [item for item in view2.addedItems if isinstance(item, pg.InfiniteLine)]
    (target,) = (line for line in lines if line.angle == 0)
    assert target.value() == pytest.approx(math.log10(200))
    assert target.zValue() > revenue.zValue()  # over the series, as in the plot's own view
    # the right axis fits its own series and lines, given in their values
    y2_range = chart.shown_y2_range()
    assert y2_range is not None
    assert y2_range[0] <= 3.2
    assert y2_range[1] >= 200
    # a zoom into the lower half of the left axis: the right one shows its own lower half,
    # the same part of the plot; drawn first, as the user sees it: pyqtgraph 0.14 fits then
    chart.grab()
    (low, high), (low2, high2) = view_box.viewRange()[1], view2.viewRange()[1]
    view_box.setRange(yRange=(low, (low + high) / 2), padding=0)
    assert view2.viewRange()[1] == [pytest.approx(low2), pytest.approx((low2 + high2) / 2)]
    # fitted to the data again, as a double click does: each axis fits its own
    view_box.enableAutoRange()
    qtbot.waitUntil(lambda: view2.viewRange()[1] == [pytest.approx(low2), pytest.approx(high2)])
    # each value in its own axis' unit, over everything either axis draws
    chart.show_hover(view_box.mapViewToScene(QPointF(2, 50)))
    assert chart.hover_text().splitlines()[1:] == ["Units: 150", "Revenue: 41.00 k€"]
    stacked = _chart_scene(chart).items(Qt.SortOrder.DescendingOrder)
    (hover,) = (
        item
        for item in stacked
        if isinstance(item, pg.TextItem) and item.toPlainText() == chart.hover_text()
    )
    assert stacked.index(hover) < stacked.index(revenue)

    sales = view.router.chart.sales
    # nothing left at the right: its axis hides, and the revenue is on the left's linear axis
    sales.series = [attrs.evolve(curve, on_y2=False) for curve in sales.series]
    sales.reference_lines = sales.reference_lines[:1]
    assert not right.isVisible()
    assert chart.shown_y2_range() is None
    (revenue,) = (item for item in plot.items if isinstance(item, pg.PlotDataItem))
    _xs, drawn = revenue.getData()
    assert drawn is not None
    assert list(drawn) == [3.2, 41, 0]
    assert not any(isinstance(item, pg.PlotDataItem) for item in view2.addedItems)


def test_an_axis_shows_the_app_s_bounds_until_the_user_zooms(qtbot: QtBot) -> None:
    view, chart = _chart_page_chart(qtbot, "load")
    view_box = _view_box(chart)
    load = view.router.chart.load

    def shown() -> list[list[float]]:
        return [[float(bound) for bound in axis] for axis in view_box.viewRange()]

    # from 0 to 10, and from 0 up to the maximum's line, once pyqtgraph fitted the data
    qtbot.waitUntil(lambda: shown()[0] == [0, 10] and shown()[1][1] >= 20)
    assert shown()[1][0] == 0
    # the user's zoom, past the bounds, stays; back out, the bounds again
    view_box.setRange(xRange=(-5, 20), yRange=(-1, 5), padding=0)
    assert shown() == [[-5, 20], [-1, 5]]
    view_box.enableAutoRange()
    qtbot.waitUntil(lambda: shown()[0] == [0, 10])
    # the app's new bounds, over the user's zoom
    view_box.setRange(yRange=(-1, 5), padding=0)
    load.y = attrs.evolve(load.y, minimum=None, maximum=4)
    qtbot.waitUntil(lambda: shown()[1][1] == 4)
    assert shown()[1][0] < 0  # its bottom fits the data again: the crane's -2

    # a log axis: bounded as its logs, here the right one's
    sales = view.router.chart.sales
    assert isinstance(sales.renderer, QtWidgetRenderer)
    sales_chart = sales.renderer.qt_object
    assert isinstance(sales_chart, QChart)
    view2 = _plot_item(sales_chart).getAxis("right").linkedView()
    assert isinstance(view2, pg.ViewBox)
    sales.y2 = attrs.evolve(sales.y2, maximum=100)
    qtbot.waitUntil(lambda: view2.viewRange()[1][1] == pytest.approx(2))
    # an x axis of categories: its own range, whatever the bounds
    orders = view.router.chart.orders
    assert isinstance(orders.renderer, QtWidgetRenderer)
    orders_chart = orders.renderer.qt_object
    assert isinstance(orders_chart, QChart)
    orders_box = _view_box(orders_chart)
    drawn = orders_box.viewRange()[0]
    orders.x = attrs.evolve(orders.x, minimum=1, maximum=2)
    assert orders_box.viewRange()[0] == drawn


def test_a_time_axis_shows_dates_in_utc(qtbot: QtBot) -> None:
    view, chart = _chart_page_chart(qtbot, "visits")
    plot = _plot_item(chart)
    view_box = _view_box(chart)
    bottom = plot.getAxis("bottom")
    assert isinstance(bottom, pg.DateAxisItem)
    assert bottom.utcOffset == 0  # as the times were given, whatever the system's zone
    assert (bottom.labelText, bottom.grid is not False) == ("Day", True)
    fourth = (datetime.date(2026, 11, 4) - datetime.date(1970, 1, 1)).days * 86400

    qtbot.waitUntil(lambda: view_box.viewRange()[0][1] > fourth)
    chart.show_hover(view_box.mapViewToScene(QPointF(fourth, 1)))
    assert chart.hover_text().splitlines()[:2] == ["2026-11-04", "Visits: 9"]

    # numbers again: pyqtgraph's own axis, with the label and the grid of the old one
    visits = view.router.chart.visits
    visits.x = attrs.evolve(visits.x, scale=Scale.LINEAR)
    numbers = plot.getAxis("bottom")
    assert not isinstance(numbers, pg.DateAxisItem)
    assert numbers.labelText == "Day"
    assert numbers.grid is not False


def test_a_series_far_narrower_than_the_last_one_is_fitted_and_drawn(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    plot = _plot_item(chart)
    view_box = _view_box(chart)
    view.chart.reference_lines = []
    view.chart.x = Axis("Day", scale=Scale.TIME)
    view.chart.series = [Series.line("Run", [1, 86400, 172800], [1, 2, 3])]
    qtbot.waitUntil(lambda: view_box.viewRange()[0][1] > 172800)

    # before, pyqtgraph thinned these 3 points for the old x into none, and the view kept the old x
    view.chart.x = Axis("Day")
    view.chart.series = [Series.line("Run", [1, 1.5, 3], [1, 2, 3])]

    qtbot.waitUntil(lambda: view_box.viewRange()[0][1] < 4)
    low, high = view_box.viewRange()[0]
    assert low < 1
    assert high > 3
    (curve,) = (item for item in plot.items if isinstance(item, pg.PlotDataItem))
    drawn_x, _drawn_y = curve.getData()
    assert drawn_x is not None
    assert list(drawn_x) == [1, 1.5, 3]


@pytest.mark.parametrize("missing", [math.nan, math.inf])
def test_a_long_series_with_many_small_gaps_is_drawn_whole(qtbot: QtBot, missing: float) -> None:
    view, chart = _rendered_chart(qtbot)
    view_box = _view_box(chart)
    view.chart.reference_lines = []
    count = 200_000
    y = [missing if index % 10 == 0 else math.sin(index / 9000) for index in range(count)]
    y[50_000:60_000] = [missing] * 10_000

    view.chart.series = [Series.line("Run", range(count), y)]
    qtbot.waitUntil(lambda: view_box.viewRange()[0][1] > count)

    (curve,) = _plot_item(chart).listDataItems()
    drawn_x, drawn_y = curve.getData()
    assert len(drawn_x) < count / 4  # thinned, and without the gaps narrower than a pixel
    is_drawn = np.isfinite(drawn_y)
    is_in_gap = (drawn_x > 50_100) & (drawn_x < 59_900)
    assert not is_drawn[is_in_gap].any()  # the wide gap stays a gap
    assert is_drawn[(drawn_x < 49_900) | (drawn_x > 60_100)].all()
    assert (np.nanmin(drawn_y), np.nanmax(drawn_y)) == pytest.approx((-1, 1), abs=1e-3)


def _dots(chart: QChart) -> list[pg.SpotItem]:
    """Get the dots that the only series of a chart shows."""
    (item,) = _plot_item(chart).listDataItems()
    return [
        dot
        for child in item.childItems()
        if isinstance(child, pg.ScatterPlotItem) and child.isVisible()
        for dot in child.points()
    ]


def _places(dots: list[pg.SpotItem]) -> list[tuple[float, float]]:
    return [(dot.pos().x(), dot.pos().y()) for dot in dots]


def test_a_line_shows_a_point_alone_between_two_gaps_as_a_dot(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    view_box = _view_box(chart)
    view.chart.reference_lines = []
    y = [2, math.nan, 3, 9, math.nan, 5, math.nan, 1]

    view.chart.series = [Series.line("Run", range(8), y, color="#d00000")]
    qtbot.waitUntil(lambda: view_box.viewRange()[0][1] > 7)

    assert _places(_dots(chart)) == [(0, 2), (5, 5), (7, 1)]
    assert _dots(chart)[0].brush().color().name() == "#d00000"
    ((sample, _label),) = _legend_entries(chart)
    assert sample.item.opts["symbol"] is None  # its mark in the legend stays a line
    # the y axis is fitted to the whole line, not to its dots
    chart.grab()
    assert view_box.viewRange()[1][1] > 9
    view_box.setXRange(4, 6, padding=0)  # pyqtgraph draws the item again
    assert (5, 5) in _places(_dots(chart))
    view_box.enableAutoRange()

    view.chart.x = Axis(scale=Scale.LOG)
    view.chart.y = Axis(scale=Scale.LOG)
    qtbot.waitUntil(lambda: math.log10(7) < view_box.viewRange()[0][1] < 1)
    # at 0, a log axis has no point
    assert _places(_dots(chart)) == [
        pytest.approx((math.log10(5), math.log10(5))),
        pytest.approx((math.log10(7), 0)),
    ]

    view.chart.x = Axis()
    view.chart.y = Axis()
    view.chart.series = [Series.scatter("Run", [3], [5])]
    qtbot.waitUntil(lambda: view_box.viewRange()[0][0] < 3 < view_box.viewRange()[0][1])
    assert _places(_dots(chart)) == [(3, 5)]  # its own dot alone
    view.chart.series = [Series.line("Run", range(8), range(1, 9))]
    assert _dots(chart) == []


@pytest.mark.parametrize(
    ("x", "y"),
    [
        ([0, 1, 1, 0, 0], [0, 0, 1, 1, 0]),  # it ends where it starts
        ([0, 0, 1, 1, 2, 2], [1, 5, math.nan, math.nan, 2, 7]),  # parts straight up
    ],
    ids=["closed", "upright"],
)
def test_a_line_s_parts_with_a_length_have_no_dot(
    qtbot: QtBot, x: list[float], y: list[float]
) -> None:
    view, chart = _rendered_chart(qtbot)
    view.chart.reference_lines = []
    view.chart.series = [Series.line("Run", x, y)]
    qtbot.waitUntil(lambda: x[-1] < _view_box(chart).viewRange()[0][1] < 3)

    assert _dots(chart) == []


def test_a_long_line_shows_as_dots_only_what_it_cannot_draw(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    view.chart.reference_lines = []
    count = 200_000
    y = [math.nan] * count
    y[0] = y[-3] = 1  # at its start, and near its end
    y[count // 2 : count // 2 + 3] = [5, 5.001, 5.002]  # far less than a pixel wide

    view.chart.series = [Series.line("Run", range(count), y)]
    qtbot.waitUntil(lambda: _view_box(chart).viewRange()[0][1] > count)
    _start, (x, top), end = _places(_dots(chart))
    assert (x, top) == (count / 2, 5)
    assert end == (count - 3, 1)

    # each point is alone, but no gap is as wide as a pixel: one line
    view.chart.series = [Series.line("Run", range(count), [1, math.nan] * (count // 2))]
    assert _dots(chart) == []


def test_a_series_alone_on_the_second_y_axis_is_fitted_whole(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    view_box = _view_box(chart)
    view.chart.reference_lines = []
    # before, the plot's view fitted the points drawn at its x then, here from 0 to 1
    view.chart.series = [Series.line("Run", [1, 86400, 172800], [1, 2, 3], on_y2=True)]

    qtbot.waitUntil(lambda: view_box.viewRange()[0][1] > 172800)
    assert view_box.viewRange()[0][0] < 1


def test_x_values_that_are_no_number_leave_the_others_fitted(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    view_box = _view_box(chart)
    view.chart.reference_lines = []
    view.chart.series = [
        Series.line("Run", [1, math.nan, 3, math.inf], [1, 2, 3, 4]),
        Series.line("Lost", [math.nan, math.inf], [1, 2]),
    ]

    qtbot.waitUntil(lambda: 3 < view_box.viewRange()[0][1] < 4)
    assert 0 < view_box.viewRange()[0][0] < 1


def test_a_series_without_points_leaves_the_others_fitted(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    view_box = _view_box(chart)
    view.chart.reference_lines = []
    view.chart.series = [Series.line("Run", [1, 2, 3], [1, 2, 3]), Series.line("None yet", [], [])]

    qtbot.waitUntil(lambda: 3 < view_box.viewRange()[0][1] < 4)
    assert 0 < view_box.viewRange()[0][0] < 1


def test_a_log_x_set_in_the_plot_s_menu_fits_the_logs_of_the_points(
    qtbot: QtBot, recwarn: pytest.WarningsRecorder
) -> None:
    view, chart = _rendered_chart(qtbot)
    view_box = _view_box(chart)
    view.chart.reference_lines = []
    # the app's x is linear: the menu's log gets the x of 0 and under too
    view.chart.series = [Series.line("Run", [-5, 0, 1, 10, 1000], [1, 2, 3, 4, 5])]
    qtbot.waitUntil(lambda: view_box.viewRange()[0][1] > 1000)

    _plot_item(chart).ctrl.logXCheck.click()  # Plot Options > Transforms > Log X

    qtbot.waitUntil(lambda: view_box.viewRange()[0][1] < 4)
    low, high = view_box.viewRange()[0]
    assert -1 < low < 0
    assert high > 3
    assert not [warning for warning in recwarn if warning.category is RuntimeWarning]


def test_a_zoom_along_x_fits_the_y_to_the_points_it_shows(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    view_box = _view_box(chart)
    view.chart.reference_lines = []
    view.chart.series = [Series.line("Run", list(range(11)), [*range(10), 100])]
    qtbot.waitUntil(lambda: view_box.viewRange()[1][1] > 100)

    view_box.setXRange(0, 4, padding=0)  # as a flat drag would

    qtbot.waitUntil(lambda: view_box.viewRange()[1][1] < 10)


def test_the_view_menu_fits_the_x_to_the_points_shown_or_to_a_share_of_them(
    qtbot: QtBot,
) -> None:
    view, chart = _rendered_chart(qtbot)
    view_box = _view_box(chart)
    assert isinstance(view_box.menu, ViewBoxMenu)
    x_menu = view_box.menu.ctrl[0]
    view.chart.reference_lines = []
    view.chart.series = [Series.line("Run", list(range(11)), [*range(10), 100])]
    qtbot.waitUntil(lambda: view_box.viewRange()[1][1] > 100)

    view_box.setYRange(-1, 4.5, padding=0)  # as a flat drag would
    x_menu.visibleOnlyCheck.click()  # X axis > Visible Data Only

    qtbot.waitUntil(lambda: view_box.viewRange()[0][1] < 5)
    x_menu.visibleOnlyCheck.click()
    x_menu.autoPercentSpin.setValue(50)  # X axis > Auto, at 50%

    qtbot.waitUntil(lambda: 5 < view_box.viewRange()[0][1] < 9)


def test_stacked_bars_stand_on_the_values_before_them(qtbot: QtBot) -> None:
    view, chart = _chart_page_chart(qtbot, "balance")
    plot = _plot_item(chart)
    view_box = _view_box(chart)
    heating, cooling, solar = (item for item in plot.items if isinstance(item, pg.BarGraphItem))

    assert list(np.asarray(cooling.opts["y0"])) == [120, 95]  # on the heating
    assert list(np.asarray(cooling.opts["height"])) == [30, 45]
    assert list(np.asarray(solar.opts["y0"]) + np.asarray(solar.opts["height"])) == [-40, -20, -60]
    # the room of a slot: the left axis' stack beside the right one's
    assert heating.opts["width"] == pytest.approx(0.4)
    qtbot.waitUntil(lambda: view_box.viewRange()[1][1] >= 150)  # the totals
    chart.show_hover(view_box.mapViewToScene(QPointF(-0.2, 50)))
    # each series' own value
    assert chart.hover_text().splitlines()[:4] == [
        "Kitchen",
        "Heating: 120 kWh",
        "Cooling: 30 kWh",
        "Solar: -40 kWh",
    ]

    balance = view.router.chart.balance
    balance.bar_mode = BarMode.GROUPED
    assert np.asarray(cooling.opts["y0"]).max(initial=0) == 0  # from 0 again
    assert cooling.opts["width"] == pytest.approx(0.8 / 4)


def test_bars_without_categories_stand_at_their_x_on_a_linear_axis(qtbot: QtBot) -> None:
    view, chart = _chart_page_chart(qtbot, "ages")
    plot = _plot_item(chart)
    (people,) = (item for item in plot.items if isinstance(item, pg.BarGraphItem))

    # as wide as its share of the smallest step between two x, 10
    assert list(np.asarray(people.opts["x0"])) == pytest.approx([6, 16, 36])
    assert people.opts["width"] == pytest.approx(8)
    qtbot.waitUntil(lambda: _are_numbers(_axis_texts(plot.getAxis("bottom"))))
    assert not plot.getAxis("bottom").logMode  # bars: never a log axis, even when asked
    view_box = _view_box(chart)
    qtbot.waitUntil(lambda: view_box.viewRange()[0][1] >= 40)
    chart.show_hover(view_box.mapViewToScene(QPointF(22, 3)))
    assert chart.hover_text().splitlines()[1:] == ["People: 6"]
    # between two bars, further than half a step from each: no bar there
    chart.show_hover(view_box.mapViewToScene(QPointF(30, 3)))
    assert chart.hover_text().splitlines()[1:] == []

    ages = view.router.chart.ages
    ages.series = [Series.line("Trend", [10, 40], [5, 5])]
    assert plot.getAxis("bottom").logMode  # no bars left: the log axis asked


def test_horizontal_bars_lie_along_the_bottom_axis_the_first_category_at_the_top(
    qtbot: QtBot,
) -> None:
    view, chart = _chart_page_chart(qtbot, "pickups")
    plot = _plot_item(chart)
    view_box = _view_box(chart)
    weekdays, weekends = (item for item in plot.items if isinstance(item, pg.BarGraphItem))
    left, bottom = plot.getAxis("left"), plot.getAxis("bottom")

    # from 0 along the bottom axis, each in its slot of its station, down the left one
    assert weekdays.opts["x0"] == 0
    assert list(np.asarray(weekdays.opts["width"])) == [40, 65, 30]
    assert list(np.asarray(weekdays.opts["y0"])) == pytest.approx([-0.4, 0.6, 1.6])
    assert weekdays.opts["height"] == pytest.approx(0.4)
    assert list(np.asarray(weekends.opts["y0"])) == pytest.approx([0, 1, 2])
    stations = ["North", "Centre", "South"]
    chart.window().resize(900, 2800)  # its charts share it: room for the names down the side
    qtbot.waitUntil(lambda: _axis_texts(left) == stations)
    assert _are_numbers(_axis_texts(bottom))
    assert (left.labelText, bottom.labelText, bottom.labelUnits) == ("Station", "Pickups", "k")
    qtbot.waitUntil(lambda: view_box.viewRange()[0][1] >= 65)
    north, south = (view_box.mapViewToScene(QPointF(0, x)).y() for x in (0, 2))
    assert north < south  # the first at the top
    # the goal, a number of pickups, upright; the split, at an x, across
    lines = [
        (item.angle, item.value())
        for item in plot.items
        if isinstance(item, pg.InfiniteLine) and item.isVisible()
    ]
    assert lines == [(90, 55), (0, 1.5)]
    # the station under the pointer, down the side
    chart.show_hover(view_box.mapViewToScene(QPointF(10, 1.1)))
    assert chart.hover_text().splitlines() == ["Centre", "Weekdays: 65 k", "Weekends: 50 k"]
    pickups = view.router.chart.pickups
    clicks: list[tuple[float, float]] = []
    pickups.clicked.connect(lambda x, y: clicks.append((x, y)))
    chart.click(view_box.mapViewToScene(QPointF(30, 2)))
    assert clicks == [pytest.approx((2, 30))]  # the x, then the y, as the axes'
    (x_low, x_high), (_y_low, y_high) = chart.shown_range()
    assert (x_low < -0.4, x_high > 2.4, y_high >= 65) == (True, True, True)
    # the pickups' bounds and log scale, along the bottom
    series = pickups.series
    pickups.y = attrs.evolve(pickups.y, maximum=100)
    qtbot.waitUntil(lambda: view_box.viewRange()[0][1] == 100)
    pickups.y = attrs.evolve(pickups.y, maximum=None, scale=Scale.LOG)
    assert (bottom.logMode, left.logMode) == (True, False)
    assert weekdays.opts["x0"] == 1  # from 10 k, under the lowest
    assert list(np.asarray(weekdays.opts["width"])) == pytest.approx(
        [math.log10(value) - 1 for value in (40, 65, 30)]
    )
    # the lowest bar too has a height, at a power of 10
    pickups.series = [Series.bars("Pickups", [100, 1000, 300])]
    pickups_bars = next(item for item in plot.items if isinstance(item, pg.BarGraphItem))
    assert pickups_bars.opts["x0"] == 1
    assert np.asarray(pickups_bars.opts["width"]).min() == 1
    pickups.series = series
    weekdays = next(item for item in plot.items if isinstance(item, pg.BarGraphItem))
    pickups.y = attrs.evolve(pickups.y, scale=Scale.LINEAR)

    pickups.horizontal = False
    assert chart.hover_text() == ""  # shown at a place that no longer means the same
    assert list(np.asarray(weekdays.opts["x0"])) == pytest.approx([-0.4, 0.6, 1.6])
    assert list(np.asarray(weekdays.opts["height"])) == [40, 65, 30]
    # once the x axis shows the stations' range, not the pickups'
    qtbot.waitUntil(lambda: _axis_texts(bottom) == stations and _are_numbers(_axis_texts(left)))
    assert (left.labelText, bottom.labelText) == ("Pickups", "Station")
    assert view_box.mapViewToScene(QPointF(0, 0)).y() > view_box.mapViewToScene(QPointF(0, 50)).y()


def test_hovering_a_bar_chart_shows_its_category_s_values(qtbot: QtBot) -> None:
    _view, chart = _chart_page_chart(qtbot)
    view_box = _view_box(chart)
    qtbot.waitUntil(lambda: view_box.viewRange()[0][1] > 2)

    # straight to the hover, not through the mouse's rate-limited proxy: this page squeezes
    # its charts, and a layout during the proxy's delay can move the plot from under the point
    chart.show_hover(view_box.mapViewToScene(QPointF(1.1, 50)))

    # whole numbers, as they are: not 80.00, nor 4.528e+04 for a count of 45280
    assert chart.hover_text().splitlines() == ["Bedroom", "Heating: 80 kWh"]


def test_histograms_draw_a_bar_across_each_bin_each_showing_through(qtbot: QtBot) -> None:
    view, chart = _chart_page_chart(qtbot, "durations")
    plot = _plot_item(chart)
    before, after = (item for item in plot.items if isinstance(item, pg.BarGraphItem))

    # from where each bin starts to where it ends, whatever its width
    assert list(np.asarray(before.opts["x0"])) == [0, 10, 20, 40]
    assert list(np.asarray(before.opts["width"])) == [10, 10, 20, 40]
    assert list(np.asarray(after.opts["height"])) == [3, 7, 7, 3]
    brush = pg.mkBrush(after.opts["brush"]).color()
    assert brush.name() == SERIES_COLORS[False][1]
    assert brush.alphaF() == pytest.approx(OVERLAID_OPACITY, abs=0.01)
    assert chart.legend_names() == ["Before", "After"]

    view.router.chart.durations.bar_mode = BarMode.STACKED
    # the after's bins on the before's, and solid: none shows through
    assert list(np.asarray(after.opts["y0"])) == [6, 9, 5, 1.5]
    assert pg.mkBrush(after.opts["brush"]).color().alphaF() == 1


def test_hovering_a_histogram_shows_its_bin_and_each_value_there(qtbot: QtBot) -> None:
    _view, chart = _chart_page_chart(qtbot, "durations")
    view_box = _view_box(chart)
    # a range of its own, as a user's zoom: pyqtgraph fits a view to its data on a paint or
    # a resize, and this page squeezes its charts, which macOS then leaves unfitted
    view_box.setRange(xRange=(0, 80), yRange=(0, 10), padding=0)

    # in the wide bin, far from its start; straight to the hover, as for the bars above
    chart.show_hover(view_box.mapViewToScene(QPointF(35, 1)))

    assert chart.hover_text().splitlines() == [
        "20.00 \u2013 40.00 min",
        "Before: 5.000",
        "After: 7",
    ]


def test_a_log_axis_leaves_out_what_it_cannot_show(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    plot = _plot_item(chart)
    view.chart.series = [Series.line("Decay", [0, 1, 10, 100], [5, -1, 10, 100])]

    view.chart.x = attrs.evolve(view.chart.x, scale=Scale.LOG)
    view.chart.y = attrs.evolve(view.chart.y, scale=Scale.LOG)

    assert plot.getAxis("bottom").logMode
    assert plot.getAxis("left").logMode
    (curve,) = (item for item in plot.items if isinstance(item, pg.PlotDataItem))
    # no x of 0 on a log axis: left out; a y of -1: a gap
    assert curve.xData is not None
    assert curve.yData is not None
    assert list(curve.xData) == [1, 10, 100]
    assert math.isnan(curve.yData[0])
    assert list(curve.yData[1:]) == [10, 100]
    view.chart.x = attrs.evolve(view.chart.x, scale=Scale.LINEAR)
    assert not plot.getAxis("bottom").logMode
    assert list(curve.xData) == [0, 1, 10, 100]


def _axis_texts(axis: pg.AxisItem) -> list[str]:
    """Get the texts that an axis draws at its ticks, the largest steps' first."""
    return [text for _rect, text in _axis_labels(axis)]


def _axis_labels(axis: pg.AxisItem) -> list[tuple[QRectF, str]]:
    """Get where an axis draws the text of each tick that has one."""
    image = QImage(1, 1, QImage.Format.Format_ARGB32)
    painter = QPainter(image)
    try:
        specs = axis.generateDrawSpecs(painter)
    finally:
        painter.end()
    return [] if specs is None else [(rect, text) for rect, _flags, text in specs[2]]


def _are_numbers(texts: list[str]) -> bool:
    return len(texts) > 0 and all(text.replace(".", "").isdecimal() for text in texts)


def _is_spaced(axis: pg.AxisItem, names: list[str]) -> bool:
    """Tell whether an axis writes one of `names` in 2 or more, evenly, none over the next."""
    labels = _axis_labels(axis)
    indexes = [names.index(text) for _rect, text in labels]
    steps = {after - before for before, after in zip(indexes, indexes[1:])}
    return (
        len(steps) == 1
        and min(steps) > 1
        and indexes[0] % min(steps) == 0  # the same names wherever the range starts
        and all(
            before.right() < after.left() for (before, _), (after, _) in zip(labels, labels[1:])
        )
    )


def test_the_names_along_the_bottom_are_spaced_until_they_have_room(qtbot: QtBot) -> None:
    hours = [f"{hour:02}:00" for hour in range(24)]
    view, chart = _rendered_chart(qtbot)
    bottom = _plot_item(chart).getAxis("bottom")
    chart.window().resize(700, 500)
    view.chart.series = []
    view.chart.categories = hours
    view.chart.series = [Series.bars("Pickups", list(range(24)))]

    qtbot.waitUntil(lambda: _is_spaced(bottom, hours))
    # a zoom gives room to the names between
    view.chart.region = ChartRegion(x=(5.5, 11.5))
    qtbot.waitUntil(lambda: _axis_texts(bottom) == hours[6:12])
    # a move keeps the same names
    view.chart.region = ChartRegion(x=(4.5, 23.5))
    qtbot.waitUntil(lambda: "04:00" not in _axis_texts(bottom) and _is_spaced(bottom, hours))
    # and a wider window gives room to all
    view.chart.region = None
    qtbot.waitUntil(lambda: _is_spaced(bottom, hours))
    chart.window().resize(2400, 500)
    qtbot.waitUntil(lambda: _axis_texts(bottom) == hours)


def test_a_line_leaves_room_for_the_first_and_last_names(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    plot = _plot_item(chart)
    bottom = plot.getAxis("bottom")
    chart.window().resize(700, 500)
    months = ["September 2026", "October 2026", "November 2026"]
    view.chart.series = []
    view.chart.categories = months
    view.chart.series = [Series.line("Orders", [0, 1, 2], [1, 3, 2])]
    qtbot.waitUntil(lambda: _axis_texts(bottom) == months)

    # one in several, the first wider than the room before its bar
    stations = [f"The station {index}" for index in range(40)]
    view.chart.series = []
    view.chart.categories = stations
    view.chart.series = [Series.bars("Pickups", [1] * 40)]
    qtbot.waitUntil(lambda: _is_spaced(bottom, stations))
    assert _axis_texts(bottom)[0] == stations[0]
    # the mouse over the left axis is still that axis'
    left = plot.getAxis("left")
    assert not bottom.contains(bottom.mapFromItem(left, left.rect().center()))

    # numbers again: the range is the line's own
    view.chart.series = []
    view.chart.categories = []
    view.chart.series = [Series.line("Load", [10, 20], [1, 2])]
    qtbot.waitUntil(lambda: _view_box(chart).viewRange()[0][0] > 9)

    # horizontal, the bottom axis fits the bars, not the number of stations
    view.chart.series = []
    view.chart.categories = stations
    view.chart.series = [Series.bars("Pickups", [1] * 40)]
    view.chart.horizontal = True
    qtbot.waitUntil(lambda: 20 < _view_box(chart).viewRange()[0][1] < 30)  # to the pump's line


def test_the_columns_names_of_a_heatmap_are_spaced_but_not_its_rows(qtbot: QtBot) -> None:
    view, pickups, _sweep = _rendered_heatmaps(qtbot)
    hours = [f"{hour:02}:00" for hour in range(24)]
    pickups.window().resize(700, 900)
    # each name of a row longer than its row is high
    stations = [f"The station number {index}" for index in range(12)]
    view.heatmaps.pickups.grid = HeatmapGrid([list(range(24))] * 12, columns=hours, rows=stations)
    left, bottom = pickups.plot.getAxis("left"), pickups.plot.getAxis("bottom")
    qtbot.waitUntil(lambda: _is_spaced(bottom, hours))
    qtbot.waitUntil(lambda: _axis_texts(left) == stations)


def _number_gaps(axis: pg.AxisItem) -> tuple[set[float], bool]:
    """Get the steps between the numbers that an axis writes, and whether none touch."""
    labels = sorted(_axis_labels(axis), key=lambda label: label[0].left())
    numbers = [float(text.replace(",", "")) for _rect, text in labels]
    are_apart = all(
        before.right() < after.left() for (before, _), (after, _) in zip(labels, labels[1:])
    )
    return {after - before for before, after in zip(numbers, numbers[1:])}, are_apart


def test_the_long_numbers_along_the_bottom_are_spaced(qtbot: QtBot) -> None:
    """In the unit that the app gives, a number can be long: 800,000,000,000 J, not 800 GJ."""
    view, chart = _rendered_chart(qtbot)
    bottom = _plot_item(chart).getAxis("bottom")
    chart.setFixedWidth(440)
    view.chart.x = Axis("Energy", unit="J")
    view.chart.series = [Series.line("Load", [0, 9e11], [1, 2])]

    def are_spaced() -> bool:
        steps, are_apart = _number_gaps(bottom)
        spacing, _numbers = bottom.tickValues(*bottom.range, bottom.size().width())[0]
        return are_apart and len(steps) == 1 and min(steps) > spacing  # one in 2 or more

    qtbot.waitUntil(are_spaced)
    assert "0" in _axis_texts(bottom)
    # short numbers keep each of theirs, those of the second level of ticks too
    few = len(_axis_texts(bottom))
    view.chart.series = [Series.line("Load", [0, 4], [1, 2])]
    qtbot.waitUntil(lambda: len(_axis_texts(bottom)) > few and _number_gaps(bottom)[1])


def test_a_heatmap_s_large_numbers_are_told_apart(qtbot: QtBot) -> None:
    """Pyqtgraph writes 6 digits: 1e+06 at each tick."""
    view, _pickups, sweep = _rendered_heatmaps(qtbot)
    view.heatmaps.sweep.x = Axis("Frequency", unit="Hz")
    frequencies = [1_000_000.0 + index for index in range(5)]
    view.heatmaps.sweep.grid = HeatmapGrid([[1, 2, 3, 4, 5]] * 2, columns=frequencies, rows=[0, 1])
    bottom = sweep.plot.getAxis("bottom")
    qtbot.waitUntil(lambda: "1,000,001" in _axis_texts(bottom))
    assert len(set(_axis_texts(bottom))) == len(_axis_texts(bottom))


def test_a_number_axis_has_round_ticks_written_as_on_the_web(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    plot = _plot_item(chart)
    left, bottom = plot.getAxis("left"), plot.getAxis("bottom")
    # in the unit of the axis' title, which pyqtgraph would scale: 4e12 kPa, not 4 TkPa
    view.chart.series = [Series.line("Pressure", [0, 1], [0, 4e12])]
    qtbot.waitUntil(lambda: "4e12" in _axis_texts(left))
    assert "(kPa)" in left.labelString()

    view.chart.series = [Series.line("Residual", [0, 0.5, 1], [1.2, 1e-8, 1.25])]
    view.chart.y = attrs.evolve(view.chart.y, scale=Scale.LOG)

    # pyqtgraph's own: 10⁻⁸, and 1.0 on a linear axis
    qtbot.waitUntil(lambda: "1e-8" in _axis_texts(left))
    assert not any("⁻" in text for text in _axis_texts(left))
    assert "1" in _axis_texts(bottom)
    assert "1.0" not in _axis_texts(bottom)

    view.chart.series = [Series.line("Pressure", [0, 1], [10, 1e5])]
    qtbot.waitUntil(lambda: "100,000" in _axis_texts(left))  # not 100 kkPa
    assert "(kPa)" in left.labelString()

    # without a unit, no factor beside the title of a log axis, such as (x1e+09)
    view.chart.y = Axis("Pressure", scale=Scale.LOG)
    view.chart.series = [Series.line("Pressure", [0, 1], [10, 1e9])]
    qtbot.waitUntil(lambda: "100,000,000" in _axis_texts(left))
    assert "(x" not in left.labelString()

    def is_narrow() -> bool:
        # round numbers in the range: pyqtgraph's own, between its 1 and 2, would be none
        texts = _axis_texts(left)
        return len(texts) >= 2 and all(
            1.2 <= float(text) <= 1.25 and len(text) <= len("1.25") for text in texts
        )

    # the user's zoom: the ticks of the range shown
    _view_box(chart).setRange(yRange=(math.log10(1.2), math.log10(1.25)), padding=0)
    qtbot.waitUntil(is_narrow)


def test_every_axis_of_numbers_writes_them_alike(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    plot = _plot_item(chart)
    left, bottom, right = (plot.getAxis(side) for side in ("left", "bottom", "right"))
    chart.window().resize(900, 2000)  # room for pyqtgraph's second level of ticks
    # titles without a unit: pyqtgraph would write a factor for larger numbers
    view.chart.x = Axis("Run")
    view.chart.y = Axis()
    view.chart.y2 = Axis("Decay", scale=Scale.LOG)
    view.chart.reference_lines = []  # the pump's pressure, 20 kPa
    view.chart.series = [
        Series.line("Rate", [0, 3], [0, 0.00105]),
        Series.line("Decay", [0, 3], [2e-8, 1e-7], on_y2=True),
    ]

    # pyqtgraph asks for each level's texts apart: 1e-4 by its own largest, 0.0009
    qtbot.waitUntil(lambda: "0.0001" in _axis_texts(left))
    assert not any("e" in text for text in _axis_texts(left))
    # each digit, and no factor in the title: the log and back wrote 9.00000000000001e-8
    assert set(_axis_texts(right)) == {*(f"{digit}e-8" for digit in range(2, 10)), "1e-7"}
    assert "(x" not in right.labelString()

    # numbers again after times: 1, not pyqtgraph's own 1.0 (with the axis' scale of 1)
    view.chart.x = Axis("Time", scale=Scale.TIME)
    qtbot.waitUntil(lambda: isinstance(plot.getAxis("bottom"), pg.DateAxisItem))
    view.chart.x = Axis("Run")
    qtbot.waitUntil(lambda: not isinstance(plot.getAxis("bottom"), pg.DateAxisItem))
    assert plot.getAxis("bottom").tickStrings([1.0, 1.5], 1, 0.5) == ["1", "1.5"]
    assert bottom is not plot.getAxis("bottom")


def test_a_log_axis_shows_the_hovered_value_not_its_log(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    view.chart.series = [Series.line("Decay", [1, 10, 100], [3, 2, 1])]
    view.chart.x = attrs.evolve(view.chart.x, scale=Scale.LOG)
    view_box = _view_box(chart)
    # the log range, 0 to 2: the linear one, 1 to 100, reaches 2 too
    qtbot.waitUntil(lambda: 2 <= view_box.viewRange()[0][1] < 3)

    # straight to the hover, not through the mouse's rate-limited proxy: its delay leaves
    # the range, still settling on the log axis, time to move under the cursor
    chart.show_hover(view_box.mapViewToScene(QPointF(1.02, 2)))  # x = 10^1.02

    assert chart.hover_text().splitlines() == ["10.47 L/s", "Decay: 2 kPa"]


def test_log_bars_rise_from_the_power_of_10_under_the_lowest(qtbot: QtBot) -> None:
    view, chart = _chart_page_chart(qtbot)
    energy = view.router.chart.energy
    energy.series = [Series.bars("Heating", [1000, 0, 50])]

    energy.y = attrs.evolve(energy.y, scale=Scale.LOG)

    (bars,) = (item for item in _plot_item(chart).items if isinstance(item, pg.BarGraphItem))
    # none of 0 in the bedroom
    assert list(np.asarray(bars.opts["x0"])) == pytest.approx([-0.4, 1.6])
    assert bars.opts["y0"] == 1  # 10 kWh, under 50
    assert list(np.asarray(bars.opts["height"])) == pytest.approx([2, math.log10(50) - 1])
    assert _plot_item(chart).getAxis("left").logMode


@pytest.mark.parametrize(
    ("picked", "saved_as"),
    [
        ("drop", ["drop.svg"]),  # by the filter chosen
        ("drop.png", ["drop.png"]),  # by the name's own extension
        ("", []),  # cancelled
    ],
)
def test_save_image_saves_the_chart_as_it_shows(
    picked: str,
    saved_as: list[str],
    qtbot: QtBot,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pytest.importorskip("matplotlib")
    view, chart = _rendered_chart(qtbot)
    view.add_curve()
    _view_box(chart).setRange(xRange=(0.5, 1.5), yRange=(0, 10), padding=0)
    asked: list[tuple[str, str]] = []

    def get_save_file_name(
        _parent: QWidget, caption: str, name: str, filters: str
    ) -> tuple[str, str]:
        asked.append((caption, name))
        assert filters.startswith("PDF (*.pdf)")  # vector first
        return (str(tmp_path / picked) if picked else ""), "SVG (*.svg)"

    monkeypatch.setattr(QFileDialog, "getSaveFileName", get_save_file_name)
    saved: list[ImageOptions] = []
    save = chartimage.save_chart_image

    def save_chart_image(chart_view: ChartView, path: Path, options: ImageOptions) -> None:
        saved.append(options)
        save(chart_view, path, options)

    monkeypatch.setattr(chartimage, "save_chart_image", save_chart_image)
    menu = _view_box(chart).menu
    assert isinstance(menu, QMenu)
    (action,) = (action for action in menu.actions() if action.text() == "Save Image…")

    action.trigger()

    assert asked == [("Save Image", "Pressure Drop.pdf")]
    assert [path.name for path in tmp_path.iterdir()] == saved_as
    # the zoom the user looks at
    assert [(options.x_range, options.y_range) for options in saved] == [
        (pytest.approx((0.5, 1.5)), pytest.approx((0, 10)))
    ] * len(saved_as)


def test_without_matplotlib_the_chart_offers_only_its_own_export(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(chartimage, "is_available", lambda: False)

    _view, chart = _rendered_chart(qtbot)

    menu = _view_box(chart).menu
    assert isinstance(menu, QMenu)
    texts = [action.text() for action in menu.actions()]
    assert "Save Image…" not in texts
    # pyqtgraph's own, saving an image of the screen's chart
    assert [action.text() for action in _chart_scene(chart).contextMenu] == ["Export..."]


def test_a_click_on_the_plot_emits_its_point(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    view.chart.series = [Series.line("Decay", [1, 10, 100], [3, 2, 1])]
    view_box = _view_box(chart)
    qtbot.waitUntil(lambda: view_box.viewRange()[0][1] >= 100)
    clicks: list[tuple[float, float]] = []
    view.chart.clicked.connect(lambda x, y: clicks.append((x, y)))

    chart.click(view_box.mapViewToScene(QPointF(10, 2)))
    view.chart.x = attrs.evolve(view.chart.x, scale=Scale.LOG)
    chart.click(view_box.mapViewToScene(QPointF(1, 2)))  # the log of 10
    chart.click(QPointF(-10, -10))  # off the plot

    assert clicks == [pytest.approx((10, 2)), pytest.approx((10, 2))]


def test_a_series_of_its_own_color_is_drawn_so_filled_down_to_0(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    view.chart.series = [
        Series.line("Oval", [0, 1], [1, 1], color="#ffd700", fill=True),
        Series.line("Theme", [0, 1], [2, 2]),
    ]
    oval, theme = (item for item in _plot_item(chart).items if isinstance(item, pg.PlotDataItem))

    assert pg.mkPen(oval.opts["pen"]).color().name() == "#ffd700"
    assert (oval.opts["fillLevel"], pg.mkBrush(oval.opts["fillBrush"]).color().name()) == (
        0,
        "#ffd700",
    )
    assert pg.mkPen(theme.opts["pen"]).color().name() == SERIES_COLORS[False][1]
    assert theme.opts["fillLevel"] is None
    palette = chart.palette()
    palette.setColor(QPalette.ColorRole.Window, QColor("#202020"))
    chart.setPalette(palette)
    assert pg.mkPen(oval.opts["pen"]).color().name() == "#ffd700"  # the same in a dark theme


def test_a_series_fill_color_paints_its_area_under_a_line_of_its_own_color(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    view.chart.series = [
        Series.line("Load", [0, 1], [1, 1], color="#6096dd", fill=True, fill_color="#e2ebf7")
    ]
    (load,) = (item for item in _plot_item(chart).items if isinstance(item, pg.PlotDataItem))

    assert pg.mkPen(load.opts["pen"]).color().name() == "#6096dd"
    assert pg.mkBrush(load.opts["fillBrush"]).color().name() == "#e2ebf7"


def _is_filled(chart: QChart, x: float, y: float, view_box: pg.ViewBox | None = None) -> bool:
    """Tell whether a place of the plot, its log on a log axis, is of an area in #d00000."""
    image = chart.grab().toImage()  # first: it fits the axes
    place = (view_box or _view_box(chart)).mapViewToScene(QPointF(x, y))
    color = image.pixelColor(chart.mapFromScene(place))
    # the grid, over the area, darkens it
    return bool(color.red() > 120 and color.green() < 60 and color.blue() < 60)


def test_a_filled_line_that_goes_back_is_filled_down_to_0_under_all_of_it(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    view.chart.reference_lines = []
    turns = [math.tau * index / 59 for index in range(60)]
    # a loop from 2 to 4, around (0, 3)
    xs, ys = [math.cos(turn) for turn in turns], [3 + math.sin(turn) for turn in turns]
    view.chart.series = [
        Series.line("Load", xs, ys, color="#0000d0", fill=True, fill_color="#d00000")
    ]
    qtbot.waitUntil(lambda: _view_box(chart).viewRange()[0][1] < 2)

    # in the loop and under it, on each side
    assert all(
        _is_filled(chart, x, y) for x in (-0.73, -0.33, 0.33, 0.73) for y in (0.37, 1.37, 3.13)
    )
    assert not _is_filled(chart, -0.93, 3.7)
    assert not _is_filled(chart, 0.93, 3.7)


def test_a_filled_line_with_gaps_fills_under_each_part_alone(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    view.chart.reference_lines = []
    y = [2, math.nan, 3, 4, math.nan, 4, 3, math.nan, 2]
    view.chart.series = [
        Series.line("Load", range(9), y, color="#0000d0", fill=True, fill_color="#d00000")
    ]
    qtbot.waitUntil(lambda: 8 < _view_box(chart).viewRange()[0][1] < 10)

    # under the two parts of the line, from 2 to 3 and from 5 to 6, and nowhere else
    filled = [
        x for x in (0.3, 1.3, 2.3, 2.7, 3.3, 4.3, 5.3, 5.7, 6.3, 7.3) if _is_filled(chart, x, 2.5)
    ]
    assert filled == [2.3, 2.7, 5.3, 5.7]
    assert not _is_filled(chart, 2.3, 3.7)  # over the line
    assert not _is_filled(chart, 4.5, 0.5)  # pyqtgraph's own area, from the first point to the last

    view.chart.series = [Series.line("Load", range(9), y, color="#0000d0")]
    assert not _is_filled(chart, 2.3, 2.5)


@pytest.mark.parametrize("on_y2", [False, True], ids=["left", "right"])
@pytest.mark.parametrize(
    "y", [[300, 2000, 900, 5000], [0.003, 0.02, 0.009, 0.05]], ids=["over-1", "under-1"]
)
def test_a_filled_line_on_a_log_axis_is_filled_down_to_the_bottom_of_the_chart(
    qtbot: QtBot, y: list[float], *, on_y2: bool
) -> None:
    view, chart = _rendered_chart(qtbot)
    view.chart.reference_lines = []
    view.chart.y2 = Axis(scale=Scale.LOG)
    view.chart.y = Axis(scale=Scale.LOG)
    load = Series.line("Load", range(4), y, color="#0000d0", fill=True, fill_color="#d00000")
    view.chart.series = [attrs.evolve(load, on_y2=on_y2)]
    view_box = chart._view2 if on_y2 else _view_box(chart)  # noqa: SLF001 (no public name)
    logs = [math.log10(value) for value in y]

    def is_filled_from_the_bottom_to_the_line() -> bool:
        chart.grab()
        low, high = view_box.viewRange()[1]
        edge = (high - low) / 50
        return (
            _is_filled(chart, 1.02, low + edge, view_box)
            and _is_filled(chart, 1.02, logs[1] - 2 * edge, view_box)
            and not _is_filled(chart, 1.02, logs[1] + 2 * edge, view_box)
        )

    qtbot.waitUntil(is_filled_from_the_bottom_to_the_line)
    # fitted to the line alone: the axis doesn't go to 1, whose log is 0
    low, high = view_box.viewRange()[1]
    assert (low, high) == (pytest.approx(min(logs), abs=0.2), pytest.approx(max(logs), abs=0.2))

    # moved far down: the area follows the bottom
    view_box.setYRange(min(logs) - 9, max(logs), padding=0)
    assert is_filled_from_the_bottom_to_the_line()


def test_a_filled_line_is_filled_down_to_0_again_once_its_axis_is_not_a_log(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    view.chart.reference_lines = []
    view.chart.y = Axis(scale=Scale.LOG)
    view.chart.series = [
        Series.line("Load", range(4), [3, 4, 3, 4], fill=True, fill_color="#d00000")
    ]
    qtbot.waitUntil(lambda: _is_filled(chart, 1.02, math.log10(3)))

    view.chart.y = Axis()

    qtbot.waitUntil(lambda: _is_filled(chart, 1.02, 0.1))  # fitted to 0 too
    _view_box(chart).setYRange(-2, 5, padding=0)
    assert _is_filled(chart, 1.02, 0.1)
    assert not _is_filled(chart, 1.02, -0.3)


def test_the_area_of_a_long_filled_line_has_no_holes(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    view.chart.reference_lines = []
    # a gap near its start: pyqtgraph doesn't fill it itself
    ys = [3, math.nan, *(3 + x % 2 for x in range(2, 211))]
    view.chart.series = [Series.line("Load", range(211), ys, fill=True, fill_color="#d00000")]
    qtbot.waitUntil(lambda: 200 < _view_box(chart).viewRange()[0][1] < 250)
    chart.setAntialiasing(True)  # smoothed as the rest, its pieces would show between them

    image = chart.grab().toImage()

    start, end = (
        chart.mapFromScene(_view_box(chart).mapViewToScene(QPointF(x, 1.37))) for x in (2, 210)
    )
    # at each pixel under the line, but not at its two ends
    colors = [image.pixelColor(x, start.y()) for x in range(start.x() + 2, end.x() - 1)]
    assert len(colors) > 400
    # the grid darkens the area, and the background, between two of its pieces, would lighten it
    assert max(color.green() for color in colors) < 20


def test_the_paint_of_a_long_filled_line_does_not_grow_faster_than_its_points(
    qtbot: QtBot,
) -> None:
    def make_paint(size: int) -> Callable[[], object]:
        view, chart = _rendered_chart(qtbot)
        view.chart.reference_lines = []
        # a gap near its start: pyqtgraph doesn't fill it itself
        ys = [3, math.nan, *(3 + x * 37 % 100 for x in range(2, size))]
        view.chart.series = [Series.line("Load", range(size), ys, fill=True)]

        def paint() -> object:
            return chart.grab()

        return paint

    # filled in one piece gave about 8
    assert growth(make_paint, 400) < 4


def test_reference_lines_are_styled_labeled_and_in_range(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    plot = _plot_item(chart)
    view.chart.series = [Series.line("Decay", [1, 10], [3, 2])]

    view.chart.reference_lines = [
        ReferenceLine(40, "Max: {40}", color="#d03030", style=LineStyle.DOTTED),  # braces are text
        ReferenceLine(100, "Now", vertical=True),
    ]

    # labeled lines, unlike the hover's crosshair
    maximum, now = (item for item in plot.items if hasattr(item, "label"))
    assert (maximum.angle, maximum.value(), now.angle, now.value()) == (0, 40, 90, 100)
    assert maximum.label.toPlainText() == "Max: {40}"
    assert maximum.pen.color().name() == "#d03030"
    assert maximum.pen.style() == Qt.PenStyle.DotLine
    assert now.pen.style() == Qt.PenStyle.DashLine  # by default
    assert now.pen.color() == chart.palette().color(QPalette.ColorRole.WindowText)
    # each shows, though past the data
    view_box = _view_box(chart)
    qtbot.waitUntil(lambda: view_box.viewRange()[0][1] >= 100 and view_box.viewRange()[1][1] >= 40)
    palette = chart.palette()
    palette.setColor(QPalette.ColorRole.WindowText, QColor("#f0f0f0"))
    chart.setPalette(palette)
    assert now.pen.color().name() == "#f0f0f0"
    assert now.label.color.name() == "#f0f0f0"

    view.chart.x = attrs.evolve(
        view.chart.x, scale=Scale.LOG
    )  # at its log, as pyqtgraph draws the series
    view.chart.reference_lines = [
        *view.chart.reference_lines,
        ReferenceLine(0, "Start", vertical=True),
    ]

    lines = [item for item in plot.items if hasattr(item, "label")]
    assert [line.value() for line in lines] == [40, 2]  # no x of 0 on a log axis


def test_the_chart_is_as_tall_as_its_view_says(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    assert chart.height() > 250  # its share of the window's 700 pixels

    view.chart.height = 250  # the plot's, its toolbar over it
    qtbot.waitUntil(lambda: chart.height() == 250 + TOOLBAR_HEIGHT)
    assert chart.minimumHeight() == chart.maximumHeight() == 250 + TOOLBAR_HEIGHT

    view.chart.show_toolbar = False
    assert not chart.toolbar.isVisible()
    qtbot.waitUntil(lambda: chart.height() == 250)

    view.chart.height = None  # as tall as the layout makes it again
    assert (chart.minimumHeight(), chart.maximumHeight()) == (0, 16777215)
    qtbot.waitUntil(lambda: chart.height() > 250)


def test_shift_drag_follows_the_categories_of_horizontal_bars(qtbot: QtBot) -> None:
    view, chart = _chart_page_chart(qtbot, "pickups")
    view.router.chart.pickups.height = 400
    box = _view_box(chart)
    qtbot.waitUntil(lambda: box.viewRange()[0][1] >= 65 and box.height() > 200)
    ranges: list[tuple[float, float]] = []
    view.router.chart.pickups.range_selected.connect(lambda low, high: ranges.append((low, high)))
    start = chart.mapFromScene(box.mapViewToScene(QPointF(30, 0)))
    end = chart.mapFromScene(box.mapViewToScene(QPointF(30, 2)))
    button = Qt.MouseButton.LeftButton
    shift = Qt.KeyboardModifier.ShiftModifier
    # Starting outside the plot leaves the gesture to pyqtgraph.
    qtbot.mousePress(chart.viewport(), button, shift, pos=QPoint(2, 2))
    qtbot.mouseMove(chart.viewport(), pos=end)
    qtbot.mouseRelease(chart.viewport(), button, pos=end)
    assert not ranges
    qtbot.mousePress(chart.viewport(), button, shift, pos=start)
    qtbot.mouseMove(chart.viewport(), pos=end)
    qtbot.mouseRelease(chart.viewport(), button, pos=end)
    assert ranges == [pytest.approx((0, 2), abs=0.02)]


def test_shift_drag_selects_the_log_axis_without_panning(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    qtbot.waitExposed(chart.window())
    view.chart.series = [Series.line("Decay", [1, 10, 100], [3, 2, 1])]
    view.chart.x = attrs.evolve(view.chart.x, scale=Scale.LOG)
    box = _view_box(chart)
    qtbot.waitUntil(lambda: 2 <= box.viewRange()[0][1] < 3)
    shown = box.viewRange()
    ranges: list[tuple[float, float]] = []
    view.chart.range_selected.connect(lambda low, high: ranges.append((low, high)))
    start = chart.mapFromScene(box.mapViewToScene(QPointF(1.5, 2)))
    end = chart.mapFromScene(box.mapViewToScene(QPointF(0.5, 1)))
    button = Qt.MouseButton.LeftButton
    for target in (start + QPoint(2, 0), end):
        qtbot.mousePress(chart.viewport(), button, Qt.KeyboardModifier.ShiftModifier, pos=start)
        qtbot.mouseMove(chart.viewport(), pos=target)
        assert not ranges
        qtbot.mouseRelease(chart.viewport(), button, pos=target)
    assert ranges == [pytest.approx((10**0.5, 10**1.5), rel=0.02)]
    assert box.viewRange() == shown


def _send_mouse(
    chart: QChart,
    kind: QEvent.Type,
    pos: QPoint,
    buttons: Qt.MouseButton,
    modifiers: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier,
) -> None:
    """Send a mouse event to the chart without QTest, which remembers the pressed buttons."""
    button = Qt.MouseButton.NoButton if kind is QEvent.Type.MouseMove else Qt.MouseButton.LeftButton
    point = QPointF(pos)
    event = QMouseEvent(
        kind, point, chart.viewport().mapToGlobal(point), button, buttons, modifiers
    )
    QApplication.sendEvent(chart.viewport(), event)


def test_a_shift_drag_whose_release_never_came_selects_no_range(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    qtbot.waitExposed(chart.window())
    box = _view_box(chart)
    ranges: list[tuple[float, float]] = []
    view.chart.range_selected.connect(lambda low, high: ranges.append((low, high)))
    start = chart.mapFromScene(box.sceneBoundingRect().center())
    end = start + QPoint(60, 0)
    left, none = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
    press, move, release = (
        QEvent.Type.MouseButtonPress,
        QEvent.Type.MouseMove,
        QEvent.Type.MouseButtonRelease,
    )
    shift = Qt.KeyboardModifier.ShiftModifier
    # A dialog takes the release: the pointer then moves with no button.
    _send_mouse(chart, press, start, left, shift)
    _send_mouse(chart, move, end, left)
    band = chart.viewport().findChild(QRubberBand)
    assert band is not None
    assert band.isVisible()
    _send_mouse(chart, move, end + QPoint(10, 0), none)
    assert not band.isVisible()
    _send_mouse(chart, release, end, none)
    # A menu takes the release: the next press comes without a move between.
    _send_mouse(chart, press, start, left, shift)
    _send_mouse(chart, press, end, left)
    _send_mouse(chart, release, end, none)
    assert not ranges


@pytest.mark.parametrize(
    "make_series",
    # on a dot too, which pyqtgraph gives the click before the plot
    [Series.line, Series.scatter],
)
def test_a_click_with_the_left_button_alone_emits_its_point(
    qtbot: QtBot, make_series: Callable[[str, list[float], list[float]], AnySeries]
) -> None:
    view, chart = _rendered_chart(qtbot)
    qtbot.waitExposed(chart.window())
    view.chart.series = [make_series("Decay", [1, 10, 100], [1, 10, 100])]
    view_box = _view_box(chart)
    view.chart.y = attrs.evolve(view.chart.y, scale=Scale.LOG)
    qtbot.waitUntil(lambda: view_box.viewRange()[0][1] >= 100 and view_box.viewRange()[1][1] < 3)
    clicks: list[tuple[float, float]] = []
    view.chart.clicked.connect(lambda x, y: clicks.append((x, y)))
    point = chart.mapFromScene(view_box.mapViewToScene(QPointF(10, 1)))  # the log of 10

    # first: pyqtgraph takes a click soon after another for a double one
    qtbot.mouseClick(chart.viewport(), Qt.MouseButton.LeftButton, pos=point)
    qtbot.mouseClick(chart.viewport(), Qt.MouseButton.MiddleButton, pos=point)
    qtbot.mouseDClick(chart.viewport(), Qt.MouseButton.LeftButton, pos=point)
    qtbot.mouseRelease(chart.viewport(), Qt.MouseButton.LeftButton, pos=point)

    (click,) = clicks
    assert click == pytest.approx((10, 10), rel=0.05)  # within the pixel the mouse hit


def test_a_click_in_the_legend_hides_a_series_wherever_its_key_goes(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    qtbot.waitExposed(chart.window())
    view_box = _view_box(chart)
    view.chart.reference_lines = []
    view.chart.series = [
        Series.line("TE (1 s)", [0, 1, 2], [100, 200, 300], key="TE"),
        Series.line("TM", [0, 1, 2], [1, 2, 3]),
    ]
    qtbot.waitUntil(lambda: view_box.viewRange()[1][1] > 250)
    toggles: list[tuple[str, bool]] = []
    view.chart.series_toggled.connect(lambda key, is_hidden: toggles.append((key, is_hidden)))
    clicks: list[tuple[float, float]] = []
    view.chart.clicked.connect(lambda x, y: clicks.append((x, y)))

    # the legend lies over the plot: a click on it, on a name too, is not one on the plot.
    # First: pyqtgraph takes a click soon after another for a double one
    _click_at(qtbot, chart, _legend_entries(chart)[0][1], Qt.MouseButton.LeftButton)
    assert clicks == []
    _click_in_legend(qtbot, chart, "TE (1 s)", Qt.MouseButton.RightButton)
    assert (view.chart.hidden_series, toggles) == ([], [])
    _click_in_legend(qtbot, chart, "TE (1 s)")

    assert (view.chart.hidden_series, toggles) == (["TE"], [("TE", True)])
    # the range fits what is drawn
    qtbot.waitUntil(lambda: view_box.viewRange()[1][1] < 4)
    chart.show_hover(view_box.mapViewToScene(QPointF(1, 2)))
    assert chart.hover_text().splitlines()[1:] == ["TM: 2 kPa"]

    # computed again: another name and another place, the same key
    view.chart.series = [
        Series.line("TM", [0, 1, 2], [1, 2, 3]),
        Series.line("TE (2 s)", [0, 1, 2], [100, 200, 300], key="TE"),
    ]
    assert _drawn_names(chart) == ["TM"]

    view.chart.hidden_series = ["TM"]
    assert _drawn_names(chart) == ["TE (2 s)"]
    assert toggles == [("TE", True)]  # the user's changes alone

    _click_in_legend(qtbot, chart, "TM")
    assert (view.chart.hidden_series, toggles[1:]) == ([], [("TM", False)])
    assert _drawn_names(chart) == ["TM", "TE (2 s)"]
    assert clicks == []


def test_a_hidden_histogram_gives_the_hover_no_bin(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    view.chart.series = [
        Series.histogram("Coarse", [0, 10, 20], [6, 9]),
        Series.histogram("Fine", [0, 5, 10, 15, 20], [2, 4, 5, 4]),
    ]
    view.chart.hidden_series = ["Coarse"]
    view_box = _view_box(chart)
    qtbot.waitUntil(lambda: view_box.viewRange()[0][1] >= 20)

    chart.show_hover(view_box.mapViewToScene(QPointF(7, 1)))

    assert chart.hover_text().splitlines() == ["5.000 \u2013 10.00 L/s", "Fine: 4 kPa"]


def _double_click(plot: pg.PlotWidget, box: pg.ViewBox) -> None:
    """Double click the middle of a plot, each event of it: QTest's own has no last release."""
    point = plot.mapFromScene(box.sceneBoundingRect().center())
    left = Qt.MouseButton.LeftButton
    QTest.mouseClick(plot.viewport(), left, pos=point)
    QTest.mouseDClick(plot.viewport(), left, pos=point)
    QTest.mouseRelease(plot.viewport(), left, pos=point)


def _view_all(plot: pg.PlotWidget, box: pg.ViewBox) -> None:
    """Choose View All in the plot's context menu, which a right click opens."""
    point = plot.mapFromScene(box.sceneBoundingRect().center())
    QTest.mouseClick(plot.viewport(), Qt.MouseButton.RightButton, pos=point)
    menu = box.menu
    assert isinstance(menu, QMenu)
    assert menu.isVisible()
    (action,) = [action for action in menu.actions() if action.text() == "View All"]
    action.trigger()
    menu.close()


@pytest.mark.parametrize("way", ["double click", "View All"])
def test_the_user_s_way_back_from_a_zoom_fits_the_whole_data_again(qtbot: QtBot, way: str) -> None:
    view, chart = _rendered_chart(qtbot)
    view.chart.series = [
        Series.line("Load", [0, 1, 2, 3], [0, 10, 20, 30]),
        Series.line("Wear", [0, 1, 2, 3], [0, 1, 2, 3], on_y2=True),
    ]
    box = _view_box(chart)
    view2 = _plot_item(chart).getAxis("right").linkedView()
    assert isinstance(view2, pg.ViewBox)

    def tops() -> list[float]:
        return [*(high for _low, high in box.viewRange()), view2.viewRange()[1][1]]

    def fits() -> bool:
        return all(top <= high < 1.2 * top for top, high in zip((3, 30, 3), tops()))

    qtbot.waitUntil(fits)
    box.setRange(xRange=(1, 2), yRange=(12, 18), padding=0)  # as the mouse would
    assert tops() == pytest.approx([2, 18, 1.8], rel=0.05)

    if way == "View All":
        _view_all(chart, box)
    else:
        _double_click(chart, box)

    qtbot.waitUntil(fits)
    # it fits the data as it changes too, as before the zoom
    view.chart.series = [Series.line("Load", [0, 1, 2, 6], [0, 10, 20, 60])]
    qtbot.waitUntil(lambda: box.viewRange()[0][1] >= 6 and box.viewRange()[1][1] >= 60)


def test_the_user_s_drag_reaches_the_view_once_as_its_region(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    view.chart.series = [Series.line("Load", [0, 1, 2, 3], [0, 10, 20, 30])]
    box = _view_box(chart)
    qtbot.waitUntil(lambda: box.viewRange()[1][1] >= 30)
    regions: list[ChartRegion | None] = []
    view.chart.region_changed.connect(lambda: regions.append(view.chart.region))

    def rest() -> None:
        qtbot.wait(2 * _SETTLE_TIME)  # in the middle of the drag: nothing yet
        assert regions == []

    _drag(chart, QPointF(1, 10), QPointF(2, 20), rest=rest)
    qtbot.waitUntil(lambda: len(regions) > 0)

    # moved by 1 and 10, the axes' own units
    (region,) = regions
    assert region is not None
    assert region.x == pytest.approx((-1, 2), abs=0.15)
    assert region.y == pytest.approx((-10, 20), abs=2.5)

    _double_click(chart, box)
    qtbot.waitUntil(lambda: len(regions) > 1)
    assert regions[1:] == [None]  # all the data

    # the data shows whole already: nothing to tell
    assert isinstance(box, QPlotBox)
    with qtbot.waitSignal(box.user_changed):
        _double_click(chart, box)
    assert len(regions) == 2


def _click(button: QToolButton) -> None:
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)


def test_a_drag_zooms_once_the_toolbar_says_so_and_its_reset_shows_all_the_data(
    qtbot: QtBot,
) -> None:
    view, chart = _rendered_chart(qtbot)
    view.chart.series = [Series.line("Load", [0, 1, 2, 3], [0, 10, 20, 30])]
    box, toolbar = _view_box(chart), chart.toolbar
    qtbot.waitUntil(lambda: box.viewRange()[1][1] >= 30)
    regions: list[ChartRegion | None] = []
    view.chart.region_changed.connect(lambda: regions.append(view.chart.region))
    # what a drag does by itself on Qt
    assert (toolbar.zoom_button.isChecked(), toolbar.pan_button.isChecked()) == (False, True)
    assert not toolbar.reset_button.isEnabled()

    _click(toolbar.zoom_button)
    assert view.chart.drag_mode is DragMode.ZOOM
    _drag(chart, QPointF(0.5, 5), QPointF(2.5, 25))
    qtbot.waitUntil(lambda: len(regions) == 1)
    # flat: along x alone
    _drag(chart, QPointF(1, 10), QPointF(2, 10.2))
    qtbot.waitUntil(lambda: len(regions) == 2)

    rectangle, flat = regions
    assert rectangle is not None
    assert flat is not None
    assert rectangle.x == pytest.approx((0.5, 2.5), abs=0.02)
    assert rectangle.y == pytest.approx((5, 25), abs=0.2)
    assert flat.x == pytest.approx((1, 2), abs=0.02)
    assert flat.y == rectangle.y

    _click(toolbar.reset_button)
    qtbot.waitUntil(lambda: len(regions) == 3)
    assert view.chart.region is None
    assert not toolbar.reset_button.isEnabled()

    # flat along y, as a first zoom
    _drag(chart, QPointF(1, 5), QPointF(1.01, 15))
    qtbot.waitUntil(lambda: len(regions) == 4)
    assert view.chart.region is not None
    assert view.chart.region.x is None
    assert view.chart.region.y == pytest.approx((5, 15), abs=0.2)

    _click(toolbar.pan_button)
    assert view.chart.drag_mode is DragMode.PAN
    _drag(chart, QPointF(1, 10), QPointF(2, 10))
    qtbot.waitUntil(lambda: len(regions) == 5)
    assert view.chart.region.x == pytest.approx((-1, 2), abs=0.15)

    # a few pixels, flat along neither: along the axis that the mouse crossed most of
    _click(toolbar.zoom_button)
    y = view.chart.region.y
    width, height = box.viewPixelSize()
    _drag(chart, QPointF(0, 10), QPointF(16 * width, 10 + 8 * height))
    qtbot.waitUntil(lambda: len(regions) == 6)
    assert view.chart.region.x == pytest.approx((0, 16 * width), abs=1.5 * width)
    assert view.chart.region.y == y


def test_the_app_sets_what_a_drag_does_and_the_context_menu_tells_it(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    box, toolbar = _view_box(chart), chart.toolbar

    view.chart.drag_mode = DragMode.ZOOM
    assert toolbar.zoom_button.isChecked()
    assert box.state["mouseMode"] == pg.ViewBox.RectMode
    view.chart.drag_mode = None  # the backend's own again
    assert toolbar.pan_button.isChecked()
    assert box.state["mouseMode"] == pg.ViewBox.PanMode
    assert view.chart.drag_mode is None

    assert isinstance(box.menu, ViewBoxMenu)
    (rectangle,) = [action for action in box.menu.mouseModes if action.text() == "1 button"]
    rectangle.trigger()
    assert view.chart.drag_mode is DragMode.ZOOM
    assert toolbar.zoom_button.isChecked()


@define_view
class _ZoomedChart(ChartView):
    """A chart whose drag always zooms."""

    drag_mode: Optional[DragMode] = attrs.field(
        default=DragMode.ZOOM, converter=lambda _mode: DragMode.ZOOM
    )


@define_view
class _ZoomedCells(HeatmapView):
    drag_mode: Optional[DragMode] = attrs.field(
        default=DragMode.ZOOM, converter=lambda _mode: DragMode.ZOOM
    )


@pytest.mark.parametrize("view_class", [_ZoomedChart, _ZoomedCells])
def test_the_toolbar_shows_the_drag_that_the_app_s_converter_keeps(
    qtbot: QtBot, view_class: type[_ZoomedChart | _ZoomedCells]
) -> None:
    view = view_class()
    view.render(RendererType.QT)
    widget = _widget(view)
    qtbot.addWidget(widget)
    assert isinstance(widget, (QChart, QHeatmap))
    toolbar = widget.toolbar
    _click(toolbar.pan_button)
    assert view.drag_mode is DragMode.ZOOM
    assert (toolbar.zoom_button.isChecked(), toolbar.pan_button.isChecked()) == (True, False)


def test_a_heatmap_s_toolbar_works_its_plot_too(qtbot: QtBot) -> None:
    view, pickups, _sweep = _rendered_heatmaps(qtbot)
    heatmap = view.heatmaps.pickups
    regions: list[ChartRegion | None] = []
    heatmap.region_changed.connect(lambda: regions.append(heatmap.region))

    _click(pickups.toolbar.zoom_button)
    assert heatmap.drag_mode is DragMode.ZOOM
    _drag(pickups.plot, QPointF(0, 0), QPointF(1, 1))
    qtbot.waitUntil(lambda: len(regions) == 1)
    assert heatmap.region is not None
    assert heatmap.region.x == pytest.approx((0, 1), abs=0.02)

    _click(pickups.toolbar.reset_button)
    qtbot.waitUntil(lambda: len(regions) == 2)
    assert heatmap.region is None
    heatmap.drag_mode = None
    assert pickups.toolbar.pan_button.isChecked()


def test_the_toolbars_buttons_are_named_by_their_tooltips_and_save_the_image(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _view, chart = _rendered_chart(qtbot)
    buttons = [
        chart.toolbar.zoom_button,
        chart.toolbar.pan_button,
        chart.toolbar.reset_button,
        chart.toolbar.save_button,
    ]
    texts = ["Zoom", "Pan", "Reset View", "Save Image"]
    assert [button.toolTip() for button in buttons] == texts
    assert [button.accessibleName() for button in buttons] == texts

    # drawn in the theme's text color
    palette = chart.palette()
    palette.setColor(QPalette.ColorRole.ButtonText, QColor("#ff0000"))
    chart.setPalette(palette)
    icon = chart.toolbar.zoom_button.icon().pixmap(16, 16).toImage()
    colors = {
        icon.pixelColor(x, y).name()
        for x in range(icon.width())
        for y in range(icon.height())
        if icon.pixelColor(x, y).alpha() == 255
    }
    assert colors == {"#ff0000"}

    filepath = tmp_path / "chart.png"
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName", lambda *_args, **_options: (str(filepath), "PNG (*.png)")
    )
    _click(chart.toolbar.save_button)
    assert filepath.exists()


def test_the_app_s_region_zooms_the_chart_and_both_y_axes_without_a_signal(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    view.chart.series = [
        Series.line("Load", [1, 10, 100], [0, 10, 20]),
        Series.line("Wear", [1, 10, 100], [0, 1, 2], on_y2=True),
    ]
    view.chart.x = attrs.evolve(view.chart.x, scale=Scale.LOG)
    box = _view_box(chart)
    view2 = _plot_item(chart).getAxis("right").linkedView()
    assert isinstance(view2, pg.ViewBox)
    told: list[bool] = []
    view.chart.region_changed.connect(lambda: told.append(True))

    view.chart.region = ChartRegion(x=(10, 100), y=(5, 10))

    assert [*box.viewRange()[0], *box.viewRange()[1]] == pytest.approx([1, 2, 5, 10])
    assert chart.toolbar.reset_button.isEnabled()
    # in proportion, whatever the padding around the data
    assert view2.viewRange()[1] == pytest.approx([0.5, 1], abs=0.02)
    # no range of a log axis starts at 0: the x fits the data, the y's stays
    view.chart.region = ChartRegion(x=(0, 100), y=(5, 10))
    qtbot.waitUntil(lambda: box.viewRange()[0][0] <= 0)
    assert box.viewRange()[1] == pytest.approx([5, 10])

    # the same region, over what the user did since, which the view doesn't know yet
    box.setRange(yRange=(0, 1), padding=0)
    view.chart.region = ChartRegion(x=(0, 100), y=(5, 10))
    assert box.viewRange()[1] == pytest.approx([5, 10])
    view.chart.region = None
    qtbot.waitUntil(lambda: box.viewRange()[1][1] >= 20)
    qtbot.wait(2 * _SETTLE_TIME)
    assert told == []


def test_a_horizontal_chart_s_region_shows_its_categories_along_the_left_side(
    qtbot: QtBot,
) -> None:
    view, chart = _rendered_chart(qtbot)
    view.chart.reference_lines = []
    view.chart.categories = ["North", "Centre", "South"]
    view.chart.series = [Series.bars("Weekdays", [40, 65, 30])]
    view.chart.horizontal = True
    box = _view_box(chart)
    qtbot.waitUntil(lambda: box.viewRange()[0][1] >= 65)
    shown = ChartRegion(x=(0.5, 2.5), y=(10, 20))

    view.chart.region = shown

    assert [*box.viewRange()[0], *box.viewRange()[1]] == pytest.approx([10, 20, 0.5, 2.5])
    _drag(chart, QPointF(15, 1), QPointF(15, 1.5))
    qtbot.waitUntil(lambda: view.chart.region != shown)
    region = view.chart.region
    assert region is not None
    assert region.x == pytest.approx((0, 2), abs=0.05)
    assert region.y == pytest.approx((10, 20), abs=0.2)


def test_a_log_chart_s_shown_range_is_its_values_not_their_logs(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    view.chart.series = [Series.line("Decay", [1, 10, 100], [1, 10, 100])]
    view.chart.x = attrs.evolve(view.chart.x, scale=Scale.LOG)
    view.chart.y = attrs.evolve(view.chart.y, scale=Scale.LOG)

    _view_box(chart).setRange(xRange=(0, 2), yRange=(1, 3), padding=0)

    assert chart.shown_range() == (pytest.approx((1, 100)), pytest.approx((10, 1000)))


def test_the_hover_leaves_out_what_isn_t_drawn_there(qtbot: QtBot) -> None:
    view, chart = _chart_page_chart(qtbot)
    energy = view.router.chart.energy
    view_box = _view_box(chart)
    qtbot.waitUntil(lambda: view_box.viewRange()[0][1] > 2)

    view_box.setRange(xRange=(-3, 5), padding=0)  # zoomed out, past the categories
    chart.show_hover(view_box.mapViewToScene(QPointF(4, 50)))
    past = chart.hover_text()
    energy.series = [
        Series.line("Heating", [0, 1, 2], [10, 20, 30]),
        Series.line("Unknown", [0, 1, 2], [math.nan] * 3),  # no point drawn
    ]
    chart.show_hover(view_box.mapViewToScene(QPointF(1, 20)))

    assert past == ""
    assert chart.hover_text().splitlines()[1:] == ["Heating: 20 kWh"]


def test_a_color_legend_paints_its_scale(qtbot: QtBot) -> None:
    view = ColorsMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.show()
    temperature, stress = _widget(view.legends.temperature), _widget(view.legends.stress)
    assert isinstance(temperature, QColorLegend)
    assert isinstance(stress, QColorLegend)
    image = temperature.bar.grab().toImage()
    bar = temperature.bar.bar_rect()
    left, right, middle = bar.left() + 1, bar.right() - 2, round(bar.center().y())
    # the gradient's ends, a pixel inside: a step of the colors from them
    assert _near(image.pixelColor(round(left), middle), "#440154")
    assert _near(image.pixelColor(round(right), middle), "#fde725")
    no_ticks = stress.bar.height()

    view.legends.stress.low = -2
    view.legends.stress.high = 2
    assert stress.bar.marks[2][0] == 0.5  # the middle's gray, in the middle
    qtbot.waitUntil(lambda: stress.bar.height() > no_ticks)  # room for the ticks' texts
    view.legends.stress.value_format = "{:.1f}"
    view.legends.stress.high = 0  # a new range keeps the format
    assert [text for _, text in stress.bar.marks][-1] == "0.0"

    # bands: one color up to the edge, and the next one from it
    view.legends.temperature.scale = scale = ColorScale.sequential(low=0, high=10, bands=2)
    assert [text for _, text in temperature.bar.marks] == ["0", "5", "10"]
    image = temperature.bar.grab().toImage()
    ratio, bar = image.devicePixelRatio(), temperature.bar.bar_rect()
    edge = [image.pixelColor(round((bar.center().x() + x) * ratio), middle) for x in (-2, 2)]
    assert [color.name() for color in edge] == scale.table(2)


def _near(color: QColor, expected: str) -> bool:
    """Tell whether `color` is `expected`, each channel within a few steps."""
    other = QColor(expected)
    pairs = [
        (color.red(), other.red()),
        (color.green(), other.green()),
        (color.blue(), other.blue()),
    ]
    return all(abs(a - b) <= 4 for a, b in pairs)


def _rendered_pies(qtbot: QtBot) -> PiesMainView:
    view = PiesMainView()
    view.render(RendererType.QT)
    assert isinstance(view.renderer, QtWidgetRenderer)
    window = view.renderer.qt_object
    assert isinstance(window, QMainWindow)
    qtbot.addWidget(window)
    window.resize(900, 700)
    window.show()
    qtbot.waitExposed(window)
    return view


def _pie(view: PieChartView) -> QPieChart:
    pie = _widget(view)
    assert isinstance(pie, QPieChart)
    return pie


def _at(area: QPieArea, turn: float, radius: float) -> QPoint:
    """Get the point of the pie at a part of a turn clockwise from the top, and of its radius."""
    pie = area.pie_rect()
    angle = 2 * math.pi * turn
    x = pie.center().x() + radius * pie.width() / 2 * math.sin(angle)
    y = pie.center().y() - radius * pie.width() / 2 * math.cos(angle)
    return QPoint(round(x), round(y))


def _color_at(area: QPieArea, turn: float, radius: float) -> str:
    return str(area.grab().toImage().pixelColor(_at(area, turn, radius)).name())


def test_the_pie_chart_paints_its_slices_in_the_theme_s_colors(qtbot: QtBot) -> None:
    view = _rendered_pies(qtbot)
    expenses = _pie(view.pies.expenses)
    area = expenses.area

    # clockwise from the top, each in the middle of its ring
    colors = [_color_at(area, turn, 0.75) for turn in (0.25, 0.6, 0.8, 0.95)]
    assert colors == [*SERIES_COLORS[False][:3], REST_COLORS[False]]
    background = area.palette().color(QPalette.ColorRole.Window).name()
    assert _color_at(area, 0.25, 0.2) == background  # the hole
    votes = _pie(view.pies.votes)
    assert _color_at(votes.area, 0.3, 0.5) == "#228833"  # the app's color
    assert votes.height() == 160 + TOOLBAR_HEIGHT
    view.pies.votes.show_toolbar = False
    assert not votes.toolbar.isVisible()
    qtbot.waitUntil(lambda: votes.height() == 160)

    palette = area.palette()
    palette.setColor(QPalette.ColorRole.Window, QColor("#202020"))
    area.setPalette(palette)
    assert _color_at(area, 0.25, 0.75) == SERIES_COLORS[True][0]
    assert _color_at(area, 0.95, 0.75) == REST_COLORS[True]

    view.pies.expenses.hole = 0
    view.pies.expenses.max_slices = None
    view.pies.expenses.other_text = "Rest"
    assert len(area.legend_texts()) == 5
    assert _color_at(area, 0.25, 0.2) == SERIES_COLORS[True][0]  # no hole
    view.pies.expenses.slices = []
    assert area.legend_texts() == []
    view.pies.votes.height = None
    assert votes.maximumHeight() > 160


def _tool_tip_at(area: QPieArea, point: QPoint) -> None:
    event = QHelpEvent(QEvent.Type.ToolTip, point, area.mapToGlobal(point))
    QApplication.sendEvent(area, event)


def test_hovering_a_slice_shows_its_value_and_share(qtbot: QtBot) -> None:
    view = _rendered_pies(qtbot)
    area = _pie(view.pies.expenses).area

    _tool_tip_at(area, _at(area, 0.6, 0.75))
    qtbot.waitUntil(lambda: QToolTip.isVisible() and QToolTip.text() == "Food: 250 (25%)")

    _tool_tip_at(area, _at(area, 0.6, 0.2))  # the hole
    qtbot.waitUntil(lambda: not QToolTip.isVisible())

    # narrower than its legend: no room for the pie, whose tooltip goes
    _tool_tip_at(area, _at(area, 0.6, 0.75))
    qtbot.waitUntil(QToolTip.isVisible)
    area.setFixedWidth(40)
    assert area.pie_rect().width() == 0
    _tool_tip_at(area, QPoint(10, area.height() // 2))
    qtbot.waitUntil(lambda: not QToolTip.isVisible())


@pytest.mark.parametrize(
    ("picked", "saved_as"),
    [("expenses", ["expenses.svg"]), ("", [])],  # "": cancelled
)
def test_the_pie_chart_s_menu_saves_its_image(
    picked: str,
    saved_as: list[str],
    qtbot: QtBot,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pytest.importorskip("matplotlib")
    view = _rendered_pies(qtbot)
    asked: list[tuple[str, str]] = []

    def get_save_file_name(
        _parent: QWidget, caption: str, name: str, _filters: str
    ) -> tuple[str, str]:
        asked.append((caption, name))
        return (str(tmp_path / picked) if picked else ""), "SVG (*.svg)"

    monkeypatch.setattr(QFileDialog, "getSaveFileName", get_save_file_name)
    view.pies.expenses.save_image_text = "Export"
    pie = _pie(view.pies.expenses)
    assert pie.contextMenuPolicy() == Qt.ContextMenuPolicy.ActionsContextMenu
    (action,) = pie.actions()
    assert action.text() == "Export…"

    action.trigger()

    assert asked == [("Export", "Expenses.pdf")]
    assert [path.name for path in tmp_path.iterdir()] == saved_as
    for name in saved_as:
        assert "Rent: 500 (50%)" in (tmp_path / name).read_text()


def test_without_matplotlib_the_pie_chart_has_no_menu_nor_an_empty_toolbar(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(chartimage, "is_available", lambda: False)

    pie = _pie(_rendered_pies(qtbot).pies.votes)

    assert pie.actions() == []
    assert not pie.toolbar.isVisible()
    assert pie.height() == 160  # the view's own, without the toolbar's


def _rendered_heatmaps(qtbot: QtBot) -> tuple[HeatmapsMainView, QHeatmap, QHeatmap]:
    view = HeatmapsMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.resize(900, 900)
    window.show()
    pickups, sweep = _widget(view.heatmaps.pickups), _widget(view.heatmaps.sweep)
    assert isinstance(pickups, QHeatmap)
    assert isinstance(sweep, QHeatmap)
    qtbot.waitExposed(pickups)
    # pyqtgraph 0.14 fits the view to the cells on a later turn of the event loop
    qtbot.waitUntil(lambda: _fits(pickups, PICKUPS) and _fits(sweep, SWEEP))
    return view, pickups, sweep


def _fits(heatmap: QHeatmap, grid: HeatmapGrid) -> bool:
    """Tell whether `heatmap` shows `grid`'s cells whole, from edge to edge."""
    columns, rows = grid.column_edges(), grid.row_edges()
    (left, right), (bottom, top) = heatmap.shown_range()
    return [left, right, bottom, top] == pytest.approx([columns[0], columns[-1], rows[0], rows[-1]])


def _heatmap_box(heatmap: QHeatmap) -> pg.ViewBox:
    view_box = _plot_item(heatmap.plot).getViewBox()
    assert isinstance(view_box, pg.ViewBox)
    return view_box


def _cell_scene_point(heatmap: QHeatmap, x: float, y: float) -> QPointF:
    """Get the scene's point at the axes' `x` and `y`, e.g. a cell's middle."""
    point = _heatmap_box(heatmap).mapViewToScene(QPointF(x, y))
    assert isinstance(point, QPointF)
    return point


def _cell_pixels(heatmap: QHeatmap, x: float, y: float) -> list[QColor]:
    """Get the pixels of a square of 30 around the axes' `x` and `y`, as the plot paints them."""
    image = heatmap.plot.grab().toImage()
    center = heatmap.plot.mapFromScene(_cell_scene_point(heatmap, x, y))
    return [
        image.pixelColor(center.x() + dx, center.y() + dy)
        for dx in range(-15, 15)
        for dy in range(-15, 15)
    ]


def test_a_heatmap_paints_its_cells_and_writes_the_values(qtbot: QtBot) -> None:
    view, pickups, sweep = _rendered_heatmaps(qtbot)
    colors = HeatmapView.cell_colors(PICKUPS, view.heatmaps.pickups.color_scale)
    # the cells of Mon, at the top, and of Wed: names, each at its index
    for column, row in ((0, 0), (3, 2)):
        pixels = _cell_pixels(pickups, column, row)
        assert _near(pixels[0], str(colors[row][column]))
    assert pickups.plot.mapFromScene(_cell_scene_point(pickups, 0, 0)).y() < (
        pickups.plot.mapFromScene(_cell_scene_point(pickups, 0, 2)).y()
    )
    # the empty cell shows the background alone, no value
    background = pickups.palette().color(QPalette.ColorRole.Window).name()
    assert all(_near(pixel, background) for pixel in _cell_pixels(pickups, 1, 1))
    # Mon's "10" in white on its dark cell, Wed's "100" in black on its yellow one
    assert any(_near(pixel, "#ffffff") for pixel in _cell_pixels(pickups, 0, 0))
    assert any(_near(pixel, "#000000") for pixel in _cell_pixels(pickups, 3, 2))
    # values not shown: each cell in its color alone
    sweep_colors = HeatmapView.cell_colors(SWEEP, view.heatmaps.sweep.color_scale)
    assert all(_near(pixel, str(sweep_colors[0][1])) for pixel in _cell_pixels(sweep, 2, 10))
    # the first row of numbers at the bottom
    assert sweep.plot.mapFromScene(_cell_scene_point(sweep, 1, 10)).y() > (
        sweep.plot.mapFromScene(_cell_scene_point(sweep, 1, 20)).y()
    )

    view.heatmaps.pickups.value_color = "#ff0000"

    qtbot.waitUntil(lambda: any(_is_red(pixel) for pixel in _cell_pixels(pickups, 3, 2)))

    view.heatmaps.pickups.value_format = "{:.0f} trips in all of the days of the week"

    # wider than its cell: not written
    qtbot.waitUntil(lambda: not any(_is_red(pixel) for pixel in _cell_pixels(pickups, 3, 2)))


def _is_red(color: QColor) -> bool:
    """Tell whether `color` is red, as a red text's smoothed edges are, more or less."""
    return color.red() > 200 and color.green() < 60 and color.blue() < 60


def test_hovering_a_heatmap_s_cell_shows_it_and_a_left_click_emits_it(qtbot: QtBot) -> None:
    view, pickups, sweep = _rendered_heatmaps(qtbot)
    clicked: list[tuple[int, int]] = []
    view.heatmaps.pickups.clicked.connect(lambda column, row: clicked.append((column, row)))

    def hover(heatmap: QHeatmap, point: QPointF, expected: list[str]) -> None:
        _chart_scene(heatmap.plot).sigMouseMoved.emit(point)
        qtbot.waitUntil(lambda: heatmap.hover_text().splitlines() == expected)

    hover(pickups, _cell_scene_point(pickups, 2, 1), ["Hour: 12h", "Day: Tue", "Pickups: 70"])
    hover(pickups, _cell_scene_point(pickups, 1, 1), ["Hour: 6h", "Day: Tue", "Pickups: -"])
    hover(
        sweep,
        _cell_scene_point(sweep, 3.9, 19),
        ["Length (m): 4", "Load (kN): 20", "Stress (MPa): 2"],
    )
    view.heatmaps.pickups.value_format = "{:.1f}"
    hover(pickups, _cell_scene_point(pickups, 2, 1), ["Hour: 12h", "Day: Tue", "Pickups: 70.0"])
    view.heatmaps.sweep.grid = attrs.evolve(SWEEP, values=[[0.0] * 3] * 2)
    assert sweep.hover_text() == ""  # its value no longer the cell's
    hover(pickups, QPointF(1, 1), [])  # over the title, off the cells

    viewport = pickups.plot.viewport()
    on_cell = pickups.plot.mapFromScene(_cell_scene_point(pickups, 3.2, 0.1))
    other_cell = pickups.plot.mapFromScene(_cell_scene_point(pickups, 0, 2))
    qtbot.mouseClick(viewport, Qt.MouseButton.LeftButton, pos=QPoint(5, 5))  # off the cells
    qtbot.mouseClick(viewport, Qt.MouseButton.LeftButton, pos=on_cell)
    qtbot.mouseClick(viewport, Qt.MouseButton.MiddleButton, pos=other_cell)
    qtbot.mouseDClick(viewport, Qt.MouseButton.LeftButton, pos=other_cell)
    # a mouse releases its button after a double click: pyqtgraph reports the click then
    qtbot.mouseRelease(viewport, Qt.MouseButton.LeftButton, pos=other_cell)

    assert clicked == [(3, 0)]


def test_a_heatmap_without_values_shows_no_cells_until_its_grid_comes(qtbot: QtBot) -> None:
    view = HeatmapsMainView()
    view.heatmaps.pickups.grid = HeatmapGrid()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.resize(900, 900)
    window.show()
    pickups = _widget(view.heatmaps.pickups)
    assert isinstance(pickups, QHeatmap)
    qtbot.waitExposed(pickups)
    background = pickups.palette().color(QPalette.ColorRole.Window).name()
    image = pickups.plot.grab().toImage()
    middle = pickups.plot.viewport().geometry().center()
    assert _near(image.pixelColor(middle), background)

    view.heatmaps.pickups.grid = PICKUPS

    qtbot.waitUntil(lambda: _fits(pickups, PICKUPS))
    colors = HeatmapView.cell_colors(PICKUPS, view.heatmaps.pickups.color_scale)
    qtbot.waitUntil(lambda: _near(_cell_pixels(pickups, 0, 0)[0], str(colors[0][0])))


def test_a_new_grid_keeps_the_zoom_on_the_same_cells_and_fits_other_ones(qtbot: QtBot) -> None:
    view, pickups, _sweep = _rendered_heatmaps(qtbot)
    _heatmap_box(pickups).setRange(xRange=(0.5, 2.5), yRange=(-0.5, 0.5), padding=0)

    grid = attrs.evolve(PICKUPS, values=[[1, 2, 3, 4]] * 3)
    view.heatmaps.pickups.grid = grid

    assert pickups.shown_range() == (pytest.approx((0.5, 2.5)), pytest.approx((-0.5, 0.5)))
    # drawn again: Mon's 6h in the color of its new value
    new_color = str(HeatmapView.cell_colors(grid, view.heatmaps.pickups.color_scale)[0][1])
    assert new_color != HeatmapView.cell_colors(PICKUPS, view.heatmaps.pickups.color_scale)[0][1]
    qtbot.waitUntil(lambda: _near(_cell_pixels(pickups, 1, 0)[0], new_color))

    view.heatmaps.pickups.grid = HeatmapGrid([[1, 2]], columns=["a", "b"], rows=["r"])

    qtbot.waitUntil(lambda: pickups.shown_range() == ((-0.5, 1.5), (-0.5, 0.5)))


def test_a_double_click_shows_every_cell_of_a_zoomed_heatmap_again(qtbot: QtBot) -> None:
    _view, pickups, _sweep = _rendered_heatmaps(qtbot)
    box = _heatmap_box(pickups)
    box.setRange(xRange=(0.5, 2.5), yRange=(-0.5, 0.5), padding=0)

    _double_click(pickups.plot, box)

    qtbot.waitUntil(lambda: _fits(pickups, PICKUPS))


def test_a_heatmap_s_region_is_the_app_s_then_the_user_s(qtbot: QtBot) -> None:
    view, pickups, _sweep = _rendered_heatmaps(qtbot)
    heatmap = view.heatmaps.pickups
    regions: list[ChartRegion | None] = []
    heatmap.region_changed.connect(lambda: regions.append(heatmap.region))

    heatmap.region = ChartRegion(x=(0.5, 2.5))
    assert pickups.shown_range()[0] == pytest.approx((0.5, 2.5))
    assert pickups.shown_range()[1] == pytest.approx((-0.5, 2.5))  # every row
    _drag(pickups.plot, QPointF(1, 1), QPointF(1.5, 1))
    qtbot.waitUntil(lambda: len(regions) > 0)

    (region,) = regions
    assert region is not None
    assert region.x == pytest.approx((0, 2), abs=0.05)
    box = _heatmap_box(pickups)
    assert isinstance(box, QPlotBox)
    _double_click(pickups.plot, box)
    qtbot.waitUntil(lambda: regions[1:] == [None])
    with qtbot.waitSignal(box.user_changed):
        _double_click(pickups.plot, box)
    assert regions[1:] == [None]  # nothing changed


@pytest.mark.parametrize(("picked", "saved_as"), [("pickups", ["pickups.svg"]), ("", [])])
def test_save_image_saves_the_heatmap_as_it_shows(
    picked: str,
    saved_as: list[str],
    qtbot: QtBot,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pytest.importorskip("matplotlib")
    view, pickups, _sweep = _rendered_heatmaps(qtbot)
    _heatmap_box(pickups).setRange(xRange=(0.5, 2.5), yRange=(-0.5, 1.5), padding=0)
    asked: list[str] = []

    def get_save_file_name(
        _parent: QWidget, _caption: str, name: str, _filters: str
    ) -> tuple[str, str]:
        asked.append(name)
        return (str(tmp_path / picked) if picked else ""), "SVG (*.svg)"

    monkeypatch.setattr(QFileDialog, "getSaveFileName", get_save_file_name)
    saved: list[ImageOptions] = []
    save = chartimage.save_chart_image

    def save_chart_image(chart_view: HeatmapView, path: Path, options: ImageOptions) -> None:
        saved.append(options)
        save(chart_view, path, options)

    monkeypatch.setattr(chartimage, "save_chart_image", save_chart_image)
    view.heatmaps.pickups.save_image_text = "Export"
    menu = _heatmap_box(pickups).menu
    assert isinstance(menu, QMenu)
    (action,) = (action for action in menu.actions() if action.text() == "Export…")

    action.trigger()

    assert asked == ["Pickups.pdf"]
    assert [path.name for path in tmp_path.iterdir()] == saved_as
    assert [(options.x_range, options.y_range) for options in saved] == [
        (pytest.approx((0.5, 2.5)), pytest.approx((-0.5, 1.5)))
    ] * len(saved_as)


def test_without_matplotlib_the_heatmap_offers_no_save_image(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(chartimage, "is_available", lambda: False)

    _view, pickups, _sweep = _rendered_heatmaps(qtbot)

    menu = _heatmap_box(pickups).menu
    assert isinstance(menu, QMenu)
    assert "Save Image…" not in [action.text() for action in menu.actions()]


def test_a_heatmap_follows_the_palette(qtbot: QtBot) -> None:
    _view, pickups, _sweep = _rendered_heatmaps(qtbot)
    palette = pickups.palette()
    palette.setColor(QPalette.ColorRole.Window, QColor("#202020"))
    palette.setColor(QPalette.ColorRole.WindowText, QColor("#f0f0f0"))

    pickups.setPalette(palette)

    assert _near(_cell_pixels(pickups, 1, 1)[0], "#202020")  # the empty cell
    axis = _plot_item(pickups.plot).getAxis("left")
    assert axis.textPen().color().name() == "#f0f0f0"


def test_a_heatmap_takes_the_height_it_is_given(qtbot: QtBot) -> None:
    view, pickups, _sweep = _rendered_heatmaps(qtbot)
    assert pickups.height() == 300 + TOOLBAR_HEIGHT
    view.heatmaps.pickups.show_toolbar = False
    assert not pickups.toolbar.isVisible()
    qtbot.waitUntil(lambda: pickups.height() == 300)

    view.heatmaps.pickups.height = None

    assert pickups.maximumHeight() > 300


def _shown_heatmap(qtbot: QtBot, grid: HeatmapGrid) -> QHeatmap:
    heatmap = QHeatmap()
    qtbot.addWidget(heatmap)
    heatmap.resize(420, 380)
    heatmap.set_grid(grid)
    with qtbot.waitExposed(heatmap):
        heatmap.show()
    # over the cells, a tick's label or an axis' line would hide them
    for side in ("bottom", "left"):
        _plot_item(heatmap.plot).hideAxis(side)
    qtbot.waitUntil(lambda: _fits(heatmap, grid))
    return heatmap


def _painted_plot(heatmap: QHeatmap, ratio: float = 1) -> NDArray[np.uint32]:
    """Paint the plot as on a screen of `ratio` pixels per widget pixel, e.g. 1.5 at 150%."""
    viewport = heatmap.plot.viewport()
    image = QImage(
        math.ceil(viewport.width() * ratio),
        math.ceil(viewport.height() * ratio),
        QImage.Format.Format_ARGB32,
    )
    image.setDevicePixelRatio(ratio)
    viewport.render(image)
    channels = pg.functions.ndarray_from_qimage(image)
    pixels: NDArray[np.uint32] = np.ascontiguousarray(channels).view(np.uint32)[..., 0].copy()
    return pixels


def _wrong_pixels(heatmap: QHeatmap, grid: HeatmapGrid, ratio: float) -> int:
    """Count the plot's pixels that don't have the color of the cell at their center.

    The cell is the one that a hover there names. A cell's edge exactly at a pixel's center can
    round to either side: that pixel can have the color of either cell.
    """
    background = heatmap.palette().color(QPalette.ColorRole.Window).rgb()
    # the background after the last column and row: where `cell_at` finds no cell, at -1
    colors = np.full((len(grid.rows) + 1, len(grid.columns) + 1), background, dtype=np.uint32)
    for row, row_colors in enumerate(HeatmapView.cell_colors(grid, ColorScale.sequential())):
        for column, color in enumerate(row_colors):
            if color is not None:
                colors[row, column] = QColor(color).rgb()
    box = _heatmap_box(heatmap)
    plot = box.sceneBoundingRect()
    xs = range(math.ceil(plot.left() * ratio), int(plot.right() * ratio))
    ys = range(math.ceil(plot.top() * ratio), int(plot.bottom() * ratio))

    def cells_at(shift: float) -> tuple[list[int], list[int]]:
        """Get the column of each pixel across, and the row of each pixel down."""

        def point(x: float, y: float) -> QPointF:
            place = QPointF((x + 0.5 + shift) / ratio, (y + 0.5 + shift) / ratio)
            found = box.mapSceneToView(heatmap.plot.mapToScene(0, 0) + place)
            assert isinstance(found, QPointF)
            return found

        columns = [grid.cell_at(point(x, ys[0]).x(), grid.row_edges()[0]) for x in xs]
        rows = [grid.cell_at(grid.column_edges()[0], point(xs[0], y).y()) for y in ys]
        return (
            [-1 if cell is None else cell[0] for cell in columns],
            [-1 if cell is None else cell[1] for cell in rows],
        )

    painted = _painted_plot(heatmap, ratio)[ys[0] : ys[-1] + 1, xs[0] : xs[-1] + 1]
    before, after = cells_at(-1e-6), cells_at(1e-6)
    is_right = np.zeros(painted.shape, dtype=bool)
    for (columns, _), (_, rows) in itertools.product((before, after), repeat=2):
        is_right |= painted == colors[np.ix_(rows, columns)]
    return int(np.count_nonzero(~is_right))


def _values(rows: int, columns: int) -> list[list[float]]:
    """Get values far from their neighbours', some missing."""
    return [
        [
            math.nan if (7 * row + column) % 11 == 0 else (row * 37 + column * 53) % 101
            for column in range(columns)
        ]
        for row in range(rows)
    ]


@pytest.mark.parametrize("ratio", [1, 1.25, 1.5, 2])
@pytest.mark.parametrize("named", [False, True])
def test_each_pixel_of_a_heatmap_has_the_color_of_the_cell_there(
    qtbot: QtBot, ratio: float, *, named: bool
) -> None:
    """Cells of uneven sizes too, cut by the zoom, at each scale of the screen."""
    columns: list[str] | list[float] = [f"c{index}" for index in range(31)]
    rows: list[str] | list[float] = [f"r{index}" for index in range(23)]
    if not named:
        columns = [index + index * index / 40 for index in range(31)]
        rows = [index + index * index / 40 for index in range(23)]
    grid = HeatmapGrid(_values(23, 31), columns=columns, rows=rows)
    heatmap = _shown_heatmap(qtbot, grid)

    assert _wrong_pixels(heatmap, grid, ratio) == 0

    # past the first column, on the background, and through the last ones
    heatmap.set_region(ChartRegion(x=(-1.3, grid.column_edges()[-4] + 0.3), y=(2.17, 9.4)))

    assert _wrong_pixels(heatmap, grid, ratio) == 0


def test_a_heatmap_of_more_cells_than_pixels_shows_the_cell_at_each_pixel_s_center(
    qtbot: QtBot,
) -> None:
    grid = HeatmapGrid(_values(20, 900), columns=range(900), rows=range(20))

    assert _wrong_pixels(_shown_heatmap(qtbot, grid), grid, 1) == 0


@pytest.mark.parametrize(
    ("columns", "region"),
    [
        ([1.0, 2.0, 3.0], ChartRegion(x=(0, 1e-17))),
        ([1.7e18, 1.7e18 + 1e9], ChartRegion(x=(0, 1))),  # another unit's, e.g. nanoseconds
        ([1e-310, 2e-310], None),  # no float holds their scale
    ],
)
def test_a_heatmap_whose_cells_are_out_of_reach_shows_its_background(
    qtbot: QtBot, columns: list[float], region: ChartRegion | None
) -> None:
    """An error in a paint would end the app."""
    grid = HeatmapGrid(_values(2, len(columns)), columns=columns, rows=[0, 1])
    heatmap = _shown_heatmap(qtbot, grid)
    heatmap.set_region(region)

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        painted = _painted_plot(heatmap)

    assert [str(warning.message) for warning in caught] == []
    background = heatmap.palette().color(QPalette.ColorRole.Window).rgb()
    assert painted[painted.shape[0] // 2, painted.shape[1] // 2] == background


@pytest.mark.parametrize("ratio", [1, 1.5])
def test_a_zoom_into_many_cells_writes_the_values_that_fit_in_their_cells(
    qtbot: QtBot, ratio: float
) -> None:
    grid = HeatmapGrid(
        [[(row + column) % 2 for column in range(100)] for row in range(100)],
        columns=range(100),
        rows=range(100),
    )
    heatmap = _shown_heatmap(qtbot, grid)

    def written_cells(value_format: str) -> set[tuple[int, int]]:
        """Get the cells that writing the values changes, as columns and rows."""
        heatmap.set_values_shown(shown=False, value_format=value_format, color="#ff0000")
        without = _painted_plot(heatmap, ratio)
        heatmap.set_values_shown(shown=True, value_format=value_format, color="#ff0000")
        box = _heatmap_box(heatmap)
        found = set()
        for y, x in np.argwhere(_painted_plot(heatmap, ratio) != without).tolist():
            place = QPointF((x + 0.5) / ratio, (y + 0.5) / ratio)
            point = box.mapSceneToView(heatmap.plot.mapToScene(0, 0) + place)
            cell = grid.cell_at(point.x(), point.y())
            assert cell is not None
            found.add(cell)
        return found

    assert written_cells("{:.0f}") == set()  # too small for any text

    heatmap.set_region(ChartRegion(x=(49.5, 53.5)))

    assert written_cells("{:.0f}") == set()  # wide enough, not tall enough

    heatmap.set_region(ChartRegion(x=(49.5, 53.5), y=(19.5, 22.5)))

    assert written_cells("{:.0f}") == set(itertools.product(range(50, 54), range(20, 23)))
    assert written_cells("{:.60f}") == set()  # wider than the cells


class _PaintWatch(QObject):
    """Tell whether Qt painted a widget: an image taken of it paints it anyway."""

    def __init__(self, widget: QWidget) -> None:
        super().__init__(widget)
        self.has_painted = False
        widget.installEventFilter(self)

    @override
    def eventFilter(self, _watched: QObject, event: QEvent) -> bool:
        self.has_painted = self.has_painted or event.type() == QEvent.Type.Paint
        return False


def test_a_heatmap_paints_again_for_another_scale_grid_or_way_to_write(qtbot: QtBot) -> None:
    grid = HeatmapGrid([[0, 5]], columns=["a", "b"], rows=["r"])
    heatmap = _shown_heatmap(qtbot, grid)
    watch = _PaintWatch(heatmap.plot.viewport())
    changes: list[Callable[[], None]] = [
        lambda: heatmap.set_scale(ColorScale.diverging()),
        lambda: heatmap.set_grid(attrs.evolve(grid, values=[[5, 0]])),
        lambda: heatmap.set_values_shown(shown=True, value_format="", color=None),
    ]
    for change in changes:
        QApplication.processEvents()  # the paints asked before
        watch.has_painted = False
        change()
        qtbot.waitUntil(lambda: watch.has_painted)


def test_a_heatmap_shows_the_colors_of_another_scale_and_theme(qtbot: QtBot) -> None:
    grid = HeatmapGrid([[0, 5, None]], columns=["a", "b", "c"], rows=["r"])
    heatmap = _shown_heatmap(qtbot, grid)

    def shown() -> list[str]:
        return [_cell_pixels(heatmap, column, 0)[0].name() for column in range(3)]

    background = heatmap.palette().color(QPalette.ColorRole.Window).name()
    assert shown() == ["#440154", "#fde725", background]

    heatmap.set_scale(ColorScale(["#000000", "#ffffff"], low=0, high=10))
    palette = heatmap.palette()
    palette.setColor(QPalette.ColorRole.Window, QColor("#123456"))
    heatmap.setPalette(palette)

    assert shown() == ["#000000", "#808080", "#123456"]


def _exported_plot(heatmap: QHeatmap) -> tuple[str, NDArray[np.uint32]]:
    """Get the cells' SVG and its picture, painted as pyqtgraph's export does: alone, no size.

    Not with the export itself, which fails on every closed path of PySide 6.11 and later.
    """
    cells = _plot_item(heatmap.plot).items[0]
    content = QByteArray()
    buffer = QBuffer(content)
    generator = QSvgGenerator()
    generator.setOutputDevice(buffer)
    painter = QPainter(generator)
    painter.setTransform(cells.sceneTransform())
    cells.paint(painter, QStyleOptionGraphicsItem())
    painter.end()
    viewport = heatmap.plot.viewport()
    image = QImage(viewport.size(), QImage.Format.Format_ARGB32)
    image.fill(heatmap.palette().color(QPalette.ColorRole.Window))
    renderer = QSvgRenderer(content)
    renderer.setViewBox(QRectF(viewport.rect()))
    painter = QPainter(image)
    renderer.render(painter)
    painter.end()
    channels = pg.functions.ndarray_from_qimage(image)
    pixels: NDArray[np.uint32] = np.ascontiguousarray(channels).view(np.uint32)[..., 0].copy()
    return bytes(content.data()).decode(), pixels


@pytest.mark.parametrize(
    ("region", "texts"),
    [
        (ChartRegion(), ["0", "5", "3", "7"]),
        (ChartRegion(x=(0.5, 1.5), y=(-0.5, 0.5)), ["5"]),
    ],
    ids=["whole", "zoomed"],
)
def test_a_heatmap_exported_as_svg_holds_the_cells_and_values_shown(
    qtbot: QtBot, region: ChartRegion, texts: list[str]
) -> None:
    grid = HeatmapGrid([[0, 5], [3, 7]], columns=["a", "b"], rows=["r", "s"])
    heatmap = _shown_heatmap(qtbot, grid)
    heatmap.set_region(region)
    shown = _painted_plot(heatmap)
    heatmap.set_values_shown(shown=True, value_format="", color=None)

    svg, _ = _exported_plot(heatmap)

    assert re.findall(r">([^<>\s]+)</text>", svg) == texts
    heatmap.set_values_shown(shown=False, value_format="", color=None)
    _, exported = _exported_plot(heatmap)
    plot = _heatmap_box(heatmap).sceneBoundingRect().toAlignedRect().adjusted(1, 1, -1, -1)
    inside = np.s_[plot.top() : plot.bottom(), plot.left() : plot.right()]
    assert len(np.unique(exported[inside])) == len(texts)
    assert np.array_equal(exported[inside], shown[inside])


def test_a_heatmap_s_paint_takes_as_long_for_many_cells_as_for_a_few(qtbot: QtBot) -> None:
    def make_paint(rows: int) -> Callable[[], object]:
        heatmap = _shown_heatmap(
            qtbot, HeatmapGrid(_values(rows, 60), columns=range(60), rows=range(rows))
        )
        heatmap.set_values_shown(shown=True, value_format="", color=None)  # too small for any
        background = heatmap.palette().color(QPalette.ColorRole.Window).rgb()
        assert np.count_nonzero(_painted_plot(heatmap) != background) > 0
        # not `repaint`, which paints nothing in a window not exposed
        return lambda: _painted_plot(heatmap)

    # a rectangle per cell gave about 16
    assert growth(make_paint, 60, factor=16) < 6


def _scattered(count: int) -> tuple[list[float], list[float]]:
    """Get points in no order of x, spread over 0 to 1 both ways."""
    return (
        [index * 7919 % count / count for index in range(count)],
        [index * 104729 % 997 / 997 for index in range(count)],
    )


def _drawn_points(chart: QChart) -> list[tuple[float, float]]:
    (item,) = _plot_item(chart).listDataItems()
    xs, ys = item.curve.getData()  # the item's own would pick the points again
    return [(x, y) for x, y in zip(xs.tolist(), ys.tolist()) if math.isfinite(y)]


def test_a_chart_shows_each_dot_at_its_place_whatever_their_number_and_order(
    qtbot: QtBot,
) -> None:
    view, chart = _rendered_chart(qtbot)
    view_box = _view_box(chart)
    view.chart.reference_lines = []
    x, y = _scattered(20_000)
    # a line first: its dots are not the points that it was thinned to
    view.chart.series = [Series.line("Run", x, y)]
    qtbot.waitUntil(lambda: 1 <= view_box.viewRange()[0][1] < 2)
    view.chart.series = [Series.scatter("Run", x, y)]

    assert sorted(_places(_dots(chart))) == sorted(zip(x, y))

    # those in the part that the user zooms into, with the y axis fitted to them
    y = [value if 0.2 <= at <= 0.3 else value + 50 for at, value in zip(x, y)]
    view.chart.series = [Series.scatter("Run", x, y)]
    view_box.setXRange(0.22, 0.28, padding=0)
    qtbot.waitUntil(lambda: view_box.viewRange()[1][1] < 2)
    shown = {(at, value) for at, value in _places(_dots(chart)) if 0.22 <= at <= 0.28}
    assert shown == {(at, value) for at, value in zip(x, y) if 0.22 <= at <= 0.28}
    view_box.setXRange(0.3, 0.36, padding=0)  # a pan from there
    shown = {(at, value) for at, value in _places(_dots(chart)) if 0.3 <= at <= 0.36}
    assert shown == {(at, value) for at, value in zip(x, y) if 0.3 <= at <= 0.36}
    view_box.enableAutoRange()
    qtbot.waitUntil(lambda: view_box.viewRange()[1][1] > 50)
    assert len(_dots(chart)) == len(x)

    # a dot just past the edge shows its half in the view, one far from it doesn't
    view.chart.series = [Series.scatter("Run", [0, 1, 1.001, 2], [1, 2, 3, 4])]
    view_box.setXRange(0.5, 1, padding=0)
    assert _places(_dots(chart)) == [(1, 2), (1.001, 3)]


def test_a_dot_far_above_the_view_stays_at_its_place(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    view_box = _view_box(chart)
    view.chart.reference_lines = []
    view.chart.series = [Series.scatter("Run", [0, 1, 2], [0, 1, 1e12])]

    view_box.setYRange(0, 1, padding=0)
    view_box.setXRange(0.5, 2.5, padding=0)

    assert _places(_dots(chart)) == [(1, 1), (2, 1e12)]


def test_a_scatter_without_points_has_its_color_in_the_legend(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    view.chart.series = [Series.scatter("Run", [0], [0])]
    with_points = _legend_image(chart)
    empty_view, empty = _rendered_chart(qtbot)

    empty_view.chart.series = [Series.scatter("Run", [], [])]

    assert _legend_image(empty) == with_points


def test_a_pan_of_a_zoomed_line_takes_as_long_for_many_points_as_for_a_few(
    qtbot: QtBot,
) -> None:
    def make_pan(count: int) -> Callable[[], None]:
        view, chart = _rendered_chart(qtbot)
        view_box = _view_box(chart)
        view.chart.reference_lines = []
        view.chart.series = [Series.line("Run", range(count), [at % 7 for at in range(count)])]
        starts = itertools.cycle([1000, 1100])

        def pan() -> None:
            start = next(starts)
            view_box.setXRange(start, start + 1000, padding=0)
            assert start - 1 <= _drawn_points(chart)[0][0] <= start

        pan()  # zoomed, and the x's order read: each run then finds them
        return pan

    # the points outside the view read at each pan gave 12
    assert growth(make_pan, 60_000, factor=16) < 6


def _spiral() -> tuple[list[float], list[float]]:
    turns = [index / 20_000 for index in range(20_001)]
    return (
        [turn * math.cos(20 * math.pi * turn) for turn in turns],
        [turn * math.sin(20 * math.pi * turn) for turn in turns],
    )


def _uneven() -> tuple[list[float], list[float]]:
    """Get a solver's results: many tiny steps, then a few long ones."""
    x = [index / 100_000 for index in range(100_000)] + [1 + index / 2 for index in range(200)]
    return x, [math.sin(at / 3) for at in x]


def _noisy() -> tuple[list[float], list[float]]:
    """Get a signal whose peaks are neither the first nor the last point of their pixel."""
    count = 20_000
    return (
        [index / count for index in range(count)],
        [index * 104729 % 997 / 997 for index in range(count)],
    )


@pytest.mark.parametrize("make_points", [_spiral, _uneven, _noisy])
@pytest.mark.parametrize("zoom", [None, (0.1, 0.4)], ids=["whole", "zoomed"])
def test_a_long_line_reaches_as_far_in_each_pixel_as_all_its_points(
    qtbot: QtBot,
    make_points: Callable[[], tuple[list[float], list[float]]],
    zoom: tuple[float, float] | None,
) -> None:
    view, chart = _rendered_chart(qtbot)
    view_box = _view_box(chart)
    view.chart.reference_lines = []
    x, y = make_points()
    view.chart.series = [Series.line("Run", x, y)]
    qtbot.waitUntil(lambda: view_box.viewRange()[0][0] < min(x))
    qtbot.waitUntil(lambda: max(x) <= view_box.viewRange()[0][1] < 2 * max(x))
    if zoom is not None:
        view_box.setXRange(0.5, 0.6, padding=0)
        view_box.setXRange(*zoom, padding=0)  # a zoom from another one
    low, high = view_box.viewRange()[0]
    halves = int(view_box.width() * 2)  # of a pixel, in the view

    def reaches(points: Iterable[tuple[float, float]]) -> dict[int, tuple[float, float]]:
        """Get the lowest and the highest point of each pixel."""
        found: dict[int, tuple[float, float]] = {}
        for at, value in points:
            if low <= at <= high:
                pixel = min(int((at - low) / (high - low) * halves), halves - 1) // 2
                least, most = found.get(pixel, (value, value))
                found[pixel] = (min(least, value), max(most, value))
        return found

    points = list(zip(x, y))
    drawn = _drawn_points(chart)
    assert len(drawn) < len(points)
    assert set(drawn) <= set(points)
    assert reaches(drawn) == reaches(points)
    if zoom is None:
        assert (drawn[0], drawn[-1]) == (points[0], points[-1])


def test_a_zoom_into_a_closed_line_shows_both_its_sides(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    view_box = _view_box(chart)
    view.chart.reference_lines = []
    x = [0, 1, 2, 2, 2, 3, 4, 5, 5, 4, 3, 2, 1, 0]
    y = [0, 1, 2, 2.5, 2.2, 3, 90, 90, 95, 95, -3, -2, -1, 0]
    view.chart.series = [Series.line("Loop", x, y)]
    qtbot.waitUntil(lambda: view_box.viewRange()[1][1] > 95)

    view_box.setXRange(1.5, 2.5, padding=0)

    # each side in the view, and the points that lead there: the y axis fits these alone
    qtbot.waitUntil(lambda: view_box.viewRange()[1][1] < 10)
    sides = [(1, 1), (2, 2), (2, 2.5), (2, 2.2), (3, 3), (3, -3), (2, -2), (1, -1)]
    assert _drawn_points(chart) == sides

    # dots at the same zoom, then a line again, which needs the points past the view
    view.chart.series = [Series.scatter("Loop", x, y)]
    assert _places(_dots(chart)) == [(2, 2), (2, 2.5), (2, 2.2), (2, -2)]
    view.chart.series = [Series.line("Loop", x, y)]
    assert _drawn_points(chart) == sides


def test_a_long_line_is_drawn_finer_in_a_wider_window(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    view_box = _view_box(chart)
    view.chart.reference_lines = []
    x, y = _noisy()
    view.chart.series = [Series.line("Run", x, y)]
    view_box.setXRange(0, 1, padding=0)  # the same x at each width
    narrow_width, narrow = view_box.width(), len(_drawn_points(chart))

    chart.window().resize(1800, 700)

    qtbot.waitUntil(lambda: view_box.width() > 1.5 * narrow_width)
    assert len(_drawn_points(chart)) > 1.3 * narrow


def test_a_long_line_is_not_joined_across_a_few_narrow_gaps(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    view.chart.reference_lines = []
    # flat parts, at 0 and 1 in turn, each a thousandth after the one before
    x: list[float] = []
    y: list[float] = []
    for part in range(12):
        x += [part + index / 3000 * 0.999 for index in range(3000)]
        y += [part % 2] * 3000
        x.append(part + 0.9995)
        y.append(math.nan)

    view.chart.series = [Series.line("Run", x, y)]
    qtbot.waitUntil(lambda: _view_box(chart).viewRange()[0][1] >= max(x))

    (item,) = _plot_item(chart).listDataItems()
    _xs, heights = item.curve.getData()
    assert not np.any(np.abs(np.diff(heights)) == 1)


@pytest.mark.parametrize("on_y2", [False, True], ids=["y", "y2"])
def test_dots_that_stay_the_same_are_not_drawn_again(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch, *, on_y2: bool
) -> None:
    view, chart = _rendered_chart(qtbot)
    view_box = _view_box(chart)
    view.chart.reference_lines = []
    view.chart.series = [Series.scatter("Run", [0, 1, 2], [0, 1, 2], on_y2=on_y2)]
    qtbot.waitUntil(lambda: 2 <= view_box.viewRange()[0][1] < 3)
    dots = next(item for item in chart.items() if isinstance(item, pg.PlotDataItem))
    drawn: list[object] = []
    set_data = pg.ScatterPlotItem.setData

    def record(item: pg.ScatterPlotItem, *args: object, **options: object) -> None:
        drawn.append(item)
        set_data(item, *args, **options)

    monkeypatch.setattr(pg.ScatterPlotItem, "setData", record)

    view_box.setYRange(0, 1)  # a pan along y, the x still fitted
    width = view_box.width()
    chart.window().resize(1200, 700)
    qtbot.waitUntil(lambda: view_box.width() > width)
    assert drawn == []

    view_box.setXRange(0.5, 1.5, padding=0)
    assert [(spot.pos().x(), spot.pos().y()) for spot in dots.scatter.points()] == [(1, 1)]
    assert len(drawn) == 1

    # other points, in the same style
    view.chart.series = [Series.scatter("Run", [0, 1, 2], [0, 1.5, 2], on_y2=on_y2)]
    assert [(spot.pos().x(), spot.pos().y()) for spot in dots.scatter.points()] == [(1, 1.5)]
    assert len(drawn) == 2


def test_the_y_axis_fits_the_peaks_of_a_longer_line_that_comes(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    view_box = _view_box(chart)
    view.chart.reference_lines = []
    view.chart.series = [Series.line("Run", [0, 1], [0, 1])]
    qtbot.waitUntil(lambda: 1 <= view_box.viewRange()[1][1] < 2)

    y = [0.0] * 20_000
    y[15_000] = 100
    # no point is in the view that fits the first line
    view.chart.series = [Series.line("Run", range(1_000, 21_000), y)]

    qtbot.waitUntil(lambda: view_box.viewRange()[0][1] >= 20_999)
    qtbot.waitUntil(lambda: view_box.viewRange()[1][1] >= 100)


def test_the_context_menu_has_no_way_to_move_the_points(qtbot: QtBot) -> None:
    _view, chart = _rendered_chart(qtbot)

    menu = _plot_item(chart).ctrlMenu
    assert menu is not None
    shown = [action.text() for action in menu.actions() if action.isVisible()]

    assert "Grid" in shown
    assert "Downsample" not in shown


def test_a_long_line_s_gap_between_points_at_the_same_x_stays_a_gap(qtbot: QtBot) -> None:
    view, chart = _rendered_chart(qtbot)
    view.chart.reference_lines = []
    x = [*range(20_000), 20_000, 20_000, 20_000]  # no zoom along x would show it
    y = [0.0] * 20_000 + [1, math.nan, 2]
    view.chart.series = [Series.line("Run", x, y)]
    qtbot.waitUntil(lambda: _view_box(chart).viewRange()[0][1] > 20_000)

    (item,) = _plot_item(chart).listDataItems()
    _xs, ys = item.curve.getData()
    assert ys[-3:].tolist() == pytest.approx([1, math.nan, 2], nan_ok=True)
