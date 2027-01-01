from __future__ import annotations

from contextlib import suppress
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from textual.widgets import TextArea
from textual.widgets.text_area import Edit
from typing_extensions import override

from composeui.core._userchanges import text_change
from composeui.core.backend import GivenBackError, SignalNoArgs
from composeui.core.signal import Signal

if TYPE_CHECKING:
    from textual import events
    from textual.widgets.text_area import Location


@dataclass
class _Correction(Edit):
    """An edit of the app, that leaves the cursor at `caret`, also when a redo makes it again."""

    caret: Location

    @override
    def after(self, text_area: TextArea) -> None:
        # not through the end of the correction, as `Edit` does: the view would scroll to it
        text_area.move_cursor(self.caret)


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
        #: the app hears of the user's change: a text that it sets now corrects that change
        self._is_reporting = False

    def set_text(self, text: str) -> None:
        """Show `text` without reporting it: `value_changed` reports the user's changes."""
        if text != self.text:  # the same text keeps the cursor
            if self._is_reporting:
                self._correct_text(text)
            else:
                self.text = text
            self._known_text = self.text  # its line ends all alike, as Textual writes them

    def _correct_text(self, text: str) -> None:
        """Show `text`, as the app corrects what the user types.

        The cursor stays at its place, and Ctrl+Z undoes the correction with the key typed.
        """
        lines = self.document.lines
        before = "\n".join(lines)
        after = text.replace("\r\n", "\n").replace("\r", "\n")
        if after == before:  # only other line ends: no edit to join to the key's
            return
        row, column = self.cursor_location
        caret = sum(len(line) + 1 for line in lines[:row]) + column
        change = text_change(before, after, caret)
        self.history.checkpoint()  # else a single character can join the key's batch already
        start, end = _location(before, change.start), _location(before, change.end)
        caret_location = _location(after, change.caret)
        self.edit(
            _Correction(
                change.text, start, end, maintain_selection_offset=False, caret=caret_location
            )
        )
        edits = self.history._undo_stack  # noqa: SLF001 (Textual has no way to join two edits)
        if len(edits) > 1:
            correction = edits.pop()
            edits[-1].extend(correction)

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
            self._is_reporting = True
            try:
                self.value_changed.emit(text)
            finally:
                self._is_reporting = False


def _location(text: str, index: int) -> tuple[int, int]:
    """Get the line and the column of the character `index` of `text`."""
    return text.count("\n", 0, index), index - text.rfind("\n", 0, index) - 1
