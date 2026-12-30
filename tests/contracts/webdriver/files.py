"""The files that the user gives the app, and those that it gives, on the web."""

from __future__ import annotations

import mimetypes
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

from tests.contracts.driver.files import GivenFile
from tests.contracts.support import are_jobs_over
from tests.contracts.webdriver.actions import WebActions
from tests.contracts.webdriver.base import _view_id
from tests.webcore.support import _element

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator
    from pathlib import Path

    from composeui.core.view import DownloadView, FileUploadView


class WebFiles(WebActions):
    def upload_text(self, view: FileUploadView) -> str:
        return _element(self._page(), f"{_view_id(view)}-name").text

    async def upload(self, view: FileUploadView, *files: Path) -> None:
        assert self._client is not None
        (button, picker) = self._controls(view)
        if "disabled" in button.attributes or not files:  # the browser sends nothing
            return
        address = picker.attributes["hx-post"]
        assert address is not None
        assert len(files) == 1 or "multiple" in picker.attributes
        sent = [
            ("file", (path.name, path.read_bytes(), mimetypes.guess_type(path.name)[0]))
            for path in files
        ]
        assert self._client.post(address, files=sent).status_code == 200

    @asynccontextmanager
    async def downloading(self, view: DownloadView) -> AsyncGenerator[list[GivenFile], None]:
        assert self._client is not None
        main_view = self._main_view
        assert main_view is not None
        given: list[GivenFile] = []
        await self.click_button(view)
        yield given
        await self.wait_until(lambda: are_jobs_over(main_view))
        for tag, link in _element(self._page(), "cui-downloads").descendants:
            if tag == "a":
                assert link["href"] is not None
                content = self._client.get(link["href"]).content
                given.append(GivenFile(link["download"] or "", content))
