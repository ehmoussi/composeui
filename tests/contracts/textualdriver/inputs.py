"""The text, number, date and path fields, on Textual."""

from __future__ import annotations

from typing import TYPE_CHECKING

from textual.widgets import (
    Input,
    TextArea,
)

from composeui.textualcore.textualrenderer import ROW_INVALID_CLASS
from composeui.textualcore.widgets.composetexteditor import ComposeTextEditorBox
from tests.contracts.textualdriver.base import TextualBase, _widget

if TYPE_CHECKING:
    from composeui.core.view import View


class TextualInputs(TextualBase):
    async def type(self, view: View, text: str, *, part: int = 0) -> None:
        box = _text_boxes(view)[part]
        await self._focus(box)
        keys = [{"\n": "enter", " ": "space"}.get(key, key) for key in text] or ["backspace"]
        # select all, then type over it
        await self._press("f7" if isinstance(box, TextArea) else "ctrl+shift+a", *keys)

    async def visit(self, view: View) -> None:
        await self._focus(_text_boxes(view)[0])

    async def enter(self, view: View) -> None:
        assert _text_boxes(view)[0].has_focus
        await self._press("enter")

    async def leave(self, view: View) -> None:
        # a text area's Tab too goes to the next field; a text editor's indents, Escape leaves
        # a read-only one's Tab leaves, as it types nothing
        box = _widget(view)
        is_indenting = isinstance(box, ComposeTextEditorBox) and not box.editor.read_only
        await self._press("escape" if is_indenting else "tab")
        assert not any(box.has_focus for box in _text_boxes(view))

    def shown_text(self, view: View, *, part: int = 0) -> str:
        box = _text_boxes(view)[part]
        return box.text if isinstance(box, TextArea) else box.value

    def hides_text(self, view: View) -> bool:
        (box,) = _text_boxes(view)
        assert isinstance(box, Input)
        return box.password

    def edits(self, text: str) -> list[str]:
        return [text[:end] for end in range(1, len(text) + 1)]  # a report per key

    def is_invalid(self, view: View) -> bool:
        # the class that the stylesheet draws the border of an error for
        return bool(_widget(view).has_class(ROW_INVALID_CLASS))


def _text_boxes(view: View) -> list[Input | TextArea]:
    """Find the boxes that the user types in, in order.

    The field, or its own: a date's, a file path's, a date range's two; a text editor's text.
    """
    field = _widget(view)
    if isinstance(field, (Input, TextArea)):
        return [field]
    if isinstance(field, ComposeTextEditorBox):  # not its search
        return [field.editor]
    boxes = [box for box in field.query("Input, TextArea") if isinstance(box, (Input, TextArea))]
    assert boxes
    return boxes
