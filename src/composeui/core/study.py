"""A study: the views' state and the model's data, started, saved and opened together.

Without data of its own in the model (`Model.data_name` is None), a study is the views'
state as JSON (`MainView.save_state`). With it, a study is a zip archive of the views'
state (`views.json`) and the model's file, so the two are never saved or opened apart.
"""

from __future__ import annotations

import tempfile
import zipfile
import zlib
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import IO, TYPE_CHECKING, Any, Optional

from composeui.core._files import partial_path, scratch_directory
from composeui.core._json import read_json, write_json
from composeui.core._turns import EndlessWaitError
from composeui.core.jobs import starting_study
from composeui.core.model import InvalidStateError
from composeui.core.translation import T

if TYPE_CHECKING:
    from collections.abc import Iterator

    from composeui.core.model import Model
    from composeui.core.view import MainView

__all__ = ["open_study", "save_study"]

#: the views' state inside a study's archive, with its versions (`MainView.file_data`)
VIEWS_NAME = "views.json"
#: what reading a damaged archive can raise
_BAD_ARCHIVE_ERRORS = (zipfile.BadZipFile, zlib.error, EOFError)
#: the compression methods a study's archive may use: what `save_study` writes. `zipfile`
#: unpacks a bzip2 or LZMA member whole, whatever size is read, so a few bytes of one can
#: unpack into gigabytes; another method it can't unpack at all (`NotImplementedError`)
_COMPRESSIONS = frozenset({zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED})
#: a member's flags that `zipfile` won't read: encrypted, without a password, and patched
#: data or strong encryption, which raise `NotImplementedError`
_UNREADABLE_FLAGS = 0x1 | 0x20 | 0x40

#: what Save and the autosave show of an `UnsavableStateError`, whose field the app's log names
UNSAVABLE_MESSAGE = T(
    "The study can't be saved: the app has a problem that its developer must fix."
)


#: the paths of the studies opened in `noting_opened`, else None
_OPENED: ContextVar[Optional[list[Path]]] = ContextVar("_OPENED", default=None)


@contextmanager
def noting_opened() -> Iterator[list[Path]]:
    """Note each study that opens: open, also when `loaded` then raises.

    A caller that goes on after an error of `loaded` reads from it that the study is open,
    rather than guess it from what the callbacks may change.
    """
    opened: list[Path] = []
    token = _OPENED.set(opened)
    try:
        yield opened
    finally:
        _OPENED.reset(token)


def has_data(model: Model | None) -> bool:
    """Tell whether a study with this model is an archive, rather than the views' JSON."""
    return model is not None and model.data_name is not None


def new_study(main_view: MainView, model: Model | None) -> None:
    """Start a new study: the model's data and the views back to their start."""
    jobs = main_view.jobs
    with jobs._replacing_study(main_view._mark_saved) as signals:  # noqa: SLF001 (the jobs of the study replaced)
        main_view.reset_state()
        if model is not None:
            with starting_study(jobs):
                _new_data(main_view, model)
    with starting_study(jobs):
        # new also when `loaded` raises: as Open
        try:
            with signals:
                if model is not None:
                    model.loaded()
                main_view.loaded.emit()
        finally:
            main_view._mark_saved()  # noqa: SLF001 (what `loaded`'s callbacks set too)


def _new_data(main_view: MainView, model: Model) -> None:
    """Start new data; when it fails, the data is unchanged: the study isn't new."""
    try:
        model.new()
    except EndlessWaitError:
        # of a job that the app started as it reset its views: dropped, it stops waiting
        main_view.jobs.drop()
        model.new()


def save_study(main_view: MainView, model: Model | None, path: Path) -> None:
    """Save the views' state and the model's data into the file `path`.

    Raises a `TypeError` that names the field whose value a study can't hold: the file stays as it
    was.
    """
    if model is None or model.data_name is None:
        main_view.save_state(path)
        main_view._remember_study_file(path)  # noqa: SLF001 (the main view's study, which only the core and backends keep)
        main_view._mark_saved()  # noqa: SLF001 (the main view's study, which only the core and backends keep)
        return
    # written beside `path` and renamed over it, so a failed save leaves the old study whole
    with partial_path(path) as partial:
        with tempfile.TemporaryDirectory(prefix="composeui-", dir=scratch_directory()) as directory:
            data_path = Path(directory, model.data_name)
            model.save_data(data_path)
            with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.writestr(VIEWS_NAME, write_json(main_view.file_data(), outer=1))
                archive.write(data_path, model.data_name)
        partial.replace(path)
    main_view.state_filepath = path
    main_view._remember_study_file(path)  # noqa: SLF001 (the main view's study, which only the core and backends keep)
    main_view._mark_saved()  # noqa: SLF001 (the main view's study, which only the core and backends keep)


def _archive(file: IO[bytes], invalid: str) -> zipfile.ZipFile:
    """Read the archive in `file`; raise `InvalidStateError` with `invalid` for a damaged one."""
    try:
        return zipfile.ZipFile(file)
    # Python 3.9 raises `OSError` for a directory that the file places before its start,
    # every Python `NotImplementedError` for a member of a version newer than it reads, and
    # `UnicodeDecodeError` for a member's name that isn't the UTF-8 that its flag says
    except (zipfile.BadZipFile, OSError, NotImplementedError, UnicodeDecodeError) as error:
        raise InvalidStateError(invalid) from error


def unpacked_size(path: Path) -> int:
    """Get the bytes that the study in `path` says that it unpacks to; 0 if it isn't an archive."""
    try:
        with path.open("rb") as file, _archive(file, "") as archive:
            return sum(member.file_size for member in archive.infolist())
    except InvalidStateError:
        return 0


def open_study(
    main_view: MainView, model: Model | None, path: Path, *, max_size: int | None = None
) -> None:
    """Open the study saved in the file `path`, into the views and the model.

    Everything is checked before anything changes: raises `InvalidStateError`, leaving the
    views and the model unchanged, for a file that doesn't fit them. A saved value that the
    views no longer take, such as a choice no longer offered, is left out: after `loaded`, a
    warning in the notification bar counts them. `max_size` caps the archive's unpacked
    size, in bytes, against a small file unpacking into a huge one.

    A callback of `loaded`, or `Model.loaded`, that raises leaves the study open: its
    `InvalidStateError` comes as the cause of a `RuntimeError`, as the file isn't refused.
    """
    open_named_study(main_view, model, path, path.name, max_size=max_size)


# the web's upload and its `-f` name the user's file, and know that Save downloads it
def open_named_study(  # noqa: PLR0913
    main_view: MainView,
    model: Model | None,
    path: Path,
    name: str,
    *,
    max_size: int | None = None,
    saves_in_place: bool | None = None,
) -> None:
    """Open the study in `path` as `open_study` does, its warning naming the file `name`.

    For a copy of the user's file, such as the web's upload. `saves_in_place` says whether
    Save writes into the file, for a main view not rendered yet (`MainView._tell_left_out`).
    """
    if model is None or model.data_name is None:
        main_view.load_state(path)
        main_view._remember_study_file(path)  # noqa: SLF001 (the main view's study, which only the core and backends keep)
        _tell_opened(main_view, model, path, name, ExitStack(), saves_in_place=saves_in_place)
        return
    invalid = f"it isn't a valid {main_view.extension} file"
    try:
        # the file opened first: one that can't be read raises its own `OSError`
        with path.open("rb") as file, _archive(file, invalid) as archive, ExitStack() as opening:
            members = archive.infolist()
            if sorted(member.filename for member in members) != sorted(
                [VIEWS_NAME, model.data_name]
            ) or any(
                member.compress_type not in _COMPRESSIONS
                or member.flag_bits & _UNREADABLE_FLAGS
                # a member before the file's start, which reading would seek to (`OSError`)
                or member.header_offset < 0
                for member in members
            ):
                raise InvalidStateError(invalid)
            # The sizes the archive declares, which it may lie about: a member that unpacks
            # into more is cut there, and then fails its CRC (`BadZipFile`).
            if max_size is not None and sum(member.file_size for member in members) > max_size:
                msg = main_view.tr("its data takes more than {size} MiB once unpacked")
                raise InvalidStateError(msg.format(size=f"{max_size / 1024**2:g}"))
            views = archive.getinfo(VIEWS_NAME)
            try:
                # not `archive.read`: it unpacks the whole member before cutting it
                with archive.open(views) as member:
                    data = read_json(member.read(views.file_size))
            except ValueError as error:  # also covers bytes that aren't text
                raise InvalidStateError(invalid) from error
            data = main_view.state_data_from_file(data)
            main_view.check_state_data(data)
            # before the model's data is replaced: a job writing to it would write into the
            # study opened (see `Jobs`), so it stops once its open fails too
            jobs, mark = main_view.jobs, main_view._mark_saved  # noqa: SLF001 (the main view's study, which only the core and backends keep)
            signals = opening.enter_context(jobs._replacing_study(mark))  # noqa: SLF001 (the jobs of the study replaced)
            with tempfile.TemporaryDirectory(
                prefix="composeui-", dir=scratch_directory()
            ) as directory:
                # the member is named after the model's file, never a path of the archive's
                archive.extract(model.data_name, directory)
                model.open_data(Path(directory, model.data_name))
            replacing = opening.pop_all()  # until the views are the opened study's too
    except _BAD_ARCHIVE_ERRORS as error:
        raise InvalidStateError(invalid) from error
    # checked above, so it can't fail now that the model has changed
    with replacing:
        main_view.load_state_data(data)
    main_view.state_filepath = path
    main_view._remember_study_file(path)  # noqa: SLF001 (the main view's study, which only the core and backends keep)
    _tell_opened(main_view, model, path, name, signals, saves_in_place=saves_in_place)


def _tell_opened(  # noqa: PLR0913 (the study opened, and what to tell of it)
    main_view: MainView,
    model: Model | None,
    path: Path,
    name: str,
    signals: ExitStack[Any],
    *,
    saves_in_place: bool | None,
) -> None:
    """Emit `loaded` for the study opened from `path`, then `signals`; warn of what it left out.

    The study is open, also when a callback raises: it is marked saved and its warning comes
    all the same, and an `InvalidStateError` isn't one of a file that can't open, which the
    callers of `open_study` take for nothing changed.
    """
    opened = _OPENED.get()
    if opened is not None:
        opened.append(path)
    try:
        with starting_study(main_view.jobs), signals:
            if model is not None:
                model.loaded()
            main_view.loaded.emit()
    except InvalidStateError as error:
        msg = "a callback raised, with the study open"
        raise RuntimeError(msg) from error
    finally:
        try:
            main_view._mark_saved()  # noqa: SLF001 (what `loaded`'s callbacks set too)
        finally:
            main_view._tell_left_out(path, name, saves_in_place=saves_in_place)  # noqa: SLF001 (after `loaded`, which may notify too)
