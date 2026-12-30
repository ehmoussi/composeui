"""The window, its sidebar, the links and the pages' entries, on Textual."""

from __future__ import annotations

from typing import TYPE_CHECKING

from textual.widgets import (
    Label,
    OptionList,
)

from composeui.textualcore._renderers.actions import TextualActionRenderer
from composeui.textualcore._renderers.navigation import (
    TextualRouterRenderer,
)
from composeui.textualcore.widgets.composelink import ComposeBreadcrumb, ComposeLink
from composeui.textualcore.widgets.composemenubutton import ComposeMenuPopup
from composeui.textualcore.widgets.composesidebar import ComposeSidebar
from composeui.textualcore.widgets.composetoolbar import (
    ComposeToolbar,
    ComposeToolbarButton,
    ComposeTrailSeparator,
)
from tests.contracts.driver import check_worked
from tests.contracts.support import main_router, main_rows
from tests.contracts.textualdriver.base import TextualBase, _widget

if TYPE_CHECKING:
    from composeui.core.view import Router, View


class TextualNavigation(TextualBase):
    def window_title(self) -> str:
        assert self._pilot is not None
        assert self._main_view is not None
        check_worked(self._main_view)
        return self._pilot.app.title

    def sidebar_button_text(self, view: View) -> str:
        return str(_sidebar(view).toggle.tooltip)

    async def click_sidebar_button(self, view: View) -> None:
        await self._click(_sidebar(view).toggle)

    async def click_link(self, view: View) -> None:
        link = _widget(view)
        assert isinstance(link, ComposeLink)
        # by key: `click_crumb` clicks with the mouse
        await self._focus(link)
        await self._press("enter")

    def crumbs(self, view: View) -> list[tuple[str, bool]]:
        breadcrumb = _widget(view)
        assert isinstance(breadcrumb, ComposeBreadcrumb)
        return [
            (str(part.render()), isinstance(part, ComposeLink))
            for part in breadcrumb.children
            if isinstance(part, ComposeLink)
            or (isinstance(part, Label) and not part.has_class("-separator"))
        ]

    def page_entries(self, router: Router) -> list[str]:
        check_worked(router)
        renderer = router.renderer
        assert isinstance(renderer, TextualRouterRenderer)
        holder = renderer.entries
        if holder is None:  # the app shows its pages itself
            return []
        entries: list[str] = []
        for widget in holder.children:
            if not widget.display:
                continue
            if isinstance(widget, ComposeToolbarButton):
                current = "> " if widget.variant == "primary" else ""
                entries.append(current + " ".join(str(widget.label).split()))
            else:
                assert isinstance(widget, Label)
                entries.append(f"[{widget.render()}]")
        return entries

    async def click_page_entry(self, router: Router, title: str) -> None:
        check_worked(router)
        (page,) = [page for page in router.pages if page.title == title]
        renderer = page.action.renderer
        assert isinstance(renderer, TextualActionRenderer)
        assert renderer.button is not None
        # by key: a button can take a click only some time after the last
        await self._focus(renderer.button)
        await self._press("enter")

    def inner_rows(self) -> list[list[str]]:
        check_worked(main_router(self._main_view))
        assert self._pilot is not None
        rows = [
            [
                ("> " if button.variant == "primary" else "") + " ".join(str(button.label).split())
                for button in bar.query(ComposeToolbarButton)
                if button.display
            ]
            for bar in self._pilot.app.query(ComposeToolbar)
            if bar.display
        ]
        return rows[main_rows(self._main_view) :]

    def step_separators(self) -> int:
        check_worked(main_router(self._main_view))
        assert self._pilot is not None
        return sum(mark.display for mark in self._pilot.app.query(ComposeTrailSeparator))

    async def click_step(self, title: str) -> list[str]:
        check_worked(main_router(self._main_view))
        assert self._pilot is not None
        trail = self._pilot.app.query(ComposeToolbar).last()
        (button,) = [
            button
            for button in trail.query(ComposeToolbarButton)
            if button.display and str(button.label).removesuffix(" ▾") == title
        ]
        # Textual ignores a press for 0.2 s after the last one of the same button
        await self.wait_until(lambda: not button.has_class("-active"))
        await self._focus(button)
        await self._press("enter")
        popup = self._pilot.app.screen
        if not isinstance(popup, ComposeMenuPopup):
            return []
        return [
            str(option.prompt).replace("✓", ">").strip().replace("  ", " ")
            + (" (off)" if option.disabled else "")
            for option in popup.query_one(OptionList).options
        ]

    async def pick_step_page(self, title: str) -> None:
        assert self._pilot is not None
        options = self._pilot.app.screen.query_one(OptionList).options
        (text,) = [str(option.prompt) for option in options if title in str(option.prompt)]
        await self._pick_listed(text)

    async def click_crumb(self, view: View, text: str) -> None:
        assert self._pilot is not None
        breadcrumb = _widget(view)
        assert isinstance(breadcrumb, ComposeBreadcrumb)
        (link,) = [part for part in breadcrumb.query(ComposeLink) if str(part.render()) == text]
        await self._pilot.click(link)
        await self._pilot.pause()


def _sidebar(view: View) -> ComposeSidebar:
    sidebar = _widget(view)
    assert isinstance(sidebar, ComposeSidebar)
    return sidebar
