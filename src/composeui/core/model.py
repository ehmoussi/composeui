"""The model: the app's data beside its views, saved and opened with them in a study."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar, Protocol

from composeui.core._files import go_on
from composeui.core.signal import Signal
from composeui.core.translation import T

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from typing_extensions import Unpack

__all__ = ["DatabaseVersionError", "InvalidStateError", "Model", "RefusedError"]

#: what a `DatabaseVersionError` says, also to a server's users, who can't restart the app
DATABASE_VERSION_MESSAGE = T(
    "Another version of the app updated the data."
    " Restart the app, or ask the person who runs it to."
)


class InvalidStateError(ValueError):
    """A saved study, or a database's file, that can't be opened.

    The views and the model are left unchanged.
    """


class RefusedError(Exception):
    """A change the model refused, changing nothing.

    Its message tells the user why, as written in the code (`View.refusing` translates it),
    or translated already by a view's `tr`.
    """


class DatabaseVersionError(RefusedError):
    """A read or a write refused: another version of the app updated the database's file.

    This process opened the file at another version, and its queries can misread the tables, or
    write wrong rows. It has to restart, with the app's new version. A write is rolled back.
    When the app doesn't catch the error, its window or page tells the user to restart the app.
    Textual does for a job's, and ends the app with this message for another callback's.
    """


class PinnedData(Protocol):
    """A model's data as it was at an instant, to copy from another thread (`Model._pin_data`)."""

    def write(self, path: Path, check: Callable[[], None] = go_on) -> None:
        """Write the pinned data into the file `path`, as `Model.save_data` does.

        `check` is called between its steps: what it raises stops them.
        """

    def release(self) -> None:
        """Release what pins the data; called once, written or not."""


class _CopiedByApp:
    """The copy of the data that `Model.data_writer` made."""

    def __init__(self, write: Callable[[Path], None]) -> None:
        self._write: Callable[[Path], None] | None = write

    def write(self, path: Path, check: Callable[[], None] = go_on) -> None:
        del check  # the app's own code, in one step
        assert self._write is not None  # not released yet
        self._write(path)

    def release(self) -> None:
        self._write = None  # with the copy it holds


class Model:
    """The app's data beside its views, given to the callbacks asking for `model`.

    A model with data of its own names its file in `data_name`. The study is then saved as
    an archive of the views' state and that file (see `composeui.core.study`). New, Open
    and Save reach the model through the methods below. Without a `data_name`, Save and
    Open don't call `save_data` and `open_data`, and the study stays the views' JSON.
    """

    #: the model's file inside a saved study; None for a model with nothing to save
    data_name: ClassVar[str | None] = None

    @property
    def signals(self) -> list[Signal[Unpack[tuple[Any, ...]]]]:
        """Get the model's signals: its attributes that are one, unless a subclass adds some.

        The app gives them the main view and the model, as it does the views' own signals. A
        callback that asks for `main_view` or `model` by name gets it.
        """
        return [value for value in vars(self).values() if isinstance(value, Signal)]

    @property
    def data_version(self) -> int:
        """Get a number that changes with every change of the data, 0 by default.

        `MainView.has_unsaved_changes` compares it with the one the study was saved with.
        A model with data of its own (`data_name`) changes it as its data changes:
        `DatabaseModel` counts its committed writes, but not those of the jobs started with
        the study (as the app starts, New, Open), which the next start makes again.
        """
        return 0

    def new(self) -> None:
        """Start the data of a new study."""

    def save_data(self, path: Path) -> None:
        """Write the data into the file `path`, on the main thread: with `data_writer`, if any."""
        writer = self.data_writer()
        if writer is not None:
            writer(path)

    def open_data(self, path: Path) -> None:
        """Replace the data with the file `path`'s, on the main thread: with `data_reader`, if any.

        Raises `InvalidStateError`, leaving the data unchanged, for a file that doesn't fit.
        """
        replace = self.data_reader(path)
        if replace is not None:
            replace()

    def data_writer(self) -> Callable[[Path], None] | None:
        """Copy the data, and return what writes the copy into a file, in another thread.

        Override it for data that takes long to write, so that Save and the autosave don't freeze
        the window. It runs on the main thread, and what it returns gets the file's path in a
        thread of its own: it reads no view, and only the copy, as the app can change the data
        meanwhile. By default, None: `save_data` writes the data, on the main thread, as it does
        for a subclass that overrides it.
        """
        return None

    def data_reader(self, path: Path) -> Callable[[], None] | None:
        """Read the file `path`, in another thread, and return what replaces the data with it.

        Override it for data that takes long to read, so that Open doesn't freeze the window. It
        runs in a thread of its own: it reads no view, and leaves the data as it is, since the user
        can still cancel. What it returns runs on the main thread, and must not fail: the study
        before is already gone. Raises `InvalidStateError` for a file that doesn't fit. By default,
        None: `open_data` reads the file, on the main thread, as it does for a subclass that
        overrides it.
        """
        return None

    def _is_used(self, apart: str, direct: str) -> bool:
        """Tell whether the method `apart` still does all that `direct` does.

        Only if its class knows the one of `direct`: a subclass or a mixin can override
        `save_data` alone, for a field of its own that `data_writer` doesn't know.
        """

        def definer(name: str) -> type:
            return next(cls for cls in type(self).__mro__ if name in vars(cls))

        return issubclass(definer(apart), definer(direct))

    def _write_apart(self) -> Callable[[Path], None] | None:
        """Get what `data_writer` returns, unless `save_data` must write the file."""
        return self.data_writer() if self._is_used("data_writer", "save_data") else None

    def _read_apart(
        self, path: Path, check: Callable[[], None] = go_on
    ) -> Callable[[], None] | None:
        """Get what `data_reader` returns, unless `open_data` must read the file.

        `check` stops it once the user canceled, by what it raises: only ComposeUI's own reader
        calls it.
        """
        del check
        return self.data_reader(path) if self._is_used("data_reader", "open_data") else None

    def _write_data(self, path: Path) -> None:
        """Write the data into the file `path` now, with the method that Save uses."""
        writer = self._write_apart()
        if writer is None:
            self.save_data(path)
        else:
            writer(path)

    def _replace_data(self, path: Path) -> None:
        """Replace the data with the file `path`'s now, with the method that Open uses."""
        replace = self._read_apart(path)
        if replace is None:
            self.open_data(path)
        else:
            replace()

    def _data_revision(self) -> int:
        """Get a number that changes with every change of the data, the study's start's too.

        An autosave copies the data again when it changed. `data_version` by default.
        """
        return self.data_version

    def _pin_data(self) -> PinnedData | None:
        """Pin the data as it is now, for an autosave's thread to copy; None if it can't.

        `save_data` is then called on the main thread instead.
        """
        writer = self._write_apart()
        return None if writer is None else _CopiedByApp(writer)

    def _follows_others(self) -> bool:
        """Tell whether other sessions' writes reach this one, e.g. a shared database's."""
        return False

    def _take_others_changes(self) -> list[Callable[[], None]]:
        """Take the changes other sessions made since the last call, e.g. to a shared database.

        Each is a call that emits it. On the session's own thread, at its requests or its
        toolkit's timer (`Jobs._catch_up`): no other session's write calls it.
        """
        return []

    def loaded(self) -> None:
        """React once New or Open has put both the views and the data in place.

        `MainView.loaded` is emitted next, so the views' callbacks read the data in place.
        """

    def close(self) -> None:
        """Release what the data holds (files, connections); the app is done with it."""
