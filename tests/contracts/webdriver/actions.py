"""The buttons, menus, toolbars and ribbons, on the web."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from composeui.core._views.actions import scheme_text
from composeui.core.view import ButtonVariant
from tests.contracts.driver import check_worked
from tests.contracts.driver.actions import SEPARATOR
from tests.contracts.support import check_entries_worked
from tests.contracts.webdriver.base import WebBase, _Part, _TreeReader, _view_id

if TYPE_CHECKING:
    from composeui.core.view import ColorScheme, Ribbon, ThemeMenu, View


class WebActions(WebBase):
    def button_text(self, view: View) -> str:
        button = _trigger(self._element(view))
        off = "disabled" in button.attributes or button.attributes.get("aria-disabled") == "true"
        return button.all_text + (" (off)" if off else "")

    def button_look(self, view: View) -> ButtonVariant:
        looks = {
            "btn-primary": ButtonVariant.PRIMARY,
            "btn-soft": ButtonVariant.SECONDARY,
            "btn-error": ButtonVariant.DANGER,
        }
        (look,) = [looks[name] for name in _trigger(self._element(view)).classes & set(looks)]
        return look

    async def click_button(self, view: View) -> None:
        self._click(self._element(view))

    async def entries(self, view: View) -> list[str]:
        check_entries_worked(view)
        holder = self._element(view)
        is_off = _trigger(holder).attributes.get("aria-disabled") == "true"  # it opens no list
        if is_off or "hidden" in holder.attributes:
            return []
        return [_entry_text(entry) for entry in _entries_in(holder)]

    async def pick_entry(self, view: View, text: str) -> None:
        check_entries_worked(view)
        (entry,) = [
            entry
            for entry in _entries_in(self._element(view))
            if _entry_text(entry).removeprefix("✓ ") == text
        ]
        (control,) = [part for part in [entry, *entry.walk()] if "hx-post" in part.attributes]
        self._click(control)

    async def pick_scheme(self, view: ThemeMenu, scheme: ColorScheme) -> bool:
        check_worked(view)
        reader = _TreeReader("app")
        reader.feed(self._page())
        assert reader.root is not None
        (option,) = [
            part
            for part in _shown_parts(reader.root)
            if "data-theme-option" in part.attributes and part.all_text == scheme_text(scheme)
        ]
        assert "hx-post" not in option.attributes
        return False

    def ribbon_tabs(self, view: Ribbon) -> list[str]:
        tabs = [tab for tab in view.children_views if "hidden" not in self._element(tab).attributes]
        if "hidden" in self._element(view).attributes:
            return []
        return [self.button_text(tab) for tab in tabs]

    async def press_shortcut(self, keys: str) -> None:
        # as `page.js` does: it clicks the element marked with the key, unless it is hidden
        code = f"Key{keys.rsplit('+', maxsplit=1)[-1].upper()}"
        reader = _TreeReader("app")
        reader.feed(self._page())
        assert reader.root is not None
        marked = [
            part
            for part in _shown_parts(reader.root)
            if part.attributes.get("data-shortcut") == code
        ]
        if marked:
            self._click(marked[0])

    def _element(self, view: View) -> _Part:
        """Read the element of `view` in the page."""
        reader = _TreeReader(_view_id(view))
        reader.feed(self._page())
        assert reader.root is not None
        return reader.root

    def _click(self, control: _Part) -> None:
        """Post what htmx posts for a click on `control`."""
        if "disabled" in control.attributes:  # the browser sends nothing for one
            return
        assert self._client is not None
        address = control.attributes["hx-post"]
        assert address is not None
        values = json.loads(control.attributes["hx-vals"] or "{}")
        assert self._client.post(address, data=values).status_code == 200


def _shown_parts(part: _Part) -> list[_Part]:
    """Get the elements in `part` that are not hidden, at any depth, in the order of the page."""
    shown = [child for child in part.children if "hidden" not in child.attributes]
    return [each for child in shown for each in (child, *_shown_parts(child))]


def _trigger(holder: _Part) -> _Part:
    """Get what the user clicks: the button, or in `holder`, the one that opens its list."""
    triggers = [part for part in holder.walk() if part.attributes.get("aria-haspopup") == "menu"]
    if triggers:
        return triggers[0]
    # a disabled one doesn't tell that it has a list
    return next(
        (part for part in holder.walk() if part.attributes.get("aria-disabled") == "true"), holder
    )


def _entries_in(holder: _Part) -> list[_Part]:
    return [
        part
        for part in _shown_parts(holder)
        if part.attributes.get("data-cui") == "action" or part.attributes.get("role") == "separator"
    ]


def _entry_text(entry: _Part) -> str:
    if entry.attributes.get("role") == "separator":
        return SEPARATOR
    parts = [entry, *entry.walk()]
    keys = "".join(part.all_text for part in parts if part.tag == "kbd")
    checked = "✓ " if entry.attributes.get("aria-pressed") == "true" else ""
    off = " (off)" if any("disabled" in part.attributes for part in parts) else ""
    return checked + entry.all_text.removesuffix(keys) + off
