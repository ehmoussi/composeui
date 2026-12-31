"""The File menu's Save and Open: what can leave the main thread does, while the user waits."""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING

from composeui.core.renderer import MainRenderer

if TYPE_CHECKING:
    from collections.abc import Callable

    from composeui.core.view import MainView

__all__: list[str] = []

#: how long the main thread waits for the work before it shows the dialog, in seconds: a small
#: study is saved or opened within it, and shows nothing
_SHOWN_AFTER = 0.3


class FileWorkCanceledError(Exception):
    """The user canceled the work: raised by the `check` that it was given."""


class FileWork:
    """One work at a time on the study's file, in a thread of its own.

    The main view's own. The app can't be used meanwhile, nor closed (`MainView._ask_before_loss`):
    the main thread waits for a short work, and `MainView.file_progress` shows during a longer one.
    Everything but the work itself runs on the main thread.
    """

    def __init__(self) -> None:
        #: whether a work isn't over: set and read on the main thread only
        self.is_busy = False
        #: the work that the dialog shows, if any
        self.shown: _Run | None = None

    def run(
        self,
        main_view: MainView,
        text: str,
        work: Callable[[Callable[[], None]], None],
        finish: Callable[[BaseException | None, Callable[[], None]], None],
        *,
        ends_canceled: bool,
    ) -> None:
        """Call `work(check)` in a thread, then `finish(error, close)`; on the main thread.

        `text` says what the dialog waits for. `work` touches no view, and calls `check` between
        its steps, which raises once the user canceled: `error` is then a `FileWorkCanceledError`.
        With `ends_canceled`, it is one too for a work that was over by then, as what it made isn't
        used yet. `finish` calls `close`, which closes the dialog, once it did what takes long.
        Ignored while another work runs.
        """
        if self.is_busy:
            return
        renderer = main_view.renderer
        # no one to wait and no event loop, or the web, where a request does the work
        if not isinstance(renderer, MainRenderer) or not renderer.saves_in_place:
            finish(_error_of(lambda: work(_go_on)), _go_on)
            return
        _Run(self, main_view, text, finish, ends_canceled=ends_canceled).start(work)


def _go_on() -> None:
    """Do nothing: no one can cancel, and no dialog shows."""


def _error_of(work: Callable[[], None]) -> BaseException | None:
    """Get what `work` raised, a `SystemExit` too, for the main thread to raise."""
    try:
        work()
    except BaseException as error:  # noqa: BLE001 (raised again on the main thread)
        return error
    return None


class _Run:
    """A work of `FileWork`: waited for, then, once it takes too long, shown in the dialog."""

    def __init__(
        self,
        owner: FileWork,
        main_view: MainView,
        text: str,
        finish: Callable[[BaseException | None, Callable[[], None]], None],
        *,
        ends_canceled: bool,
    ) -> None:
        self._owner = owner
        self._main_view = main_view
        self._text = text
        self._finish = finish
        self._ends_canceled = ends_canceled
        self._error: BaseException | None = None
        self._canceled = threading.Event()
        #: held to end the work, and to choose that the dialog waits for it: only one of the
        #: main thread and the work's then finishes
        self._lock = threading.Lock()
        self._over = threading.Event()
        self._is_waited_in_dialog = False

    def start(self, work: Callable[[Callable[[], None]], None]) -> None:
        self._owner.is_busy = True
        try:
            self._main_view.jobs._work_apart(lambda: self._work(work))  # noqa: SLF001 (a thread that the app's end waits for)
        except BaseException:  # e.g. no thread left
            self._owner.is_busy = False
            raise
        self._over.wait(_SHOWN_AFTER)
        with self._lock:
            self._is_waited_in_dialog = not self._over.is_set()
        if not self._is_waited_in_dialog:
            self._end()
            return
        self._owner.shown = self
        dialog = self._main_view.file_progress
        dialog.text = self._text
        dialog.open()
        dialog.ask(_go_on, self._canceled.set)

    def _check(self) -> None:
        if self._canceled.is_set():
            raise FileWorkCanceledError

    def _work(self, work: Callable[[Callable[[], None]], None]) -> None:
        self._error = _error_of(lambda: work(self._check))
        with self._lock:
            self._over.set()
            is_waited_in_dialog = self._is_waited_in_dialog
        if is_waited_in_dialog:
            self._main_view.jobs._post(self._end)  # noqa: SLF001 (not a job of the study, which Open drops)

    def _end(self) -> None:
        self._owner.is_busy = False
        if self._ends_canceled and self._canceled.is_set():
            self._error = FileWorkCanceledError()
        self._finish(self._error, self._close)

    def _close(self) -> None:
        # not another work's, e.g. a Save by a callback of the study opened
        if self._owner.shown is self:
            self._owner.shown = None
            self._main_view.file_progress.forget()
