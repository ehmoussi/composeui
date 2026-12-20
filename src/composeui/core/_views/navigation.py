"""The router and the sidebar, which move between the pages of an app."""

from __future__ import annotations

import enum
import functools
from collections import deque
from collections.abc import Callable
from typing import (
    TYPE_CHECKING,
    ClassVar,
    Final,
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
from composeui.core._views.containers import _ROUTE_PATTERN, PageView
from composeui.core._views.dialogs import dialogs_in
from composeui.core.registry import RendererType, renders_on_demand
from composeui.core.signal import Signal, SignalNoArgs
from composeui.core.translation import (
    T,
    Translate,
    translate_again,
)

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

#: the query key that the web backend's addresses take for their tab's session
TAB_QUERY: Final = "tab"

_T = TypeVar("_T")


def _checked_query(query: Mapping[str, _T], owner: str) -> dict[str, _T]:
    """Get `query` as a dict; raise `ValueError` if it holds `TAB_QUERY`."""
    if TAB_QUERY in query:
        msg = f"{owner} can't hold {TAB_QUERY!r}: the web's addresses name their tab with it."
        raise ValueError(msg)
    return dict(query)


class PageNavigation(enum.Enum):
    """Where a router shows the entries of its pages, which the user picks a page from."""

    #: a row at the top of the window, or in the web page's header
    TOOLBAR = enum.auto()
    #: a column at the top of the main view's `SidebarView`, the pages grouped by their
    #: `PageView.section`
    SIDE_LIST = enum.auto()


@define_view
class Router(View):
    """Pages shown one at a time, picked from a toolbar or a side list with an entry per page.

    Its page fields are the pages, in the entries' order. It starts on the first page;
    triggering a page's `action` navigates to the page, and only the shown page's action
    is checked. Pages can't be added or removed once built.
    """

    _renderer_key = "router"
    #: where the entries of the pages show; a subclass sets it:
    #: ``navigation = PageNavigation.SIDE_LIST``, which needs a `SidebarView` in the main view
    navigation: ClassVar[PageNavigation] = PageNavigation.TOOLBAR

    #: the shown page's route; change it with `navigate`. Navigation, not study data:
    #: never saved, loaded or reset
    current_route: str = attrs.field(default="", metadata={OMIT: True})
    #: what the shown page shows, such as ``{"run": "42"}``; change it with `navigate`. On
    #: the web, it is the query of the page's address. Navigation too, as `current_route`
    current_query: dict[str, str] = attrs.field(factory=dict, metadata={OMIT: True})
    #: a different page is shown, or the same page with another `current_query`, by its route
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

    def navigate(
        self, route: str, query: Optional[Mapping[str, str]] = None, *, replace: bool = False
    ) -> None:
        """Show the page on `route`, with `query` as `current_query` (none by default).

        The page is a new entry of the history, which Back leaves; with `replace`, it
        replaces the current one, e.g. for a choice that only refines what the page shows.
        Of the navigations that follow one another, such as those of the callbacks of
        `route_changed`, one without `replace` that changes the page or its query is enough
        to add an entry.

        Raise `ValueError` if no page has the route, or if the query holds ``"tab"``, which
        the web's addresses take.
        """
        if self.page(route) is None:
            routes = [page.route for page in self.pages]
            msg = f"{type(self).__name__} has no page on {route!r}, only on {routes}."
            raise ValueError(msg)
        new_query = _checked_query(query or {}, "A query")
        is_changed = route != self.current_route or new_query != self.current_query
        # first: the route's change shows the page, which reads its query
        self.current_query = new_query
        self._show(route)
        if self._navigations == 0:
            self._adds_entry = False
        if is_changed and not replace:
            self._adds_entry = True
        self._navigations += 1
        try:
            if is_changed:
                self.route_changed.emit(route)
        finally:
            self._navigations -= 1
            if self._navigations == 0:
                for callback in self._settled:
                    callback(self._adds_entry)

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
        return (self._router.current_route, dict(self._router.current_query))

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
    if route and _ROUTE_PATTERN.fullmatch(route) is None:
        msg = (
            f"{attribute.name} is {route!r}: a route is made of letters, digits, '_' and '-' only."
        )
        raise ValueError(msg)


@define_view
class LinkView(View):
    """A link to a page of the app's router: a click shows the page on `route`, with `query`.

    The query says what the page shows, such as ``{"run": "42"}``: the page reads it in
    `Router.current_query`. On the web, the link has the page's address, such as
    ``/runs?run=42``: a middle click, or a click with Ctrl, opens it in a new tab of the
    browser, which `WebSettings.session_per_tab` gives a session of its own. Without a
    route, a click only emits `clicked`, as a button's does.
    """

    _renderer_key = "link"
    # as wide as its text in a row, as a button
    default_stretch = 0

    text: str = attrs.field(default="", metadata={UI_TEXT: True})
    #: the route of the page it shows; none for a link that only emits `clicked`. The route and
    #: the query are the app's setup, not study data
    route: str = attrs.field(default="", validator=[_check_route], metadata={OMIT: True})
    #: what the page shows, in `Router.current_query`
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
