"""Tests for ``--reload`` on the desktop: the app runs the changed code, or runs again."""

from __future__ import annotations

import importlib.util
import logging
import os
import platform
import py_compile
import subprocess
import sys
import textwrap
import time
import types
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, cast

import attrs
import pytest
from typing_extensions import override

import composeui as composeui_package
from composeui.core import reload as reload_module
from composeui.core.application import _add_reference_to_signals
from composeui.core.reload import (
    RELOADED_VARIABLE,
    acknowledge_changes,
    can_reload_in_place,
    has_change_events,
    load_reloaded_state,
    program_command,
    rerun_program,
    run_reloading,
    save_reloaded_state,
    start_following,
    take_changes,
    watch_changes,
)
from composeui.core.study import open_study
from composeui.core.view import (
    Axis,
    ChartRegion,
    ChartView,
    CheckListView,
    CircleShape,
    ConsoleView,
    DragMode,
    DrawingView,
    FileUploadView,
    LogType,
    MainView,
    ProgressBarView,
    SliderView,
    TabView,
    UploadedFile,
    child,
    define_view,
)
from tests.tabs import DetailsTab, HistoryTab, PipeTabs

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from composeui.core.view import Shape

#: seconds a test waits for a child process before failing
_TIMEOUT = 30.0


def _wait_for(condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + _TIMEOUT
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.05)


def _temp_env(tmp_path: Path) -> dict[str, str]:
    """Get the environment that puts a child's temporary files in `tmp_path`, hidden there.

    So `_follows` finds the supervisor's directory, which it shares with its app.
    """
    temp = tmp_path / ".temp"
    temp.mkdir(exist_ok=True)
    # what `tempfile.gettempdir` reads, on POSIX and on Windows
    return {"TMPDIR": str(temp), "TEMP": str(temp), "TMP": str(temp)}


def _follows(tmp_path: Path) -> bool:
    """Tell whether the app of a supervisor run with `_temp_env` looks for changes.

    Before, a change starts a new app at once: the state that the app has set is lost.
    """
    return any((tmp_path / ".temp").rglob("composeui-reload-*/following"))


#: the start of an app's script, which its supervisor runs too: the supervisor waits for the
#: app to take a change longer than the test waits. Its default wait can end before a slow
#: runner starts the app's loop, or ends a stall of it: the app would run again in a new process
_SUPERVISOR_WAITS_LONGER = textwrap.dedent(
    f"""
    import composeui.core.reload as _reload
    _reload._RELOAD_TIMEOUT = {2 * _TIMEOUT}
    """
)


def _no_change() -> Iterator[set[Path]]:
    """Yield no change, as the supervisor waits for its app to exit; fail if it doesn't."""
    deadline = time.monotonic() + _TIMEOUT
    while True:
        assert time.monotonic() < deadline, "timed out"
        yield set()


def _stop(program: subprocess.Popen[bytes]) -> None:
    """Stop a supervisor that's still running, e.g. as a test failed, and so its app."""
    if program.poll() is None:
        program.terminate()  # not killed: then its app would go on
        try:
            program.wait(timeout=_TIMEOUT)
        except subprocess.TimeoutExpired:
            program.kill()


def _text(path: Path) -> str:
    return path.read_text() if path.exists() else ""


def _lines(log: Path) -> int:
    return len(log.read_text().splitlines()) if log.exists() else 0


def test_the_app_runs_the_changed_code_or_again_in_a_new_process_or_after_a_failure(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)  # the directory watched
    log = tmp_path / "runs.log"
    mode = tmp_path / "mode"
    mode.write_text("ack")
    # each run logs its start, then exits with the code `mode` holds, or else follows the
    # changes as an app does: it takes them and runs the changed code itself ("ack"), or exits
    # longer than the test waits: a slow runner can stall the app after the default wait
    monkeypatch.setattr("composeui.core.reload._RELOAD_TIMEOUT", 2 * _TIMEOUT)
    program = textwrap.dedent(
        f"""
        import os, pathlib, sys, time
        log = pathlib.Path({str(log)!r})
        mode = pathlib.Path({str(mode)!r})
        # first, as an app's start, which only one app makes: a change from the start the
        # test waits for is taken
        pathlib.Path(os.environ["COMPOSEUI_RELOADED"], "following").touch(exist_ok=False)
        with log.open("a") as file:
            file.write("start\\n")
        if mode.read_text() not in ("ack", "exit"):
            sys.exit(int(mode.read_text()))
        changes = pathlib.Path(os.environ["COMPOSEUI_RELOADED"], "changes")
        taken = changes.with_name("taken")
        while True:
            if changes.exists():
                if mode.read_text() != "ack":
                    sys.exit(0)
                changes.replace(taken)
                with log.open("a") as file:
                    file.write("reloaded\\n")
                taken.unlink()
            time.sleep(0.05)
        """
    )
    changed = {tmp_path / "app.py"}

    def runs() -> list[str]:
        return log.read_text().splitlines() if log.exists() else []

    def changes() -> Iterator[set[Path]]:
        _wait_for(lambda: runs() == ["start"])
        yield set()  # nothing changed: the app keeps running
        yield changed
        _wait_for(lambda: runs() == ["start", "reloaded"])  # the same app runs on
        mode.write_text("exit")
        yield changed
        _wait_for(lambda: runs().count("start") == 2)  # a new app, as the app exited
        mode.write_text("1")
        yield changed
        deadline = time.monotonic() + _TIMEOUT
        while "waiting for a change" not in caplog.text:  # the failed app isn't run again
            assert time.monotonic() < deadline, "timed out"
            yield set()
        assert runs().count("start") == 3
        mode.write_text("0")
        yield changed
        yield from _no_change()  # until the app exits by itself, without an error

    with caplog.at_level(logging.INFO, logger="COMPOSEUI"):
        assert run_reloading([sys.executable, "-c", program], changes()) == 0
    assert runs() == ["start", "reloaded", "start", "start", "start"]


@pytest.mark.parametrize(
    ("release", "directory", "has_events"),
    [
        ("6.18.54.1-microsoft-standard-WSL2", "/home/user/app", True),
        ("6.18.54.1-microsoft-standard-WSL2", "/mnt/c/Users/user/app", False),  # Windows'
        ("6.8.0-45-generic", "/mnt/data/app", True),  # not WSL: a Linux disk's mount
    ],
)
# a path resolves to a Windows one there, e.g. C:\mnt\c\...: not WSL's /mnt/c/...
@pytest.mark.skipif(sys.platform == "win32", reason="WSL's paths are Linux paths")
def test_only_a_windows_drive_s_files_under_wsl_are_polled(
    release: str, directory: str, has_events: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    uname = platform.uname()
    monkeypatch.setattr("platform.uname", lambda: uname._replace(system="Linux", release=release))

    assert has_change_events(Path(directory)) is has_events


@define_view
class _WordsMainView(MainView):
    count: str = "many"


@define_view
class _CountMainView(MainView):
    """`_WordsMainView` changed: its saved state no longer fits."""

    count: int = 0


def test_a_state_that_no_longer_fits_is_dropped_with_the_language_it_was_shown_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv(RELOADED_VARIABLE, str(tmp_path))
    previous = _WordsMainView()
    previous.set_language("fr")
    save_reloaded_state(previous, None)
    changed = _CountMainView()

    restored: list[str] = []
    changed.session_restored.connect(lambda: restored.append("restored"))

    load_reloaded_state(changed, None)

    assert "is dropped" in caplog.text
    assert changed.language == "en"  # as the app starts
    assert changed.count == 0
    assert restored == []  # the session starts anew: nothing of the user's is back


@define_view
class _UnbuildableInitialView(MainView):
    @override
    def build_initial_view(self) -> MainView:
        msg = "the app can't build its initial view"
        raise TypeError(msg)


def test_a_reload_that_cannot_build_its_initial_view_restores_the_language(
    tmp_path: Path,
) -> None:
    previous = _UnbuildableInitialView()
    previous.set_language("fr")
    save_reloaded_state(previous, None, tmp_path, code_edits=False)
    reloaded = _UnbuildableInitialView()

    with pytest.raises(TypeError, match="the app can't build its initial view"):
        load_reloaded_state(reloaded, None, tmp_path)

    assert reloaded.language == "en"


def test_a_reload_save_keeps_the_snapshot_if_the_initial_view_cannot_be_built(
    tmp_path: Path,
) -> None:
    previous = MainView(is_enabled=False)
    save_reloaded_state(previous, None, tmp_path)

    with pytest.raises(TypeError, match="the app can't build its initial view"):
        save_reloaded_state(_UnbuildableInitialView(), None, tmp_path)

    reloaded = MainView()
    load_reloaded_state(reloaded, None, tmp_path)

    assert not reloaded.is_enabled


@define_view
class _SizesMainView(MainView):
    sizes: list[float] = attrs.Factory(list)


@define_view
class _GridMainView(MainView):
    """`_SizesMainView` after an edit of the type of `sizes` in its code."""

    sizes: list[list[float]] = attrs.Factory(list)


def test_a_reload_keeps_a_value_that_only_the_edited_code_takes(tmp_path: Path) -> None:
    previous = _SizesMainView()
    previous.sizes = cast("Any", [[1.0]])
    save_reloaded_state(previous, None, tmp_path)
    edited = _GridMainView()
    load_reloaded_state(edited, None, tmp_path)
    assert edited.sizes == [[1.0]]


def test_a_session_that_the_same_code_could_not_open_again_isn_t_put_away(tmp_path: Path) -> None:
    previous = _SizesMainView()
    previous.sizes = cast("Any", [[1.0]])
    with pytest.raises(TypeError, match=r"^sizes can't be saved: "):
        save_reloaded_state(previous, None, tmp_path, code_edits=False)


@define_view
class _DrawnMainView(MainView):
    edited: DrawingView = child(DrawingView, shapes=[CircleShape((0, 0), 1)])
    kept: DrawingView = child(DrawingView, shapes=[CircleShape((0, 0), 1)])


@define_view
class _DrawnEditedMainView(MainView):
    """`_DrawnMainView` after an edit of the shapes of `edited` in its code."""

    edited: DrawingView = child(DrawingView, shapes=[CircleShape((0, 0), 2)])
    kept: DrawingView = child(DrawingView, shapes=[CircleShape((0, 0), 1)])


def _saved_with_a_changed_drawing(directory: Path) -> None:
    """Save a `_DrawnMainView` whose `kept` the user changed."""
    previous = _DrawnMainView()
    previous.kept.shapes = [CircleShape((0, 0), 9)]
    save_reloaded_state(previous, None, directory)


def test_a_value_edited_in_the_code_replaces_the_saved_one_before_loaded(tmp_path: Path) -> None:
    _saved_with_a_changed_drawing(tmp_path)
    reloaded = _DrawnEditedMainView()
    at_loaded: list[list[Shape]] = []
    reloaded.loaded.connect(lambda: at_loaded.append(reloaded.edited.shapes))

    load_reloaded_state(reloaded, None, tmp_path)

    assert at_loaded == [[CircleShape((0, 0), 2)]]  # so a redraw on `loaded` goes last
    assert reloaded.kept.shapes == [CircleShape((0, 0), 9)]


def test_a_view_filled_by_a_build_function_keeps_the_user_s_values(tmp_path: Path) -> None:
    def build() -> _DrawnMainView:
        main_view = _DrawnMainView()
        main_view.kept.shapes = [CircleShape((0, 0), 5)]
        return main_view

    previous = build()
    previous.kept.shapes = [CircleShape((0, 0), 9)]
    previous.status_bar.message = "Saved"  # passing: its timer doesn't outlive the process
    save_reloaded_state(previous, None, tmp_path)
    reloaded = build()

    load_reloaded_state(reloaded, None, tmp_path)

    assert reloaded.kept.shapes == [CircleShape((0, 0), 9)]
    assert reloaded.status_bar.message == ""


def test_save_after_a_reload_asks_before_it_replaces_a_file_changed_on_disk(
    tmp_path: Path,
) -> None:
    study = tmp_path / "mine.drawn"
    previous = _DrawnMainView()
    _add_reference_to_signals(previous, None)
    previous.file_view.filepath = study  # the answer a file dialog would give
    previous.file_menu.save.triggered.emit()
    save_reloaded_state(previous, None, tmp_path)
    reloaded = _DrawnMainView()
    _add_reference_to_signals(reloaded, None)
    load_reloaded_state(reloaded, None, tmp_path)
    stat = study.stat()
    os.utime(study, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))  # another app's

    reloaded.file_menu.save.triggered.emit()
    previous.file_menu.save.triggered.emit()  # e.g. kept as the changed code failed

    assert reloaded.replace_file.is_visible
    assert previous.replace_file.is_visible


def test_a_study_opened_after_a_reload_keeps_its_saved_values(tmp_path: Path) -> None:
    _saved_with_a_changed_drawing(tmp_path)
    load_reloaded_state(_DrawnEditedMainView(), None, tmp_path)
    opened = _DrawnEditedMainView()

    open_study(opened, None, tmp_path / "study")

    assert opened.edited.shapes == [CircleShape((0, 0), 1)]


def test_a_damaged_session_only_loses_what_the_study_doesn_t_hold(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(RELOADED_VARIABLE, str(tmp_path))
    previous = _CountMainView(count=7, state_filepath=Path("mine.count"))
    previous.set_language("fr")
    save_reloaded_state(previous, None)
    (tmp_path / "session.json").write_text("{")  # e.g. cut short by a crash
    reloaded = _CountMainView()

    load_reloaded_state(reloaded, None)

    assert reloaded.count == 7
    assert reloaded.state_filepath is None
    assert reloaded.language == "en"


@define_view
class _TwoTabsMainView(MainView):
    tabs: PipeTabs = child(PipeTabs)
    more: PipeTabs = child(PipeTabs)


@define_view
class _FewerTabs(TabView):
    """`PipeTabs` after the code removed its last tab."""

    details: DetailsTab = child(DetailsTab, title="Details")
    history: HistoryTab = child(HistoryTab, title="History")


@define_view
class _FewerTabsMainView(MainView):
    """`_TwoTabsMainView` after the code removed the last tab of `tabs`, and added `added`."""

    tabs: _FewerTabs = child(_FewerTabs)
    more: PipeTabs = child(PipeTabs)
    added: PipeTabs = child(PipeTabs, current_index=1)


def test_a_reload_shows_the_tabs_shown_but_one_that_the_code_removed(tmp_path: Path) -> None:
    previous = _TwoTabsMainView()
    previous.tabs.current_index = 2
    previous.more.current_index = 1
    save_reloaded_state(previous, None, tmp_path)
    reloaded = _TwoTabsMainView()
    edited = _FewerTabsMainView()

    load_reloaded_state(reloaded, None, tmp_path)
    load_reloaded_state(edited, None, tmp_path)

    assert (reloaded.tabs.current_index, reloaded.more.current_index) == (2, 1)
    assert (edited.tabs.current_index, edited.more.current_index) == (0, 1)
    assert edited.added.current_index == 1  # as the code starts it


def test_a_reload_emits_session_restored_after_loaded_once_the_session_s_fields_are_back(
    tmp_path: Path,
) -> None:
    previous = _TwoTabsMainView()
    previous.tabs.current_index = 2
    previous.state_filepath = tmp_path / "pipes.json"
    save_reloaded_state(previous, None, tmp_path)
    reloaded = _TwoTabsMainView()
    seen: list[object] = []
    reloaded.loaded.connect(lambda: seen.append("loaded"))
    reloaded.session_restored.connect(
        lambda: seen.append((reloaded.tabs.current_index, reloaded.state_filepath))
    )

    load_reloaded_state(reloaded, None, tmp_path)

    assert seen == ["loaded", (2, tmp_path / "pipes.json")]


@pytest.mark.parametrize("unsaved", [False, True])
def test_what_session_restored_sets_is_no_change_of_the_user_s(
    tmp_path: Path, unsaved: bool
) -> None:
    previous = _CountMainView()
    previous._mark_saved()  # noqa: SLF001 (as the app's start does)
    if unsaved:
        previous.count = 1
    save_reloaded_state(previous, None, tmp_path)
    reloaded = _CountMainView()
    reloaded.session_restored.connect(lambda: setattr(reloaded, "count", 5))

    load_reloaded_state(reloaded, None, tmp_path)

    assert reloaded.count == 5
    assert reloaded.has_unsaved_changes() is unsaved


def test_only_composeui_s_own_code_needs_a_new_process(tmp_path: Path) -> None:
    composeui = Path(composeui_package.__file__).parent

    assert can_reload_in_place([tmp_path / "app.py", tmp_path / "views" / "form.py"])
    assert not can_reload_in_place([tmp_path / "app.py", composeui / "core" / "view.py"])


@pytest.mark.parametrize("watcher", ["watchfiles", "polling", "polling-without-events"])
def test_a_change_of_the_program_s_code_is_seen_but_not_of_another_file(
    watcher: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if watcher == "polling":
        monkeypatch.setitem(sys.modules, "watchfiles", None)  # not installed
    else:
        pytest.importorskip("watchfiles")
    if watcher == "polling-without-events":
        # watchfiles installed, but no events reported, e.g. a Windows drive on WSL
        monkeypatch.setattr("composeui.core.reload.has_change_events", lambda _directory: False)
    project = tmp_path / "project"
    app = project / "app.py"
    hidden = project / ".venv" / "lib.py"
    # a conda environment in the project: its standard library outside a `site-packages`
    environment = project / "env"
    standard = environment / "lib" / "python3.9" / "enum.py"
    monkeypatch.setattr("sys.prefix", str(environment))
    notes = project / "notes.txt"
    for path in (app, hidden, standard, notes):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("")
    link = tmp_path / "link"
    try:
        link.symlink_to(project, target_is_directory=True)
    except OSError:  # Windows makes a link only in Developer Mode: the project itself
        link = project
    changes = watch_changes(link)  # watching from now on

    for path in (app, hidden, standard, notes):
        path.write_text("changed")
        os.utime(path, (time.time() + 10, time.time() + 10))  # a coarse clock still differs
    seen: set[Path] = set()
    deadline = time.monotonic() + _TIMEOUT
    while app not in seen:
        assert time.monotonic() < deadline, "timed out"
        seen |= next(changes)
    if watcher != "watchfiles":  # polled: a look, empty, at each step
        assert next(changes) == set()

    changes.close()

    assert seen == {app}  # its real path, not the link's


#: a Qt app logging what each main view shows. The first changes the state, the model's
#: data and the window, then waits for a change; the next closes its window
_QT_APP = _SUPERVISOR_WAITS_LONGER + textwrap.dedent(
    """
    import os, pathlib
    import attrs
    from qtpy.QtCore import QTimer
    from composeui.core.sqlitemodel import (
        DatabaseModel, SqliteDatabase, SqliteTable, per_session, table,
    )
    from composeui.core.view import IntInputView, MainView, define_view
    from composeui.qtcore.qtapplication import QtModelApplication

    VERSION = 1

    @define_view
    class CountMainView(MainView):
        count: IntInputView = attrs.Factory(IntInputView)

    class Notes(SqliteTable):
        create = "CREATE TABLE note (text TEXT NOT NULL);"

    class NotesDatabase(SqliteDatabase):
        notes = table(Notes)

    class NotesModel(DatabaseModel):
        study = per_session(NotesDatabase)

    class LoggingApplication(QtModelApplication):
        def render(self, renderer_type):
            super().render(renderer_type)
            main_view = self.main_view
            window = main_view.renderer.qt_object
            fields = (
                "COMPOSEUI_RELOADED" in os.environ,
                os.getpid(),
                VERSION,
                main_view.count.value,
                main_view.state_filepath,
                main_view.language,
                self.model.study.notes.fetch_column("SELECT text FROM note"),
                main_view.has_unsaved_changes(),
                window.objectName(),
            )
            with pathlib.Path(os.environ["RUNS_LOG"]).open("a") as log:
                log.write("|".join(map(str, fields)) + "\\n")
            if main_view.count.value is None:
                main_view.count.value = 7
                main_view.state_filepath = pathlib.Path("mine.count")
                main_view.set_language("fr")  # as from the Language menu
                with self.model.study.notes.connection() as db:
                    db.execute("INSERT INTO note VALUES ('kept')")
                window.setObjectName("kept")
            else:
                # as Exit once the user agreed to lose the changes: a close would ask
                QTimer.singleShot(0, main_view.close)

    LoggingApplication(build_main_view=CountMainView, build_model=NotesModel).run()
    with pathlib.Path(os.environ["RUNS_LOG"]).open("a") as log:
        log.write("after run\\n")  # never, as the program ends at `run`
    """
)


def test_a_qt_app_with_reload_shows_the_changed_code_in_its_window_as_it_was_left(
    tmp_path: Path,
) -> None:
    pytest.importorskip("qtpy.QtWidgets")
    log = tmp_path / "runs.log"
    output = tmp_path / "output.log"
    script = tmp_path / "app.py"
    code = _QT_APP
    script.write_text(code)
    with output.open("w") as out:
        program = subprocess.Popen(  # noqa: S603 (a command the code builds, no user input)
            [sys.executable, str(script), "--reload"],
            cwd=tmp_path,
            env={
                **os.environ,
                **_temp_env(tmp_path),
                "QT_QPA_PLATFORM": "offscreen",
                "RUNS_LOG": str(log),
            },
            stdout=out,
            stderr=subprocess.STDOUT,
        )
        try:
            _wait_for(lambda: _lines(log) == 1 and _follows(tmp_path))
            script.write_text(code.replace("VERSION = 1", "VERSION = ("))  # a syntax error
            _wait_for(lambda: "The changed code fails" in output.read_text())
            script.write_text(code.replace("VERSION = 1", "VERSION = 2"))
            assert program.wait(timeout=_TIMEOUT) == 0
        finally:
            _stop(program)

    first, second = (line.split("|") for line in log.read_text().splitlines())
    # shown by the child alone, which didn't supervise a child of its own
    assert first == ["True", second[1], "1", "None", "None", "en", "[]", "False", ""]
    # the same process and window, after the code that failed; the state and the model's
    # data the first code left, the user's study, not the scratch one saved, and the
    # language picked; the changes still unsaved
    assert second[2:] == ["2", "7", "mine.count", "fr", "['kept']", "True", "kept"]


def test_a_qt_app_saves_its_state_and_exits_for_a_new_process_when_composeui_changed(
    tmp_path: Path,
) -> None:
    pytest.importorskip("qtpy.QtWidgets")
    log = tmp_path / "runs.log"
    script = tmp_path / "app.py"
    script.write_text(_QT_APP)
    state = tmp_path / "state"
    state.mkdir()
    # as the supervisor runs it
    env = {
        **os.environ,
        "QT_QPA_PLATFORM": "offscreen",
        "RUNS_LOG": str(log),
        "COMPOSEUI_RELOADED": str(state),
    }
    first = subprocess.Popen([sys.executable, str(script)], cwd=tmp_path, env=env)  # noqa: S603 (a command the code builds, no user input)
    try:
        _wait_for(lambda: _lines(log) == 1)
        view_module = Path(composeui_package.__file__).parent / "core" / "view.py"
        (state / "changes").write_text(f"{view_module}\n")
        assert first.wait(timeout=_TIMEOUT) == 0
    finally:
        first.kill()
    # taken, but not run in place: never acknowledged
    assert (state / "taken").exists()
    # as the supervisor cleans up, and before the next app starts
    (state / "taken").unlink()
    (state / "following").unlink()

    # the supervisor runs it again
    subprocess.run(  # noqa: S603
        [sys.executable, str(script)], cwd=tmp_path, env=env, timeout=_TIMEOUT, check=True
    )

    before, after = (line.split("|") for line in log.read_text().splitlines())
    assert after[1] != before[1]  # a new process
    assert after[3:-1] == ["7", "mine.count", "fr", "['kept']", "True"]


#: a Qt app logging each render and model's close, with its code's version, its process and
#: whether a supervisor runs it. Version 1 opens a modal dialog, which stays open until the
#: reload has taken a change (the supervisor's `taken` file exists): the change waits in the
#: dialog's event loop. Version 2 fails to set up its model, and version 3 closes its window
#: once shown
_LIFECYCLE_APP = _SUPERVISOR_WAITS_LONGER + textwrap.dedent(
    """
    import os, pathlib
    from qtpy.QtCore import QTimer
    from qtpy.QtWidgets import QApplication, QMessageBox
    from composeui.core.model import Model
    from composeui.core.view import MainView
    from composeui.qtcore.qtapplication import QtModelApplication

    VERSION = 1

    def log(event):
        supervised = "COMPOSEUI_RELOADED" in os.environ
        with pathlib.Path(os.environ["RUNS_LOG"]).open("a") as file:
            file.write(f"{event}|{VERSION}|{os.getpid()}|{supervised}\\n")

    class LoggedModel(Model):
        def close(self):
            log("close")

    def ask():
        log("dialog")
        box = QMessageBox()
        taken = pathlib.Path(os.environ["COMPOSEUI_RELOADED"]) / "taken"
        poll = QTimer(box)

        def close_once_taken():
            # the reload runs on this thread: taken and not yet run, the change waits
            if taken.exists():
                poll.stop()
                log("change taken")
                box.accept()

        poll.timeout.connect(close_once_taken)
        poll.start(20)
        box.exec()  # as a callback's file dialog: its own event loop
        log("dialog closed")

    def setup(main_view, model):
        if VERSION == 2:
            raise RuntimeError("can't set up the model")

    class LoggingApplication(QtModelApplication):
        def render(self, renderer_type):
            super().render(renderer_type)
            log("render")
            if VERSION == 1:
                QTimer.singleShot(0, ask)
            if VERSION == 3:
                QTimer.singleShot(0, QApplication.quit)

    LoggingApplication(build_main_view=MainView, build_model=LoggedModel, setup_model=setup).run()
    """
)


def test_a_qt_app_with_reload_closes_every_model_it_built(tmp_path: Path) -> None:
    pytest.importorskip("qtpy.QtWidgets")
    log = tmp_path / "runs.log"
    script = tmp_path / "app.py"
    script.write_text(_LIFECYCLE_APP)
    program = subprocess.Popen(  # noqa: S603 (a command the code builds, no user input)
        [sys.executable, str(script), "--reload"],
        cwd=tmp_path,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "RUNS_LOG": str(log)},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        _wait_for(lambda: "dialog|1" in _text(log))
        script.write_text(_LIFECYCLE_APP.replace("VERSION = 1", "VERSION = 2"))
        _wait_for(lambda: "close|2" in _text(log))
        # the same size, likely within the second the previous code was compiled
        script.write_text(_LIFECYCLE_APP.replace("VERSION = 1", "VERSION = 3"))
        assert program.wait(timeout=_TIMEOUT) == 0
    finally:
        _stop(program)

    events = [line.split("|") for line in log.read_text().splitlines()]
    supervisor, app = events[0][2], events[1][2]
    # on Windows, a virtual environment's python.exe is a launcher, which runs the
    # supervisor as its child: `program` is the launcher
    if sys.platform != "win32":
        assert supervisor == str(program.pid)
    assert supervisor != app
    assert events == [
        ["close", "1", supervisor, "False"],  # the supervisor's, never shown
        ["render", "1", app, "True"],
        ["dialog", "1", app, "True"],
        ["change taken", "1", app, "True"],  # in the dialog's event loop
        ["dialog closed", "1", app, "True"],  # the reload waited for it
        ["close", "2", app, "True"],  # its setup failed: the window keeps version 1
        ["render", "3", app, "True"],
        ["close", "1", app, "True"],  # replaced
        ["close", "3", app, "True"],  # the window closed
    ]


def test_a_qt_app_without_reload_closes_its_model_once_its_window_is_closed(
    tmp_path: Path,
) -> None:
    pytest.importorskip("qtpy.QtWidgets")
    log = tmp_path / "runs.log"
    script = tmp_path / "app.py"
    script.write_text(_LIFECYCLE_APP.replace("VERSION = 1", "VERSION = 3"))
    subprocess.run(  # noqa: S603 (a command the code builds, no user input)
        [sys.executable, str(script)],
        cwd=tmp_path,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "RUNS_LOG": str(log)},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=_TIMEOUT,
        check=True,
    )

    events = [line.split("|")[:2] for line in log.read_text().splitlines()]
    assert events == [["render", "3"], ["close", "3"]]  # one process, shown then closed


#: a Qt app logging each render and model's close, with its code's version and its process.
#: It has a model unless `WITHOUT_MODEL` is set. Its render fails once while the file
#: `FAIL_RENDER` names exists; version 2 closes its window once shown
_FAILING_RENDER_APP = _SUPERVISOR_WAITS_LONGER + textwrap.dedent(
    """
    import os, pathlib
    from qtpy.QtCore import QTimer
    from qtpy.QtWidgets import QApplication
    from composeui.core.model import Model
    from composeui.core.view import MainView
    from composeui.qtcore.qtapplication import QtApplication, QtModelApplication

    WITH_MODEL = "WITHOUT_MODEL" not in os.environ
    BASE = QtModelApplication if WITH_MODEL else QtApplication

    VERSION = 1

    def log(event):
        with pathlib.Path(os.environ["RUNS_LOG"]).open("a") as file:
            file.write(f"{event}|{VERSION}|{os.getpid()}\\n")

    class LoggedModel(Model):
        def close(self):
            log("close")

    class LoggingApplication(BASE):
        def render(self, renderer_type):
            failing = pathlib.Path(os.environ["FAIL_RENDER"])
            if failing.exists():
                failing.unlink()
                raise RuntimeError("can't show")
            super().render(renderer_type)
            log("render")
            if VERSION == 2:
                QTimer.singleShot(0, QApplication.quit)

    options = {"build_model": LoggedModel} if WITH_MODEL else {}
    LoggingApplication(build_main_view=MainView, **options).run()
    """
)


#: a Qt app with a widget of its own, whose module only the view names. It logs each render and
#: model's close, with the widget's version and the process; version 2 closes the window
_OWN_WIDGET_APP = _SUPERVISOR_WAITS_LONGER + textwrap.dedent(
    """
    import os, pathlib, sys, threading
    from qtpy.QtCore import QTimer
    from qtpy.QtWidgets import QApplication
    import composeui as cui
    from composeui.core.model import Model
    from composeui.qtcore.qtapplication import QtApplication, QtModelApplication

    WITH_MODEL = "WITHOUT_MODEL" not in os.environ
    BASE = QtModelApplication if WITH_MODEL else QtApplication

    # one for each run of this program in the process: a job of the previous run can log while
    # the next one renders, and on Windows two files open to append write over each other
    LOG_LOCK = sys.__dict__.setdefault("runs_log_lock", threading.Lock())

    def log(event):
        version = getattr(sys.modules.get("own_dial"), "VERSION", 0)
        with LOG_LOCK, pathlib.Path(os.environ["RUNS_LOG"]).open("a") as file:
            file.write(f"{event}|{version}|{os.getpid()}\\n")

    class LoggedModel(Model):
        def close(self):
            log("close")

    @cui.define_view(renderer_key="own.dial", qt="own_dial:QtDial")
    class DialView(cui.View):
        pass

    @cui.define_view(renderer_key="own.lost", qt="own_missing:QtLost")
    class LostView(cui.View):
        pass

    @cui.define_view
    class LostTabs(cui.TabView):
        shown: cui.LabelView = cui.child(cui.LabelView)
        lost: LostView = cui.child(LostView)

    @cui.define_view
    class DialMainView(cui.MainView):
        dial: DialView = cui.child(DialView)
        # on a tab never opened: its library isn't installed, which stops no reload
        tabs: LostTabs = cui.child(LostTabs)

    class LoggingApplication(BASE):
        def render(self, renderer_type):
            super().render(renderer_type)
            log("render")
            if sys.modules["own_dial"].VERSION == 2:
                QTimer.singleShot(0, QApplication.quit)

    def work(job):
        job.sleep(60)
        log("job over")

    def setup(main_view, model):
        main_view.jobs.start(work)

    options = {"build_model": LoggedModel, "setup_model": setup} if WITH_MODEL else {}
    LoggingApplication(build_main_view=DialMainView, **options).run()
    """
)
_OWN_WIDGET = """
from qtpy.QtWidgets import QDial
from composeui.qtcore.qtrenderer import QtWidgetRenderer

VERSION = 1

class QtDial(QtWidgetRenderer):
    def render(self):
        if self._rendered_object is None:
            self._rendered_object = QDial()
            self.refresh()
"""


@pytest.mark.parametrize("with_model", [True, False])
def test_a_qt_app_whose_own_widget_can_t_be_imported_keeps_its_window(
    with_model: bool, tmp_path: Path
) -> None:
    """As for an error in the program itself, though only the view names the widget's module."""
    pytest.importorskip("qtpy.QtWidgets")
    log = tmp_path / "runs.log"
    widget = tmp_path / "own_dial.py"
    widget.write_text(_OWN_WIDGET)
    script = tmp_path / "app.py"
    script.write_text(_OWN_WIDGET_APP)
    output = tmp_path / "output.txt"
    with output.open("wb") as file:
        program = subprocess.Popen(  # noqa: S603 (a command the code builds, no user input)
            [sys.executable, str(script), "--reload"],
            cwd=tmp_path,
            env={
                **os.environ,
                **_temp_env(tmp_path),
                "QT_QPA_PLATFORM": "offscreen",
                "RUNS_LOG": str(log),
                **({} if with_model else {"WITHOUT_MODEL": "1"}),
            },
            stdout=file,
            stderr=subprocess.STDOUT,
        )
    try:
        _wait_for(lambda: "render|1" in _text(log) and _follows(tmp_path))
        widget.write_text(_OWN_WIDGET.replace("VERSION = 1", "VERSION = ("))  # a syntax error
        _wait_for(lambda: "The changed code fails" in output.read_text(errors="replace"))
        widget.write_text(_OWN_WIDGET.replace("VERSION = 1", "VERSION = 2"))
        assert program.wait(timeout=_TIMEOUT) == 0
    finally:
        _stop(program)
        # pytest shows it when the test fails
        sys.stdout.write(f"{_text(log)}\n{output.read_text(errors='replace')}")

    events = [line.split("|") for line in log.read_text().splitlines()]
    (window,) = {pid for event, _, pid in events if event == "render"}  # one process
    assert [version for event, version, _ in events if event == "render"] == ["1", "2"]
    ended = [event for event, _, pid in events if event != "render" and pid == window]
    # the code that failed, whose model closes after its job
    assert ended[:2] == (["job over", "close"] if with_model else [])
    # then the code replaced and the window closed
    assert ended.count("close") == (3 if with_model else 0)


@pytest.mark.parametrize("with_model", [True, False])
def test_a_qt_app_whose_changed_code_can_t_show_runs_it_again_in_a_new_process(
    with_model: bool,
    tmp_path: Path,
) -> None:
    pytest.importorskip("qtpy.QtWidgets")
    log = tmp_path / "runs.log"
    failing = tmp_path / "fail-render"
    script = tmp_path / "app.py"
    script.write_text(_FAILING_RENDER_APP)
    output = tmp_path / "output.txt"
    with output.open("wb") as file:
        program = subprocess.Popen(  # noqa: S603 (a command the code builds, no user input)
            [sys.executable, str(script), "--reload"],
            cwd=tmp_path,
            env={
                **os.environ,
                **_temp_env(tmp_path),
                "QT_QPA_PLATFORM": "offscreen",
                "RUNS_LOG": str(log),
                "FAIL_RENDER": str(failing),
                **({} if with_model else {"WITHOUT_MODEL": "1"}),
            },
            stdout=file,
            stderr=subprocess.STDOUT,
        )
    try:
        _wait_for(lambda: "render|1" in _text(log) and _follows(tmp_path))
        failing.touch()
        script.write_text(_FAILING_RENDER_APP.replace("VERSION = 1", "VERSION = 2"))
        assert program.wait(timeout=_TIMEOUT) == 0
    finally:
        _stop(program)
        # pytest shows it when the test fails, e.g. why no new process came
        sys.stdout.write(f"{_text(log)}\n{output.read_text(errors='replace')}")

    events = [line.split("|") for line in log.read_text().splitlines()]
    (first,) = {pid for event, version, pid in events if event == "render" and version == "1"}
    (second,) = {pid for event, version, pid in events if event == "render" and version == "2"}
    assert second != first  # a new process
    supervisor = events[0][2]
    # on Windows, `program` is the launcher of the virtual environment's python.exe (see
    # `test_a_qt_app_with_reload_closes_every_model_it_built`)
    if with_model and sys.platform != "win32":
        assert supervisor == str(program.pid)
    expected = [
        ["close", "1", supervisor],  # the supervisor's, never shown
        ["render", "1", first],
        ["close", "2", first],  # the changed code's, which failed to show
        ["close", "1", first],  # the window's, as its app exited
        ["render", "2", second],  # shown in the new process
        ["close", "2", second],
    ]
    assert events == [event for event in expected if with_model or event[0] != "close"]


#: a Qt app without a model logging each render, with its code's version and its process.
#: Version 2 closes its window once shown
_NO_MODEL_APP = _SUPERVISOR_WAITS_LONGER + textwrap.dedent(
    """
    import os, pathlib
    from qtpy.QtCore import QTimer
    from qtpy.QtWidgets import QApplication
    from composeui.core.qtstyle import QtStyle
    from composeui.core.theme import Palette, Theme
    from composeui.core.view import MainView
    from composeui.qtcore.qtapplication import QtApplication

    VERSION = 1
    COLOR = None
    STYLESHEET = None

    class LoggingApplication(QtApplication):
        def render(self, renderer_type):
            super().render(renderer_type)
            color = QApplication.palette().window().color().name()
            with pathlib.Path(os.environ["RUNS_LOG"]).open("a") as file:
                file.write(f"render|{VERSION}|{os.getpid()}|{color}\\n")
            if VERSION == 2:
                QTimer.singleShot(0, QApplication.quit)

    theme = None if COLOR is None else Theme(light=Palette(base_200=COLOR))
    style = None if STYLESHEET is None else QtStyle(folder=".", stylesheets=[STYLESHEET])
    LoggingApplication(build_main_view=MainView, theme=theme, style=style).run()
    """
)


@pytest.mark.parametrize(
    ("new_color", "new_stylesheet"),
    [(None, None), ("#eef2ff", None), (None, "QLabel { color: #b91c1c; }")],
)
def test_a_qt_app_reloads_in_place_unless_its_theme_or_stylesheet_changes(
    tmp_path: Path, new_color: str | None, new_stylesheet: str | None
) -> None:
    pytest.importorskip("qtpy.QtWidgets")
    log = tmp_path / "runs.log"
    script = tmp_path / "app.py"
    stylesheet = tmp_path / "app.qss"
    stylesheet.write_text("QLabel { color: #1d4ed8; }")
    first_code = _NO_MODEL_APP.replace("STYLESHEET = None", "STYLESHEET = 'app.qss'")
    script.write_text(first_code)
    program = subprocess.Popen(  # noqa: S603 (a command the code builds, no user input)
        [sys.executable, str(script), "--reload"],
        cwd=tmp_path,
        env={
            **os.environ,
            **_temp_env(tmp_path),
            "QT_QPA_PLATFORM": "offscreen",
            "RUNS_LOG": str(log),
        },
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        _wait_for(lambda: "render|1" in _text(log) and _follows(tmp_path))
        if new_stylesheet is not None:
            stylesheet.write_text(new_stylesheet)  # read again with the changed code
        changed = first_code.replace("VERSION = 1", "VERSION = 2")
        script.write_text(changed.replace("COLOR = None", f"COLOR = {new_color!r}"))
        assert program.wait(timeout=_TIMEOUT) == 0
    finally:
        _stop(program)

    first, second = (line.split("|") for line in log.read_text().splitlines())
    assert first[:2] == ["render", "1"]
    assert first[2] != str(program.pid)  # shown by the supervisor's child
    assert second[:2] == ["render", "2"]
    if new_color is None and new_stylesheet is None:
        assert second[2:] == first[2:]  # the same process and palette
    else:
        # a fresh QApplication applied the changed theme or stylesheet
        assert second[2] != first[2]
    if new_color is not None:
        assert second[3] == new_color


#: a Qt app whose first save of its state fails, then reloads as any other
_FAILED_SAVE_APP = _SUPERVISOR_WAITS_LONGER + textwrap.dedent(
    """
    import os, pathlib
    from qtpy.QtCore import QTimer
    from qtpy.QtWidgets import QApplication
    from composeui.core.view import MainView
    import composeui.qtcore.qtapplication as qt_application
    from composeui.qtcore.qtapplication import QtApplication

    VERSION = 1

    def log(text):
        with pathlib.Path(os.environ["RUNS_LOG"]).open("a") as file:
            file.write(text + "\\n")

    real_save = getattr(qt_application, "real_save", qt_application.save_reloaded_state)
    qt_application.real_save = real_save

    def failing_once(*args):
        if not hasattr(qt_application, "has_failed"):
            qt_application.has_failed = True
            log("save failed")
            raise OSError(28, "injected save failure")
        real_save(*args)

    qt_application.save_reloaded_state = failing_once

    class LoggingApplication(QtApplication):
        def render(self, renderer_type):
            super().render(renderer_type)
            log(f"render|{VERSION}")
            if VERSION == 3:
                QTimer.singleShot(0, QApplication.quit)

    LoggingApplication(build_main_view=MainView).run()
    """
)


def test_a_failed_save_of_the_state_keeps_the_qt_app_and_later_changes_reload(
    tmp_path: Path,
) -> None:
    pytest.importorskip("qtpy.QtWidgets")
    log = tmp_path / "runs.log"
    script = tmp_path / "app.py"
    script.write_text(_FAILED_SAVE_APP)
    program = subprocess.Popen(  # noqa: S603 (a command the code builds, no user input)
        [sys.executable, str(script), "--reload"],
        cwd=tmp_path,
        env={
            **os.environ,
            **_temp_env(tmp_path),
            "QT_QPA_PLATFORM": "offscreen",
            "RUNS_LOG": str(log),
        },
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        _wait_for(lambda: "render|1" in _text(log) and _follows(tmp_path))
        script.write_text(_FAILED_SAVE_APP.replace("VERSION = 1", "VERSION = 2"))
        _wait_for(lambda: "save failed" in _text(log))
        script.write_text(_FAILED_SAVE_APP.replace("VERSION = 1", "VERSION = 3"))
        assert program.wait(timeout=_TIMEOUT) == 0
    finally:
        _stop(program)

    assert log.read_text().splitlines() == ["render|1", "save failed", "render|3"]


#: a Textual app logging its process and what its main view shows. The first run changes
#: the state once mounted, then waits for a change; the next exits once mounted
_TEXTUAL_APP = _SUPERVISOR_WAITS_LONGER + textwrap.dedent(
    """
    import os, pathlib
    import attrs
    from composeui.core.view import IntInputView, MainView, define_view
    from composeui.textualcore.textualapplication import TextualApplication

    @define_view
    class CountMainView(MainView):
        count: IntInputView = attrs.Factory(IntInputView)

    class LoggingApplication(TextualApplication):
        def render(self, renderer_type):
            super().render(renderer_type)
            main_view = self.main_view
            app = main_view.renderer.app
            fields = (os.getpid(), main_view.count.value, main_view.language)
            with pathlib.Path(os.environ["RUNS_LOG"]).open("a") as log:
                log.write("|".join(map(str, fields)) + "\\n")
            if main_view.count.value is None:
                def change():
                    main_view.count.value = 7
                    main_view.set_language("fr")
                app.mounted_callbacks.append(change)
            else:
                app.mounted_callbacks.append(app.exit)

    LoggingApplication(build_main_view=CountMainView).run()
    """
)


def test_a_textual_app_with_reload_runs_again_in_a_new_process_as_it_was_left(
    tmp_path: Path,
) -> None:
    pytest.importorskip("textual")
    log = tmp_path / "runs.log"
    script = tmp_path / "app.py"
    script.write_text(_TEXTUAL_APP)
    program = subprocess.Popen(  # noqa: S603 (a command the code builds, no user input)
        [sys.executable, str(script), "--reload"],
        cwd=tmp_path,
        env={
            **os.environ,
            **_temp_env(tmp_path),
            # no terminal here
            "TEXTUAL_DRIVER": "textual.drivers.headless_driver:HeadlessDriver",
            "RUNS_LOG": str(log),
        },
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        # once mounted: the app's mounted callbacks set the state first
        _wait_for(lambda: _lines(log) == 1 and _follows(tmp_path))
        with script.open("a") as file:
            file.write("# changed\n")
        assert program.wait(timeout=_TIMEOUT) == 0
    finally:
        _stop(program)

    first, second = (line.split("|") for line in log.read_text().splitlines())
    assert first[1:] == ["None", "en"]
    assert second[0] != first[0]  # a new process
    assert second[1:] == ["7", "fr"]  # the state, and the language, the first left


#: a Textual app with a model logging each render and model's close, with its code's
#: version and its process. Version 1 logs once mounted for a while, then waits for a
#: change; version 2 exits once mounted
_TEXTUAL_MODEL_APP = _SUPERVISOR_WAITS_LONGER + textwrap.dedent(
    """
    import os, pathlib
    from composeui.core.model import Model
    from composeui.core.view import MainView
    from composeui.textualcore.textualapplication import TextualModelApplication

    VERSION = 1

    def log(event):
        with pathlib.Path(os.environ["RUNS_LOG"]).open("a") as file:
            file.write(f"{event}|{VERSION}|{os.getpid()}\\n")

    class LoggedModel(Model):
        def close(self):
            log("close")

    class LoggingApplication(TextualModelApplication):
        def render(self, renderer_type):
            super().render(renderer_type)
            log("render")
            app = self.main_view.renderer.app
            if VERSION == 1:
                # past a few looks at whether files changed, which find none
                waited = lambda: app.set_timer(0.5, lambda: log("waited"))
                app.mounted_callbacks.append(waited)
            else:
                app.mounted_callbacks.append(app.exit)

    LoggingApplication(build_main_view=MainView, build_model=LoggedModel).run()
    """
)


def test_a_textual_app_with_reload_closes_every_model_it_built(tmp_path: Path) -> None:
    pytest.importorskip("textual")
    log = tmp_path / "runs.log"
    script = tmp_path / "app.py"
    script.write_text(_TEXTUAL_MODEL_APP)
    program = subprocess.Popen(  # noqa: S603 (a command the code builds, no user input)
        [sys.executable, str(script), "--reload"],
        cwd=tmp_path,
        env={
            **os.environ,
            "TEXTUAL_DRIVER": "textual.drivers.headless_driver:HeadlessDriver",
            "RUNS_LOG": str(log),
        },
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        _wait_for(lambda: "waited|1" in _text(log))
        script.write_text(_TEXTUAL_MODEL_APP.replace("VERSION = 1", "VERSION = 2"))
        assert program.wait(timeout=_TIMEOUT) == 0
    finally:
        _stop(program)

    events = [line.split("|") for line in log.read_text().splitlines()]
    supervisor, first, second = events[0][2], events[1][2], events[4][2]
    assert second != first  # a new process
    # on Windows, `program` is the launcher of the virtual environment's python.exe (see
    # `test_a_qt_app_with_reload_closes_every_model_it_built`)
    if sys.platform != "win32":
        assert supervisor == str(program.pid)
    assert supervisor not in (first, second)
    assert events == [
        ["close", "1", supervisor],  # the supervisor's, never shown
        ["render", "1", first],
        ["waited", "1", first],
        ["close", "1", first],  # its app exited for the change
        ["render", "2", second],
        ["close", "2", second],  # the app exited
    ]


def test_a_textual_app_without_reload_closes_its_model_once_it_exits(tmp_path: Path) -> None:
    pytest.importorskip("textual")
    log = tmp_path / "runs.log"
    script = tmp_path / "app.py"
    script.write_text(_TEXTUAL_MODEL_APP.replace("VERSION = 1", "VERSION = 2"))
    subprocess.run(  # noqa: S603 (a command the code builds, no user input)
        [sys.executable, str(script)],
        cwd=tmp_path,
        env={
            **os.environ,
            "TEXTUAL_DRIVER": "textual.drivers.headless_driver:HeadlessDriver",
            "RUNS_LOG": str(log),
        },
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=_TIMEOUT,
        check=True,
    )

    events = [line.split("|")[:2] for line in log.read_text().splitlines()]
    assert events == [["render", "2"], ["close", "2"]]  # one process, shown then closed


#: an app whose session asks a service, if it has one, then logs the answer: each event with its
#: code's version and its process. Version 2 closes itself once answered
_SERVICE_APP = _SUPERVISOR_WAITS_LONGER + textwrap.dedent(
    """
    import os, pathlib
    from composeui.core.application import run
    from composeui.core.services import service
    from composeui.core.view import MainView, define_view

    VERSION = 1
    HAS_SERVICE = True

    def log(event):
        with pathlib.Path(os.environ["RUNS_LOG"]).open("a") as file:
            file.write(f"{event}|{VERSION}|{os.getpid()}\\n")

    @service
    def greeter(context):
        log("open")
        yield "hello"
        log("close")

    def ask(job):
        return greeter.call(job, str.upper) if HAS_SERVICE else "alone"

    @define_view
    class AppView(MainView):
        def __attrs_post_init__(self):
            super().__attrs_post_init__()
            # before the app shows its view, and so starts its services: the job waits
            self.loaded.connect(self.start)

        def start(self):
            asking = self.jobs.start(ask)
            asking.finished.connect(self.show)

        def show(self, answer):
            log(answer)
            if VERSION == 2:
                self.close()

    run(AppView, services=[greeter] if HAS_SERVICE else [])
    """
)


def _service_app_env(backend: str, tmp_path: Path) -> dict[str, str]:
    pytest.importorskip("qtpy.QtWidgets" if backend == "qt" else "textual")
    return {
        **os.environ,
        **_temp_env(tmp_path),
        "QT_QPA_PLATFORM": "offscreen",
        "TEXTUAL_DRIVER": "textual.drivers.headless_driver:HeadlessDriver",
        "RUNS_LOG": str(tmp_path / "runs.log"),
    }


@pytest.mark.parametrize(
    ("backend", "had_service", "has_service"),
    [("qt", True, True), ("qt", False, True), ("qt", True, False), ("textual", True, True)],
)
def test_a_reload_with_services_runs_the_changed_code_in_a_new_process(
    backend: str, had_service: bool, has_service: bool, tmp_path: Path
) -> None:
    env = _service_app_env(backend, tmp_path)
    log = tmp_path / "runs.log"
    script = tmp_path / "app.py"
    script.write_text(_SERVICE_APP.replace("SERVICE = True", f"SERVICE = {had_service}"))
    program = subprocess.Popen(  # noqa: S603 (a command the code builds, no user input)
        [sys.executable, str(script), "--backend", backend, "--reload"],
        cwd=tmp_path,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    answer = "HELLO" if had_service else "alone"
    try:
        _wait_for(lambda: f"{answer}|1" in _text(log) and _follows(tmp_path))
        changed = _SERVICE_APP.replace("SERVICE = True", f"SERVICE = {has_service}")
        script.write_text(changed.replace("VERSION = 1", "VERSION = 2"))
        assert program.wait(timeout=_TIMEOUT) == 0
    finally:
        _stop(program)

    events = [line.split("|") for line in log.read_text().splitlines()]
    first, second = events[0][2], events[-1][2]
    assert second != first
    assert [(event, version) for event, version, _process in events] == [
        *((event, "1") for event in (["open", "HELLO", "close"] if had_service else ["alone"])),
        *((event, "2") for event in (["open", "HELLO", "close"] if has_service else ["alone"])),
    ]


@pytest.mark.parametrize("backend", ["qt", "textual"])
def test_a_desktop_app_s_service_starts_with_it_and_ends_with_it(
    backend: str, tmp_path: Path
) -> None:
    env = _service_app_env(backend, tmp_path)
    script = tmp_path / "app.py"
    script.write_text(_SERVICE_APP.replace("VERSION = 1", "VERSION = 2"))
    subprocess.run(  # noqa: S603 (a command the code builds, no user input)
        [sys.executable, str(script), "--backend", backend],
        cwd=tmp_path,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=_TIMEOUT,
        check=True,
    )

    log = (tmp_path / "runs.log").read_text()
    assert [line.split("|")[0] for line in log.splitlines()] == ["open", "HELLO", "close"]


# `terminate` there ends the process at once, without a signal it could handle
@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no SIGTERM")
def test_a_supervisor_told_to_stop_stops_its_app(tmp_path: Path) -> None:
    pid_file = tmp_path / "app.pid"
    app = (
        "import os, pathlib, time; "
        f"pathlib.Path({str(pid_file)!r}).write_text(str(os.getpid())); time.sleep(60)"
    )
    supervisor = subprocess.Popen(  # noqa: S603 (a command the code builds, no user input)
        [
            sys.executable,
            "-c",
            "import sys; from composeui.core.reload import run_reloading; "
            f"run_reloading([sys.executable, '-c', {app!r}])",
        ],
        cwd=tmp_path,
    )
    _wait_for(pid_file.exists)
    _wait_for(lambda: pid_file.read_text() != "")
    app_pid = int(pid_file.read_text())

    supervisor.terminate()  # SIGTERM, as `kill` sends
    supervisor.wait(timeout=_TIMEOUT)

    _wait_for(lambda: not _is_running(app_pid))


def _is_running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


@pytest.mark.parametrize(
    ("code", "error"),
    [
        ("import sys\nsys.exit(0)\n", "the program exited instead of running an app"),
        ("count = 1\n", "the program didn't run an app"),  # e.g. its `run` call removed
    ],
)
def test_a_program_run_again_without_an_app_leaves_the_previous_one(
    code: str, error: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)  # the program's code, imported again
    script = tmp_path / "app.py"
    script.write_text(code)
    program = types.ModuleType("__main__")
    program.__file__ = str(script)  # `python app.py`
    monkeypatch.setitem(sys.modules, "__main__", program)

    with pytest.raises(RuntimeError, match=error):
        rerun_program()

    assert sys.modules["__main__"] is program


def test_a_program_run_again_neither_reads_nor_writes_compiled_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A compiled file to remove after the run could be held by another program, on Windows."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))  # the process's temporary files
    monkeypatch.setattr(sys, "pycache_prefix", None)
    monkeypatch.setattr(sys, "dont_write_bytecode", False)
    helper = tmp_path / "reload_helper.py"
    helper.write_text("VERSION = 1\n")
    stat = helper.stat()
    py_compile.compile(str(helper), doraise=True)
    previous_code = Path(importlib.util.cache_from_source(str(helper)))
    helper.write_text("VERSION = 2\n")  # the same size, within the same second
    os.utime(helper, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    script = tmp_path / "app.py"
    script.write_text(
        textwrap.dedent(
            """
            import pathlib
            import reload_helper
            from composeui.core.reload import keep_rerun
            keep_rerun((reload_helper.VERSION, list(pathlib.Path.cwd().rglob("*.pyc"))))
            """
        )
    )
    program = types.ModuleType("__main__")
    program.__file__ = str(script)
    monkeypatch.setitem(sys.modules, "__main__", program)

    version, compiled = rerun_program()

    assert version == 2
    assert compiled == [previous_code]
    # the app's later imports are compiled as usual
    assert (sys.pycache_prefix, sys.dont_write_bytecode) == (None, False)


def test_a_module_run_again_is_found_again_and_keeps_its_app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path))
    (tmp_path / "counter.py").write_text(
        "from composeui.core.reload import keep_rerun\nkeep_rerun('the app')\n"
    )
    program = types.ModuleType("__main__")
    program.__spec__ = importlib.util.find_spec("counter")  # `python -m counter`
    monkeypatch.setitem(sys.modules, "__main__", program)
    monkeypatch.setattr("sys.argv", ["counter", "--reload"])

    assert rerun_program() == "the app"
    assert program_command() == [sys.executable, "-m", "counter", "--reload"]


def test_a_script_runs_again_on_each_change_and_stays_a_script(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    script = tmp_path / "app.py"
    script.write_text("from composeui.core.reload import keep_rerun\nkeep_rerun('the app')\n")
    program = types.ModuleType("__main__")
    program.__file__ = str(script)  # `python app.py`
    monkeypatch.setitem(sys.modules, "__main__", program)
    monkeypatch.setattr("sys.argv", ["app.py", "--reload"])

    assert rerun_program() == "the app"
    assert rerun_program() == "the app"  # the first run's `__main__` is what it finds now
    assert program_command() == [sys.executable, str(script.resolve()), "--reload"]


def test_a_program_neither_a_script_nor_a_module_can_t_run_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "__main__", types.ModuleType("__main__"))  # `python -c`

    with pytest.raises(RuntimeError, match="can't find the program to run it again"):
        rerun_program()
    with pytest.raises(ValueError, match="start it as a script or with -m"):
        program_command()


def test_a_state_dropped_keeps_the_language_it_was_shown_in_if_the_same(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv(RELOADED_VARIABLE, str(tmp_path))
    save_reloaded_state(_WordsMainView(), None)  # in English, as the app starts
    changed = _CountMainView()
    languages: list[str] = []
    monkeypatch.setattr(changed, "set_language", languages.append)

    load_reloaded_state(changed, None)

    assert "is dropped" in caplog.text
    assert languages == []  # no language to set back


#: an app logging each start, which says it follows the changes but never looks at them, and
#: exits on its second
_DEAF_APP = textwrap.dedent(
    """
    import os, pathlib, sys, time
    pathlib.Path(os.environ["COMPOSEUI_RELOADED"], "following").touch(exist_ok=False)
    log = pathlib.Path(sys.argv[1])
    with log.open("a") as file:
        file.write("start\\n")
    if log.read_text().count("start") == 2:
        sys.exit(0)
    while True:
        time.sleep(0.05)
    """
)


#: an app logging each start, whose first start never ends, and which exits on its second
_STARTING_APP = textwrap.dedent(
    """
    import pathlib, sys, time
    log = pathlib.Path(sys.argv[1])
    with log.open("a") as file:
        file.write("start\\n")
    if log.read_text().count("start") == 2:
        sys.exit(0)
    while True:
        time.sleep(0.05)
    """
)


def test_an_app_still_starting_runs_again_at_once_with_the_changed_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.chdir(tmp_path)
    # longer than the test waits: waiting for the app to answer would fail it
    monkeypatch.setattr("composeui.core.reload._RELOAD_TIMEOUT", 2 * _TIMEOUT)
    log = tmp_path / "runs.log"

    def changes() -> Iterator[set[Path]]:
        _wait_for(lambda: _lines(log) == 1)
        yield {tmp_path / "app.py"}
        yield from _no_change()  # until the second app exits by itself

    begin = time.monotonic()
    with caplog.at_level(logging.INFO, logger="COMPOSEUI"):
        code = run_reloading([sys.executable, "-c", _STARTING_APP, str(log)], changes())

    assert code == 0
    assert _lines(log) == 2
    assert time.monotonic() - begin < _TIMEOUT
    assert "The app didn't answer" not in caplog.text


@pytest.mark.parametrize(("backend", "package"), [("qt", "qtpy.QtWidgets"), ("textual", "textual")])
def test_an_app_that_the_supervisor_replaces_as_it_starts_exits_without_saving(
    backend: str, package: str, tmp_path: Path
) -> None:
    pytest.importorskip(package)
    state = tmp_path / "state"
    state.mkdir()
    # as the supervisor leaves it when a change comes before the app looks for changes
    (state / "following").touch()
    app = "from composeui.core.application import run\nfrom composeui.core.view import MainView\n"
    script = tmp_path / "app.py"
    script.write_text(app + "run(MainView)\n")
    env = {
        **os.environ,
        "QT_QPA_PLATFORM": "offscreen",
        "TEXTUAL_DRIVER": "textual.drivers.headless_driver:HeadlessDriver",  # no terminal here
        "COMPOSEUI_RELOADED": str(state),
    }

    # else it would show its window until closed
    subprocess.run(  # noqa: S603 (a command the code builds, no user input)
        [sys.executable, str(script), "--backend", backend],
        cwd=tmp_path,
        env=env,
        timeout=_TIMEOUT,
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    assert not (state / "study").exists()  # the previous run's study, if any, is the one to open


def test_an_app_not_taking_a_change_in_time_runs_again_in_a_new_process(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("composeui.core.reload._RELOAD_TIMEOUT", 0.3)
    log = tmp_path / "runs.log"

    def changes() -> Iterator[set[Path]]:
        _wait_for(lambda: _lines(log) == 1)
        yield {tmp_path / "app.py"}
        yield from _no_change()  # until the second app exits by itself

    with caplog.at_level(logging.INFO, logger="COMPOSEUI"):
        code = run_reloading([sys.executable, "-c", _DEAF_APP, str(log)], changes())

    assert code == 0
    assert "The app didn't answer" in caplog.text
    assert _lines(log) == 2


class _OneLook:
    """The changes as an iterator, not a generator: one look, once `ready`, then no more."""

    def __init__(self, ready: Callable[[], bool]) -> None:
        self._ready = ready
        self._is_done = False

    def __iter__(self) -> _OneLook:
        return self

    def __next__(self) -> set[Path]:
        if self._is_done:
            raise StopIteration
        _wait_for(self._ready)
        self._is_done = True
        return set()


def test_an_app_running_the_changed_code_then_exiting_isn_t_run_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)  # the directory watched
    # longer than the test waits: a slow runner can stall the app after the default wait
    monkeypatch.setattr("composeui.core.reload._RELOAD_TIMEOUT", 2 * _TIMEOUT)
    log = tmp_path / "runs.log"
    # it runs the changed code in place, acknowledging it, then is done at once, e.g. its
    # window closed: both while the supervisor waits between two looks at it
    app_code = textwrap.dedent(
        f"""
        import os, pathlib, time
        changes = pathlib.Path(os.environ["COMPOSEUI_RELOADED"], "changes")
        changes.with_name("following").touch(exist_ok=False)  # before the start the test waits for
        with pathlib.Path({str(log)!r}).open("a") as file:
            file.write("start\\n")
        while not changes.exists():
            time.sleep(0.01)
        taken = changes.with_name("taken")
        changes.replace(taken)
        taken.unlink()
        os._exit(0)
        """
    )
    app = tmp_path / "app.py"

    def changes() -> Iterator[set[Path]]:
        _wait_for(lambda: _lines(log) == 1)
        app.write_text("VERSION = 2\n")
        yield {app}
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:  # an app run again would start in that time
            yield set()

    assert run_reloading([sys.executable, "-c", app_code], changes()) == 0
    assert log.read_text().splitlines() == ["start"]


# the looks that the app spends running the changes it took: none, or past the supervisor's
# wait for an app to take them, which never ends a wait for an app that took them
@pytest.mark.parametrize("busy_looks", [0, 3])
def test_an_app_acknowledging_then_exiting_between_two_looks_isn_t_run_again(
    busy_looks: int, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)  # the directory watched
    monkeypatch.setattr("composeui.core.reload._RELOAD_TIMEOUT", 0.0)
    started: list[_TakingApp] = []

    class _TakingApp:
        """An app's process, which moves on each time the supervisor looks at it.

        It takes the changes at one look, runs them for `busy_looks` looks, then exits at
        the next: the supervisor first finds them taken, then the app gone, the order a busy
        machine gives two real processes now and then.
        """

        def __init__(self, _command: list[str], *, env: dict[str, str]) -> None:
            monkeypatch.setenv(RELOADED_VARIABLE, env[RELOADED_VARIABLE])
            assert start_following()  # started at once
            self.returncode: int | None = None
            self._has_taken = False
            self._busy_looks = busy_looks
            started.append(self)

        def poll(self) -> int | None:
            if self.returncode is None and self._has_taken and self._busy_looks > 0:
                self._busy_looks -= 1
            elif self.returncode is None and self._has_taken:
                acknowledge_changes()
                self.returncode = 0  # e.g. its window closed
            elif self.returncode is None:
                self._has_taken = take_changes() is not None
            return self.returncode

        def terminate(self) -> None:
            self.returncode = -15

        def wait(self, timeout: float | None = None) -> int | None:
            return self.returncode

    processes = types.SimpleNamespace(Popen=_TakingApp, TimeoutExpired=subprocess.TimeoutExpired)
    monkeypatch.setattr(reload_module, "subprocess", processes)

    assert run_reloading(["app"], iter([{tmp_path / "app.py"}, set()])) == 0
    assert len(started) == 1


def _refuse_each_first_change(monkeypatch: pytest.MonkeyPatch) -> None:
    """Refuse the first read, rename and removal of each file that the supervisor shares.

    As Windows does while another program, e.g. an antivirus, has the file open.
    """
    refused: set[tuple[str, str]] = set()

    def refuse_first(name: str) -> None:
        method = getattr(Path, name)

        def refusing(path: Path, *args: Any, **kwargs: Any) -> Any:
            is_shared = path.parent.name.startswith("composeui-reload-") and path.exists()
            if is_shared and (name, path.name) not in refused:
                refused.add((name, path.name))
                raise PermissionError(13, "held by another program", str(path))
            return method(path, *args, **kwargs)

        monkeypatch.setattr(Path, name, refusing)

    for name in ("read_text", "replace", "unlink"):
        refuse_first(name)


@pytest.mark.parametrize(
    ("answer", "starts"), [("in place", 1), ("new process", 2), ("no answer", 2)]
)
def test_a_reload_goes_on_once_another_program_frees_the_files_it_shares(
    answer: str, starts: int, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)  # the directory watched
    if answer == "no answer":
        monkeypatch.setattr("composeui.core.reload._RELOAD_TIMEOUT", 0.0)
    _refuse_each_first_change(monkeypatch)
    changed = tmp_path / "app.py"
    started: list[_App] = []
    taken: list[list[Path]] = []

    class _App:
        """An app's process, which moves on each time the supervisor looks at it."""

        def __init__(self, _command: list[str], *, env: dict[str, str]) -> None:
            monkeypatch.setenv(RELOADED_VARIABLE, env[RELOADED_VARIABLE])
            assert start_following()
            self.returncode: int | None = None
            self._looks = 0
            started.append(self)

        def poll(self) -> int | None:
            self._looks += 1
            assert self._looks < 50, "the supervisor and its app wait for each other"
            if self.returncode is None and answer != "no answer":
                changes = take_changes()
                if changes is not None:
                    taken.append(changes)
                    if answer == "in place":
                        acknowledge_changes()
                    self.returncode = 0
            return self.returncode

        def terminate(self) -> None:
            self.returncode = -15

        def wait(self, timeout: float | None = None) -> int | None:
            return self.returncode

    processes = types.SimpleNamespace(Popen=_App, TimeoutExpired=subprocess.TimeoutExpired)
    monkeypatch.setattr(reload_module, "subprocess", processes)

    assert run_reloading(["app"], iter([{changed}, set()])) == 0
    assert len(started) == starts
    assert taken == ([] if answer == "no answer" else [[changed]])


def test_an_answer_that_another_program_holds_back_for_long_is_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The window would freeze if the app tried for as long as the file is held."""
    monkeypatch.setenv(RELOADED_VARIABLE, str(tmp_path))
    monkeypatch.setattr("composeui.core.reload._HELD_TIMEOUT", 0.1)

    def refuse(path: Path, **_options: bool) -> None:
        raise PermissionError(13, "held by another program", str(path))

    monkeypatch.setattr(Path, "unlink", refuse)

    with pytest.raises(PermissionError, match="held by another program"):
        acknowledge_changes()


@pytest.mark.parametrize("ending", ["exhausted", "interrupted"])
def test_a_supervisor_whose_changes_end_stops_its_app(
    ending: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    log = tmp_path / "runs.log"

    def interrupted() -> Iterator[set[Path]]:
        _wait_for(lambda: _lines(log) == 1)
        raise KeyboardInterrupt  # Ctrl+C in the supervisor's terminal
        yield set()

    batches = interrupted() if ending == "interrupted" else _OneLook(lambda: _lines(log) == 1)

    assert run_reloading([sys.executable, "-c", _DEAF_APP, str(log)], batches) == 0
    assert _lines(log) == 1  # stopped, not run again


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no SIGTERM to ignore")
def test_an_app_ignoring_its_termination_is_killed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("composeui.core.reload._STOP_TIMEOUT", 0.3)
    started = tmp_path / "started"
    stubborn = (
        "import pathlib, signal, sys, time\n"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
        "pathlib.Path(sys.argv[1]).touch()\n"
        "while True:\n"
        "    time.sleep(0.05)\n"
    )

    begin = time.monotonic()
    command = [sys.executable, "-c", stubborn, str(started)]
    assert run_reloading(command, _OneLook(started.exists)) == 0
    assert time.monotonic() - begin < _TIMEOUT  # killed, not waited for


def test_the_changes_end_with_the_watcher_s(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    watchfiles = pytest.importorskip("watchfiles")
    app = tmp_path / "app.py"
    notes = tmp_path / "notes.txt"

    def watch(*_args: object, **_kwargs: object) -> Iterator[set[tuple[int, str]]]:
        yield set()  # the first, set up before the changes count
        yield {(2, str(app)), (2, str(notes))}  # then stopped, e.g. its directory removed

    monkeypatch.setattr(watchfiles, "watch", watch)
    monkeypatch.setattr("composeui.core.reload.has_change_events", lambda _directory: True)

    assert list(watch_changes(tmp_path)) == [{app.resolve()}]


@define_view
class _OutputMainView(MainView):
    console: ConsoleView = attrs.field(factory=lambda: ConsoleView(ansi_colors=True))
    upload: FileUploadView = attrs.field(factory=lambda: FileUploadView(multiple=True))
    cases: CheckListView[str] = attrs.field(
        factory=lambda: CheckListView[str](values={"Wall": "wall", "Beam": "beam"}, has_search=True)
    )
    chart: ChartView = child(ChartView, y=Axis(minimum=0))


@define_view
class _ShorterOutputMainView(_OutputMainView):
    """`_OutputMainView` after the code made its console keep fewer lines."""

    console: ConsoleView = attrs.field(factory=lambda: ConsoleView(ansi_colors=True, max_lines=1))


def test_a_reload_shows_the_output_the_files_chosen_the_search_typed_and_the_chart_s_zoom(
    tmp_path: Path,
) -> None:
    """Where the user was, not study data: the output goes on in the style it was in."""
    first, second = tmp_path / "mesh.med", tmp_path / "loads.csv"
    first.write_text("mesh")
    second.write_text("loads")
    previous = _OutputMainView()
    # the escape code cut at the end, as a process writes it
    previous.console.append("step 1\n\x1b[31mstep 2 failed\nretrying\x1b[1")
    previous.console.show_line(0, LogType.ERROR)
    previous.upload.take_files((UploadedFile.of_path(first), UploadedFile.of_path(second)))
    previous.cases.search = "be"
    previous.chart.region = ChartRegion(x=(1, 2), y=(3, 4))
    previous.chart.drag_mode = DragMode.PAN
    save_reloaded_state(previous, None, tmp_path)
    reloaded = _OutputMainView()
    shorter = _ShorterOutputMainView()

    load_reloaded_state(reloaded, None, tmp_path)
    load_reloaded_state(shorter, None, tmp_path)
    for console in (previous.console, reloaded.console):
        console.append("mWAIT\n")

    assert reloaded.console.lines == previous.console.lines
    assert reloaded.console.line_styles == previous.console.line_styles
    assert reloaded.console.line_count == previous.console.line_count == 3
    assert reloaded.console.mark == (0, LogType.ERROR)
    assert reloaded.upload.files == previous.upload.files
    assert reloaded.cases.search == "be"
    assert reloaded.chart.region == ChartRegion(x=(1, 2), y=(3, 4))
    assert reloaded.chart.drag_mode is DragMode.PAN
    # its marked line dropped, with the lines the code keeps no longer
    assert shorter.console.text == "step 2 failed\nretrying"
    assert shorter.console.mark is None


@define_view
class _NumbersMainView(MainView):
    number: ClassVar[Any] = 1

    slider: SliderView = child(SliderView)
    progress: ProgressBarView = child(ProgressBarView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.slider.value = self.progress.value = self.number


def test_a_reload_keeps_the_numbers_of_numpy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    np = pytest.importorskip("numpy")
    monkeypatch.setattr(_NumbersMainView, "number", np.int64(1))  # what the code starts with
    previous = _NumbersMainView()
    previous.slider.value, previous.progress.value = np.int64(3), np.int64(4)
    save_reloaded_state(previous, None, tmp_path)
    reloaded = _NumbersMainView()
    load_reloaded_state(reloaded, None, tmp_path)
    assert (reloaded.slider.value, reloaded.progress.value) == (3, 4)
