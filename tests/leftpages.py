"""Pages that the user leaves, whose widgets a web session frees, for the tests of that."""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from attrs import Factory
from typing_extensions import override

from composeui.core.view import (
    ActionView,
    ChartView,
    ConsoleView,
    DialogView,
    FilePathInputView,
    FileUploadView,
    InputView,
    LabelRowInputView,
    LabelView,
    ListView,
    MainView,
    Menu,
    MeshView,
    PageView,
    Router,
    SourceTableView,
    TableView,
    TabPage,
    TabView,
    TextEditorView,
    VerticalView,
    View,
    child,
    define_view,
)

if TYPE_CHECKING:
    from collections.abc import Hashable


@define_view
class NoteList(ListView[InputView]):
    """Fields that the app keeps: each is its own record, and shows again once given back."""

    @override
    def build_item(self, item: InputView) -> View:
        return item

    @override
    def item_key(self, item: InputView) -> Hashable:
        return id(item)

    @override
    def update_item(self, view: View, item: InputView) -> bool:
        return True


@define_view
class SizeList(ListView[LabelRowInputView]):
    """Form rows that the app keeps, each its own record."""

    @override
    def build_item(self, item: LabelRowInputView) -> View:
        return item

    @override
    def item_key(self, item: LabelRowInputView) -> Hashable:
        return id(item)


@define_view
class SlotsColumn(VerticalView):
    """Fields that the app replaces, while no page shows them."""

    first: Optional[InputView] = Factory(InputView)
    second: Optional[InputView] = Factory(InputView)
    note: Optional[LabelView] = None
    confirm: DialogView = child(DialogView, title="Confirm", text="Sure?")


@define_view
class SizeTab(TabPage):
    size: InputView = Factory(InputView)


@define_view
class ColorTab(TabPage):
    color: LabelRowInputView = child(LabelRowInputView, label="Color")


@define_view
class LookTabs(TabView):
    size: SizeTab = child(SizeTab, title="Size")
    color: ColorTab = child(ColorTab, title="Color")


@define_view
class FirstInnerPage(PageView):
    route = "first-inner"
    page_title = "First"

    name: InputView = Factory(InputView)
    pumps: TableView = child(TableView, headers=["Pump"], filterable_columns=[0])


@define_view
class SecondInnerPage(PageView):
    route = "second-inner"
    page_title = "Second"

    name: InputView = Factory(InputView)


@define_view
class ThirdInnerPage(PageView):
    route = "third-inner"
    page_title = "Third"

    name: InputView = Factory(InputView)


@define_view
class InnerRouter(Router):
    first: FirstInnerPage = Factory(FirstInnerPage)
    second: SecondInnerPage = Factory(SecondInnerPage)
    third: ThirdInnerPage = Factory(ThirdInnerPage)


@define_view
class RoomMenu(Menu):
    rename: ActionView = child(ActionView, text="Rename")


@define_view
class PipePage(PageView):
    """The page whose widgets the tests look at."""

    route = "pipe"
    page_title = "Pipe"

    name: InputView = Factory(InputView)
    length: LabelRowInputView = child(LabelRowInputView, label="Length")
    slots: SlotsColumn = Factory(SlotsColumn)
    notes: NoteList = Factory(NoteList)
    sizes: SizeList = Factory(SizeList)
    look: LookTabs = Factory(LookTabs)
    rooms: TableView = Factory(
        lambda: TableView(
            headers=["Room", "Plan"],
            rows=[["Kitchen", ""], ["Hall", ""]],
            editable_columns=[0, 1],
            filterable_columns=[0],
            row_menu=RoomMenu(),
        )
    )
    readings: SourceTableView = Factory(SourceTableView)
    flow: ChartView = Factory(ChartView)
    part: MeshView = Factory(MeshView)
    log: ConsoleView = Factory(ConsoleView)
    script: TextEditorView = Factory(TextEditorView)
    plan: FilePathInputView = Factory(FilePathInputView)
    photo: FileUploadView = Factory(FileUploadView)


@define_view
class PumpPage(PageView):
    route = "pump"
    page_title = "Pump"

    slots: SlotsColumn = Factory(SlotsColumn)
    notes: NoteList = Factory(NoteList)


@define_view
class InnerPage(PageView):
    route = "inner"
    page_title = "Inner"

    router: InnerRouter = Factory(InnerRouter)


@define_view
class HelpPage(PageView):
    route = "help"
    page_title = "Help"

    search: InputView = Factory(InputView)


@define_view
class AboutPage(PageView):
    route = "about"
    page_title = "About"

    name: InputView = Factory(InputView)


@define_view
class LeftPagesRouter(Router):
    pipe: PipePage = Factory(PipePage)
    pump: PumpPage = Factory(PumpPage)
    inner: InnerPage = Factory(InnerPage)
    help: HelpPage = Factory(HelpPage)
    about: AboutPage = Factory(AboutPage)


@define_view
class LeftPagesMainView(MainView):
    app_title = "Left pages"
    extension = ".left"

    router: LeftPagesRouter = Factory(LeftPagesRouter)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.status_bar.timeout = 0
        self.router.pipe.sizes.items = [LabelRowInputView(label="Diameter")]
        self.router.pipe.notes.items = [InputView(text="First note"), InputView(text="Second")]
