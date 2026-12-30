"""The files that the user gives the app, and those that it gives: what a driver does."""

from __future__ import annotations

from typing import TYPE_CHECKING, NamedTuple, Protocol

if TYPE_CHECKING:
    from contextlib import AbstractAsyncContextManager
    from pathlib import Path

    from composeui.core.view import DownloadView, FileUploadView


#: the keys of the views that these actions work
VIEWS = frozenset({"download", "file_upload"})


class GivenFile(NamedTuple):
    """A file that the app gave the user."""

    name: str
    content: bytes

    @classmethod
    def saved_as(cls, path: Path) -> GivenFile:
        """Read the file that the user saved as `path`, under the name offered."""
        return cls(path.name, path.read_bytes())


class FilesDriver(Protocol):
    def upload_text(self, view: FileUploadView) -> str:
        """Read what `view` shows beside its button."""
        ...

    async def upload(self, view: FileUploadView, *files: Path) -> None:
        """Click `view`'s button, maybe disabled, and pick `files`; none cancels the choice."""
        ...

    def downloading(self, view: DownloadView) -> AbstractAsyncContextManager[list[GivenFile]]:
        """Click `view`'s button, maybe disabled, and save the file given, under its own name.

        The list holds the file at the end of the block, which waits for the jobs that make it
        and write it; it stays empty when the app gives none.
        """
        ...
