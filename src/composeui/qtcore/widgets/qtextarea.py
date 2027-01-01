from __future__ import annotations

from typing import TYPE_CHECKING, Any

from qtpy.QtCore import QSize, Signal, Slot
from qtpy.QtGui import QTextCursor, QTextDocument
from qtpy.QtWidgets import QPlainTextEdit, QSizePolicy
from typing_extensions import override

from composeui.core._userchanges import text_change

if TYPE_CHECKING:
    from qtpy.QtGui import QFocusEvent


def correct_text(editor: QPlainTextEdit, text: str, *, is_undone: bool) -> bool:
    """Show `text` in `editor`, as the app corrects what the user just changed.

    The caret stays at its place, and Ctrl+Z undoes the correction with the user's change.
    Return whether the text is the one before that change, with nothing left to undo: the next
    correction of the same change gets it as `is_undone`.
    """
    typed = editor.toPlainText()
    after = text.replace("\r\n", "\n").replace("\r", "\n")  # as Qt's own lines
    caret = text_change(typed, after, _index(typed, editor.textCursor().position())).caret
    document = editor.document()
    # The change goes, then comes back with its correction in one edit. With the correction as a
    # second edit, Ctrl+Z would undo it alone, and the app would correct the text again.
    if not is_undone:
        document.undo()
    before = editor.toPlainText()
    is_undone = after == before
    cursor = editor.textCursor()
    if is_undone:
        document.clearUndoRedoStacks(QTextDocument.Stacks.RedoStack)  # no Ctrl+Y to the change
    else:
        cursor.beginEditBlock()
        _replace(cursor, before, typed)  # first, as Ctrl+Z leaves the caret at the first change
        _replace(cursor, typed, after)
        if cursor.position() != _position(after, caret):
            # no change, but Ctrl+Y leaves the caret at the last one
            cursor.setPosition(_position(after, caret))
            cursor.insertText(" ")
            cursor.deletePreviousChar()
        cursor.endEditBlock()
    cursor.setPosition(_position(after, caret))
    editor.setTextCursor(cursor)
    return is_undone


def _replace(cursor: QTextCursor, before: str, after: str) -> None:
    """Change the text `before` of the cursor's document to `after`, only where they differ."""
    change = text_change(before, after, 0)
    cursor.setPosition(_position(before, change.start))
    cursor.setPosition(_position(before, change.end), QTextCursor.MoveMode.KeepAnchor)
    cursor.insertText(change.text)


def _position(text: str, index: int) -> int:
    """Get Qt's position of the character `index` of `text`: an emoji takes two."""
    return len(text[:index].encode("utf-16-le", "surrogatepass")) // 2


def _index(text: str, position: int) -> int:
    """Get the character of `text` at Qt's `position`."""
    units = text.encode("utf-16-le", "surrogatepass")[: 2 * position]
    return len(units.decode("utf-16-le", "surrogatepass"))


class QTextArea(QPlainTextEdit):
    """A field for several lines of plain text, with the signals of a `QLineEdit`."""

    # Emitted with the whole text whenever it changes
    text_changed = Signal(str)
    # Emitted when the field loses the focus after a change, as `QLineEdit.editingFinished`
    editing_finished = Signal()

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        # in a form, Tab goes to the next field rather than into the text
        self.setTabChangesFocus(True)
        # four lines, as on the other backends, rather than all the height left in a form
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._is_changed = False
        #: the app hears of the user's change: a text that it sets now corrects that change
        self._is_reporting = False
        #: it took that change back: no edit is left to undo with its next correction
        self._is_undone = False
        self.textChanged.connect(self._emit_text_changed)

    @override
    def sizeHint(self) -> QSize:
        margins = self.contentsMargins()
        height = 4 * self.fontMetrics().lineSpacing() + 2 * self.document().documentMargin()
        return QSize(super().sizeHint().width(), round(height) + margins.top() + margins.bottom())

    @override
    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        if self._is_changed:
            self._is_changed = False
            self.editing_finished.emit()

    @Slot()
    def _emit_text_changed(self) -> None:
        self._is_changed = True
        self._is_reporting, self._is_undone = True, False
        try:
            self.text_changed.emit(self.toPlainText())
        finally:
            self._is_reporting = False

    def set_text(self, text: str) -> None:
        """Show `text` instead, from its start, or as a correction of what the user types."""
        if text == self.toPlainText():  # the same text keeps the caret
            return
        if self._is_reporting:
            self._is_undone = correct_text(self, text, is_undone=self._is_undone)
        else:
            self.setPlainText(text)
