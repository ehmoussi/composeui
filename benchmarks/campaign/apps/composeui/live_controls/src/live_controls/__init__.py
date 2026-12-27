"""A range slider that reports each move of a drag."""

from __future__ import annotations

import composeui as cui


@cui.define_view(renderer_key="live_controls.range")
class LiveRangeView(cui.FloatRangeSliderMixin, cui.View):
    """Two handles on one track, whose `value_changed` emits during the drag, not after it.

    `cui.FloatRangeSliderView` waits until a handle has rested for 150 ms. This view posts each
    move once the answer to the one before has come: the last value always arrives.
    """
