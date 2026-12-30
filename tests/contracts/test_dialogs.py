"""The rules of the dialogs on every backend: their buttons, and what Escape answers."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from attrs import Factory

from composeui.core.view import (
    ContentDialogView,
    DialogKind,
    InputView,
    LabelView,
    MainView,
    PageWidth,
    VerticalView,
    child,
    define_view,
)

if TYPE_CHECKING:
    from tests.contracts.driver import Driver


@define_view
class _ExportMainView(MainView):
    export: ContentDialogView[LabelView] = Factory(
        lambda: ContentDialogView(
            content=LabelView(text="P actions make_etude"),
            title="Export",
            kind=DialogKind.MESSAGE,
            accept_text="Close",
        )
    )


@define_view
class _RenameDialog(ContentDialogView[InputView]):
    content: InputView = child(InputView)


@define_view
class _Panel(VerticalView):
    rename: _RenameDialog = child(_RenameDialog, title="Rename")


@define_view
class _PanelMainView(MainView):
    panel: _Panel = child(_Panel)


def _answers(dialog: ContentDialogView[LabelView]) -> list[str]:
    answers: list[str] = []
    dialog.accepted.connect(lambda: answers.append("accepted"))
    dialog.rejected.connect(lambda: answers.append("rejected"))
    return answers


@pytest.mark.asyncio
async def test_a_content_dialog_of_kind_message_shows_ok_alone_and_escape_accepts_it(
    driver: Driver,
) -> None:
    view = _ExportMainView()
    dialog = view.export
    answers = _answers(dialog)
    async with driver.open(view):
        async with driver.by_code():
            dialog.open()
        assert driver.dialog_buttons(dialog) == ["Close"]

        await driver.press_escape(dialog)
        assert not dialog.is_visible
        assert answers == ["accepted"]


@pytest.mark.asyncio
async def test_a_content_dialog_shows_cancel_again_once_a_confirmation(driver: Driver) -> None:
    view = _ExportMainView()
    dialog = view.export
    answers = _answers(dialog)
    async with driver.open(view):
        async with driver.by_code():
            dialog.open()
            dialog.kind = DialogKind.CONFIRM
            dialog.accept_text = "Save & close"
        assert sorted(driver.dialog_buttons(dialog)) == ["Cancel", "Save & close"]

        await driver.press_escape(dialog)  # a confirmation's Escape rejects it
        assert not dialog.is_visible
        assert answers == ["rejected"]


@pytest.mark.asyncio
async def test_escape_leaves_a_message_whose_ok_is_disabled_open(driver: Driver) -> None:
    view = _ExportMainView()
    dialog = view.export
    answers = _answers(dialog)
    async with driver.open(view):
        async with driver.by_code():
            dialog.is_accept_enabled = False
            dialog.open()

        await driver.press_escape(dialog)  # it accepts, which OK disabled refuses
        assert dialog.is_visible
        assert answers == []


@pytest.mark.asyncio
async def test_a_dialog_of_a_hidden_container_takes_the_user_s_text(driver: Driver) -> None:
    view = _PanelMainView()
    dialog = view.panel.rename
    async with driver.open(view):
        async with driver.by_code():
            view.panel.is_visible = False
            dialog.open()

        await driver.type(dialog.content, "Pump")
        assert dialog.content.text == "Pump"


@pytest.mark.asyncio
@pytest.mark.parametrize("width", [PageWidth.WIDE, PageWidth.FULL])
async def test_a_dialog_widened_while_open_stays_open_and_takes_the_user_s_text(
    driver: Driver, width: PageWidth
) -> None:
    view = _PanelMainView()
    dialog = view.panel.rename
    async with driver.open(view):
        async with driver.by_code():
            dialog.open()
        async with driver.by_code():
            dialog.width = width

        await driver.type(dialog.content, "Pump")
        assert dialog.is_visible
        assert dialog.content.text == "Pump"
