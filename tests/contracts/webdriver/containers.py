"""The tabs, expanders, splitters, lists and layouts, on the web.

A client without a browser lays nothing out. The driver reads where the views go from what the
page tells the browser: the classes of a wide page's rows and columns, and the shares and the
cells in their styles. How the browser draws them is for `tests/test_browser.py`.
"""

from __future__ import annotations

import json
import re
from itertools import groupby
from typing import TYPE_CHECKING, Optional

from composeui.core.view import PageView
from tests.contracts.driver import check_worked
from tests.contracts.webdriver.base import WebBase

if TYPE_CHECKING:
    from collections.abc import Callable

    from composeui.core.view import ExpanderView, SplitterView, TabView, View
    from tests.contracts.webdriver.base import _Part

#: the pixels of a splitter's panes, side by side or one above the other
_PANES_LENGTH = 1000
#: the pixels that a key moves a border by, and the shortest that a pane gets, as in `page.js`
_KEY_STEP = 16
_PANE_MINIMUM = 48


class WebContainers(WebBase):
    def shown_lines(self, view: View) -> list[list[str]]:
        reader = self._read(view)
        if reader.root is None and isinstance(view, PageView):  # not shown: not sent
            return []
        assert reader.root is not None
        return [] if reader.is_in_hidden else _lines(reader.root)

    def frame_title(self, view: View) -> Optional[str]:
        frame = self._tree(view)
        if frame.tag != "fieldset":
            return None
        return "".join(part.text for part in frame.children if part.tag == "legend")

    def tabs(self, view: TabView) -> list[str]:
        for page in view.tabs:
            check_worked(page)
        return [
            ("> " if tab.attributes["aria-selected"] == "true" else "")
            + tab.all_text
            + (" (off)" if "disabled" in tab.attributes else "")
            for tab in self._tab_buttons(view)
            if "hidden" not in tab.attributes
        ]

    async def click_tab(self, view: TabView, title: str) -> None:
        titles = [page.title for page in view.tabs]
        tab = self._tab_buttons(view)[titles.index(title)]
        if "disabled" not in tab.attributes:  # the browser sends nothing for one
            self._send(view, json.loads(tab.attributes["hx-vals"] or "{}"))

    def expander_title(self, view: ExpanderView) -> tuple[str, bool]:
        details = self._tree(view)
        return _summary(details).text, "open" in details.attributes

    async def click_expander(self, view: ExpanderView) -> None:
        details = self._tree(view)
        if "pointer-events-none" not in _summary(details).classes:  # the browser ignores a click
            is_open = "open" in details.attributes
            self._send(view, {"event": "toggle", "open": "false" if is_open else "true"})

    def pane_shares(self, view: SplitterView) -> list[int]:
        shares = self._shares(view)
        return [round(100 * share / sum(shares)) for share in shares]

    async def drag_border(self, view: SplitterView, border: int, percent: int) -> None:
        pixels = round(_PANES_LENGTH * percent / 100)
        self._move_border(view, border, lambda _before, _after: {"lengths": pixels})

    async def press_border(self, view: SplitterView, border: int, step: int) -> None:
        def moves(before: int, after: int) -> dict[str, int]:
            most = after - _PANE_MINIMUM if step > 0 else before - _PANE_MINIMUM
            return {"lengths": step * min(_KEY_STEP, most), "furthest": step * most}

        self._move_border(view, border, moves)

    def _move_border(
        self, view: SplitterView, border: int, moves: Callable[[int, int], dict[str, int]]
    ) -> None:
        """Post the panes' lengths once the border moved by each of the `moves`, in pixels.

        `moves` gets the lengths of the panes shown on each side of the border.
        """
        borders = [
            part for part in self._tree(view).walk() if part.attributes.get("role") == "separator"
        ]
        if "aria-disabled" in borders[border].attributes:  # the page's script ignores it
            return
        shares = self._shares(view)
        lengths = [round(_PANES_LENGTH * share / sum(shares)) for share in shares]
        before = max(index for index in range(border + 1) if lengths[index] > 0)
        after = min(index for index in range(border + 1, len(lengths)) if lengths[index] > 0)
        post = {"event": "resize"}
        for name, pixels in moves(lengths[before], lengths[after]).items():
            moved = list(lengths)
            moved[before] += pixels
            moved[after] -= pixels
            post[name] = ",".join(map(str, moved))
        self._send(view, post)

    def _tab_buttons(self, view: TabView) -> list[_Part]:
        return [part for part in self._tree(view).walk() if part.attributes.get("role") == "tab"]

    def _shares(self, view: SplitterView) -> list[int]:
        """Read the panes' shares; 0 for one whose view is hidden, which hides it (`app.css`)."""
        panes = [part for part in self._tree(view).walk() if "data-pane" in part.attributes]
        return [
            0
            if any("hidden" in part.attributes for part in pane.children)
            else int(_style(pane, r"--share: (\d+) 1 0%")[0])
            for pane in panes
        ]


def _lines(part: _Part) -> list[list[str]]:
    """Read the labels of an element as a wide page places them (`shown_lines`)."""
    if part.hides_its_parts:
        return []
    if part.attributes.get("data-cui") == "label":
        return [[part.text]]
    if part.tag == "h2":  # a sidebar's title
        return [[part.text]]
    if "data-columns" in part.attributes:  # a grid
        cells = [(_style(cell, r"--area: (\d+) / (\d+)"), _lines(cell)) for cell in part.children]
        placed = sorted((int(row), int(column), lines) for (row, column), lines in cells)
        rows = [[lines for *_, lines in row] for _, row in groupby(placed, key=lambda c: c[0])]
        return [line for row in rows for line in _side_by_side(row)]
    if part.classes & {"@2xl:flex-row", "flex-wrap"}:
        return _side_by_side([_lines(child) for child in part.children])
    return [line for child in part.children for line in _lines(child)]


def _side_by_side(cells: list[list[list[str]]]) -> list[list[str]]:
    """Put the labels of a row's cells on one line."""
    line = [text for lines in cells for texts in lines for text in texts]
    return [line] if line else []


def _style(part: _Part, pattern: str) -> tuple[str, ...]:
    """Read what `pattern` finds in the style of an element."""
    found = re.search(pattern, part.attributes.get("style") or "")
    assert found is not None
    return found.groups()


def _summary(details: _Part) -> _Part:
    (summary,) = [part for part in details.children if part.tag == "summary"]
    return summary
