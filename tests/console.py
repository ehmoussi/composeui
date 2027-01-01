"""A run's output, shared by the backend tests of `ConsoleView`.

Each click on Run writes `STEP_LINES` lines, then a progress line that the next run's
first line replaces: Step N is the line N. The console keeps `MAX_LINES` lines. Show
step 25 marks that line as an error. `FilteredRunMainView`'s console shows the steps of
five only. `EnlargeRunMainView`'s console enlarges, and its Run menu runs again by a key.
`ColoredRunMainView`'s output has ANSI colors, which its console shows.
`DialogRunMainView`'s console is in a dialog, closed at first.
"""

from __future__ import annotations

from attrs import Factory
from typing_extensions import override

from composeui.core.view import (
    ActionView,
    ButtonView,
    ConsoleView,
    ContentDialogView,
    LabelView,
    LogType,
    MainView,
    Menu,
    TabPage,
    TabView,
    child,
    define_view,
)

#: the lines a run writes, before its progress line
STEP_LINES = 30
MAX_LINES = 50


@define_view
class RunMainView(MainView):
    app_title = "Run"
    extension = ".run"

    run: ButtonView = child(ButtonView, text="Run")
    show: ButtonView = child(ButtonView, text="Show step 25")
    output: ConsoleView = child(ConsoleView, max_lines=MAX_LINES)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.output.append("Ready <ok>\n")
        self.run.clicked.connect(self._run)
        self.show.clicked.connect(lambda: self.output.show_line(25, LogType.ERROR))

    def _run(self) -> None:
        start = self.output.line_count
        lines = "".join(f"\rStep {start + index}\n" for index in range(STEP_LINES))
        self.output.append(f"{lines}Progress 100%")


@define_view
class _SetupTab(TabPage):
    note: LabelView = child(LabelView, text="Fill the tank first")


@define_view
class _LogTab(TabPage):
    output: ConsoleView = child(ConsoleView, height=150)


@define_view
class _LogTabs(TabView):
    setup: _SetupTab = child(_SetupTab, title="Setup")
    log: _LogTab = child(_LogTab, title="Log")


@define_view
class LogTabMainView(MainView):
    """A log of 300 lines in a tab that the user hasn't opened yet."""

    tabs: _LogTabs = child(_LogTabs)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.output.append("".join(f"Step {number}\n" for number in range(300)))

    @property
    def output(self) -> ConsoleView:
        return self.tabs.log.output


def is_step_of_five(line: str) -> bool:
    """Tell whether a run's line is a step whose number 5 divides."""
    return line.startswith("Step ") and line.endswith(("0", "5"))


@define_view
class FilteredRunMainView(RunMainView):
    """A run's output, its steps of five only: All lines shows them all.

    Show step 24 marks a line that the filter hides.
    """

    app_title = "Filtered run"
    extension = ".filteredrun"

    all_lines: ButtonView = child(ButtonView, text="All lines")
    show_hidden: ButtonView = child(ButtonView, text="Show step 24")
    output: ConsoleView = child(ConsoleView, max_lines=MAX_LINES, line_filter=is_step_of_five)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.all_lines.clicked.connect(lambda: setattr(self.output, "line_filter", None))
        self.show_hidden.clicked.connect(lambda: self.output.show_line(24, LogType.ERROR))


@define_view
class RunMenu(Menu):
    #: a run by a key, while the enlarged console covers the Run button
    run_again: ActionView = child(ActionView, text="Run again", shortcut="Ctrl+u")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.title = "Run"


@define_view
class EnlargeRunMainView(RunMainView):
    """A run's output that the user can enlarge, at a height of its own, all its lines kept."""

    app_title = "Enlarged run"
    extension = ".enlargedrun"

    run_menu: RunMenu = child(RunMenu)
    output: ConsoleView = child(ConsoleView, max_lines=1000, can_enlarge=True, height=160)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.run_menu.run_again.triggered.connect(self._run)


#: the lines of the first run that `is_step_of_five` shows
FIVES = [f"Step {step}" for step in range(5, 31, 5)]


#: a colored output: bold red, a green background, then a green line being written
COLORED = "\x1b[1;31mERR\x1b[0mOR <x> \x1b[42mbg\x1b[0m\n\x1b[32mgreen"


@define_view
class ColoredRunMainView(MainView):
    """A console showing its output's colors: More ends the green line, and adds one."""

    app_title = "Colors"
    extension = ".colors"

    more: ButtonView = child(ButtonView, text="More")
    output: ConsoleView = child(ConsoleView, ansi_colors=True)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.output.append(COLORED)
        self.more.clicked.connect(self._more)

    def _more(self) -> None:
        self.output.append(" \x1b[3;4;34mblue\x1b[0m\nerror again\n")


@define_view
class DialogRunMainView(MainView):
    """A run's output, Step 0 to Step 59, in a dialog closed at first.

    Show step 25 marks that line as an error; Open output opens the dialog; Finish ends the
    run and marks the line being written, empty.
    """

    app_title = "Dialog run"
    extension = ".dialogrun"

    show: ButtonView = child(ButtonView, text="Show step 25")
    open: ButtonView = child(ButtonView, text="Open output")
    finish: ButtonView = child(ButtonView, text="Finish")
    log: ContentDialogView[ConsoleView] = Factory(
        lambda: ContentDialogView(content=ConsoleView(), title="Output")
    )

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        output = self.log.content
        output.append("".join(f"Step {index}\n" for index in range(60)))
        self.show.clicked.connect(lambda: output.show_line(25, LogType.ERROR))
        self.open.clicked.connect(self.log.open)
        self.finish.clicked.connect(self._finish)

    def _finish(self) -> None:
        output = self.log.content
        output.append("Done\n")
        output.show_line(output.line_count)
