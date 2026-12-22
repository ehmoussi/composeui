"""A small form in a terminal, shared by the Textual tests."""

from __future__ import annotations

from typing_extensions import override

from composeui.core.view import (
    FormFloatInputView,
    FormInputView,
    FormRadioGroupView,
    GroupFormView,
    MainView,
    child,
    define_view,
)


@define_view
class NameRowView(FormInputView):
    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.label = "Name"
        self.placeholder = "e.g. widget-42"
        self.set_validator(self._check_name, self.text_edited)
        self.run_validator()

    def _check_name(self) -> str | None:
        return "A name is mandatory" if self.text == "" else None


@define_view
class SizeRowView(FormFloatInputView):
    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.label = "Size"
        self.minimum = 0
        self.value = 3.0


@define_view
class ShapeRowView(FormRadioGroupView[str]):
    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.label = "Shape"
        self.values = {"round": "ROUND", "square": "SQUARE", "hex": "HEXAGON"}


@define_view
class DemoFormView(GroupFormView):
    name: NameRowView = child(NameRowView)
    size: SizeRowView = child(SizeRowView)
    shape: ShapeRowView = child(ShapeRowView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.title = "Demo"


@define_view
class TextualDemoMainView(MainView):
    app_title = "Textual Demo"
    extension = ".demo"

    form: DemoFormView = child(DemoFormView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.form.shape.value_changed.connect(self._display_shape_status)

    def _display_shape_status(self, value: str | None) -> None:
        assert value is not None  # the user picks a radio button, never none
        self.status_bar.show_message(f"Shape changed: {value}")
