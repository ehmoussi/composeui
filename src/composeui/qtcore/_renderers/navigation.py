"""Qt main window, router, sidebar, link and breadcrumb renderers."""

from __future__ import annotations

import functools
import html
import weakref
from collections import deque
from pathlib import Path
from typing import TYPE_CHECKING

from qtpy.QtCore import QSize, Qt, QThread, QTimer
from qtpy.QtGui import QIcon, QKeySequence, QShortcut
from qtpy.QtWidgets import (
    QDockWidget,
    QFileDialog,
    QLabel,
    QMainWindow,
    QMenu,
    QMenuBar,
    QStackedWidget,
    QStatusBar,
    QStyle,
    QToolBar,
    QVBoxLayout,
    QWidget,
)
from typing_extensions import assert_never, override

from composeui.core._views.files import save_download
from composeui.core._views.navigation import NavigationHistory, shown_rows
from composeui.core.backend import (
    FOLLOW_SECONDS,
    entries_place,
    filled_view,
    filled_views,
    inner_routers,
    lists_pages,
    outer_router,
    outermost_router,
    path_inside,
    take_expanded,
)
from composeui.core.registry import RendererType
from composeui.core.renderer import MainRenderer
from composeui.core.view import (
    BreadcrumbView,
    HorizontalView,
    LinkView,
    MainView,
    PageNavigation,
    Router,
    SidebarView,
    SplitterView,
    TabPage,
    TabView,
    VerticalView,
    View,
)
from composeui.qtcore._renderers.actions import (
    QtActionRenderer,
    QtMenuRenderer,
    QtRibbonRenderer,
    QtToolBarRenderer,
)
from composeui.qtcore._renderers.containers import (
    QtPageRenderer,
    _add_content_widget,
    _adopt_dialogs,
)
from composeui.qtcore._renderers.content import QtStatusBarRenderer, QtStatusZonesRenderer
from composeui.qtcore._renderers.files import _file_filters
from composeui.qtcore._renderers.graphics import prepare_opengl_surface
from composeui.qtcore.qtrenderer import QtWidgetRenderer
from composeui.qtcore.qtslot import connect_slot
from composeui.qtcore.taborder import end_tab_order, put_in_tab_order, tab_anchor
from composeui.qtcore.widgets.qcolumnlayout import QColumnLayout
from composeui.qtcore.widgets.qpagearea import QPageArea
from composeui.qtcore.widgets.qpageentry import QPageList, QPageToolBar
from composeui.qtcore.widgets.qpagetrail import QPageCrumb, QPageTrail
from composeui.qtcore.widgets.qplaintext import plain_title, plain_tool_tip
from composeui.qtcore.widgets.qsidebar import QSidebar

if TYPE_CHECKING:
    from collections.abc import Callable

    from qtpy.QtGui import QAction, QCloseEvent

    from composeui.core.jobs import Jobs
    from composeui.core.view import Crumb, DownloadedFile, PageView


def _has_least_height(view: View) -> bool:
    """Tell whether a view in the column `view` fills with a least height (`Fill`), at any depth.

    Only through the views that pass a column's height on: the router's pages scroll on their
    own.
    """
    is_column = not isinstance(view, (SplitterView, TabView))  # their fields aren't a column's
    if is_column and any(filled.minimum_height is not None for filled in filled_views(view)):
        return True
    passing = (HorizontalView, VerticalView, SplitterView, TabView, TabPage)
    return any(
        _has_least_height(child) for child in view.children_views if isinstance(child, passing)
    )


class QtSidebarRenderer(QtWidgetRenderer[SidebarView, QSidebar]):
    """A dock on the window's left: its title and a button retracting it, then its views."""

    def __init__(self, view: SidebarView) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "title": self._refresh_title,
                "toggle_text": self._refresh_toggle_text,
                "is_expanded": self._refresh_is_expanded,
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = QSidebar()
            for view in self._view.children_views:
                _add_content_widget(self._rendered_object.content_layout, view)
            self._rendered_object.finish_content()
            self._connect(self._rendered_object.expanded_changed, self._update_expanded)
            self.refresh()

    @staticmethod
    def _refresh_title(_view: SidebarView, rendered_object: QSidebar, value: str) -> None:
        rendered_object.set_title(value)

    @staticmethod
    def _refresh_toggle_text(_view: SidebarView, rendered_object: QSidebar, value: str) -> None:
        rendered_object.toggle.setToolTip(plain_tool_tip(value))
        rendered_object.toggle.setAccessibleName(value)

    @staticmethod
    def _refresh_is_expanded(_view: SidebarView, rendered_object: QSidebar, value: bool) -> None:
        rendered_object.set_expanded(value)

    def _update_expanded(self, is_expanded: bool) -> None:
        take_expanded(self, self._view, is_expanded=is_expanded)


def _page_action(page: PageView) -> QAction:
    """Get the `QAction` of a page's entry, whose router is rendered."""
    assert isinstance(page.action.renderer, QtActionRenderer)
    action = page.action.renderer.qt_object
    assert action is not None
    return action


class _QtPageStep:
    """A router's step in the breadcrumb: its page's title, and the list of its pages, if any."""

    def __init__(self, router: Router, crumb: QPageCrumb) -> None:
        self._router = router
        self.crumb = crumb
        if crumb.list_menu is None:
            connect_slot(crumb.clicked, crumb, self._show_again)
        else:
            connect_slot(crumb.list_menu.aboutToShow, crumb, self._list_pages)
        for page in router.pages:
            assert isinstance(page.action.renderer, QtActionRenderer)
            page.action.renderer.title_changed = self.show_title  # e.g. in another language

    def show_title(self) -> None:
        page = self._router.current_page
        assert page is not None  # a step's router has pages
        self.crumb.setText(plain_title(_page_action(page).iconText()))

    def _show_again(self) -> None:
        """Show the page of the router as it opens: on the first page inside it."""
        root = outermost_router(self._router)
        root.navigate(path_inside(self._router, self._router.current_route), root.current_query)

    def _list_pages(self) -> None:
        """Fill the crumb's list as it opens, with the pages' titles and badges of then."""
        self.crumb.list_pages(
            [
                (_page_action(page), page.badge)
                for page in self._router.pages
                if page.action.is_visible
            ]
        )


class _QtPageBars:
    """The rows below the window's toolbars: the entries of the routers inside the page shown.

    A toolbar per router, or one breadcrumb for them all (`entries_place`). Each is docked the
    first time its page shows, as the page is built then, and hidden with it.
    """

    def __init__(self, router: Router, window: QMainWindow) -> None:
        self._router = router
        self._window = window
        self._trail: QPageTrail | None = None
        #: by the `id` of their router, which has no hash and lives as long as this
        self._steps: dict[int, _QtPageStep] = {}
        self._toolbars: dict[int, QPageToolBar] = {}

    def show(self) -> None:
        """Show the rows of the page shown, and hide the others."""
        rows, steps = shown_rows(self._router)
        for router in rows:
            self._add_toolbar(router)
        for router in steps:
            if id(router) not in self._steps:
                self._steps[id(router)] = self._add_step(router)
            self._steps[id(router)].show_title()
        shown = {id(router) for router in (*rows, *steps)}
        for key, toolbar in self._toolbars.items():
            toolbar.setVisible(key in shown)
        for key, step in self._steps.items():
            step.crumb.show_in_trail(key in shown)
            step.crumb.set_last(len(steps) > 0 and key == id(steps[-1]))
        if self._trail is not None:
            self._trail.setVisible(len(steps) > 0)

    def _add_toolbar(self, router: Router) -> None:
        if id(router) not in self._toolbars:
            assert isinstance(router.renderer, QtRouterRenderer)  # its page is built
            toolbar = router.renderer.entries
            assert isinstance(toolbar, QPageToolBar)
            self._toolbars[id(router)] = toolbar
            self._dock(toolbar)

    def _dock(self, bar: QToolBar) -> None:
        self._window.addToolBarBreak()
        self._window.addToolBar(bar)

    def _add_step(self, router: Router) -> _QtPageStep:
        """Add the step of `router`: after its outer router's, which shows with it."""
        if self._trail is None:
            self._trail = QPageTrail()
            self._dock(self._trail)
        # the outermost router's entries are in the window's toolbar or in its sidebar
        has_list = router is not self._router and lists_pages(router)
        return _QtPageStep(router, self._trail.add_crumb(has_list=has_list))


class QtRouterRenderer(QtWidgetRenderer[Router, QStackedWidget]):
    """The pages, stacked, and a toolbar of their actions that the window docks.

    Each page sits in a slot of its own: the stack shows and hides its slots, which
    leaves the page's own `is_visible` to the page. A page is built the first time it's
    shown, so an app's many pages don't slow its start. Back and Forward (Alt+Left and
    Alt+Right, Cmd+[ and Cmd+] on macOS) show again the pages shown before, as a browser does.
    The outermost router keeps this history, with the pages of the routers inside its own, and
    shows their entries below the window's toolbars (`dock_bars`).
    """

    #: read by `Router`: it renders only the page shown, and this renderer the others
    renders_on_demand = True

    def __init__(self, view: Router) -> None:
        super().__init__(view)
        #: the pages' entries: a toolbar that the main window docks
        #: (`PageNavigation.TOOLBAR`), or a list at the top of the main view's sidebar
        #: (`PageNavigation.SIDE_LIST`); None when they show elsewhere, or nowhere
        self.entries: QPageToolBar | QPageList | None = None
        self._slots: dict[str, QWidget] = {}
        self._tab_anchor: QWidget | None = None
        self._history = NavigationHistory(view) if outer_router(view) is None else None
        self._bars: _QtPageBars | None = None
        # the query is the pages' to read: the window shows no address
        self._refresh_dispatcher.update(
            {"current_route": self._refresh_current_route, "current_query": self._no_address}
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = QStackedWidget()
            self._tab_anchor = tab_anchor(self._rendered_object)
            place = entries_place(self._view)
            entries: QPageToolBar | QPageList | None
            if place is PageNavigation.TOOLBAR:
                entries = QPageToolBar(is_inner=outer_router(self._view) is not None)
            elif place is PageNavigation.SIDE_LIST:
                entries = QPageList()
            elif place is PageNavigation.BREADCRUMB or place is PageNavigation.NONE:
                entries = None
            else:  # pragma: no cover
                assert_never(place)
            self.entries = entries
            if self._history is not None:
                self._add_history_keys(self._history, self._rendered_object)
            for page in self._view.pages:
                renderer = page.action.renderer
                assert isinstance(renderer, QtActionRenderer)
                renderer.set_parent_rendered_object(entries or self._rendered_object)
                renderer.render()
                if entries is not None:
                    renderer.show_entry(entries)
                assert renderer.qt_object is not None
                # its keys work also while the sidebar that lists it is retracted
                self._rendered_object.addAction(renderer.qt_object)
                slot = QWidget()
                QVBoxLayout(slot).setContentsMargins(0, 0, 0, 0)
                self._slots[page.route] = slot
                self._rendered_object.addWidget(slot)
                if page.renderer is None:
                    # its dialogs, rendered already, open over the window before it's built
                    _adopt_dialogs(page, self._rendered_object)
            self.refresh()

    def _add_history_keys(self, history: NavigationHistory, stack: QStackedWidget) -> None:
        # the window's keys, but not a dialog's: a modal one takes them all. The first key
        # of each alone: Windows' Back has Backspace too, which a field takes
        for key, move in (
            (QKeySequence.StandardKey.Back, history.back),
            (QKeySequence.StandardKey.Forward, history.forward),
        ):
            shortcut = QShortcut(QKeySequence(key), stack)
            shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
            self._connect(shortcut.activated, move)

    def dock_bars(self, window: QMainWindow) -> None:
        """Show in `window` the entries of the routers inside the pages, if there are any."""
        if len(inner_routers(self._view)) > 0:
            self._bars = _QtPageBars(self._view, window)
            self._view._shown.append(self._show_bars)  # noqa: SLF001 (the router's own hook)
            self._show_bars()

    def _show_bars(self) -> None:
        assert self._bars is not None  # docked
        self.call_on_main_thread(self._bars.show)

    @staticmethod
    def _no_address(_view: Router, _rendered_object: QStackedWidget, _value: object) -> None:
        pass

    def _refresh_current_route(
        self, _view: Router, rendered_object: QStackedWidget, value: str
    ) -> None:
        slot = self._slots.get(value)
        if slot is not None:
            self._fill_slot(value, slot)
            rendered_object.setCurrentWidget(slot)

    def _fill_slot(self, route: str, slot: QWidget) -> None:
        """Put the page on `route` in its slot, building the page the first time it's shown."""
        layout = slot.layout()
        assert layout is not None
        if layout.count() > 0:
            return
        page = self._view.page(route)
        assert page is not None
        if page.renderer is None:
            page.render(RendererType.QT)
        assert isinstance(page.renderer, QtPageRenderer)
        assert page.renderer.qt_object is not None
        end_tab_order(page.renderer.qt_object)
        layout.addWidget(page.renderer.qt_object)
        # its visibility once in the slot: reparenting the widget hid it
        page.renderer.qt_object.setVisible(page.is_visible)
        assert self._tab_anchor is not None  # made with the slots
        put_in_tab_order(self._tab_anchor, [page.renderer.qt_object])


def _link_label() -> QLabel:
    """Get a label of rich text whose links the mouse and the keyboard (Tab, Enter) follow."""
    label = QLabel()
    label.setTextFormat(Qt.TextFormat.RichText)
    label.setTextInteractionFlags(
        Qt.TextInteractionFlag.LinksAccessibleByMouse
        | Qt.TextInteractionFlag.LinksAccessibleByKeyboard
    )
    label.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    return label


class QtLinkRenderer(QtWidgetRenderer[LinkView, QLabel]):
    """A label of one link: a click, or Enter, shows its page in the window."""

    def __init__(self, view: LinkView) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {"text": self._refresh_text, "route": self._noop, "query": self._noop}
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = _link_label()
            self._connect(self._rendered_object.linkActivated, self._click)
            self.refresh()

    @staticmethod
    def _refresh_text(_view: LinkView, rendered_object: QLabel, value: str) -> None:
        rendered_object.setText(f'<a href="link">{html.escape(value)}</a>')

    @staticmethod
    def _noop(_view: LinkView, _rendered_object: QLabel, _value: object) -> None:
        pass  # each click reads them

    def _click(self, _href: str) -> None:
        self._view.click()


class QtBreadcrumbRenderer(QtWidgetRenderer[BreadcrumbView, QLabel]):
    """A label of the crumbs, a link each but the last, separated by angle quotes."""

    def __init__(self, view: BreadcrumbView) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {"crumbs": self._refresh_crumbs, "label": self._refresh_label}
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = _link_label()
            self._connect(self._rendered_object.linkActivated, self._click)
            self.refresh()

    @staticmethod
    def _refresh_crumbs(
        _view: BreadcrumbView, rendered_object: QLabel, value: tuple[Crumb, ...]
    ) -> None:
        parts = [
            html.escape(crumb.text)
            if index == len(value) - 1
            else f'<a href="{index}">{html.escape(crumb.text)}</a>'
            for index, crumb in enumerate(value)
        ]
        rendered_object.setText(" \u203a ".join(parts))

    @staticmethod
    def _refresh_label(_view: BreadcrumbView, rendered_object: QLabel, value: str) -> None:
        rendered_object.setAccessibleName(value)

    def _click(self, href: str) -> None:
        self._view.click(int(href))


class QtMainWindow(QMainWindow):
    """The main view's window, which asks before a close loses unsaved changes or stops a run."""

    def __init__(self) -> None:
        super().__init__()
        #: whether a close goes on now, else it's refused; None lets every close go on, e.g.
        #: a reload's, which saved the study
        self.may_close: Callable[[], bool] | None = None

    @override
    def closeEvent(self, event: QCloseEvent) -> None:
        if self.may_close is None or self.may_close():
            super().closeEvent(event)
        else:
            event.ignore()


def _may_close(check: weakref.WeakMethod[Callable[[], bool]]) -> bool:
    """Call `check` to tell whether a window closes; a main view gone lets it."""
    method = check()
    return method is None or method()


def _size_on_screen(window: QMainWindow, size: tuple[int, int]) -> QSize:
    """Get `size`, or the room of the window's screen below the title bar, if smaller."""
    style = window.style()
    room = window.screen().availableGeometry().size()
    title_bar = style.pixelMetric(QStyle.PixelMetric.PM_TitleBarHeight, None, window)
    return QSize(*size).boundedTo(QSize(room.width(), room.height() - title_bar))


def _follow_others(jobs_reference: weakref.ref[Jobs]) -> None:
    """Emit what other sessions changed, on a tick of the main renderer's timer.

    Not in a nested event loop, e.g. a file dialog's that a callback opened: the callback's
    batch would run the reactive methods after `_catch_up`. The next tick takes the changes.
    """
    if QThread.currentThread().loopLevel() > 1:
        return
    jobs = jobs_reference()
    assert jobs is not None  # the timer's renderer holds its main view
    jobs._catch_up()  # noqa: SLF001 (the backends take the changes for the session)


class QtMainRenderer(
    QtWidgetRenderer[MainView, QtMainWindow], MainRenderer[MainView, QtMainWindow]
):
    def __init__(self, view: MainView, window: QtMainWindow | None = None) -> None:
        super().__init__(view)
        #: set by `close`: the app closes the window, once the user agreed if asked
        self._is_closing = False
        #: another main view's window to show this one in, in place of its parts, e.g.
        #: the previous code's on a reload: the window keeps its place and size
        self._window = window
        #: the downloads not asked yet: one asked while the save dialog is open waits for it
        self._downloads: deque[DownloadedFile] = deque()
        self._is_asking = False
        #: emits what other sessions changed (`Jobs.follows_others`)
        self._follow_timer = QTimer()
        self._refresh_dispatcher.update(
            {
                "title": self._refresh_title,
                "state_filepath": self._refresh_state_filepath,
                # a tooltip over the whole window would hide the views' own
                "tooltip": self._noop,
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            if self._window is None:
                self._rendered_object = QtMainWindow()
            else:
                self._rendered_object = self._window
                self._clear_window(self._window)
            # this main view's, also in a window that another one showed; weak, as the
            # window's slots: the window outlives the views it showed
            self._rendered_object.may_close = functools.partial(
                _may_close, weakref.WeakMethod(self._may_close)
            )
            self._rendered_object.setMinimumSize(*self._view.qt.minimum_size)
            if self._window is None and self._view.qt.size is not None:
                self._rendered_object.resize(
                    _size_on_screen(self._rendered_object, self._view.qt.size)
                )
            if self._view.app_icon is not None:
                self._rendered_object.setWindowIcon(QIcon(str(self._view.app_icon)))
            self._add_child_widgets(self._view, self._rendered_object)
            prepare_opengl_surface(self._view, self._rendered_object)
            self.refresh()
            if self._view.jobs.follows_others:
                # weak, as the window's slots: Python's collector can't see what Qt holds
                jobs = weakref.ref(self._view.jobs)
                self._follow_timer.timeout.connect(functools.partial(_follow_others, jobs))
                self._follow_timer.start(round(FOLLOW_SECONDS * 1000))

    @override
    def open_file(self) -> Path | None:
        """Return an existing file selected by the user."""
        assert self._rendered_object is not None
        filepath_str, selected_filter = QFileDialog.getOpenFileName(
            self._rendered_object, "Open File", "", self._build_extensions()
        )
        return self._build_filepath(filepath_str, selected_filter)

    @override
    def save_file(self) -> Path | None:
        assert self._rendered_object is not None
        filepath_str, selected_filter = QFileDialog.getSaveFileName(
            self._rendered_object, "Save File", "", self._build_extensions()
        )
        return self._build_filepath(filepath_str, selected_filter)

    @override
    def download(self, file: DownloadedFile) -> None:
        self._downloads.append(file)
        # the dialog runs an event loop of its own, where a job's callback may download too
        if self._is_asking:
            return
        self._is_asking = True
        try:
            while self._downloads:
                file = self._downloads.popleft()
                path, _chosen = QFileDialog.getSaveFileName(
                    self._rendered_object, "", file.filename
                )
                if path != "":
                    save_download(self._view, Path(path), file.content)
        finally:
            self._is_asking = False

    @override
    def close(self) -> None:
        assert self._rendered_object is not None
        self._is_closing = True
        self._rendered_object.close()

    def _may_close(self) -> bool:
        """Tell whether the window's close goes on; else ask the user, who may close it."""
        view = self._view
        if self._is_closing or not view._loses_work():  # noqa: SLF001 (the main view's own questions)
            return True
        # `MainView.close`, as Exit, which drops the jobs too
        view.ask_discard_changes(view.close)
        return False

    def _build_filepath(self, filepath_str: str, selected_filter: str) -> Path | None:
        if filepath_str == "":
            return None
        name_extension = selected_filter.split("(", maxsplit=1)[0].strip()
        filepath = Path(filepath_str)
        extensions = self._view.file_view.extensions.get(name_extension)
        if extensions is not None and all(
            not self._has_extension(filepath, extension) for extension in extensions
        ):
            filepath = Path(filepath_str + extensions[0])
        return filepath

    @staticmethod
    def _has_extension(filepath: Path, extension: str) -> bool:
        parts = [f".{e}" for e in extension.split(".") if e != ""]
        if len(parts) > 0:
            return filepath.suffixes[-len(parts) :] == parts
        return False

    def _build_extensions(self) -> str:
        return _file_filters(self._view.file_view.extensions)

    @staticmethod
    def _clear_window(window: QMainWindow) -> None:
        """Remove what another main view set on `window`: its bars, menus, sidebar and icon.

        Its content goes once replaced (`setCentralWidget`).
        """
        window.setWindowIcon(QIcon())  # set again only if this main view has one
        # the previous bars are deleted
        window.setMenuBar(QMenuBar())
        window.setStatusBar(None)  # type: ignore[arg-type]  # Qt takes none: it removes the bar
        for child in window.findChildren(QWidget, "", Qt.FindChildOption.FindDirectChildrenOnly):
            if isinstance(child, QToolBar):
                window.removeToolBar(child)
            elif isinstance(child, QDockWidget):
                window.removeDockWidget(child)
            elif not isinstance(child, QMenu):
                continue
            child.deleteLater()

    @staticmethod
    def _add_child_widgets(view: MainView, rendered_object: QMainWindow) -> None:
        central_widget = QWidget()
        central_layout = QColumnLayout()
        central_widget.setLayout(central_layout)
        filled = filled_view(view)
        for child_view in view.children_views:
            if QtMainRenderer._add_window_part(child_view, rendered_object):
                continue
            if isinstance(child_view.renderer, QtRouterRenderer):
                entries = child_view.renderer.entries
                stack = child_view.renderer.qt_object
                assert stack is not None
                if isinstance(entries, QPageToolBar):
                    rendered_object.addToolBar(entries)
                elif entries is not None:
                    # the main view has a sidebar (`MainView`)
                    sidebar = next(
                        view.renderer
                        for view in view.children_views
                        if isinstance(view.renderer, QtSidebarRenderer)
                    )
                    assert sidebar.qt_object is not None
                    sidebar.qt_object.set_page_list(entries)
                # it takes the window's spare height, for its pages: each scrolls once too tall
                central_layout.addWidget(stack)
            elif isinstance(child_view.renderer, QtStatusZonesRenderer):
                # in the view's bar, which may be a later field than the zones
                assert isinstance(view.status_bar.renderer, QtStatusBarRenderer)
                bar, zones = view.status_bar.renderer.qt_object, child_view.renderer.qt_object
                assert bar is not None
                assert zones is not None
                bar.addPermanentWidget(zones)
            else:
                _add_content_widget(central_layout, child_view, filled)
        for child_view in view.children_views:
            if isinstance(child_view.renderer, QtRouterRenderer):
                # below every toolbar, also those of later fields
                child_view.renderer.dock_bars(rendered_object)
        central_layout.add_spare_space()
        central_layout.update()
        rendered_object.setCentralWidget(
            # the window is shorter than such a view's least height: it scrolls, as a page does
            QPageArea(central_widget) if _has_least_height(view) else central_widget
        )

    @staticmethod
    def _add_window_part(child_view: View, rendered_object: QMainWindow) -> bool:
        """Add a part of the window around the content, if `child_view` is one.

        Its menus, status bar, toolbars, ribbon and sidebar; return whether `child_view` is one.
        Not the status bar's zones, which go in the bar (`_add_child_widgets`).
        """
        renderer = child_view.renderer
        if isinstance(renderer, QtMenuRenderer):
            renderer.set_parent_rendered_object(rendered_object)
            renderer.render()
            assert renderer.qt_object is not None
            rendered_object.menuBar().addMenu(renderer.qt_object)
        elif isinstance(renderer, QtStatusBarRenderer):
            assert isinstance(renderer.qt_object, QStatusBar)
            rendered_object.setStatusBar(renderer.qt_object)
        elif isinstance(renderer, QtToolBarRenderer):
            assert renderer.qt_object is not None
            rendered_object.addToolBar(renderer.qt_object)
        elif isinstance(renderer, QtRibbonRenderer):
            assert renderer.qt_object is not None
            # alone on its row: a toolbar before it keeps its own, and those after it go on
            # the next one. A break before the first toolbar adds no row
            rendered_object.addToolBarBreak()
            rendered_object.addToolBar(renderer.qt_object)
            rendered_object.addToolBarBreak()
        elif isinstance(renderer, QtSidebarRenderer):
            assert renderer.qt_object is not None
            rendered_object.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, renderer.qt_object)
        else:
            return False
        return True

    @staticmethod
    def _noop(_view: MainView, _rendered_object: QMainWindow, _value: object) -> None:
        pass

    @staticmethod
    def _refresh_title(_view: MainView, rendered_object: QMainWindow, value: str) -> None:
        rendered_object.setWindowTitle(value)

    @staticmethod
    def _refresh_state_filepath(
        _view: MainView, rendered_object: QMainWindow, value: Path
    ) -> None: ...
