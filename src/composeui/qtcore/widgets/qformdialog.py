from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

from qtpy.QtCore import QEvent, QSize, Qt
from qtpy.QtCore import Signal as QtSignal
from qtpy.QtWidgets import QDialog, QDialogButtonBox, QPushButton, QVBoxLayout, QWidget
from typing_extensions import override

from composeui.qtcore.widgets.qdialogarea import QDialogArea
from composeui.qtcore.widgets.qplaintext import plain_label
from composeui.qtcore.widgets.qscreenroom import size_on_screen

if TYPE_CHECKING:
    from qtpy.QtGui import QCloseEvent, QResizeEvent, QScreen, QShowEvent


#: the least width of a dialog without OK and Cancel: what it holds may have none of its own, such
#: as a progress bar
_BLANK_WIDTH = 360
#: the most height of the checks' message, which would else push the buttons off the screen
_MOST_LOG_HEIGHT = 160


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
        #: the size that the app gives it, its height None for its content's, or None for both
        self._opening_size: Optional[tuple[int, Optional[int]]] = None
        #: the size that it last took with its content's height, until the user resizes it
        self._fitted_size: Optional[QSize] = None
        #: whether its next showing gives it its opening size: its parent, set by then, tells the
        #: screen
        self._is_size_due = True
        #: the most height that its content gives it, None for the screen's
        self._max_height: Optional[int] = None
        self._layout = QVBoxLayout(self)
        #: its text, then what it holds: they scroll, and its buttons stay shown
        self._area = QDialogArea()
        self._layout.addWidget(self._area)
        self.text = plain_label()
        self.text.setWordWrap(True)
        self._area.views.addWidget(self.text)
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
        """Show `form` below the text, scrolling with it."""
        self._area.views.addWidget(form)

    def set_log(self, log: QWidget) -> None:
        """Show `log`, the dialog's own checks, just above the buttons; a long one scrolls."""
        area = QDialogArea(_MOST_LOG_HEIGHT, follows=log)
        area.views.addWidget(log)
        self._layout.insertWidget(self._layout.indexOf(self.buttons), area)

    def add_button(self, button: QPushButton) -> None:
        """Show `button` among Cancel and OK, if any; clicking it answers nothing."""
        self.buttons.show()
        self.buttons.addButton(button, QDialogButtonBox.ButtonRole.ActionRole)

    def set_opening_size(self, size: Optional[tuple[int, Optional[int]]]) -> None:
        """Open at `size`, or at its content's with None; resize it now if it's shown.

        A height of None follows the content, until the user resizes the dialog.

        The same size again changes nothing, e.g. as the renderer refreshes every field: the user
        may have resized the dialog since.
        """
        if size == self._opening_size:
            return
        self._opening_size = size
        self._is_size_due = not self.isVisible()
        self._fitted_size = None
        if self.isVisible():
            self._take_size(self.screen())

    def set_max_height(self, max_height: Optional[int]) -> None:
        """Take the content's height up to `max_height`, unless the app or the user gave it one."""
        self._max_height = max_height
        if self._fitted_size is not None and self.isVisible():
            self._take_size(self.screen())

    def _take_size(self, screen: QScreen) -> None:
        """Resize it to its opening size within `screen`, or to its content's for a None."""
        width, height = self._opening_size or (None, None)
        if width is None:
            # as Qt opens a window: its lines without a wrap don't make it as wide as the screen
            width = min(self.sizeHint().width(), screen.availableGeometry().width() * 2 // 3)
        if height is None:
            self._fit_height(width, screen)
        else:
            self.resize(size_on_screen(self, (width, height), screen))

    def _fit_height(self, width: int, screen: QScreen, least_height: int = 0) -> None:
        """Resize it to `width`, and to its content's height at this width or `least_height`."""
        least = self.minimumSizeHint()
        width = max(size_on_screen(self, (width, 1), screen).width(), least.width())
        # without a text that wraps, such as around a table, the height is the same at each width
        height = (
            self._layout.totalHeightForWidth(width)
            if self._layout.hasHeightForWidth()
            else self.sizeHint().height()
        )
        if self._max_height is not None:
            height = min(height, self._max_height)
        height = max(height, least.height(), least_height)
        self._fitted_size = size_on_screen(self, (width, height), screen)
        self.resize(self._fitted_size)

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
        # a spontaneous one restores a minimized window, which keeps its size
        if not event.spontaneous() and (self._is_size_due or self._fitted_size is not None):
            self._is_size_due = False
            # on its parent's screen, where Qt moves it only later in its showing
            parent = self.parentWidget()
            screen = (self if parent is None else parent.window()).screen()
            self._take_size(screen)
        if self._takes_focus:
            self.setFocus()
        super().showEvent(event)

    @override
    def setVisible(self, visible: bool) -> None:
        if visible:
            # Qt tells nothing of what changed in the area while it was hidden
            self._area.updateGeometry()
            self._area.verticalScrollBar().setValue(0)
        super().setVisible(visible)

    @override
    def focusNextPrevChild(self, next: bool) -> bool:
        is_moved = super().focusNextPrevChild(next)
        # also from a button to a field: Qt's own area hears only of a move between its fields
        if is_moved and self._area.isAncestorOf(self.focusWidget()):
            self._area.show_field(self.focusWidget())
        return is_moved

    @override
    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        # Qt itself resizes it only to the least size of a longer content: else, it's the user
        if (
            self._fitted_size is not None
            and self.isVisible()
            and event.size() != self._fitted_size.expandedTo(self.minimumSize())
        ):
            self._fitted_size = None

    @override
    def event(self, event: QEvent) -> bool:
        is_handled = super().event(event)
        # what it holds changed, e.g. a check's message showed: Qt alone would squeeze a text that
        # wraps to make room. Never lower: the buttons would move at each change
        if (
            event.type() == QEvent.Type.LayoutRequest
            and self._fitted_size is not None
            and self.isVisible()
        ):
            self._fit_height(self.width(), self.screen(), least_height=self.height())
        return is_handled

    @override
    def closeEvent(self, event: QCloseEvent) -> None:
        event.ignore()  # closed by its view, once it hears the answer
        self.dismissed.emit()
