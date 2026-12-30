"""The rules of the drivers: the views that they work, and those that a backend doesn't show."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING

import pytest

from composeui.core.view import (
    CheckBoxView,
    FormSliderView,
    FormView,
    MainView,
    child,
    define_view,
)
from tests.contracts.driver import WORKED_VIEWS
from tests.contracts.worked_views import views_not_worked

if TYPE_CHECKING:
    from tests.contracts.driver import Driver

#: the keys of the views that no family's action works: a shared test can only show them and read
#: their tooltip. Once an action works one, move it to the `VIEWS` of its family; a new view goes
#: there, not here
VIEWS_LEFT = frozenset(
    {
        # the main view and its parts
        "main",
        "menu",
        "notification_bar",
        "page",
        "sidebar",
        "toolbar",
        "theme_menu",
        # actions
        "action",
        "button",
        "dialog_button",
        "menu_button",
        "ribbon",
        "ribbon_group",
        "ribbon_tab",
        # containers
        "expander",
        "grid",
        "horizontal",
        "separator",
        "splitter",
        "tab_page",
        "tabs",
        "vertical",
        # forms and dialogs
        "dialog",
        "form",
        "form_dialog",
        "form_label",
        "group_form",
        # files
        "download",
        "file_upload",
        # content
        "console",
        "drawing",
        "image",
        "label",
        "list",
        "markdown",
        "metric",
        "progress_bar",
        # charts, maps and meshes
        "chart",
        "color_legend",
        "heatmap",
        "map",
        "mesh",
        "pie_chart",
    }
)


def test_every_view_is_worked_or_listed_as_left() -> None:
    renderers = pytest.importorskip("composeui.qtcore.renderers")  # Qt shows every view
    assert WORKED_VIEWS.isdisjoint(VIEWS_LEFT), "take the views worked out of `VIEWS_LEFT`"
    assert set(renderers.RENDERERS) == WORKED_VIEWS | VIEWS_LEFT, (
        "give a new view an action of the drivers and a shared test (tests/contracts/driver)"
    )


def test_a_view_declared_without_a_test_that_works_it_is_named(
    driver: Driver, monkeypatch: pytest.MonkeyPatch
) -> None:
    """At the end of a run of every shared test; a view that the backend lacks needs none."""
    assert views_not_worked(driver.backend, WORKED_VIEWS) == []

    (line,) = views_not_worked(driver.backend, WORKED_VIEWS - {"slider"})
    assert "'slider'" in line
    assert driver.backend.name in line

    renderers = importlib.import_module(driver.backend.value.renderers).RENDERERS
    monkeypatch.delitem(renderers, "slider")
    assert views_not_worked(driver.backend, WORKED_VIEWS - {"slider"}) == []


@define_view
class _SwitchMainView(MainView):
    live: CheckBoxView = child(CheckBoxView, text="Live updates")


@define_view
class _RunForm(FormView):
    workers: FormSliderView = child(FormSliderView, label="Workers")


@define_view
class _RunMainView(MainView):
    form: _RunForm = child(_RunForm)


@pytest.mark.asyncio
@pytest.mark.parametrize("key", ["slider", "form"])
async def test_a_test_skips_when_its_backend_lacks_a_view_of_the_page(
    driver: Driver, key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """As a backend that shows only some of the views: a field, or the form that holds it."""
    renderers = importlib.import_module(driver.backend.value.renderers).RENDERERS
    monkeypatch.delitem(renderers, key)
    monkeypatch.delitem(renderers, "notification_bar")  # a part of every main view: no skip

    switches = _SwitchMainView()
    async with driver.open(switches):
        await driver.toggle(switches.live)  # the pages that it shows are tested
        assert driver.is_checked(switches.live)
    run = _RunMainView()
    with pytest.raises(pytest.skip.Exception, match=f"'{key}'"):
        async with driver.open(run):
            _label = driver.row_label(run.form.workers)
