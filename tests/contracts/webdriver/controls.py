"""The check boxes and the sliders, on the web."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, Optional

from tests.contracts.webdriver.base import WebBase, _view_id
from tests.webcore.support import _element

if TYPE_CHECKING:
    from collections.abc import Mapping

    from composeui.core.view import View


class WebControls(WebBase):
    async def toggle(self, view: View) -> None:
        # an unchecked box posts no value
        self._send(
            view,
            {"event": "change"} if self.is_checked(view) else {"event": "change", "checked": "on"},
        )

    def is_checked(self, view: View) -> bool:
        (box,) = self._inputs(view)
        return "checked" in box

    def check_box_text(self, view: View) -> str:
        assert self._client is not None
        return _element(self._page(), _view_id(view)).text

    async def slide(self, view: View, end: Literal["start", "end"]) -> None:
        inputs = self._inputs(view)
        # a range's inputs post both positions: the low one moves to the start, the high one
        # to the end
        moved = inputs[0] if end == "start" else inputs[-1]
        form = {str(attributes["name"]): str(attributes["value"]) for attributes in inputs}
        form[str(moved["name"])] = str(moved["min" if end == "start" else "max"])
        for event in ("input", "change"):
            self._send(view, {"event": event, **form})

    def slider_text(self, view: View) -> str:
        assert self._client is not None
        return _element(self._page(), _view_id(view)).text

    def _inputs(self, view: View) -> list[Mapping[str, Optional[str]]]:
        assert self._client is not None
        field = _element(self._page(), _view_id(view))
        return [attributes for tag, attributes in field.descendants if tag == "input"]
