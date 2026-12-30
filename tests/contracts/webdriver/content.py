"""The texts, images, consoles, metrics and messages, on the web."""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING, Literal, Optional
from urllib.parse import unquote

from tests.contracts.driver import check_worked
from tests.contracts.support import look_of, status_groups
from tests.contracts.webdriver.base import WebBase, _view_id
from tests.webcore.support import _element, _widget_id

if TYPE_CHECKING:
    from pathlib import Path

    from composeui.core.view import MainView, View
    from tests.contracts.webdriver.base import _Part


class WebContent(WebBase):
    def notification_message(self, view: View) -> str:
        bar = self._tree(view)
        if "hidden" in bar.attributes:
            return ""
        message = bar.all_text.strip()
        assert message != ""  # a bar that takes room holds a message
        return message

    async def close_notification(self, view: View) -> None:
        (button,) = [part for part in self._tree(view).walk() if part.tag == "button"]
        if "disabled" not in button.attributes:  # the browser sends nothing for one
            self._send(view, json.loads(button.attributes["hx-vals"] or "{}"))

    def status_message(self, view: View) -> str:
        assert self._client is not None
        return _element(self._page(), _view_id(view)).text

    def status_zones(self, view: MainView) -> list[str]:
        for group in status_groups(view):
            check_worked(group)
        page = self._page()
        # the status bar's line, after the page's content: what it doesn't hold isn't found
        line = page[page.index('data-cui="status_line"') :]
        zones = [
            zone
            for group in status_groups(view)
            if "hidden" not in _element(line, _widget_id(group.renderer)).attributes
            for zone in group.children_views
        ]
        ids = sorted((_widget_id(zone.renderer) for zone in zones), key=line.index)
        shown = [_element(line, zone_id) for zone_id in ids]
        return [
            element.attributes.get("value") or element.text
            for element in shown
            if "hidden" not in element.attributes
        ]

    def log_text(self, view: View) -> str:
        assert self._client is not None
        return _element(self._page(), _view_id(view)).text

    def label_text(self, view: View) -> str:
        label = self._tree(view)
        assert "whitespace-pre-line" in label.classes  # else the browser joins its lines
        return label.text

    def markdown_blocks(self, view: View) -> list[tuple[str, str]]:
        blocks = []
        for block in self._tree(view).children:
            if block.tag in ("ul", "ol"):
                blocks += [("item", item.all_text) for item in block.children]
            else:
                blocks.append(("text" if block.tag == "p" else block.tag, block.all_text))
        return blocks

    def image_text(self, view: View) -> str:
        image = self._tree(view)
        assert image.tag == "span"  # no picture
        return image.text

    def drawing_text(self, view: View) -> str:
        (drawing,) = [part for part in self._tree(view).walk() if "aria-label" in part.attributes]
        return drawing.attributes["aria-label"] or ""

    def progress(self, view: View) -> Optional[tuple[int, int]]:
        attributes = self._tree(view).attributes
        if "value" not in attributes:  # the browser's bar for a task of unknown length
            return None
        return int(attributes["value"] or 0), int(attributes["max"] or 0)

    def metric_texts(self, view: View) -> list[str]:
        return [part.all_text for part in self._tree(view).children]

    def badge_color(self, view: View) -> Literal["green", "red", "gray"]:
        (badge,) = [part for part in self._tree(view).walk() if "badge" in part.classes]
        if "badge-success" in badge.classes:
            return "green"
        return "red" if "badge-error" in badge.classes else "gray"

    def console_text(self, view: View) -> str:
        return self._console(view).all_text

    def marked_lines(self, view: View) -> list[str]:
        """Read the line that the page tells its script to mark: the script draws the mark."""
        text = self._console(view)
        (mark,) = [
            part for part in self._tree(view).walk() if "data-console-mark" in part.attributes
        ]
        if "data-line" not in mark.attributes:
            return []
        first_line = int(text.attributes["data-first-line"] or 0)
        line = int(mark.attributes["data-line"] or 0) - first_line
        return [text.all_text.split("\n")[line]]

    def styled_parts(self, view: View) -> list[tuple[str, str]]:
        return [
            (part.all_text, _look(part))
            for part in self._console(view).walk()
            if "style" in part.attributes
        ]

    async def save_console(self, view: View, folder: Path) -> Path:
        assert self._client is not None
        (link,) = [part for part in self._tree(view).walk() if "download" in part.attributes]
        response = self._client.get(link.attributes["href"] or "")
        assert response.status_code == 200
        # what the browser saves, in the folder that the user picks
        name = re.search("filename\\*=UTF-8''(.+)", response.headers["content-disposition"])
        assert name is not None
        path = folder / unquote(name[1])
        path.write_bytes(response.content)
        return path

    def _console(self, view: View) -> _Part:
        """Read the box that holds the text of a console."""
        (text,) = [part for part in self._tree(view).walk() if part.tag == "pre"]
        return text


def _look(part: _Part) -> str:
    declarations = (part.attributes["style"] or "").split(";")
    style = dict(declaration.split(":") for declaration in declarations)
    return look_of(
        style.get("color"),
        style.get("background-color"),
        is_bold=style.get("font-weight") == "bold",
        is_italic=style.get("font-style") == "italic",
        is_underlined=style.get("text-decoration") == "underline",
    )
