"""The tabs, expanders, splitters, lists and layouts, on Textual."""

from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING, Optional

from textual.widgets import Label, Tab, Tabs
from textual.widgets.collapsible import CollapsibleTitle

from composeui.textualcore._renderers.containers import TextualTabPageRenderer
from composeui.textualcore.widgets.composesplitter import ComposeSplitter, SplitterHandle
from composeui.textualcore.widgets.composetabbedcontent import ComposeTabbedContent
from tests.contracts.driver import check_worked
from tests.contracts.textualdriver.base import TextualBase, _widget

if TYPE_CHECKING:
    from composeui.core.view import ExpanderView, SplitterView, TabPage, TabView, View


class TextualContainers(TextualBase):
    def shown_lines(self, view: View) -> list[list[str]]:
        lines: defaultdict[int, list[tuple[int, str]]] = defaultdict(list)
        for label in _widget(view).query(Label):
            if label.region.area > 0:  # none: hidden, or in what is
                lines[label.region.y].append((label.region.x, str(label.render())))
        return [[text for _, text in sorted(line)] for _, line in sorted(lines.items())]

    def frame_title(self, view: View) -> Optional[str]:
        layout = _widget(view)
        if layout.styles.border.top[0] == "":
            return None
        title = layout.border_title
        # as drawn: Textual reads the markup of a title given as a text
        return "" if title is None else layout.render_str(title).plain

    def tabs(self, view: TabView) -> list[str]:
        for page in view.tabs:
            check_worked(page)
        return [
            ("> " if tab.has_class("-active") else "")
            + " ".join(str(tab.render()).split())
            + (" (off)" if tab.is_disabled else "")
            for tab in _tabbed(view).query_one(Tabs).query(Tab)
            if tab.display
        ]

    async def click_tab(self, view: TabView, title: str) -> None:
        assert self._pilot is not None
        tabbed = _tabbed(view)
        (page,) = [page for page in view.tabs if page.title == title]
        await self._pilot.click(_tab(tabbed, page))
        await self._pilot.pause()

    def expander_title(self, view: ExpanderView) -> tuple[str, bool]:
        title = _widget(view).query_one(CollapsibleTitle)
        mark, text = str(title.render()).split(" ", maxsplit=1)
        assert mark in (title.collapsed_symbol, title.expanded_symbol)
        return text, mark == title.expanded_symbol

    async def click_expander(self, view: ExpanderView) -> None:
        assert self._pilot is not None
        await self._pilot.click(_widget(view).query_one(CollapsibleTitle))
        await self._pilot.pause()

    def pane_shares(self, view: SplitterView) -> list[int]:
        lengths = _lengths(_splitter(view))
        return [round(100 * length / sum(lengths)) for length in lengths]

    async def drag_border(self, view: SplitterView, border: int, percent: int) -> None:
        assert self._pilot is not None
        splitter = _splitter(view)
        handle = list(splitter.query(SplitterHandle))[border]
        cells = round(percent * sum(_lengths(splitter)) / 100)
        # on the screen: the border follows the mouse
        x, y = handle.region.offset
        end = (x, y + cells) if splitter.is_vertical else (x + cells, y)
        await self._pilot.mouse_down(handle, offset=(0, 0))
        if percent != 0:
            await self._pilot.hover(None, offset=end)
        await self._pilot.mouse_up(None, offset=end)
        await self._pilot.pause()

    async def press_border(self, view: SplitterView, border: int, step: int) -> None:
        splitter = _splitter(view)
        list(splitter.query(SplitterHandle))[border].focus()
        back, on = ("up", "down") if splitter.is_vertical else ("left", "right")
        await self._press(on if step > 0 else back)


def _tabbed(view: View) -> ComposeTabbedContent:
    tabbed = _widget(view)
    assert isinstance(tabbed, ComposeTabbedContent)
    return tabbed


def _tab(tabbed: ComposeTabbedContent, page: TabPage) -> Tab:
    check_worked(page)
    assert isinstance(page.renderer, TextualTabPageRenderer)
    assert page.renderer.widget is not None
    return tabbed.get_tab(page.renderer.widget)


def _splitter(view: View) -> ComposeSplitter:
    splitter = _widget(view)
    assert isinstance(splitter, ComposeSplitter)
    return splitter


def _lengths(splitter: ComposeSplitter) -> list[int]:
    """Get the panes' lengths as the screen shows them, in cells; 0 for a hidden one."""
    regions = [pane.region for pane in splitter.panes]
    return [region.height if splitter.is_vertical else region.width for region in regions]
