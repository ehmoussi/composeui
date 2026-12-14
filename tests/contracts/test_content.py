"""The rules of the messages that every backend follows: the status bar's."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from composeui.core.view import MainView

if TYPE_CHECKING:
    from tests.contracts.support import Driver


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
