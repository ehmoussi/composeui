"""The turns that threads take on a database, in their order; an endless wait is refused."""

from __future__ import annotations

import contextlib
import threading
from collections import deque
from typing import TYPE_CHECKING, Callable

import attrs

if TYPE_CHECKING:
    from collections.abc import Generator

#: seconds between two looks of a thread that waits for its turn, at whether it can come
_POLL = 0.05


class EndlessWaitError(RuntimeError):
    """A wait that would never end: for a job that waits for the page, which this thread holds."""


@attrs.frozen
class _PageWait:
    """The page that a job's thread waits for while it holds a turn."""

    #: tells whether the thread that calls it holds the page
    is_held_here: Callable[[], bool]
    #: tells whether the job's callbacks aren't called any more: its thread then stops waiting
    is_ignored: Callable[[], bool]


#: by thread, the page that it waits for with a turn held, on the web
_PAGE_WAITS: dict[int, _PageWait] = {}
#: by thread, the turns that it waits for
_TURN_WAITS: dict[int, Turns] = {}


@contextlib.contextmanager
def waiting_for_page(
    is_held_here: Callable[[], bool], is_ignored: Callable[[], bool]
) -> Generator[None]:
    """Tell the threads that wait for a turn that this one waits for a page in the block."""
    thread = threading.get_ident()
    _PAGE_WAITS[thread] = _PageWait(is_held_here, is_ignored)
    try:
        yield
    finally:
        del _PAGE_WAITS[thread]


def _waits_for_this_page(thread: int) -> bool:
    """Tell whether `thread` waits for the page that the calling thread holds."""
    wait = _PAGE_WAITS.get(thread)
    return wait is not None and wait.is_held_here() and not wait.is_ignored()


class Turns:
    """A lock that a thread can take again, given to the threads in the order they came.

    `threading.RLock` keeps no place for a thread that stops waiting to look at who holds it.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()  # held for no wait
        #: the thread that has the turn, 0 for none, and how many times it took it
        self._holder = 0
        self._count = 0
        #: the threads that wait, in order, each with the lock that its turn releases
        self._line: deque[tuple[int, threading.Lock]] = deque()

    @contextlib.contextmanager
    def taken(self) -> Generator[None]:
        """Hold the turn; raise `EndlessWaitError` rather than wait for it for ever.

        On the web, a job that reports its progress in a transaction waits for the page. A
        callback, which holds the page, would wait for the job.
        """
        self._take()
        try:
            yield
        finally:
            self._give_back()

    def _take(self) -> None:
        thread = threading.get_ident()
        with self._lock:
            if self._holder in (0, thread):
                self._holder = thread
                self._count += 1
                return
            my_turn = threading.Lock()
            my_turn.acquire()
            self._line.append((thread, my_turn))
        _TURN_WAITS[thread] = self
        try:
            while not my_turn.acquire(timeout=_POLL):
                self._check_can_come()
        except BaseException:  # also Ctrl+C, which can come once the turn is given
            self._leave_line(thread, my_turn)
            raise
        finally:
            _TURN_WAITS.pop(thread, None)

    def _leave_line(self, thread: int, my_turn: threading.Lock) -> None:
        with self._lock:
            if (thread, my_turn) in self._line:
                self._line.remove((thread, my_turn))
                return
        self._give_back()

    def _give_back(self) -> None:
        with self._lock:
            self._count -= 1
            if self._count > 0:
                return
            if len(self._line) == 0:
                self._holder = 0
                return
            self._holder, turn = self._line.popleft()
            self._count = 1
            turn.release()

    def _check_can_come(self) -> None:
        if not self._is_endless():
            return
        msg = (
            "The database is held by a job that waits for the page, and the page waits here for the"
            " database. Disable the views that write to it while the job runs, write the job's rows"
            " in its function, not in a callback, or report its progress out of its transaction."
            " To only read the database, use reading()."
        )
        raise EndlessWaitError(msg)

    def _is_endless(self) -> bool:
        """Tell whether the turn's holder waits for this thread's page, itself or through others.

        A holder can wait for the turn of another database, whose own holder waits for the page.
        """
        line = [(self, self._holder)]
        while not _waits_for_this_page(line[-1][1]):
            turns = _TURN_WAITS.get(line[-1][1])
            if turns is None or any(turns is seen for seen, _ in line):
                return False
            line.append((turns, turns._holder))  # noqa: SLF001 (its own class)
        # read again, the last first: a holder that waits for this page keeps its turn, so the
        # thread that waits for this turn keeps its own, and so on
        awaited: Turns | None = None
        for turns, holder in reversed(line):
            is_holding = turns._holder == holder  # noqa: SLF001 (its own class)
            if not is_holding or _TURN_WAITS.get(holder) is not awaited:
                return False
            awaited = turns
        return True
