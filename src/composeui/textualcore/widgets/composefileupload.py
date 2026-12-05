from __future__ import annotations

import os
import shlex
from pathlib import Path
from typing import TYPE_CHECKING, Optional
from urllib.parse import urlparse
from urllib.request import url2pathname

from textual.containers import Horizontal
from textual.widgets import Button, Label

from composeui.core._views.files import dropped_files
from composeui.core.signal import Signal
from composeui.textualcore.widgets.composefilepathinput import file_picker, files_picker

if TYPE_CHECKING:
    from textual import events


def pasted_paths(text: str) -> Optional[tuple[Path, ...]]:
    """Get the paths that a terminal pastes for files dropped on it; None for other text.

    Each path absolute and existing: quoted or with its spaces escaped, as a shell takes it,
    or a ``file://`` URL. On Windows, a backslash separates folders, so only quotes count.
    """
    on_windows = os.name == "nt"
    try:
        parts = shlex.split(text, posix=not on_windows)
    except ValueError:  # an unclosed quote: not paths
        return None
    paths: list[Path] = []
    for part in parts:
        name = part.strip('"') if on_windows else part
        if name.startswith("file://"):
            # which decodes its escapes, such as %20: once only, a name may hold a %
            name = url2pathname(urlparse(name).path)
        path = Path(name)
        if not path.is_absolute() or not path.exists():
            return None
        paths.append(path)
    return tuple(paths) or None


class ComposeFileUpload(Horizontal):
    """A button picking a file with textual-fspicker's picker, then the file's name.

    With `multiple`, the picker marks several files of one folder (`ComposeFilesOpen`). With
    `drop_area`, the paths that a terminal pastes while the button has the focus, as it does
    for files dropped on it, give the files that `dropped_files` keeps; other text does
    nothing.
    """

    DEFAULT_CSS = """
    ComposeFileUpload {
        height: auto;
        & > Label {
            padding: 1;
        }
    }
    """

    def __init__(self) -> None:
        self.button = Button()
        self.name_label = Label(markup=False)
        super().__init__(self.button, self.name_label)
        #: the file types the picker offers, by name, as the view's `extensions`
        self.extensions: dict[str, tuple[str, ...]] = {}
        #: whether the picker gives several files, as the view's `multiple`
        self.multiple = False
        #: whether the paths pasted give files, as the view's `drop_area`
        self.drop_area = False
        #: the files picked, in the order given: one without `multiple`
        self.files_picked: Signal[tuple[Path, ...]] = Signal()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        title = str(self.button.label)
        if self.multiple:
            self.app.push_screen(files_picker(self.extensions, title), self._pick)
        else:
            self.app.push_screen(file_picker("", self.extensions, title), self._pick)

    def on_paste(self, event: events.Paste) -> None:
        if not self.drop_area:
            return
        paths = pasted_paths(event.text)
        files = (
            None if paths is None else dropped_files(paths, self.extensions, multiple=self.multiple)
        )
        if files is not None:
            event.stop()
            self.files_picked.emit(files)

    def _pick(self, picked: Path | tuple[Path, ...] | None) -> None:
        if picked is not None:
            self.files_picked.emit(picked if isinstance(picked, tuple) else (picked,))
        self.button.focus()
