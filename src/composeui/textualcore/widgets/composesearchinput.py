"""A search field that reports the text typed once the user pauses, as tables and trees use."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from textual.actions import SkipAction
from textual.binding import Binding
from textual.widgets import Input

from composeui.core.signal import Signal
from composeui.core.view import SEARCH_DELAY_MS

if TYPE_CHECKING:
    from textual.binding import BindingType
    from textual.timer import Timer

#: the label of the button that empties a search: a multiplication sign, as a close
#: button often is
CLEAR = "\u00d7"


class ComposeSearchInput(Input):
    """A search field: Escape empties it if it holds text, else goes on to its parents.

    `search_edited` emits only for the user: it waits `SEARCH_DELAY_MS` after the last key,
    but emits at once on Enter or once the search is cleared. Its `Input.Changed` and
    `Input.Submitted` go on to its parents.
    """

    BINDINGS: ClassVar[list[BindingType]] = [Binding("escape", "empty", "Empty", show=False)]

    def __init__(self, *, id: str | None = None) -> None:  # noqa: A002 (Textual's name)
        super().__init__(id=id, compact=True)
        self.search_edited: Signal[str] = Signal()
        self._search_timer: Timer | None = None

    def set_search(self, text: str) -> None:
        if self.value != text:
            self._stop_search_timer()  # the app's search, not the user's typed before
            with self.prevent(Input.Changed):
                self.value = text

    def action_empty(self) -> None:
        if self.value == "":
            raise SkipAction
        self.value = ""

    def on_input_changed(self, event: Input.Changed) -> None:
        self._stop_search_timer()
        if event.value == "":
            self._emit_search()
        else:
            self._search_timer = self.set_timer(SEARCH_DELAY_MS / 1000, self._emit_search)

    def on_input_submitted(self, _event: Input.Submitted) -> None:
        if self._search_timer is not None:
            self._emit_search()

    def _stop_search_timer(self) -> None:
        if self._search_timer is not None:
            self._search_timer.stop()
            self._search_timer = None

    def _emit_search(self) -> None:
        self._stop_search_timer()
        self.search_edited.emit(self.value)
