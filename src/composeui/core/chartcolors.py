"""The colors of the series and slices of the backends drawing charts without a palette."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from composeui.core.view import DrawnSlice

__all__ = []

#: the opacity of a histogram that overlays others (`ChartView.overlaid`): each shows
#: through the others
OVERLAID_OPACITY = 0.55

#: categorical hues, in order, told apart with color blindness too, for a light and for a
#: dark background (each stepped for its background); past them, around again dashed
SERIES_COLORS = {
    False: ("#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"),
    True: ("#3987e5", "#d95926", "#199e70", "#c98500", "#d55181", "#008300", "#9085e9", "#e66767"),
}


def series_color(index: int, *, is_dark: bool) -> str:
    """Get the color of the chart's series at `index`, as ``#rrggbb``."""
    colors = SERIES_COLORS[is_dark]
    return colors[index % len(colors)]


def is_dashed(index: int) -> bool:
    """Tell whether the series at `index` is dashed: the colors went around once already."""
    return index >= len(SERIES_COLORS[False])


#: the color of a pie's rest (`PieChartView.max_slices`): a gray, no part of the palette, for a
#: light and for a dark background
REST_COLORS = {False: "#a3a3a3", True: "#737373"}


def slice_color(drawn: DrawnSlice, *, is_dark: bool) -> str:
    """Get the color of a pie's slice, as ``#rrggbb``: the app's, or the theme's."""
    if drawn.color is not None:
        return drawn.color
    return REST_COLORS[is_dark] if drawn.is_rest else series_color(drawn.index, is_dark=is_dark)
