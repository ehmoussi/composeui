"""Who to tell of each write on a `shared` database, without loading the databases' module."""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable


class WriteListeners:
    """What to call after each commit on a shared database of the process, in any thread.

    A listener returns at once and calls no session's code: a write costs the same however
    many sessions are open.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        # replaced, never changed: `tell` reads it without the lock
        self._listeners: tuple[Callable[[], None], ...] = ()

    def add(self, listener: Callable[[], None]) -> None:
        with self._lock:
            self._listeners = (*self._listeners, listener)

    def remove(self, listener: Callable[[], None]) -> None:
        with self._lock:
            self._listeners = tuple(other for other in self._listeners if other != listener)

    def tell(self) -> None:
        for listener in self._listeners:
            listener()


#: those of the process, as its shared databases
SHARED_WRITES = WriteListeners()
