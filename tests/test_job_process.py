"""Tests of `Job.run_program`: a process run by a job, its output, and how it stops."""

from __future__ import annotations

import subprocess
import sys
from typing import TYPE_CHECKING

import pytest

from composeui.core.jobs import JobCanceledError
from tests.jobprocesses import ends, kill_left, outcome_of, pid_in, posix_only

if TYPE_CHECKING:
    from pathlib import Path

    from composeui.core.jobs import Job

#: prints its process id, then sleeps
_WAITS = "import os, time; print(f'pid={os.getpid()}', flush=True); time.sleep(60)"
#: the same, its process id written on the errors
_WAITS_ON_ERRORS = (
    "import os, sys, time; sys.stderr.write(f'pid={os.getpid()}\\n'); sys.stderr.flush();"
    " time.sleep(60)"
)


def test_a_process_s_output_and_errors_reach_on_output_and_its_exit_code_is_returned() -> None:
    output: list[str] = []
    script = "import sys; print('Step 1', flush=True); sys.stderr.write('warning\\n'); sys.exit(3)"

    def work(job: Job[int]) -> int:
        return job.run_program([sys.executable, "-c", script], on_output=output.append)

    assert outcome_of(work) == 3
    assert "".join(output).replace("\r\n", "\n") == "Step 1\nwarning\n"


def test_with_on_errors_the_errors_go_apart_from_the_output() -> None:
    # e.g. a program that writes its results as data, and its warnings
    script = (
        "import sys\n"
        "print('x,y', flush=True)\n"
        "sys.stderr.write('warning\\n'); sys.stderr.flush()\n"
        "print('1,2', flush=True)\n"
    )
    output: list[str] = []
    errors: list[str] = []

    def work(job: Job[int]) -> int:
        command = [sys.executable, "-c", script]
        return job.run_program(command, on_output=output.append, on_errors=errors.append)

    assert outcome_of(work) == 0
    assert "".join(output).replace("\r\n", "\n") == "x,y\n1,2\n"
    assert "".join(errors).replace("\r\n", "\n") == "warning\n"


def test_a_character_whose_bytes_come_in_two_reads_reaches_on_output_whole(
    tmp_path: Path,
) -> None:
    # the process writes the last byte of "é" only once on_output got the text before it
    first_part = tmp_path / "first-part"
    script = (
        "import pathlib, sys, time\n"
        "sys.stdout.buffer.write(b'caf\\xc3'); sys.stdout.flush()\n"
        "deadline = time.monotonic() + 20\n"
        "while not pathlib.Path(sys.argv[1]).exists() and time.monotonic() < deadline:\n"
        "    time.sleep(0.01)\n"
        "sys.stdout.buffer.write(b'\\xa9\\n')\n"
    )
    output: list[str] = []

    def on_output(text: str) -> None:
        output.append(text)
        if "caf" in "".join(output):
            first_part.touch()

    def work(job: Job[int]) -> int:
        command = [sys.executable, "-c", script, str(first_part)]
        return job.run_program(command, on_output=on_output)

    assert outcome_of(work) == 0
    assert "".join(output).replace("\r\n", "\n") == "café\n"


@pytest.mark.parametrize(
    ("encoding", "text"),
    [("utf-8", "caf\ufffd\n"), ("cp1252", "caf\u00e9\n")],
    ids=["a byte UTF-8 can't decode", "the encoding of the program"],
)
def test_the_output_is_decoded_from_the_encoding_given(encoding: str, text: str) -> None:
    script = "import sys; sys.stdout.buffer.write(b'caf\\xe9\\n')"  # "café" in cp1252
    output: list[str] = []

    def work(job: Job[int]) -> int:
        command = [sys.executable, "-c", script]
        return job.run_program(command, on_output=output.append, encoding=encoding)

    assert outcome_of(work) == 0
    assert "".join(output) == text


def test_an_unknown_encoding_starts_nothing() -> None:
    def work(job: Job[int]) -> int:
        # a program that doesn't exist: starting it would raise `FileNotFoundError`
        return job.run_program(["composeui-no-such-program"], encoding="no-such-encoding")

    assert isinstance(outcome_of(work), LookupError)


@pytest.mark.parametrize(
    ("stop", "error"),
    [("cancel", JobCanceledError), ("raise", ValueError), ("raise errors", ValueError)],
    ids=["the job canceled", "on_output raising", "on_errors raising"],
)
def test_a_process_is_stopped_when_its_job_stops(stop: str, error: type[Exception]) -> None:
    output: list[str] = []

    def work(job: Job[int]) -> int:
        def on_text(text: str) -> None:
            output.append(text)
            if "pid=" in "".join(output):
                if stop == "cancel":
                    job.cancel()
                else:
                    raise ValueError(stop)

        if stop == "raise errors":
            command = [sys.executable, "-c", _WAITS_ON_ERRORS]
            return job.run_program(command, on_errors=on_text)
        return job.run_program([sys.executable, "-c", _WAITS], on_output=on_text)

    assert isinstance(outcome_of(work), error)
    pid = pid_in("".join(output))
    try:
        assert ends(pid)
    finally:
        kill_left(pid)


def test_a_process_running_past_its_timeout_is_stopped() -> None:
    def work(job: Job[int]) -> int:
        return job.run_program([sys.executable, "-c", _WAITS], timeout=0.5)

    # it would sleep 60 s: `outcome_of` waits 20 s at most
    assert isinstance(outcome_of(work), subprocess.TimeoutExpired)


def test_a_job_canceled_before_its_process_starts_doesn_t_start_it() -> None:
    def work(job: Job[int]) -> int:
        job.cancel()
        # a program that doesn't exist: starting it would raise `FileNotFoundError`
        return job.run_program(["composeui-no-such-program"])

    assert isinstance(outcome_of(work), JobCanceledError)


def test_a_process_left_holding_the_output_doesn_t_hold_the_job() -> None:
    # a process in a session of its own: no stop reaches it, on any platform
    script = (
        "import subprocess, sys\n"
        "left = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'],"
        " start_new_session=True)\n"
        "print(f'pid={left.pid}', flush=True)\n"
    )
    output: list[str] = []

    def work(job: Job[int]) -> int:
        return job.run_program([sys.executable, "-c", script], on_output=output.append)

    # it holds the output for 60 s: `outcome_of` waits 20 s at most
    assert outcome_of(work) == 0
    kill_left(pid_in("".join(output)))


def test_a_process_still_running_when_python_exits_is_stopped() -> None:
    # an app that exits while its job runs a process: the job's thread doesn't stop it
    app = (
        "import sys, threading\n"
        "from composeui.core.view import MainView\n"
        "started = threading.Event()\n"
        "def show(text):\n"
        "    print(text, end='', flush=True)\n"
        "    started.set()\n"
        "def work(job):\n"
        f"    return job.run_program([sys.executable, '-c', {_WAITS!r}], on_output=show)\n"
        "MainView().jobs.start(work)\n"
        "assert started.wait(20)\n"
    )
    command = [sys.executable, "-c", app]
    done = subprocess.run(command, capture_output=True, text=True, timeout=60, check=False)  # noqa: S603 (a command the code builds, no user input)
    pid = pid_in(done.stdout)
    try:
        assert done.returncode == 0, done.stderr
        assert ends(pid)
    finally:
        kill_left(pid)


@posix_only
def test_a_process_s_children_left_when_it_exits_are_stopped() -> None:
    script = (
        "import subprocess, sys\n"
        "left = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        "print(f'pid={left.pid}', flush=True)\n"
    )
    output: list[str] = []

    def work(job: Job[int]) -> int:
        return job.run_program([sys.executable, "-c", script], on_output=output.append)

    assert outcome_of(work) == 0
    pid = pid_in("".join(output))
    try:
        assert ends(pid)
    finally:
        kill_left(pid)


@posix_only
def test_a_process_stopping_on_sigterm_gets_its_last_output_to_on_output() -> None:
    script = (
        "import os, signal, sys, time\n"
        "def save(*_):\n"
        # not `print`: SIGTERM can come while the print of 'ready' still flushes
        "    os.write(sys.stdout.fileno(), b'saved\\n')\n"
        "    sys.exit(0)\n"
        "signal.signal(signal.SIGTERM, save)\n"
        "print('ready', flush=True)\n"
        # not one long sleep: Python runs the handler of a SIGTERM that comes just before it
        # only once the sleep ends
        "for _ in range(1200):\n"
        "    time.sleep(0.05)\n"
    )
    output: list[str] = []
    grace = 60.0

    def work(job: Job[int]) -> int:
        def on_output(text: str) -> None:
            output.append(text)
            # its newline too: with PYTHONUNBUFFERED, `print` writes it apart from the text
            if "ready\n" in "".join(output):
                job.cancel()

        # a busy machine can be slow to run the handler: no SIGKILL before it does
        command = [sys.executable, "-c", script]
        return job.run_program(command, on_output=on_output, grace=grace)

    # past the grace time: a late handler still runs, and one that never runs gets SIGKILL
    # and fails on the output, not on the wait
    assert isinstance(outcome_of(work, timeout=grace + 30), JobCanceledError)
    assert "".join(output) == "ready\nsaved\n"


@posix_only
def test_a_process_that_ends_at_once_is_not_waited_for_longer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # longer than the job's outcome is waited for: a first wait of this length fails the test
    monkeypatch.setattr("composeui.core.jobs._PROCESS_POLL", 60.0)

    def work(job: Job[int]) -> int:
        def on_output(_text: str) -> None:
            job.cancel()

        return job.run_program([sys.executable, "-c", _WAITS], on_output=on_output)

    assert isinstance(outcome_of(work), JobCanceledError)


@posix_only
def test_a_child_ignoring_sigterm_is_killed_after_the_grace_time() -> None:
    ignoring = (
        "import os, signal, time\n"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
        "print(f'pid={os.getpid()}', flush=True)\n"
        "time.sleep(60)\n"
    )
    script = (
        "import subprocess, sys, time\n"
        f"subprocess.Popen([sys.executable, '-c', {ignoring!r}])\n"
        "time.sleep(60)\n"
    )
    output: list[str] = []

    def work(job: Job[int]) -> int:
        def on_output(text: str) -> None:
            output.append(text)
            if "pid=" in "".join(output):
                job.cancel()

        command = [sys.executable, "-c", script]
        return job.run_program(command, on_output=on_output, grace=1.0)

    assert isinstance(outcome_of(work), JobCanceledError)
    pid = pid_in("".join(output))
    try:
        assert ends(pid)
    finally:
        kill_left(pid)
