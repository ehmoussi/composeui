"""Textual charts and heatmaps, and a color scale's legend."""

from __future__ import annotations

from typing import TYPE_CHECKING

from typing_extensions import Protocol, override

from composeui.core import chartimage
from composeui.core.renderer import ViewLike
from composeui.core.view import ChartView, ColorLegendView, HeatmapView, PieChartView
from composeui.textualcore.textualrenderer import TextualWidgetRenderer
from composeui.textualcore.widgets.composechart import ComposeChart
from composeui.textualcore.widgets.composecolorlegend import ComposeColorLegend
from composeui.textualcore.widgets.composeheatmap import ComposeHeatmap
from composeui.textualcore.widgets.composepiechart import DEFAULT_PIE_ROWS, ComposePieChart

if TYPE_CHECKING:
    from pathlib import Path

    from composeui.core.colorscale import ColorScale
    from composeui.core.signal import Signal
    from composeui.core.view import (
        AnySeries,
        Axis,
        BarMode,
        ChartRegion,
        HeatmapGrid,
        ReferenceLine,
        Slice,
    )


#: what shows on a toolbar over a chart, with a mouse
_TOOLBAR_FIELDS = ("show_toolbar", "drag_mode", "zoom_text", "pan_text", "reset_text")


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
    region: ChartRegion | None
    save_image_text: str
    height: int | None


#: the pixels of a terminal's row, about: a chart's height is in pixels
PIXELS_PER_ROW = 16


#: the rows a chart takes at least, to show its axes and a curve between them
MIN_CHART_ROWS = 5
#: the rows that an enlarged pie leaves on the screen: its legend's title and the footer
_ENLARGED_PIE_MARGIN = 4


class TextualChartRenderer(TextualWidgetRenderer[ChartViewLike, ComposeChart]):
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
                "region": self._refresh_region,
                # its keys do what a toolbar does, and it has no mouse
                **dict.fromkeys(_TOOLBAR_FIELDS, self._ignore),
                "save_image_text": self._refresh_save_image_text,
                "height": self._refresh_height,
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = ComposeChart()
            self._rendered_object.image_path_chosen.connect(self._save_image)

    def _ignore(self, _view: ChartViewLike, _rendered_object: object, _value: object) -> None:
        pass

    @staticmethod
    def _refresh_title(_view: ChartViewLike, rendered_object: ComposeChart, value: str) -> None:
        rendered_object.chart_title = value
        rendered_object.image_name = chartimage.image_name(value, "pdf")
        rendered_object.refresh()

    @staticmethod
    def _refresh_x(_view: ChartViewLike, rendered_object: ComposeChart, value: Axis) -> None:
        rendered_object.x = value
        rendered_object.refresh()

    @staticmethod
    def _refresh_y(_view: ChartViewLike, rendered_object: ComposeChart, value: Axis) -> None:
        rendered_object.y = value
        rendered_object.refresh()

    @staticmethod
    def _refresh_y2(_view: ChartViewLike, rendered_object: ComposeChart, value: Axis) -> None:
        rendered_object.y2 = value
        rendered_object.refresh()

    @staticmethod
    def _refresh_series(
        _view: ChartViewLike, rendered_object: ComposeChart, value: list[AnySeries]
    ) -> None:
        rendered_object.series = value
        rendered_object.refresh()

    @staticmethod
    def _refresh_hidden_series(
        _view: ChartViewLike, rendered_object: ComposeChart, value: list[str]
    ) -> None:
        rendered_object.hidden_series = value
        rendered_object.refresh()

    @staticmethod
    def _refresh_reference_lines(
        _view: ChartViewLike, rendered_object: ComposeChart, value: list[ReferenceLine]
    ) -> None:
        rendered_object.reference_lines = value
        rendered_object.refresh()

    @staticmethod
    def _refresh_categories(
        _view: ChartViewLike, rendered_object: ComposeChart, value: list[str]
    ) -> None:
        rendered_object.categories = value
        rendered_object.refresh()

    @staticmethod
    def _refresh_bar_mode(
        _view: ChartViewLike, rendered_object: ComposeChart, value: BarMode
    ) -> None:
        rendered_object.bar_mode = value
        rendered_object.refresh()

    @staticmethod
    def _refresh_horizontal(
        _view: ChartViewLike, rendered_object: ComposeChart, value: bool
    ) -> None:
        rendered_object.horizontal = value
        rendered_object.refresh()

    @staticmethod
    def _refresh_region(
        _view: ChartViewLike, rendered_object: ComposeChart, value: ChartRegion | None
    ) -> None:
        rendered_object.chart_region = value
        rendered_object.refresh()

    @staticmethod
    def _refresh_save_image_text(
        _view: ChartViewLike, rendered_object: ComposeChart, value: str
    ) -> None:
        rendered_object.set_save_image_text(value)

    @staticmethod
    def _refresh_height(
        _view: ChartViewLike, rendered_object: ComposeChart, value: int | None
    ) -> None:
        # None: the widget's own CSS height; its minimum too, under a smaller height
        rows = None if value is None else max(MIN_CHART_ROWS, round(value / PIXELS_PER_ROW))
        rendered_object.styles.height = rows
        rendered_object.styles.min_height = rows

    @override
    def _grow(self, *, grows: bool) -> None:
        chart = self._rendered_object
        assert chart is not None
        if grows:
            chart.styles.height = "1fr"
        else:
            self._refresh_height(self._view, chart, self._view.height)

    def _save_image(self, path: Path) -> None:
        """Save the chart's image as it shows, the app's region of it too."""
        view, chart = self._view, self._rendered_object
        assert isinstance(view, ChartView)
        assert chart is not None
        options = chartimage.ImageOptions(
            x_range=chart.x_range,
            y_range=chart.y_range(on_y2=False),
            y2_range=chart.y_range(on_y2=True),
        )
        chartimage.save_chart_image(view, path, options)


class PieChartViewLike(ViewLike, Protocol):
    title: str
    slices: list[Slice]
    max_slices: int | None
    other_text: str
    hole: float
    save_image_text: str
    height: int | None


class TextualPieChartRenderer(TextualWidgetRenderer[PieChartViewLike, ComposePieChart]):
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
                "show_toolbar": self._ignore,
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = ComposePieChart()
            self._rendered_object.image_path_chosen.connect(self._save_image)

    def _ignore(self, _view: PieChartViewLike, _rendered_object: object, _value: object) -> None:
        pass

    @staticmethod
    def _refresh_title(
        _view: PieChartViewLike, rendered_object: ComposePieChart, value: str
    ) -> None:
        rendered_object.set_title(value)
        rendered_object.image_name = chartimage.image_name(value, "pdf")

    @staticmethod
    def _refresh_slices(
        view: PieChartViewLike, rendered_object: ComposePieChart, value: list[Slice]
    ) -> None:
        TextualPieChartRenderer._show(
            rendered_object, value, view.max_slices, view.other_text, view.hole
        )

    @staticmethod
    def _refresh_max_slices(
        view: PieChartViewLike, rendered_object: ComposePieChart, value: int | None
    ) -> None:
        TextualPieChartRenderer._show(
            rendered_object, view.slices, value, view.other_text, view.hole
        )

    @staticmethod
    def _refresh_other_text(
        view: PieChartViewLike, rendered_object: ComposePieChart, value: str
    ) -> None:
        TextualPieChartRenderer._show(
            rendered_object, view.slices, view.max_slices, value, view.hole
        )

    @staticmethod
    def _refresh_hole(
        view: PieChartViewLike, rendered_object: ComposePieChart, value: float
    ) -> None:
        TextualPieChartRenderer._show(
            rendered_object, view.slices, view.max_slices, view.other_text, value
        )

    @staticmethod
    def _show(
        rendered_object: ComposePieChart,
        slices: list[Slice],
        max_slices: int | None,
        other_text: str,
        hole: float,
    ) -> None:
        drawn = PieChartView.drawn_slices(slices, max_slices, other_text)
        rendered_object.set_slices(drawn, hole)

    @staticmethod
    def _refresh_save_image_text(
        _view: PieChartViewLike, rendered_object: ComposePieChart, value: str
    ) -> None:
        rendered_object.set_save_image_text(value)

    @staticmethod
    def _refresh_height(
        _view: PieChartViewLike, rendered_object: ComposePieChart, value: int | None
    ) -> None:
        # None: the pie's own rows; at least those that show its shape
        rows = (
            DEFAULT_PIE_ROWS
            if value is None
            else max(MIN_CHART_ROWS, round(value / PIXELS_PER_ROW))
        )
        rendered_object.set_rows(rows)

    @override
    def _grow(self, *, grows: bool) -> None:
        pie = self._rendered_object
        assert pie is not None
        if grows:
            # as tall as the screen, under the legend's title and the footer
            pie.set_rows(max(DEFAULT_PIE_ROWS, pie.screen.size.height - _ENLARGED_PIE_MARGIN))
        else:
            self._refresh_height(self._view, pie, self._view.height)

    def _save_image(self, path: Path) -> None:
        assert isinstance(self._view, PieChartView)
        chartimage.save_chart_image(self._view, path)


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
    height: int | None


#: the rows a heatmap's cells take at least, with their labels and titles
MIN_HEATMAP_ROWS = 4


class TextualHeatmapRenderer(TextualWidgetRenderer[HeatmapViewLike, ComposeHeatmap]):
    """Cells of colored characters: no pointer, so `clicked` never emits."""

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
                # a terminal shows all the cells, and has no mouse: its keys do the rest
                **dict.fromkeys(("region", *_TOOLBAR_FIELDS), self._ignore),
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = ComposeHeatmap()
            self._rendered_object.cells.image_path_chosen.connect(self._save_image)

    def _ignore(self, _view: HeatmapViewLike, _rendered_object: object, _value: object) -> None:
        pass

    @staticmethod
    def _refresh_title(_view: HeatmapViewLike, rendered_object: ComposeHeatmap, value: str) -> None:
        rendered_object.set_title(value)
        rendered_object.cells.image_name = chartimage.image_name(value, "pdf")

    @staticmethod
    def _refresh_x(_view: HeatmapViewLike, rendered_object: ComposeHeatmap, value: Axis) -> None:
        rendered_object.cells.x = value
        rendered_object.redraw()

    @staticmethod
    def _refresh_y(_view: HeatmapViewLike, rendered_object: ComposeHeatmap, value: Axis) -> None:
        rendered_object.cells.y = value
        rendered_object.redraw()

    @staticmethod
    def _refresh_grid(
        _view: HeatmapViewLike, rendered_object: ComposeHeatmap, value: HeatmapGrid
    ) -> None:
        rendered_object.cells.grid = value
        rendered_object.redraw()

    @staticmethod
    def _refresh_color_scale(
        _view: HeatmapViewLike, rendered_object: ComposeHeatmap, value: ColorScale
    ) -> None:
        rendered_object.cells.scale = value
        rendered_object.redraw()

    @staticmethod
    def _refresh_legend_title(
        _view: HeatmapViewLike, rendered_object: ComposeHeatmap, value: str
    ) -> None:
        rendered_object.legend.set_title(value)

    @staticmethod
    def _refresh_show_values(
        _view: HeatmapViewLike, rendered_object: ComposeHeatmap, value: bool
    ) -> None:
        rendered_object.cells.show_values = value
        rendered_object.redraw()

    @staticmethod
    def _refresh_value_format(
        _view: HeatmapViewLike, rendered_object: ComposeHeatmap, value: str
    ) -> None:
        rendered_object.cells.value_format = value
        rendered_object.redraw()

    @staticmethod
    def _refresh_value_color(
        _view: HeatmapViewLike, rendered_object: ComposeHeatmap, value: str | None
    ) -> None:
        rendered_object.cells.value_color = value
        rendered_object.redraw()

    @staticmethod
    def _refresh_save_image_text(
        _view: HeatmapViewLike, rendered_object: ComposeHeatmap, value: str
    ) -> None:
        rendered_object.cells.set_save_image_text(value)

    @staticmethod
    def _refresh_height(
        _view: HeatmapViewLike, rendered_object: ComposeHeatmap, value: int | None
    ) -> None:
        # None: the cells' own CSS height; its minimum too, under a smaller height
        rows = None if value is None else max(MIN_HEATMAP_ROWS, round(value / PIXELS_PER_ROW))
        rendered_object.cells.styles.height = rows
        rendered_object.cells.styles.min_height = rows

    @override
    def _grow(self, *, grows: bool) -> None:
        heatmap = self._rendered_object
        assert heatmap is not None
        if grows:
            heatmap.cells.styles.height = "1fr"
        else:
            self._refresh_height(self._view, heatmap, self._view.height)

    def _save_image(self, path: Path) -> None:
        """Save the whole heatmap's image: a terminal has no zoom."""
        assert isinstance(self._view, HeatmapView)
        chartimage.save_chart_image(self._view, path)


class ColorLegendViewLike(ViewLike, Protocol):
    scale: ColorScale
    title: str
    low: float | None
    high: float | None
    value_format: str


class TextualColorLegendRenderer(TextualWidgetRenderer[ColorLegendViewLike, ComposeColorLegend]):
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
            self._rendered_object = ComposeColorLegend()

    @staticmethod
    def _refresh_scale(
        view: ColorLegendViewLike, rendered_object: ComposeColorLegend, value: ColorScale
    ) -> None:
        TextualColorLegendRenderer._show(
            rendered_object, value, view.low, view.high, view.value_format
        )

    @staticmethod
    def _refresh_title(
        _view: ColorLegendViewLike, rendered_object: ComposeColorLegend, value: str
    ) -> None:
        rendered_object.set_title(value)

    @staticmethod
    def _refresh_low(
        view: ColorLegendViewLike, rendered_object: ComposeColorLegend, value: float | None
    ) -> None:
        TextualColorLegendRenderer._show(
            rendered_object, view.scale, value, view.high, view.value_format
        )

    @staticmethod
    def _refresh_high(
        view: ColorLegendViewLike, rendered_object: ComposeColorLegend, value: float | None
    ) -> None:
        TextualColorLegendRenderer._show(
            rendered_object, view.scale, view.low, value, view.value_format
        )

    @staticmethod
    def _refresh_value_format(
        view: ColorLegendViewLike, rendered_object: ComposeColorLegend, value: str
    ) -> None:
        TextualColorLegendRenderer._show(rendered_object, view.scale, view.low, view.high, value)

    @staticmethod
    def _show(
        rendered_object: ComposeColorLegend,
        scale: ColorScale,
        low: float | None,
        high: float | None,
        value_format: str,
    ) -> None:
        marks = ColorLegendView.marks(scale, low, high, value_format)
        rendered_object.bar.set_scale(scale, marks)
