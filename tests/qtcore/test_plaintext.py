"""Tests of the texts whose ``&`` Qt takes for the mark of a shortcut's letter."""

from __future__ import annotations

from typing import TYPE_CHECKING

from qtpy.QtCore import QRect
from qtpy.QtGui import QAccessible, QImage, QRegion
from qtpy.QtWidgets import QAbstractButton, QMenu, QToolButton, QWidget

from composeui.core.application import _add_reference_to_signals
from composeui.core.registry import RendererType
from composeui.core.view import (
    ActionView,
    ButtonView,
    CellWidget,
    FileUploadView,
    GroupFormView,
    InputView,
    MainView,
    Menu,
    MenuButtonView,
    MultiComboBoxView,
    Ribbon,
    RibbonGroup,
    RibbonTab,
    SwitchView,
    TableView,
    ToolBar,
    child,
    define_view,
)
from composeui.qtcore._renderers.actions import QtActionRenderer
from composeui.qtcore.widgets.qchecklist import QCheckList
from composeui.qtcore.widgets.qfiltertable import QFilterTable
from tests.contracts.qtdriver.base import _drawn
from tests.qtcore.support import _table, _widget
from tests.sidebar import SideListMainView

if TYPE_CHECKING:
    from pytestqt.qtbot import QtBot


@define_view
class _EditMenu(Menu):
    copy: ActionView = child(ActionView, text="Copy & paste")


@define_view
class _Tools(ToolBar):
    run: ActionView = child(ActionView, text="Mesh & run")


@define_view
class _FilesGroup(RibbonGroup):
    report: ActionView = child(ActionView, text="Tables & charts")


@define_view
class _ExportTab(RibbonTab):
    files: _FilesGroup = child(_FilesGroup, title="Files & reports")


@define_view
class _AppRibbon(Ribbon):
    export: _ExportTab = child(_ExportTab, title="Export & share")


@define_view
class _More(MenuButtonView):
    clean: ActionView = child(ActionView, text="Clean & close")


@define_view
class _Company(GroupFormView):
    name: InputView = child(InputView)


@define_view
class _MarkedMainView(MainView):
    has_file_menu = False

    edit: _EditMenu = child(_EditMenu, title="Edit & view")
    tools: _Tools = child(_Tools)
    ribbon: _AppRibbon = child(_AppRibbon)
    more: _More = child(_More, text="More & more")
    company: _Company = child(_Company, title="Johnson & Johnson")
    save: ButtonView = child(ButtonView, text="Save & send")
    upload: FileUploadView = child(FileUploadView, browse_text="Pick & upload")
    teams: MultiComboBoxView[int] = child(
        MultiComboBoxView[int], values={"R&D": 1, "Sales": 2}, check_all_text="All & none"
    )


def _render(qtbot: QtBot, view: MainView) -> QWidget:
    _add_reference_to_signals(view, None)
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.show()
    return window


def _names(widget: QWidget) -> list[str]:
    """Get the names that Qt gives to a screen reader: the texts drawn, without their marks."""
    found: list[str] = []
    left = [QAccessible.queryAccessibleInterface(widget)]
    while left:
        shown = left.pop()
        if shown is None:
            continue
        found.append(shown.text(QAccessible.Text.Name))
        left.extend(shown.child(index) for index in range(shown.childCount()))
    return found


def test_the_texts_of_the_app_show_their_ampersands_and_make_no_shortcut(qtbot: QtBot) -> None:
    view = _MarkedMainView()
    view.teams.selected = [1]
    window = _render(qtbot, view)
    # a menu, and a list of boxes in one, are not in the window's tree while closed
    closed = [*window.findChildren(QMenu), *window.findChildren(QCheckList)]
    names = {name for widget in (window, *closed) for name in _names(widget)}
    assert {name for name in names if "&" in name} >= {
        "Edit & view",
        "Copy & paste",
        "Mesh & run",
        "Tables & charts",
        "Files & reports",
        "Export & share",
        "More & more",
        "Clean & close",
        "Johnson & Johnson",
        "Save & send",
        "Pick & upload",
        "R&D",
        "All & none",
    }
    assert not [name for name in names if "&&" in name]
    buttons = window.findChildren(QAbstractButton)
    assert [button.text() for button in buttons if not button.shortcut().isEmpty()] == []


def test_a_button_and_its_tooltip_show_the_ampersand_of_an_action(qtbot: QtBot) -> None:
    view = _MarkedMainView()
    window = _render(qtbot, view)
    (button,) = [
        button for button in window.findChildren(QToolButton) if button.text() == "Mesh && run"
    ]
    assert button.toolTip() == "Mesh & run"


@define_view
class _SwitchMainView(MainView):
    live: SwitchView = child(SwitchView, text="R&D")


def _shows(text: str, widget: QWidget, image: QImage, blank: QImage) -> bool:
    """Check that `image` draws `text` over `blank`: as wide, whatever the font and the system."""
    drawn = QRegion()
    for y in range(image.height()):
        for x in range(image.width()):
            if image.pixel(x, y) != blank.pixel(x, y):
                drawn += QRect(x, y, 1, 1)
    width = widget.fontMetrics().horizontalAdvance(text) * image.devicePixelRatio()
    # the ends of the letters, less than the `&` that a wrong text would have more or less
    return abs(drawn.boundingRect().width() - width) <= 4


def test_a_switch_draws_one_ampersand(qtbot: QtBot) -> None:
    view = _SwitchMainView()
    _render(qtbot, view)
    switch = _widget(view.live)
    width = switch.sizeHint().width()
    switch.setFixedSize(300, switch.sizeHint().height())  # room for a text too long
    image = switch.grab().toImage()
    view.live.text = ""
    # room for it, to a pixel that some fonts round
    text_width = switch.fontMetrics().horizontalAdvance("R&D")
    assert abs(width - switch.sizeHint().width() - text_width) <= 1
    assert _shows("R&D", switch, image, switch.grab().toImage())


def test_a_side_list_draws_one_ampersand_in_a_page_s_title(qtbot: QtBot) -> None:
    view = SideListMainView()
    results = view.router.results
    results.title = "R&D"
    _render(qtbot, view)
    assert isinstance(results.action.renderer, QtActionRenderer)
    assert results.action.renderer.entry is not None
    button = results.action.renderer.entry.button
    button.setFixedWidth(200)  # room for a text too long
    image = button.grab().toImage()
    results.title = ""
    assert _shows("R&D", button, image, button.grab().toImage())


@define_view
class _CellMainView(MainView):
    table: TableView = child(TableView, headers=["Open"], rows=[["1"]])


def test_a_cell_s_button_draws_its_ampersand(qtbot: QtBot) -> None:
    def draw(text: str) -> tuple[QWidget, QImage]:
        view = _CellMainView()
        view.table.cell_widgets = {0: CellWidget.button(text)}
        _render(qtbot, view)
        table = _table(view.table)
        table.setRowHeight(0, 60)  # so is the button's width, whatever a short text
        return table, table.viewport().grab(QRect(0, 0, table.columnWidth(0), 60)).toImage()

    table, image = draw("R&D")
    _, blank = draw("")
    assert _shows("R&D", table, image, blank)


def test_a_filter_s_chip_shows_the_ampersand_that_the_user_typed(qtbot: QtBot) -> None:
    view = _CellMainView()
    view.table.filterable_columns = [0]
    view.table.filters = {0: "R&D"}
    _render(qtbot, view)
    box = _widget(view.table)
    assert isinstance(box, QFilterTable)
    (chip,) = box.bar.chips
    # what its text draws, not its accessible name, which the chip sets itself
    assert _drawn(chip.open_button.text()).startswith("Open: R&D")
    assert chip.open_button.shortcut().isEmpty()
