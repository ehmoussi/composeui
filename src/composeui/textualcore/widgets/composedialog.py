from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Optional

from textual.binding import Binding
from textual.containers import Vertical
from textual.content import Content
from textual.screen import ModalScreen
from textual.widgets import Button, Label, Static
from typing_extensions import override

from composeui.core.view import Align, DialogKind
from composeui.textualcore.widgets.composeflow import ComposeFlow

if TYPE_CHECKING:
    from textual.app import ComposeResult
    from textual.binding import BindingType

    from composeui.core.view import DialogView


class ComposeDialog(ModalScreen[Optional[bool]]):
    """A dialog's modal screen, dismissed with True (accepted), False (rejected) or None.

    None is a dialog closed with Escape, without a button. Built from the dialog's view
    as it opens.
    """

    DEFAULT_CSS = """
    ComposeDialog {
        align: center middle;
    }
    ComposeDialog > Vertical {
        width: auto;
        min-width: 40;
        max-width: 80%;
        height: auto;
        padding: 1 2;
        border: thick $primary 80%;
        background: $surface;
    }
    ComposeDialog .title {
        text-style: bold;
        margin-bottom: 1;
    }
    ComposeDialog ComposeFlow {
        /* its buttons on one line widen the dialog, up to its maximum width */
        width: auto;
        min-width: 100%;
        margin-top: 1;
    }
    ComposeDialog Button {
        margin-left: 1;
    }
    """

    BINDINGS: ClassVar[list[BindingType]] = [Binding("escape", "dismiss_dialog", "Close")]

    def __init__(self, view: DialogView) -> None:
        super().__init__()
        self.title_label = Label(view.title, classes="title", markup=False)
        self.title_label.display = view.title != ""
        self.text_label = Static(view.text, markup=False)
        self.accept_button = Button(Content(view.accept_text), variant="primary", id="accept")
        self.reject_button = Button(Content(view.reject_text), id="reject")
        self.reject_button.display = view.kind is DialogKind.CONFIRM
        self.show_safe_button(kind=view.kind, is_destructive=view.is_destructive)
        self.is_enabled = view.is_enabled
        #: closed by the app under another screen: it leaves once uncovered
        self.closed_while_covered = False

    @override
    def compose(self) -> ComposeResult:
        with Vertical():
            yield self.title_label
            yield self.text_label
            # buttons too wide for one line wrap onto the next, not past the dialog's edge
            with ComposeFlow(align=Align.END):
                yield self.reject_button
                yield self.accept_button

    def on_mount(self) -> None:
        self.set_enabled(is_enabled=self.is_enabled)
        self._focus_safe_button()

    def _focus_safe_button(self) -> None:
        # Enter presses the focused button: a destructive confirmation's mustn't lose anything
        (self.reject_button if self.is_safe_first else self.accept_button).focus()

    def on_screen_resume(self) -> None:
        if self.closed_while_covered:
            self.dismiss(None)

    def show_safe_button(self, *, kind: DialogKind, is_destructive: bool) -> None:
        """Show the accepting button as dangerous, and focus the rejecting one, if destructive.

        Only a destructive confirmation is. Before the screen is mounted, `on_mount` focuses.
        """
        self.is_safe_first = is_destructive and kind is DialogKind.CONFIRM
        self.accept_button.variant = "error" if self.is_safe_first else "primary"
        if self.is_mounted:  # as Qt's default button and the web's `autofocus` do
            self._focus_safe_button()

    def set_enabled(self, *, is_enabled: bool) -> None:
        self.is_enabled = is_enabled
        self.accept_button.disabled = not is_enabled
        self.reject_button.disabled = not is_enabled

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        self.dismiss(event.button is self.accept_button)

    def action_dismiss_dialog(self) -> None:
        if self.is_enabled:
            self.dismiss(None)
