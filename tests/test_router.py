"""Tests for pages and their router, in core: navigation and saved state."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from attrs import Factory
from typing_extensions import override

from composeui.core._views.navigation import NavigationHistory
from composeui.core.application import _add_reference_to_signals
from composeui.core.view import (
    CONVERTER,
    CellWidget,
    Column,
    Crumb,
    LinkView,
    MainView,
    PageNavigation,
    PageView,
    Router,
    define_view,
)
from tests.links import LinksMainView, RunFile, RunFilesTable
from tests.pages import InputsPage, PagesMainView, PagesRouter
from tests.sidebar import SideListMainView

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


def _checked_routes(router: Router) -> list[str]:
    return [page.route for page in router.pages if page.action.is_checked]


def test_triggering_a_page_action_shows_its_page() -> None:
    router = PagesRouter()
    shown: list[str] = []
    router.route_changed.connect(shown.append)
    assert router.current_route == "inputs"
    assert _checked_routes(router) == ["inputs"]

    router.results.action.triggered.emit()
    assert router.current_route == "results"
    assert router.current_page is router.results
    assert _checked_routes(router) == ["results"]
    # the shown page's action again: still shown and checked, and not a change
    router.results.action.triggered.emit()
    assert _checked_routes(router) == ["results"]
    assert shown == ["results"]


def test_navigating_to_an_unknown_route_is_rejected() -> None:
    router = PagesRouter()
    with pytest.raises(ValueError, match="'settings'"):
        router.navigate("settings")
    assert router.current_route == "inputs"


@define_view
class _UnroutedPage(PageView):
    pass


@define_view
class _UnroutedRouter(Router):
    unrouted: _UnroutedPage = Factory(_UnroutedPage)


@define_view
class _SlashedPage(PageView):
    route = "a/b"


@define_view
class _SlashedRouter(Router):
    slashed: _SlashedPage = Factory(_SlashedPage)


@define_view
class _TwiceRouter(Router):
    first: InputsPage = Factory(InputsPage)
    second: InputsPage = Factory(InputsPage)


@pytest.mark.parametrize(
    ("router_type", "message"),
    [
        (_UnroutedRouter, "route is ''"),
        (_SlashedRouter, "route is 'a/b'"),
        (_TwiceRouter, "Two pages"),
    ],
)
def test_a_router_rejects_a_missing_invalid_or_repeated_route(
    router_type: type[Router], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        router_type()


def test_the_shown_page_is_never_saved_loaded_or_reset(tmp_path: Path) -> None:
    main_view = PagesMainView()
    main_view.router.inputs.name.text = "pipe"
    main_view.router.navigate("results", {"run": "42"})
    filepath = tmp_path / "study.pages"
    main_view.save_state(filepath)
    assert "current_route" not in filepath.read_text()
    assert "current_query" not in filepath.read_text()

    main_view.reset_state()
    assert main_view.router.inputs.name.text == ""
    assert main_view.router.current_route == "results"
    assert main_view.router.current_query == {"run": "42"}
    assert _checked_routes(main_view.router) == ["results"]

    other = PagesMainView()
    other.load_state(filepath)
    assert other.router.inputs.name.text == "pipe"
    assert other.router.current_route == "inputs"
    assert _checked_routes(other.router) == ["inputs"]
    assert "action" not in CONVERTER.unstructure(other)["router"]["inputs"]


def test_a_query_says_what_a_page_shows_and_a_new_query_alone_is_a_change() -> None:
    router = PagesRouter()
    shown: list[tuple[str, dict[str, str]]] = []
    router.route_changed.connect(lambda route: shown.append((route, dict(router.current_query))))

    router.navigate("results", {"run": "42"})
    router.navigate("results", {"run": "42"})  # as it is: not a change
    router.navigate("results", {"run": "7"})
    router.results.action.triggered.emit()  # the page's own entry: the page alone
    assert shown == [
        ("results", {"run": "42"}),
        ("results", {"run": "7"}),
        ("results", {}),
    ]


def _page(router: Router) -> tuple[str, dict[str, str]]:
    return (router.current_route, router.current_query)


def test_back_and_forward_show_the_pages_shown_before_with_their_queries() -> None:
    router = PagesRouter()
    history = NavigationHistory(router)
    changes: list[str] = []
    router.route_changed.connect(changes.append)
    history.back()  # on the first page: nothing before it
    assert (_page(router), changes) == (("inputs", {}), [])

    router.navigate("results", {"run": "1"})
    router.navigate("results", {"run": "2"})
    router.inputs.action.triggered.emit()
    history.back()
    # navigated: the page reads its query again, and the app hears of it
    assert (_page(router), changes[-1]) == (("results", {"run": "2"}), "results")
    history.back()
    assert _page(router) == ("results", {"run": "1"})
    history.forward()
    assert _page(router) == ("results", {"run": "2"})
    history.forward()
    history.forward()  # on the last page shown: nothing ahead
    assert _page(router) == ("inputs", {})

    history.back()
    history.back()
    router.navigate("results", {"run": "3"})  # a page of its own: none left ahead
    history.forward()
    assert _page(router) == ("results", {"run": "3"})
    history.back()
    assert _page(router) == ("results", {"run": "1"})
    history.back()
    history.back()
    assert _page(router) == ("inputs", {})


def test_back_reaches_the_last_fifty_pages_shown() -> None:
    router = PagesRouter()
    history = NavigationHistory(router)
    for run in range(60):
        router.navigate("results", {"run": str(run)})
    for _ in range(60):
        history.back()
    assert _page(router) == ("results", {"run": "9"})


@pytest.mark.parametrize("is_heard_first", [True, False])
def test_back_holds_the_page_where_a_redirecting_page_sent_the_user(
    *, is_heard_first: bool
) -> None:
    router = PagesRouter()
    deleted = {"x"}

    def redirect(route: str) -> None:
        run = router.current_query.get("run")
        if route == "results" and run in deleted:
            router.navigate("inputs", {"missing": run})

    # the app hears of the change before or after the history does
    if is_heard_first:
        router.route_changed.connect(redirect)
    history = NavigationHistory(router)
    if not is_heard_first:
        router.route_changed.connect(redirect)
    router.navigate("results", {"run": "x"})
    router.navigate("results", {"run": "1"})
    router.navigate("results", {"run": "2"})
    deleted.add("1")
    history.back()
    assert _page(router) == ("inputs", {"missing": "1"})
    # the redirect took the place of the run, rather than send Back to it again
    history.back()
    assert _page(router) == ("inputs", {"missing": "x"})
    history.back()
    history.back()
    assert _page(router) == ("inputs", {})
    history.forward()
    history.forward()
    assert _page(router) == ("inputs", {"missing": "1"})
    history.forward()
    assert _page(router) == ("results", {"run": "2"})


def test_back_skips_the_pages_that_callbacks_sent_the_user_through() -> None:
    router = PagesRouter()
    history = NavigationHistory(router)

    def leave_an_old_run(route: str) -> None:
        if route == "results" and router.current_query == {"run": "old"}:
            router.navigate("inputs", {"from": "old"})

    def note_results(route: str) -> None:
        # called once the first callback's navigation has ended, with the route of the results
        if route == "results":
            router.navigate("inputs", {"note": "seen"})

    router.route_changed.connect(leave_an_old_run)
    router.route_changed.connect(note_results)
    router.navigate("results", {"run": "old"})
    assert _page(router) == ("inputs", {"note": "seen"})
    history.back()
    assert _page(router) == ("inputs", {})


def test_a_navigation_with_replace_takes_the_place_of_the_page_shown() -> None:
    router = PagesRouter()
    router.navigate("inputs", {"name": "tube"})  # e.g. as the app starts
    history = NavigationHistory(router)
    router.navigate("inputs", replace=True)
    history.back()  # nothing before the first page shown, even replaced
    assert _page(router) == ("inputs", {})
    router.navigate("results", {"run": "1"})
    for run in ("2", "3", "4"):
        router.navigate("results", {"run": run}, replace=True)
    history.back()
    assert _page(router) == ("inputs", {})  # in one step, not through each run
    history.forward()
    assert _page(router) == ("results", {"run": "4"})

    history.back()
    router.navigate("inputs", {"name": "pipe"}, replace=True)
    history.forward()  # as a browser's: the pages ahead stay
    assert _page(router) == ("results", {"run": "4"})
    history.back()
    assert _page(router) == ("inputs", {"name": "pipe"})


@pytest.mark.parametrize(
    ("replaces", "callback_replaces"), [(False, True), (True, False), (True, True)]
)
def test_one_navigation_without_replace_in_a_row_of_them_adds_an_entry(
    *, replaces: bool, callback_replaces: bool
) -> None:
    router = PagesRouter()
    history = NavigationHistory(router)
    router.navigate("results", {"run": "0"})

    def choose_a_run(route: str) -> None:
        if route == "results" and "run" not in router.current_query:
            router.navigate("results", {"run": "1"}, replace=callback_replaces)

    router.route_changed.connect(choose_a_run)
    router.navigate("results", replace=replaces)
    assert _page(router) == ("results", {"run": "1"})
    history.back()
    before = ("inputs", {}) if replaces and callback_replaces else ("results", {"run": "0"})
    assert _page(router) == before


def test_a_navigation_that_changes_nothing_adds_no_entry() -> None:
    router = PagesRouter()
    history = NavigationHistory(router)
    # e.g. a callback that writes the query as the page reads it, already so
    router.route_changed.connect(lambda route: router.navigate(route, router.current_query))
    router.navigate("results", {"run": "1"})
    router.navigate("results", {"run": "2"}, replace=True)
    history.back()
    assert _page(router) == ("inputs", {})


def test_a_page_whose_callback_sends_the_user_back_adds_no_entry() -> None:
    router = PagesRouter()
    history = NavigationHistory(router)
    router.navigate("results", {"run": "1"})
    # e.g. a link to a run deleted since: its page sends the user back where they were
    router.route_changed.connect(
        lambda _route: (
            router.navigate("results", {"run": "1"})
            if router.current_query == {"run": "gone"}
            else None
        )
    )
    router.navigate("results", {"run": "gone"})
    assert _page(router) == ("results", {"run": "1"})
    history.back()  # in one step: the run shown stays one entry
    assert _page(router) == ("inputs", {})


def test_each_history_of_a_router_keeps_the_pages_shown() -> None:
    router = PagesRouter()
    histories = [NavigationHistory(router), NavigationHistory(router)]  # e.g. rendered again
    router.navigate("results", {"run": "1"})
    for history in histories:
        history.back()
        assert _page(router) == ("inputs", {})
        history.forward()
        assert _page(router) == ("results", {"run": "1"})


def test_a_query_never_holds_the_web_s_tab() -> None:
    router = PagesRouter()
    with pytest.raises(ValueError, match="'tab'"):
        router.navigate("results", {"tab": "1"})
    assert (router.current_route, router.current_query) == ("inputs", {})


@pytest.mark.parametrize(
    ("make", "message"),
    [
        (lambda: LinkView(route="results", query={"tab": "1"}), "'tab'"),
        (lambda: Crumb("Results", route="results", query={"tab": "1"}), "'tab'"),
        (lambda: CellWidget.link("results", {"tab": 0}), "'tab'"),
        (lambda: LinkView(route="a/b"), "route is 'a/b'"),
        (lambda: Crumb("Results", route="a b"), "route is 'a b'"),
        (lambda: CellWidget.link("results?run=1"), "route is 'results\\?run=1'"),
    ],
)
def test_a_link_refuses_an_address_no_page_has(make: Callable[[], object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        make()


def _shown(main_view: LinksMainView) -> LinksMainView:
    """Get `main_view` as an application shows it: its views know it."""
    _add_reference_to_signals(main_view, None)
    return main_view


def test_a_link_shows_its_page_with_its_query_then_reports_the_click() -> None:
    main_view = _shown(LinksMainView())
    link = main_view.router.runs.latest
    clicks: list[str] = []
    link.clicked.connect(lambda: clicks.append(main_view.router.current_route))

    link.click()
    assert (main_view.router.current_route, main_view.router.run.shown.text) == ("run", "Run 42")
    assert clicks == ["run"]  # after its page shows

    # a link without a route only reports its click
    link.route = ""
    main_view.router.navigate("runs")
    link.click()
    assert (main_view.router.current_route, clicks) == ("runs", ["run", "runs"])


def test_a_link_cell_shows_the_page_of_its_row_s_cells() -> None:
    main_view = _shown(LinksMainView())
    table = main_view.router.runs.runs
    clicks: list[tuple[int, int]] = []
    table.cell_clicked.connect(lambda row, column: clicks.append((row, column)))

    table.click_cell(1, 1)
    assert main_view.router.current_query == {"run": "8"}
    assert clicks == [(1, 1)]
    # a column the row lacks gives an empty value
    table.cell_widgets = {1: CellWidget.link("run", {"run": 5})}
    table.click_cell(0, 1)
    assert main_view.router.current_query == {"run": ""}


def test_a_link_cell_s_query_is_its_row_s_cells_unless_the_table_gives_another() -> None:
    main_view = _shown(LinksMainView())
    runs, files = main_view.router.runs.runs, main_view.router.runs.files
    assert (runs.link_query(1, 1), runs.link_query(1, 0)) == ({"run": "8"}, {})

    # from the record and the table, which no cell shows
    files.records = [RunFile("resu.rmed", "8")]
    files.click_cell(0, 1)
    assert main_view.router.current_query == {"study": "12", "run": "8", "file": "resu.rmed"}
    assert files.link_address(0, 1) == "/run?study=12&run=8&file=resu.rmed"


@define_view
class _TabFilesTable(RunFilesTable):
    @override
    def link_query(self, row: int, column: int) -> dict[str, str]:
        return {"tab": "1"}


def test_a_link_cell_s_query_can_t_name_the_web_s_tab_unless_it_has_no_route() -> None:
    table = _TabFilesTable(
        columns=[Column("name", "File", widget=CellWidget.link("run"))],
        records=[RunFile("resu.rmed", "8")],
    )
    with pytest.raises(ValueError, match=r"_TabFilesTable.link_query can't hold 'tab'"):
        table.link_address(0, 0)
    with pytest.raises(ValueError, match="can't hold 'tab'"):
        table.click_cell(0, 0)
    # a link without a route doesn't ask for a query
    table.columns = [Column("name", "File", widget=CellWidget.link())]
    assert table.link_address(0, 0) == ""
    table.click_cell(0, 0)


def test_a_breadcrumb_s_crumbs_but_the_last_show_their_pages() -> None:
    main_view = _shown(LinksMainView())
    router = main_view.router
    router.navigate("run", {"run": "42"})
    crumbs = router.run.crumbs
    clicked: list[int] = []
    crumbs.crumb_clicked.connect(clicked.append)

    crumbs.click(1)  # the page shown: not a link
    crumbs.click(2)  # no such crumb, e.g. a stale page's
    assert (router.current_route, clicked) == ("run", [])
    crumbs.click(0)
    assert (router.current_route, clicked) == ("runs", [0])
    # a crumb without a route only reports its click
    crumbs.crumbs = (Crumb("Home"), Crumb("Here"))
    crumbs.click(0)
    assert (router.current_route, clicked) == ("runs", [0, 0])


@define_view
class _NoRouterMainView(MainView):
    latest: LinkView = Factory(lambda: LinkView(text="Run 42", route="run"))


def test_a_link_needs_a_router_but_does_nothing_outside_an_app() -> None:
    LinksMainView().router.runs.latest.click()  # no application shows it: nothing to show
    main_view = _NoRouterMainView()
    _add_reference_to_signals(main_view, None)
    with pytest.raises(ValueError, match="no router"):
        main_view.latest.click()


@define_view
class _SideListRouter(PagesRouter):
    navigation = PageNavigation.SIDE_LIST


@define_view
class _NoSidebarMainView(MainView):
    router: _SideListRouter = Factory(_SideListRouter)


@pytest.mark.parametrize("name", ["title", "icon", "section", "badge"])
def test_a_page_can_t_name_a_field_like_a_property_its_entry_shows(name: str) -> None:
    namespace = {"__annotations__": {name: "str"}, name: ""}  # e.g. `section: str = ""`

    with pytest.raises(TypeError, match=f"can't name a field {name}"):
        define_view(type("ReviewPage", (PageView,), namespace))


def test_a_router_listing_its_pages_in_the_sidebar_needs_one() -> None:
    with pytest.raises(ValueError, match="has no SidebarView"):
        _NoSidebarMainView()

    SideListMainView()  # the same router beside a sidebar: no error
