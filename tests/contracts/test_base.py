"""The rules of what every view has, such as its tooltip, on every backend."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from attrs import Factory

from composeui.core.view import (
    ActionView,
    ButtonView,
    LabelRowInputView,
    MainView,
    ToolBar,
    VerticalView,
    define_view,
)

if TYPE_CHECKING:
    from tests.contracts.support import Driver


@define_view
class _SolverToolBar(ToolBar):
    run: ActionView = Factory(lambda: ActionView(text="Run", tooltip="Run the solver"))


@define_view
class _SolverPanel(VerticalView):
    mesh_size: LabelRowInputView = Factory(
        lambda: LabelRowInputView(label="Mesh size", tooltip="The length of an element's edge")
    )
    run: ButtonView = Factory(lambda: ButtonView(text="Run", tooltip="Run the solver"))


@define_view
class _TooltipMainView(MainView):
    toolbar: _SolverToolBar = Factory(_SolverToolBar)
    panel: _SolverPanel = Factory(_SolverPanel)


@pytest.mark.asyncio
async def test_a_view_shows_its_tooltip_and_each_change_of_it(driver: Driver) -> None:
    view = _TooltipMainView()
    run = view.panel.run

    async with driver.open(view):
        assert driver.tooltip(run) == "Run the solver"

        async with driver.by_code():
            run.tooltip = "Run the solver [again]"  # Textual's markup shows as text
        assert driver.tooltip(run) == "Run the solver [again]"

        async with driver.by_code():
            run.tooltip = ""
        assert driver.tooltip(run) == ""


@pytest.mark.asyncio
async def test_a_form_row_shows_its_tooltip_on_its_field_only(driver: Driver) -> None:
    view = _TooltipMainView()
    mesh_size = view.panel.mesh_size

    async with driver.open(view):
        assert (
            driver.tooltip(mesh_size, part="field"),
            driver.tooltip(mesh_size, part="label"),
            driver.tooltip(mesh_size, part="log"),
        ) == ("The length of an element's edge", "", "")


@pytest.mark.asyncio
async def test_a_toolbar_s_action_shows_its_tooltip_and_each_change_of_it(driver: Driver) -> None:
    view = _TooltipMainView()
    run = view.toolbar.run

    async with driver.open(view):
        assert driver.tooltip(run) == "Run the solver"

        async with driver.by_code():
            run.tooltip = "Run the solver on the cluster"
        assert driver.tooltip(run) == "Run the solver on the cluster"
