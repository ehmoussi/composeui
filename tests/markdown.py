"""A help page in Markdown, shared by the backend tests of `MarkdownView`.

Its menu's `PickFileAction` shows a picked Markdown file instead.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from attrs import Factory
from typing_extensions import override

from composeui.core.view import (
    LabelView,
    MainView,
    MarkdownView,
    Menu,
    PickFileAction,
    child,
    define_view,
)

if TYPE_CHECKING:
    from pathlib import Path


@define_view
class HelpMenu(Menu):
    open_help: PickFileAction = child(
        PickFileAction, text="Open Help", extensions={"Markdown": (".md", ".markdown")}
    )

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.title = "Help"
        self.open_help.shortcut = "Ctrl+h"


@define_view
class HelpMainView(MainView):
    app_title = "Help"
    extension = ".help"

    help_menu: HelpMenu = Factory(HelpMenu)
    help: MarkdownView = Factory(MarkdownView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.help.text = "# Help\n\n- Open a study\n- Run it\n"
        self.help_menu.open_help.file_picked.connect(self._show_file)

    def _show_file(self, path: Path) -> None:
        self.help.text = path.read_text(encoding="utf-8")


@define_view
class HelpViewerMainView(HelpMainView):
    """The help, as an app with no study to open or save: no File menu."""

    has_file_menu = False


#: the most height of `LongHelpMainView`'s text, in pixels: 10 of a terminal's lines
CAPPED_HELP_HEIGHT = 160


@define_view
class LongHelpMainView(MainView):
    """Forty paragraphs of help, capped by their `max_height`, over a label."""

    help: MarkdownView = child(
        MarkdownView,
        text="\n\n".join(f"Step {index}." for index in range(40)),
        max_height=CAPPED_HELP_HEIGHT,
    )
    after: LabelView = child(LabelView, text="After")
