"""Tests of the Qt sliders, check boxes, buttons and progress bars."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from typing import TYPE_CHECKING

import pytest
from qtpy.QtCore import QPoint, Qt
from qtpy.QtGui import QColor, QPalette, QPixmap
from qtpy.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QMainWindow,
    QPushButton,
    QRadioButton,
    QSlider,
    QStyle,
    QStyleFactory,
    QStyleOptionSlider,
    QTabWidget,
)

from composeui.core._views.controls import MAX_SLIDER_STEPS
from composeui.core.registry import RendererType
from composeui.core.theme import Theme
from composeui.core.view import (
    ButtonVariant,
    CheckBoxView,
    ComboBoxView,
    ExpanderView,
    LabelView,
    MainView,
    RadioGroupView,
    SliderView,
    TabPage,
    TabView,
    child,
    define_view,
)
from composeui.qtcore.qtrenderer import QtWidgetRenderer
from composeui.qtcore.widgets.qexpander import QExpander
from composeui.qtcore.widgets.qrangeslider import QRangeSlider
from composeui.qtcore.widgets.qvalueslider import QValueSlider
from tests.pages import (
    PagesMainView,
)
from tests.pipeform import PipeMainView
from tests.ranges import RangesMainView
from tests.switches import SwitchMainView
from tests.workers import OpacityMainView, WorkersMainView

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from pytestqt.qtbot import QtBot

    from composeui.qtcore.theme import AppTheme


from tests.qtcore.support import _field_widget, _move_pressed, _press, _release, _widget


def test_a_slider_stops_on_its_steps_its_value_painted_beside_the_track(qtbot: QtBot) -> None:
    view = WorkersMainView()
    view.render(RendererType.QT)
    workers = view.form.workers
    slider = _field_widget(workers)
    assert isinstance(slider, QValueSlider)
    qtbot.addWidget(slider)
    moves: list[int] = []
    workers.value_changed.connect(moves.append)
    assert slider.shown_value() == 5
    plain = QSlider(Qt.Orientation.Horizontal).sizeHint()
    # no taller than a plain slider, the value's slot on its right
    assert slider.sizeHint().height() == plain.height()
    assert slider.sizeHint().width() > plain.width()

    slider.resize(300, slider.sizeHint().height())
    slider.show()
    slider.setFocus()
    slot = slider.value_rect()
    assert slot.right() == slider.width() - 1
    qtbot.keyClick(slider, Qt.Key.Key_Right)
    assert (workers.value, moves) == (8, [8])
    qtbot.keyClick(slider, Qt.Key.Key_End)
    assert (workers.value, moves) == (14, [8, 14])  # the last step, short of 16
    assert slider.value_rect() == slot  # as wide whatever the value: the track keeps its length

    workers.value = 6  # between two steps: shown at its nearest, exactly once on a step
    workers.step = 1
    workers.minimum = 0
    assert (slider.maximum(), slider.shown_value()) == (16, 6)


def test_a_decimal_slider_stops_on_exact_decimal_steps(qtbot: QtBot) -> None:
    view = OpacityMainView()
    view.render(RendererType.QT)
    opacity = view.form.opacity
    slider = _field_widget(opacity)
    assert isinstance(slider, QValueSlider)
    qtbot.addWidget(slider)
    moves: list[float] = []
    opacity.value_changed.connect(moves.append)
    assert (slider.maximum(), slider.shown_value()) == (3, 0.1)

    slider.show()
    slider.setFocus()
    qtbot.keyClick(slider, Qt.Key.Key_End)
    assert (opacity.value, moves) == (0.3, [0.3])


def test_a_range_slider_s_handles_move_by_keys_and_clicks_stopping_on_each_other(
    qtbot: QtBot,
) -> None:
    view = RangesMainView()
    view.render(RendererType.QT)
    hours = view.hours
    slider = _field_widget(hours)
    assert isinstance(slider, QRangeSlider)
    qtbot.addWidget(slider)
    moves: list[tuple[int, int]] = []
    hours.value_changed.connect(moves.append)
    assert (slider.low, slider.high, slider.shown_text()) == (8, 18, "8 \u2013 18")
    plain = QSlider(Qt.Orientation.Horizontal).sizeHint()
    assert slider.sizeHint().height() == plain.height()  # as tall as a plain slider

    slider.resize(400, slider.sizeHint().height())
    slider.show()
    slider.setFocus()
    qtbot.keyClick(slider, Qt.Key.Key_Right)  # the low handle at first
    qtbot.keyClick(slider, Qt.Key.Key_End)  # the high one to the end
    qtbot.keyClick(slider, Qt.Key.Key_Left)  # the high one, pressed last
    qtbot.keyClick(slider, Qt.Key.Key_PageDown)  # by a tenth of the way, at least a step
    qtbot.keyClick(slider, Qt.Key.Key_Home)  # the low one to the start
    qtbot.keyClick(slider, Qt.Key.Key_A)  # not a slider's key
    assert moves == [(9, 18), (9, 23), (9, 22), (9, 20), (0, 20)]

    def click(position: int) -> None:
        x = slider._handle_rect(position).center().x()  # noqa: SLF001 (where the slider draws its handle)
        qtbot.mousePress(slider, Qt.MouseButton.LeftButton, pos=QPoint(x, slider.height() // 2))
        qtbot.mouseRelease(slider, Qt.MouseButton.LeftButton, pos=QPoint(x, slider.height() // 2))

    click(12)  # nearer the high handle
    assert hours.value == (0, 12)
    x = slider._handle_rect(12).center().x()  # noqa: SLF001 (where the slider draws its handle)
    y = slider.height() // 2
    qtbot.mousePress(slider, Qt.MouseButton.RightButton, pos=QPoint(x, y))  # not a move
    # the high handle dragged, released, then the mouse moved: no move
    qtbot.mousePress(slider, Qt.MouseButton.LeftButton, pos=QPoint(x, y))
    qtbot.mouseMove(slider, QPoint(slider._handle_rect(16).center().x(), y))  # noqa: SLF001 (where the slider draws its handle)
    qtbot.mouseRelease(slider, Qt.MouseButton.LeftButton, pos=QPoint(x, y))
    qtbot.mouseMove(slider, QPoint(slider._handle_rect(18).center().x(), y))  # noqa: SLF001 (where the slider draws its handle)
    assert hours.value == (0, 16)
    hours.value = (20, 20)
    # on one another near the end: the low handle, which can still move down
    click(20)
    qtbot.keyClick(slider, Qt.Key.Key_Left)
    assert hours.value == (19, 20)
    hours.value = (2, 2)  # near the start: the high one, which can still move up
    click(2)
    qtbot.keyClick(slider, Qt.Key.Key_Right)
    assert hours.value == (2, 3)
    hours.value = (5, 5)
    click(9)  # beside both, past them: the high one, on the side of the click
    assert hours.value == (5, 9)


def test_a_range_slider_reports_a_drag_once_its_handle_rests_and_on_release(
    qtbot: QtBot,
) -> None:
    view = RangesMainView()
    view.render(RendererType.QT)
    hours = view.hours
    slider = _field_widget(hours)
    assert isinstance(slider, QRangeSlider)
    qtbot.addWidget(slider)
    slider.resize(400, slider.sizeHint().height())
    slider.show()
    moves: list[tuple[int, int]] = []
    hours.value_changed.connect(moves.append)

    def at(position: int) -> QPoint:
        return QPoint(slider._handle_rect(position).center().x(), slider.height() // 2)  # noqa: SLF001 (where the slider draws its handle)

    _press(slider, at(18))  # the high handle of (8, 18)
    for position in (19, 20, 21):
        _move_pressed(slider, at(position))
    # the handle follows the mouse; the app hears of it once the handle rests, not at each
    # step: its work on each would make the handle lag
    assert (slider.high, hours.value, moves) == (21, (8, 18), [])
    qtbot.waitUntil(lambda: moves == [(8, 21)])
    _move_pressed(slider, at(22))
    _release(slider, at(22))
    assert (hours.value, moves) == ((8, 22), [(8, 21), (8, 22)])  # on release, at once

    _press(slider, at(22))
    _move_pressed(slider, at(20))
    qtbot.keyClick(slider, Qt.Key.Key_Left)  # a key, even during a drag: at once
    assert moves[2:] == [(8, 19)]
    _release(slider, at(20))
    assert len(moves) == 3  # nothing left to report

    _press(slider, at(19))
    _move_pressed(slider, at(22))
    _release(slider, at(22))
    _press(slider, at(22))
    _move_pressed(slider, at(23))
    hours.value = (2, 3)  # set in code before the drag's move is reported: the app's wins
    _release(slider, at(23))
    assert (slider.low, slider.high, hours.value, len(moves)) == (2, 3, (2, 3), 4)


def test_a_slider_reports_a_drag_once_its_handle_rests_and_on_release(qtbot: QtBot) -> None:
    view = WorkersMainView()
    view.render(RendererType.QT)
    workers = view.form.workers
    slider = _field_widget(workers)
    assert isinstance(slider, QValueSlider)
    qtbot.addWidget(slider)
    slider.resize(400, slider.sizeHint().height())
    slider.show()
    moves: list[int] = []
    workers.value_changed.connect(moves.append)

    def at(position: int) -> QPoint:
        """Get the handle's center at `position`, as the style lays the track out."""
        option = QStyleOptionSlider()
        slider.initStyleOption(option)
        groove, handle = (
            slider.style().subControlRect(QStyle.ComplexControl.CC_Slider, option, part, slider)
            for part in (QStyle.SubControl.SC_SliderGroove, QStyle.SubControl.SC_SliderHandle)
        )
        span = groove.width() - handle.width()
        offset = QStyle.sliderPositionFromValue(slider.minimum(), slider.maximum(), position, span)
        return QPoint(groove.x() + handle.width() // 2 + offset, slider.height() // 2)

    start = slider.value()
    _press(slider, at(start))
    _move_pressed(slider, at(start + 1))
    _move_pressed(slider, at(start + 2))
    assert (slider.value(), moves) == (start + 2, [])
    qtbot.waitUntil(lambda: moves == [slider.shown_value()])
    _move_pressed(slider, at(start + 3))
    _release(slider, at(start + 3))
    assert moves[1:] == [workers.value] == [slider.shown_value()]  # on release, at once

    _press(slider, at(start + 3))
    _move_pressed(slider, at(start + 1))
    workers.value = 2  # set in code before the drag's move is reported: the app's wins
    _release(slider, at(start + 1))
    assert (workers.value, slider.shown_value(), len(moves)) == (2, 2, 2)


def test_a_slider_of_the_most_steps_a_view_takes_renders_on_qt(qtbot: QtBot) -> None:
    view = RangesMainView()
    view.hours.maximum = MAX_SLIDER_STEPS  # Qt counts its steps in a 32-bit integer
    view.render(RendererType.QT)
    slider = _field_widget(view.hours)
    assert isinstance(slider, QRangeSlider)
    qtbot.addWidget(slider)

    assert slider.maximum() == MAX_SLIDER_STEPS


def test_a_decimal_range_slider_stops_on_exact_decimal_steps(qtbot: QtBot) -> None:
    view = RangesMainView()
    view.render(RendererType.QT)
    distance = view.distance
    slider = _field_widget(distance)
    assert isinstance(slider, QRangeSlider)
    qtbot.addWidget(slider)
    assert (slider.maximum(), slider.low, slider.high) == (6, 1, 4)
    assert slider.shown_text() == "0.5 \u2013 2.0"

    slider.show()
    slider.setFocus()
    qtbot.keyClick(slider, Qt.Key.Key_End)
    assert distance.value == (0.5, 3.0)
    distance.step = 0.25  # set in code: the steps follow
    assert (slider.maximum(), slider.low, slider.high) == (12, 2, 12)


def test_a_slider_without_fill_paints_its_track_alike_on_both_sides_of_its_handle(
    qtbot: QtBot,
) -> None:
    view = OpacityMainView()
    view.render(RendererType.QT)
    opacity = view.form.opacity
    opacity.value = 0.2
    slider = _field_widget(opacity)
    assert isinstance(slider, QValueSlider)
    qtbot.addWidget(slider)
    slider.setStyle(QStyleFactory.create("Fusion"))  # a style that fills, on every platform
    slider.resize(300, slider.sizeHint().height())

    option = QStyleOptionSlider()
    slider.initStyleOption(option)
    handle = slider.style().subControlRect(
        QStyle.ComplexControl.CC_Slider, option, QStyle.SubControl.SC_SliderHandle, slider
    )
    y = handle.center().y()
    before = handle.left() // 2
    after = (handle.right() + slider.value_rect().left()) // 2

    def pixels() -> tuple[QColor, QColor, QColor]:
        image = slider.grab().toImage()
        at_handle = handle.center().x()
        return (
            image.pixelColor(before, y),
            image.pixelColor(after, y),
            image.pixelColor(at_handle, y),
        )

    filled_before, filled_after, _ = pixels()
    assert filled_before != filled_after

    opacity.is_filled = False
    empty_before, empty_after, at_handle = pixels()
    assert empty_before == empty_after
    assert at_handle != empty_before  # the handle stays where the value is

    opacity.is_filled = True
    assert pixels()[0] == filled_before


def test_clicking_the_checkbox_checks_the_view_and_enables_its_row(qtbot: QtBot) -> None:
    view = PipeMainView()
    view.render(RendererType.QT)
    insulated = view.pages.inputs.pipe_form.insulated
    checkbox = _field_widget(insulated)
    assert isinstance(checkbox, QCheckBox)
    assert checkbox.text() == "Insulated pipe"
    thickness_widget = _field_widget(view.pages.inputs.pipe_form.insulation_thickness)
    assert not thickness_widget.isEnabled()
    toggled: list[bool] = []
    insulated.toggled.connect(toggled.append)

    checkbox.click()

    assert insulated.is_checked is True
    assert thickness_widget.isEnabled()  # toggled -> the thickness row
    assert toggled == [True]


def test_a_click_on_the_switch_s_text_turns_it_on(qtbot: QtBot) -> None:
    view = SwitchMainView()
    view.render(RendererType.QT)
    assert isinstance(view.renderer, QtWidgetRenderer)
    window = view.renderer.qt_object
    assert isinstance(window, QMainWindow)
    qtbot.addWidget(window)
    window.show()
    live = view.live
    assert isinstance(live.renderer, QtWidgetRenderer)
    switch = live.renderer.qt_object
    assert isinstance(switch, QCheckBox)
    toggled: list[bool] = []
    live.toggled.connect(toggled.append)

    # its painted track and text are not where the style puts a check box's
    text_end = QPoint(switch.sizeHint().width() - 4, switch.height() // 2)
    qtbot.mouseClick(switch, Qt.MouseButton.LeftButton, pos=text_end)

    assert (live.is_checked, toggled) == (True, [True])


def test_a_button_is_as_wide_as_its_text_not_its_page(qtbot: QtBot) -> None:
    view = PagesMainView()
    view.render(RendererType.QT)
    assert isinstance(view.renderer, QtWidgetRenderer)
    window = view.renderer.qt_object
    assert isinstance(window, QMainWindow)
    qtbot.addWidget(window)
    window.show()
    inputs = view.router.inputs
    assert isinstance(inputs.submit.renderer, QtWidgetRenderer)
    button = inputs.submit.renderer.qt_object
    assert isinstance(button, QPushButton)
    assert button.width() < window.width() / 2


def _shown_button(qtbot: QtBot, view: PagesMainView) -> QPushButton:
    view.render(RendererType.QT)
    assert isinstance(view.renderer, QtWidgetRenderer)
    window = view.renderer.qt_object
    assert isinstance(window, QMainWindow)
    qtbot.addWidget(window)
    window.show()
    assert isinstance(view.router.inputs.submit.renderer, QtWidgetRenderer)
    button = view.router.inputs.submit.renderer.qt_object
    assert isinstance(button, QPushButton)
    return button


def test_a_danger_button_without_a_theme_is_red_only_while_enabled(qtbot: QtBot) -> None:
    view = PagesMainView()
    button = _shown_button(qtbot, view)
    submit = view.router.inputs.submit

    def text_color() -> str:
        return button.palette().color(QPalette.ColorRole.ButtonText).name()

    submit.is_enabled = False
    grayed = text_color()
    submit.variant = ButtonVariant.DANGER

    assert text_color() == grayed
    submit.is_enabled = True
    assert text_color() == "#ff0000"
    submit.is_enabled = False  # e.g. Remove, once no row is selected
    assert text_color() == grayed


def test_a_button_draws_an_svg_icon_in_its_text_s_color_and_another_image_as_it_is(
    qtbot: QtBot, themed: Callable[..., AppTheme], tmp_path: Path
) -> None:
    svg = tmp_path / "plus.svg"
    svg.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        '<rect width="24" height="24" fill="currentColor"/></svg>'
    )
    png = tmp_path / "logo.png"
    pixmap = QPixmap(16, 16)
    pixmap.fill(QColor("#2563eb"))
    assert pixmap.save(str(png))
    themed(Theme())
    view = PagesMainView()
    button = _shown_button(qtbot, view)
    submit = view.router.inputs.submit

    def drawn() -> str:
        image = button.icon().pixmap(button.iconSize()).toImage()
        pixel = image.pixelColor(image.width() // 2, image.height() // 2)
        return pixel.name(QColor.NameFormat.HexArgb)  # a disabled text is faint

    def text_color() -> str:
        color = button.palette().color(QPalette.ColorRole.ButtonText)
        return color.name(QColor.NameFormat.HexArgb)

    submit.is_enabled = False  # e.g. Remove, until a row is selected
    submit.icon = str(svg)
    submit.is_enabled = True
    light = drawn()
    assert light == text_color()  # not the disabled text's, kept once enabled
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    # the theme's light text on a dark window: a black icon would vanish. Qt posts the
    # app's new palette to each widget
    app.styleHints().colorSchemeChanged.emit(Qt.ColorScheme.Dark)
    qtbot.waitUntil(lambda: drawn() != light)
    dark = drawn()
    assert dark == text_color()
    submit.variant = ButtonVariant.DANGER
    assert drawn() == text_color() != dark  # the text on its red

    submit.icon = str(png)
    assert drawn() == "#ff2563eb"
    submit.icon = None
    assert button.icon().isNull()


#: an app's button showing an SVG square on a screen scaled 2 times, which prints the icon's
#: size, the width of its image in pixels, and the opacity of its corners and center
_SCALED_BUTTON = textwrap.dedent(
    """
    import sys

    from qtpy.QtWidgets import QApplication

    from composeui.core.registry import RendererType
    from composeui.core.view import ButtonView

    app = QApplication([])
    view = ButtonView(text="Add", icon=sys.argv[1])
    view.render(RendererType.QT)
    button = view.renderer.qt_object
    image = button.icon().pixmap(button.iconSize()).toImage()
    last_x, last_y = image.width() - 1, image.height() - 1
    points = [(0, 0), (last_x, 0), (0, last_y), (last_x, last_y), (last_x // 2, last_y // 2)]
    alphas = (image.pixelColor(x, y).alpha() for x, y in points)
    print(button.iconSize().width(), image.width(), *alphas)
    """
)


def test_a_button_draws_its_svg_icon_whole_on_a_scaled_screen(tmp_path: Path) -> None:
    svg = tmp_path / "square.svg"
    svg.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        '<rect width="24" height="24" fill="currentColor"/></svg>'
    )
    script = tmp_path / "app.py"
    script.write_text(_SCALED_BUTTON)
    # set before Qt starts, as a screen's scale is
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_SCALE_FACTOR": "2"}

    shown = subprocess.run(  # noqa: S603 (a command the test builds, no user input)
        [sys.executable, str(script), str(svg)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    ).stdout

    # twice the pixels, each corner of the square drawn, not only the top left quarter
    size, pixels, *opacities = (int(number) for number in shown.split())
    assert pixels == 2 * size
    assert opacities == [255] * 5


# Qt's warning of the missing file, which tells the app's developer
@pytest.mark.qt_log_ignore("Cannot open file", extend=True)
def test_a_button_s_icon_alone_leaves_its_text_to_the_tooltip_and_the_screen_reader(
    qtbot: QtBot, tmp_path: Path
) -> None:
    png = tmp_path / "plus.png"
    pixmap = QPixmap(16, 16)
    pixmap.fill(QColor("#2563eb"))
    assert pixmap.save(str(png))
    view = PagesMainView()
    button = _shown_button(qtbot, view)
    submit = view.router.inputs.submit

    submit.icon_only = True
    assert button.text() == "Submit"  # no icon yet: the text shows
    submit.icon = str(png)
    assert (button.text(), button.toolTip(), button.accessibleName()) == ("", "Submit", "Submit")
    submit.tooltip = "Send the form"
    assert button.toolTip() == "Send the form"

    submit.tooltip = ""
    submit.icon = str(tmp_path / "missing.svg")  # no image to show alone
    assert (button.text(), button.toolTip()) == ("Submit", "")


@define_view
class _NoteView(ExpanderView):
    text: LabelView = child(LabelView, text="Round edges cost more")


@define_view
class _StepView(TabPage):
    text: LabelView = child(LabelView, text="A step")


@define_view
class _StepsView(TabView):
    first: _StepView = child(_StepView, title="First")
    second: _StepView = child(_StepView, title="Second")


@define_view
class _ChoicesMainView(MainView):
    box: CheckBoxView = child(CheckBoxView, text="Insulated")
    level: SliderView = child(SliderView)
    edge: RadioGroupView[int] = child(RadioGroupView[int], values={"Sharp": 0, "Round": 1})
    size: ComboBoxView[int] = child(ComboBoxView[int], values={"Small": 0, "Large": 1})
    note: _NoteView = child(_NoteView, title="Edges")
    steps: _StepsView = child(_StepsView)


@pytest.mark.parametrize("name", ["box", "level", "edge", "size", "note", "steps"])
def test_a_callback_that_raises_keeps_the_next_ones_from_hearing_of_the_change(
    qtbot: QtBot, name: str
) -> None:
    def fail(_value: object) -> None:
        msg = "the app's"
        raise RuntimeError(msg)

    view = _ChoicesMainView()
    signals = {
        "box": view.box.toggled,
        "note": view.note.toggled,
        "steps": view.steps.current_changed,
    }
    signal = signals.get(name) or getattr(view, name).value_changed
    heard: list[object] = []
    signal.connect(fail)
    signal.connect(heard.append)
    view.render(RendererType.QT)
    widget = _widget(getattr(view, name))

    with qtbot.capture_exceptions() as errors:
        if isinstance(widget, QCheckBox):
            widget.click()
        elif isinstance(widget, QSlider):
            widget.setValue(widget.maximum())
        elif isinstance(widget, QComboBox):
            widget.setCurrentIndex(1)
        elif isinstance(widget, QExpander):
            widget.header.click()
        elif isinstance(widget, QTabWidget):
            widget.tabBar().setCurrentIndex(1)
        else:
            widget.findChildren(QRadioButton)[1].click()

    assert [str(error[1]) for error in errors] == ["the app's"]
    assert heard == []
