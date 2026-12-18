"""Files in text editors, shared by the backend tests of `TextEditorView`."""

from __future__ import annotations

from pathlib import Path

from attrs import Factory
from typing_extensions import override

from composeui.core.view import (
    ButtonView,
    ChartView,
    ContentDialogView,
    DialogKind,
    LanguageMenu,
    MainView,
    Series,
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


@define_view
class DialogDeckMainView(MainView):
    """The file in a text editor beside a chart, both of which enlarge, in a dialog."""

    app_title = "Deck dialog"
    extension = ".deckdialog"

    show: ButtonView = child(ButtonView, text="Edit")
    dialog: ContentDialogView[_DeckDialogContent] = Factory(
        lambda: ContentDialogView(content=_DeckDialogContent(), title="Run")
    )

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.show.clicked.connect(self.dialog.open)
