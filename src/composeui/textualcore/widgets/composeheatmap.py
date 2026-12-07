"""A heatmap in a terminal: its cells as colored character cells, its legend under them."""

from __future__ import annotations

from typing import TYPE_CHECKING

from rich.style import Style
from rich.text import Text
from textual.containers import Vertical
from textual.widgets import Label
from typing_extensions import override

from composeui.core.colorscale import ColorScale
from composeui.core.view import Axis, ColorLegendView, HeatmapGrid, HeatmapView
from composeui.textualcore.widgets.composechartimage import ImageSaving
from composeui.textualcore.widgets.composecolorlegend import ComposeColorLegend
from composeui.textualcore.widgets.composeenlarge import Enlargeable

if TYPE_CHECKING:
    from textual.app import ComposeResult


class ComposeHeatmapCells(ImageSaving):
    """The cells of a grid, as wide and tall as its room allows, the rows' names at their left.

    Each value that fits its cell is written on its middle line, with `show_values`. The
    columns' labels go under the cells, each centered under its column when it fits, then
    the x axis' title; the y axis' title goes over the rows' labels. With the `report`
    extra, its key `s` asks where to save its image, which `image_path_chosen` emits.
    """

    DEFAULT_CSS = """
    ComposeHeatmapCells {
        height: 12;
        min-height: 4;
    }
    """

    def __init__(self) -> None:
        super().__init__()
        self.grid = HeatmapGrid()
        self.scale = ColorScale.sequential()
        self.x = Axis()
        self.y = Axis()
        self.show_values = False
        self.value_format = ""
        self.value_color: str | None = None

    def cell_layout(self) -> tuple[list[int], list[int], list[int]]:
        """Get the rows in the order shown, the columns' widths and the rows' heights.

        The first row of numbers at the bottom, of names at the top. The cells share the
        room left by the rows' labels, the titles and the columns' labels, each as wide or
        as tall as its share of its axis (see `HeatmapGrid.column_edges`), a character at
        least. The heights follow the order shown.
        """
        grid = self.grid
        order = list(range(len(grid.rows)))
        row_edges = grid.row_edges()
        if not grid.has_named_rows:
            order.reverse()
            row_edges.reverse()
        # the y title's line over the cells, the columns' labels and the x title under them
        title_lines = (self.y.label != "") + 1 + (self.x.label != "")
        widths = _sizes(grid.column_edges(), self.size.width - self._label_width() - 1)
        heights = _sizes(row_edges, self.size.height - title_lines)
        return order, widths, heights

    def _label_width(self) -> int:
        return max((len(HeatmapGrid.label_text(label)) for label in self.grid.rows), default=0)

    @override
    def render(self) -> Text:
        grid = self.grid
        if len(grid.columns) == 0 or len(grid.rows) == 0:
            return Text()
        order, widths, heights = self.cell_layout()
        label_width = self._label_width()
        colors = HeatmapView.cell_colors(grid, self.scale)
        lines: list[Text] = []
        if self.y.label != "":
            lines.append(Text(self.y.label))
        for row, height in zip(order, heights):
            name = HeatmapGrid.label_text(grid.rows[row])
            for line in range(height):
                # the row's name on its cells' middle line
                is_middle = line == (height - 1) // 2
                text = Text((name if is_middle else "").rjust(label_width) + " ")
                for column, (color, width) in enumerate(zip(colors[row], widths)):
                    text.append_text(self._cell(row, column, color, width, is_middle=is_middle))
                lines.append(text)
        lines.append(Text(" " * (label_width + 1) + self.column_labels(widths)))
        if self.x.label != "":
            lines.append(Text(self.x.label.center(label_width + 1 + sum(widths))))
        return Text("\n").join(lines)

    def _cell(
        self, row: int, column: int, color: str | None, width: int, *, is_middle: bool
    ) -> Text:
        """Get a line of a cell: its color, and on its middle line its value, if it fits."""
        if color is None:
            return Text(" " * width)
        style = Style(bgcolor=color)
        value = self.grid.values[row][column]
        written = HeatmapView.value_text(value, self.value_format) if self.show_values else ""
        if not is_middle or written == "" or len(written) > width:
            return Text(" " * width, style=style)
        ink = HeatmapView.value_ink(color, self.value_color)
        return Text(written.center(width), style=Style(color=ink, bgcolor=color))

    def column_labels(self, widths: list[int]) -> str:
        """Get the line of the columns' labels, each centered under its column if it fits."""
        width = sum(widths)
        cells = [" "] * width
        free = 0  # the first character after the last label and its space
        left = 0  # where the column starts
        for label, column_width in zip(self.grid.columns, widths):
            text = HeatmapGrid.label_text(label)
            start = min(max(left + (column_width - len(text)) // 2, 0), width - len(text))
            if start >= free and len(text) <= width:
                cells[start : start + len(text)] = text
                free = start + len(text) + 1
            left += column_width
        return "".join(cells)


def _sizes(edges: list[float], room: int) -> list[int]:
    """Get the characters of each cell between `edges`, sharing `room` by their spans.

    Rounded where each cell ends, so the sizes add up to `room`; a character at least.
    `edges` holds a cell at least: `render` draws no empty grid.
    """
    span = edges[-1] - edges[0]
    ends = [round((edge - edges[0]) / span * max(room, 0)) for edge in edges]
    return [max(1, end - start) for start, end in zip(ends, ends[1:])]


class ComposeHeatmap(Enlargeable, Vertical):
    """A heatmap: its title, its cells (`ComposeHeatmapCells`) and its scale's legend."""

    DEFAULT_CSS = """
    ComposeHeatmap {
        height: auto;
        width: 1fr;
        & > .heatmap-title {
            width: 1fr;
            content-align: center middle;
            text-style: bold;
        }
    }
    """

    def __init__(self) -> None:
        super().__init__()
        self.title = Label(markup=False, classes="heatmap-title")
        self.title.display = False
        self.cells = ComposeHeatmapCells()
        self.legend = ComposeColorLegend()

    @override
    def compose(self) -> ComposeResult:
        yield self.title
        yield self.cells
        yield self.legend

    def set_title(self, title: str) -> None:
        self.title.update(title)
        self.title.display = title != ""

    def redraw(self) -> None:
        """Draw the cells again, and the legend of their scale's range."""
        cells = self.cells
        cells.refresh()
        span = HeatmapView.color_range(cells.grid, cells.scale)
        self.legend.bar.set_scale(
            cells.scale, ColorLegendView.marks(cells.scale, *(span or (None, None)))
        )
