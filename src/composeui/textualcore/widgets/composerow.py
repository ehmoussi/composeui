"""A row of widgets, each one shorter than the row at its top, middle or bottom."""

from __future__ import annotations

from typing import TYPE_CHECKING

from textual.containers import Horizontal
from textual.layouts.horizontal import HorizontalLayout
from typing_extensions import override

from composeui.core.view import Align

if TYPE_CHECKING:
    from textual.geometry import Size
    from textual.layout import ArrangeResult, Layout, WidgetPlacement
    from textual.widget import Widget


def aligned_offset(free: int, align: Align) -> int:
    """Get how far from the start of `free` cells `align` puts a widget."""
    if align is Align.START:
        return 0
    return free // 2 if align is Align.CENTER else free


def align_line(line: list[WidgetPlacement], align: Align) -> list[WidgetPlacement]:
    """Move each placement of `line` down by `align` in the height of the line's tallest."""
    height = max(_outer_height(placement) for placement in line)
    return [
        placement._replace(
            region=placement.region.translate(
                (0, aligned_offset(height - _outer_height(placement), align))
            )
        )
        for placement in line
    ]


def _outer_height(placement: WidgetPlacement) -> int:
    return placement.region.height + placement.margin.top + placement.margin.bottom


class RowLayout(HorizontalLayout):
    """Textual's horizontal layout, a widget shorter than the row at `vertical_align`.

    Textual's own `align` moves the widgets together, as one block as tall as the row.
    """

    name = "row"

    def __init__(self, *, vertical_align: Align) -> None:
        super().__init__()
        self._vertical_align = vertical_align

    @override
    def arrange(
        self, parent: Widget, children: list[Widget], size: Size, greedy: bool = True
    ) -> ArrangeResult:
        placements = super().arrange(parent, children, size, greedy)
        return align_line(placements, self._vertical_align) if placements else placements


class ComposeRow(Horizontal):
    """A `Horizontal` laying its widgets out with a `RowLayout`, as tall as its tallest."""

    def __init__(self, *children: Widget, vertical_align: Align) -> None:
        super().__init__(*children)
        self.styles.height = "auto"
        self._row = RowLayout(vertical_align=vertical_align)

    @property
    @override
    def layout(self) -> Layout:
        # Textual finds a layout set in the styles by name, among its own
        return self._row
