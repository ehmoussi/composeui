"""A row of widgets that wraps onto the next line when the row is full."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from textual.geometry import Region
from textual.layouts.horizontal import HorizontalLayout
from textual.widget import Widget
from typing_extensions import override

from composeui.core._views.containers import aligned_offset
from composeui.core.view import Align
from composeui.textualcore.widgets.composerow import align_line

if TYPE_CHECKING:
    from textual.geometry import Size
    from textual.layout import ArrangeResult, Layout, WidgetPlacement


class FlowLayout(HorizontalLayout):
    """A layout of widgets side by side, each as wide as its content, wrapping at the edge.

    Textual has none built in. The horizontal layout sizes each widget; this one then
    breaks its row into lines no wider than the container. `align` packs each line at the
    container's left, middle or right, and `vertical_align` puts a widget shorter than its
    line at the line's top, middle or bottom.
    """

    name = "flow"

    def __init__(self, *, align: Align = Align.START, vertical_align: Align = Align.START) -> None:
        super().__init__()
        self._align = align
        self._vertical_align = vertical_align

    @override
    def arrange(
        self, parent: Widget, children: list[Widget], size: Size, greedy: bool = True
    ) -> ArrangeResult:
        lines: list[list[WidgetPlacement]] = []
        x = 0
        for placement in super().arrange(parent, children, size, greedy):
            width = _outer_width(placement)
            if not lines or (lines[-1] and x + width > size.width):
                lines.append([])
                x = 0
            lines[-1].append(placement)
            x += width
        placements: ArrangeResult = []
        y = 0
        for line in lines:
            x = aligned_offset(size.width - sum(map(_outer_width, line)), self._align)
            height = 0
            moved_line: list[WidgetPlacement] = []
            for placement in line:
                margin, region = placement.margin, placement.region
                moved = Region(x + margin.left, y + margin.top, region.width, region.height)
                moved_line.append(placement._replace(region=moved))
                x += _outer_width(placement)
                height = max(height, region.height + margin.top + margin.bottom)
            placements.extend(align_line(moved_line, self._vertical_align))
            y += height
        return placements

    @override
    def get_content_width(self, widget: Widget, container: Size, viewport: Size) -> int:
        # as wide as its widgets on one line, as a row, up to the room it has: Textual's
        # own measure lays them out in no width, a widget a line
        one_line = super().arrange(widget, list(widget.displayed_children), container)
        width = max(
            (placement.region.right + placement.margin.right for placement in one_line),
            default=0,
        )
        return at_most(width, container)


def at_most(width: int, container: Size) -> int:
    """Get the `width` of a widget's content, or the room that its `container` has if it's less.

    No room at all is a container that asks for its children's best width, such as a dialog as
    wide as its content: the whole width then.
    """
    return min(width, container.width) if container.width else width


def _outer_width(placement: WidgetPlacement) -> int:
    return placement.region.width + placement.margin.left + placement.margin.right


class ComposeFlow(Widget):
    """A container laying its widgets out with a `FlowLayout`, as tall as its lines."""

    DEFAULT_CSS: ClassVar[str] = """
    ComposeFlow {
        width: 1fr;
        height: auto;
        overflow: hidden hidden;
    }
    """

    def __init__(
        self, *children: Widget, align: Align = Align.START, vertical_align: Align = Align.START
    ) -> None:
        super().__init__(*children)
        self._flow = FlowLayout(align=align, vertical_align=vertical_align)

    @property
    @override
    def layout(self) -> Layout:
        # Textual finds a layout set in the styles by name, among its own
        return self._flow
