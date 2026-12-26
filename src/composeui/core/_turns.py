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
    """A wait that would never end: for a job that waits for the page, which this thread holds.

    The job can also wait through other databases and pages.
    """


@attrs.frozen(eq=False)
class _PageWait:
    """The wait of a job's thread, which holds a turn, for a page."""

    #: gives the thread that has the page, 0 for none
    get_holder: Callable[[], int]
    #: tells whether the job's callbacks aren't called any more: its thread then stops waiting
    is_ignored: Callable[[], bool]

    @property
    def holder(self) -> int:
        return self.get_holder()


#: by thread, the page that it waits for with a turn held, on the web
_PAGE_WAITS: dict[int, _PageWait] = {}
#: by thread, the turns that it waits for
_TURN_WAITS: dict[int, Turns] = {}
#: held to look for an endless wait and to leave it: one thread of a round fails, not each one
_LOOK = threading.Lock()


@contextlib.contextmanager
def waiting_for_page(
    get_holder: Callable[[], int], is_ignored: Callable[[], bool]
) -> Generator[None]:
    """Tell the threads that wait for a turn that this one waits for a page in the block."""
    thread = threading.get_ident()
    _PAGE_WAITS[thread] = _PageWait(get_holder, is_ignored)
    try:
        yield
    finally:
        del _PAGE_WAITS[thread]


def _wait_of(thread: int) -> Turns | _PageWait | None:
    """Get what `thread` waits for, a turn or a page; None when it goes on, as far as known."""
    page = _PAGE_WAITS.get(thread)
    if page is None:
        return _TURN_WAITS.get(thread)
    return None if page.is_ignored() else page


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

    @property
    def holder(self) -> int:
        """The thread that has the turn, 0 for none."""
        return self._holder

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
        with _LOOK:
            if not self._is_endless():
                return
            del _TURN_WAITS[threading.get_ident()]
        msg = (
            "The database is held by a job that waits for a page, and the page waits here for the"
            " database, also through other jobs and pages. Disable the views that write to it while"
            " the job runs, write the job's rows in its function, not in a callback, or report its"
            " progress out of its transaction. To only read the database, use reading()."
        )
        raise EndlessWaitError(msg)

    def _is_endless(self) -> bool:
        """Tell whether the turn's holder waits for this thread's page, itself or through others.

        A holder can wait for the turn of another database, or for another page. The thread that
        has that page can wait for a turn in its turn, and so on.
        """
        this_thread = threading.get_ident()
        waited: Turns | _PageWait = self
        line = [(waited, waited.holder)]
        while line[-1][1] != this_thread:
            following = _wait_of(line[-1][1])
            if following is None or any(following is seen for seen, _ in line):
                return False
            waited = following
            line.append((waited, waited.holder))
        if not isinstance(waited, _PageWait):
            return False  # a turn of this thread: for the one that has a page in the round, if any
        # read again, the last first: a thread that waits for this page goes on waiting, so it
        # keeps what it holds, so the thread that waits for that goes on waiting, and so on
        awaited: Turns | _PageWait | None = None
        for waited, holder in reversed(line):
            if awaited is not None and _wait_of(holder) is not awaited:
                return False
            if waited.holder != holder:
                return False
            awaited = waited
        return True
