"""The charts, pie charts, heatmaps and color legends: what a driver does, as the user does."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from composeui.core.view import View


#: the keys of the views that these actions work
VIEWS = frozenset({"chart", "color_legend", "heatmap", "pie_chart"})


class ChartsDriver(Protocol):
    """Reads what the user reads around the drawing; its colors are for each backend's own tests.

    A terminal's charts take no click: there, an action of the mouse skips its test.
    """

    def figure_title(self, view: View) -> str:
        """Read the title over `view`, a chart, a pie, a heatmap, a map or a mesh; "" for none."""
        ...

    def axis_titles(self, view: View) -> tuple[str, str]:
        """Read the titles of the x and y axes of `view`, a chart or a heatmap, with their units.

        "" for an axis without one. A horizontal chart draws its x axis up the left.
        """
        ...

    def color_legend(self, view: View) -> list[str]:
        """Read the title, if any, then the values under the colors of `view`'s legend.

        `view` is a color legend, or a heatmap, a map or a mesh that shows one; [] for none.
        """
        ...

    def slices(self, view: View) -> list[str]:
        """Read the lines of the legend of `view`, a pie, such as "Rent: 500 (50%)"."""
        ...

    def series_shown(self, view: View) -> list[str]:
        """Read the names of the series that `view`, a chart, draws: not those hidden."""
        ...

    async def click_series(self, view: View, name: str) -> None:
        """Click the mark of the series `name` in the legend of `view`, a chart, maybe disabled."""
        ...

    async def click_plot(self, view: View, x: float, y: float) -> None:
        """Click a place of `view`, a chart or a heatmap, maybe disabled, by its axes' values.

        On an axis of names, a name's value is its index.
        """
        ...

    async def zoom_plot(self, view: View, x: tuple[float, float], y: tuple[float, float]) -> None:
        """Drag over a part of `view`, a chart or a heatmap whose drag zooms, to show it alone.

        It ends about there: a mouse moves by whole pixels.
        """
        ...

    def plot_range(self, view: View) -> tuple[float, float]:
        """Read the values of the x axis between which `view`, a chart or a heatmap, draws."""
        ...
