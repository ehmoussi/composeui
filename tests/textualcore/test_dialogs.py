"""Tests of the Textual dialogs."""

from __future__ import annotations

import functools

import pytest

pytest.importorskip("textual")
pytest.importorskip("textual_fspicker")

from typing import TYPE_CHECKING, Any

from attrs import Factory
from textual.screen import Screen
from textual.widget import Widget
from textual.widgets import (
    Button,
    Input,
    Tab,
)

from composeui.core.application import ModelApplication
from composeui.core.registry import RendererType
from composeui.core.view import (
    ContentDialogView,
    DialogView,
    FormDialogView,
    MainView,
    ProgressDialogView,
    TableView,
    TextualDialog,
    define_view,
)
from composeui.textualcore._renderers.navigation import TextualMainRenderer
from composeui.textualcore.textualrenderer import TextualWidgetRenderer
from composeui.textualcore.widgets.composecombobox import ComposeComboBox
from composeui.textualcore.widgets.composedialog import ComposeDialog
from composeui.textualcore.widgets.composefiltertable import (
    ComposeFilterTable,
)
from composeui.textualcore.widgets.composeformdialog import ComposeFormDialog
from composeui.textualcore.widgets.composetabbedcontent import ComposeTabbedContent
from examples.pipecatalogue import Material as CatalogueMaterial
from examples.pipecatalogue import Pipe as CataloguePipe
from examples.pipecatalogue import PipeCatalogueMainView, PipeCatalogueModel
from examples.pipecatalogue import PipeExpander as CataloguePipeExpander
from tests.dialogs import DialogsMainView, LongButtonsMainView
from tests.formdialog import PipeMainView
from tests.longdialog import LongDialogMainView
from tests.settingsdialog import SettingsMainView
from tests.studydialog import StudyDialogMainView
from tests.tabs import TabsDialogMainView
from tests.textualcore.support import (
    _app_of,
    _click_laid_out,
    _field_widget,
    _wait_for_screen,
    _wait_until,
    _widget,
)

if TYPE_CHECKING:
    from textual.pilot import Pilot


@define_view
class _CoveredDialogsMainView(MainView):
    form: FormDialogView = Factory(FormDialogView)
    message: DialogView = Factory(DialogView)
    above: FormDialogView = Factory(FormDialogView)


@pytest.mark.asyncio
@pytest.mark.parametrize("covered_name", ["form", "message"])
async def test_a_dialog_closed_under_another_does_not_come_back(covered_name: str) -> None:
    view = _CoveredDialogsMainView()
    app = _app_of(view)
    covered = getattr(view, covered_name)

    async with app.run_test() as pilot:
        base = app.screen
        covered.open()
        await pilot.pause()
        covered_screen = app.screen
        view.above.open()
        await pilot.pause()
        above_screen = app.screen
        covered.reject()
        await pilot.pause()
        assert app.screen is above_screen  # the dialog above stays

        view.above.reject()
        await pilot.pause()
        await pilot.pause()

        assert app.screen is base
        assert covered_screen not in app.screen_stack


@pytest.mark.asyncio
async def test_a_form_dialog_opened_again_under_another_is_on_the_stack_once() -> None:
    view = _CoveredDialogsMainView()
    app = _app_of(view)

    async with app.run_test() as pilot:
        base = app.screen
        view.form.open()
        await pilot.pause()
        form_screen = app.screen
        view.above.open()
        await pilot.pause()
        view.form.reject()
        view.form.open()
        await pilot.pause()
        assert app.screen_stack.count(form_screen) == 1

        view.above.reject()
        await pilot.pause()
        await pilot.pause()
        assert app.screen is form_screen  # open, so it stays

        view.form.reject()
        await pilot.pause()
        assert app.screen is base


@pytest.mark.asyncio
async def test_escape_in_a_dialog_s_table_that_could_enlarge_closes_the_dialog() -> None:
    view = StudyDialogMainView()
    app = _app_of(view)
    box = _widget(view.open_dialog.content.entries)
    assert isinstance(box, ComposeFilterTable)

    async with app.run_test(size=(100, 40)) as pilot:
        await _click_laid_out(pilot, _widget(view.open))
        await _wait_for_screen(pilot, ComposeFormDialog, ComposeFilterTable)

        box.table.focus()  # in its place: its Escape goes on to the dialog
        await pilot.press("escape")

        await _wait_until(pilot, lambda: not isinstance(app.screen, ComposeFormDialog))


@pytest.mark.asyncio
async def test_a_dialog_s_own_buttons_are_between_cancel_and_ok() -> None:
    view = SettingsMainView()
    app = _app_of(view)
    settings = view.settings

    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        settings.open()
        await _wait_for_screen(pilot, ComposeFormDialog, Button)

        buttons = [str(button.label) for button in app.screen.query(Button)]
        assert buttons == ["Cancel", "Apply", "Discard", "Save"]


async def _laid_out_buttons(pilot: Pilot[Any]) -> tuple[list[Button], Widget]:
    """Wait until the dialog on top has laid its buttons out; get them and their row."""
    app = pilot.app

    def buttons() -> list[Button]:
        return [button for button in app.screen.query(Button) if button.display]

    await _wait_until(pilot, lambda: bool(buttons()) and all(b.region.width for b in buttons()))
    (row,) = {button.parent for button in buttons()}
    assert isinstance(row, Widget)
    return buttons(), row


@pytest.mark.asyncio
@pytest.mark.parametrize("dialog_name", ["leave", "question"])
async def test_a_dialog_s_buttons_too_wide_for_one_line_wrap_inside_it(dialog_name: str) -> None:
    view = LongButtonsMainView()
    app = _app_of(view)

    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        getattr(view, dialog_name).open()
        buttons, row = await _laid_out_buttons(pilot)
        assert all(row.region.contains_region(button.region) for button in buttons)

        await pilot.resize_terminal(200, 24)
        # one line, as they fit
        await _wait_until(pilot, lambda: len({button.region.y for button in buttons}) == 1)


@pytest.mark.asyncio
async def test_a_message_dialog_is_as_wide_as_its_buttons_on_one_line() -> None:
    view = LongButtonsMainView()
    app = _app_of(view)

    async with app.run_test(size=(200, 24)) as pilot:
        await pilot.pause()
        view.question.open()
        buttons, row = await _laid_out_buttons(pilot)
        line = sum(
            button.region.width + button.styles.margin.left + button.styles.margin.right
            for button in buttons
        )
        assert row.region.width == line


@pytest.mark.asyncio
async def test_a_message_dialog_s_buttons_stay_on_the_right_under_a_wider_title() -> None:
    view = DialogsMainView()
    app = _app_of(view)
    view.confirm_clear.title = "Clear the name of the study and every result computed from it"

    async with app.run_test(size=(120, 24)) as pilot:
        await pilot.pause()
        view.confirm_clear.open()
        _, row = await _laid_out_buttons(pilot)
        screen = app.screen
        assert isinstance(screen, ComposeDialog)
        assert row.region.width >= screen.title_label.region.width
        assert screen.accept_button.region.right == row.region.right


@pytest.mark.asyncio
async def test_a_form_dialog_s_tabs_start_on_the_left() -> None:
    view = TabsDialogMainView()
    app = _app_of(view)

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        view.dialog.open()
        await _wait_for_screen(pilot, ComposeFormDialog, ComposeTabbedContent)

        tabbed = _widget(view.dialog.form.tabs)
        # not after the room left on their line, as the dialog's buttons are
        assert tabbed.query(Tab).first().region.x == tabbed.region.x


@pytest.mark.asyncio
async def test_a_form_dialog_s_form_gets_its_state_once_its_screen_shows() -> None:
    """Its widgets mount with its screen, not the app: a `Select` takes its options only then."""
    app_views = ModelApplication(
        build_main_view=PipeCatalogueMainView,
        build_model=PipeCatalogueModel,
        setup_model=PipeCatalogueMainView.connect_model,
    )
    app_views.model.study.pipes.add(
        CataloguePipe("Main line", CatalogueMaterial.COPPER, 50.0, 5.0, 6.0)
    )
    view = app_views.main_view
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    material = _field_widget(view.edit_dialog.form.material.renderer)
    assert isinstance(material, ComposeComboBox)

    async with app.run_test(size=(120, 40)) as pilot:  # the app starts, its dialog closed
        await pilot.pause()
        (pipe,) = view.catalogue.browser.pipes.item_views
        assert isinstance(pipe, CataloguePipeExpander)
        pipe.is_expanded = True
        await pilot.pause()
        assert isinstance(pipe.buttons.edit.renderer, TextualWidgetRenderer)
        edit = pipe.buttons.edit.renderer.widget
        assert edit is not None

        await pilot.click(edit)
        # the screen's widgets mount a few messages later, more than one pause on a slow system
        for _ in range(100):
            await pilot.pause(0.05)
            if material.value == CatalogueMaterial.COPPER:
                break

        assert isinstance(app.screen, ComposeFormDialog)
        assert material.value == CatalogueMaterial.COPPER
    app_views.model.close()


@pytest.mark.asyncio
async def test_a_dialog_opened_between_the_render_and_the_start_shows_once_the_app_runs() -> None:
    asked, edited = DialogsMainView(), PipeMainView()
    # rendered, the app not running yet, e.g. by a job that the study's opening started
    asked_app, edited_app = _app_of(asked), _app_of(edited)
    asked.confirm_clear.open()
    edited.edit_dialog.open()

    async with asked_app.run_test() as pilot:
        await _wait_until(pilot, lambda: isinstance(asked_app.screen, ComposeDialog))
    async with edited_app.run_test() as pilot:
        await _wait_until(pilot, lambda: isinstance(edited_app.screen, ComposeFormDialog))


@pytest.mark.asyncio
async def test_a_dialog_the_app_closes_under_another_screen_is_left_unanswered() -> None:
    view = DialogsMainView()
    app = _app_of(view)
    answers: list[str] = []
    view.confirm_clear.accepted.connect(lambda: answers.append("accepted"))
    view.confirm_clear.rejected.connect(lambda: answers.append("rejected"))

    async with app.run_test() as pilot:
        view.confirm_clear.open()
        await pilot.pause()
        app.push_screen(Screen())  # e.g. a file picker over it
        await pilot.pause()
        view.confirm_clear.is_visible = False
        await pilot.pause()
        app.pop_screen()
        await pilot.pause()

        assert not any(isinstance(screen, ComposeDialog) for screen in app.screen_stack)
        assert answers == []


@define_view
class _ProgressMainView(MainView):
    progress: ProgressDialogView = Factory(ProgressDialogView)


@pytest.mark.asyncio
async def test_a_progress_dialog_opens_without_the_focus_on_cancel_which_the_last_opening_had() -> (
    None
):
    """It opens by itself: a space or Enter typed at that moment isn't an answer."""
    view = _ProgressMainView()
    view.render(RendererType.TEXTUAL)
    app = _app_of(view)
    async with app.run_test() as pilot:
        for _ in range(2):
            view.progress.open()
            await _wait_until(pilot, lambda: isinstance(app.screen, ComposeFormDialog))
            await pilot.press("space", "enter")
            assert view.progress.cancel.is_enabled  # not asked to stop
            _widget(view.progress.cancel).focus()
            await _wait_until(pilot, lambda: app.focused is _widget(view.progress.cancel))
            view.progress.forget()
            await _wait_until(pilot, lambda: not isinstance(app.screen, ComposeFormDialog))


@pytest.mark.asyncio
async def test_a_dialog_takes_the_columns_that_the_app_gives_it_within_the_terminal() -> None:
    view = SettingsMainView()
    view.settings.textual = TextualDialog(width=140)
    app = _app_of(view)

    def width() -> int:
        screen = app.screen
        return screen.box.region.width if isinstance(screen, ComposeFormDialog) else 0

    async with app.run_test(size=(200, 30)) as pilot:
        await pilot.pause()
        view.settings.open()
        await _wait_until(pilot, lambda: width() == 140)

        await pilot.resize_terminal(90, 30)
        await _wait_until(pilot, lambda: width() == 90)

        await pilot.resize_terminal(200, 30)
        view.settings.textual = TextualDialog(width=150)  # changed while it is open
        await _wait_until(pilot, lambda: width() == 150)

        view.settings.textual = TextualDialog()  # 70% of the terminal, and at most 100
        await _wait_until(pilot, lambda: width() == 100)


@pytest.mark.asyncio
async def test_a_long_dialog_scrolls_its_fields_between_its_title_and_its_buttons() -> None:
    view = LongDialogMainView()
    app = _app_of(view)
    async with app.run_test(size=(90, 30)) as pilot:
        view.settings.open()
        await _wait_until(pilot, lambda: isinstance(app.screen, ComposeFormDialog))
        screen = app.screen
        assert isinstance(screen, ComposeFormDialog)
        await _wait_until(pilot, lambda: screen.accept_button.region.height > 0)

        def is_between(field: Widget) -> bool:
            top, foot = screen.title_label.region.bottom, screen.foot.region.y
            return top <= field.region.y and field.region.bottom <= foot

        fields = list(screen.form.query(Input))
        for field in [*fields, *reversed(fields)]:  # down, then up again
            field.focus()
            await _wait_until(pilot, functools.partial(is_between, field))
            assert screen.accept_button.region in screen.box.content_region
            assert screen.title_label.region in screen.box.content_region


@pytest.mark.asyncio
async def test_a_long_message_of_a_dialog_s_checks_scrolls_above_its_buttons() -> None:
    view = LongDialogMainView()
    app = _app_of(view)
    async with app.run_test(size=(90, 30)) as pilot:
        view.settings.open()
        await _wait_until(pilot, lambda: isinstance(app.screen, ComposeFormDialog))
        screen = app.screen
        assert isinstance(screen, ComposeFormDialog)
        await _wait_until(pilot, lambda: screen.accept_button.region.height > 0)
        message = screen.checks_log.parent
        assert isinstance(message, Widget)
        view.settings.show_message("A field is wrong.")
        await _wait_until(pilot, lambda: message.region.height == 1)
        assert not message.focusable

        view.settings.show_message("A field is wrong.\n" * 40)
        await _wait_until(pilot, lambda: message.region.height == 6)
        assert message.focusable  # its keys scroll it
        assert screen.accept_button.region in screen.box.content_region


@pytest.mark.asyncio
async def test_a_dialog_stops_at_its_max_height_within_the_terminal() -> None:
    view = LongDialogMainView()
    view.settings.max_height = 320  # 20 lines
    app = _app_of(view)

    def height() -> int:
        screen = app.screen
        return screen.box.region.height if isinstance(screen, ComposeFormDialog) else 0

    async with app.run_test(size=(90, 40)) as pilot:
        view.settings.open()
        await _wait_until(pilot, lambda: height() == 20)

        await pilot.resize_terminal(90, 20)
        await _wait_until(pilot, lambda: height() == 18)  # the 90% of a dialog without one
        await pilot.resize_terminal(90, 40)
        await _wait_until(pilot, lambda: height() == 20)

        view.settings.max_height = 480  # changed while it is open
        await _wait_until(pilot, lambda: height() == 30)
        view.settings.max_height = 1  # a few lines stay between its title and its buttons
        await _wait_until(pilot, lambda: height() == 14)
        view.settings.max_height = None
        await _wait_until(pilot, lambda: height() == 36)


@define_view
class _LongTableMainView(MainView):
    files: ContentDialogView[TableView] = Factory(
        lambda: ContentDialogView(
            title="Files",
            content=TableView(headers=["Name"], rows=[[f"{n}.med"] for n in range(500)]),
        )
    )


@pytest.mark.asyncio
async def test_a_long_table_ends_above_the_buttons_of_a_dialog_with_a_max_height() -> None:
    view = _LongTableMainView()
    view.files.max_height = 400
    app = _app_of(view)
    async with app.run_test(size=(60, 40)) as pilot:
        view.files.open()
        await _wait_until(pilot, lambda: isinstance(app.screen, ComposeFormDialog))
        screen = app.screen
        assert isinstance(screen, ComposeFormDialog)
        await _wait_until(
            pilot,
            lambda: (
                screen.form.region.bottom == screen.foot.region.y and screen.box.max_scroll_y == 0
            ),
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(("lines", "max_height"), [(12, None), (40, 1)])
async def test_a_very_low_dialog_with_a_long_message_still_shows_the_field_to_correct(
    lines: int, max_height: int | None
) -> None:
    view = LongDialogMainView()
    view.settings.max_height = max_height
    app = _app_of(view)
    async with app.run_test(size=(60, lines)) as pilot:
        view.settings.open()
        await _wait_until(pilot, lambda: isinstance(app.screen, ComposeFormDialog))
        screen = app.screen
        assert isinstance(screen, ComposeFormDialog)
        view.settings.show_message("A field is wrong.\n" * 20)
        await _wait_until(pilot, lambda: screen.checks_log.region.height > 1)
        field = screen.form.query(Input)[7]
        field.focus()

        def is_shown() -> bool:
            region = field.region
            covers = [screen.title_label, screen.foot]
            return region in screen.box.content_region and not any(
                region.overlaps(cover.region) for cover in covers
            )

        await _wait_until(pilot, is_shown)
