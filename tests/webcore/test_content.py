"""Tests of the web labels, images, Markdown, consoles, metrics, logs and status bar."""

from __future__ import annotations

import hashlib
import json
import re
import sys
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any
from unittest import mock

import pytest
from typing_extensions import override

pytest.importorskip("starlette")
# Starlette's test client: httpx2, which needs Python 3.11, or httpx before it
pytest.importorskip("httpx2" if sys.version_info >= (3, 11) else "httpx")

from composeui.core.registry import RendererType
from composeui.core.view import (
    Better,
    ButtonView,
    ImageView,
    LabelView,
    LogType,
    MainView,
    NotificationPermission,
    TextRole,
    child,
    define_view,
)
from composeui.webcore import webapplication
from composeui.webcore._renderers.content import (
    WebImageRenderer,
    WebLogRenderer,
    WebMarkdownRenderer,
    WebNotificationBarRenderer,
    WebStatusBarRenderer,
)
from composeui.webcore.changes import collect_dirty
from composeui.webcore.session import WebSession
from composeui.webcore.webapplication import WebApplication
from composeui.webcore.webrenderer import (
    WebRenderer,
    render_dirty,
)
from tests.console import (
    FIVES,
    MAX_LINES,
    STEP_LINES,
    ColoredRunMainView,
    FilteredRunMainView,
    RunMainView,
    is_step_of_five,
)
from tests.leftpages import LeftPagesMainView
from tests.markdown import CAPPED_HELP_HEIGHT, HelpMainView, LongHelpMainView
from tests.pagestatus import ReportMainView, report_main_view
from tests.statuszones import ZonesMainView
from tests.webcore.support import (
    _Browser,
    _Element,
    _element,
    _find,
    _page_tag,
    _part,
    _RowsMainView,
    _session_of,
    _show_pages,
    _swapped,
    _widget_id,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from starlette.testclient import TestClient

    from tests.hello import HelloMainView
    from tests.metrics import JobsMainView


def test_markdown_is_shown_as_html_its_own_markup_escaped() -> None:
    main_view = HelpMainView()
    main_view.render(RendererType.WEB)
    renderer = main_view.help.renderer
    assert isinstance(renderer, WebMarkdownRenderer)
    element = _element(renderer.to_html(), renderer.widget_id)
    assert (element.tag, element.attributes["class"]) == ("div", "cui-markdown")
    assert [tag for tag, _ in element.descendants] == ["h1", "ul", "li", "li"]
    assert element.text == "Help\n\nOpen a study\nRun it\n\n"

    with collect_dirty() as dirty:
        main_view.help.text = (
            "## Results\n\n<script>alert(1)</script>\n\n"
            "[the report](https://example.com/report) [no](javascript:alert(1))"
        )
        element = _swapped(render_dirty(dirty), renderer.widget_id)
    assert [(tag, attributes) for tag, attributes in element.descendants if tag != "p"] == [
        ("h2", {}),
        ("a", {"href": "https://example.com/report"}),
    ]
    # shown as text, not run: the browser shows the tag the text has
    assert "<script>alert(1)</script>" in element.text
    assert "<script>" not in renderer.to_html()


@pytest.mark.parametrize(
    ("role", "tag", "class_name"),
    [
        (TextRole.BODY, "span", ""),
        (TextRole.TITLE, "h2", "font-bold"),
        (TextRole.SUBTITLE, "h3", "font-semibold"),
        (TextRole.ERROR, "span", "text-error"),
    ],
)
def test_a_label_s_role_picks_its_tag_and_keeps_its_text_as_set(
    rows: _RowsMainView, role: TextRole, tag: str, class_name: str
) -> None:
    hostile = '<b onclick="x">Plan</b>\nSteel'
    rows.note.text = hostile
    rows.note.role = role
    renderer = rows.note.renderer
    assert isinstance(renderer, WebRenderer)

    element = _element(renderer.to_html(), renderer.widget_id)

    assert element.tag == tag
    classes = (element.attributes["class"] or "").split()
    assert class_name in (element.attributes["class"] or "")
    # the browser shows the line break only with this class
    assert "whitespace-pre-line" in classes
    assert element.text == hostile


def test_log_is_hidden_when_empty_and_coloured_by_type(rows: _RowsMainView) -> None:
    renderer = rows.form_log.renderer
    assert isinstance(renderer, WebLogRenderer)
    assert " hidden " in renderer.to_html()

    rows.form_log.log_message = "- first\n- second"
    rows.form_log.log_type = LogType.WARNING

    fragment = renderer.to_html()
    assert "hidden" not in fragment
    assert "text-warning" in fragment
    # the hook the page's stylesheet uses to mark the field before an error log
    assert 'data-log="warning"' in fragment
    assert "whitespace-pre-line" in fragment
    assert "- first\n- second" in fragment


def test_the_empty_log_of_a_failed_form_check_is_hidden_and_marks_its_field(
    rows: _RowsMainView,
) -> None:
    rows.length.has_form_error = True
    log = _part(rows.length, "log")

    # both marks at once, in a swap: the root that the page's stylesheet and script read
    assert log.to_html(oob=True).startswith(
        f'<p id="{log.widget_id}" hx-swap-oob="true" data-cui="log" hidden data-form-error '
        'aria-live="polite"'
    )


def test_a_timed_message_makes_the_status_bar_fetch_itself_after_the_timeout(
    main_view: HelloMainView,
) -> None:
    status_bar = main_view.status_bar
    renderer = status_bar.renderer
    assert isinstance(renderer, WebStatusBarRenderer)
    status_bar.timeout = 3.0

    def attributes() -> dict[str, str | None]:
        return _element(renderer.to_html(), renderer.widget_id).attributes

    assert "hx-get" not in attributes()  # nothing to clear yet

    status_bar.message = "Saved"

    assert attributes()["hx-get"] == f"/_composeui/widget/{renderer.widget_id}"
    assert attributes()["hx-trigger"] == "load delay:3250ms"
    assert attributes()["hx-swap"] == "outerHTML"

    status_bar.timeout = 0  # a message that never times out needs no fetch
    assert "hx-get" not in attributes()


def test_a_status_bar_and_its_zones_are_swapped_and_announced_apart() -> None:
    main_view = ZonesMainView()
    bar, zones = main_view.status_bar, main_view.zones
    bar.timeout = 0

    def run() -> None:
        zones.state.text = "Running"

    main_view.save.clicked.connect(lambda: bar.show_message("Saved"))
    main_view.run.clicked.connect(run)
    app = WebApplication(build_main_view=lambda: main_view).create_starlette_app()
    with _Browser(app) as client:
        page = client.get("/").text
        bar_id, state_id = _widget_id(bar.renderer), _widget_id(zones.state.renderer)
        saved, running = (
            client.post(
                f"/_composeui/widget/{_widget_id(button.renderer)}", data={"event": "click"}
            ).text
            for button in (main_view.save, main_view.run)
        )

    # the zones stay as they are: a message swapping them would restart a busy bar's animation
    assert _swapped(saved, bar_id).text == "Saved"
    assert _swapped(running, state_id).text == "Running"
    assert [_find(saved, state_id), _find(running, bar_id)] == [None, None]
    # a screen reader reads out the bar's changes: its message alone, not a duration each second
    footer = _element(page, bar_id)
    assert "aria-live" in footer.attributes
    assert footer.descendants == []


def test_a_message_cleared_on_a_page_not_built_reaches_the_page_at_the_next_request() -> None:
    starlette_app = WebApplication(build_main_view=report_main_view).create_starlette_app()
    with _Browser(starlette_app) as client:
        client.get("/")
        main_view = _session_of(starlette_app, client).main_view
        assert isinstance(main_view, ReportMainView)
        home = main_view.router.home
        assert main_view.router.report.status.renderer is None  # its page isn't built
        label_id = _widget_id(home.report_status.renderer)

        clicked = client.post(
            f"/_composeui/widget/{_widget_id(home.save.renderer)}", data={"event": "click"}
        )
        assert _swapped(clicked.text, label_id).text == "Saved"
        # the timer's clear, which waits for no request
        for _ in range(500):
            if home.report_status.text == "":
                break
            time.sleep(0.01)
        polled = client.get("/_composeui/jobs")

        assert _swapped(polled.text, label_id).text == ""


class _HeldTimer:
    """A `threading.Timer` that fires when the test says, on a thread of the test's."""

    def __init__(self, _interval: float, function: Callable[[], None]) -> None:
        self.fire = function
        self.daemon = False

    def start(self) -> None:
        pass

    def cancel(self) -> None:
        pass


@pytest.mark.parametrize("fired_in", ["setup_session", "loaded"])
def test_a_message_timed_out_while_its_session_is_built_clears_once_the_session_is_rendered(
    monkeypatch: pytest.MonkeyPatch, fired_in: str
) -> None:
    timers: list[_HeldTimer] = []

    def held_timer(interval: float, function: Callable[[], None]) -> _HeldTimer:
        timers.append(_HeldTimer(interval, function))
        return timers[-1]

    monkeypatch.setattr("composeui.core._views.content.threading.Timer", held_timer)
    seen_by_the_build: list[str] = []
    firings: set[threading.Thread] = set()

    def time_out(main_view: ReportMainView) -> None:
        """Let the message's timeout pass while the session is still being built."""
        firing = threading.Thread(target=timers[-1].fire)
        firings.add(firing)
        firing.start()
        firing.join(30)
        assert not firing.is_alive()
        seen_by_the_build.append(main_view.router.report.status.message)

    class BuildingApp(WebApplication[ReportMainView]):
        @override
        def setup_session(self, main_view: ReportMainView) -> None:
            main_view.router.report.status.show_message("Saved")
            if fired_in == "setup_session":
                time_out(main_view)
            else:  # the last step of the build that runs the app's code
                main_view.loaded.connect(lambda: time_out(main_view))

    starlette_app = BuildingApp(build_main_view=report_main_view).create_starlette_app()
    with _Browser(starlette_app) as client:
        page = client.get("/").text
        main_view = _session_of(starlette_app, client).main_view
        assert isinstance(main_view, ReportMainView)

    assert seen_by_the_build == ["Saved"]  # the clear waited for the session's render
    assert main_view.router.report.status.message == ""
    report_status = _element(page, _widget_id(main_view.router.home.report_status.renderer))
    assert report_status.text == ""
    # its reactive method ran in the session's render, not beside the build
    assert firings.isdisjoint(main_view.copy_threads.threads)


def test_a_notification_shows_above_the_card_and_a_close_closes_only_the_message_shown(
    client: TestClient, main_view: HelloMainView
) -> None:
    renderer = main_view.notification.renderer
    assert isinstance(renderer, WebNotificationBarRenderer)
    bar_id = renderer.widget_id
    closes: list[str] = []
    main_view.notification.closed.connect(lambda: closes.append(main_view.notification.message))
    main_view.notify("Can't save to a.txt: the disk is full.", LogType.ERROR)

    page = client.get("/").text
    shown = _element(page, bar_id)
    assert "hidden" not in shown.attributes
    assert shown.attributes["role"] == "alert"
    assert shown.text == "Can't save to a.txt: the disk is full."
    assert page.index(bar_id) < page.index('data-cui="card"')  # above the page's content
    replaced = json.loads(_element(page, f"{bar_id}-close").attributes["hx-vals"] or "")
    # meanwhile, a job's callback shows another message, which this page hasn't shown yet
    main_view.notify("Can't open b.txt.", LogType.ERROR)

    url = f"/_composeui/widget/{bar_id}"
    assert client.post(url, data=replaced).status_code == 200
    assert main_view.notification.message == "Can't open b.txt."
    assert closes == []
    for number in ("x", "\u00b2", "9" * 5000):
        assert client.post(url, data={"event": "close", "number": number}).status_code == 400

    page = client.get("/").text
    current = json.loads(_element(page, f"{bar_id}-close").attributes["hx-vals"] or "")
    response = client.post(url, data=current)

    assert "hidden" in _swapped(response.text, bar_id).attributes
    assert closes == [""]  # once, after the message is gone
    assert main_view.notification.message == ""


def test_an_information_makes_the_notification_fetch_itself_after_its_timeout(
    main_view: HelloMainView,
) -> None:
    renderer = main_view.notification.renderer
    assert isinstance(renderer, WebNotificationBarRenderer)
    main_view.notification.timeout = 0  # no timer left running past the test

    def attributes() -> dict[str, str | None]:
        return _element(renderer.to_html(), renderer.widget_id).attributes

    main_view.notify("Imported 3 rows.", LogType.WARNING)
    assert attributes()["role"] == "alert"
    assert "hx-get" not in attributes()  # stays until closed

    main_view.notification.timeout = 3.0
    main_view.notify("Imported 3 rows.")

    assert attributes()["role"] == "status"
    assert attributes()["hx-get"] == f"/_composeui/widget/{renderer.widget_id}"
    assert attributes()["hx-trigger"] == "load delay:3250ms"
    main_view.clear_notification()


def test_a_system_notification_is_named_to_the_page_which_reports_the_permission(
    client: TestClient, main_view: HelloMainView
) -> None:
    renderer = main_view.notification.renderer
    assert isinstance(renderer, WebNotificationBarRenderer)
    url = f"/_composeui/widget/{renderer.widget_id}"
    permissions: list[NotificationPermission] = []
    main_view.notification.permission_changed.connect(permissions.append)

    def bar() -> dict[str, str | None]:
        return _element(client.get("/").text, renderer.widget_id).attributes

    main_view.notify_system("Run 1 ended")
    main_view.clear_notification()  # as its timeout does, before a tab behind polls again
    shown = bar()
    assert (shown["data-system"], shown["data-title"], shown["data-body"]) == (
        "1",
        main_view.title,
        "Run 1 ended",
    )
    main_view.notify("Saved")  # for the page only
    assert (bar()["data-system"], bar()["data-body"]) == ("1", "Run 1 ended")
    main_view.ask_system_notifications()  # as a click's callback does
    assert bar()["data-asks"] == "1"

    for value in ("ask", "granted", "granted"):
        assert client.post(url, data={"event": "permission", "value": value}).status_code == 200
    assert client.post(url, data={"event": "permission", "value": "yes"}).status_code == 400

    assert permissions == [NotificationPermission.ASK, NotificationPermission.GRANTED]
    assert main_view.system_notifications == NotificationPermission.GRANTED
    assert bar()["data-permission"] == "granted"  # what the page compares its own with
    main_view.clear_notification()


def test_a_disabled_notification_shows_its_close_button_disabled(main_view: HelloMainView) -> None:
    renderer = main_view.notification.renderer
    assert isinstance(renderer, WebNotificationBarRenderer)
    main_view.notify("Can't save", LogType.ERROR)

    main_view.notification.is_enabled = False  # the server then refuses a close

    assert "disabled" in _element(renderer.to_html(), f"{renderer.widget_id}-close").attributes


def test_a_console_sends_only_its_new_lines_then_the_line_being_written() -> None:
    views: list[RunMainView] = []

    class RunApp(WebApplication[RunMainView]):
        @override
        def setup_session(self, main_view: RunMainView) -> None:
            views.append(main_view)

    with _Browser(RunApp(build_main_view=RunMainView).create_starlette_app()) as client:
        page = client.get("/").text
        (view,) = views
        output_id, run_id = _widget_id(view.output.renderer), _widget_id(view.run.renderer)
        console = _element(page, f"{output_id}-text")
        assert console.tag == "pre"
        assert console.text == "Ready <ok>\n"
        # how many lines the page keeps, the line being written not counted
        assert _element(page, f"{output_id}-last").attributes["data-kept"] == "1"

        for _ in range(2):
            body = client.post(f"/_composeui/widget/{run_id}", data={"event": "click"}).text
            assert f'id="{output_id}" hx-swap-oob' not in body
            assert f'hx-swap-oob="beforebegin:#{output_id}-last"' in body
            # the run's lines, the last run's progress line ended as the first of them
            assert (body.count("Step "), "Ready" in body) == (STEP_LINES, False)
            last = _swapped(body, f"{output_id}-last")
            assert (last.text, last.attributes["data-kept"]) == (
                "Progress 100%",
                str(len(view.output.lines)),
            )

        view.run.clicked.connect(lambda: setattr(view.output, "text", "New run"))
        body = client.post(f"/_composeui/widget/{run_id}", data={"event": "click"}).text
        _swapped(body, output_id)  # whole
        assert _element(body, f"{output_id}-text").text == "New run"


def test_a_console_s_height_sets_its_text_s_size_past_the_page_s_maximum() -> None:
    main_view = RunMainView()
    main_view.output.height = 320
    main_view.render(RendererType.WEB)
    renderer = main_view.output.renderer
    assert isinstance(renderer, WebRenderer)
    text_id = f"{renderer.widget_id}-text"
    console = _element(renderer.to_html(), text_id)
    assert console.attributes["style"] == "height: 320px; max-height: none"

    with collect_dirty() as dirty:
        main_view.output.height = None
        body = render_dirty(dirty)
    _swapped(body, renderer.widget_id)
    assert "style" not in _element(body, text_id).attributes


def test_a_console_sends_the_line_shown_alone_and_draws_it_with_the_whole_console() -> None:
    views: list[RunMainView] = []

    class RunApp(WebApplication[RunMainView]):
        @override
        def setup_session(self, main_view: RunMainView) -> None:
            views.append(main_view)

    with _Browser(RunApp(build_main_view=RunMainView).create_starlette_app()) as client:
        client.get("/")
        (view,) = views
        output_id, run_id = _widget_id(view.output.renderer), _widget_id(view.run.renderer)
        for _ in range(2):  # Ready to Step 10 dropped
            client.post(f"/_composeui/widget/{run_id}", data={"event": "click"})
        is_showing = True

        def show() -> None:
            if is_showing:
                view.output.show_line(view.output.first_line + 1)

        view.run.clicked.connect(show)
        # the run's lines, then the mark of Step 42, numbered as the page numbers its lines
        body = client.post(f"/_composeui/widget/{run_id}", data={"event": "click"}).text
        assert f'id="{output_id}" hx-swap-oob' not in body
        mark = _swapped(body, f"{output_id}-mark").attributes
        assert (mark["data-line"], mark["data-level"], mark["data-shows"]) == ("42", "info", "1")
        assert view.output.lines[42 - view.output.first_line] == "Step 42"
        page = client.get("/").text
        assert _element(page, f"{output_id}-text").attributes["data-first-line"] == "41"
        assert _element(page, f"{output_id}-mark").attributes["data-line"] == "42"

        # new lines alone don't send it again; a new text, drawn whole, has none
        is_showing = False
        body = client.post(f"/_composeui/widget/{run_id}", data={"event": "click"}).text
        assert f"{output_id}-mark" not in body
        # more lines than it keeps since the last update, some never sent: drawn whole, as
        # the page's count of the lines it dropped would miss them
        view.output.append("".join(f"Burst {index}\n" for index in range(MAX_LINES)))
        body = client.post(f"/_composeui/widget/{run_id}", data={"event": "click"}).text
        _swapped(body, output_id)  # whole
        first_line = _element(body, f"{output_id}-text").attributes["data-first-line"]
        assert first_line == str(view.output.first_line)
        view.output.text = "New run"
        body = client.post(f"/_composeui/widget/{run_id}", data={"event": "click"}).text
        assert "data-line" not in _element(body, f"{output_id}-mark").attributes


def test_a_console_sends_the_lines_its_filter_shows_and_marks_them_once_shown() -> None:
    view = FilteredRunMainView()
    view.render(RendererType.WEB)
    renderer = view.output.renderer
    assert isinstance(renderer, WebRenderer)
    output_id = renderer.widget_id
    assert _element(renderer.to_html(), f"{output_id}-text").text == ""  # Ready, hidden

    def update(change: Callable[[], object]) -> str:
        with collect_dirty() as dirty:
            change()
            return render_dirty(dirty)

    def kept(body: str) -> str | None:
        return _swapped(body, f"{output_id}-last").attributes["data-kept"]

    body = update(view.run.clicked.emit)  # Step 1 to Step 30, then Progress 100%, hidden
    assert f'id="{output_id}" hx-swap-oob' not in body
    assert (re.findall(r"Step \d+", body), kept(body)) == (FIVES, "6")
    assert _swapped(body, f"{output_id}-last").text == ""
    body = update(view.show_hidden.clicked.emit)
    assert "data-line" not in _swapped(body, f"{output_id}-mark").attributes
    # the page drops Step 5 and Step 10 with the oldest lines
    body = update(view.run.clicked.emit)
    assert re.findall(r"Step \d+", body) == [f"Step {step}" for step in range(35, 61, 5)]
    assert kept(body) == "10"

    body = update(view.all_lines.clicked.emit)  # whole
    _swapped(body, output_id)
    text = _element(body, f"{output_id}-text")
    assert (text.text, text.attributes["data-first-line"]) == (view.output.text, "11")
    assert _element(body, f"{output_id}-mark").attributes["data-line"] == "24"

    # the page numbers the lines it shows: Step 15, the first, is its line 0
    body = update(lambda: setattr(view.output, "line_filter", is_step_of_five))
    assert _element(body, f"{output_id}-text").attributes["data-first-line"] == "0"
    # the line being written, marked, then hidden as it ends: the next line isn't marked
    body = update(lambda: view.output.append("\nStep 65"))
    body = update(lambda: view.output.show_line(view.output.line_count, LogType.ERROR))
    assert _swapped(body, f"{output_id}-mark").attributes["data-line"] == "10"
    body = update(lambda: view.output.append(" failed\nStep 70\n"))
    assert re.findall(r"Step \d+", body) == ["Step 70"]
    assert "data-line" not in _swapped(body, f"{output_id}-mark").attributes


def test_a_console_shows_its_ansi_colors_in_inline_styles_and_drops_them_when_asked() -> None:
    views: list[ColoredRunMainView] = []

    class ColorsApp(WebApplication[ColoredRunMainView]):
        @override
        def setup_session(self, main_view: ColoredRunMainView) -> None:
            views.append(main_view)

    def styles(markup: str, element_id: str) -> list[str | None]:
        """Get the inline styles of an element's parts."""
        found = _element(markup, element_id).descendants
        return [attributes.get("style") for _, attributes in found if "style" in attributes]

    app = ColorsApp(build_main_view=ColoredRunMainView)
    with _Browser(app.create_starlette_app()) as client:
        page = client.get("/").text
        (view,) = views
        output_id = _widget_id(view.output.renderer)
        console = _element(page, f"{output_id}-text")
        assert console.text == "ERROR <x> bg\ngreen"  # the text, not markup
        assert styles(page, f"{output_id}-text") == [
            "color:#cd3131;font-weight:bold",
            "background-color:#0dbc79",
            "color:#0dbc79",
        ]

        body = client.post(
            f"/_composeui/widget/{_widget_id(view.more.renderer)}", data={"event": "click"}
        ).text
        assert f'id="{output_id}" hx-swap-oob' not in body  # only the new lines
        assert 'style="color:#2472c8;font-style:italic;text-decoration:underline"' in body

        view.output.ansi_colors = False
        body = client.post(
            f"/_composeui/widget/{_widget_id(view.more.renderer)}", data={"event": "click"}
        ).text
        _swapped(body, output_id)  # whole
        assert styles(body, f"{output_id}-text") == []


def test_a_console_uses_the_translated_copy_confirmation_with_older_labels() -> None:
    views: list[RunMainView] = []

    class RunApp(WebApplication[RunMainView]):
        @override
        def setup_session(self, main_view: RunMainView) -> None:
            main_view.set_language("fr")
            main_view.output.texts = {"copy": "Copier le journal", "save": "Exporter le journal"}
            views.append(main_view)

    with _Browser(RunApp(build_main_view=RunMainView).create_starlette_app()) as client:
        page = client.get("/").text
        console = _element(page, _widget_id(views[-1].output.renderer))
        buttons = [attributes for tag, attributes in console.descendants if tag == "button"]
        assert [button["aria-label"] for button in buttons] == ["Copier le journal"]
        assert "Copié" in console.text


def test_a_console_s_link_downloads_its_text() -> None:
    views: list[RunMainView] = []

    class RunApp(WebApplication[RunMainView]):
        @override
        def setup_session(self, main_view: RunMainView) -> None:
            main_view.output.export_filename = "run é.log"
            views.append(main_view)

    with _Browser(RunApp(build_main_view=RunMainView).create_starlette_app()) as client:
        page = client.get("/").text
        (view,) = views
        output_id = _widget_id(view.output.renderer)
        links = [a for tag, a in _element(page, output_id).descendants if tag == "a"]
        tag = _page_tag(page)
        assert [(a["href"], "download" in a) for a in links] == [
            (f"/_composeui/widget/{output_id}/text?session={tag}", True)
        ]
        view.output.append("Step 1 <done>\n")

        response = client.get(f"/_composeui/widget/{output_id}/text?session={tag}")
        run_id = _widget_id(view.run.renderer)
        unknown = client.get(f"/_composeui/widget/{run_id}/text?session={tag}")
        # a link that names no session's page, which a redirect would save as the file
        untagged = client.get(f"/_composeui/widget/{output_id}/text", follow_redirects=False)

    assert response.text == "Ready <ok>\nStep 1 <done>\n"
    assert response.headers["content-type"] == "text/plain; charset=utf-8"
    assert response.headers["content-disposition"].endswith("filename*=UTF-8''run%20%C3%A9.log")
    assert unknown.status_code == 404
    assert untagged.status_code == 404


def _badge(stat: _Element) -> tuple[str, ...] | None:
    """Get the classes of a stat's badge, None without one."""
    for tag, attributes in stat.descendants:
        if tag == "span" and "badge" in (attributes.get("class") or "").split():
            return tuple((attributes.get("class") or "").split())
    return None


def test_a_metric_is_a_stat_with_its_change_as_a_badge_colored_by_its_better_way(
    jobs: tuple[TestClient, JobsMainView],
) -> None:
    client, view = jobs
    running, failed = view.summary.running, view.summary.failed
    running_id, failed_id = _widget_id(running.renderer), _widget_id(failed.renderer)
    page = client.get("/").text
    stat = _element(page, running_id)
    assert "stat" in (stat.attributes.get("class") or "").split()
    assert "↑ 2 since yesterday" in stat.text
    badge = _badge(stat)
    assert badge is not None
    assert "badge-success" in badge
    assert _badge(_element(page, failed_id)) is None  # no change given

    running.delta = -2
    failed.label = "<Failed>"
    failed.delta = 0
    stat = _element(client.get(f"/_composeui/widget/{running_id}").text, running_id)
    assert "↓ 2 since yesterday" in stat.text
    badge = _badge(stat)
    assert badge is not None
    assert "badge-error" in badge
    stat = _element(client.get(f"/_composeui/widget/{failed_id}").text, failed_id)
    assert "<Failed>" in stat.text  # escaped, shown as text
    badge = _badge(stat)
    assert badge is not None
    assert "badge-success" not in badge
    assert "badge-error" not in badge

    with collect_dirty() as dirty:
        running.delta_format = ".1f"
        stat = _swapped(render_dirty(dirty), running_id)
    assert "↓ 2.0 since yesterday" in stat.text
    running.delta = -1 / 3
    running.delta_text = ""
    stat = _element(client.get(f"/_composeui/widget/{running_id}").text, running_id)
    assert "↓ 0.3" in stat.text

    # fewer jobs running is better: the fall turns green
    with collect_dirty() as dirty:
        running.better = Better.LOWER
        badge = _badge(_swapped(render_dirty(dirty), running_id))
    assert badge is not None
    assert "badge-success" in badge
    running.better = Better.NEITHER
    badge = _badge(_element(client.get(f"/_composeui/widget/{running_id}").text, running_id))
    assert badge is not None
    assert "badge-success" not in badge
    assert "badge-error" not in badge


@define_view
class _PictureMainView(MainView):
    picture: ImageView = child(ImageView, description="A curve")


class _PictureApp(WebApplication[_PictureMainView]):
    """Serves `_PictureMainView`, keeping each session's main view."""

    def __init__(self, image: Path | bytes | None = None, **kwargs: Any) -> None:
        super().__init__(build_main_view=_PictureMainView, **kwargs)
        self.image = image
        self.session_views: list[_PictureMainView] = []

    @override
    def setup_session(self, main_view: _PictureMainView) -> None:
        main_view.picture.image = self.image
        self.session_views.append(main_view)


_PNG = b"\x89PNG\r\n\x1a\n image"
_SVG = b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>"


def test_a_picture_that_the_browser_keeps_never_renews_the_cookie() -> None:
    """The browser would set it again each time it shows the picture from its cache."""
    with (
        mock.patch.object(webapplication, "_COOKIE_RENEWAL", 0.0),  # each answer renews it
        _Browser(_PictureApp(_PNG).create_starlette_app()) as browser,
    ):
        page = browser.get("/")
        poll = browser.get("/_composeui/jobs")
        picture = browser.get(_picture_address(page.text))

    assert "set-cookie" in poll.headers
    assert picture.status_code == 200
    assert "set-cookie" not in picture.headers


def _picture_address(html: str) -> str:
    match = re.search(r'src="(/_composeui/widget/[^"]+/picture\?version=[^"]+)"', html)
    assert match is not None, html
    return match.group(1)


@pytest.mark.parametrize(
    ("content", "media_type"),
    [
        (_PNG, "image/png"),
        (b"\xff\xd8\xff\xe0 image", "image/jpeg"),
        (b"GIF87a image", "image/gif"),
        (b"GIF89a image", "image/gif"),
        (b"RIFF\x00\x00\x00\x00WEBP image", "image/webp"),
        (b"BM image", "image/bmp"),
        (b"\x00\x00\x01\x00 image", "image/x-icon"),
        (_SVG, "image/svg+xml"),
        (b"\xef\xbb\xbf<?xml version='1.0'?>\n<!-- a comment -->\n" + _SVG, "image/svg+xml"),
    ],
)
def test_an_image_is_served_by_its_content_s_type_for_the_browser_to_keep(
    content: bytes, media_type: str
) -> None:
    with _Browser(_PictureApp(content).create_starlette_app()) as browser:
        page = browser.get("/")
        assert 'alt="A curve"' in page.text
        response = browser.get(_picture_address(page.text))

    assert response.status_code == 200
    assert response.content == content
    assert response.headers["content-type"] == media_type
    assert response.headers["cache-control"].startswith("private,")
    # an SVG opened on its own runs no script
    assert "default-src 'none'; style-src 'unsafe-inline'" in response.headers.get_list(
        "content-security-policy"
    )


@pytest.mark.parametrize(
    "image",
    [
        None,
        b"secret text, not an image",
        b"RIFF\x00\x00\x00\x00WAVE sound",
        b"<html><body>no vector here</body></html>",
        b"text before <svg>",
        Path("missing.png"),
    ],
)
def test_what_is_no_image_shows_its_description_and_serves_nothing(
    image: Path | bytes | None,
) -> None:
    app = _PictureApp(image)
    with _Browser(app.create_starlette_app()) as browser:
        page = browser.get("/")
        (main_view,) = app.session_views
        assert isinstance(main_view.picture.renderer, WebImageRenderer)
        widget_id = main_view.picture.renderer.widget_id
        answer = browser.get(f"/_composeui/widget/{widget_id}/picture?version=any")

    assert f'<span id="{widget_id}" data-cui="image">A curve</span>' in page.text
    assert answer.status_code == 404


def test_a_file_that_is_no_image_is_never_served_under_any_version(tmp_path: Path) -> None:
    """An app may set a path that a user typed: only an image of it may leave the server."""
    secret = tmp_path / "secret.png"
    secret.write_bytes(b"not an image")
    app = _PictureApp(secret)
    with _Browser(app.create_starlette_app()) as browser:
        browser.get("/")
        (main_view,) = app.session_views
        assert isinstance(main_view.picture.renderer, WebImageRenderer)
        widget_id = main_view.picture.renderer.widget_id
        digest = hashlib.sha256(b"not an image").hexdigest()[:16]
        answer = browser.get(f"/_composeui/widget/{widget_id}/picture?version={digest}")

    assert answer.status_code == 404


def test_a_new_image_swaps_its_address_and_the_old_one_answers_no_other_image(
    tmp_path: Path,
) -> None:
    """A browser keeps an address for good: another image under it would show stale for ever."""
    path = tmp_path / "logo.png"
    path.write_bytes(_PNG)

    @define_view
    class ChangedPictureMainView(MainView):
        picture: ImageView = child(ImageView, image=path, description="Logo")
        change: ButtonView = child(ButtonView, text="Change")

        @override
        def __attrs_post_init__(self) -> None:
            super().__attrs_post_init__()
            self.change.clicked.connect(self._change)

        def _change(self) -> None:
            self.picture.image = _PNG + b" other"

    views: list[ChangedPictureMainView] = []

    class ChangedPictureApp(WebApplication[ChangedPictureMainView]):
        @override
        def setup_session(self, main_view: ChangedPictureMainView) -> None:
            views.append(main_view)

    app = ChangedPictureApp(build_main_view=ChangedPictureMainView)
    with _Browser(app.create_starlette_app()) as browser:
        old_address = _picture_address(browser.get("/").text)
        assert browser.get(old_address).content == _PNG

        button = views[0].change.renderer
        assert isinstance(button, WebRenderer)
        swapped = browser.post(f"/_composeui/widget/{button.widget_id}", data={"event": "click"})

        new_address = _picture_address(swapped.text)
        assert 'hx-swap-oob="true"' in swapped.text
        assert new_address != old_address
        assert browser.get(new_address).content == _PNG + b" other"
        assert browser.get(old_address).status_code == 404


@define_view
class TallPictureMainView(MainView):
    picture: ImageView = child(ImageView, image=_PNG, height=120)


def test_an_image_s_height_sets_its_size_on_the_page() -> None:
    app: WebApplication[TallPictureMainView] = WebApplication(build_main_view=TallPictureMainView)
    with _Browser(app.create_starlette_app()) as browser:
        assert 'style="height: 120px"' in browser.get("/").text


def test_an_image_is_only_served_to_its_own_session() -> None:
    """A widget's id is the same in each session: an image can be private to its own."""
    app = _PictureApp(_PNG)
    starlette_app = app.create_starlette_app()
    with _Browser(starlette_app) as owner, _Browser(starlette_app) as other:
        address = _picture_address(owner.get("/").text)
        assert owner.get(address).status_code == 200
        without_session = other.get(address)
        app.image = b"\x89PNG\r\n\x1a\n another image"
        # the same widget's id, at another version
        assert _picture_address(other.get("/").text).split("?")[0] == address.split("?")[0]
        with_another_session = other.get(address)

    assert without_session.status_code == 404
    assert with_another_session.status_code == 404
    assert "no-store" in with_another_session.headers["cache-control"]


@define_view
class LabelMainView(MainView):
    note: LabelView = child(LabelView, text="Note")


def test_a_widget_that_is_no_image_serves_nothing_at_an_image_s_address() -> None:
    views: list[LabelMainView] = []

    class LabelApp(WebApplication[LabelMainView]):
        @override
        def setup_session(self, main_view: LabelMainView) -> None:
            views.append(main_view)

    with _Browser(LabelApp(build_main_view=LabelMainView).create_starlette_app()) as browser:
        browser.get("/")
        note = views[0].note.renderer
        assert isinstance(note, WebRenderer)
        assert browser.get(f"/_composeui/widget/{note.widget_id}/picture").status_code == 404


def test_a_console_built_again_tells_the_line_shown_since_from_the_one_shown_before() -> None:
    """The browser scrolls to the marked line as the count of the lines shown changes."""
    main_view = LeftPagesMainView()
    log = main_view.router.pipe.log
    session = WebSession(main_view, kept_pages=2)
    log.text = "One\nTwo\nThree\n"
    log.show_line(1)

    def shows() -> tuple[str | None, str | None]:
        page = _show_pages(session, "pipe")
        mark = _element(page, f"{_widget_id(log.renderer)}-mark").attributes
        return mark["data-line"], mark["data-shows"]

    assert shows() == ("1", "1")
    _show_pages(session, "pump", "help")
    assert shows() == ("1", "1")
    _show_pages(session, "pump", "help")
    log.show_line(1)  # again, while its page is freed
    assert shows() == ("1", "2")
    session.close()


def test_a_markdown_view_takes_its_max_height_and_the_focus_to_scroll() -> None:
    view = LongHelpMainView()
    view.render(RendererType.WEB)
    renderer = view.help.renderer
    assert isinstance(renderer, WebRenderer)
    widget_id = _widget_id(renderer)

    capped = _element(renderer.to_html(), widget_id).attributes

    assert f"max-height: {CAPPED_HELP_HEIGHT}px" in (capped["style"] or "")
    assert capped["tabindex"] == "0"

    view.help.max_height = None
    whole = _element(renderer.to_html(), widget_id).attributes

    assert "style" not in whole
    assert "tabindex" not in whole
