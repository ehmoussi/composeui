"""Tests of the turns that threads take on a database."""

from __future__ import annotations

import contextlib
import functools
import threading
import time
from typing import Callable

import pytest

from composeui.core import _turns
from composeui.core._turns import Turns, waiting_for_page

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
        with second.taken(), waiting_for_page(lambda: threading.get_ident() == page, lambda: False):
            job_waits.set()
            may_end.wait(_LONG)

    def hold() -> None:  # holds the first, and waits for the second, for a time
        with first.taken():
            with contextlib.suppress(_StopWaitingError), second.taken():
                pass
            holder_stopped.set()
            may_end.wait(_LONG)

    waits_for_this_page = _turns._waits_for_this_page  # noqa: SLF001 (called at each look)

    def waits(thread: int) -> bool:
        if holder_stopped.is_set():  # a second look: the page did go on waiting
            may_end.set()
        elif thread == job.ident:  # the page has read that the holder waits for the job
            may_stop.set()
            assert holder_stopped.wait(_LONG)
        return waits_for_this_page(thread)

    monkeypatch.setattr(Turns, "_check_can_come", look)
    monkeypatch.setattr(_turns, "_waits_for_this_page", waits)
    job = threading.Thread(target=run_job, daemon=True)
    job.start()
    assert job_waits.wait(_LONG)
    holder = threading.Thread(target=hold, daemon=True)
    holder.start()
    _wait_until(lambda: holder.ident in _turns._TURN_WAITS)  # noqa: SLF001 (no other sign of it)

    with first.taken():  # no error
        assert may_end.is_set()
