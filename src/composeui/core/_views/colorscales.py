"""The form, and the dialog of it, where the user chooses a color scale."""

from __future__ import annotations

import enum
import math
from typing import Any, Optional, Union

import attrs
from typing_extensions import assert_never, override

from composeui.core._views.base import OMIT, UI_TEXT, child, define_view
from composeui.core._views.choices import TValue
from composeui.core._views.controls import SwitchView
from composeui.core._views.dialogs import ContentDialogView, DialogKind
from composeui.core._views.forms import (
    FormComboBoxView,
    FormFloatInputView,
    FormLabel,
    FormSliderView,
    FormView,
)
from composeui.core.colorscale import (
    FEWEST_BANDS,
    MOST_BANDS,
    ColorPalette,
    ColorScale,
    LogSpacing,
    SymlogSpacing,
)
from composeui.core.reactivity import follow
from composeui.core.translation import T


class ColorSpacing(enum.Enum):
    """How the user spaces the colors in a `ColorScaleForm`."""

    #: evenly
    LINEAR = enum.auto()
    #: by the logarithm, for values over 0 (`LogSpacing`)
    LOG = enum.auto()
    #: by the logarithm on both sides of 0 (`SymlogSpacing`)
    SYMLOG = enum.auto()


#: the bands that the form proposes, until the user sets their number
_USUAL_BANDS = 8


def _check_palette(_view: object, _attribute: attrs.Attribute[Any], scale: ColorScale) -> None:
    if all(palette.colors != scale.colors for palette in ColorPalette):
        msg = "Cannot start a ColorScaleForm from these colors: give the ones of a ColorPalette."
        raise ValueError(msg)


@define_view
class _StartingComboBoxView(FormComboBoxView[TValue]):
    """A choice that is never empty: a study's choice no longer offered gives `start`."""

    #: the choice of a new study
    start: Optional[TValue] = attrs.field(default=None, metadata={OMIT: True})

    @override
    def load_choice(self, saved: Optional[str]) -> None:
        super().load_choice(saved)
        if self.value is None:
            self.value = self.start


@define_view
class ColorScaleForm(FormView):
    """A form where the user chooses a color scale: its palette, its spacing and its bands.

    `scale` is the scale chosen: a reactive method of the app gives it to the views to color,
    e.g. ``self.map.color_scale = self.colors.scale``. The form starts from `initial`, whose
    `low`, `high` and `middle` stay in each scale chosen. A study saves the user's choices.
    """

    _renderer_key = "form"

    #: the scale to start from, with the colors of a `ColorPalette`. Its ends and its middle are the
    #: app's: the form doesn't show them. With a `middle`, it proposes no logarithm
    initial: ColorScale = attrs.field(
        factory=ColorScale.sequential,
        validator=_check_palette,
        on_setattr=attrs.setters.frozen,
        metadata={OMIT: True},
    )
    palette: _StartingComboBoxView[ColorPalette] = child(
        _StartingComboBoxView[ColorPalette],
        label=T("Palette"),
        values={
            T("Viridis"): ColorPalette.VIRIDIS,
            T("Cividis"): ColorPalette.CIVIDIS,
            T("Inferno"): ColorPalette.INFERNO,
            T("Gray"): ColorPalette.GRAY,
            T("Rainbow"): ColorPalette.TURBO,
            T("Cool to warm"): ColorPalette.COOL_TO_WARM,
        },
    )
    spacing: _StartingComboBoxView[ColorSpacing] = child(
        _StartingComboBoxView[ColorSpacing], label=T("Spacing")
    )
    #: the threshold of the symlog; empty or 0: the scale's own choice
    threshold: FormFloatInputView = child(
        FormFloatInputView,
        label=FormLabel(
            T("Linear below"),
            T(
                "Smaller values, without their sign, are about evenly spaced. "
                "Leave it empty for a thousandth of the largest value."
            ),
        ),
        minimum=0.0,
        placeholder=T("Automatic"),
    )
    is_inverted: SwitchView = child(SwitchView, text=T("Invert the colors"))
    has_bands: SwitchView = child(SwitchView, text=T("Color bands"))
    bands: FormSliderView = child(
        FormSliderView,
        label=T("Number of bands"),
        minimum=FEWEST_BANDS,
        maximum=MOST_BANDS,
        value=_USUAL_BANDS,
    )

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        initial = self.initial
        self.palette.value = next(p for p in ColorPalette if p.colors == initial.colors)
        choices: dict[str, ColorSpacing] = {T("Linear"): ColorSpacing.LINEAR}
        if _takes_logarithm(initial):
            choices[T("Logarithmic")] = ColorSpacing.LOG
        choices[T("Symlog")] = ColorSpacing.SYMLOG
        self.spacing.values = choices
        if isinstance(initial.spacing, SymlogSpacing):
            self.spacing.value = ColorSpacing.SYMLOG
            self.threshold.value = initial.spacing.threshold
        else:
            self.spacing.value = (
                ColorSpacing.LINEAR if initial.spacing is None else ColorSpacing.LOG
            )
        self.palette.start, self.spacing.start = self.palette.value, self.spacing.value
        # not a reactive method, which would track the fields of the apps without this form
        follow(self, "show_threshold", self._show_threshold)
        self.is_inverted.is_checked = initial.is_inverted
        self.has_bands.is_checked = initial.bands is not None
        if initial.bands is not None:
            self.bands.value = initial.bands
        self.has_bands.shows(self.bands)

    def _show_threshold(self) -> None:
        self.threshold.is_visible = self.spacing.value is ColorSpacing.SYMLOG

    @property
    def scale(self) -> ColorScale:
        """Get the scale that the user chose, with the ends and the middle of `initial`."""
        return attrs.evolve(
            self.initial,
            colors=self.initial.colors if self.palette.value is None else self.palette.value.colors,
            spacing=self._spacing(self.spacing.value),
            # a study changed by hand can give the slider other limits
            bands=min(max(self.bands.value, FEWEST_BANDS), MOST_BANDS)
            if self.has_bands.is_checked
            else None,
            is_inverted=self.is_inverted.is_checked,
        )

    def _spacing(self, spacing: Optional[ColorSpacing]) -> Union[LogSpacing, SymlogSpacing, None]:
        if spacing is None or spacing is ColorSpacing.LINEAR:
            return None
        if spacing is ColorSpacing.LOG:
            return LogSpacing()
        if spacing is ColorSpacing.SYMLOG:
            threshold = self.threshold.value
            # a number that the field refuses stays in it, below its message
            is_number = threshold is not None and math.isfinite(threshold) and threshold > 0
            return SymlogSpacing(threshold if is_number else None)
        assert_never(spacing)


def _takes_logarithm(scale: ColorScale) -> bool:
    """Tell whether a `LogSpacing` fits the ends and the middle of `scale`."""
    return scale.middle is None and all(end is None or end > 0 for end in (scale.low, scale.high))


# from Python 3.13, a class has a `__replace__` with the arguments of its `__init__`: this one takes
# no `content`, which it makes from `initial`
@define_view
class ColorScaleDialog(ContentDialogView[ColorScaleForm]):  # type: ignore[override, unused-ignore]
    """A dialog where the user chooses a color scale, in a `ColorScaleForm`.

    A button of the app opens it. Each choice applies at once: `scale` is the scale chosen, and
    the dialog has one button, which closes it. Unlike the other dialogs, a study saves what it
    holds: the user's choices.
    """

    _renderer_key = "content_dialog"
    _saves_content = True

    #: the scale to start from (`ColorScaleForm.initial`)
    initial: ColorScale = attrs.field(
        factory=ColorScale.sequential,
        validator=_check_palette,
        on_setattr=attrs.setters.frozen,
        metadata={OMIT: True},
    )
    content: ColorScaleForm = attrs.field(factory=ColorScaleForm, init=False)
    title: str = attrs.field(default=T("Colors"), metadata={UI_TEXT: True})
    kind: DialogKind = attrs.field(default=DialogKind.MESSAGE)
    accept_text: str = attrs.field(default=T("Close"), metadata={UI_TEXT: True})

    @override
    def __attrs_post_init__(self) -> None:
        # not in the default of `content`, a field of the base class: made before `initial` is set
        self.content = ColorScaleForm(initial=self.initial)
        super().__attrs_post_init__()

    @property
    def scale(self) -> ColorScale:
        """Get the scale that the user chose (`ColorScaleForm.scale`)."""
        return self.content.scale
