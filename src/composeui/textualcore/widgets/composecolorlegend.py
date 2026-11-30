"""A color scale's legend: its title, its colors in a row of cells, and its ticks under them."""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from rich.style import Style
from rich.text import Text
from textual.containers import Vertical
from textual.widget import Widget
from textual.widgets import Label
from typing_extensions import override

if TYPE_CHECKING:
    from textual.app import ComposeResult

    from composeui.core.colorscale import ColorScale


class ComposeColorBar(Widget):
    """A row of cells colored from a scale's first color to its last, its ticks' texts under it.

    `set_scale` gives the scale and the ticks: where each falls, from 0 to 1, and its text.
    A tick's text that would overlap the one before it is left out.
    """

    DEFAULT_CSS = """
    ComposeColorBar {
        height: 2;
        width: 1fr;
        &.-no-ticks {
            height: 1;
        }
    }
    """

    def __init__(self) -> None:
        super().__init__()
        self.scale: Optional[ColorScale] = None
        self.marks: list[tuple[float, str]] = []

    def set_scale(self, scale: ColorScale, marks: list[tuple[float, str]]) -> None:
        self.scale, self.marks = scale, marks
        self.set_class(len(marks) == 0, "-no-ticks")
        self.refresh()

    @override
    def render(self) -> Text:
        width = max(self.size.width, 2)
        if self.scale is None:  # never drawn before its renderer's refresh
            return Text()  # pragma: no cover
        bar = Text()
        for color in self.scale.table(width):
            bar.append(" ", Style(bgcolor=color))
        if len(self.marks) == 0:
            return bar
        return Text("\n").join([bar, Text(self.tick_line(width))])

    def tick_line(self, width: int) -> str:
        """Get the line of the ticks' texts, each centered under its place on the bar."""
        cells = [" "] * width
        free = 0  # the first cell after the last text and its space
        for position, text in self.marks:
            start = round(position * (width - 1) - (len(text) - 1) / 2)
            start = min(max(start, 0), width - len(text))
            if start >= free:  # else it would touch the text before, or not fit
                cells[start : start + len(text)] = text
                free = start + len(text) + 1
        return "".join(cells)


class ComposeColorLegend(Vertical):
    """A color scale's legend: its title over the row of its colors (`ComposeColorBar`)."""

    DEFAULT_CSS = """
    ComposeColorLegend {
        height: auto;
        width: 1fr;
    }
    """

    def __init__(self) -> None:
        super().__init__()
        self.title = Label(markup=False)
        self.title.display = False
        self.bar = ComposeColorBar()

    @override
    def compose(self) -> ComposeResult:
        yield self.title
        yield self.bar

    def set_title(self, title: str) -> None:
        """Show `title` over the colors; an empty one hides it."""
        self.title.update(title)
        self.title.display = title != ""
