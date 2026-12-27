"""The series of the charts: the points and their marks, the histograms, and the curves."""

from __future__ import annotations

from collections.abc import Iterable, Mapping

import attrs
import composeui as cui
import numpy as np

from campaign import TIMES, Campaign
from runs import COST, KEPT, MASS, PRESSURE, REJECTED, TEMPERATURE, Range, curve

SHOWN_COLOR, KEPT_COLOR, REJECTED_COLOR = "#3b82f6", "#15803d", "#c2410c"
CURRENT_COLOR, POINTED_COLOR, SELECTION_COLOR = "#111827", "#d946ef", "#475569"
CURVE_COLOR = "#64748b"  # the current run off the blue points: it shows on a dark page too

#: the size of the plot of a chart of points, in pixels: its height, and its width in a window of
#: 1440 pixels. ComposeUI does not tell the width: in a wider window, NEAR and the marks stretch
PLOT_WIDTH, PLOT_HEIGHT = 462, 153
#: the size of the marks of the current and of the pointed run, in pixels
MARK_SIZE = 15
NEAR = 10


@attrs.frozen
class PointsAxes:
    """The columns of a chart of points, and the ends of its axes: those of their sliders."""

    x: str
    y: str
    x_limits: Range
    y_limits: Range

    @property
    def pixel(self) -> tuple[float, float]:
        """The width and the height of a pixel, in the values of the axes."""
        return (
            (self.x_limits[1] - self.x_limits[0]) / PLOT_WIDTH,
            (self.y_limits[1] - self.y_limits[0]) / PLOT_HEIGHT,
        )


MASS_AXES = PointsAxes(MASS, TEMPERATURE, (0, 500), (25, 180))
PRESSURE_AXES = PointsAxes(PRESSURE, COST, (0, 400), (0, 20))


@attrs.frozen
class Selection:
    x: Range
    y: Range


def points_series(
    campaign: Campaign,
    axes: PointsAxes,
    shown: np.ndarray,
    decisions: Mapping[int, str],
    selection: Selection | None,
    current: int | None,
    pointed: int | None,
) -> list[cui.AnySeries]:
    """Get the series of a chart of points, the last ones on top.

    Always as many, empty or not: the page then moves its chart instead of drawing a new one.
    """
    x, y = campaign.columns[axes.x], campaign.columns[axes.y]
    decided = np.zeros(len(campaign), dtype=np.int8)
    for run, value in decisions.items():
        decided[run - 1] = 1 if value == KEPT else 2
    has_results = ~np.isnan(x)
    plain, kept, rejected = (np.flatnonzero(shown & has_results & (decided == n)) for n in range(3))
    return [
        _points("Run", x, y, plain, SHOWN_COLOR),
        _points(KEPT, x, y, kept, KEPT_COLOR),
        _points(REJECTED, x, y, rejected, REJECTED_COLOR),
        _line("Area", _rectangle(selection), SELECTION_COLOR),
        _line("Current", _mark(campaign, axes, current), CURRENT_COLOR),
        _line("Pointed", _mark(campaign, axes, pointed), POINTED_COLOR),
    ]


def _points(
    name: str, x: np.ndarray, y: np.ndarray, runs: np.ndarray, color: str
) -> cui.AnySeries:
    """Draw the runs, by their positions."""
    runs = runs[np.argsort(x[runs])]
    return cui.Series.scatter(name, x[runs], y[runs], color=color)


def _line(
    name: str, points: tuple[Iterable[float], Iterable[float]], color: str
) -> cui.AnySeries:
    return cui.Series.line(name, *points, color=color, style=cui.LineStyle.SOLID)


def _rectangle(selection: Selection | None) -> tuple[list[float], list[float]]:
    """Get the corners in order, the first one again at the end."""
    if selection is None:
        return [], []
    (left, right), (low, high) = selection.x, selection.y
    return [left, right, right, left, left], [low, low, high, high, low]


def _mark(campaign: Campaign, axes: PointsAxes, run: int | None) -> tuple[list[float], list[float]]:
    """Get a line that fills a diamond around a run: a chart's dots all have one size."""
    if run is None or np.isnan(campaign.columns[axes.x][run - 1]):
        return [], []
    x, y = (float(campaign.columns[name][run - 1]) for name in (axes.x, axes.y))
    width, height = axes.pixel
    across = np.linspace(-1, 1, 2 * MARK_SIZE + 1)
    up = (1 - np.abs(across)) * np.where(np.arange(len(across)) % 2, 1, -1)
    half = MARK_SIZE / 2
    return (x + across * half * width).tolist(), (y + up * half * height).tolist()


def find_near(
    campaign: Campaign, axes: PointsAxes, shown: np.ndarray, place: tuple[float, float]
) -> int | None:
    """Get the nearest run shown within 10 pixels of a place of a chart."""
    width, height = axes.pixel
    across = (campaign.columns[axes.x] - place[0]) / width
    up = (campaign.columns[axes.y] - place[1]) / height
    distances = np.where(shown, np.hypot(across, up), np.nan)
    if not (distances <= NEAR).any():
        return None
    return int(np.nanargmin(distances)) + 1


def histogram_series(values: np.ndarray, edges: np.ndarray) -> list[cui.AnySeries]:
    heights = cui.histogram(values, edges)
    return [cui.Series.histogram("Runs", edges, heights, color=SHOWN_COLOR)]


def curve_series(size: str, current: int | None, pointed: int | None) -> list[cui.AnySeries]:
    runs = (("Current", current, CURVE_COLOR), ("Pointed", pointed, POINTED_COLOR))
    return [
        _line(name, ([], []) if run is None else (TIMES, curve(size, run)), color)
        for name, run, color in runs
    ]
