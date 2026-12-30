"""The forms, on Qt."""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from qtpy.QtCore import QCoreApplication, QPoint, Qt
from qtpy.QtGui import QTextDocument
from qtpy.QtWidgets import QLabel, QLineEdit, QPushButton, QToolTip, QWidget

from composeui.core.view import LogType
from composeui.qtcore.widgets.qformlabel import QFormLabel
from tests.contracts.qtdriver.base import QtBase, _drawn, _label, _widget
from tests.contracts.support import row_part

if TYPE_CHECKING:
    from composeui.core.view import View


class QtForms(QtBase):
    def form_texts(self, view: View) -> list[str]:
        form = _widget(view)
        QCoreApplication.processEvents()  # the layouts place what changed just now
        shown: list[tuple[int, int, str]] = []
        for widget in form.findChildren(QWidget):
            if not widget.isVisible():
                continue
            text = _text(widget)
            if text is not None:
                place = widget.mapTo(form, QPoint(0, widget.height() // 2))
                shown.append((place.y(), place.x(), text))
        # a label and its field are on one line, their middles a few pixels apart
        shown.sort()
        lines: list[list[tuple[int, int, str]]] = []
        for part in shown:
            if lines and part[0] - lines[-1][0][0] < _LINE_HEIGHT:
                lines[-1].append(part)
            else:
                lines.append([part])
        return [text for line in lines for _, text in sorted(part[1:] for part in line)]

    async def read_help(self, view: View) -> Optional[str]:
        label = _widget(row_part(view, "label"))
        assert isinstance(label, QFormLabel)
        if not label.help_button.isVisible():
            return None
        QToolTip.hideText()
        self._qtbot.waitUntil(lambda: not QToolTip.isVisible())
        self._qtbot.mouseClick(label.help_button, Qt.MouseButton.LeftButton)
        self._qtbot.waitUntil(QToolTip.isVisible)
        drawn = QTextDocument()
        drawn.setHtml(QToolTip.text())  # Qt draws a tooltip as HTML
        return str(drawn.toPlainText())

    def message_type(self, view: View) -> LogType:
        style = _label(row_part(view, "log")).styleSheet()
        if "red" in style:
            return LogType.ERROR
        return LogType.WARNING if "orange" in style else LogType.INFO


#: the pixels between two lines of a form, at least
_LINE_HEIGHT = 10


def _text(widget: QWidget) -> Optional[str]:
    """Read a widget; None for one without a text, or an empty box."""
    if isinstance(widget, QLabel):
        return str(widget.text())
    if isinstance(widget, QLineEdit):
        text = str(widget.text())
    elif isinstance(widget, QPushButton):
        text = _drawn(widget.text())
    else:
        return None
    return text + ("" if widget.isEnabled() else " (off)") if text else None
