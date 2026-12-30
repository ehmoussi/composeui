"""The files that the user gives the app, and those that it gives, on Textual."""

from __future__ import annotations

import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TYPE_CHECKING

from textual import events
from textual.widgets import Input
from textual_fspicker import FileSave
from textual_fspicker.base_dialog import FileSystemPickerScreen
from textual_fspicker.parts import DirectoryNavigation
from textual_fspicker.parts.directory_navigation import DirectoryEntry

from composeui.textualcore.widgets.composefileupload import ComposeFileUpload
from tests.contracts.driver.files import GivenFile
from tests.contracts.support import are_jobs_over
from tests.contracts.textualdriver.base import TextualBase, _widget
from tests.textualcore.support import _wait_for_screen

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from composeui.core.view import DownloadView, FileUploadView, View


class TextualFiles(TextualBase):
    def upload_text(self, view: FileUploadView) -> str:
        return str(_upload(view).name_label.render())

    async def upload(self, view: FileUploadView, *files: Path) -> None:
        assert self._pilot is not None
        button = _upload(view).button
        await self._click(button)
        if button.is_disabled:
            assert not self._is_picking()
            return
        await _wait_for_screen(self._pilot, FileSystemPickerScreen, DirectoryNavigation)
        if not files:
            await self._press("escape")
        elif len(files) == 1:
            await self._name(str(files[0]))
        else:
            await self._mark(files)
        await self.wait_until(lambda: not self._is_picking())
        async with self.by_code():
            pass

    @asynccontextmanager
    async def downloading(self, view: DownloadView) -> AsyncGenerator[list[GivenFile], None]:
        assert self._pilot is not None
        main_view = self._main_view
        assert main_view is not None
        given: list[GivenFile] = []
        await self._click(_widget(view))
        yield given
        await self.wait_until(lambda: are_jobs_over(main_view))
        async with self.by_code():
            pass
        if not self._is_picking():
            return
        await _wait_for_screen(self._pilot, FileSave, DirectoryNavigation)
        name = self._pilot.app.screen.query_one(Input).value
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, name)
            await self._name(str(path))
            await self.wait_until(lambda: not self._is_picking())
            # Textual closes the picker, then gives its answer, from a queue: a job may start
            async with self.by_code():
                pass
            await self.wait_until(lambda: are_jobs_over(main_view))
            given.append(GivenFile.saved_as(path))

    def _is_picking(self) -> bool:
        assert self._pilot is not None
        return isinstance(self._pilot.app.screen, FileSystemPickerScreen)

    async def _mark(self, files: tuple[Path, ...]) -> None:
        """Go to the folder of `files` in the picker, mark each one with Space, then open them."""
        assert self._pilot is not None
        (folder,) = {path.parent for path in files}
        await self._name(str(folder))
        screen = self._pilot.app.screen
        listed = screen.query_one(DirectoryNavigation)

        def entries() -> list[Path]:
            found = [listed.get_option_at_index(index) for index in range(listed.option_count)]
            return [entry.location for entry in found if isinstance(entry, DirectoryEntry)]

        await self.wait_until(lambda: set(files) <= set(entries()))  # a thread reads the folder
        await self._focus(listed)
        for path in files:
            for _ in entries():  # down, from the last entry to the first
                if listed.highlighted == entries().index(path):
                    break
                await self._press("down")
            assert listed.highlighted == entries().index(path)
            await self._press("space")
        await self._focus(screen.query_one(Input))
        await self._press("enter")

    async def _name(self, text: str) -> None:
        """Name a file in the picker, pasted over the name that it offers, then pick it."""
        assert self._pilot is not None
        await self._focus(self._pilot.app.screen.query_one(Input))
        await self._press("ctrl+shift+a")
        self._pilot.app.post_message(events.Paste(text))
        await self._press("enter")


def _upload(view: View) -> ComposeFileUpload:
    widget = _widget(view)
    assert isinstance(widget, ComposeFileUpload)
    return widget
