"""The rules of the dialogs on every backend: what they show, and how the user answers them."""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING, Union

import pytest
from attrs import Factory

from composeui.core.view import (
    ContentDialogView,
    DialogKind,
    InputView,
    LabelView,
    MainView,
    PageWidth,
    ProgressDialogView,
    QtDialog,
    TextualDialog,
    VerticalView,
    WebDialog,
    child,
    define_view,
)
from tests.containeddialogs import HOLDERS, HolderMainView, Machine
from tests.contracts.support import row_part
from tests.dialogs import DialogsMainView
from tests.formdialog import PipeMainView
from tests.latepages import LatePagesMainView
from tests.plotdialog import PlotMainView
from tests.settingsdialog import NO_FOLDER, SettingsMainView
from tests.studydialog import StudyDialogMainView

if TYPE_CHECKING:
    from composeui.core.jobs import Job
    from composeui.core.view import DialogView
    from tests.contracts.driver import Driver


@define_view
class _ExportMainView(MainView):
    export: ContentDialogView[LabelView] = Factory(
        lambda: ContentDialogView(
            content=LabelView(text="P actions make_etude"),
            title="Export",
            kind=DialogKind.MESSAGE,
            accept_text="Close",
        )
    )


@define_view
class _RenameDialog(ContentDialogView[InputView]):
    content: InputView = child(InputView)


@define_view
class _Panel(VerticalView):
    rename: _RenameDialog = child(_RenameDialog, title="Rename")


@define_view
class _PanelMainView(MainView):
    panel: _Panel = child(_Panel)


def _answers(dialog: DialogView) -> list[str]:
    answers: list[str] = []
    dialog.accepted.connect(lambda: answers.append("accepted"))
    dialog.rejected.connect(lambda: answers.append("rejected"))
    return answers


@pytest.mark.asyncio
async def test_a_content_dialog_of_kind_message_shows_ok_alone_and_escape_accepts_it(
    driver: Driver,
) -> None:
    view = _ExportMainView()
    dialog = view.export
    answers = _answers(dialog)
    async with driver.open(view):
        async with driver.by_code():
            dialog.open()
        assert driver.dialog_buttons(dialog) == ["Close"]

        await driver.press_escape(dialog)
        assert not dialog.is_visible
        assert answers == ["accepted"]


@pytest.mark.asyncio
async def test_a_content_dialog_shows_cancel_again_once_a_confirmation(driver: Driver) -> None:
    view = _ExportMainView()
    dialog = view.export
    answers = _answers(dialog)
    async with driver.open(view):
        async with driver.by_code():
            dialog.open()
            dialog.kind = DialogKind.CONFIRM
            dialog.accept_text = "Save & close"
        assert sorted(driver.dialog_buttons(dialog)) == ["Cancel", "Save & close"]

        await driver.press_escape(dialog)  # a confirmation's Escape rejects it
        assert not dialog.is_visible
        assert answers == ["rejected"]


@pytest.mark.asyncio
async def test_escape_leaves_a_message_whose_ok_is_disabled_open(driver: Driver) -> None:
    view = _ExportMainView()
    dialog = view.export
    answers = _answers(dialog)
    async with driver.open(view):
        async with driver.by_code():
            dialog.is_accept_enabled = False
            dialog.open()

        await driver.press_escape(dialog)  # it accepts, which OK disabled refuses
        assert dialog.is_visible
        assert answers == []


@pytest.mark.asyncio
async def test_a_dialog_of_a_hidden_container_takes_the_user_s_text(driver: Driver) -> None:
    view = _PanelMainView()
    dialog = view.panel.rename
    async with driver.open(view):
        async with driver.by_code():
            view.panel.is_visible = False
            dialog.open()

        await driver.type(dialog.content, "Pump")
        assert dialog.content.text == "Pump"


@pytest.mark.asyncio
@pytest.mark.parametrize("width", [PageWidth.WIDE, PageWidth.FULL, 700])
async def test_a_dialog_widened_while_open_stays_open_and_takes_the_user_s_text(
    driver: Driver, width: Union[PageWidth, int]
) -> None:
    view = _PanelMainView()
    dialog = view.panel.rename
    async with driver.open(view):
        async with driver.by_code():
            dialog.open()
        async with driver.by_code():
            dialog.qt = QtDialog(size=(700, 400))
            dialog.textual = TextualDialog(width=78)
            dialog.web = WebDialog(width=width)

        await driver.type(dialog.content, "Pump")
        assert dialog.is_visible
        assert dialog.content.text == "Pump"


@pytest.mark.asyncio
async def test_a_confirmation_shows_its_texts_and_takes_the_answer_of_its_buttons(
    driver: Driver,
) -> None:
    view = DialogsMainView()
    dialog = view.confirm_clear
    answers = _answers(dialog)
    async with driver.open(view):
        assert driver.shown_dialog(dialog) is None
        async with driver.by_code():
            dialog.open()
        assert driver.shown_dialog(dialog) == ("Clear the name", "The name will be lost.")
        assert sorted(driver.dialog_buttons(dialog)) == ["Cancel", "Clear"]

        # changed while it is open, e.g. by a job
        async with driver.by_code():
            dialog.title = "Clear Ada"
        assert driver.shown_dialog(dialog) == ("Clear Ada", "The name will be lost.")
        async with driver.by_code():
            dialog.text = "Really <Ada>?"
            dialog.accept_text = "Clear it"
            dialog.reject_text = "Keep it"
        assert driver.shown_dialog(dialog) == ("Clear Ada", "Really <Ada>?")
        assert sorted(driver.dialog_buttons(dialog)) == ["Clear it", "Keep it"]

        await driver.click_answer(dialog, "Keep it")
        assert driver.shown_dialog(dialog) is None
        assert answers == ["rejected"]

        async with driver.by_code():
            dialog.open()
        await driver.click_answer(dialog, "Clear it")
        assert driver.shown_dialog(dialog) is None
        assert answers == ["rejected", "accepted"]


@pytest.mark.asyncio
async def test_escape_rejects_a_confirmation_and_accepts_a_message(driver: Driver) -> None:
    view = DialogsMainView()
    dialog = view.confirm_clear
    answers = _answers(dialog)
    async with driver.open(view):
        async with driver.by_code():
            dialog.open()
        await driver.press_escape(dialog)
        assert driver.shown_dialog(dialog) is None
        assert answers == ["rejected"]

        async with driver.by_code():
            dialog.kind = DialogKind.MESSAGE
            dialog.open()
        assert driver.dialog_buttons(dialog) == ["Clear"]
        await driver.press_escape(dialog)
        assert driver.shown_dialog(dialog) is None
        assert answers == ["rejected", "accepted"]


@pytest.mark.asyncio
async def test_the_app_closes_a_dialog_unanswered_and_can_open_it_again(driver: Driver) -> None:
    view = DialogsMainView()
    dialog = view.confirm_clear
    answers = _answers(dialog)
    async with driver.open(view):
        async with driver.by_code():
            dialog.open()
        async with driver.by_code():
            dialog.is_visible = False
        assert driver.shown_dialog(dialog) is None
        assert answers == []

        async with driver.by_code():
            dialog.open()
        assert driver.shown_dialog(dialog) is not None
        await driver.click_answer(dialog, "Clear")
        assert answers == ["accepted"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("kind", "is_destructive", "buttons", "answer"),
    [
        (DialogKind.CONFIRM, True, ["Cancel", "Clear (danger)"], "rejected"),
        (DialogKind.CONFIRM, False, ["Cancel", "Clear"], "accepted"),
        (DialogKind.MESSAGE, True, ["Clear"], "accepted"),  # nothing else to press
    ],
)
async def test_enter_answers_a_destructive_confirmation_with_its_safe_button(
    driver: Driver,
    kind: DialogKind,
    *,
    is_destructive: bool,
    buttons: list[str],
    answer: str,
) -> None:
    for is_open_first in (False, True):
        view = DialogsMainView()
        dialog = view.confirm_clear
        dialog.is_destructive = not is_destructive
        answers = _answers(dialog)
        async with driver.open(view):
            if is_open_first:
                async with driver.by_code():
                    dialog.open()
            async with driver.by_code():
                dialog.kind = kind
                dialog.is_destructive = is_destructive
            async with driver.by_code():
                dialog.open()
            assert sorted(driver.dialog_buttons(dialog)) == buttons

            await driver.press_enter(dialog)
            assert driver.shown_dialog(dialog) is None
            assert answers == [answer]


@pytest.mark.asyncio
async def test_a_dialog_opened_before_the_app_shows_is_shown_with_it(driver: Driver) -> None:
    view = DialogsMainView()
    dialog = view.confirm_clear
    answers = _answers(dialog)
    dialog.open()  # e.g. a question as the app starts
    edited = PipeMainView()
    edited.edit_dialog.open()
    async with driver.open(view):
        assert driver.shown_dialog(dialog) == ("Clear the name", "The name will be lost.")
        await driver.click_answer(dialog, "Cancel")
        assert answers == ["rejected"]
    async with driver.open(edited):
        assert driver.shown_dialog(edited.edit_dialog) == ("Edit the pipe", "")


@pytest.mark.asyncio
@pytest.mark.parametrize("is_open_first", [False, True], ids=["then-opened", "while-open"])
@pytest.mark.parametrize("is_form", [False, True], ids=["question", "form"])
async def test_a_disabled_dialog_can_t_be_answered_until_it_is_enabled(
    driver: Driver, *, is_form: bool, is_open_first: bool
) -> None:
    asked, edited = DialogsMainView(), PipeMainView()
    edited.edit_dialog.form.name.text = "Main line"
    edited.edit_dialog.form.length.value = 12
    dialog: DialogView = edited.edit_dialog if is_form else asked.confirm_clear
    accept_text = "OK" if is_form else "Clear"
    answers = _answers(dialog)
    async with driver.open(edited if is_form else asked):
        if is_open_first:
            async with driver.by_code():
                dialog.open()
        async with driver.by_code():
            dialog.is_enabled = False
        async with driver.by_code():
            dialog.open()
        assert sorted(driver.dialog_buttons(dialog)) == ["Cancel (off)", f"{accept_text} (off)"]
        await driver.click_answer(dialog, "Cancel")
        await driver.click_answer(dialog, accept_text)
        await driver.press_escape(dialog)
        assert driver.shown_dialog(dialog) is not None
        assert answers == []

        async with driver.by_code():
            dialog.is_enabled = True
        await driver.click_answer(dialog, accept_text)
        assert driver.shown_dialog(dialog) is None
        assert answers == ["accepted"]


@pytest.mark.asyncio
async def test_a_form_dialog_s_ok_follows_its_checks_and_only_it_applies_the_change(
    driver: Driver,
) -> None:
    view = PipeMainView()
    dialog = view.edit_dialog
    async with driver.open(view):
        await driver.click_button(view.edit)
        assert driver.shown_dialog(dialog) == ("Edit the pipe", "")
        assert driver.form_texts(dialog.form) == ["Name", "Main line", "Length (m)", "12.0"]
        assert sorted(driver.dialog_buttons(dialog)) == ["Cancel", "OK"]

        await driver.type(row_part(dialog.form.name, "field"), "")
        assert sorted(driver.dialog_buttons(dialog)) == ["Cancel", "OK (off)"]
        await driver.click_answer(dialog, "OK")
        assert driver.shown_dialog(dialog) is not None

        await driver.type(row_part(dialog.form.name, "field"), "Return")
        assert sorted(driver.dialog_buttons(dialog)) == ["Cancel", "OK"]
        await driver.click_answer(dialog, "OK")
        assert driver.shown_dialog(dialog) is None
        assert view.pipe.text == "Return, 12 m"

        # opened again, its form shows the pipe as it is, and still takes the user's text
        await driver.click_button(view.edit)
        assert driver.shown_text(row_part(dialog.form.name, "field")) == "Return"
        await driver.type(row_part(dialog.form.name, "field"), "Other")
        await driver.click_answer(dialog, "Cancel")
        assert driver.shown_dialog(dialog) is None
        await driver.click_button(view.edit)
        assert driver.shown_text(row_part(dialog.form.name, "field")) == "Return"
        await driver.type(row_part(dialog.form.name, "field"), "Other")
        await driver.press_escape(dialog)
        assert driver.shown_dialog(dialog) is None
        assert view.pipe.text == "Return, 12 m"


@pytest.mark.asyncio
async def test_the_views_of_a_content_dialog_work_and_leave_it_open(driver: Driver) -> None:
    view = StudyDialogMainView()
    dialog = view.open_dialog
    content = dialog.content
    async with driver.open(view):
        await driver.click_button(view.open)
        assert driver.shown_dialog(dialog) == ("Open a study", "")
        assert sorted(driver.dialog_buttons(dialog)) == ["Cancel", "Open (off)"]  # none selected

        await driver.click_button(content.up)
        assert driver.shown_dialog(dialog) is not None
        assert driver.column_texts(content.entries, 0) == ["beam", "notes.txt"]
        await driver.click_row(content.entries, 0)
        assert sorted(driver.dialog_buttons(dialog)) == ["Cancel", "Open"]

        # its OK can leave it open too: a folder is shown, not opened
        await driver.click_answer(dialog, "Open")
        assert driver.shown_dialog(dialog) is not None
        assert driver.column_texts(content.entries, 0) == ["beam.export"]
        assert sorted(driver.dialog_buttons(dialog)) == ["Cancel", "Open (off)"]


@pytest.mark.asyncio
async def test_a_dialog_s_own_buttons_follow_its_check_and_close_it_as_asked(
    driver: Driver,
) -> None:
    view = SettingsMainView()
    settings = view.settings
    async with driver.open(view):
        async with driver.by_code():
            settings.open()
        assert driver.dialog_message(settings) == ""

        await driver.type(settings.content.folder, "")
        assert driver.dialog_message(settings) == f"- {NO_FOLDER}"
        assert driver.button_text(settings.apply) == "Apply (off)"
        assert driver.button_text(settings.discard) == "Discard"
        assert sorted(driver.dialog_buttons(settings)) == ["Cancel", "Save (off)"]
        await driver.click_button(settings.apply)
        assert view.answers == []

        await driver.type(settings.content.folder, "out")
        assert driver.dialog_message(settings) == ""
        assert driver.button_text(settings.apply) == "Apply"
        await driver.click_button(settings.apply)
        assert driver.shown_dialog(settings) is not None
        await driver.click_button(settings.discard)
        assert driver.shown_dialog(settings) is None
        assert view.answers == ["apply", "discard"]


@pytest.mark.asyncio
async def test_the_dialogs_of_a_layout_or_a_form_open_over_the_app(driver: Driver) -> None:
    view = HolderMainView()
    async with driver.open(view):
        for name in HOLDERS:
            holder = view.holder(name)
            async with driver.by_code():
                holder.editor.open()
            assert driver.shown_dialog(holder.editor) == ("", ""), name
            await driver.type(row_part(holder.editor.form.name, "field"), "Pump")
            await driver.click_answer(holder.editor, "OK")
            assert holder.editor.form.name.text == "Pump"

            async with driver.by_code():
                holder.confirm.open()
            assert driver.shown_dialog(holder.confirm) == ("", "Delete the machine?"), name
            await driver.click_answer(holder.confirm, "OK")
            assert driver.shown_dialog(holder.confirm) is None


@pytest.mark.asyncio
async def test_a_record_s_dialog_opens_over_the_app_and_goes_with_its_record(
    driver: Driver,
) -> None:
    view = HolderMainView()
    async with driver.open(view):
        await driver.click_button(view.add)
        machine = view.machines.item_views[0]
        assert isinstance(machine, Machine)
        assert driver.shown_dialog(machine.confirm) == ("", "Delete the machine?")
        await driver.click_answer(machine.confirm, "OK")  # it deletes its record
        assert view.machines.items == []
        # nothing is left over the app: the user goes on working in it

        await driver.click_button(view.add)
        machine = view.machines.item_views[0]
        assert isinstance(machine, Machine)
        answers = _answers(machine.confirm)
        async with driver.by_code():
            view.machines.items = []  # removed while its question is open
        assert answers == []
        await driver.click_button(view.add)
        assert view.machines.items == ["Machine 1"]


@pytest.mark.asyncio
async def test_the_dialogs_of_a_page_not_shown_yet_open_over_the_app(driver: Driver) -> None:
    view = LatePagesMainView()
    page = view.router.dialogs
    async with driver.open(view):
        for dialog in (page.confirm, page.tabs.tools.tool):  # the page's, and a tab's
            answers = _answers(dialog)
            async with driver.by_code():
                dialog.open()
            assert driver.shown_dialog(dialog) == (dialog.title, dialog.text)
            await driver.click_answer(dialog, "OK")
            assert driver.shown_dialog(dialog) is None
            assert answers == ["accepted"]

        # open as its page shows: it stays open, with what the user typed in it
        tool = page.tabs.tools.tool  # the tab's stays under it
        async with driver.by_code():
            tool.open()
        async with driver.by_code():
            page.rename.open()
        await driver.type(row_part(page.rename.content.name, "field"), "Ada")
        async with driver.by_code():
            view.router.navigate("dialogs")
        assert driver.shown_dialog(page.rename) is not None
        assert driver.shown_text(row_part(page.rename.content.name, "field")) == "Ada"
        await driver.click_answer(page.rename, "OK")
        assert driver.shown_dialog(page.rename) is None
        assert driver.shown_dialog(tool) == ("Tool", "Run the tool?")
        await driver.click_answer(tool, "OK")

        async with driver.by_code():
            page.tabs.current_index = 1  # the tab of its dialog, built only now
            tool.open()
        assert driver.shown_dialog(tool) == ("Tool", "Run the tool?")


@pytest.mark.asyncio
async def test_the_dialogs_of_a_page_not_shown_opened_before_the_app_show_with_it(
    driver: Driver,
) -> None:
    for name in ("page", "tab"):
        view = LatePagesMainView()
        page = view.router.dialogs
        dialog = page.confirm if name == "page" else page.tabs.tools.tool
        dialog.open()  # e.g. a question as the app starts
        async with driver.open(view):
            assert driver.shown_dialog(dialog) == (dialog.title, dialog.text)


@pytest.mark.asyncio
async def test_escape_keeps_the_work_to_restore_for_later(driver: Driver) -> None:
    view = DialogsMainView()  # every main view has the question
    question = view.restore_work
    answers: list[str] = []
    question.ask_restore(
        "2026-11-16 10:00",
        restore=lambda: answers.append("restore"),
        discard=lambda: answers.append("discard"),
        later=lambda: answers.append("later"),
    )
    async with driver.open(view):
        assert sorted(driver.dialog_buttons(question)) == ["Discard", "Restore"]
        await driver.press_escape(question)
        assert driver.shown_dialog(question) is None
        assert answers == ["later"]  # not discarded: the work isn't lost


@define_view
class _ImportMainView(MainView):
    name: InputView = child(InputView)
    importing: ProgressDialogView = child(
        ProgressDialogView, title="Import", text="Reading measures.csv"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("by_key", [False, True])
async def test_a_long_run_shows_its_dialog_until_it_is_over_and_cancel_asks_it_to_stop(
    driver: Driver, *, by_key: bool
) -> None:
    view = _ImportMainView()
    dialog = view.importing
    release = threading.Event()

    def read(job: Job[None, int]) -> None:
        job.report_progress(40)
        assert release.wait(10)  # it goes on after Cancel, until the test lets it notice

    task = view.jobs.task(read)
    task.show_progress(dialog, delay=0)
    try:
        async with driver.open(view):
            async with driver.by_code():
                task.start()
            await driver.wait_until(lambda: dialog.is_visible and dialog.content.maximum == 100)
            # on Textual, a dialog opened by itself mounts its buttons a moment later
            await driver.wait_until(lambda: driver.dialog_buttons(dialog) == ["Cancel"])
            assert driver.shown_dialog(dialog) == ("Import", "Reading measures.csv")
            assert dialog.content.value == 40

            await driver.press_enter(dialog)  # typed for a field, as the dialog opened by itself
            assert not task.is_canceled

            if by_key:
                await driver.press_escape(dialog)
            else:
                await driver.click_answer(dialog, "Cancel")
            assert task.is_canceled
            assert driver.shown_dialog(dialog) is not None
            assert driver.dialog_buttons(dialog) == ["Cancel (off)"]

            async with driver.by_code():
                release.set()
            await driver.wait_until(lambda: not task.is_running)
            assert driver.shown_dialog(dialog) is None
    finally:
        release.set()


@pytest.mark.asyncio
async def test_the_cancel_of_a_progress_dialog_works_at_each_opening(driver: Driver) -> None:
    view = _ImportMainView()
    dialog = view.importing
    answers = _answers(dialog)
    async with driver.open(view):
        for count in (1, 2):
            async with driver.by_code():
                dialog.open()
            await driver.press_enter(dialog)  # the focus isn't left on Cancel, pressed before
            assert len(answers) == count - 1
            await driver.click_answer(dialog, "Cancel")
            assert answers == ["rejected"] * count
            assert dialog.is_visible  # until the app's work is over
            async with driver.by_code():
                dialog.forget()
            assert driver.shown_dialog(dialog) is None


@pytest.mark.asyncio
async def test_a_blank_dialog_shows_the_buttons_it_declares_alone(driver: Driver) -> None:
    view = PlotMainView()
    dialog = view.plot
    answers = _answers(dialog)
    dialog.export.clicked.connect(lambda: answers.append("print"))
    dialog.close.clicked.connect(lambda: answers.append("close"))
    async with driver.open(view):
        async with driver.by_code():
            dialog.open()
        assert driver.shown_dialog(dialog) == ("Plot", "Pump P-101")
        assert sorted(driver.dialog_buttons(dialog)) == ["Close", "Print"]

        await driver.click_answer(dialog, "Print")
        assert driver.shown_dialog(dialog) is not None
        await driver.click_answer(dialog, "Close")
        assert driver.shown_dialog(dialog) is None
        assert answers == ["print", "close"]  # neither accepted nor rejected


@pytest.mark.asyncio
async def test_a_failing_check_of_a_blank_dialog_stops_its_buttons_that_check(
    driver: Driver,
) -> None:
    view = PlotMainView()
    dialog = view.plot
    problems = ["No printer"]
    dialog.add_check(lambda: problems[0] if problems else None)
    async with driver.open(view):
        async with driver.by_code():
            dialog.open()
            dialog.validate()
        assert driver.dialog_message(dialog) == "- No printer"
        assert sorted(driver.dialog_buttons(dialog)) == ["Close", "Print (off)"]

        async with driver.by_code():
            problems.clear()
            dialog.validate()
        assert driver.dialog_message(dialog) == ""
        assert sorted(driver.dialog_buttons(dialog)) == ["Close", "Print"]


@pytest.mark.asyncio
async def test_escape_closes_a_blank_dialog_without_buttons_unless_the_app_forbids_it(
    driver: Driver,
) -> None:
    view = PlotMainView()
    dialog = view.notice
    answers = _answers(dialog)
    async with driver.open(view):
        async with driver.by_code():
            dialog.can_dismiss = False
            dialog.open()
        assert driver.dialog_buttons(dialog) == []
        await driver.type(dialog.content, "Pump")
        assert dialog.content.text == "Pump"

        await driver.press_escape(dialog)
        assert driver.shown_dialog(dialog) is not None
        assert answers == []

        async with driver.by_code():
            dialog.can_dismiss = True
        await driver.press_escape(dialog)
        assert driver.shown_dialog(dialog) is None
        assert answers == ["rejected"]


@pytest.mark.asyncio
async def test_a_disabled_blank_dialog_takes_no_answer(driver: Driver) -> None:
    view = PlotMainView()
    dialog = view.plot
    async with driver.open(view):
        async with driver.by_code():
            dialog.open()
            dialog.is_enabled = False
        assert sorted(driver.dialog_buttons(dialog)) == ["Close (off)", "Print (off)"]

        await driver.press_escape(dialog)
        assert driver.shown_dialog(dialog) is not None
