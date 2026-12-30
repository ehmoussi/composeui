"""The files that the user gives the app, and those that it gives, on Qt."""

from __future__ import annotations

import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TYPE_CHECKING
from unittest import mock

from qtpy.QtCore import Qt
from qtpy.QtWidgets import QFileDialog

from composeui.qtcore.widgets.qfileupload import QFileUpload
from tests.contracts.driver.files import GivenFile
from tests.contracts.qtdriver.base import QtBase, _widget
from tests.contracts.support import are_jobs_over

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from composeui.core.view import DownloadView, FileUploadView, View


class QtFiles(QtBase):
    def upload_text(self, view: FileUploadView) -> str:
        return str(_upload(view).name.text())

    async def upload(self, view: FileUploadView, *files: Path) -> None:
        # the system's own dialogs, which a test can't work: they give what the user picks
        picked = [str(path) for path in files]
        pick_one = mock.patch.object(
            QFileDialog, "getOpenFileName", return_value=("".join(picked[:1]), "")
        )
        pick_several = mock.patch.object(QFileDialog, "getOpenFileNames", return_value=(picked, ""))
        with pick_one, pick_several:
            self._qtbot.mouseClick(_upload(view).button, Qt.MouseButton.LeftButton)

    @asynccontextmanager
    async def downloading(self, view: DownloadView) -> AsyncGenerator[list[GivenFile], None]:
        main_view = self._main_view
        assert main_view is not None
        given: list[GivenFile] = []
        saved: list[Path] = []
        with tempfile.TemporaryDirectory() as folder:

            def ask(_parent: object, _title: str, name: str, *_args: object) -> tuple[str, str]:
                saved.append(Path(folder, name))
                return str(saved[-1]), ""

            with mock.patch.object(QFileDialog, "getSaveFileName", ask):
                self._qtbot.mouseClick(_widget(view), Qt.MouseButton.LeftButton)
                yield given
                self._qtbot.waitUntil(lambda: are_jobs_over(main_view), timeout=10_000)
            given += [GivenFile.saved_as(path) for path in saved]


def _upload(view: View) -> QFileUpload:
    widget = _widget(view)
    assert isinstance(widget, QFileUpload)
    return widget
