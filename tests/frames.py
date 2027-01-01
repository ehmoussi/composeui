"""Layouts with and without a title or a tone for the frame tests."""

from __future__ import annotations

from pathlib import Path

from composeui.core.view import (
    ButtonView,
    Frame,
    MainView,
    PageWidth,
    T,
    Tone,
    VerticalView,
    WebPage,
    child,
    define_view,
)
from tests.grid import TablesGrid
from tests.horizontal import TablesRow
from tests.vertical import TableAndButtonColumn


@define_view
class FramedMainView(MainView):
    extension = ".frames"
    translations_dir = Path(__file__).parent / "locales"
    web = WebPage(width=PageWidth.WIDE)

    row: TablesRow = child(TablesRow, frame=Frame(title=T("Shape")))
    grid: TablesGrid = child(TablesGrid, frame=Frame())
    column: TableAndButtonColumn = child(
        TableAndButtonColumn, frame=Frame(title="<layout-title> & controls")
    )


@define_view
class DetailsColumn(VerticalView):
    button: ButtonView = child(ButtonView, text="Go to the log")


@define_view
class ToneColumn(VerticalView):
    button: ButtonView = child(ButtonView, text="Run again")
    details: DetailsColumn = child(DetailsColumn, frame=Frame(title="Details"))


@define_view
class TonedFramesMainView(MainView):
    """A frame of a tone, an error's by default, around a plain one; a neutral one untitled."""

    toned: ToneColumn = child(ToneColumn, frame=Frame(title="Error", tone=Tone.ERROR))
    neutral: DetailsColumn = child(DetailsColumn, frame=Frame(tone=Tone.NEUTRAL))
