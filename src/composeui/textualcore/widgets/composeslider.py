from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Optional

from rich.text import Text
from textual.binding import Binding, BindingType
from textual.widget import Widget
from typing_extensions import override

from composeui.core.signal import Signal
from composeui.core.view import DRAG_REPORT_DELAY_MS, SliderMixin

if TYPE_CHECKING:
    from textual import events
    from textual.app import RenderResult
    from textual.timer import Timer

    from composeui.core.backend import StepRules


class DragReportMixin(Widget):
    """A slider whose drag reports its value once the handle rests, and on release.

    Each `DRAG_REPORT_DELAY_MS` of rest, or the release, calls `_report`, which the
    slider defines; a key or a click reports at once. Showing the app's value drops a
    report not made yet: the app has set another value.
    """

    _report_timer: Optional[Timer] = None

    def _report(self) -> None:
        raise NotImplementedError

    def _report_later(self) -> None:
        """Report once the handle rests: again from now on."""
        self._drop_report()

        def rested() -> None:
            # stopping a timer doesn't take back its call already on its way: the release
            # or the app's value may have come first, and reported or dropped it
            if self._report_timer is timer:
                self._report()

        timer = self.set_timer(DRAG_REPORT_DELAY_MS / 1000, rested)
        self._report_timer = timer

    def _drop_report(self) -> None:
        if self._report_timer is not None:
            self._report_timer.stop()
            self._report_timer = None

    def _report_rested(self) -> None:
        """Report the drag's value not reported yet, as the mouse is released."""
        if self._report_timer is not None:
            self._report()


class ComposeSlider(DragReportMixin, can_focus=True):
    """A slider from `first` by `step`, its value on the right of the track.

    Textual has none. Its positions count steps (0 to `last`), so the handle only stops
    on a step. The arrow keys move it a step, Page Up/Down a tenth of the way, Home/End
    to an end; a click or a drag moves it under the mouse. `moved` reports the user's
    moves only, as Qt's renderers block their widget's signals while refreshing it: a
    drag's once the handle rests, and on release (see `DragReportMixin`).

    Three lines tall, the track on the middle one, as an input's text: a form row is as
    tall as an input's. The value has a slot as wide as the widest one, so the track
    keeps its length as the value changes.
    """

    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("left,down", "move(-1)", "Decrease", show=False),
        Binding("right,up", "move(1)", "Increase", show=False),
        Binding("pagedown", "move_page(-1)", show=False),
        Binding("pageup", "move_page(1)", show=False),
        Binding("home", "move_to_end(0)", show=False),
        Binding("end", "move_to_end(1)", show=False),
    ]

    COMPONENT_CLASSES: ClassVar[set[str]] = {
        "slider--value",
        "slider--filled",
        "slider--handle",
        "slider--empty",
    }

    # a form row's field while the row is invalid (see `ROW_INVALID_CLASS`)
    DEFAULT_CSS = """
    ComposeSlider {
        height: 3;
        width: 1fr;
        padding: 1 1;
        & > .slider--filled {
            color: $primary;
        }
        & > .slider--handle {
            color: $primary;
        }
        & > .slider--empty {
            color: $foreground 30%;
        }
        &:focus > .slider--handle {
            /* not by its color: a theme's accent can be its primary color */
            text-style: reverse;
        }
        &.-row-invalid > .slider--filled, &.-row-invalid > .slider--handle {
            color: $error;
        }
    }
    """

    def __init__(self) -> None:
        super().__init__()
        self.first: float = 0
        self.step: float = 1
        self.is_filled = True
        #: the arithmetic of the steps: `SliderMixin`, or `FloatSliderMixin` for decimals
        self.steps: StepRules = SliderMixin
        self.last = 0
        self.position = 0
        self._is_dragging = False
        self.moved: Signal[float] = Signal()

    @property
    def shown_value(self) -> float:
        return self._value_at(self.position)

    def shown_text(self) -> str:
        """Get the value's text, drawn beside the track."""
        return self._text_at(self.position)

    def _value_at(self, position: int) -> float:
        return self.steps.value_at(position, self.first, self.step)

    def _text_at(self, position: int) -> str:
        return self.steps.shown_text(self._value_at(position), self.first, self.step)

    def set_steps(self, first: float, step: float, last: int, position: int) -> None:
        """Show `position` out of `last` steps of `step` from `first`, without `moved`."""
        self._drop_report()
        self.first, self.step, self.last, self.position = first, step, last, position
        self.refresh()

    @override
    def render(self) -> RenderResult:
        width = self._track_width()
        if width <= 0:
            return ""
        handle = self._handle_column(width)
        text = Text(no_wrap=True, overflow="crop")
        if self.is_filled:
            text.append("━" * handle, style=self.get_component_rich_style("slider--filled"))
        else:
            text.append("─" * handle, style=self.get_component_rich_style("slider--empty"))
        text.append("●", style=self.get_component_rich_style("slider--handle"))
        empty = "─" * (width - handle - 1)
        text.append(empty, style=self.get_component_rich_style("slider--empty"))
        value = self.shown_text().rjust(self._slot_width())
        text.append(f" {value}", style=self.get_component_rich_style("slider--value"))
        return text

    def _slot_width(self) -> int:
        return max(len(self._text_at(0)), len(self._text_at(self.last)))

    def _track_width(self) -> int:
        """Get the track's columns: the content's, less the value's slot and a space."""
        return self.content_size.width - self._slot_width() - 1

    def _handle_column(self, width: int) -> int:
        return 0 if self.last == 0 else round(self.position * (width - 1) / self.last)

    def action_move(self, steps: int) -> None:
        self._move_to(self.position + steps)

    def action_move_page(self, direction: int) -> None:
        self._move_to(self.position + direction * max(1, self.last // 10))

    def action_move_to_end(self, end: int) -> None:
        self._move_to(end * self.last)

    def on_mouse_down(self, event: events.MouseDown) -> None:
        self._is_dragging = True
        self.capture_mouse()
        self._move_to_column(event.get_content_offset_capture(self).x)

    def on_mouse_move(self, event: events.MouseMove) -> None:
        if self._is_dragging:
            self._move_to_column(event.get_content_offset_capture(self).x)

    def on_mouse_up(self, _event: events.MouseUp) -> None:
        self._is_dragging = False
        self.release_mouse()
        self._report_rested()

    def _move_to_column(self, column: int) -> None:
        """Move the handle under `column`, as the mouse drags it."""
        width = self._track_width()
        if width > 1:
            self._move_to(round(column * self.last / (width - 1)), is_drag=True)

    def _move_to(self, position: int, *, is_drag: bool = False) -> None:
        """Move the handle to `position`: a drag's move reported once it rests, others at once."""
        position = min(max(0, position), self.last)
        if position != self.position:
            self.position = position
            self.refresh()
            if is_drag:
                self._report_later()
            else:
                self._report()

    @override
    def _report(self) -> None:
        self._drop_report()
        self.moved.emit(self.shown_value)
