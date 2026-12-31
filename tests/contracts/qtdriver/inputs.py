"""The text, number, date and path fields, on Qt."""

from __future__ import annotations

from typing import TYPE_CHECKING

from qtpy.QtCore import Qt
from qtpy.QtGui import QColor
from qtpy.QtWidgets import (
    QLineEdit,
    QPlainTextEdit,
    QWidget,
)

from composeui.qtcore.widgets.qconsole import QSearchField
from composeui.qtcore.widgets.qdatefield import QDateField, QDateRangeField
from composeui.qtcore.widgets.qtexteditor import QTextEditor
from tests.contracts.qtdriver.base import QtBase, _widget

if TYPE_CHECKING:
    from composeui.core.view import View


class QtInputs(QtBase):
    async def type(self, view: View, text: str, *, part: int = 0) -> None:
        box = self._focus(_text_boxes(view)[part])
        box.selectAll()
        if text == "":
            self._qtbot.keyClick(box, Qt.Key.Key_Backspace)
        for index, line in enumerate(text.split("\n")):
            if index > 0:
                self._qtbot.keyClick(box, Qt.Key.Key_Return)
            self._qtbot.keyClicks(box, line)

    async def visit(self, view: View) -> None:
        self._focus(_text_boxes(view)[0])

    async def enter(self, view: View) -> None:
        self._qtbot.keyClick(_text_boxes(view)[0], Qt.Key.Key_Return)

    async def leave(self, view: View) -> None:
        box = next(box for box in _text_boxes(view) if box.hasFocus())
        # a text area's Tab too goes to the next field; a text editor's indents, Escape leaves
        # a read-only one's Tab leaves, as it types nothing
        is_indenting = isinstance(box, QTextEditor) and not box.isReadOnly()
        key = Qt.Key.Key_Escape if is_indenting else Qt.Key.Key_Tab
        self._qtbot.keyClick(box, key)
        assert not box.hasFocus()

    def shown_text(self, view: View, *, part: int = 0) -> str:
        box = _text_boxes(view)[part]
        return box.toPlainText() if isinstance(box, QPlainTextEdit) else box.text()

    def hides_text(self, view: View) -> bool:
        (box,) = _text_boxes(view)
        assert isinstance(box, QLineEdit)
        return box.echoMode() == QLineEdit.EchoMode.Password

    def edits(self, text: str) -> list[str]:
        return [text[:end] for end in range(1, len(text) + 1)]  # a report per key

    def is_invalid(self, view: View) -> bool:
        widget = _widget(view)
        if isinstance(widget, (QDateField, QDateRangeField)):
            # the border of its text field, which a style can draw lower than the button beside it
            text_field = widget.findChild(QLineEdit)
            assert text_field is not None
            widget = text_field
        color = QColor("red").rgb()
        widget.repaint()
        image = widget.grab().toImage()
        return bool(image.pixelColor(image.width() // 3, 0).rgb() == color)


def _text_boxes(view: View) -> list[QLineEdit | QPlainTextEdit]:
    """Find the boxes that the user types in, in order.

    The field, or its own: a spin box's, a date's, a date range's two; not a search's.
    """
    boxes = _boxes_in(_widget(view))
    assert boxes
    return boxes


def _boxes_in(widget: QWidget) -> list[QLineEdit | QPlainTextEdit]:
    if isinstance(widget, QSearchField):
        return []
    if isinstance(widget, (QLineEdit, QPlainTextEdit)):
        return [widget]
    children = widget.findChildren(QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly)
    # not a popup's, such as a calendar's year
    return [box for child in children if not child.isWindow() for box in _boxes_in(child)]
