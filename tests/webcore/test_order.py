"""Tests of the order in which the web backend handles the posts of a page."""

from __future__ import annotations

import asyncio
import gc
import json
import sys
import time
import tracemalloc
from typing import TYPE_CHECKING, Any
from unittest import mock

import pytest

pytest.importorskip("starlette")
# Starlette's test client: httpx2, which needs Python 3.11, or httpx before it
pytest.importorskip("httpx2" if sys.version_info >= (3, 11) else "httpx")

from hypothesis import given
from hypothesis import strategies as st

from composeui.webcore import order as order_module
from composeui.webcore.order import (
    PAGE_FIELD,
    PAGE_HEADER,
    POST_FIELD,
    POST_HEADER,
    AnswerOrder,
    DuplicatePostError,
    PostOrder,
)
from tests.growth import growth
from tests.webcore.support import _action_id, _element, _field_id

if TYPE_CHECKING:
    from collections.abc import Callable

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

    assert [order.number(page) for page in "abab"] == [1, 1, 2, 2]
    order.number("a")
    order.number("c")  # one page too many: the least recently answered is forgotten
    assert [order.number(page) for page in "acb"] == [4, 2, 1]
