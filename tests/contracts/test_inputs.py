"""The rules of the text, number, date and path fields on every backend."""

from __future__ import annotations

import datetime
import logging
import math
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

import pytest
from attrs import Factory

from composeui.core.reload import save_reloaded_state
from composeui.core.view import (
    DateInputView,
    DateRangeInputView,
    FilePathInputView,
    FloatInputView,
    FolderPathInputView,
    FormPasswordInputView,
    FormRowView,
    FormView,
    InputView,
    IntInputView,
    MainView,
    ParsedInputView,
    PasswordInputView,
    SavePathInputView,
    TextAreaView,
    TextEditorView,
    child,
    define_view,
)
from tests.contracts.support import row_part
from tests.memory import memory_mb, memory_text
from tests.ranges import FIRST_DAY, LAST_DAY

if TYPE_CHECKING:
    from collections.abc import Callable

    from tests.contracts.driver import Driver


@define_view
class _FieldsMainView(MainView):
    name: InputView = Factory(InputView)
    # with a unit, which the text the field reports never holds
    ratio: FloatInputView = Factory(lambda: FloatInputView(unit="kg"))
    count: IntInputView = Factory(lambda: IntInputView(unit="°"))
    # bounded, as an app's date mostly is: a field cleared has both bounds
    day: DateInputView = Factory(
        lambda: DateInputView(
            minimum=datetime.date(2026, 1, 1), maximum=datetime.date(2026, 12, 31)
        )
    )
    path: FilePathInputView = Factory(FilePathInputView)
    notes: TextAreaView = Factory(TextAreaView)
    memory: ParsedInputView[int] = Factory(
        lambda: ParsedInputView(parse=memory_mb, format=memory_text)
    )
    folder: FolderPathInputView = Factory(FolderPathInputView)
    report: SavePathInputView = Factory(lambda: SavePathInputView(extensions={"PDF": (".pdf",)}))
    deck: TextEditorView = Factory(TextEditorView)


def _set_name(view: _FieldsMainView) -> None:
    view.name.text = "Ada"


def _set_ratio(view: _FieldsMainView) -> None:
    view.ratio.value = 2.5
    view.ratio.unit = "g"


def _set_count(view: _FieldsMainView) -> None:
    view.count.value = 3
    view.count.unit = "rad"


def _set_day(view: _FieldsMainView) -> None:
    view.day.value = datetime.date(2026, 1, 2)
    view.day.date_format = "dd/MM/yyyy"  # the text shown again, in the new format


def _set_path(view: _FieldsMainView) -> None:
    view.path.text = "flows.csv"


def _set_notes(view: _FieldsMainView) -> None:
    view.notes.text = "One\nline each"


def _set_deck(view: _FieldsMainView) -> None:
    view.deck.text = "P actions make_etude\nF comm study.comm D 1"


def _set_memory(view: _FieldsMainView) -> None:
    view.memory.value = 4096


def _set_folder(view: _FieldsMainView) -> None:
    view.folder.text = "runs"


def _set_report(view: _FieldsMainView) -> None:
    view.report.text = "summary.pdf"


class _Case(NamedTuple):
    name: str  # of the field
    set_by_code: Callable[[_FieldsMainView], None]
    typed: str
    read: Callable[[_FieldsMainView], object]  # the field's value
    expected: object  # its value once typed
    # set once the user's change is done, and the text it shows
    set_again: Callable[[_FieldsMainView], None]
    shown_again: str
    reports_value: bool = False  # whether the field reports its value too (`value_changed`)


def _clear_name(view: _FieldsMainView) -> None:
    view.name.text = ""


def _set_ratio_again(view: _FieldsMainView) -> None:
    view.ratio.value = 0.25


def _set_count_again(view: _FieldsMainView) -> None:
    view.count.value = 4


def _clear_day(view: _FieldsMainView) -> None:
    view.day.value = None


def _set_path_again(view: _FieldsMainView) -> None:
    view.path.text = "rates.csv"


def _set_notes_again(view: _FieldsMainView) -> None:
    view.notes.text = "Set by the app"


def _set_deck_again(view: _FieldsMainView) -> None:
    view.deck.text = "P version stable"


def _set_memory_again(view: _FieldsMainView) -> None:
    view.memory.value = 2000


def _set_folder_again(view: _FieldsMainView) -> None:
    view.folder.text = "archive"


def _set_report_again(view: _FieldsMainView) -> None:
    view.report.text = "totals"


_CASES = [
    _Case("name", _set_name, "Bo", lambda view: view.name.text, "Bo", _clear_name, ""),
    _Case("ratio", _set_ratio, "7.5", lambda view: view.ratio.value, 7.5, _set_ratio_again, "0.25"),
    _Case("count", _set_count, "12", lambda view: view.count.value, 12, _set_count_again, "4"),
    _Case(
        "day",
        _set_day,
        "03/01/2026",
        lambda view: view.day.value,
        datetime.date(2026, 1, 3),
        _clear_day,
        "",
        reports_value=True,
    ),
    _Case(
        "path",
        _set_path,
        "sites.csv",
        lambda view: view.path.path,
        Path("sites.csv"),
        _set_path_again,
        "rates.csv",
    ),
    _Case(
        "notes",
        _set_notes,
        "North\nside",
        lambda view: view.notes.text,
        "North\nside",
        _set_notes_again,
        "Set by the app",
    ),
    _Case(
        "deck",
        _set_deck,
        "P ncpus 4\nP mpi_nbcpu 2",
        lambda view: view.deck.text,
        "P ncpus 4\nP mpi_nbcpu 2",
        _set_deck_again,
        "P version stable",
    ),
    _Case(
        "memory",
        _set_memory,
        "4gb",
        lambda view: view.memory.value,
        4000,
        _set_memory_again,
        "2 GB",
    ),
    _Case(
        "folder",
        _set_folder,
        "results",
        lambda view: view.folder.path,
        Path("results"),
        _set_folder_again,
        "archive",
    ),
    _Case(
        "report",
        _set_report,
        "flows",
        lambda view: view.report.path,
        Path("flows.pdf"),
        _set_report_again,
        "totals",
    ),
]
# in the others, Enter starts a new line
_LINE_CASES = [case for case in _CASES if case.name not in ("notes", "deck")]


@pytest.mark.asyncio
@pytest.mark.parametrize("case", _CASES, ids=[case.name for case in _CASES])
async def test_a_field_reports_the_user_s_text_not_the_code_s_and_finishes_editing_when_left(
    driver: Driver, case: _Case
) -> None:
    view = _FieldsMainView()
    field = getattr(view, case.name)
    seen: list[tuple[str, object]] = []
    field.text_changed.connect(lambda text: seen.append(("changed", text)))
    field.text_edited.connect(lambda text: seen.append(("edited", text)))
    field.editing_finished.connect(lambda: seen.append(("finished", "")))
    if case.reports_value:
        field.value_changed.connect(lambda value: seen.append(("value", value)))

    async with driver.open(view):
        async with driver.by_code():
            case.set_by_code(view)
        await driver.type(field, case.typed)

        edits = driver.edits(case.typed)  # never the text code set, nor one twice
        values = [("value", case.expected)] if case.reports_value else []  # once a date
        # each also as a change, in any order: the docs promise none (Qt reports the edit first)
        assert sorted(seen, key=repr) == sorted(
            [
                *(("edited", text) for text in edits),
                *(("changed", text) for text in edits),
                *values,
            ],
            key=repr,
        )
        assert (driver.shown_text(field), case.read(view)) == (case.typed, case.expected)

        typed = len(seen)
        await driver.leave(field)
        assert seen[typed:] == [("finished", "")]

        # a change by code after the user's: shown, and not reported
        reported = len(seen)
        async with driver.by_code():
            case.set_again(view)
        assert (driver.shown_text(field), seen[reported:]) == (case.shown_again, [])


@pytest.mark.asyncio
@pytest.mark.parametrize("case", _CASES, ids=[case.name for case in _CASES])
async def test_a_field_finishes_an_edit_once_and_reports_nothing_when_only_visited(
    driver: Driver, case: _Case
) -> None:
    view = _FieldsMainView()
    field = getattr(view, case.name)
    finished: list[object] = []
    field.editing_finished.connect(lambda: finished.append(case.read(view)))
    is_line = case in _LINE_CASES

    async def visit() -> None:
        await driver.visit(field)
        if is_line:
            await driver.enter(field)
        await driver.leave(field)

    async with driver.open(view):
        await visit()
        async with driver.by_code():
            case.set_by_code(view)
        await visit()  # the app's text isn't an edit
        assert finished == []

        await driver.type(field, case.typed)
        if is_line:
            await driver.enter(field)
            assert finished == [case.expected]
            await driver.enter(field)
        await driver.leave(field)
        await visit()
        assert finished == [case.expected]


@pytest.mark.asyncio
@pytest.mark.parametrize("case", _LINE_CASES, ids=[case.name for case in _LINE_CASES])
async def test_enter_reports_no_change_of_a_text_that_the_user_did_not_change(
    driver: Driver, case: _Case
) -> None:
    view = _FieldsMainView()
    field = getattr(view, case.name)
    changes: list[str] = []
    field.text_changed.connect(changes.append)

    async with driver.open(view):
        async with driver.by_code():
            case.set_by_code(view)
        await driver.visit(field)
        await driver.enter(field)
        assert changes == []  # the text that code set

        await driver.type(field, case.typed)
        typed = len(changes)
        await driver.enter(field)
        await driver.enter(field)
        assert changes[typed:] == []  # the text already reported


@pytest.mark.asyncio
@pytest.mark.parametrize("case", _LINE_CASES, ids=[case.name for case in _LINE_CASES])
async def test_a_field_that_the_user_empties_stays_empty_and_gives_the_app_no_value(
    driver: Driver, case: _Case
) -> None:
    view = _FieldsMainView()
    field = getattr(view, case.name)
    changes: list[str] = []
    field.text_changed.connect(changes.append)

    async with driver.open(view):
        for end in (driver.enter, driver.leave):
            async with driver.by_code():
                case.set_by_code(view)
            reported = len(changes)
            await driver.type(field, "")
            await end(field)
            assert (driver.shown_text(field), changes[reported:]) == ("", [""])
            assert case.read(view) in (None, "")

        await driver.type(field, case.typed)
        assert (driver.shown_text(field), case.read(view)) == (case.typed, case.expected)


@pytest.mark.asyncio
async def test_a_text_typed_then_put_back_is_an_edit_that_finishes(driver: Driver) -> None:
    view = _FieldsMainView()
    view.name.text = "Ada"
    finished: list[str] = []
    view.name.editing_finished.connect(lambda: finished.append(view.name.text))

    async with driver.open(view):
        await driver.type(view.name, "Bo")
        await driver.type(view.name, "Ada")
        await driver.leave(view.name)

    assert finished == ["Ada"]


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["notes", "deck"])
async def test_a_text_with_mixed_line_ends_set_by_code_is_no_edit_of_the_user(
    driver: Driver, name: str
) -> None:
    view = _FieldsMainView()
    field = getattr(view, name)
    seen: list[str] = []
    field.text_changed.connect(seen.append)
    field.text_edited.connect(seen.append)

    async with driver.open(view):
        async with driver.by_code():
            field.text = "One\r\nline\neach"
        assert (seen, field.text) == ([], "One\r\nline\neach")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("typed", "value"),
    [
        ("1,5", 1.5),
        (",5", 0.5),
        ("1,500", 1.5),  # a comma never separates thousands
        ("-3,25", -3.25),
        ("2,5e-1", 0.25),
    ],
)
async def test_a_decimal_field_reads_a_comma_as_a_point_and_shows_a_point_once_left(
    driver: Driver, typed: str, value: float
) -> None:
    view = _FieldsMainView()
    ratio = view.ratio
    seen: list[tuple[str, float | None]] = []
    ratio.text_changed.connect(lambda _text: seen.append(("changed", ratio.value)))
    ratio.text_edited.connect(lambda _text: seen.append(("edited", ratio.value)))
    ratio.editing_finished.connect(lambda: seen.append(("finished", ratio.value)))

    async with driver.open(view):
        await driver.type(ratio, typed)
        assert set(seen[-2:]) == {("changed", value), ("edited", value)}

        typing = len(seen)
        await driver.leave(ratio)
        shown = driver.shown_text(ratio)
        assert ("," in shown, float(shown), ratio.value) == (False, value, value)
        # the text written again isn't the user's: not reported
        assert seen[typing:] == [("finished", value)]


@pytest.mark.asyncio
@pytest.mark.parametrize("typed", ["nan", "-inf", "1e999"])
async def test_a_decimal_field_never_gives_the_app_a_text_that_is_no_decimal_number(
    driver: Driver, typed: str
) -> None:
    view = _FieldsMainView()
    ratio = view.ratio
    ratio.value = 2.5
    values: list[float | None] = []
    ratio.text_edited.connect(lambda _text: values.append(ratio.value))

    async with driver.open(view):
        await driver.type(ratio, typed)
        await driver.leave(ratio)

        # Qt takes no letter but an "e": the text left there is the value's, or no number
        shown = driver.shown_text(ratio)
        assert ratio.value in (None, 2.5)
        if ratio.value is None:
            assert shown != ""
            assert typed.startswith(shown)

    # one typed on the way, such as the 1 of "1e999"
    assert all(value is None or math.isfinite(value) for value in values)


@pytest.mark.asyncio
async def test_a_decimal_field_left_on_a_number_out_of_range_reports_it(driver: Driver) -> None:
    view = _FieldsMainView()
    ratio = view.ratio
    ratio.maximum = 10
    finished: list[float | None] = []
    ratio.editing_finished.connect(lambda: finished.append(ratio.value))

    async with driver.open(view):
        await driver.type(ratio, "10,5")
        await driver.leave(ratio)
        # so that the app's check of the row runs, and refuses it
        assert (driver.shown_text(ratio), finished) == ("10.5", [10.5])


@pytest.mark.asyncio
@pytest.mark.parametrize("signal", ["text_edited", "text_changed"])
@pytest.mark.parametrize(
    ("name", "typed", "value"), [("ratio", "7", 3.0), ("count", "7", 3), ("count", "0", None)]
)
async def test_a_number_field_shows_and_keeps_the_value_that_a_callback_sets_while_typing(
    driver: Driver, name: str, typed: str, value: float | None, signal: str
) -> None:
    view = _FieldsMainView()
    field = getattr(view, name)
    field.value = 1
    field.minimum = 0  # what Qt reads in an empty spin box
    texts: list[str] = []

    def limit(text: str) -> None:
        texts.append(text)
        if text == typed:
            field.value = value

    getattr(field, signal).connect(limit)

    shown = "" if value is None else str(value)
    async with driver.open(view):
        await driver.type(field, typed)
        assert (driver.shown_text(field), field.value, texts) == (shown, value, [typed])
        await driver.leave(field)
        assert (driver.shown_text(field), field.value, texts) == (shown, value, [typed])


@pytest.mark.asyncio
@pytest.mark.parametrize("signal", ["text_edited", "text_changed"])
@pytest.mark.parametrize("name", ["notes", "deck"])
@pytest.mark.parametrize(
    ("correct", "shown"),
    [(str.upper, "ONE\nTWO"), (lambda text: f"{text.rstrip(';')};", "one\ntwo;")],
    ids=["replaced", "added after"],
)
async def test_the_caret_stays_as_a_callback_corrects_the_lines_being_typed(
    driver: Driver, name: str, signal: str, correct: Callable[[str], str], shown: str
) -> None:
    view = _FieldsMainView()
    field = getattr(view, name)
    getattr(field, signal).connect(lambda text: setattr(field, "text", correct(text)))

    async with driver.open(view):
        await driver.type(field, "one\ntwo")
        assert (driver.shown_text(field), field.text) == (shown, shown)


@pytest.mark.asyncio
async def test_a_path_field_outside_a_form_keeps_to_its_roots_once_shown(
    driver: Driver, tmp_path: Path
) -> None:
    view = _FieldsMainView()
    field = view.path

    async with driver.open(view):
        async with driver.by_code():
            field.server_roots = (tmp_path,)
            field.restrict_to_roots = True
            field.normalize_text = lambda text: text.replace("~studies", str(tmp_path))
            view.set_language("fr")  # its message translated, which no field shows
        await driver.type(field, "~studies/flows.csv")
        assert (driver.shown_text(field), field.path) == (
            "~studies/flows.csv",
            tmp_path / "flows.csv",
        )
        async with driver.by_code():
            field.text = str(tmp_path.parent)
        # no row to say why: only `path` refuses it
        assert field.path is None


@pytest.mark.asyncio
async def test_a_file_path_field_takes_typing_after_a_change_of_its_upload_folder(
    driver: Driver, tmp_path: Path
) -> None:
    view = _FieldsMainView()
    field = view.path

    async with driver.open(view):
        async with driver.by_code():
            field.upload_folder = tmp_path
        await driver.type(field, "flows.csv")
        assert driver.shown_text(field) == "flows.csv"


@pytest.mark.asyncio
async def test_a_read_only_editor_takes_no_typing_and_is_left_with_tab(driver: Driver) -> None:
    view = _FieldsMainView()
    view.deck.text = "P ncpus 2"
    view.deck.is_read_only = True
    seen: list[str] = []
    view.deck.text_changed.connect(lambda _text: seen.append("changed"))
    view.deck.text_edited.connect(lambda _text: seen.append("edited"))
    view.deck.editing_finished.connect(lambda: seen.append("finished"))

    async with driver.open(view):
        await driver.type(view.deck, "P ncpus 8")
        await driver.leave(view.deck)  # Tab: it indents nothing
        assert (driver.shown_text(view.deck), view.deck.text, seen) == ("P ncpus 2",) * 2 + ([],)

        async with driver.by_code():
            view.deck.is_read_only = False
        await driver.type(view.deck, "P ncpus 8")
        assert (driver.shown_text(view.deck), view.deck.text) == ("P ncpus 8", "P ncpus 8")


@define_view
class _RangeMainView(MainView):
    # bounded: a date typed before the first day stays shown until the app replaces it
    days: DateRangeInputView = Factory(
        lambda: DateRangeInputView(minimum=FIRST_DAY, maximum=LAST_DAY, value=(FIRST_DAY, None))
    )


@pytest.mark.asyncio
async def test_a_date_range_reports_the_user_s_dates_not_the_code_s(driver: Driver) -> None:
    view = _RangeMainView()
    days = view.days
    changes: list[tuple[datetime.date | None, datetime.date | None]] = []
    days.value_changed.connect(changes.append)
    august = datetime.date(2014, 8, 31)

    async with driver.open(view):
        await driver.type(days, "08/31/2014", part=1)  # before the start: the start follows

        assert (days.value, changes) == ((august, august), [(august, august)])
        assert [driver.shown_text(days, part=part) for part in (0, 1)] == ["08/31/2014"] * 2

        async with driver.by_code():  # out of bounds replaced: an end emptied, the other set
            days.value = (None, FIRST_DAY)
        assert [driver.shown_text(days, part=part) for part in (0, 1)] == ["", "09/01/2014"]

        async with driver.by_code():  # the end alone of a range already open
            days.value = (None, datetime.date(2014, 9, 9))
            days.maximum = datetime.date(2014, 9, 15)
        assert [driver.shown_text(days, part=part) for part in (0, 1)] == ["", "09/09/2014"]
        assert changes == [(august, august)]


@define_view
class _TokenMainView(MainView):
    token: PasswordInputView = child(PasswordInputView)


@define_view
class _SecretForm(FormView):
    token: FormPasswordInputView = child(FormPasswordInputView, label="Token")


@define_view
class _SecretsMainView(MainView):
    extension = ".run"

    token: PasswordInputView = child(PasswordInputView)
    form: _SecretForm = child(_SecretForm)


def _bytes_in(folder: Path) -> bytes:
    return b"".join(path.read_bytes() for path in folder.rglob("*") if path.is_file())


@pytest.mark.asyncio
async def test_a_password_typed_is_in_no_log_no_repr_no_study_and_no_saved_session(
    driver: Driver, caplog: pytest.LogCaptureFixture, tmp_path: Path
) -> None:
    """With every message on, and each signal connected, as an app can do."""
    view = _SecretsMainView()
    for token in (view.token, view.form.token):
        token.text_changed.connect(lambda _text: None)
        token.text_edited.connect(lambda _text: None)
        token.editing_finished.connect(lambda: None)
    caplog.set_level(logging.DEBUG)
    for name in ("COMPOSEUI", "COMPOSEUI_SIGNAL", "COMPOSEUI_REACTIVITY", "COMPOSEUI_VIEW"):
        caplog.set_level(logging.DEBUG, logger=name)

    async with driver.open(view):
        for token in (view.token, view.form.token):
            field = row_part(token, "field") if isinstance(token, FormRowView) else token
            await driver.visit(field)
            await driver.type(field, "hf_secret")
            await driver.leave(field)
            assert token.text == "hf_secret"
        async with driver.by_code():
            save_reloaded_state(view, None, tmp_path)
            view.save_state(tmp_path / "beam.run")

    log = "\n".join(record.getMessage() for record in caplog.records)
    assert "text_edited" in log  # the log was on
    saved = _bytes_in(tmp_path)
    assert b"token" in saved  # the view is in the study, without its text
    # its first keys too: each one is a text of its own
    for where in (log, repr(view), saved.decode()):
        assert "hf" not in where


@pytest.mark.asyncio
async def test_a_password_field_hides_its_text_and_reports_the_user_s_not_the_code_s(
    driver: Driver,
) -> None:
    view = _TokenMainView()
    token = view.token
    changes: list[str] = []
    edits: list[str] = []
    finished: list[str] = []
    token.text_changed.connect(changes.append)
    token.text_edited.connect(edits.append)
    token.editing_finished.connect(lambda: finished.append(token.text))

    async with driver.open(view):
        async with driver.by_code():
            token.text = "hf_app"
        assert driver.hides_text(token)
        await driver.visit(token)
        await driver.leave(token)
        assert (token.text, changes, edits, finished) == ("hf_app", [], [], [])

        await driver.type(token, "hf_1")
        await driver.leave(token)

        typed = driver.edits("hf_1")
        assert driver.hides_text(token)
        assert (token.text, changes, edits, finished) == ("hf_1", typed, typed, ["hf_1"])
