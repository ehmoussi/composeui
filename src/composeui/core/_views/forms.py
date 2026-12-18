"""The form views and their rows."""

from __future__ import annotations

from typing import (
    TYPE_CHECKING,
    Any,
    ClassVar,
    Optional,
    TypeVar,
    Union,
)

import attrs
from typing_extensions import override

from composeui.core._views.base import (
    OMIT,
    UI_TEXT,
    LogType,
    View,
    define_view,
    emit_if_made,
    notify_renderer,
)
from composeui.core._views.choices import (
    CheckListMixin,
    ComboBoxMixin,
    MultiComboBoxMixin,
    RadioGroupMixin,
    TValue,
)
from composeui.core._views.content import LogMixin, LogView, Validator
from composeui.core._views.controls import (
    CheckBoxMixin,
    FloatRangeSliderMixin,
    FloatSliderMixin,
    RangeSliderMixin,
    SliderMixin,
)
from composeui.core._views.files import (
    FilePathInputMixin,
    FileUploadMixin,
    FolderPathInputMixin,
    PathInputMixin,
    SavePathInputMixin,
)
from composeui.core._views.inputs import (
    DateInputMixin,
    DateRangeInputMixin,
    FloatInputMixin,
    InputMixin,
    IntInputMixin,
    ParsedInputMixin,
    TextAreaMixin,
    TParsed,
)
from composeui.core.registry import RendererType, create_renderer
from composeui.core.renderer import Renderer, RendererContainer
from composeui.core.signal import Signal, SignalNoArgs
from composeui.core.translation import T, translate_again

if TYPE_CHECKING:
    from collections.abc import Sequence

    from typing_extensions import Unpack

    from composeui.core.translation import Translate


@attrs.frozen
class FormLabel:
    """A form row's label with its help, which a "?" button beside the label shows.

    On Textual, the help shows as a hint under the label. A label without help is a `str`:
    help needs a label to show beside.
    """

    text: str
    #: what to enter in the field
    help: str
    #: the "?" button's name for screen readers
    help_button_text: str = T("Help")

    @classmethod
    def of(cls, label: Union[str, FormLabel, None]) -> Optional[FormLabel]:
        """Get a row's `label` as a `FormLabel`, with no help for a `str`; None for none."""
        if label is None or isinstance(label, FormLabel):
            return label
        return cls(label, "")

    def translated(self, translate: Translate) -> FormLabel:
        """Get it with its text translated again, where it's `TranslatedText`."""
        text = translate_again(self.text, translate)
        help_text = translate_again(self.help, translate)
        button_text = translate_again(self.help_button_text, translate)
        if text is self.text and help_text is self.help and button_text is self.help_button_text:
            return self
        return attrs.evolve(self, text=text, help=help_text, help_button_text=button_text)


def _translate_label(
    row: FormRowView, _attribute: attrs.Attribute[Any], label: Union[str, FormLabel, None]
) -> Union[str, FormLabel, None]:
    """Translate a label that code gives the row into its language, e.g. the "?" button's name.

    `_retranslate` translates only the labels there are as the language changes.
    """
    return translate_again(label, row._tr)  # type: ignore[no-any-return]  # noqa: SLF001 (the row's own language)


@define_view
class FormRowView(LogMixin, View):
    """A row of a form: its label, if any, then its field and the message of its check."""

    #: registry key of the row's field renderer; concrete rows set it
    _field_renderer_key: ClassVar[Optional[str]] = None

    #: the label before the field, a `FormLabel` for a label with help; None for no label,
    #: while "" keeps the label's place, e.g. to line up with the labels of a form on Qt
    label: Union[str, FormLabel, None] = attrs.field(
        default=None, on_setattr=[_translate_label, notify_renderer], metadata={UI_TEXT: True}
    )
    #: set by `FormView.validate` while a cross-field check naming this row fails
    has_form_error: bool = attrs.field(default=False)

    @property
    def is_invalid(self) -> bool:
        """Whether the row's field shows as invalid: its own check or its form's fails."""
        return self.is_invalid_once("has_form_error", self.has_form_error)

    def is_invalid_once(self, name: str, value: Any) -> bool:
        """Get `is_invalid` once the attribute `name` is set to `value`.

        For renderers: they are notified of a change before it lands in the view (see
        `notify_renderer`), so `is_invalid` itself still answers for the old value.
        """
        state = {
            "has_form_error": self.has_form_error,
            "log_type": self.log_type,
            "log_message": self.log_message,
            name: value,
        }
        own_error = state["log_type"] is LogType.ERROR and state["log_message"] != ""
        return bool(state["has_form_error"]) or own_error

    @override
    def _create_renderer(self, renderer_type: RendererType) -> None:
        renderers = self._create_row_renderers(renderer_type)
        if renderers is not None:
            self.renderer = RendererContainer(self, renderers)

    @override
    @classmethod
    def _renderer_keys(cls) -> tuple[str, ...]:
        key = cls._field_renderer_key
        return () if key is None else (key, "log", "form_label")

    def _create_row_renderers(
        self, renderer_type: RendererType
    ) -> Optional[dict[str, Renderer[Any, Any]]]:
        """Create the row's renderers, or None if the backend doesn't support the field."""
        if self._field_renderer_key is None:
            raise NotImplementedError(self._create_renderer)
        # the label's renderer even without a label, which hides it: a label set later shows
        label_renderer = create_renderer(renderer_type, "form_label", self)
        field_renderer = create_renderer(renderer_type, self._field_renderer_key, self)
        log_renderer = create_renderer(renderer_type, "log", self)
        if label_renderer is None or field_renderer is None or log_renderer is None:
            return None
        return {"label": label_renderer, "field": field_renderer, "log": log_renderer}


@define_view
class FormInputView(FormRowView, InputMixin):
    """A form row with a field for one line of text."""

    _field_renderer_key = "input"


@define_view
class FormTextAreaView(FormRowView, TextAreaMixin):
    """A form row with a field for several lines of text."""

    _field_renderer_key = "text_area"


@define_view
class FormFloatInputView(FormRowView, FloatInputMixin):
    """A form row with a field for a decimal number."""

    _field_renderer_key = "float_input"


@define_view
class FormIntInputView(FormRowView, IntInputMixin):
    """A form row with a field for a whole number."""

    _field_renderer_key = "int_input"


@define_view
class FormParsedInputView(FormRowView, ParsedInputMixin[TParsed]):
    """A form row with a field whose text the app reads, e.g. "4 GB"."""

    _field_renderer_key = "input"

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self._set_up_parsed_input()


@define_view
class FormDateInputView(FormRowView, DateInputMixin):
    """A form row with a date field."""

    _field_renderer_key = "date_input"


@define_view
class FormFileUploadView(FormRowView, FileUploadMixin):
    """A form row with a file upload."""

    _field_renderer_key = "file_upload"


@define_view
class _PathRowView(FormRowView, PathInputMixin):
    """A form row of a path field: its message says that `path` refuses a path outside the roots.

    The check runs before the row's `validator`, as the user ends typing or picks a path.
    Without a `validator`, a row with `server_roots` shows only this check's message.
    """

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.editing_finished.connect(self.run_validator)
        self.path_picked.connect(self.run_validator)

    @override
    def run_validator(self, *_args: Any) -> None:
        """Show `outside_roots_text` for a path outside the roots, else run `validator`."""
        message = self._outside_roots_message()
        if message is None and (self.validator is not None or not self.server_roots):
            super().run_validator()
            return
        # the check's own message, computed again each time: a study opened or a New can
        # have changed the message since the last check
        self.log_message = message or ""
        self.log_type = LogType.INFO if message is None else LogType.ERROR
        emit_if_made(self, "checked")


@define_view
class FormFilePathInputView(_PathRowView, FilePathInputMixin):
    """A form row with a file path field."""

    _field_renderer_key = "file_path_input"


@define_view
class FormSavePathInputView(_PathRowView, SavePathInputMixin):
    """A form row with a field of a path to save a file to."""

    _field_renderer_key = "save_path_input"


@define_view
class FormFolderPathInputView(_PathRowView, FolderPathInputMixin):
    """A form row with a folder path field."""

    _field_renderer_key = "folder_path_input"


@define_view
class FormSliderView(FormRowView, SliderMixin):
    """A form row with a slider."""

    _field_renderer_key = "slider"


@define_view
class FormFloatSliderView(FormRowView, FloatSliderMixin):
    """A form row with a decimal slider."""

    _field_renderer_key = "float_slider"


@define_view
class FormRangeSliderView(FormRowView, RangeSliderMixin):
    """A form row with a range slider."""

    _field_renderer_key = "range_slider"


@define_view
class FormFloatRangeSliderView(FormRowView, FloatRangeSliderMixin):
    """A form row with a decimal range slider."""

    _field_renderer_key = "float_range_slider"


@define_view
class FormDateRangeInputView(FormRowView, DateRangeInputMixin):
    """A form row with a date range."""

    _field_renderer_key = "date_range_input"


@define_view
class FormCheckBoxView(FormRowView, CheckBoxMixin):
    """A form row with a check box."""

    _field_renderer_key = "checkbox"


@define_view
class FormRadioGroupView(FormRowView, RadioGroupMixin[TValue]):
    """A form row with a group of radio buttons."""

    _field_renderer_key = "radio_group"


@define_view
class FormComboBoxView(FormRowView, ComboBoxMixin[TValue]):
    """A form row with a drop-down list."""

    _field_renderer_key = "combobox"


@define_view
class FormCheckListView(FormRowView, CheckListMixin[TValue]):
    """A form row with a list of check boxes."""

    _field_renderer_key = "check_list"


@define_view
class FormMultiComboBoxView(FormRowView, MultiComboBoxMixin[TValue]):
    """A form row with a drop-down list of check boxes."""

    _field_renderer_key = "multi_combobox"


@define_view
class FormView(View):
    """A form: its rows, one above the other, and the message of its cross-field checks.

    Its `FormRowView` and `FormView` fields are its rows, in order (`field_rows`), and so
    are those inside its other views, such as tabs or a column. Its other view fields, such
    as a table or a row of buttons, show in their place between the rows, as wide as the
    form (`content_views`). Its checks run on its rows only.
    """

    _renderer_key = "form"

    log_view: LogView = attrs.field(factory=LogView)
    #: the form's cross-field checks ran (`validate`), passing or not
    checked: SignalNoArgs = attrs.Factory(SignalNoArgs)
    #: each cross-field check with the rows it is about
    _validators: list[tuple[Validator, tuple[FormRowView, ...]]] = attrs.field(
        factory=list, init=False, repr=False, metadata={OMIT: True}
    )

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.log_view.is_visible = False

    @property
    def content_views(self) -> list[View]:
        """Get the views the form shows, in order: its rows and its other views, not its log."""
        return [view for view in self.children_views if view is not self.log_view]

    @property
    def field_rows(self) -> list[Union[FormRowView, FormView]]:
        """Get the form's rows and nested forms, in order.

        Also those inside its other views, such as tabs, a column or an expander. Not the rows
        of a nested form, which has them, nor those of a dialog.
        """
        return [row for _, row in _rows_in(self, hidden=True)]

    def add_validator(
        self,
        validator: Validator,
        *signals: Signal[Unpack[tuple[Any, ...]]],
        rows: Sequence[FormRowView] = (),
    ) -> None:
        """Register a cross-field `validator`, re-run whenever any of `signals` fires.

        Unlike `LogMixin.set_validator` (one validator per row, in that row's own log), a form
        can have several independent cross-field checks. The form combines each failing
        (non-None) result into its shared `log_view`, instead of the last one winning. See
        ``PipeFormView`` in ``examples/pipeform.py``: it has two independent checks spanning
        ``main_pipe`` and ``incident_pipe``. It doesn't run immediately: call `validate`
        afterward for an initial check.

        `rows` are the rows that the check is about. While the check fails, each of them shows
        its field as invalid (`FormRowView.has_form_error`). So the user sees which values to
        fix, even though the message is in the form's log. The form that last validated a row
        flags it, so name a row in the checks of one form only.
        """
        self._validators.append((validator, tuple(rows)))
        for signal in signals:
            signal.connect(self.validate)

    @override
    def _check_again(self) -> None:
        if self.log_view.log_message != "":
            self.validate()

    def validate(self, *_args: Any) -> None:
        """Re-run every registered validator and push the combined result to `log_view`.

        Takes (and ignores) any positional args so it can be connected directly to
        signals of any arity, same as `LogMixin.run_validator`.
        """
        messages: list[str] = []
        failing: list[FormRowView] = []
        for validator, rows in self._validators:
            message = validator()
            if message:
                messages.append(message)
                failing.extend(rows)
        for _, rows in self._validators:
            for row in rows:
                row.has_form_error = any(row is failing_row for failing_row in failing)
        if len(messages) > 0:
            self.log_view.log_message = "- " + "\n- ".join(messages)
            self.log_view.log_type = LogType.ERROR
            self.log_view.is_visible = True
        else:
            self.log_view.is_visible = False
            self.log_view.log_message = ""
            self.log_view.log_type = LogType.INFO
        emit_if_made(self, "checked")  # a form's own isn't always connected: don't make it

    def check(self) -> None:
        """Run every check now: each row's, then each form's, nested forms first."""
        for row in self.field_rows:
            if isinstance(row, FormView):
                row.check()
            else:
                row.run_validator()
        self.validate()

    def _check_errors_again(self) -> None:
        """Run again each check that shows an error, in the order of `check`, and no other."""
        for row in self.field_rows:
            if isinstance(row, FormView):
                row._check_errors_again()  # noqa: SLF001 (a nested form)
            elif _shows_error(row):
                row.run_validator()
        if _shows_error(self.log_view):
            self.validate()

    @property
    def is_valid(self) -> bool:
        """Whether no check shown fails: a row's own, the form's, or a nested form's.

        As last checked: a check that hasn't run yet passes (see `check`).
        """
        if _shows_error(self.log_view):
            return False
        return all(
            row.is_valid if isinstance(row, FormView) else not row.is_invalid
            for row in self.field_rows
        )

    def _show_failing_check(self) -> None:
        """Show the first failing check when none shows, e.g. by showing its row's tab.

        A check shows unless a tab not shown or a collapsed expander holds it. A check in a
        hidden view stays hidden.
        """
        paths = _failing_paths(self)
        if len(paths) == 0 or any(_is_shown(path) for path in paths):
            return
        path = paths[0]
        for parent, child in zip(path, path[1:]):
            parent._show_view(child)  # noqa: SLF001 (View's hook for this)


def _shows_error(log: LogMixin) -> bool:
    """Tell whether the message of `log` is an error, such as a failing check's."""
    return log.log_type is LogType.ERROR and log.log_message != ""


def _rows_in(view: View, *, hidden: bool) -> list[tuple[list[View], Union[FormRowView, FormView]]]:
    """Get each row or form in `view`'s views, in order, after the views down to it.

    The views start with `view`. Not the rows of a nested form, nor of a dialog; nor, unless
    `hidden`, those in a hidden view.
    """
    rows: list[tuple[list[View], Union[FormRowView, FormView]]] = []
    for child in view.children_views:
        if not hidden and not child.is_visible:
            continue
        if isinstance(child, (FormRowView, FormView)):
            rows.append(([view], child))
        elif child._is_laid_out:  # noqa: SLF001 (View's hook for this)
            rows.extend(([view, *parents], row) for parents, row in _rows_in(child, hidden=hidden))
    return rows


def _failing_paths(form: FormView) -> list[list[View]]:
    """Get the views down to each failing row or form under `form`, in order, `form` first.

    A form fails with its message shown. A row in a hidden view counts for none.
    """
    paths: list[list[View]] = []
    if _shows_error(form.log_view):
        paths.append([form])
    for parents, row in _rows_in(form, hidden=False):
        if isinstance(row, FormView):
            paths.extend([*parents, *row_path] for row_path in _failing_paths(row))
        elif row.is_invalid:
            paths.append([*parents, row])
    return paths


def _is_shown(path: list[View]) -> bool:
    """Tell whether each view of `path` shows the next one."""
    return all(parent._shows_view(child) for parent, child in zip(path, path[1:]))  # noqa: SLF001 (View's hook for this)


@define_view
class GroupFormView(FormView):
    """A form in a box with a `title`, for example a group of related fields."""

    _renderer_key = "group_form"

    title: str = attrs.field(default="", metadata={UI_TEXT: True})


FormT = TypeVar("FormT", bound=FormView)
