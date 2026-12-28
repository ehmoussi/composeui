"""Tests of the order of a page's posts and answers on the web, and of an answer lost."""

from __future__ import annotations

import asyncio
import gc
import json
import sys
import time
import tracemalloc
from typing import TYPE_CHECKING, Any
from unittest import mock

import attrs
import pytest
from typing_extensions import override

pytest.importorskip("starlette")
# Starlette's test client: httpx2, which needs Python 3.11, or httpx before it
pytest.importorskip("httpx2" if sys.version_info >= (3, 11) else "httpx")

from hypothesis import given
from hypothesis import strategies as st

from composeui.core.application import WebSettings
from composeui.core.view import (
    ButtonView,
    CellWidget,
    CheckListView,
    ComboBoxView,
    ConsoleView,
    DateRangeInputView,
    DialogView,
    FilePathInputView,
    FileUploadView,
    FormDialogView,
    LabelView,
    ListSource,
    ListView,
    MainView,
    PageView,
    Router,
    SelectionMode,
    SourceTableView,
    TableView,
    TabPage,
    TabView,
    TextEditorView,
    TreeNode,
    TreeView,
    VerticalView,
    View,
    child,
    define_view,
)
from composeui.webcore import order as order_module
from composeui.webcore.order import (
    FAILED_HEADER,
    LOST_HEADER,
    MISSED_HEADER,
    PAGE_FIELD,
    PAGE_HEADER,
    POST_FIELD,
    POST_HEADER,
    SHOWN_HEADER,
    AnswerOrder,
    AnswerReport,
    DuplicatePostError,
    PostOrder,
    SentChanges,
    failed_of,
    report_of,
)
from composeui.webcore.webapplication import WebApplication
from tests.growth import growth
from tests.webcore.support import (
    _action_id,
    _Browser,
    _element,
    _field_id,
    _find,
    _swapped,
    _widget_id,
)

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    if sys.version_info >= (3, 11):
        import httpx2 as httpx
    else:
        import httpx
    from starlette.testclient import TestClient

    from tests.hello import HelloMainView

#: a page's id, as `page.js` makes one: the posts of one page are handled in their order
_PAGE = "0123456789abcdef0123456789abcdef"


def test_a_field_s_post_waits_for_the_one_its_page_sent_before_it(
    main_view: HelloMainView, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("composeui.webcore.order.ORDER_TIMEOUT", 0.3)
    started = time.monotonic()

    # the page's second post, numbered in its headers: the first never comes
    response = client.post(
        f"/_composeui/widget/{_field_id(main_view.form.name)}",
        data={"value": "Ada", "event": "input"},
        headers={PAGE_HEADER: _PAGE, POST_HEADER: "2"},
    )

    # it waited for its turn (at least about as long: asyncio may wake a little early)
    assert time.monotonic() - started >= 0.3 / 2
    assert (response.status_code, main_view.form.name.text) == (200, "Ada")


def test_save_s_form_waits_for_the_post_its_page_sent_before_it(
    main_view: HelloMainView, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("composeui.webcore.order.ORDER_TIMEOUT", 0.3)
    main_view.form.name.text = "Bob"
    save = {"trigger": _action_id(main_view.file_menu.save), PAGE_FIELD: _PAGE, POST_FIELD: "2"}
    started = time.monotonic()

    # the page's second post, numbered in its form's fields, as headers can't be
    response = client.post("/_composeui/state/download", data=save)

    assert time.monotonic() - started >= 0.3 / 2
    assert json.loads(response.text)["views"]["form"]["name"]["text"] == "Bob"


@pytest.mark.parametrize(
    ("fields", "cookies"),
    [
        # its page then knows that Save's answer came, which a download doesn't say
        ({PAGE_FIELD: _PAGE, POST_FIELD: "3"}, [f"cui-saved-{_PAGE}=3"]),
        # a name that isn't a page's id never names a cookie
        ({PAGE_FIELD: "x; Path=/other", POST_FIELD: "3"}, []),
        ({}, []),  # a form without the page's script
    ],
)
def test_save_s_answer_tells_its_page_that_it_came(
    main_view: HelloMainView, client: TestClient, fields: dict[str, str], cookies: list[str]
) -> None:
    save = {"trigger": _action_id(main_view.file_menu.save), **fields}

    response = client.post("/_composeui/state/download", data=save)

    assert response.status_code == 200
    set_cookies = response.headers.get_list("set-cookie")
    assert [c.split(";")[0] for c in set_cookies if c.startswith("cui-saved-")] == cookies
    # never sent to the app's addresses from another site's page
    assert all("samesite=strict" in c.lower() for c in set_cookies if c.startswith("cui-saved-"))


@st.composite
def _arrivals(draw: st.DrawFn) -> list[tuple[str, int]]:
    """Draw the posts of one to three pages, each numbered from 1, in any order of arrival."""
    counts = draw(st.lists(st.integers(1, 4), min_size=1, max_size=3))
    posts = [
        (f"{page:032x}", number)
        for page, count in enumerate(counts)
        for number in range(1, count + 1)
    ]
    return draw(st.permutations(posts))


@given(_arrivals())
def test_posts_arriving_in_any_order_are_handled_in_the_order_each_page_sent_them(
    arrivals: list[tuple[str, int]],
) -> None:
    async def handle_all() -> list[tuple[str, int]]:
        order = PostOrder()
        handled: list[tuple[str, int]] = []

        async def post(page: str, number: int) -> None:
            async with order.turn({PAGE_HEADER: page, POST_HEADER: str(number)}):
                handled.append((page, number))

        posts = []
        for page, number in arrivals:
            posts.append(asyncio.ensure_future(post(page, number)))
            await asyncio.sleep(0)  # on its way before the next one comes
        # all handled before a turn times out: one that waited for nothing fails
        await asyncio.wait_for(asyncio.gather(*posts), 30)
        return handled

    # longer than the test waits, as a slow runner can take a second to handle the posts
    with mock.patch("composeui.webcore.order.ORDER_TIMEOUT", 60):
        handled = asyncio.run(handle_all())
    for page in {page for page, _ in arrivals}:
        numbers = [number for handled_page, number in handled if handled_page == page]
        assert numbers == sorted(numbers) == [n for p, n in sorted(arrivals) if p == page]


async def _send(order: PostOrder, handled: list[tuple[str, int]], page: str, number: int) -> Any:
    """Send a post, then let it go as far as it can before another post comes.

    Get its task: done once handled, else waiting for its turn.
    """

    async def post() -> None:
        async with order.turn({PAGE_HEADER: page, POST_HEADER: str(number)}):
            handled.append((page, number))

    task = asyncio.ensure_future(post())
    for _ in range(20):  # turns of the event loop, not time: a post waiting never ends
        await asyncio.sleep(0)
    return task


def test_a_duplicate_post_repeats_nothing_and_releases_no_later_post(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("composeui.webcore.order.ORDER_TIMEOUT", 60)

    async def handle_all() -> list[tuple[str, int]]:
        order = PostOrder()
        handled: list[tuple[str, int]] = []
        may_end = asyncio.Event()

        async def original() -> None:
            async with order.turn({PAGE_HEADER: _PAGE, POST_HEADER: "1"}):
                await may_end.wait()
                handled.append((_PAGE, 1))

        first = asyncio.ensure_future(original())
        await asyncio.sleep(0)
        with pytest.raises(DuplicatePostError):
            await (await _send(order, handled, _PAGE, 1))
        second = await _send(order, handled, _PAGE, 2)
        assert not second.done()  # the original is still running

        may_end.set()
        await asyncio.wait_for(asyncio.gather(first, second), 10)
        with pytest.raises(DuplicatePostError):  # once ended too
            await (await _send(order, handled, _PAGE, 2))
        return handled

    assert asyncio.run(handle_all()) == [(_PAGE, 1), (_PAGE, 2)]


def test_a_post_older_than_the_holes_its_page_keeps_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("composeui.webcore.order._MAX_HOLES", 2)
    monkeypatch.setattr("composeui.webcore.order.ORDER_TIMEOUT", 0)  # no post waits

    async def handle_all() -> list[tuple[str, int]]:
        order = PostOrder()
        handled: list[tuple[str, int]] = []
        # 4 overtakes 1, 2 and 3: only 2 and 3 are kept as posts that may still come
        for number in (4, 5):
            await asyncio.wait_for(await _send(order, handled, _PAGE, number), 10)
        with pytest.raises(DuplicatePostError):
            await asyncio.wait_for(await _send(order, handled, _PAGE, 1), 10)
        await asyncio.wait_for(await _send(order, handled, _PAGE, 2), 10)
        return handled

    assert asyncio.run(handle_all()) == [(_PAGE, 4), (_PAGE, 5), (_PAGE, 2)]


def test_a_post_that_hundreds_of_later_ones_overtook_is_handled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("composeui.webcore.order.ORDER_TIMEOUT", 0)  # no post waits

    async def handle_all() -> list[tuple[str, int]]:
        order = PostOrder()
        handled: list[tuple[str, int]] = []
        # 1 is a file's, which takes its turn once received; the user types meanwhile
        for number in (*range(2, 500), 1):
            await asyncio.wait_for(await _send(order, handled, _PAGE, number), 10)
        return handled

    assert asyncio.run(handle_all())[-1] == (_PAGE, 1)


@given(st.lists(st.tuples(st.sampled_from([_PAGE, "f" * 32]), st.integers(1, 10)), max_size=16))
def test_a_post_is_refused_only_when_its_number_came_before_or_left_the_holes_kept(
    arrivals: list[tuple[str, int]],
) -> None:
    holes = 3  # few: the numbers drawn leave more holes than that

    def expected() -> list[bool]:
        """Refuse a number admitted before, or dropped: more than `holes` were awaited."""
        highest: dict[str, int] = {}
        done: set[tuple[str, int]] = set()  # admitted, or no longer awaited
        refused: list[bool] = []
        for page, number in arrivals:
            refused.append((page, number) in done)
            done.add((page, number))
            highest[page] = max(highest.get(page, 0), number)
            awaited = [other for other in range(1, highest[page]) if (page, other) not in done]
            done.update((page, other) for other in awaited[:-holes])
        return refused

    async def is_refused(order: PostOrder, page: str, number: int) -> bool:
        try:
            async with order.turn({PAGE_HEADER: page, POST_HEADER: str(number)}):
                pass
        except DuplicatePostError:
            return True
        return False

    async def refusals() -> list[bool]:
        order = PostOrder()
        return [await is_refused(order, page, number) for page, number in arrivals]

    # each post is handled at once, whatever its turn: only its admission counts here
    timeout = mock.patch("composeui.webcore.order.ORDER_TIMEOUT", 0)
    with timeout, mock.patch("composeui.webcore.order._MAX_HOLES", holes):
        refused = asyncio.run(refusals())
    assert refused == expected()


def test_a_page_s_posts_in_their_order_keep_no_memory_each() -> None:
    if tracemalloc.is_tracing():
        # stopping tracemalloc would end the tracing someone else started
        pytest.skip("tracemalloc already traces")  # ty: ignore[too-many-positional-arguments]

    def kept_after(posts: int) -> int:
        """Get the bytes that `order.py` allocated and still holds after the page's posts.

        `tracemalloc` counts every thread's allocations, those of a server that another test
        left too: keep those whose traceback passes through `order.py` and this module. Leave
        out asyncio's set of all tasks, which a run may grow and which never shrinks.
        """

        async def send_all(order: PostOrder) -> None:
            for number in range(1, posts + 1):
                async with order.turn({PAGE_HEADER: _PAGE, POST_HEADER: str(number)}):
                    pass

        order = PostOrder()
        tracemalloc.start(16)
        try:
            asyncio.run(send_all(order))
            gc.collect()  # the event loop's tasks, in cycles: the tests collect by hand
            snapshot = tracemalloc.take_snapshot()
        finally:
            tracemalloc.stop()
        for module in (order_module.__file__, __file__):
            snapshot = snapshot.filter_traces(
                [tracemalloc.Filter(inclusive=True, filename_pattern=module, all_frames=True)]
            )
        tasks = tracemalloc.Filter(inclusive=False, filename_pattern="*_weakrefset.py")
        return sum(trace.size for trace in snapshot.filter_traces([tasks]).traces)

    kept_after(10)  # the first posts of the process allocate what asyncio keeps for later
    # asyncio's caches take a few KiB more or less in each run, whatever its posts; a number
    # kept per post would take about 100 KiB for 1,000 posts
    assert kept_after(1000) - kept_after(10) < 16 * 1024


def test_a_duplicate_post_gets_an_empty_answer_and_changes_nothing(
    main_view: HelloMainView, client: TestClient
) -> None:
    age_id = _field_id(main_view.form.age)
    headers = {PAGE_HEADER: _PAGE, POST_HEADER: "1"}
    data = {"value": "3", "event": "input"}
    assert (
        client.post(f"/_composeui/widget/{age_id}", data=data, headers=headers).status_code == 200
    )
    main_view.form.age.value = 9.0

    response = client.post(f"/_composeui/widget/{age_id}", data=data, headers=headers)

    assert (response.status_code, response.text) == (204, "")
    assert main_view.form.age.value == 9.0


def test_an_edit_whose_post_got_no_answer_ends_once(
    main_view: HelloMainView, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("composeui.webcore.order.ORDER_TIMEOUT", 0.05)
    age = main_view.form.age
    age_id = _field_id(age)
    finished: list[float | None] = []
    age.editing_finished.connect(lambda: finished.append(age.value))

    def leave(number: int, text: str, lost: str | None = None) -> tuple[int, str]:
        response = client.post(
            f"/_composeui/widget/{age_id}",
            data={"value": text, "event": "change", **({} if lost is None else {"lost": lost})},
            headers={PAGE_HEADER: _PAGE, POST_HEADER: str(number)},
        )
        return response.status_code, response.text

    leave(1, "5")
    age.value = 9.0  # by the app, after the post
    status, fragments = leave(2, "5", lost="1")  # it came: only its answer was lost
    assert (status, age.value, finished) == (200, 9.0, [5.0])
    assert _element(fragments, age_id).attributes["value"] == "9"

    # the same text typed again, whose post 3 never came
    status, _ = leave(4, "5", lost="3")
    assert (status, age.value, finished) == (200, 5.0, [5.0, 5.0])
    leave(5, "5", lost="3")  # the repeat's own answer was lost too
    assert finished == [5.0, 5.0]
    assert leave(3, "5")[0] == 204  # it comes at last
    assert finished == [5.0, 5.0]

    # no number of an earlier post, which the page never sends: an edit as any other
    for number, lost in [(6, "6"), (7, "99"), (8, "x")]:
        finished.clear()
        leave(number, "5", lost=lost)
        assert finished == [5.0]
    main_view.form.age.is_enabled = False
    assert leave(9, "5", lost="8")[0] == 400


def test_a_post_waits_for_a_missing_one_only_so_long(monkeypatch: pytest.MonkeyPatch) -> None:
    async def handle_all() -> list[tuple[str, int]]:
        order = PostOrder()
        handled: list[tuple[str, int]] = []
        timeout = 0.05
        monkeypatch.setattr("composeui.webcore.order.ORDER_TIMEOUT", timeout)
        # the first one never comes, e.g. aborted by the page: the second one is handled,
        # once its wait ends (bounded, with a wide margin: a wait that never ends fails)
        await asyncio.wait_for(await _send(order, handled, _PAGE, 2), 100 * timeout)
        # no other wait: one coming after its turn is handled at once, the next ones' kept
        monkeypatch.setattr("composeui.webcore.order.ORDER_TIMEOUT", 60)
        late, third = await _send(order, handled, _PAGE, 1), await _send(order, handled, _PAGE, 3)
        assert (late.done(), third.done()) == (True, True)
        return handled

    assert asyncio.run(handle_all()) == [(_PAGE, 2), (_PAGE, 1), (_PAGE, 3)]


def test_posts_that_wait_for_a_missing_one_are_handled_in_their_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("composeui.webcore.order.ORDER_TIMEOUT", 0.05)
    steps: list[tuple[str, int]] = []

    async def post(order: PostOrder, number: int) -> None:
        async with order.turn({PAGE_HEADER: _PAGE, POST_HEADER: str(number)}):
            steps.append(("start", number))
            await asyncio.sleep(0)  # as a route does, which hands its work to a thread
            steps.append(("end", number))

    async def send_all() -> None:
        order = PostOrder()
        # the first one never comes, e.g. lost by the network; the last one arrives first
        await asyncio.wait_for(asyncio.gather(*(post(order, n) for n in (4, 3, 2))), 30)

    asyncio.run(send_all())

    assert steps == [(step, number) for number in (2, 3, 4) for step in ("start", "end")]


def test_a_post_waits_for_a_long_one_only_so_long(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("composeui.webcore.order.ORDER_TIMEOUT", 0.05)

    async def handle_all() -> list[tuple[str, int]]:
        order = PostOrder()
        handled: list[tuple[str, int]] = []
        async with order.turn({PAGE_HEADER: _PAGE, POST_HEADER: "1"}):  # e.g. a slow callback
            await asyncio.wait_for(await _send(order, handled, _PAGE, 2), 30)
        return handled

    assert asyncio.run(handle_all()) == [(_PAGE, 2)]


def test_a_post_no_longer_waits_for_one_whose_request_is_canceled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    other_page = "f" * 32

    async def handle_all() -> list[tuple[str, int]]:
        order = PostOrder()
        handled: list[tuple[str, int]] = []
        # the first one never comes: the second one waits for it, longer than the third one,
        # which then waits for the second one alone
        monkeypatch.setattr("composeui.webcore.order.ORDER_TIMEOUT", 60)
        second = await _send(order, handled, _PAGE, 2)
        monkeypatch.setattr("composeui.webcore.order.ORDER_TIMEOUT", 0.05)
        third = await _send(order, handled, _PAGE, 3)
        same_wait = await _send(order, handled, other_page, 2)
        monkeypatch.setattr("composeui.webcore.order.ORDER_TIMEOUT", 60)
        await asyncio.wait_for(same_wait, 30)  # begun after the third one's: that one is over
        await asyncio.wait([third], timeout=0.05)
        assert not third.done()

        second.cancel()
        await asyncio.wait_for(third, 30)
        return handled

    assert asyncio.run(handle_all()) == [(other_page, 2), (_PAGE, 3)]


def test_a_text_goes_before_the_click_that_came_first_behind_a_slow_callback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("composeui.webcore.order.ORDER_TIMEOUT", 0.05)

    async def handle_all() -> list[tuple[str, int]]:
        order = PostOrder()
        handled: list[tuple[str, int]] = []
        async with order.turn({PAGE_HEADER: _PAGE, POST_HEADER: "1"}):  # longer than both waits
            click = await _send(order, handled, _PAGE, 3)
            text = await _send(order, handled, _PAGE, 2)
            await asyncio.wait_for(asyncio.gather(click, text), 30)
        return handled

    assert asyncio.run(handle_all()) == [(_PAGE, 2), (_PAGE, 3)]


def test_a_text_that_comes_late_goes_before_the_click_that_waits_for_a_slow_callback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("composeui.webcore.order.ORDER_TIMEOUT", 0.5)
    other_page = "f" * 32

    async def handle_all() -> list[tuple[str, int]]:
        order = PostOrder()
        handled: list[tuple[str, int]] = []
        async with order.turn({PAGE_HEADER: _PAGE, POST_HEADER: "1"}):  # longer than the waits
            click = await _send(order, handled, _PAGE, 3)
            same_wait = await _send(order, handled, other_page, 2)
            await asyncio.wait_for(same_wait, 30)
            # the click no longer waits for the text, which never came, but for the callback
            text = await _send(order, handled, _PAGE, 2)
            await asyncio.wait_for(asyncio.gather(click, text), 30)
        return handled

    assert asyncio.run(handle_all()) == [(other_page, 2), (_PAGE, 2), (_PAGE, 3)]


def test_the_posts_of_a_page_that_wait_cost_the_same_each_however_many() -> None:
    def handle(count: int) -> Callable[[], None]:
        async def handle_all() -> None:
            order = PostOrder()
            handled: list[tuple[str, int]] = []

            async def post(number: int) -> None:
                async with order.turn({PAGE_HEADER: _PAGE, POST_HEADER: str(number)}):
                    if number == 1:
                        await asyncio.sleep(0)  # the others come, and wait for it
                    handled.append((_PAGE, number))

            await asyncio.gather(*(post(number) for number in range(1, count + 1)))
            assert handled == [(_PAGE, number) for number in range(1, count + 1)]

        return lambda: asyncio.run(handle_all())

    with mock.patch("composeui.webcore.order.ORDER_TIMEOUT", 60):
        assert growth(handle, 250) < 8


def test_a_page_forgotten_for_newer_ones_waits_for_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("composeui.webcore.order.MAX_PAGES", 1)
    monkeypatch.setattr("composeui.webcore.order.ORDER_TIMEOUT", 60)
    other_page = "f" * 32  # e.g. the same app in another tab

    async def handle_all() -> list[tuple[str, int]]:
        order = PostOrder()
        handled: list[tuple[str, int]] = []
        waiting = await _send(order, handled, _PAGE, 2)
        assert not waiting.done()
        # its page no longer the one kept: handled once the other page's post is
        await _send(order, handled, other_page, 1)
        assert waiting.done()
        return handled

    assert asyncio.run(handle_all()) == [(other_page, 1), (_PAGE, 2)]


def test_the_answers_of_each_page_are_numbered_apart(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("composeui.webcore.order.MAX_ANSWERED_PAGES", 2)
    order = AnswerOrder()

    assert [order.number(page, SentChanges()) for page in "abab"] == [1, 1, 2, 2]
    order.number("a", SentChanges())
    order.number("c", SentChanges())  # one page too many: the least recently answered is forgotten
    assert [order.number(page, SentChanges()) for page in "acb"] == [4, 2, 1]


def _sent(name: str) -> SentChanges:
    return SentChanges({name: {}})


def test_an_answer_lost_stays_known_until_another_brings_it_and_one_shown_is_forgotten() -> None:
    order = AnswerOrder()
    for name in ("shown", "lost", "on its way"):
        order.number(_PAGE, _sent(name))
    report = AnswerReport(2, frozenset({2}))

    # the render of an answer can fail: the next one brings it
    for _ in range(2):
        assert order.lost(_PAGE, report) == [_sent("lost")]
    order.number(_PAGE, _sent("lost"), report)

    assert order.lost(_PAGE, report) == []
    assert order.lost(_PAGE, AnswerReport(4, frozenset({1, 3, 4}))) == [
        _sent("on its way"),
        _sent("lost"),
    ]


def test_a_report_older_than_the_page_s_new_numbers_forgets_none_of_them() -> None:
    order = AnswerOrder()
    order.number(_PAGE, _sent("new"))
    # sent before the session forgot the page, whose numbers started again
    old = AnswerReport(57, frozenset({1}))

    assert order.lost(_PAGE, old) == []
    order.number(_PAGE, _sent("next"), old)

    assert order.lost(_PAGE, AnswerReport(1, frozenset({1}))) == [_sent("new")]


def test_the_answers_known_of_a_page_that_reports_none_are_bounded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("composeui.webcore.order._MAX_SENT", 2)
    order = AnswerOrder()
    for name in "abc":
        order.number(_PAGE, _sent(name))

    lost = order.lost(_PAGE, AnswerReport(3, frozenset({1, 2, 3})))
    assert lost == [_sent("b"), _sent("c")]


@pytest.mark.parametrize(
    ("headers", "report"),
    [
        ({}, None),
        ({SHOWN_HEADER: "-1", LOST_HEADER: "1"}, None),
        ({SHOWN_HEADER: "3"}, AnswerReport(3, frozenset())),
        ({SHOWN_HEADER: "3", LOST_HEADER: "1,2"}, AnswerReport(3, frozenset({1, 2}))),
        (
            {SHOWN_HEADER: "3", LOST_HEADER: "1,x,,-2," + "9" * 5000},
            AnswerReport(3, frozenset({1})),
        ),
    ],
)
def test_a_page_s_report_of_its_answers_is_read_from_its_headers(
    headers: dict[str, str], report: AnswerReport | None
) -> None:
    assert report_of(headers) == report


@pytest.mark.parametrize(
    ("header", "failed"),
    [
        (None, None),
        ("2=cui-1-dialog,3", {2: "cui-1-dialog", 3: ""}),
        ("0,x,2=,3=<b>,4=" + "a" * 101 + "," + "9" * 5000, {2: ""}),
        (",".join(map(str, range(1, 100))), dict.fromkeys(range(1, 65), "")),
    ],
)
def test_the_posts_that_a_page_got_no_answer_to_are_read_from_its_header(
    header: str | None, failed: dict[int, str] | None
) -> None:
    assert failed_of({} if header is None else {FAILED_HEADER: header}) == failed


def _headers(number: int, page: str = _PAGE) -> dict[str, str]:
    return {PAGE_HEADER: page, POST_HEADER: str(number)}


def test_no_later_post_waits_for_one_that_never_came_once_it_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("composeui.webcore.order.ORDER_TIMEOUT", 60)

    async def handle() -> list[int]:
        order = PostOrder()
        handled = []
        is_held = asyncio.Event()
        is_released = asyncio.Event()

        async def post(number: int) -> None:
            async with order.turn(_headers(number)):
                if number == 1:
                    is_held.set()
                    await is_released.wait()
                handled.append(number)

        slow = asyncio.create_task(post(1))
        await is_held.wait()
        waiting = asyncio.create_task(post(5))
        await asyncio.sleep(0)  # it arrives, and waits for 2, 3 and 4
        # 2 comes later, such as a large file
        assert order.refuse_missed(_PAGE, [1, 3, 4, 5]) == [3, 4]
        assert handled == []
        is_released.set()
        await slow
        await post(2)
        await asyncio.wait_for(waiting, 5)
        with pytest.raises(DuplicatePostError):
            await post(3)
        # told again of the others, as the page may have lost the answer
        assert order.refuse_missed(_PAGE, [1, 3, 4, 5]) == [3, 4]

        waiting = asyncio.create_task(post(7))
        await asyncio.sleep(0)
        assert order.refuse_missed(_PAGE, [6]) == [6]
        await asyncio.wait_for(waiting, 5)  # its turn came with the refusal
        return handled

    assert asyncio.run(handle()) == [1, 2, 5, 7]


def test_the_posts_refused_longest_ago_are_forgotten_but_still_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("composeui.webcore.order._MAX_HOLES", 2)

    async def handle() -> None:
        order = PostOrder()
        assert order.refuse_missed(_PAGE, [1, 2, 3]) == [1, 2, 3]
        assert order.refuse_missed(_PAGE, [1, 2, 3]) == [2, 3]
        with pytest.raises(DuplicatePostError):
            async with order.turn(_headers(1)):
                pass

    asyncio.run(handle())


@define_view
class _BeamView(VerticalView):
    name: LabelView = child(LabelView)
    confirm: DialogView = child(DialogView, title="Sure?")
    edit: FormDialogView = child(FormDialogView)


@define_view
class _Beams(ListView[str]):
    @override
    def build_item(self, item: str) -> View:
        view = _BeamView()
        view.name.text = item
        return view


@define_view
class _InputsPage(PageView):
    route = "inputs"
    page_title = "Inputs"


@define_view
class _ResultsPage(PageView):
    route = "results"
    page_title = "Results"

    total: LabelView = child(LabelView, text="Total")


@define_view
class _Pages(Router):
    inputs: _InputsPage = child(_InputsPage)
    results: _ResultsPage = child(_ResultsPage)


@attrs.frozen
class _Node:
    name: str


@define_view
class _StudyMainView(MainView):
    act: ButtonView = child(ButtonView, text="Act")
    deflection: LabelView = child(LabelView, text="none")
    console: ConsoleView = child(ConsoleView)
    beams: _Beams = child(_Beams)
    settings: FormDialogView = child(FormDialogView)
    loads: TableView = child(
        TableView, headers=["Load"], rows=[["wind"], ["snow"]], filterable_columns=[0]
    )
    checks: TableView = child(
        TableView,
        headers=["Beam", "Done"],
        rows=[["pinned", ""]],
        editable_columns=[1],
        cell_widgets={1: CellWidget.check_box()},
    )
    nodes: SourceTableView = child(
        SourceTableView,
        source=ListSource(_Node, {"name": "Node"}, [_Node("top"), _Node("base")]),
        selection_mode=SelectionMode.SINGLE,
    )
    router: _Pages = child(_Pages)


class _Study:
    """A page whose clicks each run an action, and that says which answers it lost."""

    def __init__(self, settings: WebSettings | None = None) -> None:
        self.view = _StudyMainView()
        self._action: Callable[[], object] = lambda: None
        self.view.act.clicked.connect(self._act)
        self._client = _Browser(
            WebApplication(
                build_main_view=lambda: self.view, settings=settings
            ).create_starlette_app(),
            headers={PAGE_HEADER: _PAGE, "Remote-User": "ada"},
        )
        assert self._client.get("/").status_code == 200

    def _act(self) -> None:
        self._action()

    def click(
        self, action: Callable[[], object] = lambda: None, *, shown: int = 0, lost: str = ""
    ) -> httpx.Response:
        self._action = action
        report = {SHOWN_HEADER: str(shown), LOST_HEADER: lost} if shown > 0 else {}
        response: httpx.Response = self._client.post(
            f"/_composeui/widget/{_widget_id(self.view.act.renderer)}",
            data={"event": "click"},
            headers=report,
        )
        assert response.status_code == 200
        return response

    def ask(self, *, shown: int, lost: str) -> httpx.Response:
        response: httpx.Response = self._client.get(
            "/_composeui/jobs", headers={SHOWN_HEADER: str(shown), LOST_HEADER: lost}
        )
        assert response.status_code == 200
        return response


def _set(view: View, name: str, value: Any) -> Callable[[], None]:
    return lambda: setattr(view, name, value)


@pytest.mark.parametrize("path", ["/_composeui/jobs", "/_composeui/jobs?follow"])
def test_a_dialog_whose_answer_never_came_is_sent_again_and_its_late_answer_refused(
    path: str,
) -> None:
    study = _Study()
    settings = study.view.settings
    rejected: list[str] = []
    settings.rejected.connect(lambda: rejected.append("rejected"))
    dialog = _widget_id(settings.renderer)
    client = study._client  # noqa: SLF001 (the test's own helper)

    def post(widget_id: str, event: str, number: int) -> httpx.Response:
        response: httpx.Response = client.post(
            f"/_composeui/widget/{widget_id}",
            data={"event": event},
            headers={POST_HEADER: str(number)},
        )
        return response

    def ask(failed: str) -> httpx.Response:
        response: httpx.Response = client.get(path, headers={FAILED_HEADER: failed})
        return response

    act = _widget_id(study.view.act.renderer)
    study._action = settings.open  # noqa: SLF001 (the test's own helper)
    assert post(act, "click", 1).status_code == 200

    no_page = client.get(path, headers={FAILED_HEADER: f"2={dialog}", PAGE_HEADER: ""})
    assert MISSED_HEADER not in no_page.headers
    assert _find(no_page.text, dialog) is None

    # 1 came; the widget of 3 is gone from the app
    answer = ask(f"1={act},2={dialog},3=cui-999-gone")
    assert answer.headers[MISSED_HEADER] == "2,3"
    assert _find(answer.text, act) is None
    assert "hidden" not in _swapped(answer.text, dialog).attributes

    assert post(dialog, "reject", 2).status_code == 204
    assert settings.is_visible
    assert rejected == []
    assert post(dialog, "reject", 4).status_code == 200
    assert rejected == ["rejected"]
    assert ask("4").headers[MISSED_HEADER] == ""


def test_a_poll_of_another_origin_makes_the_server_refuse_no_post() -> None:
    study = _Study()
    client = study._client  # noqa: SLF001 (the test's own helper)
    client.headers["Sec-Fetch-Site"] = "cross-site"
    dialog = _widget_id(study.view.settings.renderer)

    answer = client.get("/_composeui/jobs", headers={FAILED_HEADER: f"1={dialog}"})

    assert MISSED_HEADER not in answer.headers
    assert _find(answer.text, dialog) is None
    client.headers["Sec-Fetch-Site"] = "same-origin"
    done: list[str] = []
    study._action = lambda: done.append("done")  # noqa: SLF001 (the test's own helper)
    client.post(
        f"/_composeui/widget/{_widget_id(study.view.act.renderer)}",
        data={"event": "click"},
        headers={POST_HEADER: "1"},
    )
    assert done == ["done"]


def test_the_answer_after_a_lost_one_brings_its_widgets_as_they_now_are_once() -> None:
    study = _Study()
    label = _widget_id(study.view.deflection.renderer)
    study.click(_set(study.view.deflection, "text", "41 mm"))
    study.click(_set(study.view.deflection, "text", "42 mm"))

    assert _swapped(study.ask(shown=2, lost="1,2").text, label).text == "42 mm"
    assert _find(study.ask(shown=3, lost="").text, label) is None
    # the session keeps nothing of what the page has: a page can stay open for days
    assert _find(study.ask(shown=4, lost="1,2,3").text, label) is None


def test_an_answer_that_brings_the_change_of_a_lost_one_brings_it_again_if_lost_too() -> None:
    study = _Study()
    label = _widget_id(study.view.deflection.renderer)
    study.click(_set(study.view.deflection, "text", "42 mm"))
    study.click(shown=1, lost="1")

    assert _swapped(study.ask(shown=2, lost="1,2").text, label).text == "42 mm"


def test_a_widget_that_loads_itself_again_brings_what_the_page_lost() -> None:
    study = _Study()
    label = _widget_id(study.view.deflection.renderer)

    def change() -> None:
        study.view.deflection.text = "42 mm"
        study.view.act.text = "Act again"

    study.click(change)
    response = study._client.get(  # noqa: SLF001 (the test's own helper)
        f"/_composeui/widget/{label}", headers={SHOWN_HEADER: "1", LOST_HEADER: "1"}
    )
    assert response.text.count("42 mm") == 1
    assert "Act again" in response.text

    # that answer lost too
    answer = study.ask(shown=2, lost="1,2").text
    assert "42 mm" in answer
    assert "Act again" in answer


def test_a_widget_that_loaded_itself_in_a_lost_answer_comes_again() -> None:
    study = _Study()
    label = _widget_id(study.view.deflection.renderer)
    study._client.get(f"/_composeui/widget/{label}")  # noqa: SLF001 (the test's own helper)

    assert _swapped(study.ask(shown=1, lost="1").text, label).text == "none"


def test_a_console_and_a_list_come_whole_after_a_lost_answer() -> None:
    study = _Study()
    study.view.beams.items = ["first", "second"]
    study._client.get("/")  # noqa: SLF001 (the test's own helper)

    def change() -> None:
        study.view.console.append("meshed\n")
        study.view.beams.items = ["second", "third"]

    study.click(change)
    answer = study.click(lambda: study.view.console.append("solved\n"), shown=1, lost="1").text

    console = _swapped(answer, _widget_id(study.view.console.renderer))
    assert "meshed" in console.text
    assert "solved" in console.text
    beams = _swapped(answer, _widget_id(study.view.beams.renderer))
    assert "first" not in beams.text
    assert "second" in beams.text
    assert "third" in beams.text


def test_the_parts_of_a_table_that_a_lost_answer_brought_come_again_without_its_search() -> None:
    study = _Study()
    table = study.view.loads
    study.click(_set(table, "search", "wi"))
    table_id = _widget_id(table.renderer)
    # the user types in it: only the server's own change of the search swaps it
    lost = study._client.post(  # noqa: SLF001 (the test's own helper)
        f"/_composeui/widget/{table_id}", data={"event": "search", "search": "win"}
    ).text
    assert _find(lost, f"{table_id}-search") is None

    answer = study.click(shown=2, lost="2").text

    assert "wind" in answer
    assert "snow" not in answer
    assert _find(answer, f"{table_id}-search") is None


def test_a_table_that_changes_whole_comes_whole_after_a_lost_answer_brought_its_rows() -> None:
    study = _Study()
    table = study.view.loads
    table_id = _widget_id(table.renderer)
    study._client.post(  # noqa: SLF001 (the test's own helper)
        f"/_composeui/widget/{table_id}", data={"event": "search", "search": "win"}
    )

    answer = study.click(_set(table, "headers", ["Action"]), shown=1, lost="1").text

    assert "Action" in _swapped(answer, table_id).text


def test_a_table_comes_whole_after_a_lost_answer_even_if_a_part_changes_again() -> None:
    study = _Study()
    table = study.view.loads
    study.click(_set(table, "rows", [["ice"]]))

    answer = study.click(_set(table, "selected_rows", [0]), shown=1, lost="1").text

    assert "ice" in _swapped(answer, _widget_id(table.renderer)).text


def test_the_dialog_of_a_record_gone_with_a_lost_answer_leaves_the_page() -> None:
    study = _Study()
    study.view.beams.items = ["first"]
    study._client.get("/")  # noqa: SLF001 (the test's own helper)
    (beam,) = study.view.beams.item_views
    assert isinstance(beam, _BeamView)
    dialog = _widget_id(beam.confirm.renderer)

    def remove() -> None:
        beam.name.text = "last"  # gone with its list, not by itself
        study.view.beams.items = []

    study.click(remove)

    removal = f'<div id="{dialog}" hx-swap-oob="delete"></div>'
    answer = study.ask(shown=1, lost="1").text
    assert removal in answer
    assert _widget_id(beam.name.renderer) not in answer
    # that answer lost too
    assert removal in study.ask(shown=2, lost="1,2").text
    assert removal not in study.ask(shown=3, lost="").text


def test_a_row_checked_by_a_lost_answer_comes_again_and_takes_the_next_click() -> None:
    study = _Study()
    table = study.view.checks
    row = f"{_widget_id(table.renderer)}-cell-0-1"

    def check(page: str, **fields: str) -> httpx.Response:
        """Click the box as `page` shows it: its post names the row's cells there."""
        values = json.loads(_element(page, row).attributes["hx-vals"] or "")
        response: httpx.Response = study._client.post(  # noqa: SLF001 (the test's own helper)
            f"/_composeui/widget/{_widget_id(table.renderer)}", data={**values, **fields}
        )
        return response

    check(study._client.get("/").text, checked="on")  # noqa: SLF001 (the test's own helper)
    assert table.rows == [["pinned", "True"]]

    check(study.ask(shown=1, lost="1").text)

    assert table.rows == [["pinned", "False"]]


def test_the_rows_that_a_lost_answer_copied_come_again_for_the_clipboard() -> None:
    study = _Study()
    table = study.view.nodes
    table.selected_ids = [1]
    table_id = _widget_id(table.renderer)
    study._client.post(  # noqa: SLF001 (the test's own helper)
        f"/_composeui/widget/{table_id}", data={"event": "copy"}
    )

    copied = _swapped(study.ask(shown=1, lost="1").text, f"{table_id}-copied")

    assert (copied.text, "data-copy-answer" in copied.attributes) == ("base", True)
    # once: the page's next copy waits for its own answer
    assert "data-copy-answer" not in study.ask(shown=2, lost="").text


def test_a_page_whose_log_out_was_lost_leaves_with_its_next_answer() -> None:
    study = _Study(WebSettings(user_header="Remote-User", logout_url="/bye"))
    assert study.click(study.view.log_out).headers["HX-Redirect"] == "/bye"

    # that answer lost too
    assert study.ask(shown=1, lost="1").headers["HX-Redirect"] == "/bye"
    assert study.ask(shown=2, lost="1,2").headers["HX-Redirect"] == "/bye"

    assert "HX-Redirect" not in study.ask(shown=3, lost="").headers


@pytest.mark.parametrize(
    "report", [{}, {SHOWN_HEADER: "1", LOST_HEADER: "1"}], ids=["not known yet", "named"]
)
def test_a_second_log_out_while_the_answer_to_the_first_is_lost_is_ignored(
    report: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The app's own work, such as a job, would log the user out again once they are back."""
    clicks: list[None] = []

    def log_out(view: MainView) -> None:
        clicks.append(None)
        view.log_out()

    monkeypatch.setattr(_StudyMainView, "on_log_out", log_out)
    study = _Study(WebSettings(user_header="Remote-User", logout_url="/bye"))

    def click(headers: dict[str, str]) -> httpx.Response:
        response: httpx.Response = study._client.post(  # noqa: SLF001 (the test's own helper)
            "/_composeui/log-out", headers=headers
        )
        return response

    assert click({}).headers["HX-Redirect"] == "/bye"
    click(report)
    assert clicks == [None]

    # the page got it, but the address didn't load: the user tries again
    study.ask(shown=2, lost="1,2")
    assert click({SHOWN_HEADER: "3"}).headers["HX-Redirect"] == "/bye"
    assert clicks == [None, None]


def test_a_lost_log_out_is_not_played_again_after_another_tab_s() -> None:
    study = _Study(WebSettings(user_header="Remote-User", logout_url="/bye"))
    study.click(study.view.log_out)
    act = _widget_id(study.view.act.renderer)
    other = study._client.post(  # noqa: SLF001 (the test's own helper)
        f"/_composeui/widget/{act}", data={"event": "click"}, headers={PAGE_HEADER: "1" * 32}
    )
    assert other.headers["HX-Redirect"] == "/bye"

    # the user can have logged in again meanwhile
    assert "HX-Redirect" not in study.ask(shown=1, lost="1").headers


def test_a_form_dialog_s_lost_ok_button_comes_again_without_the_form_typed_in() -> None:
    study = _Study()
    settings = study.view.settings
    study.click(settings.open)
    study.click(lambda: setattr(settings, "is_accept_enabled", False))

    answer = study.ask(shown=2, lost="2").text

    dialog = _widget_id(settings.renderer)
    assert "disabled" in _swapped(answer, f"{dialog}-accept").attributes
    assert _find(answer, dialog) is None


def test_a_form_dialog_added_by_a_lost_answer_comes_whole() -> None:
    study = _Study()
    study.click(_set(study.view.beams, "items", ["first"]))
    (beam,) = study.view.beams.item_views
    assert isinstance(beam, _BeamView)

    answer = study.ask(shown=1, lost="1").text

    assert _find(answer, _widget_id(beam.edit.renderer)) is not None


def test_a_page_that_its_session_forgot_gets_all_that_it_shows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("composeui.webcore.order.MAX_ANSWERED_PAGES", 1)
    study = _Study()
    study.view.beams.items = ["first"]
    (beam,) = study.view.beams.item_views
    assert isinstance(beam, _BeamView)
    study.click(_set(study.view.deflection, "text", "42 mm"))
    other = study._client.get(  # noqa: SLF001 (the test's own helper)
        "/_composeui/jobs", headers={PAGE_HEADER: "1" * 32}
    )
    assert "42 mm" not in other.text

    answer = study.click(shown=1, lost="1").text
    assert "42 mm" in answer
    # drawn at the end of the page, not in the view that holds it
    assert _find(answer, _widget_id(beam.confirm.renderer)) is not None


def test_the_dialog_of_a_record_back_after_its_lost_removal_is_replaced_not_added_twice() -> None:
    study = _Study()
    study.view.beams.items = ["first"]
    study._client.get("/")  # noqa: SLF001 (the test's own helper)
    views = list(study.view.beams.item_views)
    (beam,) = views
    assert isinstance(beam, _BeamView)
    study.click(_set(study.view.beams, "item_views", []))

    answer = study.click(_set(study.view.beams, "item_views", views), shown=1, lost="1").text

    _swapped(answer, _widget_id(beam.confirm.renderer))
    assert "beforeend:#app" not in answer


def test_a_lost_change_of_language_shows_with_the_next_answer() -> None:
    study = _Study()
    study.click(lambda: study.view.set_language("fr"))

    # the page's language, which no widget holds
    answer = study.ask(shown=1, lost="1").text
    assert 'data-language="fr"' in answer
    assert "Le serveur ne répond pas" in _swapped(answer, "cui-connection").text
    assert 'data-language="fr"' not in study.ask(shown=2, lost="").text


@pytest.mark.parametrize(
    ("replace", "header", "other"),
    [(False, "hx-push-url", "hx-replace-url"), (True, "hx-replace-url", "hx-push-url")],
)
def test_a_page_opened_by_a_lost_answer_gets_its_address_with_the_next_one(
    replace: bool,
    header: str,
    other: str,
) -> None:
    study = _Study()
    study.click(lambda: study.view.router.navigate("results", replace=replace))

    answer = study.ask(shown=1, lost="1")

    assert answer.headers[header].endswith("/results")
    assert other not in answer.headers
    assert "Total" in answer.text
    assert header not in study.ask(shown=2, lost="").headers


def test_a_page_opened_after_a_lost_answer_replaced_one_gets_its_entry() -> None:
    study = _Study()
    study.click(lambda: study.view.router.navigate("results", replace=True))

    answer = study.click(lambda: study.view.router.navigate("inputs"), shown=1, lost="1")

    assert answer.headers["hx-push-url"].endswith("/inputs")


def test_a_page_opened_by_a_lost_answer_gets_its_address_after_another_tab_moved_on() -> None:
    study = _Study()
    study.click(lambda: study.view.router.navigate("results"))
    act = _widget_id(study.view.act.renderer)
    study._action = lambda: study.view.router.navigate("inputs")  # noqa: SLF001 (as `click`)
    study._client.post(  # noqa: SLF001 (the test's own helper)
        f"/_composeui/widget/{act}", data={"event": "click"}, headers={PAGE_HEADER: "1" * 32}
    )

    assert study.ask(shown=1, lost="1").headers["hx-push-url"].endswith("/inputs")


def test_a_page_can_t_lose_an_answer_above_those_that_it_waited_for() -> None:
    headers = {SHOWN_HEADER: "2", LOST_HEADER: "1,3,x"}

    assert report_of(headers) == AnswerReport(2, frozenset({1}))


def test_a_lost_answer_older_than_the_page_s_address_gives_none_again() -> None:
    study = _Study()
    study.click(_set(study.view.deflection, "text", "42 mm"))
    study.click(lambda: study.view.router.navigate("results"))

    answer = study.ask(shown=2, lost="1")

    assert "42 mm" in answer.text
    assert "hx-push-url" not in answer.headers
    assert "hx-replace-url" not in answer.headers


def test_a_lost_address_that_a_later_answer_replaced_does_not_come_again() -> None:
    study = _Study()
    study.click(lambda: study.view.router.navigate("results"))
    study.click(lambda: study.view.router.navigate("inputs", replace=True))

    assert "hx-push-url" not in study.ask(shown=2, lost="1").headers


@define_view
class _PartsTabs(TabView):
    loads: TabPage = child(TabPage, title="Loads")


@define_view
class _PartsMainView(MainView):
    """Views that send a part of themselves alone: the user can be typing in the rest."""

    beam: ComboBoxView[str] = child(
        ComboBoxView[str], values={"pinned": "pinned", "fixed": "fixed"}, has_search=True
    )
    loads: CheckListView[str] = child(
        CheckListView[str], values={"wind": "wind", "snow": "snow"}, has_search=True
    )
    site: TreeView = child(TreeView, nodes=[TreeNode("Hall")], has_search=True)
    tabs: _PartsTabs = child(_PartsTabs)
    mesh: FilePathInputView = child(FilePathInputView)
    dataset: FileUploadView = child(FileUploadView)
    script: TextEditorView = child(TextEditorView, language="python")
    days: DateRangeInputView = child(DateRangeInputView)
    act: ButtonView = child(ButtonView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.act.clicked.connect(self._act)

    def _act(self) -> None:
        self.tabs.loads.badge = "2"
        self.dataset.empty_text = "Nothing yet"


@pytest.mark.parametrize(
    ("name", "event", "part"),
    [
        ("beam", {"event": "search", "search": "pin"}, "list"),
        ("loads", {"event": "search", "search": "wi"}, "list"),
        ("site", {"event": "search", "search": "ha"}, "list"),
        ("mesh", {"event": "browse"}, "files"),
        ("script", {"event": "input", "value": "x = 1"}, "colors"),
        ("days", {"event": "change", "end": "0", "value": "2026-01-02"}, "start"),
        # by the app's code
        ("tabs", {"event": "click"}, "tab-0-label"),
        ("dataset", {"event": "click"}, "name"),
    ],
)
def test_a_part_that_a_lost_answer_brought_comes_again_alone(
    name: str, event: dict[str, str], part: str, tmp_path: Path
) -> None:
    view = _PartsMainView()
    view.mesh.server_roots = (tmp_path,)
    client = _Browser(
        WebApplication(build_main_view=lambda: view).create_starlette_app(),
        headers={PAGE_HEADER: _PAGE},
    )
    client.get("/")
    widget_id = _widget_id(getattr(view, name).renderer)
    posted_id = _widget_id(view.act.renderer) if event == {"event": "click"} else widget_id
    lost = client.post(f"/_composeui/widget/{posted_id}", data=event).text

    answer = client.get("/_composeui/jobs", headers={SHOWN_HEADER: "1", LOST_HEADER: "1"}).text

    assert (
        _swapped(answer, f"{widget_id}-{part}").text == _swapped(lost, f"{widget_id}-{part}").text
    )
    assert _find(answer, widget_id) is None
