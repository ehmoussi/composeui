"""Tasks that run side by side in threads, each in a row, and a bar of those that ended.

Shared by the browser test of a page that follows jobs until they end.
"""

from __future__ import annotations

import functools
import threading
from typing import TYPE_CHECKING

import attrs
from typing_extensions import override

from composeui.core.view import (
    OMIT,
    ButtonView,
    MainView,
    ProgressBarView,
    TableView,
    child,
    define_view,
)

if TYPE_CHECKING:
    from composeui.core.jobs import Job

#: the tasks a run starts, all at once
TASK_COUNT = 25


def run_task(_job: Job[None], release: threading.Event) -> None:
    """Work until `release` is set, in the job's thread: a test reads the tasks running first."""
    release.wait(10)


@define_view
class RunningTasksMainView(MainView):
    app_title = "Running tasks"
    has_file_menu = False

    run: ButtonView = child(ButtonView, text="Run")
    progress: ProgressBarView = child(ProgressBarView, maximum=TASK_COUNT)
    tasks: TableView = child(TableView, headers=["Task", "Status"])
    #: what the tasks wait for to end
    release: threading.Event = attrs.field(factory=threading.Event, metadata={OMIT: True})

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.run.clicked.connect(self.start)
        self.jobs.running_changed.connect(self._show_running)

    def start(self) -> None:
        """Start `TASK_COUNT` tasks, each a job of its own."""
        self.progress.value = 0
        self.tasks.rows = [[str(number), "Running"] for number in range(TASK_COUNT)]
        for number in range(TASK_COUNT):
            job = self.jobs.start(run_task, self.release)
            job.finished.connect(functools.partial(self._end, number))

    def _end(self, number: int, _result: None) -> None:
        rows = [list(row) for row in self.tasks.rows]
        rows[number][1] = "Ended"
        self.tasks.rows = rows
        self.progress.value += 1

    def _show_running(self, is_running: bool) -> None:
        self.run.is_enabled = not is_running
