"""Tests of the Qt dialogs."""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from qtpy.QtCore import Qt
from qtpy.QtWidgets import (
    QApplication,
    QMessageBox,
    QWidget,
)

from composeui.core.registry import RendererType
from composeui.core.view import (
    DialogKind,
    ProgressDialogView,
)
from composeui.qtcore.widgets.qformdialog import QFormDialog
from composeui.qtcore.widgets.qwindowrelease import release_when_hidden
from tests.containeddialogs import HolderMainView, Machine
from tests.formdialog import PipeMainView as EditedPipeMainView

if TYPE_CHECKING:
    import pytest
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
