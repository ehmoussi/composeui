"""The app's side of `Job.call_in_process`: the process of a job, and the calls sent to it."""

from __future__ import annotations

import contextlib
import pickle
import queue
import subprocess
import sys
import threading
import time
from typing import IO, Any, Callable, Optional

from typing_extensions import assert_never, override

from composeui.core import _functionworker
from composeui.core._functionworker import READY, Answer, read_frame, write_frame

#: seconds between two looks of a call at whether its job was canceled
_CANCEL_POLL = 0.05
#: the most answers read ahead of the call that takes them
_MOST_ANSWERS = 16
#: seconds for the process to end by itself once it has no more calls
_EXIT_WAIT = 5.0
#: seconds for the threads and the pipes of a process that is gone
_END_WAIT = 2.0

#: runs the worker's file. The path comes first, so that a file of the current folder never
#: replaces a module of the standard library that the worker imports. The file isn't imported by
#: its package's name, which would import ComposeUI.
_START = """\
import sys
sys.path[:] = {path!r}
from importlib.util import module_from_spec, spec_from_file_location
spec = spec_from_file_location("composeui_function_worker", {file!r})
worker = module_from_spec(spec)
spec.loader.exec_module(worker)
worker.main()
"""


class _ProcessTraceback(Exception):  # noqa: N818 (the cause of an error, which shows its text)
    """The traceback in the process, as text: the cause of the exception raised in the app."""

    @override
    def __str__(self) -> str:
        return f'\n"""\n{self.args[0]}"""'


class FunctionProcess:
    """A process that calls functions for a job, one at a time.

    The job stops it: this class only closes its pipes.
    """

    def __init__(self) -> None:
        if getattr(sys, "frozen", False):
            # its `sys.executable` is the app, not Python
            msg = "Job.call_in_process needs Python, which an app packaged in a program lacks"
            raise RuntimeError(msg)
        code = _START.format(path=[str(path) for path in sys.path], file=_functionworker.__file__)
        #: started in a session of its own, as those of `Job.run_program`
        self.process = subprocess.Popen(  # noqa: S603 (ComposeUI's own code)
            [sys.executable, "-u", "-c", code],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=True,  # POSIX only: Windows has no session
            # Windows only: else Ctrl+C in the app's console interrupts the function too
            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
        )
        #: whether it has a call to answer: after an exception, it can't take another one
        self.is_calling = False
        # each answer, then None once the process is gone. A full queue stops the function at its
        # next yield: values that come faster than `on_progress` takes them would else pile up
        self._answers: queue.Queue[Optional[tuple[Answer, bytes]]] = queue.Queue(_MOST_ANSWERS)
        assert self.process.stdin is not None
        assert self.process.stdout is not None
        assert self.process.stderr is not None
        self._calls = self.process.stdin
        self._output = threading.Thread(
            target=_show_output, args=(self.process.stderr,), name="composeui-output", daemon=True
        )
        self._output.start()
        self._reader = threading.Thread(
            target=_read_answers,
            args=(self.process.stdout, self._answers),
            name="composeui-answers",
            daemon=True,
        )
        self._reader.start()

    def call(
        self,
        function: Callable[..., object],
        args: tuple[object, ...],
        *,
        on_progress: Callable[[Any], object],
        raise_if_canceled: Callable[[], None],
    ) -> Any:
        """Call `function` in the process; get what it returns, or raise what it raised."""
        call = _dump_call(function, args)
        self.is_calling = True
        # in a thread: a pipe that is full, as Python starts, would hold a job that is canceled
        threading.Thread(
            target=_write_call, args=(self._calls, call), name="composeui-call", daemon=True
        ).start()
        del call  # its bytes can be large: not kept while the function runs
        while True:
            raise_if_canceled()
            try:
                answered = self._next_answer()
            except queue.Empty:
                continue
            if answered is None:
                raise ChildProcessError(self._why_no_result(function))
            answer, content = answered
            value = pickle.loads(content)  # noqa: S301 (from the process that this one started)
            del answered, content  # as the call
            if answer is Answer.PROGRESS:
                on_progress(value)
                del value
                continue
            self.is_calling = False
            if answer is Answer.RESULT:
                return value
            if answer is Answer.ERROR:
                error, text = value
                raise error from _ProcessTraceback(text)
            if answer is Answer.NOT_LOADED:
                msg = f"The process can't load {_name(function)} or its arguments"
                raise TypeError(msg) from _ProcessTraceback(value)
            assert_never(answer)

    def _next_answer(self) -> tuple[Answer, bytes] | None:
        """Get the next answer, or None once none can come; raise `queue.Empty` meanwhile."""
        try:
            return self._answers.get(timeout=_CANCEL_POLL)
        except queue.Empty:
            if self.process.poll() is None:
                raise
        return self._last_answer()  # posix only (tested with a fork)

    def _last_answer(self) -> tuple[Answer, bytes] | None:  # posix only (same)
        """Get an answer that the process sent before its end, or None.

        A process that it forked can hold the pipe, whose end then never comes.
        """
        try:
            return self._answers.get(timeout=_END_WAIT)
        except queue.Empty:
            return None

    def _why_no_result(self, function: Callable[..., object]) -> str:
        try:
            code = self.process.wait(_END_WAIT)
        except subprocess.TimeoutExpired:  # posix only (tested by closing the pipe)
            return f"The process of {_name(function)} ended or closed its pipe before its result"
        return f"The process of {_name(function)} ended with the code {code}, not a result"

    def finish(self) -> None:
        """Let the process, which has no call, end by itself, with its `atexit` functions."""
        self._close_calls()
        with contextlib.suppress(subprocess.TimeoutExpired):
            self.process.wait(_EXIT_WAIT)

    def close(self) -> None:
        """Close what is left, once the process is stopped, and show the end of its output."""
        # in a thread: closing waits for a call still being written, which a process that the
        # function forked, and that left the group, can hold
        closing = threading.Thread(target=self._close_calls, name="composeui-close", daemon=True)
        closing.start()
        closing.join(_END_WAIT)
        # the reader can wait for room in the queue, which no call empties any more
        deadline = time.monotonic() + _END_WAIT
        while self._reader.is_alive() and time.monotonic() < deadline:
            with contextlib.suppress(queue.Empty):
                self._answers.get(timeout=_CANCEL_POLL)
        # a program that the function started can hold the output: it isn't waited for
        self._output.join(_END_WAIT)

    def _close_calls(self) -> None:
        with contextlib.suppress(OSError):  # e.g. a call that the process didn't read
            self._calls.close()


def _name(function: Callable[..., object]) -> str:
    return getattr(function, "__qualname__", None) or repr(function)


def _dump_call(function: Callable[..., object], args: tuple[object, ...]) -> bytes:
    try:
        return pickle.dumps((function, args), pickle.HIGHEST_PROTOCOL)
    except (pickle.PicklingError, AttributeError, TypeError) as error:
        msg = (
            f"{_name(function)} or its arguments can't go to another process: {error}. The"
            " function must be defined at the level of a module"
        )
        raise TypeError(msg) from error


def _write_call(stream: IO[bytes], call: bytes) -> None:
    """Send `call`, in a thread of its own. A process that is gone gives no answer."""
    with contextlib.suppress(OSError):
        write_frame(stream, call)


def _read_answers(stream: IO[bytes], answers: queue.Queue[Optional[tuple[Answer, bytes]]]) -> None:
    """Put each answer of the process in `answers`, then None, in a thread of its own."""
    try:
        with stream:
            # what Python's start can print, such as a `sitecustomize` module, comes before
            while (line := stream.readline()) and not line.endswith(READY):
                pass
            while (name := read_frame(stream)) and (content := read_frame(stream)) is not None:
                answers.put((Answer(name), content))
                del content  # it can be large: not kept while the next one is awaited
    finally:
        answers.put(None)


def _show_output(stream: IO[bytes]) -> None:
    """Print what the functions print, as if the job's function did, in a thread of its own.

    The process doesn't write to the terminal itself: on Textual, it would write over the app.
    """
    with stream:
        for line in stream:
            text = line.decode("utf-8", errors="replace").replace("\r\n", "\n")
            # errors that nobody reads any more: the function must not wait on a full pipe
            with contextlib.suppress(OSError, ValueError):
                print(text, end="", file=sys.stderr, flush=True)  # noqa: T201 (the app's own output)
