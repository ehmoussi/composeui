"""The rule of the color scale's form on every backend: the user's choices make its scale."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from composeui.core.colorscale import ColorPalette, ColorScale, SymlogSpacing
from composeui.core.reactivity import reactive, start_reactions
from composeui.core.view import (
    ColorLegendView,
    ColorScaleDialog,
    ColorScaleForm,
    MainView,
    child,
    define_view,
)
from tests.contracts.support import row_part

if TYPE_CHECKING:
    from tests.contracts.support import Driver


@define_view
class _ColorsMainView(MainView):
    form: ColorScaleForm = child(ColorScaleForm)
    dialog: ColorScaleDialog = child(ColorScaleDialog)
    page_legend: ColorLegendView = child(ColorLegendView)
    dialog_legend: ColorLegendView = child(ColorLegendView)

    @reactive
    def color(self) -> None:
        self.page_legend.scale = self.form.scale
        self.dialog_legend.scale = self.dialog.scale


@pytest.mark.parametrize("place", ["page", "dialog"])
@pytest.mark.asyncio
async def test_the_user_chooses_a_color_scale(driver: Driver, place: str) -> None:
    view = _ColorsMainView()
    form = view.form if place == "page" else view.dialog.content
    start_reactions(view)  # as an app does: a choice shows its own fields
    async with driver.open(view):
        if place == "dialog":
            async with driver.by_code():
                view.dialog.open()
            assert driver.dialog_buttons(view.dialog) == ["Close"]
        legend = view.page_legend if place == "page" else view.dialog_legend
        await driver.pick(row_part(form.palette, "field"), "Cool to warm")
        await driver.pick(row_part(form.spacing, "field"), "Symlog")
        assert form.threshold.is_visible
        await driver.type(row_part(form.threshold, "field"), "5")
        await driver.leave(row_part(form.threshold, "field"))
        await driver.toggle(form.is_inverted)
        await driver.toggle(form.has_bands)
        assert form.bands.is_visible
        await driver.slide(row_part(form.bands, "field"), "start")

        assert form.scale == ColorScale(
            ColorPalette.COOL_TO_WARM.colors,
            spacing=SymlogSpacing(5),
            bands=2,
            is_inverted=True,
        )
        assert legend.scale == form.scale  # at once, while the dialog is open
