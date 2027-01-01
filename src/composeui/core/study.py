"""A study: the views' state and the model's data, started, saved and opened together.

Without data of its own in the model (`Model.data_name` is None), a study is the views'
state as JSON (`MainView.save_state`). With it, a study is a zip archive of the views'
state (`views.json`) and the model's file, so the two are never saved or opened apart.
"""

from __future__ import annotations

import gc
import io
import os
import shutil
import tempfile
import time
import zipfile
import zlib
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import IO, TYPE_CHECKING, Any, Optional

from composeui.core._files import go_on, partial_path, scratch_directory
from composeui.core._json import digest_json, read_json, write_json
from composeui.core._turns import EndlessWaitError
from composeui.core.jobs import starting_study
from composeui.core.model import InvalidStateError
from composeui.core.translation import T

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterator

    from composeui.core.model import Model, PinnedData
    from composeui.core.view import MainView

__all__ = ["open_study", "save_study"]

#: the views' state inside a study's archive, with its versions (`MainView.file_data`)
VIEWS_NAME = "views.json"
#: what reading a damaged archive can raise
BAD_ARCHIVE_ERRORS = (zipfile.BadZipFile, zlib.error, EOFError)
#: the compression methods a study's archive may use: what `save_study` writes. `zipfile`
#: unpacks a bzip2 or LZMA member whole, whatever size is read, so a few bytes of one can
#: unpack into gigabytes; another method it can't unpack at all (`NotImplementedError`)
_COMPRESSIONS = frozenset({zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED})
#: the bytes copied between two looks at whether the user canceled: about 0.1 s to compress
_COPIED_AT_ONCE = 1024**2
#: a member's flags that `zipfile` won't read: encrypted, without a password, and patched
#: data or strong encryption, which raise `NotImplementedError`
_UNREADABLE_FLAGS = 0x1 | 0x20 | 0x40

#: what Save and the autosave show of an `UnsavableStateError`, whose field the app's log names
UNSAVABLE_MESSAGE = T("Can't save the study: an internal error occurred.")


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

    Raises a `TypeError` that names the field whose value a study can't hold, or that Open would
    refuse: the file stays as it was.
    """
    if not has_data(model):
        main_view.save_state(path)
        main_view._remember_study_file(path)  # noqa: SLF001 (the main view's study, which only the core and backends keep)
        main_view._mark_saved()  # noqa: SLF001 (the main view's study, which only the core and backends keep)
        return
    saving = StudySaving(main_view, model, path)
    saving.write()
    saving.finish()


class StudySaving:
    """A study being saved: read as it is made, written by `write`, saved once `finish` is called.

    `write` alone can run in a thread. The app can go on meanwhile: what it changes isn't in
    the file, and counts as unsaved. With `pins`, the model's data is copied by `write` too, as
    it was then, if the model can (`Model._pin_data`): the data that `save_data` writes otherwise,
    at once.
    """

    def __init__(
        self, main_view: MainView, model: Model | None, path: Path, *, pins: bool = False
    ) -> None:
        self._main_view = main_view
        self._path = path
        #: `finish` saves it whole: the app's own `save_state` may read its views
        self._is_app_s = not has_data(model) and main_view._has_own_file("save_state")  # noqa: SLF001 (the main view's file)
        self._data: tuple[str, PinnedData] | None = None
        if self._is_app_s:
            return
        self._modified: int | None = None
        self._number = main_view._study_number  # noqa: SLF001 (the main view's study, which only the core and backends keep)
        # before the data is copied: a write between them counts as unsaved, rather than lost
        self._version = main_view._data_version()  # noqa: SLF001 (the main view's study, which only the core and backends keep)
        self._digested = main_view._digested_state()  # noqa: SLF001 (the main view's study, which only the core and backends keep)
        self._digest = ""
        self._views, self._check_opens = main_view._data_to_save()  # noqa: SLF001 (the main view's study, which only the core and backends keep)
        if model is not None and model.data_name is not None:
            pinned = model._pin_data() if pins else None  # noqa: SLF001 (the model's data, which only the core reads)
            self._data = (model.data_name, _CopiedData(model) if pinned is None else pinned)

    def write(self, check: Callable[[], None] = go_on) -> None:
        """Write the file. `check` is called between two steps: what it raises stops them.

        Written beside the file, then renamed over it: a save that fails leaves the old one. Raises
        `UnsavableStateError` for a value that Open would refuse.
        """
        if self._is_app_s:
            return
        path = self._path.resolve()
        try:
            check()
            self._check_opens(check)
            check()
            self._digest = digest_json(self._digested, check=check)
            check()
            views = write_json(self._views, outer=1, check=check)
            check()
            with partial_path(path) as partial:
                if self._data is None:
                    with partial.open("w") as file:
                        file.write(views)
                else:
                    self._write_archive(partial, views, *self._data, check)
                check()
                if path.exists():
                    shutil.copymode(path, partial)
                self._modified = partial.stat().st_mtime_ns
                partial.replace(path)
        finally:
            self.release()

    def release(self) -> None:
        """Let go of the data's copy; `write` does it."""
        data, self._data = self._data, None
        if data is not None:
            data[1].release()

    @staticmethod
    def _write_archive(
        partial: Path, views: str, name: str, data: PinnedData, check: Callable[[], None]
    ) -> None:
        with tempfile.TemporaryDirectory(prefix="composeui-", dir=scratch_directory()) as directory:
            data_path = Path(directory, name)
            data.write(data_path, check)
            check()
            with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED) as archive:
                content = views.encode()
                member = zipfile.ZipInfo(VIEWS_NAME, time.localtime()[:6])
                member.compress_type, member.file_size = zipfile.ZIP_DEFLATED, len(content)
                _pack(archive, member, io.BytesIO(content), check)
                member = zipfile.ZipInfo.from_file(data_path, name)
                member.compress_type = zipfile.ZIP_DEFLATED
                _pack(archive, member, data_path.open("rb"), check)

    def finish(self) -> bool:
        """Take the study as saved in its file, as it was read; on the main thread.

        Returns False once the app's code opened or started another study: the file isn't its own.
        """
        main_view = self._main_view
        if self._is_app_s:
            save_study(main_view, None, self._path)
            return True
        if self._number != main_view._study_number:  # noqa: SLF001 (the main view's study, which only the core and backends keep)
            return False
        main_view.state_filepath = self._path
        main_view._remember_study_file(self._path, self._modified)  # noqa: SLF001 (the main view's study, which only the core and backends keep)
        main_view._mark_saved((self._digest, self._version))  # noqa: SLF001 (the main view's study, which only the core and backends keep)
        return True


def _pack(
    archive: zipfile.ZipFile,
    member: zipfile.ZipInfo,
    source: IO[bytes],
    check: Callable[[], None],
) -> None:
    """Write the content of `source`, which it closes, as a `member` of the archive."""
    with source, archive.open(member, "w") as target:
        _copy(source, target, check)


def _copy(source: IO[bytes], target: IO[bytes], check: Callable[[], None]) -> None:
    """Copy a file, calling `check` before each part of it."""
    while True:
        check()
        part = source.read(_COPIED_AT_ONCE)
        if len(part) == 0:
            return
        target.write(part)


def _fill_views(main_view: MainView, data: Any) -> None:
    with _collecting_later():
        main_view.load_state_data(data)


class _CopiedData:
    """The data of a model that only the main thread may read, copied into a file at once."""

    def __init__(self, model: Model) -> None:
        self._directory = tempfile.TemporaryDirectory(prefix="composeui-", dir=scratch_directory())
        self._path = Path(self._directory.name, model.data_name or "")
        try:
            model._write_data(self._path)  # noqa: SLF001 (the model's data, which only the core reads)
        except BaseException:
            self.release()
            raise

    def write(self, path: Path, check: Callable[[], None] = go_on) -> None:
        del check  # a rename
        self._path.replace(path)

    def release(self) -> None:
        self._directory.cleanup()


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
    `InvalidStateError` or `OSError` comes as the cause of a `RuntimeError`, as the file isn't
    refused.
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
    if not has_data(model):
        main_view.load_state(path)
        main_view._remember_study_file(path)  # noqa: SLF001 (the main view's study, which only the core and backends keep)
        _tell_opened(main_view, model, path, name, ExitStack(), saves_in_place=saves_in_place)
        return
    opening = StudyOpening(main_view, model, path, max_size=max_size)
    try:
        opening.read()
        opening.finish(name, saves_in_place=saves_in_place)
    finally:
        opening.release()


class StudyOpening:
    """A study being opened: read by `read`, then put in the views and the model by `finish`.

    `read` alone can run in a thread: it changes nothing. Call `release` in the end.
    """

    def __init__(
        self, main_view: MainView, model: Model | None, path: Path, *, max_size: int | None = None
    ) -> None:
        self._main_view = main_view
        self._model = model
        self._path = path
        self._max_size = max_size
        self._invalid = f"it isn't a valid {main_view.extension} file"
        #: `finish` opens it whole: the app's own `load_state` sets its views
        self._is_app_s = not has_data(model) and main_view._has_own_file("load_state")  # noqa: SLF001 (the main view's file)
        self._modified = 0
        self._views: Any = None
        self._directory: tempfile.TemporaryDirectory[str] | None = None
        #: what puts the data read in the model; None if its `open_data` reads it, in `finish`
        self._replace_data: Callable[[], None] | None = None

    def read(self, check: Callable[[], None] = go_on) -> None:
        """Read the file. `check` is called between two steps: what it raises stops them."""
        if self._is_app_s:
            return
        # the file opened first: one that can't be read raises its own `OSError`
        with self._path.open("rb") as file:
            self._modified = os.fstat(file.fileno()).st_mtime_ns
            if self._model is None or self._model.data_name is None:
                self._views = self._read_views(file.read())
            else:
                with self._refusing_damaged():  # the data too can be an archive
                    self._read_archive(file, self._model.data_name, check)
                    check()
                    assert self._directory is not None  # which holds the data
                    data_path = Path(self._directory.name, self._model.data_name)
                    self._replace_data = self._model._read_apart(data_path, check)  # noqa: SLF001 (the model's data, which only the core reads)

    @contextmanager
    def _refusing_damaged(self) -> Iterator[None]:
        try:
            yield
        except BAD_ARCHIVE_ERRORS as error:
            raise InvalidStateError(self._invalid) from error

    def _read_views(self, text: bytes) -> Any:
        try:
            return read_json(text)
        except ValueError as error:  # also covers bytes that aren't text
            raise InvalidStateError(self._invalid) from error

    def _read_archive(self, file: IO[bytes], data_name: str, check: Callable[[], None]) -> None:
        with _archive(file, self._invalid) as archive:
            members = archive.infolist()
            if sorted(member.filename for member in members) != sorted(
                [VIEWS_NAME, data_name]
            ) or any(
                member.compress_type not in _COMPRESSIONS
                or member.flag_bits & _UNREADABLE_FLAGS
                # a member before the file's start, which reading would seek to (`OSError`)
                or member.header_offset < 0
                for member in members
            ):
                raise InvalidStateError(self._invalid)
            # The sizes the archive declares, which it may lie about: a member that unpacks
            # into more is cut there, and then fails its CRC (`BadZipFile`).
            size = sum(member.file_size for member in members)
            if self._max_size is not None and size > self._max_size:
                msg = self._main_view.tr("its data takes more than {size} MiB once unpacked")
                raise InvalidStateError(msg.format(size=f"{self._max_size / 1024**2:g}"))
            views = archive.getinfo(VIEWS_NAME)
            # not `archive.read`: it unpacks the whole member before cutting it
            with archive.open(views) as member:
                self._views = self._read_views(member.read(views.file_size))
            check()
            self._directory = tempfile.TemporaryDirectory(
                prefix="composeui-", dir=scratch_directory()
            )
            # the member is named after the model's file, never a path of the archive's
            unpacked = Path(self._directory.name, data_name)
            with archive.open(data_name) as member, unpacked.open("wb") as target:
                _copy(member, target, check)

    def finish(
        self,
        name: str,
        *,
        saves_in_place: bool | None = None,
        placed: Callable[[], None] = go_on,
    ) -> None:
        """Open what `read` read, on the main thread; see `open_named_study`.

        `placed` is called with the study in place, before the callbacks of `loaded`.
        """
        main_view, model = self._main_view, self._model
        if self._is_app_s:
            placed()
            open_named_study(main_view, model, self._path, name, saves_in_place=saves_in_place)
            return
        data = main_view.state_data_from_file(self._views)
        signals: ExitStack[Any] = ExitStack()
        if self._directory is None:
            _fill_views(main_view, data)
        else:
            assert model is not None  # which the data is of
            assert model.data_name is not None  # as above
            with main_view._checking_once():  # noqa: SLF001 (the main view's study, which only the core and backends keep)
                with _collecting_later():
                    main_view.check_state_data(data)
                # before the model's data is replaced: a job writing to it would write into the
                # study opened (see `Jobs`), so it stops once its open fails too. Until the views
                # are the opened study's too
                jobs, mark = main_view.jobs, main_view._mark_saved  # noqa: SLF001 (the main view's study, which only the core and backends keep)
                with jobs._replacing_study(mark) as signals:  # noqa: SLF001 (the jobs of the study replaced)
                    if self._replace_data is None:
                        with self._refusing_damaged():
                            model.open_data(Path(self._directory.name, model.data_name))
                    else:
                        self._replace_data()
                    # checked above, so it can't fail now that the model has changed
                    _fill_views(main_view, data)
        main_view.state_filepath = self._path
        main_view._remember_study_file(self._path, self._modified)  # noqa: SLF001 (the main view's study, which only the core and backends keep)
        placed()
        _tell_opened(main_view, model, self._path, name, signals, saves_in_place=saves_in_place)

    def release(self) -> None:
        """Remove what `read` unpacked."""
        if self._directory is not None:
            self._directory.cleanup()


@contextmanager
def _collecting_later() -> Generator[None]:
    """Pause Python's garbage collection while a study's values are made and set.

    It reads all the values again each time that their number grows by a quarter: half the time
    that a table of 200,000 rows takes to open. None of them is garbage yet.
    """
    was_enabled = gc.isenabled()
    gc.disable()
    try:
        yield
    finally:
        # not by a count of the pauses: of two at once, on the web, the first to end resumes it
        if was_enabled:
            gc.enable()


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
    all the same, and an `InvalidStateError` or an `OSError` isn't one of a file that can't open,
    which the callers of `open_study` take for nothing changed.
    """
    opened = _OPENED.get()
    if opened is not None:
        opened.append(path)
    try:
        with starting_study(main_view.jobs), signals:
            if model is not None:
                model.loaded()
            main_view.loaded.emit()
    except (InvalidStateError, OSError) as error:
        msg = "a callback raised, with the study open"
        raise RuntimeError(msg) from error
    finally:
        try:
            main_view._mark_saved()  # noqa: SLF001 (what `loaded`'s callbacks set too)
        finally:
            main_view._tell_left_out(path, name, saves_in_place=saves_in_place)  # noqa: SLF001 (after `loaded`, which may notify too)
