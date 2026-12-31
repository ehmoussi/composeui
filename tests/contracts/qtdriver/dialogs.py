"""The dialogs, on Qt."""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING, Any, Optional, Union

from qtpy.QtCore import QCoreApplication, Qt
from qtpy.QtWidgets import QAbstractButton, QLabel, QMessageBox, QPushButton

from composeui.core.view import BlankDialogView
from composeui.qtcore.widgets.qformdialog import QFormDialog
from tests.contracts.qtdriver.actions import _is_red
from tests.contracts.qtdriver.base import QtBase, _drawn, _label, _widget

if TYPE_CHECKING:
    from composeui.core.view import DialogView, OkCancelDialogView, View


class QtDialogs(QtBase):
    def shown_dialog(self, view: DialogView) -> Optional[tuple[str, str]]:
        dialog = _dialog(view)
        if not dialog.isVisible():
            return None
        # a window of its own over the app's, not a widget laid out in it
        assert dialog.isWindow()
        assert dialog.isModal()
        parent = dialog.parentWidget()
        assert parent is not None
        assert parent.window() is self._window
        if isinstance(dialog, QFormDialog):
            return dialog.windowTitle(), _shown_text(dialog.text)
        # macOS shows no title on a message box: its bold text is the title there
        if sys.platform == "darwin" and dialog.informativeText():
            return dialog.text(), dialog.informativeText()
        return dialog.windowTitle(), dialog.text()

    def dialog_message(self, view: Union[BlankDialogView[Any], OkCancelDialogView]) -> str:
        log = _label(view.log_view)
        return _shown_text(log) if _dialog(view).isAncestorOf(log) else ""

    def dialog_buttons(self, view: View) -> list[str]:
        return [
            text
            + (" (danger)" if _is_red(button) else "")
            + ("" if button.isEnabled() else " (off)")
            for text, button in _answers(view).items()
        ]

    async def click_answer(self, view: View, text: str) -> None:
        self._qtbot.mouseClick(_answers(view)[text], Qt.MouseButton.LeftButton)
        QCoreApplication.processEvents()

    async def press_enter(self, view: DialogView) -> None:
        self._press_in(view, Qt.Key.Key_Return)

    async def press_escape(self, view: View) -> None:
        self._press_in(view, Qt.Key.Key_Escape)

    def _press_in(self, view: View, key: Qt.Key) -> None:
        dialog = _dialog(view)
        self._activate(dialog)
        window = dialog.windowHandle()
        assert window is not None
        self._qtbot.keyClick(window, key)  # Qt gives it to the widget with the focus, if any
        # macOS clicks the button of Escape with an animation, which ends later
        self._qtbot.waitUntil(
            lambda: not any(button.isDown() for button in dialog.findChildren(QAbstractButton))
        )


def _dialog(view: View) -> Union[QFormDialog, QMessageBox]:
    dialog = _widget(view)
    assert isinstance(dialog, (QFormDialog, QMessageBox))
    return dialog


def _answers(view: View) -> dict[str, QPushButton]:
    """Get the answering buttons shown, by their text."""
    dialog = _dialog(view)
    buttons: list[QPushButton] = (
        [dialog.cancel_button, dialog.ok_button]
        if isinstance(dialog, QFormDialog) and not isinstance(view, BlankDialogView)
        else list(dialog.findChildren(QPushButton))
    )
    return {_drawn(button.text()): button for button in buttons if button.isVisible()}


def _shown_text(label: QLabel) -> str:
    return label.text() if label.isVisible() else ""
