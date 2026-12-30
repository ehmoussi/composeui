"""A search field that reports the text typed once the user pauses, as tables and trees use."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from qtpy.QtCore import QEvent, Qt, QTimer, Signal
from qtpy.QtGui import QAction
from qtpy.QtWidgets import QLineEdit, QStyle
from typing_extensions import override

from composeui.core.view import SEARCH_DELAY_MS
from composeui.qtcore.widgets.qplaintext import plain_title, plain_tool_tip

if TYPE_CHECKING:
    from qtpy.QtGui import QKeyEvent


class QSearchEdit(QLineEdit):
    """A search field, with a magnifier and a clear button.

    Escape empties it, as its clear button does, if it holds text; empty, it leaves Escape to
    its parents, e.g. a dialog closing. `search_edited` emits only for the user: it waits
    `SEARCH_DELAY_MS` after the last key, but emits at once on Enter or once the search is
    cleared.
    """

    search_edited = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.setClearButtonEnabled(True)
        icon = self.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogContentsView)
        self.addAction(icon, QLineEdit.ActionPosition.LeadingPosition)
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(SEARCH_DELAY_MS)
        self._search_timer.timeout.connect(self._emit_search)
        self.textEdited.connect(self._search_typed)
        self.returnPressed.connect(self._emit_search)

    def set_search(self, text: str) -> None:
        if self.text() != text:
            self._search_timer.stop()  # the app's search, not the user's typed before
            self.setText(text)

    def set_clear_text(self, text: str) -> None:
        """Name the clear button by `text`, as its tooltip too."""
        # Qt's own action, by its name: a version naming it otherwise leaves it unnamed
        action = self.findChild(QAction, "_q_qlineeditclearaction")
        if action is not None:  # pragma: no branch
            action.setText(plain_title(text))
            action.setToolTip(plain_tool_tip(text))

    def _search_typed(self, text: str) -> None:
        if text == "":
            self._emit_search()
        else:
            self._search_timer.start()

    def _emit_search(self) -> None:
        self._search_timer.stop()
        self.search_edited.emit(self.text())

    @override
    def event(self, event: QEvent) -> bool:
        # before the window's shortcuts, which would take Escape first
        if (
            event.type() == QEvent.Type.ShortcutOverride
            and cast("QKeyEvent", event).key() == Qt.Key.Key_Escape
            and self.text() != ""
        ):
            event.accept()
            return True
        return super().event(event)

    @override
    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape and self.text() != "":
            self.clear()
            self.textEdited.emit("")
            return
        super().keyPressEvent(event)
