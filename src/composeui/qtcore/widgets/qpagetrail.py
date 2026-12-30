"""The breadcrumb of the routers inside the page shown: a toolbar of a button for each."""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING, Any

from qtpy.QtGui import QAction, QActionGroup
from qtpy.QtWidgets import (
    QLabel,
    QMenu,
    QStyle,
    QStyleOptionToolButton,
    QStylePainter,
    QToolBar,
    QToolButton,
)
from typing_extensions import override

from composeui.qtcore.widgets.qactionmenu import QActionMenu
from composeui.qtcore.widgets.qplaintext import plain_title

if TYPE_CHECKING:
    from collections.abc import Iterable

    from qtpy.QtCore import QSize
    from qtpy.QtGui import QPaintEvent


#: after the title of a crumb with a list
_CHEVRON = " \u25be"


def _trigger_shown(action: QAction) -> None:
    """Trigger `action`, unless the app hid it since the list opened: Qt would still do it."""
    if action.isVisible():
        action.trigger()


class QPageCrumb(QToolButton):
    """The title of the page that a router shows; with a list, a click opens its pages."""

    def __init__(self, *, has_list: bool, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.setAutoRaise(True)
        #: filled as it opens (`list_pages`); None for a crumb without a list
        self.list_menu: QMenu | None = None
        if has_list:
            self.list_menu = QActionMenu(self)
            # one page shows at a time: a style draws round marks, not check boxes
            self._listed = QActionGroup(self.list_menu)
            self.setMenu(self.list_menu)
            self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        #: the toolbar's actions that show it, and the separator before it
        self.shown_by: list[QAction] = []

    def set_last(self, is_last: bool) -> None:
        """Show it bold, as the page shown, at the end of the breadcrumb."""
        font = self.font()
        font.setBold(is_last)
        self.setFont(font)

    @override
    def sizeHint(self) -> QSize:
        size = super().sizeHint()
        if self.list_menu is not None:
            size.setWidth(size.width() + self.fontMetrics().horizontalAdvance(_CHEVRON))
        return size

    @override
    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QStylePainter(self)
        option = QStyleOptionToolButton()
        self.initStyleOption(option)
        if self.list_menu is not None:
            # a chevron after the text, in place of the style's arrow, too small in a corner
            option.features &= ~QStyleOptionToolButton.ToolButtonFeature.HasMenu
            option.text += _CHEVRON
        painter.drawComplexControl(QStyle.ComplexControl.CC_ToolButton, option)

    def show_in_trail(self, is_shown: bool) -> None:
        for action in self.shown_by:
            action.setVisible(is_shown)

    def list_pages(self, pages: Iterable[tuple[QAction, str]]) -> None:
        """List `pages`, the action of each with its badge, in place of those listed before."""
        assert self.list_menu is not None  # it opens
        self.list_menu.clear()
        for action, badge in pages:
            # an action of its own: a menu shows no badge but in its text, after a tab, where a
            # shortcut would be
            text = f"{action.text()}\t{plain_title(badge)}" if badge else action.text()
            item = QAction(action.icon(), text, self.list_menu)
            item.setCheckable(True)
            self._listed.addAction(item)
            item.setChecked(action.isChecked())
            item.setEnabled(action.isEnabled())
            item.triggered.connect(partial(_trigger_shown, action))
            self.list_menu.addAction(item)


class QPageTrail(QToolBar):
    """The breadcrumb, which the window docks below its toolbars."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.setMovable(False)
        self.toggleViewAction().setVisible(False)  # no way to close it
        self._has_crumbs = False

    def add_crumb(self, *, has_list: bool) -> QPageCrumb:
        """Add a crumb at the end, after a separator but for the first one, and return it."""
        crumb = QPageCrumb(has_list=has_list)
        if self._has_crumbs:
            crumb.shown_by.append(self.addWidget(QLabel("\u203a")))
        self._has_crumbs = True
        crumb.shown_by.append(self.addWidget(crumb))
        return crumb
