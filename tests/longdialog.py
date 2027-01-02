"""A dialog longer than any screen, whose fields scroll, shared by the backend tests."""

from __future__ import annotations

from composeui.core.view import (
    ContentDialogView,
    FormInputView,
    FormView,
    MainView,
    VerticalView,
    child,
    define_view,
)


@define_view
class TenFields(FormView):
    a: FormInputView = child(FormInputView, label="Length")
    b: FormInputView = child(FormInputView, label="Width")
    c: FormInputView = child(FormInputView, label="Height")
    d: FormInputView = child(FormInputView, label="Mass")
    e: FormInputView = child(FormInputView, label="Density")
    f: FormInputView = child(FormInputView, label="Pressure")
    g: FormInputView = child(FormInputView, label="Temperature")
    h: FormInputView = child(FormInputView, label="Flow")
    i: FormInputView = child(FormInputView, label="Speed")
    j: FormInputView = child(FormInputView, label="Time")


@define_view
class FiftyFields(VerticalView):
    """Fifty fields, one above the other."""

    first: TenFields = child(TenFields)
    second: TenFields = child(TenFields)
    third: TenFields = child(TenFields)
    fourth: TenFields = child(TenFields)
    fifth: TenFields = child(TenFields)


@define_view
class LongDialog(ContentDialogView[FiftyFields]):
    content: FiftyFields = child(FiftyFields)


@define_view
class LongDialogMainView(MainView):
    settings: LongDialog = child(LongDialog, title="Settings", text="Set the fields.")
