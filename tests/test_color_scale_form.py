"""Tests of `ColorScaleForm` and `ColorScaleDialog`: the scale chosen, and what a study saves."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from composeui.core.colorscale import ColorPalette, ColorScale, LogSpacing, SymlogSpacing
from composeui.core.reactivity import reactive
from composeui.core.view import (
    ColorLegendView,
    ColorScaleDialog,
    ColorScaleForm,
    ColorSpacing,
    MainView,
    child,
    define_view,
)

if TYPE_CHECKING:
    from pathlib import Path


@define_view
class _ColorsMainView(MainView):
    extension = ".colors"

    dialog: ColorScaleDialog = child(ColorScaleDialog, initial=ColorScale.rainbow(low=1, high=100))
    legend: ColorLegendView = child(ColorLegendView)

    @reactive
    def color(self) -> None:
        self.legend.scale = self.dialog.scale


@pytest.mark.parametrize(
    "scale",
    [
        ColorScale.sequential(),
        ColorScale.rainbow(bands=5, is_inverted=True),
        ColorScale(ColorPalette.CIVIDIS.colors, low=1, high=10, spacing=LogSpacing()),
        ColorScale.diverging(middle=3, spacing=SymlogSpacing(0.5)),
        ColorScale.sequential(spacing=SymlogSpacing()),
    ],
)
def test_a_form_starts_from_its_scale(scale: ColorScale) -> None:
    assert ColorScaleForm(initial=scale).scale == scale
    assert ColorScaleDialog(initial=scale).scale == scale


def test_a_form_refuses_a_scale_whose_colors_are_no_palette() -> None:
    with pytest.raises(ValueError, match="of a ColorPalette"):
        ColorScaleForm(initial=ColorScale(["#000000", "#123456"]))


@pytest.mark.parametrize(
    ("initial", "has_logarithm"),
    [
        (ColorScale.sequential(low=1), True),
        (ColorScale.sequential(low=0), False),
        (ColorScale.sequential(high=-1), False),
        (ColorScale.diverging(), False),
    ],
)
def test_a_form_proposes_a_logarithm_only_where_the_scale_takes_one(
    initial: ColorScale,
    has_logarithm: bool,
) -> None:
    choices = ColorScaleForm(initial=initial).spacing.values.values()
    assert (ColorSpacing.LOG in choices) is has_logarithm


@pytest.mark.parametrize("threshold", [None, 0.0, -1.0])
def test_a_threshold_left_empty_or_refused_is_the_scale_s_own_choice(
    threshold: float | None,
) -> None:
    form = ColorScaleForm()
    form.spacing.value = ColorSpacing.SYMLOG
    form.threshold.value = threshold
    assert form.scale.spacing == SymlogSpacing()


def test_a_study_saves_the_choices_of_a_dialog_and_nothing_else_of_it(tmp_path: Path) -> None:
    view = _ColorsMainView()
    view._mark_saved()  # noqa: SLF001 (as the app's start does)
    view.dialog.open()
    assert not view.has_unsaved_changes()  # to look isn't to change

    form = view.dialog.content
    form.palette.value = ColorPalette.GRAY
    form.spacing.value = ColorSpacing.LOG
    form.has_bands.is_checked = True
    form.bands.value = 4
    assert view.has_unsaved_changes()
    path = tmp_path / "study.colors"
    view.save_state(path)

    opened = _ColorsMainView()
    opened.load_state(path)
    expected = ColorScale(ColorPalette.GRAY.colors, low=1, high=100, spacing=LogSpacing(), bands=4)
    assert opened.dialog.scale == expected
    assert not opened.dialog.is_visible
    assert opened.dialog.content.bands.is_visible
    saved: dict[str, Any] = dict(view.state_data())
    assert list(saved["dialog"]) == ["content"]

    opened.dialog.title = "Colors of the map"
    opened.reset_state()
    assert opened.dialog.scale == ColorScale.rainbow(low=1, high=100)
    assert opened.dialog.title == "Colors of the map"


@define_view
class _DivergingMainView(MainView):
    dialog: ColorScaleDialog = child(ColorScaleDialog, initial=ColorScale.diverging())


def test_a_study_s_choices_that_the_form_does_not_offer_give_those_of_a_new_study() -> None:
    view = _ColorsMainView()
    view.dialog.content.spacing.value = ColorSpacing.LOG
    view.dialog.content.palette.value = ColorPalette.GRAY
    data = view.state_data()
    content = data["dialog"]["content"]
    content["palette"]["value"] = "Removed"
    content["has_bands"]["is_checked"] = True
    content["bands"].update(maximum=1000, value=1000)  # changed by hand

    opened = _DivergingMainView()
    opened.load_state_data(data)  # a middle takes no logarithm
    form = opened.dialog.content
    assert (form.palette.value, form.spacing.value) == (
        ColorPalette.COOL_TO_WARM,
        ColorSpacing.LINEAR,
    )
    assert form.scale == ColorScale.diverging(bands=20)


@pytest.mark.parametrize("older", [{}, {"dialog": {}}])
def test_a_study_older_than_the_dialog_opens_with_the_app_s_colors(older: dict[str, Any]) -> None:
    view = _ColorsMainView()
    view.dialog.content.palette.value = ColorPalette.GRAY
    view.dialog.content.has_bands.is_checked = True
    view.load_state_data(older)
    assert view.dialog.scale == ColorScale.rainbow(low=1, high=100)
