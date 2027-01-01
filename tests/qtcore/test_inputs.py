"""Tests of the Qt text, number and date inputs."""

from __future__ import annotations

import datetime
from typing import TYPE_CHECKING, Any, cast

import pytest
from qtpy.QtCore import QDate, QLocale, Qt
from qtpy.QtGui import QColor, QPalette
from qtpy.QtWidgets import (
    QApplication,
    QFileDialog,
    QLineEdit,
    QMainWindow,
    QMenu,
    QPlainTextEdit,
    QSpinBox,
    QStackedWidget,
    QTableView,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from composeui.core._views.inputs import HIGHLIGHT_COLORS, MAX_HIGHLIGHT_SIZE
from composeui.core.registry import RendererType
from composeui.core.theme import Theme
from composeui.core.view import (
    FloatInputView,
    FormDateRangeInputView,
    FormView,
    InputView,
    IntInputView,
    MainView,
    TextAreaView,
    TextEditorView,
    child,
    define_view,
)
from composeui.qtcore.widgets.qdatefield import QDateField, QDateRangeField
from composeui.qtcore.widgets.qpasswordfield import QPasswordField
from composeui.qtcore.widgets.qtexteditor import QTextEditorBox
from composeui.qtcore.widgets.qunitlabel import QUnitLabel
from tests.bookings import BookingMainView
from tests.deck import DECK_HEIGHT, EXPORT, DeckMainView, EnlargeDeckMainView, SizedDeckMainView
from tests.formdialog import PipeMainView as DialogPipeMainView
from tests.hours import HoursMainView
from tests.memory import MemoryMainView
from tests.passwords import ServerMainView
from tests.pipeform import PipeMainView
from tests.ranges import FIRST_DAY, RangesMainView

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    from pytestqt.qtbot import QtBot

    from composeui.qtcore.theme import AppTheme

from tests.qtcore.support import _field_widget, _widget


@pytest.mark.parametrize("name", ["is_enabled", "is_visible"])
@pytest.mark.parametrize("view_type", [InputView, TextAreaView])
def test_a_field_disabled_or_hidden_as_the_user_types_ends_the_edit(
    qtbot: QtBot, view_type: type[InputView | TextAreaView], name: str
) -> None:
    view = view_type()
    finished: list[str] = []
    view.editing_finished.connect(lambda: finished.append(view.text))
    view.render(RendererType.QT)
    field = _widget(view)
    window = QWidget()
    qtbot.addWidget(window)
    layout = QVBoxLayout(window)
    layout.addWidget(field)
    layout.addWidget(QLineEdit())  # Qt gives it the focus
    window.show()
    window.activateWindow()
    field.setFocus()
    qtbot.waitUntil(field.hasFocus)
    qtbot.keyClicks(field, "Pipe A")
    assert finished == []

    setattr(view, name, False)
    assert finished == ["Pipe A"]


def test_input_renderer_round_trips_typed_text(qtbot: QtBot) -> None:
    view = PipeMainView()
    view.render(RendererType.QT)
    name_widget = _field_widget(view.pages.inputs.pipe_form.name)
    assert isinstance(name_widget, QLineEdit)
    assert name_widget.text() == ""

    name_widget.show()
    name_widget.setFocus()
    qtbot.keyClicks(name_widget, "PipeTShape")
    assert view.pages.inputs.pipe_form.name.text == "PipeTShape"
    assert view.pages.inputs.pipe_form.name.log_message == ""  # _check_name ran via text_edited

    # a change the user didn't type, e.g. a paste or a completer's, reaches the view too
    name_widget.setText("direct")
    assert view.pages.inputs.pipe_form.name.text == "direct"


def test_a_failing_pipe_check_outlines_the_fields_it_names(qtbot: QtBot) -> None:
    view = PipeMainView()
    view.render(RendererType.QT)
    form = view.pages.inputs.pipe_form
    radius_widget = _field_widget(form.main_pipe.radius)
    assert isinstance(radius_widget, QLineEdit)
    named = [form.main_pipe.radius, form.main_pipe.width, form.incident_pipe.half_length]

    def outlined() -> list[bool]:
        return [
            _field_widget(row).styleSheet() != "" for row in (*named, form.incident_pipe.radius)
        ]

    radius_widget.show()
    radius_widget.setFocus()
    radius_widget.selectAll()
    qtbot.keyClicks(radius_widget, "300")
    qtbot.keyClick(radius_widget, Qt.Key.Key_Return)
    # radius + width > the incident half length: the incident radius isn't involved
    assert outlined() == [True, True, True, False]

    radius_widget.selectAll()
    qtbot.keyClicks(radius_widget, "50")
    qtbot.keyClick(radius_widget, Qt.Key.Key_Return)
    assert outlined() == [False, False, False, False]


@pytest.mark.parametrize(
    ("make_view", "read"),
    [
        (InputView, lambda view: view.text),
        (FloatInputView, lambda view: view.value),
        (IntInputView, lambda view: view.value),
        (TextAreaView, lambda view: view.text),
    ],
    ids=["text", "float", "int", "text_area"],
)
def test_an_edit_is_reported_once_the_view_has_it(
    qtbot: QtBot,
    make_view: Callable[[], InputView | FloatInputView | IntInputView | TextAreaView],
    read: Callable[[Any], object],
) -> None:
    """A check run on each edit (`text_edited`) reads the edited value, not the one before."""
    view = make_view()
    view.render(RendererType.QT)
    field = _widget(view)
    qtbot.addWidget(field)
    seen: list[object] = []
    view.text_edited.connect(lambda _text: seen.append(read(view)))
    field.show()
    field.setFocus()

    qtbot.keyClicks(field, "42")

    assert seen[-2:] in (["4", "42"], [4.0, 42.0], [4, 42])


def test_a_text_area_takes_several_lines_and_finishes_editing_when_left_after_a_change(
    qtbot: QtBot,
) -> None:
    view = PipeMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.show()
    # active, for the area to take the focus and lose it
    with qtbot.waitActive(window):
        window.activateWindow()
    comment = view.pages.inputs.pipe_form.comment
    area = _field_widget(comment)
    assert isinstance(area, QPlainTextEdit)
    finished: list[None] = []
    comment.editing_finished.connect(lambda: finished.append(None))
    area.setFocus()
    qtbot.waitUntil(area.hasFocus)

    qtbot.keyClicks(area, "North")
    qtbot.keyClick(area, Qt.Key.Key_Return)
    qtbot.keyClicks(area, "side")

    assert comment.text == "North\nside"
    assert finished == []  # Enter starts a new line
    qtbot.keyClick(area, Qt.Key.Key_Tab)
    assert not area.hasFocus()  # Tab goes to the next field, not into the text
    assert finished == [None]

    comment.text = "Set by the app"
    area.setFocus()
    qtbot.keyClick(area, Qt.Key.Key_Tab)

    assert area.toPlainText() == "Set by the app"  # kept through the focus and its loss


def _shown_editor(qtbot: QtBot, view: DeckMainView) -> QTextEditorBox:
    """Show the main view's window, active for the editor to take the focus."""
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.show()
    with qtbot.waitActive(window):
        window.activateWindow()
    box = _widget(view.deck)
    assert isinstance(box, QTextEditorBox)
    return box


def test_a_text_editor_numbers_its_lines_keeps_them_whole_and_indents_with_tab(
    qtbot: QtBot,
) -> None:
    view = DeckMainView()
    box = _shown_editor(qtbot, view)
    editor = box.text
    area = editor.contentsRect()
    numbers = editor.viewport().geometry().left() - area.left()
    image = editor.grab().toImage()
    first_line = range(area.top(), area.top() + editor.fontMetrics().height())
    margin = range(area.left(), area.left() + numbers)
    shades = {QColor(image.pixel(x, y)).lightness() for x in margin for y in first_line}
    assert len(shades) > 1  # the first line's number is drawn on the margin

    view.deck.text = "\n".join(f"P line{index} {'x' * 300}" for index in range(120))
    # wider for three digits; the long lines scroll rather than wrap
    assert editor.viewport().geometry().left() - editor.contentsRect().left() > numbers
    assert editor.blockCount() == 120
    qtbot.waitUntil(lambda: editor.horizontalScrollBar().maximum() > 0)

    finished: list[None] = []
    view.deck.editing_finished.connect(lambda: finished.append(None))
    editor.setFocus()
    qtbot.waitUntil(editor.hasFocus)
    qtbot.keyClick(editor, Qt.Key.Key_Escape)
    assert not editor.hasFocus()

    editor.setFocus()
    qtbot.waitUntil(editor.hasFocus)
    editor.moveCursor(editor.textCursor().MoveOperation.Start)
    qtbot.keyClick(editor, Qt.Key.Key_Tab)
    assert view.deck.text.startswith("    P line0 ")
    assert editor.hasFocus()  # Tab types, it doesn't leave


def _colors(editor: QPlainTextEdit, line: int) -> list[tuple[int, int, str]]:
    layout = editor.document().findBlockByNumber(line).layout()
    # PySide's stubs give a `FormatRange` no field types
    parts = cast("list[Any]", layout.formats())
    return [(part.start, part.length, part.format.foreground().color().name()) for part in parts]


def test_a_text_editor_colors_its_syntax_on_every_line_that_an_edit_reaches(
    qtbot: QtBot,
) -> None:
    view = DeckMainView()
    view.deck.text = "x = 1\ny = 2"
    view.deck.language = "python"
    box = _shown_editor(qtbot, view)
    editor = box.text

    def colors(line: int) -> list[tuple[int, int, str]]:
        return _colors(editor, line)

    number, string = HIGHLIGHT_COLORS["number"][0], HIGHLIGHT_COLORS["string"][0]
    assert (4, 1, number) in colors(1)  # 2
    editor.moveCursor(editor.textCursor().MoveOperation.Start)
    qtbot.keyClicks(editor, '"""')  # a string opened on the first line goes on to the last
    assert colors(1) == [(0, 5, string)]
    assert view.deck.text == '"""x = 1\ny = 2'

    palette = editor.palette()
    palette.setColor(QPalette.ColorRole.Base, QColor("#111827"))  # a dark theme, without an edit
    editor.setPalette(palette)
    assert colors(1) == [(0, 5, HIGHLIGHT_COLORS["string"][1])]

    view.deck.language = None
    assert (colors(0), colors(1)) == ([], [])

    longer = "1" * (MAX_HIGHLIGHT_SIZE + 1)  # too long to color after each edit
    view.deck.text, view.deck.language = longer, "python"
    assert colors(0) == []
    view.deck.is_read_only = True  # colored once
    assert colors(0) == [(0, len(longer), HIGHLIGHT_COLORS["number"][1])]  # the dark theme's


@pytest.mark.parametrize("signal", ["text_edited", "text_changed"])
def test_a_callback_can_replace_the_text_of_an_editor_that_colors_a_new_line(
    qtbot: QtBot, signal: str
) -> None:
    view = DeckMainView()
    view.deck.text, view.deck.language = "x = 1\ny = 2\nz = 3", "python"
    texts: list[str] = []

    def replace(text: str) -> None:
        texts.append(text)
        view.deck.text = text.upper()

    getattr(view.deck, signal).connect(replace)
    editor = _shown_editor(qtbot, view).text
    editor.moveCursor(editor.textCursor().MoveOperation.EndOfBlock)

    qtbot.keyClick(editor, Qt.Key.Key_Return)
    assert editor.toPlainText() == view.deck.text == "X = 1\n\nY = 2\nZ = 3"
    assert texts == ["x = 1\n\ny = 2\nz = 3"]
    number = (4, 1, HIGHLIGHT_COLORS["number"][0])
    assert [number in _colors(editor, line) for line in range(4)] == [True, False, True, True]

    editor.insertPlainText("# a\n# b\n")  # as a paste
    assert editor.toPlainText() == view.deck.text == "X = 1\n# A\n# B\n\nY = 2\nZ = 3"
    assert len(texts) == 2


@pytest.mark.parametrize("make_view", [TextAreaView, TextEditorView])
def test_a_correction_keeps_the_caret_in_the_text_and_is_undone_with_the_key(
    qtbot: QtBot, make_view: Callable[[], TextAreaView | TextEditorView]
) -> None:
    view = make_view()
    view.text = "A\N{GRINNING FACE} END"  # Qt counts the emoji as two characters
    view.text_edited.connect(lambda text: setattr(view, "text", text.upper()))
    view.render(RendererType.QT)
    widget = _widget(view)
    qtbot.addWidget(widget)
    editor = widget.text if isinstance(widget, QTextEditorBox) else widget
    assert isinstance(editor, QPlainTextEdit)
    cursor = editor.textCursor()
    cursor.setPosition(3)
    editor.setTextCursor(cursor)

    qtbot.keyClicks(editor, "bc")
    qtbot.keyClick(editor, Qt.Key.Key_Return)
    qtbot.keyClicks(editor, "d")
    assert editor.toPlainText() == "A\N{GRINNING FACE}BC\nD END"
    assert editor.textCursor().position() == 7

    undone = []
    for _ in range(3):  # as Qt does, the letters typed in a row go together
        qtbot.keyClick(editor, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        assert editor.toPlainText() == view.text
        undone.append(view.text)
    assert undone == [f"A\N{GRINNING FACE}{typed} END" for typed in ("BC\n", "BC", "")]
    for _ in undone:
        qtbot.keyClick(editor, Qt.Key.Key_Y, Qt.KeyboardModifier.ControlModifier)
    assert editor.toPlainText() == view.text == "A\N{GRINNING FACE}BC\nD END"
    assert editor.textCursor().position() == 7

    view.text = "another file"  # not while the user types: from its start
    assert editor.textCursor().position() == 0


def test_a_correction_that_shortens_the_text_around_the_caret_leaves_it_after_the_new_text(
    qtbot: QtBot,
) -> None:
    view = TextAreaView()
    view.text = "one two END"
    view.text_edited.connect(lambda text: setattr(view, "text", text.replace("one! two", "1")))
    view.render(RendererType.QT)
    editor = _widget(view)
    qtbot.addWidget(editor)
    assert isinstance(editor, QPlainTextEdit)
    cursor = editor.textCursor()
    cursor.setPosition(3)
    editor.setTextCursor(cursor)

    qtbot.keyClicks(editor, "!2")
    assert editor.toPlainText() == view.text == "12 END"


@pytest.mark.parametrize("make_view", [TextAreaView, TextEditorView])
def test_undo_and_redo_leave_the_caret_where_the_user_typed_when_the_correction_is_elsewhere(
    qtbot: QtBot, make_view: Callable[[], TextAreaView | TextEditorView]
) -> None:
    view = make_view()
    view.text = "ab\nc\n4"

    def count(text: str) -> None:
        lines = text.rpartition("\n")[0]
        view.text = f"{lines}\n{len(lines)}"

    view.text_edited.connect(count)
    view.render(RendererType.QT)
    widget = _widget(view)
    qtbot.addWidget(widget)
    editor = widget.text if isinstance(widget, QTextEditorBox) else widget
    assert isinstance(editor, QPlainTextEdit)
    cursor = editor.textCursor()
    cursor.setPosition(1)
    editor.setTextCursor(cursor)

    qtbot.keyClicks(editor, "x")
    assert (view.text, editor.textCursor().position()) == ("axb\nc\n5", 2)
    qtbot.keyClick(editor, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert (view.text, editor.textCursor().position()) == ("ab\nc\n4", 1)
    qtbot.keyClick(editor, Qt.Key.Key_Y, Qt.KeyboardModifier.ControlModifier)
    assert (view.text, editor.textCursor().position()) == ("axb\nc\n5", 2)


@pytest.mark.parametrize("make_view", [TextAreaView, TextEditorView])
def test_a_callback_that_takes_a_key_back_then_corrects_it_leaves_the_edit_before_to_undo(
    qtbot: QtBot, make_view: Callable[[], TextAreaView | TextEditorView]
) -> None:
    view = make_view()

    def refuse_digit(text: str) -> None:
        letters = text.replace("1", "")
        view.text = letters
        if letters != text:
            view.text = f"{letters}!"

    view.text_edited.connect(refuse_digit)
    view.render(RendererType.QT)
    widget = _widget(view)
    qtbot.addWidget(widget)
    editor = widget.text if isinstance(widget, QTextEditorBox) else widget
    assert isinstance(editor, QPlainTextEdit)

    qtbot.keyClicks(editor, "x")
    qtbot.keyClick(editor, Qt.Key.Key_Return)
    qtbot.keyClicks(editor, "1")
    assert editor.toPlainText() == view.text == "x\n!"
    qtbot.keyClick(editor, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert editor.toPlainText() == view.text == "x\n"


@pytest.mark.parametrize("make_view", [TextAreaView, TextEditorView])
def test_a_key_that_a_callback_takes_back_does_not_return_when_pressed_again_or_redone(
    qtbot: QtBot, make_view: Callable[[], TextAreaView | TextEditorView]
) -> None:
    view = make_view()
    view.text_edited.connect(lambda text: setattr(view, "text", text[:2]))
    view.render(RendererType.QT)
    widget = _widget(view)
    qtbot.addWidget(widget)
    editor = widget.text if isinstance(widget, QTextEditorBox) else widget
    assert isinstance(editor, QPlainTextEdit)

    qtbot.keyClicks(editor, "ab")
    for _ in range(2):
        qtbot.keyClicks(editor, "c")
        assert editor.toPlainText() == view.text == "ab"
    assert not editor.document().isRedoAvailable()


def test_a_correction_keeps_the_match_shown_by_the_search(qtbot: QtBot) -> None:
    view = DeckMainView()
    view.deck.text = "AB AB AB"
    view.deck.text_edited.connect(
        lambda text: setattr(view.deck, "text", text.upper().replace("Y", "AB ").replace("1", ""))
    )
    box = _shown_editor(qtbot, view)
    qtbot.keyClicks(box.search, "ab")
    qtbot.keyClick(box.search, Qt.Key.Key_Return)
    assert box.matches.text() == "2 of 3"

    box.text.moveCursor(box.text.textCursor().MoveOperation.Start)
    qtbot.keyClicks(box.text, "x")
    assert (box.text.toPlainText(), box.matches.text()) == ("XAB AB AB", "2 of 3")
    qtbot.keyClicks(box.text, "y")  # a match more: the one at the same place, as after a paste
    assert (box.text.toPlainText(), box.matches.text()) == ("XAB AB AB AB", "2 of 4")
    qtbot.keyClicks(box.text, "1")  # a key that the callback refuses
    assert (box.text.toPlainText(), box.matches.text()) == ("XAB AB AB AB", "2 of 4")


def test_a_text_editor_s_search_follows_the_user_s_edits_and_the_app_s_text(
    qtbot: QtBot,
) -> None:
    view = DeckMainView()
    box = _shown_editor(qtbot, view)
    editor = box.text
    assert box.search.placeholderText() == "Search"

    qtbot.keyClicks(box.search, "comm")
    assert (box.matches.text(), len(editor.extraSelections())) == ("1 of 2", 2)

    editor.setFocus()
    qtbot.waitUntil(editor.hasFocus)
    editor.moveCursor(editor.textCursor().MoveOperation.End)
    qtbot.keyClick(editor, Qt.Key.Key_Return)
    qtbot.keyClicks(editor, "F comm run.comm D 2")
    assert (box.matches.text(), len(editor.extraSelections())) == ("1 of 4", 4)

    view.deck.text = "P version stable"
    assert (box.matches.text(), editor.extraSelections()) == ("No match", [])

    view.deck.text = EXPORT
    qtbot.keyClick(box.search, Qt.Key.Key_Return)
    assert box.matches.text() == "2 of 2"
    view.deck.text = "P version stable"
    view.deck.text = EXPORT
    assert box.matches.text() == "2 of 2"  # the one shown before


def test_a_text_editor_s_bar_names_its_file_and_says_where_the_caret_is(qtbot: QtBot) -> None:
    view = DeckMainView()
    box = _shown_editor(qtbot, view)
    editor = box.text
    qtbot.waitUntil(editor.hasFocus)  # the window opens with the focus in the text
    assert (box.name.text(), box.position.text()) == ("study.export", "Line 1, column 1")

    editor.setFocus()
    qtbot.waitUntil(editor.hasFocus)
    qtbot.keyClick(editor, Qt.Key.Key_Down)
    qtbot.keyClick(editor, Qt.Key.Key_End)
    assert box.position.text() == f"Line 2, column {len('F comm study.comm D 1') + 1}"

    view.deck.export_filename = "run.export"
    view.deck.texts = {**view.deck.texts, "position": "Ligne {line}, colonne {column}"}
    assert (box.name.text(), box.position.text()) == ("run.export", "Ligne 2, colonne 22")

    # read only: the keys still move the caret and select, as Textual's and the browser's
    view.deck.is_read_only = True
    qtbot.keyClick(editor, Qt.Key.Key_Home)
    qtbot.keyClick(editor, Qt.Key.Key_Down)
    qtbot.keyClick(editor, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
    assert (box.position.text(), editor.textCursor().selectedText()) == ("Ligne 3, colonne 2", "F")


@pytest.mark.parametrize("picked", ["run.export", ""])
def test_a_text_editor_s_buttons_copy_its_text_and_save_it_where_the_user_picks(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, picked: str
) -> None:
    view = DeckMainView()
    box = _shown_editor(qtbot, view)
    asked: list[tuple[str, str]] = []

    def get_save_file_name(_parent: QWidget, caption: str, name: str) -> tuple[str, str]:
        asked.append((caption, name))
        return (str(tmp_path / picked) if picked else ""), ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", get_save_file_name)
    assert (box.copy.text(), box.save.text()) == ("Copy all", "Save as…")

    qtbot.mouseClick(box.copy, Qt.MouseButton.LeftButton)
    assert QApplication.clipboard().text() == EXPORT
    qtbot.mouseClick(box.save, Qt.MouseButton.LeftButton)

    assert asked == [("Save as", "study.export")]
    if picked:
        assert (tmp_path / picked).read_text(encoding="utf-8") == EXPORT
    else:  # cancelled
        assert list(tmp_path.iterdir()) == []


def test_an_enlarged_text_editor_leaves_escape_to_its_text_then_goes_back(qtbot: QtBot) -> None:
    view = EnlargeDeckMainView()
    box = _shown_editor(qtbot, view)
    editor = box.text
    (button,) = [b for b in box.findChildren(QToolButton) if b.accessibleName() == "Enlarge"]
    # after the other buttons, above the text: it covers neither
    assert button.geometry().left() > box.save.geometry().right()
    assert not button.geometry().intersects(editor.geometry())

    # alone in its window, it fills it in its place too: its height is the shared test's
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
    assert button.accessibleName() == "Restore"
    editor.setFocus()
    qtbot.waitUntil(editor.hasFocus)
    qtbot.keyClicks(editor, "P")
    assert view.deck.text == f"P{EXPORT}"  # still edited

    qtbot.keyClick(editor, Qt.Key.Key_Escape)
    assert not editor.hasFocus()
    assert button.accessibleName() == "Restore"
    focused = QApplication.focusWidget()
    assert focused is not None
    qtbot.keyClick(focused, Qt.Key.Key_Escape)
    assert button.accessibleName() == "Enlarge"

    view.deck.is_read_only = True  # nothing in it takes Escape: the first puts it back
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
    editor.setFocus()
    qtbot.waitUntil(editor.hasFocus)
    qtbot.keyClick(editor, Qt.Key.Key_Escape)
    assert button.accessibleName() == "Enlarge"


def test_float_input_renderer_round_trips_typed_value_and_rejects_bad_input(qtbot: QtBot) -> None:
    view = PipeMainView()
    view.render(RendererType.QT)
    radius_widget = _field_widget(view.pages.inputs.pipe_form.main_pipe.radius)
    assert isinstance(radius_widget, QLineEdit)

    radius_widget.show()
    radius_widget.setFocus()
    radius_widget.selectAll()
    qtbot.keyClicks(radius_widget, "2000")
    qtbot.keyClick(radius_widget, Qt.Key.Key_Return)
    assert view.pages.inputs.pipe_form.main_pipe.radius.value == 2000.0
    assert view.pages.inputs.pipe_form.log_view.is_visible is True  # tripped the pipe validation

    radius_widget.selectAll()
    qtbot.keyClicks(radius_widget, "abc")
    assert radius_widget.text() != "abc"  # rejected by the QDoubleValidator

    radius_widget.selectAll()
    qtbot.keyClick(radius_widget, Qt.Key.Key_Backspace)
    assert view.pages.inputs.pipe_form.main_pipe.radius.value is None


@pytest.fixture(params=["en_US", "fr_FR"])
def _system_locale(request: pytest.FixtureRequest) -> Iterator[None]:
    """Run the test as on a system in English, then in French, whose decimals have a comma."""
    before = QLocale()
    QLocale.setDefault(QLocale(request.param))
    yield
    QLocale.setDefault(before)


@pytest.mark.usefixtures("_system_locale")
@pytest.mark.parametrize("typed", ["1.5", "1,5"])
def test_a_float_input_reads_the_same_number_in_every_language_of_the_system(
    qtbot: QtBot, typed: str
) -> None:
    view = FloatInputView(minimum=0, decimals=2)
    view.render(RendererType.QT)
    field = _widget(view)
    assert isinstance(field, QLineEdit)
    qtbot.addWidget(field)

    qtbot.keyClicks(field, typed)
    assert (field.text(), view.value) == (typed, 1.5)
    qtbot.keyClicks(field, "25")  # a third decimal: refused after a comma too
    assert (field.text(), view.value) == (f"{typed}2", 1.52)
    qtbot.keyClick(field, Qt.Key.Key_Return)
    assert (field.text(), view.value) == ("1.52", 1.52)

    field.selectAll()
    qtbot.keyClicks(field, typed + "e-3")  # more decimals than shown: not "0"
    qtbot.keyClick(field, Qt.Key.Key_Return)
    assert (field.text(), view.value) == ("1.5e-3", 0.0015)


def test_a_float_input_finishes_once_each_edit_that_leaves_a_number(qtbot: QtBot) -> None:
    view = FloatInputView(value=2.5)
    view.render(RendererType.QT)
    field = _widget(view)
    assert isinstance(field, QLineEdit)
    window = QWidget()
    qtbot.addWidget(window)
    layout = QVBoxLayout(window)
    section = QWidget()
    QVBoxLayout(section).addWidget(field)
    layout.addWidget(section)
    layout.addWidget(QLineEdit())  # takes the focus on Tab
    window.show()
    with qtbot.waitActive(window):
        window.activateWindow()
    finished: list[float | None] = []
    view.editing_finished.connect(lambda: finished.append(view.value))

    for typed, shown, value, expected in [
        ("-", "-", None, [None]),  # no number: the text stays, for the user to fix
        ("1e", "1e", None, [None]),
        ("1,5", "1.5", 1.5, [1.5]),
        ("1.50", "1.50", 1.5, [1.5]),  # typed with a point: left as the user wrote it
        ("\b", "", None, [None]),
    ]:
        finished.clear()
        field.setFocus()
        field.selectAll()
        qtbot.keyClicks(field, typed)
        qtbot.keyClick(field, Qt.Key.Key_Return)
        qtbot.keyClick(field, Qt.Key.Key_Tab)  # not a second end of the same edit
        assert not field.hasFocus()
        assert (field.text(), view.value, finished) == (shown, value, expected)

    finished.clear()
    field.setFocus()
    qtbot.keyClicks(field, "1,5")
    view.is_enabled = False  # as a task that disables the form: the field loses the focus
    assert (field.text(), view.value, finished) == ("1.5", 1.5, [1.5])
    view.is_enabled = True
    view.is_enabled = False
    assert finished == [1.5]  # nothing typed since

    view.is_enabled = True
    view.is_visible = False
    view.is_visible = True
    field.setFocus()
    qtbot.keyClicks(field, "2")
    view.is_visible = view.is_enabled = True  # as they are: nothing that ends the edit
    assert (view.value, finished) == (1.52, [1.5])
    view.is_visible = False
    assert (view.value, finished) == (1.52, [1.5, 1.52])

    view.is_visible = True
    field.setFocus()
    finished.clear()
    section.hide()  # as one folded: nothing typed since
    assert finished == []


@pytest.mark.parametrize(
    ("typed", "more", "value"),
    [("7e", "1", 70.0), ("7e", "", None), ("1,", "5", 1.5), ("1,5", "", 1.5), ("1.2", "5", 1.25)],
)
def test_a_float_input_keeps_its_text_while_the_user_is_in_another_window(
    qtbot: QtBot, typed: str, more: str, value: float | None
) -> None:
    view = FloatInputView()
    view.render(RendererType.QT)
    field = _widget(view)
    assert isinstance(field, QLineEdit)
    window = QWidget()
    other_window = QLineEdit()  # of the app too, with the focus
    other = QLineEdit()
    layout = QVBoxLayout(window)
    layout.addWidget(field)
    layout.addWidget(other)
    for shown in (window, other_window):
        qtbot.addWidget(shown)
        shown.show()

    def go_to(shown: QWidget) -> None:
        with qtbot.waitActive(shown):
            shown.activateWindow()

    finished: list[float | None] = []
    view.editing_finished.connect(lambda: finished.append(view.value))
    go_to(window)
    field.setFocus()
    qtbot.keyClicks(field, typed)
    for _ in range(2):
        go_to(other_window)
        other_window.setFocus()
        assert other_window.hasFocus()
        assert (field.text(), finished) == (typed, [])
        go_to(window)
        assert (field.hasFocus(), field.text(), finished) == (True, typed, [])

    qtbot.keyClicks(field, more)
    qtbot.keyClick(field, Qt.Key.Key_Tab)
    assert (view.value, finished) == (value, [value])
    assert field.text() == (typed + more).replace(",", ".")

    # the focus goes to another field of the window meanwhile, as a job's callback can do
    finished.clear()
    field.setFocus()
    qtbot.keyClicks(field, "1")
    left_at = view.value
    go_to(other_window)
    other.setFocus()
    assert finished == []
    go_to(window)
    assert (other.hasFocus(), finished) == (True, [left_at])

    # disabled meanwhile, as by a task: it doesn't get the focus back
    field.setFocus()
    qtbot.keyClicks(field, "1")
    go_to(other_window)
    finished.clear()
    view.is_enabled = False
    assert finished == [view.value]


def test_a_float_input_keeps_its_text_in_a_window_minimized(qtbot: QtBot) -> None:
    view = FloatInputView()
    view.render(RendererType.QT)
    field = _widget(view)
    assert isinstance(field, QLineEdit)
    qtbot.addWidget(field)
    field.show()
    with qtbot.waitActive(field):
        field.activateWindow()
    field.setFocus()
    finished: list[float | None] = []
    view.editing_finished.connect(lambda: finished.append(view.value))
    qtbot.keyClicks(field, "7e")

    field.showMinimized()
    assert (field.isMinimized(), field.text(), finished) == (True, "7e", [])
    field.showNormal()
    qtbot.keyClicks(field, "1")
    qtbot.keyClick(field, Qt.Key.Key_Return)
    assert finished == [70.0]


def test_a_float_input_finishes_its_edit_at_enter(qtbot: QtBot) -> None:
    view = FloatInputView(value=2.5)
    view.render(RendererType.QT)
    field = _widget(view)
    assert isinstance(field, QLineEdit)
    qtbot.addWidget(field)
    field.show()
    with qtbot.waitActive(field):
        field.activateWindow()
    field.setFocus()
    finished: list[float | None] = []
    view.editing_finished.connect(lambda: finished.append(view.value))

    def enter(typed: str) -> None:
        finished.clear()
        field.selectAll()
        qtbot.keyClicks(field, typed)
        qtbot.keyClick(field, Qt.Key.Key_Return)

    field.selectAll()
    qtbot.keyClicks(field, "12,55")
    field.setCursorPosition(1)
    qtbot.keyClick(field, Qt.Key.Key_Return)
    assert (field.text(), field.cursorPosition(), finished) == ("12.55", 1, [12.55])
    enter("1e")  # no number: the text stays
    assert (field.hasFocus(), field.text(), finished) == (True, "1e", [None])
    view.maximum = 10
    view.value = 12.0
    enter("12")  # out of the range, and the value already
    assert finished == [12.0]
    view.value = None
    enter("1\b")
    assert (field.text(), finished) == ("", [None])

    finished.clear()
    view.value = float("inf")  # by code, which can set it: no edit of the user's
    qtbot.keyClick(field, Qt.Key.Key_Return)
    assert (field.text(), finished) == ("inf", [])


@pytest.mark.parametrize("closes", ["escape", "window", "code"])
def test_a_float_input_finishes_its_edit_as_its_dialog_closes(qtbot: QtBot, closes: str) -> None:
    main_view = DialogPipeMainView()
    main_view.render(RendererType.QT)
    window = _widget(main_view)
    qtbot.addWidget(window)
    window.show()
    dialog_view = main_view.edit_dialog
    length = dialog_view.form.length
    finished: list[float | None] = []
    length.editing_finished.connect(lambda: finished.append(length.value))

    for typed, value in [("3,5", 3.5), ("4,5", 4.5)]:
        dialog_view.is_visible = True
        field = _field_widget(length)
        assert isinstance(field, QLineEdit)
        dialog = field.window()
        with qtbot.waitActive(dialog):
            dialog.activateWindow()
        field.setFocus()
        field.selectAll()
        qtbot.keyClicks(field, typed)
        finished.clear()
        if closes == "escape":
            qtbot.keyClick(field, Qt.Key.Key_Escape)
        elif closes == "window":
            handle = dialog.windowHandle()
            assert handle is not None
            handle.close()
        else:
            dialog_view.is_visible = False
        assert (dialog.isVisible(), finished) == (False, [value])


def test_a_float_input_half_typed_stays_as_a_menu_of_the_window_opens(qtbot: QtBot) -> None:
    view = FloatInputView(value=2.5)
    view.render(RendererType.QT)
    field = _widget(view)
    assert isinstance(field, QLineEdit)
    window = QMainWindow()
    window.setCentralWidget(field)
    menu = QMenu("File", window)
    menu.addAction("Save")
    qtbot.addWidget(window)
    window.show()
    with qtbot.waitActive(window):
        window.activateWindow()
    field.setFocus()
    finished: list[float | None] = []
    view.editing_finished.connect(lambda: finished.append(view.value))

    def open_menu() -> None:
        menu.popup(window.mapToGlobal(window.rect().center()))
        qtbot.waitUntil(menu.isVisible)
        menu.close()

    field.selectAll()
    qtbot.keyClicks(field, "7e")
    open_menu()
    assert (field.hasFocus(), field.text(), finished) == (True, "7e", [])
    qtbot.keyClicks(field, "1")
    open_menu()  # a number: the menu's action finds it
    assert (field.text(), finished) == ("7e1", [70.0])


def test_a_float_input_keeps_its_text_under_its_menu(qtbot: QtBot) -> None:
    view = FloatInputView()
    view.render(RendererType.QT)
    field = _widget(view)
    assert isinstance(field, QLineEdit)
    qtbot.addWidget(field)
    field.show()
    with qtbot.waitActive(field):
        field.activateWindow()
    field.setFocus()
    qtbot.keyClicks(field, "1,")
    menu = field.createStandardContextMenu()
    assert menu is not None
    menu.popup(field.mapToGlobal(field.rect().center()))
    qtbot.waitUntil(menu.isVisible)
    assert field.text() == "1,"
    menu.close()


def test_a_float_input_shows_its_value_with_at_most_its_decimals(qtbot: QtBot) -> None:
    view = FloatInputView(value=3.14159)
    view.render(RendererType.QT)
    field = _widget(view)
    assert isinstance(field, QLineEdit)
    qtbot.addWidget(field)
    assert field.text() == "3.14159"

    view.decimals = 2
    assert field.text() == "3.14"
    assert view.value == 3.14159  # shown rounded, kept as it was
    view.value = 36.0
    assert field.text() == "36"


def test_a_parsed_field_writes_its_value_again_once_editing_ends(
    qtbot: QtBot,
) -> None:
    view = MemoryMainView()
    view.render(RendererType.QT)
    memory = view.form.memory
    field = _field_widget(memory)
    assert isinstance(field, QLineEdit)
    qtbot.addWidget(field)
    assert field.text() == "4096 MB"

    field.show()
    field.setFocus()
    field.selectAll()
    qtbot.keyClicks(field, "4gb")
    assert (field.text(), memory.value) == ("4gb", 4000)  # as typed, until editing ends
    qtbot.keyClick(field, Qt.Key.Key_Return)
    assert (field.text(), memory.value) == ("4 GB", 4000)


def test_int_input_is_a_spin_box_whose_arrows_keep_to_its_range(qtbot: QtBot) -> None:
    view = HoursMainView()
    view.render(RendererType.QT)
    opening = view.form.opening
    spin_box = _field_widget(opening)
    assert isinstance(spin_box, QSpinBox)
    qtbot.addWidget(spin_box)
    assert spin_box.value() == 8

    spin_box.show()
    spin_box.setFocus()
    spin_box.selectAll()
    qtbot.keyClicks(spin_box, "15")
    assert opening.value == 15
    qtbot.keyClick(spin_box, Qt.Key.Key_Up)
    assert opening.value == 16
    spin_box.selectAll()
    qtbot.keyClicks(spin_box, "99")
    assert opening.value == 99  # refused, not replaced
    for key in (Qt.Key.Key_Down, Qt.Key.Key_Up):  # past 23, both go to it, and stay there
        opening.value = 99
        qtbot.keyClick(spin_box, key)
        assert opening.value == 23
    qtbot.keyClick(spin_box, Qt.Key.Key_Up)
    assert opening.value == 23

    opening.value = None
    assert spin_box.text() == ""
    opening.minimum = 10
    assert spin_box.text() == ""
    qtbot.keyClicks(spin_box, "1")
    assert opening.value == 1
    qtbot.keyClicks(spin_box, "2")
    assert opening.value == 12
    spin_box.selectAll()
    qtbot.keyClick(spin_box, Qt.Key.Key_Backspace)
    assert opening.value is None


def test_an_int_input_has_no_value_while_a_minus_sign_is_typed(qtbot: QtBot) -> None:
    view = IntInputView(value=3, minimum=-5)
    view.render(RendererType.QT)
    spin_box = _widget(view)
    assert isinstance(spin_box, QSpinBox)
    qtbot.addWidget(spin_box)
    spin_box.show()
    spin_box.setFocus()
    spin_box.selectAll()

    qtbot.keyClicks(spin_box, "-")
    on_the_way = view.value
    qtbot.keyClicks(spin_box, "2")

    assert (on_the_way, view.value) == (None, -2)


def test_an_int_input_reads_the_minus_sign_that_qt_writes_in_the_system_s_language(
    qtbot: QtBot,
) -> None:
    view = IntInputView(value=3)
    view.render(RendererType.QT)
    spin_box = _widget(view)
    assert isinstance(spin_box, QSpinBox)
    qtbot.addWidget(spin_box)
    spin_box.setLocale(QLocale("sv_SE"))
    view.value = -1
    assert spin_box.text() == "\N{MINUS SIGN}1"
    edited: list[int | None] = []
    view.text_edited.connect(lambda _text: edited.append(view.value))

    qtbot.keyClick(spin_box, Qt.Key.Key_End)
    qtbot.keyClicks(spin_box, "2")

    assert edited == [-12]


def test_an_int_input_stepped_with_its_arrows_reports_its_value_and_finishes_once_left(
    qtbot: QtBot,
) -> None:
    view = IntInputView(value=3)
    view.render(RendererType.QT)
    spin_box = _widget(view)
    assert isinstance(spin_box, QSpinBox)
    qtbot.addWidget(spin_box)
    changes: list[tuple[str, int | None]] = []
    view.text_changed.connect(lambda text: changes.append((text, view.value)))
    finished: list[int | None] = []
    view.editing_finished.connect(lambda: finished.append(view.value))
    spin_box.show()
    with qtbot.waitActive(spin_box):
        spin_box.activateWindow()
    spin_box.setFocus()

    qtbot.keyClick(spin_box, Qt.Key.Key_Up)
    assert (changes, finished) == ([("4", 4)], [])  # the callback reads the new value
    spin_box.clearFocus()

    assert finished == [4]


def _shown_int_input(qtbot: QtBot, view: IntInputView) -> tuple[QStackedWidget, QSpinBox]:
    """Show `view` in a stack of two pages, with the focus and its text selected."""
    view.render(RendererType.QT)
    spin_box = _widget(view)
    assert isinstance(spin_box, QSpinBox)
    pages = QStackedWidget()
    qtbot.addWidget(pages)
    pages.addWidget(spin_box)
    pages.addWidget(QWidget())
    pages.show()
    with qtbot.waitActive(pages):
        pages.activateWindow()
    spin_box.setFocus()
    spin_box.selectAll()
    return pages, spin_box


def _show_other_page(box: QSpinBox) -> None:
    pages = box.parentWidget()
    assert isinstance(pages, QStackedWidget)
    pages.setCurrentIndex(1)


def _type_minus_then_disable(qtbot: QtBot, box: QSpinBox, view: IntInputView) -> None:
    qtbot.keyClicks(box, "-")
    view.is_enabled = False


def _enter_then_undo(qtbot: QtBot, box: QSpinBox, _view: IntInputView) -> None:
    qtbot.keyClick(box, Qt.Key.Key_Return)
    qtbot.keyClick(box, "z", Qt.KeyboardModifier.ControlModifier)


def _leave_then_undo(qtbot: QtBot, box: QSpinBox, _view: IntInputView) -> None:
    box.clearFocus()
    box.setFocus()
    qtbot.keyClick(box, "z", Qt.KeyboardModifier.ControlModifier)


def _type_minus_then_hide(qtbot: QtBot, box: QSpinBox, view: IntInputView) -> None:
    qtbot.keyClicks(box, "-")
    view.is_visible = False


def _go_to_another_window(qtbot: QtBot) -> None:
    window = QWidget()
    qtbot.addWidget(window)
    window.show()
    with qtbot.waitActive(window):
        window.activateWindow()


@pytest.mark.parametrize(
    ("act", "value", "left"),
    [
        # Qt shows its last number again without a signal
        (lambda qtbot, box, _view: qtbot.keyClick(box, Qt.Key.Key_Up), 3, ""),
        (lambda qtbot, box, _view: (qtbot.keyClicks(box, "-"), box.clearFocus()), None, "-"),
        (lambda qtbot, box, _view: qtbot.keyClicks(box, "-\r"), None, "-"),
        (lambda qtbot, box, _view: qtbot.keyClicks(box, "3"), 3, ""),
        (
            lambda qtbot, box, _view: qtbot.keyClick(box, "z", Qt.KeyboardModifier.ControlModifier),
            3,
            "",
        ),
        (_type_minus_then_disable, None, "-"),
        (_type_minus_then_hide, None, "-"),
        (_leave_then_undo, 3, ""),
        (_enter_then_undo, 3, ""),
        (lambda _qtbot, _box, view: setattr(view, "is_enabled", False), None, ""),
        (lambda _qtbot, _box, view: setattr(view, "is_visible", False), None, ""),
        (lambda _qtbot, box, _view: _show_other_page(box), None, ""),
        (lambda qtbot, _box, _view: _go_to_another_window(qtbot), None, ""),
        (lambda qtbot, box, _view: qtbot.keyClick(box, Qt.Key.Key_Enter), None, ""),
    ],
    ids=[
        "arrow",
        "minus",
        "minus-enter",
        "same",
        "undo",
        "minus-disabled",
        "minus-hidden",
        "left-undo",
        "enter-undo",
        "disabled",
        "hidden",
        "page",
        "window",
        "keypad",
    ],
)
def test_an_emptied_int_input_shows_the_number_that_it_gives_the_app(
    qtbot: QtBot,
    act: Callable[[QtBot, QSpinBox, IntInputView], object],
    value: int | None,
    left: str,
) -> None:
    view = IntInputView(value=3)
    _pages, spin_box = _shown_int_input(qtbot, view)
    qtbot.keyClick(spin_box, Qt.Key.Key_Backspace)
    changes: list[tuple[str, int | None]] = []
    view.text_changed.connect(lambda text: changes.append((text, view.value)))

    act(qtbot, spin_box, view)

    # the "-" of an edit stays, for the user to fix
    shown = left if value is None else str(value)
    assert (spin_box.text(), view.value) == (shown, value)
    assert changes == ([] if value is None else [(shown, value)])


@pytest.mark.parametrize("key", [Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_PageUp])
@pytest.mark.parametrize(("last", "shown"), [(None, 1), (1, 1), (5, 5), (9, 9)])
def test_a_first_step_in_an_empty_int_input_shows_its_last_number_or_one_in_its_range(
    qtbot: QtBot, key: Qt.Key, last: int | None, shown: int
) -> None:
    view = IntInputView(value=last, minimum=1, maximum=9)
    _pages, spin_box = _shown_int_input(qtbot, view)
    qtbot.keyClick(spin_box, Qt.Key.Key_Backspace)
    qtbot.keyClick(spin_box, Qt.Key.Key_Return)
    changes: list[tuple[str, int | None]] = []
    view.text_changed.connect(lambda text: changes.append((text, view.value)))

    qtbot.keyClick(spin_box, key)

    assert (spin_box.text(), view.value, changes) == (str(shown), shown, [(str(shown), shown)])


def test_an_empty_int_input_is_as_wide_as_with_a_number(qtbot: QtBot) -> None:
    widths: list[tuple[int, int]] = []
    for value in (None, 1):
        view = IntInputView(value=value, minimum=-1000, maximum=1000)
        view.render(RendererType.QT)
        spin_box = _widget(view)
        qtbot.addWidget(spin_box)
        widths.append((spin_box.sizeHint().width(), spin_box.minimumSizeHint().width()))
    assert widths[0] == widths[1]


@pytest.mark.parametrize("signal", ["text_edited", "text_changed"])
@pytest.mark.parametrize("takes_focus", ["disabled", "other field"])
def test_an_int_input_keeps_the_first_digit_typed_when_a_callback_takes_its_focus(
    qtbot: QtBot, signal: str, takes_focus: str
) -> None:
    view = IntInputView(value=3)
    pages, spin_box = _shown_int_input(qtbot, view)
    other = QLineEdit(pages)
    other.show()
    changes: list[str] = []
    view.text_changed.connect(changes.append)

    def take_focus(_text: str) -> None:
        if takes_focus == "disabled":
            view.is_enabled = False
        else:
            other.setFocus()

    getattr(view, signal).connect(take_focus)

    qtbot.keyClicks(spin_box, "7")

    assert (spin_box.text(), view.value, changes) == ("7", 7, ["7"])


def test_the_field_being_edited_shows_its_refusal_over_the_border_of_the_focus(
    qtbot: QtBot,
) -> None:
    view = IntInputView(minimum=5, value=7)
    _, box = _shown_int_input(qtbot, view)
    box.setFocus()
    qtbot.waitUntil(box.hasFocus)

    view.value = 3

    image = box.grab().toImage()
    red = QColor("red").rgb()
    assert [image.pixelColor(image.width() // 3, y).rgb() == red for y in range(3)] == [
        True,
        True,
        False,
    ]


def _unit_label(field: QLineEdit) -> QUnitLabel:
    label = field.findChild(QUnitLabel)
    assert label is not None
    return label


def _assert_unit_at_right_edge(field: QLineEdit, unit: str) -> None:
    """Check that `field` shows `unit` against its right edge, its text stopping before it."""
    label = _unit_label(field)
    assert (label.isVisible(), label.unit) == (True, unit)
    image = label.grab().toImage()
    pixels = {image.pixel(x, y) for x in range(image.width()) for y in range(image.height())}
    assert len(pixels) > 1  # drawn on the field's background
    geometry = label.geometry()
    assert field.width() - 10 < geometry.right() < field.width()
    # the text's room ends where the unit starts
    assert field.width() - field.textMargins().right() <= geometry.left()


def test_a_decimal_field_shows_its_unit_at_its_right_edge_out_of_the_text_s_way(
    qtbot: QtBot,
) -> None:
    view = FloatInputView(value=868.0, unit="MHz")
    view.render(RendererType.QT)
    field = _widget(view)
    assert isinstance(field, QLineEdit)
    qtbot.addWidget(field)
    field.resize(300, field.sizeHint().height())
    field.show()
    _assert_unit_at_right_edge(field, "MHz")
    assert field.text() == "868.0"  # the text only, without the unit
    assert field.accessibleDescription() == "MHz"

    field.resize(500, field.height())  # it follows the edge
    _assert_unit_at_right_edge(field, "MHz")
    view.unit = "GHz"
    _assert_unit_at_right_edge(field, "GHz")

    view.unit = ""
    assert (_unit_label(field).isVisible(), field.textMargins().right()) == (False, 0)


def test_a_whole_number_field_shows_its_unit_before_its_arrows_not_in_its_text(
    qtbot: QtBot,
) -> None:
    view = IntInputView(value=90, unit="°")
    view.render(RendererType.QT)
    spin_box = _widget(view)
    assert isinstance(spin_box, QSpinBox)
    qtbot.addWidget(spin_box)
    spin_box.resize(300, spin_box.sizeHint().height())
    spin_box.show()
    field = spin_box.findChild(QLineEdit)
    assert field is not None
    # in the spin box's field, which ends before its arrows; not Qt's suffix, which its text has
    _assert_unit_at_right_edge(field, "°")
    assert (spin_box.text(), spin_box.suffix()) == ("90", "")
    # of the spin box: a screen reader doesn't see its field
    assert spin_box.accessibleDescription() == "°"


def test_a_whole_number_field_at_its_smallest_width_keeps_its_number_s_room(
    qtbot: QtBot,
) -> None:
    def room(unit: str) -> int:
        """Get the width left to the number in a spin box at its smallest width."""
        view = IntInputView(value=359, minimum=0, maximum=359, unit=unit)
        view.render(RendererType.QT)
        spin_box = _widget(view)
        qtbot.addWidget(spin_box)
        spin_box.resize(spin_box.minimumSizeHint())
        spin_box.show()
        field = spin_box.findChild(QLineEdit)
        assert field is not None
        return field.width() - field.textMargins().right()

    assert room("mm/s²") == room("")


def test_a_unit_follows_the_theme_s_padding_and_the_app_s_font(
    qtbot: QtBot, themed: Callable[..., AppTheme]
) -> None:
    view = FloatInputView(value=868.0, unit="MHz")
    view.render(RendererType.QT)
    field = _widget(view)
    assert isinstance(field, QLineEdit)
    qtbot.addWidget(field)
    field.resize(300, field.sizeHint().height())
    field.show()
    label = _unit_label(field)

    themed(Theme(radius_field="0.5rem"))  # once shown
    # out of the theme's padding (6 px) and its border, as the text at the left is
    assert field.width() - label.geometry().right() > 6
    themed(Theme(radius_field="0.5rem"), "QLineEdit { font-size: 22px }")
    assert field.fontInfo().pixelSize() == 22
    assert label.width() == field.fontMetrics().horizontalAdvance("MHz")


def test_a_date_input_s_calendar_offers_its_new_limits_at_once(qtbot: QtBot) -> None:
    view = BookingMainView()
    view.render(RendererType.QT)
    arrival = view.form.arrival
    field = _field_widget(arrival)
    assert isinstance(field, QDateField)
    qtbot.addWidget(field)

    # set in code: the calendar's own, not the previous limits, which the view held as its
    # renderer heard of the change
    arrival.maximum = datetime.date(2026, 11, 20)
    arrival.minimum = datetime.date(2026, 11, 2)

    assert (field.calendar.minimumDate(), field.calendar.maximumDate()) == (
        QDate(2026, 11, 2),
        QDate(2026, 11, 20),
    )


def test_a_date_input_is_typed_or_picked_in_the_language_s_format(qtbot: QtBot) -> None:
    view = BookingMainView()
    view.render(RendererType.QT)
    arrival = view.form.arrival
    field = _field_widget(arrival)
    assert isinstance(field, QDateField)
    qtbot.addWidget(field)
    changes: list[datetime.date | None] = []
    arrival.value_changed.connect(changes.append)
    assert field.line_edit.text() == "10/18/2026"  # English's, as the code writes its text

    view.set_language("fr")
    assert field.line_edit.text() == "18/10/2026"
    field.show()
    field.line_edit.selectAll()
    qtbot.keyClicks(field.line_edit, "25/10/20")
    assert (arrival.value, changes) == (datetime.date(2026, 10, 18), [])  # not a date yet
    qtbot.keyClicks(field.line_edit, "26")
    assert (arrival.value, changes) == (datetime.date(2026, 10, 25), [datetime.date(2026, 10, 25)])

    qtbot.mouseClick(field.button, Qt.MouseButton.LeftButton)
    calendar = field.calendar
    assert (calendar.isVisible(), calendar.selectedDate()) == (True, QDate(2026, 10, 25))
    assert (calendar.minimumDate(), calendar.maximumDate()) == (
        QDate(2026, 10, 1),
        QDate(2026, 12, 31),
    )
    calendar.setSelectedDate(QDate(2026, 11, 3))  # the arrows' move to a day
    days = calendar.findChild(QTableView)
    assert days is not None
    qtbot.keyClick(days, Qt.Key.Key_Return)
    assert not calendar.isVisible()
    assert (arrival.value, field.line_edit.text()) == (datetime.date(2026, 11, 3), "03/11/2026")
    assert changes[-1] == datetime.date(2026, 11, 3)

    field.line_edit.selectAll()
    qtbot.keyClicks(field.line_edit, "31/02")
    assert len(changes) == 2  # the date stays while the user types
    qtbot.keyClick(field.line_edit, Qt.Key.Key_Return)  # left as no date: the text stays
    assert (field.line_edit.text(), arrival.value, changes[2:]) == ("31/02", None, [None])
    field.line_edit.selectAll()
    qtbot.keyClicks(field.line_edit, "03/11/2026")
    qtbot.mouseClick(field.button, Qt.MouseButton.LeftButton)
    qtbot.keyClick(days, Qt.Key.Key_Return)  # the same day again: nothing to report
    assert changes[3:] == [datetime.date(2026, 11, 3)]
    field.line_edit.selectAll()
    qtbot.keyClick(field.line_edit, Qt.Key.Key_Backspace)  # cleared: no date
    assert (arrival.value, changes[-1]) == (None, None)


def test_a_date_input_without_a_date_opens_its_calendar_on_the_nearest_month(qtbot: QtBot) -> None:
    view = BookingMainView()
    view.render(RendererType.QT)
    view.set_language("fr")
    arrival = view.form.arrival
    field = _field_widget(arrival)
    assert isinstance(field, QDateField)
    qtbot.addWidget(field)
    field.show()
    calendar = field.calendar
    arrival.value = None
    # without a date, the calendar opens on the nearest month it allows to today's: the days
    # of today's month couldn't be picked
    arrival.minimum, arrival.maximum = datetime.date(2014, 9, 1), datetime.date(2014, 9, 30)
    qtbot.mouseClick(field.button, Qt.MouseButton.LeftButton)
    assert (calendar.yearShown(), calendar.monthShown()) == (2014, 9)
    calendar.close()
    assert field.line_edit.placeholderText() == "dd/mm/yyyy"  # empty: the format as its hint
    arrival.value = datetime.date(2014, 9, 3)
    arrival.value = None  # cleared by the app: the hint kept too
    assert (field.line_edit.text(), field.line_edit.placeholderText()) == ("", "dd/mm/yyyy")


def test_a_date_picked_in_qt_s_calendar_shows_before_the_app_hears_of_it(qtbot: QtBot) -> None:
    view = BookingMainView()
    view.render(RendererType.QT)
    arrival = view.form.arrival
    field = _field_widget(arrival)
    assert isinstance(field, QDateField)
    qtbot.addWidget(field)
    field.show()
    # what the field shows as the app hears of the date: its slow work leaves it shown
    shown: list[str] = []
    arrival.value_changed.connect(lambda _date: shown.append(field.line_edit.text()))

    qtbot.mouseClick(field.button, Qt.MouseButton.LeftButton)
    field.calendar.setSelectedDate(QDate(2026, 11, 3))
    days = field.calendar.findChild(QTableView)
    assert days is not None
    qtbot.keyClick(days, Qt.Key.Key_Return)

    assert shown == ["11/03/2026"]


def test_a_date_input_reports_the_text_typed_or_picked_not_the_text_code_sets(
    qtbot: QtBot,
) -> None:
    view = BookingMainView()
    view.render(RendererType.QT)
    arrival = view.form.arrival
    field = _field_widget(arrival)
    assert isinstance(field, QDateField)
    qtbot.addWidget(field)
    field.show()
    texts: list[str] = []
    arrival.text_changed.connect(texts.append)
    arrival.text_edited.connect(lambda text: texts.append(f"typed {text}"))
    finished: list[datetime.date | None] = []
    arrival.editing_finished.connect(lambda: finished.append(arrival.value))

    view.set_language("fr")  # its format, set in code
    arrival.value = datetime.date(2026, 11, 3)
    assert (field.line_edit.text(), texts) == ("03/11/2026", [])
    field.line_edit.selectAll()
    qtbot.keyClicks(field.line_edit, "4")
    assert texts == ["4", "typed 4"]
    qtbot.keyClick(field.line_edit, Qt.Key.Key_Return)
    assert finished == [None]
    qtbot.mouseClick(field.button, Qt.MouseButton.LeftButton)
    field.calendar.setSelectedDate(QDate(2026, 11, 5))
    days = field.calendar.findChild(QTableView)
    assert days is not None
    qtbot.keyClick(days, Qt.Key.Key_Return)
    assert texts[2:] == ["05/11/2026"]  # picked, not typed
    qtbot.keyClick(field.line_edit, Qt.Key.Key_Return)
    assert len(finished) == 1  # no edit of the text to finish


def test_a_date_range_s_end_typed_before_its_start_moves_the_start_to_it(qtbot: QtBot) -> None:
    view = RangesMainView()
    view.render(RendererType.QT)
    days = view.days
    field = _field_widget(days)
    assert isinstance(field, QDateRangeField)
    qtbot.addWidget(field)
    changes: list[tuple[datetime.date | None, datetime.date | None]] = []
    days.value_changed.connect(changes.append)
    assert [part.line_edit.text() for part in field.fields] == ["09/01/2014", ""]
    assert field.end.line_edit.placeholderText() == "End"

    qtbot.keyClicks(field.end.line_edit, "08/31/2014")

    august = datetime.date(2014, 8, 31)
    assert (days.value, changes) == ((august, august), [(august, august)])
    assert field.start.line_edit.text() == "08/31/2014"  # the start followed
    days.value = (None, FIRST_DAY)
    days.maximum = datetime.date(2014, 9, 15)
    assert field.end.calendar.maximumDate() == QDate(2014, 9, 15)
    qtbot.keyClicks(field.start.line_edit, "09/05/2014")  # after the end: the end follows
    fifth = datetime.date(2014, 9, 5)
    assert (days.value, field.end.line_edit.text()) == ((fifth, fifth), "09/05/2014")


def test_a_text_editor_takes_its_height_until_enlarged(qtbot: QtBot) -> None:
    view = SizedDeckMainView()
    box = _shown_editor(qtbot, view)
    _widget(view).resize(800, 700)
    # without its height, it takes the window's spare height
    qtbot.waitUntil(lambda: box.text.height() == DECK_HEIGHT)
    (button,) = [b for b in box.findChildren(QToolButton) if b.accessibleName() == "Enlarge"]

    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: box.text.height() > DECK_HEIGHT)
    enlarged = box.text.height()
    view.deck.height = DECK_HEIGHT // 2  # taken once back
    assert box.text.height() == enlarged

    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: box.text.height() == DECK_HEIGHT // 2)
    view.deck.height = None
    qtbot.waitUntil(lambda: box.text.height() > DECK_HEIGHT)


def test_a_date_half_typed_that_the_other_end_replaces_is_refused_no_more(qtbot: QtBot) -> None:
    view = _TripMainView()
    view.render(RendererType.QT)
    days = view.form.days
    field = _field_widget(days)
    assert isinstance(field, QDateRangeField)
    qtbot.addWidget(_widget(view))
    qtbot.keyClick(field.start.line_edit, Qt.Key.Key_Backspace)  # the start isn't a date

    field.end.calendar.clicked.emit(QDate(2026, 5, 3))  # before the start, which follows

    may = datetime.date(2026, 5, 3)
    assert days.value == (may, may)
    view.form.check()
    assert (view.form.is_valid, days.log_message) == (True, "")


@define_view
class _TripForm(FormView):
    days: FormDateRangeInputView = child(
        FormDateRangeInputView, value=(datetime.date(2026, 10, 5), None)
    )


@define_view
class _TripMainView(MainView):
    form: _TripForm = child(_TripForm)


def test_the_button_of_a_password_field_shows_its_text_then_hides_it(qtbot: QtBot) -> None:
    view = ServerMainView()
    view.render(RendererType.QT)
    token = view.form.token
    field = _field_widget(token)
    assert isinstance(field, QPasswordField)
    window = _widget(view)
    qtbot.addWidget(window)
    window.show()
    field.line_edit.setFocus()
    finished: list[str] = []
    token.editing_finished.connect(lambda: finished.append(token.text))
    qtbot.keyClicks(field.line_edit, "hf_1")

    def shown() -> tuple[str, str]:
        # what the field draws, and what the button does, as a screen reader says it
        return field.line_edit.displayText(), field.button.accessibleName()

    hidden = shown()
    assert ("hf_1" in hidden[0], hidden[1]) == (False, "Show")
    qtbot.mouseClick(field.button, Qt.MouseButton.LeftButton)
    assert shown() == ("hf_1", "Hide")
    view.set_language("fr")
    assert shown() == ("hf_1", "Masquer")
    qtbot.keyClicks(field.line_edit, "2")  # typed on, shown
    qtbot.mouseClick(field.button, Qt.MouseButton.LeftButton)
    assert (token.text, "hf_12" in shown()[0], shown()[1]) == ("hf_12", False, "Afficher")
    assert finished == []  # the user is still in the field

    qtbot.mouseClick(field.button, Qt.MouseButton.LeftButton)
    token.text = "hf_app"  # the user asked to see their own
    assert ("hf_app" in shown()[0], shown()[1]) == (False, "Afficher")

    for part in (token, view.form):  # disabled, its button can't hide the text
        qtbot.mouseClick(field.button, Qt.MouseButton.LeftButton)
        assert shown() == ("hf_app", "Masquer")
        part.is_enabled = False
        assert ("hf_app" in shown()[0], shown()[1]) == (False, "Afficher")
        part.is_enabled = True
        assert ("hf_app" in shown()[0], shown()[1]) == (False, "Afficher")


def test_a_password_field_shows_that_it_is_invalid_and_its_eye_in_the_theme_s_color(
    qtbot: QtBot,
) -> None:
    view = ServerMainView()
    view.render(RendererType.QT)
    field = _field_widget(view.form.token)
    assert isinstance(field, QPasswordField)
    window = _widget(view)
    qtbot.addWidget(window)
    window.show()

    def border() -> str:
        box = field.line_edit
        return box.grab().toImage().pixelColor(box.width() // 2, 0).name()

    valid = border()
    view.form.token.log_message = "Refused"
    assert border() == "#ff0000" != valid
    view.form.token.log_message = ""
    assert border() == valid

    palette = field.palette()
    palette.setColor(QPalette.ColorRole.ButtonText, QColor("#ff0000"))
    field.setPalette(palette)
    icon = field.button.icon().pixmap(16, 16).toImage()
    pixels = [icon.pixelColor(x, y) for x in range(icon.width()) for y in range(icon.height())]
    assert {pixel.name() for pixel in pixels if pixel.alpha() == 255} == {"#ff0000"}
