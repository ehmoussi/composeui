"""The forms, on Textual."""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from textual.color import Color
from textual.widgets import Button, Input, Label

from composeui.core.view import LogType
from tests.contracts.support import row_part
from tests.contracts.textualdriver.base import TextualBase, _widget

if TYPE_CHECKING:
    from textual.widget import Widget

    from composeui.core.view import View


class TextualForms(TextualBase):
    def form_texts(self, view: View) -> list[str]:
        shown = [
            (widget.region.y, widget.region.x, _text(widget))
            for widget in _widget(view).query("Label, Input, Button")
            if widget.region.area > 0  # no area: hidden, or inside a hidden widget
        ]
        return [text for _, _, text in sorted(shown, key=lambda part: part[:2]) if text is not None]

    async def read_help(self, view: View) -> Optional[str]:
        label = _widget(row_part(view, "label"))
        assert isinstance(label, Label)
        assert label.region.area > 0
        _, _, help_text = str(label.render()).partition("\n")  # a hint under the label
        return help_text or None

    def message_type(self, view: View) -> LogType:
        assert self._pilot is not None
        styles = _widget(row_part(view, "log")).styles
        if not styles.has_rule("color"):
            return LogType.INFO
        colors = self._pilot.app.theme_variables
        types = {
            Color.parse(colors["text-error"]): LogType.ERROR,
            Color.parse(colors["text-warning"]): LogType.WARNING,
        }
        return types[styles.color]


def _text(widget: Widget) -> Optional[str]:
    """Read a widget; None for an empty box."""
    if isinstance(widget, Label):
        return str(widget.render()).split("\n")[0]  # the row's help is a hint under its label
    if isinstance(widget, Input):
        text = widget.value
    else:
        assert isinstance(widget, Button)
        text = str(widget.label)
    return text + (" (off)" if widget.is_disabled else "") if text else None
