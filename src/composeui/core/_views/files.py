"""The views that take paths and files, and what a download writes."""

from __future__ import annotations

import io
import mimetypes
import os
import re
import shutil
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import (
    TYPE_CHECKING,
    BinaryIO,
    Optional,
    Protocol,
    Union,
    cast,
)

import attrs
from typing_extensions import override

from composeui.core._files import partial_path as _partial_path
from composeui.core._views.base import (
    OMIT,
    SESSION,
    UI_TEXT,
    LogType,
    View,
    define_view,
    emit_if_made,
)
from composeui.core._views.inputs import InputMixin
from composeui.core.signal import Signal, SignalNoArgs
from composeui.core.translation import (
    T,
)

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from typing_extensions import Buffer

    from composeui.core._views.main import MainView
    from composeui.core.jobs import Job


def is_within_roots(path: Path, roots: Iterable[Path]) -> bool:
    """Whether `path` is one of `roots`, or inside one, once resolved (``~``, ``..``, links)."""
    try:
        try:
            # strict: a loop of links, or a NUL character, raises on every Python and OS
            resolved = path.expanduser().resolve(strict=True)
        except FileNotFoundError:  # a file still to come: the links above it followed
            resolved = path.expanduser().resolve()
        resolved_roots = [root.expanduser().resolve() for root in roots]
    # a loop of links raises RuntimeError before 3.13, a NUL character ValueError
    except (OSError, RuntimeError, ValueError):
        return False
    return any(resolved == root or root in resolved.parents for root in resolved_roots)


def path_of_text(text: str, base_folder: Optional[Path]) -> Path:
    """Get the path `text` names: a relative one from `base_folder`, ``~`` expanded, if any."""
    path = Path(text)
    if base_folder is None:
        return path
    path = path.expanduser()
    return path if path.is_absolute() else base_folder.expanduser() / path


def text_of_path(path: Path, base_folder: Optional[Path]) -> str:
    """Get the text naming `path`: relative to `base_folder` when inside it, else as is.

    Inside it as written, or once both are resolved: a dialog may give the path with the
    links of `base_folder` followed.
    """
    if base_folder is None:
        return str(path)
    base = base_folder.expanduser()
    for folder, inside in ((base, path), (base.resolve(), path.resolve())):
        if inside == folder or folder in inside.parents:
            return str(inside.relative_to(folder))
    return str(path)


@define_view
class PathInputMixin(InputMixin):
    """A path typed in the field or picked with the "…" button beside it.

    What `FilePathInputMixin` and `FolderPathInputMixin` share: `text` holds the path as
    typed, and `path` reads it as a path. With `server_roots`, the web's button lists the
    server's folders in them, and the field holds the path picked there. With
    `base_folder`, a relative text names a path in that folder, and a path picked in it
    shows relative to it.
    """

    #: the folders of the server that the web's "…" lists, and nothing outside them. On
    #: Qt and Textual, the dialog opens in the first one while the field is empty, and the
    #: user can leave it, unless `restrict_to_roots`.
    server_roots: tuple[Path, ...] = attrs.field(default=(), metadata={OMIT: True})
    #: whether `path` keeps to `server_roots` on Qt and Textual too, as on the web: e.g. an
    #: app that serves the same folders to the users of each backend
    restrict_to_roots: bool = attrs.field(default=False, metadata={OMIT: True})
    #: rewrites the field's text before `path` reads it, e.g. a Windows path typed under WSL
    #: into the path of its Linux mount; the field still shows the text as typed. It reads a
    #: picked path's text too: it returns a path of the system as it is
    normalize_text: Optional[Callable[[str], str]] = attrs.field(
        default=None, metadata={OMIT: True}
    )
    #: the folder of a relative path, e.g. a study's, rather than the process's working
    #: folder: `path` and the check of `server_roots` read the text from it, and the
    #: dialog opens in it while the field is empty. Changed, the text stays, and `path`
    #: reads it from the new folder.
    base_folder: Optional[Path] = attrs.field(default=None, metadata={OMIT: True})
    #: the texts of the web's list of the server's files in `server_roots`
    parent_folder_text: str = attrs.field(default=T("Parent folder"), metadata={UI_TEXT: True})
    cancel_text: str = attrs.field(default=T("Cancel"), metadata={UI_TEXT: True})
    unreadable_folder_text: str = attrs.field(
        default=T("This folder can't be read."), metadata={UI_TEXT: True}
    )
    #: a form row's message for a path outside `server_roots`, where `path` keeps to them
    outside_roots_text: str = attrs.field(
        default=T("Choose a path in the allowed folders."), metadata={UI_TEXT: True}
    )
    #: the user picked a path with the "…" button, now in the field (relative to
    #: `base_folder` when inside it, but emitted whole); a typed path is reported as any
    #: text is (`text_edited`, `editing_finished`)
    path_picked: Signal[Path] = attrs.Factory(Signal[Path])
    #: whether `path` keeps to `server_roots`: set by the web, which lists only their files
    _keeps_to_roots: bool = attrs.field(
        default=False, init=False, repr=False, eq=False, metadata={OMIT: True}
    )

    @property
    def path(self) -> Optional[Path]:
        """Get the path the field holds, from `base_folder` if relative; None while empty.

        With `server_roots`, on the web or with `restrict_to_roots`, None too for a path
        typed outside them, symbolic links and ``..`` followed: the user can type any path.
        """
        path = self._typed_path()
        return None if path is None or self._is_outside_roots(path) else path

    def _typed_path(self) -> Optional[Path]:
        """Get the path the text names, `normalize_text` applied, roots unchecked."""
        text = self.text.strip()
        if self.normalize_text is not None and text != "":
            text = self.normalize_text(text).strip()
        return None if text == "" else path_of_text(text, self.base_folder)

    def _is_outside_roots(self, path: Path) -> bool:
        """Tell whether `path` is refused: `path` keeps to `server_roots`, and it's outside."""
        keeps_to_roots = self._keeps_to_roots or self.restrict_to_roots
        return (
            keeps_to_roots
            and bool(self.server_roots)
            and not is_within_roots(path, self.server_roots)
        )

    def _outside_roots_message(self) -> Optional[str]:
        """Get `outside_roots_text` while the field holds a path that `path` refuses, else None.

        A form row shows it under its field.
        """
        path = self._typed_path()
        if path is None or not self._is_outside_roots(path):
            return None
        return self.outside_roots_text

    def path_text(self, path: Path) -> str:
        """Get the text the field shows for `path`: relative to `base_folder` when inside it."""
        return text_of_path(path, self.base_folder)

    def start_folder(self) -> Optional[Path]:
        """Get the folder a dialog opens in while the field is empty, if any.

        `base_folder`, else the first of `server_roots`.
        """
        if self.base_folder is not None:
            return self.base_folder.expanduser()
        return self.server_roots[0] if self.server_roots else None


@define_view
class FilePathInputMixin(PathInputMixin):
    """A file's path, typed in the field or picked with the "…" button beside it.

    `text` holds the path as typed, and `path` reads it as a path. On Qt and Textual, the
    button opens the toolkit's file dialog. On the web, the browser's picker uploads the
    file. The field then holds the path of the session's copy, kept until the session
    ends. With `upload_folder`, the web keeps the file in that folder instead, as the
    app's own file. With `server_roots`, the web's button instead lists the files on the
    server in those folders, and the field holds the path of the file picked there, not
    a copy.
    With `has_reload`, a reload button beside them emits `reload_clicked`, e.g. to read
    the file again once it changed.
    """

    #: the file types the dialog offers, by name: ``{"CSV": (".csv",)}``; on the web, a
    #: file of another type is refused
    extensions: dict[str, tuple[str, ...]] = attrs.field(
        factory=dict[str, tuple[str, ...]], metadata={OMIT: True}
    )
    #: whether a button reads the file again; the app's setup, not study data
    has_reload: bool = attrs.field(default=False, metadata={OMIT: True})
    #: the folder that keeps the file the web's "…" uploads, under its own name, numbered
    #: if a file has it (``data-1.csv``): the app's, never removed by the session. None: a
    #: copy that the session keeps. Qt and Textual pick the user's file, without a copy.
    upload_folder: Optional[Path] = attrs.field(default=None, metadata={OMIT: True})
    #: the names of the "…" and reload buttons, as a tooltip and a screen reader show them
    browse_text: str = attrs.field(default=T("Choose a file"), metadata={UI_TEXT: True})
    reload_text: str = attrs.field(default=T("Reload"), metadata={UI_TEXT: True})
    partial_folder_text: str = attrs.field(
        default=T("This folder holds too many items to list them all: type the file's path."),
        metadata={UI_TEXT: True},
    )
    reload_clicked: SignalNoArgs = attrs.Factory(SignalNoArgs)


@attrs.frozen
class DownloadedFile:
    """A file that the app gives its user (`MainView.download`): its name, content and type."""

    #: the name offered for the file, without a folder
    filename: str
    #: the file's bytes, the path of a file that the app wrote, or what writes it
    content: Union[bytes, Path, StreamContent]
    #: what it holds, such as ``text/csv``
    media_type: str


@attrs.frozen
class StreamContent:
    """A file that the app writes as the user receives it: one too large to make first.

    `write` writes the file to the binary file it gets, in order: it can't seek. It runs
    later, on a thread of its own, once the user saves the file, and at most once: a
    second fetch of the file on the web fails. So it must not read or change a view or the
    model. Read what it needs where `StreamContent` is made, e.g. in a `DownloadView`'s
    `content`, and give it only those values. A write raises once the user no longer
    wants the file, e.g. the browser's download canceled: let the error through.
    """

    #: writes the file, e.g. with ``pyarrow.csv.CSVWriter(sink, schema)``
    write: Callable[[BinaryIO], object]


#: bytes a `DownloadSink` hands over at once: small writes are gathered, large ones cut
DOWNLOAD_CHUNK_SIZE = 256 * 1024


class DownloadCanceledError(Exception):
    """The file that a `StreamContent` writes is no longer wanted."""


class DownloadSink(io.RawIOBase):
    """The file that a `StreamContent` writes to, which hands its bytes over in pieces.

    `put` gets each piece, of `DOWNLOAD_CHUNK_SIZE` bytes but the last, as a copy: the
    writer may reuse its buffer. It raises `DownloadCanceledError` once the file is no
    longer wanted, so the writer stops at its next write. `close`, once the writer is
    done, hands over the last piece; `discard`, after it failed, drops it.
    """

    def __init__(self, put: Callable[[bytes], None]) -> None:
        super().__init__()
        self._put = put
        self._pending = bytearray()

    @override
    def writable(self) -> bool:
        return True

    @override
    def write(self, data: Buffer, /) -> int:
        view = memoryview(data).cast("B")
        self._pending += view
        while len(self._pending) >= DOWNLOAD_CHUNK_SIZE:
            piece = bytes(self._pending[:DOWNLOAD_CHUNK_SIZE])
            # cheap at the front: a bytearray moves its start
            del self._pending[:DOWNLOAD_CHUNK_SIZE]
            self._put(piece)
        return len(view)

    @override
    def close(self) -> None:
        """Hand over the last piece, then close; the writer may close it itself."""
        if not self.closed:
            piece = bytes(self._pending)
            self._pending.clear()
            self._put(piece)
        super().close()

    def discard(self) -> None:
        """Drop what wasn't handed over, and close: the file is incomplete."""
        self._pending.clear()
        super().close()


@attrs.frozen
class UploadedFile:
    """A file that the user gave to a `FileUploadView`, and where to read it."""

    #: the user's name for the file, as sent: to show, not to build a path with
    name: str
    #: its size in bytes
    size: int
    #: its type, such as ``text/csv``: what the browser says, not a check of the content;
    #: empty when unknown
    media_type: str
    #: the file to read
    path: Path
    #: whether `path` is a copy that the app's session owns, on the web, rather than the
    #: user's own file, on Qt and Textual
    is_temporary: bool = False

    @classmethod
    def of_path(cls, path: Path) -> UploadedFile:
        """Get the file that `path` names on this computer, without a copy."""
        return cls(path.name, path.stat().st_size, mimetypes.guess_type(path.name)[0] or "", path)


@define_view
class FileUploadMixin:
    """The fields of a file upload: the files the user gave, and `uploaded`.

    With `multiple`, the user gives several files at once, and `files_uploaded` gives them
    together. Qt and Textual give the user's own files. The web keeps the files of a choice in
    one folder, under their own names when every system can hold them: a file can name another
    one beside it.
    The web's copy of the files stays until the view's next upload or `clear`, and then
    until the main view's jobs are over, so a job can still read them. The end of the
    session removes them in any case. The files are not part of a study, but the session
    keeps them (`SESSION`).
    """

    #: the file types the picker offers, by name: ``{"CSV": (".csv",)}``; on the web, a
    #: file of another type is refused, and with it the files given together
    extensions: dict[str, tuple[str, ...]] = attrs.field(
        factory=dict[str, tuple[str, ...]], metadata={OMIT: True}
    )
    #: whether the user can give several files at once
    multiple: bool = attrs.field(default=False, metadata={OMIT: True})
    #: whether the view is an area that takes the files dropped on it, the button inside: on
    #: Qt from the file manager, on the web from the computer, and on Textual as the paths
    #: that a terminal pastes when the button has the focus. A folder gives its files of
    #: `extensions`, those of its folders too, the hidden ones left out, read up to
    #: `MAX_DROP_ENTRIES` files and folders; a file of another type refuses the drop, as do a
    #: folder that can't be read and more than one file without `multiple`
    drop_area: bool = attrs.field(default=False, metadata={OMIT: True})
    #: the area's text, before the button, with `drop_area`
    drop_text: str = attrs.field(default=T("Drop files here"), metadata={UI_TEXT: True})
    #: shown below `drop_text`, such as the types the area takes; nothing while empty
    drop_hint_text: str = attrs.field(default="", metadata={UI_TEXT: True})
    #: the button's text
    browse_text: str = attrs.field(default=T("Choose a file"), metadata={UI_TEXT: True})
    #: shown beside the button while the view holds no file; not in a drop area on the web,
    #: whose texts say what to drop
    empty_text: str = attrs.field(default=T("No file chosen"), metadata={UI_TEXT: True})
    #: shown beside the button while the view holds several files, ``{count}`` how many
    files_text: str = attrs.field(default=T("{count} files"), metadata={UI_TEXT: True})
    #: shown beside the button while the web uploads the file, when the button takes no click
    uploading_text: str = attrs.field(default=T("Uploading..."), metadata={UI_TEXT: True})
    #: the files the user gave last, in the order given; empty before the first, and after
    #: `clear`
    files: tuple[UploadedFile, ...] = attrs.field(
        factory=tuple[UploadedFile, ...], init=False, metadata={OMIT: True, SESSION: True}
    )
    #: the user gave a file, now in `file`; not emitted with `multiple`
    uploaded: Signal[UploadedFile] = attrs.Factory(Signal[UploadedFile])
    #: the user gave one or more files, now in `files`
    files_uploaded: Signal[tuple[UploadedFile, ...]] = attrs.Factory(
        Signal[tuple[UploadedFile, ...]]
    )

    @property
    def file(self) -> Optional[UploadedFile]:
        """Get the first of `files`, None while there is none: the file, without `multiple`."""
        return self.files[0] if self.files else None

    def take_file(self, file: UploadedFile) -> None:
        """Hold `file` as the user's own choice, as `take_files` does."""
        self.take_files((file,))

    def take_files(self, files: Iterable[UploadedFile]) -> None:
        """Hold `files` as the user's own choice, and emit `uploaded` and `files_uploaded`.

        `uploaded` only without `multiple`, which takes one file only.
        """
        given = tuple(files)
        if not given:
            msg = "A choice of files holds at least one file."
            raise ValueError(msg)
        if len(given) > 1 and not self.multiple:
            msg = "Several files need `multiple`."
            raise ValueError(msg)
        self.files = given
        if not self.multiple:
            self.uploaded.emit(given[0])
        # most views connect one of the two signals only: don't make the other
        emit_if_made(cast("View", self), "files_uploaded", given)

    def clear(self) -> None:
        """Hold no file; on the web, the session deletes its copies once the jobs are over."""
        self.files = ()


#: the most entries, files and folders, hidden ones too, that a drop reads in its folders,
#: on every backend: a folder as large as a disk would take minutes to read
MAX_DROP_ENTRIES = 10_000


class _LargeFolderError(Exception):
    """A drop's folders hold more than `MAX_DROP_ENTRIES` entries."""


def dropped_files(
    paths: Iterable[Path], extensions: Mapping[str, tuple[str, ...]], *, multiple: bool
) -> Optional[tuple[Path, ...]]:
    """Get the files that a drop of `paths` gives an upload; None if the upload refuses it.

    A file of a type outside `extensions` refuses the drop, as on the web. A folder gives
    its files of `extensions` and those of its folders, in the order of their names; never a
    hidden one, nor a folder's link, which can loop. More than one file needs `multiple`; a
    drop that gives no file is refused too, as is one with a folder that can't be read, or whose
    folders hold more than `MAX_DROP_ENTRIES` entries, which it stops reading there.
    """
    types = {t.lower() for ts in extensions.values() for t in ts}
    files: list[Path] = []
    read = [0]  # the entries read in the drop's folders, shared by them
    try:
        for path in paths:
            if path.is_dir():
                files.extend(_folder_files(path, types, read))
            elif path.is_file() and (not types or path.suffix.lower() in types):
                files.append(path)
            else:
                return None
    except (_LargeFolderError, OSError):
        return None
    if not files or (len(files) > 1 and not multiple):
        return None
    return tuple(files)


def _folder_files(folder: Path, types: set[str], read: list[int]) -> Iterator[Path]:
    """Get the files of `folder` and its folders of `types` (any if empty), but hidden ones.

    A folder gives its own files, then those of its folders, each in the order of their names.
    `read` counts the entries read, which raise `_LargeFolderError` past `MAX_DROP_ENTRIES`.
    A folder that can't be read raises `OSError`.
    """
    folders = [folder]  # those to read, the next one last
    while folders:
        with os.scandir(folders.pop()) as found:
            # an entry knows its type: a check of each file would ask the disk again, which is
            # slow on a network drive
            entries = list(found)
        read[0] += len(entries)
        if read[0] > MAX_DROP_ENTRIES:
            raise _LargeFolderError
        shown = sorted(
            (entry for entry in entries if not entry.name.startswith(".")),
            key=lambda entry: entry.name,
        )
        for entry in shown:
            if (not types or Path(entry.name).suffix.lower() in types) and entry.is_file():
                yield Path(entry.path)
        # never a folder's link, which can loop
        folders.extend(
            Path(entry.path) for entry in reversed(shown) if entry.is_dir(follow_symlinks=False)
        )


class _UploadShown(Protocol):
    """What an upload shows beside its button, read from a view or a backend's view-like."""

    @property
    def files(self) -> tuple[UploadedFile, ...]: ...
    @property
    def empty_text(self) -> str: ...
    @property
    def files_text(self) -> str: ...


def upload_summary(view: _UploadShown, name: str = "", value: object = None) -> str:
    """Get what an upload shows beside its button: `empty_text`, the file's name, or a count.

    With the view's field `name` read as `value`: a renderer refreshes before the view holds it.
    """
    texts: dict[str, object] = {
        "files": view.files,
        "empty_text": view.empty_text,
        "files_text": view.files_text,
    }
    if name in texts:
        texts[name] = value
    files = cast("tuple[UploadedFile, ...]", texts["files"])
    if not files:
        return cast("str", texts["empty_text"])
    if len(files) == 1:
        return files[0].name
    return cast("str", texts["files_text"]).format(count=len(files))


@define_view
class FolderPathInputMixin(PathInputMixin):
    """A folder's path, typed in the field or picked with the "…" button beside it.

    `text` holds the path as typed, and `path` reads it as a path. On Qt and Textual, the
    button opens the toolkit's folder dialog. The browser can't give the page a folder's
    path: on the web, the user types it, and the field has no button. With
    `server_roots`, the web's button lists the server's folders in them: a folder's item
    shows its folders, and "Choose this folder" puts the folder shown in the field.
    """

    #: the name of the "…" button, as a tooltip and a screen reader show it
    browse_text: str = attrs.field(default=T("Choose a folder"), metadata={UI_TEXT: True})
    #: the button of the web's list that picks the folder it shows
    choose_folder_text: str = attrs.field(default=T("Choose this folder"), metadata={UI_TEXT: True})
    partial_folder_text: str = attrs.field(
        default=T("This folder holds too many items to list them all: type the folder's path."),
        metadata={UI_TEXT: True},
    )


def with_extension(path: Path, extensions: Mapping[str, tuple[str, ...]]) -> Path:
    """Get `path` with the first of `extensions` added, unless it has one of them (any case)."""
    suffixes = [suffix for group in extensions.values() for suffix in group]
    if not suffixes or path.name.lower().endswith(tuple(s.lower() for s in suffixes)):
        return path
    return path.with_name(path.name + suffixes[0])


@define_view
class SavePathInputMixin(PathInputMixin):
    """A path to save a file to, typed in the field or picked with the "…" button beside it.

    `text` holds the path as typed, and `path` reads it as a path, with the first of
    `extensions` added if the name has none of them. On Qt and Textual, the button opens
    the toolkit's save dialog. The browser can't give the page a path: on the web, the
    user types it, and the field has no button. With `server_roots`, the web's button
    lists the server's folders in them and their files of `extensions`. A file's item
    takes its name, and "Save" picks the folder shown with the name typed. With
    `confirms_overwrite`, a file that exists is picked only once the user agrees to
    replace it, and `is_replace_agreed` remembers it, for `MainView.write_file` not to ask
    again at save time.
    """

    #: the file types the dialog offers, by name: ``{"PDF": (".pdf",)}``; the first one is
    #: added to a name that has none of them
    extensions: dict[str, tuple[str, ...]] = attrs.field(
        factory=dict[str, tuple[str, ...]], metadata={OMIT: True}
    )
    #: whether the user agrees to replace a file that exists, before it's picked
    confirms_overwrite: bool = attrs.field(default=True, metadata={OMIT: True})
    #: the name of the "…" button, as a tooltip and a screen reader show it
    browse_text: str = attrs.field(default=T("Save as"), metadata={UI_TEXT: True})
    partial_folder_text: str = attrs.field(
        default=T("This folder holds too many items to list them all: type the file's path."),
        metadata={UI_TEXT: True},
    )
    #: the texts of the web's list: the box of the file's name, and the button saving it
    file_name_text: str = attrs.field(default=T("File name"), metadata={UI_TEXT: True})
    save_text: str = attrs.field(default=T("Save"), metadata={UI_TEXT: True})
    #: the question before replacing a file, its ``{name}`` the file's, and its answer
    replace_question_text: str = attrs.field(
        default=T("{name} already exists. Replace it?"), metadata={UI_TEXT: True}
    )
    replace_text: str = attrs.field(default=T("Replace"), metadata={UI_TEXT: True})
    #: the file that exists which the user agreed to replace in the picker, if any
    _agreed_path: Optional[Path] = attrs.field(
        default=None, init=False, repr=False, eq=False, metadata={OMIT: True}
    )

    @property
    @override
    def path(self) -> Optional[Path]:
        """Get the path the field holds, the first extension added; None while it's empty.

        On the web, with `server_roots`, None too for a path typed outside them.
        """
        path = super().path
        return None if path is None else with_extension(path, self.extensions)

    @property
    def is_replace_agreed(self) -> bool:
        """Tell whether the user agreed in the picker to replace the file `path` names.

        False once the field holds another path, e.g. typed since.
        """
        path, agreed = self.path, self._agreed_path
        return path is not None and agreed is not None and path.resolve() == agreed.resolve()

    def remember_pick(self, path: Path) -> None:
        """Remember the path picked in the picker: a file that exists, the user agreed to replace.

        The renderers call it as the picker picks `path`, before the field shows it.
        """
        self._agreed_path = path if self.confirms_overwrite and path.exists() else None


@define_view
class SavePathInputView(SavePathInputMixin, View):
    """A path to save a file to, e.g. a report: typed, or picked from a save dialog."""

    _renderer_key = "save_path_input"


@define_view
class FolderPathInputView(FolderPathInputMixin, View):
    """A folder's path, e.g. where to write results: typed, or picked from a folder dialog."""

    _renderer_key = "folder_path_input"


@define_view
class FilePathInputView(FilePathInputMixin, View):
    """A file's path, e.g. a data file to read: typed, or picked from a file dialog."""

    _renderer_key = "file_path_input"


@define_view
class FileUploadView(FileUploadMixin, View):
    """A button with which the user gives the app a file, then the file's name.

    With `drop_area`, an area around them also takes the files that the user drops on it.
    """

    _renderer_key = "file_upload"


def _publish(partial: Path, path: Path) -> None:
    """Replace `path` with the whole file `partial`, as one step, keeping `path`'s mode."""
    if path.exists():
        shutil.copymode(path, partial)
    partial.replace(path)


def save_download(
    main_view: MainView, path: Path, content: Union[bytes, Path, StreamContent]
) -> None:
    """Write a download's `content` to `path`, which the user chose, and say how it went.

    For a backend that asks where to save a `MainView.download`. A failure leaves `path` as
    it was. A `StreamContent` writes in a job, the app staying responsive; New, Open and
    closing the app cancel it.
    """
    if isinstance(content, StreamContent):
        _save_stream(main_view, path, content)
        return
    target = path.resolve()
    try:
        with _partial_path(target) as partial:
            if isinstance(content, Path):
                shutil.copyfile(content, partial)
            else:
                partial.write_bytes(content)
            _publish(partial, target)
    except OSError as error:
        failed = main_view.tr("Can't save to {name}: {error}.")
        main_view.notify(failed.format(name=path.name, error=error), LogType.ERROR)
        return
    main_view.status_bar.show_message(main_view.tr("Saved {name}.").format(name=path.name))


def _save_stream(main_view: MainView, path: Path, content: StreamContent) -> None:
    """Write a `StreamContent` to `path` in a job, and say how it went."""
    job = main_view.jobs.start(_write_stream, content, path)
    # the texts of `save_download`, so that a translation says both
    saved = main_view.tr("Saved {name}.")
    failed = main_view.tr("Can't save to {name}: {error}.")

    def report(is_written: bool) -> None:
        if is_written:
            main_view.status_bar.show_message(saved.format(name=path.name))

    def report_failure(error: Exception) -> None:
        main_view.notify(failed.format(name=path.name, error=error), LogType.ERROR)

    job.finished.connect(report)
    job.failed.connect(report_failure)


def _write_stream(job: Job[bool], content: StreamContent, path: Path) -> bool:
    """Write a `StreamContent` to `path`, in a job; tell if it wrote it.

    A job canceled (New, Open, closing the app) stops at the writer's next write. Stopped,
    or failed, it leaves the file `path` as it was.
    """
    path = path.resolve()
    with _partial_path(path) as partial:
        with partial.open("wb") as file:

            def put(piece: bytes) -> None:
                if job.is_canceled:
                    raise DownloadCanceledError
                file.write(piece)

            sink = DownloadSink(put)
            try:
                content.write(cast("BinaryIO", sink))
                sink.close()
            except Exception:
                sink.discard()
                # the writer may have raised its own error for ours, e.g. Arrow's
                if job.is_canceled:
                    return False
                raise
        _publish(partial, path)
    return True


#: the first characters that make a spreadsheet run a CSV cell as a formula (OWASP's
#: "CSV Injection"), full-width ones included, which a Japanese spreadsheet runs too
FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r", "\n", "\uff1d", "\uff0b", "\uff0d", "\uff20")
#: a cut before a formula's start, each in a group. A cut is where a spreadsheet can start a
#: cell inside one: a ";", where a spreadsheet whose lists take ";", as in France, cuts a CSV
#: line, the quotes of a cell ignored; a carriage return alone, which pandas writes unquoted
#: before Python 3.12, and a spreadsheet reads as a new line. A line break is never the start:
#: a carriage return is a cut, found then even after another (no regex of Polars looks ahead),
#: and a text's "\r\n" stays as it is
CUT_FORMULA = "([;\r])([=+\\-@\t\uff1d\uff0b\uff0d\uff20])"
_CUT_FORMULA = re.compile(CUT_FORMULA)


def escaped_formula(text: str) -> str:
    """Get `text` as a spreadsheet reads it, as text: a ``'`` before each formula's start.

    A formula starts the text, or follows a ``;`` or a carriage return (`CUT_FORMULA`).
    """
    if ";" in text or "\r" in text:
        text = _CUT_FORMULA.sub(r"\1'\2", text)
    return "'" + text if text.startswith(FORMULA_STARTS) else text


def _write_csv(job: Optional[Job[bool]], chunks: Iterator[str], path: Path) -> bool:
    """Write a large table's CSV, as `SourceTableView.csv_chunks` gives it, in a job or not.

    A job canceled (New, Open, closing the app) stops. Stopped, or failed (e.g. a cell the
    source can't read, a full disk), it leaves the file `path` as it was. Tell if it wrote it.
    """
    path = path.resolve()
    with _partial_path(path) as partial:
        with partial.open("w", encoding="utf-8", newline="") as file:
            for chunk in chunks:
                if job is not None and job.is_canceled:
                    return False
                file.write(chunk)
        _publish(partial, path)
    return True
