"""Functions that `Job.call_in_process` calls: its process imports this module, not ComposeUI."""

from __future__ import annotations

import atexit
import contextlib
import os
import stat
import subprocess
import sys
import threading
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path


class SolverError(Exception):
    """An error that pickle can't make again: its `__init__` doesn't take its `args`."""

    def __init__(self, step: int, residual: float) -> None:
        super().__init__(f"step {step}: residual {residual}")


def process_id() -> int:
    return os.getpid()


def square_root(value: float) -> float:
    if value < 0:
        msg = f"{value} is negative"
        raise ValueError(msg)
    return float(value**0.5)


def diverge() -> None:
    raise SolverError(3, 0.5)


def add_up(count: int) -> Generator[int, None, str]:
    """Yield each partial sum; return the last one as text."""
    total = 0
    for value in range(1, count + 1):
        total += value
        yield total
    return f"total {total}"


def take_and_make(data: bytes, measured: Path) -> Generator[bytes, None, bytes]:
    """Yield as much as `data`; return as much once `measured` exists."""
    yield bytes(len(data))
    while not measured.exists():
        time.sleep(0.01)
    return bytes(len(data))


def count_bytes(data: bytes) -> int:
    return len(data)


def yield_quickly(count: int, path: Path) -> Generator[bytes, None, None]:
    """Yield `count` values of 100 kB, then touch `path`."""
    for _ in range(count):
        yield bytes(100_000)
    path.touch()


def compute_long() -> Generator[int, None, None]:
    """Yield the process's id, then compute for longer than any test waits."""
    yield os.getpid()
    time.sleep(60)


def _write_id(path: Path, pid: int) -> None:
    written = path.with_suffix(".part")
    written.write_text(f"pid={pid}")
    written.replace(path)


def write_id_and_compute_long(path: Path) -> None:
    _write_id(path, os.getpid())
    time.sleep(60)


def crash() -> None:
    os._exit(3)


def leave() -> None:
    sys.exit(2)


def imports_composeui() -> bool:
    return "composeui" in sys.modules


def start_a_program_and_compute_long(path: Path) -> None:
    """Write the id of a program that this process started, then compute."""
    program = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    _write_id(path, program.pid)
    time.sleep(60)


def crash_with_a_forked_process() -> None:
    """End without a result, while a forked process holds this one's pipes."""
    if sys.platform != "win32":
        if os.fork() == 0:
            time.sleep(60)
        os._exit(3)


def close_the_answers() -> None:
    """Close the pipe of the answers, as code that closes every open file does, then compute.

    Not the pipe of the calls: on macOS, closing it ends the read that waits on it, and so the
    process.
    """
    if sys.platform != "win32":
        import fcntl  # noqa: PLC0415 (POSIX only)

        for number in range(3, 64):
            with contextlib.suppress(OSError):  # not open
                is_pipe = stat.S_ISFIFO(os.fstat(number).st_mode)
                access = fcntl.fcntl(number, fcntl.F_GETFL) & os.O_ACCMODE
                if is_pipe and access == os.O_WRONLY:
                    os.close(number)
    time.sleep(60)


def print_much() -> str:
    for _ in range(3000):
        print("x" * 100)  # noqa: T201 (what the test reads)
    return "done"


def print_and_read_input() -> str:
    """Print as a script and as a program do; return what the input holds."""
    print("a printed line")  # noqa: T201 (what the test reads)
    os.write(1, b"a line of a program\n")
    return sys.stdin.read()


def write_at_exit(path: Path) -> None:
    atexit.register(path.touch)


def leave_a_thread() -> int:
    """Start a thread that keeps the process from ending; return the process's id."""
    threading.Thread(target=time.sleep, args=(60,)).start()
    return os.getpid()
