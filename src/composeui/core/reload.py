"""``--reload`` for a desktop app: a supervisor runs the program in a child process.

On a change, the supervisor sends the app the files changed. The app saves its views'
state and its model's data (a study), runs the program's changed code again in place
(`rerun_program`), and opens the study in the new app. So its window stays as it was left.
When the app can't, e.g. ComposeUI itself changed, it exits instead, and the supervisor
runs the program again in a new child process, which opens the study.
"""

from __future__ import annotations

import contextlib
import importlib
import importlib.abc
import importlib.util
import json
import logging
import os
import platform
import signal
import subprocess
import sys
import tempfile
import time
import types
from contextvars import ContextVar
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any

from composeui.core._files import hold_scratch, scratch_directory
from composeui.core._json import write_json
from composeui.core._views.base import made_signal
from composeui.core._views.main import (
    _ANOTHER_CODE_OPENS,
    _RELOADED_STATE,
    load_session_data,
    load_shown_session_data,
    session_data,
    shown_session_values,
)
from composeui.core.jobs import starting_study
from composeui.core.model import InvalidStateError
from composeui.core.registry import forget_views_of
from composeui.core.study import noting_opened, open_study, save_study

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterator, Sequence
    from types import FrameType

    from composeui.core.model import Model
    from composeui.core.view import MainView

__all__ = [
    "acknowledge_changes",
    "can_reload_in_place",
    "has_change_events",
    "is_reloaded",
    "keep_rerun",
    "load_reloaded_state",
    "program_command",
    "rerun_program",
    "run_reloading",
    "save_reloaded_state",
    "start_following",
    "take_changes",
    "watch_changes",
]

LOGGER = logging.getLogger("COMPOSEUI")

#: environment variable set in the child process, so it runs the app, not another
#: supervisor: the directory where the runs leave their state to the next
RELOADED_VARIABLE = "COMPOSEUI_RELOADED"
#: the files of that directory: the last study saved; what the study doesn't hold, its
#: file's path, the language shown and the `SESSION` fields (JSON); the files changed, one
#: per line, which the app renames once it takes them, and removes once it runs their code;
#: made by the app as it starts to look for changes, or by the supervisor that replaces an app
#: still starting, whichever comes first
_STUDY_NAME = "study"
_SESSION_NAME = "session.json"
_CHANGES_NAME = "changes"
_TAKEN_NAME = "taken"
_FOLLOWING_NAME = "following"
#: seconds a running app has to take the files changed, or to exit, before it is
#: terminated; once taken, running their code may take as long as it does
_RELOAD_TIMEOUT = 5.0
#: seconds a terminated app has to exit before it is killed
_STOP_TIMEOUT = 5.0
#: seconds to try again to rename or remove a shared file that another program has open
_HELD_TIMEOUT = 2.0
#: ComposeUI's own package: its code is never imported again in a running app
_COMPOSEUI_DIRECTORY = Path(__file__).resolve().parent.parent
#: set while `rerun_program` runs the program: the apps it ran, unrun
_RERUNS: ContextVar[list[Any] | None] = ContextVar("composeui_reruns", default=None)
#: seconds between two looks at the files, and at whether the app has exited
_STEP = 0.5
#: directories never watched: tools' caches and environments, not the app's code
_IGNORED_DIRECTORIES = frozenset({"__pycache__", "node_modules", "site-packages"})


def is_reloaded() -> bool:
    """Tell whether this process is the app a ``--reload`` supervisor runs."""
    return RELOADED_VARIABLE in os.environ


def _state_directory() -> Path:
    directory = Path(os.environ[RELOADED_VARIABLE])
    # in the supervisor's folder: kept until this process ends, if the supervisor is killed
    hold_scratch(directory.parent)
    return directory


def _once_free(change: Callable[[], object]) -> None:
    """Call `change`, which renames or removes a file, again while Windows refuses it.

    Windows does while another program has the file open, e.g. an antivirus that reads each
    new file. A file held for long raises the error: the app's window is frozen meanwhile.
    """
    deadline = time.monotonic() + _HELD_TIMEOUT
    while time.monotonic() < deadline:
        with contextlib.suppress(PermissionError):
            change()
            return
        time.sleep(0.05)
    change()


def _claim_following(directory: Path) -> bool:
    """Make the `_FOLLOWING_NAME` file of `directory`; tell whether it was missing."""
    try:
        (directory / _FOLLOWING_NAME).touch(exist_ok=False)
    except FileExistsError:
        return False
    return True


def start_following() -> bool:
    """Tell the supervisor that the app looks for changes from now on, before any user input.

    False if the supervisor is replacing the app, still starting, with a new process: the app
    exits without saving, as the study of the previous run is still the one to open.
    """
    return _claim_following(_state_directory())


def take_changes() -> list[Path] | None:
    """Take the files changed, if the supervisor asks the app to run their code.

    Taken, they tell the supervisor to wait for the app, until `acknowledge_changes`.
    """
    directory = _state_directory()
    changes = directory / _CHANGES_NAME
    try:
        # read first: once renamed, the supervisor waits without a timeout for the app, which
        # must then have the list
        text = changes.read_text()
        changes.replace(directory / _TAKEN_NAME)
    except (FileNotFoundError, PermissionError):
        # none, or held by another program, on Windows: the app looks again soon
        return None
    return [Path(line) for line in text.splitlines()]


def acknowledge_changes() -> None:
    """Tell the supervisor the app runs the changed code, so it keeps the app running."""
    taken = _state_directory() / _TAKEN_NAME
    _once_free(partial(taken.unlink, missing_ok=True))


def can_reload_in_place(changed: Sequence[Path]) -> bool:
    """Tell whether the app can run the code of the files `changed` without a new process.

    Not when ComposeUI's own code changed: the running app's objects keep its old classes.
    """
    return not any(_COMPOSEUI_DIRECTORY in path.resolve().parents for path in changed)


class _AppKept(BaseException):  # not an error: the program's end
    """Ends the program `rerun_program` runs, at the app's ``run``, which it keeps."""


def keep_rerun(run: object) -> None:
    """Keep `run`, an app ready to run, if `rerun_program` runs the program, and end it.

    An app's ``run`` calls it before it runs. The program ends there, as when the app
    runs, so the code after ``run`` doesn't run on a reload either.
    """
    reruns = _RERUNS.get()
    if reruns is not None:
        reruns.append(run)
        # not an `Exception`, which the program might catch
        raise _AppKept


def _is_program_module(module: object) -> bool:
    """Tell whether `module` is the program's own code: under the directory, not ComposeUI's."""
    file = getattr(module, "__file__", None)
    if file is None:
        return False
    path = Path(file).resolve()
    return _is_program_file(path, Path.cwd().resolve()) and _COMPOSEUI_DIRECTORY not in path.parents


def rerun_program(check: Callable[[Any], object] | None = None) -> Any:
    """Run the program again in this process, its code imported afresh; return its app.

    The modules of its code (`_is_program_module`) are imported again. The app the
    program runs is kept, unrun (`keep_rerun`). On an error, e.g. a syntax error, or
    when no app is kept, the program's previous modules come back and the error is raised.
    `check` gets the app kept, and can raise such an error too.
    """
    previous = {
        name: module
        for name, module in sys.modules.items()
        if name == "__main__" or _is_program_module(module)
    }
    main = previous["__main__"]
    for name in previous:
        del sys.modules[name]
    take_back_views = forget_views_of(previous)

    def take_back() -> None:
        # also those that only the code that failed imported: imported again by the previous
        # code, such as in a callback, they give their views again
        for name, module in list(sys.modules.items()):
            if name not in previous and _is_program_module(module):
                del sys.modules[name]
        sys.modules.update(previous)
        take_back_views()

    reruns: list[Any] = []
    token = _RERUNS.set(reruns)
    pycache_prefix, dont_write_bytecode = sys.pycache_prefix, sys.dont_write_bytecode
    importlib.invalidate_caches()  # the directories' listings, e.g. for a new module
    try:
        # no compiled code read, from a folder that doesn't exist: Python checks a module's by
        # its source's size and modification time in seconds, so an edit keeping the size
        # within that second would run the previous code
        sys.pycache_prefix = str(scratch_directory() / "no-pycache")
        # none written either: there's no file to remove, which Windows refuses while another
        # program reads it
        sys.dont_write_bytecode = True
        with contextlib.suppress(_AppKept):
            _run_as_main(main)
        if len(reruns) == 0:
            msg = "the program didn't run an app"
            raise RuntimeError(msg)  # noqa: TRY301 (the handler below takes the modules back)
        if check is not None:
            _check_app(check, reruns[0])
    except SystemExit as error:
        take_back()
        msg = "the program exited instead of running an app"
        raise RuntimeError(msg) from error
    except BaseException:
        take_back()
        raise
    finally:
        sys.pycache_prefix, sys.dont_write_bytecode = pycache_prefix, dont_write_bytecode
        _RERUNS.reset(token)
    return reruns[0]


def _check_app(check: Callable[[Any], object], app: object) -> None:
    try:
        check(app)
    except _AppKept as error:  # not the end of the program, which nothing would catch
        msg = "a module that a view names runs an app: put the renderer class in another module"
        raise RuntimeError(msg) from error


def _run_as_main(previous_main: types.ModuleType) -> None:
    """Run the program that `previous_main` ran, its code read afresh, as a new ``__main__``."""
    spec = getattr(previous_main, "__spec__", None)
    if spec is not None:  # `python -m package.module`: found again, its package imported anew
        spec = importlib.util.find_spec(spec.name)
    elif getattr(previous_main, "__file__", None) is not None:  # `python script.py`
        spec = importlib.util.spec_from_file_location("__main__", previous_main.__file__)
    if spec is None or not isinstance(spec.loader, importlib.abc.InspectLoader):
        msg = "can't find the program to run it again"
        raise RuntimeError(msg)
    code = spec.loader.get_code(spec.name)
    # none only for a compiled extension, which Python can't start as a program
    assert code is not None
    # as `__main__` for good, as the program's classes resolve their string annotations
    # through `sys.modules[cls.__module__]`
    program = types.ModuleType("__main__")
    # none for a script, as Python's own: the next run finds it by its file, as `__main__`
    # is no module that an import can find
    program.__spec__ = None if spec.name == "__main__" else spec
    program.__file__ = spec.origin
    program.__loader__ = spec.loader
    program.__package__ = spec.parent
    sys.modules["__main__"] = program
    exec(code, program.__dict__)  # noqa: S102 (runs the app's file, as python does)


def save_reloaded_state(
    main_view: MainView,
    model: Model | None,
    directory: Path | None = None,
    *,
    code_edits: bool = True,
) -> None:
    """Save the views' state and the model's data, for the next run to open.

    Into `directory`, an existing one, else the one the supervisor shares with the app. With
    `code_edits`, the next run's code may have changed: what the fields start as is saved
    too, for `load_reloaded_state` to give the fields whose initial value changed the new one.
    """
    directory = _state_directory() if directory is None else directory
    state_filepath = main_view.state_filepath
    saved_study = main_view._saved_study  # noqa: SLF001 (kept across the scratch save)
    study_file = main_view._study_file  # noqa: SLF001 (the main view's study, which only the core and backends keep)
    left_out_file = main_view._left_out_file  # noqa: SLF001 (the main view's study, which only the core and backends keep)
    unsaved = main_view.has_unsaved_changes()
    session: dict[str, Any] = {
        "state_filepath": None if state_filepath is None else str(state_filepath),
        "unsaved": unsaved,
        # what Save compares the user's file with: not changed by this scratch save
        "study_file": study_file,
        # the user's file that Open left values out of, which Save asks before it replaces
        "left_out_file": left_out_file,
        "language": main_view.language,
        # where the user is, e.g. the tab shown, and what the app shows, which a study
        # doesn't hold
        "views": session_data(main_view),
    }
    if code_edits:
        # built now, while it's still the previous code: what its fields start as, for its
        # own browser and user, as the process that opens it builds them
        initial = main_view._initial_view()  # noqa: SLF001 (the view's own browser and user)
        session["initial"] = initial.state_data()
        # what the app shows starts as the code says too, e.g. a progress bar's `maximum`
        session["initial_views"] = session_data(initial)
    # Prepare the session first so a build or serialization error leaves the old save intact.
    session_text = write_json(session)
    token = _ANOTHER_CODE_OPENS.set(code_edits)
    try:
        save_study(main_view, model, directory / _STUDY_NAME)
    finally:
        _ANOTHER_CODE_OPENS.reset(token)
    # the user's study is still the file they opened, not this scratch one, and its
    # changes are still unsaved
    main_view.state_filepath = state_filepath
    main_view._saved_study = saved_study  # noqa: SLF001 (the main view's study, which only the core and backends keep)
    main_view._study_file = study_file  # noqa: SLF001 (the main view's study, which only the core and backends keep)
    (directory / _SESSION_NAME).write_text(session_text)


def load_reloaded_state(
    main_view: MainView,
    model: Model | None,
    directory: Path | None = None,
    *,
    before_restored: Callable[[], None] | None = None,
) -> None:
    """Open the state the previous run saved, if any and if it still fits the app.

    From `directory`, else the one the supervisor shares with the app. A field whose initial
    value changed in the code takes the new value, not the one saved. What the app showed,
    such as a progress bar, is set again first, so that a callback of `loaded` can show it
    anew. The main view emits `loaded` as the study opens, then `session_restored` once the
    user's place is set again, after `before_restored`.
    """
    directory = _state_directory() if directory is None else directory
    if not (directory / _STUDY_NAME).exists():
        return
    session = _read_session(directory / _SESSION_NAME)
    previous_code_state = session.get("initial")
    # built as `save_reloaded_state` builds it, not `main_view`, which a function may have
    # filled: the two would differ with no edit, and the user's values be lost. For the
    # browser and user of `main_view`, which the web's request that opens it gives
    initial = main_view.build_initial_view() if isinstance(previous_code_state, dict) else None
    code_state = {} if initial is None else json.loads(write_json(initial.state_data()))
    language = main_view.language
    # what the app shows as it starts, e.g. from `loaded`, in its language: back if the study
    # is dropped
    restore_shown = shown_session_values(main_view)
    # first: the study's text was saved in it
    saved_language = session.get("language")
    if isinstance(saved_language, str) and saved_language != language:
        main_view.set_language(saved_language)
    views = session.get("views")
    views = views if isinstance(views, dict) else {}
    # before the study: `loaded` may show them again from data changed meanwhile
    # as JSON gives them, as the session's
    code_views = {} if initial is None else json.loads(write_json(session_data(initial)))
    load_shown_session_data(
        main_view, _without_code_edits(views, session.get("initial_views"), code_views)
    )
    token = _RELOADED_STATE.set(
        lambda state: _with_code_edits(state, previous_code_state, code_state)
    )
    with noting_opened() as opened:
        try:
            open_study(main_view, model, directory / _STUDY_NAME)
        except BaseException as error:
            if not opened or not isinstance(error, Exception):
                _drop_reloaded_state(main_view, language, error, restore_shown)
                return
            # open, but `loaded` raised: the session goes on, as after any callback's error,
            # rather than lose what the user had
            LOGGER.exception("`loaded` raised as the session opened again")
        finally:
            _RELOADED_STATE.reset(token)
    state_filepath = session.get("state_filepath")
    main_view.state_filepath = Path(state_filepath) if isinstance(state_filepath, str) else None
    study_file = session.get("study_file")
    main_view._study_file = (  # noqa: SLF001 (the study opened is the scratch save's)
        (study_file[0], study_file[1])
        if isinstance(study_file, list)
        and len(study_file) == 2  # noqa: PLR2004 (a path and a time)
        and isinstance(study_file[0], str)
        and isinstance(study_file[1], int)
        else None
    )
    left_out_file = session.get("left_out_file")
    main_view._left_out_file = left_out_file if isinstance(left_out_file, str) else None  # noqa: SLF001 (the study opened is the scratch save's)
    # after the file of the previous run: what this reload left out of the user's file wins
    main_view._tell_left_out_of_study()  # noqa: SLF001 (the user's file, now that it's back)
    load_session_data(main_view, views)
    if before_restored is not None:
        before_restored()
    if made_signal(main_view, "session_restored") is not None:  # else none sets anything
        # what its callbacks set and start is the session's start, as `loaded`'s, not the
        # user's change
        try:
            with starting_study(main_view.jobs):
                main_view.session_restored.emit()
        except Exception:
            # as after `loaded`: the session goes on, rather than lose what the user had
            LOGGER.exception("A callback of `session_restored` raised")
        main_view._mark_saved()  # noqa: SLF001 (as `open_study` does after `loaded`)
    if session.get("unsaved") is True:
        main_view._mark_unsaved()  # noqa: SLF001 (the study opened is the scratch save's)


def _without_code_edits(
    views: dict[str, Any], previous: Any, code: dict[str, Any]
) -> dict[str, Any]:
    """Get the session's `views`, but the fields whose initial value the code changed.

    `previous` is what a new main view of the previous code had, `code` what one of the
    changed code has, both by path as `session_data` gives them: such a field keeps the new
    code's value.
    """
    if not isinstance(previous, dict):  # the session is missing or damaged, e.g. by a crash
        return views
    return {
        path: value
        for path, value in views.items()
        if path not in previous or path not in code or previous[path] == code[path]
    }


def _with_code_edits(saved: dict[str, Any], previous: Any, code: dict[str, Any]) -> dict[str, Any]:
    """Get the state `saved`, with each field whose initial value the code changed set to it.

    `previous` is the state that a new main view of the previous code has, `code` that of
    the changed code. The other fields keep what the user left in them.
    """
    if not isinstance(previous, dict):  # the session is missing or damaged, e.g. by a crash
        return saved
    state = dict(saved)
    for name, value in code.items():
        if name in saved and name in previous and previous[name] != value:
            is_view = all(isinstance(state, dict) for state in (saved[name], previous[name], value))
            state[name] = _with_code_edits(saved[name], previous[name], value) if is_view else value
    return state


def _read_session(path: Path) -> dict[str, Any]:
    """Read what the study doesn't hold; nothing if it's missing or damaged, e.g. by a crash."""
    try:
        session = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return session if isinstance(session, dict) else {}


def program_command() -> list[str]:
    """Build the command running this program again: the script, or the ``-m`` module."""
    main = sys.modules["__main__"]
    spec = getattr(main, "__spec__", None)
    if spec is not None:  # `python -m package.module`
        return [sys.executable, "-m", spec.name, *sys.argv[1:]]
    path = getattr(main, "__file__", None)
    if path is not None:  # `python script.py`
        return [sys.executable, str(Path(path).resolve()), *sys.argv[1:]]
    msg = "--reload runs the program again: start it as a script or with -m"
    raise ValueError(msg)


def _environments(directory: Path) -> set[Path]:
    """Get the running Python's directories under `directory`, e.g. a conda environment's.

    Its standard library may be there, outside a ``site-packages``.
    """
    prefixes = {sys.prefix, sys.base_prefix, sys.exec_prefix, sys.base_exec_prefix}
    resolved = {Path(prefix).resolve() for prefix in prefixes}
    return {prefix for prefix in resolved if directory in prefix.parents}


def _is_ignored_directory(name: str) -> bool:
    return name.startswith(".") or name in _IGNORED_DIRECTORIES


def _is_program_file(path: Path, directory: Path) -> bool:
    """Tell whether `path` is a Python file of the program's code, both paths resolved.

    Under `directory`, not in a hidden or ignored directory, nor in a Python environment.
    """
    try:
        relative = path.relative_to(directory)
    except ValueError:
        return False
    return (
        path.suffix == ".py"
        and not any(_is_ignored_directory(part) for part in relative.parts[:-1])
        and not any(environment in path.parents for environment in _environments(directory))
    )


def _modification_times(directory: Path) -> dict[Path, int]:
    times: dict[Path, int] = {}
    environments = _environments(directory)
    for root, directories, files in os.walk(directory):
        # pruned, not walked and filtered: a virtual environment holds thousands of files
        directories[:] = [
            name
            for name in directories
            if not _is_ignored_directory(name) and Path(root, name) not in environments
        ]
        for name in files:
            if name.endswith(".py"):
                path = Path(root, name)
                with contextlib.suppress(OSError):  # removed while walking
                    times[path] = path.stat().st_mtime_ns
    return times


def has_change_events(directory: Path) -> bool:
    """Tell whether the system reports the changes under `directory`.

    On WSL, it doesn't for a Windows drive's files, under ``/mnt``: they're polled.
    """
    uname = platform.uname()
    is_wsl = uname.system == "Linux" and "microsoft" in uname.release.lower()
    return not (is_wsl and Path("/mnt") in directory.resolve().parents)


def _poll_changes(directory: Path, before: dict[Path, int]) -> Generator[set[Path], None, None]:
    """Yield the Python files changed under `directory` every step, often none."""
    while True:
        time.sleep(_STEP)
        after = _modification_times(directory)
        yield {path for path in before.keys() | after.keys() if before.get(path) != after.get(path)}
        before = after


def _filtered_changes(
    directory: Path, batches: Generator[set[tuple[Any, str]], None, None]
) -> Generator[set[Path], None, None]:
    """Yield the Python files changed under `directory` in each batch of watchfiles'."""
    try:
        for batch in batches:
            changed = {Path(path) for _, path in batch}
            yield {path for path in changed if _is_program_file(path, directory)}
    finally:
        batches.close()


def watch_changes(directory: Path) -> Generator[set[Path], None, None]:
    """Watch the Python files under `directory` from now on, and yield those changed.

    The generator yields every step, often none, the files' paths resolved. With
    watchfiles installed, the system tells about changes; else, or when it can't, the files
    are polled. Close it to stop watching.
    """
    # the paths reported are the real ones, e.g. under a symbolic link's target
    directory = directory.resolve()
    try:
        from watchfiles import (  # noqa: PLC0415 (an optional dependency, loaded when used)
            PythonFilter,
            watch,
        )
    except ImportError:
        return _poll_changes(directory, _modification_times(directory))
    if not has_change_events(directory):
        return _poll_changes(directory, _modification_times(directory))
    batches = watch(
        directory,
        watch_filter=PythonFilter(),
        rust_timeout=int(_STEP * 1000),
        yield_on_timeout=True,
        # watchfiles polls anywhere on WSL by default, and misses changes so
        force_polling=False,
    )
    next(batches)  # set up: the changes from now on are kept until asked for
    return _filtered_changes(directory, batches)


def run_reloading(
    command: Sequence[str] | None = None, changes: Iterator[set[Path]] | None = None
) -> int:
    """Run `command`, the program by default, and run it again whenever a Python file changes.

    It returns once the app exits by itself without an error, e.g. its window is closed.
    An app that fails, e.g. on a syntax error, runs again only on the next change. On a
    change, the running app is asked to run the changed code (`take_changes`). If it exits
    instead, or doesn't take the files changed, it runs again in a new process.
    """
    command = program_command() if command is None else list(command)
    directory = Path.cwd().resolve()
    changes = watch_changes(directory) if changes is None else changes
    LOGGER.info("Watching the Python files under %s", directory)
    # a supervisor told to stop, e.g. by `kill`, stops its app too, which would else go on
    previous_handler = signal.signal(signal.SIGTERM, _exit)
    child: subprocess.Popen[bytes] | None = None
    try:
        with tempfile.TemporaryDirectory(
            prefix="composeui-reload-", dir=scratch_directory()
        ) as state_directory:
            env = {**os.environ, RELOADED_VARIABLE: state_directory}
            child = subprocess.Popen(command, env=env)  # noqa: S603 (a command the code builds, no user input)
            for changed in changes:
                if len(changed) > 0:
                    in_place = _reload_in_place(child, changed, Path(state_directory))
                    if not in_place:
                        _stop(child)
                    # once the app exited, if it did: a terminal app draws over the terminal
                    names = ", ".join(sorted(os.path.relpath(p, directory) for p in changed))
                    LOGGER.info("Reloading: %s changed", names)
                    if not in_place:
                        # the previous app's, if any: the new one says when it follows
                        following = Path(state_directory) / _FOLLOWING_NAME
                        _once_free(partial(following.unlink, missing_ok=True))
                        child = subprocess.Popen(command, env=env)  # noqa: S603 (a command the code builds, no user input)
                else:
                    code = None if child is None else child.poll()
                    if code == 0:
                        return 0
                    if code is not None:
                        LOGGER.info("The app exited with code %s: waiting for a change", code)
                        child = None
    except KeyboardInterrupt:
        pass
    finally:
        _stop(child)
        if isinstance(changes, types.GeneratorType):
            changes.close()
        signal.signal(signal.SIGTERM, previous_handler)
    return 0


def _exit(signum: int, _frame: FrameType | None) -> None:
    raise SystemExit(128 + signum)  # posix only: Windows' terminate sends no signal


def _reload_in_place(
    child: subprocess.Popen[bytes] | None, changed: set[Path], state_directory: Path
) -> bool:
    """Ask `child` to run the code of the files `changed`; tell whether it did.

    An app that ran it may have exited since, e.g. its window closed: it isn't run again.
    """
    if child is None or child.poll() is not None:
        return False
    if _claim_following(state_directory):
        # still starting: it can't take the change yet, and has taken no user input
        LOGGER.info("The app hasn't started yet: it runs again with the changed code")
        return False
    request = state_directory / _CHANGES_NAME
    taken = state_directory / _TAKEN_NAME
    # written whole, then renamed: the app never reads half the list
    unfinished = state_directory / f".{_CHANGES_NAME}.partial"
    unfinished.write_text("".join(f"{path}\n" for path in sorted(changed)))
    _once_free(partial(unfinished.replace, request))
    deadline = time.monotonic() + _RELOAD_TIMEOUT
    try:
        while True:
            # first: an app that ran the changed code, then exited by itself, acknowledged it
            if not request.exists() and not taken.exists():
                return True
            if child.poll() is not None:
                # it acknowledged since the look above, then exited; else it saved its
                # state and exited for a new process
                return not request.exists() and not taken.exists()
            if request.exists() and time.monotonic() > deadline:
                LOGGER.warning("The app didn't answer: it runs again, its state since then lost")
                return False
            time.sleep(0.05)
    finally:
        # none left for the next app, whichever runs
        _once_free(partial(request.unlink, missing_ok=True))
        _once_free(partial(taken.unlink, missing_ok=True))


def _stop(child: subprocess.Popen[bytes] | None) -> None:
    if child is None or child.poll() is not None:
        return
    child.terminate()
    try:
        child.wait(timeout=_STOP_TIMEOUT)
    except subprocess.TimeoutExpired:  # posix only: Windows' terminate can't be ignored
        child.kill()
        child.wait()


def _drop_reloaded_state(
    main_view: MainView,
    language: str,
    error: BaseException,
    restore_shown: Callable[[], None],
) -> None:
    """Start anew after the state of the previous run failed to open, or raise again."""
    if main_view.language != language:
        main_view.set_language(language)
    if not isinstance(error, InvalidStateError):
        raise error
    LOGGER.warning("The state of the previous run is dropped: %s", error)
    # the session starts anew: what the app showed of that state goes too
    restore_shown()
