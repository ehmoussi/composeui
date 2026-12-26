"""Tests of the turns that threads take on a database."""

from __future__ import annotations

import contextlib
import functools
import threading
import time
from typing import Callable

import pytest

from composeui.core import _turns
from composeui.core._turns import EndlessWaitError, Turns, waiting_for_page

#: the seconds after which a wait has failed: a test never waits so long otherwise
_LONG = 20


def _wait_until(is_reached: Callable[[], bool]) -> None:
    deadline = time.monotonic() + _LONG
    while not is_reached():
        assert time.monotonic() < deadline, "the wait never ended"
        time.sleep(0.002)


def _wait_for_turn(turns: Turns, on_turn: Callable[[], None]) -> threading.Thread:
    """Start a thread that calls `on_turn` once it has the turn."""

    def run() -> None:
        with turns.taken():
            on_turn()

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread


def test_threads_that_wait_past_a_look_take_their_turns_in_the_order_they_came(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    looks: list[threading.Thread] = []
    monkeypatch.setattr(
        Turns, "_check_can_come", lambda _self: looks.append(threading.current_thread())
    )
    turns = Turns()
    order: list[int] = []
    waiting: list[threading.Thread] = []

    with turns.taken():
        for number in range(3):
            thread = _wait_for_turn(turns, functools.partial(order.append, number))
            waiting.append(thread)
            _wait_until(functools.partial(looks.__contains__, thread))
        # the first looks again: a lock that it leaves to look would put it behind the others
        count = looks.count(waiting[0])
        _wait_until(lambda: looks.count(waiting[0]) > count)
    for thread in waiting:
        thread.join(_LONG)

    assert order == [0, 1, 2]


@pytest.mark.parametrize("is_given", [False, True], ids=["still-waiting", "as-the-turn-comes"])
def test_a_wait_that_ctrl_c_stops_leaves_the_turn_to_the_others(
    monkeypatch: pytest.MonkeyPatch,
    is_given: bool,
) -> None:
    turns = Turns()
    is_held, may_leave = threading.Event(), threading.Event()

    def hold() -> None:
        with turns.taken():
            is_held.set()
            may_leave.wait(_LONG)

    holder = threading.Thread(target=hold, daemon=True)
    holder.start()
    assert is_held.wait(_LONG)

    def interrupt(_self: Turns) -> None:
        if is_given:
            may_leave.set()
            holder.join(_LONG)
            assert not holder.is_alive()
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(Turns, "_check_can_come", interrupt)
        with pytest.raises(KeyboardInterrupt), turns.taken():
            pass  # pragma: no cover (never its turn)
    may_leave.set()
    holder.join(_LONG)

    came = threading.Event()
    _wait_for_turn(turns, came.set)
    assert came.wait(_LONG)


class _StopWaitingError(Exception):
    """Raised to end the wait of a thread that nothing else would end."""


def test_a_thread_goes_on_waiting_behind_two_threads_that_wait_for_each_other(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    check = Turns._check_can_come  # noqa: SLF001 (called at each look)
    may_stop = threading.Event()
    looks: list[threading.Thread] = []

    def look(turns: Turns) -> None:
        if may_stop.is_set() and threading.current_thread() in blocked:
            raise _StopWaitingError
        check(turns)
        looks.append(threading.current_thread())

    monkeypatch.setattr(Turns, "_check_can_come", look)
    first, second = Turns(), Turns()
    have_both = threading.Barrier(2)

    def block(own: Turns, other: Turns) -> None:
        with own.taken():
            have_both.wait(_LONG)
            with contextlib.suppress(_StopWaitingError), other.taken():
                pass

    blocked = [
        threading.Thread(target=block, args=turns, daemon=True)
        for turns in ((first, second), (second, first))
    ]
    for thread in blocked:
        thread.start()
    _wait_until(lambda: all(thread in looks for thread in blocked))
    came = threading.Event()
    waiting = _wait_for_turn(first, came.set)

    try:
        _wait_until(lambda: looks.count(waiting) >= 2)  # each look ended

        assert not came.is_set()
    finally:
        may_stop.set()
    assert came.wait(_LONG)


def test_a_holder_that_no_longer_waits_for_the_page_s_job_does_not_fail_the_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    page = threading.get_ident()
    first, second = Turns(), Turns()
    job_waits, holder_stopped = threading.Event(), threading.Event()
    may_stop, may_end = threading.Event(), threading.Event()
    check = Turns._check_can_come  # noqa: SLF001 (called at each look)

    def look(turns: Turns) -> None:
        if threading.current_thread() is holder:
            if may_stop.is_set():
                raise _StopWaitingError
            return
        check(turns)

    def run_job() -> None:  # holds the second database, and waits for the page
        with second.taken(), waiting_for_page(lambda: page, lambda: False):
            job_waits.set()
            may_end.wait(_LONG)

    def hold() -> None:  # holds the first, and waits for the second, for a time
        with first.taken():
            with contextlib.suppress(_StopWaitingError), second.taken():
                pass
            holder_stopped.set()
            may_end.wait(_LONG)

    wait_of = _turns._wait_of  # noqa: SLF001 (called at each look)
    looks: list[int] = []

    def look_at(thread: int) -> object:
        looks.append(thread)
        if looks.count(thread) == 1 and thread == job.ident:
            # the page has read that the holder waits for the job
            may_stop.set()
            assert holder_stopped.wait(_LONG)
        elif looks.count(thread) == 3 and thread == holder.ident:
            may_end.set()  # another look: the page did go on waiting
        return wait_of(thread)

    monkeypatch.setattr(Turns, "_check_can_come", look)
    monkeypatch.setattr(_turns, "_wait_of", look_at)
    job = threading.Thread(target=run_job, daemon=True)
    job.start()
    assert job_waits.wait(_LONG)
    holder = threading.Thread(target=hold, daemon=True)
    holder.start()
    _wait_until(lambda: holder.ident in _turns._TURN_WAITS)  # noqa: SLF001 (no other sign of it)

    with first.taken():  # no error
        assert may_end.is_set()


def test_a_page_that_another_thread_took_does_not_fail_the_wait_for_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    turns, other = Turns(), Turns()
    this_thread = threading.get_ident()
    job_waits, holder_waits, may_end = threading.Event(), threading.Event(), threading.Event()
    checks: list[None] = []

    def page_holder() -> int:
        """Give a thread that waits for this one's page as it is first read, then left the page."""
        if threading.get_ident() != this_thread or len(checks) > 1:
            return 0
        checks.append(None)
        return second.ident or 0 if len(checks) == 1 else 0

    def run_first() -> None:
        with turns.taken(), waiting_for_page(page_holder, lambda: False):
            job_waits.set()
            may_end.wait(_LONG)

    def run_second() -> None:
        with other.taken(), waiting_for_page(lambda: this_thread, lambda: False):
            holder_waits.set()
            may_end.wait(_LONG)

    check = Turns._check_can_come  # noqa: SLF001 (called at each look)

    def look(waited: Turns) -> None:
        check(waited)
        may_end.set()  # a look ended without an error

    monkeypatch.setattr(Turns, "_check_can_come", look)
    second = threading.Thread(target=run_second, daemon=True)
    first = threading.Thread(target=run_first, daemon=True)
    for thread, waits in ((second, holder_waits), (first, job_waits)):
        thread.start()
        assert waits.wait(_LONG)

    with turns.taken():  # no error
        assert len(checks) == 2  # read, then read again


def _failures_of_a_round() -> int:
    """Have two pages wait for the database of each other's job; get how many of them failed."""
    databases = (Turns(), Turns())
    ready, may_click = threading.Barrier(3), threading.Event()
    failed: list[int] = []

    def run_job(number: int) -> None:
        page = pages[number]
        with databases[number].taken(), waiting_for_page(lambda: page.ident or 0, lambda: False):
            ready.wait(_LONG)
            page.join(_LONG)

    def run_page(number: int) -> None:
        may_click.wait(_LONG)
        try:
            with databases[1 - number].taken():
                pass
        except EndlessWaitError:
            failed.append(number)

    pages = [threading.Thread(target=run_page, args=(each,), daemon=True) for each in range(2)]
    jobs = [threading.Thread(target=run_job, args=(each,), daemon=True) for each in range(2)]
    for thread in (*pages, *jobs):
        thread.start()
    ready.wait(_LONG)
    may_click.set()
    for thread in (*pages, *jobs):
        thread.join(_LONG)
        assert not thread.is_alive()
    return len(failed)


def test_one_page_of_a_round_fails_when_both_look_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    is_endless = Turns._is_endless  # noqa: SLF001 (called at each look)
    both_found = threading.Barrier(2)

    def find(turns: Turns) -> bool:
        is_found = is_endless(turns)
        if is_found:  # give the other page the time to find the round too
            with contextlib.suppress(threading.BrokenBarrierError):
                both_found.wait(0.5)
        return is_found

    monkeypatch.setattr(Turns, "_is_endless", find)

    assert _failures_of_a_round() == 1


def test_one_page_of_a_round_fails_when_the_other_looks_before_it_has_left(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    check = Turns._check_can_come  # noqa: SLF001 (called at each look)
    failing: list[int] = []
    looked: list[int] = []  # the threads whose look ended, in order

    def look(turns: Turns) -> None:
        thread = threading.get_ident()
        try:
            check(turns)
        except EndlessWaitError:
            failing.append(thread)
            if failing[0] == thread:
                count = len(looked)
                _wait_until(lambda: any(each != thread for each in looked[count:]))
            raise
        finally:
            looked.append(thread)

    monkeypatch.setattr(Turns, "_check_can_come", look)

    assert _failures_of_a_round() == 1
