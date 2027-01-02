from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Optional

from textual.binding import Binding
from textual.containers import VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Label, Static
from typing_extensions import override

from composeui.core.backend import SignalNoArgs
from composeui.core.signal import Signal
from composeui.core.view import Align
from composeui.textualcore.widgets.composeflow import ComposeFlow

if TYPE_CHECKING:
    from collections.abc import Sequence

    from textual.app import ComposeResult
    from textual.binding import BindingType
    from textual.widget import Widget


class ComposeFormDialog(ModalScreen[None]):
    """A form dialog's modal screen: its title, text, form and checks, then its buttons.

    Without `has_answers`, it has neither OK nor Cancel, only the `buttons` given.
    Installed once and pushed at each opening, so its form keeps its widgets: a screen
    dismissed can't be pushed again. It reports the user's answer (`answered`: "accept",
    "reject", or "dismiss" for Escape) without closing. Its renderer pops it once the
    view closes the dialog, which stays open when its form refuses OK.
    """

    DEFAULT_CSS = """
    ComposeFormDialog {
        align: center middle;
    }
    ComposeFormDialog > VerticalScroll {
        width: 70%;
        max-width: 100;
        height: auto;
        max-height: 90%;
        padding: 1 2;
        border: round $frame;
        background: $surface;
    }
    ComposeFormDialog .title {
        text-style: bold;
        margin-bottom: 1;
    }
    ComposeFormDialog ComposeFlow {
        width: 100%;
        margin-top: 1;
    }
    ComposeFormDialog Button {
        margin-left: 1;
    }
    """

    BINDINGS: ClassVar[list[BindingType]] = [Binding("escape", "dismiss_dialog", "Close")]

    def __init__(
        self, form: Widget, log: Widget, buttons: Sequence[Widget] = (), *, has_answers: bool = True
    ) -> None:
        super().__init__()
        self._has_answers = has_answers
        #: the message of the dialog's own checks, above its buttons
        self.checks_log = log
        #: the dialog's own buttons, between Cancel and OK
        self.buttons = list(buttons)
        self.title_label = Label(classes="title", markup=False)
        self.text_label = Static(markup=False)
        self.form = form
        self.accept_button = Button("", variant="primary", id="accept")
        self.reject_button = Button("", id="reject")
        #: holds everything: disabled with its dialog, which then can't be closed
        self.box = VerticalScroll()
        self.answered: Signal[str] = Signal()
        #: the screen's widgets are mounted, its form's among them: once, as it's installed
        self.mounted: SignalNoArgs = SignalNoArgs()
        #: the screen is on top again, e.g. the one above it closed
        self.resumed: SignalNoArgs = SignalNoArgs()

    def set_width(self, width: Optional[int]) -> None:
        """Take `width` columns, within the terminal, or the width of the stylesheet with None."""
        self.box.styles.width = width
        self.box.styles.max_width = None if width is None else "100%"

    def on_screen_resume(self) -> None:
        self.resumed.emit()

    @override
    def compose(self) -> ComposeResult:
        with self.box:
            yield self.title_label
            yield self.text_label
            yield self.form
            yield self.checks_log
            # buttons too wide for one line wrap onto the next, not past the dialog's edge
            with ComposeFlow(align=Align.END):
                if self._has_answers:
                    yield self.reject_button
                yield from self.buttons
                if self._has_answers:
                    yield self.accept_button

    def on_mount(self) -> None:
        self.mounted.emit()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        self.answered.emit("accept" if event.button is self.accept_button else "reject")

    def action_dismiss_dialog(self) -> None:
        if not self.box.disabled:  # a disabled dialog can't be closed
            self.answered.emit("dismiss")
