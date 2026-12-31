"""A field that hides its text, and the button that shows it."""

from __future__ import annotations

from qtpy.QtCore import QEvent, QSize
from qtpy.QtGui import QPalette
from qtpy.QtWidgets import QHBoxLayout, QLineEdit, QToolButton, QWidget
from typing_extensions import override

from composeui.core._toolicons import HIDE_ICON, SHOW_ICON
from composeui.qtcore.widgets.qlineicon import line_icon
from composeui.qtcore.widgets.qplaintext import plain_tool_tip

_ICON_SIZE = 16


class QPasswordField(QWidget):
    """A line edit whose text shows as dots, then a button that shows it, and hides it again.

    While the text is hidden, Qt refuses to copy or cut it.
    """

    def __init__(self) -> None:
        super().__init__()
        self._show_text = ""
        self._hide_text = ""
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        self.line_edit = QLineEdit()
        self.line_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.setFocusProxy(self.line_edit)
        layout.addWidget(self.line_edit)
        self.button = QToolButton()
        self.button.setCheckable(True)
        self.button.setIconSize(QSize(_ICON_SIZE, _ICON_SIZE))
        self.button.toggled.connect(self._show_typed)
        layout.addWidget(self.button)
        self._show_button()

    def set_button_texts(self, show_text: str, hide_text: str) -> None:
        """Name the button by `show_text` while the text is hidden, else by `hide_text`."""
        self._show_text = show_text
        self._hide_text = hide_text
        self._show_button()

    def set_text(self, text: str) -> None:
        """Set the `text` that code gives, hidden: the user asked to see the one before it."""
        self.line_edit.setText(text)
        self.button.setChecked(False)

    @override
    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        # a theme's light or dark text
        if event.type() in {QEvent.Type.PaletteChange, QEvent.Type.StyleChange}:
            self._show_button()
        # its form's too: the user couldn't hide the text with a disabled button
        if event.type() == QEvent.Type.EnabledChange and not self.isEnabled():
            self.button.setChecked(False)

    def _show_typed(self, is_shown: bool) -> None:
        mode = QLineEdit.EchoMode.Normal if is_shown else QLineEdit.EchoMode.Password
        self.line_edit.setEchoMode(mode)
        self._show_button()

    def _show_button(self) -> None:
        is_shown = self.button.isChecked()
        text = self._hide_text if is_shown else self._show_text
        self.button.setToolTip(plain_tool_tip(text))
        self.button.setAccessibleName(text)
        color = self.palette().color(QPalette.ColorGroup.Active, QPalette.ColorRole.ButtonText)
        icon = HIDE_ICON if is_shown else SHOW_ICON
        self.button.setIcon(line_icon(icon, color, _ICON_SIZE, self.devicePixelRatioF()))
