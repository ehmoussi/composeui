"""Tests of the Textual main view, router and sidebar."""

from __future__ import annotations

import pytest

pytest.importorskip("textual")
pytest.importorskip("textual_fspicker")

import contextlib
import sqlite3
from typing import TYPE_CHECKING, Any

from attrs import Factory
from textual.widgets import (
    Button,
    Input,
    ProgressBar,
)
from textual_fspicker import FileSave
from textual_fspicker.parts import DirectoryNavigation

from composeui.core.application import _add_reference_to_signals
from composeui.core.model import DatabaseVersionError
from composeui.core.registry import RendererType
from composeui.core.sqlitemodel import DatabaseModel, SqliteDatabase, SqliteTable, shared, table
from composeui.core.view import (
    ButtonView,
    MainView,
    PageNavigation,
    StreamContent,
    child,
    define_view,
)
from composeui.textualcore._renderers.actions import TextualActionRenderer
from composeui.textualcore._renderers.navigation import TextualMainRenderer
from composeui.textualcore.textualrenderer import TextualWidgetRenderer
from composeui.textualcore.widgets.composedialog import ComposeDialog
from composeui.textualcore.widgets.composemenubutton import ComposeMenuPopup
from composeui.textualcore.widgets.composesidebar import ComposeSidebar
from composeui.textualcore.widgets.composetoolbar import ComposeInnerToolbar, ComposeToolbarButton
from tests.dialogs import ClearDialog
from tests.downloading import ReportMainView
from tests.innerpages import ResultPages, inner_pages_view
from tests.opening import HELP_URL, OpeningMainView
from tests.pages import PagesMainView, PagesRouter
from tests.sidebar import SidebarMainView, SideListMainView
from tests.textualcore.support import (
    _app_of,
    _click_laid_out,
    _names,
    _wait_for_screen,
    _wait_until,
    _widget,
)

if TYPE_CHECKING:
    from pathlib import Path

    from composeui.core.jobs import Job


@pytest.mark.asyncio
async def test_the_toolbar_shows_one_page_at_a_time() -> None:
    view = PagesMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    name = view.router.inputs.name.renderer
    total = view.router.results.total.renderer
    assert isinstance(name, TextualWidgetRenderer)
    assert isinstance(total, TextualWidgetRenderer)
    assert name.widget is not None
    assert total.widget is not None

    async with app.run_test() as pilot:
        await pilot.pause()
        buttons = {str(button.label): button for button in app.query(ComposeToolbarButton)}
        assert list(buttons) == ["Inputs", "Results"]
        assert buttons["Inputs"].variant == "primary"
        assert name.widget.region.height > 0
        assert total.widget.region.height == 0

        await pilot.click(buttons["Results"])
        await pilot.pause()
        assert view.router.current_route == "results"
        assert total.widget.region.height > 0
        assert name.widget.region.height == 0
        assert buttons["Results"].variant == "primary"
        assert buttons["Inputs"].variant == "default"

        view.router.navigate("inputs")  # from app code
        await pilot.pause()
        assert name.widget.region.height > 0
        assert buttons["Inputs"].variant == "primary"


@define_view
class _DialogPagesMainView(PagesMainView):
    confirm_clear: ClearDialog = Factory(ClearDialog)


@pytest.mark.asyncio
async def test_back_and_forward_keys_show_again_the_pages_shown_before_but_not_under_a_dialog() -> (
    None
):
    view = _DialogPagesMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    router = view.router

    async with app.run_test() as pilot:
        router.navigate("results", {"run": "1"})
        router.navigate("results", {"run": "2"})
        router.navigate("results", {"run": "3"}, replace=True)  # in place of run 2
        await pilot.press("alt+left")
        assert (router.current_route, router.current_query) == ("results", {"run": "1"})
        await pilot.pause()
        total = _widget(router.results.total)
        assert total.region.height > 0
        await pilot.press("alt+left")
        assert router.current_route == "inputs"
        await pilot.pause()
        assert _widget(router.inputs.name).region.height > 0
        assert total.region.height == 0
        await pilot.press("alt+right")
        assert (router.current_route, router.current_query) == ("results", {"run": "1"})

        # the page behind a dialog stays: the dialog's answer may be about it. A binding
        # with priority would reach past it
        view.confirm_clear.open()
        await pilot.pause()
        assert isinstance(app.screen, ComposeDialog)
        await pilot.press("alt+left")
        assert (router.current_route, router.current_query) == ("results", {"run": "1"})
        view.confirm_clear.is_visible = False
        await pilot.pause()
        await pilot.press("alt+right")
        assert (router.current_route, router.current_query) == ("results", {"run": "3"})


@pytest.mark.asyncio
async def test_a_sidebar_is_a_column_left_of_the_pages_whatever_the_page() -> None:
    view = SidebarMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    widgets = [
        renderer.widget
        for renderer in (
            view.sidebar.renderer,
            view.sidebar.create.renderer,
            view.router.inputs.submit.renderer,
            view.router.results.progress.renderer,
        )
        if isinstance(renderer, TextualWidgetRenderer)
    ]
    sidebar, create, submit, progress = widgets
    assert isinstance(sidebar, ComposeSidebar)
    assert isinstance(create, Button)
    assert isinstance(submit, Button)
    assert isinstance(progress, ProgressBar)

    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        assert str(sidebar.title.render()) == "New record"
        assert create in sidebar.walk_children()
        assert sidebar.region.right <= submit.region.x  # on the pages' left

        view.router.navigate("results")
        await pilot.pause()
        assert create.region.area > 0  # still shown, beside the other page
        assert sidebar.region.right <= progress.region.x
        view.sidebar.title = ""
        await pilot.pause()
        assert not sidebar.title.display  # no empty heading


@pytest.mark.asyncio
async def test_a_sidebar_retracts_to_a_strip_by_its_arrow_and_back() -> None:
    view = SidebarMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    widgets = [
        renderer.widget
        for renderer in (view.sidebar.renderer, view.sidebar.create.renderer)
        if isinstance(renderer, TextualWidgetRenderer)
    ]
    sidebar, create = widgets
    assert isinstance(sidebar, ComposeSidebar)
    assert isinstance(create, Button)
    toggles: list[bool] = []
    view.sidebar.toggled.connect(toggles.append)

    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        width = sidebar.region.width
        await pilot.click(sidebar.toggle)
        await pilot.pause()
        assert (view.sidebar.is_expanded, toggles) == (False, [False])
        assert create.region.area == 0
        assert sidebar.region.width < width / 4  # a strip: the pages take the room
        assert sidebar.toggle.region.area > 0  # its arrow brings it back
        assert not sidebar.title.display

        sidebar.toggle.focus()
        await pilot.press("enter")
        await pilot.pause()
        assert (view.sidebar.is_expanded, toggles) == (True, [False, True])
        assert create.region.area > 0
        view.sidebar.is_expanded = False  # set in code: retracted, and not reported
        await pilot.pause()
        assert create.region.area == 0
        assert toggles == [False, True]


@pytest.mark.asyncio
async def test_a_retracted_sidebar_hides_the_pages_it_lists() -> None:
    view = SideListMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    renderer = view.router.results.action.renderer
    assert isinstance(renderer, TextualActionRenderer)
    entry = renderer.button
    assert entry is not None

    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        assert entry.region.area > 0
        view.sidebar.is_expanded = False
        await pilot.pause()
        assert entry.region.area == 0  # not over the strip's arrow
        view.sidebar.is_expanded = True
        await pilot.pause()
        assert entry.region.area > 0


@pytest.mark.asyncio
async def test_an_app_s_files_are_saved_where_the_user_picks_one_dialog_at_a_time(
    tmp_path: Path,
) -> None:
    view = ReportMainView()
    view.status_bar.timeout = 0  # no timer clearing the message after the test
    _add_reference_to_signals(view, None)  # as the app does
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None

    def asked() -> list[str]:
        """Get the name that each save dialog open offers."""
        assert app is not None
        return [screen.query_one(Input).value for screen in app.screen_stack[1:]]

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.click(_widget(view.export))
        view.download("second.txt", b"second")  # while the first dialog is open
        await pilot.pause()
        assert asked() == ["report é.csv"]
        app.screen.dismiss(tmp_path / "a.csv")  # as the dialog's Save button does
        await pilot.pause()
        assert asked() == ["second.txt"]
        app.screen.dismiss(None)  # Cancel
        await pilot.pause()
        assert asked() == []
        saved = view.status_bar.message
        files = _names(tmp_path)  # the second cancelled

        view.report = StreamContent(lambda sink: sink.write(b"streamed"))  # written in a job
        # clicked again: once it takes a click
        await _click_laid_out(pilot, _widget(view.export))
        await _wait_for_screen(pilot, FileSave, DirectoryNavigation)
        app.screen.dismiss(tmp_path / "b.csv")
        for _ in range(100):  # until the job's outcome reaches the status bar
            if view.status_bar.message == "Saved b.csv.":
                break
            await pilot.pause(0.05)

    assert files == ["a.csv"]
    assert saved == "Saved a.csv."
    assert view.status_bar.message == "Saved b.csv."
    assert (tmp_path / "b.csv").read_bytes() == b"streamed"


@pytest.mark.parametrize("is_web", [False, True])
@pytest.mark.asyncio
async def test_a_url_opens_in_textual_serve_s_browser_else_on_the_desktop(
    monkeypatch: pytest.MonkeyPatch, *, is_web: bool
) -> None:
    launched: list[str] = []
    monkeypatch.setattr("composeui.core._views.main.launch", launched.append)
    monkeypatch.setattr("composeui.core.client._Current.capabilities", None)  # local
    view = OpeningMainView()
    _add_reference_to_signals(view, None)  # as the app does
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    tabs: list[str] = []

    async with app.run_test() as pilot:
        await pilot.pause()
        # what textual-serve's driver tells: the app shows in the user's browser
        monkeypatch.setattr(type(app._driver), "is_web", is_web)  # noqa: SLF001 (Textual's driver)
        monkeypatch.setattr(app, "open_url", lambda url, **_kw: tabs.append(url))
        await pilot.click(_widget(view.help))
        await pilot.pause()

    assert (tabs, launched) == (([HELP_URL], []) if is_web else ([], [HELP_URL]))


class _Runs(SqliteTable):
    create = "CREATE TABLE run(name TEXT NOT NULL);"


@define_view
class _RunsMainView(MainView):
    read: ButtonView = child(ButtonView, text="Read")


@pytest.mark.asyncio
@pytest.mark.parametrize("in_a_job", [True, False])
async def test_a_read_refused_by_an_upgraded_database_is_told_for_a_job_else_ends_the_app(
    tmp_path: Path, *, in_a_job: bool
) -> None:
    path = tmp_path / "runs.sqlite"

    class Data(SqliteDatabase):  # its own: the process keeps one per class
        runs = table(_Runs)

    class Model(DatabaseModel):
        data = shared(Data, location=path)

    view = _RunsMainView()
    app = _app_of(view)
    with contextlib.closing(Model()) as model:

        def read(_job: Job[Any, Any] | None = None) -> None:
            model.data.runs.fetch_column("SELECT name FROM run")

        def click() -> None:
            if in_a_job:
                view.jobs.start(read)
            else:
                read()

        view.read.clicked.connect(click)
        with contextlib.closing(sqlite3.connect(path)) as newer:
            newer.execute("PRAGMA user_version = 2")

        ends = contextlib.nullcontext() if in_a_job else pytest.raises(DatabaseVersionError)
        with ends:
            async with app.run_test() as pilot:
                await _click_laid_out(pilot, _widget(view.read))
                if in_a_job:
                    await _wait_until(pilot, lambda: "Restart the app" in view.notification.message)
                else:
                    await _wait_until(pilot, lambda: not app.is_running)


@pytest.mark.asyncio
async def test_the_key_of_a_page_inside_a_page_works_while_the_outer_one_shows() -> None:
    view = inner_pages_view(ResultPages)
    router = view.router
    router.results.pages.pages[1].action.shortcut = "Ctrl+G"
    app = _app_of(view)
    async with app.run_test() as pilot:
        await pilot.press("ctrl+g")
        assert router.current_path == "home"
        router.navigate("results")
        await pilot.pause()
        await pilot.press("ctrl+g")
        assert router.current_path == "results/charts/pressure"
        await pilot.press("alt+left")
        assert router.current_path == "results/tables"


@pytest.mark.asyncio
async def test_a_page_disabled_since_the_breadcrumb_listed_it_is_not_shown() -> None:
    view = inner_pages_view(ResultPages)
    router = view.router
    router.navigate("results")
    app = _app_of(view)
    async with app.run_test() as pilot:
        await pilot.pause()
        button = [button for button in app.query(ComposeToolbarButton) if button.display][-1]
        button.focus()
        await pilot.press("enter")
        await pilot.pause()
        assert isinstance(app.screen, ComposeMenuPopup)
        router.results.pages.pages[1].action.is_enabled = False  # e.g. by a job
        await pilot.press("down", "enter")
        await pilot.pause()
        assert not isinstance(app.screen, ComposeMenuPopup)
        assert router.current_path == "results/tables"

        await pilot.press("enter", "escape")  # closed without a page picked
        await pilot.pause()
        assert router.current_path == "results/tables"


@define_view
class _NoEntriesPages(PagesRouter):
    navigation = PageNavigation.NONE


@define_view
class _NoEntriesMainView(MainView):
    app_title = "No entries"
    extension = ".none"

    router: _NoEntriesPages = child(_NoEntriesPages)


@pytest.mark.asyncio
async def test_a_router_without_navigation_shows_its_pages_and_no_entry() -> None:
    view = _NoEntriesMainView()
    app = _app_of(view)
    async with app.run_test() as pilot:
        assert len(app.query(ComposeToolbarButton)) == 0
        view.router.navigate("results")
        await pilot.pause()
        assert _widget(view.router.results.total).region.height > 0


@pytest.mark.asyncio
async def test_the_page_shown_is_bold_at_the_end_of_the_breadcrumb_only() -> None:
    view = inner_pages_view(ResultPages)
    app = _app_of(view)

    def bold() -> list[str]:
        trail = app.query(ComposeInnerToolbar).last()
        buttons = trail.query(ComposeToolbarButton)
        return [str(each.label) for each in buttons if each.display and each.styles.text_style.bold]

    async with app.run_test() as pilot:
        view.router.navigate("results/charts/flow")
        await pilot.pause()
        assert bold() == ["Flow ▾"]
        view.router.navigate("results/tables")
        await pilot.pause()
        assert bold() == ["Tables ▾"]
