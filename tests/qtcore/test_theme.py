"""Tests of the app's `Theme` on Qt: Fusion, the palette of the color scheme, the font, shapes."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from typing import TYPE_CHECKING, Optional, cast

import pytest
from qtpy.QtCore import QPoint, QRect, Qt
from qtpy.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QFontInfo,
    QImage,
    QPainter,
    QPalette,
    QTextCharFormat,
)
from qtpy.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QGroupBox,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QScrollBar,
    QSlider,
    QStyle,
    QStyleOptionButton,
    QStyleOptionComboBox,
    QStyleOptionGroupBox,
    QStyleOptionSlider,
    QTableWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from composeui.core.registry import RendererType
from composeui.core.theme import MIN_CONTRAST, Palette, Theme, contrast, hex_color
from composeui.core.view import (
    ButtonVariant,
    ButtonView,
    CheckBoxView,
    ColorScheme,
    ComboBoxView,
    InputView,
    LabelView,
    LogType,
    MainView,
    ProgressBarView,
    RadioGroupView,
    SliderView,
    SwitchView,
    TextRole,
    child,
    define_view,
)
from composeui.qtcore.qtrenderer import QtWidgetRenderer
from composeui.qtcore.theme import _STATE_DISTANCE
from composeui.qtcore.widgets.qconsole import QConsoleBox
from composeui.qtcore.widgets.qvaluecombobox import QValueComboBox
from examples.pipeform import PipeMainView
from tests.choices import GroupMainView
from tests.console import RunMainView
from tests.qtcore.support import _field_widget, _widget
from tests.themes import ThemeMenuMainView

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from pytestqt.qtbot import QtBot

    from composeui.qtcore.theme import AppTheme

_THEME = Theme(
    light=Palette(base_200="#eef2ff", primary="#4338ca", error="#b91c1c"),
    dark=Palette(base_200="#1f2937", primary="#a5b4fc", error="#fca5a5"),
    font='"Inter", sans-serif',
)


def test_a_theme_draws_the_app_in_fusion_with_its_colors_and_font(
    themed: Callable[[Theme], AppTheme],
) -> None:
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    app.setStyle("Windows")  # as a native style, which leaves out some of the palette

    themed(_THEME)

    # the system's scheme is unknown offscreen: the light palette
    assert app.style().name() == "fusion"
    palette = app.palette()
    assert palette.color(QPalette.ColorRole.Window) == QColor("#eef2ff")
    assert palette.color(QPalette.ColorRole.Highlight) == QColor("#4338ca")
    # CSS's generic name names no font of the system
    assert app.font().families() == ["Inter"]
    # no corner or border set: Fusion draws the widgets alone
    assert app.styleSheet() == ""


def test_a_theme_of_a_generic_font_leaves_the_app_s_font(
    themed: Callable[[Theme], AppTheme],
) -> None:
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    families = app.font().families()

    themed(Theme(font="sans-serif"))

    assert app.font().families() == families


def test_a_theme_without_a_font_draws_the_app_in_composeui_s_and_its_weights(
    themed: Callable[[Theme], AppTheme],
) -> None:
    app = QApplication.instance()
    assert isinstance(app, QApplication)

    themed(Theme())

    assert app.font().families() == ["Hanken Grotesk"]
    # a file per weight: Qt would make up a bold of one variable file, and no other weight
    assert set(QFontDatabase.styles("Hanken Grotesk")) >= {"Regular", "Medium", "SemiBold", "Bold"}
    bold = QFont(app.font())
    bold.setWeight(QFont.Weight.DemiBold)
    assert QFontInfo(bold).styleName() == "SemiBold"


def test_the_palette_follows_the_system_s_color_scheme(
    themed: Callable[[Theme], AppTheme],
) -> None:
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    themed(_THEME)
    hints = app.styleHints()

    # as the system reports a change: offscreen, Qt has no scheme to change
    hints.colorSchemeChanged.emit(Qt.ColorScheme.Dark)
    assert app.palette().color(QPalette.ColorRole.Window) == QColor("#1f2937")
    hints.colorSchemeChanged.emit(Qt.ColorScheme.Light)
    assert app.palette().color(QPalette.ColorRole.Window) == QColor("#eef2ff")


def test_the_theme_menu_s_scheme_stays_whatever_the_system_s_until_the_user_picks_system(
    qtbot: QtBot, themed: Callable[[Theme], AppTheme]
) -> None:
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    themed(_THEME)
    view = ThemeMenuMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    assert isinstance(window, QMainWindow)
    (menu,) = [action.menu() for action in window.menuBar().actions() if action.text() == "Theme"]
    assert isinstance(menu, QMenu)
    light, dark, system = menu.actions()
    hints = app.styleHints()

    def window_color() -> str:
        return app.palette().color(QPalette.ColorRole.Window).name()

    def checked() -> list[bool]:
        return [action.isChecked() for action in (light, dark, system)]

    assert [action.text() for action in (light, dark, system)] == ["Light", "Dark", "System"]
    assert checked() == [False, False, True]

    dark.trigger()
    assert (window_color(), checked()) == ("#1f2937", [False, True, False])
    # as the system reports a change: offscreen, Qt has no scheme to change
    hints.colorSchemeChanged.emit(Qt.ColorScheme.Light)
    assert window_color() == "#1f2937"
    dark.trigger()  # the checked one again: Qt unchecks it, the menu checks it back
    assert (window_color(), checked()) == ("#1f2937", [False, True, False])

    system.trigger()  # the system's scheme now: unknown offscreen, so light
    assert (window_color(), checked()) == ("#eef2ff", [False, False, True])
    hints.colorSchemeChanged.emit(Qt.ColorScheme.Dark)
    assert window_color() == "#1f2937"

    view.theme_menu.scheme = ColorScheme.LIGHT
    assert (window_color(), checked()) == ("#eef2ff", [True, False, False])


def test_without_a_theme_the_theme_menu_leaves_qt_s_own_palette(qtbot: QtBot) -> None:
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    palette = QPalette(app.palette())
    view = ThemeMenuMainView()
    view.render(RendererType.QT)
    qtbot.addWidget(_widget(view))

    view.theme_menu.dark.triggered.emit()

    # Qt's own widgets take the scheme where the platform lets them: not offscreen
    assert app.palette() == palette
    assert view.theme_menu.scheme is ColorScheme.DARK


def test_a_console_s_marked_line_takes_the_theme_s_color_of_its_level_and_follows_it(
    qtbot: QtBot, themed: Callable[[Theme], AppTheme]
) -> None:
    themed(_THEME)
    view = RunMainView()
    view.render(RendererType.QT)
    qtbot.addWidget(_widget(view))
    box = _widget(view.output)
    assert isinstance(box, QConsoleBox)
    console = box.text
    view.run.clicked.emit()

    def marks() -> list[str]:
        # PySide's stubs type the field as `...`
        return [
            cast("QTextCharFormat", selection.format).background().color().name()
            for selection in console.extraSelections()
        ]

    view.output.show_line(5, LogType.ERROR)
    assert marks() == ["#b91c1c"]
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    app.styleHints().colorSchemeChanged.emit(Qt.ColorScheme.Dark)
    qtbot.waitUntil(lambda: marks() == ["#fca5a5"])  # Qt posts the palette's change


def test_an_invalid_field_a_danger_button_and_an_error_label_take_the_theme_s_error(
    qtbot: QtBot, themed: Callable[[Theme], AppTheme]
) -> None:
    themed(_THEME)
    view = PipeMainView()
    view.render(RendererType.QT)
    radius = _field_widget(view.pages.inputs.pipe_form.main_pipe.radius)
    assert isinstance(radius, QLineEdit)
    button_view = ButtonView(text="Delete", variant=ButtonVariant.DANGER)
    label_view = LabelView(text="Failed", role=TextRole.ERROR)
    widgets = []
    for each in (button_view, label_view):
        each.render(RendererType.QT)
        assert isinstance(each.renderer, QtWidgetRenderer)
        widgets.append(each.renderer.qt_object)
    button, label = widgets
    assert isinstance(button, QPushButton)
    assert isinstance(label, QLabel)
    qtbot.addWidget(button)
    qtbot.addWidget(label)

    radius.show()
    radius.setFocus()
    radius.selectAll()
    qtbot.keyClicks(radius, "300")
    qtbot.keyClick(radius, Qt.Key.Key_Return)

    assert "#b91c1c" in radius.styleSheet()
    assert "#b91c1c" in button.styleSheet()
    assert "#b91c1c" in label.styleSheet()

    app = QApplication.instance()
    assert isinstance(app, QApplication)
    app.styleHints().colorSchemeChanged.emit(Qt.ColorScheme.Dark)
    assert "#fca5a5" in radius.styleSheet()
    assert "#fca5a5" in button.styleSheet()
    label.ensurePolished()
    assert label.palette().color(QPalette.ColorRole.WindowText) == QColor("#fca5a5")

    label_view.role = TextRole.BODY
    app.styleHints().colorSchemeChanged.emit(Qt.ColorScheme.Light)
    assert label.styleSheet() == ""


@pytest.mark.parametrize(
    ("color", "text"),
    [
        ("#ffffff", "#000000"),
        # just readable, but no longer once Qt rounds the two colors to #rrggbb
        ("oklch(53.37% 0.2 140)", "oklch(98% 0.01 250)"),
    ],
)
def test_error_text_has_contrast_on_its_background(
    qtbot: QtBot, themed: Callable[[Theme], AppTheme], color: str, text: str
) -> None:
    themed(Theme(light=Palette(error=color, error_content=text)))
    button_view = ButtonView(text="Delete", variant=ButtonVariant.DANGER)
    label_view = LabelView(text="Failed", role=TextRole.ERROR)
    for view in (button_view, label_view):
        view.render(RendererType.QT)
        assert isinstance(view.renderer, QtWidgetRenderer)
        widget = view.renderer.qt_object
        assert isinstance(widget, (QPushButton, QLabel))
        qtbot.addWidget(widget)
        widget.ensurePolished()
        palette = widget.palette()
        if isinstance(widget, QPushButton):
            shown = palette.color(QPalette.ColorRole.ButtonText).name()
            background = palette.color(QPalette.ColorRole.Button).name()
            assert contrast(shown, background) >= MIN_CONTRAST
            assert background == hex_color(color)
        else:
            shown = palette.color(QPalette.ColorRole.WindowText).name()
            background = palette.color(QPalette.ColorRole.Window).name()
            assert contrast(shown, background) >= MIN_CONTRAST


_SHAPED = Theme(
    # marks of colors that nothing else around them has
    light=Palette(base_content="#111827", primary="#4338ca", primary_content="#fde047"),
    dark=Palette(base_content="#f3f4f6", primary="#a5b4fc", primary_content="#7f1d1d"),
    radius_field="0.5rem",
)


def _pipe_widgets(qtbot: QtBot) -> tuple[QLineEdit, QComboBox, QCheckBox, QGroupBox]:
    """Show the pipe's form, and get its name field, material, insulation and main pipe."""
    view = PipeMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.show()
    form = view.pages.inputs.pipe_form
    widgets = (
        _field_widget(form.name),
        _field_widget(form.material),
        _field_widget(form.insulated),
        _widget(form.main_pipe),
    )
    name, material, insulated, main_pipe = widgets
    assert isinstance(name, QLineEdit)
    assert isinstance(material, QComboBox)
    assert isinstance(insulated, QCheckBox)
    assert isinstance(main_pipe, QGroupBox)
    return name, material, insulated, main_pipe


def _indicator(checkbox: QCheckBox) -> QRect:
    option = QStyleOptionButton()
    checkbox.initStyleOption(option)
    return checkbox.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, option, checkbox)


def _radio_indicator(radio: QRadioButton) -> QRect:
    option = QStyleOptionButton()
    radio.initStyleOption(option)
    return radio.style().subElementRect(QStyle.SubElement.SE_RadioButtonIndicator, option, radio)


def _frame(group: QGroupBox) -> QRect:
    option = QStyleOptionGroupBox()
    group.initStyleOption(option)
    return group.style().subControlRect(
        QStyle.ComplexControl.CC_GroupBox, option, QStyle.SubControl.SC_GroupBoxFrame, group
    )


def _arrow(combo: QComboBox) -> QRect:
    option = QStyleOptionComboBox()
    combo.initStyleOption(option)
    return combo.style().subControlRect(
        QStyle.ComplexControl.CC_ComboBox, option, QStyle.SubControl.SC_ComboBoxArrow, combo
    )


def _image(widget: QWidget, rect: Optional[QRect] = None) -> QImage:
    """Draw `rect` of the widget, or all of it, a pixel per pixel of the widget.

    A grab draws as many pixels as the screen has, twice as many on a screen at 200%.
    """
    area = widget.rect() if rect is None else rect
    image = QImage(area.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    widget.render(image, QPoint(), area)
    return image


def _is_square(widget: QWidget, rect: QRect) -> bool:
    """Tell whether the border of `rect` reaches its top left corner."""
    image = _image(widget)
    edge = image.pixelColor(rect.center().x(), rect.top())
    return image.pixelColor(rect.topLeft()) == edge


def _inked(widget: QWidget, rect: QRect, color: str) -> int:
    """Count the pixels of `rect` drawn in `color`, or nearly, as an edge smooths them."""
    image = _image(widget, rect)
    ink = QColor(color)
    return sum(
        max(
            abs(pixel.red() - ink.red()),
            abs(pixel.green() - ink.green()),
            abs(pixel.blue() - ink.blue()),
        )
        < 48
        for pixel in (
            image.pixelColor(x, y) for x in range(image.width()) for y in range(image.height())
        )
    )


@pytest.mark.parametrize(
    ("length", "is_square"),
    [("0", True), ("4px", False), ("0.5rem", False), ("0.5em", False)],
)
def test_a_theme_s_corners_shape_the_fields_groups_and_checkboxes(
    qtbot: QtBot, themed: Callable[[Theme], AppTheme], length: str, *, is_square: bool
) -> None:
    themed(Theme(radius_field=length, radius_box=length, radius_selector=length))
    name, _material, insulated, main_pipe = _pipe_widgets(qtbot)

    assert _is_square(name, name.rect()) is is_square
    assert _is_square(main_pipe, _frame(main_pipe)) is is_square
    assert _is_square(insulated, _indicator(insulated)) is is_square


def test_a_shaped_theme_draws_its_arrows_and_marks_and_follows_the_color_scheme(
    qtbot: QtBot,
    themed: Callable[[Theme], AppTheme],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Qt rejects the whole stylesheet if an unquoted image path contains "#!".
    folder = tmp_path / "#!sandbox"
    folder.mkdir()
    monkeypatch.setattr("composeui.qtcore.theme.scratch_directory", lambda: folder)
    themed(_SHAPED)
    name, material, insulated, _main_pipe = _pipe_widgets(qtbot)
    insulated.setChecked(True)
    border = _image(name).pixelColor(name.rect().center().x(), 0)

    # a stylesheet that draws a border draws no arrow or check mark of Qt's
    assert _inked(material, _arrow(material), "#111827") > 0
    assert _inked(insulated, _indicator(insulated), "#fde047") > 0

    app = QApplication.instance()
    assert isinstance(app, QApplication)
    app.styleHints().colorSchemeChanged.emit(Qt.ColorScheme.Dark)
    assert _inked(material, _arrow(material), "#f3f4f6") > 0
    assert _inked(insulated, _indicator(insulated), "#7f1d1d") > 0
    assert _image(name).pixelColor(name.rect().center().x(), 0) != border


_THEMED_APP = textwrap.dedent(
    """
    from qtpy.QtCore import QTimer
    from qtpy.QtGui import QPalette
    from qtpy.QtWidgets import QApplication

    from composeui.core.theme import Palette, Theme
    from composeui.core.view import MainView
    from composeui.qtcore.qtapplication import QtApplication


    def report():
        app = QApplication.instance()
        window = app.palette().color(QPalette.ColorRole.Window).name()
        print(app.style().name(), window)
        app.quit()


    class ThemedApplication(QtApplication):
        def render(self, backend):
            super().render(backend)
            QTimer.singleShot(0, report)  # once the window shows


    theme = Theme(light=Palette(base_200="#eef2ff"))
    ThemedApplication(build_main_view=MainView, theme=theme).run()
    """
)


def test_an_app_given_a_theme_shows_its_window_in_it(tmp_path: Path) -> None:
    script = tmp_path / "app.py"
    script.write_text(_THEMED_APP)
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_STYLE_OVERRIDE": "Windows"}

    shown = subprocess.run(  # noqa: S603 (a command the test builds, no user input)
        [sys.executable, str(script)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    ).stdout

    # in Fusion, not in the style the environment asks for
    assert shown.split() == ["fusion", "#eef2ff"]


@define_view
class OutlinesMainView(MainView):
    """A widget of each kind that Fusion draws on the window, each told apart by its outline."""

    app_title = "Outlines"
    has_file_menu = False

    name: InputView = child(InputView, text="Junction A")
    material: ComboBoxView[str] = child(
        ComboBoxView, values={"Copper": "copper", "Steel": "steel"}, value="copper"
    )
    insulated: CheckBoxView = child(CheckBoxView, text="Insulated pipe")
    edge: RadioGroupView[str] = child(
        RadioGroupView, values={"Normal": "normal", "Fillet": "fillet"}, value="fillet"
    )
    radius: SliderView = child(SliderView)
    #: empty: nothing on the window but its outline
    progress: ProgressBarView = child(ProgressBarView)
    #: off: its track on the window
    lit: SwitchView = child(SwitchView, text="Lit")
    apply: ButtonView = child(ButtonView, text="Apply")


#: how far, at the least, a widget's outline or fill is from the window, in a channel out of 255
_SHOWN_DISTANCE = 24
#: how much of a widget's edge stands out from the window, at the least: an outline or a fill,
#: not a few pixels of its anti-aliasing
_SHOWN_SHARE = 0.4


def _distance(color: QColor, other: QColor) -> int:
    return max(
        abs(color.red() - other.red()),
        abs(color.green() - other.green()),
        abs(color.blue() - other.blue()),
    )


def _shown_share(widget: QWidget, rect: QRect, window: QColor) -> float:
    """Get the share of a ring of `rect` that stands out from `window`, in its best ring.

    The rings go 5 pixels in, a pixel each: an outline or a fill fills one, the few pixels of
    an anti-aliased edge none.
    """
    image = _image(widget)
    # within the widget: a switch's track, as tall as a line of text, can be taller than it
    rect = rect.intersected(widget.rect())

    def is_shown(point: QPoint) -> bool:
        return _distance(image.pixelColor(point), window) >= _SHOWN_DISTANCE

    def share(ring: QRect) -> float:
        left, top, right, bottom = ring.left(), ring.top(), ring.right(), ring.bottom()
        points = [
            *(QPoint(x, y) for x in range(left, right + 1) for y in (top, bottom)),
            *(QPoint(x, y) for x in (left, right) for y in range(top + 1, bottom)),
        ]
        return sum(map(is_shown, points)) / len(points)

    return max(share(rect.adjusted(depth, depth, -depth, -depth)) for depth in range(5))


def _groove(slider: QSlider) -> QRect:
    """Get the groove's empty part, right of the handle at the slider's start."""
    option = QStyleOptionSlider()
    slider.initStyleOption(option)
    groove = slider.style().subControlRect(
        QStyle.ComplexControl.CC_Slider, option, QStyle.SubControl.SC_SliderGroove, slider
    )
    return groove.adjusted(_handle(slider).width() + 2, 0, 0, 0)


def _scroll_handle(scroll_bar: QScrollBar) -> QRect:
    option = QStyleOptionSlider()
    scroll_bar.initStyleOption(option)
    return scroll_bar.style().subControlRect(
        QStyle.ComplexControl.CC_ScrollBar, option, QStyle.SubControl.SC_ScrollBarSlider, scroll_bar
    )


def _track(switch: QWidget) -> QRect:
    """Get a switch's track, as tall as a line of text and twice as wide."""
    height = switch.fontMetrics().height()
    return QRect(0, (switch.height() - height) // 2, 2 * height, height)


def _handle(slider: QSlider) -> QRect:
    option = QStyleOptionSlider()
    slider.initStyleOption(option)
    return slider.style().subControlRect(
        QStyle.ComplexControl.CC_Slider, option, QStyle.SubControl.SC_SliderHandle, slider
    )


@pytest.mark.parametrize(
    "theme",
    [
        Theme(),
        Theme(border="1px"),
        # a dark window that stays, its fields apart: Fusion's outlines still don't show on it
        Theme(dark=Palette(base_200="#1f2937"), border="1px"),
    ],
    ids=["plain", "shaped", "shaped-apart"],
)
@pytest.mark.parametrize("scheme", [Qt.ColorScheme.Light, Qt.ColorScheme.Dark])
def test_each_widget_on_the_window_stands_out_from_it_in_either_scheme(
    qtbot: QtBot, themed: Callable[[Theme], AppTheme], theme: Theme, scheme: Qt.ColorScheme
) -> None:
    # Fusion draws its outlines darker than the window, which shows on a light window only:
    # on a dark one, a field, a slider's groove or an empty progress bar stands out by its fill
    # alone, and a switch's track by the palette's mid color.
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    themed(theme)
    app.styleHints().colorSchemeChanged.emit(scheme)
    view = OutlinesMainView()
    view.render(RendererType.QT)
    window = _widget(view)
    qtbot.addWidget(window)
    window.resize(400, 400)
    window.show()
    # without the focus's highlight, which would set the field apart on any window
    window.setFocus()
    color = app.palette().color(QPalette.ColorRole.Window)
    name, material, apply = _widget(view.name), _widget(view.material), _widget(view.apply)
    insulated = _widget(view.insulated)
    assert isinstance(insulated, QCheckBox)
    radio = _widget(view.edge).findChildren(QRadioButton)[0]
    slider = _widget(view.radius)
    assert isinstance(slider, QSlider)
    progress = _widget(view.progress)
    assert isinstance(progress, QProgressBar)
    tabs, table, scroll_bar = (
        QTabWidget(),
        QTableWidget(3, 2),
        QScrollBar(Qt.Orientation.Horizontal),
    )
    tabs.addTab(QLabel("Pipes"), "Pipes")
    tabs.addTab(QLabel("Junctions"), "Junctions")
    # Qt's own, in a window of theirs: the views would need their data
    others = QWidget()
    qtbot.addWidget(others)
    layout = QVBoxLayout(others)
    for each in (tabs, table, scroll_bar):
        layout.addWidget(each)
    others.resize(400, 300)
    others.show()

    shares = {
        "field": _shown_share(name, name.rect(), color),
        "drop-down list": _shown_share(material, material.rect(), color),
        "button": _shown_share(apply, apply.rect(), color),
        "checkbox": _shown_share(insulated, _indicator(insulated), color),
        "radio button": _shown_share(radio, _radio_indicator(radio), color),
        "slider's handle": _shown_share(slider, _handle(slider), color),
        "slider's groove": _shown_share(slider, _groove(slider), color),
        "switch": _shown_share(_widget(view.lit), _track(_widget(view.lit)), color),
        "progress bar": _shown_share(progress, progress.rect(), color),
        # Fusion draws a tab that isn't current 2 pixels lower, and its bottom line 1 higher
        "tab": _shown_share(tabs.tabBar(), tabs.tabBar().tabRect(1).adjusted(0, 2, 0, -1), color),
        "tab page": _shown_share(
            tabs, tabs.rect().adjusted(0, tabs.tabBar().height(), 0, 0), color
        ),
        "table": _shown_share(table, table.rect(), color),
        # its handle: Fusion of Qt 6.10 draws no groove, on any window
        "scroll bar": _shown_share(scroll_bar, _scroll_handle(scroll_bar), color),
    }

    assert {part: share for part, share in shares.items() if share < _SHOWN_SHARE} == {}
    # the dashes of a drop area's border and a table's chips, too thin for a share
    mid = app.palette().color(QPalette.ColorRole.Mid)
    assert _distance(mid, color) >= _SHOWN_DISTANCE


def _dark_window(themed: Callable[[Theme], AppTheme], palette: Palette) -> AppTheme:
    """Show the app in the dark scheme of a theme whose dark palette is `palette`."""
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    theme = themed(Theme(dark=palette))
    app.styleHints().colorSchemeChanged.emit(Qt.ColorScheme.Dark)
    assert app.palette().color(QPalette.ColorRole.Window).name() == theme.window
    return theme


def test_a_dark_window_stops_nearing_the_text_where_the_text_would_no_longer_read(
    themed: Callable[[Theme], AppTheme],
) -> None:
    # #282828 would set the fields apart, but the text would read on it at 3.7:1 only
    palette = Palette(
        base_100="#000000", base_200="#101010", base_300="#101010", base_content="#808080"
    )

    theme = _dark_window(themed, palette)

    assert theme.window == "#171717"
    assert contrast("#808080", theme.window) >= MIN_CONTRAST


def test_a_dark_window_on_the_fields_color_moves_from_it(
    themed: Callable[[Theme], AppTheme],
) -> None:
    theme = _dark_window(themed, Palette(base_100="#121212", base_200="#121212"))

    assert theme.window != "#121212"
    assert contrast(theme.colors["base_content"], theme.window) >= MIN_CONTRAST


def test_a_dark_window_stops_nearing_the_text_where_a_text_color_would_no_longer_read(
    themed: Callable[[Theme], AppTheme],
) -> None:
    # #364051 would set the fields apart, but the error and the links' colors wouldn't read on
    # it, as they do on base_200
    palette = Palette(
        base_100="#0f172a", base_200="#1e293b", base_300="#334155", base_content="#e2e8f0"
    )

    theme = _dark_window(themed, palette)

    assert theme.window not in {"#1e293b", "#364051"}
    assert theme.text_colors["error"] == theme.colors["error"]
    assert {
        name: contrast(theme.colors[name], theme.window) >= MIN_CONTRAST
        for name in ("error", "warning", "success", "primary", "secondary")
    } == dict.fromkeys(("error", "warning", "success", "primary", "secondary"), True)


def test_a_shaped_theme_draws_buttons_and_disabled_fields_on_the_window(
    qtbot: QtBot, themed: Callable[[Theme], AppTheme]
) -> None:
    # on the window that moved, not on base_200, which the window left
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    theme = themed(Theme(border="1px"))
    app.styleHints().colorSchemeChanged.emit(Qt.ColorScheme.Dark)
    button, field = QPushButton(), QLineEdit()
    field.setEnabled(False)
    for widget in (button, field):
        qtbot.addWidget(widget)
        widget.resize(80, 30)

    def inside(widget: QWidget) -> str:
        return _image(widget).pixelColor(QPoint(6, 15)).name()

    assert theme.window == "#262827"
    assert (inside(button), inside(field)) == (theme.window, theme.window)


@pytest.mark.parametrize(
    ("palette", "scheme"),
    [
        (Palette(), Qt.ColorScheme.Light),
        (Palette(), Qt.ColorScheme.Dark),
        (
            Palette(
                base_100="#0f172a", base_200="#1e293b", base_300="#334155", base_content="#e2e8f0"
            ),
            Qt.ColorScheme.Dark,
        ),
        (
            Palette(
                base_100="#1d232a", base_200="#191e24", base_300="#15191e", base_content="#a6adbb"
            ),
            Qt.ColorScheme.Dark,
        ),
    ],
    ids=["light", "dark", "slate", "base-300-darker"],
)
def test_a_shaped_theme_s_hovered_and_pressed_buttons_stand_out_from_the_window_and_each_other(
    qtbot: QtBot, themed: Callable[[Theme], AppTheme], palette: Palette, scheme: Qt.ColorScheme
) -> None:
    # the dark window moved toward base_300, the hover's color in light mode: the default's to
    # 1 under the distance that shows, the slate's past it; a base_300 darker than base_200 is
    # as near; a pressed button's fixed shade was as near the hover's
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    theme = themed(Theme(light=palette, dark=palette, border="1px"))
    app.styleHints().colorSchemeChanged.emit(scheme)
    button, pressed = QPushButton(), QPushButton()
    pressed.setDown(True)
    for widget in (button, pressed):
        qtbot.addWidget(widget)
        widget.resize(80, 30)
    # drawn as hovered: a mouse moved by a test reaches a button on Windows' offscreen
    # platform, not on Linux's; polished first, as Qt 6.10 applies no stylesheet before
    button.ensurePolished()
    option = QStyleOptionButton()
    button.initStyleOption(option)
    # PySide's stub types the field in a comment, which Pyrefly doesn't read
    option.state |= QStyle.StateFlag.State_MouseOver  # pyrefly: ignore[unsupported-operation]
    image = QImage(button.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    button.style().drawControl(QStyle.ControlElement.CE_PushButton, option, painter, button)
    painter.end()
    hover = image.pixelColor(QPoint(6, 15))
    down = _image(pressed).pixelColor(QPoint(6, 15))
    window = QColor(theme.window)

    assert _distance(hover, window) >= _SHOWN_DISTANCE
    assert _distance(down, window) >= _SHOWN_DISTANCE
    assert _distance(down, hover) >= _STATE_DISTANCE


def test_a_dark_window_stays_on_base_200_where_the_fields_are_nearer_the_text(
    themed: Callable[[Theme], AppTheme],
) -> None:
    # nearing the text, the window would pass the fields' color
    theme = _dark_window(themed, Palette(base_100="#262626", base_200="#101010"))

    assert theme.window == "#101010"


def test_a_combobox_s_search_pop_up_has_a_border_in_the_mid_color_on_a_dark_window(
    qtbot: QtBot, themed: Callable[[Theme], AppTheme]
) -> None:
    # the pop-up has the window's color and covers the window: Fusion's frame, darker than
    # the window, doesn't show on a dark one
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    themed(Theme())
    app.styleHints().colorSchemeChanged.emit(Qt.ColorScheme.Dark)
    view = GroupMainView()
    view.render(RendererType.QT)
    qtbot.addWidget(_widget(view))
    field = _field_widget(view.form.group)
    assert isinstance(field, QValueComboBox)
    popup = field.search_popup
    assert popup is not None
    popup.resize(200, 120)

    image = _image(popup)

    mid = app.palette().color(QPalette.ColorRole.Mid)
    assert {
        image.pixelColor(point).name() for point in (QPoint(0, 60), QPoint(199, 60), QPoint(100, 0))
    } == {mid.name()}
    assert _distance(mid, app.palette().color(QPalette.ColorRole.Window)) >= _SHOWN_DISTANCE


def test_a_dark_window_s_mid_color_stands_out_from_it_with_a_dim_text(
    themed: Callable[[Theme], AppTheme],
) -> None:
    # base_300 is near the window, and the text's color at a fifth over it is too: the mid
    # color takes more of the text's
    palette = Palette(base_200="#0a0a0a", base_300="#2a2a2a", base_content="#9a9a9a")

    theme = _dark_window(themed, palette)

    app = QApplication.instance()
    assert isinstance(app, QApplication)
    mid = app.palette().color(QPalette.ColorRole.Mid)
    window = QColor(theme.window)
    assert _distance(QColor("#2a2a2a"), window) < _SHOWN_DISTANCE
    assert _distance(mid, window) >= _SHOWN_DISTANCE
