"""The dialogs, on the web."""

from __future__ import annotations

import json
from html.parser import HTMLParser
from typing import TYPE_CHECKING, Optional

from typing_extensions import override

from tests.contracts.webdriver.base import WebBase, _view_id
from tests.webcore.support import _element

if TYPE_CHECKING:
    from composeui.core.view import View


class WebDialogs(WebBase):
    def dialog_buttons(self, view: View) -> list[str]:
        finder = _AnswerFinder(_view_id(view))
        finder.feed(self._page())
        return finder.answers

    async def press_escape(self, view: View) -> None:
        # the browser closes the dialog, and htmx posts the `cancel` it triggers on
        dialog = _element(self._page(), _view_id(view)).attributes
        if dialog.get("hx-trigger") == "cancel":
            self._send(view, json.loads(dialog["hx-vals"] or "{}"))


class _AnswerFinder(HTMLParser):
    """Find the texts of the answering buttons of a dialog, by its id, in order."""

    def __init__(self, element_id: str) -> None:
        super().__init__()
        self._element_id = element_id
        self._depth = 0  # the tags open in the dialog, from it
        self._answer_depth = 0  # the tags open in an answering button, from it
        self.answers: list[str] = []

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        attributes = dict(attrs)
        if self._depth == 0 and attributes.get("id") != self._element_id:
            return
        self._depth += 1
        if self._answer_depth > 0:
            self._answer_depth += 1
        elif tag == "button":
            event = json.loads(attributes.get("hx-vals") or "{}").get("event")
            if event in ("accept", "reject"):
                self._answer_depth = 1
                self.answers.append("")

    @override
    def handle_endtag(self, tag: str) -> None:
        if self._depth > 0:
            self._depth -= 1
        if self._answer_depth > 0:
            self._answer_depth -= 1

    @override
    def handle_data(self, data: str) -> None:
        if self._answer_depth > 0:
            self.answers[-1] += data
