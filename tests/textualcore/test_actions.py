"""Tests of the Textual actions, menus and toolbars."""

from __future__ import annotations

import functools

import pytest

pytest.importorskip("textual")
pytest.importorskip("textual_fspicker")

import asyncio
import threading
from typing import TYPE_CHECKING, Any

from attrs import Factory
from textual.widgets import (
    Footer,
    Input,
)
from textual.widgets._footer import FooterKey
from textual_fspicker.base_dialog import FileSystemPickerScreen
from textual_fspicker.parts import DirectoryNavigation
from typing_extensions import override

from composeui.core.application import _add_reference_to_signals
from composeui.core.registry import RendererType
from composeui.core.view import (
    ActionView,
    MainView,
    Menu,
    TextEditorView,
    define_view,
)
from composeui.textualcore._renderers.navigation import TextualMainRenderer
from composeui.textualcore.textualrenderer import TextualWidgetRenderer
from composeui.textualcore.widgets.composedialog import ComposeDialog
from composeui.textualcore.widgets.composefooter import ComposeFooter
from composeui.textualcore.widgets.composemenubutton import ComposeMenuPopup, ComposeRibbonPopup
from composeui.textualcore.widgets.composetoolbar import ComposeToolbar, ComposeToolbarButton
from tests.dialogs import DialogsMainView
from tests.markdown import HelpMainView, HelpViewerMainView
from tests.menubutton import MenuButtonMainView
from tests.pipeform import PipeMainView
from tests.ribbon import RibbonMainView
from tests.textualcore.support import (
    _app_of,
    _click_laid_out,
    _field_widget,
    _wait_for_screen,
    _wait_until,
    _widget,
)
from tests.toolbar import ToolBarMainView

if TYPE_CHECKING:
    from pathlib import Path

    from textual.app import ComposeResult
    from textual.pilot import Pilot
    from textual.screen import Screen
    from textual.widget import AwaitMount, Widget

    from composeui.core.jobs import Job

#: seconds before a test gives up waiting for a job's thread
_TIMEOUT = 10.0


@pytest.mark.asyncio
async def test_menu_actions_become_key_bindings_shown_in_the_footer() -> None:
    """`FileMenu`'s actions aren't rendered as widgets (see `TextualMenuRenderer`).

    Instead `_ComposeUIApp` turns each `ActionView` with a shortcut into a key
    binding, discoverable through a `Footer` - the "key bindings + Footer" style
    chosen for this backend instead of trying to reproduce a Qt-style menu bar.
    """
    view = PipeMainView()
    _add_reference_to_signals(view, None)
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None

    async with app.run_test() as pilot:
        await pilot.pause()
        assert any(isinstance(w, Footer) for w in app.screen.walk_children())
        shortcuts = {action.shortcut for action in app.registered_actions.values()}
        assert shortcuts == {
            "Ctrl+n",
            "Ctrl+o",
            "Ctrl+s",
            "Ctrl+Shift+s",
            "Ctrl+q",
            "Ctrl+r",
            "Ctrl+Shift+e",
            "Ctrl+Shift+f",
        }

        # a plain action (no file dialog involved) dispatches directly - no
        # modal, no worker thread, nothing left on the screen stack.
        await pilot.press("ctrl+n")
        await pilot.pause()
        assert len(app.screen_stack) == 1


@define_view
class _WrapMainView(MainView):
    app_title = "Wrap"
    extension = ".wrap"

    wrap: ActionView = Factory(
        lambda: ActionView(text="Wrap", shortcut="Ctrl+e", is_checkable=True)
    )


@pytest.mark.asyncio
async def test_a_checkable_action_shows_its_check_mark_in_the_footer() -> None:
    view = _WrapMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None

    def descriptions() -> list[str]:
        bindings = app.screen.active_bindings.values()
        return [b.binding.description for b in bindings if "Wrap" in b.binding.description]

    async with app.run_test() as pilot:
        await pilot.pause()
        assert descriptions() == ["Wrap"]

        await pilot.press("ctrl+e")
        await pilot.pause()

        assert view.wrap.is_checked is True
        assert descriptions() == ["✓ Wrap"]


@pytest.mark.asyncio
async def test_open_file_action_runs_the_picker_on_a_worker_thread_and_loads_state(
    tmp_path: Path,
) -> None:
    """Ctrl+O should show `textual-fspicker`'s modal and load the picked file.

    `ask_open_filepath` blocks waiting for the picked path; blocking the app's own
    thread while it needs to render and drive that same modal would deadlock, so
    `_ComposeUIApp.action_trigger` runs file-dialog actions on a worker thread
    (`TextualMainRenderer.open_file` bridges back to the modal via
    `App.call_from_thread`). The subsequent `MainView.load_state` call then mutates
    widgets from that worker thread, which is exactly why `TextualWidgetRenderer.
    refresh`/`refresh_attribute` marshal onto the main thread instead of applying
    Textual reactives directly.
    """
    donor = PipeMainView()
    donor.pages.inputs.pipe_form.name.text = "loaded_name"
    filepath = tmp_path / "state.pipe"
    donor.save_state(filepath)

    view = PipeMainView()
    _add_reference_to_signals(view, None)
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None

    async with app.run_test() as pilot:
        await pilot.pause()
        await pilot.press("ctrl+o")
        await pilot.pause()
        await pilot.pause()
        assert [type(s).__name__ for s in app.screen_stack] == ["Screen", "FileOpen"]

        file_input = app.screen.query_one(Input)
        file_input.focus()
        file_input.value = str(filepath)
        await pilot.pause()
        await pilot.press("enter")
        await app.workers.wait_for_complete()  # the action's worker thread, done
        await pilot.pause()  # what it handed back to the app's thread

        assert len(app.screen_stack) == 1  # modal closed
        assert view.file_view.filepath == filepath
        assert view.pages.inputs.pipe_form.name.text == "loaded_name"
        name_widget = _field_widget(view.pages.inputs.pipe_form.name.renderer)
        assert isinstance(name_widget, Input)
        assert name_widget.value == "loaded_name"  # the real widget reflects it too


@pytest.mark.asyncio
async def test_open_and_quit_ask_before_they_discard_unsaved_changes(tmp_path: Path) -> None:
    donor = PipeMainView()
    donor.pages.inputs.pipe_form.name.text = "loaded_name"
    filepath = tmp_path / "state.pipe"
    donor.save_state(filepath)
    view = PipeMainView()
    _add_reference_to_signals(view, None)
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    form = view.pages.inputs.pipe_form

    async with app.run_test() as pilot:
        await pilot.pause()
        view._mark_saved()  # noqa: SLF001 (as the app's start does)
        form.name.text = "edited"
        await pilot.press("ctrl+o")
        await pilot.pause()
        await pilot.pause()
        file_input = app.screen.query_one(Input)
        file_input.focus()
        file_input.value = str(filepath)
        await pilot.pause()
        await pilot.press("enter")
        await app.workers.wait_for_complete()  # the picker's worker thread, done
        await pilot.pause()  # the question it handed to the app's thread
        screen = app.screen
        assert isinstance(screen, ComposeDialog)
        assert form.name.text == "edited"
        await pilot.click(screen.accept_button)
        await pilot.pause()
        assert form.name.text == "loaded_name"

        form.name.text = "edited again"
        await pilot.press("ctrl+q")
        await pilot.pause()
        screen = app.screen
        assert isinstance(screen, ComposeDialog)
        assert app.is_running
        await pilot.click(screen.accept_button)
        await pilot.pause()
        assert app.return_code is not None  # exited


@pytest.mark.asyncio
async def test_pick_file_action_hands_the_picked_file_over(tmp_path: Path) -> None:
    """Its picker blocks a worker thread, as Open's does: the app keeps driving the modal."""
    path = tmp_path / "notes.md"
    path.write_text("# Notes", encoding="utf-8")
    view = HelpMainView()
    _add_reference_to_signals(view, None)
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None

    async with app.run_test() as pilot:
        await pilot.pause()
        await pilot.press("ctrl+h")
        await pilot.pause()
        await pilot.pause()
        assert [type(s).__name__ for s in app.screen_stack] == ["Screen", "FileOpen"]
        file_input = app.screen.query_one(Input)
        file_input.focus()
        file_input.value = str(path)
        await pilot.pause()
        await pilot.press("enter")
        await app.workers.wait_for_complete()  # the action's worker thread, done
        await pilot.pause()  # what it handed back to the app's thread
        assert len(app.screen_stack) == 1
        assert view.help.text == "# Notes"


@pytest.mark.asyncio
async def test_an_app_without_studies_binds_no_file_menu_key() -> None:
    view = HelpViewerMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None

    async with app.run_test() as pilot:
        await pilot.pause()
        descriptions = [b.binding.description for b in app.screen.active_bindings.values()]
        assert "Open Help" in descriptions
        assert not {"New", "Open", "Save", "Save As"} & set(descriptions)


@pytest.mark.asyncio
async def test_open_file_action_can_be_cancelled_without_hanging() -> None:
    """Dismissing the picker (Escape) must resolve the worker cleanly, not hang.

    `TextualMainRenderer.open_file` blocks a worker thread on `call_from_thread`;
    if cancelling the modal didn't unblock it, the app would hang forever waiting
    for a path that's never coming.
    """
    view = PipeMainView()
    _add_reference_to_signals(view, None)
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None

    async with app.run_test() as pilot:
        await pilot.pause()
        await pilot.press("ctrl+o")
        await pilot.pause()
        await pilot.pause()
        assert len(app.screen_stack) == 2

        await pilot.press("escape")
        await app.workers.wait_for_complete()  # the action's worker thread, done
        await pilot.pause()  # what it handed back to the app's thread

        assert len(app.screen_stack) == 1
        assert view.file_view.filepath is None


@pytest.mark.asyncio
async def test_a_toolbar_shows_its_actions_above_the_pages_toolbar() -> None:
    view = ToolBarMainView()
    _add_reference_to_signals(view, None)
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None

    async with app.run_test() as pilot:
        await pilot.pause()
        toolbar, pages = app.query(ComposeToolbar)
        # docked at the top together, not over each other
        assert toolbar.region.y == 0
        assert pages.region.y == toolbar.region.bottom
        buttons = {str(button.label): button for button in toolbar.query(ComposeToolbarButton)}
        assert list(buttons) == ["Open", "Run", "Wrap"]

        await pilot.click(buttons["Run"])
        await pilot.pause()
        assert view.router.results.total.text == "Ran"
        await pilot.click(buttons["Wrap"])
        await pilot.pause()
        assert view.toolbar.wrap.is_checked
        assert buttons["Wrap"].variant == "primary"

        # the picker blocks its caller: run from the app's own thread, it would never show
        await pilot.click(buttons["Open"])
        # pushed by the action's worker thread
        await _wait_for_screen(pilot, FileSystemPickerScreen, DirectoryNavigation)
        assert [type(s).__name__ for s in app.screen_stack] == ["Screen", "FileOpen"]


async def _open_menu(pilot: Pilot[Any], button: Widget) -> ComposeMenuPopup:
    """Click a menu button, and get its list once on screen and laid out.

    The button opens the list from its own message, after the click: a slow machine takes more
    than one pause.
    """
    app = button.app
    await _click_laid_out(pilot, button)
    for _ in range(100):
        if isinstance(app.screen, ComposeMenuPopup) and app.screen.options.region.area > 0:
            break
        await pilot.pause()
    popup = app.screen
    assert isinstance(popup, ComposeMenuPopup)
    return popup


@pytest.mark.asyncio
async def test_a_menu_button_lists_its_shown_actions_under_it_and_runs_the_one_picked() -> None:
    view = MenuButtonMainView()
    more = view.actions.more
    more.reload.is_enabled = False
    more.preview.text = "Preview [/draft]"  # shown as it is, not read as Textual's markup
    more.wrap.is_visible = False
    app = _app_of(view)

    async with app.run_test() as pilot:
        button = _widget(more)
        popup = await _open_menu(pilot, button)
        options = [popup.options.get_option_at_index(i) for i in range(2)]
        assert [(str(o.prompt), o.disabled) for o in options] == [
            ("Reload", True),
            ("Preview [/draft]", False),
        ]
        assert popup.options.region.y == button.region.bottom  # under the button

        await pilot.click(popup.options, offset=(2, 2))  # Preview, under the border and Reload
        await pilot.pause()

        assert not isinstance(app.screen, ComposeMenuPopup)
        assert view.last.text == "Previewed"

        view.last.text = ""
        await _open_menu(pilot, button)
        await pilot.press("escape")
        await pilot.pause()
        assert not isinstance(app.screen, ComposeMenuPopup)
        await _open_menu(pilot, button)
        await pilot.click(offset=(app.size.width - 1, app.size.height - 1))  # outside the list
        await pilot.pause()

        assert not isinstance(app.screen, ComposeMenuPopup)
        assert view.last.text == ""

        # an entry hidden while the list shows it no longer runs, as Qt and the web refuse it
        popup = await _open_menu(pilot, button)
        more.preview.is_visible = False
        await pilot.click(popup.options, offset=(2, 2))
        await pilot.pause()
        assert not isinstance(app.screen, ComposeMenuPopup)
        assert view.last.text == ""


async def _ribbon_list(pilot: Pilot[Any], previous: object = None) -> list[str]:
    """Wait for a ribbon tab's list other than `previous`, laid out; get its entries' texts.

    The list opens from a message, or from the list closed before it: a slow machine takes
    more than one pause.
    """
    app = pilot.app

    def shown() -> bool:
        screen = app.screen
        return (
            isinstance(screen, ComposeRibbonPopup)
            and screen is not previous
            and screen.options.region.area > 0
        )

    await _wait_until(pilot, shown)
    popup = app.screen
    assert isinstance(popup, ComposeRibbonPopup)
    options = popup.options
    return [str(options.get_option_at_index(i).prompt) for i in range(options.option_count)]


async def _ribbon_list_closed(pilot: Pilot[Any]) -> None:
    """Wait for a ribbon tab's list to close, and for the app to take what it picked.

    Textual closes the list, then calls back what opened it, from that one's queue: the app,
    the screen or a button. A slow machine runs the test between the two.
    """
    app = pilot.app
    await _wait_until(pilot, lambda: not isinstance(app.screen, ComposeRibbonPopup))
    openers = [app, app.screen, *app.screen.query(ComposeToolbarButton)]
    ready: list[object] = []
    for opener in openers:
        opener.call_next(ready.append, opener)  # after the callback, already in the queue
    await _wait_until(pilot, lambda: len(ready) == len(openers))


@pytest.mark.asyncio
async def test_a_ribbon_shows_each_tab_as_a_button_listing_its_actions() -> None:
    view = RibbonMainView()
    ribbon = view.ribbon
    app = _app_of(view)

    async with app.run_test() as pilot:
        tools, row, _ = app.query(ComposeToolbar)
        # docked at the top, under the toolbar before it, as the fields' order
        assert (tools.region.y, row.region.y) == (0, tools.region.bottom)
        buttons = {str(button.label): button for button in row.query(ComposeToolbarButton)}
        assert list(buttons) == ["Project ▾", "Compute ▾", "Export ▾"]

        await _click_laid_out(pilot, buttons["Project ▾"])
        assert await _ribbon_list(pilot) == ["New", "Check", "Mesh"]
        popup = app.screen
        assert isinstance(popup, ComposeRibbonPopup)
        assert popup.options.region.y == buttons["Project ▾"].region.bottom  # under it
        # a line between the groups: Mesh one row further down
        await pilot.click(popup.options, offset=(2, 4))
        await _ribbon_list_closed(pilot)
        assert view.last.text == "Meshed"

        # neither a hidden action nor a hidden group's actions
        for hidden in (ribbon.project.geometry.mesh, ribbon.project.geometry):
            hidden.is_visible = False
            await _click_laid_out(pilot, buttons["Project ▾"])
            assert await _ribbon_list(pilot) == ["New", "Check"]
            await pilot.press("escape")
            await _ribbon_list_closed(pilot)
            hidden.is_visible = True

        # an entry enabled with its action and its group
        for disabled in (ribbon.project.geometry.mesh, ribbon.project.geometry):
            disabled.is_enabled = False
            await _click_laid_out(pilot, buttons["Project ▾"])
            await _ribbon_list(pilot)
            popup = app.screen
            assert isinstance(popup, ComposeRibbonPopup)
            options = [popup.options.get_option_at_index(index) for index in range(3)]
            assert [option.disabled for option in options] == [False, False, True]
            await pilot.press("escape")
            await _ribbon_list_closed(pilot)
            disabled.is_enabled = True

        ribbon.compute.title = "Solve"
        await pilot.pause()
        assert str(buttons["Compute ▾"].label) == "Solve ▾"


@pytest.mark.asyncio
async def test_f10_opens_the_ribbon_and_left_and_right_move_between_its_tabs() -> None:
    view = RibbonMainView()
    app = _app_of(view)

    async with app.run_test() as pilot:
        await pilot.pause()
        await pilot.press("f10")
        assert await _ribbon_list(pilot) == ["New", "Check", "Mesh"]
        previous = app.screen
        await pilot.press("right")
        assert await _ribbon_list(pilot, previous) == ["Run", "Results"]
        previous = app.screen
        await pilot.press("left")
        assert await _ribbon_list(pilot, previous) == ["New", "Check", "Mesh"]
        previous = app.screen
        await pilot.press("left")  # past the first tab, the last
        assert await _ribbon_list(pilot, previous) == ["Report"]
        previous = app.screen
        await pilot.press("right")  # past the last tab, the first
        assert await _ribbon_list(pilot, previous) == ["New", "Check", "Mesh"]
        previous = app.screen
        await pilot.press("right")
        assert await _ribbon_list(pilot, previous) == ["Run", "Results"]
        await pilot.press("enter")  # Run, highlighted first
        await _ribbon_list_closed(pilot)
        assert view.last.text == "Ran"

        await pilot.press("f10")
        await _ribbon_list(pilot)
        await pilot.press("f10")  # as a desktop's menu bar, F10 closes it too
        await _ribbon_list_closed(pilot)


@pytest.mark.asyncio
async def test_f10_and_the_arrows_skip_a_ribbon_s_tab_that_lists_nothing() -> None:
    view = RibbonMainView()
    ribbon = view.ribbon
    app = _app_of(view)

    async with app.run_test() as pilot:
        await pilot.pause()
        # a tab disabled, hidden or without an action to list: skipped, by F10 and the arrows
        ribbon.export.files.is_visible = False
        ribbon.project.is_visible = False
        await pilot.press("f10")
        assert await _ribbon_list(pilot) == ["Run", "Results"]
        await pilot.press("escape")
        await _ribbon_list_closed(pilot)
        ribbon.project.is_visible = True
        ribbon.project.is_enabled = False
        await pilot.press("f10")
        assert await _ribbon_list(pilot) == ["Run", "Results"]
        previous = app.screen
        await pilot.press("right")  # no other tab to open: the same one again
        assert await _ribbon_list(pilot, previous) == ["Run", "Results"]
        # its own tab disabled while its list shows: no tab left to open
        ribbon.compute.is_enabled = False
        await pilot.press("right")
        await _ribbon_list_closed(pilot)
        await pilot.press("f10")
        await pilot.pause()
        assert not isinstance(app.screen, ComposeRibbonPopup)

        # nothing to open in a hidden or disabled ribbon, whatever its tabs, by F10 or an arrow
        ribbon.project.is_enabled = True
        ribbon.compute.is_enabled = True
        for field in ("is_enabled", "is_visible"):
            await pilot.press("f10")
            await _ribbon_list(pilot)
            setattr(ribbon, field, False)
            await pilot.press("right")
            await _ribbon_list_closed(pilot)
            await pilot.press("f10")
            await pilot.pause()
            assert not isinstance(app.screen, ComposeRibbonPopup)
            setattr(ribbon, field, True)


@pytest.mark.asyncio
async def test_a_ribbon_s_open_list_refuses_an_action_stopped_since() -> None:
    view = RibbonMainView()
    compute = view.ribbon.compute
    app = _app_of(view)

    async with app.run_test() as pilot:
        await pilot.pause()
        for holder in (compute.run.run, compute.run, compute, view.ribbon):
            for field in ("is_enabled", "is_visible"):
                await pilot.press("f10")
                await _ribbon_list(pilot)
                previous = app.screen
                await pilot.press("right")
                assert await _ribbon_list(pilot, previous) == ["Run", "Results"]
                setattr(holder, field, False)
                await pilot.press("enter")  # Run, as the list still offers it
                await _ribbon_list_closed(pilot)
                assert view.last.text == ""
                setattr(holder, field, True)


@pytest.mark.asyncio
async def test_a_ribbon_action_s_key_works_only_while_its_group_and_tab_let_it() -> None:
    view = RibbonMainView()
    compute = view.ribbon.compute
    app = _app_of(view)

    async with app.run_test() as pilot:
        await pilot.pause()
        for holder in (compute.run, compute, view.ribbon):
            holder.is_enabled = False
            await pilot.press("ctrl+r")
            await pilot.pause()
            holder.is_enabled = True
            holder.is_visible = False
            await pilot.press("ctrl+r")
            await pilot.pause()
            assert view.last.text == ""
            holder.is_visible = True
        await pilot.press("ctrl+r")
        await _wait_until(pilot, lambda: view.last.text == "Ran")


@define_view
class _RunMenu(Menu):
    run: ActionView = Factory(ActionView)
    stop: ActionView = Factory(ActionView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.run.text = "Start"
        self.stop.text = "Stop"
        self.run.shortcut = "Ctrl+y"
        self.stop.shortcut = "Ctrl+Y"  # the same key


@define_view
class _RunMainView(MainView):
    run_menu: _RunMenu = Factory(_RunMenu)


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["is_visible", "is_enabled"])
async def test_a_key_that_two_actions_share_runs_the_one_shown_and_enabled(field: str) -> None:
    view = _RunMainView()
    run, stop = view.run_menu.run, view.run_menu.stop
    ran: list[str] = []
    run.triggered.connect(lambda: ran.append("Start"))
    stop.triggered.connect(lambda: ran.append("Stop"))
    setattr(stop, field, False)
    app = _app_of(view)

    def footer() -> list[str]:
        return [key.description for key in app.query(FooterKey) if key.key == "ctrl+y"]

    async with app.run_test() as pilot:
        await _wait_until(pilot, lambda: footer() == ["Start"])
        await pilot.press("ctrl+y")
        assert ran == ["Start"]

        setattr(stop, field, True)
        setattr(run, field, False)
        await _wait_until(pilot, lambda: footer() == ["Stop"])
        await pilot.press("ctrl+y")
        assert ran == ["Start", "Stop"]

        # none to run: the key does nothing
        setattr(stop, field, False)
        await pilot.press("ctrl+y")
        assert ran == ["Start", "Stop"]


@pytest.mark.asyncio
async def test_the_footer_shows_the_action_of_a_shared_key_as_its_ribbon_s_parts_change() -> None:
    view = RibbonMainView()
    project = view.ribbon.project
    view.ribbon.compute.run.run.shortcut = project.geometry.mesh.shortcut
    app = _app_of(view)

    def shows(label: str) -> bool:
        keys = app.screen_stack[0].query(FooterKey)
        return [key.description for key in keys if key.key == "ctrl+m"] == [label]

    async with app.run_test() as pilot:
        await _wait_until(pilot, lambda: shows("Mesh"))
        for holder in (project.geometry, project):
            for field in ("is_enabled", "is_visible"):
                for value, label in ((False, "Run"), (True, "Mesh")):
                    # the footer laid out, else that layout shows this change too
                    await pilot.pause(0.1)
                    setattr(holder, field, value)
                    await _wait_until(pilot, functools.partial(shows, label))

        # behind an open list, whose screen has no footer of its own
        await pilot.press("f10")
        await _ribbon_list(pilot)
        await pilot.pause(0.1)
        project.is_enabled = False
        await _wait_until(pilot, lambda: shows("Run"))


@define_view
class _EditorsMainView(MainView):
    """Eight views that each have a key of their own in the footer."""

    run_menu: _RunMenu = Factory(_RunMenu)
    first: TextEditorView = Factory(TextEditorView)
    second: TextEditorView = Factory(TextEditorView)
    third: TextEditorView = Factory(TextEditorView)
    fourth: TextEditorView = Factory(TextEditorView)
    fifth: TextEditorView = Factory(TextEditorView)
    sixth: TextEditorView = Factory(TextEditorView)
    seventh: TextEditorView = Factory(TextEditorView)
    eighth: TextEditorView = Factory(TextEditorView)


@pytest.mark.asyncio
async def test_the_footer_makes_its_keys_once_for_a_burst_of_changes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    view = _EditorsMainView()
    app = _app_of(view)
    builds: list[object] = []
    reports: list[object] = []
    answers: list[object] = []
    compose, report, answer = Footer.compose, Footer.bindings_changed, ComposeFooter.recompose

    def counted_compose(footer: Footer) -> ComposeResult:
        builds.append(footer)
        return compose(footer)

    def counted_report(footer: Footer, screen: Screen[Any]) -> None:
        reports.append(footer)
        report(footer, screen)

    async def counted_answer(footer: ComposeFooter) -> None:
        await answer(footer)
        answers.append(footer)

    monkeypatch.setattr(Footer, "compose", counted_compose)
    monkeypatch.setattr(Footer, "bindings_changed", counted_report)
    monkeypatch.setattr(ComposeFooter, "recompose", counted_answer)

    def shows(label: str) -> bool:
        # each report answered: a label can show while others wait to make the keys again
        return len(answers) == len(reports) and label in [
            key.description for key in app.query(FooterKey)
        ]

    async with app.run_test() as pilot:
        await _wait_until(pilot, lambda: shows("Start"))
        # each editor reports its keys several times as the app starts, in a few bursts
        assert len(builds) < 8

        builds.clear()
        for step in range(30):
            view.run_menu.run.text = f"Start {step}"
        await _wait_until(pilot, lambda: shows("Start 29"))
        assert len(builds) < 8


@pytest.mark.asyncio
async def test_the_footer_shows_a_change_made_while_it_makes_its_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    view = _RunMainView()
    run = view.run_menu.run
    app = _app_of(view)
    mount_all = Footer.mount_all

    def changed_before_mount(footer: Footer, widgets: Any) -> AwaitMount:
        # the keys are read, not shown yet
        if run.text == "Again":
            run.text = "Last"
        return mount_all(footer, widgets)

    async with app.run_test() as pilot:
        await _wait_until(pilot, lambda: len(app.query(FooterKey)) > 0)
        monkeypatch.setattr(Footer, "mount_all", changed_before_mount)
        run.text = "Again"
        await _wait_until(
            pilot, lambda: "Last" in [key.description for key in app.query(FooterKey)]
        )


@pytest.mark.asyncio
async def test_the_next_app_of_a_process_has_its_own_keys_only() -> None:
    async def run_until_the_footer_shows() -> None:
        app = _app_of(_RunMainView())
        async with app.run_test() as pilot:
            await _wait_until(pilot, lambda: len(app.query(FooterKey)) > 0)

    # File's Exit has Ctrl+Q, a key of Textual's own, whose list its apps share
    await run_until_the_footer_shows()
    await run_until_the_footer_shows()


@pytest.mark.asyncio
async def test_a_menu_button_s_entry_keys_work_only_while_it_is_enabled_and_shown() -> None:
    view = MenuButtonMainView()
    more = view.actions.more
    app = _app_of(view)

    async with app.run_test() as pilot:
        await pilot.pause()
        more.is_enabled = False
        await pilot.press("ctrl+r")
        await pilot.pause()
        more.is_enabled = True
        more.is_visible = False
        await pilot.press("ctrl+r")
        await pilot.pause()
        assert view.last.text == ""
        more.is_visible = True
        await pilot.press("ctrl+r")
        await pilot.pause()
        assert view.last.text == "Reloaded"


@pytest.mark.asyncio
async def test_the_language_menu_shortcut_relabels_the_widgets() -> None:
    view = PipeMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None

    async with app.run_test() as pilot:
        await pilot.pause()
        await pilot.press("ctrl+shift+f")
        await pilot.pause()

        assert view.language == "fr"
        assert app.title == "Formulaire de conduite"
        main_pipe = view.pages.inputs.pipe_form.main_pipe.renderer
        assert isinstance(main_pipe, TextualWidgetRenderer)
        assert main_pipe.widget is not None
        assert main_pipe.widget.border_title == "Conduite principale"


@pytest.mark.asyncio
async def test_an_action_s_shortcut_icon_and_data_change_while_the_app_runs() -> None:
    view = DialogsMainView()
    clear = view.edit_menu.clear  # Ctrl+L opens the confirmation
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None

    async def opens(key: str) -> bool:
        await pilot.press(key)
        await pilot.pause()
        is_open = isinstance(app.screen, ComposeDialog)
        if is_open:
            await pilot.press("escape")
            await pilot.pause()
        return is_open

    async with app.run_test() as pilot:
        await pilot.pause()
        clear.icon = "clear.svg"  # nothing shows it, nor the data
        clear.data = "names"
        clear.shortcut = "Ctrl+k"
        await pilot.pause()
        assert [await opens("ctrl+l"), await opens("ctrl+k")] == [False, True]
        clear.shortcut = None
        await pilot.pause()
        assert not await opens("ctrl+k")
        clear.shortcut = "Ctrl+j"  # an action bound to no key at first gets one
        await pilot.pause()
        assert await opens("ctrl+j")


@pytest.mark.asyncio
async def test_save_file_action_saves_under_the_extension_the_name_lacks(tmp_path: Path) -> None:
    view = PipeMainView()
    view.pages.inputs.pipe_form.name.text = "saved_name"
    _add_reference_to_signals(view, None)
    app = _app_of(view)
    typed = tmp_path / "out"  # no extension: the renderer adds the study's
    saved: list[bool] = []
    view.saved.connect(lambda: saved.append(typed.with_suffix(".pipe").exists()))

    async with app.run_test() as pilot:
        await pilot.pause()
        await pilot.press("ctrl+s")
        await pilot.pause()
        await pilot.pause()
        file_input = app.screen.query_one(Input)
        file_input.focus()
        file_input.value = str(typed)
        await pilot.pause()
        await pilot.press("enter")
        await app.workers.wait_for_complete()  # the action's worker thread, done
        await pilot.pause()  # what it handed back to the app's thread

        assert len(app.screen_stack) == 1  # modal closed
        assert view.file_view.filepath == typed.with_suffix(".pipe")
        assert "saved_name" in typed.with_suffix(".pipe").read_text()
        assert saved == [True]


@define_view
class _TwinShortcutsMainView(MainView):
    """Two actions sharing a key: an app's own mistake, or a key given back and forth."""

    app_title = "Twins"
    extension = ".twins"

    first: ActionView = Factory(lambda: ActionView(text="First", shortcut="Ctrl+e"))
    second: ActionView = Factory(lambda: ActionView(text="Second", shortcut="Ctrl+e"))


@pytest.mark.asyncio
async def test_the_shortcuts_of_disabled_actions_do_nothing_until_they_are_enabled() -> None:
    view = _TwinShortcutsMainView()
    view.second.shortcut = "Ctrl+y"
    app = _app_of(view)
    triggered: list[str] = []
    view.first.triggered.connect(lambda: triggered.append("custom"))
    view.file_menu.new.triggered.connect(lambda: triggered.append("new"))
    view.file_menu.open_file.triggered.connect(lambda: triggered.append("open"))

    async with app.run_test() as pilot:
        await pilot.pause()
        for action in (view.first, view.file_menu.new, view.file_menu.open_file):
            action.is_enabled = False
        await pilot.pause()
        await pilot.press("ctrl+e", "ctrl+n", "ctrl+o")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert triggered == []

        view.first.is_enabled = True
        await pilot.press("ctrl+e")
        await pilot.pause()
        assert triggered == ["custom"]


@pytest.mark.asyncio
async def test_a_key_moved_off_an_action_still_runs_the_other_bound_to_it() -> None:
    view = _TwinShortcutsMainView()
    app = _app_of(view)
    triggered: list[str] = []
    view.first.triggered.connect(lambda: triggered.append("first"))
    view.second.triggered.connect(lambda: triggered.append("second"))

    async with app.run_test() as pilot:
        await pilot.pause()
        view.first.shortcut = "Ctrl+r"
        await pilot.pause()
        await pilot.press("ctrl+e")
        await pilot.pause()

        assert triggered == ["second"]


@pytest.mark.asyncio
async def test_ctrl_q_quits_through_the_exit_action() -> None:
    view = HelpMainView()
    _add_reference_to_signals(view, None)
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    exits: list[None] = []
    view.file_menu.exit_app.triggered.connect(lambda: exits.append(None))

    async with app.run_test() as pilot:
        await pilot.pause()
        await pilot.press("ctrl+q")
        await pilot.pause()

    assert exits == [None]
    assert app.return_code == 0


@pytest.mark.asyncio
async def test_ctrl_q_asks_before_it_stops_a_calculation_without_a_file_menu() -> None:
    view = HelpViewerMainView()
    release = threading.Event()

    def solve(_job: Job[None]) -> None:
        assert release.wait(_TIMEOUT)

    solver = view.jobs.task(solve, asks_before_close=True)
    view.render(RendererType.TEXTUAL)
    app = _app_of(view)
    try:
        async with app.run_test() as pilot:
            await pilot.pause()
            solver.start()
            await pilot.press("ctrl+q")
            await _wait_until(pilot, lambda: isinstance(app.screen, ComposeDialog))
            assert app.is_running
            assert solver.is_running
            screen = app.screen
            assert isinstance(screen, ComposeDialog)
            over = threading.Event()
            view.jobs.after_workers(over.set)
            await _click_laid_out(pilot, screen.accept_button)
            await _wait_until(pilot, lambda: app.return_code is not None)  # exited
            assert not solver.is_running
            release.set()
            assert await asyncio.to_thread(over.wait, _TIMEOUT)  # the thread that the exit left
    finally:
        release.set()


@pytest.mark.asyncio
async def test_ctrl_q_cancels_the_jobs_of_an_app_without_a_file_menu() -> None:
    view = HelpViewerMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None

    released = threading.Event()  # the job ends once the app has exited
    over = threading.Event()
    results: list[bool] = []

    try:
        async with app.run_test() as pilot:
            await pilot.pause()
            job = view.jobs.start(lambda _job: released.wait(_TIMEOUT))
            job.finished.connect(results.append)
            view.jobs.after_workers(over.set)
            await pilot.press("ctrl+q")
            await pilot.pause()
            assert job.is_canceled
    finally:
        released.set()
    # off the loop: `run_test` keeps the app's loop, which takes the job's end
    assert await asyncio.to_thread(over.wait, _TIMEOUT)
    assert not app.is_running
    assert results == []  # the view's close dropped the job
    assert app.return_code == 0
