"""A check box drawn as a switch, its text beside it as a check box's is."""

from __future__ import annotations

from textual.content import Content
from textual.style import Style
from typing_extensions import override

from composeui.textualcore.widgets.composecheckbox import ComposeCheckBox


class ComposeSwitch(ComposeCheckBox):
    """A `ComposeCheckBox` whose button is a track with a knob, on the right while on.

    Textual's own `Switch` has no text, and is three lines tall: this one keeps the check
    box's text, its click and keys, on one line.
    """

    # a muted knob while off; while on, a track of the color that marks a checked box
    DEFAULT_CSS = """
    ComposeSwitch {
        &, &:focus {
            border: blank;
            background: transparent;
            background-tint: transparent;
        }
        & > .toggle--button {
            color: $text-muted;
        }
        &.-on > .toggle--button {
            color: $foreground;
            background: $success;
        }
    }
    """

    #: the knob, then the track's empty part
    _KNOB = "●"
    _TRACK = "  "

    @property
    @override
    def _button(self) -> Content:
        button_style = self.get_visual_style("toggle--button")
        # half blocks of the track's color round its ends, as the check box's button does
        side_style = Style(foreground=button_style.background, background=self.background_colors[1])
        inner = self._TRACK + self._KNOB if self.value else self._KNOB + self._TRACK
        return Content.assemble(
            (self.BUTTON_LEFT, side_style),
            (inner, button_style),
            (self.BUTTON_RIGHT, side_style),
        )
