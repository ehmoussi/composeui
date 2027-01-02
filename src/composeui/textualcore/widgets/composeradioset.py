from __future__ import annotations

from typing import TYPE_CHECKING, Generic, Optional, TypeVar

from textual.content import Content
from textual.widgets import RadioButton, RadioSet
from typing_extensions import override

from composeui.core.signal import Signal
from composeui.textualcore.widgets.composeflow import FlowLayout
from composeui.textualcore.widgets.togglebuttons import missing_width

if TYPE_CHECKING:
    from textual.geometry import Size
    from textual.layout import Layout

TValue = TypeVar("TValue")


class ComposeRadioButton(RadioButton, can_focus=False):
    """A button of a `ComposeRadioSet`, which takes the focus for its buttons.

    A `RadioSet` takes the focus from the buttons that it has when it is mounted only. One
    added later took it on a click, and drew a frame that moved what is around it.
    """

    @override
    def get_content_width(self, container: Size, viewport: Size) -> int:
        return super().get_content_width(container, viewport) + missing_width(self.label)


class ComposeRadioSet(RadioSet, Generic[TValue]):
    """A `RadioSet` built from a `{label: value}` mapping, like Qt's `QRadioGroup`.

    Textual dispatches `RadioSet.Changed` by calling `on_radio_set_changed` on the
    widget itself first; a renderer isn't part of the DOM, so it can't bind to that
    directly. Re-emitting it through a plain composeui `Signal` lets
    `TextualRadioGroupRenderer` connect like it would to any other composeui signal.

    Its buttons are side by side, wrapping onto the next line when the row is full, or
    one above the other (`set_vertical`).
    """

    # its buttons side by side, each as wide as its label (`set_vertical`), and a form row's
    # field while the row is invalid (see `ROW_INVALID_CLASS`)
    DEFAULT_CSS = """
    ComposeRadioSet {
        border: round $frame;
        background: transparent;
        expand: optimal;  /* else a column without a share takes its whole row */
        &:focus {
            border: round $foreground;
            background-tint: transparent;
        }
    }
    ComposeRadioSet.-horizontal > RadioButton {
        width: auto;
        margin-right: 2;
    }
    /* without the focus, mark the button chosen, not the one that the keys are on */
    ComposeRadioSet:blur > RadioButton {
        &.-selected > .toggle--label {
            background: transparent;
        }
        &.-on > .toggle--label {
            background: $block-cursor-blurred-background;
        }
    }
    ComposeRadioSet.-row-invalid {
        border: round $error 60%;
        &:focus {
            border: round $error;
        }
    }
    """

    def __init__(self, values: dict[str, TValue]) -> None:
        self._values: dict[str, TValue] = dict(values)
        super().__init__(*(ComposeRadioButton(Content(label)) for label in self._values))
        self.value_changed: Signal[Optional[TValue]] = Signal()
        self._flow = FlowLayout()
        self.add_class("-horizontal")

    @property
    @override
    def layout(self) -> Layout:
        # Textual finds a layout set in the styles by name, among its own
        return self._flow if self.has_class("-horizontal") else super().layout

    def set_vertical(self, is_vertical: bool) -> None:
        """Put the buttons one above the other, or side by side."""
        self.set_class(not is_vertical, "-horizontal")
        self.refresh(layout=True)

    def set_values(self, values: dict[str, TValue]) -> None:
        """Rebuild the radio buttons for a new set of options."""
        self.remove_children()
        self._pressed_button = None  # not one of the new buttons
        self._values = dict(values)
        for label in self._values:
            self.mount(ComposeRadioButton(Content(label)))
        self._selected = None  # the keys' cursor was on a button that is gone
        self.call_after_refresh(self._place_cursor)

    def _place_cursor(self) -> None:
        """Put the keys' cursor on the button pressed, or on the first one, as at the mount."""
        # when the user's pick changed the values, Textual has set the place of the old button since
        self._selected = None
        if self._pressed_button is None:
            self.action_next_button()
        else:
            self._selected = self.pressed_index

    def set_value(self, value: Optional[TValue]) -> None:
        for button, candidate in zip(self.query(RadioButton), self._values.values()):
            # None presses its button only when it's one of the values
            if value == candidate:
                if not button.value:
                    # not as the user's: a button's `Changed` would make the set post its
                    # own, reported as a pick, so the set's bookkeeping is done here,
                    # its cursor too, for the arrow keys to start from the button pressed
                    with self.prevent(RadioButton.Changed):
                        pressed = self.pressed_button
                        if pressed is not None:
                            pressed.value = False
                        button.value = True
                    self._pressed_button = button
                    self._selected = self.pressed_index
                return
        pressed = self.pressed_button
        if pressed is not None:  # not as the user's: a `RadioSet` presses a button back on
            with self.prevent(RadioButton.Changed):
                pressed.value = False
            self._pressed_button = None

    def value(self) -> TValue:
        assert self.pressed_index != -1  # asked once a button is pressed
        return list(self._values.values())[self.pressed_index]

    def on_radio_set_changed(self, event: RadioSet.Changed) -> None:
        self.value_changed.emit(self.value())
