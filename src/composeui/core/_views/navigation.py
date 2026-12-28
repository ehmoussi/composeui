"""The router and the sidebar, which move between the pages of an app."""

from __future__ import annotations

import enum
import functools
import re
import weakref
from collections import deque
from collections.abc import Callable
from typing import (
    TYPE_CHECKING,
    ClassVar,
    Final,
    Literal,
    Optional,
    TypeVar,
)
from urllib.parse import urlencode

import attrs
from typing_extensions import override

from composeui.core._views.base import (
    OMIT,
    SESSION,
    UI_TEXT,
    ItemDict,
    View,
    define_view,
    emit_if_made,
    main_view_of,
)
from composeui.core._views.containers import (
    _ROUTE_PATTERN,
    ExpanderView,
    GridView,
    HorizontalView,
    PageView,
    SplitterView,
    VerticalView,
)
from composeui.core._views.dialogs import dialogs_in
from composeui.core._views.forms import FormView
from composeui.core.reactivity import batch
from composeui.core.registry import RendererType, renders_on_demand
from composeui.core.signal import Signal, SignalNoArgs
from composeui.core.translation import (
    T,
    Translate,
    translate_again,
)

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from composeui.core._views.address import ViewsAddress

#: the query key that the web backend's addresses take for their tab's session
TAB_QUERY: Final = "tab"

#: what a link's route can be: a page's, then those of the pages inside it, such as
#: ``results/charts``
ROUTE_PATH_PATTERN: Final = re.compile(rf"{_ROUTE_PATTERN.pattern}(?:/{_ROUTE_PATTERN.pattern})*")

_T = TypeVar("_T")


def _checked_query(query: Mapping[str, _T], owner: str) -> dict[str, _T]:
    """Get `query` as a dict; raise `ValueError` if it holds `TAB_QUERY`."""
    if TAB_QUERY in query:
        msg = f"{owner} can't hold {TAB_QUERY!r}: the web's addresses name their tab with it."
        raise ValueError(msg)
    return dict(query)


class PageNavigation(enum.Enum):
    """Where a router shows the entries of its pages, which the user picks a page from."""

    #: a row, as `TOOLBAR`. For the routers inside a page, one breadcrumb, as `BREADCRUMB`, once
    #: a page of theirs holds a router too
    AUTO = enum.auto()
    #: a row at the top of the window, or in the web page's header. For the routers inside a
    #: page, a row each, below it
    TOOLBAR = enum.auto()
    #: a column at the top of the main view's `SidebarView`, the pages grouped by their
    #: `PageView.section`. Not for a router inside a page
    SIDE_LIST = enum.auto()
    #: for the routers inside a page only: one row below the window's toolbar, with the title
    #: of the page that each router shows. A click on the title of an inner router's page lists
    #: that router's pages
    BREADCRUMB = enum.auto()
    #: nowhere: links, a `BreadcrumbView` or code show the pages
    NONE = enum.auto()


@define_view
class Router(View):
    """Pages shown one at a time, picked from a toolbar or a side list with an entry per page.

    Its page fields are the pages, in the entries' order. It starts on the first page;
    triggering a page's `action` navigates to the page, and only the shown page's action
    is checked. Pages can't be added or removed once built.

    A page can hold a router of its own, among its views or in their layouts: its pages are
    inside the page, on routes such as ``results/charts``. The `navigation` of this first
    router inside the page says where the entries show of all the routers inside it. A router
    in a tab or in a dialog is apart: its pages have no such route.
    """

    _renderer_key = "router"
    #: where the entries of the pages show; a subclass sets it:
    #: ``navigation = PageNavigation.SIDE_LIST``, which needs a `SidebarView` in the main
    #: view. A router deeper than the first one inside a page follows that one, but for
    #: ``PageNavigation.NONE``, which hides its own entries
    navigation: ClassVar[PageNavigation] = PageNavigation.AUTO

    #: the shown page's route; change it with `navigate`. Navigation, not study data:
    #: never saved, loaded or reset
    current_route: str = attrs.field(default="", metadata={OMIT: True})
    #: what the shown page shows, such as ``{"run": "42"}``; change it with `navigate`. On
    #: the web, the page's address holds it, then the `address_views`. The routers inside the
    #: page shown hold the same one. Navigation too, as `current_route`
    current_query: dict[str, str] = attrs.field(factory=dict, metadata={OMIT: True})
    #: the router shows a different page, or the same page with another `current_query`: gives
    #: the page's route. Emitted too when a link or an address changes the views of
    #: `address_views`, and again when a value that waited shows. A router inside a page emits
    #: its own, after this one
    route_changed: Signal[str] = attrs.Factory(Signal[str])
    #: how many calls of `navigate` run: a callback of `route_changed` may navigate again
    _navigations: int = attrs.field(
        default=0, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: a navigation of the running calls of `navigate` changed the page without `replace`:
    #: the history gets an entry rather than its current one replaced
    _adds_entry: bool = attrs.field(
        default=False, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: called as the first call of `navigate` ends, on the page where the user arrived: after
    #: every callback of `route_changed`, which may have sent the user elsewhere. With
    #: whether the history gets an entry for it (`_adds_entry`)
    _settled: list[Callable[[bool], None]] = attrs.field(
        factory=list, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: called once the routers hold the page shown, before `route_changed`: a renderer shows
    #: the entries of the routers inside it
    _shown: list[Callable[[], None]] = attrs.field(
        factory=list, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: the router that has the page holding this one, weak as a view's parent; None for none
    _outer: Optional[Callable[[], Optional[Router]]] = attrs.field(
        default=None, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: the router inside each page that holds one, by the page's route
    _inner: dict[str, Router] = attrs.field(
        factory=dict, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: its page changed and `route_changed` wasn't emitted yet: a callback of an outer router
    #: may show another page first
    _is_unannounced: bool = attrs.field(
        default=False, init=False, repr=False, eq=False, metadata={OMIT: True}
    )

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        routes: set[str] = set()
        for page in self.pages:
            if _ROUTE_PATTERN.fullmatch(page.route) is None:
                msg = (
                    f"{type(page).__name__}.route is {page.route!r}: a route is made of "
                    "letters, digits, '_' and '-' only. Set it in the page's class: "
                    'route = "results".'
                )
                raise ValueError(msg)
            if page.route in routes:
                msg = f"Two pages of {type(self).__name__} have the route {page.route!r}."
                raise ValueError(msg)
            routes.add(page.route)
            inner = _router_in(page)
            if inner is not None:
                if inner.navigation is PageNavigation.SIDE_LIST:
                    msg = (
                        f"{type(inner).__name__}, inside {type(page).__name__}, can't list its"
                        " pages in the sidebar (PageNavigation.SIDE_LIST): only the main view's"
                        " router can."
                    )
                    raise ValueError(msg)
                inner._outer = weakref.ref(self)  # noqa: SLF001 (this class's)
                self._inner[page.route] = inner
            page.action.is_checkable = True
            page.action.triggered.connect(functools.partial(self.navigate, page.route))
        if len(self.pages) > 0:
            self._show(self.pages[0].route)

    @property
    def pages(self) -> list[PageView]:
        """Get the pages, in toolbar order."""
        return [view for view in self.children_views if isinstance(view, PageView)]

    @property
    def current_page(self) -> Optional[PageView]:
        """Get the shown page, or None without pages."""
        return self.page(self.current_route)

    def page(self, route: str) -> Optional[PageView]:
        """Get the page on `route`, or None if no page has it."""
        return next((page for page in self.pages if page.route == route), None)

    @property
    def current_path(self) -> str:
        """Get the route of the page shown, with those of the pages shown inside it.

        Such as ``results/charts``: `navigate` shows the page on it again. It is
        `current_route` for a page without a router inside it.
        """
        routes = [router.current_route for router in shown_routers(self)]
        return "/".join(route for route in routes if route)  # none on a router without pages

    def navigate(
        self, route: str, query: Optional[Mapping[str, str]] = None, *, replace: bool = False
    ) -> None:
        """Show the page on `route`, with `query` as `current_query` (none by default).

        The keys of the pages' `address_views` set their views, and aren't in `current_query`.

        A route such as ``results/charts`` shows the page ``charts`` of the router inside the
        page ``results``. ``results`` alone shows the first page inside it. On a router inside
        a page, `route` starts from this router: the outer pages show too, and without
        `query`, the pages keep the current one if this router already shows.

        The page is a new entry of the history, which Back leaves; with `replace`, it
        replaces the current one, e.g. for a choice that only refines what the page shows.
        Of the navigations that follow one another, such as those of the callbacks of
        `route_changed`, one without `replace` that changes the page or its query is enough
        to add an entry.

        Raise `ValueError` if no page has the route, or if the query holds ``"tab"``, which
        the web's addresses take.
        """
        root = outermost_router(self)
        if query is None and root is not self and _is_among(self, shown_routers(root)):
            query = self.current_query
        path = path_inside(self, route)
        root._navigate(path, query or {}, replace=replace)  # noqa: SLF001 (this class's)

    def _navigate(
        self, path: str, query: Mapping[str, str], *, replace: bool, is_address: bool = False
    ) -> None:
        """Show the pages on `path`, from this router, which no page holds.

        `query` is the one of a page's whole address with `is_address`, else of a link: it sets
        the views that the pages put in their address (`ViewsAddress.show`).
        """
        steps = self._steps(path)
        new_query = _checked_query(query, "A query")
        before = (self.current_path, self.current_query)
        address = self._views_address()
        has_new_views = False
        # one batch: a reactive method, or a callback, sees the views with their page and query
        with batch():
            if address is not None:
                pages = [router.page(route) for router, route in steps]
                views_query, new_query = address.split(pages, new_query)
                has_new_views = address.show(pages, views_query, is_whole=is_address)
            self._show_steps(steps, new_query, is_told=has_new_views)
        is_changed = has_new_views or (self.current_path, self.current_query) != before
        for show in self._shown:
            show()
        if self._navigations == 0:
            self._adds_entry = False
        if is_changed and not replace:
            self._adds_entry = True
        self._navigations += 1
        try:
            self._announce([router for router, _ in steps])
        finally:
            self._navigations -= 1
            if self._navigations == 0:
                for callback in self._settled:
                    callback(self._adds_entry)

    def _show_steps(
        self, steps: list[tuple[Router, str]], query: dict[str, str], *, is_told: bool
    ) -> None:
        """Show the page of each of `steps` with `query`; tell each router's with `is_told`."""
        # first: the route's change shows the page, which reads its query
        for router, route in steps:
            if is_told or (route, query) != (router.current_route, router.current_query):
                router._is_unannounced = True  # noqa: SLF001 (this class's)
            router.current_query = dict(query)
        # the inner pages first: an outer page is built as it then stands
        for router, route in reversed(steps):
            router._show(route)  # noqa: SLF001 (this class's)

    def _views_address(self) -> Optional[ViewsAddress]:
        """Get the views that the addresses of this router's pages hold; None if it has none."""
        main_view = main_view_of(self)
        address = None if main_view is None else main_view._views_address()  # noqa: SLF001 (the main view's own)
        return address if address is not None and address.takes(self) else None

    def _tell_views_changed(self) -> None:
        """Emit `route_changed` of the routers shown: their address' views changed since."""
        routers = shown_routers(self)
        for router in routers:
            router._is_unannounced = True  # noqa: SLF001 (this class's)
        self._announce(routers)

    def _announce(self, routers: list[Router]) -> None:
        """Emit `route_changed` of each of `routers` whose page changed, the outer ones first."""
        for router in routers:
            # a callback of an outer router may have shown another page, and told this router's
            # change; else the next navigation to this page tells it
            if router._is_unannounced and _is_among(router, shown_routers(self)):  # noqa: SLF001 (this class's)
                router._is_unannounced = False  # noqa: SLF001 (this class's)
                router.route_changed.emit(router.current_route)

    def has_path(self, path: str) -> bool:
        """Tell whether a page is on `path`, such as ``results/charts``, from this router."""
        try:
            self._steps(path)
        except ValueError:
            return False
        return True

    def _steps(self, path: str) -> list[tuple[Router, str]]:
        """Get the routers that show the page on `path`, each with its page's route.

        Past `path`, each router inside the page shows its first one.
        """
        steps: list[tuple[Router, str]] = []
        routes = deque(path.split("/"))
        router: Optional[Router] = self
        while router is not None and (len(routes) > 0 or len(router.pages) > 0):
            route = routes.popleft() if len(routes) > 0 else router.pages[0].route
            if router.page(route) is None:
                known = [page.route for page in router.pages]
                msg = f"{type(router).__name__} has no page on {route!r}, only on {known}."
                raise ValueError(msg)
            steps.append((router, route))
            router = router._inner.get(route)  # noqa: SLF001 (this class's)
        if len(routes) > 0:
            msg = (
                f"{type(self).__name__} has no page on {path!r}:"
                f" {'/'.join(route for _, route in steps)!r} holds no router."
            )
            raise ValueError(msg)
        return steps

    @override
    def _render_children(self, renderer_type: RendererType) -> None:
        if not renders_on_demand(renderer_type, "router"):
            super()._render_children(renderer_type)
            return
        # the pages not shown, nor built yet, get only their toolbar entry, and their
        # dialogs, which the app opens whatever the page shown: the renderer builds each
        # page the first time it's shown, from the page's state then
        for view in self.children_views:
            if (
                isinstance(view, PageView)
                and view.route != self.current_route
                and view.renderer is None
            ):
                view.action.render(renderer_type)
                for dialog in dialogs_in(view):
                    dialog.render(renderer_type)
            else:
                view.render(renderer_type)

    def _show(self, route: str) -> None:
        # set even when it's already the route: triggering a checked action unchecks it
        for page in self.pages:
            page.action.is_checked = page.route == route
        self.current_route = route


#: the views that lay out a page's own views: a router in one is inside the page
_LAYOUTS: Final = (
    HorizontalView,
    VerticalView,
    GridView,
    SplitterView,
    ExpanderView,
    FormView,
)


def _router_in(page: PageView) -> Optional[Router]:
    """Get the router among the views of `page` and in their layouts; None without one.

    Not one in a tab, which shows with its tab only, nor in a dialog. No other view is read: each
    session of a web app comes here for each of its pages. Raise `ValueError` for
    two: a route such as ``results/charts`` couldn't tell which one has the page.
    """
    found: Optional[Router] = None
    views = deque(page.content_views)
    while len(views) > 0:
        view = views.popleft()
        if isinstance(view, Router):
            if found is not None:
                msg = (
                    f"{type(page).__name__} holds two routers, {type(found).__name__} and"
                    f" {type(view).__name__}: a page can hold one."
                )
                raise ValueError(msg)
            found = view
        elif isinstance(view, _LAYOUTS):
            views.extend(view.children_views)
    return found


def outer_router(router: Router) -> Optional[Router]:
    """Get the router that has the page holding `router`; None for a router in no page."""
    return None if router._outer is None else router._outer()  # noqa: SLF001 (this module's)


def outermost_router(router: Router) -> Router:
    """Get the router whose pages hold `router`, at any depth, and that no page holds."""
    while (outer := outer_router(router)) is not None:
        router = outer
    return router


def path_inside(router: Router, route: str) -> str:
    """Get the route, from the outermost router, of the page of `router` on `route`."""
    routes = [route]
    while (outer := outer_router(router)) is not None:
        inner = outer._inner.items()  # noqa: SLF001 (this module's)
        routes.append(next(outer_route for outer_route, held in inner if held is router))
        router = outer
    return "/".join(reversed(routes))


def _is_among(router: Router, routers: Iterable[Router]) -> bool:
    return any(other is router for other in routers)


def shown_routers(router: Router) -> list[Router]:
    """Get `router`, then the one inside the page it shows, and so on."""
    routers: list[Router] = []
    shown: Optional[Router] = router
    while shown is not None:
        routers.append(shown)
        shown = shown._inner.get(shown.current_route)  # noqa: SLF001 (this module's)
    return routers


def inner_routers(router: Router) -> list[Router]:
    """Get the routers inside the pages of `router`, at any depth, each after its outer one."""
    routers: list[Router] = []
    for inner in router._inner.values():  # noqa: SLF001 (this module's)
        routers += [inner, *inner_routers(inner)]
    return routers


#: where the entries of a router show, `PageNavigation.AUTO` decided
EntriesPlace = Literal[
    PageNavigation.TOOLBAR,
    PageNavigation.SIDE_LIST,
    PageNavigation.BREADCRUMB,
    PageNavigation.NONE,
]


def entries_place(router: Router) -> EntriesPlace:
    """Get where the entries of `router` show: the first router inside a page decides for it all.

    With `PageNavigation.BREADCRUMB`, a router without entries (`lists_pages`) still shows the
    title of its page.
    """
    first: Optional[Router] = None  # the first one inside the outermost router's page
    current = router
    while (outer := outer_router(current)) is not None:
        first, current = current, outer
    place = router.navigation if first is None else first.navigation
    if place is PageNavigation.AUTO:
        is_deep = first is not None and len(first._inner) > 0  # noqa: SLF001 (this module's)
        return PageNavigation.BREADCRUMB if is_deep else _row_of(router)
    return _row_of(router) if place is PageNavigation.TOOLBAR else place


def _row_of(router: Router) -> EntriesPlace:
    """Get the place of a router among those with a row each: none for one without entries."""
    return PageNavigation.TOOLBAR if lists_pages(router) else PageNavigation.NONE


def lists_pages(router: Router) -> bool:
    """Tell whether `router` shows the entries of its pages."""
    return router.navigation is not PageNavigation.NONE


def shown_rows(router: Router) -> tuple[list[Router], list[Router]]:
    """Get the routers inside the page of `router` shown, by how their entries show below its own.

    First those with a row each, then the steps of the breadcrumb: `router` itself, then those
    inside its page; none without a breadcrumb.
    """
    rows: list[Router] = []
    steps: list[Router] = []
    for inner in shown_routers(router)[1:]:
        place = entries_place(inner)
        if len(inner.pages) == 0:
            continue
        if place is PageNavigation.TOOLBAR:
            rows.append(inner)
        elif place is PageNavigation.BREADCRUMB:
            steps.append(inner)
    return rows, [router, *steps] if len(steps) > 0 else []


#: the pages that Back reaches, at most, as in a browser's tab
_HISTORY_LENGTH: Final = 50


class NavigationHistory:
    """The pages that a router showed, which Back and Forward show again.

    For a backend that has no browser: on the web, each page shown is an address in the
    browser's history. Back and Forward navigate, as the browser's buttons do, so that the
    page reads its query again and `route_changed` is emitted. A page that a callback of
    `route_changed` sends elsewhere, such as a run deleted since, is left out: the history
    holds the page where the navigation ends, as the web's does. A navigation with
    `replace` replaces the page shown, and keeps the pages that Back left, as a browser does.
    """

    def __init__(self, router: Router) -> None:
        self._router = router
        self._shown = self._entry()
        self._back: deque[tuple[str, dict[str, str]]] = deque(maxlen=_HISTORY_LENGTH)
        self._forward: list[tuple[str, dict[str, str]]] = []
        self._is_replaying = False
        router._settled.append(self._note_shown)  # noqa: SLF001 (the router's own history)

    def back(self) -> None:
        """Show the page shown before, if any."""
        if len(self._back) > 0:
            self._forward.append(self._shown)
            self._replay(self._back.pop())

    def forward(self) -> None:
        """Show the page that Back left, if no other navigation came since."""
        if len(self._forward) > 0:
            self._back.append(self._shown)
            self._replay(self._forward.pop())

    def _replay(self, entry: tuple[str, dict[str, str]]) -> None:
        self._is_replaying = True
        try:
            self._router.navigate(*entry)
        finally:
            self._is_replaying = False

    def _entry(self) -> tuple[str, dict[str, str]]:
        return (self._router.current_path, dict(self._router.current_query))

    def _note_shown(self, adds_entry: bool) -> None:
        entry = self._entry()
        if self._is_replaying or not adds_entry:
            # the page that Back or Forward reached, or the one where its page sent the user;
            # or a navigation with `replace`
            self._shown = entry
        elif entry != self._shown:
            # a navigation of the user's or the app's: the pages that Back left are gone
            self._back.append(self._shown)
            self._forward.clear()
            self._shown = entry


@define_view
class SidebarView(View):
    """A column of views beside the pages, shown whatever the page, e.g. a form creating a record.

    Make it a field of the main view, not of its router, rather than repeat a view on each
    page. Its view fields are its content, laid out in a column on the window's left. Qt
    docks it, and Textual shows it left of the scrolling content. The web shows a column
    left of the pages, and on a phone a drawer that a button in the header opens. The user
    retracts it to a narrow strip, and back, with a button (`is_expanded`).
    """

    _renderer_key = "sidebar"

    #: a heading above the content; none while empty
    title: str = attrs.field(default="", metadata={UI_TEXT: True})
    #: the button retracting and expanding the sidebar (opening the drawer on a phone),
    #: for screen readers and as its tooltip
    toggle_text: str = attrs.field(default=T("Sidebar"), metadata={UI_TEXT: True})
    #: whether the content shows, else a narrow strip with the button bringing it back.
    #: Layout, not study data: never saved, loaded or reset, but kept with the session
    #: (`SESSION`)
    is_expanded: bool = attrs.field(default=True, metadata={OMIT: True, SESSION: True})
    #: the user retracted or expanded the sidebar; not emitted when `is_expanded` is set in code
    toggled: Signal[bool] = attrs.Factory(Signal[bool])


def follow_link(view: View, route: str, query: Mapping[str, str]) -> None:
    """Show the page on `route` of the router of `view`'s main view, with `query`.

    Nothing happens for a view that no application shows. Raise `ValueError` if the main
    view has no router, or no page on `route`.
    """
    main_view = main_view_of(view)
    if main_view is None:
        return
    router = next((child for child in main_view.children_views if isinstance(child, Router)), None)
    if router is None:
        msg = (
            f"{type(view).__name__} links to the route {route!r}, but the main view has no router."
        )
        raise ValueError(msg)
    router.navigate(route, query)


def _check_link_query(_view: LinkView, _attribute: object, query: Mapping[str, str]) -> None:
    _checked_query(query, "LinkView.query")


def _check_route(_owner: object, attribute: attrs.Attribute[str], route: str) -> None:
    """Refuse a route that no page can have, which would make a wrong address."""
    if route and ROUTE_PATH_PATTERN.fullmatch(route) is None:
        msg = (
            f"{attribute.name} is {route!r}: a route is made of letters, digits, '_' and '-'"
            " only, with a '/' before the route of a page inside another."
        )
        raise ValueError(msg)


@define_view
class LinkView(View):
    """A link to a page of the app's router: a click shows the page on `route`, with `query`.

    The query says what the page shows, such as ``{"run": "42"}``: the page reads it in
    `Router.current_query`. The keys of its `PageView.address_views` set their views instead. On
    the web, the link has the page's address, such as
    ``/runs?run=42``: a middle click, or a click with Ctrl, opens it in a new tab of the
    browser, which `WebSettings.session_per_tab` gives a session of its own. A route such as
    ``results/charts`` shows a page inside another one (see `Router`). Without a route, a
    click only emits `clicked`, as a button's does.
    """

    _renderer_key = "link"
    # as wide as its text in a row, as a button
    default_stretch = 0

    text: str = attrs.field(default="", metadata={UI_TEXT: True})
    #: the route of the page it shows; none for a link that only emits `clicked`. The route and
    #: the query are the app's setup, not study data
    route: str = attrs.field(default="", validator=[_check_route], metadata={OMIT: True})
    #: what the page shows: `Router.current_query`, and the views of its `address_views`
    query: dict[str, str] = attrs.field(
        factory=dict, validator=[_check_link_query], metadata={OMIT: True}
    )
    #: the user clicked the link, after the page it links to shows
    clicked: SignalNoArgs = attrs.Factory(SignalNoArgs)

    @property
    def address(self) -> str:
        """Get its page's address on the web, such as ``/runs?run=42``; empty without a route."""
        return address_of(self.route, self.query)

    def click(self) -> None:
        """Show its page, then emit `clicked`, as the user's click does."""
        if self.route:
            follow_link(self, self.route, self.query)
        emit_if_made(self, "clicked")


def address_of(route: str, query: Mapping[str, str]) -> str:
    """Get the web's address of the page on `route` with `query`; empty without a route."""
    if not route:
        return ""
    return f"/{route}?{urlencode(query)}" if query else f"/{route}"


def _to_query(query: Mapping[str, str]) -> dict[str, str]:
    return ItemDict(_checked_query(query, "Crumb.query"), "Crumb.query")


@attrs.frozen
class Crumb:
    """A step of a `BreadcrumbView`: its text, and the page it shows, as a `LinkView`'s."""

    text: str
    route: str = attrs.field(default="", validator=[_check_route])
    query: dict[str, str] = attrs.field(factory=dict, converter=_to_query, hash=False)

    @property
    def address(self) -> str:
        """Get its page's address on the web; empty without a route."""
        return address_of(self.route, self.query)

    def translated(self, translate: Translate) -> Crumb:
        """Get it with its text translated again, if it's `TranslatedText`."""
        text = translate_again(self.text, translate)
        return self if text is self.text else attrs.evolve(self, text=text)


def _to_crumbs(crumbs: Iterable[Crumb]) -> tuple[Crumb, ...]:
    return tuple(crumbs)


@define_view
class BreadcrumbView(View):
    """Where the page is, as links separated by an angle quote, e.g. "Study, Run 42, resu.med".

    Each crumb but the last is a link, as a `LinkView`: a click shows its page, then emits
    `crumb_clicked` with its index. The last crumb is the page shown, and is never a link.
    """

    _renderer_key = "breadcrumb"

    crumbs: tuple[Crumb, ...] = attrs.field(default=(), converter=_to_crumbs)
    #: its name, as a screen reader reads it out
    label: str = attrs.field(default=T("Breadcrumb"), metadata={UI_TEXT: True})
    #: the user clicked a crumb, by its index, after the page it links to shows
    crumb_clicked: Signal[int] = attrs.Factory(Signal[int])

    def click(self, index: int) -> None:
        """Show the page of the crumb at `index`, then emit `crumb_clicked`, as a click does.

        The last crumb isn't a link: nothing happens.
        """
        if not 0 <= index < len(self.crumbs) - 1:
            return
        crumb = self.crumbs[index]
        if crumb.route:
            follow_link(self, crumb.route, crumb.query)
        emit_if_made(self, "crumb_clicked", index)
