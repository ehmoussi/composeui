"""The rules of the tabs, expanders, splitters and layouts on every backend."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Union

import attrs
import pytest

from composeui.core.view import (
    STRETCH,
    Align,
    ExpanderView,
    Frame,
    GridView,
    HorizontalView,
    LabelView,
    MainView,
    T,
    TabPage,
    TabView,
    VerticalView,
    child,
    define_view,
    grid_cell,
)
from tests.expander import RecordMainView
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
