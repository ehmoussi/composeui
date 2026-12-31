"""A form that asks for a token, shared by the tests of `PasswordInputView`."""

from __future__ import annotations

from composeui.core.view import (
    FormInputView,
    FormPasswordInputView,
    FormView,
    MainView,
    child,
    define_view,
)


@define_view
class ServerForm(FormView):
    study: FormInputView = child(FormInputView, label="Study")
    token: FormPasswordInputView = child(FormPasswordInputView, label="Token")


@define_view
class ServerMainView(MainView):
    app_title = "Runs"
    extension = ".run"

    form: ServerForm = child(ServerForm)
