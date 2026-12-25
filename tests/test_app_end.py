"""Tests of a Qt or Textual app that ends while its jobs' threads still run.

Each app runs in a process of its own: the toolkit deletes its objects as the app ends.
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from pathlib import Path

_TIMEOUT = 60.0


def _run_app(
    code: str, folder: Path, backend: str, *arguments: str
) -> subprocess.CompletedProcess[str]:
    pytest.importorskip("qtpy.QtWidgets" if backend == "qt" else "textual")
    script = folder / "app.py"
    script.write_text(textwrap.dedent(code))
    return subprocess.run(  # noqa: S603 (a command the code builds, no user input)
        [sys.executable, str(script), "--backend", backend, *arguments],
        cwd=folder,
        env={
            **os.environ,
            "QT_QPA_PLATFORM": "offscreen",
            # on macOS, Qt warns there that it looked for a font: the tests read the errors
            "QT_LOGGING_RULES": "qt.qpa.fonts.warning=false",
            # no terminal here
            "TEXTUAL_DRIVER": "textual.drivers.headless_driver:HeadlessDriver",
            "EVENTS_LOG": str(folder / "events.log"),
        },
        capture_output=True,
        text=True,
        timeout=_TIMEOUT,
        check=False,
    )


#: an app whose window is closed, not by `MainView.close`, while a job runs. Once canceled,
#: the job reports its progress, then logs that it's over
_CLOSED_WHILE_A_JOB_RUNS = """
    import os, pathlib
    from composeui.core.application import run
    from composeui.core.model import Model
    from composeui.core.view import MainView

    def log(event):
        with pathlib.Path(os.environ["EVENTS_LOG"]).open("a") as file:
            file.write(event + "\\n")

    class LoggedModel(Model):
        def close(self):
            log("model closed")

    def work(job):
        job.report_progress("started")
        job.sleep(60)
        job.report_progress("canceled")
        log("job over")

    def setup(main_view, model):
        def follow(progress):
            log(progress)
            renderer = main_view.renderer
            if hasattr(renderer, "app"):
                renderer.app.exit()
            else:
                renderer.qt_object.close()

        main_view.loaded.connect(lambda: main_view.jobs.start(work).progress.connect(follow))

    run(build_main_view=MainView, build_model=LoggedModel, setup_model=setup)
"""


@pytest.mark.parametrize("backend", ["qt", "textual"])
def test_an_app_closed_while_a_job_runs_waits_for_it_before_its_model_closes(
    tmp_path: Path, backend: str
) -> None:
    ended = _run_app(_CLOSED_WHILE_A_JOB_RUNS, tmp_path, backend)

    events = (tmp_path / "events.log").read_text().splitlines()
    assert events == ["started", "job over", "model closed"]
    assert (ended.returncode, ended.stderr) == (0, "")


@pytest.mark.parametrize("backend", ["qt", "textual"])
def test_a_reloaded_app_and_its_supervisor_wait_for_their_jobs_before_their_models_close(
    tmp_path: Path, backend: str
) -> None:
    ended = _run_app(_CLOSED_WHILE_A_JOB_RUNS, tmp_path, backend, "--reload")

    events = (tmp_path / "events.log").read_text().splitlines()
    # the supervisor starts the app too, without showing it: its job's progress reaches nothing
    assert events == ["job over", "model closed", "started", "job over", "model closed"]
    assert ended.returncode == 0


#: a Qt app that ends while a job ignores its cancel, and while a repeating task's next run and
#: a message's clear are on their way: each goes on once Qt has deleted its objects
_REPORTS_AFTER_THE_END = """
    import atexit, sys, threading

    def say(word):
        # not `print`: with PYTHONUNBUFFERED, it writes the newline apart from the word, and
        # another thread's word can come between the two
        sys.stdout.write(word + "\\n")

    has_ended, posting, clearing = [threading.Event() for _ in range(3)]
    threads = []

    def let_the_threads_go_on():
        has_ended.set()
        for thread in threads:
            thread.join(60)

    # before PySide is imported: it runs after PySide's own, which deletes Qt's objects
    atexit.register(let_the_threads_go_on)

    import composeui.core.jobs as jobs_module
    from composeui.core.application import run
    from composeui.core._views.content import _MessageTimer
    from composeui.core.view import MainView

    jobs_module._CLOSE_SECONDS = 0.1
    post_due = jobs_module._post_due

    def post_late(*args):
        threads.append(threading.current_thread())
        posting.set()
        has_ended.wait(60)
        post_due(*args)
        say("posted")

    jobs_module._post_due = post_late
    dispatch = _MessageTimer._dispatch

    def clear_late(*args):
        threads.append(threading.current_thread())
        clearing.set()
        has_ended.wait(60)
        dispatch(*args)
        say("cleared")

    _MessageTimer._dispatch = clear_late

    def ignore_cancel(job):
        threads.append(threading.current_thread())
        posting.wait(60)
        clearing.wait(60)
        job.report_progress(None)
        has_ended.wait(60)
        job.report_progress(None)
        say("reported")

    def build():
        main_view = MainView()
        repeating = main_view.jobs.task(lambda job: None, every=0.01)
        main_view.repeating = repeating

        def start():
            repeating.start()
            main_view.status_bar.timeout = 0.01
            main_view.status_bar.show_message("Started")
            stuck = main_view.jobs.start(ignore_cancel)
            stuck.progress.connect(lambda _none: main_view.renderer.qt_object.close())

        main_view.loaded.connect(start)
        return main_view

    run(build_main_view=build)
"""


def test_the_threads_that_go_on_after_a_qt_app_ended_reach_nothing(tmp_path: Path) -> None:
    ended = _run_app(_REPORTS_AFTER_THE_END, tmp_path, "qt")

    printed = ended.stdout.splitlines()  # the app's log goes there too
    assert {"posted", "reported", "cleared"} <= set(printed)
    assert any("Jobs still run after they were canceled" in line for line in printed)
    assert (ended.returncode, ended.stderr) == (0, "")
