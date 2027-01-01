"""The rules of the fields that refuse a value, on every backend: the message, and what blocks."""

from __future__ import annotations

import datetime
from functools import partial
from typing import TYPE_CHECKING, NamedTuple, Optional, Union

import attrs
import pytest

from composeui.core.view import (
    CheckBoxView,
    CheckListView,
    ComboBoxView,
    DateInputView,
    DateRangeInputView,
    ExpanderView,
    FilePathInputView,
    FloatInputView,
    FloatRangeSliderView,
    FormDateInputView,
    FormDateRangeInputView,
    FormFloatInputView,
    FormIntInputView,
    FormParsedInputView,
    FormView,
    InputView,
    IntInputView,
    LabelView,
    MainView,
    MultiComboBoxView,
    Orientation,
    ParsedInputView,
    PasswordInputView,
    RadioGroupView,
    RangeSliderView,
    SelectionMode,
    SliderView,
    SplitterView,
    TableView,
    TabPage,
    TabView,
    TextAreaView,
    TreeNode,
    TreePath,
    TreeView,
    TypedFormDialogView,
    VerticalView,
    child,
    define_view,
)
from tests.contracts.support import row_part
from tests.memory import memory_mb, memory_text

if TYPE_CHECKING:
    from pathlib import Path

    from composeui.core.view import View
    from tests.contracts.driver import Driver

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
class _Code(InputView):
    text: str = attrs.field(
        default="", converter=str.strip, validator=attrs.validators.matches_re(".{0,4}")
    )


@define_view
class _Token(PasswordInputView):
    text: str = attrs.field(default="", validator=attrs.validators.matches_re(".{0,4}"))


@define_view
class _Notes(TextAreaView):
    text: str = attrs.field(default="", validator=attrs.validators.matches_re(".{0,4}"))


@define_view
class _Mesh(FilePathInputView):
    text: str = attrs.field(default="", validator=attrs.validators.matches_re(".{0,4}"))


@define_view
class _Place(InputView):
    text: str = attrs.field(default="", validator=attrs.validators.matches_re(r"(\d{5})?"))


@define_view
class _Size(IntInputView):
    value: Optional[int] = attrs.field(default=80, validator=attrs.validators.ge(10))


@define_view
class _Fins(IntInputView):
    value: Optional[int] = attrs.field(
        default=None, validator=attrs.validators.optional(attrs.validators.ge(10))
    )


def _not_before_june(_view: object, _attribute: object, value: Optional[datetime.date]) -> None:
    if value is None or value < _JUNE:
        msg = "a date from June on"
        raise ValueError(msg)


@define_view
class _Day(DateInputView):
    value: Optional[datetime.date] = attrs.field(default=_JUNE, validator=_not_before_june)


def _first_of_month(value: Optional[datetime.date]) -> datetime.date:
    return _JUNE if value is None else value.replace(day=1)


@define_view
class _Month(DateInputView):
    value: Optional[datetime.date] = attrs.field(default=_JUNE, converter=_first_of_month)


@define_view
class _Months(DateRangeInputView):
    value: tuple[Optional[datetime.date], Optional[datetime.date]] = attrs.field(
        default=(_JUNE, None), converter=lambda days: (_first_of_month(days[0]), days[1])
    )


def _not_the_first(
    _view: object,
    _attribute: object,
    value: tuple[Optional[datetime.date], Optional[datetime.date]],
) -> None:
    if value[0] == _JUNE:
        msg = "no trip leaves that day"
        raise ValueError(msg)


@define_view
class _Trip(DateRangeInputView):
    value: tuple[Optional[datetime.date], Optional[datetime.date]] = attrs.field(
        default=(datetime.date(2026, 6, 13), None),
        converter=lambda days: (days[0], days[1]),  # as the base's
        validator=_not_the_first,
    )


def _doubled(value: Optional[int]) -> Optional[int]:
    return None if value is None else 2 * value


@define_view
class _Pairs(IntInputView):
    """A field whose converter changes its own result, as one from millimeters to meters does."""

    value: Optional[int] = attrs.field(default=None, converter=_doubled)


@define_view
class _CheckedMainView(MainView):
    code: _Code = child(_Code)
    token: _Token = child(_Token)
    notes: _Notes = child(_Notes)
    mesh: _Mesh = child(_Mesh)
    place: _Place = child(_Place)
    size: _Size = child(_Size)
    fins: _Fins = child(_Fins)
    day: _Day = child(_Day, date_format="yyyy-MM-dd")
    month: _Month = child(_Month, date_format="yyyy-MM-dd")
    months: _Months = child(_Months, date_format="yyyy-MM-dd")
    pairs: _Pairs = child(_Pairs)
    trip: _Trip = child(_Trip, date_format="yyyy-MM-dd")


@define_view
class _RowsDialog(TypedFormDialogView[_Rows]):
    form: _Rows = child(_Rows)


@define_view
class _MainView(MainView):
    extension = ".rows"

    form: _Rows = child(_Rows)
    dialog: _RowsDialog = child(_RowsDialog)
    alone: _Alone = child(_Alone)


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
        field = row_part(row, "field")
        await driver.type(field, case.typed, part=case.part)
        assert row.log_message == ""  # the user may not have finished

        await driver.leave(field)
        assert driver.shown_text(field, part=case.part) == case.typed
        assert (row.value, driver.log_text(row_part(row, "log"))) == (case.value, case.message)
        assert not view.form.is_valid

        await driver.type(field, case.good, part=case.part)
        assert (row.log_message, view.form.is_valid) == ("", True)  # at once
        await driver.leave(field)
        assert driver.log_text(row_part(row, "log")) == ""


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
        await driver.type(row_part(row, "field"), "31/02/2026")
        await driver.leave(row_part(row, "field"))
        async with driver.by_code():
            row.date_format = "yyyy-MM-dd"
        assert driver.shown_text(row_part(row, "field")) == "31/02/2026"
        assert driver.log_text(row_part(row, "log")) == "Not a date"


@pytest.mark.asyncio
async def test_a_limit_that_code_moves_past_the_value_shows_its_message_at_once(
    driver: Driver,
) -> None:
    view = _MainView()
    fins = view.form.fins

    async with driver.open(view):
        async with driver.by_code():
            fins.minimum = 10
        assert (driver.shown_text(row_part(fins, "field")), fins.value) == ("7", 7)
        assert driver.log_text(row_part(fins, "log")) == "At least 10"

        async with driver.by_code():
            fins.minimum = 6
        assert driver.log_text(row_part(fins, "log")) == ""


@pytest.mark.asyncio
async def test_a_form_checked_as_the_user_types_refuses_the_value(driver: Driver) -> None:
    view = _MainView()
    fins = view.form.fins

    async with driver.open(view):
        await driver.type(row_part(fins, "field"), "3")
        assert view.form.is_valid
        async with driver.by_code():
            view.form.check()  # as the action of a shortcut does
        assert not view.form.is_valid
        assert driver.log_text(row_part(fins, "log")) == "At least 5"


@pytest.mark.asyncio
async def test_the_app_s_own_message_replaces_composeui_s_and_follows_the_limits(
    driver: Driver,
) -> None:
    view = _MainView()
    fins = view.form.fins
    fins.invalid_text = "From {minimum} to {maximum} fins"

    async with driver.open(view):
        await driver.type(row_part(fins, "field"), "3")
        await driver.leave(row_part(fins, "field"))
        assert driver.log_text(row_part(fins, "log")) == "From 5 to 200 fins"

        async with driver.by_code():
            fins.minimum = 4
        assert driver.log_text(row_part(fins, "log")) == "From 4 to 200 fins"
        async with driver.by_code():
            fins.invalid_text = ""
        assert driver.log_text(row_part(fins, "log")) == "At least 4"
        async with driver.by_code():
            view.set_language("fr")
        assert driver.log_text(row_part(fins, "log")) == "Au moins 4"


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
            await driver.type(row_part(fins, "field"), typed)
            await driver.leave(row_part(fins, "field"))
            assert driver.log_text(row_part(fins, "log")) == message

        await driver.type(row_part(fins, "field"), "3")
        await driver.leave(row_part(fins, "field"))
        async with driver.by_code():
            fins.minimum = 4
        assert driver.log_text(row_part(fins, "log")) == "An odd number doesn't fit"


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
        await driver.type(row_part(day, "field"), "31/02/2026")
        await driver.leave(row_part(day, "field"))
        await driver.type(row_part(days, "field"), "31/02/2026")  # not left: the edit goes on
        async with driver.by_code():
            view.load_state(tmp_path / "three.rows")
        assert driver.log_text(row_part(fins, "log")) == "At least 5"
        # the text that wasn't a date is gone, with its message
        assert (driver.shown_text(row_part(day, "field")), day.log_message) == ("01/06/2026", "")
        # so is the text half typed, where the study has the same value, none
        assert (driver.shown_text(row_part(days, "field")), days.log_message) == ("", "")

        async with driver.by_code():
            view.reset_state()
        assert (driver.log_text(row_part(fins, "log")), fins.value) == ("", 7)


@pytest.mark.asyncio
async def test_a_dialog_s_ok_is_disabled_while_a_field_refuses_its_value(driver: Driver) -> None:
    view = _MainView()
    dialog = view.dialog

    async with driver.open(view):
        async with driver.by_code():
            dialog.open()
        fins = row_part(dialog.form.fins, "field")
        await driver.type(fins, "3")
        await driver.leave(fins)
        assert (driver.log_text(row_part(dialog.form.fins, "log")), dialog.is_accept_enabled) == (
            "At least 5",
            False,
        )
        await driver.type(fins, "6")
        assert dialog.is_accept_enabled

        # a field that the user can no longer reach doesn't hold OK
        count = row_part(dialog.form.advanced.count, "field")
        await driver.type(count, "3")
        await driver.leave(count)
        assert not dialog.is_accept_enabled
        async with driver.by_code():
            dialog.form.advanced.is_visible = False
        assert dialog.is_accept_enabled


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["code", "token", "notes", "mesh"])
async def test_a_text_that_the_app_s_validator_refuses_goes_as_the_user_leaves_it(
    driver: Driver, caplog: pytest.LogCaptureFixture, name: str
) -> None:
    view = _CheckedMainView()
    field = getattr(view, name)
    heard: list[str] = []
    field.text_changed.connect(heard.append)
    field.text_edited.connect(heard.append)
    finished: list[str] = []
    field.editing_finished.connect(lambda: finished.append(field.text))

    async with driver.open(view):
        await driver.type(field, "A-12")
        await driver.type(field, "ZZZZZ")
        # the web's page shows it already, and the driver would load that page again
        assert driver.edits("ab") == ["ab"] or driver.shown_text(field) == "ZZZZZ"
        await driver.leave(field)
        kept = field.text
        assert kept in ("ZZZZ", "A-12")  # a key at a time, or posted at once
        if name != "token":
            assert driver.shown_text(field) == kept
        assert "ZZZZZ" not in heard
        assert finished == [kept]
        assert caplog.text.count(f"{type(field).__name__} refused the user's change") == 1
        assert ("ZZZZZ" in caplog.text) == (name != "token")  # a password stays out of the log

        await driver.type(field, "B-7")
        assert (field.text, heard[-1]) == ("B-7", "B-7")


@pytest.mark.asyncio
async def test_the_user_can_type_a_value_whose_first_keys_the_app_s_validator_refuses(
    driver: Driver, caplog: pytest.LogCaptureFixture
) -> None:
    view = _CheckedMainView()
    heard: list[str] = []
    view.day.text_changed.connect(heard.append)
    view.day.text_edited.connect(heard.append)

    async with driver.open(view):
        await driver.type(view.size, "25")
        await driver.type(view.place, "75001")
        await driver.type(view.day, "2026-06-02")
        await driver.leave(view.day)
        assert (view.size.value, view.place.text) == (25, "75001")
        assert view.day.value == datetime.date(2026, 6, 2)
        assert "refused" not in caplog.text

        await driver.type(view.size, "-")  # no number: the view refuses to hold none
        await driver.leave(view.size)
        assert (view.size.value, driver.shown_text(view.size)) == (25, "25")
        assert not driver.is_invalid(view.size)

        await driver.type(view.day, "tomorrow")  # no date: as for the number
        await driver.leave(view.day)
        assert driver.shown_text(view.day) == "2026-06-02"

        await driver.type(view.day, "2026-05-01")
        # the web's page shows it already, and the driver would load that page again
        assert driver.edits("ab") == ["ab"] or driver.shown_text(view.day) == "2026-05-01"
        await driver.leave(view.day)
        assert view.day.value == datetime.date(2026, 6, 2)
        assert driver.shown_text(view.day) == "2026-06-02"
        assert "2026-05-01" not in heard


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("name", "typed", "kept"),
    [("size", "5", "80"), ("fins", "5", ""), ("day", "tomorrow", "2026-06-01")],
)
async def test_the_edit_of_a_refused_value_ends_once_with_its_reason_in_the_log(
    driver: Driver, caplog: pytest.LogCaptureFixture, name: str, typed: str, kept: str
) -> None:
    view = _CheckedMainView()
    field = getattr(view, name)
    finished: list[object] = []
    field.editing_finished.connect(lambda: finished.append(field.value))
    before = field.value

    async with driver.open(view):
        await driver.type(field, typed)
        await driver.leave(field)
        assert (field.value, driver.shown_text(field)) == (before, kept)
        assert finished == [before]
        assert caplog.text.count(f"{type(field).__name__} refused the user's change") == 1


@pytest.mark.asyncio
async def test_a_refused_text_replaced_by_a_good_one_or_by_the_app_leaves_no_reason_in_the_log(
    driver: Driver, caplog: pytest.LogCaptureFixture
) -> None:
    view = _CheckedMainView()

    async with driver.open(view):
        for typed in ("75001", "7500", "75001"):  # the last one is the view's own again
            await driver.type(view.place, typed)
        await driver.leave(view.place)
        assert (view.place.text, driver.shown_text(view.place)) == ("75001", "75001")

        await driver.type(view.place, "7500")
        async with driver.by_code():
            view.place.text = "69001"
        await driver.leave(view.place)
        assert (view.place.text, driver.shown_text(view.place)) == ("69001", "69001")

        await driver.type(view.size, "5")
        async with driver.by_code():
            view.reset_state()  # New: the view has the same value again
        assert driver.shown_text(view.size) == "80"
        await driver.leave(view.size)

        await driver.type(view.trip, "2026-06-13")  # "2026-06-1", refused, is on its way
        await driver.leave(view.trip)
        assert driver.shown_text(view.trip) == "2026-06-13"
        assert "refused" not in caplog.text


def _raise_shared(_view: object, _attribute: object, value: bool) -> None:
    if value:
        raise _SHARED_ERROR


_SHARED_ERROR = KeyError("the same object at each refusal")


@define_view
class _Box(CheckBoxView):
    is_checked: bool = attrs.field(default=False, validator=_raise_shared)


@define_view
class _Level(SliderView):
    value: int = attrs.field(default=20, validator=attrs.validators.le(50))


@define_view
class _CutLevel(SliderView):
    value: int = attrs.field(default=20, converter=lambda value: min(value, 50))


@define_view
class _CutHours(RangeSliderView):
    value: tuple[int, int] = attrs.field(
        default=(8, 18), converter=lambda hours: (hours[0], min(hours[1], 20))
    )


@define_view
class _CutShares(FloatRangeSliderView):
    value: tuple[float, float] = attrs.field(
        default=(0.2, 0.4), converter=lambda shares: (shares[0], min(shares[1], 0.5))
    )


@define_view
class _SafeBox(CheckBoxView):
    is_checked: bool = attrs.field(default=False, converter=lambda _value: False)


#: what the app takes in place of the user's choice
_TAKEN = {"B": "D", "C": "D"}


@define_view
class _CutCombo(ComboBoxView[str]):
    value: Optional[str] = attrs.field(
        default="A", converter=lambda value: _TAKEN.get(value, value)
    )


@define_view
class _CutRadio(RadioGroupView[str]):
    value: Optional[str] = attrs.field(
        default="A", converter=lambda value: _TAKEN.get(value, value)
    )


def _letters() -> dict[str, str]:
    return {letter: letter for letter in "ACDB"}


def _not_b(_view: object, _attribute: object, value: object) -> None:
    if "B" in str(value) or value == [1]:
        msg = f"the app refuses {value}"
        raise ValueError(msg)


@define_view
class _Nodes(TreeView):
    selected: Optional[TreePath] = attrs.field(default=("A",), validator=_not_b)
    expanded: list[TreePath] = attrs.field(factory=list, validator=_not_b)


@define_view
class _Places(TableView):
    selected_rows: list[int] = attrs.field(factory=lambda: [0], validator=_not_b)


def _next_rows(rows: list[int]) -> list[int]:
    rows[:] = [min(row + 1, 2) for row in rows]  # in place: no new list
    return rows


@define_view
class _MovedPlaces(TableView):
    """The app takes the next row in place of the one that the user clicks."""

    selected_rows: list[int] = attrs.field(factory=list, converter=_next_rows)


def _first_two(rows: list[int]) -> list[int]:
    del rows[2:]  # in place: no new list
    return rows


@define_view
class _PairOfPlaces(TableView):
    """The app takes two rows at most."""

    selected_rows: list[int] = attrs.field(factory=list, converter=_first_two)


@define_view
class _PickedMainView(MainView):
    box: _Box = child(_Box, text="Closed")
    level: _Level = child(_Level, minimum=0, maximum=100)
    cut: _CutLevel = child(_CutLevel, minimum=0, maximum=100)
    hours: _CutHours = child(_CutHours, maximum=23)
    shares: _CutShares = child(_CutShares, maximum=1.0)
    nodes: _Nodes = child(
        _Nodes,
        nodes=[TreeNode("A"), TreeNode("B", (TreeNode("C"),))],
    )
    places: _Places = child(_Places, headers=["Place"], rows=[["Lyon"], ["Metz"]])


@define_view
class _ConvertedMainView(MainView):
    safe: _SafeBox = child(_SafeBox, text="Safe")
    combo: _CutCombo = child(_CutCombo, values=_letters())
    radio: _CutRadio = child(_CutRadio, values=_letters())


@pytest.mark.asyncio
async def test_what_the_user_picks_and_the_app_s_validator_refuses_goes_at_once(
    driver: Driver, caplog: pytest.LogCaptureFixture
) -> None:
    view = _PickedMainView()
    heard: list[object] = []
    view.box.toggled.connect(heard.append)
    view.level.value_changed.connect(heard.append)
    view.nodes.selection_changed.connect(heard.append)
    view.nodes.toggled.connect(lambda path, _is_expanded: heard.append(path))
    view.places.selection_changed.connect(heard.append)

    async with driver.open(view):
        for _ in range(2):  # the second one too
            await driver.toggle(view.box)
            assert (view.box.is_checked, driver.is_checked(view.box)) == (False, False)
        await driver.slide(view.level, "end")
        assert (view.level.value, driver.slider_text(view.level)) == (20, "20")
        await driver.toggle_node(view.nodes, ("B",))
        assert (view.nodes.expanded, driver.expanded_nodes(view.nodes)) == ([], [])
        await driver.select_node(view.nodes, ("B",))
        assert (view.nodes.selected, driver.selected_node(view.nodes)) == (("A",), ("A",))
        await driver.click_row(view.places, 1)
        assert (view.places.selected_rows, await driver.selected_positions(view.places)) == (
            [0],
            [0],
        )
        assert heard == []
        for name in ("_Box", "_Level", "_Nodes", "_Places"):
            assert f"{name} refused the user's change" in caplog.text


def _with_a(letters: list[str]) -> list[str]:
    return [*letters, "A"]


@define_view
class _NeededTeams(CheckListView[str]):
    """The app keeps A checked."""

    selected: list[str] = attrs.field(factory=list, converter=_with_a)


@define_view
class _NeededListedTeams(MultiComboBoxView[str]):
    selected: list[str] = attrs.field(factory=list, converter=_with_a)


@define_view
class _NeededMainView(MainView):
    teams: _NeededTeams = child(_NeededTeams, values=_letters(), selected=["C"])


@define_view
class _NeededListedMainView(MainView):
    teams: _NeededListedTeams = child(_NeededListedTeams, values=_letters(), selected=["C"])


@pytest.mark.asyncio
@pytest.mark.parametrize("main_view", [_NeededMainView, _NeededListedMainView])
async def test_a_check_that_the_app_s_converter_takes_back_is_shown_and_not_reported(
    driver: Driver, main_view: type[Union[_NeededMainView, _NeededListedMainView]]
) -> None:
    view = main_view()
    teams: Union[_NeededTeams, _NeededListedTeams] = view.teams
    heard: list[list[str]] = []
    teams.selected_changed.connect(heard.append)
    async with driver.open(view):
        await driver.check(teams, "A")  # unchecks it
        assert (teams.selected, heard) == (["A", "C"], [])
        assert driver.checks(teams) == [(name, name in "AC") for name in teams.values]
        await driver.check(teams, "C")
        assert (teams.selected, heard) == (["A"], [["A"]])


def _not_wanted(_view: object, _attribute: object, value: object) -> None:
    if "B" in str(value):
        msg = f"the app refuses {value}"
        raise ValueError(msg)


@define_view
class _Teams(CheckListView[str]):
    selected: list[str] = attrs.field(factory=list, converter=list, validator=_not_wanted)
    search: str = attrs.field(default="", validator=_not_wanted)


@define_view
class _ListedTeams(MultiComboBoxView[str]):
    selected: list[str] = attrs.field(factory=list, converter=list, validator=_not_wanted)
    search: str = attrs.field(default="", validator=_not_wanted)


@define_view
class _TeamsMainView(MainView):
    teams: _Teams = child(_Teams, values=_letters(), has_search=True, has_check_all=True)


@define_view
class _ListedTeamsMainView(MainView):
    teams: _ListedTeams = child(
        _ListedTeams, values=_letters(), has_search=True, has_check_all=True
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("main_view", [_TeamsMainView, _ListedTeamsMainView])
async def test_a_choice_of_several_goes_back_when_the_app_refuses_a_check_or_a_search(
    driver: Driver,
    caplog: pytest.LogCaptureFixture,
    main_view: type[Union[_TeamsMainView, _ListedTeamsMainView]],
) -> None:
    view = main_view()
    teams: Union[_Teams, _ListedTeams] = view.teams
    heard: list[list[str]] = []
    teams.selected_changed.connect(heard.append)
    before = [(label, label == "A") for label in teams.values]
    async with driver.open(view):
        await driver.check(teams, "A")
        for _ in range(2):  # the second one too
            await driver.check(teams, "B")
            assert (teams.selected, driver.checks(teams)) == (["A"], before)
        await driver.check_all(teams)  # B too
        assert (teams.selected, driver.checks(teams)) == (["A"], before)
        assert driver.check_all_state(teams) is None
        refusals = len(caplog.records)
        assert refusals == 3
        await driver.search(teams, "B")
        assert (teams.search, driver.checks(teams)) == ("", before)
        assert len(caplog.records) > refusals
        assert heard == [["A"]]


def _keeps_a_filter(view: TableView, _attribute: object, filters: dict[int, str]) -> None:
    if filters == {} and getattr(view, "filters", {}) != {}:
        msg = "the app keeps a filter"
        raise ValueError(msg)
    _not_wanted(view, _attribute, filters)


@define_view
class _Towns(TableView):
    selected_rows: list[int] = attrs.field(factory=list, validator=attrs.validators.max_len(1))
    filters: dict[int, str] = attrs.field(factory=dict, validator=_keeps_a_filter)


@define_view
class _TownsMainView(MainView):
    towns: _Towns = child(
        _Towns,
        headers=["Town", "Country"],
        rows=[["Lyon", "France"], ["Lille", "France"], ["Liège", "Belgium"]],
        filterable_columns=[0, 1],
        selection_mode=SelectionMode.MULTIPLE,
    )


@pytest.mark.asyncio
async def test_a_table_goes_back_when_the_app_refuses_a_range_or_a_filter(
    driver: Driver,
) -> None:
    view = _TownsMainView()
    towns = view.towns
    heard: list[list[int]] = []
    towns.selection_changed.connect(heard.append)
    async with driver.open(view):
        await driver.click_row(towns, 0)
        await driver.click_row(towns, 2, extends=True)
        assert (towns.selected_rows, await driver.selected_positions(towns)) == ([0], [0])
        assert heard == [[0]]

        await driver.add_filter(towns, "Country", "Belgium")
        assert (towns.filters, driver.filter_chips(towns)) == ({}, [])


@pytest.mark.asyncio
async def test_a_table_keeps_its_filters_when_the_app_refuses_their_removal(
    driver: Driver,
) -> None:
    view = _TownsMainView()
    towns = view.towns
    async with driver.open(view):
        await driver.add_filter(towns, "Town", "li")
        await driver.add_filter(towns, "Country", "fr")
        await driver.clear_filters(towns)
        assert towns.filters == {0: "li", 1: "fr"}
        assert driver.filter_chips(towns) == ["Town: li", "Country: fr"]
        await driver.remove_filter(towns, "Country: fr")
        await driver.remove_filter(towns, "Town: li")
        assert (towns.filters, driver.filter_chips(towns)) == ({0: "li"}, ["Town: li"])


def _shows(driver: Driver, choice: View, label: str) -> bool:
    return driver.chosen(choice) == label


@pytest.mark.asyncio
async def test_a_value_that_the_app_s_converter_changes_shows_and_is_reported_as_changed(
    driver: Driver,
) -> None:
    levels: list[int] = []
    toggles: list[bool] = []
    picks: list[tuple[str, Optional[str]]] = []
    texts: list[str] = []
    days: list[object] = []
    view = _PickedMainView()
    view.cut.value_changed.connect(levels.append)
    picked = _ConvertedMainView()
    picked.safe.toggled.connect(toggles.append)
    picked.combo.value_changed.connect(lambda value: picks.append(("combo", value)))
    picked.radio.value_changed.connect(lambda value: picks.append(("radio", value)))
    typed = _CheckedMainView()
    typed.code.text_changed.connect(texts.append)
    typed.code.text_edited.connect(texts.append)
    typed.month.value_changed.connect(days.append)
    typed.months.value_changed.connect(days.append)

    async with driver.open(view):
        for _ in range(2):  # past the limit again: the same value
            await driver.slide(view.cut, "end")
            assert (view.cut.value, driver.slider_text(view.cut), levels) == (50, "50", [50])

    async with driver.open(picked):
        await driver.toggle(picked.safe)
        assert (picked.safe.is_checked, driver.is_checked(picked.safe)) == (False, False)
        assert toggles == []
        for choice in (picked.combo, picked.radio):
            for letter in ("C", "B"):  # each taken as "D", the choice already made for "B"
                await driver.pick(choice, letter)
                # Textual tells of the pick in later messages
                await driver.wait_until(partial(_shows, driver, choice, "D"))
                assert choice.value == "D"
        assert picks == [("combo", "D"), ("radio", "D")]

    async with driver.open(typed):
        await driver.type(typed.code, " B-7")
        await driver.leave(typed.code)
        assert (typed.code.text, driver.shown_text(typed.code)) == ("B-7", "B-7")
        assert all(text == text.strip() for text in texts)
        assert texts.count("B-7") == 2  # one of each signal

        await driver.type(typed.month, "2026-06-02")
        await driver.leave(typed.month)
        assert (driver.shown_text(typed.month), days) == ("2026-06-01", [])
        await driver.type(typed.months, "2026-06-02")
        await driver.leave(typed.months)
        assert (driver.shown_text(typed.months), days) == ("2026-06-01", [])

        for number, converted in ((7, 14), (8, 16)):  # once: not 28
            await driver.type(typed.pairs, str(number))
            if number == 8:
                await driver.enter(typed.pairs)
            await driver.leave(typed.pairs)
            assert typed.pairs.value == converted
            assert driver.shown_text(typed.pairs) == str(converted)


@pytest.mark.asyncio
async def test_a_range_slider_shows_and_reports_the_range_that_the_app_s_converter_gives(
    driver: Driver,
) -> None:
    view = _PickedMainView()
    ends: list[tuple[float, float]] = []
    view.hours.value_changed.connect(ends.append)
    view.shares.value_changed.connect(ends.append)

    async with driver.open(view):
        for _ in range(2):  # past the limit again: the same range
            await driver.slide(view.hours, "end")
            await driver.slide(view.shares, "end")
            assert driver.slider_text(view.hours) == "8 \u2013 20"
            assert driver.slider_text(view.shares) == "0.2 \u2013 0.5"
            assert ends == [view.hours.value, view.shares.value] == [(8, 20), (0.2, 0.5)]


@define_view
class _MovedMainView(MainView):
    places: _MovedPlaces = child(
        _MovedPlaces, headers=["Place"], rows=[["Lyon"], ["Metz"], ["Nice"]]
    )
    pair: _PairOfPlaces = child(
        _PairOfPlaces,
        headers=["Place"],
        rows=[["Lyon"], ["Metz"], ["Nice"]],
        selection_mode=SelectionMode.MULTIPLE,
    )


@pytest.mark.asyncio
async def test_a_table_shows_and_reports_the_rows_that_the_app_s_converter_selects(
    driver: Driver,
) -> None:
    view = _MovedMainView()
    heard: list[list[int]] = []

    def hear(rows: list[int]) -> None:
        heard.append(list(rows))
        rows.clear()  # the list is the callback's own

    view.places.selection_changed.connect(hear)
    view.pair.selection_changed.connect(hear)

    async with driver.open(view):
        for clicked, selected in ((1, 2), (1, 2), (0, 1)):  # the second click changes nothing
            await driver.click_row(view.places, clicked)
            assert await driver.selected_positions(view.places) == [selected]
            assert view.places.selected_rows == [selected]

        await driver.click_row(view.pair, 0)
        for _ in range(2):  # the second Shift+click changes nothing
            await driver.click_row(view.pair, 2, extends=True)
            assert await driver.selected_positions(view.pair) == [0, 1]
        assert heard == [[2], [1], [0], [0, 1]]


@define_view
class _Roots(TreeView):
    """The app takes the top-level node over the one that the user clicks, and no node for E."""

    selected: Optional[TreePath] = attrs.field(
        default=None, converter=lambda path: None if path in (None, ("E",)) else path[:1]
    )


@define_view
class _RootsMainView(MainView):
    roots: _Roots = child(
        _Roots,
        nodes=[TreeNode("A"), TreeNode("B", (TreeNode("C"), TreeNode("D"))), TreeNode("E")],
        expanded=[("B",)],
    )


@pytest.mark.asyncio
async def test_a_tree_shows_and_reports_the_node_that_the_app_s_converter_selects(
    driver: Driver,
) -> None:
    view = _RootsMainView()
    heard: list[TreePath] = []
    view.roots.selection_changed.connect(heard.append)

    async with driver.open(view):
        for clicked, selected in ((("B", "C"), "B"), (("B", "D"), "B"), (("A",), "A")):
            await driver.select_node(view.roots, clicked)
            assert driver.selected_node(view.roots) == view.roots.selected == (selected,)
        await driver.select_node(view.roots, ("E",))
        assert driver.selected_node(view.roots) is view.roots.selected is None
        assert heard == [("B",), ("A",)]  # no node to report


@define_view
class _Note(VerticalView):
    text: LabelView = child(LabelView, text="A note")


@define_view
class _OpenNote(ExpanderView):
    """The app keeps it expanded."""

    is_expanded: bool = attrs.field(default=True, converter=lambda _value: True)
    text: LabelView = child(LabelView, text="Read me")


def _quarters(sizes: list[int]) -> list[int]:
    sizes[:] = [round(4 * size / sum(sizes)) for size in sizes]  # in place: no new list
    return sizes


def _last_but_c(paths: list[TreePath]) -> list[TreePath]:
    paths[:] = [path for path in paths if path != ("C",)][-1:]  # in place: no new list
    return paths


@define_view
class _EvenPanes(SplitterView):
    """The app gives each pane a quarter of the width, or a multiple of it."""

    sizes: list[int] = attrs.field(
        factory=lambda: [1, 1],
        converter=_quarters,
    )
    left: _Note = child(_Note)
    right: _Note = child(_Note)


@define_view
class _EvenRows(_EvenPanes):
    """The same, one pane above the other."""

    orientation = Orientation.VERTICAL


@define_view
class _EvenRowsMainView(MainView):
    panes: _EvenRows = child(_EvenRows)


def _first_in_tens(sizes: list[int]) -> list[int]:
    return sizes if sizes[0] % 10 == 0 else [30, 40, 30]


@define_view
class _FirstInTens(SplitterView):
    """The app takes the sizes whose first pane has 10, 20, 30 % and so on, else its own."""

    sizes: list[int] = attrs.field(factory=lambda: [30, 40, 30], converter=_first_in_tens)
    left: _Note = child(_Note)
    middle: _Note = child(_Note)
    right: _Note = child(_Note)


@define_view
class _FirstInTensMainView(MainView):
    panes: _FirstInTens = child(_FirstInTens)


@define_view
class _Step(TabPage):
    text: LabelView = child(LabelView, text="A step")


@define_view
class _Steps(TabView):
    """The app shows the third tab in place of the second."""

    current_index: int = attrs.field(default=0, converter=lambda index: 2 if index == 1 else index)
    first: _Step = child(_Step, title="First")
    second: _Step = child(_Step, title="Second")
    third: _Step = child(_Step, title="Third")


@define_view
class _OneOpen(TreeView):
    """The app keeps at most one node expanded, the last, and never the node "C"."""

    expanded: list[TreePath] = attrs.field(factory=list, converter=_last_but_c)
    search: str = attrs.field(default="", converter=lambda text: text.lstrip("#"))


@define_view
class _LaidOutMainView(MainView):
    note: _OpenNote = child(_OpenNote, title="Note")
    panes: _EvenPanes = child(_EvenPanes)
    steps: _Steps = child(_Steps)
    nodes: _OneOpen = child(
        _OneOpen, nodes=[TreeNode(label, (TreeNode("leaf"),)) for label in "ABC"], has_search=True
    )


@pytest.mark.asyncio
async def test_an_expander_that_the_app_keeps_expanded_stays_so_and_reports_nothing(
    driver: Driver,
) -> None:
    view = _LaidOutMainView()
    heard: list[bool] = []
    view.note.toggled.connect(heard.append)

    async with driver.open(view):
        for _ in range(2):  # the second one too
            await driver.click_expander(view.note)
            assert driver.expander_title(view.note) == ("Note", True)
        assert (view.note.is_expanded, heard) == (True, [])


@pytest.mark.asyncio
async def test_a_splitter_shows_and_reports_the_sizes_that_the_app_s_converter_gives(
    driver: Driver,
) -> None:
    view = _LaidOutMainView()
    heard: list[list[int]] = []
    view.panes.resized.connect(heard.append)

    async with driver.open(view):
        await driver.drag_border(view.panes, 0, 20)  # to 70 %
        assert driver.pane_shares(view.panes) == pytest.approx([75, 25], abs=2)
        await driver.drag_border(view.panes, 0, 5)  # back to the same quarter
        assert driver.pane_shares(view.panes) == pytest.approx([75, 25], abs=2)
        assert (view.panes.sizes, heard) == ([3, 1], [[3, 1]])
        assert heard[0] is not view.panes.sizes  # the callback's own list


@pytest.mark.asyncio
@pytest.mark.parametrize("main_view", [_LaidOutMainView, _EvenRowsMainView])
async def test_a_key_moves_a_splitter_s_border_to_the_next_sizes_of_the_app_s_converter(
    driver: Driver, main_view: type[_LaidOutMainView | _EvenRowsMainView]
) -> None:
    view = main_view()
    heard: list[list[int]] = []
    view.panes.resized.connect(heard.append)

    async with driver.open(view):
        # a key moves it by a few percent, which the app's quarters round back
        await driver.press_border(view.panes, 0, 1)
        assert driver.pane_shares(view.panes) == pytest.approx([75, 25], abs=5)
        await driver.press_border(view.panes, 0, 1)  # the next quarter leaves the right pane none
        assert driver.pane_shares(view.panes) == pytest.approx([75, 25], abs=5)
        assert (view.panes.sizes, heard) == ([3, 1], [[3, 1]])

        for shares in ([50, 50], [25, 75]):
            await driver.press_border(view.panes, 0, -1)
            assert driver.pane_shares(view.panes) == pytest.approx(shares, abs=5)
        assert (view.panes.sizes, heard[1:]) == ([1, 3], [[2, 2], [1, 3]])


@pytest.mark.asyncio
async def test_a_key_past_the_app_s_rounding_moves_only_the_panes_beside_the_border(
    driver: Driver,
) -> None:
    view = _FirstInTensMainView()

    async with driver.open(view):
        await driver.press_border(view.panes, 0, 1)
        assert view.panes.sizes == pytest.approx([40, 30, 30], abs=1)
        assert driver.pane_shares(view.panes) == pytest.approx([40, 30, 30], abs=2)


@pytest.mark.asyncio
async def test_tabs_show_and_report_the_tab_that_the_app_s_converter_picks(driver: Driver) -> None:
    view = _LaidOutMainView()
    heard: list[int] = []
    view.steps.current_changed.connect(heard.append)

    async with driver.open(view):
        for _ in range(2):  # the second one changes nothing
            await driver.click_tab(view.steps, "Second")
            assert driver.tabs(view.steps) == ["First", "Second", "> Third"]
            assert driver.shown_lines(view.steps.third) == [["A step"]]
        assert (view.steps.current_index, heard) == (2, [2])


@pytest.mark.asyncio
async def test_a_tree_shows_the_nodes_that_the_app_s_converter_leaves_expanded(
    driver: Driver,
) -> None:
    view = _LaidOutMainView()
    heard: list[tuple[TreePath, bool]] = []
    view.nodes.toggled.connect(lambda path, is_expanded: heard.append((path, is_expanded)))

    async with driver.open(view):
        for label, expanded in (("A", "A"), ("B", "B"), ("C", "B")):
            await driver.toggle_node(view.nodes, (label,))
            assert driver.expanded_nodes(view.nodes) == view.nodes.expanded == [(expanded,)]
        await driver.toggle_node(view.nodes, ("B",))
        assert driver.expanded_nodes(view.nodes) == view.nodes.expanded == []
        assert heard == [(("A",), True), (("B",), True), (("B",), False)]


@pytest.mark.asyncio
async def test_a_tree_finds_the_nodes_of_the_search_that_the_app_s_converter_gives(
    driver: Driver,
) -> None:
    view = _LaidOutMainView()

    async with driver.open(view):
        await driver.search(view.nodes, "#leaf")
        assert (view.nodes.search, driver.tree_note(view.nodes)) == ("leaf", None)
