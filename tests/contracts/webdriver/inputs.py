"""The text, number, date and path fields, on the web."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Optional

from tests.contracts.webdriver.base import WebBase, _view_id
from tests.webcore.support import _element

if TYPE_CHECKING:
    from composeui.core.view import View


class WebInputs(WebBase):
    _part = 0  # the text box typed in, which posts `change` once left
    _is_edited = False  # typed in since the last `change`, as `page.js` notes

    async def type(self, view: View, text: str, *, part: int = 0) -> None:
        _, attributes, _ = self._text_boxes(view)[part]  # before the post: it loads the page
        typed = self._post(view, part, "input", text)
        self._part = part
        self._typed = typed
        self._is_edited = typed is not None
        if typed is not None and attributes.get("data-finished-text") == "decimal":
            # as `page.js` does once the field is left, before it posts the text
            self._typed = {**typed, "value": typed["value"].replace(",", ".")}

    async def visit(self, view: View) -> None:
        self._part = 0

    async def enter(self, view: View) -> None:
        self._finish_edit(view)

    async def leave(self, view: View) -> None:
        self._finish_edit(view)

    def _finish_edit(self, view: View) -> None:
        """Post `change` after an edit, as `page.js` does: `tests/test_browser.py` checks it."""
        if not self._is_edited:
            return
        self._is_edited = False
        if self._typed is not None:  # the text typed, as the field still shows it
            self._send(view, {**self._typed, "event": "change"})
        else:
            self._post(view, self._part, "change", self.shown_text(view, part=self._part))

    def shown_text(self, view: View, *, part: int = 0) -> str:
        return _shown_text(self._text_boxes(view)[part])

    def hides_text(self, view: View) -> bool:
        ((_, attributes, _),) = self._text_boxes(view)
        return attributes["type"] == "password"

    def edits(self, text: str) -> list[str]:
        return [text]  # posted once, as a page whose answers are slow does

    def is_invalid(self, view: View) -> bool:
        field = _element(self._page(), _view_id(view))
        marks = [field.attributes, *(attributes for _, attributes in field.descendants)]
        return any(attributes.get("aria-invalid") == "true" for attributes in marks)

    def _text_boxes(self, view: View) -> list[tuple[str, dict[str, Optional[str]], str]]:
        """Find the boxes that the user types in, in order: each one's tag, attributes, text.

        The field, or its own: a date's, a file path's, a date range's two, a text editor's
        text area.
        """
        assert self._client is not None
        page = self._page()
        field = _element(page, _view_id(view))
        if any(tag == "textarea" for tag, _ in field.descendants):
            field = _element(page, f"{_view_id(view)}-text")
        if field.tag == "textarea":  # the field itself, its text the area's
            return [(field.tag, field.attributes, field.text)]
        boxes = [
            (tag, attributes, "")
            for tag, attributes in [(field.tag, field.attributes), *field.descendants]
            if tag == "input" and attributes.get("name") == "value"
        ]
        assert boxes
        return boxes

    def _post(self, view: View, part: int, event: str, text: str) -> Optional[dict[str, str]]:
        """Post `text` as the field's, and get what it posted, None for a read-only field."""
        _, attributes, _ = self._text_boxes(view)[part]
        if "readonly" in attributes:  # a browser neither types in it nor posts it
            return None
        box_values: dict[str, str] = json.loads(attributes.get("hx-vals") or "{}")
        value = text.replace("\n", "\r\n")
        form = {**box_values, "value": value, "event": event}
        self._send(view, form)
        return form


def _shown_text(box: tuple[str, dict[str, Optional[str]], str]) -> str:
    tag, attributes, text = box
    if tag == "textarea":
        # a browser drops a new line just after `<textarea>`
        return text.removeprefix("\n")
    value = attributes["value"]
    assert value is not None
    return value
