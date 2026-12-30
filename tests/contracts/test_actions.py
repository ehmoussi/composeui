"""The rules of the buttons, menus, toolbars and ribbons on every backend."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from typing_extensions import override

from composeui.core.view import (
    ActionView,
    ButtonVariant,
    ButtonView,
    ColorScheme,
    HorizontalView,
    MainView,
    Menu,
    ToolBar,
    VerticalView,
    child,
    define_view,
)
from tests.contracts.driver.actions import SEPARATOR
from tests.menubutton import MenuButtonMainView
from tests.pipeform import PipeMainView
from tests.ribbon import RibbonMainView
from tests.themes import ThemeMenuMainView
from tests.toolbar import ToolBarMainView

if TYPE_CHECKING:
    from pathlib import Path

    from composeui.core.signal import SignalNoArgs
    from tests.contracts.driver import Driver


@define_view
class _Bar(HorizontalView):
    run: ButtonView = child(ButtonView, text="Run")


@define_view
class _ButtonMainView(MainView):
    bar: _Bar = child(_Bar)


@define_view
class _ViewMenu(Menu):
    refresh: ActionView = child(ActionView, text="Refresh", shortcut="Ctrl+r")
    wrap: ActionView = child(ActionView, text="Wrap", shortcut="Ctrl+e", is_checkable=True)


@define_view
class _MenuMainView(MainView):
    view_menu: _ViewMenu = child(_ViewMenu, title="View")


@define_view
class _GroupsButtonMainView(MenuButtonMainView):
    """A menu button whose Wrap is checkable."""

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.actions.more.wrap.is_checkable = True


def _count(signal: SignalNoArgs) -> list[None]:
    """Get a list that grows by one each time `signal` fires."""
    fired: list[None] = []
    signal.connect(lambda: fired.append(None))
    return fired


@pytest.mark.asyncio
async def test_a_button_reports_the_user_s_click_while_it_and_its_row_are_enabled(
    driver: Driver,
) -> None:
    view = _ButtonMainView()
    run = view.bar.run
    clicks = _count(run.clicked)

    async with driver.open(view):
        assert driver.button_text(run) == "Run"
        await driver.click_button(run)
        assert len(clicks) == 1

        for disabled in (run, view.bar):
            async with driver.by_code():
                disabled.is_enabled = False
            assert driver.button_text(run) == "Run (off)"
            await driver.click_button(run)
            assert len(clicks) == 1
            async with driver.by_code():
                disabled.is_enabled = True
        await driver.click_button(run)
        assert len(clicks) == 2


@pytest.mark.asyncio
async def test_a_button_shows_the_text_and_the_variant_that_code_gives_it(driver: Driver) -> None:
    view = _ButtonMainView()
    run = view.bar.run

    async with driver.open(view):
        assert driver.button_look(run) is ButtonVariant.PRIMARY
        async with driver.by_code():
            run.text = "<b>Stop</b> [bold]"  # shown as it is, not read as markup
            run.variant = ButtonVariant.DANGER
        assert driver.button_text(run) == "<b>Stop</b> [bold]"
        assert driver.button_look(run) is ButtonVariant.DANGER
        for variant in (ButtonVariant.SECONDARY, ButtonVariant.PRIMARY):
            async with driver.by_code():
                run.variant = variant
            assert driver.button_look(run) is variant


@pytest.mark.asyncio
async def test_a_menu_s_entry_runs_its_action_when_picked_or_by_its_shortcut(
    driver: Driver,
) -> None:
    view = _MenuMainView()
    menu = view.view_menu
    refreshed = _count(menu.refresh.triggered)

    async with driver.open(view):
        assert await driver.entries(menu) == ["Refresh", "Wrap"]
        await driver.pick_entry(menu, "Refresh")
        assert len(refreshed) == 1
        await driver.press_shortcut("Ctrl+r")
        assert len(refreshed) == 2

        for field in ("is_enabled", "is_visible"):
            async with driver.by_code():
                setattr(menu.refresh, field, False)
            await driver.press_shortcut("Ctrl+r")
            assert len(refreshed) == 2
            async with driver.by_code():
                setattr(menu.refresh, field, True)
        await driver.press_shortcut("Ctrl+r")
        assert len(refreshed) == 3


@pytest.mark.asyncio
async def test_an_action_s_text_and_shortcut_change_while_the_app_shows_it(
    driver: Driver, tmp_path: Path
) -> None:
    view = _MenuMainView()
    icon = tmp_path / "reload.svg"
    icon.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="8" height="8"/>')
    menu = view.view_menu
    refreshed = _count(menu.refresh.triggered)

    async with driver.open(view):
        async with driver.by_code():
            menu.refresh.text = "Reload"
            menu.refresh.icon = str(icon)
            menu.refresh.data = "all"  # the app's own: nothing shows it
            menu.refresh.shortcut = "Ctrl+k"
        assert await driver.entries(menu) == ["Reload", "Wrap"]
        await driver.press_shortcut("Ctrl+r")
        assert refreshed == []
        await driver.press_shortcut("Ctrl+k")
        assert len(refreshed) == 1

        async with driver.by_code():
            menu.refresh.shortcut = None
        await driver.press_shortcut("Ctrl+k")
        assert len(refreshed) == 1
        async with driver.by_code():
            menu.refresh.shortcut = "Ctrl+j"
        await driver.press_shortcut("Ctrl+j")
        assert len(refreshed) == 2


@pytest.mark.asyncio
async def test_a_checkable_action_reports_the_user_s_pick_not_the_code_s_check(
    driver: Driver,
) -> None:
    view = _MenuMainView()
    menu = view.view_menu
    triggered = _count(menu.wrap.triggered)

    async with driver.open(view):
        await driver.pick_entry(menu, "Wrap")
        assert menu.wrap.is_checked
        assert await driver.entries(menu) == ["Refresh", "✓ Wrap"]
        await driver.press_shortcut("Ctrl+e")
        assert not menu.wrap.is_checked
        assert await driver.entries(menu) == ["Refresh", "Wrap"]
        assert len(triggered) == 2

        async with driver.by_code():
            menu.wrap.is_checked = True
        assert await driver.entries(menu) == ["Refresh", "✓ Wrap"]
        async with driver.by_code():
            menu.wrap.is_checked = False
        assert await driver.entries(menu) == ["Refresh", "Wrap"]
        assert len(triggered) == 2


@pytest.mark.asyncio
async def test_a_disabled_menu_stops_its_actions(driver: Driver) -> None:
    view = _MenuMainView()
    menu = view.view_menu
    refreshed = _count(menu.refresh.triggered)

    async with driver.open(view):
        async with driver.by_code():
            menu.is_enabled = False
        await driver.press_shortcut("Ctrl+r")
        assert refreshed == []
        async with driver.by_code():
            menu.is_enabled = True
        await driver.press_shortcut("Ctrl+r")
        assert len(refreshed) == 1


@pytest.mark.asyncio
async def test_the_language_menu_checks_the_language_that_the_user_picks(driver: Driver) -> None:
    view = PipeMainView()

    async with driver.open(view):
        assert await driver.entries(view.language_menu) == ["✓ English", "Français"]
        await driver.pick_entry(view.language_menu, "Français")
        assert view.language == "fr"
        assert await driver.entries(view.language_menu) == ["English", "✓ Français"]


@pytest.mark.asyncio
async def test_a_menu_button_lists_the_actions_shown_and_runs_the_one_picked(
    driver: Driver,
) -> None:
    view = _GroupsButtonMainView()
    more = view.actions.more

    async with driver.open(view):
        assert driver.button_text(more) == "More"
        assert await driver.entries(more) == ["Reload", "Preview", SEPARATOR, "Wrap"]
        assert view.last.text == ""  # opened, then closed without a pick
        await driver.pick_entry(more, "Reload")
        assert view.last.text == "Reloaded"
        await driver.pick_entry(more, "Wrap")
        assert more.wrap.is_checked

        async with driver.by_code():
            more.text = "Tools"
            more.variant = ButtonVariant.DANGER
            more.reload.is_enabled = False
            more.preview.text = "Preview [/draft] <i>"
        assert driver.button_text(more) == "Tools"
        assert driver.button_look(more) is ButtonVariant.DANGER
        assert await driver.entries(more) == [
            "Reload (off)",
            "Preview [/draft] <i>",
            SEPARATOR,
            "✓ Wrap",
        ]
        async with driver.by_code():
            more.reload.is_visible = False
        assert await driver.entries(more) == ["Preview [/draft] <i>", SEPARATOR, "✓ Wrap"]


@pytest.mark.asyncio
async def test_a_menu_button_s_shortcuts_work_only_while_it_is_enabled_and_shown(
    driver: Driver,
) -> None:
    view = MenuButtonMainView()
    more = view.actions.more

    async with driver.open(view):
        for field in ("is_enabled", "is_visible"):
            async with driver.by_code():
                setattr(more, field, False)
            assert await driver.entries(more) == []
            await driver.press_shortcut("Ctrl+r")
            assert view.last.text == ""
            async with driver.by_code():
                setattr(more, field, True)
        await driver.press_shortcut("Ctrl+r")
        assert view.last.text == "Reloaded"


@pytest.mark.asyncio
async def test_a_toolbar_shows_its_actions_and_runs_the_one_clicked(driver: Driver) -> None:
    view = ToolBarMainView()
    toolbar = view.toolbar

    async with driver.open(view):
        assert await driver.entries(toolbar) == ["Open", SEPARATOR, "Run", "Wrap"]
        await driver.pick_entry(toolbar, "Run")
        assert view.router.results.total.text == "Ran"
        await driver.pick_entry(toolbar, "Wrap")
        assert toolbar.wrap.is_checked
        assert await driver.entries(toolbar) == ["Open", SEPARATOR, "Run", "✓ Wrap"]

        async with driver.by_code():
            toolbar.wrap.is_checked = False
            toolbar.run.is_enabled = False
            toolbar.open_file.text = "Open a study"
        assert await driver.entries(toolbar) == ["Open a study", SEPARATOR, "Run (off)", "Wrap"]
        async with driver.by_code():
            toolbar.run.is_enabled = True
            toolbar.wrap.is_visible = False
        assert await driver.entries(toolbar) == ["Open a study", SEPARATOR, "Run"]


@pytest.mark.asyncio
async def test_a_disabled_toolbar_disables_its_actions_and_a_hidden_one_shows_none(
    driver: Driver,
) -> None:
    view = ToolBarMainView()
    toolbar = view.toolbar
    total = view.router.results.total

    async with driver.open(view):
        async with driver.by_code():
            toolbar.is_enabled = False
        assert await driver.entries(toolbar) == ["Open (off)", SEPARATOR, "Run (off)", "Wrap (off)"]
        await driver.press_shortcut("Ctrl+r")
        assert total.text == "Total: 0"
        async with driver.by_code():
            toolbar.is_enabled = True
            toolbar.is_visible = False
        assert await driver.entries(toolbar) == []
        await driver.press_shortcut("Ctrl+r")
        assert total.text == "Total: 0"
        async with driver.by_code():
            toolbar.is_visible = True
        await driver.press_shortcut("Ctrl+r")
        assert total.text == "Ran"


@define_view
class _RunBar(ToolBar):
    run: ActionView = child(ActionView, text="Run", shortcut="Ctrl+r")


@define_view
class _Panel(VerticalView):
    bar: _RunBar = child(_RunBar)


@define_view
class _PanelMainView(MainView):
    panel: _Panel = child(_Panel)


@pytest.mark.asyncio
async def test_a_toolbar_s_shortcuts_work_only_while_the_container_around_it_lets_them(
    driver: Driver,
) -> None:
    view = _PanelMainView()
    panel = view.panel
    ran = _count(panel.bar.run.triggered)

    async with driver.open(view):
        for field in ("is_enabled", "is_visible"):
            async with driver.by_code():
                ran.clear()
                setattr(panel, field, False)
            await driver.press_shortcut("Ctrl+r")
            assert ran == []
            async with driver.by_code():
                setattr(panel, field, True)
            await driver.press_shortcut("Ctrl+r")
            assert len(ran) == 1


@pytest.mark.asyncio
async def test_a_ribbon_shows_its_tabs_and_each_one_the_actions_of_its_groups(
    driver: Driver,
) -> None:
    view = RibbonMainView()
    ribbon = view.ribbon
    project, compute = ribbon.project, ribbon.compute

    async with driver.open(view):
        assert driver.ribbon_tabs(ribbon) == ["Project", "Compute", "Export"]
        assert await driver.entries(project) == ["New", "Check", SEPARATOR, "Mesh"]
        await driver.pick_entry(project, "Mesh")
        assert view.last.text == "Meshed"
        await driver.pick_entry(compute, "Results")
        assert compute.run.results.is_checked
        assert await driver.entries(compute) == ["Run", "✓ Results"]

        async with driver.by_code():
            compute.title = "Solve"
            project.geometry.mesh.is_enabled = False
            project.study.check.is_visible = False
        assert driver.ribbon_tabs(ribbon) == ["Project", "Solve", "Export"]
        assert await driver.entries(project) == ["New", SEPARATOR, "Mesh (off)"]
        async with driver.by_code():
            project.geometry.mesh.is_enabled = True
            project.geometry.is_enabled = False
            project.study.check.is_visible = True
        assert await driver.entries(project) == ["New", "Check", SEPARATOR, "Mesh (off)"]
        async with driver.by_code():
            project.geometry.is_enabled = True
            project.study.is_visible = False  # the line beside it goes too
        assert await driver.entries(project) == ["Mesh"]


@pytest.mark.asyncio
async def test_a_disabled_tab_or_ribbon_offers_no_action_and_a_hidden_one_doesn_t_show(
    driver: Driver,
) -> None:
    view = RibbonMainView()
    ribbon = view.ribbon

    async with driver.open(view):
        async with driver.by_code():
            ribbon.compute.is_enabled = False
        assert driver.ribbon_tabs(ribbon) == ["Project", "Compute (off)", "Export"]
        assert await driver.entries(ribbon.compute) == []
        async with driver.by_code():
            ribbon.compute.is_enabled = True
            ribbon.compute.is_visible = False
        assert driver.ribbon_tabs(ribbon) == ["Project", "Export"]
        async with driver.by_code():
            ribbon.compute.is_visible = True
            ribbon.is_enabled = False
        assert driver.ribbon_tabs(ribbon) == ["Project (off)", "Compute (off)", "Export (off)"]
        async with driver.by_code():
            ribbon.is_enabled = True
            ribbon.is_visible = False
        assert driver.ribbon_tabs(ribbon) == []
        async with driver.by_code():
            ribbon.is_visible = True
        assert driver.ribbon_tabs(ribbon) == ["Project", "Compute", "Export"]
        assert await driver.entries(ribbon.compute) == ["Run", "Results"]


@pytest.mark.asyncio
async def test_a_ribbon_action_s_shortcut_works_whatever_tab_shows_while_its_holders_let_it(
    driver: Driver,
) -> None:
    view = RibbonMainView()
    compute = view.ribbon.compute
    run = compute.run

    async with driver.open(view):
        await driver.press_shortcut("Ctrl+r")  # Project shows, not its tab
        assert view.last.text == "Ran"

        for holder in (run.run, run, compute, view.ribbon):
            for field in ("is_enabled", "is_visible"):
                async with driver.by_code():
                    view.last.text = ""
                    setattr(holder, field, False)
                await driver.press_shortcut("Ctrl+r")
                assert view.last.text == ""
                async with driver.by_code():
                    setattr(holder, field, True)
                await driver.press_shortcut("Ctrl+r")
                assert view.last.text == "Ran"

        # the action's own state, with its holders': each must let it
        async with driver.by_code():
            view.last.text = ""
            run.is_enabled = False
            run.run.is_enabled = False
            run.is_enabled = True
        await driver.press_shortcut("Ctrl+r")
        assert view.last.text == ""


@pytest.mark.asyncio
async def test_the_theme_menu_takes_the_theme_that_the_user_picks(driver: Driver) -> None:
    """On the web, the header offers the themes, and the app hears nothing of the one picked."""
    main_view = ThemeMenuMainView()
    menu = main_view.theme_menu
    async with driver.open(main_view):
        is_heard = await driver.pick_scheme(menu, ColorScheme.LIGHT)
        assert menu.scheme is (ColorScheme.LIGHT if is_heard else ColorScheme.SYSTEM)
        assert menu.light.is_checked is is_heard

        await driver.pick_scheme(menu, ColorScheme.DARK)
        assert menu.scheme is (ColorScheme.DARK if is_heard else ColorScheme.SYSTEM)
        assert [menu.light.is_checked, menu.dark.is_checked] == [False, is_heard]
