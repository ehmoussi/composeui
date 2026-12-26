"""The check of the text typed in a decimal number's field."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from qtpy.QtCore import QLocale, QObject, Signal
from qtpy.QtGui import QDoubleValidator, QValidator
from typing_extensions import override

from composeui.core._views.inputs import is_decimal

if TYPE_CHECKING:
    from qtpy.QtCore import SignalInstance


class QDecimalValidator(QDoubleValidator):
    """A validator that takes the numbers `parse_decimal` reads, whatever the system's language.

    Qt's own check follows that language: on a French system, it drops the point of "1.5",
    which leaves 15. A number out of the range is taken too, as on the other backends: the
    app's own check refuses it. A text that can only lead out of it is not, such as "-" with a
    minimum of 0.
    """

    #: the user leaves the field, or presses Enter, on a text that isn't a number
    rejected: SignalInstance = cast("SignalInstance", Signal())

    def __init__(self, parent: QObject) -> None:
        super().__init__(parent)
        self.setLocale(QLocale(QLocale.Language.C))

    @override
    def validate(self, text: str, position: int) -> tuple[QValidator.State, str, int]:
        if text == "":  # no value, which is a choice: leaving the field reports it
            return QValidator.State.Acceptable, text, position
        checked = cast(
            "tuple[QValidator.State, str, int]",
            super().validate(text.replace(",", "."), position),
        )
        state = checked[0]
        if state == QValidator.State.Intermediate and is_decimal(text):
            state = QValidator.State.Acceptable  # out of the range
        return state, text, position

    @override
    def fixup(self, text: str) -> str:
        # Qt asks for a better text as the user leaves the field; the field's owner, who
        # knows its value, shows it instead
        self.rejected.emit()
        return text
