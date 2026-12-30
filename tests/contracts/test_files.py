"""The rules of the files given to the app, and of those that it gives, on every backend."""

from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import TYPE_CHECKING

import pytest
from typing_extensions import override

from composeui.core.view import (
    ButtonView,
    CheckBoxView,
    DownloadedFile,
    DownloadView,
    FileUploadView,
    MainView,
    StreamContent,
    child,
    define_view,
)

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

    from composeui.core.view import UploadedFile
    from tests.contracts.driver import Driver


@define_view
class _FilesMainView(MainView):
    dataset: FileUploadView = child(FileUploadView, extensions={"CSV": (".csv",)})
    shapes: FileUploadView = child(FileUploadView, multiple=True)
    export: DownloadView = child(DownloadView, text="Export", filename="out/../report é.csv")
    has_report: CheckBoxView = child(CheckBoxView, text="Report")
    #: beside the download's, which its job disables
    note: ButtonView = child(ButtonView, text="Note")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.status_bar.timeout = 0  # no timer clearing "Saved" after the test


async def _download(driver: Driver, view: DownloadView) -> tuple[str, bytes] | None:
    """Click `view`'s button, and get the name and the content of the file given, if any."""
    async with driver.downloading(view) as given:
        pass
    assert len(given) <= 1
    return given[0] if given else None


@pytest.mark.asyncio
async def test_an_upload_gives_the_file_that_the_user_picks_and_shows_its_name(
    driver: Driver, tmp_path: Path
) -> None:
    view = _FilesMainView()
    dataset = view.dataset
    uploads: list[UploadedFile] = []
    dataset.uploaded.connect(uploads.append)
    flows, levels = tmp_path / "flows.csv", tmp_path / "levels [m] é.csv"
    flows.write_text("1,2", encoding="utf-8")
    levels.write_text("3", encoding="utf-8")

    async with driver.open(view):
        assert driver.upload_text(dataset) == "No file chosen"
        await driver.upload(dataset)  # canceled
        assert (dataset.file, uploads) == (None, [])

        await driver.upload(dataset, flows)
        assert [(file.name, file.size, file.media_type) for file in uploads] == [
            ("flows.csv", 3, "text/csv")
        ]
        assert dataset.file == uploads[0]
        assert uploads[0].path.read_text(encoding="utf-8") == "1,2"
        assert driver.upload_text(dataset) == "flows.csv"

        await driver.upload(dataset, levels)
        assert [file.name for file in uploads[1:]] == ["levels [m] é.csv"]
        assert dataset.file == uploads[1]
        assert driver.upload_text(dataset) == "levels [m] é.csv"
        await driver.upload(dataset)  # canceled: the last one stays
        assert (dataset.file, len(uploads)) == (uploads[1], 2)


@pytest.mark.asyncio
async def test_an_upload_shows_the_file_and_the_texts_that_code_gives_it_and_reports_nothing(
    driver: Driver, tmp_path: Path
) -> None:
    view = _FilesMainView()
    dataset = view.dataset
    uploads: list[UploadedFile] = []
    dataset.uploaded.connect(uploads.append)
    dataset.files_uploaded.connect(uploads.extend)
    flows = tmp_path / "flows.csv"
    flows.write_text("1,2", encoding="utf-8")

    async with driver.open(view):
        await driver.upload(dataset, flows)
        given = uploads[0]
        async with driver.by_code():
            dataset.empty_text = "Nothing yet"
        assert driver.upload_text(dataset) == "flows.csv"
        async with driver.by_code():
            dataset.clear()
        assert driver.upload_text(dataset) == "Nothing yet"
        async with driver.by_code():
            dataset.files = (given,)
        assert driver.upload_text(dataset) == "flows.csv"
        assert len(uploads) == 2


@pytest.mark.asyncio
async def test_an_upload_of_several_files_gives_them_together_and_shows_how_many(
    driver: Driver, tmp_path: Path
) -> None:
    view = _FilesMainView()
    shapes = view.shapes
    given: list[tuple[UploadedFile, ...]] = []
    shapes.files_uploaded.connect(given.append)
    roads = [tmp_path / "roads.shp", tmp_path / "roads.dbf"]
    for path in roads:
        path.write_text(path.name, encoding="utf-8")

    async with driver.open(view):
        await driver.upload(shapes, *roads)
        assert [[file.name for file in files] for files in given] == [["roads.shp", "roads.dbf"]]
        assert [file.path.read_text(encoding="utf-8") for file in shapes.files] == [
            "roads.shp",
            "roads.dbf",
        ]
        assert driver.upload_text(shapes) == "2 files"
        async with driver.by_code():
            shapes.files_text = "{count} parts"
        assert driver.upload_text(shapes) == "2 parts"

        await driver.upload(shapes, roads[1])
        assert [file.name for file in given[1]] == ["roads.dbf"]
        assert driver.upload_text(shapes) == "roads.dbf"


@pytest.mark.asyncio
async def test_a_disabled_upload_takes_no_file(driver: Driver, tmp_path: Path) -> None:
    view = _FilesMainView()
    dataset = view.dataset
    flows = tmp_path / "flows.csv"
    flows.write_text("1,2", encoding="utf-8")

    async with driver.open(view):
        async with driver.by_code():
            dataset.is_enabled = False
        await driver.upload(dataset, flows)
        assert dataset.file is None
        async with driver.by_code():
            dataset.is_enabled = True
        await driver.upload(dataset, flows)
        assert dataset.file is not None


@pytest.mark.asyncio
async def test_a_download_gives_the_file_that_its_content_makes(
    driver: Driver, tmp_path: Path
) -> None:
    view = _FilesMainView()
    export = view.export
    written = tmp_path / "written.csv"
    written.write_bytes(b"from a path")
    name = "report é.csv"  # without the folder that `filename` has

    async with driver.open(view):
        assert await _download(driver, export) is None  # it has no `content` yet
        async with driver.by_code():
            export.content = lambda: b"a,b\n1,2\n"
        assert await _download(driver, export) == (name, b"a,b\n1,2\n")
        async with driver.by_code():
            export.content = lambda: written
        assert await _download(driver, export) == (name, b"from a path")
        assert written.exists()  # the app's own file stays
        async with driver.by_code():
            export.content = lambda: StreamContent(lambda sink: sink.write(b"streamed"))
        assert await _download(driver, export) == (name, b"streamed")
        async with driver.by_code():
            export.content = lambda: DownloadedFile("run 3.txt", b"third", "text/plain")
        assert await _download(driver, export) == ("run 3.txt", b"third")


@pytest.mark.asyncio
async def test_a_download_is_enabled_while_its_condition_holds_and_says_why_it_fails(
    driver: Driver,
) -> None:
    view = _FilesMainView()
    export = view.export

    def fail() -> bytes:
        msg = "no run"
        raise ValueError(msg)

    async with driver.open(view):
        async with driver.by_code():
            export.content = lambda: b"1"
            export.enabled_if = lambda: view.has_report.is_checked
        assert driver.button_text(export) == "Export (off)"
        assert await _download(driver, export) is None
        await driver.toggle(view.has_report)
        assert driver.button_text(export) == "Export"
        assert await _download(driver, export) == ("report é.csv", b"1")

        async with driver.by_code():
            export.content = fail
        assert await _download(driver, export) is None
        assert view.notification.message == "Can't make the file: no run."
        assert driver.button_text(export) == "Export"


@contextmanager
def _set_after(event: threading.Event) -> Generator[None, None, None]:
    """Set `event` after the block, even when a check of it fails: a job waits for it."""
    try:
        yield
    finally:
        event.set()


@pytest.mark.asyncio
async def test_a_download_made_in_a_job_disables_its_button_until_the_file_is_made(
    driver: Driver,
) -> None:
    view = _FilesMainView()
    export = view.export
    started, release = threading.Event(), threading.Event()

    def make() -> bytes:
        started.set()
        assert release.wait(30)
        return b"late"

    async with driver.open(view):
        async with driver.by_code():
            export.in_job = True
            export.content = make
        async with driver.downloading(export) as given:
            with _set_after(release):
                await driver.wait_until(started.is_set)
                async with driver.by_code():
                    pass
                assert driver.button_text(export) == "Export (off)"
                assert driver.button_text(view.note) == "Note"  # the page still takes clicks
        assert given == [("report é.csv", b"late")]
        assert driver.button_text(export) == "Export"
