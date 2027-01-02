"""Textual main view, sidebar and router."""

from __future__ import annotations

import functools
import logging
from collections import deque
from typing import TYPE_CHECKING, Any, cast

from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.content import Content
from textual.widgets import ContentSwitcher
from textual_fspicker import FileOpen, FileSave
from textual_fspicker.path_filters import Filter, Filters
from typing_extensions import assert_never, override

from composeui.core._views.files import save_download
from composeui.core._views.navigation import NavigationHistory, shown_routers
from composeui.core.backend import (
    entries_place,
    inner_routers,
    lists_pages,
    outer_router,
    outermost_router,
    path_inside,
    take_expanded,
    window_title,
)
from composeui.core.renderer import MainRenderer
from composeui.core.view import (
    BreadcrumbView,
    LinkView,
    MainView,
    NotificationBar,
    PageAction,
    PageNavigation,
    Ribbon,
    Router,
    SidebarView,
    StatusBar,
    StatusZones,
    ToolBar,
    View,
)
from composeui.textualcore._renderers.actions import (
    TextualActionRenderer,
    TextualRibbonRenderer,
    _ComposeUIApp,
)
from composeui.textualcore._renderers.containers import TextualPageRenderer, _fill
from composeui.textualcore._renderers.dialogs import TextualDialogRenderer
from composeui.textualcore._renderers.files import _has_any_extension
from composeui.textualcore._renderers.forms import _widget_of
from composeui.textualcore.textualrenderer import (
    TextualWidgetRenderer,
    _call_on_app_thread,
    _ensure_event_loop,
)
from composeui.textualcore.widgets.composeenlarge import put_back_inside
from composeui.textualcore.widgets.composelink import ComposeBreadcrumb, ComposeLink
from composeui.textualcore.widgets.composemenubutton import ComposeMenuPopup
from composeui.textualcore.widgets.composesidebar import ComposeSidebar
from composeui.textualcore.widgets.composestatusbar import ComposeStatusBar
from composeui.textualcore.widgets.composetoolbar import (
    ComposeInnerToolbar,
    ComposePageList,
    ComposeToolbar,
    ComposeToolbarButton,
    ComposeToolbars,
    ComposeTrailSeparator,
)

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from textual.widget import Widget

    from composeui.core.view import Crumb, DownloadedFile, PageView, StreamContent


LOGGER = logging.getLogger("COMPOSEUI")


def _logging_errors(callback: Callable[[], None]) -> None:
    """Call a job's `callback`, which no thread waits for: its error is only logged.

    Textual ends the app at an error in a message's handler; Qt, here, goes on.
    """
    try:
        callback()
    except Exception:
        LOGGER.exception("A job's callback failed")


class TextualLinkRenderer(TextualWidgetRenderer[LinkView, ComposeLink]):
    """An underlined text: a click, or Enter, shows its page in the app."""

    def __init__(self, view: LinkView) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {"text": self._refresh_text, "route": self._noop, "query": self._noop}
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = ComposeLink()
            self._rendered_object.clicked.connect(self._view.click)

    @staticmethod
    def _refresh_text(_view: LinkView, rendered_object: ComposeLink, value: str) -> None:
        rendered_object.update(Content(value))

    @staticmethod
    def _noop(_view: LinkView, _rendered_object: ComposeLink, _value: object) -> None:
        pass  # each click reads them


class TextualBreadcrumbRenderer(TextualWidgetRenderer[BreadcrumbView, ComposeBreadcrumb]):
    """A row of the crumbs, a link each but the last."""

    def __init__(self, view: BreadcrumbView) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            # a terminal's widgets have no name for a screen reader
            {"crumbs": self._refresh_crumbs, "label": self._noop}
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = ComposeBreadcrumb()
            self._rendered_object.clicked.connect(self._view.click)

    @staticmethod
    def _refresh_crumbs(
        _view: BreadcrumbView, rendered_object: ComposeBreadcrumb, value: tuple[Crumb, ...]
    ) -> None:
        rendered_object.show_crumbs([crumb.text for crumb in value])

    @staticmethod
    def _noop(_view: BreadcrumbView, _rendered_object: ComposeBreadcrumb, _value: object) -> None:
        pass


class TextualSidebarRenderer(TextualWidgetRenderer[SidebarView, ComposeSidebar]):
    """A column on the screen's left: its title and an arrow retracting it, then its views."""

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
            widgets = [
                widget
                for view in self._view.children_views
                if (widget := _widget_of(view)) is not None
            ]
            self._rendered_object = ComposeSidebar(*widgets)
            self._rendered_object.toggled.connect(self._update_expanded)

    @staticmethod
    def _refresh_title(_view: SidebarView, rendered_object: ComposeSidebar, value: str) -> None:
        rendered_object.set_title(value)

    @staticmethod
    def _refresh_toggle_text(
        _view: SidebarView, rendered_object: ComposeSidebar, value: str
    ) -> None:
        rendered_object.toggle.tooltip = Content(value)

    @staticmethod
    def _refresh_is_expanded(
        _view: SidebarView, rendered_object: ComposeSidebar, value: bool
    ) -> None:
        rendered_object.set_expanded(value)

    def _update_expanded(self, is_expanded: bool) -> None:
        take_expanded(self, self._view, is_expanded=is_expanded)


class _TextualPageStep:
    """A router's step in the breadcrumb: its page's title, and the list of its pages, if any."""

    def __init__(self, router: Router, *, has_list: bool) -> None:
        self.router = router
        self._has_list = has_list
        self.button = ComposeToolbarButton()
        #: before the button; hidden for the first step
        self.separator = ComposeTrailSeparator()
        self.button.triggered.connect(self._open)
        for page in router.pages:
            assert isinstance(page.action.renderer, TextualActionRenderer)
            page.action.renderer.title_changed = functools.partial(self._change_title, page)

    def show(self, *, is_shown: bool, is_first: bool, is_last: bool) -> None:
        self.button.display = is_shown
        self.button.set_class(is_last, "-last-crumb")
        self.separator.display = is_shown and not is_first
        page = self.router.current_page
        assert page is not None  # a step's router has pages
        self._show_title(page.title)

    def _show_title(self, title: str) -> None:
        # `Content`: the title as it is, not as Textual's markup
        self.button.label = Content(f"{title} ▾" if self._has_list else title)

    def _change_title(self, page: PageView, title: str) -> None:
        if self.router.current_page is page:
            app = self.button.app if self.button.is_attached else None
            _call_on_app_thread(app, functools.partial(self._show_title, title))

    def _open(self) -> None:
        """List the router's pages under its title, or show its page as it opens."""
        if not self._has_list:
            root = outermost_router(self.router)
            root.navigate(path_inside(self.router, self.router.current_route), root.current_query)
            return
        pages = [page for page in self.router.pages if page.action.is_visible]
        entries: list[tuple[str, bool] | None] = [
            (
                f"{'✓' if page.route == self.router.current_route else ' '} {page.title}"
                + (f"  {page.badge}" if page.badge else ""),
                page.action.is_enabled,
            )
            for page in pages
        ]
        self.button.app.push_screen(
            ComposeMenuPopup(entries, self.button.region), functools.partial(self._pick, pages)
        )

    @staticmethod
    def _pick(pages: list[PageView], index: int | None) -> None:
        if index is None:
            return
        action = pages[index].action
        if action.is_enabled and action.is_visible:  # a job may have changed it since
            action.triggered.emit()


class _TextualPageBars:
    """The rows below the toolbars: the entries of the routers inside the page shown.

    A toolbar per router, or one breadcrumb for them all (`entries_place`). The rows of every
    page are there from the start, as the pages are, and show with their page.
    """

    def __init__(self, router: Router) -> None:
        self._router = router
        self._toolbars: list[tuple[Router, ComposeToolbar]] = []
        self._steps: list[_TextualPageStep] = []
        for inner in inner_routers(router):
            if len(inner.pages) == 0:
                continue
            place = entries_place(inner)
            if place is PageNavigation.TOOLBAR:
                assert isinstance(inner.renderer, TextualRouterRenderer)  # rendered with its page
                assert isinstance(inner.renderer.entries, ComposeToolbar)
                self._toolbars.append((inner, inner.renderer.entries))
            elif place is PageNavigation.BREADCRUMB:
                self._steps.append(_TextualPageStep(inner, has_list=lists_pages(inner)))
        if len(self._steps) > 0:
            # its entries are in a toolbar or in the sidebar
            self._steps.insert(0, _TextualPageStep(router, has_list=False))
        self._trail = ComposeInnerToolbar(
            *(widget for step in self._steps for widget in (step.separator, step.button))
        )
        self.show()

    @property
    def widgets(self) -> list[Widget]:
        """The rows, in the order that they show in."""
        return [*(toolbar for _, toolbar in self._toolbars), self._trail]

    def show(self) -> None:
        """Show the rows of the page shown, and hide the others."""
        shown = {id(router) for router in shown_routers(self._router)}
        for router, toolbar in self._toolbars:
            toolbar.display = id(router) in shown
        steps = [step for step in self._steps if id(step.router) in shown]
        for index, step in enumerate(self._steps):
            step.show(is_shown=step in steps, is_first=index == 0, is_last=step is steps[-1])
        self._trail.display = len(steps) > 1


class TextualRouterRenderer(TextualWidgetRenderer[Router, ContentSwitcher]):
    """The pages, one shown at a time, and a toolbar of their actions docked at the top.

    Each page sits in a slot of its own: the switcher shows and hides its slots, which
    leaves the page's own `is_visible` to the page. Back and Forward (Alt+Left and
    Alt+Right) show again the pages shown before, as a browser does.
    """

    def __init__(self, view: Router) -> None:
        super().__init__(view)
        #: the pages' actions: a toolbar that the main renderer docks
        #: (`PageNavigation.TOOLBAR`), or a list at the top of the main view's sidebar
        #: (`PageNavigation.SIDE_LIST`); None when they show elsewhere, or nowhere
        self.entries: ComposeToolbar | ComposePageList | None = None
        self._bars: _TextualPageBars | None = None
        # the query is the pages' to read: the window shows no address
        self._refresh_dispatcher.update(
            {"current_route": self._refresh_current_route, "current_query": self._no_address}
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            place = entries_place(self._view)
            buttons: list[ComposeToolbarButton] = []
            slots: list[Widget] = []
            for page in self._view.pages:
                if place is PageNavigation.TOOLBAR or place is PageNavigation.SIDE_LIST:
                    assert isinstance(page.action.renderer, TextualActionRenderer)
                    button = ComposeToolbarButton()
                    button.triggered.connect(page.action.triggered.emit)
                    page.action.renderer.button = button
                    buttons.append(button)
                page_widgets = (
                    [page.renderer.widget]
                    if isinstance(page.renderer, TextualPageRenderer)
                    and page.renderer.widget is not None
                    else []
                )
                slot = Vertical(*page_widgets, id=_slot_id(page.route))
                slot.styles.height = "auto"
                slots.append(slot)
            if place is PageNavigation.TOOLBAR:
                is_inner = outer_router(self._view) is not None
                self.entries = (ComposeInnerToolbar if is_inner else ComposeToolbar)(*buttons)
            elif place is PageNavigation.SIDE_LIST:
                page_list = ComposePageList(buttons)
                self.entries = page_list
                for page in self._view.pages:
                    assert isinstance(page.action.renderer, TextualActionRenderer)
                    page.action.renderer.entry_changed = functools.partial(
                        self._show_sections, page_list, page.action
                    )
                self._show_sections(page_list, None, "", None)
            elif place is PageNavigation.BREADCRUMB or place is PageNavigation.NONE:
                pass  # `_TextualPageBars` lists them, or nothing does
            else:  # pragma: no cover
                assert_never(place)
            self._rendered_object = ContentSwitcher(
                *slots, initial=_slot_id(self._view.current_route)
            )
            if outer_router(self._view) is not None:
                for page in self._view.pages:
                    assert isinstance(page.action.renderer, TextualActionRenderer)
                    # its key works while the page around the router shows, as on Qt
                    page.action.renderer.shown_by = self._rendered_object

    def make_bars(self) -> list[Widget]:
        """Get the entries of the routers inside the pages, to dock below the toolbars."""
        if len(inner_routers(self._view)) == 0:
            return []
        self._bars = _TextualPageBars(self._view)
        self._view._shown.append(self._show_bars)  # noqa: SLF001 (the router's own hook)
        return self._bars.widgets

    def _show_bars(self) -> None:
        assert self._bars is not None  # made
        _call_on_app_thread(self._get_app(), self._bars.show)

    @staticmethod
    def _no_address(_view: Router, _rendered_object: ContentSwitcher, _value: object) -> None:
        pass

    def _show_sections(
        self, page_list: ComposePageList, changed: PageAction | None, name: str, value: Any
    ) -> None:
        """Group the side list's buttons, as `changed`'s field `name` is about to be `value`."""
        actions = [page.action for page in self._view.pages]
        sections = [
            value if action is changed and name == "section" else action.section
            for action in actions
        ]
        shown = [
            value if action is changed and name == "is_visible" else action.is_visible
            for action in actions
        ]
        if page_list.is_attached:
            _call_on_app_thread(
                page_list.app, functools.partial(page_list.show_sections, sections, shown)
            )
        else:
            page_list.show_sections(sections, shown)

    @staticmethod
    def _refresh_current_route(_view: Router, rendered_object: ContentSwitcher, value: str) -> None:
        put_back_inside(rendered_object)  # a view enlarged on the page shown
        rendered_object.current = _slot_id(value)


def _slot_id(route: str) -> str:
    """Get the id of a page's slot in its router's switcher (routes are valid ids)."""
    return f"page-{route}"


class TextualMainRenderer(MainRenderer[MainView, _ComposeUIApp]):
    def __init__(self, view: MainView) -> None:
        _ensure_event_loop()
        super().__init__(view)
        #: the downloads not asked yet: each waits for the save dialog of the one before
        self._downloads: deque[DownloadedFile] = deque()
        self._is_asking = False
        #: the router's pages shown, for Back and Forward; none without a router
        self.history: NavigationHistory | None = None
        #: the ribbon that F10 opens; none without one
        self.ribbon: TextualRibbonRenderer | None = None
        self._refresh_dispatcher.update(
            {
                "title": self._refresh_title,
                "app_status": self._refresh_app_status,
                "is_visible": self._noop,
                "is_enabled": self._noop,
                "tooltip": self._noop,
                "state_filepath": self._noop,
            }
        )

    @property
    def app(self) -> _ComposeUIApp | None:
        return self._rendered_object

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = _ComposeUIApp(self._view, self._root_widget())
            if self.history is not None:
                self._rendered_object.bind_history(self.history)
            if self.ribbon is not None:
                self._rendered_object.bind_ribbon(self.ribbon)
            views: deque[View] = deque(self._view.children_views)
            while views:
                view = views.popleft()
                if isinstance(view.renderer, TextualDialogRenderer):
                    view.renderer.app = self._rendered_object
                views.extend(view.children_views)
            self.refresh()

    def _shown_views(self) -> list[tuple[View, Widget]]:
        """Get the views that a widget shows, with it: not a menu, whose actions have keys.

        Nor the status bar's zones, which the bar holds (`_dock_zones`).
        """
        return [
            (child_view, widget)
            for child_view in self._view.children_views
            if not isinstance(child_view, StatusZones)
            and (widget := _widget_of(child_view)) is not None
        ]

    def _dock_zones(self) -> None:
        """Give the status bar its zones, before it is mounted with them."""
        status_bar = _widget_of(self._view.status_bar)
        assert isinstance(status_bar, ComposeStatusBar)
        zones = [view for view in self._view.children_views if isinstance(view, StatusZones)]
        status_bar.dock_zones(
            *(widget for view in zones if (widget := _widget_of(view)) is not None)
        )

    def _place_entries(self, router: TextualRouterRenderer) -> list[Widget]:
        """Get the router's toolbar to dock, or put its side list at the top of the sidebar."""
        entries = router.entries
        if isinstance(entries, ComposeToolbar):
            return [entries]
        if entries is None:
            return []
        # the main view has a sidebar (`MainView`)
        sidebar = next(
            view.renderer.widget
            for view in self._view.children_views
            if isinstance(view.renderer, TextualSidebarRenderer)
        )
        assert sidebar is not None
        sidebar.set_page_list(entries)
        return []

    def _root_widget(self) -> Widget:
        """Lay out the screen: the toolbars, ribbon and status bar docked, the rest scrolling.

        `StatusBar` is docked to the real bottom of the terminal (see
        `ComposeStatusBar`), with its zones, and the toolbars to the top. Everything else goes in
        a `VerticalScroll` so content taller than the screen stays reachable instead of
        clipped, beside the sidebar, if any, scrolling on its own. The notification goes
        above it: shown however far the content scrolls.
        """
        notifications: list[Widget] = []
        scrollable: list[Widget] = []
        toolbars: list[Widget] = []
        docked: list[Widget] = []
        sidebars: list[Widget] = []
        page_bars: list[Widget] = []
        for child_view, widget in self._shown_views():
            if isinstance(child_view, StatusBar):
                docked.append(widget)
            elif isinstance(child_view, NotificationBar):
                notifications.append(widget)
            elif isinstance(child_view, (ToolBar, Ribbon)):
                # a ribbon's row of tabs is a toolbar's, in the fields' order
                toolbars.append(widget)
                if isinstance(child_view.renderer, TextualRibbonRenderer):
                    self.ribbon = child_view.renderer
            elif isinstance(child_view, SidebarView):
                sidebars.append(widget)
            elif isinstance(child_view.renderer, TextualRouterRenderer):
                self.history = NavigationHistory(cast("Router", child_view))
                page_bars.extend(child_view.renderer.make_bars())
                toolbars.extend(self._place_entries(child_view.renderer))
                scrollable.append(widget)
            else:
                scrollable.append(widget)
        self._dock_zones()
        # below every toolbar, also those of later fields
        toolbars += page_bars
        if len(toolbars) > 0:
            docked.append(ComposeToolbars(*toolbars))
        _fill(self._view)
        content: Widget = Vertical(*notifications, VerticalScroll(*scrollable))
        if len(sidebars) > 0:
            # beside the content, scrolling on its own: shown whatever the page
            content = Horizontal(*sidebars, content)
        return Vertical(content, *docked)

    @override
    def call_on_main_thread(self, callback: Callable[[], None]) -> None:
        _call_on_app_thread(self._rendered_object, callback)

    @override
    def post_on_main_thread(self, callback: Callable[[], None]) -> None:
        # `call_from_thread` waits for the callback: a job holding the model's lock, whose
        # callback asks for it, would stop both
        app = self._rendered_object
        if app is not None and app.is_running:
            app.call_later(functools.partial(_logging_errors, callback))
        else:
            _call_on_app_thread(app, callback)

    @override
    def refresh(self) -> None:
        # see `TextualWidgetRenderer.refresh` - same cross-thread hazard applies here.
        self.call_on_main_thread(super().refresh)

    @override
    def refresh_attribute(self, attr_name: str, value: Any) -> None:
        self.call_on_main_thread(functools.partial(super().refresh_attribute, attr_name, value))

    @override
    def close(self) -> None:
        assert self._rendered_object is not None
        self._rendered_object.exit()

    @override
    def open_file(self) -> Path | None:
        """Return an existing file selected by the user.

        Must be called from a worker thread (see `_ComposeUIApp.action_trigger`).
        `call_from_thread` blocks the calling thread while the modal runs on the
        app's own thread, which would deadlock if they were the same thread.
        """
        assert self._rendered_object is not None
        app = self._rendered_object

        async def _show() -> Path | None:
            return await app.push_screen_wait(FileOpen(filters=self._build_filters()))

        # mypy can't resolve `call_from_thread`'s `CallThreadReturnType` from an async
        # callback; the return type is verified manually via `_show`'s own annotation.
        result = cast("Path | None", app.call_from_thread(_show))  # type: ignore[arg-type]
        return self._apply_default_extension(result)

    @override
    def save_file(self) -> Path | None:
        """Return a file path selected by the user to save to.

        See `open_file` for why this must be called from a worker thread.
        """
        assert self._rendered_object is not None
        app = self._rendered_object

        async def _show() -> Path | None:
            return await app.push_screen_wait(FileSave(filters=self._build_filters()))

        # mypy can't resolve `call_from_thread`'s `CallThreadReturnType` from an async
        # callback; the return type is verified manually via `_show`'s own annotation.
        result = cast("Path | None", app.call_from_thread(_show))  # type: ignore[arg-type]
        return self._apply_default_extension(result)

    @override
    def download(self, file: DownloadedFile) -> None:
        # from a file action's worker too (`_ComposeUIApp.trigger`)
        self.call_on_main_thread(functools.partial(self._queue_download, file))

    @override
    def open_url(self, url: str) -> bool:
        app = self._rendered_object
        if app is None or not app.is_web:
            return False  # in a terminal, the desktop's browser, if the app reaches it
        # in a browser (``textual-serve``), a new tab of it
        self.call_on_main_thread(functools.partial(app.open_url, url))
        return True

    def _queue_download(self, file: DownloadedFile) -> None:
        self._downloads.append(file)
        if not self._is_asking:
            self._ask_download()

    def _ask_download(self) -> None:
        """Ask where to save the oldest download waiting, if any."""
        app = self._rendered_object
        self._is_asking = len(self._downloads) > 0 and app is not None and app.is_running
        if self._is_asking:
            assert app is not None
            file = self._downloads.popleft()
            app.push_screen(
                FileSave(default_file=file.filename),
                functools.partial(self._save_download, file.content),
            )

    def _save_download(self, content: bytes | Path | StreamContent, path: Path | None) -> None:
        if path is not None:
            save_download(self._view, path, content)
        self._ask_download()

    def _build_filters(self) -> Filters:
        return Filters(
            *(
                Filter(name, functools.partial(_has_any_extension, extensions=extensions))
                for name, extensions in self._view.file_view.extensions.items()
            )
        )

    def _apply_default_extension(self, filepath: Path | None) -> Path | None:
        if filepath is None:
            return None
        all_extensions: tuple[str, ...] = tuple(
            e for exts in self._view.file_view.extensions.values() for e in exts
        )
        if all_extensions and not _has_any_extension(filepath, all_extensions):
            filepath = filepath.with_name(filepath.name + all_extensions[0])
        return filepath

    @staticmethod
    def _refresh_title(view: MainView, rendered_object: _ComposeUIApp, value: str) -> None:
        rendered_object.title = window_title(view.app_status, value)  # the terminal doesn't show it

    @staticmethod
    def _refresh_app_status(view: MainView, rendered_object: _ComposeUIApp, value: str) -> None:
        rendered_object.title = window_title(value, view.title)

    @staticmethod
    def _noop(_view: MainView, _rendered_object: _ComposeUIApp, _value: Any) -> None:
        pass
