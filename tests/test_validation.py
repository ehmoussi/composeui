"""Tests for the validation abstraction (roadmap item 5).

Before this, every form hand-rolled its own `_display_error_message`-style method
(see the pre-existing pattern still visible in git history for `tests/pipeform.py`
and `tests/textualform.py`). `LogMixin.set_validator`/`run_validator` cover a
single row validating itself into its own log; `FormView.add_validator`/`validate`
cover a form combining several independent cross-field checks into its shared
`log_view` - `PipeFormView` in `tests/pipeform.py` now uses both.
"""

from __future__ import annotations

import pytest

from composeui.core._views.base import finish_edit, take_typed
from composeui.core.view import (
    CONVERTER,
    FormInputView,
    FormIntInputView,
    FormView,
    LogType,
    MainView,
    VerticalView,
    child,
    define_view,
)


def test_set_validator_pushes_a_failing_message_to_the_rows_own_log() -> None:
    row = FormInputView()
    row.set_validator(lambda: "required" if row.text == "" else None, row.text_edited)

    row.text_edited.emit("")
    assert row.log_message == "required"
    assert row.log_type == LogType.ERROR


def test_set_validator_clears_the_log_once_the_check_passes() -> None:
    row = FormInputView()
    row.set_validator(lambda: "required" if row.text == "" else None, row.text_edited)
    row.text_edited.emit("")
    assert row.log_message == "required"

    row.text = "hi"
    row.text_edited.emit("hi")
    assert row.log_message == ""
    assert row.log_type == LogType.INFO


def test_set_validator_does_not_run_immediately() -> None:
    row = FormInputView()  # text == "" - would fail if run eagerly
    row.set_validator(lambda: "required" if row.text == "" else None, row.text_edited)
    assert row.log_message == ""  # untouched until the signal fires or run_validator() is called


def test_run_validator_can_be_connected_directly_to_a_no_argument_signal() -> None:
    row = FormInputView()
    row.set_validator(lambda: "required" if row.text == "" else None, row.editing_finished)

    row.editing_finished.emit()
    assert row.log_message == "required"


def test_row_validator_field_is_excluded_from_saved_state() -> None:
    row = FormInputView()
    row.set_validator(lambda: None, row.text_edited)
    data = CONVERTER.unstructure(row)
    assert "validator" not in data


def test_add_validator_combines_failing_messages_from_multiple_checks() -> None:
    form = FormView()
    form.add_validator(lambda: "first is wrong")
    form.add_validator(lambda: "second is wrong")

    form.validate()
    assert form.log_view.log_message == "- first is wrong\n- second is wrong"
    assert form.log_view.log_type == LogType.ERROR
    assert form.log_view.is_visible is True


def test_add_validator_checks_again_when_one_of_its_signals_fires() -> None:
    form = FormView()
    row = FormInputView()
    form.add_validator(lambda: "required" if row.text == "" else None, row.editing_finished)

    row.editing_finished.emit()
    assert form.log_view.log_message == "- required"
    assert form.log_view.is_visible is True

    row.text = "Main line"
    row.editing_finished.emit()
    assert form.log_view.is_visible is False


def test_validate_hides_the_log_once_every_validator_passes() -> None:
    form = FormView()
    should_fail = True
    form.add_validator(lambda: "broken" if should_fail else None)

    form.validate()
    assert form.log_view.is_visible is True

    should_fail = False
    form.validate()
    assert form.log_view.is_visible is False
    assert form.log_view.log_message == ""
    assert form.log_view.log_type == LogType.INFO


def test_add_validator_does_not_run_immediately() -> None:
    form = FormView()
    form.add_validator(lambda: "broken")  # would fail if run eagerly
    assert form.log_view.is_visible is False
    assert form.log_view.log_message == ""


def test_form_validators_are_excluded_from_saved_state() -> None:
    form = FormView()
    form.add_validator(lambda: "broken")
    data = CONVERTER.unstructure(form)
    assert "_validators" not in data
    assert "validators" not in data


def test_a_failing_check_flags_the_rows_it_names_until_it_passes() -> None:
    form = FormView()
    radius, width, length = FormInputView(), FormInputView(), FormInputView()
    fits, wide_enough = True, True
    form.add_validator(lambda: None if fits else "too big", rows=(radius, length))
    form.add_validator(lambda: None if wide_enough else "too thin", rows=(radius, width))

    fits, wide_enough = False, False
    form.validate()
    assert [row.has_form_error for row in (radius, width, length)] == [True, True, True]
    assert radius.is_invalid

    # the radius stays flagged while the other check naming it still fails
    fits = True
    form.validate()
    assert [row.has_form_error for row in (radius, width, length)] == [True, True, False]

    wide_enough = True
    form.validate()
    assert [row.is_invalid for row in (radius, width, length)] == [False, False, False]


def test_a_row_is_invalid_while_its_own_check_fails_too() -> None:
    row = FormInputView()
    row.set_validator(lambda: "required" if row.text == "" else None, row.text_edited)

    row.text_edited.emit("")
    assert row.is_invalid
    assert not row.has_form_error  # its own message, not its form's

    row.text = "hi"
    row.text_edited.emit("hi")
    assert not row.is_invalid


@define_view
class _Section(VerticalView):
    fins: FormIntInputView = child(FormIntInputView, minimum=5, value=3)


@define_view
class _SectionForm(FormView):
    section: _Section = child(_Section)


@define_view
class _OuterForm(FormView):
    inner: _SectionForm = child(_SectionForm)


def test_a_value_out_of_range_in_a_hidden_form_doesn_t_fail_the_form_around_it() -> None:
    form = _OuterForm()
    fins = form.inner.section.fins
    form.inner.is_visible = False

    fins.value = 4  # by code
    assert (fins.log_message, form.is_valid) == ("At least 5", True)

    form.inner.is_visible = True
    assert not form.is_valid


@pytest.mark.parametrize("field", ["is_visible", "is_enabled"])
@pytest.mark.parametrize("is_row", [True, False])
def test_a_value_out_of_range_that_the_user_can_t_change_doesn_t_fail_the_form(
    field: str, is_row: bool
) -> None:
    form = _SectionForm()
    fins = form.section.fins
    form.check()
    assert (form.is_valid, fins.log_message) == (False, "At least 5")

    view = fins if is_row else form.section
    setattr(view, field, False)
    assert (form.is_valid, fins.log_message) == (True, "")

    fins.minimum = 6
    assert form.is_valid
    form.check()
    assert (form.is_valid, fins.log_message) == (True, "")

    setattr(view, field, True)
    assert (form.is_valid, fins.log_message) == (False, "At least 6")


def test_a_message_that_the_app_wrote_in_a_row_stays_while_the_value_is_good() -> None:
    row = FormIntInputView(minimum=5, value=7)
    row.log_message = "From the last study"

    row.value = 6
    assert row.log_message == "From the last study"

    row.value = 3
    row.value = 8
    assert row.log_message == ""

    row.value = 3
    row.log_message = "From the last study"
    row.value = 8
    assert row.log_message == "From the last study"


def test_a_text_that_is_no_number_goes_with_the_value_that_code_sets() -> None:
    row = FormIntInputView()
    take_typed(row, None, is_unread=True)  # as its renderer tells it
    finish_edit(row)
    assert row.log_message == "Not a whole number"

    row.value = None

    assert row.log_message == ""


@pytest.mark.parametrize(
    "text", ["At least {min}", "At least {", "{}", "{minimum.real}", "{minimum:{maximum}}"]
)
def test_an_invalid_text_that_can_t_be_shown_is_refused_as_it_is_set(text: str) -> None:
    row = FormIntInputView(minimum=5, value=3)

    with pytest.raises(ValueError, match="it can only name"):
        row.invalid_text = text


@define_view
class _SectionMainView(MainView):
    form: _SectionForm = child(_SectionForm)


def test_the_message_of_a_value_refused_is_no_change_of_the_study() -> None:
    view = _SectionMainView()
    view._mark_saved()  # noqa: SLF001 (as a save does)

    view.form.section.fins.run_validator()

    assert view.form.section.fins.log_message == "At least 5"
    assert not view.has_unsaved_changes()


def test_a_new_study_shows_no_message_about_its_own_first_values() -> None:
    view = _SectionMainView()
    fins = view.form.section.fins
    view.form.check()
    assert fins.log_message == "At least 5"

    view.reset_state()

    assert (fins.value, fins.log_message) == (3, "")


def test_a_limit_moved_after_a_check_that_passes_fails_the_form() -> None:
    form = _SectionForm()
    fins = form.section.fins
    checked: list[bool] = []
    fins.set_validator(lambda: None, fins.editing_finished)
    fins.value = 6
    fins.checked.connect(lambda: checked.append(form.is_valid))
    fins.run_validator()

    fins.minimum = 7

    assert not form.is_valid
    assert checked == [True, False]  # what a dialog's OK follows


def test_a_disabled_row_shows_no_message_about_the_value_that_code_sets() -> None:
    row = FormIntInputView(minimum=5, value=7, is_enabled=False)

    row.value = 3
    assert row.log_message == ""

    row.is_enabled = True
    assert row.log_message == "At least 5"
