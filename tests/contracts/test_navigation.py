"""The rules of the links that every backend follows: a link, a breadcrumb, a link cell."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tests.links import LinksMainView
from tests.sidebar import SidebarMainView, SideListMainView

if TYPE_CHECKING:
    from tests.contracts.support import Driver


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
        entries = [entry for entry in driver.page_entries(router) if not entry.startswith("[")]
        assert entries == ["> Inputs", "Results"]
