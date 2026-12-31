"""The web renderers of fields: text, numbers, dates and date ranges."""

from __future__ import annotations

import datetime
import json
import secrets
from abc import abstractmethod
from contextlib import nullcontext, suppress
from typing import TYPE_CHECKING, Any, ClassVar, NamedTuple, TypeVar, cast

from markupsafe import Markup
from typing_extensions import Protocol, override

from composeui.core._views.base import abandon_edit, is_unread, take_typed
from composeui.core._views.controls import RANGE_DASH
from composeui.core._views.inputs import (
    MAX_HIGHLIGHT_SIZE,
    date_hint,
    highlight_lines,
    parse_decimal,
)
from composeui.core.renderer import GivenBackError, ViewLike
from composeui.core.view import DateRangeInputMixin, parse_date
from composeui.webcore.changes import _DIRTY
from composeui.webcore.markup import Html
from composeui.webcore.webrenderer import WebRenderer, _icon

if TYPE_CHECKING:
    from collections.abc import Mapping
    from contextlib import AbstractContextManager

    from composeui.core._views.inputs import Lexer
    from composeui.core.signal import Signal, SignalNoArgs


class TextFieldViewLike(ViewLike, Protocol):
    placeholder: str
    text_changed: Signal[str]
    text_edited: Signal[str]
    editing_finished: SignalNoArgs


TTextField = TypeVar("TTextField", bound=TextFieldViewLike)


class _WebTextFieldRenderer(WebRenderer[TTextField]):
    """A text field posting its edits as the user types (`input`) and once done (`change`)."""

    #: the `<input>`'s type
    _input_type: ClassVar[str] = "text"
    #: the browser must not refill the field on reload: the server's value wins
    _autocomplete: ClassVar[str] = "off"

    def __init__(self, view: TTextField) -> None:
        super().__init__(view)
        #: the text that the user typed, else None: the field shows the view's
        self._last_posted_text: str | None = None

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        return self._field_html(
            self._root_attributes(oob=oob) + self._row_attributes(), "input w-full"
        )

    def _field_html(self, attributes: Markup, classes: str) -> Markup:
        """Get the `<input>` the user types in, with `attributes` and `classes`."""
        # `hx-swap="none"`: the answer to a post doesn't replace the field typed in, which
        # would reset the caret. What the app changed arrives out of band, the field too when
        # the app set its text or changed a view around it. The page's script says when the
        # field posts its text (`data-typed-text`), and when it is left (`data-finished-text`,
        # see `page.js`).
        disabled = "" if self.is_enabled else " disabled"
        return Html(
            "<input {attributes}"
            ' class="{classes}" type="{input_type}"'
            ' name="value" value="{text}"'
            ' placeholder="{placeholder}"{extra_attributes}'
            ' hx-post="/_composeui/widget/{widget_id}"'
            ' data-typed-text data-live-text hx-trigger="typed"'
            ' data-post-event hx-swap="none"'
            ' autocomplete="{autocomplete}"'
            "{disabled}>"
        ).format(
            attributes=attributes,
            classes=classes,
            input_type=self._input_type,
            text=self._page_text(),
            placeholder=self._page_placeholder(),
            extra_attributes=self._extra_attributes(),
            widget_id=self.widget_id,
            autocomplete=self._autocomplete,
            disabled=disabled,
        )

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        if event not in ("input", "change"):
            super().dispatch(event, form)
        # `change` carries the text too: it can overtake an `input` not posted yet,
        # which then posts the same text again and must not re-emit
        text = form.get("value", "")
        if text != self._posted_text():
            with _ending_edit(ends=event == "change"):
                heard = self._apply_text(text)
                self._view.text_changed.emit(heard)
                self._view.text_edited.emit(heard)
        if event == "change":
            self._finish_edit()
            self._view.editing_finished.emit()

    @abstractmethod
    def _text(self) -> str:
        """Get the text to show in the field, from the view's state."""

    def _page_text(self) -> str:
        """Get the text that the page gets: the field's.

        Also one half typed, such as "-" of "-5", when a view around the field is swapped.
        """
        return self._posted_text()

    def _page_placeholder(self) -> str:
        return self._view.placeholder

    def _posted_text(self) -> str:
        """Get the text the browser last posted (or was last shown)."""
        return self._last_posted_text if self._last_posted_text is not None else self._text()

    @abstractmethod
    def _apply_text(self, text: str) -> str:
        """Store the browser's `text` into the view, without refreshing the field.

        Return the text that the view's signals report.
        """

    @override
    def page_loads(self) -> None:
        self._last_posted_text = None
        self._forget_refusal()

    def _refresh_shown(self, view: TTextField, rendered_object: str, value: Any) -> None:
        self._last_posted_text = None  # the server's value wins over what was typed
        self._mark_dirty(view, rendered_object, value)

    def _extra_attributes(self) -> Markup:
        return Markup()


def _ending_edit(*, ends: bool = True) -> AbstractContextManager[None]:
    """Go on after a refused text if the edit `ends`: its end then shows the view's value."""
    return suppress(GivenBackError) if ends else nullcontext()


class InputViewLike(TextFieldViewLike, Protocol):
    text: str


class WebInputRenderer(_WebTextFieldRenderer[InputViewLike]):
    _role = "input"

    def __init__(self, view: InputViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "text": self._refresh_shown,
                "placeholder": self._mark_dirty,
            }
        )

    @override
    def _text(self) -> str:
        return self._view.text

    @override
    def _apply_text(self, text: str) -> str:
        self._last_posted_text = text
        with self.taking_text():
            self._view.text = text
        return self._view.text


class PasswordInputViewLike(InputViewLike, Protocol):
    show_text: str
    hide_text: str
    entered_text: str


class WebPasswordInputRenderer(WebInputRenderer):
    """A password field, then the button that shows its text, in daisyUI's frame.

    The page never gets the text from the server (OWASP ASVS 5.0, 14.2.6): while the view holds one,
    the field comes empty, marked `data-entered`, with the view's `entered_text` as its
    placeholder. The page's script keeps what the user typed when an answer swaps the field,
    such as at a change of the row around it, and the button's state. `data-text-version` tells
    it that the app set another text since, which the field then no longer shows. A field that
    still has its mark posts no text: the user typed none (see `page.js`).
    """

    _role = "password_input"
    _input_type = "password"
    #: browsers ignore "off" here, and fill in a password saved for another app of the same
    #: address, which the page would post
    _autocomplete = "new-password"

    def __init__(self, view: PasswordInputViewLike) -> None:
        super().__init__(view)
        #: a new one for each text that the app sets. Random: a view that replaces this one has
        #: a renderer of its own, under the same id
        self._text_version = secrets.token_hex(4)
        self._refresh_dispatcher.update(
            {
                "text": self._refresh_text,
                "show_text": self._mark_dirty,
                "hide_text": self._mark_dirty,
                "entered_text": self._mark_dirty,
            }
        )

    def _refresh_text(self, view: InputViewLike, rendered_object: str, value: str) -> None:
        self._text_version = secrets.token_hex(4)
        self._mark_dirty(view, rendered_object, value)

    @property
    @override
    def label_target(self) -> str:
        return self._field_id

    @property
    def _field_id(self) -> str:
        """The id of the `<input>` inside the frame."""
        return f"{self.widget_id}-field"

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        view = cast("PasswordInputViewLike", self._view)
        field = self._field_html(
            Html('id="{}"{}').format(self._field_id, self._row_attributes()), "min-w-0 grow"
        )
        return Html(
            '<div {root_attributes} class="input w-full">{field}'
            '<button type="button" class="btn btn-ghost btn-xs btn-square -me-1"'
            ' aria-label="{show_text}" title="{show_text}" aria-controls="{field_id}"'
            ' data-show-password data-show-text="{show_text}" data-hide-text="{hide_text}"'
            "{disabled}><span>{show_icon}</span><span hidden>{hide_icon}</span></button></div>"
        ).format(
            root_attributes=self._root_attributes(oob=oob),
            field=field,
            field_id=self._field_id,
            show_text=view.show_text,
            hide_text=view.hide_text,
            disabled="" if self.is_enabled else " disabled",
            show_icon=_icon("show"),
            hide_icon=_icon("hide"),
        )

    @override
    def _page_text(self) -> str:
        return ""

    @override
    def _page_placeholder(self) -> str:
        view = cast("PasswordInputViewLike", self._view)
        return view.placeholder if view.text == "" else view.entered_text

    @override
    def _extra_attributes(self) -> Markup:
        # a browser can send the text of a field that it checks the spelling of
        return Html(
            ' data-text-version="{}" data-placeholder="{}"{} spellcheck="false"'
            ' autocapitalize="off"'
        ).format(
            self._text_version,
            self._view.placeholder,
            "" if self._view.text == "" else Markup(" data-entered"),
        )

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        # without a text, the page doesn't show the view's, and the user typed none
        super().dispatch(event, {"value": self._view.text, **form})


class WebTextAreaRenderer(WebInputRenderer):
    """A `<textarea>`, posting its edits once the user stops typing, not at each key.

    Its `change`, when it loses the focus after a change, emits `editing_finished`: Enter
    starts a new line, and posts nothing.
    """

    _role = "text_area"

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        disabled = "" if self.is_enabled else " disabled"
        return Html(
            "<textarea {root_attributes}{row_attributes}"
            ' class="textarea w-full" rows="4"'
            ' name="value" placeholder="{placeholder}"'
            ' hx-post="/_composeui/widget/{widget_id}"'
            ' data-typed-text hx-trigger="typed"'
            ' data-post-event hx-swap="none"'
            ' autocomplete="off"'
            # the parser drops a new line just after the tag: this one, not the text's
            "{disabled}>\n{text}</textarea>"
        ).format(
            root_attributes=self._root_attributes(oob=oob),
            row_attributes=self._row_attributes(),
            placeholder=self._view.placeholder,
            widget_id=self.widget_id,
            disabled=disabled,
            text=self._text(),
        )

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        # a form's encoding ends the lines with CRLF; the view's text with LF, as typed
        if "value" in form:
            form = {**form, "value": form["value"].replace("\r\n", "\n")}
        super().dispatch(event, form)


class TextEditorViewLike(InputViewLike, Protocol):
    texts: dict[str, str]
    export_filename: str
    language: str | Lexer | None
    is_read_only: bool
    height: int | None

    def tr(self, text: str) -> str: ...


class WebTextEditorRenderer(WebTextAreaRenderer):
    """A `<textarea>` in a frame: a bar above, the numbers of its lines at its left.

    The bar shows `export_filename`, a search, the caret's line and column, and the Copy all
    and Save buttons. The field's text is transparent: a `<pre>` under it shows the text, in
    its syntax's colors with a `language`. The field posts its edits as
    `WebTextAreaRenderer` does, and the answer to an edit brings that `<pre>` alone, colored
    for the text posted. The page's script shows the text plain until colors for the same
    text arrive, keeps the numbers and the caret's place in step, highlights the search's
    matches, and copies or saves the text that the field shows, not the server's: a click on
    Save follows an edit not posted yet. In the field, Tab inserts four spaces, and Escape,
    then Tab, moves the focus out (see `page.js`). A read-only field is `readonly`, and Tab
    moves the focus out of it; its posts are refused (`takes_events`).
    """

    _role = "text_editor"

    #: a read-only editor takes no edit: a crafted or stale post can't change its text either
    @property
    @override
    def takes_events(self) -> bool:
        return super().takes_events and not cast("TextEditorViewLike", self._view).is_read_only

    _part_marks = ("_is_whole",)

    def __init__(self, view: TextEditorViewLike) -> None:
        super().__init__(view)
        #: the whole editor is to go to the page, not only the colors of its text
        self._is_whole = True
        #: the colored lines last rendered, and what they're of: its text, language and
        #: whether it was read-only. A page load renders them again, and a read-only text of
        #: 1 MB takes about 2 s to color: held, they cost their size in the session's memory
        self._colored: tuple[tuple[str, object, bool], Markup] | None = None
        self._refresh_dispatcher.update(
            {
                "texts": self._mark_dirty,
                "export_filename": self._mark_dirty,
                "language": self._mark_dirty,
                "is_read_only": self._mark_dirty,
                "height": self._mark_dirty,
            }
        )

    @override
    def kept_state(self) -> object | None:
        return self._colored

    @override
    def restore_state(self, state: Any) -> None:
        self._colored = state  # drawn, or replaced, by the text that the view has now

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        is_whole, self._is_whole = self._is_whole, False
        if oob and not is_whole:
            return self._colors_html(oob=True)
        view = cast("TextEditorViewLike", self._view)
        disabled = "" if self.is_enabled else " disabled"
        read_only = " readonly" if view.is_read_only else ""
        line_count = view.text.count("\n") + 1
        return Html(
            '<div {root_attributes} class="cui-editor">'
            '<div class="cui-editor-bar">{file_icon}'
            '<span id="{widget_id}-name" class="cui-editor-name">{filename}</span>'
            '<input type="search" id="{widget_id}-search" class="cui-editor-search"'
            ' placeholder="{search}" aria-label="{search}" autocomplete="off"'
            ' data-editor-search="{widget_id}-colors" data-matches="{matches}"'
            ' data-no-match="{no_match}">'
            '<span class="cui-editor-matches" aria-live="polite" data-editor-matches></span>'
            '<span class="cui-editor-position" data-editor-position="{position}">'
            "{first_position}</span>"
            '<button type="button" class="btn btn-ghost btn-xs" aria-label="{copy}"'
            ' data-copy-console="{widget_id}-text">{copy_icon}'
            '<span class="cui-console-copy cui-editor-label" aria-hidden="true">'
            "<span>{copy}</span><span>{copied}</span></span></button>"
            '<span class="sr-only" role="status" data-console-copy-status></span>'
            '<button type="button" class="btn btn-ghost btn-xs" aria-label="{save}"'
            ' data-save-text="{widget_id}-text" data-filename="{filename}">'
            '{save_icon}<span class="cui-editor-label" aria-hidden="true">{save}</span>'
            "</button>{enlarge}</div>"
            '<div class="cui-editor-body" data-enlarge-body{height}>'
            '<pre class="cui-editor-lines" aria-hidden="true" data-editor-lines>{numbers}</pre>'
            '<div class="cui-editor-code">{colors}'
            '<textarea id="{widget_id}-text" class="cui-editor-text" rows="18"'
            ' wrap="off" spellcheck="false" data-text-editor="{widget_id}-colors"'
            ' aria-labelledby="{widget_id}-name" name="value" placeholder="{placeholder}"'
            ' hx-post="/_composeui/widget/{widget_id}"'
            ' data-typed-text hx-trigger="typed"'
            ' data-post-event hx-swap="none"'
            ' autocomplete="off"'
            # the parser drops a new line just after the tag: this one, not the text's
            "{disabled}{read_only}>\n{text}</textarea></div></div></div>"
        ).format(
            root_attributes=self._root_attributes(oob=oob),
            widget_id=self.widget_id,
            # over the stylesheet's 24rem; filling or enlarged, the flex basis wins over it
            height=Markup("")
            if view.height is None
            else Html(' style="height: {}px"').format(int(view.height)),
            file_icon=_icon("file", "size-4 shrink-0 opacity-60"),
            filename=view.export_filename,
            search=view.texts.get("search", ""),
            matches=view.texts.get("matches", ""),
            no_match=view.texts.get("no_match", ""),
            position=view.texts.get("position", ""),
            # a field swapped in has its caret at the start, until the page's script says
            first_position=view.texts.get("position", "").format(line=1, column=1),
            copy=view.texts.get("copy", ""),
            copied=view.texts.get("copied") or view.tr("Copied"),
            copy_icon=_icon("copy", "size-3.5"),
            save=view.texts.get("save", ""),
            save_icon=_icon("save", "size-3.5"),
            enlarge=self._enlarge_html(),
            numbers=Markup("").join(
                Html("<span>{}</span>").format(number) for number in range(1, line_count + 1)
            ),
            colors=self._colors_html(oob=False),
            placeholder=view.placeholder,
            disabled=disabled,
            read_only=read_only,
            text=view.text,
        )

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        view = cast("TextEditorViewLike", self._view)
        before = view.text
        super().dispatch(event, form)
        is_colored = view.language is not None and len(view.text) <= MAX_HIGHLIGHT_SIZE
        if is_colored and view.text != before:
            # the colors of the text posted, without the field, which the user types in; a
            # text too long for colors shows plain, as the page shows a text it has none for
            super()._mark_dirty(view, "", None)

    def _colors_html(self, *, oob: bool) -> Markup:
        """Render the text under the field, each colored part in a `<span>` of its kind."""
        swap = Markup(' hx-swap-oob="true"') if oob else Markup()
        return Html(
            '<pre id="{}-colors" class="cui-editor-colors" aria-hidden="true"{}>'
            # the parser drops a new line just after the tag, as `<textarea>`'s
            "\n{}</pre>"
        ).format(self.widget_id, swap, self._colored_lines())

    def _colored_lines(self) -> Markup:
        """Render each line of the text, in a block of its own: again only for another text."""
        view = cast("TextEditorViewLike", self._view)
        key = (view.text, view.language, view.is_read_only)  # a lexer as itself, not equal
        if self._colored is not None and self._colored[0] == key:
            return self._colored[1]
        lines: list[Markup] = []
        colored = highlight_lines(view.text, view.language, is_read_only=view.is_read_only)
        for line, parts in zip(view.text.split("\n"), colored):
            pieces: list[Markup] = []
            position = 0
            for start, end, kind in parts:
                pieces.append(Html("{}").format(line[position:start]))
                pieces.append(
                    Html('<span class="cui-hl-{}">{}</span>').format(kind, line[start:end])
                )
                position = end
            pieces.append(Html("{}").format(line[position:]))
            lines.append(Markup("").join(pieces))
        # a line per block, ended by its new line but the last: a phone wraps a line on
        # several rows, which its number takes the height of (`page.js`)
        ended = [Html("{}\n").format(line) for line in lines[:-1]] + lines[-1:]
        shown = Markup("").join(Html("<span>{}</span>").format(line) for line in ended)
        self._colored = (key, shown)
        return shown

    @override
    def _mark_dirty(self, view: InputViewLike, rendered_object: str, value: Any) -> None:
        self._is_whole = True
        super()._mark_dirty(view, rendered_object, value)


class _NumberFieldViewLike(TextFieldViewLike, Protocol):
    value: Any
    unit: str


TNumberField = TypeVar("TNumberField", bound=_NumberFieldViewLike)


class _WebNumberFieldRenderer(_WebTextFieldRenderer[TNumberField]):
    """A text field holding a number, parsed by `_parse`.

    Not `type="number"`: while typing e.g. "-5" its value reads "" for the transient
    "-", indistinguishable from a cleared field. A text field posts the raw text. A text that
    `_parse` can't read stays in the field, and gives the view no value: the view refuses it, as
    it does a number out of `minimum`/`maximum`.

    With a `unit`, daisyUI's frame holds the `<input>` and the unit at its right, as a date
    field's holds its button: the unit is no part of the text, and the browser keeps the
    text out of its room. Without one, the field is its `<input>`, as a text field's.
    """

    def __init__(self, view: TNumberField) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "value": self._refresh_shown,
                "placeholder": self._mark_dirty,
                "minimum": self._mark_dirty,
                "maximum": self._mark_dirty,
                "unit": self._refresh_unit,
            }
        )

    @property
    @override
    def label_target(self) -> str:
        return self.widget_id if self._view.unit == "" else self._field_id

    @property
    def _field_id(self) -> str:
        """The id of the `<input>` inside the frame of a field with a unit."""
        return f"{self.widget_id}-field"

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        if self._view.unit == "":
            return super().to_html(oob=oob)
        unit_id = f"{self.widget_id}-unit"
        field = self._field_html(
            Html('id="{}"{}').format(self._field_id, self._row_attributes(described_by=(unit_id,))),
            "min-w-0 grow",
        )
        # the unit is read out as the field's description, not with its name; a click on it
        # goes to the field, as on Qt and Textual
        return Html(
            '<div {root_attributes} class="input w-full">{field}'
            '<label id="{unit_id}" for="{field_id}" aria-hidden="true"'
            ' class="text-base-content/60">{unit}</label></div>'
        ).format(
            root_attributes=self._root_attributes(oob=oob),
            field=field,
            unit_id=unit_id,
            field_id=self._field_id,
            unit=self._view.unit,
        )

    def _refresh_unit(self, view: TNumberField, rendered_object: str, value: str) -> None:
        self._mark_dirty(view, rendered_object, value)
        dirty = _DIRTY.get()
        label = self._row_renderer("label")
        if dirty is not None and label is not None and (view.unit == "") != (value == ""):
            # its `<label for>` names the `<input>`, now in a frame or no longer
            dirty[label.widget_id] = label

    @staticmethod
    @abstractmethod
    def _parse(text: str) -> Any:
        """Parse a non-empty text into a value, raising `ValueError` if it can't."""

    @override
    def page_loads(self) -> None:
        abandon_edit(self._view)
        if not is_unread(self._view):  # else the text that the message is about
            self._last_posted_text = None
            self._forget_refusal()

    @override
    def _text(self) -> str:
        return str(self._view.value) if self._view.value is not None else ""

    @override
    def _apply_text(self, text: str) -> str:
        self._last_posted_text = text
        value: Any = None
        is_number = True
        if text != "":
            try:
                value = self._parse(text)
            except ValueError:  # such as "-", maybe on the way to "-5"
                is_number = False
        with self.taking_text():
            take_typed(self._view, value, is_unread=not is_number)
        return text


class FloatInputViewLike(_NumberFieldViewLike, Protocol):
    value: float | None
    minimum: float | None
    maximum: float | None
    decimals: int | None

    def shown_text(self, value: float | None, decimals: int | None) -> str: ...


#: an optionally signed decimal number, partial input ("-", "1,") included
_DECIMAL_PATTERN = r"[+\-]?[0-9]*([.,][0-9]*)?([eE][+\-]?[0-9]*)?"


class WebFloatInputRenderer(_WebNumberFieldRenderer[FloatInputViewLike]):
    """A decimal text field."""

    _role = "float_input"

    def __init__(self, view: FloatInputViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher["decimals"] = self._mark_dirty

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        text = form.get("value", "")
        posted = self._last_posted_text
        if event == "change" and posted is not None and text == posted.replace(",", "."):
            # the page writes the comma typed as a point once the field is left: no new edit
            self._last_posted_text = text
        super().dispatch(event, form)

    @override
    @staticmethod
    def _parse(text: str) -> float:
        return parse_decimal(text)

    @override
    def _text(self) -> str:
        return self._view.shown_text(self._view.value, self._view.decimals)

    @override
    def _extra_attributes(self) -> Markup:
        return Html(' inputmode="decimal" pattern="{}" data-finished-text="decimal"').format(
            _DECIMAL_PATTERN
        )


class IntInputViewLike(_NumberFieldViewLike, Protocol):
    value: int | None
    minimum: int | None
    maximum: int | None


#: an optionally signed whole number, partial input ("-") included
_INTEGER_PATTERN = r"[+\-]?[0-9]*"


class WebIntInputRenderer(_WebNumberFieldRenderer[IntInputViewLike]):
    """A whole number text field: a phone shows its digit keypad."""

    _role = "int_input"

    @override
    @staticmethod
    def _parse(text: str) -> int:
        return int(text)

    @override
    def _extra_attributes(self) -> Markup:
        return Html(' inputmode="numeric" pattern="{}" data-finished-text').format(_INTEGER_PATTERN)


class DateInputViewLike(TextFieldViewLike, Protocol):
    value: datetime.date | None
    minimum: datetime.date | None
    maximum: datetime.date | None
    date_format: str
    pick_text: str
    previous_month_text: str
    next_month_text: str
    value_changed: Signal[datetime.date | None]

    def shown_text(self, value: datetime.date | None) -> str: ...


def _read_date(text: str, date_format: str) -> tuple[datetime.date | None, bool]:
    """Read the text of a date field: its date, None for none, and whether it could be read."""
    if text.strip() == "":
        return None, True
    try:
        return parse_date(text, date_format), True
    except ValueError:  # not a date yet, e.g. halfway through typing one
        return None, False


class _DateTextsLike(Protocol):
    minimum: datetime.date | None
    maximum: datetime.date | None
    date_format: str
    pick_text: str
    previous_month_text: str
    next_month_text: str

    def shown_text(self, value: datetime.date | None) -> str: ...


class _DateField(NamedTuple):
    """A date field of a renderer: its date, its text and what its posts add."""

    #: what its elements' ids start with
    field_id: str
    value: datetime.date | None
    #: the date as shown, or the text half typed
    text: str
    placeholder: str
    #: added to its posts, e.g. which end of a range it is
    vals: Mapping[str, str]


def _date_field_html(
    view: _DateTextsLike,
    field: _DateField,
    owner: WebRenderer[Any],
    root_attributes: Markup,
    row_attributes: Markup,
) -> Markup:
    """Render a date field: its text, then its calendar button and popover.

    It posts to `owner`, the renderer holding it (see `WebDateInputRenderer`).
    """
    field_id, value, text, placeholder, vals = field
    widget_id = owner.widget_id
    disabled = "" if owner.is_enabled else " disabled"
    pick = view.pick_text
    limits = Markup("").join(
        Html(' {}="{}"').format(name, limit.isoformat())
        for name, limit in (("min", view.minimum), ("max", view.maximum))
        if limit is not None
    )
    picked = "" if value is None else value.isoformat()
    calendar_id = f"{field_id}-calendar"
    field_vals = Html(" hx-vals='{}'").format(json.dumps(dict(vals))) if vals else Markup()
    return (
        # daisyUI's field around both, its colors and invalid border theirs, the focus outline
        # ours (css/app.css)
        Html(
            '<div {root_attributes} class="input relative w-full pe-1">'
            '<input id="{field_id}-field"{row_attributes}'
            ' class="min-w-0 grow" type="text" name="value"'
            ' value="{text}"'
            ' placeholder="{date_hint}"'
            ' hx-post="/_composeui/widget/{widget_id}"'
            ' data-typed-text data-finished-text hx-trigger="typed"'
            '{field_vals} data-post-event hx-swap="none"'
            ' autocomplete="off"{disabled}>'
            '<button id="{field_id}-pick" type="button"'
            ' class="btn btn-ghost btn-sm btn-square"'
            ' aria-label="{pick}" title="{pick}" popovertarget="{calendar_id}"'
            ' style="anchor-name: --{field_id}"{disabled}>'
            "{calendar_icon}</button>"
            # in the top layer, under the button: Escape or a click beside it closes it
            '<div id="{calendar_id}" popover data-date-button="{field_id}-pick"'
            ' class="dropdown dropdown-end rounded-box bg-base-100 shadow-lg"'
            ' style="position-anchor: --{field_id}">'
            '<calendar-date class="cally" value="{picked}"{limits} data-date-calendar'
            ' hx-post="/_composeui/widget/{widget_id}" hx-trigger="change"'
            " hx-vals='{pick_vals}' data-post-picked hx-swap=\"none\">"
            '<span slot="previous" aria-label="{previous_month_text}">'
            "{chevron_icon}</span>"
            '<span slot="next" aria-label="{next_month_text}">'
            "{chevron_icon2}</span>"
            "<calendar-month></calendar-month></calendar-date></div></div>"
        ).format(
            root_attributes=root_attributes,
            field_id=field_id,
            widget_id=widget_id,
            row_attributes=row_attributes,
            text=text,
            date_hint=date_hint(placeholder, view.date_format),
            field_vals=field_vals,
            disabled=disabled,
            pick=pick,
            calendar_id=calendar_id,
            calendar_icon=_icon("calendar"),
            picked=picked,
            limits=limits,
            pick_vals=json.dumps({"event": "pick", **vals}),
            previous_month_text=view.previous_month_text,
            chevron_icon=_icon("chevron", "size-4 rotate-90"),
            next_month_text=view.next_month_text,
            chevron_icon2=_icon("chevron", "size-4 -rotate-90"),
        )
    )


class WebDateInputRenderer(WebRenderer[DateInputViewLike]):
    """A text field typing the date as the view's `date_format` says, then a calendar button.

    The root is daisyUI's field holding both. So the button takes the field's colors in
    every theme, and the field's border marks the row invalid (see `css/app.css`). A row's
    label names the text field with `aria-labelledby`, as a `<div>` can't be labelled. The
    text posts once the user stops typing, not at each key, and is read like a number's (see
    `_WebNumberFieldRenderer`): a text that isn't a date yet keeps the view's date. Left
    (`change`), it is swapped back showing the date as the format writes it. A text that isn't
    a date stays, and the view has no date.

    The button opens a popover holding Cally's calendar (`<calendar-date>`, which daisyUI
    styles in the theme's colors), its months and days in the page's language (see
    `page.js`). The date picked posts as its change (`pick`), in ISO 8601. As in the number
    fields, a date typed out of `minimum`/`maximum` stays, and the view refuses it; the calendar
    offers only those in range.
    """

    _role = "date_input"
    is_labelable = False

    def __init__(self, view: DateInputViewLike) -> None:
        super().__init__(view)
        #: the text the field last posted, while it stays what the field shows
        self._last_posted_text: str | None = None
        self._refresh_dispatcher.update(
            {
                "value": self._refresh_value,
                "placeholder": self._mark_dirty,
                "minimum": self._mark_dirty,
                "maximum": self._mark_dirty,
                "date_format": self._refresh_date_format,
                "pick_text": self._mark_dirty,
                "previous_month_text": self._mark_dirty,
                "next_month_text": self._mark_dirty,
                # the calendar names them, in the page's language (`Intl`'s names)
                "month_names": lambda _view, _rendered_object, _value: None,
                "day_names": lambda _view, _rendered_object, _value: None,
            }
        )

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        view = self._view
        return _date_field_html(
            view,
            _DateField(self.widget_id, view.value, self._posted_text(), view.placeholder, {}),
            self,
            self._root_attributes(oob=oob),
            self._row_attributes(),
        )

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        if not self.is_enabled or event not in ("input", "change", "pick"):
            super().dispatch(event, form)
        if event == "pick":
            try:
                picked = datetime.date.fromisoformat(form.get("picked", ""))
            except ValueError:  # a date input posts a date, or nothing
                return
            with _ending_edit():
                with self.taking_text():
                    take_typed(self._view, self._view.value)
                if self._edit(picked):
                    # a picked date changes the text, but the user didn't type it
                    self._view.text_changed.emit(self._view.shown_text(self._view.value))
            # the field shows it: swapped back, as the button had the focus, not the field
            self._refresh_value(self._view, self.widget_id, self._view.value)
            self._finish_edit()
            return
        # `change` carries the text too: it can overtake an `input` not posted yet, which
        # then posts the same text again and must not report it again
        text = form.get("value", "")
        if text != self._posted_text():
            self._last_posted_text = text
            date, is_date = _read_date(text, self._view.date_format)
            with _ending_edit(ends=event == "change"):
                with self.taking_text():
                    take_typed(self._view, self._view.value, is_unread=not is_date)
                if is_date:
                    self._edit(date)
                self._view.text_changed.emit(text)
                self._view.text_edited.emit(text)
        if event == "change":
            if is_unread(self._view):
                with _ending_edit():
                    self._edit(None)  # the text stays, for the message about it
            else:  # the date as the format writes it
                self._refresh_value(self._view, self.widget_id, self._view.value)
            self._finish_edit()
            self._view.editing_finished.emit()

    def _edit(self, value: datetime.date | None) -> bool:
        """Give the view the user's date; get whether it changed."""
        if value == self._view.value:
            return False
        before = self._view.value
        with self.taking_text():
            self._view.value = value
        if self._view.value != before:  # else the field's converter took it back
            self._view.value_changed.emit(self._view.value)
        return True

    def _posted_text(self) -> str:
        if self._last_posted_text is not None:
            return self._last_posted_text
        return self._view.shown_text(self._view.value)

    @override
    def page_loads(self) -> None:
        abandon_edit(self._view)
        self._forget_text()

    def _forget_text(self) -> None:
        if not is_unread(self._view):  # else the text that the message is about
            self._last_posted_text = None
            self._forget_refusal()

    def _refresh_date_format(
        self, view: DateInputViewLike, rendered_object: str, value: str
    ) -> None:
        self._forget_text()
        self._mark_dirty(view, rendered_object, value)

    def _refresh_value(self, view: DateInputViewLike, rendered_object: str, value: Any) -> None:
        self._last_posted_text = None  # the server's date wins over what was typed
        self._mark_dirty(view, rendered_object, value)


class DateRangeInputViewLike(ViewLike, Protocol):
    value: tuple[datetime.date | None, datetime.date | None]
    minimum: datetime.date | None
    maximum: datetime.date | None
    date_format: str
    start_text: str
    end_text: str
    pick_text: str
    previous_month_text: str
    next_month_text: str
    value_changed: Signal[tuple[datetime.date | None, datetime.date | None]]

    def shown_text(self, value: datetime.date | None) -> str: ...


#: the parts of a date range, by the index of their end
_DATE_RANGE_PARTS = ("start", "end")
#: the attributes of a date range that swap it whole
_DATE_RANGE_ATTRIBUTES = (
    "minimum",
    "maximum",
    "date_format",
    "start_text",
    "end_text",
    "pick_text",
    "previous_month_text",
    "next_month_text",
)


class WebDateRangeInputRenderer(WebRenderer[DateRangeInputViewLike]):
    """Two date fields, the start and the end, each as `WebDateInputRenderer`'s, in a group.

    Each posts with its end (``"end"``: 0 or 1). The date typed or picked for an end that
    passes the other moves the other to it (`DateRangeInputMixin.with_end`), which then
    swaps alone: never the field typed in, unless left or picked in. A change of the app's
    swaps the whole. The row's label names the group; each field, its end's text.
    """

    _role = "date_range_input"
    is_labelable = False
    _part_marks = ("_dirty_parts", "_is_whole_dirty")

    def __init__(self, view: DateRangeInputViewLike) -> None:
        super().__init__(view)
        #: the text each end last posted, while it stays what its field shows
        self._last_posted_texts: list[str | None] = [None, None]
        #: the ends to swap, unless the whole is
        self._dirty_parts: set[int] = set()
        self._is_whole_dirty = False
        self._refresh_dispatcher.update(dict.fromkeys(_DATE_RANGE_ATTRIBUTES, self._mark_dirty))
        self._refresh_dispatcher["value"] = self._refresh_value
        # the calendar names them, in the page's language (`Intl`'s names)
        self._refresh_dispatcher.update(
            dict.fromkeys(
                ("month_names", "day_names"), lambda _view, _rendered_object, _value: None
            )
        )

    @override
    def _mark_dirty(self, view: DateRangeInputViewLike, rendered_object: str, value: Any) -> None:
        self._is_whole_dirty = True
        self._forget_texts()
        super()._mark_dirty(view, rendered_object, value)

    def _refresh_value(
        self, view: DateRangeInputViewLike, rendered_object: str, value: Any
    ) -> None:
        self._last_posted_texts = [None, None]  # the server's dates win over what was typed
        self._mark_dirty(view, rendered_object, value)

    @override
    def page_loads(self) -> None:
        abandon_edit(self._view)
        self._forget_texts()
        if self._last_posted_texts == [None, None]:
            self._forget_refusal()

    def _forget_texts(self) -> None:
        """Show the view's dates, but for a text that isn't one, which the message is about."""
        self._last_posted_texts = [
            text if is_unread(self._view, index) else None
            for index, text in enumerate(self._last_posted_texts)
        ]

    def _mark_end(self, index: int) -> None:
        """Swap the field of the end `index`, as the view's date: only an event marks one."""
        self._last_posted_texts[index] = None
        self._dirty_parts.add(index)
        cast("dict[str, WebRenderer[Any]]", _DIRTY.get())[self.widget_id] = self

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        parts, self._dirty_parts = self._dirty_parts, set()
        is_whole, self._is_whole_dirty = self._is_whole_dirty or not oob or not parts, False
        if not is_whole:
            return Markup("").join(self._end_html(index, oob=True) for index in sorted(parts))
        return Html(
            '<div {root_attributes}{row_attributes} role="group"'
            ' class="flex items-center gap-2">{start}<span aria-hidden="true">{dash}</span>'
            "{end}</div>"
        ).format(
            root_attributes=self._root_attributes(oob=oob),
            row_attributes=self._row_attributes(),
            start=self._end_html(0, oob=False),
            dash=RANGE_DASH.strip(),
            end=self._end_html(1, oob=False),
        )

    def _end_html(self, index: int, *, oob: bool) -> Markup:
        view = self._view
        field_id = f"{self.widget_id}-{_DATE_RANGE_PARTS[index]}"
        text = (view.start_text, view.end_text)[index]
        return _date_field_html(
            view,
            _DateField(
                field_id, view.value[index], self._posted_text(index), text, {"end": str(index)}
            ),
            self,
            Html('id="{}"{}').format(field_id, Markup(' hx-swap-oob="true"') if oob else Markup()),
            Html(' aria-label="{}"').format(text),
        )

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        posted_end = form.get("end", "")
        if event not in ("input", "change", "pick") or posted_end not in ("0", "1"):
            super().dispatch(event, form)
        index = int(posted_end)
        if event == "pick":
            try:
                picked = datetime.date.fromisoformat(form.get("picked", ""))
            except ValueError:  # a date input posts a date, or nothing
                return
            with _ending_edit():
                with self.taking_text():
                    take_typed(self._view, self._view.value, part=index)
                self._edit(index, picked)
            # the field shows it: swapped back, as the button had the focus, not the field
            self._mark_end(index)
            self._finish_edit()
            return
        # `change` carries the text too: it can overtake an `input` not posted yet
        text = form.get("value", "")
        if text != self._posted_text(index):
            self._last_posted_texts[index] = text
            date, is_date = _read_date(text, self._view.date_format)
            with _ending_edit(ends=event == "change"):
                with self.taking_text():
                    take_typed(self._view, self._view.value, is_unread=not is_date, part=index)
                if is_date:
                    self._edit(index, date)
        if event == "change":
            if is_unread(self._view, index):
                with _ending_edit():
                    self._edit(index, None)  # the text stays, for the message about it
            else:  # the date as the format writes it
                self._mark_end(index)
            self._finish_edit()

    def _edit(self, index: int, date: datetime.date | None) -> None:
        view = self._view
        value = DateRangeInputMixin.with_end(view.value, index, date)
        if value == view.value:
            return
        other = 1 - index
        followed = value[other] != view.value[other]
        with self.taking_text():
            if followed:
                take_typed(view, value, part=other)  # it shows a date, whatever was typed there
            else:
                view.value = value
        if followed:
            self._mark_end(other)
        view.value_changed.emit(view.value)

    def _posted_text(self, index: int) -> str:
        posted = self._last_posted_texts[index]
        return self._view.shown_text(self._view.value[index]) if posted is None else posted
