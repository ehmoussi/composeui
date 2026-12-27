"""Controls that report each move of a drag, and each of several quick clicks."""

from __future__ import annotations

from typing import ClassVar

import attrs
import composeui as cui


@cui.define_view(renderer_key="live_controls.range")
class LiveRangeView(cui.FloatRangeSliderMixin, cui.View):
    """Two handles on one track, whose `value_changed` emits during the drag, not after it.

    `cui.FloatRangeSliderView` waits until a handle has rested for 150 ms. This view posts each
    move once the answer to the one before has come: the last value always arrives.
    """


@cui.define_view(renderer_key="live_controls.button")
class EachClickButtonView(cui.View):
    """A button whose `clicked` emits for each click, also when they are quicker than the network.

    While a click of a `cui.ButtonView` is on its way, the page keeps only the last of the next
    ones: three quick clicks on a slow network give two.
    """

    default_stretch: ClassVar[int] = 0  # in a row, it keeps the width of its text

    text: str = ""
    clicked: cui.Signal[()] = attrs.field(factory=cui.Signal)
