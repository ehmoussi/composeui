"""Qt renderers for text, number and date fields."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any, TypeVar, cast

from qtpy.QtCore import QSignalBlocker
from qtpy.QtGui import QDoubleValidator
from qtpy.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QFileDialog,
    QLineEdit,
    QWidget,
)
from typing_extensions import Protocol, override

from composeui.core._views.base import finish_edit, take_typed
from composeui.core._views.inputs import date_hint, parse_decimal
from composeui.core.renderer import ViewLike
from composeui.core.view import DateRangeInputMixin
from composeui.qtcore.qtrenderer import QtWidgetRenderer
from composeui.qtcore.qtslot import connect_slot
from composeui.qtcore.widgets.qdatefield import QDateField, QDateRangeField
from composeui.qtcore.widgets.qdecimaledit import QDecimalEdit
from composeui.qtcore.widgets.qdecimalvalidator import QDecimalValidator
from composeui.qtcore.widgets.qpasswordfield import QPasswordField
from composeui.qtcore.widgets.qplaintext import plain_tool_tip
from composeui.qtcore.widgets.qtextarea import QTextArea
from composeui.qtcore.widgets.qtexteditor import QTextEditorBox
from composeui.qtcore.widgets.qunitlabel import QUnitLabel, QUnitSpinBox

if TYPE_CHECKING:
    import datetime

    from composeui.core._views.inputs import Lexer
    from composeui.core.signal import Signal, SignalNoArgs
    from composeui.qtcore.widgets.qenlarger import QEnlarger


class _InputViewLike(ViewLike, Protocol):
    placeholder: str
    text_changed: Signal[str]
    text_edited: Signal[str]
    editing_finished: SignalNoArgs


TInputView = TypeVar("TInputView", bound=_InputViewLike)
TInputWidget = TypeVar("TInputWidget", bound=QWidget)


class QtLineRenderer(QtWidgetRenderer[TInputView, TInputWidget]):
    """A field of one line, which reports the end of an edit once, only after an edit.

    Qt's `editingFinished` also comes at each Enter, as the user leaves a field whose text code
    set, and each time they leave a spin box.
    """

    def __init__(self, view: TInputView) -> None:
        super().__init__(view)
        self._is_edited = False  # by the user, since the last end of an edit

    def _mark_edited(self) -> None:
        self._is_edited = True

    def _finish_editing(self) -> None:
        if self._is_edited:
            self._is_edited = False
            finish_edit(self._view)
            self._view.editing_finished.call_callbacks()


class InputViewLike(_InputViewLike, Protocol):
    text: str


class _TextReports:
    """The reports of a field whose text is the view's: as the view holds it, once converted."""

    _view: Any

    def _report_changed(self) -> None:
        self._view.text_changed.call_callbacks(self._view.text)

    def _report_edited(self) -> None:
        self._view.text_edited.call_callbacks(self._view.text)


class QtInputRenderer(_TextReports, QtLineRenderer[InputViewLike, QLineEdit]):
    _invalid_style = "QLineEdit {{ border: 1px solid {error}; }}"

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
            self._rendered_object = QLineEdit()
            self._connect(
                self._rendered_object.textChanged,
                self._update_text,
                self._report_changed,
            )
            # Qt reports an edit before the change: the view has the text first
            self._connect(
                self._rendered_object.textEdited,
                self._mark_edited,
                self._update_text,
                self._report_edited,
            )
            self._connect(self._rendered_object.editingFinished, self._finish_editing)
            self.refresh()

    @staticmethod
    def _refresh_text(_view: InputViewLike, rendered_object: QLineEdit, value: str) -> None:
        rendered_object.setText(value)

    @staticmethod
    def _refresh_placeholder(_view: InputViewLike, rendered_object: QLineEdit, value: str) -> None:
        rendered_object.setPlaceholderText(value)

    def _update_text(self, text: str) -> None:
        with self.taking_text():
            self._view.text = text


class PasswordInputViewLike(InputViewLike, Protocol):
    show_text: str
    hide_text: str


class QtPasswordInputRenderer(_TextReports, QtLineRenderer[PasswordInputViewLike, QPasswordField]):
    _invalid_style = "QLineEdit {{ border: 1px solid {error}; }}"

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
            self._rendered_object = QPasswordField()
            line_edit = self._rendered_object.line_edit
            # not its `textChanged`: it also reports the text set by code
            self._connect(
                line_edit.textEdited,
                self._mark_edited,
                self._update_text,
                self._report_changed,
                self._report_edited,
            )
            self._connect(line_edit.editingFinished, self._finish_editing)
            self.refresh()

    @staticmethod
    def _refresh_text(
        _view: PasswordInputViewLike, rendered_object: QPasswordField, value: str
    ) -> None:
        rendered_object.set_text(value)

    @staticmethod
    def _refresh_placeholder(
        _view: PasswordInputViewLike, rendered_object: QPasswordField, value: str
    ) -> None:
        rendered_object.line_edit.setPlaceholderText(value)

    @staticmethod
    def _refresh_show_text(
        view: PasswordInputViewLike, rendered_object: QPasswordField, value: str
    ) -> None:
        rendered_object.set_button_texts(value, view.hide_text)

    @staticmethod
    def _refresh_hide_text(
        view: PasswordInputViewLike, rendered_object: QPasswordField, value: str
    ) -> None:
        rendered_object.set_button_texts(view.show_text, value)

    def _update_text(self, text: str) -> None:
        with self.taking_text():
            self._view.text = text


class QtTextAreaRenderer(_TextReports, QtWidgetRenderer[InputViewLike, QTextArea]):
    _invalid_style = "QPlainTextEdit {{ border: 1px solid {error}; }}"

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
            self._rendered_object = QTextArea()
            self._connect(
                self._rendered_object.text_changed,
                self._update_text,
                self._report_changed,
                self._report_edited,
            )
            self._connect(
                self._rendered_object.editing_finished,
                self._finish_text,
                self._view.editing_finished.call_callbacks,
            )
            # the text only changes without signals from the view: each change is an edit
            self.refresh()

    @staticmethod
    def _refresh_text(_view: InputViewLike, rendered_object: QTextArea, value: str) -> None:
        if value != rendered_object.toPlainText():  # the same text keeps the caret
            rendered_object.setPlainText(value)

    @staticmethod
    def _refresh_placeholder(_view: InputViewLike, rendered_object: QTextArea, value: str) -> None:
        rendered_object.setPlaceholderText(value)

    def _update_text(self, text: str) -> None:
        with self.taking_text():
            self._view.text = text

    def _finish_text(self) -> None:
        finish_edit(self._view)


class TextEditorViewLike(InputViewLike, Protocol):
    texts: dict[str, str]
    export_filename: str
    language: str | Lexer | None
    is_read_only: bool
    height: int | None

    def export_text(self, path: Path) -> None: ...


class QtTextEditorRenderer(_TextReports, QtWidgetRenderer[TextEditorViewLike, QTextEditorBox]):
    """The text in a `QTextEditorBox`: a `QTextEditor` under a search, Copy and Save.

    Its Save button asks where to save the text, in Qt's file dialog.
    """

    def __init__(self, view: TextEditorViewLike) -> None:
        super().__init__(view)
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
            self._rendered_object = QTextEditorBox()
            editor = self._rendered_object.text
            self._connect(
                editor.text_changed,
                self._update_text,
                self._report_changed,
                self._report_edited,
            )
            self._connect(
                editor.editing_finished,
                self._finish_text,
                self._view.editing_finished.call_callbacks,
            )
            self._connect(self._rendered_object.save.clicked, self._save)
            self._connect(self._rendered_object.copy.clicked, self._copy)
            connect_slot(editor.matches_changed, editor, self._show_matches)  # the code's text too
            self.refresh()

    @staticmethod
    def _refresh_text(
        _view: TextEditorViewLike, rendered_object: QTextEditorBox, value: str
    ) -> None:
        rendered_object.text.set_text(value)

    @staticmethod
    def _refresh_placeholder(
        _view: TextEditorViewLike, rendered_object: QTextEditorBox, value: str
    ) -> None:
        rendered_object.text.setPlaceholderText(value)

    @staticmethod
    def _refresh_texts(
        _view: TextEditorViewLike, rendered_object: QTextEditorBox, value: dict[str, str]
    ) -> None:
        rendered_object.set_texts(value)
        rendered_object.show_position(value.get("position", ""))

    @staticmethod
    def _refresh_export_filename(
        _view: TextEditorViewLike, rendered_object: QTextEditorBox, value: str
    ) -> None:
        rendered_object.name.setText(value)  # the dialog reads it as it opens

    @staticmethod
    def _refresh_language(
        _view: TextEditorViewLike, rendered_object: QTextEditorBox, value: str | Lexer | None
    ) -> None:
        rendered_object.text.set_language(value)

    @staticmethod
    def _refresh_read_only(
        _view: TextEditorViewLike, rendered_object: QTextEditorBox, value: bool
    ) -> None:
        rendered_object.text.set_read_only(is_read_only=value)

    @override
    def fill(self, minimum_height: int | None = None) -> None:
        super().fill(minimum_height)
        assert self._rendered_object is not None
        self._rendered_object.set_text_height(None)

    def _refresh_height(
        self, _view: TextEditorViewLike, rendered_object: QTextEditorBox, value: int | None
    ) -> None:
        is_enlarged = self._enlarger is not None and self._enlarger.is_enlarged
        rendered_object.set_text_height(None if self.fills or is_enlarged else value)

    @override
    def _grow(self, *, grows: bool) -> None:
        box = self._rendered_object
        assert box is not None
        box.set_text_height(None if grows or self.fills else self._view.height)

    @override
    def _place_enlarge_button(self, enlarger: QEnlarger) -> None:
        # beside Copy and Save, which it would cover over the corner
        assert self._rendered_object is not None
        enlarger.place_button(self._rendered_object.controls.addWidget)

    def _update_text(self, text: str) -> None:
        with self.taking_text():
            self._view.text = text

    def _finish_text(self) -> None:
        finish_edit(self._view)

    def _show_matches(self, current: int, count: int) -> None:
        assert self._rendered_object is not None
        self._rendered_object.show_matches(current, count, self._view.texts)

    def _copy(self) -> None:
        QApplication.clipboard().setText(self._view.text)

    def _save(self) -> None:
        """Ask where to save the text, and save it there."""
        assert self._rendered_object is not None
        path, _chosen = QFileDialog.getSaveFileName(
            self._rendered_object, self._view.texts.get("save", ""), self._view.export_filename
        )
        if path != "":
            self._view.export_text(Path(path))


class FloatInputViewLike(_InputViewLike, Protocol):
    value: float | None
    minimum: float | None
    maximum: float | None
    decimals: int | None
    unit: str

    def shown_text(self, value: float | None, decimals: int | None) -> str: ...


class QtFloatInputRenderer(QtLineRenderer[FloatInputViewLike, QDecimalEdit]):
    _invalid_style = "QLineEdit {{ border: 1px solid {error}; }}"

    def __init__(self, view: FloatInputViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "value": self._refresh_value,
                "placeholder": self._refresh_placeholder,
                # the view checks them: a number out of range stays in the field
                "minimum": lambda _view, _rendered_object, _value: None,
                "maximum": lambda _view, _rendered_object, _value: None,
                "decimals": self._refresh_decimals,
                "unit": self._refresh_unit,
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = QDecimalEdit()
            validator = QDecimalValidator(self._rendered_object)
            self._connect(validator.rejected, self._finish_editing)
            self._rendered_object.setValidator(validator)
            self._connect(
                self._rendered_object.textChanged,
                self._update_text,
                self._view.text_changed.call_callbacks,
            )
            # Qt reports an edit before the change: the view has the value first
            self._connect(
                self._rendered_object.textEdited,
                self._update_text,
                self._view.text_edited.call_callbacks,
            )
            self._connect(self._rendered_object.editingFinished, self._finish_editing)
            self._connect(self._rendered_object.left, self._finish_editing)
            self.refresh()

    @staticmethod
    def _refresh_value(
        view: FloatInputViewLike, rendered_object: QLineEdit, value: float | None
    ) -> None:
        rendered_object.setText(view.shown_text(value, view.decimals))

    @staticmethod
    def _refresh_placeholder(
        _view: FloatInputViewLike, rendered_object: QLineEdit, value: str
    ) -> None:
        rendered_object.setPlaceholderText(value)

    @staticmethod
    def _refresh_decimals(
        view: FloatInputViewLike, rendered_object: QLineEdit, value: int | None
    ) -> None:
        validator = rendered_object.validator()
        assert isinstance(validator, QDoubleValidator)
        validator.setDecimals(-1 if value is None else value)
        rendered_object.setText(view.shown_text(view.value, value))

    @staticmethod
    def _refresh_unit(_view: FloatInputViewLike, rendered_object: QLineEdit, value: str) -> None:
        _show_unit(rendered_object, value)
        rendered_object.setAccessibleDescription(value)  # the unit isn't in the text read out

    @override
    def refresh_attribute(self, attr_name: str, value: Any) -> None:
        super().refresh_attribute(attr_name, value)
        # Qt reports no end of the edit in a window that the user has left
        if attr_name in ("is_enabled", "is_visible"):
            self._finish_editing()

    def _update_text(self, text: str) -> None:
        assert self._rendered_object is not None
        if text != self._rendered_object.text():
            return  # a callback of `text_edited` set the value, which the field shows
        self._is_edited = True
        is_number = True
        value = None
        if text != "":
            try:
                value = parse_decimal(text)
            except ValueError:  # such as "1e", maybe on the way to "1e5"
                is_number = False
        with self.taking_text():
            take_typed(self._view, value, is_unread=not is_number)

    @override
    def _finish_editing(self) -> None:
        """Report the end of an edit, a number typed with a comma then shown with a point.

        Not as the user goes to another window: they come back to the text as they left it.
        """
        field = self._rendered_object
        assert field is not None
        if field.is_away or not self._is_edited:
            return
        if field.is_menu_opening and not field.hasAcceptableInput():
            return  # the user comes back to a number half typed
        if "," in field.text():
            caret = field.cursorPosition()
            with QSignalBlocker(field):  # not the user's text
                field.setText(field.text().replace(",", "."))
                field.setCursorPosition(caret)
        super()._finish_editing()


def _show_unit(field: QLineEdit, unit: str) -> None:
    """Show `unit` in a number's `field`, or none for "".

    The unit's label is made with the first unit: a field without one has none.
    """
    label = field.findChild(QUnitLabel)
    if label is None:
        if unit == "":
            return
        label = QUnitLabel(field)
    label.set_unit(unit)


def _line_edit(rendered_object: QAbstractSpinBox) -> QLineEdit:
    """Get the field of a spin box or a date edit."""
    # `QAbstractSpinBox.lineEdit` is protected
    line_edit = rendered_object.findChild(QLineEdit)
    assert line_edit is not None
    return line_edit


class IntInputViewLike(_InputViewLike, Protocol):
    value: int | None
    minimum: int | None
    maximum: int | None
    unit: str


class QtIntInputRenderer(QtLineRenderer[IntInputViewLike, QUnitSpinBox]):
    """A spin box, whose arrows stay within `minimum` and `maximum`.

    A number typed out of them stays: the view refuses it. The box shows no number while the
    view's value is `None`: it is empty, or keeps a text that isn't a number, such as "-".
    """

    _invalid_style = ""  # drawn by the box: a style sheet's border takes its arrows away

    def __init__(self, view: IntInputViewLike) -> None:
        super().__init__(view)
        #: the last value that `text_changed` reported, or that code set
        self._reported_value: int | None = None
        self._refresh_dispatcher.update(
            {
                "value": self._refresh_value,
                "placeholder": self._refresh_placeholder,
                "minimum": self._refresh_minimum,
                "maximum": self._refresh_maximum,
                "unit": self._refresh_unit,
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = QUnitSpinBox()
            # not its `textChanged`: it comes before the value, and at each Enter
            self._connect(self._rendered_object.valueChanged, self._take_value)
            self._connect(self._rendered_object.editingFinished, self._finish_editing)
            line_edit = _line_edit(self._rendered_object)
            # Qt reports an edit before the spin box reads it: the view has the value first
            self._connect(
                line_edit.textEdited,
                self._mark_edited,
                self._update_edited,
                self._view.text_edited.call_callbacks,
                self._report_change,
            )
            self.refresh()

    def _refresh_value(
        self, _view: IntInputViewLike, rendered_object: QUnitSpinBox, value: int | None
    ) -> None:
        self._reported_value = value
        rendered_object.has_number = value is not None
        rendered_object.unread_text = ""
        if value is None:
            rendered_object.clear()
        else:
            rendered_object.setValue(value)

    @staticmethod
    def _refresh_placeholder(
        _view: IntInputViewLike, rendered_object: QUnitSpinBox, value: str
    ) -> None:
        _line_edit(rendered_object).setPlaceholderText(value)

    @staticmethod
    def _refresh_minimum(
        view: IntInputViewLike, rendered_object: QUnitSpinBox, value: int | None
    ) -> None:
        rendered_object.set_limits(value, view.maximum)

    @staticmethod
    def _refresh_maximum(
        view: IntInputViewLike, rendered_object: QUnitSpinBox, value: int | None
    ) -> None:
        rendered_object.set_limits(view.minimum, value)

    @staticmethod
    def _refresh_unit(_view: IntInputViewLike, rendered_object: QUnitSpinBox, value: str) -> None:
        # in its field, before its arrows; not its suffix, which Qt writes in its text
        _show_unit(_line_edit(rendered_object), value)
        # the spin box's, not its field's: a screen reader doesn't see that one
        rendered_object.setAccessibleDescription(value)

    @override
    def _mark_invalid(self, renderer_object: QUnitSpinBox, *, is_invalid: bool) -> None:
        renderer_object.set_invalid(is_invalid=is_invalid)

    def _take_value(self, value: int) -> None:
        """Give the view the spin box's new value, unless a callback replaced the text typed."""
        box = self._rendered_object
        assert box is not None
        text = box.cleanText()
        if text in ("", box.unread_text):
            return  # Qt reports its last number at Enter, also in a field without one
        if box.valueFromText(text) != value:
            # Qt read the text typed after a callback of it set the view's value, which is shown
            with QSignalBlocker(box):
                self._refresh_value(self._view, box, self._view.value)
            return
        # Qt also reports at Enter the number that the view gave it: not to convert again
        if value != self._view.value or not box.has_number:
            self._update_value(value)
        self._report_change(text)

    def _update_value(self, value: int) -> None:
        self._mark_edited()  # a step of its arrows is an edit too
        assert self._rendered_object is not None
        self._rendered_object.has_number = True
        self._rendered_object.unread_text = ""
        with self.taking_text():
            take_typed(self._view, value)

    def _report_change(self, text: str) -> None:
        """Report `text`, unless the view's value was already reported or set by code.

        So never for the same value that Qt reports at Enter.
        """
        if self._view.value != self._reported_value:
            self._reported_value = self._view.value
            self._view.text_changed.call_callbacks(text)

    @override
    def _finish_editing(self) -> None:
        box = self._rendered_object
        assert box is not None
        # a number that the view refused is read already: the end of the edit puts the view's back
        if self._is_edited and box.has_number and self._late_error is None:
            # a callback of the text typed took the focus: Qt had not read that text yet
            value = self._view.value
            if value is not None and value != box.value():
                with QSignalBlocker(box):
                    box.setValue(value)
            self._take_value(box.value())
        super()._finish_editing()

    @override
    def refresh_attribute(self, attr_name: str, value: Any) -> None:
        super().refresh_attribute(attr_name, value)
        # Qt reports no end of the edit in a window that the user has left
        if attr_name in ("is_enabled", "is_visible"):
            self._finish_editing()

    def _update_edited(self, _text: str) -> None:
        """Give the view the value edited, before the spin box does."""
        assert self._rendered_object is not None
        text = self._rendered_object.cleanText()
        try:
            # Qt writes this minus sign on a system in Swedish or Finnish, which `int` refuses
            value = int(text.replace("\N{MINUS SIGN}", "-"))
        except ValueError:  # emptied, or a "-", maybe on the way to "-5"
            self._rendered_object.has_number = False
            self._rendered_object.unread_text = text
            with self.taking_text():
                take_typed(self._view, None, is_unread=text != "")
            return
        self._update_value(value)


class DateInputViewLike(_InputViewLike, Protocol):
    value: datetime.date | None
    minimum: datetime.date | None
    maximum: datetime.date | None
    date_format: str
    pick_text: str
    value_changed: Signal[datetime.date | None]


class QtDateInputRenderer(QtLineRenderer[DateInputViewLike, QDateField]):
    """A field typing the date as the view's `date_format` says, beside a calendar button.

    Its calendar names the months and days in the system's language: Qt's own, as the
    web's in the browser's.
    """

    _invalid_style = "QLineEdit {{ border: 1px solid {error}; }}"

    def __init__(self, view: DateInputViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "value": self._refresh_value,
                "placeholder": self._refresh_placeholder,
                "minimum": self._refresh_minimum,
                "maximum": self._refresh_maximum,
                "date_format": self._refresh_date_format,
                "pick_text": self._refresh_pick_text,
                # Qt's calendar names them, in the system's language
                "month_names": lambda _view, _rendered_object, _value: None,
                "day_names": lambda _view, _rendered_object, _value: None,
                "previous_month_text": lambda _view, _rendered_object, _value: None,
                "next_month_text": lambda _view, _rendered_object, _value: None,
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = QDateField()
            # first, so the view's callbacks see the new date
            self._connect(self._rendered_object.unread_changed, self._update_unread)
            self._connect(self._rendered_object.date_edited, self._update_value)
            self._connect(self._rendered_object.edit_finished, self._finish_date)
            line_edit = self._rendered_object.line_edit
            self._connect(line_edit.editingFinished, self._finish_editing)
            # not the line edit's `textChanged`: it also reports the dates set by code
            self._connect(self._rendered_object.text_changed, self._report_changed)
            self._connect(line_edit.textEdited, self._mark_edited, self._report_edited)
            self.refresh()

    # not the text of a date that the view refused
    def _report_changed(self, text: str) -> None:
        if self._late_error is None:
            self._view.text_changed.call_callbacks(text)

    def _report_edited(self, text: str) -> None:
        if self._late_error is None:
            self._view.text_edited.call_callbacks(text)

    @staticmethod
    def _refresh_value(
        _view: DateInputViewLike, rendered_object: QDateField, value: datetime.date | None
    ) -> None:
        rendered_object.set_date(value)

    @staticmethod
    def _refresh_placeholder(
        view: DateInputViewLike, rendered_object: QDateField, value: str
    ) -> None:
        rendered_object.line_edit.setPlaceholderText(date_hint(value, view.date_format))

    # the new limit: the view still holds the old one as its renderer hears of the change
    @staticmethod
    def _refresh_minimum(
        view: DateInputViewLike, rendered_object: QDateField, value: datetime.date | None
    ) -> None:
        rendered_object.set_range(value, view.maximum)

    @staticmethod
    def _refresh_maximum(
        view: DateInputViewLike, rendered_object: QDateField, value: datetime.date | None
    ) -> None:
        rendered_object.set_range(view.minimum, value)

    @staticmethod
    def _refresh_date_format(
        view: DateInputViewLike, rendered_object: QDateField, value: str
    ) -> None:
        rendered_object.set_date_format(value)
        rendered_object.line_edit.setPlaceholderText(date_hint(view.placeholder, value))

    @staticmethod
    def _refresh_pick_text(
        _view: DateInputViewLike, rendered_object: QDateField, value: str
    ) -> None:
        rendered_object.button.setToolTip(plain_tool_tip(value))
        rendered_object.button.setAccessibleName(value)

    def _update_unread(self, is_unread: bool) -> None:
        with self.taking_text():
            take_typed(self._view, self._view.value, is_unread=is_unread)

    def _update_value(self, value: datetime.date | None) -> None:
        before = self._view.value
        with self.taking_text():
            self._view.value = value
        if self._view.value != before:  # else the field's converter took it back
            self._view.value_changed.emit(self._view.value)

    def _finish_date(self) -> None:
        finish_edit(self._view)


class DateRangeInputViewLike(ViewLike, Protocol):
    value: tuple[datetime.date | None, datetime.date | None]
    minimum: datetime.date | None
    maximum: datetime.date | None
    date_format: str
    start_text: str
    end_text: str
    pick_text: str
    value_changed: Signal[tuple[datetime.date | None, datetime.date | None]]


class QtDateRangeInputRenderer(QtWidgetRenderer[DateRangeInputViewLike, QDateRangeField]):
    """Two date fields, the start and the end, each beside its calendar button."""

    _invalid_style = "QLineEdit {{ border: 1px solid {error}; }}"

    def __init__(self, view: DateRangeInputViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "value": self._refresh_value,
                "minimum": self._refresh_minimum,
                "maximum": self._refresh_maximum,
                "date_format": self._refresh_date_format,
                "start_text": self._refresh_start_text,
                "end_text": self._refresh_end_text,
                "pick_text": self._refresh_pick_text,
            }
        )
        # Qt's calendar names them, in the system's language
        self._refresh_dispatcher.update(
            dict.fromkeys(
                ("month_names", "day_names", "previous_month_text", "next_month_text"),
                lambda _view, _rendered_object, _value: None,
            )
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = QDateRangeField()
            self._connect(self._rendered_object.unread_changed, self._update_unread)
            self._connect(self._rendered_object.edit_finished, self._finish_date)
            self._connect(self._rendered_object.end_edited, self._update_end)
            self.refresh()

    @staticmethod
    def _refresh_value(
        _view: DateRangeInputViewLike,
        rendered_object: QDateRangeField,
        value: tuple[datetime.date | None, datetime.date | None],
    ) -> None:
        for field, date in zip(rendered_object.fields, value):
            field.set_date(date)

    @staticmethod
    def _refresh_minimum(
        view: DateRangeInputViewLike, rendered_object: QDateRangeField, value: datetime.date | None
    ) -> None:
        for field in rendered_object.fields:
            field.set_range(value, view.maximum)

    @staticmethod
    def _refresh_maximum(
        view: DateRangeInputViewLike, rendered_object: QDateRangeField, value: datetime.date | None
    ) -> None:
        for field in rendered_object.fields:
            field.set_range(view.minimum, value)

    @staticmethod
    def _refresh_date_format(
        view: DateRangeInputViewLike, rendered_object: QDateRangeField, value: str
    ) -> None:
        texts = (view.start_text, view.end_text)
        for field, text in zip(rendered_object.fields, texts):
            field.set_date_format(value)
            field.line_edit.setPlaceholderText(date_hint(text, value))

    @staticmethod
    def _refresh_start_text(
        view: DateRangeInputViewLike, rendered_object: QDateRangeField, value: str
    ) -> None:
        rendered_object.start.line_edit.setPlaceholderText(date_hint(value, view.date_format))
        rendered_object.start.line_edit.setAccessibleName(value)

    @staticmethod
    def _refresh_end_text(
        view: DateRangeInputViewLike, rendered_object: QDateRangeField, value: str
    ) -> None:
        rendered_object.end.line_edit.setPlaceholderText(date_hint(value, view.date_format))
        rendered_object.end.line_edit.setAccessibleName(value)

    @staticmethod
    def _refresh_pick_text(
        _view: DateRangeInputViewLike, rendered_object: QDateRangeField, value: str
    ) -> None:
        for field in rendered_object.fields:
            field.button.setToolTip(plain_tool_tip(value))
            field.button.setAccessibleName(value)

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
            cast("QDateRangeField", self._rendered_object).fields[other].set_date(value[other])
        view.value_changed.emit(view.value)
