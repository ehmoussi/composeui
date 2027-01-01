"""The Qt chart renderers and their image-export helpers; the heatmap and color legend's."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from qtpy.QtWidgets import QFileDialog
from typing_extensions import Protocol, override

from composeui.core import chartimage
from composeui.core.backend import take_fields
from composeui.core.renderer import ViewLike
from composeui.core.view import ChartView, HeatmapView, PieChartView
from composeui.qtcore.qtrenderer import _QWIDGETSIZE_MAX, QtWidgetRenderer, TView, TWidget
from composeui.qtcore.widgets.qchart import QChart
from composeui.qtcore.widgets.qcharttoolbar import TOOLBAR_HEIGHT
from composeui.qtcore.widgets.qcolorlegend import QColorLegend
from composeui.qtcore.widgets.qheatmap import QHeatmap
from composeui.qtcore.widgets.qpiechart import QPieChart
from composeui.qtcore.widgets.qplaintext import plain_title

if TYPE_CHECKING:
    from qtpy.QtWidgets import QWidget

    from composeui.core.backend import SignalNoArgs
    from composeui.core.colorscale import ColorScale
    from composeui.core.signal import Signal
    from composeui.core.view import (
        AnySeries,
        Axis,
        BarMode,
        ChartRegion,
        DragMode,
        HeatmapGrid,
        ReferenceLine,
        Slice,
    )
    from composeui.qtcore.widgets.qcharttoolbar import QChartToolbar


class ChartViewLike(ViewLike, Protocol):
    title: str
    x: Axis
    y: Axis
    y2: Axis
    series: list[AnySeries]
    hidden_series: list[str]
    reference_lines: list[ReferenceLine]
    categories: list[str]
    bar_mode: BarMode
    horizontal: bool
    save_image_text: str
    clicked: Signal[float, float]
    range_selected: Signal[float, float]
    series_toggled: Signal[str, bool]
    region: ChartRegion | None
    region_changed: SignalNoArgs
    show_toolbar: bool
    drag_mode: DragMode | None
    zoom_text: str
    pan_text: str
    reset_text: str
    height: int | None


#: the formats the Save Image dialog offers, the vector ones first, by its filters
_IMAGE_FILTERS = {"PDF (*.pdf)": "pdf", "SVG (*.svg)": "svg", "PNG (*.png)": "png"}


class _QtFigureRenderer(QtWidgetRenderer[TView, TWidget]):
    """A figure with a toolbar over it: its own height doesn't count the toolbar's."""

    def _take_height(self) -> None:
        """Make room for the toolbar, or take its room back, also while it is enlarged."""
        self._grow(grows=self._enlarger is not None and self._enlarger.is_enlarged)


class QtChartRenderer(_QtFigureRenderer[ChartViewLike, QChart]):
    def __init__(self, view: ChartViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "title": self._refresh_title,
                "x": self._refresh_x,
                "y": self._refresh_y,
                "y2": self._refresh_y2,
                "series": self._refresh_series,
                "hidden_series": self._refresh_hidden_series,
                "reference_lines": self._refresh_reference_lines,
                "categories": self._refresh_categories,
                "bar_mode": self._refresh_bar_mode,
                "horizontal": self._refresh_horizontal,
                "save_image_text": self._refresh_save_image_text,
                "height": self._refresh_height,
                "show_toolbar": self._refresh_show_toolbar,
                "drag_mode": self._refresh_drag_mode,
                "zoom_text": self._refresh_zoom_text,
                "pan_text": self._refresh_pan_text,
                "reset_text": self._refresh_reset_text,
                # last: in the axes and over the data shown before it
                "region": self._refresh_region,
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = QChart()
            self._connect(self._rendered_object.save_image_requested, self._save_image)
            self._rendered_object.point_clicked.connect(self._view.clicked.emit)
            self._relay(self._view.range_selected, self._rendered_object.range_selected)
            self._connect(self._rendered_object.series_toggled, self._toggle_series)
            self._connect(self._rendered_object.region_changed, self._update_region)
            self._connect(self._rendered_object.drag_mode_changed, self._update_drag_mode)
            self.refresh()

    @staticmethod
    def _refresh_title(_view: ChartViewLike, rendered_object: QChart, value: str) -> None:
        rendered_object.set_title(value)

    @staticmethod
    def _refresh_x(_view: ChartViewLike, rendered_object: QChart, value: Axis) -> None:
        rendered_object.set_axis("bottom", value)

    @staticmethod
    def _refresh_y(_view: ChartViewLike, rendered_object: QChart, value: Axis) -> None:
        rendered_object.set_axis("left", value)

    @staticmethod
    def _refresh_y2(_view: ChartViewLike, rendered_object: QChart, value: Axis) -> None:
        rendered_object.set_axis("right", value)

    @staticmethod
    def _refresh_series(
        _view: ChartViewLike, rendered_object: QChart, value: list[AnySeries]
    ) -> None:
        rendered_object.set_series(value)

    @staticmethod
    def _refresh_hidden_series(
        _view: ChartViewLike, rendered_object: QChart, value: list[str]
    ) -> None:
        rendered_object.set_hidden_series(value)

    @staticmethod
    def _refresh_reference_lines(
        _view: ChartViewLike, rendered_object: QChart, value: list[ReferenceLine]
    ) -> None:
        rendered_object.set_reference_lines(value)

    @staticmethod
    def _refresh_categories(
        _view: ChartViewLike, rendered_object: QChart, value: list[str]
    ) -> None:
        rendered_object.set_categories(value)

    @staticmethod
    def _refresh_bar_mode(_view: ChartViewLike, rendered_object: QChart, value: BarMode) -> None:
        rendered_object.set_bar_mode(value)

    @staticmethod
    def _refresh_horizontal(_view: ChartViewLike, rendered_object: QChart, value: bool) -> None:
        rendered_object.set_horizontal(horizontal=value)

    @staticmethod
    def _refresh_save_image_text(_view: ChartViewLike, rendered_object: QChart, value: str) -> None:
        rendered_object.save_image_action.setText(plain_title(f"{value}…"))
        rendered_object.toolbar.name_button(rendered_object.toolbar.save_button, value)

    @staticmethod
    def _refresh_height(_view: ChartViewLike, rendered_object: QChart, value: int | None) -> None:
        _set_height(rendered_object, rendered_object.toolbar, value)

    def _refresh_show_toolbar(
        self, _view: ChartViewLike, rendered_object: QChart, value: bool
    ) -> None:
        rendered_object.show_toolbar(shown=value)
        self._take_height()

    @staticmethod
    def _refresh_drag_mode(
        _view: ChartViewLike, rendered_object: QChart, value: DragMode | None
    ) -> None:
        rendered_object.set_drag_mode(value)

    def _update_drag_mode(self, mode: DragMode) -> None:
        """Keep what the user made a drag do."""
        take_fields(self, self._view, drag_mode=mode)

    @staticmethod
    def _refresh_zoom_text(_view: ChartViewLike, rendered_object: QChart, value: str) -> None:
        rendered_object.toolbar.name_button(rendered_object.toolbar.zoom_button, value)

    @staticmethod
    def _refresh_pan_text(_view: ChartViewLike, rendered_object: QChart, value: str) -> None:
        rendered_object.toolbar.name_button(rendered_object.toolbar.pan_button, value)

    @staticmethod
    def _refresh_reset_text(_view: ChartViewLike, rendered_object: QChart, value: str) -> None:
        rendered_object.toolbar.name_button(rendered_object.toolbar.reset_button, value)

    def _toggle_series(self, key: str, is_hidden: bool) -> None:
        assert self._rendered_object is not None
        take_fields(self, self._view, hidden_series=list(self._rendered_object.hidden_series))
        if (key in self._view.hidden_series) == is_hidden:  # else the field's converter undid it
            self._view.series_toggled.emit(key, is_hidden)

    @staticmethod
    def _refresh_region(
        _view: ChartViewLike, rendered_object: QChart, value: ChartRegion | None
    ) -> None:
        rendered_object.set_region(value)

    def _update_region(self, region: ChartRegion | None) -> None:
        """Keep the part that the user zoomed into or moved to."""
        if take_fields(self, self._view, region=region):
            self._view.region_changed.emit()

    def _save_image(self) -> None:
        """Ask where to save the chart's image, and save it as it shows, zoomed in too."""
        chart, view = self._rendered_object, self._view
        assert chart is not None
        assert isinstance(view, ChartView)
        filepath = _ask_image_path(chart, view.save_image_text, view.title)
        if filepath is None:
            return
        x_range, y_range = chart.shown_range()
        options = chartimage.ImageOptions(
            x_range=x_range, y_range=y_range, y2_range=chart.shown_y2_range()
        )
        chartimage.save_chart_image(view, filepath, options)


def _set_height(widget: QWidget, toolbar: QChartToolbar, value: int | None) -> None:
    """Give a chart the height of its view, its toolbar over it; None: the layout's."""
    over = 0 if toolbar.isHidden() else TOOLBAR_HEIGHT
    widget.setMinimumHeight(0 if value is None else value + over)
    widget.setMaximumHeight(_QWIDGETSIZE_MAX if value is None else value + over)
    # the layout lays it out again, back at its share of the column too
    widget.updateGeometry()


def _ask_image_path(parent: QWidget, caption: str, title: str) -> Path | None:
    """Ask where to save a chart's image; None if the user cancels.

    A path without an image's suffix gets the one of the format picked.
    """
    path, chosen = QFileDialog.getSaveFileName(
        parent, caption, chartimage.image_name(title, "pdf"), ";;".join(_IMAGE_FILTERS)
    )
    if path == "":
        return None
    filepath = Path(path)
    if filepath.suffix.lstrip(".").lower() not in chartimage.FORMATS:
        filepath = filepath.with_name(f"{filepath.name}.{_IMAGE_FILTERS.get(chosen, 'pdf')}")
    return filepath


class PieChartViewLike(ViewLike, Protocol):
    title: str
    slices: list[Slice]
    max_slices: int | None
    other_text: str
    hole: float
    show_toolbar: bool
    save_image_text: str
    height: int | None


class QtPieChartRenderer(_QtFigureRenderer[PieChartViewLike, QPieChart]):
    def __init__(self, view: PieChartViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "title": self._refresh_title,
                "slices": self._refresh_slices,
                "max_slices": self._refresh_max_slices,
                "other_text": self._refresh_other_text,
                "hole": self._refresh_hole,
                "save_image_text": self._refresh_save_image_text,
                "height": self._refresh_height,
                "show_toolbar": self._refresh_show_toolbar,
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = QPieChart()
            self._connect(self._rendered_object.save_image_requested, self._save_image)
            self.refresh()

    @staticmethod
    def _refresh_title(_view: PieChartViewLike, rendered_object: QPieChart, value: str) -> None:
        rendered_object.set_title(value)

    @staticmethod
    def _refresh_slices(
        view: PieChartViewLike, rendered_object: QPieChart, value: list[Slice]
    ) -> None:
        QtPieChartRenderer._show(
            rendered_object, value, view.max_slices, view.other_text, view.hole
        )

    @staticmethod
    def _refresh_max_slices(
        view: PieChartViewLike, rendered_object: QPieChart, value: int | None
    ) -> None:
        QtPieChartRenderer._show(rendered_object, view.slices, value, view.other_text, view.hole)

    @staticmethod
    def _refresh_other_text(view: PieChartViewLike, rendered_object: QPieChart, value: str) -> None:
        QtPieChartRenderer._show(rendered_object, view.slices, view.max_slices, value, view.hole)

    @staticmethod
    def _refresh_hole(view: PieChartViewLike, rendered_object: QPieChart, value: float) -> None:
        QtPieChartRenderer._show(
            rendered_object, view.slices, view.max_slices, view.other_text, value
        )

    @staticmethod
    def _show(
        rendered_object: QPieChart,
        slices: list[Slice],
        max_slices: int | None,
        other_text: str,
        hole: float,
    ) -> None:
        drawn = PieChartView.drawn_slices(slices, max_slices, other_text)
        rendered_object.area.set_slices(drawn, hole)

    @staticmethod
    def _refresh_save_image_text(
        _view: PieChartViewLike, rendered_object: QPieChart, value: str
    ) -> None:
        rendered_object.save_image_action.setText(plain_title(f"{value}…"))
        rendered_object.toolbar.name_button(rendered_object.toolbar.save_button, value)

    @staticmethod
    def _refresh_height(
        _view: PieChartViewLike, rendered_object: QPieChart, value: int | None
    ) -> None:
        _set_height(rendered_object, rendered_object.toolbar, value)

    def _refresh_show_toolbar(
        self, _view: PieChartViewLike, rendered_object: QPieChart, value: bool
    ) -> None:
        rendered_object.show_toolbar(shown=value)
        self._take_height()

    def _save_image(self) -> None:
        """Ask where to save the pie's image, and save it."""
        chart, view = self._rendered_object, self._view
        assert chart is not None
        assert isinstance(view, PieChartView)
        filepath = _ask_image_path(chart, view.save_image_text, view.title)
        if filepath is not None:
            chartimage.save_chart_image(view, filepath)


class HeatmapViewLike(ViewLike, Protocol):
    title: str
    x: Axis
    y: Axis
    grid: HeatmapGrid
    color_scale: ColorScale
    legend_title: str
    show_values: bool
    value_format: str
    value_color: str | None
    save_image_text: str
    clicked: Signal[int, int]
    region: ChartRegion | None
    region_changed: SignalNoArgs
    show_toolbar: bool
    drag_mode: DragMode | None
    zoom_text: str
    pan_text: str
    reset_text: str
    height: int | None


class QtHeatmapRenderer(_QtFigureRenderer[HeatmapViewLike, QHeatmap]):
    def __init__(self, view: HeatmapViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "title": self._refresh_title,
                "x": self._refresh_x,
                "y": self._refresh_y,
                "grid": self._refresh_grid,
                "color_scale": self._refresh_color_scale,
                "legend_title": self._refresh_legend_title,
                "show_values": self._refresh_show_values,
                "value_format": self._refresh_value_format,
                "value_color": self._refresh_value_color,
                "save_image_text": self._refresh_save_image_text,
                "height": self._refresh_height,
                "show_toolbar": self._refresh_show_toolbar,
                "drag_mode": self._refresh_drag_mode,
                "zoom_text": self._refresh_zoom_text,
                "pan_text": self._refresh_pan_text,
                "reset_text": self._refresh_reset_text,
                # last: over the cells shown before it
                "region": self._refresh_region,
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = QHeatmap()
            self._connect(self._rendered_object.save_image_requested, self._save_image)
            self._rendered_object.cell_clicked.connect(self._view.clicked.emit)
            self._connect(self._rendered_object.region_changed, self._update_region)
            self._connect(self._rendered_object.drag_mode_changed, self._update_drag_mode)
            self.refresh()

    @staticmethod
    def _refresh_title(_view: HeatmapViewLike, rendered_object: QHeatmap, value: str) -> None:
        rendered_object.set_title(value)

    @staticmethod
    def _refresh_x(_view: HeatmapViewLike, rendered_object: QHeatmap, value: Axis) -> None:
        rendered_object.set_axis("bottom", value)

    @staticmethod
    def _refresh_y(_view: HeatmapViewLike, rendered_object: QHeatmap, value: Axis) -> None:
        rendered_object.set_axis("left", value)

    @staticmethod
    def _refresh_grid(
        _view: HeatmapViewLike, rendered_object: QHeatmap, value: HeatmapGrid
    ) -> None:
        rendered_object.set_grid(value)

    @staticmethod
    def _refresh_color_scale(
        _view: HeatmapViewLike, rendered_object: QHeatmap, value: ColorScale
    ) -> None:
        rendered_object.set_scale(value)

    @staticmethod
    def _refresh_legend_title(
        _view: HeatmapViewLike, rendered_object: QHeatmap, value: str
    ) -> None:
        rendered_object.set_legend_title(value)

    # each with its new value: the view holds it only once the refresh is over
    @staticmethod
    def _refresh_show_values(view: HeatmapViewLike, rendered_object: QHeatmap, value: bool) -> None:
        rendered_object.set_values_shown(
            shown=value, value_format=view.value_format, color=view.value_color
        )

    @staticmethod
    def _refresh_value_format(view: HeatmapViewLike, rendered_object: QHeatmap, value: str) -> None:
        rendered_object.set_values_shown(
            shown=view.show_values, value_format=value, color=view.value_color
        )

    @staticmethod
    def _refresh_value_color(
        view: HeatmapViewLike, rendered_object: QHeatmap, value: str | None
    ) -> None:
        rendered_object.set_values_shown(
            shown=view.show_values, value_format=view.value_format, color=value
        )

    @staticmethod
    def _refresh_save_image_text(
        _view: HeatmapViewLike, rendered_object: QHeatmap, value: str
    ) -> None:
        rendered_object.save_image_action.setText(plain_title(f"{value}…"))
        rendered_object.toolbar.name_button(rendered_object.toolbar.save_button, value)

    @staticmethod
    def _refresh_height(
        _view: HeatmapViewLike, rendered_object: QHeatmap, value: int | None
    ) -> None:
        _set_height(rendered_object, rendered_object.toolbar, value)

    def _refresh_show_toolbar(
        self, _view: HeatmapViewLike, rendered_object: QHeatmap, value: bool
    ) -> None:
        rendered_object.show_toolbar(shown=value)
        self._take_height()

    @staticmethod
    def _refresh_drag_mode(
        _view: HeatmapViewLike, rendered_object: QHeatmap, value: DragMode | None
    ) -> None:
        rendered_object.set_drag_mode(value)

    def _update_drag_mode(self, mode: DragMode) -> None:
        """Keep what the user made a drag do."""
        take_fields(self, self._view, drag_mode=mode)

    @staticmethod
    def _refresh_zoom_text(_view: HeatmapViewLike, rendered_object: QHeatmap, value: str) -> None:
        rendered_object.toolbar.name_button(rendered_object.toolbar.zoom_button, value)

    @staticmethod
    def _refresh_pan_text(_view: HeatmapViewLike, rendered_object: QHeatmap, value: str) -> None:
        rendered_object.toolbar.name_button(rendered_object.toolbar.pan_button, value)

    @staticmethod
    def _refresh_reset_text(_view: HeatmapViewLike, rendered_object: QHeatmap, value: str) -> None:
        rendered_object.toolbar.name_button(rendered_object.toolbar.reset_button, value)

    @staticmethod
    def _refresh_region(
        _view: HeatmapViewLike, rendered_object: QHeatmap, value: ChartRegion | None
    ) -> None:
        rendered_object.set_region(value)

    def _update_region(self, region: ChartRegion | None) -> None:
        """Keep the part that the user zoomed into or moved to."""
        if take_fields(self, self._view, region=region):
            self._view.region_changed.emit()

    def _save_image(self) -> None:
        """Ask where to save the heatmap's image, and save it as it shows, zoomed in too."""
        heatmap, view = self._rendered_object, self._view
        assert heatmap is not None
        assert isinstance(view, HeatmapView)
        filepath = _ask_image_path(heatmap, view.save_image_text, view.title)
        if filepath is None:
            return
        x_range, y_range = heatmap.shown_range()
        options = chartimage.ImageOptions(x_range=x_range, y_range=y_range)
        chartimage.save_chart_image(view, filepath, options)


class ColorLegendViewLike(ViewLike, Protocol):
    scale: ColorScale
    title: str
    low: float | None
    high: float | None
    value_format: str


class QtColorLegendRenderer(QtWidgetRenderer[ColorLegendViewLike, QColorLegend]):
    def __init__(self, view: ColorLegendViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "scale": self._refresh_scale,
                "title": self._refresh_title,
                "low": self._refresh_low,
                "high": self._refresh_high,
                "value_format": self._refresh_value_format,
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = QColorLegend()
            self.refresh()

    @staticmethod
    def _refresh_scale(
        view: ColorLegendViewLike, rendered_object: QColorLegend, value: ColorScale
    ) -> None:
        QtColorLegendRenderer._show(rendered_object, value, view.low, view.high, view.value_format)

    @staticmethod
    def _refresh_title(
        _view: ColorLegendViewLike, rendered_object: QColorLegend, value: str
    ) -> None:
        rendered_object.set_title(value)

    @staticmethod
    def _refresh_low(
        view: ColorLegendViewLike, rendered_object: QColorLegend, value: float | None
    ) -> None:
        QtColorLegendRenderer._show(
            rendered_object, view.scale, value, view.high, view.value_format
        )

    @staticmethod
    def _refresh_high(
        view: ColorLegendViewLike, rendered_object: QColorLegend, value: float | None
    ) -> None:
        QtColorLegendRenderer._show(rendered_object, view.scale, view.low, value, view.value_format)

    @staticmethod
    def _refresh_value_format(
        view: ColorLegendViewLike, rendered_object: QColorLegend, value: str
    ) -> None:
        QtColorLegendRenderer._show(rendered_object, view.scale, view.low, view.high, value)

    @staticmethod
    def _show(
        rendered_object: QColorLegend,
        scale: ColorScale,
        low: float | None,
        high: float | None,
        value_format: str,
    ) -> None:
        rendered_object.show_scale(scale, low, high, value_format)
