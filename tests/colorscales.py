"""Color scales' legends, shared by the backend tests of `ColorLegendView`."""

from __future__ import annotations

from attrs import Factory

from composeui.core.colorscale import ColorScale
from composeui.core.view import ColorLegendView, MainView, VerticalView, child, define_view


@define_view
class LegendsView(VerticalView):
    #: a scale with its own range
    temperature: ColorLegendView = child(
        ColorLegendView, scale=ColorScale.sequential(low=0, high=10), title="Temperature (K)"
    )
    #: a scale without a range until the app gives it one
    stress: ColorLegendView = child(ColorLegendView, scale=ColorScale.diverging())


@define_view
class ColorsMainView(MainView):
    app_title = "Colors"
    extension = ".colors"

    legends: LegendsView = Factory(LegendsView)
