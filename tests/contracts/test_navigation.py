"""The rules of the links that every backend follows: a link, a breadcrumb, a link cell."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tests.links import LinksMainView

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
