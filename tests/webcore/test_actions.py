"""Tests of the web actions, menus and toolbars."""

from __future__ import annotations

import json
import re
import sys
import threading
import time
from html import unescape
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

import pytest
from typing_extensions import override

pytest.importorskip("starlette")
# Starlette's test client: httpx2, which needs Python 3.11, or httpx before it
pytest.importorskip("httpx2" if sys.version_info >= (3, 11) else "httpx")

import attrs
from attrs import Factory

from composeui.core._views.actions import SaveAsAction
from composeui.core.application import WebSettings
from composeui.core.registry import RendererType
from composeui.core.study import UNSAVABLE_MESSAGE
from composeui.core.view import (
    ActionView,
    ColorScheme,
    FileMenu,
    LogType,
    MainView,
    Menu,
    PageView,
    Router,
    SeparatorAction,
    child,
    define_view,
)
from composeui.webcore import uploads
from composeui.webcore._renderers.navigation import WebMainRenderer
from composeui.webcore.changes import collect_dirty
from composeui.webcore.session import WebSession
from composeui.webcore.webapplication import WebApplication
from composeui.webcore.webrenderer import (
    UnsupportedEventError,
    WebRenderer,
    handle_event,
    render_dirty,
)
from tests.hello import GreetingStyle, HelloMainView
from tests.markdown import HelpMainView, HelpViewerMainView
from tests.menubutton import MenuButtonMainView
from tests.themes import ThemeMenuMainView

if TYPE_CHECKING:
    if sys.version_info >= (3, 11):
        import httpx2 as httpx
    else:
        import httpx
    from starlette.applications import Starlette
    from starlette.testclient import TestClient

    from composeui.core.jobs import Job
    from tests.pages import PagesMainView
    from tests.pipeform import PipeMainView
    from tests.ribbon import RibbonMainView
    from tests.toolbar import ToolBarMainView


from tests.webcore.support import (
    _action_id,
    _Browser,
    _count,
    _element,
    _field_id,
    _find,
    _HelloApp,
    _part,
    _selected,
    _session_of,
    _swapped,
    _type_name,
    _widget_id,
)


def test_a_pick_file_action_uploads_the_file_and_hands_it_over(
    help_views: list[HelpMainView], help_client: TestClient
) -> None:
    page = help_client.get("/").text
    (main_view,) = help_views
    action = main_view.help_menu.open_help
    action_id = _widget_id(action.renderer)
    (picker,) = [a for tag, a in _element(page, action_id).descendants if tag == "input"]
    assert picker["type"] == "file"
    assert picker["accept"] == ".md,.markdown"
    assert picker["hx-post"] == f"/_composeui/widget/{action_id}/file"
    picked: list[tuple[Path, bool]] = []
    action.file_picked.connect(lambda path: picked.append((path, path.is_file())))
    help_id = _widget_id(main_view.help.renderer)

    response = help_client.post(
        f"/_composeui/widget/{action_id}/file",
        files={"file": ("notes.md", b"# Notes", "text/markdown")},
    )
    assert response.status_code == 200
    assert _swapped(response.text, help_id).text == "Notes\n"
    assert main_view.help.text == "# Notes"
    # a copy under its name while the callbacks run, gone after
    ((path, was_there),) = picked
    assert (path.name, was_there) == ("notes.md", True)
    assert not path.exists()

    # refused: another type, or no file at all
    response = help_client.post(
        f"/_composeui/widget/{action_id}/file",
        files={"file": ("notes.txt", b"plain", "text/plain")},
    )
    status = _swapped(response.text, _widget_id(main_view.notification.renderer))
    assert status.text == "Can't open 'notes.txt': expected a .md or .markdown file."
    assert main_view.help.text == "# Notes"
    assert help_client.post(f"/_composeui/widget/{action_id}/file").status_code == 400
    # another action takes no file, and an unknown widget is none of the session's
    open_id = _widget_id(main_view.file_menu.open_file.renderer)
    files = {"file": ("notes.md", b"# Other", "text/markdown")}
    assert help_client.post(f"/_composeui/widget/{open_id}/file", files=files).status_code == 400
    assert help_client.post("/_composeui/widget/cui-0/file", files=files).status_code == 404
    assert len(picked) == 1


def test_saving_downloads_the_session_state(main_view: HelloMainView, client: TestClient) -> None:
    _type_name(client, main_view, "Bob")

    response = client.get("/_composeui/state")

    assert response.status_code == 200
    assert response.headers["content-disposition"] == (
        'attachment; filename="hello-composeui.hello"'
    )
    assert response.headers["cache-control"] == "no-store"
    assert json.loads(response.text)["views"]["form"]["name"]["text"] == "Bob"


def test_a_saved_state_opens_in_another_browser(app: _HelloApp) -> None:
    web = app.create_starlette_app()
    with _Browser(web) as alice, _Browser(web) as bob:
        alice.get("/")
        bob.get("/")
        alice_view, bob_view = app.session_views
        _type_name(alice, alice_view, "Alice")
        style_id = _field_id(alice_view.form.style)
        alice.post(f"/_composeui/widget/{style_id}", data={style_id: "FORMAL", "event": "change"})
        saved = alice.get("/_composeui/state").content

        response = bob.post(
            "/_composeui/state",
            files={"file": ("study.hello", saved)},
            data={"trigger": _action_id(bob_view.file_menu.open_file)},
        )

        # the answer swaps the views the study changed, as any event's does: no reload, so
        # the page keeps what only the browser holds, such as a drawer open
        assert "hx-refresh" not in response.headers
        assert "x-composeui-stale" not in response.headers
        assert bob_view.form.name.text == "Alice"
        assert bob_view.form.style.value is GreetingStyle.FORMAL
        name = _element(response.text, _field_id(bob_view.form.name))
        assert name.attributes["value"] == "Alice"
        assert 'value="Alice"' in bob.get("/").text
        # the next save offers the name the state was opened from
        assert (
            'filename="study.hello"' in bob.get("/_composeui/state").headers["content-disposition"]
        )


def _read_name(job: object) -> str:
    """Read a name, as a session's start reads what the next one reads again."""
    del job
    return "Ada"


def test_what_a_session_s_start_jobs_give_is_no_unsaved_change() -> None:
    class ReadingApp(_HelloApp):
        @override
        def setup_session(self, main_view: HelloMainView) -> None:
            super().setup_session(main_view)
            job = main_view.jobs.start(_read_name)
            job.finished.connect(lambda name: setattr(main_view.form.name, "text", name))

    app = ReadingApp()
    with _Browser(app.create_starlette_app()) as client:
        client.get("/")
        (main_view,) = app.session_views
        for _ in range(200):  # the job's result, handed to the session after a request
            client.get("/_composeui/jobs")
            if main_view.form.name.text == "Ada":
                break
            time.sleep(0.05)
        client.get("/_composeui/jobs")  # after the job's callbacks, which hold the session's lock

        assert main_view.form.name.text == "Ada"
        assert not main_view.has_unsaved_changes()


@pytest.mark.parametrize(
    ("filename", "content", "reason"),
    [
        ("study.pipe", b"{}", "expected a .hello file"),
        ("study.hello", b"{not json", "isn&#39;t a valid .hello file"),
        ("study.hello", b"[1, 2]", "isn&#39;t a valid .hello file"),
        ("study.hello", b"[" * 100_000, "isn&#39;t a valid .hello file"),
        ("study.hello", b" " * (5 * 1024 * 1024 + 1), "the file is larger than 5 MiB"),
        # fails halfway: the valid name must not be applied before the bad age fails
        (
            "study.hello",
            b'{"form": {"name": {"text": "Eve"}, "age": {"value": "abc"}}}',
            "doesn&#39;t match this application",
        ),
        (
            "study.hello",
            b'{"form": {"age": {"value": 1' + b"0" * 400 + b"}}}",  # too large for a float
            "doesn&#39;t match this application",
        ),
    ],
    # not the content: the too-large one would make an id of 5 MiB, longer than Windows
    # allows the PYTEST_CURRENT_TEST variable that holds it
    ids=[
        "other-extension",
        "not-json",
        "not-an-object",
        "nested-too-deep",
        "too-large",
        "half-valid",
        "huge-number",
    ],
)
def test_a_rejected_state_file_changes_nothing_and_says_why(
    main_view: HelloMainView, client: TestClient, filename: str, content: bytes, reason: str
) -> None:
    _type_name(client, main_view, "Bob")
    main_view._mark_saved()  # noqa: SLF001 (as Save does: opened without asking to discard Bob)

    response = client.post(
        "/_composeui/state",
        files={"file": (filename, content)},
        data={"trigger": _action_id(main_view.file_menu.open_file)},
    )

    assert "hx-refresh" not in response.headers
    notification_id = _widget_id(main_view.notification.renderer)
    assert f'<div id="{notification_id}" hx-swap-oob="true"' in response.text
    assert reason in response.text
    assert main_view.form.name.text == "Bob"
    assert main_view.state_filepath is None


def test_an_upload_over_unsaved_changes_opens_once_the_user_discards_them(
    main_view: HelloMainView, client: TestClient
) -> None:
    def study(name: str) -> bytes:
        saved = HelloMainView()
        saved.form.name.text = name
        return json.dumps(saved.file_data()).encode()

    _type_name(client, main_view, "Bob")
    discard_id = _widget_id(main_view.discard_changes.renderer)
    open_file = {"trigger": _action_id(main_view.file_menu.open_file)}

    # refused before the question: nothing to discard for
    response = client.post(
        "/_composeui/state", files={"file": ("study.pipe", b"{}")}, data=open_file
    )
    assert "expected a .hello file" in response.text
    assert not main_view.discard_changes.is_visible
    response = client.post(
        "/_composeui/state", files={"file": ("alice.hello", study("Alice"))}, data=open_file
    )
    assert f'id="{discard_id}" hx-swap-oob="true"' in response.text
    # picked again before the answer: the last file is the one to open
    client.post("/_composeui/state", files={"file": ("ada.hello", study("Ada"))}, data=open_file)
    assert main_view.form.name.text == "Bob"

    response = client.post(f"/_composeui/widget/{discard_id}", data={"event": "accept"})

    assert main_view.form.name.text == "Ada"
    assert main_view.state_filepath == Path("ada.hello")
    assert f'id="{_field_id(main_view.form.name)}" hx-swap-oob="true"' in response.text
    assert not main_view.has_unsaved_changes()


def test_an_upload_during_a_calculation_opens_once_the_user_stops_it(
    main_view: HelloMainView, client: TestClient
) -> None:
    saved = HelloMainView()
    saved.form.name.text = "Alice"
    release = threading.Event()

    def solve(_job: Job[None]) -> None:
        assert release.wait(10)

    solver = main_view.jobs.task(solve, asks_before_close=True)
    question_id = _widget_id(main_view.stop_run.renderer)
    solver.start()
    try:
        response = client.post(
            "/_composeui/state",
            files={"file": ("alice.hello", json.dumps(saved.file_data()).encode())},
            data={"trigger": _action_id(main_view.file_menu.open_file)},
        )
        assert "A calculation is running. Stop it?" in _swapped(response.text, question_id).text
        assert main_view.form.name.text != "Alice"

        over = threading.Event()
        main_view.jobs.after_workers(over.set)
        client.post(f"/_composeui/widget/{question_id}", data={"event": "accept"})
        assert main_view.form.name.text == "Alice"
        assert not solver.is_running
        release.set()
        assert over.wait(10)  # the thread that Open left
    finally:
        release.set()


def test_save_s_post_saves_the_study_and_a_link_s_download_does_not(
    main_view: HelloMainView, client: TestClient
) -> None:
    saved = _count(main_view.saved)
    _type_name(client, main_view, "Bob")

    client.get(
        "/_composeui/state"
    )  # e.g. a link from another site: the user may never get the file
    assert main_view.has_unsaved_changes()
    assert saved == []
    client.post(
        "/_composeui/state/download", data={"trigger": _action_id(main_view.file_menu.save)}
    )
    assert not main_view.has_unsaved_changes()
    assert len(saved) == 1


def test_save_downloads_a_study_opened_from_a_file_and_writes_none_on_the_server(
    main_view: HelloMainView, client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    main_view.state_filepath = Path("ada.hello")  # as an Open names the study: the user's file

    response = client.post(
        "/_composeui/state/download", data={"trigger": _action_id(main_view.file_menu.save)}
    )

    assert response.status_code == 200
    assert "ada.hello" in response.headers["content-disposition"]
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("unsaved", [False, True], ids=["refused", "asks-to-discard"])
def test_open_s_action_shows_what_it_changed_with_a_file_not_opened_at_once(
    pages_views: list[PagesMainView], pages_client: TestClient, *, unsaved: bool
) -> None:
    pages_client.get("/")
    (main_view,) = pages_views
    open_file = main_view.file_menu.open_file
    open_file.triggered.connect(lambda: main_view.router.navigate("results"))
    if unsaved:
        main_view.router.inputs.name.text = "Bob"
    filename = "study.pages" if unsaved else "study.txt"

    response = pages_client.post(
        "/_composeui/state",
        files={"file": (filename, b"{}")},
        data={"trigger": _action_id(open_file)},
    )

    assert "hx-refresh" not in response.headers
    # the page that the action showed, at its address
    assert response.headers["hx-push-url"] == "/results"
    _swapped(response.text, _widget_id(main_view.router.renderer))
    # and the question, or why the file was refused
    shown = main_view.discard_changes if unsaved else main_view.notification
    _swapped(response.text, _widget_id(shown.renderer))


def test_open_s_action_starts_the_poller_of_the_job_it_starts(
    pages_views: list[PagesMainView], pages_client: TestClient
) -> None:
    pages_client.get("/")
    (main_view,) = pages_views
    open_file = main_view.file_menu.open_file
    release = threading.Event()

    def work(_job: Job[None]) -> None:
        release.wait(10)

    def start() -> None:
        main_view.jobs.start(work)

    open_file.triggered.connect(start)

    response = pages_client.post(
        "/_composeui/state",
        files={"file": ("study.txt", b"{}")},
        data={"trigger": _action_id(open_file)},
    )
    release.set()
    deadline = time.monotonic() + 10
    while main_view.jobs.is_running and time.monotonic() < deadline:
        time.sleep(0.01)

    assert not main_view.jobs.is_running
    assert _swapped(response.text, "cui-jobs").attributes["hx-get"] == "/_composeui/jobs"


@pytest.mark.parametrize("signal", ["triggered", "saved"])
def test_save_s_action_shows_what_it_changed_with_the_next_answer(
    pages_views: list[PagesMainView], pages_client: TestClient, signal: str
) -> None:
    pages_client.get("/")
    (main_view,) = pages_views
    save = main_view.file_menu.save

    def show_results() -> None:
        main_view.router.navigate("results")
        main_view.set_language("fr")

    (save.triggered if signal == "triggered" else main_view.saved).connect(show_results)

    response = pages_client.post("/_composeui/state/download", data={"trigger": _action_id(save)})
    assert "attachment" in response.headers["content-disposition"]  # the file, nothing else
    # as the page asks once the file came
    polled = pages_client.get("/_composeui/jobs")

    assert polled.headers["hx-push-url"] == "/results"
    _swapped(polled.text, _widget_id(main_view.router.renderer))
    assert _swapped(polled.text, "cui-page").attributes["data-language"] == "fr"


def test_an_app_s_status_changes_the_tab_s_title_but_neither_the_header_nor_the_study_s_name(
    main_view: HelloMainView, client: TestClient
) -> None:
    page = client.get("/").text
    study = client.get("/_composeui/state").headers["content-disposition"]
    main_view.app_status = "45 %"

    polled = client.get("/_composeui/jobs").text

    assert _swapped(polled, "cui-page").attributes["data-title"] == "45 % \u2013 Hello ComposeUI"
    assert 'id="cui-brand"' not in polled
    assert 'id="cui-page"' not in client.get("/_composeui/jobs").text  # sent once
    assert _element(client.get("/").text, "cui-brand").text == _element(page, "cui-brand").text
    assert client.get("/_composeui/state").headers["content-disposition"] == study


def test_a_callback_of_saved_that_fails_still_sends_the_study(
    main_view: HelloMainView, client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    _type_name(client, main_view, "Bob")

    def fail() -> None:
        main_view.form.name.text = "Set by the callback"
        msg = "the log's folder is gone"
        raise OSError(msg)

    main_view.saved.connect(fail)
    save = {"trigger": _action_id(main_view.file_menu.save)}

    response = client.post("/_composeui/state/download", data=save)

    assert json.loads(response.text)["views"]["form"]["name"]["text"] == "Bob"
    assert "reacting to `saved` failed" in caplog.text
    assert "Set by the callback" in client.get("/_composeui/jobs").text
    assert main_view.has_unsaved_changes()  # what the callback set isn't in the file


def test_save_warns_of_a_study_that_open_would_refuse_and_keeps_its_changes_unsaved(
    main_view: HelloMainView, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    saves: list[str] = []
    main_view.saved.connect(lambda: saves.append("saved"))
    save = {"trigger": _action_id(main_view.file_menu.save)}
    _type_name(client, main_view, "Bob")
    size = len(client.get("/_composeui/state").content)
    session = _session_of(cast("Starlette", client.app), client)
    monkeypatch.setattr(session, "settings", WebSettings(max_study_size=size - 1))

    refused = client.post("/_composeui/state/download", data=save)

    # downloaded all the same: the user may have no other copy
    assert json.loads(refused.text)["views"]["form"]["name"]["text"] == "Bob"
    shown = _swapped(
        client.get("/_composeui/jobs").text, _widget_id(main_view.notification.renderer)
    )
    assert "'hello-composeui.hello' is downloaded, but this app can't open it again" in shown.text
    assert "it takes 0.1 MiB" in shown.text  # rounded up, never to a size that would fit
    assert main_view.notification.kind is LogType.WARNING  # stays until the user closes it
    assert saves == []
    assert main_view.has_unsaved_changes()
    client.post(
        f"/_composeui/widget/{_action_id(main_view.file_menu.new)}", data={"event": "triggered"}
    )
    assert main_view.form.name.text == "Bob"  # New asks before it loses them
    assert main_view.discard_changes.is_visible
    main_view.discard_changes.reject()
    answer = _open_study(client, main_view, "study.hello", refused.content)
    assert "the file is larger than" in answer.text

    # one byte more, and Save and Open both take it
    monkeypatch.setattr(session, "settings", WebSettings(max_study_size=size))
    saved = client.post("/_composeui/state/download", data=save)

    assert saves == ["saved"]
    assert not main_view.has_unsaved_changes()
    main_view.form.name.text = "Eve"
    main_view._mark_saved()  # noqa: SLF001 (opened without asking to discard Eve)
    _open_study(client, main_view, "study.hello", saved.content)
    assert main_view.form.name.text == "Bob"


@pytest.mark.parametrize("asks", ["jobs", "fragment"])
def test_a_job_s_callback_shows_its_page_and_language_with_the_next_ask(
    pages_views: list[PagesMainView], pages_client: TestClient, asks: str
) -> None:
    """The page asks for what changed between two requests: its poll, or a widget's fragment."""
    pages_client.get("/")
    (main_view,) = pages_views
    submit = main_view.router.inputs.submit
    release, acted = threading.Event(), threading.Event()

    def work(_job: Job[None]) -> None:
        release.wait(10)

    def show_results() -> None:
        main_view.router.navigate("results")
        main_view.set_language("fr")
        acted.set()

    def start() -> None:
        main_view.jobs.start(work).finished.connect(lambda _result: show_results())

    submit.clicked.connect(start)
    pages_client.post(f"/_composeui/widget/{_widget_id(submit.renderer)}", data={"event": "click"})
    release.set()
    status_id = _widget_id(main_view.status_bar.renderer)
    url = "/_composeui/jobs" if asks == "jobs" else f"/_composeui/widget/{status_id}"
    answers = []
    for _ in range(200):  # the job's result, handed to the session at a request
        was_acted = acted.is_set()
        answers.append(pages_client.get(url))
        if was_acted:  # this answer followed the callback
            break
        time.sleep(0.05)

    pushed = [
        answer.headers["hx-push-url"] for answer in answers if "hx-push-url" in answer.headers
    ]
    markers = [_find(answer.text, "cui-page") for answer in answers]
    assert pushed == ["/results"]
    assert [marker.attributes["data-language"] for marker in markers if marker] == ["fr"]


# saved again before any other answer: the page still shows the poller of before the first
@pytest.mark.parametrize("saves", [1, 2])
def test_save_s_action_starts_the_poller_of_the_job_it_starts_with_the_next_answer(
    pages_views: list[PagesMainView], pages_client: TestClient, saves: int
) -> None:
    pages_client.get("/")
    (main_view,) = pages_views
    save, submit = main_view.file_menu.save, main_view.router.inputs.submit
    release = threading.Event()

    def work(_job: Job[None]) -> None:
        release.wait(10)

    def start() -> None:
        main_view.jobs.start(work)

    save.triggered.connect(start)

    pages_client.post("/_composeui/state/download", data={"trigger": _action_id(save)})
    if saves == 2:
        pages_client.post("/_composeui/state/download", data={"trigger": _action_id(save)})
    # an event's answer, which sends the poller only if it isn't the one the page shows
    response = pages_client.post(
        f"/_composeui/widget/{_widget_id(submit.renderer)}", data={"event": "click"}
    )
    release.set()
    deadline = time.monotonic() + 10
    while main_view.jobs.is_running and time.monotonic() < deadline:
        time.sleep(0.01)

    assert not main_view.jobs.is_running
    assert _swapped(response.text, "cui-jobs").attributes["hx-get"] == "/_composeui/jobs"


def test_the_file_menu_is_buttons_in_the_header(
    main_view: HelloMainView, client: TestClient
) -> None:
    menu = main_view.file_menu
    assert not menu.is_visible  # "popped up" in Qt terms; ignored, the buttons always show

    page = client.get("/").text

    header = page[page.index("<header") : page.index("</header>")]
    assert _element(header, _widget_id(menu.renderer)).tag == "div"
    new = _element(header, _action_id(menu.new))
    assert new.attributes["hx-post"] == f"/_composeui/widget/{_action_id(menu.new)}"
    open_file = _element(header, _action_id(menu.open_file))
    assert ("input", "file") in [(tag, attrs.get("type")) for tag, attrs in open_file.descendants]
    save = _element(header, _action_id(menu.save))
    assert save.tag == "button"
    assert (save.attributes["form"], save.attributes["value"]) == (
        "cui-save",
        _action_id(menu.save),
    )
    assert '<form id="cui-save" method="post" action="/_composeui/state/download" hidden>' in page
    # nothing left for a dropdown: the separator only set Exit apart
    menu_html = header[header.index(f'id="{_widget_id(menu.renderer)}"') :]
    assert "<ul" not in menu_html[: menu_html.index(f'id="{_action_id(menu.save)}"')]
    assert 'role="separator"' not in header


def test_a_disabled_file_menu_disables_its_buttons(
    main_view: HelloMainView, client: TestClient
) -> None:
    menu = main_view.file_menu
    menu.is_enabled = False

    page = client.get("/").text

    for action in (menu.new, menu.open_file, menu.save):
        button = _element(page, _action_id(action))
        assert button.tag == "button"
        assert "disabled" in button.attributes
        assert "data-shortcut" not in button.attributes


def test_an_app_without_studies_has_no_file_buttons() -> None:
    views: list[HelpViewerMainView] = []

    class ViewerApp(WebApplication[HelpViewerMainView]):
        @override
        def setup_session(self, main_view: HelpViewerMainView) -> None:
            views.append(main_view)

    app = ViewerApp(build_main_view=HelpViewerMainView)
    with _Browser(app.create_starlette_app()) as client:
        page = client.get("/").text
    header = page[page.index("<header") : page.index("</header>")]
    assert "Open Help" in header
    assert not any(text in header for text in (">New<", ">Open<", ">Save<", "/_composeui/state"))
    (main_view,) = views
    assert main_view.file_menu.renderer is None  # never rendered


@define_view
class ViewMenu(Menu):
    zoom_in: ActionView = Factory(lambda: ActionView(text="Zoom in"))
    separator: SeparatorAction = Factory(SeparatorAction)
    zoom_out: ActionView = Factory(lambda: ActionView(text="Zoom out"))


def test_another_menu_is_a_dropdown_under_its_title() -> None:
    menu = ViewMenu(title="View")
    menu.render(RendererType.WEB)
    assert isinstance(menu.renderer, WebRenderer)

    markup = menu.renderer.to_html()

    assert re.search(r'role="button"[^>]*aria-haspopup="menu">View<', markup)
    dropdown = markup[markup.index("<ul") : markup.index("</ul>")]
    for action in (menu.zoom_in, menu.zoom_out):
        assert _element(dropdown, _action_id(action)).tag == "li"
    assert 'role="separator"' in dropdown


@define_view
class _ViewMenuMainView(MainView):
    app_title = "Zoom"

    view_menu: ViewMenu = child(ViewMenu, title="View")


def test_a_menu_disabled_disables_its_actions() -> None:
    main_view = _ViewMenuMainView()
    session = WebSession(main_view)
    menu = main_view.view_menu
    zoom_id = _action_id(menu.zoom_in)
    triggered = _count(menu.zoom_in.triggered)
    session.handle_event(zoom_id, "triggered", {})
    assert len(triggered) == 1

    menu.is_enabled = False

    button = _element(session.page_html(), zoom_id).descendants[0]
    assert "disabled" in str(button)
    with pytest.raises(UnsupportedEventError):  # a post of the page shown before
        session.handle_event(zoom_id, "triggered", {})
    assert len(triggered) == 1
    session.close()


def test_a_menu_of_a_page_hidden_refuses_its_actions() -> None:
    main_view = _StudyMainView()
    session = WebSession(main_view)
    page = main_view.router.study
    main_view.router.navigate("study")
    session.page_html()
    page.is_visible = False

    with pytest.raises(UnsupportedEventError):  # a post of the page shown before
        session.handle_event(_action_id(page.files.new), "triggered", {})
    session.close()


def test_a_menu_button_is_a_dropdown_of_its_actions_disabled_with_it() -> None:
    views: list[MenuButtonMainView] = []

    class MenuButtonApp(WebApplication[MenuButtonMainView]):
        def __init__(self) -> None:
            super().__init__(build_main_view=MenuButtonMainView)

        @override
        def setup_session(self, main_view: MenuButtonMainView) -> None:
            views.append(main_view)

    with _Browser(MenuButtonApp().create_starlette_app()) as client:
        page = client.get("/").text
        (main_view,) = views
        more = main_view.actions.more
        button_id = _widget_id(more.renderer)
        button = _element(page, button_id)
        trigger = next(a for tag, a in button.descendants if a.get("role") == "button")
        assert trigger["aria-haspopup"] == "menu"
        assert "More" in button.text
        dropdown = page[page.index(button_id) : page.index("</ul>", page.index(button_id))]
        for action in (more.reload, more.preview, more.wrap):
            assert _element(dropdown, _action_id(action)).tag == "li"
        assert 'role="separator"' in dropdown
        reload_url = f"/_composeui/widget/{_action_id(more.reload)}"

        response = client.post(reload_url, data={"event": "triggered"})

        assert _swapped(response.text, _widget_id(main_view.last.renderer)).text == "Reloaded"

        with collect_dirty() as dirty:
            more.is_enabled = False
            swapped = _swapped(render_dirty(dirty), button_id)
        assert any(a.get("aria-disabled") == "true" for _, a in swapped.descendants)
        assert all("disabled" in a for tag, a in swapped.descendants if tag == "button")
        main_view.last.text = ""
        refused = client.post(reload_url, data={"event": "triggered"})
        assert (refused.status_code, main_view.last.text) == (400, "")


def test_a_theme_menu_leaves_the_choice_to_the_header_s_theme_menu() -> None:
    views: list[ThemeMenuMainView] = []

    class ThemeMenuApp(WebApplication[ThemeMenuMainView]):
        def __init__(self) -> None:
            super().__init__(build_main_view=ThemeMenuMainView)

        @override
        def setup_session(self, main_view: ThemeMenuMainView) -> None:
            views.append(main_view)

    with _Browser(ThemeMenuApp().create_starlette_app()) as client:
        page = client.get("/").text
        (main_view,) = views
        menu = main_view.theme_menu
        entries = (menu, menu.light, menu.dark, menu.system)
        assert [_find(page, _widget_id(view.renderer)) for view in entries] == [None] * 4
        assert page.count("data-theme-option=") == 3  # the header's Light, Dark and System

        menu.scheme = ColorScheme.DARK
        refused = client.post(
            f"/_composeui/widget/{_action_id(menu.light)}", data={"event": "triggered"}
        )
        assert (refused.status_code, menu.scheme) == (400, ColorScheme.DARK)


@pytest.mark.parametrize(("action", "key"), [("new", "N"), ("open_file", "O"), ("save", "S")])
def test_menu_shortcuts_avoid_the_browsers_own(
    main_view: HelloMainView, client: TestClient, action: str, key: str
) -> None:
    """Ctrl+N/O/S belong to the browser (new window, open file, save page)."""
    page = client.get("/").text
    button = _element(page, _action_id(getattr(main_view.file_menu, action)))
    elements = [(button.tag, button.attributes), *button.descendants]

    assert f"(Alt+Shift+{key})" in str(button.attributes.get("title"))
    # what the page's key handler clicks when Alt+Shift+<key> is pressed
    assert f"Key{key}" in [attributes.get("data-shortcut") for _, attributes in elements]
    assert "Ctrl" not in page[page.index("<header") : page.index("</header>")]


@pytest.mark.parametrize("action", ["save_as", "exit_app"])
def test_actions_a_browser_already_has_are_left_out(
    main_view: HelloMainView, client: TestClient, action: str
) -> None:
    """Save As downloads just like Save; a web page is left by closing its tab."""
    page = client.get("/").text
    left_out = _element(page, _action_id(getattr(main_view.file_menu, action)))

    # kept as a hidden placeholder, so a later change to the action still has a target
    assert "hidden" in left_out.attributes
    assert left_out.descendants == []
    assert "data-shortcut" not in left_out.attributes


@define_view
class ExportMenu(Menu):
    save_as: SaveAsAction = Factory(SaveAsAction)


def test_save_as_alone_in_its_menu_is_its_download_button() -> None:
    export = ExportMenu(title="Export")
    export.render(RendererType.WEB)
    assert isinstance(export.renderer, WebRenderer)

    button = _element(export.renderer.to_html(), _action_id(export.save_as))

    assert (button.tag, button.attributes["type"]) == ("button", "submit")
    assert button.attributes["form"] == "cui-save"
    # no Alt+Shift+S: Save's, wherever Save is
    assert "data-shortcut" not in button.attributes


def test_an_action_fires_its_triggered_unless_disabled() -> None:
    # a plain action: every File menu one also does more (New, Exit, Save, Open)
    action = ActionView(text="Refresh")
    action.render(RendererType.WEB)
    renderer = action.renderer
    assert isinstance(renderer, WebRenderer)
    triggered = _count(action.triggered)

    handle_event(renderer, "triggered", {})

    assert len(triggered) == 1

    action.is_enabled = False

    with pytest.raises(UnsupportedEventError):  # the route answers 400
        handle_event(renderer, "triggered", {})
    assert len(triggered) == 1


def test_exit_ends_the_session(
    app: _HelloApp, main_view: HelloMainView, client: TestClient
) -> None:
    field_id = _field_id(main_view.form.name)

    response = client.post(
        f"/_composeui/widget/{_action_id(main_view.file_menu.exit_app)}",
        data={"event": "triggered"},
    )

    assert response.headers["hx-redirect"] == "/"
    stale = client.post(f"/_composeui/widget/{field_id}", data={"value": "x", "event": "input"})
    assert stale.headers["hx-refresh"] == "true"
    client.get("/")
    assert len(app.session_views) == 2  # the redirect lands on a fresh session


@pytest.mark.parametrize("action", ["save", "save_as"])
def test_a_save_post_fires_its_action_then_downloads(
    main_view: HelloMainView, client: TestClient, action: str
) -> None:
    save = getattr(main_view.file_menu, action)
    triggered = _count(save.triggered)
    _type_name(client, main_view, "Bob")

    response = client.post("/_composeui/state/download", data={"trigger": _action_id(save)})

    assert len(triggered) == 1
    assert "attachment" in response.headers["content-disposition"]
    assert json.loads(response.text)["views"]["form"]["name"]["text"] == "Bob"


def test_a_link_to_a_study_that_can_t_be_saved_shows_why_and_the_log_names_the_field(
    main_view: HelloMainView, client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    main_view.form.name.text = cast("Any", b"Ada")  # which no study holds

    response = client.get("/_composeui/state")

    assert response.status_code == 409
    assert "content-disposition" not in response.headers  # a page, not a file
    page = unescape(response.text)
    assert "The study wasn't downloaded" in page
    assert UNSAVABLE_MESSAGE in page
    assert "Back to the app" in page
    assert "form.name" not in page
    assert "bytes" not in page
    assert "form.name.text can't be saved: bytes isn't" in caplog.text


@pytest.mark.parametrize("refusal", ["none", "not-save", "disabled", "hidden"])
def test_a_save_post_without_an_action_that_acts_saves_nothing_and_says_so(
    main_view: HelloMainView, client: TestClient, refusal: str
) -> None:
    """A page that showed Save before code disabled or hid it must not save the study."""
    menu = main_view.file_menu
    signals = menu.save.triggered, menu.save_as.triggered, main_view.saved
    saves = [_count(signal) for signal in signals]
    _type_name(client, main_view, "Bob")
    data = {"trigger": _action_id(menu.save)}
    if refusal == "none":
        data = {}
    elif refusal == "not-save":
        data = {"trigger": _action_id(menu.open_file)}
    elif refusal == "disabled":
        menu.save.is_enabled = False
    else:
        menu.save.is_visible = False

    response = client.post("/_composeui/state/download", data=data)

    assert (response.status_code, response.text) == (204, "")
    assert saves == [[], [], []]
    assert main_view.has_unsaved_changes()
    polled = client.get("/_composeui/jobs").text
    assert "Save isn&#39;t available now" in polled
    if refusal in {"disabled", "hidden"}:
        assert f'id="{_action_id(menu.save)}"' in polled  # drawn as it now is


@pytest.mark.parametrize("refusal", ["none", "not-open", "disabled", "hidden"])
def test_an_open_post_without_an_action_that_acts_loads_nothing(
    main_view: HelloMainView, client: TestClient, refusal: str
) -> None:
    open_file = main_view.file_menu.open_file
    triggered = _count(open_file.triggered)
    data = {"trigger": _action_id(open_file)}
    if refusal == "none":
        data = {}
    elif refusal == "not-open":
        data = {"trigger": _action_id(main_view.file_menu.save)}
    elif refusal == "disabled":
        open_file.is_enabled = False
    else:
        open_file.is_visible = False
    saved = json.dumps({"form": {"name": {"text": "Zoe"}}}).encode()

    response = client.post("/_composeui/state", files={"file": ("study.hello", saved)}, data=data)

    assert response.status_code == 400
    assert triggered == []
    assert main_view.form.name.text != "Zoe"
    assert main_view.state_filepath is None


def test_an_open_post_without_a_file_is_refused(client: TestClient) -> None:
    response = client.post("/_composeui/state", data={"trigger": "none"})

    assert (response.status_code, response.text) == (400, "No file uploaded")


@pytest.mark.parametrize("extra", ["large headers", "second file"])
def test_an_open_post_made_by_hand_opens_nothing(
    main_view: HelloMainView, client: TestClient, extra: str
) -> None:
    study = (
        b'--b\r\nContent-Disposition: form-data; name="file"; filename="s.hello"\r\n%b\r\n'
        b'{"form": {"name": {"text": "Zoe"}}}\r\n'
    )
    # a few of 4 KB: a newer python-multipart itself refuses one large header
    large = b"".join(b"X%d: %b\r\n" % (index, b"y" * 4000) for index in range(5))
    trigger = _action_id(main_view.file_menu.open_file).encode()
    body = (
        b'--b\r\nContent-Disposition: form-data; name="trigger"\r\n\r\n%b\r\n' % trigger
        + (study % large if extra == "large headers" else study % b"" + study % b"")
        + b"--b--\r\n"
    )

    response = client.post(
        "/_composeui/state",
        content=body,
        headers={"Content-Type": "multipart/form-data; boundary=b"},
    )

    assert response.status_code == 400
    assert main_view.form.name.text != "Zoe"


def test_open_says_when_the_disk_has_no_room_for_the_study(
    main_view: HelloMainView, client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(uploads, "scratch_directory", lambda: tmp_path / "missing")

    response = _open_study(client, main_view, "study.hello", b"{}")

    assert "the server has no room for it right now" in response.text
    assert main_view.state_filepath is None


def test_open_names_the_app_s_own_limit() -> None:
    app = _HelloApp(WebSettings(max_study_size=1024))
    with _Browser(app.create_starlette_app()) as client:
        client.get("/")
        (main_view,) = app.session_views

        response = _open_study(client, main_view, "study.hello", b" " * 1025)

    assert "the file is larger than 0.000976562 MiB" in response.text


@pytest.mark.parametrize("is_raised", [False, True], ids=["default", "raised"])
def test_open_keeps_the_disk_s_room_once_the_app_takes_larger_studies(is_raised: bool) -> None:
    """At the default size, a study opens on a disk smaller than the room that uploads leave."""
    settings = WebSettings(min_free_disk=2**80)
    if is_raised:
        settings = attrs.evolve(settings, max_study_size=2 * settings.max_study_size)
    study = json.dumps({"form": {"name": {"text": "Zoe"}}}).encode()
    app = _HelloApp(settings)
    with _Browser(app.create_starlette_app()) as client:
        client.get("/")
        (main_view,) = app.session_views

        response = _open_study(client, main_view, "study.hello", study)

    assert ("the server has no room for it right now" in response.text) is is_raised
    assert (main_view.form.name.text == "Zoe") is not is_raised


def test_a_state_link_downloads_without_firing_save(
    main_view: HelloMainView, client: TestClient
) -> None:
    """A GET changes nothing: a browser follows another site's link with the cookie."""
    save = main_view.file_menu.save
    triggered = _count(save.triggered)

    response = client.get(f"/_composeui/state?trigger={_action_id(save)}")

    assert "attachment" in response.headers["content-disposition"]
    assert triggered == []


def test_the_open_upload_fires_its_action_then_loads(
    main_view: HelloMainView, client: TestClient
) -> None:
    open_file = main_view.file_menu.open_file
    triggered = _count(open_file.triggered)
    saved = json.dumps({"form": {"name": {"text": "Zoe"}}}).encode()

    response = client.post(
        "/_composeui/state",
        files={"file": ("study.hello", saved)},
        data={"trigger": _action_id(open_file)},
    )

    assert len(triggered) == 1
    assert "hx-refresh" not in response.headers
    assert main_view.form.name.text == "Zoe"
    assert _element(response.text, _field_id(main_view.form.name)).attributes["value"] == "Zoe"


def test_the_open_answer_shows_what_the_app_s_loaded_callback_changed(
    main_view: HelloMainView, client: TestClient
) -> None:
    def note_opened() -> None:
        main_view.summary.text = f"Opened for {main_view.form.name.text}"

    main_view.loaded.connect(note_opened)
    saved = json.dumps({"form": {"name": {"text": "Zoe"}}}).encode()

    response = _open_study(client, main_view, "study.hello", saved)

    assert _element(response.text, _widget_id(main_view.summary.renderer)).text == (
        "Opened for Zoe"
    )


def test_the_open_picker_offers_only_the_apps_files(
    main_view: HelloMainView, client: TestClient
) -> None:
    open_file = main_view.file_menu.open_file
    file_inputs = re.compile(r'<input type="file"[^>]*>')

    page = client.get("/").text
    # renamed later: the action's fragment is swapped on its own, and keeps the filter
    open_file.text = "Open study"
    fragment = client.get(f"/_composeui/widget/{_action_id(open_file)}").text

    assert [re.findall(r'accept="([^"]*)"', tag) for tag in file_inputs.findall(page)] == [
        [".hello"]
    ]
    assert "Open study" in fragment
    assert 'accept=".hello"' in "".join(file_inputs.findall(fragment))


@define_view
class _HomePage(PageView):
    route = "home"
    page_title = "Home"


@define_view
class _StudyPage(PageView):
    route = "study"
    page_title = "Study"

    files: FileMenu = child(FileMenu)


@define_view
class _StudyRouter(Router):
    home: _HomePage = child(_HomePage)
    study: _StudyPage = child(_StudyPage)


@define_view
class _StudyMainView(MainView):
    app_title = "Study"
    extension = ".study"

    router: _StudyRouter = child(_StudyRouter)


def test_the_open_picker_of_a_page_built_as_it_shows_offers_only_the_apps_files() -> None:
    view = _StudyMainView()
    app = WebApplication(build_main_view=lambda: view).create_starlette_app()
    with _Browser(app) as browser:
        browser.get("/home")
        page = browser.get("/study").text

    open_file = _element(page, _action_id(view.router.study.files.open_file))
    (file_input,) = [attributes for tag, attributes in open_file.descendants if tag == "input"]
    assert file_input.get("accept") == ".study"


def test_triggering_a_checkable_action_toggles_its_check_mark() -> None:
    action = ActionView(text="Wrap", is_checkable=True)
    action.render(RendererType.WEB)
    renderer = action.renderer
    assert isinstance(renderer, WebRenderer)
    renderer.to_html()  # on the page, as in its menu

    # the item comes back as an out-of-band fragment, with its check mark toggled
    assert ">✓ Wrap</span>" in handle_event(renderer, "triggered", {})
    assert ">Wrap</span>" in handle_event(renderer, "triggered", {})


def test_new_clears_the_form_in_place(
    app: _HelloApp, main_view: HelloMainView, client: TestClient
) -> None:
    form = main_view.form
    triggered = _count(main_view.file_menu.new.triggered)
    _type_name(client, main_view, "Bob")
    client.post(f"/_composeui/widget/{_field_id(form.age)}", data={"value": "41", "event": "input"})

    client.post(
        f"/_composeui/widget/{_action_id(main_view.file_menu.new)}", data={"event": "triggered"}
    )
    assert form.name.text == "Bob"  # unsaved: kept until the user agrees to discard it
    response = client.post(
        f"/_composeui/widget/{_widget_id(main_view.discard_changes.renderer)}",
        data={"event": "accept"},
    )

    assert len(triggered) == 1
    assert form.name.text == ""
    assert form.age.value is None
    # reset in place: every field New changed comes back out of band, no reload
    assert "hx-refresh" not in response.headers
    for widget_id in (
        _field_id(form.name),
        _field_id(form.age),
        _widget_id(main_view.summary.renderer),
    ):
        assert f'id="{widget_id}" hx-swap-oob="true"' in response.text
    assert "Nobody hasn&#39;t said how old they are." in response.text
    assert len(app.session_views) == 1


def test_a_pipe_study_from_first_page_to_reopening_it_elsewhere(
    pipe_web: Starlette, pipe_views: list[PipeMainView]
) -> None:
    """One study through the whole web stack, the way a user drives it.

    Every step checks both what the browser receives (each changed fragment out of band,
    never the field being edited) and the views behind it.
    """
    htmx = {"HX-Request": "true"}
    with _Browser(pipe_web, headers=htmx) as alice, _Browser(pipe_web, headers=htmx) as bob:
        page = alice.get("/").text
        (view,) = pipe_views
        form = view.pages.inputs.pipe_form
        name_id, material_id = _field_id(form.name), _field_id(form.material)
        edge_id, radius_id = _field_id(form.edge_type), _field_id(form.main_pipe.radius)
        name_log_id = _widget_id(_part(form.name, "log"))
        fillet_id, chamfer_id = _widget_id(form.fillet.renderer), _widget_id(form.chamfer.renderer)
        form_log_id = _widget_id(form.log_view.renderer)

        def post(widget_id: str, data: dict[str, str]) -> str:
            response: httpx.Response = alice.post(f"/_composeui/widget/{widget_id}", data=data)
            assert response.status_code == 200
            assert _find(response.text, widget_id) is None  # never the edited field
            return response.text

        # the page as first served: rows, titled groups, edge options hidden
        for label in ("Name", "Material", "Radius", "Half Length", "Edge Type"):
            assert f">{label}<" in page  # Edge Type then its help's "?"
        assert ">Main Pipe</legend>" in page
        assert _element(page, name_log_id).text == "A name is mandatory"
        assert _selected(_element(page, material_id)) == ["Steel"]
        assert _selected(_element(page, edge_id)) == ["Normal"]
        for group_id in (fillet_id, chamfer_id):
            assert "hidden" in _element(page, group_id).attributes
        assert "hidden" in _element(page, form_log_id).attributes

        # a name clears its row's message
        body = post(name_id, {"value": "Tee", "event": "input"})
        assert form.name.text == "Tee"
        assert "hidden" in _swapped(body, name_log_id).attributes

        # another material changes nothing else on the page
        assert post(material_id, {material_id: "Copper", "event": "change"}) == ""
        assert form.material.value is not None
        assert form.material.value.value == "Copper"

        # Fillet shows its group and says so in the status bar
        body = post(edge_id, {edge_id: "Fillet", "event": "change"})
        assert "hidden" not in _swapped(body, fillet_id).attributes
        assert _swapped(body, _widget_id(view.status_bar.renderer)).text == (
            "Edge type changed: Fillet"
        )
        assert _find(body, chamfer_id) is None  # still hidden: unchanged

        # a main radius below the incident one fails the cross-field check, which is
        # wired to `editing_finished`: typing alone doesn't run it...
        assert _find(post(radius_id, {"value": "5", "event": "input"}), form_log_id) is None
        body = post(radius_id, {"value": "5", "event": "change"})
        log = _swapped(body, form_log_id)
        assert "hidden" not in log.attributes
        assert "incident radius" in log.text
        # it marks the two radii it is about through their rows' logs, which the page
        # marks the fields from: the field being typed in is never swapped
        _assert_radii_marked(body, form, marked=True)
        # and a page served meanwhile shows the field invalid from the start
        field_html = _part(form.main_pipe.radius, "field").to_html()
        assert _element(field_html, radius_id).attributes["aria-invalid"] == "true"
        # ...until it is fixed
        post(radius_id, {"value": "60", "event": "input"})
        body = post(radius_id, {"value": "60", "event": "change"})
        assert "hidden" in _swapped(body, form_log_id).attributes
        _assert_radii_marked(body, form, marked=False)
        assert form.log_view.log_message == ""

        # saved, then opened in another browser's session
        saved = alice.get("/_composeui/state").content
        bob.get("/")
        reopened = pipe_views[1].pages.inputs.pipe_form
        _assert_shows_the_tee_study(
            _open_study(bob, pipe_views[1], "tee.pipe", saved).text, reopened
        )
        _assert_shows_the_tee_study(bob.get("/").text, reopened)


def _open_study(client: TestClient, main_view: MainView, name: str, content: bytes) -> Any:
    """Post a study file with Open's action, as the page's Open does."""
    return client.post(
        "/_composeui/state",
        files={"file": (name, content)},
        data={"trigger": _action_id(main_view.file_menu.open_file)},
    )


def _assert_radii_marked(body: str, form: Any, *, marked: bool) -> None:
    """Check `body` swaps both radii's logs, flagged by a failing form check or not."""
    for row in (form.main_pipe.radius, form.incident_pipe.radius):
        log = _swapped(body, _widget_id(_part(row, "log")))
        assert ("data-form-error" in log.attributes) is marked


def _assert_shows_the_tee_study(page: str, form: Any) -> None:
    """Check a page and its pipe form hold the study the end-to-end test built."""
    assert _element(page, _field_id(form.name)).attributes["value"] == "Tee"
    assert "hidden" in _element(page, _widget_id(_part(form.name, "log"))).attributes
    assert _selected(_element(page, _field_id(form.material))) == ["Copper"]
    assert _selected(_element(page, _field_id(form.edge_type))) == ["Fillet"]
    assert "hidden" not in _element(page, _widget_id(form.fillet.renderer)).attributes
    assert _element(page, _field_id(form.main_pipe.radius)).attributes["value"] == "60"
    assert "hidden" in _element(page, _widget_id(form.log_view.renderer)).attributes
    assert form.name.text == "Tee"
    assert form.main_pipe.radius.value == 60.0


def test_a_toolbar_shows_its_actions_as_header_buttons(
    toolbar_views: list[ToolBarMainView], toolbar_client: TestClient
) -> None:
    page = toolbar_client.get("/results").text  # the page Run changes
    (main_view,) = toolbar_views
    toolbar_view = main_view.toolbar
    toolbar_id = _widget_id(toolbar_view.renderer)
    toolbar = _element(page, toolbar_id)
    assert (toolbar.attributes["role"], toolbar.attributes["aria-label"]) == ("toolbar", "Edit")
    assert [
        attributes.get("role") or tag
        for tag, attributes in toolbar.descendants
        if tag in {"label", "button", "div"}
    ] == ["label", "separator", "button", "button"]
    # Open uploads a study, as the File menu's does
    open_file = _element(page, _action_id(toolbar_view.open_file))
    file_input = next(a for tag, a in open_file.descendants if tag == "input")
    assert file_input["accept"] == ".toolbar"
    run = _element(page, _action_id(toolbar_view.run))
    assert (run.text, run.attributes["title"]) == ("Run", "Run (Alt+Shift+R)")
    # the shortcut follows the tooltip, which names the action in its place
    toolbar_view.run.tooltip = "Run the solver"
    run = _element(toolbar_client.get("/results").text, _action_id(toolbar_view.run))
    assert run.attributes["title"] == "Run the solver (Alt+Shift+R)"
    toolbar_view.run.tooltip = ""

    response = toolbar_client.post(
        f"/_composeui/widget/{_action_id(toolbar_view.run)}", data={"event": "triggered"}
    )
    total = _swapped(response.text, _widget_id(main_view.router.results.total.renderer))
    assert total.text == "Ran"
    wrap_id = _action_id(toolbar_view.wrap)
    response = toolbar_client.post(f"/_composeui/widget/{wrap_id}", data={"event": "triggered"})
    wrap = _swapped(response.text, wrap_id)
    assert wrap.attributes["aria-pressed"] == "true"
    assert "btn-active" in (wrap.attributes["class"] or "").split()

    with collect_dirty() as dirty:
        toolbar_view.is_enabled = False
        swapped = _swapped(render_dirty(dirty), toolbar_id)
    assert all(
        "disabled" in attributes for tag, attributes in swapped.descendants if tag == "button"
    )
    refused = toolbar_client.post(
        f"/_composeui/widget/{_action_id(toolbar_view.run)}", data={"event": "triggered"}
    )
    assert refused.status_code == 400


def test_a_ribbon_shows_each_tab_as_a_header_menu_of_its_groups(
    ribbon_views: list[RibbonMainView], ribbon_client: TestClient
) -> None:
    page = ribbon_client.get("/").text
    (main_view,) = ribbon_views
    ribbon = main_view.ribbon
    tabs = [_element(page, _widget_id(tab.renderer)) for tab in (ribbon.project, ribbon.compute)]
    # its title, then its groups' titles and actions
    assert [tab.text for tab in tabs] == [
        "ProjectStudyNewCheckGeometryMeshAlt+Shift+M",
        "ComputeRunRunAlt+Shift+RResults",
    ]
    project_id = _widget_id(ribbon.project.renderer)
    # its groups' titles as headings of the list, a line between the two groups
    assert [
        attributes.get("class") or attributes.get("role")
        for tag, attributes in tabs[0].descendants
        if tag == "h2" or attributes.get("role") == "separator"
    ] == ["menu-title", "separator", "menu-title"]

    mesh_id = _action_id(ribbon.project.geometry.mesh)
    response = ribbon_client.post(f"/_composeui/widget/{mesh_id}", data={"event": "triggered"})
    assert _swapped(response.text, _widget_id(main_view.last.renderer)).text == "Meshed"

    # a hidden group takes its line along
    with collect_dirty() as dirty:
        ribbon.project.geometry.is_visible = False
        swapped = _swapped(render_dirty(dirty), project_id)
    assert not any(a.get("role") == "separator" for _, a in swapped.descendants)
    refused = ribbon_client.post(f"/_composeui/widget/{mesh_id}", data={"event": "triggered"})
    assert refused.status_code == 400

    # a disabled tab, its actions with it
    run_id = _action_id(ribbon.compute.run.run)
    compute_id = _widget_id(ribbon.compute.renderer)
    with collect_dirty() as dirty:
        ribbon.compute.is_enabled = False
        swapped = _swapped(render_dirty(dirty), compute_id)
    assert any(a.get("aria-disabled") == "true" for _, a in swapped.descendants)
    refused = ribbon_client.post(f"/_composeui/widget/{run_id}", data={"event": "triggered"})
    assert refused.status_code == 400
    ribbon.compute.is_enabled = True
    ribbon.is_visible = False
    refused = ribbon_client.post(f"/_composeui/widget/{run_id}", data={"event": "triggered"})
    assert refused.status_code == 400
    ribbon.is_visible = True
    response = ribbon_client.post(f"/_composeui/widget/{run_id}", data={"event": "triggered"})
    assert _swapped(response.text, _widget_id(main_view.last.renderer)).text == "Ran"


def test_the_language_menu_swaps_in_the_translated_widgets(
    pipe_main_view: PipeMainView, pipe_client: TestClient
) -> None:
    menu = pipe_main_view.language_menu
    main_pipe_id = _widget_id(pipe_main_view.pages.inputs.pipe_form.main_pipe.renderer)

    response = pipe_client.post(
        f"/_composeui/widget/{_action_id(menu.action('fr'))}", data={"event": "triggered"}
    )

    assert "hx-refresh" not in response.headers
    assert "Conduite principale" in _swapped(response.text, main_pipe_id).text
    assert pipe_main_view.language == "fr"
    # the page's script sets `<html lang>` and `<title>` from it
    marker = _swapped(response.text, "cui-page").attributes
    assert (marker["data-language"], marker["data-title"]) == ("fr", "Formulaire de conduite")
    assert "Formulaire de conduite" in _swapped(response.text, "cui-brand").text
    assert menu.action("fr").is_checked is True
    # the header's Theme menu: its button, and its options' texts alone, which keep the
    # choice that the page marks on the options
    assert _swapped(response.text, "cui-theme-toggle").attributes["aria-label"] == "Thème"
    texts = [_element(response.text, f"cui-theme-{scheme}") for scheme in ("light", "dark")]
    assert [(text.attributes["hx-swap-oob"], text.text) for text in texts] == [
        ("innerHTML", "Clair"),
        ("innerHTML", "Sombre"),
    ]
    # a page loaded now shows them in French too
    page = pipe_client.get("/").text
    assert _element(page, "cui-theme-system").text == "Système"
    # and what it says once reloaded because its session ended (`page.js` picks a line)
    notice = _element(page, "cui-reloaded").text
    assert "Votre session a pris fin" in notice
    assert "Votre dernière action n'a pas été faite" in notice


@define_view
class _SeparatedMenu(Menu):
    """A menu whose separators separate nothing at its ends, nor each other."""

    first_separator: SeparatorAction = Factory(SeparatorAction)
    first: ActionView = Factory(lambda: ActionView(text="First"))
    separator: SeparatorAction = Factory(SeparatorAction)
    double: SeparatorAction = Factory(SeparatorAction)
    second: ActionView = Factory(lambda: ActionView(text="Second", is_enabled=False))
    last_separator: SeparatorAction = Factory(SeparatorAction)


@define_view
class _SeparatedMainView(MainView):
    app_title = "Separated"
    extension = ".separated"

    menu: _SeparatedMenu = Factory(_SeparatedMenu)


def test_a_menu_shows_only_the_separators_between_items_and_its_disabled_ones_so() -> None:
    view = _SeparatedMainView()
    view.render(RendererType.WEB)
    assert isinstance(view.renderer, WebMainRenderer)

    page = view.renderer.page_html()
    with collect_dirty() as dirty:
        view.menu.is_visible = True  # the web's menus are always there, in the header

    menu = _element(page, _widget_id(view.menu.renderer))
    separators = [
        tag for tag, attributes in menu.descendants if attributes.get("role") == "separator"
    ]
    assert len(separators) == 1
    second = _element(page, _widget_id(view.menu.second.renderer))
    assert "menu-disabled" in (second.attributes.get("class") or "")
    assert any(
        tag == "button" and "disabled" in attributes for tag, attributes in second.descendants
    )
    assert dirty == {}
