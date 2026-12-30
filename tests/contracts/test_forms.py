"""The rules of the forms and of their rows on every backend."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from composeui.core.view import (
    ButtonView,
    FormInputView,
    FormLabel,
    FormView,
    GroupFormView,
    LogType,
    MainView,
    child,
    define_view,
)
from tests.contracts.support import row_part
from tests.lonerows import LoneRowsMainView
from tests.unlabelled import NoteMainView

if TYPE_CHECKING:
    from tests.contracts.driver import Driver


@define_view
class _PipeGroup(GroupFormView):
    radius: FormInputView = child(FormInputView, label="Radius", text="20")
    measure: ButtonView = child(ButtonView, text="Measure")


@define_view
class _PipeForm(FormView):
    name: FormInputView = child(FormInputView, label="Name", text="Tee")
    copy_name: ButtonView = child(ButtonView, text="Copy the name")
    pipe: _PipeGroup = child(_PipeGroup, title="Main pipe")
    author: FormInputView = child(FormInputView, label="Author", text="Ada")


@define_view
class _PipeMainView(MainView):
    form: _PipeForm = child(_PipeForm)


@pytest.mark.asyncio
async def test_a_form_shows_its_rows_and_its_other_views_in_their_order(driver: Driver) -> None:
    view = _PipeMainView()
    form = view.form
    async with driver.open(view):
        rows = ["Name", "Tee", "Copy the name", "Radius", "20", "Measure", "Author", "Ada"]
        assert driver.form_texts(form) == rows

        # each message is under its row, and the form's own under them all
        async with driver.by_code():
            form.name.log_message = "Already used"
            form.add_validator(lambda: "Check the form")
            form.validate()
        assert driver.form_texts(form) == [
            *rows[:2],
            "Already used",
            *rows[2:],
            "- Check the form",
        ]

        async with driver.by_code():
            form.name.is_visible = False
        assert driver.form_texts(form) == [*rows[2:], "- Check the form"]


@pytest.mark.asyncio
async def test_a_hidden_row_shows_no_message_until_it_shows_again(driver: Driver) -> None:
    view = NoteMainView()
    form = view.form
    form.author.text = "Ada"
    async with driver.open(view):
        async with driver.by_code():
            form.note.is_visible = False
        async with driver.by_code():
            form.note.log_message = "Too short"  # e.g. a check that another row's change runs
        assert driver.form_texts(form) == ["Author", "Ada"]

        async with driver.by_code():
            form.note.is_visible = True
        assert driver.form_texts(form) == ["Too short", "Author", "Ada"]

        # without a message, it leaves no room for one
        async with driver.by_code():
            form.note.log_message = ""
            form.note.is_visible = False
        async with driver.by_code():
            form.note.is_visible = True
        assert driver.form_texts(form) == ["Author", "Ada"]


@pytest.mark.asyncio
async def test_a_group_of_rows_has_a_frame_with_its_title(driver: Driver) -> None:
    view = _PipeMainView()
    async with driver.open(view):
        assert driver.frame_title(view.form.pipe) == "Main pipe"

        async with driver.by_code():
            view.form.pipe.title = "Incident pipe"
        assert driver.frame_title(view.form.pipe) == "Incident pipe"


@pytest.mark.asyncio
async def test_disabling_a_form_or_a_group_disables_every_view_in_it(driver: Driver) -> None:
    view = _PipeMainView()
    form = view.form
    async with driver.open(view):
        async with driver.by_code():
            form.pipe.is_enabled = False
        assert driver.form_texts(form) == [
            *("Name", "Tee", "Copy the name"),
            *("Radius", "20 (off)", "Measure (off)"),
            *("Author", "Ada"),
        ]

        async with driver.by_code():
            form.is_enabled = False
            form.pipe.is_enabled = True
        assert driver.form_texts(form) == [
            *("Name", "Tee (off)", "Copy the name (off)"),
            *("Radius", "20 (off)", "Measure (off)"),
            *("Author", "Ada (off)"),
        ]

        async with driver.by_code():
            form.is_enabled = True
        assert not any(text.endswith("(off)") for text in driver.form_texts(form))


@pytest.mark.asyncio
async def test_a_row_without_a_label_keeps_its_place_as_it_gains_and_loses_one(
    driver: Driver,
) -> None:
    view = NoteMainView()
    form = view.form
    form.note.text = "Pump room"
    form.author.text = "Ada"
    async with driver.open(view):
        assert driver.form_texts(form) == ["Pump room", "Author", "Ada"]

        async with driver.by_code():
            form.note.label = "Note"
            form.note.log_message = "Too short"
        assert driver.form_texts(form) == ["Note", "Pump room", "Too short", "Author", "Ada"]

        async with driver.by_code():
            form.note.label = None
        assert driver.form_texts(form) == ["Pump room", "Too short", "Author", "Ada"]


@pytest.mark.asyncio
async def test_a_row_shows_the_help_of_its_label(driver: Driver) -> None:
    view = NoteMainView()
    note = view.form.note
    async with driver.open(view):
        for label in (
            FormLabel("Note", help="At most 80 <letters>"),
            FormLabel("Note", help="What the room is for"),
            "Note",
        ):
            async with driver.by_code():
                note.label = label
            assert driver.row_label(note) == "Note"
            shown = await driver.read_help(note)
            assert shown == (label.help if isinstance(label, FormLabel) else None)


@pytest.mark.asyncio
async def test_a_row_s_message_has_the_color_of_its_type(driver: Driver) -> None:
    view = NoteMainView()
    note = view.form.note
    async with driver.open(view):
        for log_type in (LogType.WARNING, LogType.INFO, LogType.ERROR):
            async with driver.by_code():
                note.log_message = "Check the note"
                note.log_type = log_type
            assert driver.message_type(note) is log_type


@pytest.mark.asyncio
async def test_a_row_outside_a_form_shows_as_in_a_form(driver: Driver) -> None:
    view = LoneRowsMainView()
    name, note = view.column.name, view.note
    async with driver.open(view):
        # in the sidebar, in a column, and straight in the main view, without a label there
        assert driver.row_label(view.sidebar.hour) == "Hour"
        await driver.slide(row_part(view.sidebar.hour, "field"), "end")
        assert view.sidebar.hour.value == 23
        await driver.type(row_part(name, "field"), "Ada")
        assert driver.form_texts(view.column) == ["Name", "Ada"]
        assert driver.row_label(note) is None
        await driver.type(row_part(note, "field"), "Pump room")
        assert (name.text, note.text) == ("Ada", "Pump room")

        async with driver.by_code():
            name.label = "Full name"
            name.log_message = "Already used"
        assert driver.form_texts(view.column) == ["Full name", "Ada", "Already used"]
        async with driver.by_code():
            name.is_visible = False
        assert driver.form_texts(view.column) == []


@pytest.mark.asyncio
async def test_a_list_of_rows_keeps_the_text_of_a_row_as_another_one_is_added(
    driver: Driver,
) -> None:
    view = LoneRowsMainView()
    async with driver.open(view):
        async with driver.by_code():
            view.names.items = ["First"]
        first = view.names.item_views[0]
        await driver.type(row_part(first, "field"), "Ada")

        async with driver.by_code():
            view.names.items = ["First", "Second"]
        assert view.names.item_views[0] is first
        second = view.names.item_views[1]
        assert driver.shown_text(row_part(first, "field")) == "Ada"
        assert [driver.row_label(row) for row in (first, second)] == ["First", "Second"]
        await driver.type(row_part(second, "field"), "Grace")
        assert driver.shown_text(row_part(second, "field")) == "Grace"
