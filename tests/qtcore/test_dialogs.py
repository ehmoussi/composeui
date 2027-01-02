"""Tests of the Qt dialogs."""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

import pytest
from attrs import Factory
from qtpy.QtCore import QRect, Qt
from qtpy.QtGui import QTextCursor
from qtpy.QtWidgets import (
    QApplication,
    QDialogButtonBox,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QScrollArea,
    QTableView,
    QWidget,
)

from composeui.core.registry import RendererType
from composeui.core.view import (
    ContentDialogView,
    DialogKind,
    FormInputView,
    FormView,
    LabelView,
    MainView,
    ProgressDialogView,
    QtDialog,
    TableView,
    TextAreaView,
    TypedFormDialogView,
    VerticalView,
    child,
    define_view,
)
from composeui.qtcore.widgets.qformdialog import QFormDialog
from composeui.qtcore.widgets.qwindowrelease import release_when_hidden
from tests.containeddialogs import HolderMainView, Machine
from tests.formdialog import PipeMainView as EditedPipeMainView
from tests.longdialog import FiftyFields, LongDialogMainView

if TYPE_CHECKING:
    from pytestqt.qtbot import QtBot


from tests.qtcore.support import (
    _dialog_window,
    _field_widget,
    _shown_buttons,
    _widget,
)


def test_a_record_s_dialog_is_deleted_with_its_record(qtbot: QtBot) -> None:
    view = HolderMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.show()
    qtbot.mouseClick(_widget(view.add), Qt.MouseButton.LeftButton)
    (machine,) = view.machines.item_views
    assert isinstance(machine, Machine)
    box = _widget(machine.confirm)

    with qtbot.waitSignal(box.destroyed):
        view.machines.items = []


def test_a_form_dialog_closed_releases_its_native_window_and_keeps_its_form(
    qtbot: QtBot,
) -> None:
    view = EditedPipeMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.show()
    dialog = _widget(view.edit_dialog)
    assert isinstance(dialog, QFormDialog)
    name = _field_widget(view.edit_dialog.form.name)

    qtbot.mouseClick(_widget(view.edit), Qt.MouseButton.LeftButton)
    qtbot.keyClicks(name, "!")
    dialog.close()  # the title bar's button: as Cancel
    assert not view.edit_dialog.is_visible
    assert view.pipe.text == "Main line, 12 m"
    # see the confirmation's
    qtbot.waitUntil(lambda: not dialog.testAttribute(Qt.WidgetAttribute.WA_WState_Created))

    qtbot.mouseClick(_widget(view.edit), Qt.MouseButton.LeftButton)
    assert dialog.isVisible()
    assert dialog.isAncestorOf(name)


def test_a_confirmation_closed_releases_its_native_window(qtbot: QtBot) -> None:
    view, _window, box = _dialog_window(qtbot)
    view.confirm_clear.open()
    view.confirm_clear.is_visible = False

    # WSLg's compositor could otherwise keep drawing it
    qtbot.waitUntil(lambda: not box.testAttribute(Qt.WidgetAttribute.WA_WState_Created))

    view.confirm_clear.open()
    assert box.isVisible()  # in a native window of its own again


def test_a_dialog_s_title_is_its_bold_text_where_a_message_box_has_no_title(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("composeui.qtcore._renderers.dialogs._TITLE_AS_TEXT", True)  # as on macOS
    view, _window, box = _dialog_window(qtbot)

    view.confirm_clear.open()
    assert (box.text(), box.informativeText()) == ("Clear the name", "The name will be lost.")

    view.confirm_clear.title = ""  # then the message is the bold text
    assert (box.text(), box.informativeText()) == ("The name will be lost.", "")


def test_closing_a_dialog_from_its_title_bar_rejects_a_confirmation_and_accepts_a_message(
    qtbot: QtBot,
) -> None:
    view, _window, box = _dialog_window(qtbot)
    dialog = view.confirm_clear
    dialog.open()
    qtbot.mouseClick(_shown_buttons(box)["Clear"], Qt.MouseButton.LeftButton)
    assert view.name.text == ""

    view.name.text = "Ada"
    dialog.open()
    box.close()  # not the answer given before
    assert not dialog.is_visible
    assert view.name.text == "Ada"

    dialog.kind = DialogKind.MESSAGE
    dialog.open()

    box.close()

    assert not dialog.is_visible
    assert view.name.text == ""


def test_a_dialog_shown_again_at_once_keeps_its_native_window(qtbot: QtBot) -> None:
    dialog = QMessageBox()
    qtbot.addWidget(dialog)
    release_when_hidden(dialog)
    dialog.show()
    qtbot.waitExposed(dialog)

    dialog.hide()
    dialog.show()
    QApplication.processEvents()  # the release the hide queued

    assert dialog.testAttribute(Qt.WidgetAttribute.WA_WState_Created)


def test_a_progress_dialog_opens_without_the_focus_on_cancel_which_the_last_opening_had(
    qtbot: QtBot,
) -> None:
    """It opens by itself: a space or Enter typed at that moment isn't an answer."""
    view = ProgressDialogView()
    view.render(RendererType.QT)
    dialog = _widget(view)
    assert isinstance(dialog, QFormDialog)
    qtbot.addWidget(dialog)
    for _ in range(2):
        view.open()
        for key in (Qt.Key.Key_Space, Qt.Key.Key_Return):
            focused: Optional[QWidget] = dialog.focusWidget()
            qtbot.keyClick(dialog if focused is None else focused, key)
            assert view.cancel.is_enabled  # not asked to stop
        _widget(view.cancel).setFocus()
        view.forget()


@define_view
class _SizedDialogMainView(MainView):
    files: ContentDialogView[LabelView] = Factory(
        lambda: ContentDialogView(
            title="Files", content=LabelView(text="plate.med"), qt=QtDialog(size=(700, 420))
        )
    )


def _open_files(qtbot: QtBot, view: _SizedDialogMainView) -> QFormDialog:
    """Show the window of `view`, then its dialog."""
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.show()
    view.files.open()
    dialog = _widget(view.files)
    assert isinstance(dialog, QFormDialog)
    return dialog


def test_a_dialog_opens_at_its_size_then_at_the_one_that_the_user_gave_it(qtbot: QtBot) -> None:
    view = _SizedDialogMainView()
    dialog = _open_files(qtbot, view)
    assert (dialog.width(), dialog.height()) == (700, 420)

    dialog.resize(500, 300)  # the user drags its border
    view.files.accept()
    view.files.open()

    assert (dialog.width(), dialog.height()) == (500, 300)


@pytest.mark.parametrize("height", [20_000, None])
@pytest.mark.parametrize("is_open", [False, True])
def test_a_dialog_larger_than_the_screen_stays_within_it(
    qtbot: QtBot, height: Optional[int], *, is_open: bool
) -> None:
    view = _SizedDialogMainView()
    if height is None:
        view.files.text = "These files are no longer used by a study. " * 2_000
    larger = QtDialog(size=(20_000, height))
    if not is_open:
        view.files.qt = larger
    dialog = _open_files(qtbot, view)
    if is_open:
        view.files.qt = larger

    room = dialog.screen().availableGeometry()
    assert dialog.width() == room.width()
    assert 420 < dialog.height() < room.height()  # its title bar shows too


class _SmallScreen:
    """The screen of a window that isn't on the primary one: offscreen, Qt has only one."""

    def availableGeometry(self) -> QRect:  # noqa: N802 (Qt's name)
        return QRect(0, 0, 500, 400)


def test_a_dialog_opens_within_the_screen_of_its_window_not_the_primary_one(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    view = _SizedDialogMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.show()
    monkeypatch.setattr(window, "screen", _SmallScreen)

    view.files.open()

    dialog = _widget(view.files)
    assert dialog.width() == 500
    assert dialog.height() < 400


def test_a_dialog_takes_the_size_that_the_app_gives_it_open_or_closed(qtbot: QtBot) -> None:
    view = _SizedDialogMainView()
    dialog = _open_files(qtbot, view)

    view.files.qt = QtDialog(size=(600, 350))
    assert (dialog.width(), dialog.height()) == (600, 350)

    dialog.resize(500, 300)  # the user's, after the app's
    view.files.accept()
    view.files.open()
    assert (dialog.width(), dialog.height()) == (500, 300)

    view.files.accept()
    view.files.qt = QtDialog(size=(650, 380))
    view.files.open()
    assert (dialog.width(), dialog.height()) == (650, 380)

    view.files.qt = QtDialog()  # its content's again
    assert dialog.width() < 600
    assert dialog.height() < 350
    # and that of a longer content at the next opening, as for a dialog never given a size
    view.files.accept()
    width = dialog.width()
    view.files.content.text = "a longer name of a file " * 20
    view.files.open()
    assert dialog.width() > width


def _is_text_whole(dialog: QFormDialog) -> bool:
    """Whether the dialog's text, which wraps, has the height of its lines."""
    return dialog.text.height() >= dialog.text.heightForWidth(dialog.text.width())


def test_a_dialog_given_only_a_width_is_as_high_as_its_content(qtbot: QtBot) -> None:
    view = _SizedDialogMainView()
    view.files.qt = QtDialog(size=(300, None))
    view.files.text = "These files are no longer used by a study. " * 8
    dialog = _open_files(qtbot, view)
    height = dialog.height()
    assert dialog.width() == 300
    assert _is_text_whole(dialog)

    view.files.text = "These files are no longer used by a study. " * 16  # while it's open
    qtbot.waitUntil(lambda: dialog.height() > height)
    assert dialog.width() == 300
    assert _is_text_whole(dialog)

    grown = dialog.height()
    view.files.text = "Unused files"
    QApplication.processEvents()
    assert dialog.height() == grown  # its buttons stay in place

    view.files.accept()
    view.files.open()
    assert dialog.width() == 300
    assert dialog.height() < height

    view.files.qt = QtDialog(size=(500, None))
    assert dialog.width() == 500


def test_a_dialog_given_only_a_width_keeps_the_size_that_the_user_gave_it(qtbot: QtBot) -> None:
    view = _SizedDialogMainView()
    view.files.qt = QtDialog(size=(300, None))
    dialog = _open_files(qtbot, view)

    dialog.resize(420, 200)  # the user drags its border
    view.files.text = "These files are no longer used by a study. " * 16
    QApplication.processEvents()
    assert (dialog.width(), dialog.height()) == (420, 200)
    view.files.accept()
    view.files.open()

    assert (dialog.width(), dialog.height()) == (420, 200)


def test_a_dialog_given_too_small_a_width_has_the_height_for_the_width_it_takes(
    qtbot: QtBot,
) -> None:
    view = _SizedDialogMainView()
    view.files.qt = QtDialog(size=(20, None))
    view.files.text = "These files are no longer used by a study. " * 8
    dialog = _open_files(qtbot, view)

    assert dialog.width() > 20  # its buttons' width
    assert _is_text_whole(dialog)


def test_a_dialog_given_only_a_width_is_lower_again_once_its_long_content_is_gone(
    qtbot: QtBot,
) -> None:
    view = _SizedDialogMainView()
    view.files.qt = QtDialog(size=(300, None))
    dialog = _open_files(qtbot, view)
    height = dialog.height()

    # lines that don't wrap: Qt itself gives the dialog their height
    view.files.content.text = "\n".join(f"{number}.med" for number in range(20))
    qtbot.waitUntil(lambda: dialog.height() > height)
    view.files.accept()
    view.files.content.text = "plate.med"
    view.files.open()

    assert dialog.height() == height


@define_view
class _TableDialogMainView(MainView):
    files: ContentDialogView[TableView] = Factory(
        lambda: ContentDialogView(
            title="Files",
            content=TableView(headers=["Name"], rows=[[f"{n}.med"] for n in range(12)]),
            qt=QtDialog(size=(400, None)),
        )
    )


def test_a_dialog_given_only_a_width_shows_each_row_of_its_table(qtbot: QtBot) -> None:
    view = _TableDialogMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.show()
    view.files.open()

    dialog = _widget(view.files)
    table = dialog.findChild(QTableView)
    assert isinstance(table, QTableView)
    assert dialog.width() == 400
    assert table.rowViewportPosition(11) + table.rowHeight(11) <= table.viewport().height()

    view.files.content.rows = [[f"{n}.med"] for n in range(18)]  # while it is open
    qtbot.waitUntil(
        lambda: table.rowViewportPosition(17) + table.rowHeight(17) <= table.viewport().height()
    )


def _is_shown_whole(dialog: QWidget, widget: QWidget) -> bool:
    """Whether the user sees all of `widget`, not hidden by a part that scrolls."""
    return widget.visibleRegion().boundingRect().size() == widget.size() and dialog.rect().contains(
        QRect(widget.mapTo(dialog, widget.rect().topLeft()), widget.size())
    )


def test_a_dialog_longer_than_the_screen_scrolls_its_fields_and_keeps_its_buttons(
    qtbot: QtBot,
) -> None:
    view = LongDialogMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.show()
    view.settings.open()
    dialog = _widget(view.settings)
    assert isinstance(dialog, QFormDialog)
    assert dialog.height() < dialog.screen().availableGeometry().height()
    assert _is_shown_whole(dialog, dialog.ok_button)
    fields = dialog.findChildren(QLineEdit)
    assert len(fields) == 50
    area = next(area for area in dialog.findChildren(QScrollArea) if area.isAncestorOf(fields[0]))
    qtbot.waitUntil(lambda: area.verticalScrollBar().maximum() > 0)  # laid out
    assert not _is_shown_whole(dialog, fields[-1])

    fields[0].setFocus()
    for field in fields[1:]:
        qtbot.keyClick(dialog.focusWidget(), Qt.Key.Key_Tab)
        assert dialog.focusWidget() is field  # no stop at the part that scrolls
        assert _is_shown_whole(dialog, field)
    assert _is_shown_whole(dialog, dialog.ok_button)
    qtbot.keyClick(fields[-1], Qt.Key.Key_Tab)
    for _ in range(2):  # Cancel and OK, then the first field again, out of sight until now
        qtbot.keyClick(dialog.focusWidget(), Qt.Key.Key_Tab)
    assert dialog.focusWidget() is fields[0]
    assert _is_shown_whole(dialog, fields[0])

    fields[-1].setFocus()
    view.settings.reject()
    view.settings.open()
    assert _is_shown_whole(dialog, dialog.text)  # from its start at each opening


def test_a_long_message_of_a_dialog_s_checks_scrolls_above_its_buttons(qtbot: QtBot) -> None:
    view = _SizedDialogMainView()
    dialog = _open_files(qtbot, view)
    logs = _widget(view.files.log_view)
    area = next(area for area in dialog.findChildren(QScrollArea) if area.isAncestorOf(logs))
    assert not area.isVisible()

    view.files.show_message("plate.med is used.")
    qtbot.waitUntil(lambda: _is_shown_whole(dialog, logs))
    assert area.focusPolicy() == Qt.FocusPolicy.NoFocus

    view.files.show_message("plate.med is used.\n" * 100)
    qtbot.waitUntil(lambda: area.verticalScrollBar().maximum() > 0)
    assert dialog.height() == 420
    assert area.height() < 210  # the rest is the view's, to correct it
    assert _is_shown_whole(dialog, dialog.ok_button)
    dialog.cancel_button.setFocus()
    for _ in range(3):  # OK, the message and the area of the text, whatever their order
        if dialog.focusWidget() is not area:
            qtbot.keyClick(dialog.focusWidget(), Qt.Key.Key_Tab)
    assert dialog.focusWidget() is area
    qtbot.keyClick(area, Qt.Key.Key_PageDown)
    assert area.verticalScrollBar().value() > 0


@define_view
class _FilesForm(FormView):
    help: LabelView = child(LabelView, text="These files are no longer used by a study. " * 8)
    hidden: LabelView = child(LabelView, text="Nothing to remove", is_visible=False)
    name: FormInputView = child(FormInputView, label="Name")
    files: TableView = Factory(
        lambda: TableView(headers=["Name"], rows=[[f"{n}.med"] for n in range(500)])
    )


@define_view
class _FilesFormDialog(TypedFormDialogView[_FilesForm]):
    form: _FilesForm = child(_FilesForm)


@define_view
class _FilesFormMainView(MainView):
    files: _FilesFormDialog = child(_FilesFormDialog, title="Files")


def test_a_long_table_beside_a_text_that_wraps_scrolls_alone_in_a_form_dialog(
    qtbot: QtBot,
) -> None:
    """Qt's form layout asks for the height of all the rows: the dialog would draw each one."""
    view = _FilesFormMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.show()
    view.files.open()
    dialog = _widget(view.files)
    table = dialog.findChild(QTableView)
    assert isinstance(table, QTableView)

    assert _is_shown_whole(dialog, table)
    assert table.verticalScrollBar().maximum() > 0
    text = _widget(view.files.form.help)
    assert isinstance(text, QLabel)
    assert text.height() >= text.heightForWidth(text.width())
    buttons = dialog.findChild(QDialogButtonBox)
    assert isinstance(buttons, QDialogButtonBox)
    assert _is_shown_whole(dialog, buttons)

    view.files.form.help.text *= 20  # higher than the screen, while it is open
    qtbot.waitUntil(lambda: text.height() >= text.heightForWidth(text.width()) > dialog.height())
    assert _is_shown_whole(dialog, buttons)


@pytest.mark.parametrize("size", [None, (400, None)])
def test_a_dialog_s_content_stops_at_its_max_height_which_the_user_can_exceed(
    qtbot: QtBot, size: Optional[tuple[int, Optional[int]]]
) -> None:
    view = LongDialogMainView()
    view.settings.max_height = 300
    view.settings.qt = QtDialog(size=size)
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.show()
    view.settings.open()
    dialog = _widget(view.settings)
    assert isinstance(dialog, QFormDialog)
    assert dialog.height() == 300
    assert _is_shown_whole(dialog, dialog.ok_button)

    view.settings.text = "Set the fields. " * 50  # a longer content, while it is open
    QApplication.processEvents()
    assert dialog.height() == 300
    view.settings.max_height = 400
    assert dialog.height() == 400

    dialog.resize(500, 600)  # the user drags its border
    view.settings.max_height = 350
    view.settings.reject()
    view.settings.open()
    assert (dialog.width(), dialog.height()) == (500, 600)


def test_a_dialog_keeps_the_height_that_the_app_gives_it_over_its_max_height(
    qtbot: QtBot,
) -> None:
    view = _SizedDialogMainView()
    view.files.max_height = 300
    dialog = _open_files(qtbot, view)
    assert dialog.height() == 420


@define_view
class _FieldsAndFiles(VerticalView):
    fields: FiftyFields = child(FiftyFields)
    files: TableView = Factory(
        lambda: TableView(headers=["Name"], rows=[[f"{n}.med"] for n in range(500)])
    )


@define_view
class _FieldsAndFilesMainView(MainView):
    files: ContentDialogView[_FieldsAndFiles] = Factory(
        lambda: ContentDialogView(content=_FieldsAndFiles())
    )


@pytest.mark.parametrize("text", ["", "These files are no longer used by a study."])
def test_a_table_after_fields_that_fill_the_dialog_shows_more_than_its_least_rows(
    qtbot: QtBot, text: str
) -> None:
    view = _FieldsAndFilesMainView()
    view.files.text = text  # one that wraps: Qt then asks for heights in another way
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.show()
    view.files.open()
    table = _widget(view.files).findChild(QTableView)
    assert isinstance(table, QTableView)
    least = table.minimumSizeHint().height()
    screen = table.screen().availableGeometry().height()
    qtbot.waitUntil(lambda: table.height() > 2 * least)
    assert table.height() <= screen + least  # not its 500 rows, each of which would be drawn


@define_view
class _NotesMainView(MainView):
    notes: ContentDialogView[TextAreaView] = Factory(
        lambda: ContentDialogView(content=TextAreaView(text="a line\n" * 50))
    )


def test_tab_to_a_text_higher_than_its_dialog_shows_the_line_of_its_cursor(qtbot: QtBot) -> None:
    view = _NotesMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.show()
    view.notes.open()
    dialog = _widget(view.notes)
    assert isinstance(dialog, QFormDialog)
    text = dialog.findChild(QPlainTextEdit)
    assert isinstance(text, QPlainTextEdit)
    text.setMinimumHeight(400)  # no view asks for as much: a widget of an app's package can
    text.moveCursor(QTextCursor.MoveOperation.End)
    dialog.resize(300, 200)  # the user drags its border
    area = next(area for area in dialog.findChildren(QScrollArea) if area.isAncestorOf(text))
    qtbot.waitUntil(lambda: area.verticalScrollBar().maximum() > 0)

    dialog.cancel_button.setFocus()
    for _ in range(3):  # OK, then the text
        if dialog.focusWidget() is not text:
            qtbot.keyClick(dialog.focusWidget(), Qt.Key.Key_Tab)
    assert dialog.focusWidget() is text

    cursor = text.cursorRect()
    corner = text.viewport().mapTo(area.viewport(), cursor.topLeft())
    assert area.viewport().rect().contains(QRect(corner, cursor.size()))
