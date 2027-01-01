from __future__ import annotations

from contextlib import suppress
from typing import TYPE_CHECKING, Any

from rich.cells import cell_len
from rich.segment import Segment
from rich.style import Style
from textual.strip import Strip
from textual.widgets import Input
from typing_extensions import override

from composeui.core.backend import GivenBackError, SignalNoArgs
from composeui.core.signal import Signal

if TYPE_CHECKING:
    from textual import events
    from textual.geometry import Region

#: an `Input`'s padding at its left and its right (`FramedInput`)
_INPUT_PADDING = 1
#: the cells that a narrow field keeps for its number and the cursor after it, before its
#: margins, then its unit
_NUMBER_ROOM = 6


class FramedInput(Input):
    """An `Input` in a thin frame, as every field of ComposeUI."""

    DEFAULT_CSS = """
    FramedInput {
        padding: 0 1;
        border: round $frame;
        background: transparent;
        &:focus {
            border: round $foreground;
            background-tint: transparent;
        }
    }
    """


class ComposeInput(FramedInput):
    """An `Input` that re-exposes its messages as plain composeui `Signal`s.

    Textual dispatches `Input.Changed`/`Input.Submitted` by calling `on_input_changed`/
    `on_input_submitted` on the widget itself (and its DOM ancestors); a renderer isn't
    part of the DOM, so it can't bind to those directly. Bridging them to `Signal`s here
    lets `TextualInputRenderer` connect like it would to any other composeui signal.
    """

    # a form row's field while the row is invalid (see `ROW_INVALID_CLASS`)
    DEFAULT_CSS = """
    ComposeInput.-row-invalid {
        border: round $error 60%;
        &:focus {
            border: round $error;
        }
    }
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.value_changed: Signal[str] = Signal()
        #: Enter, or the field left, once per edit, after `value_changed` has reported the last
        #: text typed
        self.value_submitted: SignalNoArgs = SignalNoArgs()
        self._known_value = self.value  # the last one reported, or that code set
        self._is_edited = False  # by the user, since the last `value_submitted`
        #: whether going to another window leaves the edit as it is, until the user is back
        self.waits_for_return = False
        self._is_away = False  # so, the edit not finished yet
        self._unit = ""
        self._shows_unit = False  # no: none, or the field is too narrow for it

    def set_value(self, value: str) -> None:
        """Show `value` without reporting it: `value_changed` reports the user's changes."""
        if value == self.value:
            return  # typed just before, maybe: still to report
        with self.prevent(Input.Changed):
            self.value = value
        self._known_value = self.value

    def set_unit(self, unit: str) -> None:
        """Show `unit` at the field's right, in the placeholder's color, or nothing for "".

        Drawn in a right padding as wide as the unit and a cell before it, so the text, its
        scrolling and its cursor stop before the unit. A narrow field loses its margins, then
        its unit: a number cut short reads as another number.
        """
        self._unit = unit
        if unit == "":
            self._shows_unit = False
            self.styles.inline.clear_rule("padding")
        else:
            self._fit_unit()
        self.refresh(layout=True)

    def _fit_unit(self) -> None:
        """Set the paddings, and whether the unit shows, for the field's width."""
        width = self.outer_size.width
        room = width - self.styles.border.spacing.width - _NUMBER_ROOM
        unit = 1 + cell_len(self._unit)  # with the cell before it
        # not laid out yet, or as wide as its number and these paddings: never too narrow
        takes_its_room = width == 0 or self.styles.is_auto_width
        self._shows_unit = takes_its_room or room >= unit
        if takes_its_room or room >= 2 * _INPUT_PADDING + unit:
            self.styles.padding = (0, _INPUT_PADDING + unit, 0, _INPUT_PADDING)
        elif self._shows_unit:
            self.styles.padding = (0, unit, 0, 0)
        else:
            self.styles.padding = (0, _INPUT_PADDING if room >= 2 * _INPUT_PADDING else 0)

    def on_resize(self) -> None:
        if self._unit != "":
            self._fit_unit()

    @override
    def render_lines(self, crop: Region) -> list[Strip]:
        if not self._shows_unit:
            return super().render_lines(crop)
        width = self.outer_size.width  # with the padding and the border
        # the whole width, to find the unit's cells, then the part asked for
        strips = super().render_lines(crop._replace(x=0, width=width))
        row = self.styles.gutter.top - crop.y  # the text's row, under the top border
        # after the cell left before it, in the right padding
        start = width - self.styles.gutter.right + 1
        if 0 <= row < len(strips) and start > 0:
            strip = strips[row]
            background = next(iter(strip.crop(start, start + 1))).style or Style()
            # the cells' own background: a disabled field's isn't the placeholder's
            color = self.get_component_rich_style("input--placeholder").color
            style = background + Style(color=color)
            unit = Strip([Segment(self._unit, style)])
            strips[row] = Strip.join(
                [strip.crop(0, start), unit, strip.crop(start + unit.cell_length, width)]
            )
        return [strip.crop(crop.x, crop.right) for strip in strips]

    def on_input_changed(self, event: Input.Changed) -> None:
        # handled later than the change: text set since, e.g. by `set_value`, replaced it
        if event.value == self.value:
            self._report_value()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self._finish()

    def _report_value(self) -> None:
        if self.value != self._known_value:  # else already reported, or set by code
            self._known_value = self.value
            self._is_edited = True
            self.value_changed.emit(self.value)

    def _finish(self) -> None:
        # when the app was busy, Textual can handle the blur before the message of the last keys
        with suppress(GivenBackError):  # the edit still ends
            self._report_value()
        if self._is_edited:
            self._is_edited = False
            self.value_submitted.emit()

    def _come_back(self, has_focus: bool) -> None:
        if has_focus and self._is_away:
            self._is_away = False
            if self.screen.focused is not self:  # another took the focus meanwhile
                self._finish()
            elif not all(node.display for node in self.ancestors_with_self):
                # hidden meanwhile: Textual gives it the focus back, and its keys
                self.screen.set_focus(None)

    def on_blur(self, event: events.Blur) -> None:
        """Finish the edit as the user leaves the field: `Input.Submitted` only covers Enter."""
        if self.waits_for_return and self.is_attached and self.screen.focused is self:
            return  # back in the terminal before Textual handled the blur
        if self.waits_for_return and not self.app.app_focus:
            self._is_away = True  # Textual takes the focus away with the terminal's
            self.watch(self.app, "app_focus", self._come_back, init=False)  # once
            return
        self._finish()
