"""Qt message and content dialog renderers."""

from __future__ import annotations

import sys
from typing import ClassVar, Optional, TypeVar

from qtpy.QtCore import Qt
from qtpy.QtWidgets import QAbstractButton, QMessageBox, QPushButton
from typing_extensions import override

from composeui.core.backend import HoldingDialogView
from composeui.core.view import (
    BlankDialogView,
    DialogKind,
    DialogView,
    OkCancelDialogView,
    QtDialog,
)
from composeui.qtcore._renderers.forms import _widget_of
from composeui.qtcore.qtrenderer import QtWidgetRenderer
from composeui.qtcore.qtslot import connect_slot
from composeui.qtcore.theme import set_danger_style
from composeui.qtcore.widgets.qformdialog import QFormDialog
from composeui.qtcore.widgets.qplaintext import plain_title
from composeui.qtcore.widgets.qwindowrelease import release_when_hidden

HoldingT = TypeVar("HoldingT", bound=HoldingDialogView)

#: macOS shows no title on a message box (Apple's guidelines): its bold text is the title there,
#: and its informative text the message
_TITLE_AS_TEXT = sys.platform == "darwin"


def _show_dialog_text(box: QMessageBox, title: str, text: str) -> None:
    """Show a dialog's title and text, the title as the bold text where it has no title."""
    title_as_text = _TITLE_AS_TEXT and title != ""
    box.setWindowTitle(title)  # macOS ignores it
    box.setText(title if title_as_text else text)
    box.setInformativeText(text if title_as_text else "")


class QtDialogRenderer(QtWidgetRenderer[DialogView, QMessageBox]):
    """A modal message box, shown without blocking: its answer reaches the view later."""

    def __init__(self, view: DialogView) -> None:
        super().__init__(view)
        self._accept_button: QPushButton | None = None
        self._reject_button: QPushButton | None = None
        #: a hidden button Escape clicks in a confirmation: it dismisses the dialog, which
        #: needn't be its rejection (`DialogView.dismiss`)
        self._escape_button: QPushButton | None = None
        #: the button that closed the box; None when it was closed from its window
        self._clicked: QAbstractButton | None = None
        self._refresh_dispatcher.update(
            {
                "is_visible": self._refresh_dialog_visible,
                "title": self._refresh_dialog_title,
                "text": self._refresh_dialog_text,
                "kind": self._refresh_kind,
                "accept_text": self._refresh_accept_text,
                "reject_text": self._refresh_reject_text,
                "is_destructive": self._refresh_is_destructive,
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            box = QMessageBox()
            box.setTextFormat(Qt.TextFormat.PlainText)
            box.setModal(True)
            release_when_hidden(box)
            self._accept_button = box.addButton("", QMessageBox.ButtonRole.AcceptRole)
            self._reject_button = box.addButton("", QMessageBox.ButtonRole.RejectRole)
            self._escape_button = box.addButton("", QMessageBox.ButtonRole.RejectRole)
            self._escape_button.hide()
            connect_slot(box.buttonClicked, box, self._set_clicked)
            connect_slot(box.finished, box, self._answer)
            self._rendered_object = box
            self.refresh()

    def _set_clicked(self, button: QAbstractButton) -> None:
        self._clicked = button

    def _answer(self, _result: int) -> None:
        if self._clicked is None or self._clicked is self._escape_button:
            self._view.dismiss()
        elif self._clicked is self._accept_button:
            self._view.accept()
        else:
            self._view.reject()

    def _refresh_dialog_visible(
        self, _view: DialogView, rendered_object: QMessageBox, value: bool
    ) -> None:
        if value:
            self._clicked = None
        rendered_object.setVisible(value)

    @staticmethod
    def _refresh_dialog_title(view: DialogView, rendered_object: QMessageBox, value: str) -> None:
        # the view's field still holds the previous value: it's set once the refresh is over
        _show_dialog_text(rendered_object, value, view.text)

    @staticmethod
    def _refresh_dialog_text(view: DialogView, rendered_object: QMessageBox, value: str) -> None:
        _show_dialog_text(rendered_object, view.title, value)

    def _refresh_kind(
        self, view: DialogView, rendered_object: QMessageBox, value: DialogKind
    ) -> None:
        assert self._accept_button is not None
        assert self._reject_button is not None
        assert self._escape_button is not None
        is_confirm = value is DialogKind.CONFIRM
        self._reject_button.setVisible(is_confirm)
        # Escape clicks it: the hidden reject button would otherwise answer a message
        rendered_object.setEscapeButton(self._escape_button if is_confirm else self._accept_button)
        self._show_safe_button(rendered_object, kind=value, is_destructive=view.is_destructive)

    def _refresh_is_destructive(
        self, view: DialogView, rendered_object: QMessageBox, value: bool
    ) -> None:
        self._show_safe_button(rendered_object, kind=view.kind, is_destructive=value)

    def _show_safe_button(
        self, box: QMessageBox, *, kind: DialogKind, is_destructive: bool
    ) -> None:
        assert self._accept_button is not None
        assert self._reject_button is not None
        # the default button takes Enter, and the focus as the box opens
        is_safe_first = is_destructive and kind is DialogKind.CONFIRM
        box.setDefaultButton(self._reject_button if is_safe_first else self._accept_button)
        # red like a `ButtonVariant.DANGER` button
        set_danger_style(self._accept_button, is_danger=is_safe_first)

    def _refresh_accept_text(
        self, _view: DialogView, _rendered_object: QMessageBox, value: str
    ) -> None:
        assert self._accept_button is not None
        self._accept_button.setText(plain_title(value))

    def _refresh_reject_text(
        self, _view: DialogView, _rendered_object: QMessageBox, value: str
    ) -> None:
        assert self._reject_button is not None
        self._reject_button.setText(plain_title(value))


class QtBlankDialogRenderer(QtWidgetRenderer[HoldingT, QFormDialog]):
    """A modal dialog holding a view above the buttons it declares, shown without blocking.

    Its view closes it: a click of a button, Escape or its window closed only reaches the view.
    """

    #: whether OK and Cancel answer it, around its own buttons
    _has_answers: ClassVar[bool] = False

    def __init__(self, view: HoldingT) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "title": self._refresh_dialog_title,
                "text": self._refresh_text,
                "has_failing_check": self._noop,  # each button follows it (`is_blocked`)
                "max_height": self._refresh_max_height,
                "qt": self._refresh_qt,
                # the other backends' only
                "textual": self._noop,
                "web": self._noop,
                # OK's and Cancel's
                "kind": self._noop,
                "accept_text": self._noop,
                "reject_text": self._noop,
                "is_destructive": self._noop,
            }
        )
        if isinstance(view, BlankDialogView):
            self._refresh_dispatcher["can_dismiss"] = self._noop  # its view decides, at each Escape

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            dialog = QFormDialog(has_answers=self._has_answers)
            release_when_hidden(dialog)
            content = _widget_of(self._view.content)
            assert content is not None
            dialog.set_form(content)
            log = _widget_of(self._view.log_view)
            assert log is not None
            dialog.set_log(log)
            for button in self._view.buttons:
                widget = _widget_of(button)
                assert isinstance(widget, QPushButton)  # this backend renders a dialog's buttons
                dialog.add_button(widget)
            if self._view._opens_by_itself:  # noqa: SLF001 (the view's own choice, for renderers)
                dialog.take_focus()
            dialog.dismissed.connect(self._view.dismiss)
            self._connect_answers(dialog)
            self._rendered_object = dialog
            self.refresh()

    def _connect_answers(self, dialog: QFormDialog) -> None:
        """Connect OK and Cancel, for a dialog that has them."""

    @staticmethod
    def _noop(_view: HoldingT, _dialog: QFormDialog, _value: object) -> None:
        pass

    @staticmethod
    def _refresh_dialog_title(_view: HoldingT, rendered_object: QFormDialog, value: str) -> None:
        rendered_object.setWindowTitle(value)

    @staticmethod
    def _refresh_max_height(
        _view: HoldingT, rendered_object: QFormDialog, value: Optional[int]
    ) -> None:
        rendered_object.set_max_height(value)

    @staticmethod
    def _refresh_qt(_view: HoldingT, rendered_object: QFormDialog, value: QtDialog) -> None:
        rendered_object.set_opening_size(value.size)

    @staticmethod
    def _refresh_text(_view: HoldingT, rendered_object: QFormDialog, value: str) -> None:
        rendered_object.text.setText(value)
        rendered_object.text.setVisible(value != "")


class QtFormDialogRenderer(QtBlankDialogRenderer[OkCancelDialogView]):
    """A modal dialog holding its form or other view, with OK and Cancel.

    OK is disabled while the view says so, e.g. while a check of the form fails. The view
    closes the dialog once it accepts the answer, so OK on a form refusing it leaves the
    dialog open.
    """

    _has_answers = True

    def __init__(self, view: OkCancelDialogView) -> None:
        super().__init__(view)
        # OK stays the default button: a form or a message ignores `is_destructive`
        self._refresh_dispatcher.update(
            {
                "kind": self._refresh_kind,
                "accept_text": self._refresh_accept_text,
                "reject_text": self._refresh_reject_text,
                "is_accept_enabled": self._refresh_is_accept_enabled,
                "has_failing_check": self._refresh_has_failing_check,
            }
        )

    @override
    def _connect_answers(self, dialog: QFormDialog) -> None:
        dialog.answered_ok.connect(self._view.accept)
        dialog.answered_cancel.connect(self._view.reject)

    @staticmethod
    def _refresh_kind(
        _view: OkCancelDialogView, rendered_object: QFormDialog, value: DialogKind
    ) -> None:
        # Enter submits either: a form is confirmed or not, a message has OK alone
        rendered_object.cancel_button.setVisible(value is DialogKind.CONFIRM)

    @staticmethod
    def _refresh_accept_text(
        _view: OkCancelDialogView, rendered_object: QFormDialog, value: str
    ) -> None:
        rendered_object.ok_button.setText(plain_title(value))

    @staticmethod
    def _refresh_reject_text(
        _view: OkCancelDialogView, rendered_object: QFormDialog, value: str
    ) -> None:
        rendered_object.cancel_button.setText(plain_title(value))

    # each is told its own field's new value, not yet the view's
    @staticmethod
    def _refresh_is_accept_enabled(
        view: OkCancelDialogView, rendered_object: QFormDialog, value: bool
    ) -> None:
        rendered_object.ok_button.setEnabled(value and not view.has_failing_check)

    @staticmethod
    def _refresh_has_failing_check(
        view: OkCancelDialogView, rendered_object: QFormDialog, value: bool
    ) -> None:
        rendered_object.ok_button.setEnabled(view.is_accept_enabled and not value)
