"""The rules of the fields that refuse a value, on every backend: the message, and what blocks."""

from __future__ import annotations

import datetime
from typing import TYPE_CHECKING, Any, NamedTuple, Optional

import pytest

from composeui.core.view import (
    DateInputView,
    DateRangeInputView,
    FloatInputView,
    FormDateInputView,
    FormDateRangeInputView,
    FormFloatInputView,
    FormIntInputView,
    FormParsedInputView,
    FormView,
    IntInputView,
    MainView,
    ParsedInputView,
    TypedFormDialogView,
    VerticalView,
    child,
    define_view,
)
from tests.memory import memory_mb, memory_text

if TYPE_CHECKING:
    from pathlib import Path

    from tests.contracts.support import Driver

_JUNE = datetime.date(2026, 6, 1)


@define_view
class _Advanced(VerticalView):
    count: FormIntInputView = child(FormIntInputView, minimum=5, value=7)


@define_view
class _Rows(FormView):
    fins: FormIntInputView = child(FormIntInputView, minimum=5, maximum=200, value=7)
    advanced: _Advanced = child(_Advanced)
    gap: FormFloatInputView = child(FormFloatInputView, minimum=0.0, maximum=2.5, value=1.5)
    day: FormDateInputView = child(
        FormDateInputView, minimum=_JUNE, value=_JUNE, date_format="dd/MM/yyyy"
    )
    days: FormDateRangeInputView = child(
        FormDateRangeInputView, maximum=_JUNE, date_format="dd/MM/yyyy"
    )
    memory: FormParsedInputView[int] = child(
        FormParsedInputView, parse=memory_mb, format=memory_text, value=4096
    )


@define_view
class _Alone(VerticalView):
    fins: IntInputView = child(IntInputView, minimum=5, value=7, tooltip="Of the heatsink")
    gap: FloatInputView = child(FloatInputView, maximum=2.5, value=1.5, unit="mm")
    day: DateInputView = child(DateInputView, minimum=_JUNE, value=_JUNE)
    days: DateRangeInputView = child(DateRangeInputView, minimum=_JUNE)
    memory: ParsedInputView[int] = child(ParsedInputView, parse=memory_mb, format=memory_text)


@define_view
class _RowsDialog(TypedFormDialogView[_Rows]):
    form: _Rows = child(_Rows)


@define_view
class _MainView(MainView):
    extension = ".rows"

    form: _Rows = child(_Rows)
    dialog: _RowsDialog = child(_RowsDialog)
    alone: _Alone = child(_Alone)


def _part(row: Any, name: str) -> Any:
    """Get the part `name` of a form row, as a view that a driver works alone."""

    class _Part(NamedTuple):
        renderer: Any

    return _Part(row.renderer.get_renderer(name))


class _Refused(NamedTuple):
    name: str  # of the row
    typed: str
    value: object  # what the app gets
    message: str
    good: str  # a text that the field takes
    part: int = 0


_REFUSED = [
    _Refused("fins", "3", 3, "At least 5", "6"),
    _Refused("fins", "201", 201, "At most 200", "200"),
    _Refused("fins", "-", None, "Not a whole number", "5"),
    _Refused("gap", "-1.5", -1.5, "At least 0", "0"),
    _Refused("gap", "2.6", 2.6, "At most 2.5", "2.5"),
    _Refused("gap", "1e", None, "Not a number", "1"),
    _Refused("day", "31/05/2026", datetime.date(2026, 5, 31), "01/06/2026 or later", "02/06/2026"),
    _Refused("day", "31/02/2026", None, "Not a date", "02/06/2026"),
    _Refused(
        "days",
        "02/06/2026",
        (None, datetime.date(2026, 6, 2)),
        "01/06/2026 or earlier",
        "01/06/2026",
        part=1,
    ),
    _Refused("days", "31/02/2026", (None, None), "Not a date", "01/02/2026"),
    _Refused("memory", "4 XB", None, "Not a valid value", "4 GB"),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("case", _REFUSED, ids=lambda case: f"{case.name}-{case.typed}")
async def test_a_value_refused_stays_with_a_message_once_the_user_has_finished(
    driver: Driver, case: _Refused
) -> None:
    view = _MainView()
    row = getattr(view.form, case.name)

    async with driver.open(view):
        field = _part(row, "field")
        await driver.type(field, case.typed, part=case.part)
        assert row.log_message == ""  # the user may not have finished

        await driver.leave(field)
        assert driver.shown_text(field, part=case.part) == case.typed
        assert (row.value, driver.log_text(_part(row, "log"))) == (case.value, case.message)
        assert not view.form.is_valid

        await driver.type(field, case.good, part=case.part)
        assert (row.log_message, view.form.is_valid) == ("", True)  # at once
        await driver.leave(field)
        assert driver.log_text(_part(row, "log")) == ""


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("name", "typed", "good"),
    [
        ("fins", "3", "6"),
        ("gap", "1e", "1"),
        ("day", "2026-05-31", "2026-06-02"),
        ("days", "2026-05-31", "2026-06-02"),
        ("memory", "4 XB", "4 GB"),
    ],
)
async def test_a_field_outside_a_form_shows_as_invalid_without_a_message(
    driver: Driver, name: str, typed: str, good: str
) -> None:
    view = _MainView()
    field = getattr(view.alone, name)
    view.alone.day.date_format = view.alone.days.date_format = "yyyy-MM-dd"

    async with driver.open(view):
        await driver.type(field, typed)
        await driver.leave(field)
        assert (driver.shown_text(field), driver.is_invalid(field)) == (typed, True)
        assert driver.tooltip(field) == field.tooltip

        await driver.type(field, good)
        assert not driver.is_invalid(field)  # at once
        await driver.type(field, typed)
        await driver.leave(field)
        assert driver.is_invalid(field)

        async with driver.by_code():
            field.value = (None, None) if name == "days" else None
        # also a text that gave no value already
        assert (driver.shown_text(field), driver.is_invalid(field)) == ("", False)


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["day", "days"])
async def test_a_text_that_is_no_date_stays_as_the_format_changes(
    driver: Driver, name: str
) -> None:
    view = _MainView()
    row = getattr(view.form, name)

    async with driver.open(view):
        await driver.type(_part(row, "field"), "31/02/2026")
        await driver.leave(_part(row, "field"))
        async with driver.by_code():
            row.date_format = "yyyy-MM-dd"
        assert driver.shown_text(_part(row, "field")) == "31/02/2026"
        assert driver.log_text(_part(row, "log")) == "Not a date"


@pytest.mark.asyncio
async def test_a_limit_that_code_moves_past_the_value_shows_its_message_at_once(
    driver: Driver,
) -> None:
    view = _MainView()
    fins = view.form.fins

    async with driver.open(view):
        async with driver.by_code():
            fins.minimum = 10
        assert (driver.shown_text(_part(fins, "field")), fins.value) == ("7", 7)
        assert driver.log_text(_part(fins, "log")) == "At least 10"

        async with driver.by_code():
            fins.minimum = 6
        assert driver.log_text(_part(fins, "log")) == ""


@pytest.mark.asyncio
async def test_a_form_checked_as_the_user_types_refuses_the_value(driver: Driver) -> None:
    view = _MainView()
    fins = view.form.fins

    async with driver.open(view):
        await driver.type(_part(fins, "field"), "3")
        assert view.form.is_valid
        async with driver.by_code():
            view.form.check()  # as the action of a shortcut does
        assert not view.form.is_valid
        assert driver.log_text(_part(fins, "log")) == "At least 5"


@pytest.mark.asyncio
async def test_the_app_s_own_message_replaces_composeui_s_and_follows_the_limits(
    driver: Driver,
) -> None:
    view = _MainView()
    fins = view.form.fins
    fins.invalid_text = "From {minimum} to {maximum} fins"

    async with driver.open(view):
        await driver.type(_part(fins, "field"), "3")
        await driver.leave(_part(fins, "field"))
        assert driver.log_text(_part(fins, "log")) == "From 5 to 200 fins"

        async with driver.by_code():
            fins.minimum = 4
        assert driver.log_text(_part(fins, "log")) == "From 4 to 200 fins"
        async with driver.by_code():
            fins.invalid_text = ""
        assert driver.log_text(_part(fins, "log")) == "At least 4"
        async with driver.by_code():
            view.set_language("fr")
        assert driver.log_text(_part(fins, "log")) == "Au moins 4"


@pytest.mark.asyncio
async def test_the_app_s_check_comes_before_the_field_s_own(driver: Driver) -> None:
    view = _MainView()
    fins = view.form.fins

    def check() -> Optional[str]:
        return "An odd number doesn't fit" if (fins.value or 0) % 2 == 1 else None

    fins.set_validator(check, fins.editing_finished)

    async with driver.open(view):
        for typed, message in [
            ("3", "An odd number doesn't fit"),
            ("4", "At least 5"),
            ("6", ""),
        ]:
            await driver.type(_part(fins, "field"), typed)
            await driver.leave(_part(fins, "field"))
            assert driver.log_text(_part(fins, "log")) == message

        await driver.type(_part(fins, "field"), "3")
        await driver.leave(_part(fins, "field"))
        async with driver.by_code():
            fins.minimum = 4
        assert driver.log_text(_part(fins, "log")) == "An odd number doesn't fit"


@pytest.mark.asyncio
async def test_a_study_opened_shows_the_message_of_a_value_refused_and_new_none(
    driver: Driver, tmp_path: Path
) -> None:
    saved = _MainView()
    saved.form.fins.value = 3
    saved.save_state(tmp_path / "three.rows")
    view = _MainView()
    fins, day, days = view.form.fins, view.form.day, view.form.days

    async with driver.open(view):
        await driver.type(_part(day, "field"), "31/02/2026")
        await driver.leave(_part(day, "field"))
        await driver.type(_part(days, "field"), "31/02/2026")  # not left: the edit goes on
        async with driver.by_code():
            view.load_state(tmp_path / "three.rows")
        assert driver.log_text(_part(fins, "log")) == "At least 5"
        # the text that wasn't a date is gone, with its message
        assert (driver.shown_text(_part(day, "field")), day.log_message) == ("01/06/2026", "")
        # so is the text half typed, where the study has the same value, none
        assert (driver.shown_text(_part(days, "field")), days.log_message) == ("", "")

        async with driver.by_code():
            view.reset_state()
        assert (driver.log_text(_part(fins, "log")), fins.value) == ("", 7)


@pytest.mark.asyncio
async def test_a_dialog_s_ok_is_disabled_while_a_field_refuses_its_value(driver: Driver) -> None:
    view = _MainView()
    dialog = view.dialog

    async with driver.open(view):
        async with driver.by_code():
            dialog.open()
        fins = _part(dialog.form.fins, "field")
        await driver.type(fins, "3")
        await driver.leave(fins)
        assert (driver.log_text(_part(dialog.form.fins, "log")), dialog.is_accept_enabled) == (
            "At least 5",
            False,
        )
        await driver.type(fins, "6")
        assert dialog.is_accept_enabled

        # a field that the user can no longer reach doesn't hold OK
        count = _part(dialog.form.advanced.count, "field")
        await driver.type(count, "3")
        await driver.leave(count)
        assert not dialog.is_accept_enabled
        async with driver.by_code():
            dialog.form.advanced.is_visible = False
        assert dialog.is_accept_enabled
