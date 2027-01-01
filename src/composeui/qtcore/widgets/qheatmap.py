"""A heatmap over pyqtgraph: its cells, zoomed and panned with the mouse, its legend under it."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import attrs
import numpy as np
import pyqtgraph as pg
from qtpy.QtCore import QEvent, QPointF, QRectF, QSize, Qt
from qtpy.QtCore import Signal as QtSignal
from qtpy.QtGui import QAction, QColor, QImage, QPainter, QPalette
from qtpy.QtWidgets import QVBoxLayout, QWidget
from typing_extensions import override

from composeui.core import chartimage
from composeui.core.colorscale import ColorScale
from composeui.core.view import Axis, ChartRegion, DragMode, HeatmapGrid, HeatmapView
from composeui.qtcore.widgets.qchart import _tabular_font
from composeui.qtcore.widgets.qcharttoolbar import QChartToolbar
from composeui.qtcore.widgets.qcolorlegend import QColorLegend
from composeui.qtcore.widgets.qnameaxis import NameAxis
from composeui.qtcore.widgets.qplaintext import plain_html
from composeui.qtcore.widgets.qplotbox import QPlotBox

if TYPE_CHECKING:
    from numpy.typing import NDArray
    from qtpy.QtGui import QTransform
    from qtpy.QtWidgets import QStyleOptionGraphicsItem

#: the hover's rate, per second: a mouse sends far more moves than that
_HOVER_RATE = 30
#: the size a heatmap asks of its layout, in pixels, its legend's included
_SIZE_HINT = (600, 480)
#: the room around a value written in its cell, in pixels
_TEXT_MARGIN = 2


@attrs.frozen
class _Writing:
    """How the cells write their values."""

    value_format: str
    #: None: black or white, which reads on each cell
    color: str | None


class _Cells(pg.GraphicsObject):  # type: ignore[misc]
    """The cells of a grid, each a rectangle of its color, its value written in it if it fits.

    Painted as one image, which takes as long for many cells as for a few. It is made again at
    each paint, a color per pixel of the screen: a grid's own pixels, scaled by Qt, would place
    cells of uneven sizes wrong. No image is kept between paints: only each cell's color.
    """

    def __init__(self) -> None:
        super().__init__()
        self._grid = HeatmapGrid()
        self._colors: list[list[str | None]] = []
        self._writing: _Writing | None = None
        self._columns: NDArray[np.float64] = np.empty(0)
        self._rows: NDArray[np.float64] = np.empty(0)
        #: the colors as an image's pixels, by row; 0, see-through, for an empty cell
        self._pixels: NDArray[np.uint32] = np.empty((0, 0), dtype=np.uint32)

    def set_writing(self, writing: _Writing | None) -> None:
        """Write the cells' values as `writing` says; None: not."""
        self._writing = writing
        self.update()

    def set_cells(self, grid: HeatmapGrid, colors: list[list[str | None]]) -> None:
        """Show `grid`'s cells in `colors`."""
        self.prepareGeometryChange()
        self._grid, self._colors = grid, colors
        self._columns = np.array(grid.column_edges(), dtype=float)
        self._rows = np.array(grid.row_edges(), dtype=float)
        self._pixels = np.array(
            [
                [0 if color is None else 0xFF000000 | int(color[1:], 16) for color in row]
                for row in colors
            ],
            dtype=np.uint32,
        )
        self.informViewBoundsChanged()
        self.update()

    def boundingRect(self) -> QRectF:  # noqa: N802 (Qt's name)
        if len(self._columns) == 0 or len(self._rows) == 0:
            return QRectF()
        left, right, bottom, top = (
            self._columns[0],
            self._columns[-1],
            self._rows[0],
            self._rows[-1],
        )
        return QRectF(left, bottom, right - left, top - bottom)

    def paint(
        self, painter: QPainter, _option: QStyleOptionGraphicsItem, _widget: QWidget | None = None
    ) -> None:
        if len(self._columns) == 0 or len(self._rows) == 0:
            return
        view, to_device = painter.transform(), painter.deviceTransform()
        # in the widget's pixels from here: a value's text keeps its size at any zoom
        painter.resetTransform()
        # the widget's pixels to the screen's, which can be smaller, e.g. at a scale of 150%
        screen = painter.deviceTransform()
        # pyqtgraph's SVG export paints each item alone, without a clip or a size
        painted = screen.mapRect(
            painter.clipBoundingRect() if painter.hasClipping() else view.mapRect(self.viewRect())
        ).toAlignedRect()
        left, columns = _cells_shown(
            self._columns,
            to_device.m11(),
            to_device.dx(),
            start=painted.left(),
            stop=painted.right() + 1,
        )
        top, rows = _cells_shown(
            self._rows,
            to_device.m22(),
            to_device.dy(),
            start=painted.top(),
            stop=painted.bottom() + 1,
        )
        if len(columns) == 0 or len(rows) == 0:
            return
        first_row = min(rows[0], rows[-1])
        shown_rows = self._pixels[first_row : max(rows[0], rows[-1]) + 1]
        # the rows last: `take` copies each one whole
        pixels = np.take(np.take(shown_rows, columns, axis=1), rows - first_row, axis=0)
        image = pg.functions.ndarray_to_qimage(pixels, QImage.Format.Format_ARGB32_Premultiplied)
        image.setDevicePixelRatio(screen.m11())
        corner = QPointF((left - screen.dx()) / screen.m11(), (top - screen.dy()) / screen.m22())
        painter.drawImage(corner, image)
        if self._writing is not None:
            self._write_values(
                painter,
                view,
                self._writing,
                columns=np.unique(columns).tolist(),
                rows=np.unique(rows).tolist(),
            )

    def _write_values(
        self,
        painter: QPainter,
        view: QTransform,
        writing: _Writing,
        *,
        columns: list[int],
        rows: list[int],
    ) -> None:
        """Write its value in each cell of `columns` and `rows` where the value fits."""
        metrics = painter.fontMetrics()
        xs = (self._columns * view.m11() + view.dx()).tolist()
        ys = (self._rows * view.m22() + view.dy()).tolist()
        # no text to measure in the cells too small for any
        columns = [index for index in columns if _fits(1, abs(xs[index + 1] - xs[index]))]
        for row in rows:
            if metrics.height() > abs(ys[row + 1] - ys[row]):
                continue
            for column in columns:
                color = self._colors[row][column]
                if color is None:
                    continue
                text = HeatmapView.value_text(self._grid.values[row][column], writing.value_format)
                width = abs(xs[column + 1] - xs[column])
                if _fits(metrics.horizontalAdvance(text), width):
                    rect = QRectF(
                        QPointF(xs[column], ys[row]), QPointF(xs[column + 1], ys[row + 1])
                    ).normalized()
                    painter.setPen(QColor(HeatmapView.value_ink(color, writing.color)))
                    painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)


def _fits(text_width: float, cell_width: float) -> bool:
    """Tell whether a text fits across a cell, with a margin."""
    return text_width + 2 * _TEXT_MARGIN <= cell_width


def _cells_shown(
    edges: NDArray[np.float64], scale: float, offset: float, *, start: int, stop: int
) -> tuple[int, NDArray[np.intp]]:
    """Get the first pixel of the cells from `start` to `stop`, then the cell of each pixel.

    `scale` and `offset` give a pixel from an edge; `scale` is negative for an axis from the
    bottom. A cell's edge is rounded to the nearest pixel, as Qt fills a rectangle: a cell that
    holds no pixel's center doesn't show.
    """
    with np.errstate(over="ignore", invalid="ignore"):
        ends = edges * scale + offset
    if np.isnan(ends).any():  # cells too narrow for a float to give their scale
        return start, np.empty(0, dtype=np.intp)
    is_reversed = scale < 0
    # cut at the part painted first: far from it, an end is too large for an integer, and an
    # error in a paint ends the app
    ends = np.floor(np.clip(ends[::-1] if is_reversed else ends, start, stop) + 0.5)
    first = int(ends[0])
    cells = np.searchsorted(ends, np.arange(first, int(ends[-1])), side="right") - 1
    return first, len(ends) - 2 - cells if is_reversed else cells


class QHeatmap(QWidget):
    """A heatmap: a plot of colored cells, and the legend of their colors under it.

    Hovering a cell shows its labels and value, and a click on one emits `cell_clicked`.
    Its axes and text follow the application's palette, changing with it; the cells'
    colors are data, the same in every theme.
    """

    #: the user asked for the heatmap's image, from its context menu's Save Image
    save_image_requested = QtSignal()
    #: the user clicked a cell: its column, then its row
    cell_clicked = QtSignal(int, int)
    #: the user changed the part shown: the `ChartRegion` now, None for all the cells
    region_changed = QtSignal(object)
    #: the user changed what a drag does: the `DragMode` now
    drag_mode_changed = QtSignal(object)
    #: whether `__init__` is done: pyqtgraph's own changes the palette before it is
    _is_built = False

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._grid = HeatmapGrid()
        self._scale = ColorScale.sequential()
        self._x = Axis()
        self._y = Axis()
        self._legend_title = ""
        self._value_format = ""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        #: the part shown as the app and the heatmap last told each other
        self._region: ChartRegion | None = None
        self._box = QPlotBox()
        self._box.user_changed.connect(self._tell_region)
        self.toolbar = QChartToolbar(moves=True, saves=chartimage.is_available())
        self.toolbar.serve(self._box)
        # after the toolbar shows the user's mode: the app can put its own back
        self._box.mode_changed.connect(self.drag_mode_changed.emit)
        self.toolbar.save_requested.connect(self.save_image_requested.emit)
        layout.addWidget(self.toolbar)
        self.plot = pg.PlotWidget(
            viewBox=self._box, axisItems={side: NameAxis(side) for side in ("left", "bottom")}
        )
        layout.addWidget(self.plot, 1)
        self.legend = QColorLegend()
        layout.addWidget(self.legend)
        plot = self.plot.getPlotItem()
        plot.hideButtons()
        # the cells reach the axes
        plot.getViewBox().setDefaultPadding(0)
        self._cells = _Cells()
        plot.addItem(self._cells)
        self._hover = pg.TextItem(anchor=(0, 1))
        self._hover.setFont(_tabular_font())
        self._hover.setVisible(False)
        self._hover.setZValue(2)
        plot.addItem(self._hover, ignoreBounds=True)
        self.plot.scene().sigMouseClicked.connect(self._on_mouse_clicked)
        self._mouse_proxy = pg.SignalProxy(
            self.plot.scene().sigMouseMoved, rateLimit=_HOVER_RATE, slot=self._on_mouse_moved
        )
        #: only with matplotlib, which draws the image
        self.save_image_action = QAction(self)
        self.save_image_action.triggered.connect(self.save_image_requested.emit)
        if chartimage.is_available():
            plot.getViewBox().menu.addAction(self.save_image_action)
        self._is_built = True
        self._apply_palette()

    def set_title(self, title: str) -> None:
        self.plot.getPlotItem().setTitle(plain_html(title) or None)
        self._apply_palette()

    def set_axis(self, side: str, axis: Axis) -> None:
        """Label the x axis, at the "bottom", or the y axis, at the "left"."""
        if side == "bottom":
            self._x = axis
        else:
            self._y = axis
        title, unit = plain_html(axis.title), plain_html(axis.unit)
        self.plot.getPlotItem().setLabel(side, title or None, units=unit or None)

    def set_grid(self, grid: HeatmapGrid) -> None:
        """Show `grid`'s cells: a grid of other cells fits the view to them again."""
        old = self._grid
        self._grid = grid
        plot = self.plot.getPlotItem()
        for side, labels in (("bottom", grid.columns), ("left", grid.rows)):
            names = [label for label in labels if isinstance(label, str)]
            plot.getAxis(side).set_names(names)  # without any, pyqtgraph's round numbers
        # the first row of names at the top
        plot.getViewBox().invertY(grid.has_named_rows)
        if (old.column_edges(), old.row_edges()) != (grid.column_edges(), grid.row_edges()):
            plot.getViewBox().enableAutoRange()
        self._draw()
        self._hover.setVisible(False)

    def set_scale(self, scale: ColorScale) -> None:
        if scale == self._scale:
            return  # e.g. the first render, which sets each field: the grid colored the cells
        self._scale = scale
        self._draw()

    def set_legend_title(self, title: str) -> None:
        self._legend_title = title
        self.legend.set_title(title)

    def set_values_shown(self, *, shown: bool, value_format: str, color: str | None) -> None:
        """Write each value in its cell, in `value_format`, in `color` or black or white."""
        self._value_format = value_format  # the hover's too
        self._cells.set_writing(_Writing(value_format, color) if shown else None)

    def _draw(self) -> None:
        grid = self._grid
        colors = HeatmapView.cell_colors(grid, self._scale)
        self._cells.set_cells(grid, colors)
        span = HeatmapView.color_range(grid, self._scale)
        self.legend.show_scale(self._scale, *(span or (None, None)))

    def show_toolbar(self, *, shown: bool) -> None:
        self.toolbar.setVisible(shown)

    def set_drag_mode(self, mode: DragMode | None) -> None:
        """Set what a drag does; None: pyqtgraph's own, which moves what the plot shows."""
        self._box.set_drag_mode(mode or DragMode.PAN)

    def set_region(self, region: ChartRegion | None) -> None:
        """Show the app's `region`, None for all the cells."""
        self._region = region
        self._box.show_ranges((None, None) if region is None else (region.x, region.y))

    def _tell_region(self) -> None:
        """Tell the region that the user changed, if it isn't the one that the app knows."""
        x, y = self._box.user_range(0), self._box.user_range(1)
        region = None if x is None and y is None else ChartRegion(x, y)
        if region != self._region:
            self._region = region
            self.region_changed.emit(region)

    def shown_range(self) -> tuple[tuple[float, float], tuple[float, float]]:
        """Get the x and y ranges the plot shows, e.g. zoomed into."""
        x_range, y_range = self.plot.getPlotItem().getViewBox().viewRange()
        return (x_range[0], x_range[1]), (y_range[0], y_range[1])

    @override
    def sizeHint(self) -> QSize:
        return QSize(*_SIZE_HINT)

    def hover_text(self) -> str:
        """Get what the hover shows, empty while the cursor is off the cells."""
        return str(self._hover.toPlainText()) if self._hover.isVisible() else ""

    def _cell_at(self, scene_position: QPointF) -> tuple[int, int] | None:
        view_box = self.plot.getPlotItem().getViewBox()
        if not view_box.sceneBoundingRect().contains(scene_position):
            return None
        position = view_box.mapSceneToView(scene_position)
        return self._grid.cell_at(position.x(), position.y())

    def _on_mouse_clicked(self, event: Any) -> None:
        """Emit `cell_clicked` for a left click on a cell."""
        if event.button() != Qt.MouseButton.LeftButton or event.double():
            return  # the right button opens the context menu
        cell = self._cell_at(event.scenePos())
        if cell is not None:
            self.cell_clicked.emit(*cell)

    def _on_mouse_moved(self, event: tuple[Any, ...]) -> None:
        """Show the labels and the value of the cell under the cursor, or hide them."""
        scene_position = event[0]
        cell = self._cell_at(scene_position)
        if cell is None:
            self._hover.setVisible(False)
            return
        lines = HeatmapView.cell_lines(
            self._grid,
            *cell,
            x=self._x,
            y=self._y,
            legend_title=self._legend_title,
            value_format=self._value_format,
        )
        self._hover.setText("\n".join(lines))
        self._hover.setPos(self.plot.getPlotItem().getViewBox().mapSceneToView(scene_position))
        self._hover.setVisible(True)

    @override
    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and self._is_built:
            self._apply_palette()

    def _apply_palette(self) -> None:
        palette = self.palette()
        background = palette.color(QPalette.ColorRole.Window)
        text = palette.color(QPalette.ColorRole.WindowText)
        self.plot.setBackground(background)
        plot = self.plot.getPlotItem()
        for name in ("bottom", "left"):
            axis = plot.getAxis(name)
            axis.setPen(text)
            axis.setTextPen(text)
        plot.titleLabel.setText(plot.titleLabel.text, color=text)
        # over the cells, on the background, so it reads on any of their colors
        hover_background = QColor(background)
        hover_background.setAlpha(220)
        self._hover.fill = pg.mkBrush(hover_background)
        self._hover.setColor(text)
