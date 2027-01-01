"""Tests of the Qt radio groups, comboboxes, check lists and trees."""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional, cast

import attrs
import pytest
from qtpy.QtCore import QPoint, Qt
from qtpy.QtGui import (
    QColor,
    QPixmap,
)
from qtpy.QtWidgets import (
    QCheckBox,
    QComboBox,
    QRadioButton,
    QTreeWidget,
    QTreeWidgetItem,
    QWidget,
)

from composeui.core.registry import RendererType
from composeui.core.view import (
    NodeMark,
    Orientation,
    TreeNode,
    TreePath,
    TreeView,
    define_view,
)
from composeui.qtcore.qtrenderer import QtWidgetRenderer
from composeui.qtcore.widgets.qchecklist import QCheckList, QMultiComboBox
from composeui.qtcore.widgets.qsearchtree import QSearchTree
from composeui.qtcore.widgets.qvaluecombobox import QValueComboBox
from tests.buildings import CAPPED_TREE_HEIGHT, SiteMainView, TallSiteMainView, styled_site
from tests.choices import (
    Base,
    ChoicesMainView,
    ElementFormMainView,
    GroupMainView,
    OrientedMainView,
)
from tests.filters import FiltersMainView
from tests.pipeform import EdgeType, PipeMainView

if TYPE_CHECKING:
    from pathlib import Path

    from pytestqt.qtbot import QtBot


from tests.qtcore.support import _field_widget, _widget


def test_radio_group_renderer_click_round_trips_value_and_drives_status_bar(qtbot: QtBot) -> None:
    view = PipeMainView()
    # timeout=0: the click below triggers `_display_message_status_bar`, and the default 3s
    # timeout would otherwise leave a real background `threading.Timer` running
    # past this test, later crashing whatever test happens to be running when it
    # fires against this test's already-destroyed `QStatusBar`.
    view.status_bar.timeout = 0
    view.render(RendererType.QT)
    edge_widget = _field_widget(view.pages.inputs.pipe_form.edge_type)

    # rendering rebuilds the buttons (`refresh` re-applies `values`): the first set is
    # gone at once, not left on screen until the event loop deletes it
    buttons = edge_widget.findChildren(QRadioButton)
    assert len(buttons) == 3
    chamfer_button = next(b for b in buttons if b.text() == EdgeType.Chamfer.value)
    chamfer_button.click()

    assert view.pages.inputs.pipe_form.edge_type.value == EdgeType.Chamfer
    assert "Chamfer" in view.status_bar.message  # value_changed -> status bar

    chamfer_renderer = view.pages.inputs.pipe_form.chamfer.renderer
    assert isinstance(chamfer_renderer, QtWidgetRenderer)
    chamfer_widget = chamfer_renderer.qt_object
    assert chamfer_widget is not None
    assert chamfer_widget.isVisible() is True  # edge_type -> group visibility


def test_a_radio_group_cleared_keeps_one_choice_at_a_time(qtbot: QtBot) -> None:
    view = PipeMainView()
    view.status_bar.timeout = 0  # its click shows a message: no timer after the test
    view.render(RendererType.QT)
    edge = view.pages.inputs.pipe_form.edge_type
    widget = _field_widget(edge)
    qtbot.addWidget(widget)
    assert [button for button in widget.findChildren(QRadioButton) if button.isChecked()]

    edge.value = None  # its buttons unchecked: shown in tests/contracts/test_choices.py

    # the group's still exclusive
    buttons = widget.findChildren(QRadioButton)
    buttons[0].click()
    buttons[1].click()
    assert [button.isChecked() for button in buttons[:2]] == [False, True]


def test_radio_buttons_sit_together_at_the_start_of_their_row(qtbot: QtBot) -> None:
    view = PipeMainView()
    view.render(RendererType.QT)
    edge_widget = _field_widget(view.pages.inputs.pipe_form.edge_type)
    edge_widget.resize(600, 40)
    edge_widget.show()
    # rendering already rebuilt them once (`refresh` re-applies `values`)
    buttons = edge_widget.findChildren(QRadioButton)
    qtbot.waitUntil(lambda: all(button.isVisible() for button in buttons))  # laid out
    buttons.sort(key=lambda button: button.x())

    assert buttons[0].x() == 0
    # each next to the one before, at its own width, not spread over the row: the stretch
    # after them takes the rest. Not a share of the row: the text's width differs between
    # systems' fonts.
    holder = buttons[0].parentWidget()
    assert holder is not None
    layout = holder.layout()
    assert layout is not None
    for before, after in zip(buttons, buttons[1:]):
        assert after.x() == before.geometry().right() + 1 + layout.spacing()
    assert [button.width() for button in buttons] == [
        button.sizeHint().width() for button in buttons
    ]
    assert buttons[-1].geometry().right() < edge_widget.width() - 1


def _lines(widgets: list[QWidget]) -> list[list[str]]:
    """Get the texts of `widgets` line by line, as laid out: a line per top."""
    tops = sorted({widget.y() for widget in widgets})
    return [
        [_text(widget) for widget in sorted(widgets, key=QWidget.x) if widget.y() == top]
        for top in tops
    ]


def _text(widget: QWidget) -> str:
    assert isinstance(widget, (QRadioButton, QCheckBox))
    return widget.text()


def _oriented_window(qtbot: QtBot) -> tuple[OrientedMainView, QWidget]:
    """Show a radio group and a check list in a window wide enough for each on one line."""
    view = OrientedMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.setMinimumSize(0, 0)
    window.resize(720, 480)
    window.show()
    qtbot.waitExposed(window)
    return view, window


def _in_sight(widgets: list[QWidget]) -> bool:
    return all(widget.visibleRegion().boundingRect() == widget.rect() for widget in widgets)


def test_radio_buttons_wrap_onto_the_next_line_or_stand_one_above_the_other(
    qtbot: QtBot,
) -> None:
    view, window = _oriented_window(qtbot)
    buttons: list[QWidget] = list(_widget(view.edge).findChildren(QRadioButton))
    qtbot.waitUntil(lambda: _lines(buttons) == [["Normal", "Chamfer", "Fillet"]])

    # narrower than the three side by side: not a width in pixels, which each style's
    # fonts and spacing change
    window.resize(sum(button.width() for button in buttons), 480)
    qtbot.waitUntil(lambda: len(_lines(buttons)) > 1 and _in_sight(buttons))

    view.edge.orientation = Orientation.VERTICAL
    window.resize(720, 480)
    # the same buttons, the user's choice kept
    qtbot.waitUntil(lambda: _lines(buttons) == [["Normal"], ["Chamfer"], ["Fillet"]])
    assert [_text(button) for button in buttons if cast("QRadioButton", button).isChecked()] == [
        "Chamfer"
    ]
    view.edge.orientation = Orientation.HORIZONTAL
    qtbot.waitUntil(lambda: _lines(buttons) == [["Normal", "Chamfer", "Fillet"]])


def test_a_radio_group_in_a_form_is_as_high_as_its_lines_or_its_column(qtbot: QtBot) -> None:
    view = ElementFormMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.setMinimumSize(0, 0)
    window.resize(720, 480)
    window.show()
    qtbot.waitExposed(window)
    group = _field_widget(view.form.element)
    name = _field_widget(view.form.name)
    buttons: list[QWidget] = list(group.findChildren(QRadioButton))

    def in_sight() -> bool:
        return all(button.visibleRegion().boundingRect() == button.rect() for button in buttons)

    def just_above_name() -> bool:
        # the next field right below the buttons: no spare height between them
        bottom = max(button.mapTo(window, button.rect().bottomLeft()).y() for button in buttons)
        return 0 <= name.mapTo(window, QPoint(0, 0)).y() - bottom < buttons[0].height()

    # each change gives the form's row another height: each time, every button in sight
    view.form.element.orientation = Orientation.VERTICAL
    qtbot.waitUntil(lambda: len(_lines(buttons)) == len(buttons) and in_sight())
    assert just_above_name()
    # widths taken from the buttons, not fixed ones: each system's font changes them
    widths = [button.sizeHint().width() for button in buttons]
    around = window.width() - group.width()
    # narrower than the buttons on one line, even without spacing between them
    window.resize(around + sum(widths) - 1, 480)
    view.form.element.orientation = Orientation.HORIZONTAL
    qtbot.waitUntil(lambda: 1 < len(_lines(buttons)) < len(buttons) and in_sight())
    assert just_above_name()
    window.resize(around + max(widths), 480)  # narrower than two buttons
    qtbot.waitUntil(lambda: len(_lines(buttons)) == len(buttons) and in_sight())
    assert just_above_name()


def test_a_check_list_side_by_side_wraps_its_boxes_and_grows_to_show_each_line(
    qtbot: QtBot,
) -> None:
    view, window = _oriented_window(qtbot)
    check_list = _widget(view.hours)
    assert isinstance(check_list, QCheckList)
    boxes: list[QWidget] = list(check_list.boxes)
    qtbot.waitUntil(lambda: _lines(boxes) == [["Morning", "Noon", "Evening"]])
    one_line_height = check_list.height()

    window.resize(sum(box.width() for box in boxes), 480)  # narrower than one line
    # taller by its new lines, each in sight, not scrolled out of it
    qtbot.waitUntil(
        lambda: (
            len(_lines(boxes)) > 1 and check_list.height() > one_line_height and _in_sight(boxes)
        )
    )

    view.hours.orientation = Orientation.VERTICAL
    qtbot.waitUntil(lambda: _lines(boxes) == [["Morning"], ["Noon"], ["Evening"]])
    assert [box.isChecked() for box in check_list.boxes] == [False, True, False]


def _tree_item(tree: QTreeWidget, *labels: str) -> QTreeWidgetItem:
    """Get the item down a tree's labels, from a top-level one."""
    items = tree.findItems(labels[-1], Qt.MatchFlag.MatchExactly | Qt.MatchFlag.MatchRecursive)
    (item,) = [item for item in items if _labels(item) == labels]
    return item


def _labels(item: QTreeWidgetItem) -> tuple[str, ...]:
    parent: Optional[QTreeWidgetItem] = item.parent()
    return (*(() if parent is None else _labels(parent)), item.text(0))


def test_a_tree_selects_and_expands_its_nodes_by_click_and_key(qtbot: QtBot) -> None:
    view = SiteMainView()
    view.render(RendererType.QT)
    site = view.site
    assert isinstance(site.renderer, QtWidgetRenderer)
    widget = site.renderer.qt_object
    assert isinstance(widget, QSearchTree)
    qtbot.addWidget(widget)
    tree = widget.tree
    selections: list[tuple[str, ...]] = []
    toggles: list[tuple[tuple[str, ...], bool]] = []
    site.selection_changed.connect(selections.append)
    site.toggled.connect(lambda path, is_expanded: toggles.append((path, is_expanded)))
    widget.show()
    assert _tree_item(tree, "Building A").isExpanded()
    assert not _tree_item(tree, "Building B").isExpanded()

    room = _tree_item(tree, "Building A", "Floor 1")
    qtbot.mouseClick(
        tree.viewport(), Qt.MouseButton.LeftButton, pos=tree.visualItemRect(room).center()
    )
    assert (site.selected, selections) == (("Building A", "Floor 1"), [("Building A", "Floor 1")])
    tree.setFocus()
    qtbot.keyClick(tree, Qt.Key.Key_Right)
    assert site.expanded == [("Building A",), ("Building A", "Floor 1")]
    assert toggles == [(("Building A", "Floor 1"), True)]
    qtbot.keyClick(tree, Qt.Key.Key_Down)  # onto its first room
    assert selections[-1] == ("Building A", "Floor 1", "Room 101")

    site.expanded = [("Building B",)]
    site.selected = ("Building B", "Floor 1")
    # new nodes keep the selection still in them
    site.nodes = [*site.nodes, TreeNode("Garden")]
    assert tree.topLevelItemCount() == 4
    assert tree.selectedItems() == [_tree_item(tree, "Building B", "Floor 1")]


def _not_c(_view: object, _attribute: object, path: Optional[TreePath]) -> None:
    if path == ("B", "C"):
        msg = "the app refuses this node"
        raise ValueError(msg)


@define_view
class _RootsView(TreeView):
    selected: Optional[TreePath] = attrs.field(
        default=("A",), converter=lambda path: None if path is None else path[:1]
    )


@define_view
class _NotCView(TreeView):
    selected: Optional[TreePath] = attrs.field(default=("A",), validator=_not_c)


@pytest.mark.parametrize("view_type", [_RootsView, _NotCView])
def test_the_arrow_keys_pass_a_node_that_the_app_replaces_or_refuses(
    qtbot: QtBot, view_type: type[TreeView]
) -> None:
    view = view_type(
        nodes=[TreeNode("A"), TreeNode("B", (TreeNode("C"),)), TreeNode("E")], expanded=[("B",)]
    )
    view.render(RendererType.QT)
    assert isinstance(view.renderer, QtWidgetRenderer)
    widget = view.renderer.qt_object
    assert isinstance(widget, QSearchTree)
    qtbot.addWidget(widget)
    widget.show()
    widget.tree.setFocus()

    for selected in ("B", "B", "E"):  # the second one is from C
        qtbot.keyClick(widget.tree, Qt.Key.Key_Down)
        assert view.selected == (selected,)
        assert widget.tree.selectedItems() == [_tree_item(widget.tree, selected)]


def test_a_tree_s_search_gives_the_arrow_keys_its_first_node_and_stops_with_its_field(
    qtbot: QtBot,
) -> None:
    view = SiteMainView()
    site = view.site
    site.has_search, site.selected = True, ("Building A", "Floor 1")
    view.render(RendererType.QT)
    assert isinstance(site.renderer, QtWidgetRenderer)
    widget = site.renderer.qt_object
    assert isinstance(widget, QSearchTree)
    qtbot.addWidget(widget)
    widget.show()

    site.search = "lobby"  # hides the node selected, where Qt would start from
    site.search = ""
    qtbot.keyClick(widget.tree, Qt.Key.Key_Down)  # from the node selected, shown again
    assert site.selected == ("Building A", "Floor 2")
    site.search = "lobby"
    qtbot.keyClick(widget.tree, Qt.Key.Key_Down)
    assert site.selected == ("Building B",)

    site.search = ""
    qtbot.keyClicks(widget.search, "floor")
    site.has_search = False  # while the search waits for its delay: given up
    assert (widget.search.text(), site.search) == ("", "")


def test_a_tree_shows_its_nodes_icon_style_and_mark_named_by_a_tooltip(
    qtbot: QtBot, tmp_path: Path
) -> None:
    icon = tmp_path / "building.png"
    pixmap = QPixmap(8, 8)
    pixmap.fill(QColor("blue"))
    assert pixmap.save(str(icon))
    view = SiteMainView()
    view.render(RendererType.QT)
    site = view.site
    assert isinstance(site.renderer, QtWidgetRenderer)
    widget = site.renderer.qt_object
    assert isinstance(widget, QSearchTree)
    qtbot.addWidget(widget)
    tree = widget.tree
    assert tree.isColumnHidden(1)  # no node marked: no column for the marks

    site.nodes = styled_site(str(icon))
    assert not tree.isColumnHidden(1)
    building, parking = _tree_item(tree, "Building A"), _tree_item(tree, "Parking")
    assert not building.icon(0).isNull()
    assert parking.icon(0).isNull()
    assert (building.font(0).bold(), building.font(0).underline()) == (True, False)
    assert (parking.font(0).bold(), parking.font(0).underline()) == (False, True)
    done, failed = (
        _tree_item(tree, "Building A", "Room 101"),
        _tree_item(tree, "Building A", "Room 102"),
    )
    assert building.icon(1).isNull()
    assert not done.icon(1).isNull()
    assert done.icon(1).cacheKey() != failed.icon(1).cacheKey()
    assert [item.toolTip(1) for item in (done, failed, parking)] == ["Done", "Error", "Warning"]
    # a screen reader reads the label, then the mark's name
    assert done.data(0, Qt.ItemDataRole.AccessibleTextRole) == "Room 101, Done"
    assert building.data(0, Qt.ItemDataRole.AccessibleTextRole) is None
    site.done_text = "Terminé"  # as the main view's language changes
    assert [item.toolTip(1) for item in (done, failed)] == ["Terminé", "Error"]
    assert done.data(0, Qt.ItemDataRole.AccessibleTextRole) == "Room 101, Terminé"


def test_a_tree_s_running_mark_turns(qtbot: QtBot) -> None:
    view = SiteMainView()
    view.render(RendererType.QT)
    assert isinstance(view.site.renderer, QtWidgetRenderer)
    widget = view.site.renderer.qt_object
    assert isinstance(widget, QSearchTree)
    qtbot.addWidget(widget)
    tree = widget.tree
    widget.show()
    qtbot.waitExposed(tree)
    view.site.nodes = [TreeNode("Survey", mark=NodeMark.RUNNING)]
    survey = _tree_item(tree, "Survey")
    turn = survey.icon(1).cacheKey()
    qtbot.waitUntil(lambda: survey.icon(1).cacheKey() != turn)
    assert survey.toolTip(1) == "Running"


def _click_box_text(qtbot: QtBot, box: QCheckBox) -> None:
    """Click a check box on its text, not on its square."""
    qtbot.mouseClick(
        box,
        Qt.MouseButton.LeftButton,
        pos=QPoint(box.sizeHint().width() - 4, box.height() // 2),
    )


def test_a_check_list_checks_the_view_s_values_its_check_all_box_those_the_search_shows(
    qtbot: QtBot,
) -> None:
    view = ChoicesMainView()
    view.render(RendererType.QT)
    check_list = _widget(view.hours)
    assert isinstance(check_list, QCheckList)
    qtbot.addWidget(check_list)
    check_list.show()
    seen: list[list[int]] = []
    view.hours.selected_changed.connect(seen.append)

    qtbot.keyClicks(check_list.search_field, "MORN")
    rows = [box.text() for box in check_list.boxes]
    assert (view.hours.search, rows) == ("MORN", ["Early morning", "Morning"])
    _click_box_text(qtbot, check_list.boxes[1])
    assert (view.hours.selected, seen) == ([9], [[9]])
    assert check_list.check_all.checkState() == Qt.CheckState.PartiallyChecked

    check_list.check_all.click()  # partly checked: checks all those shown
    assert (view.hours.selected, seen[-1]) == ([5, 9], [5, 9])
    assert check_list.check_all.checkState() == Qt.CheckState.Checked

    view.hours.search = ""
    view.hours.values = {"Dawn": 5, "Day": 9, "Dusk": 12, "Night": 19}  # the same keys
    assert [box.text() for box in check_list.boxes] == ["Dawn", "Day", "Dusk", "Night"]


def test_a_check_list_leaves_the_spare_height_of_its_column_below_it(qtbot: QtBot) -> None:
    view = ChoicesMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.resize(800, 800)
    window.show()
    qtbot.waitExposed(window)
    check_list = _widget(view.hours)
    # as tall as its rows: no gaps between its check-all box, its rows and the next view
    qtbot.waitUntil(lambda: check_list.height() == check_list.sizeHint().height())
    assert window.height() - check_list.mapTo(window, check_list.rect().bottomLeft()).y() > 400


def test_a_multi_combobox_shows_the_choice_on_its_button_and_the_boxes_in_its_menu(
    qtbot: QtBot,
) -> None:
    view = ChoicesMainView()
    view.render(RendererType.QT)
    combobox = _field_widget(view.bases)
    assert isinstance(combobox, QMultiComboBox)
    qtbot.addWidget(combobox)
    assert combobox.text() == "None"
    assert not combobox.check_list.search_field.isVisibleTo(combobox.check_list)

    menu = combobox.menu()
    assert menu is not None
    combobox.resize(300, combobox.height())
    menu.popup(combobox.mapToGlobal(combobox.rect().bottomLeft()))  # as a click does
    assert menu.width() >= combobox.width()  # as wide as the button, as a combobox's list
    weiter = combobox.check_list.boxes[2]
    # anywhere on its row, past its text: a click reaching the menu would close it
    qtbot.mouseClick(
        weiter, Qt.MouseButton.LeftButton, pos=QPoint(weiter.width() - 4, weiter.height() // 2)
    )
    qtbot.mouseClick(combobox.check_list, Qt.MouseButton.LeftButton, pos=QPoint(1, 1))
    assert menu.isVisible()
    menu.close()

    assert (view.bases.selected, combobox.text()) == ([Base.WEITER], "Weiter")
    view.bases.selected = [Base.UNTER, Base.HINTER]
    assert combobox.text() == "2 selected"


def test_a_tree_keeps_its_node_selected_when_the_user_deselects_it(qtbot: QtBot) -> None:
    view = SiteMainView()
    view.render(RendererType.QT)
    site = view.site
    widget = _widget(site)
    assert isinstance(widget, QSearchTree)
    qtbot.addWidget(widget)
    tree = widget.tree
    widget.show()
    site.selected = ("Building A", "Floor 1")
    selections: list[tuple[str, ...]] = []
    site.selection_changed.connect(selections.append)
    item = _tree_item(tree, "Building A", "Floor 1")

    qtbot.mouseClick(
        tree.viewport(),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.ControlModifier,
        tree.visualItemRect(item).center(),
    )

    assert tree.selectedItems() == [item]
    assert (site.selected, selections) == (("Building A", "Floor 1"), [])


def test_a_none_choice_is_shown_selected_and_picked_back(qtbot: QtBot) -> None:
    view = FiltersMainView()
    view.render(RendererType.QT)
    region, shown = view.form.region, view.form.shown
    combobox, radios = _field_widget(region), _field_widget(shown)
    assert isinstance(combobox, QComboBox)
    qtbot.addWidget(combobox)
    qtbot.addWidget(radios)
    picked: list[object] = []
    region.value_changed.connect(picked.append)

    assert combobox.currentText() == "All regions"
    assert [b.text() for b in radios.findChildren(QRadioButton) if b.isChecked()] == ["All regions"]
    region.value = "south"
    assert combobox.currentText() == "South"
    combobox.setCurrentIndex(0)  # what the user's pick does

    assert (region.value, picked) == (None, [None])


def test_a_combobox_s_search_field_moves_in_its_list_and_picks_by_key(qtbot: QtBot) -> None:
    view = GroupMainView()
    group = view.form.group
    picks: list[object] = []
    group.value_changed.connect(picks.append)
    view.render(RendererType.QT)
    qtbot.addWidget(_widget(view))
    field = _field_widget(group)
    assert isinstance(field, QValueComboBox)
    popup = field.search_popup
    assert popup is not None

    qtbot.mouseClick(field, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(popup.isVisible)
    assert popup.frameGeometry().top() > field.mapToGlobal(QPoint()).y()  # under it
    assert popup.choices.currentItem().text() == "Wall 5"  # the choice, current in the list
    qtbot.keyClicks(popup.search_field, "zzz")
    qtbot.keyClick(popup.search_field, Qt.Key.Key_Return)  # nothing found: nothing picked
    assert (popup.isVisible(), picks) == (True, [])
    popup.search_field.clear()
    qtbot.keyClicks(popup.search_field, "wall 1")
    assert popup.choices.currentItem().text() == "Wall 1"  # Wall 5 isn't found: the first
    qtbot.keyClick(popup.search_field, Qt.Key.Key_Down)
    qtbot.keyClick(popup.search_field, Qt.Key.Key_Return)
    assert (group.value, field.currentText(), popup.isVisible()) == ("wall 10", "Wall 10", False)

    group.max_shown = 1
    qtbot.mouseClick(field, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(popup.isVisible)
    more = popup.choices.item(1)
    assert more.text() == "3 more: refine the search"
    center = popup.choices.visualItemRect(more).center()
    qtbot.mouseClick(popup.choices.viewport(), Qt.MouseButton.LeftButton, pos=center)
    assert (popup.isVisible(), picks) == (True, ["wall 10"])  # not a choice
    qtbot.keyClick(popup.search_field, Qt.Key.Key_Escape)
    assert not popup.isVisible()

    # at the screen's bottom, the list opens above the combobox, as Qt's own does
    window = field.window()
    screen = field.screen().availableGeometry()
    window.move(window.x(), window.y() + screen.bottom() - field.mapToGlobal(QPoint()).y() - 40)
    qtbot.mouseClick(field, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(popup.isVisible)
    top = field.mapToGlobal(QPoint()).y()
    assert popup.frameGeometry().bottom() < top
    assert popup.frameGeometry().top() >= screen.top()
    qtbot.keyClick(popup.search_field, Qt.Key.Key_Escape)

    group.has_search = False
    assert field.search_popup is None
    qtbot.mouseClick(field, Qt.MouseButton.LeftButton)  # the combobox's own list
    qtbot.waitUntil(field.view().isVisible)
    field.hidePopup()


def test_a_tree_scrolls_its_nodes_under_its_max_height(qtbot: QtBot) -> None:
    view = TallSiteMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.resize(800, 600)
    window.show()
    qtbot.waitExposed(window)
    box = _widget(view.site)
    assert isinstance(box, QSearchTree)
    # its box ends with its nodes: without its cap, it takes the column's spare height
    qtbot.waitUntil(
        lambda: (
            0 < box.tree.height() <= CAPPED_TREE_HEIGHT
            and box.tree.geometry().bottom() == box.contentsRect().bottom()
        )
    )
    assert box.tree.verticalScrollBar().maximum() > 0

    view.site.max_height = None

    qtbot.waitUntil(lambda: box.tree.height() > CAPPED_TREE_HEIGHT)
