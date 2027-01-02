"""The rules of the tabs, expanders, splitters, lists and layouts on every backend."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Union

import attrs
import pytest
from typing_extensions import override

from composeui.core.view import (
    STRETCH,
    Align,
    CheckBoxView,
    DialogView,
    ExpanderView,
    Frame,
    GridView,
    HorizontalView,
    InputView,
    LabelView,
    ListView,
    MainView,
    SplitterView,
    T,
    TabPage,
    TabView,
    TextAreaView,
    VerticalView,
    View,
    child,
    define_view,
    grid_cell,
)
from tests.expander import RecordMainView
from tests.listview import PIPES, Pipe, PipesMainView
from tests.splitter import (
    SplitterMainView,
    VerticalSplitterMainView,
)
from tests.tabs import TabsMainView

if TYPE_CHECKING:
    from tests.contracts.driver import Driver

#: a title that a toolkit can read as markup or as a shortcut's letter
_PLAIN_TITLE = "<b>R&D</b> [b]& more"


@pytest.mark.asyncio
async def test_a_click_on_a_tab_shows_its_views_and_reports_it_not_the_code_s_pick(
    driver: Driver,
) -> None:
    view = TabsMainView()
    tabs = view.tabs
    picks: list[int] = []
    tabs.current_changed.connect(picks.append)

    async with driver.open(view):
        assert driver.tabs(tabs) == ["> Details", "History", "Notes"]
        assert driver.shown_lines(tabs.details) == [["Length: 12 m"]]
        assert driver.shown_lines(tabs.history) == []

        async with driver.by_code():
            tabs.history.created.text = "Created on Tuesday"  # before the tab ever shows
        await driver.click_tab(tabs, "History")
        assert (tabs.current_index, picks) == (1, [1])
        assert tabs.current_tab is tabs.history
        assert driver.tabs(tabs) == ["Details", "> History", "Notes"]
        assert driver.shown_lines(tabs.details) == []
        assert driver.shown_lines(tabs.history) == [["Created on Tuesday"]]

        async with driver.by_code():
            tabs.current_index = 2  # a tab never shown
        assert (driver.tabs(tabs), picks) == (["Details", "History", "> Notes"], [1])
        assert driver.shown_lines(tabs.notes) == [["Insulated in 2024"]]

        async with driver.by_code():
            tabs.details.length.text = "Length: 15 m"  # while another tab shows
            tabs.current_index = 0  # back to a tab shown before
        assert (driver.tabs(tabs), picks) == (["> Details", "History", "Notes"], [1])
        assert driver.shown_lines(tabs.details) == [["Length: 15 m"]]
        assert driver.shown_lines(tabs.notes) == []

        await driver.click_tab(tabs, "Details")  # the tab shown
        assert picks == [1]
        await driver.click_tab(tabs, "Notes")
        assert (tabs.current_index, picks) == (2, [1, 2])


@pytest.mark.asyncio
async def test_tabs_start_on_the_tab_that_their_view_says_unreported(driver: Driver) -> None:
    view = TabsMainView()
    tabs = view.tabs
    tabs.current_index = 1  # as an app's setup does, before the window shows
    picks: list[int] = []
    tabs.current_changed.connect(picks.append)

    async with driver.open(view):
        assert driver.tabs(tabs) == ["Details", "> History", "Notes"]
        assert driver.shown_lines(tabs.history) == [["Created on Monday"]]
        assert (tabs.current_index, picks) == (1, [])


@pytest.mark.asyncio
async def test_a_tab_shows_its_title_and_its_badge_as_code_changes_them(driver: Driver) -> None:
    view = TabsMainView()
    tabs = view.tabs
    tabs.history.badge = "3"  # before the window shows

    async with driver.open(view):
        assert driver.tabs(tabs) == ["> Details", "History 3", "Notes"]

        async with driver.by_code():
            tabs.history.badge = "12"
            tabs.history.title = "Changes"
            tabs.notes.badge = "1"  # a tab never shown
        assert driver.tabs(tabs) == ["> Details", "Changes 12", "Notes 1"]

        async with driver.by_code():
            tabs.history.badge = ""
            tabs.history.title = _PLAIN_TITLE
            tabs.notes.title = _PLAIN_TITLE
        assert driver.tabs(tabs) == ["> Details", _PLAIN_TITLE, f"{_PLAIN_TITLE} 1"]


@pytest.mark.asyncio
async def test_a_disabled_tab_can_t_be_picked_and_a_hidden_one_doesn_t_show(
    driver: Driver,
) -> None:
    view = TabsMainView()
    tabs = view.tabs
    picks: list[int] = []
    tabs.current_changed.connect(picks.append)

    async with driver.open(view):
        async with driver.by_code():
            tabs.history.is_enabled = False
            tabs.notes.is_visible = False
        assert driver.tabs(tabs) == ["> Details", "History (off)"]
        await driver.click_tab(tabs, "History")
        assert (tabs.current_index, picks) == (0, [])
        assert driver.shown_lines(tabs.details) == [["Length: 12 m"]]

        async with driver.by_code():
            tabs.history.is_enabled = True
            tabs.notes.is_visible = True
        assert driver.tabs(tabs) == ["> Details", "History", "Notes"]
        await driver.click_tab(tabs, "History")
        await driver.click_tab(tabs, "Notes")
        assert picks == [1, 2]


@pytest.mark.asyncio
async def test_a_tab_disabled_before_the_app_starts_shows_as_disabled(driver: Driver) -> None:
    view = TabsMainView()
    view.tabs.history.is_enabled = False

    async with driver.open(view):
        assert driver.tabs(view.tabs) == ["> Details", "History (off)", "Notes"]


@pytest.mark.asyncio
async def test_an_expander_shows_its_views_once_clicked_and_reports_it_not_the_code_s_change(
    driver: Driver,
) -> None:
    view = RecordMainView()
    record = view.record
    history = record.history
    toggles: list[bool] = []
    record.toggled.connect(toggles.append)
    history_toggles: list[bool] = []
    history.toggled.connect(history_toggles.append)

    async with driver.open(view):
        assert driver.expander_title(record) == ("Pipe A", False)
        assert driver.shown_lines(record) == []

        async with driver.by_code():
            record.length.text = "Length: 15 m"  # while collapsed
        await driver.click_expander(record)
        assert (record.is_expanded, toggles) == (True, [True])
        assert driver.expander_title(record) == ("Pipe A", True)
        assert driver.shown_lines(record) == [["Length: 15 m"]]  # the expander in it collapsed

        await driver.click_expander(history)  # its toggles are its own
        assert (history.is_expanded, history_toggles, toggles) == (True, [True], [True])
        assert driver.shown_lines(history) == [["Created on Monday"]]

        async with driver.by_code():
            record.is_expanded = False
        assert (driver.expander_title(record), toggles) == (("Pipe A", False), [True])
        assert driver.shown_lines(record) == []
        assert driver.shown_lines(history) == []

        async with driver.by_code():
            record.is_expanded = True
        assert (driver.expander_title(record), toggles) == (("Pipe A", True), [True])
        assert driver.shown_lines(history) == [["Created on Monday"]]  # as the user left it

        await driver.click_expander(record)
        assert (record.is_expanded, toggles) == (False, [True, False])
        assert driver.expander_title(record) == ("Pipe A", False)
        assert driver.shown_lines(record) == []


@pytest.mark.asyncio
async def test_an_expander_shows_the_title_that_code_gives_it(driver: Driver) -> None:
    view = RecordMainView()

    async with driver.open(view):
        async with driver.by_code():
            view.record.title = _PLAIN_TITLE
        assert driver.expander_title(view.record) == (_PLAIN_TITLE, False)


@pytest.mark.asyncio
async def test_a_disabled_expander_stays_as_it_is_when_the_user_clicks_it(driver: Driver) -> None:
    view = RecordMainView()
    toggles: list[bool] = []
    view.record.toggled.connect(toggles.append)

    async with driver.open(view):
        async with driver.by_code():
            view.record.is_enabled = False
        await driver.click_expander(view.record)
        assert (view.record.is_expanded, toggles) == (False, [])
        assert driver.shown_lines(view.record) == []

        async with driver.by_code():
            view.record.is_enabled = True
        await driver.click_expander(view.record)
        assert toggles == [True]


@pytest.mark.asyncio
async def test_a_splitter_reports_the_border_that_the_user_drags_not_the_code_s_sizes(
    driver: Driver,
) -> None:
    view = SplitterMainView()
    splitter = view.splitter
    resizes: list[list[int]] = []
    splitter.resized.connect(resizes.append)

    async with driver.open(view):
        assert splitter.sizes == [1, 1, 2]  # the panes' STRETCH, at least 1
        assert driver.shown_lines(splitter) == [["Study 1", "Graph settings", "Result"]]
        assert driver.pane_shares(splitter) == _shares(25, 25, 50)

        await driver.drag_border(splitter, 0, 10)
        assert driver.pane_shares(splitter) == _shares(35, 15, 50)
        assert splitter.sizes == _shares(35, 15, 50)
        assert resizes == [splitter.sizes]  # once dropped

        await driver.drag_border(splitter, 1, 20)
        assert driver.pane_shares(splitter) == _shares(35, 35, 30)
        assert resizes[1:] == [splitter.sizes]

        await driver.drag_border(splitter, 0, 0)  # a click: nothing moves
        assert len(resizes) == 2

        async with driver.by_code():
            splitter.sizes = [1, 2, 1]
        assert driver.pane_shares(splitter) == _shares(25, 50, 25)
        assert (splitter.sizes, len(resizes)) == ([1, 2, 1], 2)


def _shares(*shares: int, within: int = 2) -> object:
    """Expect these shares, `within` what Textual rounds: a cell of 80, or a row of 24."""
    return pytest.approx(list(shares), abs=within)


@pytest.mark.asyncio
async def test_a_vertical_splitter_puts_its_panes_one_above_the_other(driver: Driver) -> None:
    view = VerticalSplitterMainView()
    splitter = view.splitter
    resizes: list[list[int]] = []
    splitter.resized.connect(resizes.append)

    async with driver.open(view):
        assert driver.shown_lines(splitter) == [["Chart"], ["Table"]]
        assert driver.pane_shares(splitter) == _shares(67, 33, within=5)

        await driver.drag_border(splitter, 0, -20)
        assert driver.pane_shares(splitter) == _shares(47, 53, within=5)
        assert splitter.sizes == _shares(47, 53, within=5)
        assert resizes == [splitter.sizes]


@pytest.mark.asyncio
async def test_a_hidden_pane_leaves_its_length_to_the_others_and_keeps_its_share(
    driver: Driver,
) -> None:
    view = SplitterMainView()
    splitter = view.splitter
    resizes: list[list[int]] = []
    splitter.resized.connect(resizes.append)

    async with driver.open(view):
        async with driver.by_code():
            splitter.settings.is_visible = False
        assert driver.shown_lines(splitter) == [["Study 1", "Result"]]
        assert driver.pane_shares(splitter) == _shares(33, 0, 67)

        async with driver.by_code():
            splitter.sizes = [1, 2, 1]
        assert driver.pane_shares(splitter) == _shares(50, 0, 50)  # still hidden

        await driver.drag_border(splitter, 1, -20)  # between the study and the result
        assert driver.pane_shares(splitter) == _shares(30, 0, 70)
        assert splitter.sizes == _shares(30, 2, 70)
        assert splitter.sizes[1] == 2
        assert resizes == [splitter.sizes]

        async with driver.by_code():
            splitter.sizes = [1, 2, 1]
            splitter.settings.is_visible = True
        assert driver.shown_lines(splitter) == [["Study 1", "Graph settings", "Result"]]
        assert driver.pane_shares(splitter) == _shares(25, 50, 25)


@pytest.mark.asyncio
async def test_the_user_can_t_drag_the_borders_of_a_disabled_splitter(driver: Driver) -> None:
    view = SplitterMainView()
    splitter = view.splitter
    resizes: list[list[int]] = []
    splitter.resized.connect(resizes.append)

    async with driver.open(view):
        async with driver.by_code():
            splitter.is_enabled = False
        await driver.drag_border(splitter, 0, 10)
        assert driver.pane_shares(splitter) == _shares(25, 25, 50)
        assert (splitter.sizes, resizes) == ([1, 1, 2], [])


@pytest.mark.asyncio
async def test_a_splitter_keeps_its_panes_through_a_language_switch(driver: Driver) -> None:
    view = SplitterMainView()

    async with driver.open(view):
        async with driver.by_code():
            view.set_language("fr")
        assert view.splitter.border_text == "Redimensionner les volets"
        assert driver.shown_lines(view.splitter) == [["Study 1", "Graph settings", "Result"]]


@define_view
class _Row(HorizontalView):
    size: LabelView = child(LabelView, text="Size")
    height: LabelView = attrs.field(default=child(LabelView, text="Height"), metadata={STRETCH: 3})
    width: LabelView = child(LabelView, text="Width")


@define_view
class _PackedRow(HorizontalView):
    """Views that take no share of the row, packed at its end."""

    align = Align.END

    size: LabelView = attrs.field(default=child(LabelView, text="Size"), metadata={STRETCH: 0})
    height: LabelView = attrs.field(default=child(LabelView, text="Height"), metadata={STRETCH: 0})
    width: LabelView = attrs.field(default=child(LabelView, text="Width"), metadata={STRETCH: 0})


@define_view
class _Column(VerticalView):
    size: LabelView = child(LabelView, text="Size")
    height: LabelView = child(LabelView, text="Height")
    width: LabelView = child(LabelView, text="Width")


@define_view
class _Grid(GridView):
    """Two rows, whose cells don't follow the order of the fields."""

    width: LabelView = grid_cell((1, 0), LabelView, text="Width")
    height: LabelView = grid_cell((0, 2), LabelView, text="Height")
    size: LabelView = grid_cell((0, 0), LabelView, text="Size")


_Layout = Union[_Row, _PackedRow, _Column, _Grid]


@define_view
class _LayoutsMainView(MainView):
    translations_dir = Path(__file__).parent.parent / "locales"

    row: _Row = child(_Row, frame=Frame(title=T("Shape")))
    packed_row: _PackedRow = child(_PackedRow)
    column: _Column = child(_Column, frame=Frame(title=_PLAIN_TITLE))
    grid: _Grid = child(_Grid, frame=Frame())


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("name", "lines", "lines_without_height"),
    [
        ("row", [["Size", "Height", "Width"]], [["Size", "Width"]]),
        ("packed_row", [["Size", "Height", "Width"]], [["Size", "Width"]]),
        ("column", [["Size"], ["Height"], ["Width"]], [["Size"], ["Width"]]),
        ("grid", [["Size", "Height"], ["Width"]], [["Size"], ["Width"]]),
    ],
)
async def test_a_layout_places_the_views_that_show_in_order(
    driver: Driver, name: str, lines: list[list[str]], lines_without_height: list[list[str]]
) -> None:
    view = _LayoutsMainView()
    layout: _Layout = getattr(view, name)

    async with driver.open(view):
        assert driver.shown_lines(layout) == lines

        async with driver.by_code():
            layout.height.is_visible = False
        assert driver.shown_lines(layout) == lines_without_height

        async with driver.by_code():
            layout.height.is_visible = True  # back in its place
        assert driver.shown_lines(layout) == lines

        async with driver.by_code():
            layout.is_visible = False
        assert driver.shown_lines(layout) == []


@pytest.mark.asyncio
async def test_a_frame_around_a_layout_shows_its_title_in_the_app_s_language(
    driver: Driver,
) -> None:
    view = _LayoutsMainView()

    async with driver.open(view):
        assert driver.frame_title(view.row) == "Shape"
        assert driver.frame_title(view.packed_row) is None
        assert driver.frame_title(view.column) == _PLAIN_TITLE
        assert driver.frame_title(view.grid) == ""

        async with driver.by_code():
            view.set_language("fr")
        assert driver.frame_title(view.row) == "Forme"
        assert driver.frame_title(view.column) == _PLAIN_TITLE
        assert driver.shown_lines(view.row) == [["Size", "Height", "Width"]]


@define_view
class _RunTab(TabPage):
    text: LabelView = child(LabelView, text="Run 1")


@define_view
class _RunTabs(TabView):
    first: _RunTab = child(_RunTab, title="First")
    second: _RunTab = child(_RunTab, title="Second")


@define_view
class _Notes(ExpanderView):
    text: LabelView = child(LabelView, text="Checked")


@define_view
class _Study(VerticalView):
    tabs: _RunTabs = child(_RunTabs)
    notes: _Notes = child(_Notes, title="Notes")


@define_view
class _StudyRow(HorizontalView):
    study: _Study = child(_Study)


@define_view
class _StudyMainView(MainView):
    row: _StudyRow = child(_StudyRow)


@pytest.mark.asyncio
async def test_a_disabled_layout_disables_the_views_in_it_at_any_depth(driver: Driver) -> None:
    view = _StudyMainView()
    study = view.row.study

    async with driver.open(view):
        async with driver.by_code():
            view.row.is_enabled = False
        assert driver.tabs(study.tabs) == ["> First (off)", "Second (off)"]
        await driver.click_tab(study.tabs, "Second")
        await driver.click_expander(study.notes)
        assert (study.tabs.current_index, study.notes.is_expanded) == (0, False)

        async with driver.by_code():
            view.row.is_enabled = True
        assert driver.tabs(study.tabs) == ["> First", "Second"]
        await driver.click_tab(study.tabs, "Second")
        await driver.click_expander(study.notes)
        assert (study.tabs.current_index, study.notes.is_expanded) == (1, True)


@define_view
class _TaskRow(HorizontalView):
    name: LabelView = child(LabelView)
    done: CheckBoxView = child(CheckBoxView, text="Done")


@define_view
class _TaskList(ListView[str]):
    """Tasks, each with a box that the user checks to take it off the list."""

    @override
    def build_item(self, item: str) -> _TaskRow:
        row = _TaskRow()
        row.name.text = item
        row.done.toggled.connect(lambda: self._take_off(item))
        return row

    def _take_off(self, name: str) -> None:
        self.items = [item for item in self.items if item != name]


@define_view
class _TasksMainView(MainView):
    tasks: _TaskList = child(_TaskList)


@pytest.mark.asyncio
async def test_a_list_shows_a_view_per_record_in_order_as_the_records_change(
    driver: Driver,
) -> None:
    view = _TasksMainView()
    tasks = view.tasks
    tasks.items = ["Weld"]  # before the window shows, as at startup

    async with driver.open(view):
        assert driver.shown_lines(tasks) == [["Weld"]]

        async with driver.by_code():
            tasks.items = ["Cut", "Weld", "Paint"]
        assert driver.shown_lines(tasks) == [["Cut"], ["Weld"], ["Paint"]]
        async with driver.by_code():
            tasks.items = ["Paint", "Weld", "Cut"]
        assert driver.shown_lines(tasks) == [["Paint"], ["Weld"], ["Cut"]]

        # the user works a view built since the window shows
        paint = tasks.item_views[0]
        assert isinstance(paint, _TaskRow)
        await driver.toggle(paint.done)
        assert driver.shown_lines(tasks) == [["Weld"], ["Cut"]]

        async with driver.by_code():
            tasks.items = []
        assert driver.shown_lines(tasks) == []
        async with driver.by_code():
            tasks.items = ["Paint"]
        assert driver.shown_lines(tasks) == [["Paint"]]


@define_view
class _StepRow(HorizontalView):
    name: InputView = child(InputView)
    done: CheckBoxView = child(CheckBoxView, text="Done")


@define_view
class _StepList(ListView[str]):
    """Steps to edit, and headings, such as "# Shop", that take no focus."""

    @override
    def build_item(self, item: str) -> View:
        if item.startswith("#"):
            return LabelView(text=item)
        row = _StepRow()
        row.name.text = item
        return row


@define_view
class _StepsMainView(MainView):
    project: InputView = child(InputView)
    steps: _StepList = child(_StepList)
    comment: InputView = child(InputView)


@pytest.mark.asyncio
async def test_tab_goes_through_the_records_of_a_list_in_the_order_shown(driver: Driver) -> None:
    view = _StepsMainView()
    steps = view.steps

    async def reached() -> list[str]:
        """Get the steps whose name, then whose box, Tab reaches between the other fields."""
        rows = [row for row in steps.item_views if isinstance(row, _StepRow)]
        parts = [part for row in rows for part in (row.name, row.done)]
        first, *between, last = await driver.tab_through([view.project, *parts, view.comment])
        assert (first, last) == (view.project, view.comment)
        names, boxes = between[::2], between[1::2]
        assert boxes == [row.done for name in names for row in rows if row.name is name]
        return [name.text for name in names if isinstance(name, InputView)]

    async with driver.open(view):
        for items in (
            ["Cut", "Weld"],  # the list was empty as the window showed
            ["Drill", "Cut", "# Shop", "Sand", "Weld", "Paint"],
            ["Paint", "Drill", "Cut", "# Shop", "Sand", "Weld"],
            ["Drill", "# Shop", "Cut", "Paint", "Pack"],
            ["# Yard", "Pack", "Drill", "Cut"],
        ):
            async with driver.by_code():
                steps.items = items
            assert await reached() == [item for item in items if not item.startswith("#")]


@define_view
class _PartPage(TabPage):
    note: InputView = child(InputView)
    confirm: DialogView = child(DialogView)  # a window of its own, out of the order


@define_view
class _PartTabs(TabView):
    size: _PartPage = child(_PartPage, title="Size")
    cost: _PartPage = child(_PartPage, title="Cost")


@define_view
class _PartList(ListView[str]):
    @override
    def build_item(self, item: str) -> _PartTabs:
        return _PartTabs()


@define_view
class _PartsMainView(MainView):
    project: InputView = child(InputView)
    parts: _PartList = child(_PartList)
    comment: InputView = child(InputView)

    def fields_shown(self) -> list[View]:
        """Get the fields from top to bottom, those of the tabs shown only."""
        tabs = [part for part in self.parts.item_views if isinstance(part, _PartTabs)]
        notes = [[part.size, part.cost][part.current_index].note for part in tabs]
        return [self.project, *notes, self.comment]


@pytest.mark.asyncio
async def test_tab_reaches_a_record_added_after_one_whose_other_tab_the_user_opened(
    driver: Driver,
) -> None:
    view = _PartsMainView()
    parts = view.parts
    parts.items = ["Flange", "Valve"]

    async with driver.open(view):
        flange = parts.item_views[0]
        assert isinstance(flange, _PartTabs)
        await driver.click_tab(flange, "Cost")  # its field is built now
        async with driver.by_code():
            parts.items = ["Flange", "Bolt", "Valve"]
        fields = view.fields_shown()
        assert await driver.tab_through(fields) == fields


@define_view
class _NoteList(ListView[str]):
    @override
    def build_item(self, item: str) -> TextAreaView:
        return TextAreaView(text=item)


@define_view
class _NotedStep(SplitterView):
    name: InputView = child(InputView)
    notes: _NoteList = child(_NoteList)


@define_view
class _NotedStepList(ListView[str]):
    @override
    def build_item(self, item: str) -> _NotedStep:
        return _NotedStep()


@define_view
class _NotedStepsMainView(MainView):
    project: InputView = child(InputView)
    steps: _NotedStepList = child(_NotedStepList)
    comment: InputView = child(InputView)


@pytest.mark.asyncio
async def test_tab_reaches_a_note_added_to_a_step_that_moved(driver: Driver) -> None:
    view = _NotedStepsMainView()
    steps = view.steps
    steps.items = ["Cut", "Weld"]
    cut, weld = [step for step in steps.item_views if isinstance(step, _NotedStep)]
    weld.notes.items = ["Use gloves"]

    async with driver.open(view):
        async with driver.by_code():
            steps.items = ["Weld", "Cut"]
        async with driver.by_code():
            weld.notes.items = ["Use gloves", "Check the gas"]
        fields = view.project, weld.name, *weld.notes.item_views, cut.name, view.comment
        assert await driver.tab_through(list(fields)) == list(fields)


@define_view
class _PartMainView(MainView):
    project: InputView = child(InputView)
    part: _PartTabs = child(_PartTabs)
    comment: InputView = child(InputView)


@pytest.mark.asyncio
async def test_tab_reaches_a_tab_opened_later_before_the_fields_below_it(driver: Driver) -> None:
    view = _PartMainView()
    fields: list[View] = [view.project, view.part.cost.note, view.comment]
    async with driver.open(view):
        await driver.click_tab(view.part, "Cost")  # its field is built now
        assert await driver.tab_through(fields) == fields


@pytest.mark.asyncio
async def test_the_app_can_change_the_view_of_a_record_taken_off_the_list(driver: Driver) -> None:
    view = _TasksMainView()
    tasks = view.tasks
    tasks.items = ["Cut", "Weld"]

    async with driver.open(view):
        cut = tasks.item_views[0]
        assert isinstance(cut, _TaskRow)
        await driver.toggle(cut.done)  # its own box takes it off
        async with driver.by_code():
            tasks.items = ["Weld", "Paint"]
        async with driver.by_code():
            cut.name.text = "Cut again"  # e.g. from a job that the app started for it
            cut.is_enabled = False
        assert driver.shown_lines(tasks) == [["Weld"], ["Paint"]]


@pytest.mark.asyncio
async def test_a_record_changed_in_a_list_shows_it_in_the_view_that_the_user_opened(
    driver: Driver,
) -> None:
    view = PipesMainView()
    pipes = view.pipes
    pipes.items = PIPES

    async with driver.open(view):
        main_line = pipes.item_views[0]
        assert isinstance(main_line, ExpanderView)
        await driver.click_expander(main_line)
        assert driver.shown_lines(pipes) == [["Length: 12 m"]]

        async with driver.by_code():
            pipes.items = [Pipe("Feed", 1), Pipe("Main line", 15), Pipe("Return", 3)]
        assert driver.expander_title(main_line) == ("Main line", True)
        assert driver.shown_lines(pipes) == [["Length: 15 m"]]
