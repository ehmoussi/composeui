"""Tests of the Qt labels, images, Markdown, consoles, metrics, notification and status bar."""

from __future__ import annotations

import io
import threading
from typing import TYPE_CHECKING, cast

import pytest
from PIL import Image
from qtpy.QtCore import QSize, Qt
from qtpy.QtGui import (
    QFont,
    QPalette,
    QTextCharFormat,
    QTextCursor,
    QTextFormat,
)
from qtpy.QtWidgets import (
    QApplication,
    QFileDialog,
    QLabel,
    QMainWindow,
    QStatusBar,
    QSystemTrayIcon,
    QTextBrowser,
    QToolButton,
    QWidget,
)

from composeui.core.application import _add_reference_to_signals
from composeui.core.reactivity import start_reactions
from composeui.core.registry import RendererType
from composeui.core.reload import load_reloaded_state, save_reloaded_state
from composeui.core.view import (
    ImageView,
    LabelView,
    LogType,
    NotificationPermission,
    TextRole,
)
from composeui.qtcore.qtrenderer import QtWidgetRenderer
from composeui.qtcore.widgets.qconsole import QConsoleBox
from composeui.qtcore.widgets.qimagelabel import QImageLabel
from composeui.qtcore.widgets.qmetric import QMetric
from tests.console import (
    MAX_LINES,
    EnlargeRunMainView,
    LogTabMainView,
    RunMainView,
)
from tests.markdown import CAPPED_HELP_HEIGHT, HelpMainView, LongHelpMainView
from tests.metrics import JobsMainView
from tests.notifications import RunsMainView, runs_main_view
from tests.pagestatus import report_main_view
from tests.pipeform import PipeMainView
from tests.statuszones import ZonesMainView

if TYPE_CHECKING:
    from pathlib import Path

    from pytestqt.qtbot import QtBot


from tests.qtcore.support import _widget


def test_a_label_s_role_sets_its_look_and_body_takes_it_back(qtbot: QtBot) -> None:
    view = LabelView(text="Plan")
    view.render(RendererType.QT)
    assert isinstance(view.renderer, QtWidgetRenderer)
    widget = view.renderer.qt_object
    assert isinstance(widget, QLabel)
    qtbot.addWidget(widget)
    body_font, body_color_role = QFont(widget.font()), widget.foregroundRole()

    view.role = TextRole.TITLE
    assert widget.font().bold()
    assert widget.font().pointSizeF() > body_font.pointSizeF()

    view.role = TextRole.CAPTION
    assert not widget.font().bold()
    assert widget.font().pointSizeF() < body_font.pointSizeF()
    assert widget.foregroundRole() == QPalette.ColorRole.PlaceholderText

    view.role = TextRole.ERROR
    assert widget.font() == body_font
    assert widget.foregroundRole() == body_color_role
    assert "red" in widget.styleSheet()

    view.role = TextRole.BODY
    assert widget.styleSheet() == ""


def test_a_label_s_role_scales_an_app_font_set_in_pixels(qtbot: QtBot) -> None:
    app_font = QApplication.font()
    pixel_font = QFont(app_font)
    pixel_font.setPixelSize(20)
    QApplication.setFont(pixel_font)
    try:
        view = LabelView(text="Plan")
        view.render(RendererType.QT)
        assert isinstance(view.renderer, QtWidgetRenderer)
        widget = view.renderer.qt_object
        assert isinstance(widget, QLabel)
        qtbot.addWidget(widget)

        view.role = TextRole.TITLE

        assert widget.font().pixelSize() == 30
    finally:
        QApplication.setFont(app_font)


def test_a_markdown_view_is_read_only_and_opens_its_links_in_the_browser(qtbot: QtBot) -> None:
    view = HelpMainView()
    view.render(RendererType.QT)
    qtbot.addWidget(_widget(view))
    browser = _widget(view.help)
    assert isinstance(browser, QTextBrowser)

    assert browser.isReadOnly()
    assert browser.openExternalLinks()


def test_a_console_adds_its_lines_scrolled_to_its_end_unless_the_user_scrolled_up(
    qtbot: QtBot,
) -> None:
    view = RunMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.resize(800, 400)  # shorter than a run's lines
    window.show()
    qtbot.waitExposed(window)
    box = _widget(view.output)
    assert isinstance(box, QConsoleBox)
    console = box.text
    assert console.isReadOnly()
    # it scrolls within itself: down to the status bar, as Markdown does
    assert isinstance(window, QMainWindow)
    bottom = console.mapTo(window, console.rect().bottomLeft()).y()
    assert window.statusBar().geometry().top() - bottom < 30
    bar = console.verticalScrollBar()
    assert console.toPlainText() == "Ready <ok>\n"

    view.run.clicked.emit()
    assert console.toPlainText() == view.output.text
    assert bar.value() == bar.maximum() > 0
    # the user scrolls up: the next run's lines, the oldest dropped, don't scroll down
    bar.setValue(0)
    view.run.clicked.emit()
    assert console.toPlainText() == view.output.text
    assert console.blockCount() == MAX_LINES + 1
    assert bar.value() < bar.maximum()

    view.output.text = "New run"
    assert console.toPlainText() == "New run"


def test_a_console_resized_follows_its_end_only_if_it_did_before(qtbot: QtBot) -> None:
    view = RunMainView()
    view.output.max_lines = 1000  # no line dropped: new lines move the end
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.resize(800, 600)
    window.show()
    qtbot.waitExposed(window)
    box = _widget(view.output)
    assert isinstance(box, QConsoleBox)
    bar = box.text.verticalScrollBar()

    def resize(height: int) -> None:
        before = box.text.height()
        window.resize(800, height)
        qtbot.waitUntil(lambda: box.text.height() != before)

    for _ in range(3):
        view.run.clicked.emit()
    assert bar.value() == bar.maximum()
    resize(300)
    assert bar.value() == bar.maximum()
    view.run.clicked.emit()
    assert bar.value() == bar.maximum()

    # the user reads a little above the end, which a taller console shows
    bar.setValue(bar.maximum() - 3)
    resize(600)
    assert bar.value() == bar.maximum()
    view.run.clicked.emit()
    assert bar.value() < bar.maximum()


def _enlarged_run(qtbot: QtBot) -> tuple[EnlargeRunMainView, QConsoleBox, QToolButton]:
    """Show a run of 3 times its lines, and get its console and the button enlarging it."""
    view = EnlargeRunMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.resize(800, 600)
    window.show()
    qtbot.waitExposed(window)
    window.activateWindow()
    qtbot.waitUntil(lambda: QApplication.activeWindow() is window)
    box = _widget(view.output)
    assert isinstance(box, QConsoleBox)
    for _ in range(3):
        view.run.clicked.emit()
    (button,) = [b for b in box.findChildren(QToolButton) if b.accessibleName() == "Enlarge"]
    return view, box, button


def test_an_enlarged_console_follows_its_end_until_back_and_after(qtbot: QtBot) -> None:
    view, box, button = _enlarged_run(qtbot)
    # asked again each time: PySide can drop its Python object
    bar = box.text.verticalScrollBar
    # after the other buttons, above the text: it covers neither
    assert button.geometry().left() > box.save.geometry().right()
    assert not button.geometry().intersects(box.text.geometry())

    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: box.text.height() > 400)
    view.run.clicked.emit()
    assert box.text.toPlainText() == view.output.text
    assert bar().value() == bar().maximum()

    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: box.text.height() == 160)
    assert bar().value() == bar().maximum()
    view.run.clicked.emit()
    assert bar().value() == bar().maximum()


def test_an_enlarged_console_keeps_its_search_which_takes_escape_first(qtbot: QtBot) -> None:
    view, box, button = _enlarged_run(qtbot)
    # asked again each time: PySide can drop its Python object
    bar = box.text.verticalScrollBar
    box.search.setFocus()
    qtbot.keyClicks(box.search, "step 12")  # shown, far above the end
    scroll = bar().value()
    assert box.matches.text() == "1 of 1"

    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: box.text.height() > 400)
    view.run.clicked.emit()
    assert (box.search.text(), box.matches.text(), bar().value()) == ("step 12", "1 of 2", scroll)

    qtbot.keyClick(box.search, Qt.Key.Key_Escape)
    assert box.search.text() == ""
    assert button.accessibleName() == "Restore"
    qtbot.keyClick(box.search, Qt.Key.Key_Escape)
    assert button.accessibleName() == "Enlarge"
    assert bar().value() == scroll


def test_a_console_s_height_set_while_enlarged_is_its_own_once_back(qtbot: QtBot) -> None:
    view, box, button = _enlarged_run(qtbot)
    view.output.height = None
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)

    view.output.height = 200
    qtbot.waitUntil(lambda: box.text.height() > 400)

    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: box.text.height() == 200)
    # no taller than its text and controls: it takes none of the spare height
    assert box.height() < 250


def test_a_console_is_as_tall_as_its_height_or_else_takes_the_spare_height(
    qtbot: QtBot,
) -> None:
    view = RunMainView()
    view.output.height = 120
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.resize(800, 600)
    window.show()
    qtbot.waitExposed(window)
    box = _widget(view.output)
    assert isinstance(box, QConsoleBox)
    assert box.text.height() == 120

    view.output.height = None

    qtbot.waitUntil(lambda: box.text.height() > 300)


def test_a_reloaded_window_shows_its_console_s_output_again(qtbot: QtBot, tmp_path: Path) -> None:
    """The window is drawn before the session's output is loaded: the console draws it then."""
    previous = RunMainView()
    previous.run.clicked.emit()
    save_reloaded_state(previous, None, tmp_path)
    view = RunMainView()
    view.render(RendererType.QT)
    qtbot.addWidget(_widget(view))
    box = _widget(view.output)
    assert isinstance(box, QConsoleBox)

    load_reloaded_state(view, None, tmp_path)

    assert box.text.toPlainText() == previous.output.text != "Ready <ok>\n"


def test_a_console_s_search_highlights_its_matches_and_keeps_the_current_one(
    qtbot: QtBot,
) -> None:
    view = RunMainView()
    view.render(RendererType.QT)
    qtbot.addWidget(_widget(view))
    box = _widget(view.output)
    assert isinstance(box, QConsoleBox)
    view.run.clicked.emit()
    assert box.search.placeholderText() == "Search"

    def current() -> str:
        return box.text.textCursor().block().text()

    text = box.text

    def highlighted() -> list[str]:
        """Get the lines of the matches in the current one's color."""
        # PySide6's stubs give `...` as the type of both
        return [
            selection.cursor.block().text()  # pyrefly: ignore[missing-attribute]
            for selection in text.extraSelections()
            if selection.format.background().color().name()  # pyrefly: ignore[missing-attribute]
            == "#f59e0b"
        ]

    qtbot.keyClicks(box.search, "step 1")  # Step 1, then Step 10 to Step 19
    assert (box.matches.text(), current()) == ("1 of 11", "Step 1")
    assert len(box.text.extraSelections()) == 11
    qtbot.keyClick(box.search, Qt.Key.Key_Return)
    assert (box.matches.text(), current()) == ("2 of 11", "Step 10")
    qtbot.keyClick(box.search, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
    qtbot.keyClick(box.search, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
    assert (box.matches.text(), current()) == ("11 of 11", "Step 19")
    for _ in range(4):  # around the end, to Step 12
        qtbot.keyClick(box.search, Qt.Key.Key_Return)
    assert (box.matches.text(), current()) == ("4 of 11", "Step 12")
    assert highlighted() == ["Step 12"]

    # the next run drops the oldest lines, Step 1 to Step 10 among them: Step 12 stays current
    view.run.clicked.emit()
    assert box.matches.text() == "2 of 9"  # Step 11, then Step 12

    qtbot.keyClicks(box.search, "x")  # step 1x
    qtbot.keyClick(box.search, Qt.Key.Key_Return)
    assert (box.matches.text(), box.text.extraSelections()) == ("No match", [])
    qtbot.keyClick(box.search, Qt.Key.Key_Escape)
    assert (box.search.text(), box.matches.text(), box.text.extraSelections()) == ("", "", [])


def test_a_console_shows_a_line_marked_across_its_width_and_stops_following_its_end(
    qtbot: QtBot,
) -> None:
    view = RunMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.resize(800, 400)  # shorter than a run's lines
    window.show()
    qtbot.waitExposed(window)
    box = _widget(view.output)
    assert isinstance(box, QConsoleBox)
    console = box.text
    bar = console.verticalScrollBar()
    view.output.max_lines = 100  # no line dropped until the fourth run
    view.run.clicked.emit()  # Ready, then Step 1 to Step 30
    assert bar.value() == bar.maximum()

    def marked() -> list[tuple[str, bool, str]]:
        """Get each line marked: its text, across the width or not, and its color."""
        full_width = QTextFormat.Property.FullWidthSelection
        marks = []
        for selection in console.extraSelections():
            # PySide's stubs type these fields as `...`
            cursor = cast("QTextCursor", selection.cursor)
            text_format = cast("QTextCharFormat", selection.format)
            color = text_format.background().color().name()
            marks.append((cursor.block().text(), text_format.boolProperty(full_width), color))
        return marks

    def is_shown(text: str) -> bool:
        cursor = console.textCursor()
        return cursor.block().text() == text and console.viewport().rect().contains(
            console.cursorRect()
        )

    # in the last screen: the end shows still, but the next run's lines don't scroll to it
    view.output.show_line(25, LogType.ERROR)
    assert marked() == [("Step 25", True, "#dc2626")]
    assert is_shown("Step 25")
    view.run.clicked.emit()
    assert marked() == [("Step 25", True, "#dc2626")]
    assert is_shown("Step 25")
    assert bar.value() < bar.maximum()
    # the user scrolls back to the end: it follows it again
    bar.setValue(bar.maximum())
    view.run.clicked.emit()
    assert bar.value() == bar.maximum()

    # far from the end: it scrolls up to it
    view.output.show_line(5)
    assert marked() == [("Step 5", True, "#2563eb")]
    assert is_shown("Step 5")
    view.run.clicked.emit()  # Ready to Step 20 dropped: the mark goes
    assert console.toPlainText() == view.output.text
    assert marked() == []

    # held at the end again: the user scrolls up and back, and it follows the end again
    view.output.max_lines = 1000  # new lines then move the end
    bar.setValue(bar.maximum())
    view.output.show_line(115)
    assert bar.value() == bar.maximum()
    bar.setValue(0)
    bar.setValue(bar.maximum())
    view.run.clicked.emit()
    assert bar.value() == bar.maximum()
    # the text drawn again, in its colors: the mark stays
    view.output.ansi_colors = True
    assert (marked(), bar.value()) == ([("Step 115", True, "#2563eb")], bar.maximum())


def test_a_console_opened_after_a_line_was_shown_shows_it(qtbot: QtBot) -> None:
    view = LogTabMainView()
    view.output.show_line(150)  # before its tab is opened, and its console built
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.resize(800, 600)
    window.show()
    qtbot.waitExposed(window)

    def shows(line: str) -> bool:
        box = _widget(view.output)
        assert isinstance(box, QConsoleBox)
        text = box.text
        place = text.cursorRect(QTextCursor(text.document().find(line)))
        return text.isVisible() and text.viewport().rect().contains(place)

    view.tabs.current_index = 1
    qtbot.waitUntil(lambda: shows("Step 150"))
    # it's the user's to scroll from now on
    box = _widget(view.output)
    assert isinstance(box, QConsoleBox)
    box.text.verticalScrollBar().setValue(0)
    window.resize(700, 500)
    assert shows("Step 0")
    view.output.show_line(20)
    box.text.verticalScrollBar().setValue(0)  # before it's drawn again
    box.text.grab()
    assert shows("Step 0")
    # while another tab hides the console
    view.tabs.current_index = 0
    view.output.show_line(250)
    view.tabs.current_index = 1
    qtbot.waitUntil(lambda: shows("Step 250"))
    # the lines filtered since then: the end, as in a console in sight
    view.tabs.current_index = 0
    view.output.show_line(150)
    view.output.line_filter = lambda line: line != "Step 3"
    view.tabs.current_index = 1
    qtbot.waitUntil(box.text.isVisible)
    box.text.grab()  # once drawn
    assert shows("Step 299")


def test_a_console_doesn_t_scroll_back_to_its_marked_line_as_that_line_ends(qtbot: QtBot) -> None:
    view = RunMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.resize(800, 400)  # shorter than a run's lines
    window.show()
    qtbot.waitExposed(window)
    output = view.output
    box = _widget(output)
    assert isinstance(box, QConsoleBox)
    view.run.clicked.emit()
    output.append("\nWriting")
    output.show_line(output.line_count)

    box.text.verticalScrollBar().setValue(0)  # the user reads the first lines
    output.append(" the results\n")
    assert box.text.toPlainText().endswith("Writing the results\n")
    assert box.text.verticalScrollBar().value() == 0


def test_a_console_s_copy_button_copies_the_lines_it_shows(qtbot: QtBot) -> None:
    view = RunMainView()
    view.render(RendererType.QT)
    qtbot.addWidget(_widget(view))
    box = _widget(view.output)
    assert isinstance(box, QConsoleBox)
    view.output.append("Progress 50%")  # the line being written too
    assert box.copy.text() == "Copy all"

    qtbot.mouseClick(box.copy, Qt.MouseButton.LeftButton)
    assert QApplication.clipboard().text() == "Ready <ok>\nProgress 50%"

    view.output.line_filter = lambda line: line.startswith("Progress")
    qtbot.mouseClick(box.copy, Qt.MouseButton.LeftButton)
    assert QApplication.clipboard().text() == "Progress 50%"


def test_a_console_s_save_button_asks_where_and_saves_nothing_once_canceled(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    view = RunMainView()
    view.render(RendererType.QT)
    qtbot.addWidget(_widget(view))
    box = _widget(view.output)
    assert isinstance(box, QConsoleBox)
    asked: list[tuple[str, str]] = []

    def get_save_file_name(_parent: QWidget, caption: str, name: str) -> tuple[str, str]:
        asked.append((caption, name))
        return "", ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", get_save_file_name)
    monkeypatch.chdir(tmp_path)  # where a file without a folder would go
    assert box.save.text() == "Save output…"

    qtbot.mouseClick(box.save, Qt.MouseButton.LeftButton)

    assert asked == [("Save output", "output.txt")]
    assert list(tmp_path.iterdir()) == []
    assert view.status_bar.message == ""


def test_status_bar_renderer_shows_a_message_on_the_widget(qtbot: QtBot) -> None:
    view = PipeMainView()
    # timeout=0: no auto-dismiss `threading.Timer` is left running past this test - it
    # would otherwise eventually fire against an already-deleted `QStatusBar` from a later
    # test's own window (see `tests/test_statusbar_thread_safety.py` for that timer's
    # actual coverage).
    view.status_bar.timeout = 0
    view.render(RendererType.QT)
    renderer = view.status_bar.renderer
    assert isinstance(renderer, QtWidgetRenderer)
    widget = renderer.qt_object
    assert isinstance(widget, QStatusBar)

    view.status_bar.show_message("hi there")
    assert widget.currentMessage() == "hi there"


def test_status_bar_zones_stay_side_by_side_on_one_line_in_a_wide_window(qtbot: QtBot) -> None:
    view = ZonesMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.resize(1600, 300)
    window.show()
    zones = _widget(view.zones)
    label = _widget(view.zones.last_run)
    assert isinstance(label, QLabel)

    assert label.width() >= label.fontMetrics().horizontalAdvance(label.text())
    assert zones.width() == zones.sizeHint().width()  # at the right, not spread over the bar


def test_a_notification_shows_above_the_pages_with_its_close_button_named(qtbot: QtBot) -> None:
    view = PipeMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)
    bar = _widget(view.notification)

    view.notify("Can't save to a.pipe: the disk is full.", LogType.ERROR)

    assert bar.isVisible()
    pages = _widget(view.pages)
    bottom = bar.mapTo(window, bar.rect().bottomLeft()).y()
    assert bottom < pages.mapTo(window, pages.rect().topLeft()).y()  # above, not on a page
    close = bar.findChild(QToolButton)
    assert close is not None
    assert close.accessibleName() == "Close"


# offscreen Qt has no native interface for a tray icon's window
@pytest.mark.qt_log_ignore("systemTrayWindowChanged", extend=True)
@pytest.mark.parametrize(
    ("has_tray", "has_app_icon"),
    [(True, True), (True, False), (False, True)],
    ids=["notification area", "notification area, no app icon", "no notification area"],
)
def test_a_system_notification_goes_to_the_desktop_only_while_the_app_is_behind(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch, *, has_tray: bool, has_app_icon: bool
) -> None:
    if not has_app_icon:
        monkeypatch.setattr(RunsMainView, "app_icon", None)
    # the desktop's: offscreen Qt has no notification area, and is never in front
    state = [Qt.ApplicationState.ApplicationActive]
    monkeypatch.setattr(QApplication, "applicationState", staticmethod(lambda: state[0]))
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: has_tray))
    messages: list[tuple[str, str, QSystemTrayIcon.MessageIcon]] = []
    monkeypatch.setattr(
        QSystemTrayIcon,
        "showMessage",
        lambda _tray, title, message, icon: messages.append((title, message, icon)),
    )
    alerts: list[QWidget] = []
    monkeypatch.setattr(QApplication, "alert", staticmethod(alerts.append))
    view = runs_main_view()
    _add_reference_to_signals(view, None)  # as the app does
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)
    run = _widget(view.buttons.run)
    assert view.system_notifications == (
        NotificationPermission.GRANTED if has_tray else NotificationPermission.UNAVAILABLE
    )

    qtbot.mouseClick(run, Qt.MouseButton.LeftButton)  # in front: the bar shows it
    label = _widget(view.notification).findChild(QLabel)
    assert label is not None
    assert label.text() == "Run 1 ended"
    assert (messages, alerts) == ([], [])
    state[0] = Qt.ApplicationState.ApplicationInactive
    view.app_status = "1 left"
    qtbot.mouseClick(run, Qt.MouseButton.LeftButton)  # e.g. a job's callback, as it ends

    assert alerts == [window]  # the taskbar shows it, with or without a notification area
    if not has_tray:
        assert messages == []
        return
    application = QApplication.instance()
    assert isinstance(application, QApplication)
    application.applicationStateChanged.emit(state[0])  # still behind: the icon stays
    qtbot.mouseClick(run, Qt.MouseButton.LeftButton)  # another run ends
    assert messages == [("Runs", "Run 1 ended", QSystemTrayIcon.MessageIcon.Information)] * 2
    tray = _widget(view.notification).findChild(QSystemTrayIcon)
    assert tray is not None
    assert len(_widget(view.notification).findChildren(QSystemTrayIcon)) == 1
    assert tray.isVisible()
    assert tray.toolTip() == "Runs"  # not the status, which changes
    assert not tray.icon().isNull()  # else the desktop shows no icon, nor its message
    window.showMinimized()
    tray.messageClicked.emit()
    assert not window.isMinimized()
    state[0] = Qt.ApplicationState.ApplicationActive
    application.applicationStateChanged.emit(state[0])
    assert not tray.isVisible()


def test_a_metric_shows_its_value_larger_than_its_label(qtbot: QtBot) -> None:
    view = JobsMainView()
    view.render(RendererType.QT)
    qtbot.addWidget(_widget(view))
    running = _widget(view.summary.running)
    assert isinstance(running, QMetric)

    assert running.value.font().pointSizeF() > running.label.font().pointSizeF()


def _png(size: tuple[int, int], color: str = "red") -> bytes:
    content = io.BytesIO()
    Image.new("RGB", size, color).save(content, format="PNG")
    return content.getvalue()


def _image_label(qtbot: QtBot, view: ImageView) -> QImageLabel:
    view.render(RendererType.QT)
    assert isinstance(view.renderer, QtWidgetRenderer)
    label = view.renderer.qt_object
    assert isinstance(label, QImageLabel)
    qtbot.addWidget(label)
    return label


def test_an_image_shrinks_in_its_proportions_and_never_grows(qtbot: QtBot) -> None:
    label = _image_label(qtbot, ImageView(image=_png((40, 20))))

    assert label.sizeHint() == QSize(40, 20)
    assert label.minimumSizeHint().width() < 40  # a narrow column can shrink it
    assert label.heightForWidth(20) == 10
    assert label.heightForWidth(80) == 20

    label.resize(20, 100)
    drawn = label.grab().toImage()
    assert drawn.pixelColor(19, 9).name() == "#ff0000"
    assert drawn.pixelColor(19, 12).name() != "#ff0000"
    label.resize(100, 100)
    drawn = label.grab().toImage()
    assert drawn.pixelColor(39, 19).name() == "#ff0000"
    assert drawn.pixelColor(41, 19).name() != "#ff0000"


def test_an_image_grows_to_the_height_it_is_given_and_back(qtbot: QtBot) -> None:
    view = ImageView(image=_png((40, 20)), height=60)
    label = _image_label(qtbot, view)

    assert label.sizeHint() == QSize(120, 60)
    assert (label.minimumHeight(), label.maximumHeight()) == (60, 60)
    label.resize(200, 60)
    assert label.grab().toImage().pixelColor(119, 59).name() == "#ff0000"

    view.height = None

    assert label.sizeHint() == QSize(40, 20)
    assert label.minimumHeight() == 0


def test_an_image_it_cannot_draw_is_sized_and_named_by_its_description(
    qtbot: QtBot,
) -> None:
    label = _image_label(qtbot, ImageView(image=b"not an image", description="A <b>curve"))

    assert label.accessibleName() == "A <b>curve"
    assert label.sizeHint().width() > 1  # the text's size, not an image's
    assert label.minimumSizeHint().width() > 1
    assert label.heightForWidth(200) > 0
    label.resize(200, 40)
    assert not label.grab().toImage().isNull()


def test_a_file_shows_as_an_image_and_a_new_image_replaces_it(qtbot: QtBot, tmp_path: Path) -> None:
    path = tmp_path / "logo.png"
    path.write_bytes(_png((10, 10)))
    view = ImageView(image=path, description="Logo")
    label = _image_label(qtbot, view)
    assert label.sizeHint() == QSize(10, 10)

    view.image = _png((30, 10), "blue")

    assert label.sizeHint() == QSize(30, 10)
    label.resize(30, 10)
    assert label.grab().toImage().pixelColor(29, 9).name() == "#0000ff"

    # rendered again, it keeps its widget
    assert isinstance(view.renderer, QtWidgetRenderer)
    view.renderer.render()
    assert view.renderer.qt_object is label


def test_a_message_on_a_page_not_built_clears_on_the_gui_thread(qtbot: QtBot) -> None:
    view = report_main_view()
    _add_reference_to_signals(view, None)  # as the app does
    start_reactions(view)
    view.render(RendererType.QT)
    qtbot.addWidget(_widget(view))
    report_status = _widget(view.router.home.report_status)
    assert isinstance(report_status, QLabel)
    assert view.router.report.status.renderer is None  # its page isn't built

    view.router.report.status.show_message("Saved")
    assert report_status.text() == "Saved"
    qtbot.waitUntil(lambda: view.router.home.report_status.text == "")

    # the label of the page shown, a widget that only the GUI thread may touch
    assert report_status.text() == ""
    assert set(view.copy_threads.threads) == {threading.current_thread()}


def test_a_markdown_view_scrolls_its_text_under_its_max_height(qtbot: QtBot) -> None:
    view = LongHelpMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.resize(800, 600)
    window.show()
    qtbot.waitExposed(window)
    browser = _widget(view.help)
    assert isinstance(browser, QTextBrowser)
    # without its cap, it takes the column's spare height
    qtbot.waitUntil(lambda: 0 < browser.height() <= CAPPED_HELP_HEIGHT)
    scroll_bar = browser.verticalScrollBar()
    assert scroll_bar is not None
    assert scroll_bar.maximum() > 0

    view.help.max_height = None

    qtbot.waitUntil(lambda: browser.height() > CAPPED_HELP_HEIGHT)
