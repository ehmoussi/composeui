"""The rules of the radio groups, comboboxes, check lists and trees on every backend."""

from __future__ import annotations

import enum
from typing import TYPE_CHECKING, Any

import pytest
from attrs import Factory

from composeui.core.view import (
    CheckListView,
    ComboBoxView,
    InputView,
    MainView,
    MultiComboBoxView,
    Orientation,
    RadioGroupView,
    TabPage,
    TabView,
    TreeNode,
    TreeView,
    View,
    child,
    define_view,
)
from tests.buildings import SITE

if TYPE_CHECKING:
    from tests.contracts.driver import Driver


class _Edge(enum.Enum):
    NORMAL = 1
    CHAMFER = 2
    FILLET = 3


class _Base(enum.Enum):
    UNTER = 1
    HINTER = 2
    WEITER = 3


def _edge() -> RadioGroupView[_Edge]:
    edge = RadioGroupView[_Edge](
        values={"Normal": _Edge.NORMAL, "Chamfer": _Edge.CHAMFER, "Fillet": _Edge.FILLET}
    )
    edge.value = _Edge.NORMAL
    return edge


def _size() -> ComboBoxView[str]:
    size = ComboBoxView[str](values={"Small": "small", "Medium": "medium", "Large": "large"})
    size.value = "small"
    return size


def _found_size() -> ComboBoxView[str]:
    size = _size()
    size.has_search = True
    return size


@define_view
class _OneChoiceMainView(MainView):
    edge: RadioGroupView[_Edge] = Factory(_edge)
    size: ComboBoxView[str] = Factory(_size)
    found_size: ComboBoxView[str] = Factory(_found_size)


def _group() -> ComboBoxView[str]:
    return ComboBoxView[str](
        values={label: label.lower() for label in ("Wall 1", "Wall 2", "Wall 10", "Roof")},
        has_search=True,
        max_shown=2,
    )


@define_view
class _GroupMainView(MainView):
    group: ComboBoxView[str] = Factory(_group)


@define_view
class _HoursMainView(MainView):
    hours: CheckListView[int] = Factory(
        lambda: CheckListView[int](
            values={"Early morning": 5, "Morning": 9, "Noon": 12, "Evening": 19}, has_search=True
        )
    )


@define_view
class _HoursInRowMainView(MainView):
    hours: CheckListView[int] = Factory(
        lambda: CheckListView[int](
            values={"Early morning": 5, "Morning": 9, "Noon": 12, "Evening": 19},
            orientation=Orientation.HORIZONTAL,
        )
    )


@define_view
class _BasesMainView(MainView):
    bases: MultiComboBoxView[_Base] = Factory(
        lambda: MultiComboBoxView[_Base](
            values={"Unter": _Base.UNTER, "Hinter": _Base.HINTER, "Weiter": _Base.WEITER}
        )
    )


@define_view
class _SiteMainView(MainView):
    site: TreeView = Factory(lambda: TreeView(nodes=SITE, expanded=[("Building A",)]))


@define_view
class _SearchedSiteMainView(MainView):
    site: TreeView = Factory(
        lambda: TreeView(
            nodes=SITE, expanded=[("Building A",)], selected=("Parking",), has_search=True
        )
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["edge", "size", "found_size"])
async def test_a_choice_of_one_reports_the_user_s_pick_not_the_code_s(
    driver: Driver, name: str
) -> None:
    view = _OneChoiceMainView()
    field = getattr(view, name)
    first, picked, last = field.values.items()
    picks: list[object] = []
    field.value_changed.connect(picks.append)

    async with driver.open(view):
        assert (driver.chosen(field), picks) == (first[0], [])
        async with driver.by_code():
            field.value = None
        assert (driver.chosen(field), picks) == (None, [])
        async with driver.by_code():
            field.value = first[1]
        async with driver.by_code():
            field.values = dict((picked, last, first))  # the code's choice among the new ones
            field.value = last[1]
        assert (driver.chosen(field), picks) == (last[0], [])

        await driver.pick(field, picked[0])
        assert (field.value, driver.chosen(field), picks) == (picked[1], picked[0], [picked[1]])

        async with driver.by_code():
            field.value = None  # once the user picked one
        assert (driver.chosen(field), picks) == (None, [picked[1]])

        async with driver.by_code():
            field.value = picked[1]
        async with driver.by_code():
            field.values = dict((first,))  # without the code's choice: cleared
        assert (field.value, driver.chosen(field), picks) == (None, None, [picked[1]])


@pytest.mark.asyncio
async def test_a_drop_down_list_with_a_search_picks_among_the_choices_that_it_finds(
    driver: Driver,
) -> None:
    view = _GroupMainView()
    group = view.group
    picks: list[object] = []
    group.value_changed.connect(picks.append)

    async with driver.open(view):
        await driver.search(group, "WALL")
        assert (group.search, driver.listed(group)) == (
            "WALL",
            ["Wall 1", "Wall 2", "1 more: refine the search"],
        )
        await driver.search(group, "wall 1")
        assert driver.listed(group) == ["Wall 1", "Wall 10"]
        await driver.pick(group, "Wall 10")
        assert (group.value, driver.chosen(group), picks) == ("wall 10", "Wall 10", ["wall 10"])

        async with driver.by_code():
            group.values = {"Wall 1": "wall 1", "Wall 11": "wall 11", "Roof": "roof"}
        assert (group.value, driver.chosen(group), driver.listed(group)) == (
            None,
            None,
            ["Wall 1", "Wall 11"],
        )
        async with driver.by_code():
            group.search = ""
            group.max_shown = 1
        assert (driver.listed(group), picks) == (
            ["Wall 1", "2 more: refine the search"],
            ["wall 10"],
        )

        async with driver.by_code():
            group.has_search = False  # the list of every choice
        await driver.pick(group, "Wall 1")
        assert (group.value, driver.chosen(group), picks[1:]) == ("wall 1", "Wall 1", ["wall 1"])


@pytest.mark.asyncio
async def test_a_drop_down_list_with_a_search_reports_each_opening_by_the_user(
    driver: Driver,
) -> None:
    view = _GroupMainView()
    group = view.group
    openings: list[str] = []
    group.opened.connect(lambda: openings.append(group.search))

    async with driver.open(view):
        async with driver.by_code():
            group.search = "wall"
            group.values = {**group.values, "Wall 3": "wall 3"}
        assert openings == []

        await driver.open_list(group)
        assert openings == ["wall"]
        await driver.search(group, "wall 1")  # in the list open: no other opening
        await driver.pick(group, "Wall 10")  # closes it
        assert openings == ["wall"]
        await driver.open_list(group)
        assert openings == ["wall", "wall 1"]


_TEAMS = {"Sales": 1, "R&D": 2, "Q&A": 3}


def _team() -> RadioGroupView[int]:
    team = RadioGroupView[int](values=_TEAMS)
    team.value = 1
    return team


@define_view
class _TeamMainView(MainView):
    team: RadioGroupView[int] = Factory(_team)
    teams: CheckListView[int] = Factory(lambda: CheckListView[int](values=_TEAMS))


@pytest.mark.asyncio
async def test_a_choice_s_label_shows_as_the_app_wrote_it_and_gives_its_value(
    driver: Driver,
) -> None:
    view = _TeamMainView()
    async with driver.open(view):
        await driver.pick(view.team, "R&D")
        assert (view.team.value, driver.chosen(view.team)) == (2, "R&D")

        await driver.check(view.teams, "Q&A")
        assert view.teams.selected == [3]
        assert driver.checks(view.teams) == [("Sales", False), ("R&D", False), ("Q&A", True)]


def _checks(field: Any, chosen: list[object]) -> list[tuple[str, bool]]:
    return [(label, value in chosen) for label, value in field.values.items()]


@pytest.mark.asyncio
@pytest.mark.parametrize("main_view", [_HoursMainView, _HoursInRowMainView, _BasesMainView])
async def test_a_choice_of_several_reports_the_user_s_checks_not_the_code_s(
    driver: Driver, main_view: type[MainView]
) -> None:
    view = main_view()
    (field,) = [getattr(view, name) for name in ("hours", "bases") if hasattr(view, name)]
    labels = list(field.values)
    values = list(field.values.values())
    changes: list[list[object]] = []

    def hear(chosen: list[object]) -> None:
        changes.append(list(chosen))
        chosen.clear()  # the list is the callback's own

    field.selected_changed.connect(hear)

    async with driver.open(view):
        async with driver.by_code():
            field.selected = [values[2]]
        assert (driver.checks(field), driver.check_all_state(field), changes) == (
            _checks(field, [values[2]]),
            None,
            [],
        )

        await driver.check(field, labels[1])
        assert (field.selected, driver.checks(field), changes) == (
            [values[1], values[2]],
            _checks(field, [values[1], values[2]]),
            [[values[1], values[2]]],
        )
        await driver.check(field, labels[2])  # unchecked
        assert (field.selected, driver.checks(field), changes[1:]) == (
            [values[1]],
            _checks(field, [values[1]]),
            [[values[1]]],
        )

        async with driver.by_code():
            field.selected = values  # once the user checked one
        assert (driver.checks(field), driver.check_all_state(field)) == (
            _checks(field, values),
            True,
        )
        async with driver.by_code():
            field.selected = [values[0]]  # the check-all box from checked to partly
        assert (driver.checks(field), driver.check_all_state(field), len(changes)) == (
            _checks(field, [values[0]]),
            None,
            2,
        )
        async with driver.by_code():
            field.selected = []
        assert (driver.checks(field), driver.check_all_state(field), len(changes)) == (
            _checks(field, []),
            False,
            2,
        )


@pytest.mark.asyncio
async def test_a_check_list_shows_the_code_s_choice_among_the_choices_its_search_shows(
    driver: Driver,
) -> None:
    view = _HoursMainView()
    hours = view.hours
    changes: list[list[int]] = []
    hours.selected_changed.connect(changes.append)

    async with driver.open(view):
        await driver.search(hours, "MORN")
        assert (hours.search, driver.checks(hours)) == (
            "MORN",
            [("Early morning", False), ("Morning", False)],
        )

        async with driver.by_code():
            hours.selected = [12]  # a choice that the search hides
        assert (driver.checks(hours), driver.check_all_state(hours)) == (
            [("Early morning", False), ("Morning", False)],
            False,
        )
        async with driver.by_code():
            hours.search = ""
        assert (driver.checks(hours), driver.check_all_state(hours), changes) == (
            _checks(hours, [12]),
            None,
            [],
        )


@pytest.mark.asyncio
async def test_a_tree_reports_the_user_s_selections_and_toggles_not_the_code_s(
    driver: Driver,
) -> None:
    view = _SiteMainView()
    site = view.site
    selections: list[tuple[str, ...]] = []
    toggles: list[tuple[tuple[str, ...], bool]] = []
    site.selection_changed.connect(selections.append)
    site.toggled.connect(lambda path, is_expanded: toggles.append((path, is_expanded)))

    async with driver.open(view):
        async with driver.by_code():
            site.expanded = [("Building B",)]  # Building A collapsed
            site.selected = ("Building B", "Floor 1")
        assert (driver.expanded_nodes(site), driver.selected_node(site)) == (
            [("Building B",)],
            ("Building B", "Floor 1"),
        )
        assert (selections, toggles) == ([], [])

        await driver.toggle_node(site, ("Building B", "Floor 1"))
        assert (site.expanded, driver.expanded_nodes(site), toggles) == (
            [("Building B",), ("Building B", "Floor 1")],
            [("Building B",), ("Building B", "Floor 1")],
            [(("Building B", "Floor 1"), True)],
        )
        await driver.select_node(site, ("Building B", "Floor 1", "Lobby"))
        assert (site.selected, driver.selected_node(site), selections) == (
            ("Building B", "Floor 1", "Lobby"),
            ("Building B", "Floor 1", "Lobby"),
            [("Building B", "Floor 1", "Lobby")],
        )

        async with driver.by_code():
            site.expanded = [("Building A",)]  # once the user expanded one: the others collapsed
            site.selected = ("Parking",)  # once the user selected one
        assert (driver.expanded_nodes(site), driver.selected_node(site)) == (
            [("Building A",)],
            ("Parking",),
        )
        assert (len(selections), len(toggles)) == (1, 1)

        async with driver.by_code():
            site.expanded = []
        assert (driver.expanded_nodes(site), driver.selected_node(site)) == ([], ("Parking",))
        assert (len(selections), len(toggles)) == (1, 1)


@pytest.mark.asyncio
async def test_a_tree_s_search_shows_what_it_finds_and_then_the_tree_as_the_user_left_it(
    driver: Driver,
) -> None:
    view = _SearchedSiteMainView()
    site = view.site
    selections: list[tuple[str, ...]] = []
    toggles: list[tuple[tuple[str, ...], bool]] = []
    site.selection_changed.connect(selections.append)
    site.toggled.connect(lambda path, is_expanded: toggles.append((path, is_expanded)))

    async with driver.open(view):
        # in any case; the nodes above expanded, those found as the user left them
        await driver.search(site, "FLOOR 1")
        assert (site.search, driver.shown_nodes(site), driver.expanded_nodes(site)) == (
            "FLOOR 1",
            [
                ("Building A",),
                ("Building A", "Floor 1"),
                ("Building B",),
                ("Building B", "Floor 1"),
            ],
            [("Building A",), ("Building B",)],
        )
        assert (site.expanded, site.selected, driver.tree_note(site)) == (
            [("Building A",)],
            ("Parking",),  # hidden, still selected
            None,
        )

        # the arrow of a node that the search expands does nothing; the others, as always
        await driver.toggle_node(site, ("Building A",))  # expanded by the user too
        await driver.toggle_node(site, ("Building B",))
        await driver.toggle_node(site, ("Building A", "Floor 1"))
        assert (driver.expanded_nodes(site), toggles) == (
            [("Building A",), ("Building A", "Floor 1"), ("Building B",)],
            [(("Building A", "Floor 1"), True)],
        )
        assert ("Building A", "Floor 1", "Room 101") in driver.shown_nodes(site)

        await driver.search(site, "lobby")
        assert driver.shown_nodes(site) == [
            ("Building B",),
            ("Building B", "Floor 1"),
            ("Building B", "Floor 1", "Lobby"),
        ]
        await driver.search(site, "basement")
        assert (driver.shown_nodes(site), driver.tree_note(site)) == (
            [],
            "No node matches the search",
        )
        async with driver.by_code():
            site.nodes = [*SITE, TreeNode("Garden", [TreeNode("Basement")])]
        assert (driver.shown_nodes(site), driver.tree_note(site)) == (
            [("Garden",), ("Garden", "Basement")],
            None,
        )
        async with driver.by_code():
            site.nodes = SITE

        await driver.search(site, "")
        assert (driver.shown_nodes(site), driver.expanded_nodes(site)) == (
            [
                ("Building A",),
                ("Building A", "Floor 1"),
                ("Building A", "Floor 1", "Room 101"),
                ("Building A", "Floor 1", "Room 102"),
                ("Building A", "Floor 2"),
                ("Building B",),
                ("Parking",),
            ],
            [("Building A",), ("Building A", "Floor 1")],
        )
        assert (driver.selected_node(site), driver.tree_note(site), selections) == (
            ("Parking",),
            None,
            [],
        )


@define_view
class _SitesMainView(MainView):
    project: InputView = child(InputView)
    site: RadioGroupView[str] = child(RadioGroupView[str])
    checks: CheckListView[str] = child(CheckListView[str])
    comment: InputView = child(InputView)


@pytest.mark.asyncio
async def test_tab_reaches_new_choices_before_the_fields_below_them(driver: Driver) -> None:
    view = _SitesMainView()
    fields: list[View] = [view.project, view.site, view.checks, view.comment]
    async with driver.open(view):
        async with driver.by_code():  # none before
            view.site.values = {"Nantes": "nantes", "Lyon": "lyon"}
            view.checks.values = {"Wind": "wind", "Snow": "snow"}
        assert await driver.tab_through(fields) == fields

        async with driver.by_code():
            view.site.values = {"Brest": "brest", "Lille": "lille"}
            view.checks.values = {"Fire": "fire", "Flood": "flood"}
        assert await driver.tab_through(fields) == fields

        async with driver.by_code():
            view.site.orientation = Orientation.VERTICAL
            view.checks.orientation = Orientation.HORIZONTAL
        assert await driver.tab_through(fields) == fields


@define_view
class _GeneralTab(TabPage):
    note: InputView = child(InputView)


@define_view
class _SiteTab(TabPage):
    name: InputView = child(InputView)
    site: RadioGroupView[str] = child(RadioGroupView[str])
    checks: CheckListView[str] = child(CheckListView[str])


@define_view
class _SiteTabs(TabView):
    general: _GeneralTab = child(_GeneralTab, title="General")
    place: _SiteTab = child(_SiteTab, title="Site")


@define_view
class _SiteTabsMainView(MainView):
    tabs: _SiteTabs = child(_SiteTabs)
    comment: InputView = child(InputView)


@pytest.mark.asyncio
async def test_tab_reaches_in_order_the_first_choices_of_a_tab_opened_later(
    driver: Driver,
) -> None:
    view = _SiteTabsMainView()
    place = view.tabs.place
    fields: list[View] = [place.name, place.site, place.checks, view.comment]
    async with driver.open(view):
        await driver.click_tab(view.tabs, "Site")
        async with driver.by_code():
            place.site.values = {"Nantes": "nantes", "Lyon": "lyon"}
            place.checks.values = {"Wind": "wind", "Snow": "snow"}
        assert await driver.tab_through(fields) == fields
