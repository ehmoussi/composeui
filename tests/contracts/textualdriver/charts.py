"""The charts, pie charts, heatmaps and color legends, on Textual."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, NoReturn

import pytest
from rich.text import Text

from composeui.core.view import ChartView
from composeui.textualcore.widgets.composechart import ComposeChart
from composeui.textualcore.widgets.composecolorlegend import ComposeColorLegend
from composeui.textualcore.widgets.composeheatmap import ComposeHeatmap
from composeui.textualcore.widgets.composepiechart import ComposePieChart
from tests.contracts.textualdriver.base import TextualBase, _widget

if TYPE_CHECKING:
    from composeui.core.view import View

#: the characters that draw a plot: its lines, its blocks and its dots
_DRAWN = "\u2500-\u259f\u2800-\u28ff"
#: a line of a chart's legend, at the left of its plot: with two y axes, the letter of the
#: series' own, then its mark twice, then its name, which ends at two spaces or at the drawing
_LEGEND_LINE = re.compile(rf"[│┤] ?(?:[L⅃] )?(\S)\1 ([^\s{_DRAWN}].*?)(?: {{2}}| ?[{_DRAWN}])")


class TextualCharts(TextualBase):
    def figure_title(self, view: View) -> str:
        widget = _widget(view)
        if isinstance(widget, ComposeChart):
            title = _lines(widget)[0].strip()
            return title if title[:1] != "┌" else ""  # the plot's border: no line for a title
        assert isinstance(widget, (ComposeHeatmap, ComposePieChart))
        return str(widget.title.render()) if widget.title.region.area > 0 else ""

    def axis_titles(self, view: View) -> tuple[str, str]:
        widget = _widget(view)
        if isinstance(widget, ComposeChart):
            assert isinstance(view, ChartView)
            left, bottom = _chart_axis_titles(_lines(widget))
            return (left, bottom) if view.horizontal else (bottom, left)
        assert isinstance(widget, ComposeHeatmap)
        cells = widget.cells
        first, *_rows, above_last, last = map(cells.line, range(cells.scrollable_size.height))
        # a line of cells has their colors (give the first and the last rows a value), and the
        # columns' names come right under them
        x = "" if above_last.spans else last.plain.strip()
        y = "" if first.spans else first.plain.strip()
        assert (x == "", y == "") == (len(above_last.spans) > 0, len(first.spans) > 0)  # none empty
        return x, y

    def color_legend(self, view: View) -> list[str]:
        legend = _widget(view)
        if isinstance(legend, ComposeHeatmap):
            legend = legend.legend
        assert isinstance(legend, ComposeColorLegend)
        title = [str(legend.title.render())] if legend.title.region.area > 0 else []
        _colors, *ticks = legend.bar.render().plain.split("\n")
        return title + [text for line in ticks for text in line.split()]

    def slices(self, view: View) -> list[str]:
        chart = _widget(view)
        assert isinstance(chart, ComposePieChart)
        lines = chart.legend.render().plain.split("\n")
        return [line.removeprefix("■ ") for line in lines]

    def series_shown(self, view: View) -> list[str]:
        chart = _widget(view)
        assert isinstance(chart, ComposeChart)
        found = (_LEGEND_LINE.search(line) for line in _lines(chart))
        return [match[2] for match in found if match is not None]

    async def click_series(self, view: View, name: str) -> None:
        del view, name
        _skip_click()

    async def click_plot(self, view: View, x: float, y: float) -> None:
        del view, x, y
        _skip_click()

    async def zoom_plot(self, view: View, x: tuple[float, float], y: tuple[float, float]) -> None:
        del view, x, y
        _skip_click()

    def plot_range(self, view: View) -> tuple[float, float]:
        del view
        _skip_click()


def _skip_click() -> NoReturn:
    pytest.skip("a terminal's charts take no click")  # ty: ignore[too-many-positional-arguments]


def _lines(chart: ComposeChart) -> list[str]:
    """Get the lines that `chart` draws, from its title to its axes' titles."""
    drawn = chart.render()
    assert isinstance(drawn, Text)
    return drawn.plain.rstrip("\n").split("\n")


def _chart_axis_titles(lines: list[str]) -> tuple[str, str]:
    """Get the titles of a chart's left and bottom axes, from the line under the plot's border.

    Two spaces part them. The line of the ticks' values comes before, if there are any.
    """
    (border,) = [index for index, line in enumerate(lines) if line.lstrip().startswith("└")]
    place = border + (2 if "┬" in lines[border] else 1)
    line = lines[place] if place < len(lines) else ""
    left = bottom = ""
    for title in re.finditer(r"\S+(?: \S+)*", line):
        if title.start() == 0:
            left = title[0]
        elif title.end() < len(line):  # else that of the right axis
            assert bottom == "", f"which one is the title of the bottom axis? {line!r}"
            bottom = title[0]
    return left, bottom
