"""An app's own renderer classes, which its views name in `define_view`."""

from __future__ import annotations

import importlib
import subprocess
import sys
import types
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Optional, Union

import attrs
import pytest

import composeui as cui
from composeui.core.registry import (
    RendererType,
    create_renderer,
    forget_views_of,
    has_renderer,
    web_widget,
)
from composeui.core.reload import rerun_program
from composeui.core.renderer import RendererContainer
from tests.angle import AngleMainView, AngleRow, AngleView
from tests.packages import install_package

if TYPE_CHECKING:
    from collections.abc import Iterator

    from pytestqt.qtbot import QtBot
    from textual.app import ComposeResult

# the tests show the views on each backend
pytest.importorskip("composeui.qtcore.renderers")
pytest.importorskip("composeui.textualcore.renderers")
pytest.importorskip("composeui.webcore.renderers")
from qtpy.QtCore import Qt
from qtpy.QtWidgets import (
    QDial,
    QDockWidget,
    QLabel,
    QLineEdit,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)
from textual.binding import Binding, BindingType
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.widget import Widget
from textual.widgets import Input, RadioButton, RadioSet, Static
from textual.worker import WorkerFailed
from typing_extensions import override

from composeui.qtcore.qtrenderer import QtWidgetRenderer
from composeui.textualcore._renderers.inputs import TextualTextEditorRenderer
from composeui.textualcore._renderers.navigation import TextualMainRenderer
from composeui.textualcore.textualrenderer import TextualWidgetRenderer
from composeui.textualcore.widgets.composetexteditor import ComposeTextEditorBox
from composeui.webcore.webrenderer import WebRenderer
from tests.angle_qt import QtAngle
from tests.angle_textual import AngleWidget

#: a module with a web renderer class, whose text a test changes
_NOTE = """
from markupsafe import Markup

from composeui.webcore.webrenderer import WebRenderer


class Note(WebRenderer):
    _role = "note"

    def to_html(self, *, oob=False):
        return Markup("<p>A note</p>")


RENDERERS = {"fake_widgets.note": Note, "fake_widgets.own": Note}
"""


@cui.define_view(
    renderer_key="tests_plain.level",
    qt="tests.test_ownrenderers:QtLevel",
    textual="tests.test_ownrenderers:TextualLevel",
)
class LevelView(cui.View):
    """A level whose renderers use the toolkit alone, without ComposeUI's helpers."""

    value: int = attrs.field(default=0, validator=attrs.validators.le(50))
    value_changed: cui.Signal[int] = attrs.field(factory=cui.Signal)


@cui.define_view
class LevelMainView(cui.MainView):
    level: LevelView = cui.child(LevelView, value=30)


class QtLevel(QtWidgetRenderer[LevelView, QSlider]):
    """It connects with Qt's `connect`, and doesn't call `refresh`."""

    def __init__(self, view: LevelView) -> None:
        super().__init__(view)
        self._refresh_dispatcher["value"] = self._refresh_value

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = QSlider()
            self._rendered_object.valueChanged.connect(self._update_value)

    @staticmethod
    def _refresh_value(_view: LevelView, slider: QSlider, value: int) -> None:
        slider.setValue(value)
        slider.setToolTip(f"{slider.toolTip()}{value} ")  # the values shown so far

    def _update_value(self, value: int) -> None:
        with self.stop_refresh():
            self._view.value = value
        self._view.value_changed.emit(value)


class QtSpin(QtWidgetRenderer[LevelView, QSpinBox]):
    """A spin box that tells the end of an edit, whose callback can disable it."""

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = QSpinBox()
            self._connect(self._rendered_object.editingFinished, self._finish)
            self.refresh()

    def _finish(self) -> None:
        self._view.value_changed.emit(0)


@cui.define_view
class NamedLevelView(LevelView):
    """Its name is data, which no widget shows."""

    name: str = attrs.field(default="", converter=str.strip)


class QtNamed(QtWidgetRenderer[NamedLevelView, QLineEdit]):
    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = QLineEdit()
            self._connect(self._rendered_object.textEdited, self._name)
            self.refresh()

    def _name(self, text: str) -> None:
        with self.stop_refresh():
            self._view.name = text
        self._view.value_changed.emit(len(self._view.name))


class QtDock(QtWidgetRenderer[LevelView, QDockWidget]):
    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = QDockWidget()
            self._connect(self._rendered_object.visibilityChanged, self._tell)
            self.refresh()

    def _tell(self, is_visible: bool) -> None:
        self._view.value_changed.emit(int(is_visible))


class LevelReports:
    """A mixin that defines a message, as those that several widgets share."""

    class Turned(Message):
        """The user turned the widget."""


class LevelInput(LevelReports, Input):
    """A field that hears its own message, as Textual's guide shows."""

    BINDINGS: ClassVar[list[BindingType]] = [Binding("f9", "top", priority=True)]

    def __init__(self) -> None:
        super().__init__()
        self.typed: cui.Signal[str] = cui.Signal()

    def action_top(self) -> None:
        self.typed.emit("80")

    def watch_value(self, value: str) -> None:
        if value == "7":
            self.post_message(self.Turned())

    def on_level_reports_turned(self) -> None:
        self.typed.emit("0")

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.value == self.value:  # else a newer text, or the view's, has replaced it
            self.typed.emit(event.value)


class TextualLevel(TextualWidgetRenderer[LevelView, LevelInput]):
    def __init__(self, view: LevelView) -> None:
        super().__init__(view)
        self._refresh_dispatcher["value"] = self._refresh_value

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = LevelInput()
            self._rendered_object.typed.connect(self._update_value)

    @staticmethod
    def _refresh_value(_view: LevelView, field: LevelInput, value: int) -> None:
        field.value = str(value)

    def _update_value(self, text: str) -> None:
        with self.stop_refresh():
            self._view.value = int(text)
        self._view.value_changed.emit(self._view.value)


@cui.define_view(
    renderer_key="tests_plain.framed",
    qt="tests.test_ownrenderers:QtFramed",
    textual="tests.test_ownrenderers:TextualFramed",
)
class FramedView(LevelView):
    """A level typed in a field that its widget holds, beside a label."""


@cui.define_view
class FramedMainView(cui.MainView):
    level: FramedView = cui.child(FramedView, value=30)


class QtFrame(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.field, self.label = QSpinBox(), QLabel()
        layout = QVBoxLayout(self)
        layout.addWidget(self.field)
        layout.addWidget(self.label)
        self.field.valueChanged.connect(self.label.setNum)


class QtFramed(QtWidgetRenderer[FramedView, QtFrame]):
    ends: ClassVar[list[int]] = []

    def __init__(self, view: FramedView) -> None:
        super().__init__(view)
        self._refresh_dispatcher["value"] = self._refresh_value

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = QtFrame()
            self._connect(self._rendered_object.field.valueChanged, self._update_value)
            self._connect(self._rendered_object.field.editingFinished, self._finish)

    @staticmethod
    def _refresh_value(_view: FramedView, frame: QtFrame, value: int) -> None:
        frame.field.setValue(value)

    def _update_value(self, value: int) -> None:
        with self.stop_refresh():
            self._view.value = value
        self._view.value_changed.emit(self._view.value)

    def _finish(self) -> None:
        self.ends.append(self._view.value)


class TextualFrame(Horizontal):
    def __init__(self) -> None:
        super().__init__()
        self.field, self.label = Input(), Static()
        self.typed: cui.Signal[str] = cui.Signal()

    @override
    def compose(self) -> ComposeResult:
        yield self.field
        yield self.label

    def show_level(self, level: int) -> None:
        self.field.value = str(level)
        self.label.update(str(level))

    def on_input_changed(self, event: Input.Changed) -> None:
        self.label.update(event.value)
        self.typed.emit(event.value)


class TextualFramed(TextualWidgetRenderer[FramedView, TextualFrame]):
    def __init__(self, view: FramedView) -> None:
        super().__init__(view)
        self._refresh_dispatcher["value"] = self._refresh_value

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = TextualFrame()
            self._rendered_object.typed.connect(self._update_value)

    @staticmethod
    def _refresh_value(_view: FramedView, frame: TextualFrame, value: int) -> None:
        frame.show_level(value)

    def _update_value(self, text: str) -> None:
        with self.stop_refresh():
            self._view.value = int(text)
        self._view.value_changed.emit(self._view.value)


class Choices(RadioSet):
    def __init__(self) -> None:
        super().__init__("low", "mid", "high")
        self.picked: cui.Signal[int] = cui.Signal()

    def on_radio_set_changed(self, event: RadioSet.Changed) -> None:
        self.picked.emit(event.index)


class TextualChoices(TextualWidgetRenderer[LevelView, Widget]):
    """Textual's own buttons, which follow each other's messages."""

    def __init__(self, view: LevelView) -> None:
        super().__init__(view)
        self._refresh_dispatcher["value"] = self._refresh_value

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            choices = Choices()
            choices.picked.connect(self._update_value)
            self._rendered_object = self._framed(choices)

    @staticmethod
    def _framed(choices: Choices) -> Widget:
        return choices

    @staticmethod
    def _refresh_value(_view: LevelView, widget: Widget, value: int) -> None:
        list(widget.query(RadioButton))[value].value = True

    def _update_value(self, value: int) -> None:
        with self.stop_refresh():
            self._view.value = value
        self._view.value_changed.emit(value)


class TextualFramedChoices(TextualChoices):
    @staticmethod
    @override
    def _framed(choices: Choices) -> Widget:
        return Vertical(choices)


@cui.define_view(renderer_key="tests_own.choices", textual="tests.test_ownrenderers:TextualChoices")
class ChoicesView(LevelView):
    """A level picked among three buttons."""


@cui.define_view(
    renderer_key="tests_own.framed_choices", textual="tests.test_ownrenderers:TextualFramedChoices"
)
class FramedChoicesView(LevelView):
    """The same buttons, in a frame."""


@cui.define_view
class ChoicesMainView(cui.MainView):
    alone: ChoicesView = cui.child(ChoicesView)
    framed: FramedChoicesView = cui.child(FramedChoicesView)


class TextualEditor(TextualTextEditorRenderer):
    """An app's subclass of a renderer of ComposeUI."""


@cui.define_view(renderer_key="tests_own.editor", textual="tests.test_ownrenderers:TextualEditor")
class EditorView(cui.TextEditorView):
    """A text editor of the app's."""


class TextualFramedEditor(TextualWidgetRenderer["FramedEditorView", Vertical]):
    """An app's frame around ComposeUI's text editor."""

    def __init__(self, view: FramedEditorView) -> None:
        super().__init__(view)
        self._refresh_dispatcher["text"] = self._refresh_text
        self._editor = cui.TextEditorView(text=view.text)

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._editor.render(RendererType.TEXTUAL)
            assert isinstance(self._editor.renderer, TextualWidgetRenderer)
            assert self._editor.renderer.widget is not None
            self._rendered_object = Vertical(self._editor.renderer.widget)

    def _refresh_text(self, _view: FramedEditorView, _frame: Vertical, value: str) -> None:
        self._editor.text = value
        assert self._editor.renderer is not None
        self._editor.renderer.refresh()  # mounted since


@cui.define_view(
    renderer_key="tests_own.framed_editor", textual="tests.test_ownrenderers:TextualFramedEditor"
)
class FramedEditorView(cui.View):
    """A text shown in ComposeUI's text editor, in a frame of the app's."""

    text: str = ""


@cui.define_view
class EditorMainView(cui.MainView):
    editor: EditorView = cui.child(EditorView, text="F comm a.comm")


@cui.define_view
class FramedEditorMainView(cui.MainView):
    editor: FramedEditorView = cui.child(FramedEditorView, text="F comm a.comm")


@cui.define_view(renderer_key="fake_widgets.note")
class _PackagedView(cui.View):
    """A view that shows with the renderer of its package."""


@cui.define_view(renderer_key="fake_widgets.own", web="own_note:Note")
class _OwnView(cui.View):
    """A view whose package has a renderer too."""


@cui.define_view(renderer_key="tests_own.derived", textual="own_note:Note")
class _DerivedView(AngleView):
    """A view with a class of its own on Textual only."""

    note: str = "for Textual only"


@cui.define_view(renderer_key="tests_own.volume")
class _Volume(cui.SliderView):
    """A slider with a key that nothing shows."""


@cui.define_view(renderer_key="tests_own.volume", qt="tests.angle_qt:QtAngle")
class _QtVolume(_Volume):
    """It takes the same key again, for its own widget on Qt."""


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Get a folder whose modules the test can import, forgotten after it."""
    monkeypatch.syspath_prepend(str(tmp_path))
    yield tmp_path
    modules = ("own_note", "own_broken", "own_views")
    for name in modules:
        sys.modules.pop(name, None)
    forget_views_of(modules)


def test_qt_shows_the_app_s_own_widget(qtbot: QtBot) -> None:
    view = AngleView(value=45)
    turned: list[int] = []
    view.value_changed.connect(turned.append)
    view.render(RendererType.QT)
    assert isinstance(view.renderer, QtAngle)
    dial = view.renderer.qt_object
    assert isinstance(dial, QDial)
    qtbot.addWidget(dial)
    assert dial.value() == 45

    dial.setValue(90)
    assert (view.value, turned) == (90, [90])
    view.value = 10
    assert (dial.value(), turned) == (10, [90])


def test_a_qt_renderer_of_an_app_shows_the_view_and_reports_only_the_user_s_changes(
    qtbot: QtBot,
) -> None:
    view = LevelView(value=30)
    levels: list[int] = []
    view.value_changed.connect(levels.append)
    view.render(RendererType.QT)
    assert isinstance(view.renderer, QtLevel)
    slider = view.renderer.qt_object
    assert slider is not None
    qtbot.addWidget(slider)
    assert (slider.value(), slider.toolTip(), levels) == (30, "30 ", [])

    view.value = 40
    assert (slider.value(), levels) == (40, [])

    slider.setValue(45)
    assert (view.value, levels) == (45, [45])
    with qtbot.capture_exceptions() as exceptions:
        slider.setValue(80)
    assert (view.value, slider.value(), levels) == (45, 45, [45])
    assert len(exceptions) == 1


def test_a_field_inside_a_qt_widget_of_an_app_reports_only_the_user_s_changes(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    view = FramedView(value=30)
    levels: list[int] = []
    ends: list[int] = []
    monkeypatch.setattr(QtFramed, "ends", ends)
    view.value_changed.connect(levels.append)
    view.render(RendererType.QT)
    assert isinstance(view.renderer, QtFramed)
    frame = view.renderer.qt_object
    assert frame is not None
    window = QWidget()
    qtbot.addWidget(window)
    layout = QVBoxLayout(window)
    layout.addWidget(frame)
    layout.addWidget(QSpinBox())  # Qt gives it the focus once the frame is disabled
    window.show()
    window.activateWindow()
    assert (frame.field.value(), frame.label.text(), levels) == (30, "30", [])

    view.value = 40
    assert (frame.field.value(), frame.label.text(), levels) == (40, "40", [])

    frame.field.setFocus()
    qtbot.waitUntil(frame.field.hasFocus)
    qtbot.keyClick(frame.field, Qt.Key.Key_Up)
    assert (view.value, frame.label.text(), levels, ends) == (41, "41", [41], [])
    view.is_enabled = False  # the user is in the field: their edit ends
    assert (levels, ends) == ([41], [41])


def test_a_qt_widget_of_an_app_tells_the_end_of_an_edit_once_and_not_that_code_hides_it(
    qtbot: QtBot,
) -> None:
    view = LevelView(value=30)
    ends: list[int] = []

    @view.value_changed.connect
    def disable(value: int) -> None:
        ends.append(value)
        view.is_enabled = False

    window = QWidget()
    qtbot.addWidget(window)
    layout = QVBoxLayout(window)
    renderer = QtSpin(view)
    view.renderer = renderer
    renderer.render()
    spin = renderer.qt_object
    assert spin is not None
    layout.addWidget(spin)
    layout.addWidget(QLineEdit())  # Qt gives it the focus
    window.show()
    window.activateWindow()
    spin.setFocus()
    qtbot.waitUntil(spin.hasFocus)
    qtbot.keyClick(spin, Qt.Key.Key_Return)
    assert (ends, spin.isEnabled()) == ([0], False)

    panel = LevelView()
    told: list[int] = []
    panel.value_changed.connect(told.append)
    dock = QtDock(panel)
    panel.renderer = dock
    dock.render()
    assert dock.qt_object is not None
    qtbot.addWidget(dock.qt_object)
    dock.qt_object.show()
    told.clear()
    panel.is_visible = False
    assert (dock.qt_object.isVisible(), told) == (False, [])


def test_a_converter_changes_a_field_that_no_widget_shows(qtbot: QtBot) -> None:
    view = NamedLevelView()
    sizes: list[int] = []
    view.value_changed.connect(sizes.append)
    renderer = QtNamed(view)
    view.renderer = renderer
    renderer.render()
    assert renderer.qt_object is not None
    qtbot.addWidget(renderer.qt_object)
    qtbot.keyClicks(renderer.qt_object, " A")
    assert (view.name, sizes) == ("A", [0, 1])


def test_each_renderer_of_a_row_shows_the_view_s_values_from_the_start(qtbot: QtBot) -> None:
    view = LevelView(value=30)
    sliders = QtLevel(view), QtLevel(view)
    RendererContainer(view, {"low": sliders[0], "high": sliders[1]}).render_view()
    for renderer in sliders:
        assert renderer.qt_object is not None
        qtbot.addWidget(renderer.qt_object)
        assert renderer.qt_object.value() == 30


def test_a_form_row_shows_the_app_s_own_field_where_it_has_one(
    qtbot: QtBot, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With ComposeUI's label and error; elsewhere, the field that the row subclasses."""
    monkeypatch.setattr("composeui.core.registry._warned_missing_renderers", set())
    row = AngleRow(label="Angle", value=45, maximum=360)
    row.render(RendererType.QT)
    assert isinstance(row.renderer, RendererContainer)
    field = row.renderer.get_renderer("field")
    assert isinstance(field, QtAngle)
    assert field.qt_object is not None
    qtbot.addWidget(field.qt_object)
    row.value = 90
    row.unit = "turns"  # a field that this widget doesn't show
    assert field.qt_object.value() == 90

    web_row = AngleRow(label="Angle")
    slider = create_renderer(RendererType.WEB, "slider", web_row)
    web_row.render(RendererType.WEB)
    assert isinstance(web_row.renderer, RendererContainer)
    assert type(web_row.renderer.get_renderer("field")) is type(slider)
    assert caplog.text == ""  # the replacement is meant


@pytest.mark.asyncio
async def test_textual_shows_the_app_s_own_widget() -> None:
    main_view = AngleMainView()
    turned: list[int] = []
    main_view.angle.value_changed.connect(turned.append)
    main_view.render(RendererType.TEXTUAL)
    assert isinstance(main_view.renderer, TextualMainRenderer)
    app = main_view.renderer.app
    assert app is not None
    async with app.run_test() as pilot:
        widget = app.query_one(AngleWidget)
        assert widget.angle == 45

        widget.focus()
        await pilot.press("right")
        await pilot.pause()
        assert (main_view.angle.value, turned) == (50, [50])
        main_view.angle.value = 10
        assert (widget.angle, turned) == (10, [50])


@pytest.mark.asyncio
async def test_a_textual_renderer_of_an_app_reports_only_the_user_s_changes_and_goes_on(
    caplog: pytest.LogCaptureFixture,
) -> None:
    main_view = LevelMainView()
    level = main_view.level
    levels: list[int] = []
    level.value_changed.connect(levels.append)
    main_view.render(RendererType.TEXTUAL)
    assert isinstance(main_view.renderer, TextualMainRenderer)
    app = main_view.renderer.app
    assert app is not None
    async with app.run_test() as pilot:
        await pilot.pause()
        field = app.query_one(LevelInput)
        assert (field.value, levels) == ("30", [])
        level.value = 4
        await pilot.pause()
        assert (field.value, levels) == ("4", [])
        level.value = 7
        await pilot.pause()
        assert (field.value, levels) == ("7", [])
        level.value = 4

        field.focus()
        await pilot.press("end", "5")
        await pilot.pause()
        assert (level.value, levels) == (45, [45])
        await pilot.press("0")  # 450, over the limit
        await pilot.pause()
        assert (level.value, field.value, levels) == (45, "45", [45])
        await pilot.press("x")  # no number: the renderer's own `int` refuses it
        await pilot.pause()
        assert (level.value, field.value, levels) == (45, "45", [45])
        assert caplog.text.count("LevelView refused the user's change") == 2

        async def report_late() -> None:
            field.typed.emit("80")

        with pytest.raises(WorkerFailed):
            await app.run_worker(report_late()).wait()
        await pilot.press("f9")
        await pilot.press("backspace")
        await pilot.pause()
        assert (level.value, field.value, levels) == (4, "4", [45, 4])


@pytest.mark.asyncio
async def test_a_field_inside_a_textual_widget_of_an_app_reports_only_the_user_s_changes() -> None:
    main_view = FramedMainView()
    level = main_view.level
    levels: list[int] = []
    level.value_changed.connect(levels.append)
    main_view.render(RendererType.TEXTUAL)
    assert isinstance(main_view.renderer, TextualMainRenderer)
    app = main_view.renderer.app
    assert app is not None
    async with app.run_test() as pilot:
        await pilot.pause()
        frame = app.query_one(TextualFrame)
        assert (frame.field.value, str(frame.label.render()), levels) == ("30", "30", [])
        level.value = 4
        await pilot.pause()
        assert (frame.field.value, str(frame.label.render()), levels) == ("4", "4", [])

        frame.field.focus()
        await pilot.press("end", "5")
        await pilot.pause()
        assert (level.value, str(frame.label.render()), levels) == (45, "45", [45])


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["alone", "framed"])
async def test_textual_s_radio_buttons_in_an_app_s_widget_keep_one_on_as_code_sets_it(
    name: str,
) -> None:
    main_view = ChoicesMainView()
    level = main_view.alone if name == "alone" else main_view.framed
    levels: list[int] = []
    level.value_changed.connect(levels.append)
    main_view.render(RendererType.TEXTUAL)
    assert isinstance(main_view.renderer, TextualMainRenderer)
    app = main_view.renderer.app
    assert app is not None
    async with app.run_test() as pilot:
        await pilot.pause()
        assert isinstance(level.renderer, TextualChoices)
        assert level.renderer.widget is not None
        buttons = list(level.renderer.widget.query(RadioButton))
        level.value = 2
        await pilot.pause()
        await pilot.pause()
        assert ([button.value for button in buttons], levels) == ([False, False, True], [])

        await pilot.click(buttons[1])
        await pilot.pause()
        assert ([button.value for button in buttons], levels) == ([False, True, False], [1])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("main_view_type", "renderer_type"),
    [(EditorMainView, TextualEditor), (FramedEditorMainView, TextualFramedEditor)],
)
async def test_composeui_s_textual_editor_in_an_app_s_renderer_searches_the_text_that_code_sets(
    main_view_type: type[Union[EditorMainView, FramedEditorMainView]],
    renderer_type: type[TextualWidgetRenderer[Any, Any]],
) -> None:
    main_view = main_view_type()
    main_view.render(RendererType.TEXTUAL)
    assert isinstance(main_view.renderer, TextualMainRenderer)
    app = main_view.renderer.app
    assert app is not None
    async with app.run_test(size=(80, 24)) as pilot:
        assert isinstance(main_view.editor.renderer, renderer_type)
        box = app.query_one(ComposeTextEditorBox)
        app.screen.set_focus(box.editor)
        await pilot.press("ctrl+f", *"comm")
        await pilot.pause()
        assert str(box.matches.render()) == "1 of 2"
        main_view.editor.text = "P version stable"
        await pilot.pause()
        await pilot.pause()
        assert str(box.matches.render()) == "No match"


def test_the_web_shows_the_app_s_own_class_and_imports_no_other_backend_s() -> None:
    """An app served without Qt can name its Qt widgets."""
    code = (
        "import sys\n"
        "from composeui.core.registry import RendererType\n"
        "from tests.angle import AngleMainView\n"
        "assert 'tests.angle_web' not in sys.modules\n"
        "main_view = AngleMainView()\n"
        "main_view.render(RendererType.WEB)\n"
        "print(main_view.angle.renderer.to_html())\n"
        "print([n for n in ('tests.angle_qt', 'tests.angle_textual', 'qtpy', 'textual')"
        " if n in sys.modules])\n"
    )
    ran = subprocess.run(  # noqa: S603 (this Python, on the code above)
        [sys.executable, "-c", code], capture_output=True, text=True, check=False, timeout=60
    )
    assert ran.returncode == 0, ran.stderr
    html, others = ran.stdout.splitlines()
    assert "45 degrees</p>" in html
    assert others == "[]"


@pytest.mark.usefixtures("packages")
def test_the_view_s_own_class_comes_before_a_package_s(folder: Path) -> None:
    install_package(folder, "fake-widgets", "web = fake_widgets:RENDERERS", {"fake_widgets": _NOTE})
    (folder / "own_note.py").write_text(_NOTE)

    packaged = create_renderer(RendererType.WEB, "fake_widgets.note", _PackagedView())
    own = create_renderer(RendererType.WEB, "fake_widgets.own", _OwnView())
    assert type(packaged).__module__ == "fake_widgets"
    assert type(own).__module__ == "own_note"


def test_a_view_defined_again_shows_what_it_names_now(folder: Path) -> None:
    """A reload defines the view again, and imports its changed module again."""
    module = folder / "own_note.py"
    module.write_text(_NOTE)

    def define(web: Optional[str]) -> str:
        @cui.define_view(renderer_key="tests_own.again", web=web)
        class _Note(cui.View):
            pass

        renderer = create_renderer(RendererType.WEB, "tests_own.again", _Note())
        assert renderer is None or isinstance(renderer, WebRenderer)
        return "" if renderer is None else str(renderer.to_html())

    assert define("own_note:Note") == "<p>A note</p>"
    module.write_text(_NOTE.replace("A note", "A longer note"))
    del sys.modules["own_note"]
    importlib.invalidate_caches()
    assert define("own_note:Note") == "<p>A longer note</p>"
    assert define(None) == ""


@pytest.mark.parametrize("backend", list(RendererType))
def test_the_log_tells_of_a_class_that_the_reloaded_code_no_longer_names(
    backend: RendererType, caplog: pytest.LogCaptureFixture
) -> None:
    def shows(others: Optional[dict[str, str]]) -> bool:
        @cui.define_view(renderer_key="tests_own.reloaded", others=others)
        class _Slider(cui.SliderView):
            pass

        return create_renderer(backend, "tests_own.reloaded", _Slider()) is not None

    assert shows({"tk": "own_note:Note"})
    assert caplog.text == ""  # a slider on this backend: the replacement is meant
    forget_views_of({__name__})()
    assert not shows(None)
    assert "has no renderer for _Slider (tests_own.reloaded)." in caplog.text


def test_a_reload_forgets_the_views_renamed_and_takes_them_back_when_it_fails(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(folder)  # the program's code, imported again
    script = folder / "app.py"
    program = types.ModuleType("__main__")
    program.__file__ = str(script)
    monkeypatch.setitem(sys.modules, "__main__", program)

    def write(name: str, end: str) -> None:
        """Name the view and its renderer class `name`."""
        (folder / "own_note.py").write_text(_NOTE.replace("Note", name))
        (folder / "own_views.py").write_text(
            "import composeui as cui\n"
            f"@cui.define_view(renderer_key='tests_own.reload', web='own_note:{name}')\n"
            f"class {name}(cui.View):\n"
            "    pass\n"
        )
        script.write_text(
            f"import own_views\nfrom composeui.core.reload import keep_rerun\n{end}\n"
        )

    def shown() -> str:
        return type(create_renderer(RendererType.WEB, "tests_own.reload", cui.View())).__name__

    write("First", "keep_rerun('the app')")
    rerun_program()
    assert shown() == "First"
    write("Second", "keep_rerun('the app')")
    rerun_program()
    assert shown() == "Second"
    (folder / "own_late.py").write_text("")
    write("Third", "import own_late\nraise ValueError('not yet')")
    with pytest.raises(ValueError, match="not yet"):
        rerun_program()
    assert shown() == "Second"  # the window keeps the previous code
    assert "own_late" not in sys.modules  # imported again once the previous code asks for it

    write("Fourth", "keep_rerun('the app')")
    (folder / "own_late.py").write_text(
        "from composeui.core.reload import keep_rerun\nkeep_rerun('another')\n"
    )
    with pytest.raises(RuntimeError, match="a module that a view names runs an app"):
        rerun_program(lambda _app: importlib.import_module("own_late"))
    assert shown() == "Second"


def test_a_view_has_a_script_on_the_web_and_its_own_class_on_qt(tmp_path: Path) -> None:
    """A subclass that takes the key again, for its own fields to show, changes neither."""
    (tmp_path / "angle.js").write_text("", encoding="utf-8")
    script = cui.WebWidget(folder=tmp_path, script="angle.js")

    @cui.define_view(renderer_key="tests_own.both", web=script, qt="tests.angle_qt:QtAngle")
    class _Both(cui.View):
        value: int = 0

    @cui.define_view(renderer_key="tests_own.both")
    class _Again(_Both):
        folder: Path = tmp_path

    for view in (_Both(), _Again()):
        assert isinstance(create_renderer(RendererType.QT, "tests_own.both", view), QtAngle)
        assert create_renderer(RendererType.WEB, "tests_own.both", view) is not None
    assert web_widget("tests_own.both") == script
    assert web_widget("tests_angle.angle") is None  # a class, which has no script to serve


def test_a_view_defined_again_without_a_class_replaces_no_other() -> None:
    def define(qt: Optional[str]) -> bool:
        @cui.define_view(renderer_key="tests_own.slider", qt=qt)
        class _Slider(cui.SliderView):
            pass

        return has_renderer(RendererType.WEB, "tests_own.slider")

    assert define("own_note:Note")
    assert not define(None)


def test_a_subclass_that_adds_a_class_to_its_key_shows_as_the_view_they_subclass() -> None:
    view = _QtVolume(value=3)
    assert isinstance(create_renderer(RendererType.QT, "tests_own.volume", view), QtAngle)
    slider = create_renderer(RendererType.WEB, "slider", cui.SliderView())
    assert type(create_renderer(RendererType.WEB, "tests_own.volume", view)) is type(slider)


@pytest.mark.parametrize(
    "path",
    ["own_note", "own_note:", ":Note", "own_note.Note", "own-note:Note", "a:b:c", "a:B.C", ""],
)
def test_a_text_that_names_no_class_is_refused_as_the_view_is_defined(path: str) -> None:
    with pytest.raises(ValueError, match=r"_Wrong: qt='.*' isn't a module and a renderer class"):

        @cui.define_view(renderer_key="tests_own.wrong", qt=path)
        class _Wrong(cui.View):
            pass


@pytest.mark.parametrize(
    ("path", "error"),
    [
        ("own_missing:Note", "No module named 'own_missing'"),
        ("own_note:Missing", "has no attribute 'Missing'"),
        ("own_broken:Note", "No module named 'not_installed'"),
    ],
)
def test_a_class_that_can_t_be_imported_names_the_view_and_its_text(
    folder: Path, path: str, error: str
) -> None:
    (folder / "own_note.py").write_text(_NOTE)
    (folder / "own_broken.py").write_text("import not_installed\n")

    @cui.define_view(renderer_key="tests_own.lost", web=path)
    class _Lost(cui.View):
        pass

    with pytest.raises(ImportError, match=rf"_Lost: web='{path}' can't be imported: .*{error}"):
        _Lost().render(RendererType.WEB)


def test_a_class_needs_a_renderer_key() -> None:
    with pytest.raises(TypeError, match="textual needs a renderer_key"):
        cui.define_view(textual="own_note:Note")
    with pytest.raises(TypeError, match="tk needs a renderer_key"):
        cui.define_view(others={"tk": "own_note:Note"})


@pytest.mark.parametrize(
    ("name", "kind", "error"),
    [
        ("qt", TypeError, "own backend 'qt': write qt='own_note:Note'"),
        ("TK", ValueError, "as --backend does: 'tk', not 'TK'"),
    ],
)
def test_others_names_only_the_backends_of_packages(
    name: str, kind: type[Exception], error: str
) -> None:
    with pytest.raises(kind, match=error):
        cui.define_view(renderer_key="tests_own.others", others={name: "own_note:Note"})


@pytest.mark.parametrize(
    ("key", "error"),
    [
        ("label", "'label' of a widget needs a dot"),
        ("tests_angle.angle", r"AngleView and .*_Refused both give a qt widget"),
    ],
)
def test_a_class_can_t_take_the_key_of_another_view(key: str, error: str) -> None:
    with pytest.raises(ValueError, match=error):

        @cui.define_view(renderer_key=key, qt="own_note:Note")
        class _Refused(cui.View):
            pass


def test_a_subclass_shows_as_its_base_where_it_has_no_class_of_its_own() -> None:
    own = create_renderer(RendererType.WEB, "tests_angle.angle", AngleView())
    derived = _DerivedView()
    derived.render(RendererType.WEB)
    assert own is not None
    assert type(derived.renderer) is type(own)
    derived.note = "changed"  # the base's renderer shows nothing of it, and raises nothing
