"""Dialogs shared by the core and backend tests of dialogs.

A confirmation guards an edit; other dialogs have buttons too wide for one line.
"""

from __future__ import annotations

from attrs import Factory
from typing_extensions import override

from composeui.core.view import (
    ActionView,
    ContentDialogView,
    DialogButtonView,
    DialogKind,
    DialogView,
    LabelView,
    MainView,
    Menu,
    define_view,
)


@define_view
class EditMenu(Menu):
    clear: ActionView = Factory(ActionView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.title = "Edit"
        self.clear.text = "Clear"
        self.clear.shortcut = "Ctrl+l"


@define_view
class ClearDialog(DialogView):
    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.kind = DialogKind.CONFIRM
        self.title = "Clear the name"
        self.text = "The name will be lost."
        self.accept_text = "Clear"


@define_view
class DialogsMainView(MainView):
    app_title = "Dialogs"
    extension = ".dialogs"

    edit_menu: EditMenu = Factory(EditMenu)
    name: LabelView = Factory(LabelView)
    confirm_clear: ClearDialog = Factory(ClearDialog)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.name.text = "Ada"
        self.edit_menu.clear.triggered.connect(self.confirm_clear.open)
        self.confirm_clear.accepted.connect(self._clear)

    def _clear(self) -> None:
        self.name.text = ""


@define_view
class LeaveDialog(ContentDialogView[LabelView]):
    """Three answers with long texts: wider than a narrow window on one line."""

    content: LabelView = Factory(LabelView)
    save: DialogButtonView = Factory(DialogButtonView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.title = "Leave the study"
        self.content.text = "The settings changed."
        self.reject_text = "Stay in the study"
        self.save.text = "Save the settings and leave"
        self.accept_text = "Leave without saving the settings"


@define_view
class LongAnswersDialog(DialogView):
    """A confirmation whose two answers have long texts."""

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.kind = DialogKind.CONFIRM
        self.title = "Leave the study"
        self.text = "The settings changed."
        self.reject_text = "Stay in the study and keep editing"
        self.accept_text = "Leave without saving the settings"


@define_view
class LongButtonsMainView(MainView):
    leave: LeaveDialog = Factory(LeaveDialog)
    question: LongAnswersDialog = Factory(LongAnswersDialog)
