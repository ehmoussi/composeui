"""A heatmap in a terminal: its cells as colored character cells, its legend under them."""

from __future__ import annotations

import bisect
import itertools
from typing import TYPE_CHECKING

from rich.style import Style
from rich.text import Text
from textual.actions import SkipAction
from textual.containers import Vertical
from textual.geometry import Size
from textual.scroll_view import ScrollView
from textual.strip import Strip
from textual.widgets import Label
from typing_extensions import override

from composeui.core.colorscale import ColorScale
from composeui.core.view import Axis, ColorLegendView, HeatmapGrid, HeatmapView
from composeui.textualcore.widgets.composechartimage import ImageSaving
from composeui.textualcore.widgets.composecolorlegend import ComposeColorLegend
from composeui.textualcore.widgets.composeenlarge import Enlargeable

if TYPE_CHECKING:
    from textual.app import ComposeResult


class ComposeHeatmapCells(ImageSaving, ScrollView):
    """The cells of a grid, as wide and tall as its room allows, the rows' names at their left.

    Each value that fits its cell is written on its middle line, with `show_values`. The
    columns' labels go under the cells, each centered under its column when it fits, then
    the x axis' title; the y axis' title goes over the rows' labels. The cells of a grid
    larger than its room scroll, a character at least each; the labels and the titles stay in
    view, in step with them. With the `report` extra, its key `s` asks where to save its image,
    which `image_path_chosen` emits.
    """

    DEFAULT_CSS = """
    ComposeHeatmapCells {
        height: 12;
        /* a line of cells between the titles, the labels and a scrollbar */
        min-height: 5;
        /* `ScrollView`'s own, which Textual reads from the first base class only */
        overflow: auto auto;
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
        #: the cells' colors, once a line needs them after a change
        self._colors: list[list[str | None]] | None = None
        #: the rows in the order shown
        self._order: list[int] = []
        #: where each column and each row shown starts, in characters, then where the last ends
        self._column_ends: list[int] = [0]
        self._row_ends: list[int] = [0]
        #: the characters left of the cells: the rows' names and a space
        self._margin = 0
        #: the columns' labels written, each with where it starts
        self._labels: list[tuple[int, str]] = []

    def redraw(self) -> None:
        """Draw the cells again, after a change of the grid or of how it shows."""
        self._colors = None
        self._lay_out()
        self.refresh()

    def on_resize(self) -> None:
        self._lay_out()

    @override
    def action_scroll_home(self) -> None:
        self._leave_to_page()
        super().action_scroll_home()

    @override
    def action_scroll_end(self) -> None:
        self._leave_to_page()
        super().action_scroll_end()

    def _leave_to_page(self) -> None:
        """Leave Home and End to the page around cells that don't scroll down, as Down does."""
        if not self.allow_vertical_scroll:
            raise SkipAction

    def _lay_out(self) -> None:
        """Place the cells and their labels, and tell Textual how far they scroll.

        The first row of numbers at the bottom, of names at the top. The cells share the
        room left by the rows' labels, the titles and the columns' labels, each as wide or
        as tall as its share of its axis (see `HeatmapGrid.column_edges`), a character at
        least.
        """
        grid = self.grid
        if len(grid.columns) == 0 or len(grid.rows) == 0:
            self.virtual_size = Size(0, 0)
            return
        self._order = list(range(len(grid.rows)))
        row_edges = grid.row_edges()
        if not grid.has_named_rows:
            self._order.reverse()
            row_edges.reverse()
        column_edges = grid.column_edges()
        names = (HeatmapGrid.label_text(label) for label in grid.rows)
        # names too long are cut: the cells keep a quarter of the width, and a character beside a
        # scrollbar, else none would show
        width = self.content_size.width
        most = min(width * 3 // 4, width - self.styles.scrollbar_size_vertical - 1)
        margin = self._margin = min(max(map(len, names)) + 1, max(most, 2))
        # without the scrollbars: those that this layout needs, not those shown now
        room_width = width - margin
        room_height = self.content_size.height - self._title_lines()
        widths, heights = _sizes(column_edges, room_width), _sizes(row_edges, room_height)
        # a scrollbar takes room from the other axis, which can then need its own
        if sum(heights) > room_height:
            room_width -= self.styles.scrollbar_size_vertical
            widths = _sizes(column_edges, room_width)
        if sum(widths) > room_width:
            room_height -= self.styles.scrollbar_size_horizontal
            heights = _sizes(row_edges, room_height)
        self._column_ends = [0, *itertools.accumulate(widths)]
        self._row_ends = [0, *itertools.accumulate(heights)]
        self._labels = self._placed_labels()
        self.virtual_size = Size(
            margin + self._column_ends[-1], self._title_lines() + self._row_ends[-1]
        )

    def _title_lines(self) -> int:
        """Count the y title's line over the cells, the columns' labels and the x title under."""
        return (self.y.label != "") + 1 + (self.x.label != "")

    def _placed_labels(self) -> list[tuple[int, str]]:
        """Get the columns' labels, each centered under its column, that don't touch another."""
        placed: list[tuple[int, str]] = []
        end = self._column_ends[-1]
        free = 0  # the first character after the last label and its space
        for label, (left, right) in zip(
            self.grid.columns, zip(self._column_ends, self._column_ends[1:])
        ):
            text = HeatmapGrid.label_text(label)
            start = min(max(left + (right - left - len(text)) // 2, 0), end - len(text))
            if start >= free:
                placed.append((start, text))
                free = start + len(text) + 1
        return placed

    @override
    def render_line(self, y: int) -> Strip:
        style = self.rich_style
        text = self.line(y)
        text.no_wrap = True
        segments = text.render(self.app.console)
        width = self.scrollable_size.width
        return Strip(segments).adjust_cell_length(width).apply_style(style)

    def line(self, y: int) -> Text:
        """Get the line `y` of those shown: a title, a line of the cells or the columns' labels."""
        grid = self.grid
        if len(grid.columns) == 0 or len(grid.rows) == 0:
            return Text()
        width, height = self.scrollable_size
        margin = self._margin
        if self.x.label != "":
            height -= 1
            if y == height:
                return Text(self.x.label.center(min(width, margin + self._column_ends[-1])))
        if y == height - 1:
            return Text(" " * margin + self._labels_shown(width - margin))
        if self.y.label != "":
            if y == 0:
                return Text(self.y.label)
            y -= 1
        return self._cells_line(y + self.scroll_offset.y, width - margin)

    def _cells_line(self, y: int, width: int) -> Text:
        """Get the line `y` of the cells, its row's name first, then `width` characters."""
        if y >= self._row_ends[-1]:
            return Text()
        if self._colors is None:
            self._colors = HeatmapView.cell_colors(self.grid, self.scale)
        shown = bisect.bisect_right(self._row_ends, y) - 1
        row = self._order[shown]
        top, bottom = self._row_ends[shown], self._row_ends[shown + 1]
        # the row's name on its cells' middle line
        is_middle = y - top == (bottom - top - 1) // 2
        name = HeatmapGrid.label_text(self.grid.rows[row]) if is_middle else ""
        if len(name) >= self._margin:
            name = name[: self._margin - 2] + "…"
        text = Text(name.rjust(self._margin - 1) + " ")
        start = self.scroll_offset.x
        stop = min(start + width, self._column_ends[-1])
        column = bisect.bisect_right(self._column_ends, start) - 1
        while start < stop:
            left, right = self._column_ends[column], self._column_ends[column + 1]
            shown_part = (start - left, min(right, stop) - left)
            text.append_text(self._cell(row, column, right - left, shown_part, is_middle=is_middle))
            start = right
            column += 1
        return text

    def _cell(
        self, row: int, column: int, width: int, part: tuple[int, int], *, is_middle: bool
    ) -> Text:
        """Get the `part` in view of a cell's line: its color, and its value on the middle line.

        A value wider than its cell isn't written, nor one that an edge cuts: it would mislead.
        """
        assert self._colors is not None
        color = self._colors[row][column]
        start, stop = part
        if color is None:
            return Text(" " * (stop - start))
        value = self.grid.values[row][column]
        written = ""
        if is_middle and self.show_values:
            written = HeatmapView.value_text(value, self.value_format)
        left = (width - len(written)) // 2
        if written == "" or left < start or left + len(written) > stop:
            return Text(" " * (stop - start), style=Style(bgcolor=color))
        ink = HeatmapView.value_ink(color, self.value_color)
        line = (" " * (left - start) + written).ljust(stop - start)
        return Text(line, style=Style(color=ink, bgcolor=color))

    def _labels_shown(self, width: int) -> str:
        """Get the line of the columns' labels in view: a label cut by an edge would mislead."""
        first = self.scroll_offset.x
        line = ""
        for start, text in self._labels:
            if start >= first and start + len(text) <= first + width:
                line = line.ljust(start - first) + text
        return line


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
        cells.redraw()
        span = HeatmapView.color_range(cells.grid, cells.scale)
        self.legend.bar.set_scale(
            cells.scale, ColorLegendView.marks(cells.scale, *(span or (None, None)))
        )
