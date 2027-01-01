from __future__ import annotations

from contextlib import suppress
from typing import TYPE_CHECKING, Any

from textual.widgets import TextArea

from composeui.core.backend import GivenBackError, SignalNoArgs
from composeui.core.signal import Signal

if TYPE_CHECKING:
    from textual import events


class ComposeTextArea(TextArea):
    """A `TextArea` that re-exposes its messages as plain composeui `Signal`s, as `ComposeInput`.

    `value_submitted` is emitted whenever the area loses the focus, since Enter starts a new
    line.
    """

    # four lines of text in a form, not all the height left; a form row's field while the
    # row is invalid (see `ROW_INVALID_CLASS`): as Input's own `-invalid`
    DEFAULT_CSS = """
    ComposeTextArea {
        height: 6;
        border: round $frame;
        background: transparent;
        &:focus {
            border: round $foreground;
            background-tint: transparent;
        }
    }
    ComposeTextArea.-row-invalid {
        border: round $error 60%;
        &:focus {
            border: round $error;
        }
    }
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.value_changed: Signal[str] = Signal()
        self.value_submitted: SignalNoArgs = SignalNoArgs()
        self._known_text = self.text  # the last one reported, or that code set

    def set_text(self, text: str) -> None:
        """Show `text` without reporting it: `value_changed` reports the user's changes."""
        if text != self.text:  # the same text keeps the cursor
            self.text = text
            self._known_text = self.text  # its line ends all alike, as Textual writes them

    def on_text_area_changed(self, event: TextArea.Changed) -> None:
        self._report_text()

    def on_blur(self, event: events.Blur) -> None:
        # when the app was busy, Textual can handle the blur before the message of the last keys
        with suppress(GivenBackError):  # the edit still ends
            self._report_text()
        self.value_submitted.emit()

    def _report_text(self) -> None:
        text = self.text  # joins the lines at each read
        if text != self._known_text:  # else already reported, or set by code
            self._known_text = text
            self.value_changed.emit(text)
