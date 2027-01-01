"""The charts, pie charts, heatmaps and color legends, on Qt."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Protocol, cast

import pyqtgraph as pg
from qtpy.QtCore import QPointF, Qt
from qtpy.QtWidgets import QApplication, QLabel, QWidget

from composeui.core.view import ChartView
from composeui.qtcore.widgets.qchart import QChart
from composeui.qtcore.widgets.qcolorlegend import QColorLegend
from composeui.qtcore.widgets.qheatmap import QHeatmap
from composeui.qtcore.widgets.qpiechart import QPieChart
from tests.contracts.qtdriver.base import QtBase, _widget
from tests.qtcore.support import _drag, _plot_item, _view_box

if TYPE_CHECKING:
    from composeui.core.view import View


class _Titled(Protocol):
    """A pie, a map or a mesh, with its title over it."""

    title: QLabel


class _Legended(Protocol):
    """A heatmap, a map or a mesh, with the legend of its colors."""

    legend: QColorLegend


class QtCharts(QtBase):
    def figure_title(self, view: View) -> str:
        widget = _widget(view)
        if isinstance(widget, (QChart, QHeatmap)):
            title = _plot_item(_plot(widget)).titleLabel
            return _drawn_label(title) if title.isVisible() else ""
        title = cast("_Titled", widget).title
        text = title.text()
        assert title.isVisible() == (text != "")  # no empty line over it
        return text

    def axis_titles(self, view: View) -> tuple[str, str]:
        plot = _plot_item(_plot(_widget(view)))
        bottom, left = (
            plot.getAxis(side).label.toPlainText().strip()
            if plot.getAxis(side).label.isVisible()
            else ""
            for side in ("bottom", "left")
        )
        return (left, bottom) if _is_horizontal(view) else (bottom, left)

    def color_legend(self, view: View) -> list[str]:
        legend = _widget(view)
        if not isinstance(legend, QColorLegend):
            legend = cast("_Legended", legend).legend
        assert isinstance(legend, QColorLegend)
        if not legend.isVisible():
            return []
        title = [legend.title.text()] if legend.title.isVisible() else []
        return title + [text for _place, text in legend.bar.marks]

    def slices(self, view: View) -> list[str]:
        chart = _widget(view)
        assert isinstance(chart, QPieChart)
        return chart.area.legend_texts()

    def series_shown(self, view: View) -> list[str]:
        items = _legend_items(_plot(_widget(view)))
        return [_drawn_label(label) for mark, label in items if mark.item.isVisible()]

    async def click_series(self, view: View, name: str) -> None:
        plot = _plot(_widget(view))
        (mark,) = [mark for mark, label in _legend_items(plot) if _drawn_label(label) == name]
        self._click_scene(plot, mark.sceneBoundingRect().center())

    async def click_plot(self, view: View, x: float, y: float) -> None:
        plot = _plot(_widget(view))
        for _ in range(2):
            plot.grab()  # painted, it fits its data, then its axes take the room of their values
            QApplication.processEvents()
        self._click_scene(plot, _view_box(plot).mapViewToScene(_drawn_at(view, x, y)))

    async def zoom_plot(self, view: View, x: tuple[float, float], y: tuple[float, float]) -> None:
        told: list[bool] = []
        widget = _widget(view)
        assert isinstance(widget, (QChart, QHeatmap))
        connection = widget.region_changed.connect(lambda _region: told.append(True))
        _drag(_plot(widget), _drawn_at(view, x[0], y[0]), _drawn_at(view, x[1], y[1]))
        self._qtbot.waitUntil(lambda: told != [])  # it tells its region once the plot settles
        widget.region_changed.disconnect(connection)

    def plot_range(self, view: View) -> tuple[float, float]:
        low, high = _view_box(_plot(_widget(view))).viewRange()[0]
        return float(low), float(high)

    def _click_scene(self, plot: pg.PlotWidget, place: QPointF) -> None:
        self._qtbot.mouseClick(
            plot.viewport(), Qt.MouseButton.LeftButton, pos=plot.mapFromScene(place)
        )


def _is_horizontal(view: View) -> bool:
    return isinstance(view, ChartView) and view.horizontal


def _drawn_at(view: View, x: float, y: float) -> QPointF:
    """Get the point of the plot's view that shows a place given by the values of the axes."""
    if isinstance(view, ChartView):
        # pyqtgraph puts a value at its logarithm, on a logarithmic axis
        if ChartView.is_x_log(view.x, view.categories, view.series):
            x = math.log10(x)
        if view.y.is_log:
            y = math.log10(y)
    return QPointF(y, x) if _is_horizontal(view) else QPointF(x, y)


def _plot(widget: QWidget) -> pg.PlotWidget:
    plot = widget.plot if isinstance(widget, QHeatmap) else widget
    assert isinstance(plot, pg.PlotWidget)
    return plot


def _legend_items(plot: pg.PlotWidget) -> list[tuple[pg.ItemSample, pg.LabelItem]]:
    legend = _plot_item(plot).legend
    assert legend is not None
    return list(legend.items)


def _drawn_label(label: pg.LabelItem) -> str:
    """Get the text that a label of a plot draws, from the HTML that it takes."""
    return str(label.item.toPlainText())
