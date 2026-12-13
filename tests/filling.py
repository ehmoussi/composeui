"""Views that take the spare height of their column (`FILL`), shared by the backend tests.

`LogMainView`'s console fills the window under its button, past its own height. On
`PanesMainView`'s page, a splitter fills the page: its image and its console fill their
panes, not its label nor its row of buttons, which can't. On the Tabs page, the tabs fill the
page, and the log fills its tab. On the Other page, the same tabs don't fill: their log doesn't
either, on the web.
On the Runs page, a row fills the page: beside its count, which keeps its own height, its
history and its chosen run fill it. Each is a column: the history's log fills what its title
leaves, the run's tabs what its outcome and its steps leave. On the Rows page, the same row
doesn't fill: none of its views does either.
In `HiddenFillMainView`, a view that would fill is hidden: beside the view shown in a row
that fills, on the Row page, and above a button, on the Alone page.
"""

from __future__ import annotations

import attrs

from composeui.core.view import (
    FILL,
    ButtonView,
    ConsoleView,
    HorizontalView,
    ImageView,
    LabelView,
    MainView,
    PageView,
    Router,
    SplitterView,
    TabPage,
    TabView,
    TreeNode,
    TreeView,
    VerticalView,
    child,
    define_view,
)

#: the height that a filled console gives up, in pixels
CONSOLE_HEIGHT = 96
#: the height that a filled image gives up, in pixels
IMAGE_HEIGHT = 48


@define_view
class LogMainView(MainView):
    run: ButtonView = child(ButtonView, text="Run")
    log: ConsoleView = attrs.field(
        factory=lambda: ConsoleView(height=CONSOLE_HEIGHT), metadata={FILL: True}
    )


@define_view
class Actions(HorizontalView):
    stop: ButtonView = child(ButtonView, text="Stop")
    again: ButtonView = child(ButtonView, text="Run again")


@define_view
class ImageAndLog(SplitterView):
    picture: ImageView = child(ImageView, description="A plot", height=IMAGE_HEIGHT)
    log: ConsoleView = child(ConsoleView, height=CONSOLE_HEIGHT)
    caption: LabelView = child(LabelView, text="Run 1")
    actions: Actions = attrs.field(factory=Actions)


@define_view
class PanesPage(PageView):
    route = "panes"
    page_title = "Panes"

    note: LabelView = child(LabelView, text="Results")
    panes: ImageAndLog = attrs.field(factory=ImageAndLog, metadata={FILL: True})


@define_view
class LogTab(TabPage):
    title: str = "Log"
    log: ConsoleView = attrs.field(
        factory=lambda: ConsoleView(height=CONSOLE_HEIGHT), metadata={FILL: True}
    )


@define_view
class NotesTab(TabPage):
    title: str = "Notes"
    note: LabelView = child(LabelView, text="No notes")


@define_view
class RunTabs(TabView):
    log: LogTab = attrs.field(factory=LogTab)
    notes: NotesTab = attrs.field(factory=NotesTab)


@define_view
class TabsPage(PageView):
    route = "tabs"
    page_title = "Tabs"

    tabs: RunTabs = attrs.field(factory=RunTabs, metadata={FILL: True})


@define_view
class OtherPage(PageView):
    route = "other"
    page_title = "Other"

    tabs: RunTabs = attrs.field(factory=RunTabs)


@define_view
class ChosenRun(VerticalView):
    outcome: LabelView = child(LabelView, text="Finished")
    steps: TreeView = child(TreeView, nodes=[TreeNode("Mesh"), TreeNode("Solve")])
    tabs: RunTabs = attrs.field(factory=RunTabs, metadata={FILL: True})


@define_view
class History(VerticalView):
    title: LabelView = child(LabelView, text="History")
    log: ConsoleView = attrs.field(
        factory=lambda: ConsoleView(height=CONSOLE_HEIGHT), metadata={FILL: True}
    )


@define_view
class RunsRow(HorizontalView):
    history: History = attrs.field(factory=History, metadata={FILL: True})
    count: LabelView = child(LabelView, text="2 runs")
    run: ChosenRun = attrs.field(factory=ChosenRun, metadata={FILL: True})


@define_view
class RunsPage(PageView):
    route = "runs"
    page_title = "Runs"

    row: RunsRow = attrs.field(factory=RunsRow, metadata={FILL: True})


@define_view
class RowsPage(PageView):
    route = "rows"
    page_title = "Rows"

    row: RunsRow = attrs.field(factory=RunsRow)


@define_view
class FillRouter(Router):
    panes: PanesPage = attrs.field(factory=PanesPage)
    tabs: TabsPage = attrs.field(factory=TabsPage)
    other: OtherPage = attrs.field(factory=OtherPage)
    runs: RunsPage = attrs.field(factory=RunsPage)
    rows: RowsPage = attrs.field(factory=RowsPage)


@define_view
class PanesMainView(MainView):
    router: FillRouter = attrs.field(factory=FillRouter)


@define_view
class HalfHiddenRow(HorizontalView):
    hidden: ConsoleView = attrs.field(
        factory=lambda: ConsoleView(is_visible=False), metadata={FILL: True}
    )
    shown: ConsoleView = attrs.field(factory=ConsoleView, metadata={FILL: True})


@define_view
class HalfHiddenRowPage(PageView):
    route = "row"
    page_title = "Row"

    row: HalfHiddenRow = attrs.field(factory=HalfHiddenRow, metadata={FILL: True})


@define_view
class HiddenLogPage(PageView):
    route = "alone"
    page_title = "Alone"

    log: ConsoleView = attrs.field(
        factory=lambda: ConsoleView(is_visible=False), metadata={FILL: True}
    )
    run: ButtonView = child(ButtonView, text="Run")


@define_view
class HiddenFillRouter(Router):
    row: HalfHiddenRowPage = attrs.field(factory=HalfHiddenRowPage)
    alone: HiddenLogPage = attrs.field(factory=HiddenLogPage)


@define_view
class HiddenFillMainView(MainView):
    router: HiddenFillRouter = attrs.field(factory=HiddenFillRouter)
