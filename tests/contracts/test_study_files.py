"""Tests of the File menu's Save and Open, whose long part runs apart from the main thread."""

from __future__ import annotations

import gc
import json
import os
import shutil
import threading
import zipfile
from contextlib import contextmanager
from functools import partial
from typing import TYPE_CHECKING, Any, cast

import pytest
from attrs import Factory
from typing_extensions import override

from composeui.core import study
from composeui.core._files import scratch_directory
from composeui.core._filework import FileWorkCanceledError
from composeui.core._views import main
from composeui.core.application import Application, ModelApplication
from composeui.core.model import InvalidStateError, Model
from composeui.core.study import new_study, open_study, save_study
from composeui.core.view import InputView, MainView, child, define_view

if TYPE_CHECKING:
    from collections.abc import Callable, Generator
    from pathlib import Path
    from types import ModuleType

    from tests.contracts.driver import Driver


#: the web saves and opens in a request, whose thread isn't the other users'
_ON_THE_COMPUTER = pytest.mark.parametrize("driver", ["qt", "textual"], indirect=True)


@define_view
class _NoteMainView(MainView):
    extension = ".note"

    note: InputView = child(InputView)
    sizes: list[float] = Factory(list)


@pytest.fixture
def path(tmp_path: Path) -> Path:
    """Give a study's file, whose note is "saved"."""
    view = _NoteMainView()
    view.note.text = "saved"
    view.save_state(tmp_path / "mine.note")
    return tmp_path / "mine.note"


def _note_in(path: Path) -> Any:
    return json.loads(path.read_text())["views"]["note"]["text"]


def _files(folder: Path) -> dict[str, bytes]:
    return {file.name: file.read_bytes() for file in folder.iterdir()}


def _started(path: Path | None = None) -> _NoteMainView:
    """Get an app's main view, started with a study without unsaved changes, of file `path`."""
    view = Application(build_main_view=_NoteMainView).main_view
    view.state_filepath = path
    view._mark_saved()  # noqa: SLF001 (as the app's start does)
    return view


class _Held:
    """A step of the work, held in its thread until the test releases it."""

    def __init__(self) -> None:
        self.calls = 0
        self.entered = threading.Event()
        self.release = threading.Event()


@contextmanager
def _held(
    monkeypatch: pytest.MonkeyPatch, step: str, module: ModuleType = study
) -> Generator[_Held]:
    """Hold `step` of `module`, and show the dialog without the delay."""
    held = _Held()
    original = getattr(module, step)

    def hold(*args: Any, **kwargs: Any) -> Any:
        held.calls += 1
        held.entered.set()
        assert held.release.wait(30)
        return original(*args, **kwargs)

    monkeypatch.setattr(module, step, hold)
    monkeypatch.setattr("composeui.core._filework._SHOWN_AFTER", 0)
    try:
        yield held
    finally:
        held.release.set()


@_ON_THE_COMPUTER
@pytest.mark.asyncio
async def test_a_long_save_shows_its_dialog_and_keeps_as_unsaved_what_changes_meanwhile(
    driver: Driver, path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    view = _started(path)
    saved: list[str] = []
    view.saved.connect(lambda: saved.append(_note_in(path)))
    dialog = view.file_progress
    async with driver.open(view):
        with _held(monkeypatch, "write_json") as held:
            async with driver.by_code():
                view.note.text = "typed"
                view.file_menu.save.triggered.emit()
            await driver.wait_until(held.entered.is_set)
            assert driver.shown_dialog(dialog) == ("", "Saving mine.note…")
            assert driver.dialog_buttons(dialog) == ["Cancel"]

            async with driver.by_code():
                view.note.text = "calculated"  # as by a job that ends
                view.file_menu.save.triggered.emit()  # e.g. its key pressed twice
                view.file_menu.exit_app.triggered.emit()
                # as an Open that the user agreed to just before
                view.file_menu._open_study(view, None, path)  # noqa: SLF001
            assert not view.discard_changes.is_visible
            assert (_note_in(path), saved) == ("saved", [])  # not half written

            async with driver.by_code():
                held.release.set()
            await driver.wait_until(lambda: not dialog.is_visible)
        assert driver.shown_dialog(dialog) is None
        assert held.calls == 1
        assert (_note_in(path), saved) == ("typed", ["typed"])
        assert view.note.text == "calculated"
        assert view.has_unsaved_changes()

        async with driver.by_code():
            view.note.text = "typed"
        assert not view.has_unsaved_changes()


@_ON_THE_COMPUTER
@pytest.mark.asyncio
async def test_a_canceled_save_leaves_the_file_as_it_was(
    driver: Driver, path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    view = _started(path)
    saved: list[bool] = []
    view.saved.connect(lambda: saved.append(True))
    dialog = view.file_progress
    before = _files(path.parent)
    async with driver.open(view):
        with _held(monkeypatch, "write_json") as held:
            async with driver.by_code():
                view.note.text = "typed"
                view.file_menu.save.triggered.emit()
            await driver.wait_until(held.entered.is_set)
            await driver.click_answer(dialog, "Cancel")
            assert driver.dialog_buttons(dialog) == ["Cancel (off)"]
            async with driver.by_code():
                held.release.set()
            await driver.wait_until(lambda: not dialog.is_visible)
        assert _files(path.parent) == before
        assert view.has_unsaved_changes()
        assert not view.notification.message

        async with driver.by_code():
            view.file_menu.save.triggered.emit()  # the next one isn't canceled
        await driver.wait_until(lambda: saved == [True])
        assert _note_in(path) == "typed"


@_ON_THE_COMPUTER
@pytest.mark.asyncio
async def test_a_long_save_that_fails_says_why(
    driver: Driver, path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    view = _started(path)
    async with driver.open(view):
        with _held(monkeypatch, "write_json") as held:
            async with driver.by_code():
                view.note.text = "typed"
                view.file_menu.save.triggered.emit()
            await driver.wait_until(held.entered.is_set)
            async with driver.by_code():
                shutil.rmtree(path.parent)  # e.g. a USB key removed
                held.release.set()
            await driver.wait_until(lambda: not view.file_progress.is_visible)
        assert view.notification.message.startswith("Can't save to mine.note: ")
        assert view.has_unsaved_changes()


@_ON_THE_COMPUTER
@pytest.mark.asyncio
@pytest.mark.parametrize("cancels", [False, True])
async def test_the_dialog_shows_while_save_checks_that_the_study_opens_again(
    driver: Driver, path: Path, monkeypatch: pytest.MonkeyPatch, *, cancels: bool
) -> None:
    view = _started(path)
    dialog = view.file_progress
    before = _files(path.parent)
    async with driver.open(view):
        with _held(monkeypatch, "as_read", main) as held:
            async with driver.by_code():
                view.sizes = cast("list[float]", [[1.0]])  # which Open refuses
                view.file_menu.save.triggered.emit()
            await driver.wait_until(held.entered.is_set)
            assert driver.shown_dialog(dialog) == ("", "Saving mine.note…")
            if cancels:
                await driver.click_answer(dialog, "Cancel")
            async with driver.by_code():
                held.release.set()
            await driver.wait_until(lambda: not dialog.is_visible)
        assert _files(path.parent) == before
        assert view.has_unsaved_changes()
        assert view.notification.message == ("" if cancels else study.UNSAVABLE_MESSAGE)


@_ON_THE_COMPUTER
@pytest.mark.asyncio
@pytest.mark.parametrize("cancels", [False, True])
async def test_a_long_open_keeps_the_study_shown_until_it_is_read_and_once_canceled(
    driver: Driver, path: Path, monkeypatch: pytest.MonkeyPatch, *, cancels: bool
) -> None:
    view = _started()
    dialog = view.file_progress
    loaded: list[str] = []
    async with driver.open(view):
        with _held(monkeypatch, "read_json") as held:
            async with driver.by_code():
                view.loaded.connect(lambda: loaded.append(view.note.text))
                monkeypatch.setattr(view.renderer, "open_file", lambda: path)
                view.file_menu.open_file.triggered.emit()
            await driver.wait_until(held.entered.is_set)
            assert driver.shown_dialog(dialog) == ("", "Opening mine.note…")
            assert view.note.text == ""
            if cancels:
                await driver.press_escape(dialog)
            async with driver.by_code():
                held.release.set()
            await driver.wait_until(lambda: not dialog.is_visible)
        assert (view.note.text, loaded) == (("", []) if cancels else ("saved", ["saved"]))
        assert view.state_filepath == (None if cancels else path)
        assert not view.has_unsaved_changes()


@_ON_THE_COMPUTER
@pytest.mark.asyncio
async def test_a_short_save_and_open_show_no_dialog_and_are_over_at_once(
    driver: Driver, path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("composeui.core._filework._SHOWN_AFTER", 30)
    view = _started(path)
    async with driver.open(view):
        async with driver.by_code():
            monkeypatch.setattr(view.renderer, "open_file", lambda: path)
            view.note.text = "typed"
            view.file_menu.save.triggered.emit()
            assert _note_in(path) == "typed"
            view.note.text = "lost"
            view._mark_saved()  # noqa: SLF001 (no question before Open)
            view.file_menu.open_file.triggered.emit()
            assert view.note.text == "typed"
        assert not view.file_progress.is_visible


def test_a_file_that_can_t_be_read_is_told(tmp_path: Path) -> None:
    view = _started()
    view.file_view.filepath = tmp_path / "gone.note"

    view.file_menu.open_file.triggered.emit()

    assert view.notification.message.startswith("Can't open 'gone.note': ")


@define_view
class _OwnFileMainView(_NoteMainView):
    """An app that writes and reads its file its own way."""

    @override
    def save_state(self, filepath: Path) -> None:
        super().save_state(filepath)
        filepath.with_suffix(".own").write_text(self.note.text)

    @override
    def load_state(self, filepath: Path) -> None:
        super().load_state(filepath)
        self.note.text = filepath.with_suffix(".own").read_text()


def test_the_file_menu_calls_the_app_s_own_save_state_and_load_state(tmp_path: Path) -> None:
    view = Application(build_main_view=_OwnFileMainView).main_view
    path = tmp_path / "mine.note"
    view.note.text = "typed"
    view.state_filepath = view.file_view.filepath = path

    view.file_menu.save.triggered.emit()
    own = path.with_suffix(".own")
    assert own.read_text() == "typed"
    own.write_text("read apart")
    view.file_menu.open_file.triggered.emit()

    assert view.note.text == "read apart"
    assert not view.has_unsaved_changes()


def _write_later(path: Path) -> None:
    """Write the file as another app does, a second after its last write: a coarse clock tells."""
    stat = path.stat()
    path.write_text(path.read_text() + " ")
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))


def test_what_another_app_writes_as_a_save_or_an_open_ends_is_a_change_on_disk(path: Path) -> None:
    view = _started()
    saving = study.StudySaving(view, None, path)
    saving.write()
    _write_later(path)
    saving.finish()
    assert view._is_study_file_changed(path)  # noqa: SLF001 (Save then asks)

    opening = study.StudyOpening(view, None, path)
    opening.read()
    _write_later(path)
    opening.finish(path.name)
    assert view._is_study_file_changed(path)  # noqa: SLF001 (Save then asks)


def _cancel_after(steps: int) -> Callable[[], None]:
    """Get a `check` that lets `steps` steps go, then cancels."""
    left = iter(range(steps))

    def check() -> None:
        if next(left, None) is None:
            raise FileWorkCanceledError

    return check


@pytest.mark.parametrize(
    ("has_data", "steps"), [(False, 0), (False, 1), (False, 2), (False, 3), (True, 5)]
)
def test_a_save_canceled_at_any_step_leaves_the_file_as_it_was(
    path: Path, *, has_data: bool, steps: int
) -> None:
    """Its last step is before the file written beside it takes its place."""
    view = _started()
    model = _SamplesModel() if has_data else None
    before = _files(path.parent), set(scratch_directory().iterdir())

    with pytest.raises(FileWorkCanceledError):
        study.StudySaving(view, model, path, pins=True).write(_cancel_after(steps))

    assert (_files(path.parent), set(scratch_directory().iterdir())) == before


@pytest.mark.parametrize("steps", [0, 1])
def test_an_open_canceled_at_any_step_leaves_no_file(tmp_path: Path, steps: int) -> None:
    view, model = _NoteMainView(), _SamplesModel()
    save_study(view, model, tmp_path / "mine.note")
    model.set_samples("kept")
    before = set(scratch_directory().iterdir())
    opening = study.StudyOpening(view, model, tmp_path / "mine.note")

    with pytest.raises(FileWorkCanceledError):
        opening.read(_cancel_after(steps))
    opening.release()

    assert set(scratch_directory().iterdir()) == before
    assert model.samples == "kept"


def test_a_large_file_of_an_app_s_data_stops_being_packed_or_unpacked_once_canceled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(study, "_COPIED_AT_ONCE", 1)
    view, model, path = _NoteMainView(), _SamplesModel(), tmp_path / "mine.note"
    model.set_samples("x" * 100)
    save_study(view, model, path)
    before = _files(tmp_path), set(scratch_directory().iterdir())

    steps: list[None] = []
    study.StudySaving(view, model, tmp_path / "other.note").write(partial(steps.append, None))
    assert len(steps) > study.unpacked_size(tmp_path / "other.note")  # one for each byte
    (tmp_path / "other.note").unlink()
    with pytest.raises(FileWorkCanceledError):  # its last steps pack the data, after the views
        study.StudySaving(view, model, path).write(_cancel_after(len(steps) - 50))
    opening = study.StudyOpening(view, model, path)
    with pytest.raises(FileWorkCanceledError):
        opening.read(_cancel_after(50))
    opening.release()

    assert (_files(tmp_path), set(scratch_directory().iterdir())) == before


@pytest.mark.parametrize("collects", [False, True])
def test_an_open_leaves_python_s_garbage_collection_as_it_was(
    tmp_path: Path, *, collects: bool
) -> None:
    view, model = _NoteMainView(), _SamplesModel()
    save_study(view, model, tmp_path / "mine.note")
    (gc.enable if collects else gc.disable)()  # the tests' own setting is off

    try:
        open_study(view, model, tmp_path / "mine.note")
        assert gc.isenabled() == collects
    finally:
        gc.disable()


def test_an_open_builds_and_fills_one_new_study_to_check_the_file(tmp_path: Path) -> None:
    """The user waits for each one: to fill it takes as long as to load the study."""
    built: list[MainView] = []

    class CountedMainView(_NoteMainView):
        @override
        def build_initial_view(self) -> MainView:
            built.append(super().build_initial_view())
            return built[-1]

    view, model = CountedMainView(), _SamplesModel()
    view.note.text = "saved"
    save_study(view, model, tmp_path / "mine.note")
    view.note.text = "changed"

    open_study(view, model, tmp_path / "mine.note")

    assert view.note.text == "saved"
    assert len(built) == 1


def test_a_file_that_a_callback_of_loaded_lacks_isn_t_told_as_a_study_that_can_t_open(
    path: Path,
) -> None:
    view = _started()

    def read_colors() -> None:
        (path.parent / "colors.csv").read_text()

    view.loaded.connect(read_colors)

    with pytest.raises(RuntimeError, match="with the study open") as raised:
        view.file_menu._open_study(view, None, path)  # noqa: SLF001 (as Open does)

    assert isinstance(raised.value.__cause__, FileNotFoundError)
    assert view.note.text == "saved"
    assert view.notification.message == ""


@_ON_THE_COMPUTER
@pytest.mark.parametrize("opens", [False, True])
@pytest.mark.asyncio
async def test_a_study_that_the_app_shows_during_a_save_doesn_t_take_the_other_s_file(
    driver: Driver, path: Path, monkeypatch: pytest.MonkeyPatch, *, opens: bool
) -> None:
    """Such as from a job's callback: the next Save would write it over the other's file."""
    view = _started(path)
    saved: list[bool] = []
    view.saved.connect(lambda: saved.append(True))
    other = path.with_name("other.note")
    shutil.copy(path, other)
    async with driver.open(view):
        with _held(monkeypatch, "write_json") as held:
            async with driver.by_code():
                view.note.text = "typed"
                view.file_menu.save.triggered.emit()
            await driver.wait_until(held.entered.is_set)
            async with driver.by_code():
                if opens:
                    open_study(view, None, other)
                else:
                    new_study(view, None)
                    view.state_filepath = None
                view.note.text = "changed since"
        await driver.wait_until(lambda: not view.file_progress.is_visible)

        assert _note_in(path) == "typed"
        assert view.state_filepath == (other if opens else None)
        assert view.has_unsaved_changes()
        assert saved == []


@_ON_THE_COMPUTER
@pytest.mark.asyncio
async def test_a_work_that_exits_its_thread_leaves_the_app_usable(
    driver: Driver, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Such as an app's `data_writer` that calls code which exits."""
    monkeypatch.setattr("composeui.core._filework._SHOWN_AFTER", 0)
    view = _started()
    errors: list[BaseException | None] = []
    go_on = threading.Event()

    def work(_check: Callable[[], None]) -> None:
        assert go_on.wait(30)
        raise SystemExit

    def finish(error: BaseException | None, close: Callable[[], None]) -> None:
        errors.append(error)
        close()

    async with driver.open(view):
        async with driver.by_code():
            view._file_work.run(view, "Saving", work, finish, ends_canceled=False)  # noqa: SLF001 (as Save does)
        assert view.file_progress.is_visible
        async with driver.by_code():
            go_on.set()
        await driver.wait_until(lambda: len(errors) > 0)

        assert isinstance(errors[0], SystemExit)
        assert not view._file_work.is_busy  # noqa: SLF001 (else Exit does nothing)
        assert driver.shown_dialog(view.file_progress) is None


@_ON_THE_COMPUTER
@pytest.mark.asyncio
async def test_the_dialog_of_an_open_stays_until_the_study_is_in_place(
    driver: Driver, path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """To put a large study in the views can take as long as to read it."""
    view = _started()
    shown: dict[str, bool] = {}
    load = _NoteMainView.load_state_data

    def load_state_data(view: _NoteMainView, data: Any) -> None:
        shown["views"] = view.file_progress.is_visible
        load(view, data)

    monkeypatch.setattr(_NoteMainView, "load_state_data", load_state_data)

    def note_loaded() -> None:
        shown["loaded"] = view.file_progress.is_visible

    view.loaded.connect(note_loaded)
    async with driver.open(view):
        with _held(monkeypatch, "read_json") as held:
            async with driver.by_code():
                view.file_menu._open_study(view, None, path)  # noqa: SLF001 (as Open does)
            await driver.wait_until(held.entered.is_set)
        await driver.wait_until(lambda: "loaded" in shown)

    assert shown == {"views": True, "loaded": False}


@_ON_THE_COMPUTER
@pytest.mark.asyncio
async def test_a_work_started_as_another_ends_keeps_the_dialog(
    driver: Driver, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Such as a Save by the app's code while Open puts a study in the views."""
    monkeypatch.setattr("composeui.core._filework._SHOWN_AFTER", 0)
    view = _started()
    works = view._file_work  # noqa: SLF001 (as Save and Open do)
    first, second = threading.Event(), threading.Event()
    shown: list[bool] = []

    def wait_for(event: threading.Event) -> Callable[[Callable[[], None]], None]:
        def work(_check: Callable[[], None]) -> None:
            assert event.wait(30)

        return work

    def end_second(_error: BaseException | None, close: Callable[[], None]) -> None:
        close()
        shown.append(view.file_progress.is_visible)

    def end_first(_error: BaseException | None, close: Callable[[], None]) -> None:
        works.run(view, "Saving", wait_for(second), end_second, ends_canceled=False)
        close()
        shown.append(view.file_progress.is_visible)

    async with driver.open(view):
        async with driver.by_code():
            works.run(view, "Opening", wait_for(first), end_first, ends_canceled=False)
            first.set()
        await driver.wait_until(lambda: len(shown) == 1)
        async with driver.by_code():
            second.set()
        await driver.wait_until(lambda: len(shown) == 2)

    assert shown == [True, False]


def test_the_app_s_end_waits_for_the_file_being_saved(tmp_path: Path) -> None:
    jobs = _NoteMainView().jobs
    path = tmp_path / "mine.note"
    release = threading.Event()

    def write() -> None:
        assert release.wait(30)
        path.write_text("whole")

    jobs._work_apart(write)  # noqa: SLF001 (as `FileWork` does)
    threading.Timer(0.2, release.set).start()
    jobs._close()  # noqa: SLF001 (as a toolkit's app ends)

    assert path.read_text() == "whole"


@_ON_THE_COMPUTER
@pytest.mark.asyncio
async def test_a_save_without_a_thread_left_raises_and_the_next_one_works(
    driver: Driver, path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    view = _started(path)
    model = _SamplesModel()
    released: list[bool] = []
    monkeypatch.setattr(
        "composeui.core.model._CopiedByApp.release", lambda _copy: released.append(True)
    )

    def refuse(_thread: threading.Thread) -> None:
        msg = "can't start new thread"
        raise RuntimeError(msg)

    async with driver.open(view):
        async with driver.by_code():
            view.note.text = "typed"
            with monkeypatch.context() as patched:
                patched.setattr(threading.Thread, "start", refuse)
                with pytest.raises(RuntimeError, match="new thread"):
                    view.file_menu.save.triggered.emit()
                with pytest.raises(RuntimeError, match="new thread"):
                    view.file_menu._save_study(view, model, path)  # noqa: SLF001 (as Save does)
            assert not view.jobs.has_workers
            assert released == [True]  # e.g. a database's connection
            view.file_menu.save.triggered.emit()
        await driver.wait_until(lambda: not view.has_unsaved_changes())
        assert _note_in(path) == "typed"


class _SamplesModel(Model):
    """Data of the app's own, which it writes and reads apart from the main thread."""

    data_name = "samples.txt"

    def __init__(self) -> None:
        self.samples = "saved"
        #: the thread of each step
        self.threads: dict[str, threading.Thread] = {}
        self.changes = 0

    @property
    @override
    def data_version(self) -> int:
        return self.changes

    def set_samples(self, samples: str) -> None:
        self.samples = samples
        self.changes += 1

    @override
    def data_writer(self) -> Callable[[Path], None]:
        self.threads["copy"] = threading.current_thread()
        samples = self.samples

        def write(path: Path) -> None:
            self.threads["write"] = threading.current_thread()
            path.write_text(samples)

        return write

    @override
    def data_reader(self, path: Path) -> Callable[[], None]:
        self.threads["read"] = threading.current_thread()
        samples = path.read_text()
        if samples == "refused":
            msg = "its samples are refused"
            raise InvalidStateError(msg)

        def replace() -> None:
            self.threads["replace"] = threading.current_thread()
            self.set_samples(samples)

        return replace


@_ON_THE_COMPUTER
@pytest.mark.asyncio
async def test_an_app_s_own_data_is_written_and_read_apart_if_it_says_how(
    driver: Driver, tmp_path: Path
) -> None:
    app = ModelApplication(build_main_view=_NoteMainView, build_model=_SamplesModel)
    view, model = app.main_view, app.model
    path = tmp_path / "mine.note"
    view.state_filepath = path
    view._mark_saved()  # noqa: SLF001 (as the app's start does)
    main = threading.current_thread()
    async with driver.open(view):
        async with driver.by_code():
            model.set_samples("measured")
            view.file_menu.save.triggered.emit()
        await driver.wait_until(lambda: not view.has_unsaved_changes())
        async with driver.by_code():
            model.set_samples("changed")
            view._mark_saved()  # noqa: SLF001 (opened without a question)
            # as an Open that the user agreed to just before
            view.file_menu._open_study(view, model, path)  # noqa: SLF001
        await driver.wait_until(lambda: model.samples == "measured")

    is_main = {step: thread is main for step, thread in model.threads.items()}
    assert is_main == {"copy": True, "write": False, "read": False, "replace": True}


def test_an_app_s_own_data_goes_through_the_same_code_without_a_window(tmp_path: Path) -> None:
    """As in a script or on the web, where a request does the work."""
    view, model = _NoteMainView(), _SamplesModel()
    model.set_samples("measured")
    save_study(view, model, tmp_path / "mine.note")
    model.set_samples("changed")

    open_study(view, model, tmp_path / "mine.note")

    assert model.samples == "measured"
    model.set_samples("refused")
    save_study(view, model, tmp_path / "refused.note")
    model.set_samples("kept")
    with pytest.raises(InvalidStateError, match="its samples are refused"):
        open_study(view, model, tmp_path / "refused.note")
    assert model.samples == "kept"


class _FullDiskModel(Model):
    """A model whose data the main thread copies, once the disk is full."""

    data_name = "samples.txt"

    @override
    def save_data(self, path: Path) -> None:
        msg = "No space left on device"
        raise OSError(msg)


def test_a_save_that_can_t_copy_the_data_is_told_and_leaves_the_file(path: Path) -> None:
    view, before = _started(), path.read_bytes()
    view.state_filepath = path
    view.note.text = "typed"

    view.file_menu._save_study(view, _FullDiskModel(), path)  # noqa: SLF001 (as Save does)

    assert view.notification.message == "Can't save to mine.note: No space left on device."
    assert path.read_bytes() == before
    assert view.has_unsaved_changes()


class _NamedModel(Model):
    """A field beside the samples, which `save_data` and `open_data` alone know."""

    samples: str
    name = "tank"

    @override
    def save_data(self, path: Path) -> None:
        path.write_text(json.dumps([self.samples, self.name]))

    @override
    def open_data(self, path: Path) -> None:
        self.samples, self.name = json.loads(path.read_text())


class _NamedSamplesModel(_NamedModel, _SamplesModel):
    """The field added above the samples."""


class _SamplesNamedModel(_SamplesModel, _NamedModel):
    """The field added below them: their `data_writer` comes first, and doesn't know it."""


@pytest.mark.parametrize("model_type", [_NamedSamplesModel, _SamplesNamedModel])
def test_save_data_and_open_data_win_over_a_writer_and_a_reader_that_don_t_know_them(
    tmp_path: Path, model_type: type[_NamedSamplesModel | _SamplesNamedModel]
) -> None:
    app = ModelApplication(build_main_view=_NoteMainView, build_model=model_type)
    view, model = app.main_view, app.model
    path = tmp_path / "mine.note"
    model.samples, model.name = "measured", "pump"

    view.file_menu._save_study(view, model, path)  # noqa: SLF001 (as Save does)
    model.samples, model.name = "", ""
    view.file_menu._open_study(view, model, path)  # noqa: SLF001 (as Open does)

    assert (model.samples, model.name) == ("measured", "pump")
    assert isinstance(model, _SamplesModel)
    assert model.threads == {}


class _NoteModel(Model):
    """A model that adds a note to the file of the class above, whichever way that one writes."""

    data_name = "samples.txt"
    note = ""

    @override
    def save_data(self, path: Path) -> None:
        super().save_data(path)
        with path.open("a") as file:
            file.write(f"|{self.note}")

    @override
    def open_data(self, path: Path) -> None:
        super().open_data(path)
        self.note = path.read_text().rpartition("|")[2]


class _NotedSamplesModel(_NoteModel, _SamplesModel):
    pass


@pytest.mark.parametrize("model_type", [_NoteModel, _NotedSamplesModel])
def test_a_class_that_adds_to_the_file_calls_the_method_above(
    path: Path, model_type: type[_NoteModel]
) -> None:
    model, opened = model_type(), model_type()
    model.note = "kept"
    save_study(_started(), model, path)

    open_study(_started(), opened, path)

    assert opened.note == "kept"
    if isinstance(opened, _SamplesModel):
        assert opened.samples == "saved|kept"


class _FirstModel(Model):
    """A model written before `data_writer`, whose file has another format."""

    data_name = "samples.txt"
    samples = "saved"

    @override
    def save_data(self, path: Path) -> None:
        path.write_text(json.dumps([self.samples]))

    @override
    def open_data(self, path: Path) -> None:
        (self.samples,) = json.loads(path.read_text())


class _MovedModel(_FirstModel):
    """It then writes and reads its data apart, in a new format."""

    @override
    def data_writer(self) -> Callable[[Path], None]:
        samples = self.samples

        def write(path: Path) -> None:
            path.write_text(samples)

        return write

    @override
    def data_reader(self, path: Path) -> Callable[[], None]:
        samples = path.read_text()
        return lambda: setattr(self, "samples", samples)


def test_the_web_writes_the_data_with_the_writer_whose_reader_opens_it(tmp_path: Path) -> None:
    """It saves without a thread, as a script does: not with the `save_data` of the base."""
    view, model = _NoteMainView(), _MovedModel()
    model.samples = "measured"

    save_study(view, model, tmp_path / "mine.note")
    model.samples = ""
    open_study(view, model, tmp_path / "mine.note")

    assert model.samples == "measured"


@pytest.mark.parametrize("apart", [False, True])
def test_a_study_whose_own_data_is_damaged_is_refused_as_one(
    tmp_path: Path, *, apart: bool
) -> None:
    """Data that is an archive too, such as NumPy's `.npz`, raises its own errors."""

    def refuse(*_args: object) -> None:
        raise zipfile.BadZipFile

    model = _SamplesModel()
    view = _started()
    save_study(view, model, tmp_path / "mine.note")
    model.set_samples("kept")
    model_type: type[Any] = type(
        "Damaged", (_SamplesModel,), {"data_reader" if apart else "open_data": refuse}
    )
    damaged = model_type()

    with pytest.raises(InvalidStateError, match=r"isn't a valid \.note file"):
        open_study(view, damaged, tmp_path / "mine.note")
