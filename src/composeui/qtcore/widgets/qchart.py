"""A chart widget over pyqtgraph: fast with long series, zoomed and panned with the mouse."""

from __future__ import annotations

import contextlib
import math
from typing import TYPE_CHECKING, Any, NamedTuple

import numpy as np
import pyqtgraph as pg
from pyqtgraph.graphicsItems.LegendItem import ItemSample
from pyqtgraph.graphicsItems.PlotDataItem import PlotDataset
from qtpy.QtCore import QEvent, QPointF, QRectF, QSize, Qt
from qtpy.QtCore import Signal as QtSignal
from qtpy.QtGui import QAction, QColor, QFont, QPainter, QPalette
from qtpy.QtWidgets import QGraphicsItem, QRubberBand
from typing_extensions import assert_never, override

from composeui.core import chartimage
from composeui.core._chartarea import area_outlines, line_parts, turns_back
from composeui.core.chartcolors import OVERLAID_OPACITY, is_dashed, series_color
from composeui.core.view import (
    Axis,
    BarMode,
    BarSeries,
    ChartRegion,
    ChartView,
    DragMode,
    HistogramSeries,
    LineSeries,
    ScatterSeries,
)
from composeui.qtcore.widgets.qcharttoolbar import TOOLBAR_HEIGHT, QChartToolbar
from composeui.qtcore.widgets.qcurvepoints import (
    dots_in_view,
    is_increasing,
    line_in_view,
    nearest_branch,
    points_near_view,
)
from composeui.qtcore.widgets.qnameaxis import NameAxis
from composeui.qtcore.widgets.qpenstyle import pen_style
from composeui.qtcore.widgets.qplaintext import plain_html
from composeui.qtcore.widgets.qplotbox import QPlotBox

if TYPE_CHECKING:
    from collections.abc import Sequence

    import numpy.typing as npt
    from qtpy.QtGui import QBrush, QMouseEvent, QPen, QResizeEvent
    from qtpy.QtWidgets import QWidget

    from composeui.core.view import AnySeries, ReferenceLine, Series

#: the hover values' rate, per second: a mouse sends far more moves than that
_HOVER_RATE = 30
#: the lightness (of 255) under which a background is dark
_DARK_LIGHTNESS = 128
#: the size a chart asks of its layout, in pixels: pyqtgraph's own, before it is shown
_SIZE_HINT = (600, 480)
#: a scatter's dots, in pixels
_DOT_SIZE = 8
#: the columns that a line is thinned by, per pixel
_COLUMNS_PER_PIXEL = 2

#: how many heights of the view a line's points can be from it, pyqtgraph's own default
_DYNAMIC_RANGE_LIMIT = 1e6
#: the steps of a line that an outline of its area holds at most, as in pyqtgraph's own fill: Qt
#: takes much longer to fill one long outline than many short ones
_AREA_STEPS = 50
#: a line's points alone between two gaps, in pixels: three times its width
_LONE_DOT_SIZE = 6
#: the pixels that a drag moves at most along x, to select no range
_CLICK_SLOP = 3
#: the pixels that each tick of a log axis takes, up a side and along the bottom
_TICK_ROOM = {"vertical": 40, "horizontal": 100}


def _series_dashes(curve: LineSeries, index: int) -> dict[str, Any]:
    """Get the dashes of a line series' pen: its style's, else past the palette, dashed."""
    if curve.style is not None:
        return {"style": pen_style(curve.style)}
    # in the pen's widths, 2 pixels: the web's 6 and 4 pixels. The mark in the legend, 20 pixels
    # wide, holds two dashes: with one, it looks like a line without any
    return {"dash": [3, 2]} if is_dashed(index) else {}


def _format(value: float, unit: str, *, is_whole: bool = False) -> str:
    # a count as it is; else its trailing zeros kept: as many digits wherever the cursor
    # is, as on the web
    text = f"{value:.0f}" if is_whole else f"{value:#.4g}"
    return f"{text} {unit}".rstrip()


def _tabular_font() -> QFont:
    """Get the application's font with digits of one width, where Qt has them (6.7)."""
    font = QFont()
    if hasattr(font, "setFeature") and hasattr(QFont, "Tag"):  # pragma: no branch
        font.setFeature(QFont.Tag("tnum"), 1)
    return font


def _values(bounds: list[float], *, is_log: bool) -> tuple[float, float]:
    """Get the values of a view's range: on a log axis, the view holds their logs."""
    low, high = bounds
    if is_log:
        return float(10**low), float(10**high)
    return float(low), float(high)


def _view_range(bounds: tuple[float, float] | None, *, is_log: bool) -> tuple[float, float] | None:
    """Get the range that a view takes to show the values from `bounds`: on a log axis, logs."""
    if bounds is None or not is_log:
        return bounds
    low, high = bounds
    return math.log10(low), math.log10(high)


class _XExtent(pg.GraphicsObject):  # type: ignore[misc]
    """An x range for the plot's own view to fit, beside its items. It draws nothing.

    That view fits its own items alone. The second view follows its x: without one of these,
    a bar of the second y axis past the others would be cut. Another holds the categories'
    whole slots: a line reaches only their middles, where the first and last names have no room.
    """

    def __init__(self) -> None:
        super().__init__()
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemHasNoContents)
        self._bounds: list[float] | None = None

    def set_bounds(self, bounds: list[float] | None) -> None:
        self._bounds = bounds
        self.informViewBoundsChanged()

    def dataBounds(  # noqa: N802 (pyqtgraph's name)
        self,
        ax: int,
        frac: float = 1.0,
        orthoRange: object = None,  # noqa: N803 (pyqtgraph's name)
    ) -> list[float] | None:
        """Get its bounds along the x axis (0), as pyqtgraph asks an item: none along y."""
        del frac, orthoRange
        return self._bounds if ax == 0 else None

    def boundingRect(self) -> QRectF:  # noqa: N802 (pyqtgraph's name)
        return QRectF()


class _Area(pg.PlotCurveItem):  # type: ignore[misc]
    """The area under a line: the outlines of `area_outlines`, a gap after each."""

    def __init__(self) -> None:
        super().__init__(pen=None)

    @override
    def paint(self, painter: QPainter, *_args: object) -> None:
        # smoothed, two outlines side by side would show the background between them
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, on=False)
        xs, ys = self.getData()
        start = 0
        # each apart: in one path, they take up to fifty times longer to fill
        for end in np.flatnonzero(np.isnan(xs)).tolist():
            painter.fillPath(pg.arrayToQPath(xs[start:end], ys[start:end]), self.opts["brush"])
            start = end + 1


class _Shown(NamedTuple):
    """What the points that a series draws depend on, besides its data."""

    #: dots alone, or a line
    has_dots: bool = False
    #: whether the view fits all the data along x
    is_fitted: bool = True
    #: the x that show, and the columns that a line is thinned to: none to draw all the points
    low: float = 0
    high: float = 0
    columns: int = 0

    @property
    def is_whole(self) -> bool:
        return self.columns == 0


class _Curve(pg.PlotDataItem):  # type: ignore[misc]
    """A series' line or dots, which draws no point that its data doesn't have.

    A long line is thinned to the pixels, again at each zoom; dots never are. Its x bounds take in
    all its points, not only those that it draws at a zoom, so that the view can fit them again.

    A line's points alone between two gaps show as dots too, and each of its parts has its own area.
    """

    def __init__(self) -> None:
        #: a line's points alone, not in its own `scatter`: that one hides at each zoom of a line,
        #: and pyqtgraph 0.14 would fit the y axis to it. Made first: its `__init__` draws
        self._lone_dots = pg.ScatterPlotItem(symbol="o", size=_LONE_DOT_SIZE, pen=None)
        #: the area under a line with gaps or whose x turn back: pyqtgraph 0.13 fills the first in
        #: one piece, over the gaps, and each version fills the second by pieces of 50 points,
        #: each down to 0 from its two ends alone. Also the area on a log y axis, which has no 0
        self._area = _Area()
        #: the points last picked for the view, which pyqtgraph keeps as those it draws, the ones
        #: they were picked from, and what the view was (`_shown`)
        self._picked: PlotDataset | None = None
        self._picked_from: PlotDataset | None = None
        self._picked_for = _Shown()
        #: the x, as drawn, that `_is_ordered` tells the order of
        self._order_of: npt.NDArray[np.float64] | None = None
        self._is_ordered = False
        super().__init__(connect="finite")
        self._lone_dots.setParentItem(self)
        self._area.setParentItem(self)
        self._area.setZValue(-1)  # under the line
        #: the points and whether the x is a log, that `_x_bounds` are for
        self._x_bounds_of: tuple[object, bool] | None = None
        #: the bounds of all the points along x, as drawn: logs on a log axis
        self._x_bounds: list[float] | list[None] = [None, None]

    @override
    def updateItems(self, styleUpdate: bool = True) -> None:
        super().updateItems(styleUpdate)
        self._show_lone_points()
        self._fill_parts()

    def _show_lone_points(self) -> None:
        """Show as dots the parts of a line narrower and lower than a pixel, which it can't show."""
        self._lone_dots.hide()
        # a scatter series has its own dots; a curve without points is hidden
        if self._has_dots or not self.curve.isVisibleTo(self):
            return
        xs, ys = self.curve.getData()
        is_drawn = np.isfinite(xs) & np.isfinite(ys)
        if not is_drawn.any():
            return
        first, _last = line_parts(is_drawn)
        # each part's first point among those drawn, without the gaps
        starts = np.cumsum(is_drawn)[first] - 1
        is_lone = np.ones(len(first), dtype=bool)
        pixel = self.getViewBox().viewPixelSize()
        for values, size in zip((xs[is_drawn], ys[is_drawn]), pixel):
            extent = np.maximum.reduceat(values, starts) - np.minimum.reduceat(values, starts)
            is_lone &= extent <= size
        lone_xs, lone_ys = xs[first[is_lone]], ys[first[is_lone]]
        # those near the x that the view shows: before it is laid out, a long line has all its
        # points, and a dot takes much longer than a point of a line
        low, high = self.getViewBox().viewRange()[0]
        is_near = np.abs(lone_xs - (low + high) / 2) < 2 * (high - low)
        lone_xs, lone_ys = lone_xs[is_near], lone_ys[is_near]
        if len(lone_xs) > 0:
            self._lone_dots.setData(x=lone_xs, y=lone_ys, brush=pg.mkPen(self.opts["pen"]).color())
            self._lone_dots.show()

    def _fill_parts(self) -> None:
        """Fill the area under a line that pyqtgraph can't fill itself, a part at a time."""
        self._area.hide()
        base, brush = self.opts["fillLevel"], self.opts["fillBrush"]
        y_log = self.opts["logMode"][1]
        # pyqtgraph's level is a log there, 0 for the value 1: neither filled to nor shown
        level = None if y_log else base
        if self.curve.opts["fillLevel"] != level:
            self.curve.setFillLevel(level)
        if base is None or brush is None or not self.curve.isVisibleTo(self):
            return
        xs, ys = self.curve.getData()
        if y_log:
            # past the bottom of the view, whose every change along y draws the item again
            low, high = self.getViewBox().viewRange()[1]
            base = low - (high - low)
        elif np.isfinite(xs).all() and np.isfinite(ys).all() and not turns_back(xs):
            return
        area_xs, area_ys = area_outlines(xs, ys, base, longest=_AREA_STEPS)
        self._area.setData(x=area_xs, y=area_ys, brush=brush)
        self._area.show()
        self.curve.setBrush(None)  # its level stays, which the bounds along y take in

    @override
    def _getDisplayDataset(self) -> Any:
        """Get the points to draw: pyqtgraph keeps them until the data or the view changes."""
        shown = self._shown()
        if shown != self._picked_for:
            self._picked_for = shown
            self._datasetDisplay = self._picked_from = None
            # a line's points far above or below a tiny view overflow Qt; far dots aren't painted
            self.opts["dynamicRangeLimit"] = None if shown.has_dots else _DYNAMIC_RANGE_LIMIT
        dataset = super()._getDisplayDataset()
        if dataset is None or dataset is self._picked or shown.is_whole:
            return dataset
        # pyqtgraph gives the picked points back when it limits the same y again
        if self._picked_from is None or not any(
            dataset.x is kept.x and dataset.y is kept.y
            for kept in (self._picked_from, self._picked)
            if kept is not None
        ):
            self._picked_from = dataset
            x, y = dataset.x, dataset.y
            if not shown.is_fitted and self._is_increasing(x):
                x, y = points_near_view(x, y, shown.low, shown.high)
            if shown.has_dots:
                points = dots_in_view(x, y, shown.low, shown.high)
            else:
                points = line_in_view(
                    x,
                    y,
                    shown.low,
                    shown.high,
                    shown.columns,
                    keeps_outside=shown.is_fitted,
                )
            self._picked = PlotDataset(*points)
        self._datasetDisplay = self._picked
        return self._picked

    def _is_increasing(self, x: npt.NDArray[np.float64]) -> bool:
        """Tell whether `x` increases, read once for the same data."""
        if self._order_of is not x:
            self._order_of, self._is_ordered = x, is_increasing(x)
        return self._is_ordered

    @property
    def _has_dots(self) -> bool:
        """Whether the series is drawn as dots alone, not as a line."""
        return self.opts["symbol"] is not None

    def _shown(self) -> _Shown:
        """Get what the points to draw depend on, besides the data."""
        view_box, has_dots = self.getViewBox(), self._has_dots
        # the plot's widget, not a view, until the plot has added the series
        if not isinstance(view_box, pg.ViewBox):
            return _Shown(has_dots=has_dots)
        # a view that fits the data along x is as wide as it, or about to be: every point counts
        # the second y axis' view takes its x from the plot's
        x_view = view_box.linkedView(pg.ViewBox.XAxis) or view_box
        is_fitted = x_view.autoRangeEnabled()[0] is not False
        columns = int(view_box.width() * _COLUMNS_PER_PIXEL)
        if (has_dots and is_fitted) or columns < 1:  # all the dots, or not laid out yet
            return _Shown(has_dots=has_dots, is_fitted=is_fitted)
        low, high = view_box.viewRange()[0]
        # a dot just past the edge shows in part
        reach = _DOT_SIZE / 2 * view_box.viewPixelSize()[0] if has_dots else 0
        return _Shown(has_dots, is_fitted, low - reach, high + reach, columns)

    def set_dot_style(self, *, symbol: str, brush: QBrush, pen: QPen) -> None:
        """Show the points as dots alone, drawn once: each setter of pyqtgraph draws them again."""
        style = {
            "fillLevel": None,
            "fillBrush": None,
            "pen": None,
            "symbol": symbol,
            "symbolSize": _DOT_SIZE,
            "symbolBrush": brush,
            "symbolPen": pen,
        }
        if any(self.opts[name] != value for name, value in style.items()):
            self.opts.update(style)
            self.updateItems()
            if self._dataset is None:
                # pyqtgraph leaves the dots without points as they are, and the legend's mark
                self.scatter.setData(
                    x=[], y=[], symbol=symbol, size=_DOT_SIZE, brush=brush, pen=pen
                )

    @override
    def viewRangeChanged(self, vb: Any = None, ranges: Any = None, changed: Any = None) -> None:
        # pyqtgraph's own draws a line again for its y alone, but dots don't depend on it
        if self._has_dots or changed is None or changed[0]:
            self.fit_points()
        else:
            super().viewRangeChanged(vb, ranges, changed)

    def fit_points(self) -> None:
        """Draw the points again for the x that the view shows, and its width."""
        if self._has_dots and self._shown() == self._picked_for:
            return  # the same dots, slow to draw again when they are many
        self._datasetDisplay = None
        self.updateItems(styleUpdate=False)

    @override
    def dataBounds(
        self,
        ax: int,
        frac: float = 1.0,
        orthoRange: object = None,
    ) -> list[float] | list[None]:
        # pyqtgraph's own bounds along y, which fit the points that a zoomed x shows, and for a
        # part of the data (`frac`, `orthoRange`): its view's menu sets them
        if ax != 0 or frac != 1.0 or orthoRange is not None:
            shown, picked_for = self._shown(), self._picked_for
            if shown[:2] != picked_for[:2]:
                # back from a zoom, the view fits both axes at once: y to all the points too
                self.fit_points()
            return super().dataBounds(ax, frac, orthoRange)  # type: ignore[no-any-return]
        # pyqtgraph makes new points at each `setData`; a view asks again at each paint
        is_log = bool(self.opts["logMode"][0])
        kept = self._x_bounds_of
        if kept is None or kept[0] is not self._dataset or kept[1] != is_log:
            self._x_bounds = _finite_bounds(self.getOriginalDataset()[0], is_log=is_log)
            self._x_bounds_of = (self._dataset, is_log)
        return self._x_bounds


def _finite_bounds(
    values: npt.NDArray[np.float64] | None, *, is_log: bool
) -> list[float] | list[None]:
    """Get the lowest and the highest of the finite `values`, or of their logs."""
    if values is None:
        return [None, None]
    if is_log:
        with np.errstate(divide="ignore", invalid="ignore"):
            values = np.log10(values)
    values = values[np.isfinite(values)]
    if len(values) == 0:
        return [None, None]
    return [float(values.min()), float(values.max())]


class _LegendSample(ItemSample):  # type: ignore[misc]
    """A series' mark in the legend, whose click hides or shows the series of its `key`."""

    def __init__(self, item: pg.PlotDataItem | pg.BarGraphItem, key: str) -> None:
        super().__init__(item)
        self._key = key

    @override
    def mouseClickEvent(self, event: Any) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.getViewWidget().toggle_series(self._key)
        event.accept()


class _Legend(pg.LegendItem):  # type: ignore[misc]
    """A chart's legend, which new values of the same series leave as it is.

    pyqtgraph measures the whole legend at each series added to it: filling it again at each
    refresh took most of the time of a chart of many series.
    """

    #: each series' item, key and name, as the legend was last filled
    _series: Sequence[tuple[pg.PlotDataItem | pg.BarGraphItem, str, str]] = ()
    _is_filling = False

    def show_series(self, series: list[tuple[pg.PlotDataItem | pg.BarGraphItem, str, str]]) -> None:
        """Show each series' item, key and name, in order."""
        # not compared with the marks: a plot takes the mark of an item it removes out of the
        # legend, whose size it then measures wrong
        if series == self._series:
            for sample, _label in self.items:
                sample.update()  # a mark reads its item's style when it is painted
            return
        self._series = series
        self._is_filling = True
        self.clear()
        for item, key, name in series:
            self.addItem(_LegendSample(item, key), plain_html(name))
        self._is_filling = False
        self.updateSize()
        self.layout.activate()  # each mark at its place now, not at the next event

    @override
    def updateSize(self) -> None:
        if not self._is_filling:
            super().updateSize()

    @override
    def setLabelTextColor(self, *args: Any, **kwargs: Any) -> None:
        super().setLabelTextColor(*args, **kwargs)
        for _sample, label in self.items:
            label.setText(label.text)  # pyqtgraph only notes the color, for the next text


class _ChartAxis(NameAxis):
    """An axis of names, or of numbers with round ticks, written as the web writes them.

    pyqtgraph puts the ticks of a log axis at the digits of each power of 10 only, so none
    on a narrow range, and writes small and large numbers as 10⁻⁸.
    """

    @override
    def tickValues(
        self, minVal: float, maxVal: float, size: float
    ) -> list[tuple[Any, list[float]]]:
        if not self.logMode:
            return super().tickValues(minVal, maxVal, size)
        # pyqtgraph keeps a log range within what a float holds, from 1e-307 to 1e308
        ends = 10.0**minVal, 10.0**maxVal
        direction = "vertical" if self.orientation in ("left", "right") else "horizontal"
        ticks = ChartView.number_ticks(*ends, int(size // _TICK_ROOM[direction]), is_log=True)
        return [(None, [math.log10(tick) for tick in ticks])]

    @override
    def tickStrings(
        self, values: list[float], scale: float, spacing: float
    ) -> list[str] | list[str | None]:
        if len(self._names) > 0:
            return super().tickStrings(values, scale, spacing)
        # in the unit that pyqtgraph scaled, such as ms or kHz
        if self.logMode:
            # rounded, as the log and back aren't exact: 9.00000000000001e-8
            numbers = [float(f"{10.0**value:.12g}") * scale for value in values]
            return ChartView.number_texts(numbers, is_log=True)
        # with the end of the range: pyqtgraph asks for the texts of each level of ticks apart,
        # and a level's largest number alone could write one level with powers of 10, not another
        largest = max(abs(end) for end in self.range) * scale
        texts = ChartView.number_texts(
            [*(value * scale for value in values), largest], is_log=False
        )
        return texts[:-1]


class QChart(pg.PlotWidget):  # type: ignore[misc]
    """A chart of series; hovering it shows each series' point nearest the cursor's x.

    Its colors follow the application's palette, changing with it (a dark scheme).
    """

    #: the user asked for the chart's image, from its context menu's Save Image
    save_image_requested = QtSignal()
    #: the user clicked the plot at a point, as the axes' values (not their logs)
    point_clicked = QtSignal(float, float)
    #: the user selected an x range with Shift and a drag, lower value first
    range_selected = QtSignal(float, float)
    #: the user hid (True) or showed the series of a key, from the legend
    series_toggled = QtSignal(str, bool)
    #: the user changed the part shown: the `ChartRegion` now, None for all the data
    region_changed = QtSignal(object)
    #: the user changed what a drag does: the `DragMode` now
    drag_mode_changed = QtSignal(object)
    #: whether `__init__` is done: pyqtgraph's own changes the palette before it is
    _is_built = False
    _anchor: QPointF | None = None
    #: the keys of the series not drawn
    hidden_series: Sequence[str] = ()

    def __init__(self, parent: QWidget | None = None) -> None:
        self._box = QPlotBox()
        axes = {side: _ChartAxis(side) for side in ("left", "bottom", "right")}
        super().__init__(parent, viewBox=self._box, axisItems=axes)
        #: the part shown as the app and the chart last told each other
        self._region: ChartRegion | None = None
        self._band = QRubberBand(QRubberBand.Shape.Rectangle, self.viewport())
        self._series: list[AnySeries] = []
        #: what hovering needs of the series, kept from one move of the mouse to the next
        self._hover_cache: _HoverCache | None = None
        self._categories: list[str] = []
        self._bar_mode = BarMode.GROUPED
        #: whether the bars lie along the bottom axis, which then shows `_y`, and the left
        #: one `_x`, its first category at the top
        self._horizontal = False
        self._x = Axis()
        self._y = Axis()
        self._y2 = Axis()
        #: each series' item, of its kind: a curve (its dots too) or its bars
        self._items: list[pg.PlotDataItem | pg.BarGraphItem] = []
        #: whether each of `_items` is in the second y axis' view
        self._on_y2: list[bool] = []
        self._reference_lines: list[ReferenceLine] = []
        #: each reference line drawn, and whether it is in the second y axis' view
        self._line_items: list[tuple[pg.InfiniteLine, bool]] = []
        plot = self.getPlotItem()
        #: the view of what is on the second y axis, at the plot's x and drawn over the
        #: plot's own series, e.g. a line over bars
        self._view2 = pg.ViewBox()
        self._view2.setZValue(1)
        # the mouse goes to the plot's own view, under it: that one zooms and pans, and
        # this one follows its x, and its y in proportion (see `_follow_y`)
        self._view2.setEnabled(False)
        #: the x that the second view's items reach, which the plot's view fits too
        self._extent2 = _XExtent()
        plot.addItem(self._extent2)
        #: the categories' whole slots
        self._slots_extent = _XExtent()
        plot.addItem(self._slots_extent)
        #: over both views, for the legend: the second view would draw over it
        self._overlay = pg.GraphicsWidget()
        self._overlay.setZValue(2)
        for item in (self._view2, self._overlay):
            plot.scene().addItem(item)
        plot.getAxis("right").linkToView(self._view2)
        self._view2.setXLink(plot)
        plot.getViewBox().sigResized.connect(self._fit_view2)
        #: the plot's own y range, before its last change, which the second view follows
        self._y_range = tuple(plot.getViewBox().viewRange()[1])
        # the axes' bounds first, which `_follow_y` then reads
        plot.getViewBox().sigXRangeChanged.connect(self._keep_x_bounds)
        plot.getViewBox().sigYRangeChanged.connect(self._keep_y_bounds)
        plot.getViewBox().sigYRangeChanged.connect(self._follow_y)
        self._view2.sigYRangeChanged.connect(self._keep_y2_bounds)
        self._box.user_changed.connect(self._tell_region)
        # the corner's button, "A", which shows all the data again
        plot.autoBtn.clicked.connect(self._box.note_user_change)
        self._legend = plot.legend = _Legend(offset=(30, 30))  # as `addLegend` places it
        self._legend.setParentItem(self._overlay)
        # `_Curve` thins and clips what it draws itself; pyqtgraph's own ways move the points
        plot.setContextMenuActionVisible("Downsample", False)  # noqa: FBT003 (pyqtgraph's argument)
        self._show_grid()
        self._add_hover()
        self._add_toolbar()
        #: beside pyqtgraph's own Export, which stays for CSV; only with matplotlib, which
        #: draws the image
        self.save_image_action = QAction(self)
        self.save_image_action.triggered.connect(self.save_image_requested.emit)
        if chartimage.is_available():
            plot.getViewBox().menu.addAction(self.save_image_action)
        self._is_built = True
        self._apply_palette()

    def _add_toolbar(self) -> None:
        """Add the buttons over the plot, which leaves them its top (`show_toolbar`)."""
        self.toolbar = QChartToolbar(self, moves=True, saves=chartimage.is_available())
        self.toolbar.serve(self._box)
        self.toolbar.save_requested.connect(self.save_image_requested.emit)
        self._box.mode_changed.connect(self.drag_mode_changed.emit)
        self.show_toolbar(shown=True)

    def show_toolbar(self, *, shown: bool) -> None:
        self.toolbar.setVisible(shown)
        top = TOOLBAR_HEIGHT if shown else 0
        # 1: pyqtgraph's own margin
        self.getPlotItem().layout.setContentsMargins(1, 1 + top, 1, 1)

    def set_drag_mode(self, mode: DragMode | None) -> None:
        """Set what a drag does; None: pyqtgraph's own, which moves what the chart shows."""
        self._box.set_drag_mode(mode or DragMode.PAN)

    @override
    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self._is_built:
            self.toolbar.setFixedWidth(self.width())

    def _add_hover(self) -> None:
        """Add the values at the cursor and the line under it, which follow the mouse."""
        self._crosshair = pg.InfiniteLine(angle=90, movable=False)
        self._crosshair.setVisible(False)
        self._hover = pg.TextItem(anchor=(0, 1))
        # its values change as the cursor moves, without changing their width
        self._hover.setFont(_tabular_font())
        self._hover.setVisible(False)
        # in the second view, over everything either view draws; it has the plot's x
        for item in (self._crosshair, self._hover):
            self._add(item, z=2, on_y2=True, ignore_bounds=True)
        self.scene().sigMouseClicked.connect(self._on_mouse_clicked)
        self._mouse_proxy = pg.SignalProxy(
            self.scene().sigMouseMoved, rateLimit=_HOVER_RATE, slot=self._on_mouse_moved
        )

    def set_title(self, title: str) -> None:
        self.getPlotItem().setTitle(plain_html(title) or None)

    def set_axis(self, side: str, axis: Axis) -> None:
        """Show `axis` at a `side`, labeled, as a log axis or a linear one.

        At the "bottom" the x, at the "left" the y, and at the "right" the second y, which
        shows only with something on it; horizontal, the x at the left and the y at the
        bottom. pyqtgraph scales the unit, e.g. into ms. An x of categories or bars stays
        linear.
        """
        view_box = self.getPlotItem().getViewBox()
        old = {"bottom": self._x, "left": self._y}.get(side, self._y2)
        if side == "bottom":
            self._x = axis
        elif side == "left":
            self._y = axis
        else:
            self._y2 = axis
        self._label_axes()
        self._draw()
        if (old.minimum, old.maximum) != (axis.minimum, axis.maximum):
            # the app's new bounds, over the user's zoom: the view fits the data again
            view = self._view2 if side == "right" else view_box
            index = 1 if side == "right" else self._view_index(is_x=side == "bottom")
            view.enableAutoRange(axis=index)
            self._keep_bounds(view, index)

    def set_region(self, region: ChartRegion | None) -> None:
        """Show the app's `region`, None for all the data; the second y axis in proportion.

        A range that a log axis can't show is left out.
        """
        self._region = region
        drawn = (region or ChartRegion()).drawn(x_log=self._x_log, y_log=self._y.is_log)
        ranges = [
            _view_range(drawn.x, is_log=self._x_log),
            _view_range(drawn.y, is_log=self._y.is_log),
        ]
        if self._horizontal:
            ranges.reverse()
        # each axis at its fit first, which pyqtgraph leaves to the next drawing: the
        # second y axis' range is in proportion to it
        for box in (self._box, self._view2):
            box.updateAutoRange()
        self._box.show_ranges(ranges)

    def _tell_region(self) -> None:
        """Tell the region that the user changed, if it isn't the one that the app knows."""
        ranges = [self._box.user_range(index) for index in (0, 1)]
        if self._horizontal:
            ranges.reverse()
        # a log axis zoomed out past what a number holds has no region to tell
        with contextlib.suppress(OverflowError, ValueError):
            x, y = (
                None if bounds is None else _values(list(bounds), is_log=is_log)
                for bounds, is_log in zip(ranges, (self._x_log, self._y.is_log))
            )
            region = None if x is None and y is None else ChartRegion(x, y)
            if region != self._region:
                self._region = region
                self.region_changed.emit(region)

    def _view_index(self, *, is_x: bool) -> int:
        """Get the index of the plot's view range that shows the x axis, or the y axis."""
        return 0 if is_x != self._horizontal else 1

    def _label_axes(self) -> None:
        """Label each axis at its side: the x at the bottom, or at the left horizontal."""
        x_side, y_side = ("left", "bottom") if self._horizontal else ("bottom", "left")
        for side, axis in ((x_side, self._x), (y_side, self._y), ("right", self._y2)):
            self._label_axis(side, axis)

    def _label_axis(self, side: str, axis: Axis) -> None:
        title, unit = plain_html(axis.title), plain_html(axis.unit)
        self.getPlotItem().setLabel(side, title or None, units=unit or None)

    def _keep_x_bounds(self, view_box: pg.ViewBox, _x_range: tuple[float, float]) -> None:
        self._keep_bounds(view_box, 0)

    def _keep_y_bounds(self, view_box: pg.ViewBox, _y_range: tuple[float, float]) -> None:
        self._keep_bounds(view_box, 1)

    def _keep_y2_bounds(self, view_box: pg.ViewBox, _y_range: tuple[float, float]) -> None:
        self._keep_bounds(view_box, 1)

    def _keep_bounds(self, view_box: pg.ViewBox, index: int) -> None:
        """Give a view that fits its data its axis' bounds: pyqtgraph fits the data alone.

        Not once the user zoomed, which stops it fitting: back out, it fits them again. An
        x axis of categories has no bounds.
        """
        if view_box is not self._view2 and index == self._view_index(is_x=True):
            axis, is_log = self._x, self._x_log
            if len(self._categories) > 0:
                return
        elif view_box is self._view2:
            axis, is_log = self._y2, self._y2.is_log
        else:
            axis, is_log = self._y, self._y.is_log
        if not axis.has_bounds or view_box.autoRangeEnabled()[index] is False:
            return
        shown = view_box.viewRange()[index]
        low, high = (10**value for value in shown) if is_log else shown
        bounded = axis.bounded(low, high)
        target = [math.log10(value) for value in bounded] if is_log else list(bounded)
        if not np.allclose(target, shown):
            # still fitting the data: a change of the data fits it again
            view_box.setRange(
                **{"xRange" if index == 0 else "yRange": target},
                padding=0,
                disableAutoRange=False,
            )

    def _follow_y(self, view_box: pg.ViewBox, _y_range: tuple[float, float]) -> None:
        """Zoom and pan the second y axis as the user does the first, in proportion.

        The two axes then show the same part of the plot. While the first fits its data,
        e.g. once the user double clicks, the second fits its own. The view's range, not
        the signal's: `_keep_bounds` may have bounded it since.
        """
        (low, high), self._y_range = self._y_range, tuple(view_box.viewRange()[1])
        y_range = self._y_range
        if view_box.autoRangeEnabled()[1] is not False:
            self._view2.enableAutoRange(y=True)
            return
        # pyqtgraph never gives a view an empty range
        low2, high2 = self._view2.viewRange()[1]
        scale = (high2 - low2) / (high - low)
        self._view2.setYRange(
            low2 + (y_range[0] - low) * scale, low2 + (y_range[1] - low) * scale, padding=0
        )

    def _fit_view2(self) -> None:
        """Keep the second y axis' view over the plot's own, as the plot is laid out."""
        view_box = self.getPlotItem().getViewBox()
        for item in (self._view2, self._overlay):
            item.setGeometry(view_box.sceneBoundingRect())
        self._view2.linkedViewChanged(view_box, self._view2.XAxis)
        for item in self._items:
            if isinstance(item, _Curve):
                item.fit_points()  # a line's points are thinned to the pixels

    def _holder(self, *, on_y2: bool) -> pg.PlotItem | pg.ViewBox:
        """Get what holds the items of a y axis: the plot, or the second y axis' view."""
        return self._view2 if on_y2 else self.getPlotItem()

    def _is_log(self, *, on_y2: bool) -> bool:
        return self._y2.is_log if on_y2 else self._y.is_log

    @property
    def _x_log(self) -> bool:
        return ChartView.is_x_log(self._x, self._categories, self._series)

    def set_horizontal(self, *, horizontal: bool) -> None:
        """Lie the bars along the bottom axis, the categories down the left one, or stand them."""
        if horizontal == self._horizontal:
            return
        self._horizontal = horizontal
        # the first category at the top
        self.getPlotItem().getViewBox().invertY(horizontal)
        # at the plot's own y, which the second view doesn't share, while it marks a y
        self._holder(on_y2=not horizontal).removeItem(self._crosshair)
        self._add(self._crosshair, z=2, on_y2=not horizontal, ignore_bounds=True)
        self._crosshair.setAngle(0 if horizontal else 90)
        self._label_axes()
        self._draw()
        # each range now shows the other axis: the view fits the data again, and the
        # values shown were at a place that no longer means the same
        self.getPlotItem().getViewBox().enableAutoRange()
        self._hover.setVisible(False)
        self._crosshair.setVisible(False)

    def set_bar_mode(self, bar_mode: BarMode) -> None:
        """Place the bars at an x beside each other, or stacked."""
        self._bar_mode = bar_mode
        self._draw()

    def set_categories(self, categories: list[str]) -> None:
        """Show the categories on the x axis, each at its index."""
        self._categories = categories
        self._draw()

    def set_series(self, series: list[AnySeries]) -> None:
        """Show `series`, reusing the items drawn: the zoom stays where the user put it."""
        self._series = series
        self._draw()
        self._hover.setVisible(False)
        self._crosshair.setVisible(False)

    def set_hidden_series(self, keys: list[str]) -> None:
        """Hide the series of these keys, and show the others, in the ranges that fit them."""
        self.hidden_series = keys
        # not drawn again: the legend, whose mark the user clicked, stays
        self._show_series()
        self._extent2.set_bounds(self._view2.childrenBounds()[0])
        for sample, _label in self._legend.items:
            sample.update()
        self._hover.setVisible(False)
        self._crosshair.setVisible(False)

    def toggle_series(self, key: str) -> None:
        """Hide or show the series of `key`, as a click in the legend does."""
        is_hidden = key not in self.hidden_series
        kept = [hidden for hidden in self.hidden_series if hidden != key]
        self.set_hidden_series([*kept, key] if is_hidden else kept)
        self.series_toggled.emit(key, is_hidden)

    def _show_series(self) -> None:
        """Show each series' item unless its key is hidden: an item is reused by its place."""
        for item, curve in zip(self._items, self._series):
            item.setVisible(curve.key not in self.hidden_series)

    def set_reference_lines(self, lines: list[ReferenceLine]) -> None:
        """Draw lines at values, each in its style, labeled beside itself."""
        self._reference_lines = lines
        self._draw()

    def _show_grid(self) -> None:
        plot = self.getPlotItem()
        plot.showGrid(x=True, y=True, alpha=0.15)
        # each axis, a new one too: `showGrid` changes only what its menu's boxes don't hold
        plot.updateGrid()
        plot.getAxis("right").setGrid(False)  # the left axis' lines alone

    def _fit_bottom_axis(self) -> None:
        """Give a time axis pyqtgraph's dates, in UTC as they were given; numbers else."""
        plot = self.getPlotItem()
        is_time = ChartView.is_x_time(self._x, self._categories)
        if isinstance(plot.getAxis("bottom"), pg.DateAxisItem) == is_time:
            return
        plot.setAxisItems(
            {"bottom": pg.DateAxisItem(utcOffset=0) if is_time else _ChartAxis("bottom")}
        )
        # the new axis has none of the old one's settings
        self._label_axis("bottom", self._x)
        self._show_grid()
        self._apply_palette()

    def _draw(self) -> None:
        """Draw each series as its kind, on its y axis, and their legend."""
        self._hover_cache = None
        self._fit_bottom_axis()
        plot = self.getPlotItem()
        plot.showAxis("right", ChartView.has_y2(self._series, self._reference_lines))
        for index, curve in enumerate(self._series):
            is_bars = curve.is_bars
            if index < len(self._items):
                is_same_kind = isinstance(self._items[index], pg.BarGraphItem) == is_bars
                if is_same_kind and self._on_y2[index] == curve.on_y2:
                    continue  # reused: the zoom stays where the user put it
                self._holder(on_y2=self._on_y2[index]).removeItem(self._items[index])
            self._items[index : index + 1] = [self._make_item(is_bars=is_bars, on_y2=curve.on_y2)]
            self._on_y2[index : index + 1] = [curve.on_y2]
        while len(self._items) > len(self._series):
            self._holder(on_y2=self._on_y2.pop()).removeItem(self._items.pop())
        x_log = self._x_log
        # the curves draw their log themselves; the bars are given theirs (see `_apply_styles`)
        if self._horizontal:
            plot.setLogMode(x=self._y.is_log, y=False)
        else:
            plot.setLogMode(x=x_log, y=self._y.is_log)
        # the plot gave its right axis the left one's scale
        plot.getAxis("right").setLogMode(self._y2.is_log)
        for item, curve in zip(self._items, self._series):
            if isinstance(item, pg.BarGraphItem):
                continue  # drawn with their styles (see `_apply_styles`)
            y_log = self._is_log(on_y2=curve.on_y2)
            x, y = ChartView.drawn_points(curve, x_log=x_log, y_log=y_log)
            if self._is_step(curve):
                x, y = ChartView.step_points(x, y)
            # the plot tells its own items their log; the second view's are told here
            item.setLogMode(x_log, y_log)
            ys = np.array(y, dtype=float)
            ys[~np.isfinite(ys)] = np.nan  # an infinite y is a gap too
            item.setData(np.asarray(x, dtype=float), ys)
            item.opts["name"] = curve.name
        self._name_categories()
        self._show_series()
        self._draw_reference_lines(x_log=x_log)
        self._apply_styles()
        self._extent2.set_bounds(self._view2.childrenBounds()[0])

    def _name_categories(self) -> None:
        """Name the categories along the x axis (the left side when horizontal), each in a slot."""
        x_side = "left" if self._horizontal else "bottom"
        for side in ("left", "bottom"):
            axis = self.getPlotItem().getAxis(side)
            if isinstance(axis, NameAxis):  # not an axis of dates, which has no categories
                axis.set_names(self._categories if side == x_side else [])
        # not horizontal: the view's x is then the bars' values
        has_slots = len(self._categories) > 0 and not self._horizontal
        self._slots_extent.set_bounds([-0.5, len(self._categories) - 0.5] if has_slots else None)

    def _draw_reference_lines(self, *, x_log: bool) -> None:
        """Draw the reference lines afresh: a log axis takes their logs, as pyqtgraph doesn't."""
        for item, on_y2 in self._line_items:
            self._holder(on_y2=on_y2).removeItem(item)
        self._line_items = []
        for line in self._drawn_lines():
            is_log = x_log if line.vertical else self._is_log(on_y2=line.is_on_y2)
            # at an x: across the plot's x, or horizontal its y
            is_upright = line.vertical != self._horizontal
            item = pg.InfiniteLine(
                pos=math.log10(line.value) if is_log else line.value,
                angle=90 if is_upright else 0,
                movable=False,
                # the label is a format of the line's value: braces of its own are text
                label=line.label.replace("{", "{{").replace("}", "}}"),
                # a horizontal one's at its right end, over it; a vertical one's at its
                # top, left of it (now, after the data): near the start of a y inverted
                labelOpts={
                    "position": 0.02 if is_upright and self._horizontal else 0.98,
                    "anchors": [(1, 0), (1, 0)] if is_upright else [(1, 1), (1, 1)],
                },
            )
            self._add(item, z=1, on_y2=line.is_on_y2)  # over the series
            self._line_items.append((item, line.is_on_y2))

    def _drawn_lines(self) -> list[ReferenceLine]:
        return ChartView.drawn_lines(
            self._reference_lines,
            x_log=self._x_log,
            y_log=self._y.is_log,
            y2_log=self._y2.is_log,
        )

    def _make_item(self, *, is_bars: bool, on_y2: bool) -> pg.PlotDataItem | pg.BarGraphItem:
        item = pg.BarGraphItem(x0=[], height=[], width=1) if is_bars else _Curve()
        self._add(item, z=-1 if is_bars else 0, on_y2=on_y2)  # the bars under the lines and dots
        return item

    def _add(
        self, item: pg.GraphicsObject, *, z: float, on_y2: bool, ignore_bounds: bool = False
    ) -> None:
        """Add `item` to the view of a y axis, stacked at `z` among that view's items.

        Set after: a view raises an item stacked under itself, as the second one is.
        """
        self._holder(on_y2=on_y2).addItem(item, ignoreBounds=ignore_bounds)
        item.setZValue(z)

    def shown_range(self) -> tuple[tuple[float, float], tuple[float, float]]:
        """Get the x and y ranges the chart shows, e.g. zoomed into; not their logs."""
        x_range, y_range = self.getPlotItem().getViewBox().viewRange()
        if self._horizontal:
            # the x down the left side, the y along the bottom
            x_range, y_range = y_range, x_range
        return _values(x_range, is_log=self._x_log), _values(y_range, is_log=self._y.is_log)

    def shown_y2_range(self) -> tuple[float, float] | None:
        """Get the range the second y axis shows, not its logs; None while it doesn't show."""
        if not ChartView.has_y2(self._series, self._reference_lines):
            return None
        return _values(self._view2.viewRange()[1], is_log=self._y2.is_log)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        # not its scene's, which follows its own size: a height it was given once would stay
        return QSize(*_SIZE_HINT)

    def legend_names(self) -> list[str]:
        return [label.item.toPlainText() for _sample, label in self._legend.items]

    def hover_text(self) -> str:
        """Get the values the hover shows, empty while the cursor is off the chart."""
        return str(self._hover.toPlainText()) if self._hover.isVisible() else ""

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 (Qt's name)
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and self._is_built:
            self._apply_palette()

    def _is_dark(self) -> bool:
        return bool(self.palette().color(QPalette.ColorRole.Window).lightness() < _DARK_LIGHTNESS)

    def _apply_palette(self) -> None:
        palette = self.palette()
        background = palette.color(QPalette.ColorRole.Window)
        text = palette.color(QPalette.ColorRole.WindowText)
        self.setBackground(background)
        plot = self.getPlotItem()
        for name in ("bottom", "left", "right"):
            axis = plot.getAxis(name)
            axis.setPen(text)
            axis.setTextPen(text)
        plot.titleLabel.setText(plot.titleLabel.text, color=text)
        self._legend.setLabelTextColor(text)
        # over the data, so its names stay readable over a curve or a bar
        legend_background = QColor(background)
        legend_background.setAlpha(200)
        self._legend.setBrush(legend_background)
        self._hover.setColor(text)
        crosshair = QColor(text)
        crosshair.setAlpha(120)
        self._crosshair.setPen(pg.mkPen(crosshair))
        self._apply_styles()

    @staticmethod
    def _across(
        curve: Series,
        xs: npt.NDArray[np.float64],
        slots: dict[int, tuple[float, float]],
        index: int,
        *,
        is_log: bool,
    ) -> tuple[npt.NDArray[np.float64], float | npt.NDArray[np.float64]]:
        """Get where the bars of `curve` start across the x axis, at its `xs`, and their width.

        A histogram's across each bin, from where it starts to where it ends; a bar series'
        across its slot in the group at each x (`ChartView.bar_slots`), by its `index`.
        """
        if isinstance(curve, HistogramSeries):
            ends = np.asarray(ChartView.bin_ends(curve, y_log=is_log), dtype=float)
            return xs, ends - xs
        offset, width = slots[index]
        return xs + offset - width / 2, width

    def _apply_styles(self) -> None:
        is_dark = self._is_dark()
        background = self.palette().color(QPalette.ColorRole.Window)
        all_bars = {
            index: ChartView.bars_of(curve, self._categories, y_log=self._is_log(on_y2=curve.on_y2))
            for index, curve in enumerate(self._series)
            if curve.is_bars
        }
        slots = ChartView.bar_slots(self._series, self._categories, self._bar_mode)
        stacks = (
            ChartView.stack_bases(self._series, self._categories)
            if self._bar_mode is BarMode.STACKED
            else {}
        )
        overlaid = ChartView.overlaid(self._series, self._bar_mode)
        for index, (item, curve) in enumerate(zip(self._items, self._series)):
            color = curve.color or series_color(index, is_dark=is_dark)
            if isinstance(curve, (BarSeries, HistogramSeries)):
                is_log = self._is_log(on_y2=curve.on_y2)
                drawn = [
                    height
                    for other, (_xs, heights) in all_bars.items()
                    if self._series[other].on_y2 == curve.on_y2
                    for height in heights
                ]
                # on a log axis, the bars rise from the power of 10 under the lowest of its
                base = ChartView.log_base(drawn) if is_log else 0
                xs, heights = (np.asarray(values, dtype=float) for values in all_bars[index])
                tops = np.log10(heights) if is_log else heights
                # each bar's own start when stacked, else the one of them all
                starts: float | npt.NDArray[np.float64] = base
                if index in stacks:  # on the values before it: never on a log axis
                    starts = np.asarray(stacks[index], dtype=float)
                    tops = starts + heights
                lefts, width = self._across(curve, xs, slots, index, is_log=is_log)
                # from its start to its top
                across = {"x0": lefts, "width": width}
                along = {"y0": starts, "height": tops - starts}
                if self._horizontal:
                    across = {"y0": lefts, "height": width}
                    along = {"x0": along["y0"], "width": along["height"]}
                brush = QColor(color)
                if index in overlaid:
                    brush.setAlphaF(OVERLAID_OPACITY)
                item.setOpts(
                    **across,
                    **along,
                    brush=brush,
                    # a line of the background between neighbouring bars
                    pen=pg.mkPen(background, width=1),
                    name=curve.name,
                )
                continue
            if isinstance(curve, ScatterSeries):
                item.set_dot_style(
                    # past the palette, around again as triangles
                    symbol="t" if is_dashed(index) else "o",
                    brush=pg.mkBrush(color),
                    # a ring of the background: overlapping dots stay apart
                    pen=pg.mkPen(background, width=1),
                )
            elif isinstance(curve, LineSeries):
                # filled down to 0, e.g. a shape
                item.setFillLevel(0 if curve.fill else None)
                item.setBrush((curve.fill_color or color) if curve.fill else None)
                item.setSymbol(None)
                item.setPen(pg.mkPen(color, width=2, **_series_dashes(curve, index)))
            else:
                assert_never(curve)
        text = self.palette().color(QPalette.ColorRole.WindowText)
        for (item, _on_y2), line in zip(self._line_items, self._drawn_lines()):
            ink = QColor(line.color) if line.color is not None else text
            item.setPen(pg.mkPen(ink, width=1.5, style=pen_style(line.style)))
            item.label.setColor(ink)
        self._legend.show_series(
            [(item, curve.key, curve.name) for item, curve in zip(self._items, self._series)]
        )

    @override
    def mousePressEvent(self, event: QMouseEvent) -> None:
        # a release that never came, taken by a dialog or a menu, ends the last drag
        self._cancel_selection()
        if event.button() == Qt.MouseButton.LeftButton and (
            event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        ):
            anchor = self.mapToScene(event.pos())
            if self.getPlotItem().getViewBox().sceneBoundingRect().contains(anchor):
                self._anchor = anchor
                return
        super().mousePressEvent(event)

    @override
    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._anchor is not None and not (event.buttons() & Qt.MouseButton.LeftButton):
            self._cancel_selection()  # released where the chart didn't see it
        if self._anchor is None:
            super().mouseMoveEvent(event)
            return
        bounds = self._selection(self._anchor, self.mapToScene(event.pos()))
        self._band.setGeometry(self.mapFromScene(bounds).boundingRect())
        self._band.show()

    def _cancel_selection(self) -> None:
        if self._anchor is not None:
            self._anchor = None
            self._band.hide()

    def _selection(self, start: QPointF, end: QPointF) -> QRectF:
        plot = self.getPlotItem().getViewBox().sceneBoundingRect()
        band = QRectF(start, end).normalized()
        if self._horizontal:
            band.setLeft(plot.left())
            band.setRight(plot.right())
        else:
            band.setTop(plot.top())
            band.setBottom(plot.bottom())
        return band.intersected(plot)

    @override
    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._anchor is None or event.button() != Qt.MouseButton.LeftButton:
            super().mouseReleaseEvent(event)
            return
        bounds = self._selection(self._anchor, self.mapToScene(event.pos()))
        self._cancel_selection()
        if (bounds.height() if self._horizontal else bounds.width()) <= _CLICK_SLOP:
            return
        box = self.getPlotItem().getViewBox()
        points = [box.mapSceneToView(p) for p in (bounds.topLeft(), bounds.bottomRight())]
        values = sorted(p.y() if self._horizontal else p.x() for p in points)
        self.range_selected.emit(*_values(values, is_log=self._x_log))

    def _on_mouse_clicked(self, event: Any) -> None:
        if event.button() != Qt.MouseButton.LeftButton or event.double():
            return  # the right button opens the context menu
        if self._legend.sceneBoundingRect().contains(event.scenePos()):
            return  # on the legend, which lies over the plot
        self.click(event.scenePos())

    def click(self, scene_position: QPointF) -> None:
        """Emit `point_clicked` for a click at `scene_position`, if it is on the plot."""
        view_box = self.getPlotItem().getViewBox()
        if not view_box.sceneBoundingRect().contains(scene_position):
            return
        position = view_box.mapSceneToView(scene_position)
        x, y = position.x(), position.y()
        if self._horizontal:
            x, y = y, x
        # the view's values are their logs on a log axis
        if self._x_log:
            x = 10**x
        if self._y.is_log:
            y = 10**y
        self.point_clicked.emit(float(x), float(y))

    def _on_mouse_moved(self, event: tuple[Any, ...]) -> None:
        self.show_hover(event[0])

    def show_hover(self, scene_position: QPointF) -> None:
        """Show the values nearest `scene_position`'s x, or hide them off the plot."""
        view_box = self.getPlotItem().vb
        if not view_box.sceneBoundingRect().contains(scene_position) or len(self._series) == 0:
            self._hover.setVisible(False)
            self._crosshair.setVisible(False)
            return
        position = view_box.mapSceneToView(scene_position)
        # horizontal, the x is down the left side
        x = position.y() if self._horizontal else position.x()
        # in the second view's values, for the series on it
        position2 = self._view2.mapSceneToView(scene_position)
        across, across2 = (
            (position.x(), position2.x()) if self._horizontal else (position.y(), position2.y())
        )
        # the view's x is its log on a log axis
        lines = self._hover_lines(10**x if self._x_log else x, across, across2)
        if len(lines) == 0:  # past the categories
            self._hover.setVisible(False)
            self._crosshair.setVisible(False)
            return
        self._crosshair.setPos(x)
        self._crosshair.setVisible(True)
        self._hover.setText("\n".join(lines))
        # in the second view's values, where it is drawn
        self._hover.setPos(position2)
        self._hover.setVisible(True)

    def _hover_state(self) -> _HoverCache:
        """Get what hovering needs of the series, made once for each drawing.

        The mouse moves many times between two drawings: each move only looks up its x.
        """
        if self._hover_cache is None:
            series = []
            stacks = (
                ChartView.stack_bases(self._series, self._categories)
                if self._bar_mode is BarMode.STACKED
                else {}
            )
            for index, curve in enumerate(self._series):
                y_log = self._is_log(on_y2=curve.on_y2)
                points = (
                    ChartView.bars_of(curve, self._categories, y_log=y_log)
                    if isinstance(curve, BarSeries)
                    else ChartView.drawn_points(curve, x_log=self._x_log, y_log=y_log)
                )
                xs = np.asarray(points[0], dtype=float)
                ys = np.asarray(points[1], dtype=float)
                drawn = np.isfinite(xs) & np.isfinite(ys)
                # a histogram's hover reads its bins, not these points
                is_stacked = isinstance(curve, BarSeries) and index in stacks
                bases = np.asarray(stacks[index], dtype=float)[drawn] if is_stacked else None
                path = None
                if isinstance(curve, LineSeries) and (np.diff(xs[np.isfinite(xs)]) < 0).any():
                    path = (
                        np.log10(xs) if self._x_log else xs,
                        np.log10(ys) if y_log else ys,
                    )
                series.append(
                    _HoverSeries(
                        points, xs[drawn], ys[drawn], bases, path, ChartView.is_whole(curve.y)
                    )
                )
            self._hover_cache = _HoverCache(
                series,
                # as precise as the series' own times
                ChartView.time_format(x for curve in self._series for x in curve.x)
                if ChartView.is_x_time(self._x, self._categories)
                else None,
                # a bar is hovered across its group's room
                ChartView.bar_step(self._series, self._categories) / 2,
            )
        return self._hover_cache

    def _hover_lines(self, x: float, y1: float, y2: float) -> list[str]:
        """Get what the hover shows at `x`: where it is, then each series' value there.

        Of a series' points at the same x, or of the times that a line passes it, the
        nearest to the cursor along its y axis: `y1`, or `y2` on the second one, as the view places
        them, a log on a log axis.
        """
        hover = self._hover_state()
        if len(self._categories) > 0:
            category = round(x)
            if not 0 <= category < len(self._categories):
                return []
            lines = [self._categories[category]]
        else:
            bins = [
                found
                for curve in self._series
                if isinstance(curve, HistogramSeries)
                and curve.key not in self.hidden_series
                and (found := ChartView.bin_at(curve, x)) is not None
            ]
            # the interval of the first histogram's bin there, else the x
            values = [bins[0][0], bins[0][1]] if len(bins) > 0 else [x]
            if hover.time_format is not None:
                texts = [ChartView.time_text(value, hover.time_format) for value in values]
            else:
                # the unit after the last value alone
                texts = [_format(value, "") for value in values[:-1]]
                texts.append(_format(values[-1], self._x.unit))
            # an en dash between the ends of a bin
            lines = [" \u2013 ".join(texts)]
        for curve, drawn in zip(self._series, hover.series):
            if curve.key in self.hidden_series:
                continue
            y: float | None
            if isinstance(curve, HistogramSeries):
                found = ChartView.bin_at(curve, x)
                y_log = self._is_log(on_y2=curve.on_y2)
                y = None if found is None or (y_log and not found[2] > 0) else found[2]
            elif isinstance(curve, BarSeries):
                point = self._nearest(curve, drawn, x, y2 if curve.on_y2 else y1)
                y = None if point is None or abs(point[0] - x) > hover.reach else point[1]
            else:
                y = self._point_value(curve, drawn, x, y2 if curve.on_y2 else y1)
            if y is not None:
                # in its own y axis' unit
                unit = self._y2.unit if curve.on_y2 else self._y.unit
                value = _format(y, unit, is_whole=drawn.is_whole)
                lines.append(f"{curve.name}: {value}")
        return lines

    def _point_value(self, curve: Series, drawn: _HoverSeries, x: float, y: float) -> float | None:
        """Get the value that a line or dots show at `x`, the nearest to `y`; None without any."""
        if drawn.path is not None:
            place = math.log10(x) if self._x_log else x
            at = nearest_branch(*drawn.path, place, y, holds=self._is_step(curve))
            return None if at is None else drawn.points[1][at]
        if self._is_step(curve):
            # the value held there, rather than the next point's
            held = ChartView.held_value(*drawn.points, x)
            return None if held is None or math.isnan(held) else held
        point = self._nearest(curve, drawn, x, y)
        return None if point is None else point[1]

    def _nearest(
        self, curve: Series, drawn: _HoverSeries, x: float, y: float
    ) -> tuple[float, float] | None:
        """Get the drawn point with the x nearest `x`, then the y nearest `y`; None without any.

        A stacked bar is as near as its nearest part, from its base.
        """
        if len(drawn.xs) == 0:
            return None
        nearest_x = drawn.xs[np.argmin(np.abs(drawn.xs - x))]
        is_at = drawn.xs == nearest_x
        ys = drawn.ys[is_at]
        if drawn.bases is not None:
            starts = drawn.bases[is_at]
            ends = starts + ys
            away = np.maximum(np.minimum(starts, ends) - y, y - np.maximum(starts, ends))
            return float(nearest_x), float(ys[np.argmin(np.maximum(away, 0))])
        places = np.log10(ys) if self._is_log(on_y2=curve.on_y2) else ys
        return float(nearest_x), float(ys[np.argmin(np.abs(places - y))])

    def _is_step(self, curve: Series) -> bool:
        """Tell whether `curve` is drawn in steps: a line's points only, not dots."""
        return isinstance(curve, LineSeries) and curve.step


class _HoverSeries(NamedTuple):
    """What hovering needs of a series."""

    #: its points as drawn, gaps included: a step line holds each value up to the next x
    points: tuple[list[float], list[float]]
    #: the x and y of the points drawn, without the gaps: the nearest one is among them
    xs: np.ndarray[Any, np.dtype[np.float64]]
    ys: np.ndarray[Any, np.dtype[np.float64]]
    #: where each of its bars starts in a stack; None out of a stack
    bases: np.ndarray[Any, np.dtype[np.float64]] | None
    #: the x and y of a line whose x decrease somewhere, gaps included, as the view places them;
    #: None of another series
    path: tuple[np.ndarray[Any, np.dtype[np.float64]], np.ndarray[Any, np.dtype[np.float64]]] | None
    #: whether its values are whole numbers, shown without decimals
    is_whole: bool


class _HoverCache(NamedTuple):
    """What hovering needs of a chart, until it draws again."""

    series: list[_HoverSeries]
    #: how precisely a time axis shows the x, None on another axis
    time_format: str | None
    #: how far from a bar's x the bar is hovered
    reach: float
