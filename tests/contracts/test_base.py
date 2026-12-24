"""The rules of what every view has, such as its tooltip, on every backend."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from attrs import Factory

from composeui.core.reactivity import reactive, start_reactions
from composeui.core.renderer import MissingRefreshAttributeFunctionError
from composeui.core.view import (
    ActionView,
    ButtonView,
    CheckBoxView,
    FormInputView,
    FormLabel,
    FormView,
    InputView,
    MainView,
    ToolBar,
    VerticalView,
    child,
    define_view,
)

if TYPE_CHECKING:
    from pathlib import Path

    from tests.contracts.support import Driver


@define_view
class _SolverToolBar(ToolBar):
    run: ActionView = Factory(lambda: ActionView(text="Run", tooltip="Run the solver"))


@define_view
class _SolverPanel(VerticalView):
    mesh_size: FormInputView = Factory(
        lambda: FormInputView(label="Mesh size", tooltip="The length of an element's edge")
    )
    run: ButtonView = Factory(lambda: ButtonView(text="Run", tooltip="Run the solver"))


@define_view
class _TooltipMainView(MainView):
    toolbar: _SolverToolBar = Factory(_SolverToolBar)
    panel: _SolverPanel = Factory(_SolverPanel)


@define_view
class _MeshForm(FormView):
    size: FormInputView = Factory(FormInputView)


@define_view
class _LabelMainView(MainView):
    form: _MeshForm = Factory(_MeshForm)


@define_view
class _CounterPanel(VerticalView):
    """A panel with data of the app's own, which no renderer shows."""

    count: int = 0
    add: CheckBoxView = child(CheckBoxView, text="Add")
    total: InputView = child(InputView)

    @reactive
    def show(self) -> None:
        self.total.text = f"Total: {self.count}"


@define_view
class _CounterMainView(MainView):
    panel: _CounterPanel = child(_CounterPanel)


@pytest.mark.asyncio
async def test_a_field_of_the_app_s_own_data_changes_once_shown_and_runs_its_reactive_method(
    driver: Driver,
) -> None:
    view = _CounterMainView()
    panel = view.panel

    def add() -> None:
        panel.count += 1

    panel.add.toggled.connect(add)
    start_reactions(view)

    async with driver.open(view):
        assert driver.shown_text(panel.total) == "Total: 0"

        await driver.toggle(panel.add)

        assert driver.shown_text(panel.total) == "Total: 1"


@pytest.mark.asyncio
async def test_opening_a_study_sets_the_data_that_a_view_shown_keeps(
    driver: Driver, tmp_path: Path
) -> None:
    study = tmp_path / "study.json"
    saved = _CounterMainView()
    saved.panel.count = 5
    saved.save_state(study)
    view = _CounterMainView()
    start_reactions(view)

    async with driver.open(view):
        async with driver.by_code():
            view.load_state(study)

        assert driver.shown_text(view.panel.total) == "Total: 5"


@pytest.mark.parametrize("text", ["Total: 1", "Total: 0"], ids=["other", "same-fields"])
@pytest.mark.asyncio
async def test_a_view_shown_refuses_another_child_view_in_place_of_its_own(
    driver: Driver, text: str
) -> None:
    view = _CounterMainView()
    total = view.panel.total
    total.text = "Total: 0"

    async with driver.open(view):
        async with driver.by_code():
            with pytest.raises(MissingRefreshAttributeFunctionError, match=r"_CounterPanel\.total"):
                view.panel.total = InputView(text=text)

        assert view.panel.total is total  # as the screen, which still shows it
        assert driver.shown_text(total) == "Total: 0"


@pytest.mark.asyncio
async def test_a_form_row_shows_the_label_that_code_gives_it_and_none_once_it_is_taken_away(
    driver: Driver,
) -> None:
    view = _LabelMainView()
    size = view.form.size

    async with driver.open(view):
        assert driver.row_label(size) is None

        async with driver.by_code():
            size.label = "Mesh size"
        assert driver.row_label(size) == "Mesh size"

        async with driver.by_code():
            size.label = FormLabel("Element size", help="The length of an element's edge")
        assert driver.row_label(size) == "Element size"

        async with driver.by_code():
            size.label = ""  # its place kept, empty
        assert driver.row_label(size) == ""

        async with driver.by_code():
            size.label = None
        assert driver.row_label(size) is None

        # the row hidden then shown again: its label stays away
        async with driver.by_code():
            size.is_visible = False
        async with driver.by_code():
            size.is_visible = True
        assert driver.row_label(size) is None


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
