"""Qt action, menu, menu button, separator, toolbar and ribbon renderers."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, TypeVar

from qtpy.QtCore import QSize, Qt
from qtpy.QtGui import QAction, QIcon, QKeySequence, QPalette
from qtpy.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QSizePolicy,
    QTabWidget,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from typing_extensions import override

from composeui.core.view import (
    ActionView,
    ButtonVariant,
    ColorScheme,
    Menu,
    MenuButtonView,
    PageAction,
    PickFileAction,
    Ribbon,
    RibbonGroup,
    RibbonTab,
    SeparatorAction,
    ThemeMenu,
    ToolBar,
)
from composeui.qtcore._renderers.controls import show_variant
from composeui.qtcore.qtrenderer import QtWidgetRenderer
from composeui.qtcore.theme import choose_scheme
from composeui.qtcore.widgets.qactionmenu import QActionMenu
from composeui.qtcore.widgets.qplaintext import plain_title, plain_tool_tip

if TYPE_CHECKING:
    from collections.abc import Callable

    from composeui.core.view import View
    from composeui.qtcore.widgets.qpageentry import QPageEntry, QPageList, QPageToolBar


class QtActionRenderer(QtWidgetRenderer[ActionView, QAction]):
    def __init__(self, view: ActionView) -> None:
        super().__init__(view)
        self._parent_rendered_object: QWidget | None = None
        #: set by its ribbon: its group, tab and ribbon, which stop it while one is hidden or
        #: disabled. Its shortcut works whatever tab is shown, so its button can't stop it
        self.holders: tuple[View, ...] = ()
        #: set by the breadcrumb showing a page's title: called once the action has its new text,
        #: which the `QAction` doesn't tell, as its signals are blocked then
        self.title_changed: Callable[[], None] | None = None
        #: set by its ribbon group: its button, which Qt, unlike a toolbar's, doesn't hide
        #: with its action
        self.button: QToolButton | None = None
        self._refresh_dispatcher.update(
            {
                "is_visible": self._refresh_action_visible,
                "is_enabled": self._refresh_action_enabled,
                "text": self._refresh_text,
                "icon": self._refresh_icon,
                "data": self._refresh_data,
                "shortcut": self._refresh_shortcut,
                "is_checkable": self._refresh_is_checkable,
                "is_checked": self._refresh_is_checked,
            }
        )
        if isinstance(view, PickFileAction):
            # read by the picker each time it opens
            self._refresh_dispatcher["extensions"] = lambda _view, _action, _value: None
        #: set by its router, for a page's action: its entry, its button and badge
        self.entry: QPageEntry | None = None
        if isinstance(view, PageAction):
            self._refresh_dispatcher.update(
                {"badge": self._refresh_badge, "section": self._refresh_section}
            )

    def show_entry(self, holder: QPageToolBar | QPageList) -> None:
        """Show the page's entry in `holder`, the router's toolbar or side list."""
        view = self._view
        assert isinstance(view, PageAction)  # a page's action
        assert self._rendered_object is not None
        self.entry = holder.add_entry(self._rendered_object)
        holder.set_section(self.entry, view.section)
        self.entry.set_badge(view.badge)
        holder.set_entry_visible(self.entry, view.is_visible)

    def _refresh_badge(self, _view: ActionView, _action: QAction, value: str) -> None:
        if self.entry is not None:
            self.entry.set_badge(value)

    def _refresh_section(self, _view: ActionView, _action: QAction, value: str) -> None:
        if self.entry is not None:
            self.entry.holder.set_section(self.entry, value)

    def set_parent_rendered_object(self, parent: QWidget) -> None:
        self._parent_rendered_object = parent

    @override
    def render(self) -> None:
        if self._rendered_object is None and self._parent_rendered_object:
            self._rendered_object = QAction(self._parent_rendered_object)
            self._relay(self._view.triggered, self._rendered_object.triggered)
            self.refresh()

    @override
    def refresh_attribute(self, attr_name: str, value: Any) -> None:
        # no `QAction` without a parent to show it, e.g. the entry of a page outside a
        # router: nothing to update, and `render` shows the view as it is then
        if self._rendered_object is not None:
            super().refresh_attribute(attr_name, value)

    def show_enabled(self, change: tuple[View, str, bool] | None = None) -> None:
        """Enable the action while it and its holders are enabled, and its holders shown.

        `change` is a view, its field and the value that it is about to take: a view stores
        a new value after its renderer showed it.
        """
        action = self._rendered_object
        assert action is not None  # its group rendered it before any holder shows a change

        def state(view: View, field: str) -> bool:
            if change is not None and change[0] is view and change[1] == field:
                return change[2]
            return bool(getattr(view, field))

        action.setEnabled(
            state(self._view, "is_enabled")
            and all(
                state(holder, "is_enabled") and state(holder, "is_visible")
                for holder in self.holders
            )
        )

    def _refresh_action_visible(self, view: ActionView, action: QAction, value: bool) -> None:
        self._refresh_visible(view, action, value)
        if self.button is not None:
            self.button.setVisible(value)
        if self.entry is not None:
            self.entry.holder.set_entry_visible(self.entry, value)

    def _refresh_action_enabled(self, view: ActionView, _action: QAction, value: bool) -> None:
        self.show_enabled((view, "is_enabled", value))

    def _refresh_text(self, view: ActionView, rendered_object: QAction, text: str) -> None:
        rendered_object.setText(plain_title(text))
        if view.tooltip == "":
            QtActionRenderer._refresh_tooltip(view, rendered_object, "")
        if self.entry is not None:
            self.entry.set_badge(self.entry.badge)  # its name for screen readers
        if self.title_changed is not None:
            self.title_changed()

    @override
    @staticmethod
    def _refresh_tooltip(_view: ActionView, rendered_object: QAction, value: str) -> None:
        # without one, Qt's own: the action's text, each "&&" written as "&"
        rendered_object.setToolTip("")
        rendered_object.setToolTip(plain_tool_tip(value or rendered_object.toolTip()))

    @staticmethod
    def _refresh_icon(_view: ActionView, rendered_object: QAction, icon: str | None) -> None:
        if icon is None:
            rendered_object.setIcon(QIcon())
        else:
            rendered_object.setIcon(QIcon(icon))

    @staticmethod
    def _refresh_data(_view: ActionView, rendered_object: QAction, data: Any) -> None:
        rendered_object.setData(data)

    @staticmethod
    def _refresh_shortcut(
        _view: ActionView, rendered_object: QAction, shortcut: str | None
    ) -> None:
        if shortcut is None:
            rendered_object.setShortcut(QKeySequence())
        else:
            rendered_object.setShortcut(QKeySequence(shortcut))

    @staticmethod
    def _refresh_is_checkable(
        _view: ActionView, rendered_object: QAction, is_checkable: bool
    ) -> None:
        rendered_object.setCheckable(is_checkable)

    @staticmethod
    def _refresh_is_checked(_view: ActionView, rendered_object: QAction, is_checked: bool) -> None:
        rendered_object.setChecked(is_checked)


class QtSeparatorRenderer(QtWidgetRenderer[SeparatorAction, QAction]):
    def __init__(self, view: SeparatorAction) -> None:
        super().__init__(view)
        self._parent_rendered_object: QWidget | None = None

    def set_parent_rendered_object(self, parent: QWidget) -> None:
        self._parent_rendered_object = parent

    @override
    def render(self) -> None:
        if self._rendered_object is None and self._parent_rendered_object is not None:
            self._rendered_object = QAction(self._parent_rendered_object)
            self._rendered_object.setSeparator(True)
            self.refresh()


class QtMenuRenderer(QtWidgetRenderer[Menu, QMenu]):
    def __init__(self, view: Menu) -> None:
        super().__init__(view)
        # a menu of the menu bar shows no tooltip, as on Textual and the web
        self._refresh_dispatcher.update({"title": self._refresh_title, "tooltip": self._noop})
        self._parent_rendered_object: QWidget | None = None

    def set_parent_rendered_object(self, parent: QWidget) -> None:
        self._parent_rendered_object = parent

    @override
    def render(self) -> None:
        if self._rendered_object is None and self._parent_rendered_object is not None:
            self._rendered_object = QActionMenu(self._parent_rendered_object)
            for child_view in self._view.children_views:
                if isinstance(child_view, (ActionView, SeparatorAction)) and isinstance(
                    child_view.renderer, (QtActionRenderer, QtSeparatorRenderer)
                ):
                    child_view.renderer.set_parent_rendered_object(self._rendered_object)
                    child_view.renderer.render()
                    action = child_view.renderer.qt_object
                    assert action is not None
                    self._rendered_object.addAction(action)
            self.refresh()

    @staticmethod
    def _refresh_title(_view: Menu, rendered_object: QMenu, title: str) -> None:
        rendered_object.setTitle(plain_title(title))

    @staticmethod
    def _noop(_view: Menu, _rendered_object: QMenu, _value: object) -> None:
        pass


class QtThemeMenuRenderer(QtMenuRenderer):
    """A menu of the color schemes: the one checked shows the app in it."""

    def __init__(self, view: ThemeMenu) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update({"scheme": self._refresh_scheme})

    @staticmethod
    def _refresh_scheme(_view: Menu, _rendered_object: QMenu, scheme: ColorScheme) -> None:
        choose_scheme(scheme)


class QtMenuButtonRenderer(QtWidgetRenderer[MenuButtonView, QPushButton]):
    """A push button that pops up a menu of its actions, an arrow showing it has one."""

    def __init__(self, view: MenuButtonView) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {"text": self._refresh_text, "variant": self._refresh_variant}
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = button = QPushButton()
            menu = QActionMenu(button)
            entries = [
                child_view.renderer
                for child_view in self._view.children_views
                if isinstance(child_view.renderer, (QtActionRenderer, QtSeparatorRenderer))
            ]
            for entry in entries:
                entry.set_parent_rendered_object(menu)
                entry.render()
                action = entry.qt_object
                assert action is not None
                menu.addAction(action)
            button.setMenu(menu)
            self.refresh()

    @staticmethod
    def _refresh_text(_view: MenuButtonView, rendered_object: QPushButton, value: str) -> None:
        rendered_object.setText(plain_title(value))

    @staticmethod
    def _refresh_variant(
        _view: MenuButtonView, rendered_object: QPushButton, value: ButtonVariant
    ) -> None:
        show_variant(rendered_object, value)


class QtToolBarRenderer(QtWidgetRenderer[ToolBar, QToolBar]):
    """A toolbar of its actions, docked at the top by the main window."""

    def __init__(self, view: ToolBar) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update({"title": self._refresh_title})

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = QToolBar()
            self._rendered_object.setMovable(False)
            self._rendered_object.toggleViewAction().setVisible(False)  # no way to close it
            for child_view in self._view.children_views:
                if isinstance(child_view.renderer, (QtActionRenderer, QtSeparatorRenderer)):
                    child_view.renderer.set_parent_rendered_object(self._rendered_object)
                    child_view.renderer.render()
                    action = child_view.renderer.qt_object
                    assert action is not None
                    self._rendered_object.addAction(action)
            self.refresh()

    @staticmethod
    def _refresh_title(_view: ToolBar, rendered_object: QToolBar, title: str) -> None:
        rendered_object.setWindowTitle(title)


#: the size of a ribbon button's icon, above its text
_RIBBON_ICON_SIZE = QSize(32, 32)


def _ribbon_actions(view: View) -> list[QtActionRenderer]:
    """Get the renderers of the actions in `view`, a ribbon, a tab or a group."""
    actions: list[QtActionRenderer] = []
    views = list(view.children_views)
    while len(views) > 0:
        child = views.pop(0)
        if isinstance(child.renderer, QtActionRenderer):
            actions.append(child.renderer)
        else:
            views.extend(child.children_views)
    return actions


_RendererT = TypeVar("_RendererT")


def _children_of(view: View, kind: type[_RendererT]) -> list[tuple[View, _RendererT]]:
    """Get `view`'s children whose renderer is of `kind`, such as a tab's groups, with it."""
    return [
        (child, child.renderer) for child in view.children_views if isinstance(child.renderer, kind)
    ]


def _show_actions_enabled(view: View, name: str, value: bool) -> None:
    for action in _ribbon_actions(view):
        action.show_enabled((view, name, value))


class QtRibbonGroupRenderer(QtWidgetRenderer[RibbonGroup, QWidget]):
    """A row of large buttons, the text under the icon, the group's title under them.

    A line on its right separates it from the next group.
    """

    def __init__(self, view: RibbonGroup) -> None:
        super().__init__(view)
        self._title: QLabel | None = None
        self._refresh_dispatcher.update(
            {
                "title": self._refresh_title,
                "is_visible": self._refresh_group_visible,
                "is_enabled": self._refresh_group_enabled,
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = widget = QWidget()
            layout = QHBoxLayout(widget)
            layout.setContentsMargins(0, 0, 0, 0)
            column = QVBoxLayout()
            column.setSpacing(2)
            buttons = QHBoxLayout()
            buttons.setSpacing(2)
            for renderer in _ribbon_actions(self._view):
                renderer.button = button = QToolButton(widget)
                renderer.set_parent_rendered_object(widget)
                renderer.render()
                action = renderer.qt_object
                assert action is not None
                button.setDefaultAction(action)
                button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
                button.setIconSize(_RIBBON_ICON_SIZE)
                button.setAutoRaise(True)
                buttons.addWidget(button)
            column.addLayout(buttons)
            self._title = QLabel(widget)
            self._title.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            self._title.setForegroundRole(QPalette.ColorRole.PlaceholderText)
            column.addWidget(self._title)
            layout.addLayout(column)
            line = QFrame(widget)
            line.setFrameShape(QFrame.Shape.VLine)
            line.setFrameShadow(QFrame.Shadow.Sunken)
            layout.addWidget(line)
            self.refresh()

    def _refresh_title(self, _view: RibbonGroup, _widget: QWidget, title: str) -> None:
        assert self._title is not None  # made with the widget
        self._title.setText(title)

    def _refresh_group_visible(self, view: RibbonGroup, widget: QWidget, value: bool) -> None:
        self._refresh_visible(view, widget, value)
        _show_actions_enabled(view, "is_visible", value)

    def _refresh_group_enabled(self, view: RibbonGroup, widget: QWidget, value: bool) -> None:
        self._refresh_enabled(view, widget, value)
        _show_actions_enabled(view, "is_enabled", value)


class QtRibbonTabRenderer(QtWidgetRenderer[RibbonTab, QWidget]):
    """A page of the ribbon's tabs: its groups side by side, from the left.

    Its title, tooltip, shown and enabled state are its tab's, once the ribbon added it.
    """

    def __init__(self, view: RibbonTab) -> None:
        super().__init__(view)
        #: set by the ribbon, once it added the page
        self.tabs: QTabWidget | None = None
        self._refresh_dispatcher.update(
            {
                "title": self._refresh_title,
                "tooltip": self._refresh_tab_tooltip,
                "is_visible": self._refresh_tab_visible,
                "is_enabled": self._refresh_tab_enabled,
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = page = QWidget()
            layout = QHBoxLayout(page)
            layout.setContentsMargins(4, 4, 4, 2)
            for _, renderer in _children_of(self._view, QtRibbonGroupRenderer):
                group = renderer.qt_object
                assert group is not None  # rendered before its tab
                layout.addWidget(group)
            layout.addStretch()
            self.refresh()

    def _index(self, page: QWidget) -> int | None:
        """Get the index of `page`'s tab, or None before the ribbon added it."""
        return None if self.tabs is None else self.tabs.indexOf(page)

    def _refresh_title(self, _view: RibbonTab, page: QWidget, title: str) -> None:
        index = self._index(page)
        if index is not None:
            assert self.tabs is not None  # it gave the index
            self.tabs.setTabText(index, plain_title(title))

    def _refresh_tab_tooltip(self, _view: RibbonTab, page: QWidget, value: str) -> None:
        index = self._index(page)
        if index is not None:
            assert self.tabs is not None  # it gave the index
            self.tabs.setTabToolTip(index, plain_tool_tip(value))

    def _refresh_tab_visible(self, view: RibbonTab, page: QWidget, value: bool) -> None:
        index = self._index(page)
        if index is not None:
            assert self.tabs is not None  # it gave the index
            self.tabs.setTabVisible(index, value)
        _show_actions_enabled(view, "is_visible", value)

    def _refresh_tab_enabled(self, view: RibbonTab, page: QWidget, value: bool) -> None:
        index = self._index(page)
        if index is not None:
            assert self.tabs is not None  # it gave the index
            self.tabs.setTabEnabled(index, value)  # its page too
        _show_actions_enabled(view, "is_enabled", value)


class QtRibbonRenderer(QtWidgetRenderer[Ribbon, QToolBar]):
    """The tabs of the ribbon, in a bar docked at the top by the main window, alone on its row.

    Each action is also the tabs' own: its shortcut works whatever tab is shown.
    """

    def __init__(self, view: Ribbon) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "is_visible": self._refresh_ribbon_visible,
                "is_enabled": self._refresh_ribbon_enabled,
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = bar = QToolBar()
            bar.setMovable(False)
            bar.toggleViewAction().setVisible(False)  # no way to close it
            tabs = QTabWidget(bar)
            tabs.setDocumentMode(True)
            tabs.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            for tab_view, tab in _children_of(self._view, QtRibbonTabRenderer):
                page = tab.qt_object
                assert page is not None  # rendered before its ribbon
                tabs.addTab(page, "")
                tab.tabs = tabs
                tab.refresh()
                for group_view, _ in _children_of(tab_view, QtRibbonGroupRenderer):
                    for action in _ribbon_actions(group_view):
                        action.holders = (group_view, tab_view, self._view)
                        action.show_enabled()
                        assert action.qt_object is not None  # rendered by its group
                        tabs.addAction(action.qt_object)
            bar.addWidget(tabs)
            self.refresh()

    def _refresh_ribbon_visible(self, view: Ribbon, bar: QToolBar, value: bool) -> None:
        self._refresh_visible(view, bar, value)
        _show_actions_enabled(view, "is_visible", value)

    def _refresh_ribbon_enabled(self, view: Ribbon, bar: QToolBar, value: bool) -> None:
        self._refresh_enabled(view, bar, value)
        _show_actions_enabled(view, "is_enabled", value)
