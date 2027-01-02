"""Tests of the Textual radio groups, comboboxes, check lists and trees."""

from __future__ import annotations

import pytest

pytest.importorskip("textual")
pytest.importorskip("textual_fspicker")

import asyncio
from typing import TYPE_CHECKING, Optional, cast

from attrs import Factory, field
from rich.color import Color
from rich.style import Style
from textual.widgets import (
    RadioButton,
    Select,
)
from textual.widgets._select import SelectCurrent, SelectOverlay
from textual.widgets.collapsible import CollapsibleTitle
from typing_extensions import override

from composeui.core.registry import RendererType
from composeui.core.view import (
    STRETCH,
    CheckListView,
    ComboBoxView,
    HorizontalView,
    InputView,
    LabelView,
    ListView,
    MainView,
    MultiComboBoxView,
    NodeMark,
    Orientation,
    RadioGroupView,
    TreeNode,
    TreeView,
    VerticalView,
    child,
    define_view,
)
from composeui.core.view import (
    field as view_field,
)
from composeui.textualcore._renderers.navigation import TextualMainRenderer
from composeui.textualcore.textualrenderer import PIXELS_PER_ROW, TextualWidgetRenderer
from composeui.textualcore.widgets.composechecklist import ComposeCheckList, ComposeMultiComboBox
from composeui.textualcore.widgets.composecombobox import ComposeComboBox
from composeui.textualcore.widgets.composeradioset import ComposeRadioSet
from composeui.textualcore.widgets.composetree import ComposeSearchTree, ComposeTree
from tests.buildings import (
    CAPPED_TREE_HEIGHT,
    SITE,
    SiteMainView,
    TallSiteMainView,
    styled_site,
)
from tests.choices import Base, ChoicesMainView, GroupMainView, OrientedMainView
from tests.filters import FiltersMainView
from tests.pipeform import EdgeType, PipeMainView
from tests.textualcore.support import (
    _app_of,
    _click_laid_out,
    _field_widget,
    _set_search_delay,
    _wait_until,
    _widget,
)
from tests.translated import TranslatedMainView

if TYPE_CHECKING:
    from textual.widget import Widget


@pytest.mark.asyncio
async def test_a_check_list_checks_the_view_s_values_its_check_all_box_those_the_search_shows() -> (
    None
):
    view = ChoicesMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    renderer = view.hours.renderer
    assert isinstance(renderer, TextualWidgetRenderer)
    check_list = renderer.widget
    assert isinstance(check_list, ComposeCheckList)
    seen: list[list[int]] = []
    view.hours.selected_changed.connect(seen.append)

    async with app.run_test() as pilot:
        await pilot.pause()
        check_list.search_input.focus()
        await pilot.press(*"MORN")
        await pilot.pause()
        prompts = [str(option.prompt) for option in check_list.choices.options]
        assert (view.hours.search, prompts) == ("MORN", ["Early morning", "Morning"])
        check_list.choices.focus()
        await pilot.press("home", "down", "space")
        await pilot.pause()
        assert (view.hours.selected, seen) == ([9], [[9]])
        assert check_list.check_all.BUTTON_INNER == "-"  # partly checked

        check_list.check_all.focus()
        await pilot.press("space")  # partly checked: checks all those shown
        await pilot.pause()
        assert (view.hours.selected, seen[-1]) == ([5, 9], [5, 9])
        assert (check_list.check_all.value, check_list.check_all.BUTTON_INNER) == (True, "X")

        view.hours.search = ""
        view.hours.values = {"Dawn": 5, "Day": 9, "Dusk": 12, "Night": 19}  # the same keys
        await pilot.pause()
        prompts = [str(option.prompt) for option in check_list.choices.options]
        assert prompts == ["Dawn", "Day", "Dusk", "Night"]


def _lines(widgets: list[RadioButton]) -> list[list[str]]:
    """Get the labels of `widgets` line by line, as laid out: a line per top."""
    tops = sorted({widget.region.y for widget in widgets})
    return [
        [
            str(widget.label)
            for widget in sorted(widgets, key=lambda widget: widget.region.x)
            if widget.region.y == top
        ]
        for top in tops
    ]


@pytest.mark.asyncio
async def test_radio_buttons_wrap_onto_the_next_line_or_stand_one_above_the_other() -> None:
    view = OrientedMainView()
    app = _app_of(view)
    group = _widget(view.edge)
    assert isinstance(group, ComposeRadioSet)

    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        buttons = list(group.query(RadioButton))
        assert _lines(buttons) == [["Normal", "Chamfer", "Fillet"]]
        # room for two of them, each with the margin after it
        two = sum(button.outer_size.width + 2 for button in buttons[:2])
        group.styles.width = group.styles.gutter.width + two
        await _wait_until(pilot, lambda: _lines(buttons) == [["Normal", "Chamfer"], ["Fillet"]])

        view.edge.orientation = Orientation.VERTICAL
        await _wait_until(pilot, lambda: _lines(buttons) == [["Normal"], ["Chamfer"], ["Fillet"]])
        # the same buttons, the choice kept
        assert [button.value for button in buttons] == [False, True, False]


@pytest.mark.asyncio
async def test_a_check_list_side_by_side_shows_the_choice_that_code_made_in_either_layout() -> None:
    view = OrientedMainView()
    app = _app_of(view)
    widget = _widget(view.hours)
    assert isinstance(widget, ComposeCheckList)
    check_list = widget  # narrowed for the function below too

    def boxes() -> list[tuple[str, bool]]:
        return [(str(box.label), box.value) for box in check_list.row_boxes]

    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        assert boxes() == [("Morning", False), ("Noon", True), ("Evening", False)]
        assert len({box.region.y for box in check_list.row_boxes}) == 1
        assert not check_list.choices.display

        # changed while the list was hidden: shown as it is now once the list shows
        view.hours.values = {"Dawn": 5, "Noon": 12}
        view.hours.selected = [5]
        await pilot.pause()
        view.hours.orientation = Orientation.VERTICAL
        await pilot.pause()
        listed = [str(option.prompt) for option in check_list.choices.options]
        assert (listed, check_list.choices.selected) == (["Dawn", "Noon"], ["0"])
        assert not check_list.row.display

        view.hours.selected = [12]
        await pilot.pause()
        view.hours.orientation = Orientation.HORIZONTAL
        await _wait_until(pilot, lambda: boxes() == [("Dawn", False), ("Noon", True)])


@pytest.mark.asyncio
async def test_a_box_side_by_side_clicked_before_the_app_changes_the_choices_changes_nothing() -> (
    None
):
    view = OrientedMainView()
    app = _app_of(view)
    widget = _widget(view.hours)
    assert isinstance(widget, ComposeCheckList)
    changes: list[list[int]] = []
    view.hours.selected_changed.connect(changes.append)

    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        widget.row_boxes[0].value = True  # the user's click: its message waits in the queue
        view.hours.selected = [19]  # the app's change, before Textual reads the click
        await pilot.pause()
        assert (view.hours.selected, changes) == ([19], [])

        widget.row_boxes[0].value = True
        view.hours.values = {"Dawn": 5, "Noon": 12}  # the box clicked is gone
        await pilot.pause()
        assert (view.hours.selected, changes) == ([], [])


@pytest.mark.asyncio
async def test_a_multi_combobox_is_a_collapsible_titled_with_the_choice() -> None:
    view = ChoicesMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    combobox = _field_widget(view.bases.renderer)
    assert isinstance(combobox, ComposeMultiComboBox)

    async with app.run_test() as pilot:
        await pilot.pause()
        assert (combobox.title, combobox.collapsed) == ("None", True)
        await pilot.click(combobox.query_one(CollapsibleTitle))
        await pilot.pause()
        combobox.check_list.choices.focus()
        await pilot.press("home", "down", "down", "space")
        await pilot.pause()
        assert (view.bases.selected, combobox.title) == ([Base.WEITER], "Weiter")
        view.bases.selected = [Base.UNTER, Base.HINTER]
        await pilot.pause()
        assert combobox.title == "2 selected"


@pytest.mark.asyncio
async def test_textual_radio_group_with_nonnull_initial_value_mounts_without_crashing() -> None:
    """A radio group whose `value` is already non-None on first render used to crash.

    `refresh()` fires "values" (rebuild) and "value" (select) back to back; the
    rebuild's `remove_children()`/`mount()` are asynchronous, so selecting a button
    before that rebuild actually lands raced with it - Textual's own `RadioSet`
    then crashed trying to look up a button that had since been removed.
    `EdgeTypeView` in `tests/pipeform.py` sets a non-None `value` right after
    `values` in `__attrs_post_init__`, which triggers exactly this path.
    """
    view = PipeMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None

    async with app.run_test() as pilot:
        await pilot.pause()
        await pilot.pause()
        widget = _field_widget(view.pages.inputs.pipe_form.edge_type.renderer)
        assert isinstance(widget, ComposeRadioSet)
        assert widget.value() == EdgeType.Normal
        assert view.pages.inputs.pipe_form.edge_type.value == EdgeType.Normal


@pytest.mark.asyncio
async def test_a_radio_group_shows_no_choice_when_its_choice_is_gone() -> None:
    view = PipeMainView()
    app = _app_of(view)
    edge = view.pages.inputs.pipe_form.edge_type

    async with app.run_test() as pilot:
        await pilot.pause()
        await pilot.pause()
        widget = _field_widget(edge.renderer)
        assert isinstance(widget, ComposeRadioSet)
        assert widget.pressed_index != -1

        edge.value = EdgeType.Chamfer
        await pilot.pause()
        await pilot.pause()
        assert widget.value() == EdgeType.Chamfer
        edge.values = {"Normal": EdgeType.Normal}  # without the choice selected
        await pilot.pause()
        await pilot.pause()
        assert edge.value is None
        assert widget.pressed_index == -1


def _tree_lines(tree: ComposeTree) -> list[tuple[str, bool]]:
    """Get a tree's lines as shown: each node's label, and whether it is marked selected."""
    lines = []
    for line in range(tree.last_line + 1):
        node = tree.get_node_at_line(line)
        assert node is not None
        label = tree.render_label(node, Style(), Style())
        is_marked = any(isinstance(span.style, Style) and span.style.bold for span in label.spans)
        lines.append((label.plain, is_marked))
    return lines


@define_view
class _GradesMainView(MainView):
    grade: RadioGroupView[int] = child(RadioGroupView[int], values={"A": 1, "B": 2})


def _cursor_of(radio_set: ComposeRadioSet[int]) -> list[str]:
    """Get the label of the button that shows the keys' cursor."""
    return [str(button.label) for button in radio_set.query(".-selected").results(RadioButton)]


def _styles_of(button: RadioButton) -> list[Optional[Style]]:
    """Get the styles of a button's line, as drawn."""
    return [segment.style for segment in button.render_line(0)]


@pytest.mark.asyncio
async def test_the_first_key_in_a_radio_group_without_a_choice_picks_its_first_button() -> None:
    view = _GradesMainView()
    app = _app_of(view)
    async with app.run_test() as pilot:
        await pilot.pause()
        view.grade.values = {"C": 3, "D": 4}
        radio_set = app.screen.query_one(ComposeRadioSet)
        await _wait_until(pilot, lambda: _cursor_of(radio_set) == ["C"])

        # without the focus, the first button doesn't look chosen
        first, second = radio_set.query(RadioButton)
        await _wait_until(pilot, lambda: _styles_of(first) == _styles_of(second))

        radio_set.focus()
        await _wait_until(pilot, lambda: _styles_of(first) != _styles_of(second))
        await pilot.press("space")
        await _wait_until(pilot, lambda: view.grade.value == 3)

        # the cursor is on the value's button once they are built again
        view.grade.value = 4
        view.grade.values = {"E": 5, "D": 4, "F": 6}
        await _wait_until(pilot, lambda: _cursor_of(radio_set) == ["D"])
        await pilot.press("down", "space")
        await _wait_until(pilot, lambda: view.grade.value == 6)

        # without the focus, the button chosen is marked, not the one that the keys are on
        await pilot.press("up")
        app.screen.set_focus(None)
        plain, passed, chosen = radio_set.query(RadioButton)
        await _wait_until(pilot, lambda: _styles_of(passed) == _styles_of(plain))
        assert _styles_of(chosen)[-1] != _styles_of(plain)[-1]  # its label


@pytest.mark.asyncio
async def test_a_pick_that_changes_its_group_s_values_leaves_the_keys_on_a_button() -> None:
    view = _GradesMainView()
    app = _app_of(view)

    def show_more(value: Optional[int]) -> None:
        if value == 2:
            view.grade.values = {"C": 3}

    view.grade.value_changed.connect(show_more)
    async with app.run_test() as pilot:
        radio_set = app.screen.query_one(ComposeRadioSet)
        await _wait_until(pilot, lambda: _cursor_of(radio_set) == ["A"])
        radio_set.focus()
        await pilot.press("down", "space")
        await _wait_until(pilot, lambda: _cursor_of(radio_set) == ["C"])
        await pilot.press("space")
        await _wait_until(pilot, lambda: view.grade.value == 3)


@pytest.mark.asyncio
async def test_a_radio_button_held_down_gives_the_focus_to_its_group() -> None:
    view = _GradesMainView()
    app = _app_of(view)
    async with app.run_test() as pilot:
        await pilot.pause()
        view.grade.values = {"C": 3, "D": 4}
        radio_set = app.screen.query_one(ComposeRadioSet)
        await _wait_until(pilot, lambda: _cursor_of(radio_set) == ["C"])
        await pilot.mouse_down(radio_set.query(RadioButton).last())
        await _wait_until(pilot, lambda: app.focused is radio_set)


@pytest.mark.asyncio
async def test_a_tree_selects_its_nodes_by_enter_or_click_and_expands_them_by_space() -> None:
    view = SiteMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    site = view.site
    assert isinstance(site.renderer, TextualWidgetRenderer)
    widget = site.renderer.widget
    assert isinstance(widget, ComposeSearchTree)
    tree = widget.node_tree
    selections: list[tuple[str, ...]] = []
    toggles: list[tuple[tuple[str, ...], bool]] = []
    site.selection_changed.connect(selections.append)
    site.toggled.connect(lambda path, is_expanded: toggles.append((path, is_expanded)))

    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        assert [label for label, _ in _tree_lines(tree)] == [
            "▼ Building A",
            "▶ Floor 1",
            "▶ Floor 2",
            "▶ Building B",
            "Parking",
        ]
        await pilot.click(tree, offset=(8, 2))
        await pilot.pause()
        assert (site.selected, selections) == (
            ("Building A", "Floor 2"),
            [("Building A", "Floor 2")],
        )
        assert _tree_lines(tree)[2] == ("▶ Floor 2", True)
        assert site.expanded == [("Building A",)]  # a click selects, without toggling

        tree.focus()
        await pilot.press("space")  # the node under the cursor
        await pilot.pause()
        assert site.expanded == [("Building A",), ("Building A", "Floor 2")]
        assert toggles == [(("Building A", "Floor 2"), True)]
        await pilot.press("down", "enter")
        await pilot.pause()
        assert selections[-1] == ("Building A", "Floor 2", "Room 201")
        assert [marked for _, marked in _tree_lines(tree)] == [
            False,
            False,
            False,
            True,
            False,
            False,
        ]

        site.expanded = []
        site.selected = ("Parking",)
        await pilot.pause()
        # new nodes keep the selection still in them
        site.nodes = [*site.nodes, TreeNode("Garden")]
        await pilot.pause()
        assert _tree_lines(tree)[-2:] == [("Parking", True), ("Garden", False)]


@pytest.mark.asyncio
async def test_a_tree_shows_its_nodes_style_and_mark_after_the_label() -> None:
    view = SiteMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    site = view.site
    assert isinstance(site.renderer, TextualWidgetRenderer)
    widget = site.renderer.widget
    assert isinstance(widget, ComposeSearchTree)
    tree = widget.node_tree

    async with app.run_test(size=(80, 30)) as pilot:
        site.nodes = styled_site("building.png")  # a terminal shows no icon
        site.selected = ("Building A", "Room 101")
        await pilot.pause()
        labels = {}
        for line in range(tree.last_line + 1):
            node = tree.get_node_at_line(line)
            assert node is not None
            label = tree.render_label(node, Style(), Style())
            labels[label.plain] = label
        assert list(labels) == ["▼ Building A", "Room 101 ✓", "Room 102 ✗", "Parking !"]

        def style_of(label: str, text: str) -> Style:
            start = label.index(text)
            return labels[label].get_style_at_offset(app.console, start)

        assert style_of("▼ Building A", "Building").bold
        assert not style_of("▼ Building A", "Building").underline
        assert style_of("Parking !", "Parking").underline
        assert not style_of("Parking !", "Parking").bold
        # the mark in its own color, the selected label's left out
        selected, done = style_of("Room 101 ✓", "Room"), style_of("Room 101 ✓", "✓")
        assert selected.color != done.color
        assert {
            done.color,
            style_of("Room 102 ✗", "✗").color,
            style_of("Parking !", "!").color,
        } == {
            Color.parse("green"),
            Color.parse("red"),
            Color.parse("orange1"),
        }


@pytest.mark.asyncio
async def test_a_tree_s_running_mark_turns_while_the_app_animates() -> None:
    view = SiteMainView()
    app = _app_of(view)
    app.animation_level = "full"
    widget = _widget(view.site)
    assert isinstance(widget, ComposeSearchTree)
    tree = widget.node_tree

    def line() -> str:
        # as drawn: the tree keeps a line until its node is refreshed
        return tree.render_line(0).text.strip()

    async with app.run_test(size=(80, 30)) as pilot:
        view.site.nodes = [TreeNode("Survey", mark=NodeMark.RUNNING)]
        await pilot.pause()
        # turn after turn: a single redraw of the tree, after the nodes changed, shows one
        turns = {line()}

        def turned() -> bool:
            turns.add(line())
            return len(turns) >= 3

        await _wait_until(pilot, turned)
        assert {turn[-1] for turn in turns} <= set("⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏")


@pytest.mark.asyncio
async def test_a_tree_reports_a_node_selected_once_and_its_collapse() -> None:
    view = SiteMainView()
    app = _app_of(view)
    site = view.site
    widget = _widget(site)
    assert isinstance(widget, ComposeSearchTree)
    tree = widget.node_tree
    selections: list[tuple[str, ...]] = []
    toggles: list[tuple[tuple[str, ...], bool]] = []
    site.selection_changed.connect(selections.append)
    site.toggled.connect(lambda path, is_expanded: toggles.append((path, is_expanded)))

    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        tree.focus()
        await pilot.press("down", "enter", "enter")  # the top node, twice
        await pilot.press("space")  # it was expanded
        await pilot.pause()

        assert selections == [("Building A",)]
        assert toggles == [(("Building A",), False)]


@pytest.mark.asyncio
async def test_a_tree_searches_once_the_user_pauses_and_its_button_empties_the_search(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    view = SiteMainView()
    view.site.has_search = True
    app = _app_of(view)
    widget = _widget(view.site)
    assert isinstance(widget, ComposeSearchTree)

    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        assert not widget.clear_search.display
        widget.search.focus()
        _set_search_delay(monkeypatch, 60_000)  # the keys come within it, on a slow machine too
        await pilot.press(*"lobb")
        assert widget.clear_search.display
        assert view.site.search == ""  # once the user stops typing: one search, not five
        _set_search_delay(monkeypatch, 10)
        await pilot.press("y")
        # the timer's search, without Enter
        await _wait_until(pilot, lambda: view.site.search == "lobby")
        assert [label for label, _ in _tree_lines(widget.node_tree)] == [
            "▼ Building B",
            "▼ Floor 1",
            "Lobby",
        ]

        await _click_laid_out(pilot, widget.clear_search)
        await _wait_until(pilot, lambda: view.site.search == "")
        assert len(_tree_lines(widget.node_tree)) == 5  # as left: Building A expanded alone
        assert (widget.clear_search.display, widget.search.has_focus) == (False, True)

        _set_search_delay(monkeypatch, 60_000)
        await pilot.press(*"floor")
        view.site.has_search = False  # while the search waits for its delay: given up
        assert (widget.search.value, view.site.search) == ("", "")


@pytest.mark.asyncio
async def test_a_tree_ignores_a_toggle_of_a_node_that_its_search_has_built_again_since() -> None:
    view = SiteMainView()
    site = view.site
    site.has_search, site.search = True, "floor"
    app = _app_of(view)
    widget = _widget(site)
    assert isinstance(widget, ComposeSearchTree)
    toggles: list[tuple[tuple[str, ...], bool]] = []
    site.toggled.connect(lambda path, is_expanded: toggles.append((path, is_expanded)))

    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        building_a, building_b = widget.node_tree.root.children
        building_a.toggle()  # collapsed
        building_b.children[0].toggle()  # expanded
        site.search = ""  # before Textual handles the messages of both
        await pilot.pause()
        assert (toggles, site.expanded) == ([], [("Building A",)])
        assert [label for label, _ in _tree_lines(widget.node_tree)] == [
            "▼ Building A",
            "▶ Floor 1",
            "▶ Floor 2",
            "▶ Building B",
            "Parking",
        ]


@pytest.mark.asyncio
async def test_a_tree_s_cursor_is_back_on_its_selected_node_once_the_search_shows_it() -> None:
    view = SiteMainView()
    site = view.site
    site.has_search, site.selected = True, ("Parking",)
    app = _app_of(view)
    widget = _widget(site)
    assert isinstance(widget, ComposeSearchTree)

    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        site.search = "lobby"  # three lines, the node selected hidden
        await pilot.pause()
        site.search = ""
        await pilot.pause()
        widget.node_tree.focus()
        await pilot.press("up", "enter")  # from Parking, the last node
        await _wait_until(pilot, lambda: site.selected == ("Building B",))


@define_view
class _SiteRow(HorizontalView):
    site: TreeView = field(factory=lambda: TreeView(nodes=SITE), metadata={STRETCH: 0})
    plan: LabelView = child(LabelView, text="Plan")


@define_view
class _SiteRowMainView(MainView):
    row: _SiteRow = Factory(_SiteRow)


@pytest.mark.asyncio
async def test_a_tree_without_a_share_of_its_row_is_as_wide_as_its_nodes_or_its_search() -> None:
    view = _SiteRowMainView()
    site = view.row.site
    app = _app_of(view)
    tree, plan = _widget(site), _widget(view.row.plan)

    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        assert (tree.region.width, plan.region.x) == (len("▶ Building A"), tree.region.right)
        site.has_search = True
        await _wait_until(pilot, lambda: tree.region.width == 24)
        assert (plan.region.x, plan.region.right) == (tree.region.right, 80)


@pytest.mark.asyncio
async def test_a_combobox_without_a_value_shows_none() -> None:
    view = TranslatedMainView()
    app = _app_of(view)
    combobox = _field_widget(view.shape.size.renderer)
    assert isinstance(combobox, ComposeComboBox)

    async with app.run_test(size=(80, 24)) as pilot:
        # the renderer sets the value after the next refresh, which a slow machine makes late
        await _wait_until(pilot, lambda: not combobox.is_blank())
        view.shape.size.value = None
        await _wait_until(pilot, combobox.is_blank)


@pytest.mark.asyncio
async def test_a_none_choice_is_shown_selected_and_picked_back() -> None:
    view = FiltersMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    region, shown = view.form.region, view.form.shown
    picked: list[object] = []
    region.value_changed.connect(picked.append)

    async with app.run_test() as pilot:
        combobox = _field_widget(region.renderer)
        radios = _field_widget(shown.renderer)
        assert isinstance(combobox, ComposeComboBox)
        assert isinstance(radios, ComposeRadioSet)
        await asyncio.wait_for(combobox.wait_for_refresh(), timeout=5)
        await pilot.pause()
        assert combobox.value is None  # the "All regions" option, not Select.NULL
        assert radios.pressed_index == 0
        region.value = "south"
        await asyncio.wait_for(combobox.wait_for_refresh(), timeout=5)
        await pilot.pause()

        combobox.value = None  # what picking "All regions" does
        await pilot.pause()
        assert (region.value, picked) == (None, [None])

        region.values = {"North": "north"}  # no None among them: None selects nothing again
        await asyncio.wait_for(combobox.wait_for_refresh(), timeout=5)
        await pilot.pause()

        assert combobox.value is Select.NULL


@pytest.mark.asyncio
async def test_a_combobox_shows_the_search_set_before_the_app_runs_in_its_open_list() -> None:
    view = GroupMainView()
    app = _app_of(view)
    group = view.form.group
    group.search = "wall 1"  # before the widget is mounted
    group.max_shown = 2

    async with app.run_test() as pilot:
        await pilot.pause()
        combobox = _field_widget(group.renderer)
        assert isinstance(combobox, ComposeComboBox)
        label = combobox.query_one(SelectCurrent).query_one("#label")
        # closed: the choice, which the renderer shows after a refresh
        await _wait_until(pilot, lambda: str(label.render()) == "Wall 5")
        combobox.focus()
        await pilot.press("enter")
        options = combobox.query_one(SelectOverlay).options
        assert [str(option.prompt) for option in options] == [
            "Wall 1",
            "Wall 10",
            "2 more: refine the search",
        ]
        assert str(label.render()) == "⌕ wall 1"  # open: the search


@pytest.mark.asyncio
async def test_a_tree_shows_the_lines_of_its_max_height() -> None:
    view = TallSiteMainView()
    app = _app_of(view)
    widget = _widget(view.site)
    assert isinstance(widget, ComposeSearchTree)
    lines = CAPPED_TREE_HEIGHT // PIXELS_PER_ROW

    async with app.run_test(size=(80, 40)) as pilot:
        # without its cap, its CSS's 20 lines
        await _wait_until(pilot, lambda: widget.node_tree.region.height == lines)
        view.site.max_height = None
        await _wait_until(pilot, lambda: widget.node_tree.region.height == 20)


_STEEL = "Structural steel S355 hot rolled, normalized"


@define_view
class _NarrowListsRow(HorizontalView):
    material: ComboBoxView[int] = child(ComboBoxView, values={"Copper": 1, _STEEL: 2}, value=2)
    parts: MultiComboBoxView[int] = child(
        MultiComboBoxView, values={"Copper": 1, _STEEL: 2}, selected=[2]
    )
    note: InputView = field(factory=InputView, metadata={STRETCH: 2})


@define_view
class _NarrowListsMainView(MainView):
    row: _NarrowListsRow = child(_NarrowListsRow)


def _shown_lines(widget: Widget) -> list[str]:
    """Get the lines of the screen where `widget` is, cut to its columns."""
    region = widget.region
    strips = widget.screen._compositor.render_strips()  # noqa: SLF001 (the real screen)
    return [strip.crop(region.x, region.right).text for strip in strips[region.y : region.bottom]]


@pytest.mark.asyncio
async def test_a_list_narrower_than_its_choice_cuts_it_on_one_line_and_shows_it_whole_open() -> (
    None
):
    view = _NarrowListsMainView()
    app = _app_of(view)
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        material, parts = _widget(view.row.material), _widget(view.row.parts)
        await _wait_until(pilot, lambda: "…" in "".join(_shown_lines(material)))
        assert "Structural" in _shown_lines(material)[1]
        assert len(_shown_lines(material)) == 3  # its border around one line
        assert len(_shown_lines(parts)) == 3
        assert "…" in _shown_lines(parts)[1]

        material.focus()
        await pilot.press("enter")
        overlay = material.query_one(SelectOverlay)
        await _wait_until(pilot, lambda: overlay.region.area > 0)
        words = " ".join(line.strip("│ ") for line in _shown_lines(overlay)[1:-1])
        assert _STEEL in words
        assert len(_shown_lines(material)) == 3


@pytest.mark.asyncio
async def test_a_search_longer_than_its_narrow_list_shows_the_last_keys_typed() -> None:
    view = _NarrowListsMainView()
    view.row.material.has_search = True
    app = _app_of(view)
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        material = _widget(view.row.material)
        material.focus()
        await pilot.press("enter", *"structural steel s355")
        await _wait_until(pilot, lambda: any("s355" in line for line in _shown_lines(material)))


@define_view
class _ListWithoutShareRow(HorizontalView):
    material: ComboBoxView[int] = field(
        factory=lambda: ComboBoxView(values={"Copper": 1, "Aluminium": 2}, value=1),
        metadata={STRETCH: 0},
    )
    note: InputView = child(InputView)


@define_view
class _ListWithoutShareMainView(MainView):
    row: _ListWithoutShareRow = child(_ListWithoutShareRow)


@pytest.mark.asyncio
async def test_a_list_without_a_share_of_its_row_is_as_wide_as_its_longest_choice() -> None:
    view = _ListWithoutShareMainView()
    app = _app_of(view)
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        material, note = _widget(view.row.material), _widget(view.row.note)
        around = 6  # its border, its padding and its arrow
        await _wait_until(pilot, lambda: material.region.width == len("Aluminium") + around)
        assert note.region.right == 80

        view.row.material.has_search = True
        view.row.material.search_text = "Search a material"
        await _wait_until(
            pilot, lambda: material.region.width == len("⌕ Search a material") + around
        )

        view.row.material.values = {"Copper": 1, _STEEL: 2}
        await _wait_until(pilot, lambda: material.region.width == len(_STEEL) + around)
        assert note.region.right == 80

        view.row.material.values = {_STEEL * 3: 1}  # longer than the row
        await _wait_until(pilot, lambda: material.region.width == 80)


_PARTS = {"Copper": 1, "Aluminium": 2, _STEEL: 3}


@define_view
class _PartsWithoutShareRow(HorizontalView):
    parts: MultiComboBoxView[int] = view_field(child(MultiComboBoxView, values=_PARTS), stretch=0)
    note: InputView = child(InputView)


@define_view
class _PartsWithoutShareMainView(MainView):
    row: _PartsWithoutShareRow = child(_PartsWithoutShareRow)


@pytest.mark.asyncio
async def test_a_multi_combobox_without_a_share_keeps_the_width_that_its_open_list_needs() -> None:
    view = _PartsWithoutShareMainView()
    parts_view = view.row.parts
    parts_view.has_search = True
    app = _app_of(view)
    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        parts, note = _widget(parts_view), _widget(view.row.note)
        assert isinstance(parts, ComposeMultiComboBox)
        closed = parts.region.width
        assert note.region.right == 80

        parts.query_one(CollapsibleTitle).focus()
        await pilot.press("enter")
        await _wait_until(pilot, lambda: any(_STEEL in line for line in _shown_lines(parts)))
        assert "Aluminium" in "".join(_shown_lines(parts))
        assert parts.region.width == closed

        # the longest choice hidden by the search
        parts.check_list.search_input.focus()
        await pilot.press(*"copper")
        await _wait_until(pilot, lambda: not any(_STEEL in line for line in _shown_lines(parts)))
        assert parts.region.width == closed


@pytest.mark.asyncio
async def test_a_closed_multi_combobox_without_a_share_has_room_for_all_that_it_can_show() -> None:
    view = _PartsWithoutShareMainView()
    parts_view = view.row.parts
    app = _app_of(view)
    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        parts, note = _widget(parts_view), _widget(view.row.note)

        async def has_width(width: int) -> None:
            await _wait_until(pilot, lambda: parts.region.width == width)
            assert note.region.right == 80

        async def has_title(title: str) -> None:
            await _wait_until(pilot, lambda: title in _shown_lines(parts)[1])

        # its frame, its list's indent and frame, a choice's box and the scroll bar
        around_choice = 4 + 3 + 4 + 4 + 1
        await has_width(len(_STEEL) + around_choice)
        parts_view.search = "copper"
        parts_view.values = {"Copper": 1, _STEEL + " bars": 2}  # the search hides the longest
        await has_width(len(_STEEL + " bars") + around_choice)

        parts_view.values = {"A": 1, "B": 2, "C": 3}
        parts_view.has_search = True
        for text in ("Search one of the parts", "Search one of the parts here"):
            parts_view.search_text = text
            await has_width(len(text) + 4 + 3 + 4)  # the frames and the indent
        parts_view.has_search = False

        # the title's texts, each with the frame, the arrow and its padding, before they show
        parts_view.selected = [1]
        for name, text, selected, shown in (
            ("empty_text", "No part of this building", [], "No part of this building"),
            ("count_text", "{count} parts of this building", [1, 2], "2 parts of this building"),
            ("check_all_text", "Every part of this whole building", [1, 2, 3], None),
        ):
            parts_view.has_check_all = False  # its box is wider than the title
            setattr(parts_view, name, text)
            title = text.replace("{count}", "3") if shown is None else shown
            await has_width(len(title) + 4 + 4)
            parts_view.selected = selected
            await has_title(title)
        parts_view.has_check_all = True
        box = 3 + 2 + 2 + 2  # the mark, the spaces around the text, the padding and the border
        await has_width(len("Every part of this whole building") + box + 3 + 4)

        parts_view.values = {_STEEL * 4: 1}  # longer than the row
        await _wait_until(pilot, lambda: parts.region.width == 80)


@define_view
class _Column(VerticalView):
    material: ComboBoxView[int] = child(ComboBoxView, values={"Copper": 1, "Aluminium": 2})


@define_view
class _ColumnsRow(HorizontalView):
    left: _Column = view_field(_Column, stretch=0)
    right: _Column = child(_Column)


@define_view
class _ColumnsMainView(MainView):
    row: _ColumnsRow = child(_ColumnsRow)


@pytest.mark.asyncio
async def test_a_list_is_as_wide_as_its_choices_in_a_column_without_a_share_else_fills_it() -> None:
    view = _ColumnsMainView()
    app = _app_of(view)
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        left, right = _widget(view.row.left.material), _widget(view.row.right.material)
        around = 6  # its border, its padding and its arrow
        await _wait_until(pilot, lambda: left.region.width == len("Aluminium") + around)
        assert (right.region.x, right.region.right) == (left.region.right, 80)

        view.row.left.material.values = {"Copper": 1, _STEEL: 2}
        await _wait_until(pilot, lambda: left.region.width == len(_STEEL) + around)
        assert (right.region.x, right.region.right) == (left.region.right, 80)


@define_view
class _ChoicesColumn(VerticalView):
    checks: CheckListView[int] = child(CheckListView, values=_PARTS)
    radios: RadioGroupView[int] = child(RadioGroupView, values=_PARTS)
    parts: MultiComboBoxView[int] = child(MultiComboBoxView, values=_PARTS)


@define_view
class _ChoicesRow(HorizontalView):
    column: _ChoicesColumn = view_field(_ChoicesColumn, stretch=0)
    note: InputView = child(InputView)


@define_view
class _ChoicesRowMainView(MainView):
    row: _ChoicesRow = child(_ChoicesRow)


@pytest.mark.parametrize(
    ("name", "orientation"),
    [
        ("checks", Orientation.VERTICAL),
        ("checks", Orientation.HORIZONTAL),
        ("radios", Orientation.VERTICAL),
        ("radios", Orientation.HORIZONTAL),
        ("parts", Orientation.VERTICAL),
    ],
)
@pytest.mark.asyncio
async def test_a_choice_in_a_column_without_a_share_shows_whole_and_leaves_the_rest_of_the_row(
    name: str, orientation: Orientation
) -> None:
    view = _ChoicesRowMainView()
    column = view.row.column
    column.checks.orientation = column.radios.orientation = orientation
    for other in column.children_views:
        other.is_visible = other is getattr(column, name)
    app = _app_of(view)
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        widget, note = _widget(getattr(column, name)), _widget(view.row.note)
        await _wait_until(pilot, lambda: note.region.width > 0)
        assert (note.region.x, note.region.right) == (widget.region.right, 120)
        if name == "parts":
            widget.query_one(CollapsibleTitle).focus()
            await pilot.press("enter")
        await _wait_until(pilot, lambda: any(_STEEL in line for line in _shown_lines(widget)))
        if orientation is Orientation.HORIZONTAL:  # on one line, as there is room
            assert any(all(label in line for label in _PARTS) for line in _shown_lines(widget))


@define_view
class _ChecksRow(HorizontalView):
    checks: CheckListView[int] = view_field(
        child(CheckListView, values={_STEEL: 0, **{f"Part {n}": n for n in range(1, 15)}}),
        stretch=0,
    )
    note: InputView = child(InputView)


@define_view
class _ChecksRowMainView(MainView):
    row: _ChecksRow = child(_ChecksRow)


@pytest.mark.asyncio
async def test_a_long_check_list_without_a_share_shows_its_choices_beside_its_scroll_bar() -> None:
    view = _ChecksRowMainView()
    app = _app_of(view)
    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        checks, note = _widget(view.row.checks), _widget(view.row.note)
        assert isinstance(checks, ComposeCheckList)
        await _wait_until(pilot, lambda: any(_STEEL in line for line in _shown_lines(checks)))
        assert checks.choices.show_vertical_scrollbar
        assert (note.region.x, note.region.right) == (checks.region.right, 80)


@define_view
class _PartsRecord(HorizontalView):
    checks: CheckListView[int] = view_field(child(CheckListView, values=_PARTS), stretch=0)
    parts: MultiComboBoxView[int] = view_field(child(MultiComboBoxView, values=_PARTS), stretch=0)


@define_view
class _PartsRecords(ListView[int]):
    @override
    def build_item(self, item: int) -> _PartsRecord:
        return _PartsRecord()


@define_view
class _PartsRecordsMainView(MainView):
    records: _PartsRecords = child(_PartsRecords)


@pytest.mark.asyncio
async def test_a_record_with_lists_without_a_share_shows_added_after_the_render() -> None:
    view = _PartsRecordsMainView()
    app = _app_of(view)
    view.records.items = [1, 2]  # Textual measures their lists before they have their boxes
    async with app.run_test(size=(120, 30)) as pilot:
        records = [cast("_PartsRecord", record) for record in view.records.item_views]
        checks = [_widget(record.checks) for record in records]
        parts = [_widget(record.parts) for record in records]
        # its frame, a choice's box and the scroll bar: a list gets its choices once mounted
        width = len(_STEEL) + 4 + 4 + 1
        await _wait_until(pilot, lambda: [each.region.width for each in checks] == [width] * 2)
        await _wait_until(pilot, lambda: [each.region.x for each in parts] == [width] * 2)
