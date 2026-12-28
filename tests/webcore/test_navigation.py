"""Tests of the web main view, router and sidebar."""

from __future__ import annotations

import functools
import json
import re
import sys
import threading
import time
from typing import TYPE_CHECKING

import pytest
from typing_extensions import override

pytest.importorskip("starlette")
# Starlette's test client: httpx2, which needs Python 3.11, or httpx before it
pytest.importorskip("httpx2" if sys.version_info >= (3, 11) else "httpx")

from attrs import Factory

from composeui.core.application import WebSettings
from composeui.core.registry import RendererType
from composeui.core.view import (
    ButtonView,
    CellStyle,
    CellWidget,
    Crumb,
    LabelView,
    MainView,
    PageNavigation,
    PageView,
    Router,
    TableView,
    View,
    child,
    define_view,
)
from composeui.webcore._renderers.actions import WebActionRenderer
from composeui.webcore._renderers.navigation import (
    INTERNAL_ROUTE,
    WebMainRenderer,
    WebRouterRenderer,
)
from composeui.webcore.changes import collect_dirty
from composeui.webcore.page import TAB_HEADER
from composeui.webcore.rendertarget import TAB_QUERY
from composeui.webcore.routes import SESSION_KEY
from composeui.webcore.session import WebSession
from composeui.webcore.webapplication import WebApplication
from composeui.webcore.webrenderer import (
    UnsupportedEventError,
    WebRenderer,
    handle_event,
    render_dirty,
)
from tests.growth import growth
from tests.hello import HelloMainView
from tests.innerpages import (
    ChartPages,
    InnerPagesMainView,
    PlainResultPages,
    ResultPages,
    ToolbarResultPages,
    inner_pages_view,
)
from tests.links import LinksMainView, RunFile
from tests.pages import InputsPage, PagesMainView, PagesRouter
from tests.sidebar import SidebarMainView, SideListMainView

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    if sys.version_info >= (3, 11):
        import httpx2 as httpx
    else:
        import httpx
    from starlette.testclient import TestClient

    from composeui.webcore.session import Answer


from tests.webcore.support import (
    _Browser,
    _cells,
    _contains,
    _cookie_data,
    _disable_on_submit,
    _element,
    _find,
    _NoteMainView,
    _open_tab,
    _show_pages,
    _swapped,
    _widget_id,
)


def _shown_routes(page: str) -> list[str]:
    return re.findall(r'<div data-route="([^"]*)">', page)


def test_each_page_has_its_own_address(
    pages_views: list[PagesMainView], pages_client: TestClient
) -> None:
    home = pages_client.get("/", follow_redirects=False)
    assert home.status_code == 303
    assert home.headers["location"] == "/inputs"

    page = pages_client.get("/results").text
    (main_view,) = pages_views
    assert main_view.router.current_route == "results"
    assert _shown_routes(page) == ["results"]
    results_link = _element(page, _widget_id(main_view.router.results.action.renderer))
    inputs_link = _element(page, _widget_id(main_view.router.inputs.action.renderer))
    assert (results_link.text, results_link.attributes["href"]) == ("Results", "/results")
    assert "aria-current" in results_link.attributes
    assert "aria-current" not in inputs_link.attributes

    # no page there, e.g. the browser's own `/favicon.ico`: not found, and no navigation
    for address in ("/settings", "/favicon.ico"):
        assert pages_client.get(address).status_code == 404
    assert main_view.router.current_route == "results"


@define_view
class _StatePage(InputsPage):
    # the name of a route of the backend's own, which a page may take: they are apart
    route = "state"


@define_view
class _StateRouter(Router):
    state: _StatePage = Factory(_StatePage)


@define_view
class _StateMainView(MainView):
    app_title = "State"
    extension = ".state"

    router: _StateRouter = Factory(_StateRouter)


def test_a_page_takes_the_name_of_a_route_of_the_backend_without_hiding_it() -> None:
    app = WebApplication(build_main_view=_StateMainView)
    with _Browser(app.create_starlette_app()) as browser:
        assert _shown_routes(browser.get("/state").text) == ["state"]
        study = browser.get("/_composeui/state")
    assert study.status_code == 200
    assert study.headers["content-disposition"].startswith("attachment;")


@define_view
class _InternalPage(PageView):
    route = INTERNAL_ROUTE


@define_view
class _InternalPages(Router):
    internal_page: _InternalPage = Factory(_InternalPage)


@define_view
class _InternalMainView(MainView):
    app_title = "Internal"
    extension = ".internal"

    pages: _InternalPages = Factory(_InternalPages)


def test_a_page_on_the_address_the_backend_uses_stops_the_app_before_serving() -> None:
    message = re.escape(f"the route {INTERNAL_ROUTE!r}: rename it")
    with pytest.raises(ValueError, match=message):
        WebApplication(build_main_view=_InternalMainView).create_starlette_app()
    with pytest.raises(ValueError, match=message):  # rendered without the app
        _InternalMainView().render(RendererType.WEB)


def test_a_toolbar_link_shows_its_page_and_puts_its_address_in_the_history(
    pages_views: list[PagesMainView], pages_client: TestClient
) -> None:
    pages_client.get("/")
    (main_view,) = pages_views
    results = _widget_id(main_view.router.results.action.renderer)

    response = pages_client.post(f"/_composeui/widget/{results}", data={"event": "triggered"})
    assert main_view.router.current_route == "results"
    assert response.headers["HX-Push-Url"] == "/results"
    router = _swapped(response.text, _widget_id(main_view.router.renderer))
    shown = [
        attributes["data-route"]
        for tag, attributes in router.descendants
        if tag == "div" and "data-route" in attributes and "hidden" not in attributes
    ]
    assert shown == ["results"]
    assert "aria-current" in _swapped(response.text, results).attributes
    inputs = _swapped(response.text, _widget_id(main_view.router.inputs.action.renderer))
    assert "aria-current" not in inputs.attributes

    # the shown page's link again: no navigation, so nothing new in the history
    again = pages_client.post(f"/_composeui/widget/{results}", data={"event": "triggered"})
    assert "HX-Push-Url" not in again.headers


def _click_navigates(
    main_view: PagesMainView, route: str, query: dict[str, str], *, replace: bool
) -> str:
    """Make Submit navigate to `route` with `query`; get Submit's widget id."""
    submit = main_view.router.inputs.submit
    submit.clicked.connect(lambda: main_view.router.navigate(route, query, replace=replace))
    return _widget_id(submit.renderer)


@pytest.mark.parametrize(
    ("replaces", "callback_replaces"), [(False, True), (True, False), (True, True)]
)
def test_a_navigation_with_replace_replaces_the_address_unless_another_one_adds_an_entry(
    pages_views: list[PagesMainView],
    pages_client: TestClient,
    *,
    replaces: bool,
    callback_replaces: bool,
) -> None:
    pages_client.get("/")
    (main_view,) = pages_views
    router = main_view.router

    def choose_a_run(route: str) -> None:
        if route == "results" and "run" not in router.current_query:
            router.navigate("results", {"run": "1"}, replace=callback_replaces)

    router.route_changed.connect(choose_a_run)
    submit = _click_navigates(main_view, "results", {}, replace=replaces)

    clicked = pages_client.post(f"/_composeui/widget/{submit}", data={"event": "click"})

    header, other = ("HX-Replace-Url", "HX-Push-Url")
    if not (replaces and callback_replaces):
        header, other = other, header
    assert clicked.headers[header] == "/results?run=1"
    assert other not in clicked.headers


def test_a_navigation_back_to_the_address_leaves_the_next_one_s_replace(
    pages_views: list[PagesMainView], pages_client: TestClient
) -> None:
    pages_client.get("/")
    (main_view,) = pages_views
    router = main_view.router
    # a toolbar link to the results, whose page sends the user back: the address stays
    router.route_changed.connect(
        lambda route: router.navigate("inputs") if route == "results" else None
    )
    results = _widget_id(router.results.action.renderer)
    stayed = pages_client.post(f"/_composeui/widget/{results}", data={"event": "triggered"})
    assert "HX-Push-Url" not in stayed.headers
    submit = _click_navigates(main_view, "inputs", {"name": "pipe"}, replace=True)

    clicked = pages_client.post(f"/_composeui/widget/{submit}", data={"event": "click"})

    assert clicked.headers["HX-Replace-Url"] == "/inputs?name=pipe"


def _navigate_after_job(
    main_view: PagesMainView, release: threading.Event, *, replace: bool = False
) -> None:
    """Make Submit's first click start a job, held by `release`, that goes to the results."""
    started: list[bool] = []

    def start() -> None:
        if not started:
            started.append(True)
            main_view.jobs.start(lambda _job: release.wait(10)).finished.connect(
                lambda _released: main_view.router.navigate("results", replace=replace)
            )

    main_view.router.inputs.submit.clicked.connect(start)


def _wait_for_jobs(main_view: PagesMainView) -> None:
    """Wait until the jobs ended: their callbacks ran then, under the session's lock."""
    deadline = time.monotonic() + 10
    while main_view.jobs.is_running and time.monotonic() < deadline:
        time.sleep(0.01)
    assert not main_view.jobs.is_running


@pytest.mark.parametrize(
    ("replace", "header", "other"),
    [(False, "HX-Push-Url", "HX-Replace-Url"), (True, "HX-Replace-Url", "HX-Push-Url")],
)
def test_a_job_s_navigation_puts_its_page_s_address_in_the_history_with_the_poll_that_shows_it(
    pages_views: list[PagesMainView],
    pages_client: TestClient,
    *,
    replace: bool,
    header: str,
    other: str,
) -> None:
    pages_client.get("/")
    (main_view,) = pages_views
    release = threading.Event()
    _navigate_after_job(main_view, release, replace=replace)
    submit = _widget_id(main_view.router.inputs.submit.renderer)

    clicked = pages_client.post(f"/_composeui/widget/{submit}", data={"event": "click"})
    assert header not in clicked.headers  # the job is held: still on the inputs
    release.set()
    _wait_for_jobs(main_view)
    polled = pages_client.get("/_composeui/jobs")
    again = pages_client.get("/_composeui/jobs")

    assert _shown_routes(polled.text) == ["results"]
    assert polled.headers[header] == "/results"
    assert other not in polled.headers
    assert header not in again.headers  # already the browser's address


def test_a_job_s_navigation_puts_its_page_s_address_in_the_history_with_the_next_click(
    pages_views: list[PagesMainView], pages_client: TestClient
) -> None:
    """The job ended between two requests: the click's answer brings its page."""
    pages_client.get("/")
    (main_view,) = pages_views
    release = threading.Event()
    _navigate_after_job(main_view, release)
    submit = _widget_id(main_view.router.inputs.submit.renderer)
    pages_client.post(f"/_composeui/widget/{submit}", data={"event": "click"})
    release.set()
    _wait_for_jobs(main_view)

    clicked = pages_client.post(f"/_composeui/widget/{submit}", data={"event": "click"})

    assert _shown_routes(clicked.text) == ["results"]
    assert clicked.headers["HX-Push-Url"] == "/results"


def test_a_page_loaded_at_another_address_is_at_its_own_and_the_next_answer_pushes_none(
    pages_client: TestClient,
) -> None:
    pages_client.get("/")  # the session shows the inputs
    pages_client.get("/results")  # e.g. a link to the results, opened in the same browser

    polled = pages_client.get("/_composeui/jobs")

    assert "HX-Push-Url" not in polled.headers


def test_with_a_session_per_tab_the_pages_addresses_name_the_tab_s_session() -> None:
    """A reload, or Back and Forward, at a page's address comes back to the tab's session."""
    views: list[PagesMainView] = []

    class PagesApp(WebApplication[PagesMainView]):
        @override
        def setup_session(self, main_view: PagesMainView) -> None:
            views.append(main_view)

    app = PagesApp(build_main_view=PagesMainView, settings=WebSettings(session_per_tab=True))
    with _Browser(app.create_starlette_app()) as client:
        home, tab = _open_tab(client)
        (main_view,) = views
        results = _widget_id(main_view.router.results.action.renderer)
        response = client.post(
            f"/_composeui/widget/{results}", data={"event": "triggered"}, headers={TAB_HEADER: tab}
        )
        pushed = response.headers["HX-Push-Url"]
        main_view.router.navigate("inputs")  # e.g. the user went on, then back
        back = client.get(pushed)
        assert views == [main_view]  # no new session
        # e.g. a link to the page, opened in a new tab
        linked, linked_tab = _open_tab(client, "/results")

    assert home.endswith(f"/inputs?{TAB_QUERY}={tab}")
    assert pushed == f"/results?{TAB_QUERY}={tab}"
    assert str(back.url).endswith(pushed)
    assert main_view.router.current_route == "results"
    assert linked_tab != tab
    assert linked.endswith(f"/results?{TAB_QUERY}={linked_tab}")
    assert views[1].router.current_route == "results"


@pytest.fixture
def sidebar() -> Iterator[tuple[TestClient, SidebarMainView]]:
    """Serve an app with a sidebar beside its pages; yield a client and its main view."""
    views: list[SidebarMainView] = []

    class SidebarApp(WebApplication[SidebarMainView]):
        @override
        def setup_session(self, main_view: SidebarMainView) -> None:
            views.append(main_view)

    app = SidebarApp(build_main_view=SidebarMainView)
    with _Browser(app.create_starlette_app()) as client:
        client.get("/")
        (view,) = views
        yield client, view


def test_a_sidebar_is_a_drawer_beside_the_pages_whatever_the_page(
    sidebar: tuple[TestClient, SidebarMainView],
) -> None:
    client, view = sidebar
    aside_id = _widget_id(view.sidebar.renderer)
    router_id = _widget_id(view.router.renderer)
    for path in ("/", "/results"):
        page = client.get(path).text
        aside = _element(page, aside_id)
        assert aside.tag == "aside"
        assert aside.attributes["aria-label"] == "New record"
        assert "New record" in aside.text
        assert _widget_id(view.sidebar.create.renderer) in page
        # not one of the pages: shown whatever the page
        pages = _element(page, router_id).descendants
        assert all(attributes.get("id") != aside_id for _, attributes in pages)
        # the drawer's checkbox, which the header's button and the backdrop toggle
        toggle = _element(page, f"{aside_id}-toggle").attributes
        drawer = _element(page, str(toggle["data-sidebar-toggle"])).attributes
        assert (drawer["type"], toggle["aria-controls"]) == ("checkbox", aside_id)
        assert f'<label for="{drawer["id"]}" class="drawer-overlay"' in page

    def rename() -> None:
        view.sidebar.title = "<Add>"
        view.sidebar.toggle_text = "<Panel>"

    view.sidebar.create.clicked.connect(rename)
    create = view.sidebar.create.renderer
    assert isinstance(create, WebRenderer)
    fragments = handle_event(create, "click", {})
    # the button swaps along with the sidebar, its text escaped as the title is
    assert "<Add>" in _swapped(fragments, aside_id).text
    assert _swapped(fragments, f"{aside_id}-toggle").attributes["aria-label"] == "<Panel>"


def test_a_sidebar_is_retracted_by_its_button_never_swapped_back(
    sidebar: tuple[TestClient, SidebarMainView],
) -> None:
    client, view = sidebar
    renderer = view.sidebar.renderer
    assert isinstance(renderer, WebRenderer)
    aside_id = renderer.widget_id
    toggles: list[bool] = []
    view.sidebar.toggled.connect(toggles.append)
    toggle = _element(client.get("/").text, f"{aside_id}-toggle").attributes
    assert (toggle["hx-post"], toggle["aria-expanded"]) == (
        f"/_composeui/widget/{aside_id}",
        "true",
    )

    fragments = handle_event(renderer, "toggle", {"expanded": "false"})
    assert (view.sidebar.is_expanded, toggles) == (False, [False])
    assert aside_id not in fragments  # the browser retracted it already
    handle_event(renderer, "toggle", {"expanded": "false"})
    assert toggles == [False]
    # a page of the session shows it retracted
    page = client.get("/").text
    assert "data-retracted" in _element(page, aside_id).attributes
    assert _element(page, f"{aside_id}-toggle").attributes["aria-expanded"] == "false"


def test_a_badge_swaps_its_page_s_entry_alone_and_a_section_the_whole_sidebar() -> None:
    views: list[SideListMainView] = []

    class SideListApp(WebApplication[SideListMainView]):
        @override
        def setup_session(self, main_view: SideListMainView) -> None:
            views.append(main_view)

    app = SideListApp(build_main_view=SideListMainView)
    with _Browser(app.create_starlette_app()) as client:
        page = client.get("/").text
        (view,) = views
        aside_id = _widget_id(view.sidebar.renderer)
        entry_id = _widget_id(view.router.results.action.renderer)
        assert _contains(_element(page, aside_id), entry_id)
        create = view.sidebar.create.renderer
        assert isinstance(create, WebRenderer)

        view.sidebar.create.clicked.connect(lambda: setattr(view.router.results, "badge", "3"))
        fragments = handle_event(create, "click", {})
        # not the sidebar, whose form the user may be typing in
        assert aside_id not in fragments
        assert _swapped(fragments, entry_id).text == "Results3"

        view.sidebar.create.clicked.connect(
            lambda: setattr(view.router.results, "section", "Study")
        )
        fragments = handle_event(create, "click", {})
        # one heading now, over both pages
        assert "Analysis" not in _swapped(fragments, aside_id).text


def test_disabling_a_router_disables_its_pages_but_not_their_links(
    notes: tuple[TestClient, _NoteMainView],
) -> None:
    client, main_view = notes
    submit_id = _disable_on_submit(main_view, main_view.pages)
    body = client.post(f"/_composeui/widget/{submit_id}", data={"event": "click"}).text

    router = _swapped(body, _widget_id(main_view.pages.renderer))
    (submit,) = [
        attributes for _, attributes in router.descendants if attributes.get("id") == submit_id
    ]
    assert "disabled" in submit
    assert (
        client.post(f"/_composeui/widget/{submit_id}", data={"event": "click"}).status_code == 400
    )
    # as Qt's toolbar, apart from the stack of pages: the pages can still be switched
    page = client.get("/").text
    for routed in (main_view.pages.first, main_view.pages.note):
        link = _element(page, _widget_id(routed.action.renderer))
        assert "aria-disabled" not in link.attributes
        assert "hx-post" in link.attributes


def test_the_tab_and_the_header_show_the_app_s_icon_composeui_s_by_default(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    page = client.get("/").text

    match = re.search(r'<link rel="icon" href="([^"]+)" />', page)
    assert match is not None
    icon = client.get(match[1])
    assert icon.status_code == 200
    app_icon = HelloMainView.app_icon
    assert app_icon is not None
    assert icon.content == app_icon.read_bytes()
    # ComposeUI's in the header: its mark in the text's color, which follows the Theme menu
    mark = _element(page, "cui-brand").descendants
    assert ("svg", "currentColor") in [(tag, attributes.get("fill")) for tag, attributes in mark]
    assert all(tag != "img" for tag, _attributes in mark)

    # the app's own icon, as an image
    own = tmp_path / "own.svg"
    own.write_text('<svg xmlns="http://www.w3.org/2000/svg"/>', encoding="utf-8")
    monkeypatch.setattr(HelloMainView, "app_icon", own)
    main_view = HelloMainView()
    main_view.render(RendererType.WEB)
    assert isinstance(main_view.renderer, WebMainRenderer)
    page = main_view.renderer.page_html()
    match = re.search(r'<link rel="icon" href="([^"]+)" />', page)
    assert match is not None
    assert ("img", match[1]) in [
        (tag, attributes.get("src")) for tag, attributes in _element(page, "cui-brand").descendants
    ]

    # without one, no icon in the tab, and a badge of the title's initial in the header
    monkeypatch.setattr(HelloMainView, "app_icon", None)
    main_view = HelloMainView()
    main_view.render(RendererType.WEB)
    assert isinstance(main_view.renderer, WebMainRenderer)
    page = main_view.renderer.page_html()
    assert 'rel="icon"' not in page
    brand = _element(page, "cui-brand")
    assert all(tag != "img" for tag, _attributes in brand.descendants)
    assert brand.text.startswith(main_view.title[0].upper())


@define_view
class _LonePageMainView(MainView):
    app_title = "Lone page"
    extension = ".lone"
    #: outside a router: no toolbar shows its entry
    page: InputsPage = Factory(InputsPage)


def test_a_page_outside_a_router_swaps_nothing_for_its_entry() -> None:
    main_view = _LonePageMainView()
    main_view.render(RendererType.WEB)
    assert isinstance(main_view.renderer, WebMainRenderer)
    page = main_view.renderer.page_html()
    action = main_view.page.action.renderer
    assert isinstance(action, WebActionRenderer)
    assert action.widget_id not in page
    new = main_view.file_menu.new.renderer
    assert isinstance(new, WebActionRenderer)
    assert new.widget_id in page

    with collect_dirty() as dirty:
        main_view.page.title = "Entrées"
        main_view.file_menu.new.text = "Nouveau"

    assert list(dirty) == [new.widget_id]


def test_a_header_button_shows_its_own_icon_and_a_disabled_page_tab_no_link(
    tmp_path: Path,
) -> None:
    icon = tmp_path / "save.svg"
    icon.write_text('<svg xmlns="http://www.w3.org/2000/svg"/>')
    view = PagesMainView()
    view.file_menu.save.icon = str(icon)
    page = view.router.pages[1]
    page.action.is_enabled = False
    view.render(RendererType.WEB)
    assert isinstance(view.renderer, WebMainRenderer)

    html = view.renderer.page_html()

    save = _element(html, _widget_id(view.file_menu.save.renderer))
    # its own icon, drawn in the text's color, rather than the built-in one
    assert any(
        "/_composeui/icon/" in (attributes.get("style") or "") for _, attributes in save.descendants
    )
    tab = _element(html, _widget_id(page.action.renderer))
    assert (tab.tag, tab.attributes.get("aria-disabled"), "href" in tab.attributes) == (
        "a",
        "true",
        False,
    )


def test_a_disabled_page_s_entry_of_a_side_list_has_no_link() -> None:
    views: list[SideListMainView] = []

    class SideListApp(WebApplication[SideListMainView]):
        @override
        def setup_session(self, main_view: SideListMainView) -> None:
            main_view.router.results.action.is_enabled = False
            views.append(main_view)

    app = SideListApp(build_main_view=SideListMainView)
    with _Browser(app.create_starlette_app()) as client:
        page = client.get("/").text
        (view,) = views

        entry = _element(page, _widget_id(view.router.results.action.renderer))

    (link,) = [attributes for tag, attributes in entry.descendants if tag == "a"]
    assert (link.get("aria-disabled"), "href" in link, "hx-post" in link) == ("true", False, False)


@pytest.fixture
def links() -> Iterator[tuple[TestClient, LinksMainView]]:
    """Serve the runs and a page per run; yield a client on the runs, and its main view."""
    views: list[LinksMainView] = []

    class LinksApp(WebApplication[LinksMainView]):
        @override
        def setup_session(self, main_view: LinksMainView) -> None:
            views.append(main_view)

    with _Browser(LinksApp(build_main_view=LinksMainView).create_starlette_app()) as client:
        client.get("/runs")
        (view,) = views
        yield client, view


def test_an_address_s_query_says_what_its_page_shows_and_a_tab_s_address_keeps_it() -> None:
    views: list[LinksMainView] = []

    class LinksApp(WebApplication[LinksMainView]):
        @override
        def setup_session(self, main_view: LinksMainView) -> None:
            views.append(main_view)

    app = LinksApp(build_main_view=LinksMainView, settings=WebSettings(session_per_tab=True))
    with _Browser(app.create_starlette_app()) as client:
        # e.g. a link opened in a new tab
        landed, tab = _open_tab(client, "/run?run=42&note=a%26b")

    (main_view,) = views
    assert landed.endswith(f"/run?run=42&note=a%26b&{TAB_QUERY}={tab}")
    assert main_view.router.current_query == {"run": "42", "note": "a&b"}  # not the tab
    assert main_view.router.run.shown.text == "Run 42"


def test_a_link_puts_its_page_s_address_with_its_query_in_the_history(
    links: tuple[TestClient, LinksMainView],
) -> None:
    client, main_view = links
    router = main_view.router

    def click(view: View, **values: str) -> httpx.Response:
        response: httpx.Response = client.post(
            f"/_composeui/widget/{_widget_id(view.renderer)}", data={"event": "click", **values}
        )
        return response

    response = click(router.runs.latest, text="Run 42", address="/run?run=42")
    assert response.headers["HX-Push-Url"] == "/run?run=42"
    # the same page, another query: another address
    response = click(router.run.next_run, text="Next run", address="/run?run=43")
    assert response.headers["HX-Push-Url"] == "/run?run=43"
    response = click(router.run.crumbs, index="0", text="Runs", address="/runs")
    assert response.headers["HX-Push-Url"] == "/runs"
    table = router.runs.runs
    response = client.post(
        f"/_composeui/widget/{_widget_id(table.renderer)}",
        data={
            "event": "click_cell",
            "row": "1",
            "column": "1",
            "cells": _cells(table.renderer, 1),
            "address": "/run?run=8",
        },
    )
    assert response.headers["HX-Push-Url"] == "/run?run=8"


def test_a_link_is_a_link_to_its_page_s_address_unless_it_can_t_be_followed(
    links: tuple[TestClient, LinksMainView],
) -> None:
    client, main_view = links
    runs = main_view.router.runs
    link_id, table_id = _widget_id(runs.latest.renderer), _widget_id(runs.runs.renderer)

    runs.latest.query = {"file": 'a b&"c'}
    page = client.get("/runs").text
    link = _element(page, link_id)
    assert (link.tag, link.attributes["href"]) == ("a", "/run?file=a+b%26%22c")
    # a plain click posts it (`page.js`), a click with Ctrl opens its address
    assert link.attributes["hx-trigger"] == "cui-follow"
    assert "data-cui-link" in link.attributes
    cell = _element(page, f"{table_id}-cell-1-1")
    assert (cell.tag, cell.attributes["href"]) == ("a", "/run?run=8")
    toolbar = _element(page, _widget_id(main_view.router.run.action.renderer))
    assert (toolbar.attributes["href"], toolbar.attributes["hx-trigger"]) == ("/run", "cui-follow")

    # without a route, or disabled: a button, which has no address to open
    runs.latest.route = ""
    assert _element(client.get("/runs").text, link_id).tag == "button"
    runs.latest.route = "run"
    runs.latest.is_enabled = False
    runs.runs.cell_styles = {(1, 1): CellStyle(is_enabled=False)}
    page = client.get("/runs").text
    assert ("href" in _element(page, link_id).attributes) is False
    assert _element(page, f"{table_id}-cell-1-1").tag == "button"
    refused = client.post(f"/_composeui/widget/{link_id}", data={"event": "click"})
    assert refused.status_code == 400
    assert main_view.router.current_route == "runs"


def test_a_link_or_a_link_cell_a_stale_page_shows_shows_no_page_but_itself_as_it_now_is(
    links: tuple[TestClient, LinksMainView],
) -> None:
    client, main_view = links
    runs = main_view.router.runs
    link_id, table_id = _widget_id(runs.latest.renderer), _widget_id(runs.runs.renderer)
    shown = _cells(runs.runs.renderer, 1)
    # e.g. by a job, after the page showed Run 42 and the results of 8 linking to its run
    runs.latest.query = {"run": "41"}
    runs.runs.cell_widgets = {1: CellWidget.link("run", {"run": 0, "from": 1})}

    response = client.post(
        f"/_composeui/widget/{link_id}",
        data={"event": "click", "text": "Run 42", "address": "/run?run=42"},
    )
    assert main_view.router.current_route == "runs"
    assert _swapped(response.text, link_id).attributes["href"] == "/run?run=41"
    response = client.post(
        f"/_composeui/widget/{table_id}",
        data={
            "event": "click_cell",
            "row": "1",
            "column": "1",
            "cells": shown,  # the same row, now linking elsewhere
            "address": "/run?run=8",
        },
    )
    assert main_view.router.current_route == "runs"
    _swapped(response.text, table_id)  # the table as it now is
    cell = _element(response.text, f"{table_id}-cell-1-1")
    assert cell.attributes["href"] == "/run?run=8&from=Results+of+8"


def test_a_link_cell_s_address_follows_its_table_s_query_when_only_records_change(
    links: tuple[TestClient, LinksMainView],
) -> None:
    client, main_view = links
    files = main_view.router.runs.files
    cell_id = f"{_widget_id(files.renderer)}-cell-0-1"
    page = client.get("/runs").text
    assert _element(page, cell_id).attributes["href"] == "/run?study=12&run=7&file=resu.rmed"

    # e.g. by a job: the same file in another run, whose row shows the same cells
    with collect_dirty() as dirty:
        files.records = [RunFile("resu.rmed", "8")]
    # the next answer swaps its rows, though their cells are the same
    swapped = render_dirty(dirty)
    assert _element(swapped, cell_id).attributes["href"] == "/run?study=12&run=8&file=resu.rmed"


@define_view
class _ChecksPage(PageView):
    route = "checks"
    page_title = "Checks"

    #: a box, a choice, a link to the page of the row's box and choice, and a file
    runs: TableView = child(
        TableView,
        headers=["Keep", "Role", "Run", "Data"],
        rows=[["False", "Input", "Run 7", ""]],
        editable_columns=[0, 1, 3],
        cell_widgets={
            0: CellWidget.check_box(),
            1: CellWidget.combobox(["Input", "Output"]),
            2: CellWidget.link("checks", {"keep": 0, "role": 1}),
            3: CellWidget.file_path(),
        },
    )


@define_view
class _ChecksRouter(Router):
    checks: _ChecksPage = child(_ChecksPage)


@define_view
class _ChecksMainView(MainView):
    router: _ChecksRouter = child(_ChecksRouter)


def _posted_values(markup: str, element_id: str) -> dict[str, str]:
    """Get what an element of `markup` posts: its `hx-vals`, as the page holds them."""
    values = _element(markup, element_id).attributes["hx-vals"]
    assert values is not None
    return {key: str(value) for key, value in json.loads(values).items()}


@pytest.mark.parametrize(
    ("event", "value", "row"),
    [
        ("check", {"checked": "on"}, ["True", "Input", "Run 7", ""]),
        ("pick", {"text": "Output"}, ["False", "Output", "Run 7", ""]),
    ],
)
def test_a_row_s_widgets_take_the_next_click_after_a_check_or_a_choice_in_it(
    event: str, value: dict[str, str], row: list[str]
) -> None:
    views: list[_ChecksMainView] = []

    class ChecksApp(WebApplication[_ChecksMainView]):
        @override
        def setup_session(self, main_view: _ChecksMainView) -> None:
            views.append(main_view)

    with _Browser(ChecksApp(build_main_view=_ChecksMainView).create_starlette_app()) as client:
        page = client.get("/checks").text
        (main_view,) = views
        table = main_view.router.checks.runs
        table_id = _widget_id(table.renderer)
        column = "0" if event == "check" else "1"
        values = _posted_values(page, f"{table_id}-cell-0-{column}")
        answer = client.post(
            f"/_composeui/widget/{table_id}", data={**values, "event": event, **value}
        ).text
        assert table.rows == [row]

        # the row as the answer leaves it: the link's new address, and a file its hidden input
        # uploads with the row's new cells
        address = f"/checks?keep={row[0]}&role={row[1]}"
        assert _element(answer, f"{table_id}-cell-0-2").attributes["href"] == address
        (file_values,) = [
            attributes["hx-vals"]
            for tag, attributes in _element(answer, f"{table_id}-row-0").descendants
            if tag == "input" and attributes.get("type") == "file"
        ]
        assert file_values is not None
        response = client.post(
            f"/_composeui/widget/{table_id}/file",
            data=json.loads(file_values),
            files={"file": ("flows.csv", b"1,2", "text/csv")},
        )
        assert response.status_code == 200
        assert table.rows[0][3].endswith("flows.csv")
        response = client.post(
            f"/_composeui/widget/{table_id}",
            data=_posted_values(response.text, f"{table_id}-cell-0-2"),
        )
        assert response.headers["HX-Push-Url"] == address
        assert main_view.router.current_query == {"keep": row[0], "role": row[1]}


def test_a_crumb_a_stale_page_shows_shows_no_page_but_the_crumbs_as_they_now_are(
    links: tuple[TestClient, LinksMainView],
) -> None:
    client, main_view = links
    page = client.get("/run?run=42").text
    crumbs = main_view.router.run.crumbs
    crumbs_id = _widget_id(crumbs.renderer)
    trail = _element(page, crumbs_id)
    assert (trail.tag, trail.attributes["aria-label"]) == ("nav", "Breadcrumb")
    shown = [attributes for tag, attributes in trail.descendants if tag == "span"]
    assert [attributes.get("aria-current") for attributes in shown] == ["page"]

    crumbs.crumbs = (Crumb("Study", route="runs"), Crumb("Run 42"))  # e.g. by a job
    # the old first crumb, the page shown, no crumb
    for index in ("0", "1", "x", "\u00b2", "9" * 5000):
        response = client.post(
            f"/_composeui/widget/{crumbs_id}",
            data={"event": "click", "index": index, "text": "Runs", "address": "/runs"},
        )
        assert main_view.router.current_route == "run"
        assert "Study" in _swapped(response.text, crumbs_id).text

    # without a route, or disabled: a button, which has no address to open
    crumbs.crumbs = (Crumb("Home"), Crumb("Run 42"))
    assert [tag for tag, _ in _element(client.get("/run?run=42").text, crumbs_id).descendants] == [
        "ul",
        "li",
        "button",
        "li",
        "span",
    ]
    crumbs.crumbs = (Crumb("Runs", route="runs"), Crumb("Run 42"))
    crumbs.is_enabled = False
    trail = _element(client.get("/run?run=42").text, crumbs_id)
    assert [(tag, "disabled" in attributes) for tag, attributes in trail.descendants][2] == (
        "button",
        True,
    )


@define_view
class _ButtonMainView(MainView):
    button: ButtonView = Factory(ButtonView)


def _labels_main_view(size: int) -> type[_ButtonMainView]:
    """Get a main view without a router, with its button and `size` labels as its children."""
    fields = {f"label_{index}": Factory(LabelView) for index in range(size)}
    return define_view(
        type(
            f"Labels{size}MainView",
            (_ButtonMainView,),
            {
                "__module__": __name__,
                "__annotations__": dict.fromkeys(fields, "LabelView"),
                **fields,
            },
        )
    )


def test_an_event_s_work_doesn_t_grow_with_the_main_view_s_children() -> None:
    def make_clicks(size: int) -> Callable[[], object]:
        main_view = _labels_main_view(size)()
        session = WebSession(main_view)
        button_id = _widget_id(main_view.button.renderer)

        def clicks() -> None:
            # several clicks: a time long enough to measure
            for _ in range(20):
                answer = session.handle_event(button_id, "click", {})
                assert answer is not None
                assert (answer.body, answer.moved) == ("", None)

        return clicks

    # each event searching the children for the router grows with them
    assert growth(make_clicks, 1000, factor=16) < 6


@pytest.mark.parametrize(
    ("address", "expected"),
    [
        ("/results/charts/flow?run=1", ["results", "charts", "flow"]),
        ("/results/charts", ["results", "charts", "pressure"]),
        ("/results/charts/flow/?run=1", ["results", "charts", "flow"]),  # as without its last "/"
        ("/results/nope", None),
        ("/results/charts/flow/nope", None),
        ("/charts", None),
        # a redirect to "//example.com" would send the user to another site
        ("/%2Fexample.com/", None),
        ("/results//charts", None),
    ],
)
def test_a_page_inside_a_page_has_its_address(address: str, expected: list[str] | None) -> None:
    app = WebApplication(build_main_view=functools.partial(inner_pages_view, ResultPages))
    with _Browser(app.create_starlette_app()) as browser:
        response = browser.get(address)
    if expected is None:
        assert response.status_code == 404
        return
    assert _shown_routes(response.text) == expected
    assert str(response.url).endswith(address.replace("/?", "?"))


def test_an_address_of_no_page_keeps_no_session() -> None:
    app = WebApplication(build_main_view=PagesMainView, settings=WebSettings(max_sessions=1))
    with _Browser(app.create_starlette_app()) as browser:
        for address in ("/nope", "/api/v1/users"):  # e.g. a scan of the server
            answer = browser.get(address)
            assert answer.status_code == 404
            # nor names it, in place of the session that a page loaded meanwhile got
            assert SESSION_KEY not in _cookie_data(browser.cookies["session"])
            browser.cookies.clear()  # another client: the server has room for one session
        assert _shown_routes(browser.get("/results").text) == ["results"]


def _inner_session(
    pages: type[Router], *, kept_pages: int | None = None
) -> tuple[WebSession, InnerPagesMainView]:
    main_view = inner_pages_view(pages)
    return WebSession(main_view, kept_pages=kept_pages), main_view


def _bars_of(main_view: InnerPagesMainView) -> str:
    renderer = main_view.router.renderer
    assert isinstance(renderer, WebRouterRenderer)
    assert renderer.bars is not None
    return renderer.bars.widget_id


def _path_of(answer: Answer | None) -> str | None:
    assert answer is not None
    return None if answer.moved is None else answer.moved.path


def test_an_entry_below_the_header_puts_its_address_in_the_history_and_links_to_it() -> None:
    session, main_view = _inner_session(PlainResultPages)
    inner = main_view.router.results.pages
    assert session.open_route("results/charts", {"run": "1"})
    page = session.page_html()
    entry_id = _widget_id(inner.pages[0].action.renderer)
    assert _element(page, entry_id).attributes["href"] == "/results/tables?run=1"

    answer = session.handle_event(entry_id, "triggered", {})
    assert _path_of(answer) == "/results/tables?run=1"
    assert answer is not None
    rows = _swapped(answer.body, _bars_of(main_view))
    current = [
        attributes["href"] for _, attributes in rows.descendants if "aria-current" in attributes
    ]
    assert current == ["/results/tables?run=1"]
    session.close()


def test_a_badge_below_the_header_swaps_its_rows_and_not_the_page() -> None:
    session, main_view = _inner_session(ResultPages)
    _show_pages(session, "results/charts")
    inner = main_view.router.results.pages
    with session.lock, collect_dirty() as dirty:
        inner.pages[0].badge = "3"
    assert list(dirty) == [_bars_of(main_view)]
    with session.lock, collect_dirty() as dirty:
        main_view.router.results.title = "Runs"  # in the header, and first in the breadcrumb
    header_entry = _widget_id(main_view.router.results.action.renderer)
    assert set(dirty) == {_bars_of(main_view), header_entry}
    with session.lock, collect_dirty() as dirty:
        main_view.router.home.badge = "2"  # a page that the breadcrumb doesn't name
    assert list(dirty) == [_widget_id(main_view.router.home.action.renderer)]
    session.close()


def test_a_row_below_the_header_is_named_after_the_page_that_holds_it() -> None:
    session, main_view = _inner_session(ToolbarResultPages)
    _show_pages(session, "results/tables")
    with session.lock, collect_dirty() as dirty:
        main_view.router.results.title = "Runs"
    bars = _bars_of(main_view)
    assert bars in dirty
    row = _element(session.page_html(), bars).descendants
    assert [attributes["aria-label"] for tag, attributes in row if tag == "nav"] == ["Runs"]
    session.close()


def test_an_entry_of_a_page_no_longer_shown_is_refused() -> None:
    session, main_view = _inner_session(ToolbarResultPages)
    _show_pages(session, "results/charts", "home")
    inner = main_view.router.results.pages
    entry_id = _widget_id(inner.pages[0].action.renderer)
    with pytest.raises(UnsupportedEventError):  # e.g. posted by another tab, left on the page
        session.handle_event(entry_id, "triggered", {})
    assert main_view.router.current_path == "home"
    session.close()


def test_the_breadcrumb_links_its_first_title_to_its_page_and_marks_the_page_shown() -> None:
    session, main_view = _inner_session(ResultPages)
    assert session.open_route("results/charts", {"run": "1"})
    trail = _element(session.page_html(), _bars_of(main_view)).descendants
    links = [attributes["href"] for tag, attributes in trail if tag == "a"]
    # a link that a new tab opens on the same run
    assert links[0] == "/results?run=1"
    current = [tag for tag, attributes in trail if attributes.get("aria-current") == "page"]
    assert "span" in current  # the last title, not only the entries of the lists
    session.close()


def test_a_title_of_a_stale_breadcrumb_shows_the_breadcrumb_as_it_is() -> None:
    session, main_view = _inner_session(ResultPages)
    _show_pages(session, "results/charts")
    bars = _bars_of(main_view)
    for path in ("results/tables", "../x", ""):
        answer = session.handle_event(bars, "show", {"path": path})
        assert answer is not None
        assert _path_of(answer) is None
        assert _find(answer.body, bars) is not None
    with pytest.raises(UnsupportedEventError):
        session.handle_event(bars, "triggered", {})
    assert main_view.router.current_path == "results/charts/pressure"
    session.close()


def test_the_entries_of_a_page_freed_work_again_once_it_shows_again() -> None:
    session, main_view = _inner_session(ToolbarResultPages, kept_pages=1)
    inner = main_view.router.results.pages
    assert isinstance(inner, ResultPages)
    last = inner.charts.pages
    assert isinstance(last, ChartPages)
    _show_pages(session, "results/charts")
    entry_id = _widget_id(last.flow.action.renderer)
    _show_pages(session, "home")
    session.page_html()
    assert last.flow.action.renderer is None
    assert entry_id not in session.renderers

    page = _show_pages(session, "results/charts")
    assert _element(page, entry_id).attributes["href"] == "/results/charts/flow"
    assert _path_of(session.handle_event(entry_id, "triggered", {})) == "/results/charts/flow"
    session.close()


@define_view
class _NoEntriesPages(PagesRouter):
    navigation = PageNavigation.NONE


@define_view
class _NoEntriesMainView(MainView):
    app_title = "No entries"
    extension = ".none"

    router: _NoEntriesPages = child(_NoEntriesPages)


def test_a_router_without_navigation_shows_its_pages_and_no_entry() -> None:
    main_view = _NoEntriesMainView()
    session = WebSession(main_view)
    page = _show_pages(session, "results")
    assert _shown_routes(page) == ["results"]
    assert _find(page, _widget_id(main_view.router.results.action.renderer)) is None
    session.close()
