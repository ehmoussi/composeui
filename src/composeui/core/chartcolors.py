"""The colors of the series and slices of the backends drawing charts without a palette."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from composeui.core.view import DrawnSlice

__all__ = []

#: the opacity of a histogram that overlays others (`ChartView.overlaid`): each shows
#: through the others
OVERLAID_OPACITY = 0.55

#: categorical hues, in order, muted to sit beside the theme's ink, told apart with color
#: blindness too, for a light and for a dark background (each stepped for its background); past
#: them, around again: dashed lines and triangles for dots, or larger dots in a terminal. The
#: web's are `css/app.css`'s ``--cui-series-*`` (a test checks the copy).
SERIES_COLORS = {
    False: ("#3a6ea5", "#d0632b", "#2a9d8f", "#b8860b", "#b5577e", "#5f8a2e", "#7563c7", "#c44536"),
    True: ("#5b8fd0", "#e07a45", "#3bb3a3", "#bf9028", "#d0739a", "#7fa84a", "#9488e0", "#e0675a"),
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
