"""The field of a decimal number."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from qtpy.QtCore import Qt, Signal, Slot
from qtpy.QtWidgets import QApplication, QLineEdit, QWidget
from typing_extensions import override

if TYPE_CHECKING:
    from qtpy.QtCore import SignalInstance
    from qtpy.QtGui import QFocusEvent, QHideEvent


class QDecimalEdit(QLineEdit):
    """A line edit that tells the user going to another field from their going to another window.

    Qt reports the end of the edit in both cases, and only once for the same text.
    """

    #: the user goes to another field, also after a stay in another window, or the field hides
    left: SignalInstance = cast("SignalInstance", Signal())

    def __init__(self) -> None:
        super().__init__()
        self._is_away = False  # the window lost the focus, which was in this field
        #: whether a menu takes the focus now, such as the menu bar's: it gives it back
        self.is_menu_opening = False

    @property
    def is_away(self) -> bool:
        """Whether the user is in another window, and comes back to this field."""
        return self._is_away and self.window().focusWidget() is self

    @override
    def focusOutEvent(self, event: QFocusEvent) -> None:
        if event.reason() == Qt.FocusReason.ActiveWindowFocusReason:
            self._is_away = True
            # another field can take the window's focus meanwhile, which Qt doesn't report here
            _application().focusChanged.connect(self._come_back)
        self.is_menu_opening = event.reason() == Qt.FocusReason.PopupFocusReason
        super().focusOutEvent(event)
        self.is_menu_opening = False
        if event.reason() not in (
            Qt.FocusReason.ActiveWindowFocusReason,
            Qt.FocusReason.PopupFocusReason,  # a menu's, which gives it back
        ):
            self.left.emit()

    @override
    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        if event.spontaneous():
            return  # the system hides the window, such as when the user minimizes it
        # a dialog that closes takes the focus away as another window does
        if self._is_away:
            self._stop_waiting()
        self.left.emit()

    def _stop_waiting(self) -> None:
        self._is_away = False
        _application().focusChanged.disconnect(self._come_back)

    @Slot(QWidget, QWidget)
    def _come_back(self, _old: QWidget | None, new: QWidget | None) -> None:
        if new is None or not self.isActiveWindow():
            return
        self._stop_waiting()
        if new is not self:
            self.left.emit()


def _application() -> QApplication:
    return cast("QApplication", QApplication.instance())
