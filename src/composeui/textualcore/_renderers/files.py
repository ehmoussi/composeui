"""Textual file, folder and upload fields."""

from __future__ import annotations

import functools
from typing import TYPE_CHECKING, Any, ClassVar, TypeVar

from textual.content import Content
from typing_extensions import Protocol, override

from composeui.core._views.base import finish_edit
from composeui.core._views.files import upload_summary
from composeui.core.renderer import ViewLike
from composeui.core.view import UploadedFile
from composeui.textualcore._renderers.inputs import InputViewLike
from composeui.textualcore.textualrenderer import TextualWidgetRenderer
from composeui.textualcore.widgets.composefilepathinput import ComposeFilePathInput, PickerKind
from composeui.textualcore.widgets.composefileupload import ComposeFileUpload

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable
    from pathlib import Path

    from composeui.core.signal import Signal, SignalNoArgs


def _has_any_extension(filepath: Path, extensions: tuple[str, ...]) -> bool:
    return any(filepath.name.endswith(extension) for extension in extensions)


#: the texts of the web's list of the server's files, which Textual doesn't show
_SERVER_LIST_TEXTS = (
    "parent_folder_text",
    "cancel_text",
    "unreadable_folder_text",
    "partial_folder_text",
)


#: what `path` reads and the message a form row's log shows, which the field doesn't show
_PATH_CHECKS = ("restrict_to_roots", "normalize_text", "outside_roots_text")


class PathInputViewLike(InputViewLike, Protocol):
    server_roots: tuple[Path, ...]
    base_folder: Path | None
    browse_text: str
    path_picked: Signal[Path]

    def path_text(self, path: Path) -> str: ...


class FilePathInputViewLike(PathInputViewLike, Protocol):
    extensions: dict[str, tuple[str, ...]]
    has_reload: bool
    reload_text: str
    reload_clicked: SignalNoArgs


TPathView = TypeVar("TPathView", bound=PathInputViewLike)


def _start_folder(base_folder: Path | None, roots: tuple[Path, ...]) -> Path | None:
    """Get where a picker opens while its field is empty (see `PathInputMixin.start_folder`)."""
    return base_folder.expanduser() if base_folder is not None else (roots[0] if roots else None)


class _TextualPathInputRenderer(TextualWidgetRenderer[TPathView, ComposeFilePathInput]):
    """A field typing a path, then a "…" button opening textual-fspicker's picker."""

    _marks_invalid = True
    #: what its picker picks
    _kind: ClassVar[PickerKind] = "file"

    def __init__(self, view: TPathView) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "text": self._refresh_text,
                "placeholder": self._refresh_placeholder,
                "browse_text": self._refresh_browse_text,
                "server_roots": self._refresh_server_roots,
                "base_folder": self._refresh_base_folder,
                # the web's list of the server's files only
                **dict.fromkeys(_SERVER_LIST_TEXTS, lambda _view, _widget, _value: None),
                # read by `path`; a form row's log shows the message
                **dict.fromkeys(_PATH_CHECKS, lambda _view, _widget, _value: None),
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = ComposeFilePathInput(kind=self._kind)
            self._rendered_object.input.value_changed.connect(self._update_text)
            self._rendered_object.input.value_submitted.connect(self._editing_finished)
            self._rendered_object.path_picked.connect(self._pick)

    @staticmethod
    def _refresh_text(_view: TPathView, rendered_object: ComposeFilePathInput, value: str) -> None:
        rendered_object.input.set_value(value)

    @staticmethod
    def _refresh_placeholder(
        _view: TPathView, rendered_object: ComposeFilePathInput, value: str
    ) -> None:
        rendered_object.input.placeholder = value

    @staticmethod
    def _refresh_browse_text(
        _view: TPathView, rendered_object: ComposeFilePathInput, value: str
    ) -> None:
        rendered_object.browse_button.tooltip = Content(value)
        rendered_object.picker_title = value

    # each called before the view holds `value`: its `start_folder` would read the old one
    @staticmethod
    def _refresh_server_roots(
        view: TPathView, rendered_object: ComposeFilePathInput, value: tuple[Path, ...]
    ) -> None:
        rendered_object.start_folder = _start_folder(view.base_folder, value)

    @staticmethod
    def _refresh_base_folder(
        view: TPathView, rendered_object: ComposeFilePathInput, value: Path | None
    ) -> None:
        rendered_object.base_folder = value
        rendered_object.start_folder = _start_folder(value, view.server_roots)

    def _update_text(self, text: str) -> None:
        with self.taking_text():
            self._view.text = text
        self._view.text_changed.emit(self._view.text)
        self._view.text_edited.emit(self._view.text)

    def _editing_finished(self) -> None:
        finish_edit(self._view)
        self._view.editing_finished.emit()

    def _pick(self, path: Path) -> None:
        # a picked path changes the text, but the user didn't type it
        text = self._view.path_text(path)
        with self.stop_refresh():
            self._view.text = text
        self._view.text_changed.emit(self._view.text)
        self._view.path_picked.emit(path)


class TextualFilePathInputRenderer(_TextualPathInputRenderer[FilePathInputViewLike]):
    """A field typing a file's path, then a "…" button opening textual-fspicker's picker."""

    def __init__(self, view: FilePathInputViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "extensions": self._refresh_extensions,
                "has_reload": self._refresh_has_reload,
                "reload_text": self._refresh_reload_text,
                # the web's only: Textual picks the user's file, without a copy
                "upload_folder": self._ignore,
            }
        )

    def _ignore(
        self, _view: FilePathInputViewLike, _rendered_object: object, _value: object
    ) -> None:
        pass

    @override
    def render(self) -> None:
        is_new = self._rendered_object is None
        super().render()
        if is_new:
            assert self._rendered_object is not None
            self._rendered_object.reload_pressed.connect(self._view.reload_clicked.emit)

    @staticmethod
    def _refresh_extensions(
        _view: FilePathInputViewLike,
        rendered_object: ComposeFilePathInput,
        value: dict[str, tuple[str, ...]],
    ) -> None:
        rendered_object.extensions = dict(value)

    @staticmethod
    def _refresh_has_reload(
        _view: FilePathInputViewLike, rendered_object: ComposeFilePathInput, value: bool
    ) -> None:
        rendered_object.reload_button.display = value

    @staticmethod
    def _refresh_reload_text(
        _view: FilePathInputViewLike, rendered_object: ComposeFilePathInput, value: str
    ) -> None:
        rendered_object.reload_button.tooltip = Content(value)


class FileUploadViewLike(ViewLike, Protocol):
    extensions: dict[str, tuple[str, ...]]
    multiple: bool
    drop_area: bool
    browse_text: str
    empty_text: str
    files_text: str
    files: tuple[UploadedFile, ...]

    def take_files(self, files: Iterable[UploadedFile]) -> None: ...


class TextualFileUploadRenderer(TextualWidgetRenderer[FileUploadViewLike, ComposeFileUpload]):
    """A button opening textual-fspicker's picker, then the file's name: never a copy.

    With `drop_area`, the button also takes the paths that a terminal pastes for files dropped
    on it (`ComposeFileUpload`); a terminal shows no area, nor its texts.
    """

    def __init__(self, view: FileUploadViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "browse_text": self._refresh_browse_text,
                "empty_text": functools.partial(self._refresh_name, "empty_text"),
                "files_text": functools.partial(self._refresh_name, "files_text"),
                "files": functools.partial(self._refresh_name, "files"),
                "extensions": self._refresh_extensions,
                "multiple": self._refresh_multiple,
                "drop_area": self._refresh_drop_area,
                # a terminal shows no area: the button takes the paths pasted
                "drop_text": lambda _view, _widget, _value: None,
                "drop_hint_text": lambda _view, _widget, _value: None,
                # the web's only: here, the file needs no upload
                "uploading_text": lambda _view, _widget, _value: None,
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = ComposeFileUpload()
            self._rendered_object.files_picked.connect(self._take_paths)

    def _take_paths(self, paths: tuple[Path, ...]) -> None:
        self._view.take_files(UploadedFile.of_path(path) for path in paths)

    @staticmethod
    def _refresh_browse_text(
        _view: FileUploadViewLike, rendered_object: ComposeFileUpload, value: str
    ) -> None:
        rendered_object.button.label = value

    @staticmethod
    def _refresh_name(
        name: str, view: FileUploadViewLike, rendered_object: ComposeFileUpload, value: object
    ) -> None:
        # called before the view holds the value
        rendered_object.name_label.update(upload_summary(view, name, value))

    @staticmethod
    def _refresh_extensions(
        _view: FileUploadViewLike,
        rendered_object: ComposeFileUpload,
        value: dict[str, tuple[str, ...]],
    ) -> None:
        rendered_object.extensions = dict(value)

    @staticmethod
    def _refresh_multiple(
        _view: FileUploadViewLike, rendered_object: ComposeFileUpload, value: bool
    ) -> None:
        rendered_object.multiple = value

    @staticmethod
    def _refresh_drop_area(
        _view: FileUploadViewLike, rendered_object: ComposeFileUpload, value: bool
    ) -> None:
        rendered_object.drop_area = value


class SavePathInputViewLike(PathInputViewLike, Protocol):
    extensions: dict[str, tuple[str, ...]]
    confirms_overwrite: bool
    replace_question_text: str
    replace_text: str
    cancel_text: str

    def remember_pick(self, path: Path) -> None: ...


class TextualSavePathInputRenderer(_TextualPathInputRenderer[SavePathInputViewLike]):
    """A field typing a path to save a file to, then a "…" button opening a save picker.

    textual-fspicker's, asking before replacing a file (see `ComposeFilePathInput`). The
    view remembers a file the user agreed to replace (`remember_pick`).
    """

    _kind = "save"

    def __init__(self, view: SavePathInputViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "extensions": self._refresh_extensions,
                "confirms_overwrite": self._refresh_widget("confirms_overwrite"),
                "replace_question_text": self._refresh_widget("replace_question"),
                "replace_text": self._refresh_widget("replace_text"),
                "cancel_text": self._refresh_widget("cancel_text"),
                # the web's list only
                **dict.fromkeys(
                    ("file_name_text", "save_text"), lambda _view, _widget, _value: None
                ),
            }
        )

    @override
    def _pick(self, path: Path) -> None:
        # the widget asked about a file that exists, unless `confirms_overwrite` is off
        self._view.remember_pick(path)
        super()._pick(path)

    @staticmethod
    def _refresh_widget(
        name: str,
    ) -> Callable[[SavePathInputViewLike, ComposeFilePathInput, Any], None]:
        """Get a handler giving the widget's attribute `name` the view's value."""
        return lambda _view, widget, value: setattr(widget, name, value)

    @staticmethod
    def _refresh_extensions(
        _view: SavePathInputViewLike,
        rendered_object: ComposeFilePathInput,
        value: dict[str, tuple[str, ...]],
    ) -> None:
        rendered_object.extensions = dict(value)


class TextualFolderPathInputRenderer(_TextualPathInputRenderer[PathInputViewLike]):
    """A field typing a folder's path, then a "…" button opening textual-fspicker's picker."""

    _kind = "folder"

    def __init__(self, view: PathInputViewLike) -> None:
        super().__init__(view)
        # the web's list of the server's folders only
        self._refresh_dispatcher["choose_folder_text"] = lambda _view, _widget, _value: None
