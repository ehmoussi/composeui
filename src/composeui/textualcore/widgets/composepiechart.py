"""A pie chart in a terminal: its slices in half blocks, their legend beside them."""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from rich.style import Style
from rich.text import Text
from textual.containers import Horizontal
from textual.widget import Widget
from textual.widgets import Label
from typing_extensions import override

from composeui.core.chartcolors import slice_color
from composeui.core.view import PieChartView
from composeui.textualcore.widgets.composechartimage import ImageSaving
from composeui.textualcore.widgets.composeenlarge import Enlargeable

if TYPE_CHECKING:
    from textual.app import ComposeResult

    from composeui.core.view import DrawnSlice

#: the rows a pie takes without a height of its view's
DEFAULT_PIE_ROWS = 12


class ComposePie(Widget):
    """The slices of a pie, clockwise from the top, two pixels a cell (``▀``).

    A cell is about twice as tall as wide, so its two halves are about square: the pie
    is round in twice as many columns as rows.
    """

    DEFAULT_CSS = f"""
    ComposePie {{
        height: {DEFAULT_PIE_ROWS};
        width: {2 * DEFAULT_PIE_ROWS};
    }}
    """

    def __init__(self) -> None:
        super().__init__()
        self.drawn: list[DrawnSlice] = []
        self.hole = 0.0

    def pixel_slice(self, column: int, pixel_row: int) -> Optional[DrawnSlice]:
        """Get the slice of a pixel, a half of a cell from the top; None off the pie."""
        width, pixel_rows = self.size.width, 2 * self.size.height
        # never 0: `render` asks only for the pixels of the widget's cells
        diameter = min(width, pixel_rows)
        radius = diameter / 2
        x = (column + 0.5 - (width - diameter) / 2 - radius) / radius
        y = (radius - (pixel_row + 0.5 - (pixel_rows - diameter) / 2)) / radius
        return PieChartView.slice_at(self.drawn, x, y, self.hole)

    @override
    def render(self) -> Text:
        is_dark = self.app.current_theme.dark
        lines: list[Text] = []
        for row in range(self.size.height):
            line = Text()
            for column in range(self.size.width):
                top, bottom = (self.pixel_slice(column, 2 * row + half) for half in (0, 1))
                top_color = None if top is None else slice_color(top, is_dark=is_dark)
                bottom_color = None if bottom is None else slice_color(bottom, is_dark=is_dark)
                if top_color is not None:
                    line.append("▀", Style(color=top_color, bgcolor=bottom_color))
                elif bottom_color is not None:
                    line.append("▄", Style(color=bottom_color))
                else:
                    line.append(" ")
            lines.append(line)
        return Text("\n").join(lines)


class ComposePieLegend(Widget):
    """The legend of a pie: a line per slice, its color's square, name, value and share."""

    DEFAULT_CSS = """
    ComposePieLegend {
        height: auto;
        width: auto;
        margin-left: 2;
    }
    """

    def __init__(self) -> None:
        super().__init__()
        self.drawn: list[DrawnSlice] = []

    def texts(self) -> list[str]:
        """Get its lines, a slice's each, as "Rent: 1200 (40%)"."""
        return [f"{drawn.name}: {drawn.text}" for drawn in self.drawn]

    @override
    def render(self) -> Text:
        is_dark = self.app.current_theme.dark
        return Text("\n").join(
            Text.assemble(("■ ", Style(color=slice_color(drawn, is_dark=is_dark))), text)
            for drawn, text in zip(self.drawn, self.texts())
        )


class ComposePieChart(ImageSaving, Enlargeable):
    """A pie chart: its title over its slices (`ComposePie`) and their legend.

    With the `report` extra, its key `s` asks where to save its image, which
    `image_path_chosen` emits.
    """

    DEFAULT_CSS = """
    ComposePieChart {
        height: auto;
        width: 1fr;
        & > Horizontal {
            height: auto;
        }
    }
    """

    def __init__(self) -> None:
        super().__init__()
        self.title = Label(markup=False)
        self.title.display = False
        self.pie = ComposePie()
        self.legend = ComposePieLegend()

    @override
    def compose(self) -> ComposeResult:
        yield self.title
        with Horizontal():
            yield self.pie
            yield self.legend

    def set_title(self, title: str) -> None:
        """Show `title` over the pie; an empty one hides it."""
        self.title.update(title)
        self.title.display = title != ""

    def set_slices(self, drawn: list[DrawnSlice], hole: float) -> None:
        """Draw the slices, with a hole of this part of the radius, and list them."""
        self.pie.drawn, self.pie.hole = drawn, hole
        self.legend.drawn = drawn
        self.pie.refresh()
        self.legend.refresh(layout=True)

    def set_rows(self, rows: int) -> None:
        """Make the pie this many rows tall, and round: twice as many columns."""
        self.pie.styles.height = rows
        self.pie.styles.width = 2 * rows
