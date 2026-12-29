"""Files in text editors, shared by the backend tests of `TextEditorView`."""

from __future__ import annotations

from pathlib import Path

from attrs import Factory
from typing_extensions import override

from composeui.core.view import (
    ActionView,
    ButtonView,
    ChartView,
    ComboBoxView,
    ContentDialogView,
    DialogKind,
    LanguageMenu,
    MainView,
    Menu,
    Series,
    TableView,
    TextEditorView,
    VerticalView,
    child,
    define_view,
)

#: the file's lines: "comm" twice on the second one, once on the third
EXPORT = "P actions make_etude\nF comm study.comm D 1\nF mess study.mess R 6\nP ncpus 2"


@define_view
class DeckMainView(MainView):
    app_title = "Deck"
    extension = ".deck"

    deck: TextEditorView = child(TextEditorView, text=EXPORT, export_filename="study.export")


@define_view
class EnlargeDeckMainView(DeckMainView):
    """The file in a text editor that the user can enlarge."""

    deck: TextEditorView = child(
        TextEditorView, text=EXPORT, export_filename="study.export", can_enlarge=True
    )


#: the height of `SizedDeckMainView`'s text, in pixels: over the web's 24rem, 384 pixels, and
#: 30 of a terminal's lines
DECK_HEIGHT = 480


@define_view
class SizedDeckMainView(DeckMainView):
    """The file in a text editor of its own height, that the user can enlarge."""

    deck: TextEditorView = child(
        TextEditorView,
        text=EXPORT,
        export_filename="study.export",
        can_enlarge=True,
        height=DECK_HEIGHT,
    )


@define_view
class ReadOnlyEnlargeDeckMainView(DeckMainView):
    """The file, read only, in a text editor that the user can enlarge."""

    deck: TextEditorView = child(
        TextEditorView,
        text=EXPORT,
        export_filename="study.export",
        can_enlarge=True,
        is_read_only=True,
    )


@define_view
class ListDeckMainView(EnlargeDeckMainView):
    """The file in a text editor that enlarges, over a drop-down list with a search."""

    solver: ComboBoxView[str] = child(
        ComboBoxView, values={"mumps": "MUMPS", "petsc": "PETSc"}, has_search=True
    )


#: a Code_Aster command file: Python, "mesh" twice
COMM = "mesh = LIRE_MAILLAGE(UNITE=20)\nmodel = AFFE_MODELE(MAILLAGE=mesh)"


@define_view
class CommMainView(MainView):
    """A command file in a text editor that colors its Python, in a language of a menu."""

    app_title = "Commands"
    extension = ".commands"
    translations_dir = Path(__file__).parent / "locales"  # French, ComposeUI's own text in it

    commands: TextEditorView = child(
        TextEditorView, text=COMM, export_filename="study.comm", language="python"
    )
    language_menu: LanguageMenu = Factory(LanguageMenu)


#: a job's script: its third line longer than a dialog is wide
SCRIPT = (
    "#!/bin/sh\n"
    "set -e\n"
    'trap \'status=$?; chpc_put exit_code "$1"; chpc_put state ended; chpc_put ended_at "$(date'
    " +%s)\"; exit $status' EXIT\n"
    "run_aster study.export"
)


@define_view
class ScriptMainView(MainView):
    """A job's script, read only, in a dialog that a button opens."""

    app_title = "Script"
    extension = ".script"

    show: ButtonView = child(ButtonView, text="Show script")
    script: ContentDialogView[TextEditorView] = Factory(
        lambda: ContentDialogView(
            content=TextEditorView(text=SCRIPT, export_filename="run.sh", is_read_only=True),
            title="Script",
            kind=DialogKind.MESSAGE,  # to read only: Close alone
            accept_text="Close",
        )
    )

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.show.clicked.connect(self.script.open)


@define_view
class _DeckDialogContent(VerticalView):
    deck: TextEditorView = child(
        TextEditorView, text=EXPORT, export_filename="study.export", can_enlarge=True
    )
    chart: ChartView = child(
        ChartView, can_enlarge=True, series=[Series.line("Pressure", [0, 1], [1.0, 2.0])]
    )
    runs: TableView = child(
        TableView,
        can_enlarge=True,
        headers=["Run"],
        rows=[["Run 1"], ["Run 2"]],
        filterable_columns=[0],
    )
    script: TextEditorView = child(
        TextEditorView, text=SCRIPT, export_filename="run.sh", is_read_only=True
    )
    redraw: ButtonView = child(ButtonView, text="Redraw the flow")


@define_view
class _DeckMenu(Menu):
    edit: ActionView = child(ActionView, text="Edit the run", shortcut="Ctrl+e")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.title = "Run"


@define_view
class DialogDeckMainView(MainView):
    """A dialog holding views that enlarge, and a chart that enlarges under it.

    The dialog holds a text editor, a chart and a table of runs, which enlarge, a script, read
    only, and a button that draws the flow chart under it again. Edit, or its action of the Run
    menu, opens it, also over the chart enlarged.
    """

    app_title = "Deck dialog"
    extension = ".deckdialog"

    deck_menu: _DeckMenu = child(_DeckMenu)
    show: ButtonView = child(ButtonView, text="Edit")
    chart: ChartView = child(
        ChartView,
        title="Flow",
        can_enlarge=True,
        series=[Series.line("Flow", [0, 1], [3.0, 4.0])],
    )
    dialog: ContentDialogView[_DeckDialogContent] = Factory(
        lambda: ContentDialogView(content=_DeckDialogContent(), title="Run")
    )

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.show.clicked.connect(self.dialog.open)
        self.deck_menu.edit.triggered.connect(self.dialog.open)
        self.dialog.content.redraw.clicked.connect(self._redraw_flow)

    def _redraw_flow(self) -> None:
        # its name too: with new points alone, the web keeps the figure
        self.chart.series = [Series.line("Flow again", [0, 1, 2], [3.0, 4.0, 5.0])]
