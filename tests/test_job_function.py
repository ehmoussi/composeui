"""Tests of `Job.call_in_process`: a Python function that a job calls in another process."""

from __future__ import annotations

import io
import subprocess
import sys
import threading
import time
import tracemalloc
from typing import TYPE_CHECKING, Callable

import pytest
from typing_extensions import override

from composeui.core.jobs import JobCanceledError, stop_running_processes
from composeui.core.shared import shared_data
from composeui.core.view import MainView
from tests import computing
from tests.jobprocesses import ends, kill_left, outcome_of, pid_in, posix_only

if TYPE_CHECKING:
    from pathlib import Path

    from composeui.core.jobs import Job


def _wait_for_thread(main_view: MainView) -> None:
    """Wait for the thread of the job: it ends its process after it gave its result."""
    deadline = time.monotonic() + 20
    while main_view.jobs.has_workers:
        assert time.monotonic() < deadline
        time.sleep(0.01)


def test_the_calls_of_a_job_share_a_process_that_ends_with_the_job() -> None:
    main_view = MainView()
    processes: list[tuple[int, int]] = []

    def work(job: Job[tuple[int, int]]) -> tuple[int, int]:
        return job.call_in_process(computing.process_id), job.call_in_process(computing.process_id)

    for _ in range(2):
        main_view.jobs.start(work).finished.connect(processes.append)
    main_view.jobs.wait(timeout=20)
    _wait_for_thread(main_view)

    (first, again), (other, other_again) = processes
    assert first == again
    assert other == other_again
    assert first != other
    assert ends(first)
    assert ends(other)


def test_each_value_that_the_function_yields_reaches_on_progress_before_its_result() -> None:
    values: list[int | str] = []

    def work(job: Job[str]) -> str:
        result = job.call_in_process(computing.add_up, 3, on_progress=values.append)
        values.append(result)
        return job.call_in_process(computing.add_up, 4)  # nobody follows this one

    assert outcome_of(work) == "total 10"
    assert values == [1, 3, 6, "total 6"]


def test_the_app_keeps_no_copy_of_large_arguments_and_results(tmp_path: Path) -> None:
    size = 20_000_000
    during: list[int] = []
    measured = tmp_path / "measured"  # until then, no result comes

    def work(job: Job[bool]) -> bool:
        data = bytes(size)
        before = tracemalloc.get_traced_memory()[0]

        def on_progress(_value: bytes) -> None:
            during.append(tracemalloc.get_traced_memory()[0] - before)
            measured.touch()

        result = job.call_in_process(
            computing.take_and_make, data, measured, on_progress=on_progress
        )
        is_whole = len(result) == size
        del result
        # the thread that read the result lets go of it at its own pace
        deadline = time.monotonic() + 10
        while tracemalloc.get_traced_memory()[0] - before > size / 4:
            assert time.monotonic() < deadline
            time.sleep(0.01)
        return is_whole

    tracemalloc.start()
    try:
        assert outcome_of(work) is True
    finally:
        tracemalloc.stop()
    assert during[0] < 1.25 * size  # the value yielded, once


def test_a_function_waits_for_an_on_progress_slower_than_its_values(tmp_path: Path) -> None:
    # else the values pile up in the app
    over = tmp_path / "over"
    seen: list[bool] = []

    def work(job: Job[None]) -> None:
        def on_progress(_value: bytes) -> None:
            if not seen:
                deadline = time.monotonic() + 1
                while not over.exists() and time.monotonic() < deadline:
                    time.sleep(0.01)
            seen.append(over.exists())

        job.call_in_process(computing.yield_quickly, 200, over, on_progress=on_progress)

    assert outcome_of(work) is None
    assert seen[0] is False
    assert len(seen) == 200


def test_a_canceled_call_leaves_no_thread_waiting_with_the_values_not_taken(
    tmp_path: Path,
) -> None:
    def reads_answers(thread: threading.Thread) -> bool:
        return thread.name == "composeui-answers" and thread not in before

    before = set(threading.enumerate())
    main_view = MainView()
    queued: list[int] = []

    def work(job: Job[None]) -> None:
        def on_progress(_value: bytes) -> None:
            # the reader waits for room: it filled the queue
            process = job._function_process  # noqa: SLF001 (nothing else shows a full queue)
            assert process is not None
            deadline = time.monotonic() + 20
            while not process._answers.full():  # noqa: SLF001 (same)
                assert time.monotonic() < deadline
                time.sleep(0.01)
            queued.append(process._answers.qsize())  # noqa: SLF001 (same)
            job.cancel()

        job.call_in_process(
            computing.yield_quickly, 200, tmp_path / "over", on_progress=on_progress
        )

    main_view.jobs.start(work)
    main_view.jobs.wait(timeout=20)
    _wait_for_thread(main_view)

    assert len(queued) == 1
    assert not any(reads_answers(thread) for thread in threading.enumerate())


def test_a_job_canceled_before_its_call_starts_no_process(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def start() -> None:
        msg = "a process started"
        raise AssertionError(msg)

    monkeypatch.setattr("composeui.core.jobs.FunctionProcess", start)

    def work(job: Job[None]) -> None:
        job.cancel()
        job.call_in_process(computing.crash)

    assert isinstance(outcome_of(work), JobCanceledError)


@pytest.mark.parametrize(
    ("stop", "error"),
    [
        (lambda job: job.cancel(), JobCanceledError),
        # what a web server does as it stops, while its sessions' jobs still run
        (lambda _job: stop_running_processes(), ChildProcessError),
    ],
    ids=["cancels the job", "stops its processes"],
)
def test_a_function_that_yields_nothing_is_stopped_when_the_app(
    tmp_path: Path, stop: Callable[[Job[None]], None], error: type[Exception]
) -> None:
    path = tmp_path / "pid"
    main_view = MainView()
    errors: list[Exception] = []
    job = main_view.jobs.start(
        lambda job: job.call_in_process(computing.write_id_and_compute_long, path)
    )
    job.failed.connect(errors.append)
    deadline = time.monotonic() + 20
    while not path.exists():
        assert time.monotonic() < deadline
        time.sleep(0.01)
    pid = pid_in(path.read_text())
    try:
        stop(job)
        main_view.jobs.wait(timeout=20)
        assert [type(failure) for failure in errors] == [error]
        assert ends(pid)
    finally:
        kill_left(pid)


@posix_only
@pytest.mark.parametrize("is_killed", [False, True], ids=["exits", "killed"])
def test_the_programs_of_a_function_still_computing_stop_when_the_app(
    tmp_path: Path, *, is_killed: bool
) -> None:
    started = tmp_path / "started"
    app = (
        "import os, pathlib, signal, sys, time\n"
        "from composeui.core.view import MainView\n"
        "from tests import computing\n"
        "path = pathlib.Path(sys.argv[1])\n"
        "def work(job):\n"
        "    job.call_in_process(computing.start_a_program_and_compute_long, path)\n"
        "MainView().jobs.start(work)\n"
        "while not path.exists():\n"
        "    time.sleep(0.01)\n"
    )
    if is_killed:
        app += "os.kill(os.getpid(), signal.SIGKILL)\n"
    command = [sys.executable, "-c", app, str(started)]
    subprocess.run(command, timeout=60, check=False)  # noqa: S603 (a command the code builds, no user input)
    pid = pid_in(started.read_text())
    try:
        assert ends(pid)
    finally:
        kill_left(pid)


@posix_only
@pytest.mark.parametrize(
    ("function", "text"),
    [
        (computing.crash_with_a_forked_process, "ended with the code 3"),
        (computing.close_the_answers, "closed its pipe before its result"),
    ],
)
def test_a_function_that_can_give_no_result_fails_its_job(
    function: Callable[[], None], text: str
) -> None:
    outcome = outcome_of(lambda job: job.call_in_process(function))

    assert isinstance(outcome, ChildProcessError)
    assert text in str(outcome)


def test_a_job_canceled_while_its_process_has_not_read_the_call_ends(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    starting = tmp_path / "starting"
    (tmp_path / "sitecustomize.py").write_text(
        f"import pathlib, time\npathlib.Path({str(starting)!r}).touch()\ntime.sleep(60)\n"
    )
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    main_view = MainView()
    errors: list[Exception] = []
    # more than a pipe holds
    job = main_view.jobs.start(
        lambda job: job.call_in_process(computing.count_bytes, bytes(1_000_000))
    )
    job.failed.connect(errors.append)
    deadline = time.monotonic() + 20
    while not starting.exists():
        assert time.monotonic() < deadline
        time.sleep(0.01)

    job.cancel()
    main_view.jobs.wait(timeout=20)
    _wait_for_thread(main_view)

    assert [type(error) for error in errors] == [JobCanceledError]


def test_what_python_prints_as_it_starts_doesn_t_mix_with_the_answers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "sitecustomize.py").write_text("print('hello')\n")
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))

    # more than a pipe holds
    outcome = outcome_of(lambda job: job.call_in_process(computing.count_bytes, bytes(200_000)))
    assert outcome == 200_000


def test_a_function_goes_on_when_nothing_takes_what_it_prints(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    closed = io.StringIO()
    closed.close()
    monkeypatch.setattr(sys, "stderr", closed)

    # more than a pipe holds
    assert outcome_of(lambda job: job.call_in_process(computing.print_much)) == "done"


def test_the_process_doesn_t_import_composeui() -> None:
    assert outcome_of(lambda job: job.call_in_process(computing.imports_composeui)) is False


def test_an_exit_of_the_function_reaches_the_job() -> None:
    def work(job: Job[int]) -> int:
        with pytest.raises(SystemExit) as raised:
            job.call_in_process(computing.leave)
        assert raised.value.code == 2
        return job.call_in_process(computing.process_id)  # the process goes on

    assert isinstance(outcome_of(work), int)


@pytest.mark.parametrize(
    ("stop", "error"),
    [("cancel", JobCanceledError), ("raise", ZeroDivisionError)],
    ids=["the job canceled", "on_progress raising"],
)
def test_a_function_still_computing_is_stopped_with_its_process(
    stop: str, error: type[Exception]
) -> None:
    processes: list[int] = []

    def work(job: Job[None]) -> None:
        def on_progress(process: int) -> None:
            processes.append(process)
            if stop == "raise":
                raise ZeroDivisionError
            job.cancel()

        job.call_in_process(computing.compute_long, on_progress=on_progress)

    # it would sleep 60 s: `outcome_of` waits 20 s at most
    assert isinstance(outcome_of(work), error)
    (process,) = processes
    try:
        assert ends(process)
    finally:
        kill_left(process)


def test_an_exception_of_the_function_is_raised_in_the_job_and_the_process_goes_on() -> None:
    errors: list[ValueError] = []

    def work(job: Job[bool]) -> bool:
        before = job.call_in_process(computing.process_id)
        try:
            job.call_in_process(computing.square_root, -4.0)
        except ValueError as error:
            errors.append(error)
        return job.call_in_process(computing.process_id) == before

    assert outcome_of(work) is True
    (error,) = errors
    assert str(error) == "-4.0 is negative"
    # where it was raised, in the process: the job's traceback doesn't show it
    assert "in square_root" in str(error.__cause__)


def test_an_exception_that_can_t_be_pickled_gives_its_class_and_text() -> None:
    def work(job: Job[None]) -> None:
        job.call_in_process(computing.diverge)

    error = outcome_of(work)
    assert isinstance(error, RuntimeError)
    assert str(error) == "SolverError: step 3: residual 0.5"


def test_a_process_that_ends_during_a_call_fails_it_and_the_next_call_starts_another() -> None:
    def work(job: Job[str]) -> str:
        with pytest.raises(ChildProcessError, match="crash ended with the code 3"):
            job.call_in_process(computing.crash)
        return job.call_in_process(computing.add_up, 2)

    assert outcome_of(work) == "total 3"


class _SlowOutput(io.StringIO):
    """An output that takes a while to write, such as a terminal under load."""

    @override
    def write(self, text: str) -> int:
        time.sleep(0.2)
        return super().write(text)


def test_what_the_function_prints_is_shown_and_doesn_t_mix_with_its_result(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    main_view = MainView()
    results: list[str] = []
    errors = _SlowOutput()
    monkeypatch.setattr(sys, "stderr", errors)

    def work(job: Job[str]) -> str:
        return job.call_in_process(computing.print_and_read_input)

    main_view.jobs.start(work).finished.connect(results.append)
    main_view.jobs.wait(timeout=20)
    _wait_for_thread(main_view)

    assert results == [""]  # no input
    assert capsys.readouterr().out == ""
    # all of it, once the job's thread has ended
    assert errors.getvalue() == "a printed line\na line of a program\n"


def test_the_process_runs_its_exit_functions_as_its_job_ends(tmp_path: Path) -> None:
    main_view = MainView()
    left = tmp_path / "left"

    def work(job: Job[None]) -> None:
        job.call_in_process(computing.write_at_exit, left)

    main_view.jobs.start(work)
    main_view.jobs.wait(timeout=20)
    _wait_for_thread(main_view)

    assert left.exists()


def test_a_process_that_doesn_t_end_by_itself_is_stopped_as_its_job_ends() -> None:
    main_view = MainView()
    processes: list[int] = []

    def work(job: Job[int]) -> int:
        return job.call_in_process(computing.leave_a_thread)

    main_view.jobs.start(work).finished.connect(processes.append)
    main_view.jobs.wait(timeout=20)
    # its thread sleeps 60 s
    _wait_for_thread(main_view)

    (process,) = processes
    try:
        assert ends(process)
    finally:
        kill_left(process)


def test_a_function_that_the_process_can_t_import_is_refused() -> None:
    def work(job: Job[str]) -> str:
        with pytest.raises(TypeError) as refused:
            job.call_in_process(lambda: 1)
        return str(refused.value)

    assert "must be defined at the level of a module" in str(outcome_of(work))

    # the name of a function of the app's main file: the process has a `__main__` of its own
    app = (
        "import time\n"
        "from composeui.core.view import MainView\n"
        "def main():\n"
        "    return 1\n"
        "def work(job):\n"
        "    try:\n"
        "        job.call_in_process(main)\n"
        "    except TypeError as error:\n"
        "        return f'{error} {error.__cause__}'\n"
        "main_view = MainView()\n"
        "main_view.jobs.start(work).finished.connect(print)\n"
        "main_view.jobs.wait(timeout=20)\n"
        # Python's exit would stop the process, which then writes no coverage data
        "while main_view.jobs.has_workers:\n"
        "    time.sleep(0.01)\n"
    )
    command = [sys.executable, "-c", app]
    done = subprocess.run(command, capture_output=True, text=True, timeout=60, check=True)  # noqa: S603 (a command the code builds, no user input)
    assert "main is defined in the program's main file" in done.stdout


def test_an_app_that_is_killed_leaves_no_function_computing(tmp_path: Path) -> None:
    # nothing in the app runs to stop the process: it sees that the app is gone
    started = tmp_path / "started"
    app = (
        "import pathlib, sys\n"
        "from composeui.core.view import MainView\n"
        "from tests import computing\n"
        "def work(job):\n"
        "    job.call_in_process(computing.write_id_and_compute_long, pathlib.Path(sys.argv[1]))\n"
        "main_view = MainView()\n"
        "main_view.jobs.start(work)\n"
        "main_view.jobs.wait(timeout=60)\n"
    )
    command = [sys.executable, "-c", app, str(started)]
    with subprocess.Popen(command) as running:  # noqa: S603 (a command the code builds, no user input)
        try:
            deadline = time.monotonic() + 20
            while not started.exists():
                assert time.monotonic() < deadline
                time.sleep(0.01)
        finally:
            running.kill()
    process = pid_in(started.read_text())
    try:
        assert ends(process)
    finally:
        kill_left(process)


def test_a_call_outside_the_job_s_function_is_refused() -> None:
    def work(job: Job[None]) -> None:
        def on_progress(_total: int) -> None:
            job.call_in_process(computing.process_id)

        job.call_in_process(computing.add_up, 1, on_progress=on_progress)

    main_view = MainView()
    job = main_view.jobs.start(work)
    with pytest.raises(RuntimeError, match="in the function of its job"):
        job.call_in_process(computing.process_id)
    main_view.jobs.wait(timeout=20)

    # the process has one call at a time
    error = outcome_of(work)
    assert isinstance(error, RuntimeError)
    assert "on_progress can't call another one" in str(error)


def test_an_app_packaged_in_a_program_is_told_that_it_has_no_python(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "frozen", True, raising=False)  # as PyInstaller does

    def work(job: Job[int]) -> int:
        return job.call_in_process(computing.process_id)

    error = outcome_of(work)
    assert isinstance(error, RuntimeError)
    assert "needs Python" in str(error)


def test_the_process_of_a_shared_load_ends_with_the_load() -> None:
    @shared_data
    def load(job: Job[int]) -> int:
        return job.call_in_process(computing.process_id)

    process = outcome_of(load)
    assert isinstance(process, int)
    try:
        assert ends(process)
    finally:
        kill_left(process)
