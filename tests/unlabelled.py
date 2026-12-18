"""A form row without a label, shared by the backend tests of forms."""

from __future__ import annotations

from attrs import Factory

from composeui.core.view import FormInputView, FormView, MainView, child, define_view


@define_view
class NoteForm(FormView):
    note: FormInputView = child(FormInputView, placeholder="A note")
    author: FormInputView = child(FormInputView, label="Author")


@define_view
class NoteMainView(MainView):
    app_title = "Note"
    extension = ".note"

    form: NoteForm = Factory(NoteForm)
