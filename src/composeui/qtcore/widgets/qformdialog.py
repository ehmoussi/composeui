from __future__ import annotations

from typing import TYPE_CHECKING, Any

from qtpy.QtCore import Qt
from qtpy.QtCore import Signal as QtSignal
from qtpy.QtWidgets import QDialog, QDialogButtonBox, QPushButton, QVBoxLayout, QWidget
from typing_extensions import override

from composeui.qtcore.widgets.qplaintext import plain_label

if TYPE_CHECKING:
    from qtpy.QtGui import QCloseEvent, QShowEvent


#: the least width of a dialog without OK and Cancel: what it holds may have none of its own, such
#: as a progress bar
_BLANK_WIDTH = 360


class QFormDialog(QDialog):
    """A modal dialog: its text, its form, its checks' message, then its buttons, OK and Cancel.

    Without `has_answers`, it has neither OK nor Cancel, only the buttons added to it.
    It reports the user's answer without closing (`answered_ok`, `answered_cancel`, and
    `dismissed` for Escape or its window closed): its view closes it, and stays open when
    its form refuses OK. A message hides Cancel, and Escape accepts it: its view decides.
    """

    answered_ok = QtSignal()
    answered_cancel = QtSignal()
    dismissed = QtSignal()

    def __init__(self, *args: Any, has_answers: bool = True, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.setModal(True)
        #: whether the dialog itself takes the focus as it opens, not one of its widgets
        self._takes_focus = False
        self._layout = QVBoxLayout(self)
        self.text = plain_label()
        self.text.setWordWrap(True)
        self._layout.addWidget(self.text)
        self.buttons = QDialogButtonBox()
        if has_answers:
            self.buttons.setStandardButtons(
                QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
            )
        else:
            self.setMinimumWidth(_BLANK_WIDTH)
            self.buttons.hide()  # shown with its first button
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.answered_cancel.emit)
        self._layout.addWidget(self.buttons)

    @property
    def ok_button(self) -> QPushButton:
        button = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        assert button is not None
        return button

    @property
    def cancel_button(self) -> QPushButton:
        button = self.buttons.button(QDialogButtonBox.StandardButton.Cancel)
        assert button is not None
        return button

    def set_form(self, form: QWidget) -> None:
        """Show `form` between the text and the buttons."""
        self._layout.insertWidget(1, form)

    def set_log(self, log: QWidget) -> None:
        """Show `log`, the dialog's own checks, just above the buttons."""
        self._layout.insertWidget(self._layout.indexOf(self.buttons), log)

    def add_button(self, button: QPushButton) -> None:
        """Show `button` among Cancel and OK, if any; clicking it answers nothing."""
        self.buttons.show()
        self.buttons.addButton(button, QDialogButtonBox.ButtonRole.ActionRole)

    def take_focus(self) -> None:
        """Take the focus at each opening: Enter and Space press a button only once it has it.

        For a dialog that opens by itself, while the user may be typing.
        """
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._takes_focus = True

    @override
    def accept(self) -> None:
        self.answered_ok.emit()

    @override
    def reject(self) -> None:
        self.dismissed.emit()  # Escape: no button

    @override
    def showEvent(self, event: QShowEvent) -> None:
        if self._takes_focus:
            self.setFocus()
        super().showEvent(event)

    @override
    def closeEvent(self, event: QCloseEvent) -> None:
        event.ignore()  # closed by its view, once it hears the answer
        self.dismissed.emit()
