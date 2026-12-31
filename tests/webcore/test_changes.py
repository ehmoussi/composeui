"""Tests of the changes that come with a response: what code, jobs and threads change."""

from __future__ import annotations

import contextlib
import sys
import threading
import time
from html import unescape
from types import SimpleNamespace
from typing import TYPE_CHECKING, Callable

import pytest

pytest.importorskip("starlette")
# Starlette's test client: httpx2, which needs Python 3.11, or httpx before it
pytest.importorskip("httpx2" if sys.version_info >= (3, 11) else "httpx")

from typing_extensions import override

from composeui.core.jobs import DisplayDelay
from composeui.core.model import Model
from composeui.core.view import (
    ButtonView,
    DialogView,
    LabelView,
    ListView,
    MainView,
    TableView,
    VerticalView,
    child,
    define_view,
)
from composeui.webcore.changes import collect_dirty
from composeui.webcore.session import WebSession
from composeui.webcore.webrenderer import (
    WebRenderer,
    render_dirty,
)

if TYPE_CHECKING:
    from collections.abc import Generator, Iterator

    from markupsafe import Markup
    from starlette.testclient import TestClient

    from composeui.core.jobs import Job, Jobs
    from tests.hello import HelloMainView
    from tests.horizontal import HorizontalMainView
    from tests.pages import PagesMainView
    from tests.pipeform import PipeMainView

from tests.webcore.support import (
    _contains,
    _element,
    _field_id,
    _find,
    _part,
    _swapped,
    _widget_id,
)


def test_one_keystroke_fans_out_to_the_log_the_summary_and_the_status_bar(
    main_view: HelloMainView, client: TestClient
) -> None:
    assert main_view.form.name.log_message == "A name is mandatory"
    input_id = _field_id(main_view.form.name)

    body = client.post(
        f"/_composeui/widget/{input_id}", data={"value": "Bob", "event": "input"}
    ).text

    assert main_view.form.name.text == "Bob"
    assert "hidden" in _swapped(body, _widget_id(_part(main_view.form.name, "log"))).attributes
    summary = _swapped(body, _widget_id(main_view.summary.renderer))
    assert summary.text == "Bob hasn't said how old they are."
    assert _swapped(body, _widget_id(main_view.status_bar.renderer)).text == "Hello, Bob!"
    assert _find(body, input_id) is None  # the field being typed in is never swapped back


def test_a_changed_field_inside_a_changed_group_is_swapped_once(
    pipe_main_view: PipeMainView,
) -> None:
    main_pipe = pipe_main_view.pages.inputs.pipe_form.main_pipe
    group, radius = main_pipe.renderer, _part(main_pipe.radius, "field")
    assert isinstance(group, WebRenderer)

    with collect_dirty() as dirty:
        main_pipe.is_enabled = False
        main_pipe.radius.value = 1.0
    body = render_dirty(dirty)

    assert set(dirty) == {group.widget_id, radius.widget_id}
    # htmx would swap it twice otherwise: it only arrives within its group's fragment
    assert body.count(f'id="{radius.widget_id}"') == 1
    assert "hx-swap-oob" not in _element(body, radius.widget_id).attributes
    assert _swapped(body, group.widget_id).tag == "fieldset"


def test_a_fragment_swapped_again_has_the_root_of_its_view_as_it_is_at_each_swap(
    tables: tuple[TestClient, HorizontalMainView],
) -> None:
    _client, main_view = tables
    table = main_view.tables.narrow
    table_id = _widget_id(table.renderer)

    def swap(change: Callable[[], None]) -> dict[str, str | None]:
        with collect_dirty() as dirty:
            change()
        attributes = _swapped(render_dirty(dirty), table_id).attributes
        assert (attributes["id"], attributes["data-cui"]) == (table_id, "table")
        return attributes

    def shows(attributes: dict[str, str | None]) -> tuple[str | None, bool, bool]:
        return (attributes.get("title"), "hidden" in attributes, "data-enlargeable" in attributes)

    # the swaps that keep the root alternate with those that change it, both ways
    assert shows(swap(lambda: setattr(table, "tooltip", "Runs"))) == ("Runs", False, False)
    assert shows(swap(lambda: setattr(table, "tooltip", ""))) == (None, False, False)
    assert shows(swap(lambda: setattr(table, "is_visible", False))) == (None, True, False)
    assert shows(swap(lambda: setattr(table, "is_visible", True))) == (None, False, False)
    assert shows(swap(lambda: setattr(table, "can_enlarge", True))) == (None, False, True)
    assert shows(swap(lambda: setattr(table, "can_enlarge", False))) == (None, False, False)
    assert shows(swap(lambda: setattr(table, "tooltip", "Runs again"))) == (
        "Runs again",
        False,
        False,
    )


def test_the_page_asks_for_what_jobs_change_while_they_run(
    pages_views: list[PagesMainView], pages_client: TestClient
) -> None:
    page = pages_client.get("/results").text
    assert "hx-get" not in _element(page, "cui-jobs").attributes  # no job yet
    (main_view,) = pages_views
    results, submit = main_view.router.results, main_view.router.inputs.submit
    total_id = _widget_id(results.total.renderer)
    release = threading.Event()

    def work(_job: Job[int]) -> int:
        release.wait(10)
        return 7

    def show(total: int) -> None:
        results.total.text = f"Total: {total}"

    def start() -> None:
        main_view.jobs.start(work).finished.connect(show)

    submit.clicked.connect(start)
    response = pages_client.post(
        f"/_composeui/widget/{_widget_id(submit.renderer)}", data={"event": "click"}
    )
    poller = _swapped(response.text, "cui-jobs").attributes
    assert poller["hx-get"] == "/_composeui/jobs"
    assert poller["hx-swap"] == "outerHTML"
    assert "hx-get" in _element(pages_client.get("/_composeui/jobs").text, "cui-jobs").attributes

    release.set()
    deadline = time.monotonic() + 10
    while main_view.jobs.is_running and time.monotonic() < deadline:
        time.sleep(0.01)
    polled = pages_client.get("/_composeui/jobs").text

    assert "hx-get" not in _element(polled, "cui-jobs").attributes  # over: done asking
    assert _swapped(polled, total_id).text == "Total: 7"


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """Return the clock of the jobs, whose `now` only the test moves."""
    clock = SimpleNamespace(now=100.0)
    fake_time = SimpleNamespace(monotonic=lambda: clock.now, sleep=time.sleep)
    monkeypatch.setattr("composeui.core.jobs.time", fake_time)
    return clock


def _polled_trigger(client: TestClient) -> str | None:
    """Return when the page asks again for what the jobs changed, as a poll's answer says."""
    poller = _element(client.get("/_composeui/jobs").text, "cui-jobs")
    return poller.attributes.get("hx-trigger")


def _wait_until(is_done: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 10
    while not is_done():
        assert time.monotonic() < deadline
        time.sleep(0.01)


def _wait_for_threads(jobs: Jobs) -> None:
    _wait_until(lambda: not jobs.has_workers)


def test_the_page_asks_soon_after_a_start_then_as_often_as_the_shortest_display_delay(
    pages_views: list[PagesMainView], pages_client: TestClient, clock: SimpleNamespace
) -> None:
    pages_client.get("/results")
    (main_view,) = pages_views
    release, release_live = threading.Event(), threading.Event()
    slow = main_view.jobs.task(lambda _job: release.wait(10))
    live = main_view.build_task(
        lambda _job: release_live.wait(10),
        display_delay=DisplayDelay(first=0.08, growth=0.25, longest=0.1),
    )
    submit = main_view.router.inputs.submit

    def start() -> None:
        slow.start()

    submit.clicked.connect(start)
    try:
        click = f"/_composeui/widget/{_widget_id(submit.renderer)}"
        answer = pages_client.post(click, data={"event": "click"}).text
        assert _swapped(answer, "cui-jobs").attributes["hx-trigger"] == "load delay:50ms"
        clock.now += 0.4
        assert _polled_trigger(pages_client) == "load delay:200ms"  # half of the time since
        clock.now += 60.0
        assert _polled_trigger(pages_client) == "load delay:300ms"

        live.start()
        assert _polled_trigger(pages_client) == "load delay:80ms"  # the shortest of the two
        clock.now += 60.0
        assert _polled_trigger(pages_client) == "load delay:100ms"
        release_live.set()
        deadline = time.monotonic() + 10
        while live.is_running and time.monotonic() < deadline:
            time.sleep(0.01)
        assert _polled_trigger(pages_client) == "load delay:300ms"  # the first one's again
    finally:
        release.set()
        release_live.set()
        _wait_for_threads(main_view.jobs)


def test_the_page_first_asks_for_a_run_that_waits_for_a_newer_call_once_it_started(
    pages_views: list[PagesMainView], pages_client: TestClient, clock: SimpleNamespace
) -> None:
    pages_client.get("/results")
    (main_view,) = pages_views
    release = threading.Event()
    task = main_view.jobs.task(
        lambda _job, _value: release.wait(10), debounce=20.0, display_delay=DisplayDelay(first=0.1)
    )

    try:
        task.start_latest(1)
        assert _polled_trigger(pages_client) == "load delay:20100ms"
        clock.now += 15.0
        assert _polled_trigger(pages_client) == "load delay:5100ms"
        clock.now += 5.0  # the function starts: its wait is no part of its time
        assert _polled_trigger(pages_client) == "load delay:100ms"
        task.start_latest(2)  # it waits from this call
        assert _polled_trigger(pages_client) == "load delay:20100ms"
        task.cancel()  # the wait for a newer call ends with it
        assert _polled_trigger(pages_client) == "load delay:50ms"
    finally:
        task.cancel()
        release.set()
        _wait_for_threads(main_view.jobs)


def test_the_waits_go_on_through_the_runs_that_a_run_s_end_starts(
    pages_views: list[PagesMainView], pages_client: TestClient, clock: SimpleNamespace
) -> None:
    pages_client.get("/results")
    (main_view,) = pages_views
    ends = [threading.Event() for _ in range(3)]
    task = main_view.jobs.task(lambda _job, number: ends[number].wait(10))
    # a run waits for a newer call: the page first asks once it is over
    late = main_view.jobs.task(lambda _job: None, debounce=20.0)
    started: list[int] = []

    def start(number: int) -> None:
        task.start(number)
        started.append(number)

    def start_next(_result: object) -> None:
        if started == [0]:
            start(1)
        elif started == [0, 1]:
            late.start_latest()

    task.finished.connect(start_next)
    submit = main_view.router.inputs.submit
    submit.clicked.connect(lambda: start(2))

    clock.now += 60.0  # long after the app's start
    try:
        start(0)
        clock.now += 0.4
        ends[0].set()
        _wait_until(lambda: started == [0, 1])
        assert _polled_trigger(pages_client) == "load delay:200ms"  # from the first run's start
        clock.now += 60.0
        ends[1].set()
        _wait_until(lambda: late.is_running)
        assert _polled_trigger(pages_client) == "load delay:20050ms"
        # a click is the user's: its run shows soon
        click = f"/_composeui/widget/{_widget_id(submit.renderer)}"
        answer = pages_client.post(click, data={"event": "click"}).text
        assert _swapped(answer, "cui-jobs").attributes["hx-trigger"] == "load delay:50ms"
    finally:
        late.cancel()
        for end in ends:
            end.set()
        _wait_for_threads(main_view.jobs)


def test_a_run_s_end_starts_one_while_the_user_s_waits_for_a_newer_call(
    pages_views: list[PagesMainView], pages_client: TestClient, clock: SimpleNamespace
) -> None:
    pages_client.get("/results")
    (main_view,) = pages_views
    first_ends, next_ends = threading.Event(), threading.Event()
    search = main_view.jobs.task(lambda _job: None, debounce=20.0)
    following = main_view.jobs.task(lambda _job: next_ends.wait(10))

    def start_following(_result: object) -> None:
        following.start()

    main_view.jobs.start(lambda _job: first_ends.wait(10)).finished.connect(start_following)
    try:
        clock.now += 60.0
        search.start_latest()
        first_ends.set()
        _wait_until(lambda: following.is_running)
        assert _polled_trigger(pages_client) == "load delay:50ms"  # not after the search's wait
    finally:
        search.cancel()
        first_ends.set()
        next_ends.set()
        _wait_for_threads(main_view.jobs)


def test_the_waits_go_on_through_the_runs_of_a_task_that_repeats(
    pages_views: list[PagesMainView], pages_client: TestClient, clock: SimpleNamespace
) -> None:
    pages_client.get("/results")
    (main_view,) = pages_views
    runs: list[float] = []
    release = threading.Event()

    def work(_job: Job[None, object]) -> None:
        runs.append(clock.now)
        if len(runs) > 1:
            release.wait(10)

    task = main_view.jobs.task(work, every=0.001)
    try:
        task.start()
        _wait_until(lambda: task.has_result)
        _polled_trigger(pages_client)  # its answer comes once the run's callback is over
        clock.now += 60.0  # the next run is due
        _wait_until(lambda: len(runs) > 1)
        assert _polled_trigger(pages_client) == "load delay:300ms"
    finally:
        task.cancel()
        release.set()
        _wait_for_threads(main_view.jobs)


class _FollowingModel(Model):
    """A model to which another session writes before each request."""

    def __init__(self, on_write: Callable[[], None]) -> None:
        super().__init__()
        self._on_write = on_write

    @override
    def _take_others_changes(self) -> list[Callable[[], None]]:
        return [self._on_write]


def test_a_run_that_another_session_s_write_starts_doesn_t_have_the_page_ask_soon(
    pages_views: list[PagesMainView], pages_client: TestClient, clock: SimpleNamespace
) -> None:
    pages_client.get("/results")
    (main_view,) = pages_views
    release = threading.Event()
    task = main_view.jobs.task(lambda _job: release.wait(10), debounce=0.0)
    model = _FollowingModel(task.start_latest)
    main_view.jobs.set_model(model)

    try:
        clock.now += 60.0
        assert _polled_trigger(pages_client) == "load delay:300ms"
    finally:
        release.set()
        _wait_for_threads(main_view.jobs)


def test_a_run_keeps_the_display_delay_that_it_started_with(
    pages_views: list[PagesMainView], pages_client: TestClient, clock: SimpleNamespace
) -> None:
    pages_client.get("/results")
    (main_view,) = pages_views
    release = threading.Event()
    task = main_view.jobs.task(lambda _job: release.wait(10))

    try:
        task.start()
        clock.now += 60.0
        task.display_delay = DisplayDelay(longest=2.0)
        assert _polled_trigger(pages_client) == "load delay:300ms"
        main_view.jobs.drop()
        task.start()
        clock.now += 60.0
        assert _polled_trigger(pages_client) == "load delay:2000ms"
    finally:
        release.set()
        _wait_for_threads(main_view.jobs)


@pytest.mark.parametrize(
    ("delay", "before", "later"),
    [
        (DisplayDelay(first=1.0, longest=5.0), 5000, 300),
        (DisplayDelay(longest=0.1), 100, 100),  # no less often than before the stop
    ],
)
def test_a_stop_shows_soon_whatever_the_display_delay(  # noqa: PLR0913 (a case's delays)
    pages_views: list[PagesMainView],
    pages_client: TestClient,
    clock: SimpleNamespace,
    delay: DisplayDelay,
    before: int,
    later: int,
) -> None:
    pages_client.get("/results")
    (main_view,) = pages_views
    release = threading.Event()
    task = main_view.jobs.task(lambda _job: release.wait(10), display_delay=delay)

    try:
        task.start()
        clock.now += 60.0
        assert _polled_trigger(pages_client) == f"load delay:{before}ms"
        task.cancel()
        assert _polled_trigger(pages_client) == "load delay:50ms"
        clock.now += 60.0  # it takes long to stop
        assert _polled_trigger(pages_client) == f"load delay:{later}ms"
    finally:
        release.set()
        _wait_for_threads(main_view.jobs)


def test_the_page_asks_soon_after_a_stop_then_less_and_less_often(
    pages_views: list[PagesMainView], pages_client: TestClient, clock: SimpleNamespace
) -> None:
    pages_client.get("/results")
    (main_view,) = pages_views
    release = threading.Event()
    other = main_view.jobs.start(lambda _job: release.wait(10))
    canceled = main_view.jobs.start(lambda _job: release.wait(10))  # it takes long to stop
    submit = main_view.router.inputs.submit
    submit.clicked.connect(canceled.cancel)

    try:
        clock.now += 5.0
        assert _polled_trigger(pages_client) == "load delay:300ms"  # no stop yet

        stop = f"/_composeui/widget/{_widget_id(submit.renderer)}"
        answer = pages_client.post(stop, data={"event": "click"}).text
        # the answer itself brings it: the page doesn't wait for the poll under way
        assert _swapped(answer, "cui-jobs").attributes["hx-trigger"] == "load delay:50ms"

        clock.now += 0.125
        assert _polled_trigger(pages_client) == "load delay:125ms"
        pages_client.post(stop, data={"event": "click"})  # a second click on Stop
        assert _polled_trigger(pages_client) == "load delay:125ms"
        clock.now += 60.0
        assert _polled_trigger(pages_client) == "load delay:300ms"
        other.cancel()  # the last job canceled counts, the first one still going on
        assert _polled_trigger(pages_client) == "load delay:50ms"
    finally:
        release.set()
        _wait_for_threads(main_view.jobs)
    assert _polled_trigger(pages_client) is None


@pytest.mark.usefixtures("clock")  # the next run never comes
@pytest.mark.parametrize(
    ("every", "longest", "trigger"),
    [
        (2.5, 0.3, "load delay:2500ms"),  # not every 300 ms until the next run
        (0.1, 0.3, "load delay:300ms"),
        (0.1, 0.1, "load delay:100ms"),
        (1e9, 0.3, f"load delay:{2**31 - 1}ms"),  # a browser runs a longer timer at once
    ],
)
def test_the_page_asks_once_a_wait_while_a_task_only_waits_for_its_next_run(
    pages_views: list[PagesMainView],
    pages_client: TestClient,
    every: float,
    longest: float,
    trigger: str,
) -> None:
    pages_client.get("/results")
    (main_view,) = pages_views
    task = main_view.jobs.task(
        lambda _job: 7, every=every, display_delay=DisplayDelay(longest=longest)
    )
    submit = main_view.router.inputs.submit

    def start() -> None:
        task.start()

    submit.clicked.connect(start)
    pages_client.post(f"/_composeui/widget/{_widget_id(submit.renderer)}", data={"event": "click"})
    deadline = time.monotonic() + 10
    while not task.has_result and time.monotonic() < deadline:
        time.sleep(0.01)

    assert _polled_trigger(pages_client) == trigger

    task.cancel()
    assert _polled_trigger(pages_client) is None


@define_view
class GuestsMainView(MainView):
    guests: TableView = child(TableView, headers=["Name"])
    add: ButtonView = child(ButtonView, text="Add")


def test_a_row_added_with_plus_equals_comes_with_the_response() -> None:
    main_view = GuestsMainView()
    session = WebSession(main_view)

    def add() -> None:
        # in place before, the same list set back: the table saw no change
        main_view.guests.rows += [["Ada"]]

    main_view.add.clicked.connect(add)
    response = session.handle_event(_widget_id(main_view.add.renderer), "click", {})

    assert response is not None
    table_id = _widget_id(main_view.guests.renderer)
    assert "Ada" in _swapped(response[0], table_id).text


@define_view
class CaptionColumn(VerticalView):
    caption: LabelView = child(LabelView, text="Ready")


@define_view
class CaptionMainView(MainView):
    column: CaptionColumn = child(CaptionColumn)
    disable: ButtonView = child(ButtonView, text="Disable")


def test_a_changed_view_alone_in_a_changed_column_is_swapped_once() -> None:
    main_view = CaptionMainView()
    session = WebSession(main_view)
    column, caption = main_view.column, main_view.column.caption

    def disable() -> None:
        column.is_enabled = False
        caption.text = "Disabled"

    main_view.disable.clicked.connect(disable)
    response = session.handle_event(_widget_id(main_view.disable.renderer), "click", {})

    assert response is not None
    caption_id = _widget_id(caption.renderer)
    # the column holds one id besides its own, the caption's: the caption comes once, inside it
    assert response[0].count(f'id="{caption_id}"') == 1
    assert _contains(_swapped(response[0], _widget_id(column.renderer)), caption_id)


def test_a_job_s_finished_callback_starts_the_next_job(
    pages_views: list[PagesMainView], pages_client: TestClient
) -> None:
    pages_client.get("/results")
    (main_view,) = pages_views
    results, submit = main_view.router.results, main_view.router.inputs.submit
    total_id = _widget_id(results.total.renderer)

    def first(_job: Job[int]) -> int:
        return 3

    def second(_job: Job[int], value: int) -> int:
        return value * 2

    def show(total: int) -> None:
        results.total.text = f"Total: {total}"

    def start_second(value: int) -> None:
        # the web runs it in the first job's thread, under the session's lock
        main_view.jobs.start(second, value).finished.connect(show)

    def start() -> None:
        main_view.jobs.start(first).finished.connect(start_second)

    submit.clicked.connect(start)
    pages_client.post(f"/_composeui/widget/{_widget_id(submit.renderer)}", data={"event": "click"})
    deadline = time.monotonic() + 10
    while results.total.text != "Total: 6" and time.monotonic() < deadline:
        time.sleep(0.01)

    assert _swapped(pages_client.get("/_composeui/jobs").text, total_id).text == "Total: 6"


# handed over by the view it changes, or by the main view, as an app does
@pytest.mark.parametrize("through_main_view", [False, True])
def test_what_a_thread_changes_comes_with_the_session_s_next_response(
    pages_views: list[PagesMainView], pages_client: TestClient, *, through_main_view: bool
) -> None:
    pages_client.get("/results")
    (main_view,) = pages_views
    results, submit = main_view.router.results, main_view.router.inputs.submit
    bar_id, total_id = _widget_id(results.progress.renderer), _widget_id(results.total.renderer)

    def work(value: int) -> None:
        def advance() -> None:
            results.progress.value = value
            results.total.text = f"Total: {value}"

        renderer = (main_view if through_main_view else results.progress).renderer
        assert renderer is not None
        worker = threading.Thread(target=renderer.call_on_main_thread, args=(advance,))
        worker.start()
        worker.join()

    work(40)
    fetched = pages_client.get(f"/_composeui/widget/{bar_id}").text
    assert _element(fetched, bar_id).attributes["value"] == "40"
    assert "hx-swap-oob" not in _element(fetched, bar_id).attributes  # the fetch's own swap
    assert _swapped(fetched, total_id).text == "Total: 40"
    # sent once
    assert _find(pages_client.get(f"/_composeui/widget/{bar_id}").text, total_id) is None

    work(50)
    response = pages_client.post(
        f"/_composeui/widget/{_widget_id(submit.renderer)}", data={"event": "click"}
    )
    assert _swapped(response.text, bar_id).attributes["value"] == "50"
    # changed by both, swapped once, as the click left it
    assert response.text.count(f'id="{total_id}"') == 1
    assert _swapped(response.text, total_id).text == "Submitted: "

    work(60)
    assert _element(pages_client.get("/results").text, total_id).text == "Total: 60"
    assert (
        _find(pages_client.get(f"/_composeui/widget/{bar_id}").text, total_id) is None
    )  # shown already


@define_view
class _ReadingView(VerticalView):
    """A record's view, with a dialog, which the page holds apart from it."""

    details: DialogView = child(DialogView, title="Details")


@define_view
class _ReadingsView(ListView[str]):
    @override
    def build_item(self, item: str) -> _ReadingView:
        return _ReadingView()


@define_view
class _ReadingsMainView(MainView):
    measure: ButtonView = child(ButtonView, text="Measure")
    readings: _ReadingsView = child(_ReadingsView)
    level: LabelView = child(LabelView)
    chart: LabelView = child(LabelView)
    map: LabelView = child(LabelView)


class _Page:
    """A page whose widgets raise the errors that a test gives, each at one drawing."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.main_view = _ReadingsMainView()
        self.main_view.readings.items = ["a", "b"]
        self.session = WebSession(self.main_view)
        self._monkeypatch = monkeypatch

    def fail(self, view: LabelView, times: int) -> list[Exception]:
        """Have the next `times` drawings of `view` raise; get the errors left."""
        errors: list[Exception] = [ValueError(f"no data {number}") for number in range(times)]
        renderer = view.renderer
        assert isinstance(renderer, WebRenderer)
        draw = renderer.to_html

        def draw_or_raise(*, oob: bool = False) -> Markup:
            if errors:
                raise errors.pop(0)
            return draw(oob=oob)

        self._monkeypatch.setattr(renderer, "to_html", draw_or_raise)
        return errors

    def click(self) -> str:
        button = _widget_id(self.main_view.measure.renderer)
        answer = self.session.handle_event(button, "click", {})
        assert answer is not None
        return answer.body

    def poll(self) -> str:
        return self.session.poll_jobs().body

    def text(self, body: str, view: LabelView) -> str | None:
        """Read what `body` brings of `view`; None if it brings nothing."""
        if _find(body, _widget_id(view.renderer)) is None:
            return None
        return _swapped(body, _widget_id(view.renderer)).text


@pytest.fixture
def readings(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Page]:
    page = _Page(monkeypatch)
    yield page
    page.session.close()


@contextlib.contextmanager
def _outside_a_request(session: WebSession) -> Generator[None]:
    """Change the views as a job's callback does: the next answer brings it."""
    with collect_dirty() as dirty:
        yield
    session.pending.update(dirty)


_STALE = "Part of the page can't be updated: it shows its previous values."


def test_an_answer_that_a_widget_stops_comes_with_the_next_one(readings: _Page) -> None:
    view = readings.main_view
    readings.fail(view.chart, 1)
    view.measure.clicked.connect(lambda: setattr(view.level, "text", "3 m"))
    view.measure.clicked.connect(lambda: setattr(view.chart, "text", "Drawn"))
    with pytest.raises(ValueError, match="no data"):
        readings.click()

    body = readings.click()
    assert (readings.text(body, view.level), readings.text(body, view.chart)) == ("3 m", "Drawn")
    assert _STALE not in unescape(body)  # nothing to tell: it's up to date
    assert readings.text(readings.click(), view.level) is None  # once


def test_widgets_that_can_t_be_drawn_fail_one_answer_and_are_told_once(
    readings: _Page, caplog: pytest.LogCaptureFixture
) -> None:
    view = readings.main_view
    levels = iter(["1 m", "2 m", "3 m", "4 m", "5 m", "6 m"])
    readings.fail(view.chart, 3)
    readings.fail(view.map, 3)
    view.measure.clicked.connect(lambda: setattr(view.level, "text", next(levels)))
    view.measure.clicked.connect(lambda: setattr(view.chart, "text", "Drawn"))
    view.measure.clicked.connect(lambda: setattr(view.map, "text", "Mapped"))
    with pytest.raises(ValueError, match="no data 0"):
        readings.click()

    body = readings.click()
    assert readings.text(body, view.level) == "2 m"
    assert (readings.text(body, view.chart), readings.text(body, view.map)) == (None, None)
    assert _STALE in unescape(body)
    body = readings.click()
    assert readings.text(body, view.level) == "3 m"
    assert _STALE not in unescape(body)  # told already
    names = [_widget_id(each.renderer) for each in (view.chart, view.map)]
    logged = [record.getMessage() for record in caplog.records]
    assert logged == [f"label {name} can't be drawn" for name in names]

    body = readings.click()  # they can now
    assert (readings.text(body, view.chart), readings.text(body, view.map)) == ("Drawn", "Mapped")
    view.notification.message = ""  # closed by the user
    view.chart.text = ""
    readings.fail(view.chart, 2)
    with pytest.raises(ValueError, match="no data 0"):  # a new failure
        readings.click()
    assert _STALE in unescape(readings.click())  # told of again


def test_a_poll_doesn_t_draw_again_a_widget_told_until_it_changes(readings: _Page) -> None:
    view = readings.main_view
    with _outside_a_request(readings.session):
        view.chart.text = "Drawn"
    errors = readings.fail(view.chart, 5)
    with pytest.raises(ValueError, match="no data 0"):
        readings.poll()
    assert _STALE in unescape(readings.poll())
    for _ in range(3):
        readings.poll()
    assert len(errors) == 3

    errors.clear()
    assert readings.text(readings.poll(), view.chart) is None
    with _outside_a_request(readings.session):  # e.g. a job's result
        view.chart.text = "Drawn again"
    assert readings.text(readings.poll(), view.chart) == "Drawn again"
    assert readings.text(readings.click(), view.chart) is None  # once


def test_a_page_loaded_again_starts_without_the_widgets_that_couldn_t_be_drawn(
    readings: _Page,
) -> None:
    view = readings.main_view
    readings.fail(view.chart, 1)
    view.measure.clicked.connect(lambda: setattr(view.chart, "text", view.chart.text + "+"))
    with pytest.raises(ValueError, match="no data 0"):
        readings.click()
    readings.session.page_html()  # draws it
    readings.fail(view.chart, 1)
    with pytest.raises(ValueError, match="no data 0"):
        readings.click()


def test_the_dialog_of_a_record_gone_leaves_the_page_after_an_answer_that_failed(
    readings: _Page,
) -> None:
    view = readings.main_view
    record = view.readings.item_views[0]
    assert isinstance(record, _ReadingView)
    dialog = _widget_id(record.details.renderer)
    readings.fail(view.chart, 1)
    view.measure.clicked.connect(lambda: setattr(view.readings, "items", ["b"]))
    view.measure.clicked.connect(lambda: setattr(view.chart, "text", "Drawn"))
    with pytest.raises(ValueError, match="no data 0"):
        readings.click()
    deleted = f'<div id="{dialog}" hx-swap-oob="delete"></div>'
    assert readings.click().count(deleted) == 1
    assert deleted not in readings.click()


def test_a_widget_whose_parts_can_t_be_read_keeps_the_others_changes(
    readings: _Page, monkeypatch: pytest.MonkeyPatch
) -> None:
    view = readings.main_view

    def unreadable() -> None:
        msg = "no points"
        raise ValueError(msg)

    # as a map's, which reads its points
    monkeypatch.setattr(view.map.renderer, "changed_parts", unreadable)
    readings.fail(view.map, 1)
    view.measure.clicked.connect(lambda: setattr(view.level, "text", "3 m"))
    view.measure.clicked.connect(lambda: setattr(view.map, "text", "Mapped"))
    with pytest.raises(ValueError, match="no data 0"):
        readings.click()
    body = readings.click()
    assert (readings.text(body, view.level), readings.text(body, view.map)) == ("3 m", "Mapped")


def test_a_widget_that_fetched_itself_comes_with_the_answer_after_one_that_failed(
    readings: _Page,
) -> None:
    """E.g. the status bar, which asks once for its message to go."""
    view = readings.main_view
    with _outside_a_request(readings.session):
        view.level.text = "3 m"
        view.chart.text = "Drawn"
    readings.fail(view.chart, 1)
    with pytest.raises(ValueError, match="no data 0"):
        readings.session.fragment(_widget_id(view.level.renderer))
    body = readings.poll()
    assert (readings.text(body, view.level), readings.text(body, view.chart)) == ("3 m", "Drawn")
