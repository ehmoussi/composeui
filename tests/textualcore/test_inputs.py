"""Tests of the Textual text, number and date inputs."""

from __future__ import annotations

import pytest

pytest.importorskip("textual")
pytest.importorskip("textual_fspicker")

import datetime
from typing import TYPE_CHECKING, Any, Optional

import attrs
from attrs import Factory
from rich.text import Text
from textual.events import AppBlur, AppFocus, Key, MouseDown, MouseUp
from textual.geometry import Region
from textual.widgets import (
    Button,
    Input,
    TextArea,
)
from textual.widgets.input import Selection
from textual_fspicker import FileSave

from composeui.core._views.inputs import HIGHLIGHT_COLORS, MAX_HIGHLIGHT_SIZE
from composeui.core.registry import RendererType
from composeui.core.view import (
    STRETCH,
    DateInputView,
    FilePathInputView,
    FloatInputView,
    HorizontalView,
    InputView,
    IntInputView,
    MainView,
    ParsedInputView,
    TextAreaView,
    TextEditorView,
    View,
    child,
    define_view,
)
from composeui.textualcore._renderers.navigation import TextualMainRenderer
from composeui.textualcore.textualrenderer import (
    PIXELS_PER_ROW,
    ROW_INVALID_CLASS,
    TextualWidgetRenderer,
)
from composeui.textualcore.widgets.composedateinput import (
    ComposeCalendar,
    ComposeDateInput,
    ComposeMonth,
)
from composeui.textualcore.widgets.composeinput import ComposeInput
from composeui.textualcore.widgets.composepasswordinput import ComposePasswordInput
from composeui.textualcore.widgets.composerange import ComposeDateRangeInput
from composeui.textualcore.widgets.composetextarea import ComposeTextArea
from composeui.textualcore.widgets.composetexteditor import ComposeTextEditorBox
from tests.bookings import BookingMainView
from tests.deck import DECK_HEIGHT, EXPORT, DeckMainView, EnlargeDeckMainView, SizedDeckMainView
from tests.hours import HoursMainView
from tests.memory import MemoryMainView, memory_mb, memory_text
from tests.passwords import ServerMainView
from tests.pipeform import PipeMainView
from tests.ranges import FIRST_DAY, RangesMainView
from tests.textualform import TextualDemoMainView

if TYPE_CHECKING:
    from pathlib import Path

    from textual.app import App
    from textual.pilot import Pilot
    from textual.widget import Widget


from tests.textualcore.support import (
    _app_of,
    _click_laid_out,
    _field_widget,
    _names,
    _type_at_once,
    _wait_for_screen,
    _wait_until,
    _widget,
)


async def _focus(pilot: Pilot[Any], widget: Widget) -> None:
    """Focus `widget`, and wait until Textual has handled it.

    `Widget.focus` only queues the focus, which selects an `Input`'s whole text: a key pressed
    before goes to another widget, or is undone by that selection.
    """
    widget.focus()
    await _wait_until(
        pilot,
        lambda: (
            widget.has_focus
            and (not isinstance(widget, Input) or widget.selected_text == widget.value)
        ),
    )


@pytest.mark.asyncio
async def test_a_text_area_takes_several_lines_and_finishes_editing_when_left_after_a_change() -> (
    None
):
    view = PipeMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    comment = view.pages.inputs.pipe_form.comment
    edited: list[str] = []
    finished: list[None] = []
    comment.text_edited.connect(edited.append)
    comment.editing_finished.connect(lambda: finished.append(None))

    async with app.run_test() as pilot:
        area = _field_widget(comment.renderer)
        assert isinstance(area, TextArea)
        await _focus(pilot, area)
        await pilot.press(*"North", "enter", *"side")
        await pilot.pause()

        assert comment.text == "North\nside"
        assert finished == []  # Enter starts a new line
        await pilot.press("tab")
        await pilot.pause()
        assert not area.has_focus  # Tab goes to the next field, not into the text
        assert finished == [None]

        comment.text = "Set by the app"
        await pilot.pause()
        await _focus(pilot, area)
        await pilot.pause()
        await pilot.press("tab")
        await pilot.pause()

        assert area.text == "Set by the app"  # kept through the focus and its loss
        assert edited[-1] == "North\nside"  # the app's text is no edit


def _editor_box(view: DeckMainView) -> ComposeTextEditorBox:
    box = _widget(view.deck)
    assert isinstance(box, ComposeTextEditorBox)
    return box


@pytest.mark.asyncio
async def test_a_text_editor_numbers_its_lines_keeps_them_whole_and_indents_with_tab() -> None:
    view = DeckMainView()
    app = _app_of(view)
    editor = _editor_box(view).editor

    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        assert editor.render_line(1).text.lstrip().startswith("2 ")  # its line's number
        view.deck.text = f"P line {'x' * 200}\nP ncpus 2"
        await pilot.pause()
        assert editor.max_scroll_x > 0  # the long line scrolls rather than wraps

        app.screen.set_focus(editor)
        await pilot.pause()
        await pilot.press("tab")
        await pilot.pause()
        assert view.deck.text.startswith("    P line ")
        assert app.focused is editor  # Tab types, it doesn't leave


@pytest.mark.asyncio
async def test_a_correction_keeps_the_cursor_in_the_text_and_is_undone_with_the_key() -> None:
    view = DeckMainView()
    view.deck.text = "one\nab end"
    view.deck.text_edited.connect(lambda text: setattr(view.deck, "text", text.upper()))
    app = _app_of(view)
    editor = _editor_box(view).editor

    async with app.run_test(size=(80, 24)) as pilot:
        app.screen.set_focus(editor)
        editor.move_cursor((1, 2))
        for key in "cd":
            await pilot.press(key)
            await pilot.pause()
        assert (editor.text, editor.cursor_location) == ("ONE\nABCD END", (1, 4))

        await pilot.press("ctrl+z")
        await pilot.pause()
        assert editor.text == view.deck.text == "ONE\nABC END"
        await pilot.press("ctrl+y")
        await pilot.pause()
        assert (editor.text, editor.cursor_location) == ("ONE\nABCD END", (1, 4))
        await pilot.press("ctrl+z")
        await pilot.pause()
        await pilot.press("ctrl+z")  # back to the app's own text, which is corrected in turn
        await pilot.pause()
        assert editor.text == view.deck.text == "ONE\nAB END"

        view.deck.text = "another file"  # not while the user types: from its start
        await pilot.pause()
        assert editor.cursor_location == (0, 0)


@pytest.mark.asyncio
async def test_a_character_that_a_callback_adds_is_undone_and_redone_with_the_key() -> None:
    view = DeckMainView()
    view.deck.text = ""
    view.deck.text_edited.connect(
        lambda text: setattr(view.deck, "text", f"{text})" if text.endswith("(") else text)
    )
    app = _app_of(view)
    editor = _editor_box(view).editor

    async with app.run_test(size=(80, 24)) as pilot:
        app.screen.set_focus(editor)
        for key in ("a", "enter", "b", "("):
            await pilot.press(key)
            await pilot.pause()
        assert (editor.text, editor.cursor_location) == ("a\nb()", (1, 2))

        await pilot.press("ctrl+z")
        assert editor.text == "a\n"
        await pilot.press("ctrl+y")
        assert (editor.text, editor.cursor_location) == ("a\nb()", (1, 2))


@pytest.mark.asyncio
async def test_a_correction_far_from_the_cursor_does_not_scroll_to_it() -> None:
    view = DeckMainView()
    view.deck.text = "line\n" * 100 + "404"

    def count(text: str) -> None:
        lines = text.rpartition("\n")[0]
        view.deck.text = f"{lines}\n{len(lines)}"

    view.deck.text_edited.connect(count)
    app = _app_of(view)
    editor = _editor_box(view).editor

    async with app.run_test(size=(80, 24)) as pilot:
        app.screen.set_focus(editor)
        editor.move_cursor((2, 0))
        await pilot.press("x")
        await pilot.pause()
        assert editor.text.endswith("\n500")
        assert (editor.cursor_location, editor.scroll_offset.y) == ((2, 1), 0)


@pytest.mark.asyncio
async def test_a_callback_that_changes_the_line_ends_alone_leaves_each_edit_to_undo() -> None:
    view = DeckMainView()
    view.deck.text = ""
    view.deck.text_edited.connect(
        lambda text: setattr(view.deck, "text", text.replace("\n", "\r\n"))
    )
    app = _app_of(view)
    editor = _editor_box(view).editor

    async with app.run_test(size=(80, 24)) as pilot:
        app.screen.set_focus(editor)
        for key in ("a", "enter", "b"):
            await pilot.press(key)
            await pilot.pause()
        assert editor.text == "a\nb"

        await pilot.press("ctrl+z")
        assert editor.text == "a\n"


@pytest.mark.asyncio
async def test_an_enlarged_text_editor_types_its_key_and_leaves_escape_to_its_text() -> None:
    view = EnlargeDeckMainView()
    app = _app_of(view)
    box = _editor_box(view)
    editor = box.editor

    async with app.run_test(size=(80, 40)) as pilot:
        await pilot.pause()
        own = box.region
        box.save.focus()  # in its bar, the key enlarges it
        await pilot.press("f")
        assert app.screen.maximized is box
        await pilot.pause()
        assert box.region.height > max(30, own.height)

        app.screen.set_focus(editor)
        await pilot.press("f")  # in its text, the key types
        assert view.deck.text == f"f{EXPORT}"
        assert app.screen.maximized is box

        await pilot.press("escape")
        assert app.focused is box.search  # the next widget, in the editor
        await pilot.press(*"comm")
        await pilot.press("escape")  # a search with text: emptied first
        assert (box.search.value, app.focused) == ("", editor)
        assert app.screen.maximized is box

        await pilot.press("escape", "escape")  # out of the text, then from the empty search
        assert app.screen.maximized is None
        await pilot.pause()
        assert box.region == own

        view.deck.is_read_only = True  # nothing in it takes Escape: the first puts it back
        app.screen.set_focus(editor)
        await pilot.press("f")
        assert app.screen.maximized is box
        await pilot.press("escape")
        assert app.screen.maximized is None


@pytest.mark.asyncio
async def test_a_text_editor_colors_its_syntax_and_again_as_the_user_types() -> None:
    view = DeckMainView()
    view.deck.text = "x = 1"
    view.deck.language = "python"
    app = _app_of(view)
    editor = _editor_box(view).editor

    def color(y: int, x: int) -> str | None:
        """Get the color of a cell of the text, as drawn, its line's number left out."""
        x += editor.gutter_width
        for segment in editor.render_line(y):
            if x < len(segment.text):
                style = segment.style
                return None if style is None or style.color is None else style.color.name
            x -= len(segment.text)
        return None

    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        is_dark = app.current_theme.dark
        assert color(0, 4) == HIGHLIGHT_COLORS["number"][is_dark]  # 1
        app.screen.set_focus(editor)
        await pilot.pause()
        await pilot.press("home", *'"""')
        await pilot.pause()
        assert color(0, 7) == HIGHLIGHT_COLORS["string"][is_dark]  # 1, now in a string

        view.deck.language = None
        await pilot.pause()
        assert color(0, 7) != HIGHLIGHT_COLORS["string"][is_dark]

        number = HIGHLIGHT_COLORS["number"][is_dark]
        view.deck.text = "1" * (MAX_HIGHLIGHT_SIZE + 1)  # too long to color after each edit
        view.deck.language = "python"
        await pilot.pause()
        assert color(0, 1) != number  # past the caret, which takes its own colors
        view.deck.is_read_only = True  # colored once
        await pilot.pause()
        assert color(0, 1) == number


@pytest.mark.asyncio
async def test_a_text_editor_s_search_gets_the_keys_typed_at_once_after_its_shortcut() -> None:
    view = DeckMainView()
    app = _app_of(view)
    box = _editor_box(view)
    text = view.deck.text

    async with app.run_test() as pilot:
        app.screen.set_focus(box.editor)
        await pilot.pause()
        _type_at_once(app, "ctrl+f", "a", "b")
        await _wait_until(pilot, lambda: box.search.value == "ab")
        assert view.deck.text == text


@pytest.mark.asyncio
async def test_a_text_editor_s_search_follows_the_user_s_edits_and_the_app_s_text() -> None:
    view = DeckMainView()
    app = _app_of(view)
    box = _editor_box(view)
    editor = box.editor

    def matches() -> str:
        return str(box.matches.render())

    def background(y: int, x: int) -> str | None:
        """Get the background of a cell of the text, as drawn, its line's number left out."""
        line = editor.render_line(y)
        x += editor.gutter_width
        for segment in line:
            if x < len(segment.text):
                style = segment.style
                return None if style is None or style.bgcolor is None else style.bgcolor.name
            x -= len(segment.text)
        return None

    async with app.run_test(size=(80, 24)) as pilot:
        app.screen.set_focus(editor)
        await pilot.pause()
        await pilot.press("ctrl+f", *"comm")
        await pilot.pause()
        # the current match, F comm, then the other one, study.comm
        assert (matches(), background(1, 2), background(1, 13)) == ("1 of 2", "#f59e0b", "#fde68a")
        await pilot.press("enter")
        await pilot.pause()
        assert (matches(), background(1, 13)) == ("2 of 2", "#f59e0b")

        app.screen.set_focus(editor)
        await pilot.pause()
        keys = ["space" if key == " " else key for key in "F comm run.comm D 2"]
        editor.move_cursor(editor.document.end)
        await pilot.press("enter", *keys)
        await pilot.pause()
        assert view.deck.text.endswith("P ncpus 2\nF comm run.comm D 2")
        await pilot.pause()
        assert matches() == "2 of 4"

        view.deck.text = "P version stable"
        await pilot.pause()
        assert matches() == "No match"
        await _focus(pilot, box.search)
        await pilot.press("enter")  # no match to go to
        await pilot.pause()
        assert matches() == "No match"
        view.deck.text = EXPORT
        await pilot.pause()
        assert matches() == "2 of 2"  # the one shown before
        await pilot.press("escape")
        await _wait_until(pilot, lambda: editor.has_focus)
        await pilot.pause()
        assert (box.search.value, matches(), app.focused) == ("", "", editor)


@pytest.mark.asyncio
async def test_a_text_editor_s_bar_names_its_file_and_says_where_the_caret_is() -> None:
    view = DeckMainView()
    app = _app_of(view)
    box = _editor_box(view)

    def bar() -> tuple[str, str]:
        return str(box.file_name.render()), str(box.position.render())

    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        assert bar() == ("study.export", "Line 1, column 1")
        app.screen.set_focus(box.editor)
        await pilot.pause()
        await pilot.press("down", "end")
        await pilot.pause()
        assert bar()[1] == f"Line 2, column {len('F comm study.comm D 1') + 1}"

        view.deck.export_filename = "run.export"
        view.deck.texts = {**view.deck.texts, "position": "Ligne {line}, colonne {column}"}
        await pilot.pause()
        assert bar() == ("run.export", "Ligne 2, colonne 22")


@pytest.mark.asyncio
@pytest.mark.parametrize("is_cancelled", [False, True])
async def test_a_text_editor_s_buttons_copy_its_text_and_save_it_where_the_user_picks(
    tmp_path: Path, *, is_cancelled: bool
) -> None:
    view = DeckMainView()
    app = _app_of(view)
    box = _editor_box(view)

    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        assert (str(box.copy.label), str(box.save.label)) == ("Copy all", "Save as…")
        await pilot.click(box.copy)
        await pilot.pause()
        assert app.clipboard == EXPORT

        await pilot.click(box.save)
        await pilot.pause()
        assert isinstance(app.screen, FileSave)
        # as the dialog's Save button does, or Cancel
        app.screen.dismiss(None if is_cancelled else tmp_path / "run.export")
        await pilot.pause()

    if is_cancelled:
        assert _names(tmp_path) == []
    else:
        assert (tmp_path / "run.export").read_text(encoding="utf-8") == EXPORT


@pytest.mark.asyncio
async def test_a_float_input_shows_its_value_with_at_most_its_decimals() -> None:
    view = TextualDemoMainView()
    size = view.form.size
    size.decimals = 2
    size.value = 2.71828
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None

    async with app.run_test() as pilot:
        widget = _field_widget(size.renderer)
        assert isinstance(widget, Input)
        await pilot.pause()
        # Textual reports the text set too: the rounded text doesn't replace the value
        assert (widget.value, size.value) == ("2.72", 2.71828)

        size.decimals = 0
        await pilot.pause()
        assert (widget.value, size.value) == ("3", 2.71828)

        await _focus(pilot, widget)
        await pilot.press("end", "backspace", *"1.5")
        await pilot.pause()
        assert size.value == 1.5  # what the user types is the value


@pytest.mark.asyncio
async def test_a_float_input_marks_a_refused_text_once_the_user_has_finished() -> None:
    view = TextualDemoMainView()
    size = view.form.size
    size.minimum, size.maximum = 0, 10
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None

    async with app.run_test() as pilot:
        widget = _field_widget(size.renderer)
        assert isinstance(widget, Input)
        await _focus(pilot, widget)
        for typed, value, shown in [
            ("1,5", 1.5, "1.5"),
            ("10,5", 10.5, "10.5"),
            ("1_0", None, "1_0"),  # the text stays, for the user to fix
        ]:
            await pilot.press("ctrl+shift+a", *typed)
            await pilot.pause()
            assert (widget.value, widget.has_class(ROW_INVALID_CLASS)) == (typed, False)
            await pilot.press("enter")
            await pilot.pause()
            is_invalid = widget.has_class(ROW_INVALID_CLASS)
            assert (widget.value, size.value, is_invalid) == (shown, value, typed != "1,5")
            await pilot.press("ctrl+shift+a", "2")  # a good value: the mark goes at once
            await pilot.pause()
            assert not widget.has_class(ROW_INVALID_CLASS)


@pytest.mark.asyncio
async def test_a_float_input_left_just_after_a_key_keeps_it_and_the_decimals_typed() -> None:
    view = TextualDemoMainView()
    size = view.form.size
    size.decimals = 2
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    seen: list[tuple[str, float | None]] = []
    size.text_edited.connect(lambda text: seen.append((text, size.value)))
    size.editing_finished.connect(lambda: seen.append(("finished", size.value)))

    async with app.run_test() as pilot:
        widget = _field_widget(size.renderer)
        assert isinstance(widget, ComposeInput)
        await _focus(pilot, widget)
        await pilot.press("ctrl+shift+a", *"1,23")
        # each key passes through the app, which can still hold it as `press` returns: the key
        # posted to the field below would come first
        await _wait_until(pilot, lambda: seen[-1:] == [("1,23", 1.23)])
        seen.clear()
        other = next(field for field in app.screen.query(Input) if field is not widget)
        # a click elsewhere just after a key: the blur comes before the message of the change
        widget.post_message(Key("4", "4"))
        app.screen.set_focus(other)
        await _wait_until(pilot, lambda: len(seen) == 2)
        assert (widget.value, size.value) == ("1.234", 1.234)  # more than `decimals`, as typed
        assert seen == [("1,234", 1.234), ("finished", 1.234)]

        seen.clear()  # the same after a point
        await _focus(pilot, widget)
        await pilot.press("end")
        await _wait_until(pilot, lambda: widget.selection == Selection.cursor(len(widget.value)))
        widget.post_message(Key("5", "5"))
        app.screen.set_focus(other)
        await _wait_until(pilot, lambda: len(seen) == 2)
        await pilot.pause()  # the message of the change, which reports nothing more
        assert seen == [("1.2345", 1.2345), ("finished", 1.2345)]

        for name, by_code in [("value", 3.0), ("decimals", 0)]:
            await _focus(pilot, widget)
            seen.clear()
            setattr(size, name, by_code)  # not the user's
            app.screen.set_focus(other)
            await _wait_until(pilot, lambda: not widget.has_focus)
            await pilot.pause()
            assert seen == []
        assert widget.value == "3"

        await _focus(pilot, widget)
        await pilot.press("ctrl+shift+a", *"1.50", "enter")
        await _wait_until(pilot, lambda: seen[-1:] == [("finished", 1.5)])
        assert widget.value == "1.50"  # typed with a point: left as the user wrote it


@define_view
class _LeftFieldsMainView(MainView):
    name: InputView = Factory(InputView)
    count: IntInputView = Factory(IntInputView)
    day: DateInputView = Factory(lambda: DateInputView(date_format="dd/MM/yyyy"))
    path: FilePathInputView = Factory(FilePathInputView)
    memory: ParsedInputView[int] = Factory(
        lambda: ParsedInputView(parse=memory_mb, format=memory_text)
    )
    notes: TextAreaView = Factory(TextAreaView)
    deck: TextEditorView = Factory(TextEditorView)
    other: InputView = Factory(InputView)


def _text_box(field: View) -> ComposeInput | TextArea:
    """Get the part of `field`'s widget that takes the keys."""
    parts = _widget(field).walk_children(with_self=True)
    return next(part for part in parts if isinstance(part, (ComposeInput, TextArea)))


def _click_at_once(app: App[Any], widget: Widget) -> None:
    """Click `widget` as `_type_at_once` types: the app runs nothing before."""
    x, y = widget.region.x + 3, widget.region.y + 1
    for kind in (MouseDown, MouseUp):
        app.post_message(
            kind(None, x, y, 0, 0, 1, shift=False, meta=False, ctrl=False, screen_x=x, screen_y=y)
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("name", "typed", "value", "shown"),
    [
        ("name", "Bo", "Bo", "Bo"),
        ("count", "12", 12, "12"),
        ("day", "01/03/2026", datetime.date(2026, 3, 1), "01/03/2026"),
        ("path", "runs", "runs", "runs"),
        ("memory", "4gb", 4000, "4 GB"),
        ("notes", "ab", "ab", "ab"),
        ("deck", "ab", "ab", "ab"),
    ],
)
async def test_a_field_left_while_the_app_was_busy_keeps_the_text_and_then_ends_the_edit(
    name: str, typed: str, value: object, shown: str
) -> None:
    view = _LeftFieldsMainView()
    app = _app_of(view)
    field = getattr(view, name)
    seen: list[object] = []

    def value_of() -> object:
        return field.value if hasattr(field, "value") else field.text

    field.text_edited.connect(lambda text: seen.append(("edited", text)))
    field.editing_finished.connect(lambda: seen.append(("finished", value_of())))

    async with app.run_test(size=(100, 80)) as pilot:
        await pilot.pause()
        box = _text_box(field)
        other = _widget(view.other)
        await _focus(pilot, box)

        _type_at_once(app, *("slash" if key == "/" else key for key in typed))
        _click_at_once(app, other)
        await _wait_until(pilot, lambda: other.has_focus and ("finished", value) in seen)
        await pilot.pause()  # the messages of the changes, which report nothing more

        assert (box.text if isinstance(box, TextArea) else box.value) == shown
        # the app hears the last text once, and before the end of the edit
        assert seen[-2:] == [("edited", typed), ("finished", value)]


@pytest.mark.asyncio
async def test_a_field_reports_the_keys_that_other_events_overtake() -> None:
    view = _LeftFieldsMainView()
    app = _app_of(view)
    field = view.name
    seen: list[tuple[str, str]] = []
    field.text_edited.connect(lambda text: seen.append(("edited", text)))
    field.editing_finished.connect(lambda: seen.append(("finished", field.text)))

    async with app.run_test(size=(100, 80)) as pilot:
        await pilot.pause()
        widget = _widget(field)
        assert isinstance(widget, ComposeInput)
        await _focus(pilot, widget)
        # Enter between two keys: its message comes before the one of the last text
        widget.post_message(Key("o", "o"))
        widget.call_later(widget.action_submit)
        widget.post_message(Key("k", "k"))
        await _wait_until(pilot, lambda: len(seen) == 2)
        await pilot.pause()  # the message of the last text, which reports nothing more
        assert seen == [("edited", "ok"), ("finished", "ok")]


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["name", "notes", "deck"])
async def test_a_text_set_by_code_before_the_message_of_a_key_hides_only_a_text_it_replaces(
    name: str,
) -> None:
    view = _LeftFieldsMainView()
    app = _app_of(view)
    field = getattr(view, name)
    edited: list[str] = []
    field.text_edited.connect(edited.append)

    async with app.run_test(size=(100, 80)) as pilot:
        await pilot.pause()
        box = _text_box(field)
        await _focus(pilot, box)
        box.post_message(Key("a", "a"))
        box.call_later(setattr, field, "text", "a")  # the text typed, still to report
        await _wait_until(pilot, lambda: edited != [])
        await pilot.pause()
        assert edited == ["a"]

        box.post_message(Key("b", "b"))
        box.call_later(setattr, field, "text", "by code")
        await _wait_until(pilot, lambda: field.text == "by code")
        await pilot.pause()  # the messages of both changes, which report nothing
        shown = box.text if isinstance(box, TextArea) else box.value
        assert (shown, edited) == ("by code", ["a"])


@pytest.mark.asyncio
async def test_a_float_input_keeps_its_text_while_the_user_is_in_another_window() -> None:
    view = TextualDemoMainView()
    size = view.form.size
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    finished: list[float | None] = []
    size.editing_finished.connect(lambda: finished.append(size.value))

    async with app.run_test() as pilot:
        widget = _field_widget(size.renderer)
        assert isinstance(widget, ComposeInput)
        other = next(field for field in app.screen.query(Input) if field is not widget)
        await _focus(pilot, widget)
        await pilot.press("ctrl+shift+a", *"1,")
        for _ in range(2):
            app.post_message(AppBlur())  # as the terminal tells it
            await _wait_until(pilot, lambda: not widget.has_focus)
            assert (widget.value, finished) == ("1,", [])
            app.post_message(AppFocus())
            await _wait_until(pilot, lambda: widget.has_focus)
        await pilot.press("5")
        app.screen.set_focus(other)
        await _wait_until(pilot, lambda: finished != [])
        assert (widget.value, finished) == ("1.5", [1.5])

        # the focus goes to another field meanwhile, as a job's callback can do
        await _focus(pilot, widget)
        await pilot.press("ctrl+shift+a", *"2,")
        app.post_message(AppBlur())
        await _wait_until(pilot, lambda: not widget.has_focus)
        app.screen.set_focus(other)
        await _wait_until(pilot, lambda: other.has_focus)
        assert finished == [1.5]
        app.post_message(AppFocus())
        await _wait_until(pilot, lambda: len(finished) == 2)
        assert (widget.value, finished) == ("2.", [1.5, 2.0])

        # gone and back before Textual handled the loss of the focus
        await _focus(pilot, widget)
        await pilot.press("ctrl+shift+a", *"3,")
        app.post_message(AppBlur())
        app.post_message(AppFocus())
        await _wait_until(pilot, lambda: app.screen.focused is widget)
        await pilot.press("5")
        await _wait_until(pilot, lambda: size.value == 3.5)
        assert (widget.value, finished) == ("3,5", [1.5, 2.0])

        app.post_message(AppBlur())
        await _wait_until(pilot, lambda: not widget.has_focus)
        size.is_visible = False  # by the app, meanwhile
        await _wait_until(pilot, lambda: not widget.is_on_screen)
        app.post_message(AppFocus())
        await _wait_until(pilot, lambda: len(finished) == 3)
        assert (widget.value, widget.has_focus, finished[-1]) == ("3.5", False, 3.5)


@pytest.mark.asyncio
async def test_a_date_input_keeps_its_text_while_the_user_is_in_another_window() -> None:
    view, app, _ = await _booking_app()
    finished: list[None] = []
    view.form.arrival.editing_finished.connect(lambda: finished.append(None))

    async with app.run_test() as pilot:
        date_input = _field_widget(view.form.arrival.renderer)
        assert isinstance(date_input, ComposeDateInput)
        widget = date_input.input
        await _focus(pilot, widget)
        await pilot.press("ctrl+shift+a", *"2026-11-0")
        app.post_message(AppBlur())
        await _wait_until(pilot, lambda: not widget.has_focus)
        assert (widget.value, finished) == ("2026-11-0", [])
        app.post_message(AppFocus())
        await _wait_until(pilot, lambda: widget.has_focus)
        assert (widget.value, finished) == ("2026-11-0", [])


@pytest.mark.asyncio
async def test_an_int_input_takes_only_whole_numbers_marking_one_out_of_range_by_code() -> None:
    view = HoursMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None

    async with app.run_test() as pilot:
        widget = _field_widget(view.form.opening.renderer)
        assert isinstance(widget, Input)
        await pilot.pause()
        assert widget.value == "8"
        await _focus(pilot, widget)
        await pilot.press("end", "backspace", *"1.5a")
        await pilot.pause()
        assert (widget.value, view.form.opening.value) == ("15", 15)  # "." and "a" never typed

        await pilot.press("backspace", "backspace", "-")
        await pilot.pause()
        assert view.form.opening.value is None
        await pilot.press("backspace", *"20")
        await pilot.pause()
        assert (view.form.opening.value, widget.has_class(ROW_INVALID_CLASS)) == (20, False)
        view.form.opening.minimum = 21
        await pilot.pause()
        assert widget.has_class(ROW_INVALID_CLASS)


@define_view
class _UnitsMainView(MainView):
    frequency: FloatInputView = Factory(lambda: FloatInputView(value=868.0, unit="MHz"))
    azimuth: IntInputView = Factory(lambda: IntInputView(value=90, unit="°"))


def _text_row(widget: Widget) -> str:
    """Get the row of `widget` that shows its text, between its borders, as drawn."""
    rows = widget.render_lines(Region(0, 0, *widget.outer_size))
    return rows[widget.styles.gutter.top].text[1:-1]


@pytest.mark.asyncio
async def test_a_number_field_shows_its_unit_at_its_right_the_text_stopping_before_it() -> None:
    view = _UnitsMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None

    async with app.run_test(size=(40, 12)) as pilot:
        frequency = _widget(view.frequency)
        await pilot.pause()
        assert _text_row(frequency).rstrip().endswith(" MHz")
        assert _text_row(_widget(view.azimuth)).rstrip().endswith(" °")
        # its bottom border drawn alone, as Textual can: no unit on it
        (border,) = frequency.render_lines(Region(0, 2, frequency.outer_size.width, 1))
        assert "MHz" not in border.text

        await _focus(pilot, frequency)
        await pilot.press("end", *"1234567890" * 4)  # past the field's width
        await pilot.pause()
        row = _text_row(frequency).rstrip()
        assert row.endswith(" MHz")
        assert row[: -len(" MHz")].rstrip().endswith("890")  # scrolled, ending before it
        assert view.frequency.value == float("868.0" + "1234567890" * 4)  # never the unit

        view.frequency.unit = "GHz"
        await pilot.pause()
        assert _text_row(frequency).rstrip().endswith(" GHz")
        view.frequency.unit = ""
        await pilot.pause()
        assert "GHz" not in _text_row(frequency)


@pytest.mark.asyncio
async def test_a_narrow_number_field_gives_up_its_margins_then_its_unit_for_its_number() -> None:
    view = _UnitsMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None

    async with app.run_test(size=(40, 12)) as pilot:
        frequency = _widget(view.frequency)

        async def shows(width: int, row: str) -> None:
            frequency.styles.width = width
            # with its borders: no padding makes it wider than asked
            await _wait_until(
                pilot,
                lambda: (frequency.outer_size.width, _text_row(frequency)) == (width, row),
            )

        await shows(16, " 868.0    MHz ")
        await shows(12, "868.0  MHz")
        await shows(11, " 868.0   ")  # the cursor after the number would scroll it: "68.0"
        await shows(8, "868.0 ")
        view.frequency.unit = "kg/m²·s"
        await shows(12, " 868.0    ")  # too long a unit, but room for the margins
        view.frequency.unit = "MHz"
        await shows(16, " 868.0    MHz ")


@define_view
class _UnitRow(HorizontalView):
    azimuth: IntInputView = attrs.field(
        factory=lambda: IntInputView(value=90, unit="°"), metadata={STRETCH: 0}
    )
    frequency: FloatInputView = Factory(FloatInputView)


@define_view
class _UnitRowMainView(MainView):
    row: _UnitRow = Factory(_UnitRow)


@pytest.mark.asyncio
async def test_a_field_as_wide_as_its_number_keeps_its_unit_however_short_the_number() -> None:
    view = _UnitRowMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None

    async with app.run_test(size=(40, 12)) as pilot:
        azimuth = _widget(view.row.azimuth)
        await _wait_until(pilot, lambda: _text_row(azimuth) == " 90  ° ")
        view.row.azimuth.value = 5
        await _wait_until(pilot, lambda: _text_row(azimuth) == " 5  ° ")


#: clears a Textual field of up to 12 characters, the cursor first at its end
_CLEAR = ("end", *["backspace"] * 12)


@pytest.mark.asyncio
async def test_a_parsed_field_writes_its_value_again_once_editing_ends() -> None:
    view = MemoryMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    memory = view.form.memory

    async with app.run_test() as pilot:
        widget = _field_widget(memory.renderer)
        assert isinstance(widget, Input)
        await pilot.pause()
        assert widget.value == "4096 MB"
        widget.focus()
        await pilot.press(*_CLEAR, *"4gb")
        await pilot.pause()
        assert (widget.value, memory.value) == ("4gb", 4000)  # as typed, until editing ends
        await pilot.press("enter")
        await pilot.pause()
        assert (widget.value, memory.value) == ("4 GB", 4000)


async def _booking_app() -> tuple[BookingMainView, App[None], list[Optional[datetime.date]]]:
    """Get the booking app in French, and the dates its arrival reports, as they come."""
    view = BookingMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    changes: list[Optional[datetime.date]] = []
    view.form.arrival.value_changed.connect(changes.append)
    view.set_language("fr")
    return view, app, changes


@pytest.mark.asyncio
async def test_a_date_input_is_typed_in_the_language_s_format_keeping_what_isn_t_allowed() -> None:
    view, app, changes = await _booking_app()
    arrival = view.form.arrival

    async with app.run_test(size=(80, 30)) as pilot:
        field = _field_widget(arrival.renderer)
        assert isinstance(field, ComposeDateInput)
        await pilot.pause()
        assert field.input.value == "18/10/2026"
        field.input.focus()
        await pilot.press(*_CLEAR, *"25/10/20")
        await pilot.pause()
        assert (arrival.value, changes) == (None, [None])  # emptied, then not a date yet
        await pilot.press(*"26")
        await pilot.pause()
        assert (arrival.value, changes[-1]) == (datetime.date(2026, 10, 25),) * 2
        await pilot.press(*_CLEAR, *"1/1/2027")
        await pilot.pause()
        assert arrival.value == datetime.date(2027, 1, 1)
        assert not field.has_class(ROW_INVALID_CLASS)
        await pilot.press("enter")
        await pilot.pause()
        assert field.has_class(ROW_INVALID_CLASS)  # past the maximum: refused, not replaced

        await pilot.press("end", *["backspace"] * 7, "enter")  # "01/" left
        await pilot.pause()
        assert (field.input.value, arrival.value, changes[-1]) == ("01/", None, None)
        arrival.value = datetime.date(2026, 10, 18)  # set in code: shown, not reported
        await pilot.pause()
        assert field.input.value == "18/10/2026"
        assert changes[-1] is None
        assert not field.has_class(ROW_INVALID_CLASS)


async def _open_calendar(pilot: Pilot[Any], field: ComposeDateInput) -> None:
    """Click the date's button, once it takes a click, and wait for its calendar.

    A button pressed less than 0.2 s ago ignores a click: on a slow machine, the last one.
    """
    await _click_laid_out(pilot, field.button)
    await _wait_for_screen(pilot, ComposeCalendar, ComposeMonth)


@pytest.mark.asyncio
async def test_a_date_input_s_calendar_names_its_days_in_the_language_and_keeps_to_the_range() -> (
    None
):
    view, app, changes = await _booking_app()
    arrival = view.form.arrival
    texts: list[str] = []
    arrival.text_changed.connect(texts.append)
    arrival.text_edited.connect(lambda text: texts.append(f"typed {text}"))
    finished: list[None] = []
    arrival.editing_finished.connect(lambda: finished.append(None))

    async with app.run_test(size=(80, 30)) as pilot:
        field = _field_widget(arrival.renderer)
        assert isinstance(field, ComposeDateInput)
        await pilot.pause()
        await _open_calendar(pilot, field)
        month = app.screen.query_one(ComposeMonth)
        assert month.has_focus
        rendered = month.render()
        assert isinstance(rendered, Text)
        title, names, *_ = rendered.plain.split("\n")
        assert "octobre 2026" in title
        assert names.split() == ["lu", "ma", "me", "je", "ve", "sa", "di"]
        await pilot.press("down", "pagedown", "enter")  # a week on, then a month on
        await pilot.pause()
        assert not isinstance(app.screen, ComposeCalendar)
        assert (arrival.value, field.input.value) == (datetime.date(2026, 11, 25), "25/11/2026")
        assert changes == [datetime.date(2026, 11, 25)]
        assert texts == ["25/11/2026"]  # picked, not typed
        await _focus(pilot, field.input)
        await pilot.press("enter")
        await pilot.pause()
        assert finished == []  # so no edit of the text to finish
        await _open_calendar(pilot, field)
        await pilot.press("enter")  # the same day again: nothing to report
        await pilot.pause()
        assert (changes, texts) == ([datetime.date(2026, 11, 25)], ["25/11/2026"])

        await _open_calendar(pilot, field)
        month = app.screen.query_one(ComposeMonth)
        await pilot.press("pagedown", "pagedown")  # past the maximum: its last day
        await pilot.pause()
        assert month.cursor == datetime.date(2026, 12, 31)
        # a click on a day: the 1st, on the first week's Tuesday
        await pilot.click(month, offset=(1 * 3 + 2, 2))
        await pilot.pause()
        assert arrival.value == datetime.date(2026, 12, 1)
        await _open_calendar(pilot, field)
        await pilot.press("escape")
        await pilot.pause()
        assert not isinstance(app.screen, ComposeCalendar)
        assert changes == [datetime.date(2026, 11, 25), datetime.date(2026, 12, 1)]


@pytest.mark.asyncio
async def test_a_date_range_s_end_typed_before_its_start_moves_the_start_to_it() -> None:
    view = RangesMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    days = view.days
    changes: list[tuple[datetime.date | None, datetime.date | None]] = []
    days.value_changed.connect(changes.append)

    async with app.run_test(size=(100, 24)) as pilot:
        field = _field_widget(days.renderer)
        assert isinstance(field, ComposeDateRangeInput)
        await pilot.pause()
        assert [part.input.value for part in field.fields] == ["09/01/2014", ""]
        assert field.end.input.placeholder == "End"

        await _focus(pilot, field.end.input)
        await pilot.press(*"08/31/2014")
        await pilot.pause()

        august = datetime.date(2014, 8, 31)
        assert (days.value, changes) == ((august, august), [(august, august)])
        assert field.start.input.value == "08/31/2014"  # the start followed
        days.value = (None, FIRST_DAY)
        await pilot.pause()
        await _focus(pilot, field.start.input)
        await pilot.press(*"09/05/2014")  # after the end: the end follows
        await pilot.pause()
        fifth = datetime.date(2014, 9, 5)
        assert (days.value, field.end.input.value) == ((fifth, fifth), "09/05/2014")


@pytest.mark.asyncio
async def test_editing_finished_fires_on_blur_not_just_enter() -> None:
    """Check that an edit finishes as the user leaves the field, not just at Enter.

    `Input.Submitted` alone only covers Enter: tabbing or clicking away from a field (a common
    way to fill out a form) used to never run a check connected to `editing_finished`.
    """
    view = PipeMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None

    async with app.run_test() as pilot:
        await pilot.pause()
        widget = _field_widget(view.pages.inputs.pipe_form.main_pipe.radius.renderer)
        await _focus(pilot, widget)
        await pilot.press("5")  # replaces the text, which the focus selected
        await pilot.pause()
        await pilot.press("tab")
        await pilot.pause()

        assert view.pages.inputs.pipe_form.log_view.is_visible
        assert "incident radius" in view.pages.inputs.pipe_form.log_view.log_message


@pytest.mark.asyncio
async def test_a_failing_pipe_check_marks_the_fields_it_names() -> None:
    view = PipeMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    form = view.pages.inputs.pipe_form
    rows = [
        form.main_pipe.radius,
        form.main_pipe.width,
        form.incident_pipe.half_length,
        form.incident_pipe.radius,
    ]

    def marked() -> list[bool]:
        return [_field_widget(row.renderer).has_class(ROW_INVALID_CLASS) for row in rows]

    async with app.run_test() as pilot:
        await pilot.pause()
        radius = _field_widget(form.main_pipe.radius.renderer)
        await _focus(pilot, radius)
        clear = ["end"] + ["backspace"] * 10  # Textual's ctrl+a only goes to the start
        await pilot.press(*clear, *"300", "tab")
        await pilot.pause()
        # radius + width > the incident half length: the incident radius isn't involved
        assert marked() == [True, True, True, False]

        await _focus(pilot, radius)
        await pilot.press(*clear, *"50", "tab")
        await pilot.pause()
        assert marked() == [False, False, False, False]


@define_view
class _TextFieldsMainView(MainView):
    name: InputView = Factory(InputView)


@pytest.mark.asyncio
async def test_a_text_field_keeps_the_text_code_sets_after_a_change_textual_reports_later() -> None:
    view = _TextFieldsMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    seen: list[str] = []
    view.name.text_changed.connect(seen.append)
    view.name.text_edited.connect(seen.append)

    async with app.run_test() as pilot:
        await pilot.pause()
        assert isinstance(view.name.renderer, TextualWidgetRenderer)
        text_input = view.name.renderer.widget
        assert isinstance(text_input, ComposeInput)
        text_input.focus()
        # a key's edit, its `Changed` message queued; the app's text comes before Textual
        # handles it, as a job's result can
        text_input.insert_text_at_cursor("a")
        view.name.text = "Ada"
        await pilot.pause()

        assert (view.name.text, text_input.value, seen) == ("Ada", "Ada", [])


@pytest.mark.asyncio
async def test_a_date_input_s_calendar_keeps_off_the_days_before_its_minimum() -> None:
    view, app, changes = await _booking_app()
    arrival = view.form.arrival

    async with app.run_test(size=(80, 30)) as pilot:
        field = _field_widget(arrival.renderer)
        assert isinstance(field, ComposeDateInput)
        await pilot.pause()
        arrival.minimum = datetime.date(2026, 10, 10)
        await pilot.pause()
        await _open_calendar(pilot, field)
        month = app.screen.query_one(ComposeMonth)
        await pilot.click(month, offset=(3 * 3 + 2, 2))  # Thursday the 1st, before it
        await pilot.click(month, offset=(1, 12))  # under the weeks
        await pilot.click(month, offset=(1, 0))  # the title's left: the month before
        await pilot.pause()
        cursor = month.cursor
        await pilot.press("enter")
        await pilot.pause()

        assert cursor == datetime.date(2026, 10, 10)  # as near the month before as allowed
        assert (arrival.value, changes) == (cursor, [cursor])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("edge", "keys", "title"),
    [
        (datetime.date.max, ("right", "down", "pagedown"), "9999"),
        (datetime.date.min, ("left", "up", "pageup"), " 1 "),
    ],
)
async def test_a_date_input_s_calendar_opens_and_stops_on_the_first_and_last_dates(
    edge: datetime.date, keys: tuple[str, str, str], title: str
) -> None:
    view, app, _ = await _booking_app()
    arrival = view.form.arrival

    async with app.run_test(size=(80, 30)) as pilot:
        field = _field_widget(arrival.renderer)
        assert isinstance(field, ComposeDateInput)
        arrival.minimum, arrival.maximum = None, None
        arrival.value = edge
        await pilot.pause()
        await _open_calendar(pilot, field)
        month = app.screen.query_one(ComposeMonth)
        for key in keys:
            await pilot.press(key)
            await pilot.pause()
            assert month.cursor == edge
        rendered = month.render()
        assert isinstance(rendered, Text)
        assert title in rendered.plain.split("\n")[0]


@pytest.mark.asyncio
async def test_a_date_input_s_calendar_picks_no_day_outside_a_range_changed_while_open() -> None:
    view, app, changes = await _booking_app()
    arrival = view.form.arrival

    async with app.run_test(size=(80, 30)) as pilot:
        field = _field_widget(arrival.renderer)
        assert isinstance(field, ComposeDateInput)
        await pilot.pause()
        await _open_calendar(pilot, field)
        month = app.screen.query_one(ComposeMonth)
        month.maximum = datetime.date(2026, 10, 15)  # under the cursor, on the 18th
        await pilot.press("enter")
        await pilot.click(month, offset=(7 * 3 + 1, 2))  # right of the week's last day
        await pilot.pause()

        assert changes == []
        assert isinstance(app.screen, ComposeCalendar)


@pytest.mark.asyncio
async def test_a_text_editor_takes_the_lines_of_its_height_until_enlarged() -> None:
    view = SizedDeckMainView()
    app = _app_of(view)
    box = _editor_box(view)
    lines = DECK_HEIGHT // PIXELS_PER_ROW

    async with app.run_test(size=(80, 40)) as pilot:
        # without its height, it takes the terminal's spare height
        await _wait_until(pilot, lambda: box.editor.region.height == lines)
        box.save.focus()  # in its bar, the key enlarges it

        await pilot.press("f")
        await _wait_until(
            pilot, lambda: app.screen.maximized is box and box.editor.region.height > lines
        )
        enlarged = box.editor.region.height
        view.deck.height = 5 * PIXELS_PER_ROW  # taken once back
        await pilot.pause()
        assert box.editor.region.height == enlarged

        box.save.focus()
        await pilot.press("f")
        await _wait_until(pilot, lambda: box.editor.region.height == 5)
        view.deck.height = None
        await _wait_until(pilot, lambda: box.editor.region.height > lines)


@pytest.mark.asyncio
async def test_a_password_field_shows_and_copies_its_text_only_after_its_button() -> None:
    view = ServerMainView()
    app = _app_of(view)
    token = view.form.token
    token.show_text = "[Show]"
    finished: list[str] = []
    token.editing_finished.connect(lambda: finished.append(token.text))
    field = _field_widget(token.renderer)
    assert isinstance(field, ComposePasswordInput)
    box = field.input

    def drawn() -> str:
        return "".join(strip.text for strip in box.render_lines(box.region.reset_offset))

    async with app.run_test(size=(80, 40)) as pilot:
        app.copy_to_clipboard("before")
        field.input.focus()
        await pilot.press(*"hf[1", "ctrl+shift+a", "ctrl+c", "ctrl+x")
        assert ("hf[1" in drawn(), app.clipboard, str(field.button.label)) == (
            False,
            "before",
            "[Show]",
        )

        await _click_laid_out(pilot, field.button)
        await _wait_until(pilot, lambda: str(field.button.label) == "Hide")
        await pilot.press("ctrl+shift+a", "ctrl+c")  # still in the field
        assert ("hf[1" in drawn(), app.clipboard, token.text) == (True, "hf[1", "hf[1")
        app.copy_to_clipboard("before")
        await _click_laid_out(pilot, field.button)
        await _wait_until(pilot, lambda: str(field.button.label) == "[Show]")
        await pilot.press("ctrl+c")
        assert ("hf[1" in drawn(), app.clipboard, finished) == (False, "before", [])

        await _click_laid_out(pilot, field.button)
        await _wait_until(pilot, lambda: str(field.button.label) == "Hide")
        await pilot.press("ctrl+x")
        assert token.text == ""
        token.text = "hf_app"  # the user asked to see their own
        assert ("hf_app" in drawn(), str(field.button.label)) == (False, "[Show]")

        for part in (token, view.form):  # disabled, its button can't hide the text
            await _click_laid_out(pilot, field.button)
            await _wait_until(pilot, lambda: str(field.button.label) == "Hide")
            assert "hf_app" in drawn()
            part.is_enabled = False
            await _wait_until(pilot, lambda: str(field.button.label) == "[Show]")
            assert "hf_app" not in drawn()
            part.is_enabled = True
            await pilot.pause()
            assert "hf_app" not in drawn()
        pressed = Button.Pressed(field.button)
        view.form.is_enabled = False
        field.on_button_pressed(pressed)  # a press on its way as the app disabled the form
        assert "hf_app" not in drawn()
        view.form.is_enabled = True

        valid = box.styles.border_top
        token.log_message = "Refused"
        await _wait_until(pilot, lambda: box.styles.border_top != valid)
        token.log_message = ""
        await _wait_until(pilot, lambda: box.styles.border_top == valid)


def _not_a_weekend(_view: object, _attribute: object, value: Optional[datetime.date]) -> None:
    if value is not None and value.weekday() >= 5:
        msg = "a weekend"
        raise ValueError(msg)


@define_view
class _WeekdayView(DateInputView):
    value: Optional[datetime.date] = attrs.field(
        default=datetime.date(2026, 10, 2), validator=_not_a_weekend
    )


@define_view
class _WeekdayMainView(MainView):
    day: _WeekdayView = child(_WeekdayView, date_format="yyyy-MM-dd")


@pytest.mark.asyncio
async def test_a_day_picked_in_the_calendar_that_the_view_refuses_goes_at_once() -> None:
    view = _WeekdayMainView()
    changes: list[object] = []
    view.day.value_changed.connect(changes.append)
    view.day.text_changed.connect(changes.append)

    async with _app_of(view).run_test(size=(80, 30)) as pilot:
        field = _widget(view.day)
        assert isinstance(field, ComposeDateInput)
        await pilot.pause()
        await _open_calendar(pilot, field)
        await pilot.press("right", "enter")  # a Saturday
        await pilot.pause()
        assert (field.input.value, changes) == ("2026-10-02", [])
        assert field.input.has_focus
        await _open_calendar(pilot, field)
        await pilot.press("left", "enter")
        await pilot.pause()
        assert (field.input.value, view.day.value) == ("2026-10-01", datetime.date(2026, 10, 1))


@define_view
class _ShortNameView(InputView):
    text: str = attrs.field(default="", validator=attrs.validators.max_len(2))


@define_view
class _ShortNotesView(TextAreaView):
    text: str = attrs.field(default="", validator=attrs.validators.max_len(2))


@define_view
class _ShortTextsMainView(MainView):
    name: _ShortNameView = child(_ShortNameView)
    notes: _ShortNotesView = child(_ShortNotesView)


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["name", "notes"])
async def test_a_field_left_before_textual_reports_a_refused_key_ends_its_edit(name: str) -> None:
    view = _ShortTextsMainView()
    field = getattr(view, name)
    finished: list[str] = []
    field.editing_finished.connect(lambda: finished.append(field.text))
    app = _app_of(view)

    async with app.run_test() as pilot:
        widget = _widget(field)
        assert isinstance(widget, (ComposeInput, ComposeTextArea))
        await _focus(pilot, widget)
        await pilot.press("a", "b")
        await _wait_until(pilot, lambda: field.text == "ab")
        # the blur comes before the message of the change
        widget.post_message(Key("c", "c"))
        app.screen.set_focus(None)
        await _wait_until(pilot, lambda: finished != [])
        await pilot.pause()
        shown = widget.value if isinstance(widget, ComposeInput) else widget.text
        assert (finished, field.text, shown) == (["ab"], "ab", "ab")
