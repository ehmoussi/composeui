from __future__ import annotations

from textual.containers import Horizontal
from textual.content import Content
from textual.widgets import Button
from typing_extensions import override

from composeui.textualcore.widgets.composeinput import ComposeInput


class _HiddenInput(ComposeInput):
    """A field whose text shows as dots, and that nobody copies or cuts while it does."""

    def __init__(self) -> None:
        super().__init__(password=True)

    # as Qt and the browsers do: Textual would copy the text itself
    @override
    def action_copy(self) -> None:
        if not self.password:
            super().action_copy()

    @override
    def action_cut(self) -> None:
        if not self.password:
            super().action_cut()


class _ShowButton(Button):
    #: the user types on in the field, whose edit a click doesn't end
    FOCUS_ON_CLICK = False


class ComposePasswordInput(Horizontal):
    """A field that hides its text, then a button that shows it, and hides it again."""

    DEFAULT_CSS = """
    ComposePasswordInput {
        height: auto;
        & > ComposeInput {
            width: 1fr;
        }
        & > Button {
            min-width: 8;
            width: auto;
        }
        &.-row-invalid > ComposeInput {
            border: round $error 60%;
            &:focus {
                border: round $error;
            }
        }
    }
    """

    def __init__(self) -> None:
        self.input: ComposeInput = _HiddenInput()
        self.button: Button = _ShowButton()
        super().__init__(self.input, self.button)
        self._show_text = ""
        self._hide_text = ""

    def set_button_texts(self, show_text: str, hide_text: str) -> None:
        """Name the button by `show_text` while the text is hidden, else by `hide_text`."""
        self._show_text = show_text
        self._hide_text = hide_text
        self._show_button()

    def set_text(self, text: str) -> None:
        """Set the `text` that code gives, hidden: the user asked to see the one before it."""
        self.input.set_value(text)
        self.input.password = True
        self._show_button()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        # a press can arrive once the app disabled the field
        self.input.password = self.is_disabled or not self.input.password
        self._show_button()

    # Textual calls it when a widget around this one is disabled too, unlike `watch_disabled`
    @override
    def notify_style_update(self) -> None:
        super().notify_style_update()
        # the user couldn't hide the text with a disabled button
        if self.is_disabled and not self.input.password:
            self.input.password = True
            self._show_button()

    def _show_button(self) -> None:
        text = self._show_text if self.input.password else self._hide_text
        self.button.label = Content(text)  # as it is: a `[` starts no markup
