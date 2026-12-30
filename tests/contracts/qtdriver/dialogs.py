"""The dialogs, on Qt."""

from __future__ import annotations

from typing import TYPE_CHECKING

from qtpy.QtCore import Qt

from composeui.qtcore.widgets.qformdialog import QFormDialog
from tests.contracts.qtdriver.base import QtBase, _drawn, _widget

if TYPE_CHECKING:
    from composeui.core.view import View


class QtDialogs(QtBase):
    def dialog_buttons(self, view: View) -> list[str]:
        dialog = _widget(view)
        assert isinstance(dialog, QFormDialog)
        buttons = (dialog.cancel_button, dialog.ok_button)
        return [_drawn(button.text()) for button in buttons if button.isVisible()]

    async def press_escape(self, view: View) -> None:
        self._qtbot.keyClick(_widget(view), Qt.Key.Key_Escape)
