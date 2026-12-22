"""A study's files in a table, whose path widget follows each row's kind, and a summary saved.

Shared by the backend tests of `CellWidget.path_by` and the test of `write_file`.
"""

from __future__ import annotations

import functools
from pathlib import Path

from attrs import Factory
from typing_extensions import override

from composeui.core.view import (
    ButtonView,
    CellWidget,
    HorizontalView,
    LogType,
    MainView,
    SavePathInputView,
    T,
    TableView,
    child,
    define_view,
)

#: the kinds of the study's files, as the Kind column shows them
INPUT_FILE, INPUT_FOLDER, OUTPUT_FILE, OUTPUT_FOLDER = (
    "Input file",
    "Input folder",
    "Output file",
    "Output folder",
)
KIND, PATH = 1, 2


def path_widget(study: Path) -> CellWidget:
    """Get the Path column's widget: by the row's kind, from the study's folder."""
    roots = (study,)
    return CellWidget.path_by(
        KIND,
        {
            INPUT_FILE: CellWidget.file_path(server_roots=roots),
            INPUT_FOLDER: CellWidget.folder_path(server_roots=roots),
            OUTPUT_FILE: CellWidget.save_path({"Text": (".txt",)}, server_roots=roots),
            OUTPUT_FOLDER: CellWidget.folder_path(server_roots=roots),
        },
        base_folder=study,
    )


@define_view
class SummaryRow(HorizontalView):
    """Where to save the summary of the table, and the button saving it."""

    file: SavePathInputView = child(SavePathInputView, extensions={"Text": (".txt",)})
    save: ButtonView = child(ButtonView, text=T("Save summary"))


def write_summary(path: Path, rows: list[list[str]]) -> None:
    """Write `rows` to the text file `path`: a line per row, its cells separated by tabs."""
    path.write_text("".join("\t".join(cells) + "\n" for cells in rows), encoding="utf-8")


@define_view
class StudyInputsMainView(MainView):
    app_title = T("Study Inputs")
    extension = ".studyinputs"

    files: TableView = child(
        TableView,
        headers=["Name", "Kind", "Path"],
        rows=[
            ["Mesh", INPUT_FILE, "inputs/mesh.med"],
            ["Materials", INPUT_FOLDER, "inputs/materials"],
            ["Report", OUTPUT_FILE, "report.txt"],
            ["Results", OUTPUT_FOLDER, "results"],
        ],
        editable_columns=[KIND, PATH],
        cell_widgets={
            KIND: CellWidget.combobox([INPUT_FILE, INPUT_FOLDER, OUTPUT_FILE, OUTPUT_FOLDER])
        },
    )
    summary: SummaryRow = Factory(SummaryRow)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.show_study(Path.cwd())
        self.summary.file.placeholder = self.tr("summary.txt")
        self.summary.save.clicked.connect(self.save_summary)

    def show_study(self, study: Path) -> None:
        """Read the paths from the folder `study`, and list it on the web."""
        self.files.cell_widgets = {**self.files.cell_widgets, PATH: path_widget(study)}
        self.summary.file.base_folder = study
        self.summary.file.server_roots = (study,)

    def save_summary(self) -> None:
        """Write the rows shown now to the summary's file, asking first over a file that exists."""
        if self.summary.file.path is None:
            self.status_bar.show_message(self.tr("Type or pick where to save the summary."))
            return
        # the rows as the user sees them now: an answer that comes later writes these
        rows = [list(cells) for cells in self.files.rows]
        self.write_file(self.summary.file, functools.partial(self._write_summary, rows=rows))

    def _write_summary(self, path: Path, rows: list[list[str]]) -> None:
        try:
            write_summary(path, rows)
        except OSError as error:
            message = self.tr("Can't save {name}: {error}")
            self.notify(message.format(name=repr(path.name), error=error), LogType.ERROR)
            return
        self.status_bar.show_message(self.tr("Saved {name}").format(name=path.name))
