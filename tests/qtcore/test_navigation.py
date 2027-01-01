"""Tests of the Qt main window, its router and its sidebar."""

from __future__ import annotations

import contextlib
import os
import sqlite3
import subprocess
import sys
import textwrap
import threading
from typing import TYPE_CHECKING, Any

import pytest
from qtpy.QtCore import QEvent, QEventLoop, QObject, Qt, QTimer
from qtpy.QtGui import QColor, QKeySequence, QPixmap
from qtpy.QtWidgets import (
    QApplication,
    QDockWidget,
    QFileDialog,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QStatusBar,
    QTableView,
    QToolBar,
    QToolButton,
    QWidget,
)
from typing_extensions import override

from composeui.core.application import _add_reference_to_signals
from composeui.core.model import DatabaseVersionError
from composeui.core.reactivity import reactive, start_reactions
from composeui.core.registry import RendererType
from composeui.core.sqlitemodel import (
    DatabaseModel,
    SqliteDatabase,
    SqliteSource,
    SqliteTable,
    shared,
    table,
)
from composeui.core.view import (
    ButtonView,
    InputView,
    MainView,
    QtWindow,
    Router,
    SourceColumn,
    SourceTableView,
    child,
    define_view,
)
from composeui.qtcore._renderers import navigation
from composeui.qtcore._renderers.actions import QtActionRenderer
from composeui.qtcore._renderers.navigation import QtMainRenderer, QtMainWindow
from composeui.qtcore.qtapplication import _telling_outdated
from composeui.qtcore.qtrenderer import QtWidgetRenderer
from composeui.qtcore.widgets.qpageentry import QPageEntry
from composeui.qtcore.widgets.qpagetrail import QPageCrumb
from composeui.qtcore.widgets.qsidebar import QSidebar
from tests.downloading import ReportMainView
from tests.innerpages import PlainResultPages, ResultPages, inner_pages_view
from tests.markdown import HelpMainView
from tests.opening import HELP_URL, OpeningMainView
from tests.pages import (
    PagesMainView,
)
from tests.pipeform import PipeMainView
from tests.sidebar import SidebarMainView, SideListMainView
from tests.toolbar import ToolBarMainView

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from pytestqt.qtbot import QtBot

    from composeui.core.jobs import Job


from tests.qtcore.support import _dialog_window, _qt_widget, _shown_buttons, _widget


def test_an_app_s_file_is_saved_where_the_user_picks_one_dialog_at_a_time(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    view = ReportMainView()
    view.status_bar.timeout = 0  # no timer clearing the message after the test
    _add_reference_to_signals(view, None)  # as the app does
    view.render(RendererType.QT)
    qtbot.addWidget(_widget(view))
    answers = [tmp_path / "a.csv", None, tmp_path / "missing" / "b.csv"]
    asked: list[str] = []

    def get_save_file_name(_parent: QWidget, _caption: str, name: str) -> tuple[str, str]:
        asked.append(name)
        if len(asked) == 1:  # e.g. a job's callback, in the dialog's own event loop
            view.download("second.txt", b"second")
            assert asked == ["report é.csv"]  # asked once this dialog is closed
        answer = answers[len(asked) - 1]
        return ("" if answer is None else str(answer)), ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", get_save_file_name)
    export = _widget(view.export)

    qtbot.mouseClick(export, Qt.MouseButton.LeftButton)
    assert asked == ["report é.csv", "second.txt"]
    assert sorted(tmp_path.iterdir()) == [tmp_path / "a.csv"]  # the second cancelled
    assert (tmp_path / "a.csv").read_bytes() == b"a,b\n1,2\n"
    assert view.status_bar.message == "Saved a.csv."

    qtbot.mouseClick(export, Qt.MouseButton.LeftButton)  # into a folder that doesn't exist
    assert view.notification.message.startswith("Can't save to b.csv: ")
    assert sorted(tmp_path.iterdir()) == [tmp_path / "a.csv"]


def test_the_window_shows_the_app_s_icon_composeui_s_by_default(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    view = HelpMainView()
    view.render(RendererType.QT)
    assert isinstance(view.renderer, QtWidgetRenderer)
    window = view.renderer.qt_object
    assert isinstance(window, QMainWindow)
    assert not window.windowIcon().isNull()

    monkeypatch.setattr(HelpMainView, "app_icon", None)
    iconless = HelpMainView()
    iconless.render(RendererType.QT)
    assert isinstance(iconless.renderer, QtWidgetRenderer)
    assert isinstance(iconless.renderer.qt_object, QMainWindow)
    assert iconless.renderer.qt_object.windowIcon().isNull()


def test_a_main_view_shown_in_another_s_window_replaces_its_parts(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    previous = HelpMainView()
    previous.render(RendererType.QT)
    window = _widget(previous)
    assert isinstance(window, QtMainWindow)
    qtbot.addWidget(window)
    menus = [action.text() for action in window.menuBar().actions()]
    content = window.centralWidget()
    # e.g. the changed code on a reload, which drops the icon
    monkeypatch.setattr(HelpMainView, "app_icon", None)
    view = HelpMainView()
    view.renderer = QtMainRenderer(view, window)

    view.render(RendererType.QT)
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    assert [action.text() for action in window.menuBar().actions()] == menus  # not twice
    assert window.statusBar() is _widget(view.status_bar)
    assert window.centralWidget() is not content  # deleted
    assert window.isAncestorOf(_widget(view.help))
    assert window.windowIcon().isNull()


@define_view
class _SizedMainView(MainView):
    qt = QtWindow(size=(760, 600), minimum_size=(300, 200))


def test_a_window_opens_at_its_app_s_size_and_the_user_can_make_it_smaller(qtbot: QtBot) -> None:
    view = _SizedMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.show()
    assert (window.width(), window.height()) == (760, 600)

    window.resize(400, 100)

    assert (window.width(), window.height()) == (400, 200)


def test_a_window_larger_than_the_screen_opens_within_it(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_SizedMainView, "qt", QtWindow(size=(20_000, 20_000)))
    view = _SizedMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)

    room = window.screen().availableGeometry()
    assert window.width() == room.width()
    assert window.minimumHeight() <= window.height() < room.height()  # its title bar shows too


def test_a_reload_keeps_the_size_that_the_user_gave_to_the_window(qtbot: QtBot) -> None:
    previous = _SizedMainView()
    previous.render(RendererType.QT)
    window = _widget(previous)
    assert isinstance(window, QtMainWindow)
    qtbot.addWidget(window)
    window.resize(500, 400)
    view = _SizedMainView()
    view.renderer = QtMainRenderer(view, window)

    view.render(RendererType.QT)

    assert (window.width(), window.height()) == (500, 400)


def test_main_renderer_builds_the_window_from_view_state(qtbot: QtBot) -> None:
    view = PipeMainView()
    view.render(RendererType.QT)
    assert isinstance(view.renderer, QtWidgetRenderer)
    window = view.renderer.qt_object
    assert isinstance(window, QMainWindow)

    assert window.minimumWidth() == 720
    assert window.minimumHeight() == 480
    assert isinstance(window.statusBar(), QStatusBar)


class _WindowsShown(QObject):
    """Record the windows Qt shows, e.g. a widget shown before it's in a layout."""

    def __init__(self) -> None:
        super().__init__()
        self.shown: list[QWidget] = []

    @override
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Show and isinstance(watched, QWidget) and watched.isWindow():
            self.shown.append(watched)
        return False


def test_a_page_s_entry_in_the_toolbar_shows_as_the_toolbar_s_own_buttons(
    qtbot: QtBot, tmp_path: Path
) -> None:
    icon = tmp_path / "results.png"
    pixmap = QPixmap(16, 16)
    pixmap.fill(QColor("#2563eb"))
    assert pixmap.save(str(icon))
    view = PagesMainView()
    view.router.results.icon = str(icon)
    view.render(RendererType.QT)
    window = _widget(view)
    assert isinstance(window, QMainWindow)
    qtbot.addWidget(window)
    toolbar = window.findChild(QToolBar)
    assert isinstance(toolbar, QToolBar)
    own = toolbar.widgetForAction(toolbar.addAction("Own"))  # a button the toolbar makes
    assert isinstance(own, QToolButton)
    (entry,) = [
        entry for entry in toolbar.findChildren(QPageEntry) if entry.button.text() == "Results"
    ]

    styles = [(entry.button.toolButtonStyle(), own.toolButtonStyle())]
    window.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)  # e.g. an app's choice
    styles.append((entry.button.toolButtonStyle(), own.toolButtonStyle()))

    # its icon alone at first, as before the entries had badges
    assert styles == [
        (Qt.ToolButtonStyle.ToolButtonIconOnly, Qt.ToolButtonStyle.ToolButtonIconOnly),
        (Qt.ToolButtonStyle.ToolButtonTextUnderIcon, Qt.ToolButtonStyle.ToolButtonTextUnderIcon),
    ]


def test_a_page_is_built_once_when_it_first_shows_without_a_window_of_its_own(qtbot: QtBot) -> None:
    view = PagesMainView()
    view.render(RendererType.QT)
    assert isinstance(view.renderer, QtWidgetRenderer)
    window = view.renderer.qt_object
    assert isinstance(window, QMainWindow)
    qtbot.addWidget(window)
    window.show()
    toolbar = window.findChild(QToolBar)
    assert isinstance(toolbar, QToolBar)
    entries = {entry.button.text(): entry for entry in toolbar.findChildren(QPageEntry)}
    assert view.router.results.total.renderer is None

    results_button = entries["Results"].button
    windows = _WindowsShown()
    app = QApplication.instance()
    assert app is not None
    app.installEventFilter(windows)
    qtbot.mouseClick(results_button, Qt.MouseButton.LeftButton)
    app.removeEventFilter(windows)
    assert windows.shown == []  # none of its widgets flashes as a window, as it's built
    total = _widget(view.router.results.total)
    assert total.isVisible()  # at once, not at the event loop's next turn
    assert total.window() is window  # in the window, not a window of its own

    view.router.navigate("inputs")
    view.router.navigate("results")
    assert _widget(view.router.results.total) is total  # built once


def _press(qtbot: QtBot, window: QWidget, key: QKeySequence.StandardKey) -> None:
    """Press the platform's keys of `key`, such as Alt+Left for Back on Linux."""
    qtbot.keySequence(window, QKeySequence(key))


def test_back_and_forward_keys_show_again_the_pages_shown_before(qtbot: QtBot) -> None:
    view = PagesMainView()
    view.render(RendererType.QT)
    window = _qt_widget(view)
    qtbot.addWidget(window)
    window.show()
    with qtbot.waitActive(window):  # the window's keys, which Qt sends to the active window
        window.activateWindow()
    view.router.navigate("results", {"run": "1"})
    view.router.navigate("results", {"run": "2"})
    view.router.navigate("results", {"run": "3"}, replace=True)  # in place of run 2

    _press(qtbot, window, QKeySequence.StandardKey.Back)
    assert (view.router.current_route, view.router.current_query) == ("results", {"run": "1"})
    _press(qtbot, window, QKeySequence.StandardKey.Back)
    assert view.router.current_route == "inputs"
    assert _widget(view.router.inputs.name).isVisible()
    _press(qtbot, window, QKeySequence.StandardKey.Forward)
    assert (view.router.current_route, view.router.current_query) == ("results", {"run": "1"})
    assert _widget(view.router.results.total).isVisible()


def test_a_sidebar_is_docked_left_of_the_pages(qtbot: QtBot) -> None:
    view = SidebarMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    assert isinstance(window, QMainWindow)
    qtbot.addWidget(window)
    dock = _widget(view.sidebar)
    assert isinstance(dock, QSidebar)
    assert window.dockWidgetArea(dock) == Qt.DockWidgetArea.LeftDockWidgetArea
    # part of the layout: the user can't close, move or float it
    assert dock.features() == QDockWidget.DockWidgetFeature.NoDockWidgetFeatures
    create = _widget(view.sidebar.create)
    assert dock.isAncestorOf(create)
    window.resize(900, 500)
    window.show()
    assert dock.geometry().right() < window.centralWidget().geometry().left()

    right = dock.toggle.geometry().right()
    view.sidebar.title = ""
    assert not dock.title.isVisible()  # no empty heading
    QApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)  # the header laid out again
    assert dock.toggle.geometry().right() == right  # still on the right, not in the middle


def test_an_entry_of_a_side_list_draws_its_icon_then_its_text_from_the_left(
    qtbot: QtBot, tmp_path: Path
) -> None:
    icon = tmp_path / "inputs.png"
    pixmap = QPixmap(16, 16)
    pixmap.fill(QColor("#2563eb"))
    assert pixmap.save(str(icon))
    view = SideListMainView()
    view.router.inputs.icon = str(icon)
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.resize(900, 400)
    window.show()
    qtbot.waitExposed(window)
    renderer = view.router.inputs.action.renderer
    assert isinstance(renderer, QtActionRenderer)
    entry = renderer.entry
    assert isinstance(entry, QPageEntry)

    image = entry.button.grab().toImage()
    blue = [
        x
        for x in range(image.width())
        if image.pixelColor(x, image.height() // 2).name() == "#2563eb"
    ]
    # at the start of the row, not in the middle of a wide button
    assert blue
    assert max(blue) < 32 < image.width() / 2


def test_screen_readers_read_a_page_s_entry_with_its_badge(qtbot: QtBot) -> None:
    view = SideListMainView()
    results = view.router.results
    view.render(RendererType.QT)
    qtbot.addWidget(_widget(view))
    renderer = results.action.renderer
    assert isinstance(renderer, QtActionRenderer)
    assert renderer.entry is not None
    button = renderer.entry.button

    names = [button.accessibleName()]
    results.badge = "3"
    names.append(button.accessibleName())
    results.title = "Runs"  # e.g. in another language
    names.append(button.accessibleName())
    results.badge = ""
    names.append(button.accessibleName())

    # empty: its text alone, as Qt reads a button
    assert names == ["", "Results 3", "Runs 3", ""]


def test_a_page_s_key_shows_it_also_while_the_sidebar_listing_it_is_retracted(
    qtbot: QtBot,
) -> None:
    view = SideListMainView()
    results = view.router.results
    results.action.shortcut = "Ctrl+R"
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.show()
    with qtbot.waitActive(window):  # the window's keys, which Qt sends to the active window
        window.activateWindow()

    view.sidebar.is_expanded = False
    qtbot.keySequence(window, QKeySequence("Ctrl+R"))
    assert view.router.current_route == "results"

    view.router.navigate("inputs")
    results.action.is_visible = False  # its entry hidden: no key either
    qtbot.keySequence(window, QKeySequence("Ctrl+R"))
    assert view.router.current_route == "inputs"


def test_a_sidebar_retracted_leaves_its_room_to_the_pages(qtbot: QtBot) -> None:
    view = SidebarMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    dock = _widget(view.sidebar)
    assert isinstance(dock, QSidebar)
    window.resize(900, 500)
    window.show()
    qtbot.waitExposed(window)
    width = dock.width()

    view.sidebar.is_expanded = False
    assert dock.toggle.isVisible()  # the strip's button brings it back
    qtbot.waitUntil(lambda: dock.width() < width / 4)  # the pages take the room

    view.sidebar.is_expanded = True
    qtbot.waitUntil(lambda: dock.width() == width)  # its width before


def test_closing_the_window_asks_before_it_discards_unsaved_changes(qtbot: QtBot) -> None:
    view, window, _box = _dialog_window(qtbot)
    qtbot.waitExposed(window)
    view._mark_saved()  # noqa: SLF001 (as the app's start does)
    view.name.is_visible = False  # a field the study keeps

    window.close()  # as its title bar's button does
    box = _qt_widget(view.discard_changes)
    assert isinstance(box, QMessageBox)
    assert box.isVisible()
    assert window.isVisible()
    _shown_buttons(box)["Cancel"].click()
    qtbot.waitUntil(lambda: not box.isVisible())
    assert window.isVisible()

    window.close()
    _shown_buttons(box)["Discard"].click()
    qtbot.waitUntil(lambda: not window.isVisible())


def test_the_window_stays_open_while_a_file_is_written(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Such as a quit of the whole desktop: its dialog refuses only the clicks."""
    monkeypatch.setattr("composeui.core._filework._SHOWN_AFTER", 0)
    view, window, _box = _dialog_window(qtbot)
    qtbot.waitExposed(window)
    view._mark_saved()  # noqa: SLF001 (as the app's start does)
    go_on = threading.Event()

    def write(_check: Callable[[], None]) -> None:
        assert go_on.wait(30)

    def finish(_error: BaseException | None, close: Callable[[], None]) -> None:
        close()

    view._file_work.run(view, "Saving", write, finish, ends_canceled=False)  # noqa: SLF001 (as Save does)
    try:
        window.close()
        assert window.isVisible()
    finally:
        go_on.set()
    qtbot.waitUntil(lambda: not view.file_progress.is_visible)
    window.close()
    qtbot.waitUntil(lambda: not window.isVisible())


@define_view
class _TagsMainView(MainView):
    extension = ".study"
    tags: Any = None


def test_closing_the_window_asks_about_a_study_that_can_t_be_saved(qtbot: QtBot) -> None:
    view = _TagsMainView()
    view.render(RendererType.QT)
    window = _qt_widget(view)
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)
    view._mark_saved()  # noqa: SLF001 (as the app's start does)
    view.tags = b"a"  # which no study holds

    window.close()  # as its title bar's button does
    box = _qt_widget(view.discard_changes)
    assert isinstance(box, QMessageBox)
    assert box.isVisible()
    assert window.isVisible()
    _shown_buttons(box)["Discard"].click()
    qtbot.waitUntil(lambda: not window.isVisible())


@define_view
class _CalculationMainView(MainView):
    """An app without a File menu, whose calculation asks before the window closes."""

    has_file_menu = False


def test_closing_the_window_asks_before_it_stops_a_calculation(qtbot: QtBot) -> None:
    view = _CalculationMainView()
    release = threading.Event()

    def solve(_job: Job[None]) -> None:
        assert release.wait(10)

    solver = view.jobs.task(solve, asks_before_close=True)
    view.render(RendererType.QT)
    window = _qt_widget(view)
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)
    solver.start()
    try:
        window.close()  # as its title bar's button does
        box = _qt_widget(view.stop_run)
        assert isinstance(box, QMessageBox)
        assert box.isVisible()
        _shown_buttons(box)["Cancel"].click()
        qtbot.waitUntil(lambda: not box.isVisible())
        assert window.isVisible()
        assert solver.is_running

        window.close()
        over = threading.Event()
        view.jobs.after_workers(over.set)
        _shown_buttons(box)["Stop"].click()
        qtbot.waitUntil(lambda: not window.isVisible())
        assert not solver.is_running
        release.set()
        qtbot.waitUntil(over.is_set)  # the thread that the close left
    finally:
        release.set()


def test_a_router_without_pages_shows_none(qtbot: QtBot) -> None:
    router = Router()
    router.render(RendererType.QT)
    stack = _widget(router)
    qtbot.addWidget(stack)

    assert isinstance(stack, QStackedWidget)
    assert stack.count() == 0


def test_a_window_shown_another_main_view_trades_its_toolbars_and_sidebar(
    qtbot: QtBot,
) -> None:
    first = ToolBarMainView()
    first.render(RendererType.QT)
    window = _widget(first)
    assert isinstance(window, QtMainWindow)
    qtbot.addWidget(window)

    def parts() -> tuple[int, int]:
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        direct = Qt.FindChildOption.FindDirectChildrenOnly
        return len(window.findChildren(QToolBar, "", direct)), len(
            window.findChildren(QDockWidget, "", direct)
        )

    shown = [parts()]
    for view in (SidebarMainView(), ToolBarMainView()):  # e.g. the changed code on a reload
        view.renderer = QtMainRenderer(view, window)
        view.render(RendererType.QT)
        shown.append(parts())

    # the edit toolbar and the pages' one; the pages' one and the sidebar; back again
    assert shown == [(2, 0), (1, 1), (2, 0)]


def test_a_file_saved_under_any_extension_keeps_the_name_typed(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    view = HelpMainView()
    view.render(RendererType.QT)
    qtbot.addWidget(_widget(view))
    typed = tmp_path / "notes"
    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        staticmethod(lambda *_args: (str(typed), "All files (*)")),
    )

    assert view.ask_save_filepath({"All files": ("",)}) == typed


def test_a_url_opens_in_the_desktop_s_browser(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    launched: list[str] = []
    monkeypatch.setattr("composeui.core._views.main.launch", launched.append)
    monkeypatch.setattr("composeui.core.client._Current.capabilities", None)  # local
    view = OpeningMainView()
    _add_reference_to_signals(view, None)  # as the app does
    view.render(RendererType.QT)
    qtbot.addWidget(_widget(view))

    qtbot.mouseClick(_widget(view.help), Qt.MouseButton.LeftButton)

    assert launched == [HELP_URL]
    assert view.notification.message == ""


class _Runs(SqliteTable):
    create = "CREATE TABLE run(name TEXT NOT NULL);"


@define_view
class _RunsMainView(MainView):
    count: InputView = child(InputView)
    summary: InputView = child(InputView)  # saved in the study
    export: ButtonView = child(ButtonView, text="Export")

    @reactive
    def summarize(self) -> None:
        self.summary.text = f"Runs: {self.count.text}"


def test_another_thread_s_write_during_a_callback_s_dialog_leaves_the_study_saved(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The dialog's event loop runs the timer inside the callback's batch."""
    monkeypatch.setattr(navigation, "FOLLOW_SECONDS", 0.05)

    class Data(SqliteDatabase):  # its own: the process keeps one per class
        runs = table(_Runs)

    class Model(DatabaseModel):
        data = shared(Data)

    main_view = _RunsMainView()
    start_reactions(main_view)
    with contextlib.closing(Model()) as model, contextlib.closing(Model()) as other:
        main_view.jobs.set_model(model)

        def count() -> None:
            main_view.count.text = str(len(model.data.runs.fetch_column("SELECT name FROM run")))

        def ask_file() -> None:
            with other.data.runs.connection() as db:
                db.execute("INSERT INTO run VALUES ('solver')")
            renderer = main_view.renderer
            assert isinstance(renderer, QtMainRenderer)
            # as a file dialog's, until the timer has ticked in it
            loop = QEventLoop()
            renderer._follow_timer.timeout.connect(loop.quit)  # noqa: SLF001 (the tick to wait for)
            loop.exec()

        model.data.runs.changed.connect(count)
        main_view.export.clicked.connect(ask_file)
        main_view.render(RendererType.QT)
        qtbot.addWidget(_widget(main_view))
        main_view._mark_saved()  # noqa: SLF001 (as the app's start does)
        button = _qt_widget(main_view.export)
        assert isinstance(button, QPushButton)
        QTimer.singleShot(0, button.click)  # in the app's event loop, as the user's

        qtbot.waitUntil(lambda: main_view.summary.text == "Runs: 1")

        assert not main_view.has_unsaved_changes()


class _Crm(SqliteDatabase):
    runs = table(_Runs)


@define_view
class _CrmMainView(MainView):
    runs: SourceTableView = child(SourceTableView)


def test_a_table_that_reads_an_upgraded_database_tells_the_user_to_restart(
    qtbot: QtBot, tmp_path: Path
) -> None:
    """No code of the app catches the error: PySide reports it, here to pytest-qt."""
    path = tmp_path / "crm.sqlite"

    class Data(_Crm):  # its own: the process keeps one per class
        pass

    class Model(DatabaseModel):
        data = shared(Data, location=path)

    main_view = _CrmMainView()
    with contextlib.closing(Model()) as model:
        runs = model.data.runs
        with runs.connection() as db:
            db.executemany("INSERT INTO run VALUES (?)", [(f"run {n}",) for n in range(900)])

        main_view.runs.source = SqliteSource(
            runs,
            "SELECT rowid AS id, name FROM run",
            id_column="id",
            columns=[SourceColumn("name", "Name")],
        )
        main_view.render(RendererType.QT)
        window = _widget(main_view)
        qtbot.addWidget(window)
        with qtbot.waitExposed(window):
            window.show()
        with contextlib.closing(sqlite3.connect(path)) as newer:
            newer.execute("PRAGMA user_version = 2")

        with qtbot.capture_exceptions() as errors, _telling_outdated(lambda: main_view):
            rows = window.findChild(QTableView)
            assert rows is not None
            rows.scrollToBottom()  # rows that it hasn't read yet
            qtbot.waitUntil(lambda: main_view.notification.message != "")
            window.close()  # else it paints again once the errors are no longer captured

    assert "updated the data" in main_view.notification.message
    assert {kind for kind, _, _ in errors} == {DatabaseVersionError}


def test_another_error_of_a_callback_tells_the_user_nothing_of_a_database(qtbot: QtBot) -> None:
    main_view = _RunsMainView()

    def fail() -> None:
        raise ValueError

    main_view.export.clicked.connect(fail)
    main_view.render(RendererType.QT)
    qtbot.addWidget(_widget(main_view))
    button = _qt_widget(main_view.export)
    assert isinstance(button, QPushButton)
    with qtbot.capture_exceptions() as errors:
        report = sys.excepthook
        with _telling_outdated(lambda: main_view):
            button.click()
            QApplication.processEvents()
        assert sys.excepthook is report  # as it was, for what runs after the app

    assert [kind for kind, _, _ in errors] == [ValueError]
    assert main_view.notification.message == ""


#: a Qt app whose button writes in a database that another process upgraded, then quits
_OUTDATED_APP = textwrap.dedent(
    """
    import sqlite3
    from pathlib import Path

    from qtpy.QtCore import QTimer
    from qtpy.QtWidgets import QApplication

    import composeui as cui
    from composeui.qtcore.qtapplication import QtModelApplication


    class Runs(cui.SqliteTable):
        create = "CREATE TABLE run(name TEXT);"


    class Data(cui.SqliteDatabase):
        runs = cui.table(Runs)


    class Model(cui.DatabaseModel):
        data = cui.shared(Data, location=Path("runs.sqlite"))


    @cui.define_view
    class AppMainView(cui.MainView):
        add: cui.ButtonView = cui.child(cui.ButtonView, text="Add")


    def report(message):
        print(message)
        QApplication.quit()


    class App(QtModelApplication):
        def render(self, backend):
            super().render(backend)
            db = sqlite3.connect("runs.sqlite")
            db.execute("PRAGMA user_version = 2")
            db.close()
            main_view, runs = self.main_view, self.model.data.runs
            main_view.add.clicked.connect(lambda: runs.fetch_column("SELECT name FROM run"))
            shown = QTimer(QApplication.instance())
            shown.timeout.connect(
                lambda: main_view.notification.message and report(main_view.notification.message)
            )
            shown.start(10)
            # a test that times out would leave the process that `--reload` starts
            QTimer.singleShot(50_000, QApplication.quit)
            QTimer.singleShot(0, main_view.add.renderer.qt_object.click)


    App(build_main_view=AppMainView, build_model=Model).run()
    """
)


@pytest.mark.parametrize("args", [[], ["--reload"]])
def test_an_app_whose_click_an_upgraded_database_refuses_goes_on_and_says_to_restart(
    tmp_path: Path, args: list[str]
) -> None:
    script = tmp_path / "app.py"
    script.write_text(_OUTDATED_APP)

    done = subprocess.run(  # noqa: S603 (a command the test builds, no user input)
        [sys.executable, str(script), *args],
        cwd=tmp_path,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )

    # with `--reload`, after the line that says what the app watches
    assert done.stdout.splitlines()[-1] == (
        "Another version of the app updated the data."
        " Restart the app, or ask the person who runs it to."
    )
    assert "DatabaseVersionError" in done.stderr


def test_back_shows_again_the_page_inside_a_page(qtbot: QtBot) -> None:
    view = inner_pages_view(ResultPages)
    view.render(RendererType.QT)
    window = _qt_widget(view)
    qtbot.addWidget(window)
    window.show()
    with qtbot.waitActive(window):
        window.activateWindow()
    view.router.navigate("results/charts/flow")
    view.router.navigate("results/tables")
    _press(qtbot, window, QKeySequence.StandardKey.Back)
    assert view.router.current_path == "results/charts/flow"
    _press(qtbot, window, QKeySequence.StandardKey.Back)
    assert view.router.current_path == "home"


def test_the_shortcut_of_a_page_inside_a_page_works_while_the_outer_one_shows(
    qtbot: QtBot,
) -> None:
    view = inner_pages_view(ResultPages)  # in the breadcrumb, whose lists are closed
    view.router.results.pages.pages[1].action.shortcut = "Ctrl+G"
    view.render(RendererType.QT)
    window = _qt_widget(view)
    qtbot.addWidget(window)
    window.show()
    with qtbot.waitActive(window):
        window.activateWindow()
    view.router.navigate("results")
    qtbot.keyClick(window, Qt.Key.Key_G, Qt.KeyboardModifier.ControlModifier)
    assert view.router.current_path == "results/charts/pressure"
    view.router.navigate("home")
    qtbot.keyClick(window, Qt.Key.Key_G, Qt.KeyboardModifier.ControlModifier)
    assert view.router.current_path == "home"


def test_a_page_inside_a_page_is_built_the_first_time_it_shows(qtbot: QtBot) -> None:
    view = inner_pages_view(PlainResultPages)
    view.render(RendererType.QT)
    qtbot.addWidget(_qt_widget(view))
    charts = view.router.results.pages.pages[1]
    view.router.navigate("results")
    assert charts.renderer is None
    view.router.navigate("results/charts")
    assert charts.renderer is not None


def test_the_views_of_a_page_inside_a_page_line_up_with_those_around_it(qtbot: QtBot) -> None:
    view = inner_pages_view(PlainResultPages)
    view.render(RendererType.QT)
    window = _qt_widget(view)
    qtbot.addWidget(window)
    window.show()
    link = _widget(view.router.home.link)
    outer = link.mapTo(window, link.rect().topLeft()).x()
    view.router.navigate("results/tables")
    inner = view.router.results.pages
    assert isinstance(inner, PlainResultPages)
    label = _widget(inner.tables.label)
    assert label.mapTo(window, label.rect().topLeft()).x() == outer


def test_the_page_shown_is_bold_at_the_end_of_the_breadcrumb_only(qtbot: QtBot) -> None:
    view = inner_pages_view(ResultPages)
    view.render(RendererType.QT)
    window = _qt_widget(view)
    qtbot.addWidget(window)
    window.show()

    def bold() -> list[str]:
        crumbs = window.findChildren(QPageCrumb)
        return [crumb.text() for crumb in crumbs if crumb.isVisible() and crumb.font().bold()]

    view.router.navigate("results/charts/flow")
    qtbot.waitUntil(lambda: bold() == ["Flow"])
    view.router.navigate("results/tables")
    qtbot.waitUntil(lambda: bold() == ["Tables"])


def test_a_page_hidden_since_the_breadcrumb_listed_it_is_not_shown(qtbot: QtBot) -> None:
    view = inner_pages_view(ResultPages)
    view.render(RendererType.QT)
    window = _qt_widget(view)
    qtbot.addWidget(window)
    window.show()
    view.router.navigate("results/tables")
    QApplication.processEvents()  # the window places the breadcrumb
    (crumb,) = [each for each in window.findChildren(QPageCrumb) if each.text() == "Tables"]
    assert crumb.list_menu is not None
    crumb.list_menu.popup(window.mapToGlobal(window.rect().center()))
    charts = crumb.list_menu.actions()[1]
    assert charts.text() == "Charts"
    view.router.results.pages.pages[1].action.is_visible = False  # e.g. by a job
    qtbot.mouseClick(
        crumb.list_menu,
        Qt.MouseButton.LeftButton,
        pos=crumb.list_menu.actionGeometry(charts).center(),
    )
    assert view.router.current_path == "results/tables"


def test_a_click_on_a_title_of_the_breadcrumb_opens_its_list(qtbot: QtBot) -> None:
    view = inner_pages_view(ResultPages)
    view.render(RendererType.QT)
    window = _qt_widget(view)
    qtbot.addWidget(window)
    window.show()
    view.router.navigate("results/tables")
    QApplication.processEvents()  # the window places the breadcrumb
    (crumb,) = [each for each in window.findChildren(QPageCrumb) if each.text() == "Tables"]
    menu = crumb.list_menu
    assert menu is not None

    def pick() -> None:
        place = menu.actionGeometry(menu.actions()[1]).center()
        qtbot.mouseClick(menu, Qt.MouseButton.LeftButton, pos=place)

    # the click waits until its list closes
    menu.aboutToShow.connect(lambda: QTimer.singleShot(0, pick))
    qtbot.mouseClick(crumb, Qt.MouseButton.LeftButton)
    assert view.router.current_path == "results/charts/pressure"
