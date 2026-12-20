"""Tests for the example apps as programs: each starts as the examples guide says."""

from __future__ import annotations

import importlib
import re
import time
import weakref
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

import pytest
from attrs import Factory

from composeui.core.application import BACKEND_VARIABLE, Application
from composeui.core.registry import RendererType
from composeui.core.view import DialogView, MainView, PageView, Router, View, define_view
from examples.studyinputs import PATH, StudyInputsMainView

if TYPE_CHECKING:
    from collections.abc import Iterator

    from composeui.webcore.session import WebSession
    from composeui.webcore.webrenderer import WebRenderer

_GUIDE = Path(__file__).parent.parent / "docs" / "examples-guide.md"


def _guide_backends() -> Iterator[tuple[str, str]]:
    """Get each example's module and default backend, as the guide's overview lists them."""
    overview = _GUIDE.read_text(encoding="utf-8").split("## Overview", 1)[1].split("\n## ", 1)[0]
    for match in re.finditer(
        r"^\| \[`([\w/]+)\.py`\]\([^)]*\) \| ([\w ]+) \|", overview, re.MULTILINE
    ):
        # a module of `examples`, or of one of its theme's folders, such as `earthquakes/`
        yield (
            match[1].replace("/", "."),
            match[2].removesuffix(" only"),
        )  # "web only": `WebApplication`


@pytest.mark.parametrize(("module", "backend"), list(_guide_backends()))
def test_each_example_starts_on_the_backend_the_examples_guide_lists(
    module: str, backend: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    started: list[tuple[str, Any]] = []
    for renderer_type in RendererType:
        applications = pytest.importorskip(renderer_type.value.applications)
        name = renderer_type.name.lower()
        for application in (applications.APPLICATION, applications.MODEL_APPLICATION):
            # the app's own loop is out of scope: which backend starts it is the point
            monkeypatch.setattr(
                application, "run", lambda app, name=name: started.append((name, app))
            )
    monkeypatch.setattr("sys.argv", [module])  # no --backend: the example's default
    monkeypatch.setenv(BACKEND_VARIABLE, "")
    monkeypatch.delenv(BACKEND_VARIABLE)

    importlib.import_module(f"examples.{module}").main()

    ((name, app),) = started
    model = getattr(app, "model", None)
    if model is not None:
        model.close()
    assert name == backend


def _web_sessions(
    monkeypatch: pytest.MonkeyPatch, *kept_pages: Optional[int]
) -> Iterator[tuple[tuple[WebSession, Router], ...]]:
    """Get web sessions of each example whose main view has pages, as the guide starts it.

    One for each of `kept_pages` (`WebSettings.kept_pages`), each with its router.
    """
    applications = pytest.importorskip("composeui.webcore.webapplication")
    session_module = pytest.importorskip("composeui.webcore.session")
    started: list[Any] = []
    for application in (applications.APPLICATION, applications.MODEL_APPLICATION):
        monkeypatch.setattr(
            application,
            "run",
            lambda app: started.append(app),  # noqa: PLW0108 (a built-in method takes no app)
        )
    for module, _backend in _guide_backends():
        monkeypatch.setattr("sys.argv", [module, "--backend", "web"])
        started.clear()
        importlib.import_module(f"examples.{module}").main()
        for app in started:
            sessions: list[tuple[WebSession, Any]] = []  # None for an app without pages
            for kept in kept_pages:
                main_view, model = app._new_session()  # noqa: SLF001 (what each browser gets)
                session = session_module.WebSession(main_view, model, kept_pages=kept)
                router = next((v for v in main_view.children_views if hasattr(v, "pages")), None)
                sessions.append((session, router))
            if all(router is not None for _session, router in sessions):
                for session, _router in sessions:
                    _wait_for_loads(session)
                yield tuple(sessions)
            for session, _router in sessions:
                session.close()


def _wait_for_loads(session: WebSession) -> None:
    """Wait for the jobs that `session` starts with, which fill its pages.

    A job's thread ends it under the session's lock, after its callbacks: the next page read
    shows what they did.
    """
    deadline = time.monotonic() + 10
    while session.main_view.jobs.is_running and time.monotonic() < deadline:
        time.sleep(0.01)
    assert not session.main_view.jobs.is_running


def _views_in(page: PageView) -> list[View]:
    """Get the views of `page`, without its dialogs, which the page draws apart."""
    views: list[View] = []
    left: list[View] = list(page.content_views)
    while len(left) > 0:
        view = left.pop()
        if not isinstance(view, DialogView):
            views.append(view)
            # the entry that shows a page is in no page
            left.extend(view.content_views if isinstance(view, PageView) else view.children_views)
    return views


def _apart_from(page: PageView, renderers: Any) -> list[str]:
    """Get the ids of the web renderers in `page` that don't lead to it by their `parent`."""
    apart = []
    for view in _views_in(page):
        for renderer in renderers._own_renderers(view):  # noqa: SLF001 (a form row has several)
            holder = renderer
            while holder not in {None, page.renderer}:
                holder = holder.parent
            if holder is None:
                apart.append(renderer.widget_id)
    return apart


def test_the_web_renderers_of_an_example_s_page_lead_to_the_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # what isn't in the page's renderers takes events, and sends its changes, whatever page shows
    renderers = pytest.importorskip("composeui.webcore.webrenderer")
    checked = 0
    for ((_session, router),) in _web_sessions(monkeypatch, None):
        for page in router.pages:
            router.navigate(page.route)
            checked += len(_views_in(page))
            assert _apart_from(page, renderers) == []
    assert checked > 0


@define_view
class _SamplePage(PageView):
    route = "sample"
    page_title = "Sample"

    sample: Optional[View] = None


@define_view
class _SampleRouter(Router):
    first: _SamplePage = Factory(_SamplePage)


@define_view
class _SampleMainView(MainView):
    app_title = "Sample"
    extension = ".sample"

    router: _SampleRouter = Factory(_SampleRouter)


def test_the_web_renderers_of_each_view_of_the_widget_catalog_lead_to_its_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pytest.importorskip("numpy")  # the mesh view's sample
    renderers = pytest.importorskip("composeui.webcore.webrenderer")
    session_module = pytest.importorskip("composeui.webcore.session")
    monkeypatch.syspath_prepend(str(_GUIDE.parent))
    previews = importlib.import_module("widget_previews")
    apart = {}
    for name, make_sample in previews._SAMPLES.items():  # noqa: SLF001 (the catalog's own)
        main_view = _SampleMainView()
        main_view.router.first.sample = make_sample()
        session = session_module.WebSession(main_view)
        apart[name] = _apart_from(main_view.router.first, renderers)
        session.close()

    assert len(apart) > 0
    assert {name: views for name, views in apart.items() if len(views) > 0} == {}


def _comparable(session: WebSession, page: str) -> str:
    """Get `page` without what differs between two sessions: its tag and its counter's numbers."""
    numbers: dict[str, str] = {}
    return re.sub(
        r"\b(cui|item)-0\d+",
        lambda found: numbers.setdefault(found[0], f"{found[1]}-{len(numbers)}"),
        page.replace(session.page_tag, ""),
    )


def _gone_and_held(
    session: WebSession, renderers: list[weakref.ref[WebRenderer[Any]]]
) -> tuple[int, int]:
    """Count those of `renderers` that are gone, and those out of `session` that aren't."""
    left = [renderer() for renderer in renderers]
    kept = {id(renderer) for renderer in session.renderers.values()}
    return left.count(None), sum(r is not None and id(r) not in kept for r in left)


def test_an_example_s_pages_show_the_same_once_freed_and_built_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """What a renderer keeps and its view doesn't is lost with it: each page is compared."""
    freed = 0
    for (kept, kept_router), (freeing, router) in _web_sessions(monkeypatch, None, 2):
        for _round in range(2):
            for page in router.pages:
                before = [weakref.ref(renderer) for renderer in freeing.renderers.values()]
                assert kept.open_route(page.route)
                assert freeing.open_route(page.route)

                shown = _comparable(freeing, freeing.page_html())

                assert shown == _comparable(kept, kept.page_html())
                # a widget freed goes at once, without the garbage collector
                gone, held = _gone_and_held(freeing, before)
                assert held == 0
                freed += gone
        assert kept_router.current_route == router.current_route
    assert freed > 0


def test_the_hello_app_s_age_may_be_left_empty() -> None:
    hello = pytest.importorskip("examples.webhello")  # a web app: the web extra
    age = hello.HelloMainView().form.age
    age.value = 12.0
    age.run_validator()

    age.value = None  # cleared by the user
    age.run_validator()

    assert age.log_message == ""


def test_the_study_inputs_read_their_paths_from_the_study_on_the_command_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("sys.argv", ["studyinputs", "--study", str(tmp_path)])
    app = Application(build_main_view=StudyInputsMainView)
    app.run()
    files = app.main_view.files
    widget = files.cell_widget(0, PATH)
    assert widget is not None
    assert widget.path(files.rows[0][PATH]) == tmp_path / "inputs" / "mesh.med"
    # without it: from the folder the app started in
    monkeypatch.chdir(tmp_path / "..")
    monkeypatch.setattr("sys.argv", ["studyinputs"])
    app = Application(build_main_view=StudyInputsMainView)
    app.run()
    files = app.main_view.files
    widget = files.cell_widget(0, PATH)
    assert widget is not None
    assert widget.start_folder() == Path.cwd()
