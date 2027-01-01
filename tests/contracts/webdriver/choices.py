"""The radio groups, drop-down lists, check lists and trees, on the web."""

from __future__ import annotations

import json
from html.parser import HTMLParser
from typing import TYPE_CHECKING, Literal, Optional

from typing_extensions import override

from tests.contracts.driver import check_worked
from tests.contracts.webdriver.base import WebBase, _Control, _view_id
from tests.webcore.support import _find

if TYPE_CHECKING:
    from collections.abc import Mapping

    from composeui.core.view import View


class WebChoices(WebBase):
    async def pick(self, view: View, label: str) -> None:
        (control,) = [c for c in self._choices(view) if c.text == label]
        self._send(view, {_view_id(view): str(control.attributes["value"]), "event": "change"})

    def chosen(self, view: View) -> Optional[str]:
        summary = self._summary(view)
        if summary is not None:  # a list with a search: the choice's label, or nothing
            return None if summary == "" else summary
        picked = [
            control
            for control in self._choices(view)
            if "checked" in control.attributes or "selected" in control.attributes
        ]
        assert len(picked) <= 1
        # a drop-down list's empty choice, while none is picked
        return picked[0].text if picked and picked[0].attributes["value"] != "" else None

    async def search(self, view: View, text: str) -> None:
        check_worked(view)
        self._send(view, {"event": "search", "search": text})

    async def check(self, view: View, label: str) -> None:
        (box,) = [box for box in self._boxes(view) if box.text == label]
        self._post_box(view, box)

    async def check_all(self, view: View) -> None:
        self._post_box(view, self._all_box(view))

    def _post_box(self, view: View, box: _Control) -> None:
        values: dict[str, str] = json.loads(str(box.attributes["hx-vals"]))
        # an unchecked box posts no value
        self._send(view, values if "checked" in box.attributes else {**values, "checked": "on"})

    async def open_list(self, view: View) -> None:
        check_worked(view)
        # what the page posts as the focus comes into the list (`page.js`)
        self._send(view, {"event": "opened"})

    def listed(self, view: View) -> list[str]:
        assert self._client is not None
        finder = _LineFinder(f"{_view_id(view)}-list")
        finder.feed(self._page())
        return finder.lines

    def checks(self, view: View) -> list[tuple[str, bool]]:
        return [(box.text, "checked" in box.attributes) for box in self._boxes(view)]

    def _all_box(self, view: View) -> _Control:
        box_id = f"{_view_id(view)}-all-box"
        (box,) = [box for box in self._controls(view) if box.attributes.get("id") == box_id]
        return box

    def check_all_state(self, view: View) -> Optional[bool]:
        box = self._all_box(view)
        # partly checked, as the page's script shows it
        return None if "data-indeterminate" in box.attributes else "checked" in box.attributes

    def shown_nodes(self, view: View) -> list[tuple[str, ...]]:
        return list(self._tree_buttons(view, "node"))

    def tree_note(self, view: View) -> Optional[str]:
        note = _find(self._page(), f"{_view_id(view)}-list")
        return note.text.strip() if note is not None and note.tag == "p" else None

    async def select_node(self, view: View, labels: tuple[str, ...]) -> None:
        self._send(view, json.loads(str(self._tree_buttons(view, "node")[labels]["hx-vals"])))

    async def toggle_node(self, view: View, labels: tuple[str, ...]) -> None:
        self._send(view, json.loads(str(self._tree_buttons(view, "toggle")[labels]["hx-vals"])))

    def selected_node(self, view: View) -> Optional[tuple[str, ...]]:
        selected = [
            labels
            for labels, attributes in self._tree_buttons(view, "node").items()
            if attributes.get("aria-current") == "true"
        ]
        assert len(selected) <= 1
        return selected[0] if selected else None

    def expanded_nodes(self, view: View) -> list[tuple[str, ...]]:
        return [
            labels
            for labels, attributes in self._tree_buttons(view, "toggle").items()
            if attributes.get("aria-expanded") == "true"
        ]

    def _choices(self, view: View) -> list[_Control]:
        """Find the radio buttons or the options of `view`, each with its label."""
        return [
            control
            for control in self._controls(view)
            if control.tag == "option"
            or control.attributes.get("type") == "radio"
            or control.attributes.get("role") == "option"
        ]

    def _summary(self, view: View) -> Optional[str]:
        """Read what a drop-down list with a search shows closed; None for another view."""
        assert self._client is not None
        summary = _find(self._page(), f"{_view_id(view)}-summary")
        return None if summary is None else summary.text.strip()

    def _boxes(self, view: View) -> list[_Control]:
        """Find the boxes of `view`'s choices shown, each with its label: not the check-all box."""
        return [
            control
            for control in self._controls(view)
            if control.attributes.get("type") == "checkbox"
            and '"toggle"' in str(control.attributes.get("hx-vals"))
        ]

    def _tree_buttons(
        self, view: View, kind: Literal["node", "toggle"]
    ) -> dict[tuple[str, ...], Mapping[str, Optional[str]]]:
        """Find the buttons of `view`'s tree shown, by the labels down to their node.

        A node's button holds its label; its arrow, before it, is named after it.
        """
        buttons: dict[tuple[str, ...], Mapping[str, Optional[str]]] = {}
        above: list[str] = []
        nodes = [
            control
            for control in self._controls(view)
            if control.tag == "button" and "data-clear-search" not in control.attributes
        ]
        # the top-level nodes' depth: 1 in the lists under a search
        top = min((control.depth for control in nodes), default=0)
        for control in nodes:
            depth = control.depth - top
            label = control.attributes.get("aria-label") or control.text
            labels = (*above[:depth], label)
            above[depth:] = [label]
            is_toggle = "aria-expanded" in control.attributes
            if is_toggle == (kind == "toggle"):
                buttons[labels] = control.attributes
        return buttons


class _LineFinder(HTMLParser):
    """Find the text of each line of a list, by its id."""

    def __init__(self, list_id: str) -> None:
        super().__init__()
        self._list_id = list_id
        self._depth = 0  # the tags open in the list, from it
        self.lines: list[str] = []

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        if self._depth == 0 and dict(attrs).get("id") != self._list_id:
            return
        self._depth += 1
        if tag == "li":
            self.lines.append("")

    @override
    def handle_endtag(self, tag: str) -> None:
        if self._depth > 0:
            self._depth -= 1

    @override
    def handle_data(self, data: str) -> None:
        if self._depth > 1:
            self.lines[-1] += data.strip()
