"""The web renderers of the page itself: the main view, its sidebar, and its router."""

from __future__ import annotations

import json
from collections import deque
from typing import TYPE_CHECKING, Any, Callable, Final

from markupsafe import Markup
from typing_extensions import assert_never, override

from composeui.core._views.actions import THEME_TEXT, scheme_text
from composeui.core._views.main import LOG_OUT_TEXT
from composeui.core._views.navigation import address_of, shown_routers, shown_rows
from composeui.core.backend import (
    entries_place,
    filled_view,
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
    ActionView,
    BreadcrumbView,
    ColorScheme,
    DialogView,
    FormRowView,
    LinkView,
    MainView,
    Menu,
    PageNavigation,
    PageWidth,
    Ribbon,
    Router,
    SidebarView,
    StatusBar,
    StatusZones,
    ToolBar,
    View,
)
from composeui.webcore.downloads import Downloads, OpenedUrl, downloads_marker
from composeui.webcore.icons import icon_url
from composeui.webcore.markup import Html
from composeui.webcore.page import (
    NO_LINKS,
    file_progress,
    get_page,
    jobs_poller,
    reload_poller,
)
from composeui.webcore.rendertarget import (
    _RENDER_TARGET,
    RenderTarget,
    call_in_session,
    process_number,
)
from composeui.webcore.stale import connection_notice, reloaded_notice
from composeui.webcore.uploads import DEFAULT_SETTINGS, upload_limit

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from composeui.core.view import DownloadedFile, PageView
from composeui.webcore._renderers.actions import Placement, WebActionRenderer
from composeui.webcore._renderers.containers import WebPageRenderer
from composeui.webcore._renderers.dialogs import WebDialogRenderer
from composeui.webcore.webrenderer import (
    WebRenderer,
    _column_html,
    _icon,
    _is_shown,
    _view_html,
    is_index,
    link_attributes,
)


class WebSidebarRenderer(WebRenderer[SidebarView]):
    """An `<aside>`: its title, then its views in a column, left of the pages.

    The main renderer wraps it in a daisyUI drawer (`drawer_html`): a column beside the
    pages on a wide screen, and on a phone a drawer over them, closed by a click beside
    it. A button in the header (`toggle_html`; see `page.js`) retracts and expands the
    column, which the browser does before posting it (`toggle`), like every control
    never swapped back after one. On a phone, it shows and hides the drawer instead.
    The button isn't in the aside's fragment: a swap of the aside brings it along.
    """

    _role = "sidebar"

    def __init__(self, view: SidebarView) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            dict.fromkeys(("title", "toggle_text", "is_expanded"), self._mark_dirty)
        )
        #: set by the main renderer: the router whose pages the sidebar lists
        #: (`PageNavigation.SIDE_LIST`), above its views
        self.listed_router: Router | None = None

    @override
    def render(self) -> None:
        super().render()
        self._adopt(self._view.children_views)

    @property
    def drawer_id(self) -> str:
        """The id of the drawer's checkbox, checked while the drawer shows on a phone."""
        return f"{self.widget_id}-drawer"

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        title = self._view.title
        heading = (
            Html('<h2 class="font-semibold text-primary">{}</h2>').format(title) if title else ""
        )
        content = self._page_list_html() + Markup("").join(
            _view_html(view) for view in self._view.children_views if _is_shown(view)
        )
        name = title or self._view.toggle_text
        retracted = "" if self._view.is_expanded else " data-retracted"
        # bottom padding keeps the last view clear of the fixed status bar
        aside = Html(
            '<aside {root_attributes}{retracted} aria-label="{name}"'
            ' class="cui-sidebar flex min-h-full w-80 max-w-[85vw] flex-col gap-6 border-r'
            ' border-base-300 bg-base-100 p-4 pb-20">{heading}{content}</aside>'
        ).format(
            root_attributes=self._root_attributes(oob=oob),
            retracted=retracted,
            name=name,
            heading=heading,
            content=content,
        )
        return aside + self.toggle_html(oob=True) if oob else aside

    def _page_list_html(self) -> Markup:
        """Get the router's side list of pages (`PageNavigation.SIDE_LIST`), if it has one."""
        router = self.listed_router
        if router is None or not isinstance(router.renderer, WebRouterRenderer):
            return Markup("")
        return router.renderer.side_list_html(self)

    def toggle_html(self, *, oob: bool = False) -> Markup:
        """Get the header's button retracting and expanding the sidebar.

        `aria-expanded` tells whether the column shows; the page's script keeps it
        telling whether the drawer shows on a phone.
        """
        swap = Markup(' hx-swap-oob="true"') if oob else ""
        expanded = "true" if self._view.is_expanded else "false"
        text = self._view.toggle_text
        # posted by the page's script on a wide screen only, once the column has changed,
        # with whether it is now expanded
        return Html(
            '<button id="{widget_id}-toggle" type="button"{swap}'
            ' class="btn btn-ghost btn-square btn-sm"'
            ' data-sidebar-toggle="{drawer_id}" aria-controls="{widget_id}"'
            ' aria-expanded="{expanded}" aria-label="{text}" title="{text}"'
            ' hx-post="/_composeui/widget/{widget_id}" hx-trigger="sidebar-toggle"'
            """ hx-vals='{{"event": "toggle"}}' hx-swap="none">"""
            "{sidebar_icon}</button>"
        ).format(
            widget_id=self.widget_id,
            swap=swap,
            drawer_id=self.drawer_id,
            expanded=expanded,
            text=text,
            sidebar_icon=_icon("sidebar", "size-5"),
        )

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        if event != "toggle":
            super().dispatch(event, form)
        is_expanded = form.get("expanded") == "true"
        if is_expanded == self._view.is_expanded:
            return
        take_expanded(self, self._view, is_expanded=is_expanded)

    def drawer_html(self, content: str) -> Markup:
        """Lay out `content`, the pages' column, beside the sidebar, in a drawer on a phone."""
        return Html(
            '<div class="cui-drawer drawer lg:drawer-open">'
            '<input id="{drawer_id}" type="checkbox" class="drawer-toggle"'
            ' tabindex="-1" aria-hidden="true">'
            '<div class="drawer-content">{content}</div>'
            '<div class="drawer-side z-30">'
            '<label for="{drawer_id}" class="drawer-overlay"'
            ' aria-label="{toggle_text}"></label>'
            "{to_html}</div></div>"
        ).format(
            drawer_id=self.drawer_id,
            content=content,
            toggle_text=self._view.toggle_text,
            to_html=self.to_html(),
        )


#: the main column's width, following the shown page's `WebPage.width`: switching pages
#: only swaps the router, so CSS picks the width from the page neither hidden nor in a
#: hidden element
_MAIN_WIDTHS = (
    " has-[[data-width=wide]:not([hidden],[hidden]_*)]:max-w-6xl"
    " has-[[data-width=full]:not([hidden],[hidden]_*)]:max-w-none"
)
#: the main card's classes: on the page's own surface, the card is its padding, which the
#: shown page without a card (`WebPage.has_card`) clears, in full for Tailwind to find it
_MAIN_CARD = "card"
_MAIN_CARD_BODY = "card-body gap-6 p-6 has-[[data-card=none]:not([hidden],[hidden]_*)]:p-0"


def page_path(route: str, query: Mapping[str, str] | None = None) -> str:
    """Get the address of the page on `route` with `query` (routes are made to fit in one)."""
    return address_of(route, query or {})


class WebPageBarsRenderer(WebRenderer[Router]):
    """The rows below the header: the entries of the routers inside the page shown.

    A row of links per router, or one breadcrumb for them all (`entries_place`). A fragment of
    its own, apart from the router's, that a navigation swaps whole: its links hold the page's
    query. Its element stays without any row, for the next page's.
    """

    _role = "page_bars"

    @property
    @override
    def is_enabled(self) -> bool:
        # as their entries: a router disabled, its pages' content, still lets the user leave them
        return True

    def mark_changed(self) -> None:
        """Swap the rows with the next answer."""
        self._mark_dirty(self._view, self.widget_id, None)

    def holds_entry(self, action: ActionView) -> bool:
        """Tell whether `action` is of a page of a router inside a page."""
        return all(page.action is not action for page in self._view.pages)

    def names(self, action: ActionView) -> bool:
        """Tell whether the rows have the title of the page of `action`.

        As an entry, as a crumb, or as the name of a row for screen readers (`_row_html`).
        """
        titles = [router.current_page for router in shown_routers(self._view)]
        return self.lists(action) or any(
            page is not None and page.action is action for page in titles
        )

    def lists(self, action: ActionView) -> bool:
        """Tell whether the rows show the entry of `action` now."""
        rows, steps = shown_rows(self._view)
        return any(
            page.action is action
            for router in (*rows, *(step for step in steps[1:] if lists_pages(step)))
            for page in router.pages
        )

    @override
    def _root_attributes(self, *, oob: bool) -> Markup:
        # the router's own `is_visible` and tooltip are its pages'
        swap = Markup(' hx-swap-oob="true"') if oob else ""
        return Html('id="{}"{} data-cui="{}"').format(self.widget_id, swap, self._role)

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        rows, steps = shown_rows(self._view)
        content = Markup("").join(self._row_html(router) for router in rows)
        if len(steps) > 0:
            content += self._trail_html(steps)
        # below the header, which sticks at the top (3.5rem): on a wide screen, where it takes one
        # line, the rows stay with it. Over the page, for the lists that open from them
        return Html("<div {}{}>{}</div>").format(
            self._root_attributes(oob=oob),
            Markup(
                ' class="relative z-10 border-b border-base-300 bg-base-100 px-4 lg:sticky'
                ' lg:top-14"'
            )
            if content
            else "",
            content,
        )

    def _links(self, router: Router, placement: Placement) -> Markup:
        links: list[Markup] = []
        for page in router.pages:
            renderer = page.action.renderer
            assert isinstance(renderer, WebActionRenderer)  # rendered with its router
            renderer.placement = placement
            renderer.list_holder = self
            renderer.href = page_path(path_inside(router, page.route), self._view.current_query)
            links.append(renderer.to_html())
        return Markup("").join(links)

    def _row_html(self, router: Router) -> Markup:
        outer = outer_router(router)
        page = None if outer is None else outer.current_page
        assert page is not None  # the page that holds it
        return Html(
            '<nav aria-label="{}" data-cui="inner_page_tabs" class="tabs tabs-border tabs-sm'
            ' flex-nowrap overflow-x-auto">{}</nav>'
        ).format(page.title, self._links(router, Placement.PAGE))

    def _trail_html(self, steps: list[Router]) -> Markup:
        items: list[Markup] = []
        for index, router in enumerate(steps):
            page = router.current_page
            assert page is not None  # a step's router has pages
            is_last = index == len(steps) - 1
            path = path_inside(router, router.current_route)
            current = Markup(' aria-current="page"') if is_last else ""
            # the outermost router's entries are in the header or in the sidebar
            if index > 0 and lists_pages(router):
                item = Html(
                    '<div class="dropdown" data-fit-dropdown>'
                    '<div tabindex="0" role="button" class="btn btn-ghost btn-sm gap-1 px-2 {}"'
                    ' aria-haspopup="menu"><span{}>{}</span>'
                    '<span class="opacity-60">{}</span></div>'
                    '<ul tabindex="0" class="menu dropdown-content z-30 mt-1 w-max min-w-40'
                    ' rounded-box border border-base-300 bg-base-100 p-2 shadow-lg"'
                    " data-close-dropdown>{}</ul></div>"
                ).format(
                    "" if is_last else "font-normal",
                    current,
                    page.title,
                    _icon("chevron"),
                    self._links(router, Placement.SIDE),
                )
            elif is_last:
                item = Html('<span class="px-2 text-xs font-semibold"{}>{}</span>').format(
                    current, page.title
                )
            else:
                item = Html(
                    '<a class="btn btn-ghost btn-sm px-2 font-normal"{link}'
                    ' hx-post="/_composeui/widget/{widget_id}"'
                    " hx-vals='{values}' hx-swap=\"none\">{title}</a>"
                ).format(
                    link=link_attributes(page_path(path, self._view.current_query)),
                    widget_id=self.widget_id,
                    values=json.dumps({"event": "show", "path": path}),
                    title=page.title,
                )
            separator = (
                Markup('<span aria-hidden="true" class="opacity-50">\u203a</span>')
                if index > 0
                else ""
            )
            items.append(Html('<li class="flex items-center">{}{}</li>').format(separator, item))
        return Html(
            '<nav aria-label="Breadcrumb" data-cui="page_trail">'
            '<ol class="flex flex-wrap items-center py-1">{}</ol></nav>'
        ).format(Markup("").join(items))

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        if event != "show":
            super().dispatch(event, form)  # raises
        path = form.get("path", "")
        _, steps = shown_rows(self._view)
        if path not in {path_inside(step, step.current_route) for step in steps}:
            self.mark_changed()  # a stale page: as the breadcrumb now is
            return
        self._view.navigate(path, self._view.current_query)


class WebRouterRenderer(WebRenderer[Router]):
    """The current page, and the toolbar of the pages' links.

    Only the current page is sent, in a slot of its own, which leaves the page's own
    `is_visible` to the page. An app's many pages don't weigh on each response, nor the
    browser's page. Navigating swaps the router, so the page left goes, and the page
    shown comes as it stands now. The toolbar has no fragment of its own: the main
    renderer puts it in the header, and each link swaps on its own. The entries of the routers
    inside the pages show below the header (`WebPageBarsRenderer`), which the outermost router
    holds.
    """

    _role = "router"
    #: read by `Router`: it renders only the page shown, and this renderer the others once shown
    renders_on_demand = True

    def __init__(self, view: Router) -> None:
        super().__init__(view)
        self._refresh_dispatcher["current_route"] = self._refresh_current_route
        #: the rows below the header; None on a router inside a page, or without one inside
        self.bars: WebPageBarsRenderer | None = None
        #: the pages built, the most recently shown first
        self._shown: list[WebPageRenderer] = []
        #: the page shown as the session's last answer went out: the browser's, whose posts
        #: may still arrive until it gets the next answer
        self._answered: WebPageRenderer | None = None
        # the page's to read, which shows it: the router shows the same slot
        self._refresh_dispatcher["current_query"] = self._no_change

    @override
    def render(self) -> None:
        super().render()
        for page in self._view.pages:
            if page.renderer is None:  # not shown, so not built by the router's view
                renderer = WebPageRenderer(page)
                page.renderer = renderer
                renderer.is_built = False
                renderer.render()
                renderer.defer()
        # not the toolbar: apart from the pages, like Qt's, it still switches them
        self._adopt(self._view.pages)
        if self._target is not None:
            self._target.routers.add(self)
        # the children are rendered first: make each page's action a link to it
        place = entries_place(self._view)
        if place is PageNavigation.TOOLBAR:
            placement = Placement.PAGE
        elif place is PageNavigation.SIDE_LIST or place is PageNavigation.BREADCRUMB:
            placement = Placement.SIDE
        elif place is PageNavigation.NONE:
            placement = Placement.OMITTED
        else:  # pragma: no cover
            assert_never(place)
        self._render_bars()
        is_inner = outer_router(self._view) is not None
        for page in self._view.pages:
            if page.route == self._view.current_route:
                self._note_shown(page)
            assert isinstance(page.action.renderer, WebActionRenderer)
            page.action.renderer.placement = placement
            page.action.renderer.href = page_path(page.route)
            page.action.renderer.find_bars = self._find_bars
            if is_inner:
                self._adopt([page.action])  # freed with its page

    def _render_bars(self) -> None:
        """Make the rows below the header, on the outermost router of an app that has them."""
        router = self._view
        is_outermost = outer_router(router) is None
        if self.bars is None and is_outermost and len(inner_routers(router)) > 0:
            self.bars = WebPageBarsRenderer(router)
            self.bars.render()
            router._shown.append(self.bars.mark_changed)  # noqa: SLF001 (the router's own hook)

    def bars_html(self) -> Markup:
        """Get the rows below the header, for the whole page; empty for an app without them."""
        return Markup("") if self.bars is None else self.bars.to_html()

    def _find_bars(self) -> WebPageBarsRenderer | None:
        """Get the rows that show its pages, once the outermost router is rendered, the last."""
        renderer = outermost_router(self._view).renderer
        return renderer.bars if isinstance(renderer, WebRouterRenderer) else None

    @staticmethod
    def _no_change(_view: Router, _rendered_object: str, _value: object) -> None:
        pass

    def _refresh_current_route(self, view: Router, rendered_object: str, value: str) -> None:
        page = self._view.page(value)
        if page is not None:
            assert isinstance(page.renderer, WebPageRenderer)  # rendered with the router
            page.renderer.build()
            self._note_shown(page)
        self._mark_dirty(view, rendered_object, value)

    def _note_shown(self, page: PageView) -> None:
        assert isinstance(page.renderer, WebPageRenderer)  # rendered with the router
        others = [shown for shown in self._shown if shown is not page.renderer]
        self._shown = [page.renderer, *others]

    def free_left_pages(self, kept_pages: int) -> None:
        """Free the pages that the user left, but for the last shown: `kept_pages` with this one.

        Nor the page that the browser still shows (`note_answered`), such as when one click
        navigated several times: a later answer frees it.
        """
        for page in self._shown[kept_pages:]:
            if page is not self._answered:
                page.free()
                self._shown.remove(page)

    def note_answered(self) -> None:
        """Take the page shown as the browser's: the session's answer sends it."""
        self._answered = self._shown[0] if len(self._shown) > 0 else None

    @override
    def shows(self, child: WebRenderer[Any]) -> bool:
        return self.is_current(child)

    def is_current(self, page: WebRenderer[Any]) -> bool:
        """Whether `page` is the renderer of the page shown."""
        return any(
            view.renderer is page and view.route == self._view.current_route
            for view in self._view.pages
        )

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        slots: list[str] = []
        for page in self._view.pages:
            assert isinstance(page.renderer, WebRenderer)  # a page's, which the web has
            if page.route == self._view.current_route:
                slots.append(
                    Html('<div data-route="{route}">{to_html}</div>').format(
                        route=page.route, to_html=page.renderer.to_html()
                    )
                )
        return Html("<div {}>{}</div>").format(
            self._root_attributes(oob=oob), Markup("").join(slots)
        )

    def side_list_html(self, holder: WebRenderer[Any]) -> Markup:
        """Get the side list of the pages' links, in `holder`, the sidebar, which a section swaps.

        The pages that follow one another with the same section are a group under its title;
        a group whose links are all hidden hides its title too (`app.css`).
        """
        groups: list[tuple[str, list[Markup]]] = []
        for page in self._view.pages:
            renderer = page.action.renderer
            assert isinstance(renderer, WebActionRenderer)  # rendered with the router
            renderer.list_holder = holder
            if len(groups) == 0 or groups[-1][0] != page.section:
                groups.append((page.section, []))
            groups[-1][1].append(renderer.to_html())
        lists = Markup("").join(
            Html('<ul class="menu w-full p-0">{}{}</ul>').format(
                Html('<li class="menu-title">{}</li>').format(section) if section else "",
                Markup("").join(links),
            )
            for section, links in groups
        )
        return Html(
            '<nav aria-label="Pages" data-cui="page_list" class="cui-page-list -mx-2">{}</nav>'
        ).format(lists)

    def toolbar_html(self) -> Markup:
        """Get the header's links to the pages; empty when the sidebar lists them, or nothing."""
        if entries_place(self._view) is not PageNavigation.TOOLBAR:
            return Markup("")
        links = Markup("").join(
            page.action.renderer.to_html()
            for page in self._view.pages
            if isinstance(page.action.renderer, WebActionRenderer)
        )
        # a row of its own under the brand on a narrow screen, next to it on a wider one
        return Html(
            '<nav aria-label="Pages" data-cui="page_tabs" class="tabs tabs-box tabs-sm order-last'
            ' w-full flex-nowrap overflow-x-auto sm:order-none sm:w-auto">{}</nav>'
        ).format(links)


class WebLinkRenderer(WebRenderer[LinkView]):
    """A link `<a>` to its page's address, which a plain click shows in the tab (`page.js`).

    A disabled link, or one without a route, is a button that looks like a link: it has
    no address to open in a new tab.
    """

    _role = "link"

    def __init__(self, view: LinkView) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(dict.fromkeys(("text", "route", "query"), self._mark_dirty))

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        view = self._view
        # its text and address too: a stale page's link may no longer be the same
        values = {"event": "click", "text": view.text, "address": view.address}
        post = Html(
            """ hx-post="/_composeui/widget/{}" hx-vals='{}'"""
            ' hx-swap="none"'
        ).format(self.widget_id, json.dumps(values))
        if view.address and self.is_enabled:
            return Html(
                '<a {root_attributes} class="link link-primary self-start"{link}{post}>{text}</a>'
            ).format(
                root_attributes=self._root_attributes(oob=oob),
                link=link_attributes(view.address),
                post=post,
                text=view.text,
            )
        disabled = "" if self.is_enabled else " disabled"
        return Html(
            '<button {root_attributes} type="button" class="link link-primary self-start"'
            "{post}{disabled}>{text}</button>"
        ).format(
            root_attributes=self._root_attributes(oob=oob),
            post=post,
            disabled=disabled,
            text=view.text,
        )

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        # a disabled link can't be clicked: a post saying otherwise is refused
        if event != "click" or not self.is_enabled:
            super().dispatch(event, form)
        view = self._view
        if (view.text, view.address) != (form.get("text"), form.get("address")):
            self._mark_dirty(view, self.widget_id, view.text)  # a stale page: as it now is
            return
        view.click()


class WebBreadcrumbRenderer(WebRenderer[BreadcrumbView]):
    """A `<nav>` of an ordered list: a link per crumb but the last, the page shown."""

    _role = "breadcrumb"

    def __init__(self, view: BreadcrumbView) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(dict.fromkeys(("crumbs", "label"), self._mark_dirty))

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        crumbs = self._view.crumbs
        items: list[Markup] = []
        for index, crumb in enumerate(crumbs):
            if index == len(crumbs) - 1:
                last = Html('<li><span aria-current="page">{}</span></li>')
                items.append(last.format(crumb.text))
                continue
            # the crumb's text and address too: a stale page's crumb may no longer be there
            values = {
                "event": "click",
                "index": index,
                "text": crumb.text,
                "address": crumb.address,
            }
            post = Html(
                """ hx-post="/_composeui/widget/{}" hx-vals='{}'"""
                ' hx-swap="none"'
            ).format(self.widget_id, json.dumps(values))
            if crumb.address and self.is_enabled:
                items.append(
                    Html('<li><a class="link link-primary"{}{}>{}</a></li>').format(
                        link_attributes(crumb.address), post, crumb.text
                    )
                )
            else:
                disabled = "" if self.is_enabled else " disabled"
                items.append(
                    Html(
                        '<li><button type="button" class="link link-primary"{}{}>{}</button></li>'
                    ).format(post, disabled, crumb.text)
                )
        # daisyUI's breadcrumbs draw a separator between the items
        return Html(
            '<nav {root_attributes} aria-label="{label}" class="breadcrumbs text-sm">'
            "<ul>{items}</ul></nav>"
        ).format(
            root_attributes=self._root_attributes(oob=oob),
            label=self._view.label,
            items=Markup("").join(items),
        )

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        if event != "click" or not self.is_enabled:
            super().dispatch(event, form)
        index = form.get("index", "")
        crumbs = self._view.crumbs
        position = int(index) if is_index(index) else -1
        if not 0 <= position < len(crumbs) - 1 or (
            crumbs[position].text,
            crumbs[position].address,
        ) != (form.get("text"), form.get("address")):
            self._mark_dirty(self._view, self.widget_id, crumbs)  # a stale page: as they now are
            return
        self._view.click(position)


#: first segment of the backend's own addresses, which no page's address can take
INTERNAL_ROUTE: Final = "_composeui"


def _router_of(main_view: MainView) -> Router | None:
    """Get the main view's router; None without one."""
    return next((view for view in main_view.children_views if isinstance(view, Router)), None)


def check_routes(main_view: MainView) -> None:
    """Raise `ValueError` if a page of the main view's router has an address the backend uses."""
    router = _router_of(main_view)
    # only the first part of an address can be the backend's: the others follow a page's
    if any(page.route == INTERNAL_ROUTE for page in (router.pages if router else [])):
        msg = f"The web backend uses the address of the route {INTERNAL_ROUTE!r}: rename it."
        raise ValueError(msg)


#: the ids of the header's Theme menu's button and of its options' texts, swapped in a new
#: language: the options keep the choice that `page.js` marks on them (`aria-pressed`)
_THEME_TOGGLE_ID: Final = "cui-theme-toggle"
_THEME_TEXT_IDS: Final = "cui-theme-{}"

#: the icons of the header's Theme menu's button: the sun or the moon, as the theme in use
_THEME_ICONS: Final = Markup(
    '<svg class="icon-sun size-5" viewBox="0 0 24 24" fill="none" stroke="currentColor"'
    ' stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41'
    'M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/>'
    "</svg>"
    '<svg class="icon-moon size-5" viewBox="0 0 24 24" fill="none" stroke="currentColor"'
    ' stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/></svg>'
)


def _theme_choice(scheme: ColorScheme) -> str:
    """Get the choice of `scheme` that `page.js` applies: daisyUI's theme, or "system"."""
    if scheme is ColorScheme.LIGHT:
        return "composeui"
    if scheme is ColorScheme.DARK:
        return "composeui-dark"
    if scheme is ColorScheme.SYSTEM:
        return "system"
    assert_never(scheme)


def _theme_toggle(title: str, *, oob: bool = False) -> Markup:
    swap = Markup(' hx-swap-oob="true"') if oob else ""
    return Html(
        '<div id="{id}"{swap} tabindex="0" role="button"'
        ' class="theme-toggle btn btn-ghost btn-sm btn-square"'
        ' aria-label="{title}" title="{title}">{icons}</div>'
    ).format(id=_THEME_TOGGLE_ID, swap=swap, title=title, icons=_THEME_ICONS)


def _theme_text(scheme: ColorScheme, text: str, *, oob: bool = False) -> Markup:
    swap = Markup(' hx-swap-oob="innerHTML"') if oob else ""
    return Html('<span id="{}"{}>{}</span>').format(
        _THEME_TEXT_IDS.format(scheme.value), swap, text
    )


def theme_menu_html(tr: Callable[[str], str], *, oob: bool = False) -> Markup:
    """Show the header's Theme menu, Light, Dark or System (the browser's preference).

    Its button shows the theme in use, the sun or the moon, however it was chosen. With
    `oob`, its texts alone, in the language of `tr`: the browser keeps the menu's choice.
    """
    texts = [(scheme, tr(scheme_text(scheme))) for scheme in ColorScheme]
    if oob:
        return _theme_toggle(tr(THEME_TEXT), oob=True) + Markup("").join(
            _theme_text(scheme, text, oob=True) for scheme, text in texts
        )
    # picked by `page.js`, which also closes the dropdown
    options = Markup("").join(
        Html(
            '<li><button type="button" class="theme-option" data-theme-option="{}">{}</button></li>'
        ).format(_theme_choice(scheme), _theme_text(scheme, text))
        for scheme, text in texts
    )
    return Html(
        '<div class="dropdown dropdown-end">{}'
        '<ul tabindex="0" class="menu dropdown-content z-30 mt-2 w-40 rounded-box border'
        ' border-base-300 bg-base-100 p-2 shadow-lg">{}</ul></div>'
    ).format(_theme_toggle(tr(THEME_TEXT)), options)


#: the icon of the header's user menu: a person
_USER_ICON: Final = Markup(
    '<svg class="size-5 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor"'
    ' stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/></svg>'
)


#: ComposeUI's mark (`images/composeui.svg` without its tile), drawn in the text's color
_COMPOSEUI_MARK: Final = Markup(
    '<svg class="size-8 shrink-0" viewBox="0 0 64 64" fill="currentColor" aria-hidden="true">'
    '<rect x="4" y="4" width="25" height="56" rx="8"/>'
    '<rect x="35" y="4" width="25" height="25" rx="8"/>'
    '<rect x="38" y="38" width="19" height="19" rx="5.5" fill="none" stroke="currentColor"'
    ' stroke-width="6"/></svg>'
)


class WebMainRenderer(MainRenderer[MainView, str]):
    """Renders the whole page; never swapped itself, so its attributes are no-ops."""

    draws_on_main_thread = False
    saves_in_place = False  # `state_filepath` is the name of the user's file, not a path here

    def __init__(self, view: MainView) -> None:
        super().__init__(view)
        #: set by `MainView.close()` (the Exit action); the route then ends the session
        self.is_closed = False
        #: the files `MainView.download` gave and the URLs `open_url` opens, until the page
        #: fetches them
        self.downloads = Downloads()
        #: the login proxy's logout address (`WebSettings.logout_url`): the page then has a
        #: user menu, with Log out; None without one
        self.logout_url: str | None = None
        #: set by `MainView.log_out()`; the session's next answer sends the page to `logout_url`
        self.is_logging_out = False
        self._target: RenderTarget | None = None
        #: found at render, not at each event: a main view's children can't be replaced once
        #: rendered, and a reload renders a new main view
        self._router: Router | None = None
        self._refresh_dispatcher.update(
            dict.fromkeys(
                (
                    "is_visible",
                    "is_enabled",
                    "tooltip",
                    "state_filepath",
                    # in the page's header and `<title>`: the session swaps them
                    "title",
                    "app_status",
                ),
                self._noop,
            )
        )

    @property
    def router(self) -> Router | None:
        """The main view's router, whose pages have addresses; None without one."""
        return self._router

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._target = _RENDER_TARGET.get()
            number = (
                process_number()
                if self._target is None
                else self._target.new_number(self._view, "main")
            )
            self._rendered_object = f"cui-{number}-main"
        check_routes(self._view)
        self._router = _router_of(self._view)
        if self._router is not None and self._router.navigation is PageNavigation.SIDE_LIST:
            # the main view has a sidebar (`MainView`)
            sidebar = next(
                view.renderer
                for view in self._view.children_views
                if isinstance(view.renderer, WebSidebarRenderer)
            )
            sidebar.listed_router = self._router

    @override
    def call_on_main_thread(self, callback: Callable[[], None]) -> None:
        call_in_session(self._target, callback)

    def _status_html(self) -> Markup:
        """Get the status bar, in a line with its zones if the main view has some."""
        bar = Markup("").join(
            _view_html(view) for view in self._view.children_views if isinstance(view, StatusBar)
        )
        zones = [
            _view_html(view) for view in self._view.children_views if isinstance(view, StatusZones)
        ]
        if len(zones) == 0:
            return bar
        # on a phone, the zones take a second line when the message leaves them no room
        return Html(
            '<div data-cui="status_line" class="status-line fixed inset-x-0 bottom-0 z-20 flex'
            ' min-h-9 flex-wrap items-center gap-x-4 border-t border-base-300 px-4 py-1 text-sm">'
            "{}{}</div>"
        ).format(bar, Markup("").join(zones))

    def page_html(
        self,
        reload_instance: str | None = None,
        *,
        session_tag: str = "",
        style_links: Markup = NO_LINKS,
    ) -> str:
        """Get the whole page; with `reload_instance`, it reloads once its server restarts.

        Its requests carry `session_tag`, the `WebSession.page_tag` of its session, if any.
        It loads the app's stylesheets of `style_links`.
        """
        menus: list[str] = []
        toolbars: list[str] = []
        content: list[str] = []
        toolbar = bars = Markup("")
        sidebar: WebSidebarRenderer | None = None
        filled = filled_view(self._view)
        for child_view in self._view.children_views:
            if isinstance(child_view, FormRowView):
                content.append(_view_html(child_view))  # its parts, as a form shows them
                continue
            if not isinstance(child_view.renderer, WebRenderer):
                continue
            if (
                isinstance(child_view, (DialogView, StatusBar, StatusZones))
                or child_view is self._view.notification
            ):
                continue  # see `_dialogs_html`, `_status_html`, and `notification` below
            if isinstance(child_view, Menu):
                menus.append(child_view.renderer.to_html())
            elif isinstance(child_view, (ToolBar, Ribbon)):
                # a ribbon's tabs are menus, beside the toolbars, in the fields' order
                toolbars.append(child_view.renderer.to_html())
            elif isinstance(child_view.renderer, WebSidebarRenderer):
                sidebar = child_view.renderer
            else:
                if isinstance(child_view.renderer, WebRouterRenderer):
                    toolbar = child_view.renderer.toolbar_html()
                    bars = child_view.renderer.bars_html()
                content.append(_column_html([child_view], filled))
        # the pages' toolbar wraps to a row of its own on a narrow screen
        wrap = " flex-wrap" if toolbar else ""
        bar = self._view.notification.renderer
        notification = bar.to_html() if isinstance(bar, WebRenderer) else Markup()
        target = self._target
        # bottom padding keeps the last row clear of the fixed status bar; the notification
        # goes above the card, outside it: it isn't the page's content
        main = Html(
            # as wide as it may be, also as a column's item when a view fills the page
            '<main data-cui="content" class="mx-auto w-full {} px-4 pt-8 pb-20">'
            "{}"
            # the page's views on the page itself: no box around them, only theirs
            '<div data-cui="card" class="{}">'
            '<div class="{}">'
            "{}"
            "</div></div></main>"
        ).format(
            {
                PageWidth.NARROW: "max-w-3xl",
                PageWidth.WIDE: "max-w-6xl",
                PageWidth.FULL: "max-w-none",
            }[self._view.web.width]
            + _MAIN_WIDTHS,
            notification,
            # without a card, the div stays: an app's stylesheet and the fill rules select it
            _MAIN_CARD if self._view.web.has_card else "",
            _MAIN_CARD_BODY if self._view.web.has_card else "card-body gap-6 p-0",
            Markup("").join(content),
        )
        return get_page(
            window_title(self._view.app_status, self._view.title),
            # sticky: the menus stay at hand however long the form is
            Html(
                '<header data-cui="header" class="navbar sticky top-0 z-20 min-h-14{wrap} gap-3'
                " border-b border-base-300"
                ' bg-base-100 px-4">'
                "{value}{brand_html}{toolbar}"
                '<nav class="ml-auto flex items-center gap-1">'
                "{join}{join2}</nav>"
                "{user_menu}{THEME_MENU}"
                "</header>"
                "{value2}"
                "{status_bar}{dialogs_html}"
            ).format(
                wrap=wrap,
                value=sidebar.toggle_html() if sidebar else "",
                brand_html=self.brand_html(),
                toolbar=toolbar,
                join=Markup("").join(toolbars),
                join2=Markup("").join(menus),
                user_menu=self.user_menu_html(),
                THEME_MENU=theme_menu_html(self._view.tr),
                value2=sidebar.drawer_html(bars + main) if sidebar else bars + main,
                status_bar=self._status_html(),
                dialogs_html=self._dialogs_html(),
            ),
            self._view.language,
            pollers=jobs_poller(self._view.jobs) + reload_poller(reload_instance),
            max_upload_size=upload_limit(DEFAULT_SETTINGS if target is None else target.settings),
            session_tag=session_tag,
            tab=None if target is None else target.tab,
            icon=self._app_icon_url(),
            downloads=downloads_marker(
                self.downloads.tickets(), url=str if target is None else target.url
            ),
            style_links=style_links,
            notices=reloaded_notice(self._view.tr)
            + connection_notice(self._view.tr)
            + file_progress(self._view.tr),
        )

    def _app_icon_url(self) -> str | None:
        app_icon = self._view.app_icon
        return None if app_icon is None else icon_url(str(app_icon))

    def _dialogs_html(self) -> Markup:
        """Render every dialog of the tree, outside the pages hiding their content."""
        dialogs: list[str] = []
        views: deque[View] = deque(self._view.children_views)
        while len(views) > 0:
            view = views.popleft()
            views.extend(view.children_views)
            if isinstance(view, DialogView) and isinstance(view.renderer, WebDialogRenderer):
                dialogs.append(view.renderer.to_html())
        return Markup("").join(dialogs)

    def user_menu_html(self, *, oob: bool = False) -> Markup:
        """Show the user, by their name or else their id, with their email and Log out.

        Only with `logout_url`: a login proxy names the user. Log out posts, as it runs the
        app's code (`MainView.on_log_out`).
        """
        user = self._view.user
        if self.logout_url is None or user is None:
            return Markup()
        email = (
            Markup("")
            if user.email is None
            else Html('<li class="menu-title truncate normal-case">{}</li>').format(user.email)
        )
        swap = Markup(' hx-swap-oob="true"') if oob else ""
        return Html(
            '<div id="cui-user-menu"{swap} data-cui="user-menu" class="dropdown dropdown-end">'
            '<div tabindex="0" role="button" class="btn btn-ghost btn-sm max-w-48 gap-2">'
            '{icon}<span class="truncate">{name}</span></div>'
            '<ul tabindex="0" class="menu dropdown-content z-30 mt-2 w-56 rounded-box border'
            ' border-base-300 bg-base-100 p-2 shadow-lg">'
            "{email}"
            '<li><button type="button" hx-post="/_composeui/log-out" hx-swap="none"'
            " data-close-dropdown>{log_out}</button></li></ul></div>"
        ).format(
            swap=swap,
            icon=_USER_ICON,
            name=user.name or user.id,
            email=email,
            log_out=self._view.tr(LOG_OUT_TEXT),
        )

    def brand_html(self, *, oob: bool = False) -> Markup:
        """Show the app's title after its icon, or a badge of its initial without one.

        ComposeUI's own icon is its mark, in the text's color: it follows the theme picked in
        the header's menu, which an image's own colors can't.
        """
        title = self._view.title
        url = self._app_icon_url()
        badge = (
            Html(
                '<span aria-hidden="true" class="grid size-8 shrink-0 place-items-center'
                ' rounded-field bg-primary text-sm font-bold text-primary-content">{}</span>'
            ).format(title.strip()[:1].upper())
            if url is None
            else _COMPOSEUI_MARK
            if self._view.app_icon == MainView.app_icon
            else Html(
                '<img src="{}" alt="" aria-hidden="true" class="size-8 shrink-0 object-contain">'
            ).format(url)
        )
        swap = Markup(' hx-swap-oob="true"') if oob else ""
        return (
            # on a narrow screen, the title gives way to the header's buttons rather than
            # pushing them to a row of their own
            Html(
                '<div id="cui-brand"{swap} data-cui="brand" class="flex min-w-0 flex-1 basis-0'
                ' items-center gap-2 sm:flex-none sm:basis-auto">'
                "{badge}"
                '<h1 class="truncate text-lg font-semibold">{title}</h1></div>'
            ).format(swap=swap, badge=badge, title=title)
        )

    @override
    def close(self) -> None:
        self.is_closed = True

    @override
    def open_file(self) -> Path | None:
        # no browser-side path to return: the web backend uploads instead (M7), and
        # None is what `FileMenu`'s callbacks already treat as "cancelled"
        return None

    @override
    def save_file(self) -> Path | None:
        return None  # see `open_file`; saving is a browser download (M7)

    @override
    def download(self, file: DownloadedFile) -> None:
        # the session's next answer names it (`downloads_marker`)
        self.downloads.add(file)

    @override
    def log_out(self) -> None:
        self.is_logging_out = True  # without `logout_url`, the answer goes nowhere

    @override
    def open_url(self, url: str) -> bool:
        # the session's next answer names it too: the page opens it in a new tab
        self.downloads.add(OpenedUrl(url))
        return True

    @staticmethod
    def _noop(_view: MainView, _rendered_object: str, _value: Any) -> None:
        pass
