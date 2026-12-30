"""The buttons, menus, toolbars and ribbons, on Qt."""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from qtpy.QtCore import Qt
from qtpy.QtGui import QKeySequence
from qtpy.QtWidgets import (
    QFrame,
    QMainWindow,
    QMenu,
    QPushButton,
    QTabWidget,
    QToolBar,
    QToolButton,
    QWidget,
)

from composeui.core._views.actions import scheme_text
from composeui.core.view import ButtonVariant
from tests.contracts.driver import check_worked
from tests.contracts.driver.actions import SEPARATOR
from tests.contracts.qtdriver.base import QtBase, _drawn, _widget
from tests.contracts.support import check_entries_worked

if TYPE_CHECKING:
    from qtpy.QtGui import QAction

    from composeui.core.view import ColorScheme, Ribbon, ThemeMenu, View


class QtActions(QtBase):
    def button_text(self, view: View) -> str:
        button = _button(view)
        return _drawn(button.text()) + ("" if button.isEnabled() else " (off)")

    def button_look(self, view: View) -> ButtonVariant:
        button = _button(view)
        if _is_red(button):
            return ButtonVariant.DANGER
        # the style draws the default button emphasized
        return ButtonVariant.PRIMARY if button.isDefault() else ButtonVariant.SECONDARY

    async def click_button(self, view: View) -> None:
        button = _button(view)
        assert button.isVisible()  # Qt would click it, in no window too
        self._qtbot.mouseClick(button, Qt.MouseButton.LeftButton)

    async def entries(self, view: View) -> list[str]:
        check_entries_worked(view)
        entries = [
            SEPARATOR
            if action is None
            else ("✓ " if action.isChecked() else "")
            + _drawn(action.text())
            + ("" if self._is_offered(view, action) else " (off)")
            for action in self._open_entries(view)
        ]
        menu = _menu_of(view)
        if menu is not None and menu.isVisible():
            self._qtbot.keyClick(menu, Qt.Key.Key_Escape)
            assert not menu.isVisible()
        return entries

    async def pick_entry(self, view: View, text: str) -> None:
        check_entries_worked(view)
        (action,) = [
            action
            for action in self._open_entries(view)
            if action is not None and _drawn(action.text()) == text
        ]
        assert self._is_offered(view, action)
        menu = _menu_of(view)
        if menu is None:
            self._qtbot.mouseClick(_tool_button(_widget(view), action), Qt.MouseButton.LeftButton)
            return
        place = menu.actionGeometry(action).center()
        self._qtbot.mouseClick(menu, Qt.MouseButton.LeftButton, pos=place)
        self._qtbot.waitUntil(lambda: not menu.isVisible())

    async def pick_scheme(self, view: ThemeMenu, scheme: ColorScheme) -> bool:
        await self.pick_entry(view, scheme_text(scheme))
        return True

    def ribbon_tabs(self, view: Ribbon) -> list[str]:
        tabs = _widget(view).findChild(QTabWidget)
        assert isinstance(tabs, QTabWidget)
        for tab in view.children_views:
            check_worked(tab)
        if not tabs.isVisible():
            return []
        return [
            _drawn(tabs.tabText(index))
            + ("" if tabs.isEnabled() and tabs.isTabEnabled(index) else " (off)")
            for index in range(tabs.count())
            if tabs.isTabVisible(index)
        ]

    async def press_shortcut(self, keys: str) -> None:
        assert self._window is not None
        self._activate(self._window)
        self._qtbot.keySequence(self._window, QKeySequence(keys))

    @staticmethod
    def _is_offered(view: View, action: QAction) -> bool:
        """Read whether the user can pick `action`: its button too, in a toolbar or a tab."""
        holder = _menu_of(view) or _tool_button(_widget(view), action)
        return action.isEnabled() and holder.isEnabled()

    def _open_entries(self, view: View) -> list[Optional[QAction]]:
        """Open the list of `view`, if it has one, and get the actions shown; None for a line."""
        widget = _widget(view)
        menu = _menu_of(view)
        if menu is not None:
            if isinstance(widget, QPushButton):
                if not (widget.isVisible() and widget.isEnabled()):
                    return []
                # a click waits until the list closes: open it as the click does
                menu.popup(widget.mapToGlobal(widget.rect().bottomLeft()))
            else:
                assert isinstance(self._window, QMainWindow)
                bar = self._window.menuBar()
                assert menu.menuAction() in bar.actions()
                menu.popup(bar.mapToGlobal(bar.rect().bottomLeft()))
            return _shown(menu)
        if isinstance(widget, QToolBar):
            return _shown(widget) if widget.isVisible() else []
        return self._open_tab(view, widget)

    def _open_tab(self, view: View, page: QWidget) -> list[Optional[QAction]]:
        """Click a ribbon's tab, and get the actions of its buttons, a line between two groups."""
        assert self._window is not None
        (tabs,) = [
            tabs for tabs in self._window.findChildren(QTabWidget) if tabs.indexOf(page) >= 0
        ]
        index = tabs.indexOf(page)
        if not (tabs.isVisible() and tabs.isTabVisible(index)):
            return []
        bar = tabs.tabBar()
        self._qtbot.mouseClick(bar, Qt.MouseButton.LeftButton, pos=bar.tabRect(index).center())
        if not page.isVisible():  # a disabled tab doesn't show
            return []
        entries: list[Optional[QAction]] = []
        has_line = False  # the previous group's, on its right
        for group in view.children_views:
            shown = [
                button.defaultAction()
                for button in _widget(group).findChildren(QToolButton)
                if button.isVisible()
            ]
            entries += [None, *shown] if has_line and shown else shown
            has_line = any(
                frame.isVisible() and frame.frameShape() is QFrame.Shape.VLine
                for frame in _widget(group).findChildren(QFrame)
            )
        return entries


def _button(view: View) -> QPushButton:
    button = _widget(view)
    assert isinstance(button, QPushButton)
    return button


def _menu_of(view: View) -> Optional[QMenu]:
    """Get the list of a menu or a menu button; None for a toolbar or a ribbon's tab."""
    widget = _widget(view)
    if isinstance(widget, QPushButton):
        menu = widget.menu()
        assert isinstance(menu, QMenu)
        return menu
    return widget if isinstance(widget, QMenu) else None


def _shown(holder: QMenu | QToolBar) -> list[Optional[QAction]]:
    return [
        None if action.isSeparator() else action
        for action in holder.actions()
        if action.isVisible()
    ]


def _tool_button(holder: QWidget, action: QAction) -> QWidget:
    """Find the button that shows `action` in a toolbar or on a ribbon's page."""
    if isinstance(holder, QToolBar):
        button = holder.widgetForAction(action)
        assert button is not None
        return button
    (tool_button,) = [
        button for button in holder.findChildren(QToolButton) if button.defaultAction() is action
    ]
    return tool_button


def _is_red(button: QPushButton) -> bool:
    """Read whether the button is drawn in red, its text or its background."""
    button.repaint()
    image = button.grab().toImage()
    colors = (image.pixelColor(x, y) for x in range(image.width()) for y in range(image.height()))
    return any(color.red() > 200 and max(color.green(), color.blue()) < 80 for color in colors)
