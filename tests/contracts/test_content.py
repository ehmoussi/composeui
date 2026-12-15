"""The rules of the messages that every backend follows: the status bar's and the logs'."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from attrs import Factory

from composeui.core.view import LogView, MainView, define_view
from tests.statuszones import ZonesMainView

if TYPE_CHECKING:
    from tests.contracts.support import Driver


@define_view
class _LogMainView(MainView):
    log: LogView = Factory(LogView)


@pytest.mark.asyncio
async def test_a_status_bar_shows_a_message_after_a_change_of_its_timeout(driver: Driver) -> None:
    view = MainView()
    bar = view.status_bar

    async with driver.open(view):
        async with driver.by_code():
            bar.timeout = 0  # no timer clears the message during the test
        async with driver.by_code():
            bar.show_message("Saved")
        assert driver.status_message(bar) == "Saved"


@pytest.mark.asyncio
async def test_a_status_bar_s_zones_stay_shown_while_messages_come_and_go(driver: Driver) -> None:
    view = ZonesMainView()
    bar, zones = view.status_bar, view.zones
    bar.timeout = 0  # no timer clears the message during the test
    last_run = zones.last_run.text

    async with driver.open(view):
        assert driver.status_zones(view) == ["Ready", last_run, "40"]
        async with driver.by_code():
            bar.show_message("Saved")
        assert (driver.status_message(bar), driver.status_zones(view)) == (
            "Saved",
            ["Ready", last_run, "40"],
        )

        async with driver.by_code():
            zones.state.text = "Running"
            zones.progress.value = 70
        assert driver.status_message(bar) == "Saved"
        assert driver.status_zones(view) == ["Running", last_run, "70"]

        async with driver.by_code():
            bar.clear_message()
            zones.progress.is_visible = False
        assert (driver.status_message(bar), driver.status_zones(view)) == (
            "",
            ["Running", last_run],
        )

        async with driver.by_code():
            zones.is_visible = False
        assert driver.status_zones(view) == []


@pytest.mark.asyncio
async def test_a_log_shows_the_message_of_a_validator_set_once_shown(driver: Driver) -> None:
    view = _LogMainView()
    log = view.log

    async with driver.open(view):
        async with driver.by_code():
            log.set_validator(lambda: "Required")
            log.run_validator()
        assert driver.log_text(log) == "Required"
