"""The window, its sidebar, the links and the pages' entries, on Qt."""

from __future__ import annotations

import html
import re
from typing import TYPE_CHECKING, Optional

from qtpy.QtCore import QCoreApplication, QPoint, Qt
from qtpy.QtWidgets import (
    QLabel,
    QToolBar,
    QWidget,
)

from composeui.qtcore._renderers.actions import QtActionRenderer
from composeui.qtcore._renderers.navigation import QtRouterRenderer
from composeui.qtcore.widgets.qpageentry import QPageEntry, QPageToolBar
from composeui.qtcore.widgets.qpagetrail import QPageCrumb, QPageTrail
from composeui.qtcore.widgets.qsidebar import QSidebar
from tests.contracts.driver import check_worked
from tests.contracts.qtdriver.base import QtBase, _drawn, _label, _widget
from tests.contracts.support import main_router, main_rows

if TYPE_CHECKING:
    from qtpy.QtWidgets import QMenu

    from composeui.core.view import Router, View


class QtNavigation(QtBase):
    _step_menu: Optional[QMenu] = None

    def window_title(self) -> str:
        assert self._main_view is not None
        return _widget(self._main_view).windowTitle()

    def sidebar_button_text(self, view: View) -> str:
        return _sidebar(view).toggle.toolTip()

    async def click_sidebar_button(self, view: View) -> None:
        button = _sidebar(view).toggle
        assert button.isVisible()  # Qt would click it hidden too
        self._qtbot.mouseClick(button, Qt.MouseButton.LeftButton)

    async def click_link(self, view: View) -> None:
        label = _label(view)
        # on its text, the link: the label's start
        self._qtbot.mouseClick(label, Qt.MouseButton.LeftButton, pos=QPoint(2, label.height() // 2))

    def crumbs(self, view: View) -> list[tuple[str, bool]]:
        parts = _label(view).text().split(" \u203a ")
        links = [re.fullmatch(r'<a href="\d+">(.*)</a>', part) for part in parts]
        return [
            (html.unescape(part if link is None else link.group(1)), link is not None)
            for part, link in zip(parts, links)
        ]

    async def click_crumb(self, view: View, text: str) -> None:
        links = [crumb for crumb, is_link in self.crumbs(view) if is_link]
        label = self._focus(_label(view))
        # Tab moves from link to link in the label, Enter follows the one it's on
        for _ in range(links.index(text) + 1):
            self._qtbot.keyClick(label, Qt.Key.Key_Tab)
        self._qtbot.keyClick(label, Qt.Key.Key_Return)

    def page_entries(self, router: Router) -> list[str]:
        check_worked(router)
        renderer = router.renderer
        assert isinstance(renderer, QtRouterRenderer)
        holder = renderer.entries
        if holder is None:  # the app shows its pages itself
            return []
        widgets: list[Optional[QWidget]]
        if isinstance(holder, QPageToolBar):
            widgets = [_page_entry(page.action) for page in router.pages]
        else:
            layout = holder.layout()
            assert layout is not None
            items = (layout.itemAt(index) for index in range(layout.count()))
            widgets = [item.widget() for item in items if item is not None]
        entries: list[str] = []
        for widget in widgets:
            if widget is None or not widget.isVisibleTo(holder):
                continue
            if isinstance(widget, QPageEntry):
                entries.append(_entry_text(widget))
            else:
                assert isinstance(widget, QLabel)
                entries.append(f"[{widget.text()}]")
        return entries

    async def click_page_entry(self, router: Router, title: str) -> None:
        check_worked(router)
        (page,) = [page for page in router.pages if page.title == title]
        self._qtbot.mouseClick(_page_entry(page.action).button, Qt.MouseButton.LeftButton)

    def inner_rows(self) -> list[list[str]]:
        check_worked(main_router(self._main_view))
        assert self._window is not None
        QCoreApplication.processEvents()  # the window places a row docked just now
        rows: list[tuple[int, list[str]]] = []
        for bar in self._window.findChildren(QToolBar):
            if not bar.isVisible():
                continue
            if isinstance(bar, QPageToolBar):
                texts = [_entry_text(entry) for entry in bar.findChildren(QPageEntry)]
            else:
                texts = [
                    _drawn(crumb.text()) + ("" if crumb.list_menu is None else " ▾")
                    for crumb in _steps(bar)
                ]
            rows.append((bar.y(), texts))
        return [texts for _, texts in sorted(rows)][main_rows(self._main_view) :]

    def step_separators(self) -> int:
        check_worked(main_router(self._main_view))
        assert self._window is not None
        (trail,) = self._window.findChildren(QPageTrail)
        return sum(label.isVisible() for label in trail.findChildren(QLabel))

    async def click_step(self, title: str) -> list[str]:
        check_worked(main_router(self._main_view))
        assert self._window is not None
        (crumb,) = [
            crumb
            for bar in self._window.findChildren(QPageTrail)
            for crumb in _steps(bar)
            if _drawn(crumb.text()) == title
        ]
        self._step_menu = menu = crumb.list_menu
        if menu is None:
            self._qtbot.mouseClick(crumb, Qt.MouseButton.LeftButton)
            return []
        # the click waits until its list closes: another list, as the user opens it
        menu.popup(crumb.mapToGlobal(crumb.rect().bottomLeft()))
        return [
            ("> " if action.isChecked() else "")
            + _drawn(action.text()).replace("\t", " ")
            + ("" if action.isEnabled() else " (off)")
            for action in menu.actions()
        ]

    async def pick_step_page(self, title: str) -> None:
        menu = self._step_menu
        assert menu is not None
        (action,) = [
            action for action in menu.actions() if _drawn(action.text()).split("\t")[0] == title
        ]
        place = menu.actionGeometry(action).center()
        self._qtbot.mouseClick(menu, Qt.MouseButton.LeftButton, pos=place)
        self._qtbot.waitUntil(lambda: not menu.isVisible())


def _sidebar(view: View) -> QSidebar:
    sidebar = _widget(view)
    assert isinstance(sidebar, QSidebar)
    return sidebar


def _entry_text(entry: QPageEntry) -> str:
    current = "> " if entry.button.isChecked() else ""
    return f"{current}{_drawn(entry.button.text())} {entry.badge}".rstrip()


def _steps(trail: QToolBar) -> list[QPageCrumb]:
    """Get the titles that the breadcrumb shows, from left to right."""
    crumbs = [crumb for crumb in trail.findChildren(QPageCrumb) if crumb.isVisible()]
    return sorted(crumbs, key=lambda crumb: crumb.x())


def _page_entry(action: View) -> QPageEntry:
    renderer = action.renderer
    assert isinstance(renderer, QtActionRenderer)
    assert renderer.entry is not None
    return renderer.entry
