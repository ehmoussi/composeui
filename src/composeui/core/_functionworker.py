"""The process of `Job.call_in_process`: it calls the functions that the app sends it.

`composeui.core._functionprocess` starts it, and runs this file by its path. It imports the
standard library only: each running job can have one, whose memory would else hold ComposeUI.
"""

from __future__ import annotations

import enum
import io
import os
import pickle
import queue
import signal
import struct
import sys
import threading
import traceback
import types
from typing import IO, TYPE_CHECKING, Any, Callable, Optional, cast

if TYPE_CHECKING:
    from collections.abc import Generator

#: written before the first frame: what Python's start printed comes before it
READY = b"composeui: ready\n"
#: the size of a frame's content, written before it
_SIZE = struct.Struct(">Q")


class Answer(enum.Enum):
    """What a frame of the process holds. It is written in a frame of its own, before it."""

    #: a value that the function yielded
    PROGRESS = b"progress"
    #: what the function returned
    RESULT = b"result"
    #: what it raised, with its traceback as text
    ERROR = b"error"
    #: the traceback, as text, of a call that the process can't read: the function didn't run
    NOT_LOADED = b"not loaded"


def write_frame(stream: IO[bytes], content: bytes) -> None:
    """Write `content` with its size, for `read_frame`."""
    stream.write(_SIZE.pack(len(content)))
    stream.write(content)
    stream.flush()


def read_frame(stream: IO[bytes]) -> bytes | None:
    """Wait for a frame and read it; None once the other process is gone, also in a frame."""
    header = stream.read(_SIZE.size)
    if len(header) < _SIZE.size:
        return None
    (size,) = _SIZE.unpack(header)
    content = stream.read(size)
    return content if len(content) == size else None


class _CallLoader(pickle.Unpickler):
    """Read a call, and refuse what the app's main file defines."""

    # `override` is not in the standard library, which is all that this process imports
    def find_class(  # type: ignore[explicit-override]
        self, module_name: str, global_name: str, /
    ) -> Any:
        if module_name == "__main__":
            # this process has a `__main__` of its own, where the name is another's or missing
            msg = (
                f"{global_name} is defined in the program's main file, which this process"
                " doesn't run: move it to a module of its own"
            )
            raise pickle.UnpicklingError(msg)
        return super().find_class(module_name, global_name)


def main() -> None:
    """Answer the app's calls, one after another, until it closes the pipe."""
    calls, answers = _take_pipes()
    waiting: queue.SimpleQueue[Optional[bytes]] = queue.SimpleQueue()
    is_calling = threading.Event()

    def send(answer: Answer, content: bytes) -> None:
        write_frame(answers, answer.value)
        write_frame(answers, content)

    answers.write(READY)
    answers.flush()
    threading.Thread(target=_read_calls, args=(calls, waiting, is_calling), daemon=True).start()
    while (call := waiting.get()) is not None:
        try:
            function, args = _CallLoader(io.BytesIO(call)).load()
        except Exception:  # noqa: BLE001 (e.g. whatever the function's module raises)
            answer, content = Answer.NOT_LOADED, pickle.dumps(traceback.format_exc())
            del call
        else:
            del call  # its bytes can be large: not kept while the function runs
            answer, content = _call(function, args, send)
            del function, args
        # before the answer: the app can close the pipe as soon as it has it
        is_calling.clear()
        send(answer, content)
        del content  # as above, while it waits for the next call


def _take_pipes() -> tuple[IO[bytes], IO[bytes]]:
    """Get the pipes of the calls and of the answers, out of reach of the functions.

    A function that reads the input gets its end, and what it prints goes to the errors, which
    the app shows.
    """
    calls, answers = os.fdopen(os.dup(0), "rb"), os.fdopen(os.dup(1), "wb")
    nothing = os.open(os.devnull, os.O_RDONLY)
    os.dup2(nothing, 0)
    os.close(nothing)
    os.dup2(2, 1)
    for stream in (sys.stdout, sys.stderr):
        # the encoding in which the app reads them
        cast("io.TextIOWrapper", stream).reconfigure(encoding="utf-8", errors="backslashreplace")
    return calls, answers


def _read_calls(
    calls: IO[bytes], waiting: queue.SimpleQueue[Optional[bytes]], is_calling: threading.Event
) -> None:
    """Put each call in `waiting`, then None once the app closed the pipe, or is gone.

    In a thread of its own: an app that was killed didn't stop this process, which would
    compute to the end for nobody.
    """
    while (call := read_frame(calls)) is not None:
        is_calling.set()
        waiting.put(call)
        del call  # `main` lets go of it: it can be large
    if is_calling.is_set():  # pragma: no cover (an exit that writes no coverage data)
        if sys.platform != "win32":
            # the programs that the function started too: this process leads their group
            os.killpg(0, signal.SIGTERM)
        os._exit(1)
    waiting.put(None)


def _call(
    function: Callable[..., Any], args: tuple[Any, ...], send: Callable[[Answer, bytes], None]
) -> tuple[Answer, bytes]:
    """Call `function`; get its outcome."""
    try:
        result = function(*args)
        if isinstance(result, types.GeneratorType):
            result = _run_steps(result, send)
        return Answer.RESULT, _dump(result)
    except BaseException as error:  # noqa: BLE001 (the app raises it, `SystemExit` included)
        return Answer.ERROR, _dump_error(error)


def _run_steps(steps: Generator[Any, None, Any], send: Callable[[Answer, bytes], None]) -> Any:
    """Send each value that `steps` yields; get what it returns."""
    while True:
        try:
            value = next(steps)
        except StopIteration as end:
            return end.value
        send(Answer.PROGRESS, _dump(value))


def _dump(value: object) -> bytes:
    return pickle.dumps(value, pickle.HIGHEST_PROTOCOL)


def _dump_error(error: BaseException) -> bytes:
    """Pickle `error` and its traceback, or its text for one that can't be made again."""
    text = traceback.format_exc()
    try:
        content = _dump((error, text))
        # e.g. a class whose `__init__` doesn't take its `args` fails only here
        pickle.loads(content)  # noqa: S301 (what this process just wrote)
    except Exception:  # noqa: BLE001 (whatever the exception's class raises)
        return _dump((RuntimeError(f"{type(error).__name__}: {error}"), text))
    return content
