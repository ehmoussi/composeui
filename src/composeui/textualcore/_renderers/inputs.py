"""Textual text, number and date inputs."""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING, Any, cast

from textual.content import Content
from typing_extensions import Protocol, override

from composeui.core._views.base import finish_edit, is_unread, take_typed
from composeui.core._views.content import matches_text
from composeui.core._views.inputs import date_hint, parse_decimal
from composeui.core.renderer import ViewLike
from composeui.core.view import DateRangeInputMixin
from composeui.textualcore.textualrenderer import PIXELS_PER_ROW, TextualWidgetRenderer
from composeui.textualcore.widgets.composedateinput import ComposeDateInput
from composeui.textualcore.widgets.composeinput import ComposeInput
from composeui.textualcore.widgets.composepasswordinput import ComposePasswordInput
from composeui.textualcore.widgets.composerange import ComposeDateRangeInput
from composeui.textualcore.widgets.composetextarea import ComposeTextArea
from composeui.textualcore.widgets.composetexteditor import ComposeTextEditorBox

if TYPE_CHECKING:
    import datetime
    from collections.abc import Callable
    from pathlib import Path

    from composeui.core._views.inputs import Lexer
    from composeui.core.signal import Signal, SignalNoArgs
    from composeui.core.view import View


class InputViewLike(ViewLike, Protocol):
    placeholder: str
    text: str
    text_changed: Signal[str]
    text_edited: Signal[str]
    editing_finished: SignalNoArgs


class TextualInputRenderer(TextualWidgetRenderer[InputViewLike, ComposeInput]):
    _marks_invalid = True

    def __init__(self, view: InputViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "text": self._refresh_text,
                "placeholder": self._refresh_placeholder,
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = ComposeInput()
            self._rendered_object.value_changed.connect(self._update_text)
            self._rendered_object.value_submitted.connect(self._editing_finished)

    @staticmethod
    def _refresh_text(_view: InputViewLike, rendered_object: ComposeInput, value: str) -> None:
        rendered_object.set_value(value)

    @staticmethod
    def _refresh_placeholder(
        _view: InputViewLike, rendered_object: ComposeInput, value: str
    ) -> None:
        rendered_object.placeholder = value

    def _update_text(self, text: str) -> None:
        with self.taking_text():
            self._view.text = text
        self._view.text_changed.emit(self._view.text)
        self._view.text_edited.emit(self._view.text)

    def _editing_finished(self) -> None:
        finish_edit(self._view)
        self._view.editing_finished.emit()


class PasswordInputViewLike(InputViewLike, Protocol):
    show_text: str
    hide_text: str


class TextualPasswordInputRenderer(
    TextualWidgetRenderer[PasswordInputViewLike, ComposePasswordInput]
):
    _marks_invalid = True

    def __init__(self, view: PasswordInputViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "text": self._refresh_text,
                "placeholder": self._refresh_placeholder,
                "show_text": self._refresh_show_text,
                "hide_text": self._refresh_hide_text,
                # only a page of the web hides what the app holds
                "entered_text": lambda _view, _rendered_object, _value: None,
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = ComposePasswordInput()
            # the log of the signals hides what this one carries too, as the view asks
            self._rendered_object.input.value_changed.set_view(cast("View", self._view))
            self._rendered_object.input.value_changed.connect(self._update_text)
            self._rendered_object.input.value_submitted.connect(self._editing_finished)

    @staticmethod
    def _refresh_text(
        _view: PasswordInputViewLike, rendered_object: ComposePasswordInput, value: str
    ) -> None:
        rendered_object.set_text(value)

    @staticmethod
    def _refresh_placeholder(
        _view: PasswordInputViewLike, rendered_object: ComposePasswordInput, value: str
    ) -> None:
        rendered_object.input.placeholder = value

    @staticmethod
    def _refresh_show_text(
        view: PasswordInputViewLike, rendered_object: ComposePasswordInput, value: str
    ) -> None:
        rendered_object.set_button_texts(value, view.hide_text)

    @staticmethod
    def _refresh_hide_text(
        view: PasswordInputViewLike, rendered_object: ComposePasswordInput, value: str
    ) -> None:
        rendered_object.set_button_texts(view.show_text, value)

    def _update_text(self, text: str) -> None:
        with self.taking_text():
            self._view.text = text
        self._view.text_changed.emit(self._view.text)
        self._view.text_edited.emit(self._view.text)

    def _editing_finished(self) -> None:
        finish_edit(self._view)
        self._view.editing_finished.emit()


class TextualTextAreaRenderer(TextualWidgetRenderer[InputViewLike, ComposeTextArea]):
    _marks_invalid = True

    def __init__(self, view: InputViewLike) -> None:
        super().__init__(view)
        self._is_edited = False
        self._refresh_dispatcher.update(
            {
                "text": self._refresh_text,
                "placeholder": self._refresh_placeholder,
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = ComposeTextArea()
            self._rendered_object.value_changed.connect(self._update_text)
            self._rendered_object.value_submitted.connect(self._editing_finished)

    @staticmethod
    def _refresh_text(_view: InputViewLike, rendered_object: ComposeTextArea, value: str) -> None:
        rendered_object.set_text(value)

    @staticmethod
    def _refresh_placeholder(
        _view: InputViewLike, rendered_object: ComposeTextArea, value: str
    ) -> None:
        rendered_object.placeholder = value

    def _update_text(self, text: str) -> None:
        self._is_edited = True
        with self.taking_text():
            self._view.text = text
        self._view.text_changed.emit(self._view.text)
        self._view.text_edited.emit(self._view.text)

    def _editing_finished(self) -> None:
        # as Qt and the browser, only after a change: leaving the area doesn't commit it
        if self._is_edited:
            self._is_edited = False
            finish_edit(self._view)
            self._view.editing_finished.emit()


class TextEditorViewLike(InputViewLike, Protocol):
    texts: dict[str, str]
    export_filename: str
    language: str | Lexer | None
    is_read_only: bool
    height: int | None

    def export_text(self, path: Path) -> None: ...


class TextualTextEditorRenderer(TextualWidgetRenderer[TextEditorViewLike, ComposeTextEditorBox]):
    """The text in a `ComposeTextEditor`, under its search, Copy and Save controls."""

    def __init__(self, view: TextEditorViewLike) -> None:
        super().__init__(view)
        self._is_edited = False
        self._refresh_dispatcher.update(
            {
                "text": self._refresh_text,
                "placeholder": self._refresh_placeholder,
                "texts": self._refresh_texts,
                "export_filename": self._refresh_export_filename,
                "language": self._refresh_language,
                "is_read_only": self._refresh_read_only,
                "height": self._refresh_height,
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = ComposeTextEditorBox()
            editor = self._rendered_object.editor
            editor.value_changed.connect(self._update_text)
            editor.value_submitted.connect(self._editing_finished)
            editor.matches_changed.connect(self._show_matches)
            self._rendered_object.save_path_chosen.connect(self._view.export_text)

    @override
    def fill(self, minimum_height: int | None = None) -> None:
        assert self._rendered_object is not None
        self._rendered_object.set_text_height(None)
        super().fill(minimum_height)

    def _refresh_height(
        self, _view: TextEditorViewLike, rendered_object: ComposeTextEditorBox, value: int | None
    ) -> None:
        if self.fills or rendered_object.is_maximized:
            return  # enlarged, it takes its height once back (`_grow`)
        rows = None if value is None else max(1, round(value / PIXELS_PER_ROW))
        rendered_object.set_text_height(rows)

    @override
    def _grow(self, *, grows: bool) -> None:
        box = self._rendered_object
        assert box is not None
        if grows:
            box.set_text_height(None)
        else:
            self._refresh_height(self._view, box, self._view.height)

    @staticmethod
    def _refresh_text(
        _view: TextEditorViewLike, rendered_object: ComposeTextEditorBox, value: str
    ) -> None:
        rendered_object.editor.set_text(value)

    @staticmethod
    def _refresh_placeholder(
        _view: TextEditorViewLike, rendered_object: ComposeTextEditorBox, value: str
    ) -> None:
        rendered_object.editor.placeholder = value

    @staticmethod
    def _refresh_texts(
        _view: TextEditorViewLike, rendered_object: ComposeTextEditorBox, value: dict[str, str]
    ) -> None:
        rendered_object.copy.label = value.get("copy", "")
        rendered_object.save.label = f"{value.get('save', '')}…"
        rendered_object.set_search_text(value.get("search", ""))
        rendered_object.show_position(value.get("position", ""))

    @staticmethod
    def _refresh_export_filename(
        _view: TextEditorViewLike, rendered_object: ComposeTextEditorBox, value: str
    ) -> None:
        rendered_object.export_filename = value
        rendered_object.file_name.update(value)

    @staticmethod
    def _refresh_language(
        _view: TextEditorViewLike, rendered_object: ComposeTextEditorBox, value: str | Lexer | None
    ) -> None:
        rendered_object.editor.set_syntax(value)

    @staticmethod
    def _refresh_read_only(
        _view: TextEditorViewLike, rendered_object: ComposeTextEditorBox, value: bool
    ) -> None:
        rendered_object.editor.set_read_only(is_read_only=value)

    def _update_text(self, text: str) -> None:
        self._is_edited = True
        with self.taking_text():
            self._view.text = text
        self._view.text_changed.emit(self._view.text)
        self._view.text_edited.emit(self._view.text)

    def _editing_finished(self) -> None:
        # as Qt and the browser, only after a change: leaving the editor doesn't commit it
        if self._is_edited:
            self._is_edited = False
            finish_edit(self._view)
            self._view.editing_finished.emit()

    def _show_matches(self, current: int, count: int) -> None:
        """Show the search's count of matches: none without a search."""
        assert self._rendered_object is not None
        box = self._rendered_object
        box.matches.update(matches_text(self._view.texts, box.search.value, current, count))


class FloatInputViewLike(ViewLike, Protocol):
    placeholder: str
    value: float | None
    minimum: float | None
    maximum: float | None
    decimals: int | None
    unit: str
    text_changed: Signal[str]
    text_edited: Signal[str]
    editing_finished: SignalNoArgs

    def shown_text(self, value: float | None, decimals: int | None) -> str: ...


def _refresh_unit(_view: ViewLike, rendered_object: ComposeInput, value: str) -> None:
    rendered_object.set_unit(value)


def _take_number(
    renderer: TextualWidgetRenderer[Any, ComposeInput],
    view: FloatInputViewLike | IntInputViewLike,
    text: str,
    parse: Callable[[str], float],
) -> None:
    """Give `view` the number typed: none for an empty text, or one that `parse` can't read."""
    value: float | None = None
    is_number = True
    if text != "":
        try:
            value = parse(text)
        except ValueError:  # such as "-", maybe on the way to "-5"
            is_number = False
    with renderer.taking_text():
        take_typed(view, value, is_unread=not is_number)


class TextualFloatInputRenderer(TextualWidgetRenderer[FloatInputViewLike, ComposeInput]):
    _marks_invalid = True

    def __init__(self, view: FloatInputViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "value": self._refresh_value,
                "placeholder": self._refresh_placeholder,
                # the view checks them: a number out of range stays in the field
                "minimum": lambda _view, _rendered_object, _value: None,
                "maximum": lambda _view, _rendered_object, _value: None,
                # shown, not enforced: Textual has no equivalent of Qt's
                # `QDoubleValidator.setDecimals`
                "decimals": self._refresh_decimals,
                "unit": _refresh_unit,
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = ComposeInput()
            self._rendered_object.waits_for_return = True
            self._rendered_object.value_changed.connect(self._update_text)
            self._rendered_object.value_submitted.connect(self._editing_finished)

    @staticmethod
    def _refresh_value(
        view: FloatInputViewLike, rendered_object: ComposeInput, value: float | None
    ) -> None:
        rendered_object.set_value(view.shown_text(value, view.decimals))

    @staticmethod
    def _refresh_decimals(
        view: FloatInputViewLike, rendered_object: ComposeInput, value: int | None
    ) -> None:
        rendered_object.set_value(view.shown_text(view.value, value))

    @staticmethod
    def _refresh_placeholder(
        _view: FloatInputViewLike, rendered_object: ComposeInput, value: str
    ) -> None:
        rendered_object.placeholder = value

    def _update_text(self, text: str) -> None:
        _take_number(self, self._view, text, parse_decimal)
        self._view.text_changed.emit(text)
        self._view.text_edited.emit(text)

    def _editing_finished(self) -> None:
        field = self._rendered_object
        assert field is not None
        if "," in field.value and not is_unread(self._view):  # another text stays, refused
            field.set_value(field.value.replace(",", "."))
        finish_edit(self._view)
        self._view.editing_finished.emit()


class IntInputViewLike(ViewLike, Protocol):
    placeholder: str
    value: int | None
    minimum: int | None
    maximum: int | None
    unit: str
    text_changed: Signal[str]
    text_edited: Signal[str]
    editing_finished: SignalNoArgs


class TextualIntInputRenderer(TextualWidgetRenderer[IntInputViewLike, ComposeInput]):
    """An input taking only a whole number; Textual has no spin box.

    As on the float input, a number out of `minimum`/`maximum` stays: the view refuses it.
    """

    _marks_invalid = True

    def __init__(self, view: IntInputViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "value": self._refresh_value,
                "placeholder": self._refresh_placeholder,
                # the view checks them: a number out of range stays in the field
                "minimum": lambda _view, _rendered_object, _value: None,
                "maximum": lambda _view, _rendered_object, _value: None,
                "unit": _refresh_unit,
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            # `type="integer"` lets in only what can start an int: digits and a sign
            self._rendered_object = ComposeInput(type="integer")
            self._rendered_object.validators = []  # Textual's: the view checks the number
            self._rendered_object.value_changed.connect(self._update_text)
            self._rendered_object.value_submitted.connect(self._editing_finished)

    @staticmethod
    def _refresh_value(
        _view: IntInputViewLike, rendered_object: ComposeInput, value: int | None
    ) -> None:
        rendered_object.set_value(str(value) if value is not None else "")

    @staticmethod
    def _refresh_placeholder(
        _view: IntInputViewLike, rendered_object: ComposeInput, value: str
    ) -> None:
        rendered_object.placeholder = value

    def _update_text(self, text: str) -> None:
        _take_number(self, self._view, text, int)
        self._view.text_changed.emit(text)
        self._view.text_edited.emit(text)

    def _editing_finished(self) -> None:
        finish_edit(self._view)
        self._view.editing_finished.emit()


class DateInputViewLike(ViewLike, Protocol):
    placeholder: str
    value: datetime.date | None
    minimum: datetime.date | None
    maximum: datetime.date | None
    date_format: str
    month_names: list[str]
    day_names: list[str]
    pick_text: str
    text_changed: Signal[str]
    text_edited: Signal[str]
    editing_finished: SignalNoArgs
    value_changed: Signal[datetime.date | None]


class TextualDateInputRenderer(TextualWidgetRenderer[DateInputViewLike, ComposeDateInput]):
    """A field typing the date as the view's `date_format` says, beside a calendar button.

    Textual has no date picker: the calendar is a screen of its own, its months and days
    named as the view's `month_names` and `day_names`, so in the main view's language.
    """

    _marks_invalid = True

    def __init__(self, view: DateInputViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "value": self._refresh_value,
                "placeholder": self._refresh_placeholder,
                "minimum": self._refresh_minimum,
                "maximum": self._refresh_maximum,
                "date_format": self._refresh_date_format,
                "month_names": self._refresh_month_names,
                "day_names": self._refresh_day_names,
                "pick_text": self._refresh_pick_text,
                # its calendar's keys move by month, its title naming the month shown
                "previous_month_text": lambda _view, _rendered_object, _value: None,
                "next_month_text": lambda _view, _rendered_object, _value: None,
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = ComposeDateInput()
            self._rendered_object.unread_changed.connect(self._update_unread)
            self._rendered_object.date_edited.connect(self._update_value)
            self._rendered_object.edit_finished.connect(self._finish_date)
            self._rendered_object.input.value_changed.connect(self._update_text)
            # a picked date changes the text, but the user didn't type it
            self._rendered_object.text_picked.connect(self._view.text_changed.emit)
            self._rendered_object.input.value_submitted.connect(self._view.editing_finished.emit)

    @staticmethod
    def _refresh_value(
        _view: DateInputViewLike, rendered_object: ComposeDateInput, value: datetime.date | None
    ) -> None:
        rendered_object.set_date(value)

    @staticmethod
    def _refresh_placeholder(
        view: DateInputViewLike, rendered_object: ComposeDateInput, value: str
    ) -> None:
        rendered_object.input.placeholder = date_hint(value, view.date_format)

    @staticmethod
    def _refresh_minimum(
        _view: DateInputViewLike, rendered_object: ComposeDateInput, value: datetime.date | None
    ) -> None:
        rendered_object.minimum = value

    @staticmethod
    def _refresh_maximum(
        _view: DateInputViewLike, rendered_object: ComposeDateInput, value: datetime.date | None
    ) -> None:
        rendered_object.maximum = value

    @staticmethod
    def _refresh_date_format(
        view: DateInputViewLike, rendered_object: ComposeDateInput, value: str
    ) -> None:
        rendered_object.set_date_format(value)
        rendered_object.input.placeholder = date_hint(view.placeholder, value)

    @staticmethod
    def _refresh_month_names(
        _view: DateInputViewLike, rendered_object: ComposeDateInput, value: list[str]
    ) -> None:
        rendered_object.month_names = list(value)

    @staticmethod
    def _refresh_day_names(
        _view: DateInputViewLike, rendered_object: ComposeDateInput, value: list[str]
    ) -> None:
        rendered_object.day_names = list(value)

    @staticmethod
    def _refresh_pick_text(
        _view: DateInputViewLike, rendered_object: ComposeDateInput, value: str
    ) -> None:
        rendered_object.button.tooltip = Content(value)

    def _update_unread(self, is_unread: bool) -> None:
        with self.taking_text():
            take_typed(self._view, self._view.value, is_unread=is_unread)

    def _finish_date(self) -> None:
        finish_edit(self._view)

    def _update_value(self, value: datetime.date | None) -> None:
        before = self._view.value
        with self.taking_text():
            self._view.value = value
        if self._view.value != before:  # else the field's converter took it back
            self._view.value_changed.emit(self._view.value)

    def _update_text(self, text: str) -> None:
        self._view.text_changed.emit(text)
        self._view.text_edited.emit(text)


class DateRangeInputViewLike(ViewLike, Protocol):
    value: tuple[datetime.date | None, datetime.date | None]
    minimum: datetime.date | None
    maximum: datetime.date | None
    date_format: str
    month_names: list[str]
    day_names: list[str]
    start_text: str
    end_text: str
    pick_text: str
    value_changed: Signal[tuple[datetime.date | None, datetime.date | None]]


class TextualDateRangeInputRenderer(
    TextualWidgetRenderer[DateRangeInputViewLike, ComposeDateRangeInput]
):
    """Two date fields, the start and the end, each beside its calendar button."""

    _marks_invalid = True

    def __init__(self, view: DateRangeInputViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "value": self._refresh_value,
                "minimum": self._refresh_minimum,
                "maximum": self._refresh_maximum,
                "date_format": self._refresh_date_format,
                "month_names": self._refresh_month_names,
                "day_names": self._refresh_day_names,
                "start_text": self._refresh_start_text,
                "end_text": self._refresh_end_text,
                "pick_text": self._refresh_pick_text,
            }
        )
        # its calendar's keys move by month, its title naming the month shown
        self._refresh_dispatcher.update(
            dict.fromkeys(
                ("previous_month_text", "next_month_text"),
                lambda _view, _rendered_object, _value: None,
            )
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = ComposeDateRangeInput()
            for index, field in enumerate(self._rendered_object.fields):
                field.unread_changed.connect(partial(self._update_unread, index))
                field.edit_finished.connect(self._finish_date)
            self._rendered_object.end_edited.connect(self._update_end)

    @staticmethod
    def _refresh_value(
        _view: DateRangeInputViewLike,
        rendered_object: ComposeDateRangeInput,
        value: tuple[datetime.date | None, datetime.date | None],
    ) -> None:
        for field, date in zip(rendered_object.fields, value):
            field.set_date(date)

    @staticmethod
    def _refresh_minimum(
        _view: DateRangeInputViewLike,
        rendered_object: ComposeDateRangeInput,
        value: datetime.date | None,
    ) -> None:
        for field in rendered_object.fields:
            field.minimum = value

    @staticmethod
    def _refresh_maximum(
        _view: DateRangeInputViewLike,
        rendered_object: ComposeDateRangeInput,
        value: datetime.date | None,
    ) -> None:
        for field in rendered_object.fields:
            field.maximum = value

    @staticmethod
    def _refresh_date_format(
        view: DateRangeInputViewLike, rendered_object: ComposeDateRangeInput, value: str
    ) -> None:
        for field, text in zip(rendered_object.fields, (view.start_text, view.end_text)):
            field.set_date_format(value)
            field.input.placeholder = date_hint(text, value)

    @staticmethod
    def _refresh_month_names(
        _view: DateRangeInputViewLike, rendered_object: ComposeDateRangeInput, value: list[str]
    ) -> None:
        for field in rendered_object.fields:
            field.month_names = list(value)

    @staticmethod
    def _refresh_day_names(
        _view: DateRangeInputViewLike, rendered_object: ComposeDateRangeInput, value: list[str]
    ) -> None:
        for field in rendered_object.fields:
            field.day_names = list(value)

    @staticmethod
    def _refresh_start_text(
        view: DateRangeInputViewLike, rendered_object: ComposeDateRangeInput, value: str
    ) -> None:
        rendered_object.start.input.placeholder = date_hint(value, view.date_format)

    @staticmethod
    def _refresh_end_text(
        view: DateRangeInputViewLike, rendered_object: ComposeDateRangeInput, value: str
    ) -> None:
        rendered_object.end.input.placeholder = date_hint(value, view.date_format)

    @staticmethod
    def _refresh_pick_text(
        _view: DateRangeInputViewLike, rendered_object: ComposeDateRangeInput, value: str
    ) -> None:
        for field in rendered_object.fields:
            field.button.tooltip = Content(value)

    def _update_unread(self, index: int, is_unread: bool) -> None:
        with self.taking_text():
            take_typed(self._view, self._view.value, is_unread=is_unread, part=index)

    def _finish_date(self) -> None:
        finish_edit(self._view)

    def _update_end(self, index: int, date: datetime.date | None) -> None:
        view = self._view
        before = view.value
        # the field reports only a new date, so the range changes
        value = DateRangeInputMixin.with_end(view.value, index, date)
        other = 1 - index
        has_followed = value[other] != before[other]
        with self.taking_text():
            if has_followed:
                take_typed(view, value, part=other)  # it shows a date, whatever was typed there
            else:
                view.value = value
        # the other field, if it followed; not the one typed in, whose text the user writes
        if has_followed:
            fields = cast("ComposeDateRangeInput", self._rendered_object).fields
            fields[other].set_date(value[other])
        view.value_changed.emit(view.value)
