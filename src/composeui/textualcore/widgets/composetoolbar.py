from __future__ import annotations

from textual.containers import Horizontal, Vertical
from textual.widgets import Button, Label, Static

from composeui.core.backend import SignalNoArgs


class ComposeToolbarButton(Button):
    """A toolbar `Button` re-exposing its presses as a plain composeui `Signal`."""

    def __init__(self) -> None:
        super().__init__(compact=True)
        self.triggered = SignalNoArgs()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        self.triggered.emit()


class ComposeToolbarSeparator(Static):
    """A thin bar between two groups of toolbar buttons."""

    DEFAULT_CSS = """
    ComposeToolbarSeparator {
        width: auto;
        margin-right: 1;
        color: $text-muted;
    }
    """

    def __init__(self) -> None:
        super().__init__("│")


class ComposeTrailSeparator(ComposeToolbarSeparator):
    """An angle quote between two crumbs of the pages' breadcrumb."""

    def __init__(self) -> None:
        super().__init__()
        self.update("\u203a")


class ComposeToolbar(Horizontal):
    """A row of toolbar buttons, in the `ComposeToolbars` docked at the top of the screen."""

    DEFAULT_CSS = """
    ComposeToolbar {
        height: auto;
        padding: 0 1;
        background: $panel;
    }
    ComposeToolbar > ComposeToolbarButton {
        margin-right: 1;
    }
    """


class ComposeInnerToolbar(ComposeToolbar):
    """A row below the toolbars, of the pages inside the page shown: texts, not filled buttons.

    The page shown is underlined in a row of entries, and bold at the end of a breadcrumb: the
    row reads as a part of the page, under the toolbar of the main pages.
    """

    DEFAULT_CSS = """
    ComposeInnerToolbar {
        background: $surface;
        & > ComposeToolbarButton.-style-default {
            min-width: 0;
            &, &:hover, &.-active, &.-primary, &.-primary:hover, &.-primary.-active {
                background: transparent;
                color: $text-muted;
                text-style: none;
            }
            &:hover, &.-primary, &.-primary:hover {
                color: $text;
            }
            &.-primary, &.-primary:hover {
                text-style: bold underline;
            }
            &.-last-crumb, &.-last-crumb:hover {
                color: $text;
                text-style: bold;
            }
            &:focus, &.-primary:focus {
                color: $text;
                text-style: $button-focus-text-style;
            }
            &:disabled {
                color: $text-disabled;
            }
        }
        & > ComposeTrailSeparator {
            margin: 0 1 0 0;
        }
    }
    """


class ComposeToolbars(Vertical):
    """The toolbars, one above the other, docked at the top of the screen.

    Widgets docked to the same edge overlap: the toolbars share one dock instead.
    """

    DEFAULT_CSS = """
    ComposeToolbars {
        dock: top;
        height: auto;
    }
    """


class ComposePageList(Vertical):
    """The side list of a router's pages: a button each, under the heading of its section.

    Each button has a heading before it, which shows only for the first button of a group
    that follows one another with the same section, while one of the group's buttons shows.
    """

    DEFAULT_CSS = """
    ComposePageList {
        height: auto;
        margin-bottom: 1;
        & > .page-list--section {
            text-style: bold;
            margin-top: 1;
            &:first-child {
                margin-top: 0;  /* under the sidebar's header, which keeps a line below it */
            }
        }
        & > ComposeToolbarButton {
            width: 1fr;
            content-align: left middle;
            text-align: left;
        }
    }
    """

    def __init__(self, buttons: list[ComposeToolbarButton]) -> None:
        self.headings = [
            Label(classes="page-list--section", markup=False) for _ in range(len(buttons))
        ]
        super().__init__(*(widget for pair in zip(self.headings, buttons) for widget in pair))

    def show_sections(self, sections: list[str], shown: list[bool]) -> None:
        """Show the heading of each group of buttons with a section, while one of them shows."""
        start = 0
        while start < len(sections):
            end = start
            while end < len(sections) and sections[end] == sections[start]:
                end += 1
            for index in range(start, end):
                heading = self.headings[index]
                heading.update(sections[index])
                heading.display = index == start and sections[start] != "" and any(shown[start:end])
            start = end
