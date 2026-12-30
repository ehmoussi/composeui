"""The forms, on the web."""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from composeui.core.view import LogType
from tests.contracts.support import row_part
from tests.contracts.webdriver.base import WebBase, _view_id
from tests.contracts.webdriver.containers import _Part, _TreeReader
from tests.webcore.support import _element

if TYPE_CHECKING:
    from composeui.core.view import View


class WebForms(WebBase):
    def form_texts(self, view: View) -> list[str]:
        reader = _TreeReader(_view_id(view))
        reader.feed(self._page())
        assert reader.root is not None
        return [] if reader.is_in_hidden else _texts(reader.root, is_off=False)

    async def read_help(self, view: View) -> Optional[str]:
        page = self._page()
        label = _element(page, _view_id(row_part(view, "label")))
        # the browser opens the help that the "?" button names
        opened = [attributes.get("popovertarget") for _, attributes in label.descendants]
        ids = [help_id for help_id in opened if help_id is not None]
        if not ids:
            return None
        (help_id,) = ids
        return _element(page, help_id).text

    def message_type(self, view: View) -> LogType:
        classes = _element(self._page(), _view_id(row_part(view, "log"))).attributes["class"] or ""
        if "text-error" in classes.split():
            return LogType.ERROR
        return LogType.WARNING if "text-warning" in classes.split() else LogType.INFO


def _texts(part: _Part, *, is_off: bool) -> list[str]:
    """Read the texts in an element, one in a disabled `<fieldset>` being disabled too."""
    if part.hides_its_parts or "popover" in part.attributes or part.tag == "legend":
        return []
    is_off = is_off or "disabled" in part.attributes
    if part.tag in ("label", "p"):
        return [part.all_text]
    if part.tag in ("input", "button"):
        text = (part.attributes.get("value") or "") if part.tag == "input" else part.all_text
        # empty: a box, or the "?" button, an icon
        return [text + (" (off)" if is_off else "")] if text else []
    return [text for child in part.children for text in _texts(child, is_off=is_off)]
