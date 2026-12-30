"""The rules of the links that every backend follows: a link, a breadcrumb, a link cell."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tests.addressed import EventsMainView
from tests.innerpages import (
    EmptyPages,
    HiddenLastResultPages,
    NoResultPages,
    PlainResultPages,
    ResultPages,
    SideListInnerMainView,
    ToolbarResultPages,
    TrailResultPages,
    inner_pages_view,
)
from tests.links import LinksMainView
from tests.sidebar import SidebarMainView, SideListMainView

if TYPE_CHECKING:
    from composeui.core.view import Router
    from tests.contracts.driver import Driver


@pytest.mark.asyncio
async def test_a_link_shows_its_page_with_its_query(driver: Driver) -> None:
    main_view = LinksMainView()
    router = main_view.router
    clicks: list[str] = []
    router.runs.latest.clicked.connect(lambda: clicks.append(router.current_route))
    async with driver.open(main_view):
        await driver.click_link(router.runs.latest)
        assert (router.current_route, router.current_query) == ("run", {"run": "42"})
        assert router.run.shown.text == "Run 42"
        assert clicks == ["run"]


@pytest.mark.asyncio
async def test_a_link_sets_the_views_of_its_page_that_its_query_names(driver: Driver) -> None:
    main_view = EventsMainView()
    events = main_view.pages.events
    main_view._mark_saved()  # noqa: SLF001 (as an app does as it starts, before it shows)
    async with driver.open(main_view):
        async with driver.by_code():
            events.place.text = "Etna"
            main_view.pages.navigate("help")
        await driver.click_link(main_view.pages.help.volcanoes)
        assert main_view.pages.current_route == "events"
        # the page shows again: Textual draws its fields a moment later
        await driver.wait_until(lambda: driver.chosen(events.kind) == "Volcano")
        assert driver.shown_text(events.place) == ""  # left out of the link: its start


@pytest.mark.asyncio
async def test_a_breadcrumb_links_each_crumb_but_the_page_shown(driver: Driver) -> None:
    main_view = LinksMainView()
    router = main_view.router
    async with driver.open(main_view):
        async with driver.by_code():
            router.navigate("run", {"run": "42"})
        assert driver.crumbs(router.run.crumbs) == [("Runs", True), ("Run 42", False)]

        await driver.click_crumb(router.run.crumbs, "Runs")
        assert (router.current_route, router.current_query) == ("runs", {})


@pytest.mark.asyncio
async def test_a_side_list_groups_the_pages_under_their_sections_and_shows_the_page_clicked(
    driver: Driver,
) -> None:
    main_view = SideListMainView()
    router = main_view.router
    async with driver.open(main_view):
        assert driver.page_entries(router) == ["[Study]", "> Inputs", "[Analysis]", "Results"]

        await driver.click_page_entry(router, "Results")
        assert router.current_route == "results"
        assert driver.page_entries(router) == ["[Study]", "Inputs", "[Analysis]", "> Results"]

        async with driver.by_code():
            router.results.section = "Study"
        assert driver.page_entries(router) == ["[Study]", "Inputs", "> Results"]

        async with driver.by_code():
            router.inputs.section = ""
            router.results.section = "Analysis"
        assert driver.page_entries(router) == ["Inputs", "[Analysis]", "> Results"]  # no heading

        async with driver.by_code():
            router.inputs.section = "Study"
            router.inputs.action.is_visible = False
        # a section none of whose pages shows has no heading
        assert driver.page_entries(router) == ["[Analysis]", "> Results"]


@pytest.mark.asyncio
@pytest.mark.parametrize("main_view_type", [SidebarMainView, SideListMainView])
async def test_a_page_s_badge_shows_after_its_title_before_the_page_is_ever_shown(
    driver: Driver, main_view_type: type[SidebarMainView | SideListMainView]
) -> None:
    main_view = main_view_type()
    router = main_view.router
    router.results.badge = "2"  # before the window shows
    async with driver.open(main_view):
        entries = [entry for entry in driver.page_entries(router) if not entry.startswith("[")]
        assert entries == ["> Inputs", "Results 2"]

        async with driver.by_code():
            router.results.badge = "3"
        entries = [entry for entry in driver.page_entries(router) if not entry.startswith("[")]
        assert entries == ["> Inputs", "Results 3"]

        async with driver.by_code():
            router.results.badge = ""
            router.results.title = "R&D"
        entries = [entry for entry in driver.page_entries(router) if not entry.startswith("[")]
        assert entries == ["> Inputs", "R&D"]


_TRAIL = [["Results", "Charts ▾", "Pressure ▾"]]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("pages", "expected_tables", "expected_charts"),
    [
        (PlainResultPages, [["> Tables", "Charts"]], [["Tables", "> Charts"]]),
        (TrailResultPages, [["Results", "Tables ▾"]], [["Results", "Charts ▾"]]),
        # one of the pages has pages of its own: the breadcrumb shows on the others too
        (ResultPages, [["Results", "Tables ▾"]], _TRAIL),
        (
            ToolbarResultPages,
            [["> Tables", "Charts"]],
            [["Tables", "> Charts"], ["> Pressure", "Flow"]],
        ),
        (NoResultPages, [], []),
        (HiddenLastResultPages, [["Results", "Tables ▾"]], [["Results", "Charts ▾", "Pressure"]]),
    ],
)
async def test_the_entries_of_the_pages_inside_a_page_show_below_the_main_ones_with_it(
    driver: Driver,
    pages: type[Router],
    expected_tables: list[list[str]],
    expected_charts: list[list[str]],
) -> None:
    main_view = inner_pages_view(pages)
    router = main_view.router
    async with driver.open(main_view):
        assert driver.inner_rows() == []

        await driver.click_page_entry(router, "Results")
        assert router.current_path == "results/tables"
        assert driver.inner_rows() == expected_tables

        async with driver.by_code():
            router.navigate("results/charts")
        assert driver.inner_rows() == expected_charts

        await driver.click_page_entry(router, "Home")
        assert driver.inner_rows() == []


@pytest.mark.asyncio
async def test_the_entries_inside_a_page_show_above_it_beside_a_side_list(driver: Driver) -> None:
    main_view = SideListInnerMainView()
    async with driver.open(main_view):
        assert driver.inner_rows() == []
        await driver.click_page_entry(main_view.router, "Results")
        assert driver.inner_rows() == [["> Tables", "Charts"]]


@pytest.mark.asyncio
async def test_an_entry_of_a_page_inside_a_page_shows_it_with_the_same_query(
    driver: Driver,
) -> None:
    main_view = inner_pages_view(PlainResultPages)
    router = main_view.router
    inner = router.results.pages
    async with driver.open(main_view):
        await driver.click_link(router.home.link)
        assert (router.current_path, router.current_query) == ("results/charts", {"run": "42"})

        async with driver.by_code():
            inner.pages[0].badge = "3"
            inner.pages[1].title = "Curves"
            router.results.is_enabled = False  # its content, not the way to its other pages
        assert driver.inner_rows() == [["Tables 3", "> Curves"]]
        await driver.click_page_entry(inner, "Tables")
        assert (router.current_path, inner.current_query) == ("results/tables", {"run": "42"})
        assert driver.inner_rows() == [["> Tables 3", "Curves"]]


@pytest.mark.asyncio
async def test_a_title_of_the_breadcrumb_lists_the_pages_beside_it(driver: Driver) -> None:
    main_view = inner_pages_view(ResultPages)
    router = main_view.router
    inner = router.results.pages
    assert isinstance(inner, ResultPages)
    async with driver.open(main_view):
        await driver.click_link(router.home.link)
        assert driver.inner_rows() == _TRAIL
        assert await driver.click_step("Pressure") == ["> Pressure", "Flow"]
        await driver.pick_step_page("Flow")
        assert (router.current_path, router.current_query) == (
            "results/charts/flow",
            {"run": "42"},
        )

        async with driver.by_code():
            inner.tables.badge = "3 & 1 new"
            inner.charts.title = "Loads & curves"
            inner.charts.pages.pressure.action.is_enabled = False
        assert driver.inner_rows() == [["Results", "Loads & curves ▾", "Flow ▾"]]
        assert await driver.click_step("Flow") == ["Pressure (off)", "> Flow"]
        await driver.pick_step_page("Flow")  # the page shown: it stays
        assert router.current_path == "results/charts/flow"
        assert await driver.click_step("Flow") == ["Pressure (off)", "> Flow"]
        await driver.pick_step_page("Flow")
        assert await driver.click_step("Loads & curves") == ["Tables 3 & 1 new", "> Loads & curves"]
        await driver.pick_step_page("Tables")
        assert (router.current_path, router.current_query) == ("results/tables", {"run": "42"})

        async with driver.by_code():
            router.navigate("results/charts/flow", {"run": "7"})
            inner.tables.action.is_visible = False
        assert await driver.click_step("Loads & curves") == ["> Loads & curves"]
        await driver.pick_step_page("Loads & curves")
        assert router.current_path.startswith("results/charts/")
        assert driver.inner_rows()[0][:2] == ["Results", "Loads & curves ▾"]


@pytest.mark.asyncio
async def test_a_step_of_the_breadcrumb_goes_with_its_separator(driver: Driver) -> None:
    main_view = inner_pages_view(ResultPages)
    async with driver.open(main_view):
        for path, separators in (("results/charts/flow", 2), ("results/tables", 1)):
            async with driver.by_code():
                main_view.router.navigate(path)
            assert len(driver.inner_rows()[0]) == separators + 1
            assert driver.step_separators() == separators


@pytest.mark.asyncio
async def test_the_breadcrumb_shows_the_new_title_of_a_page(driver: Driver) -> None:
    main_view = inner_pages_view(ResultPages)
    results = main_view.router.results
    async with driver.open(main_view):
        async with driver.by_code():
            main_view.router.navigate("results/charts/flow")
        async with driver.by_code():
            results.title = "Run 42"  # alone: another change could show it by chance
        assert driver.inner_rows() == [["Run 42", "Charts ▾", "Flow ▾"]]


@pytest.mark.asyncio
async def test_a_title_of_the_breadcrumb_without_a_list_shows_its_page_as_it_opens(
    driver: Driver,
) -> None:
    main_view = inner_pages_view(ResultPages)
    router = main_view.router
    async with driver.open(main_view):
        async with driver.by_code():
            router.navigate("results/charts/flow", {"run": "42"})
            router.is_enabled = False  # the pages' content, not the way to leave them
        assert await driver.click_step("Results") == []
        assert (router.current_path, router.current_query) == ("results/tables", {"run": "42"})


@pytest.mark.asyncio
async def test_a_router_inside_a_page_without_a_page_of_its_own_adds_no_row(
    driver: Driver,
) -> None:
    main_view = inner_pages_view(EmptyPages)
    async with driver.open(main_view):
        await driver.click_page_entry(main_view.router, "Results")
        assert main_view.router.current_path == "results"
        assert driver.inner_rows() == []
