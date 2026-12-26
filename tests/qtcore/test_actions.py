"""Tests of the Qt actions, menus and toolbars."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from qtpy.QtCore import Qt
from qtpy.QtGui import (
    QAction,
    QColor,
    QKeySequence,
    QPixmap,
)
from qtpy.QtWidgets import (
    QFileDialog,
    QGroupBox,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QPushButton,
    QTabWidget,
    QToolBar,
    QToolButton,
)

from composeui.core.application import _add_reference_to_signals
from composeui.core.registry import RendererType
from composeui.core.renderer import MainRenderer
from composeui.core.view import (
    ActionView,
)
from composeui.qtcore._renderers.actions import QtActionRenderer
from composeui.qtcore.qtrenderer import QtWidgetRenderer
from composeui.qtcore.widgets.qpageentry import QPageEntry
from tests.markdown import HelpMainView, HelpViewerMainView
from tests.menubutton import MenuButtonMainView
from tests.pages import (
    InputsPage,
)
from tests.pipeform import PipeMainView
from tests.ribbon import RibbonMainView
from tests.toolbar import ToolBarMainView

if TYPE_CHECKING:
    from pathlib import Path

    import pytest
    from pytestqt.qtbot import QtBot


from tests.qtcore.support import _field_widget, _widget


def test_pick_file_action_hands_the_picked_file_over(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    view = HelpMainView()
    _add_reference_to_signals(view, None)  # `main_view` for the action, as an app does
    view.render(RendererType.QT)
    qtbot.addWidget(_widget(view))
    path = tmp_path / "notes.md"
    path.write_text("# Notes", encoding="utf-8")
    offered: list[str] = []

    def pick(*args: object) -> tuple[str, str]:
        offered.append(str(args[3]))
        return answer

    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(pick))
    renderer = view.help_menu.open_help.renderer
    assert isinstance(renderer, QtActionRenderer)
    action = renderer.qt_object
    assert isinstance(action, QAction)

    answer = ("", "")  # cancelled: nothing picked
    action.trigger()
    assert view.help.text.startswith("# Help")
    answer = (str(path), "Markdown (*.md *.markdown)")
    action.trigger()
    assert view.help.text == "# Notes"
    assert offered == ["Markdown (*.md *.markdown)"] * 2


def test_an_app_without_studies_has_no_file_menu(qtbot: QtBot) -> None:
    view = HelpViewerMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    assert isinstance(window, QMainWindow)
    qtbot.addWidget(window)
    menus = [action.text() for action in window.menuBar().actions()]
    assert menus == ["Help"]
    # nor Ctrl+O, Ctrl+S... anywhere in the window
    shortcuts = [
        action.shortcut().toString()
        for action in window.findChildren(QAction)
        if not action.shortcut().isEmpty()
    ]
    assert shortcuts == ["Ctrl+H"]


def test_menu_renderer_builds_a_real_qmenu_with_actions_and_shortcuts(qtbot: QtBot) -> None:
    view = PipeMainView()
    view.render(RendererType.QT)
    assert isinstance(view.renderer, QtWidgetRenderer)
    window = view.renderer.qt_object
    assert isinstance(window, QMainWindow)

    menus = []
    for action in window.menuBar().actions():
        menu = action.menu()
        assert isinstance(menu, QMenu)
        menus.append(menu)
    assert [menu.title() for menu in menus] == ["File", "Pipe", "Language"]
    file_menu = menus[0]
    action_texts = [a.text() for a in file_menu.actions()]
    assert action_texts == ["New", "Open", "Save", "Save As", "", "Exit"]
    open_action = next(a for a in file_menu.actions() if a.text() == "Open")
    assert open_action.shortcut().toString() == "Ctrl+O"
    assert any(a.isSeparator() for a in file_menu.actions())


def test_a_menu_button_pops_up_its_actions_and_runs_the_one_picked(qtbot: QtBot) -> None:
    view = MenuButtonMainView()
    view.render(RendererType.QT)
    qtbot.addWidget(_widget(view))
    button = _widget(view.actions.more)
    assert isinstance(button, QPushButton)
    menu = button.menu()
    assert isinstance(menu, QMenu)

    assert button.text() == "More"
    assert [a.text() for a in menu.actions()] == ["Reload", "Preview", "", "Wrap"]
    reload, _preview, separator, _wrap = menu.actions()
    assert separator.isSeparator()

    reload.trigger()

    assert view.last.text == "Reloaded"


def test_a_checkable_action_and_its_qaction_toggle_together(qtbot: QtBot) -> None:
    window = QMainWindow()
    qtbot.addWidget(window)
    action = ActionView(text="Wrap", is_checkable=True)
    action.render(RendererType.QT)
    assert isinstance(action.renderer, QtActionRenderer)
    action.renderer.set_parent_rendered_object(window)
    action.renderer.render()
    qaction = action.renderer.qt_object
    assert isinstance(qaction, QAction)

    qaction.trigger()  # `QAction` checks itself before emitting `triggered`

    assert action.is_checked is True
    assert qaction.isChecked() is True

    qaction.trigger()

    assert action.is_checked is False
    assert qaction.isChecked() is False


def test_open_file_action_runs_the_native_dialog_and_loads_state(
    qtbot: QtBot,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    donor = PipeMainView()
    donor.pages.inputs.pipe_form.name.text = "loaded_name"
    filepath = tmp_path / "state.pipe"
    donor.save_state(filepath)

    view = PipeMainView()
    _add_reference_to_signals(view, None)  # OpenFileAction._load_state needs `main_view`
    view.render(RendererType.QT)
    assert isinstance(view.renderer, MainRenderer)

    monkeypatch.setattr(
        QFileDialog,
        "getOpenFileName",
        staticmethod(lambda *args, **kwargs: (str(filepath), ".pipe (*.pipe)")),  # noqa: ARG005 (QFileDialog's arguments)
    )

    open_action_renderer = view.file_menu.open_file.renderer
    assert isinstance(open_action_renderer, QtWidgetRenderer)
    action = open_action_renderer.qt_object
    assert action is not None
    action.trigger()

    assert view.file_view.filepath == filepath
    assert view.pages.inputs.pipe_form.name.text == "loaded_name"
    name_widget = _field_widget(view.pages.inputs.pipe_form.name)
    assert isinstance(name_widget, QLineEdit)
    assert name_widget.text() == "loaded_name"


def test_save_file_action_runs_the_native_dialog_and_saves_state(
    qtbot: QtBot,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    view = PipeMainView()
    _add_reference_to_signals(view, None)
    view.render(RendererType.QT)
    assert isinstance(view.renderer, MainRenderer)

    view.pages.inputs.pipe_form.name.text = "saved_name"
    target = tmp_path / "out"  # no extension - the renderer must add one
    saved: list[bool] = []
    view.saved.connect(lambda: saved.append(target.with_suffix(".pipe").exists()))
    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        staticmethod(lambda *args, **kwargs: (str(target), ".pipe (*.pipe)")),  # noqa: ARG005 (QFileDialog's arguments)
    )

    save_action_renderer = view.file_menu.save.renderer
    assert isinstance(save_action_renderer, QtWidgetRenderer)
    action = save_action_renderer.qt_object
    assert action is not None
    action.trigger()

    saved_path = target.with_suffix(".pipe")
    assert saved_path.exists()
    assert view.file_view.filepath == saved_path
    data = json.loads(saved_path.read_text())["views"]
    assert data["pages"]["inputs"]["pipe_form"]["name"]["text"] == "saved_name"
    assert saved == [True]


def test_a_toolbar_docks_its_actions_beside_the_pages(qtbot: QtBot) -> None:
    view = ToolBarMainView()
    _add_reference_to_signals(view, None)
    view.render(RendererType.QT)
    assert isinstance(view.renderer, QtWidgetRenderer)
    window = view.renderer.qt_object
    assert isinstance(window, QMainWindow)
    qtbot.addWidget(window)
    window.show()
    toolbar, pages = window.findChildren(QToolBar)
    assert window.toolBarArea(toolbar) == Qt.ToolBarArea.TopToolBarArea
    assert toolbar.windowTitle() == "Edit"
    assert [(action.text(), action.isSeparator()) for action in toolbar.actions()] == [
        ("Open", False),
        ("", True),
        ("Run", False),
        ("Wrap", False),
    ]
    entries = pages.findChildren(QPageEntry)
    assert [entry.button.text() for entry in entries] == ["Inputs", "Results"]
    _, _, run, wrap = toolbar.actions()

    qtbot.mouseClick(toolbar.widgetForAction(run), Qt.MouseButton.LeftButton)
    assert view.router.results.total.text == "Ran"
    qtbot.mouseClick(toolbar.widgetForAction(wrap), Qt.MouseButton.LeftButton)
    assert view.toolbar.wrap.is_checked
    view.toolbar.wrap.is_checked = False
    assert not wrap.isChecked()
    view.toolbar.is_enabled = False
    assert not toolbar.widgetForAction(run).isEnabled()


def _ribbon_window(qtbot: QtBot) -> tuple[RibbonMainView, QMainWindow]:
    view = RibbonMainView()
    _add_reference_to_signals(view, None)
    view.render(RendererType.QT)
    assert isinstance(view.renderer, QtWidgetRenderer)
    window = view.renderer.qt_object
    assert isinstance(window, QMainWindow)
    qtbot.addWidget(window)
    window.show()
    return view, window


def _ribbon_buttons(window: QMainWindow) -> dict[str, QToolButton]:
    (tabs,) = window.findChildren(QTabWidget)
    # not the tab bar's scroll arrows
    return {button.text(): button for button in tabs.findChildren(QToolButton) if button.text()}


def test_a_ribbon_shows_its_tabs_of_groups_of_large_buttons(qtbot: QtBot) -> None:
    view, window = _ribbon_window(qtbot)
    (tabs,) = window.findChildren(QTabWidget)
    (ribbon,) = [bar for bar in window.findChildren(QToolBar) if bar.isAncestorOf(tabs)]
    bars = {bar.actions()[0].text(): bar for bar in window.findChildren(QToolBar)}
    assert window.toolBarArea(ribbon) == Qt.ToolBarArea.TopToolBarArea
    # alone on its row, between the toolbars on each side of it
    assert bars["Undo"].geometry().bottom() < ribbon.y()
    assert ribbon.geometry().bottom() < bars["Manual"].y()
    titles = [tabs.tabText(index) for index in range(tabs.count())]
    assert titles == ["Project", "Compute", "Export"]
    project = tabs.widget(0)
    assert project is not None
    titles = [label.text() for label in project.findChildren(QLabel)]
    assert titles == ["Study", "Geometry"]
    buttons = _ribbon_buttons(window)
    assert {text: button.toolButtonStyle() for text, button in buttons.items()} == dict.fromkeys(
        ["New", "Check", "Mesh", "Run", "Results", "Report"],
        Qt.ToolButtonStyle.ToolButtonTextUnderIcon,
    )
    # each group's title under its own buttons
    study, geometry = project.findChildren(QLabel)
    for title, button in ((study, buttons["Check"]), (geometry, buttons["Mesh"])):
        assert title.mapTo(project, title.rect().topLeft()).y() >= (
            button.mapTo(project, button.rect().bottomLeft()).y()
        )
    assert study.mapTo(project, study.rect().topRight()).x() < (
        buttons["Mesh"].mapTo(project, buttons["Mesh"].rect().topLeft()).x()
    )

    qtbot.mouseClick(buttons["Check"], Qt.MouseButton.LeftButton)
    assert view.last.text == "Checked"
    view.ribbon.project.study.check.is_visible = False
    assert not buttons["Check"].isVisible()
    view.ribbon.project.study.check.is_visible = True
    assert buttons["Check"].isVisible()
    tabs.setCurrentIndex(1)
    qtbot.mouseClick(buttons["Results"], Qt.MouseButton.LeftButton)
    assert view.ribbon.compute.run.results.is_checked
    assert buttons["Results"].isChecked()

    view.ribbon.compute.title = "Solve"
    view.ribbon.project.geometry.title = "Shapes"
    view.ribbon.compute.tooltip = "Run the solver"
    assert tabs.tabText(1) == "Solve"
    assert tabs.tabToolTip(1) == "Run the solver"
    assert [label.text() for label in project.findChildren(QLabel)] == ["Study", "Shapes"]
    view.ribbon.compute.is_visible = False
    assert not tabs.isTabVisible(1)


def test_a_disabled_or_hidden_part_of_a_ribbon_looks_so(qtbot: QtBot) -> None:
    view, window = _ribbon_window(qtbot)
    (tabs,) = window.findChildren(QTabWidget)
    tabs.setCurrentIndex(1)
    page = tabs.widget(1)
    assert page is not None
    (title,) = page.findChildren(QLabel)

    compute = view.ribbon.compute
    compute.is_enabled = False
    assert not tabs.isTabEnabled(1)
    compute.is_enabled = True
    tabs.setCurrentIndex(1)  # Qt showed another tab
    for holder, widget in ((compute.run, title), (view.ribbon, tabs)):
        holder.is_enabled = False
        assert not widget.isEnabled()
        holder.is_enabled = True
        assert widget.isEnabled()
        holder.is_visible = False
        assert not widget.isVisible()
        holder.is_visible = True
        assert widget.isVisible()


def _press(qtbot: QtBot, window: QMainWindow, keys: str) -> None:
    qtbot.keySequence(window, QKeySequence(keys))


def test_a_ribbon_action_s_shortcut_works_whatever_tab_shows_while_its_holders_let_it(
    qtbot: QtBot,
) -> None:
    view, window = _ribbon_window(qtbot)
    with qtbot.waitActive(window):  # the window's keys, which Qt sends to the active window
        window.activateWindow()
    (tabs,) = window.findChildren(QTabWidget)
    assert tabs.currentIndex() == 0  # Project: Run's tab not shown

    _press(qtbot, window, "Ctrl+R")
    assert view.last.text == "Ran"

    compute = view.ribbon.compute
    for holder in (compute.run, compute, view.ribbon):
        view.last.text = ""
        holder.is_enabled = False
        _press(qtbot, window, "Ctrl+R")
        assert view.last.text == ""
        assert not _ribbon_buttons(window)["Run"].isEnabled()
        holder.is_enabled = True
        holder.is_visible = False
        _press(qtbot, window, "Ctrl+R")
        assert view.last.text == ""
        holder.is_visible = True
        _press(qtbot, window, "Ctrl+R")
        assert view.last.text == "Ran"
    # the action's own state, with its holders': each must let it
    view.last.text = ""
    compute.run.is_enabled = False
    compute.run.run.is_enabled = False
    compute.run.is_enabled = True
    _press(qtbot, window, "Ctrl+R")
    assert view.last.text == ""


def test_an_action_without_a_qaction_ignores_changes_until_rendered(qtbot: QtBot) -> None:
    # a page outside a router: its entry, showing its title, has no toolbar to be in
    page = InputsPage()
    page.render(RendererType.QT)
    assert isinstance(page.action.renderer, QtActionRenderer)
    assert page.action.renderer.qt_object is None

    page.title = "Entrées"

    window = QMainWindow()
    qtbot.addWidget(window)
    page.action.renderer.set_parent_rendered_object(window)
    page.action.renderer.render()
    qaction = page.action.renderer.qt_object
    assert isinstance(qaction, QAction)
    assert qaction.text() == "Entrées"


def test_the_language_menu_relabels_the_window(qtbot: QtBot) -> None:
    view = PipeMainView()
    view.render(RendererType.QT)
    assert isinstance(view.renderer, QtWidgetRenderer)
    window = view.renderer.qt_object
    assert isinstance(window, QMainWindow)
    language_menu = window.menuBar().actions()[2].menu()
    assert isinstance(language_menu, QMenu)
    english, french = language_menu.actions()
    assert (english.isChecked(), french.isChecked()) == (True, False)

    french.trigger()

    assert window.windowTitle() == "Formulaire de conduite"
    assert [action.text() for action in window.menuBar().actions()] == [
        "Fichier",
        "Conduite",
        "Langue",
    ]
    assert (english.isChecked(), french.isChecked()) == (False, True)
    main_pipe = view.pages.inputs.pipe_form.main_pipe.renderer
    assert isinstance(main_pipe, QtWidgetRenderer)
    assert isinstance(main_pipe.qt_object, QGroupBox)
    assert main_pipe.qt_object.title() == "Conduite principale"


def test_an_action_shows_its_icon_until_it_has_none(qtbot: QtBot, tmp_path: Path) -> None:
    icon = tmp_path / "run.png"
    pixmap = QPixmap(16, 16)
    pixmap.fill(QColor("#2563eb"))
    assert pixmap.save(str(icon))
    view = ToolBarMainView()
    view.render(RendererType.QT)
    qtbot.addWidget(_widget(view))
    run = view.toolbar.run
    assert isinstance(run.renderer, QtActionRenderer)
    action = run.renderer.qt_object
    assert isinstance(action, QAction)

    run.icon = str(icon)
    shown = not action.icon().isNull()
    run.icon = None

    assert (shown, action.icon().isNull()) == (True, True)


def test_exit_closes_the_window(qtbot: QtBot) -> None:
    view = HelpMainView()
    _add_reference_to_signals(view, None)  # `main_view` for the action, as an app does
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)

    view.file_menu.exit_app.triggered.emit()

    assert not window.isVisible()
