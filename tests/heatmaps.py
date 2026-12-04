"""Heatmaps of names and of numbers, shared by the backend tests."""

from __future__ import annotations

from attrs import Factory

from composeui.core.colorscale import ColorScale
from composeui.core.view import (
    Axis,
    HeatmapGrid,
    HeatmapView,
    MainView,
    VerticalView,
    child,
    define_view,
)

#: pickups by day and hour: names down the side, the first at the top; one cell empty
PICKUPS = HeatmapGrid(
    [[10, 20, 30, 40], [50, None, 70, 80], [0, 5, 15, 100]],
    columns=["0h", "6h", "12h", "18h"],
    rows=["Mon", "Tue", "Wed"],
)
#: a stress over a sweep of two parameters: numbers, the columns' cells of other widths
SWEEP = HeatmapGrid([[-2.0, 0.0, 1.0], [-1.0, 0.5, 2.0]], columns=[1, 2, 4], rows=[10, 20])


@define_view
class HeatmapsView(VerticalView):
    pickups: HeatmapView = child(
        HeatmapView,
        title="Pickups",
        x=Axis("Hour"),
        y=Axis("Day"),
        legend_title="Pickups",
        show_values=True,
        grid=PICKUPS,
        height=300,
    )
    sweep: HeatmapView = child(
        HeatmapView,
        title="Stress",
        x=Axis("Length", unit="m"),
        y=Axis("Load", unit="kN"),
        legend_title="Stress (MPa)",
        color_scale=ColorScale.diverging(),
        grid=SWEEP,
        height=300,
    )


@define_view
class HeatmapsMainView(MainView):
    app_title = "Heatmaps"

    heatmaps: HeatmapsView = Factory(HeatmapsView)
