"""Helpers of the tests of the processes that jobs run: a job's outcome, and a process's end."""

from __future__ import annotations

import contextlib
import os
import re
import signal
import sys
import time
from typing import TYPE_CHECKING, Any, Callable, TypeVar

import pytest

from composeui.core.view import MainView

if TYPE_CHECKING:
    from composeui.core.jobs import Job

R = TypeVar("R")

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="Windows has no session to stop")


def outcome_of(work: Callable[[Job[Any]], R], timeout: float = 20) -> R | Exception:
    """Run `work` as a job; get what it returned, or the exception it failed with."""
    main_view = MainView()
    outcome: list[R | Exception] = []
    job = main_view.jobs.start(work)
    job.finished.connect(outcome.append)
    job.failed.connect(outcome.append)
    main_view.jobs.wait(timeout=timeout)
    (value,) = outcome
    return value


def pid_in(text: str) -> int:
    found = re.search(r"pid=(\d+)", text)
    assert found is not None, text
    return int(found.group(1))


def is_running(pid: int) -> bool:
    if sys.platform == "win32":
        import ctypes  # noqa: PLC0415 (Windows only)

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x00100000, False, pid)  # noqa: FBT003 (SYNCHRONIZE)
        if not handle:
            return False
        try:
            return bool(kernel32.WaitForSingleObject(handle, 0) == 0x102)  # WAIT_TIMEOUT
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def ends(pid: int) -> bool:
    """Tell whether process `pid` ends soon, once stopped.

    A stopped orphan waits for its new parent's reaping. On Windows, a virtual environment's
    Python is a launcher: the Python it started ends once the launcher is killed, not at once.
    """
    deadline = time.monotonic() + 10
    while is_running(pid):
        if time.monotonic() > deadline:
            return False
        time.sleep(0.05)
    return True


def kill_left(pid: int) -> None:
    """Kill process `pid` if a failed test left it running."""
    with contextlib.suppress(OSError):
        os.kill(pid, signal.SIGTERM)
