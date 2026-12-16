"""The app's `Theme` on Qt: Fusion, a palette of the system's color scheme, the font and shapes."""

from __future__ import annotations

from itertools import takewhile
from pathlib import Path
from typing import TYPE_CHECKING, Optional, cast

from qtpy.QtCore import QObject, Qt, Signal, Slot
from qtpy.QtGui import QColor, QFont, QFontDatabase, QFontInfo, QGuiApplication, QPalette
from typing_extensions import assert_never

from composeui.core._files import scratch_directory
from composeui.core.theme import (
    DEFAULT_FONT,
    MIN_CONTRAST,
    colors_of,
    contrast,
    font_families,
    hex_color,
    shapes_of,
)
from composeui.core.view import ColorScheme
from composeui.qtcore.style import AppStylesheet, OwnRules

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from qtpy.QtWidgets import QApplication, QWidget

    from composeui.core.theme import Theme

#: ComposeUI's font, a file per weight: Qt takes a single weight of a variable font, and
#: makes its bold up
_FONT_FOLDER = Path(__file__).parents[1] / "fonts"
#: how much of the text's color a placeholder or a disabled text keeps
_FAINT_ALPHA = 0.6
_DISABLED_ALPHA = 0.4
#: how much darker Fusion draws its outlines than the window, in percent (`QColor.darker`)
_FUSION_OUTLINE = 140
#: how far an outline or a fill must be from the window to show, in a channel out of 255
_SHOWN_DISTANCE = 24
#: how far the window is from the fields, at the least, where Fusion's outlines don't show
_FILL_DISTANCE = 40
#: how far a pressed button's color is from the color it has under the mouse, at the least
_STATE_DISTANCE = 12


class AppTheme(QObject):
    """The theme of the app, a child of it: its palette follows the system's color scheme.

    Until the user chooses Light or Dark (`choose`). The app's own `stylesheet` comes after
    the theme's, and is set again with it.
    """

    changed = Signal()

    def __init__(self, app: QApplication, theme: Theme, stylesheet: str = "") -> None:
        super().__init__(app)
        self._app = app
        self._theme = theme
        self._stylesheet = stylesheet
        #: each color of the palette in use, as ``#rrggbb``
        self.colors: dict[str, str] = {}
        self.text_colors: dict[str, str] = {}
        #: the window's color: base_200, unless Fusion's outlines wouldn't show on it
        self.window = ""
        self.fill_styles: dict[str, str] = {}
        self._choice = ColorScheme.SYSTEM
        #: whether the palette shown is the dark one; None before the first
        self._is_dark: Optional[bool] = None
        self.rules = OwnRules()
        # the native styles of Windows and macOS draw some widgets without the palette
        app.setStyle("Fusion")
        if theme.font is None:
            _load_default_font()
        families = font_families(DEFAULT_FONT if theme.font is None else theme.font)
        if families:
            font = app.font()
            font.setFamilies(families)
            app.setFont(font)
        shapes = shapes_of(theme)
        #: the corners and borders in pixels, if the theme sets any: none keeps Fusion's
        self._shapes = _pixels_of(shapes, _font_pixels(app.font())) if shapes else {}
        hints = app.styleHints()
        hints.colorSchemeChanged.connect(self.show_scheme)
        self.show_scheme(hints.colorScheme())

    def choose(self, choice: ColorScheme) -> None:
        """Show the light or the dark palette whatever the system's scheme, or follow it."""
        self._choice = choice
        self.show_scheme(self._app.styleHints().colorScheme())

    @Slot(Qt.ColorScheme)
    def show_scheme(self, scheme: Qt.ColorScheme) -> None:
        """Take the palette of `scheme`, the system's: the dark one, else the light one.

        Unless the user chose Light or Dark, which stays.
        """
        choice = self._choice
        if choice is ColorScheme.SYSTEM:
            is_dark = scheme is Qt.ColorScheme.Dark
        elif choice is ColorScheme.LIGHT:
            is_dark = False
        elif choice is ColorScheme.DARK:
            is_dark = True
        else:
            assert_never(choice)
        if is_dark is self._is_dark:
            return  # e.g. the system's change under a chosen scheme
        self._is_dark = is_dark
        colors = colors_of(self._theme, dark=is_dark)
        self.colors = {name: hex_color(color) for name, color in colors.items()}
        self.window = _window(self.colors)
        self.text_colors = {
            name: _readable_text(self.colors, name) for name in ("error", "warning", "success")
        }
        self.fill_styles = {name: _fill_style(self.colors, name) for name in ("error", "success")}
        self._app.setPalette(_palette(self.colors, self.window))
        self.set_stylesheet()
        self.changed.emit()

    @property
    def has_stylesheet(self) -> bool:
        """Tell whether the app has a stylesheet: the theme's shapes, or its own."""
        return bool(self._shapes or self._stylesheet)

    def set_stylesheet(self) -> None:
        """Set the theme's rules, then ComposeUI's, then the app's stylesheet, which wins."""
        if self.has_stylesheet:
            rules = self.rules.made()
            shapes = ""
            if self._shapes:
                shapes = _shape_style(
                    self._shapes, self.colors, self.window, _write_images(self.colors)
                )
            # Qt reads a `palette(...)` color of the app's stylesheet once: set it again
            self._app.setStyleSheet(shapes + rules + self._stylesheet)


#: the theme of the running app, if it has one
_current: Optional[AppTheme] = None


def _load_default_font() -> None:
    """Give the app ComposeUI's font, once."""
    if font_families(DEFAULT_FONT)[0] in QFontDatabase.families():
        return
    for path in sorted(_FONT_FOLDER.glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(path))


def apply_theme(app: QApplication, theme: Theme, stylesheet: str = "") -> AppTheme:
    """Show the app in `theme`, then its own `stylesheet`, until the theme returned is deleted."""
    global _current  # noqa: PLW0603 (one app, one theme)
    app_theme = AppTheme(app, theme, stylesheet)
    _current = app_theme
    app_theme.destroyed.connect(_forget_theme)
    return app_theme


def choose_scheme(choice: ColorScheme) -> None:
    """Show the app in the light or the dark scheme, or the system's (`ColorScheme.SYSTEM`).

    Qt's own widgets take it where the platform lets the app choose, as on Windows and macOS;
    the theme's palette, if the app has a theme, everywhere.
    """
    hints = QGuiApplication.styleHints()
    if choice is ColorScheme.SYSTEM:
        hints.unsetColorScheme()
    elif choice is ColorScheme.LIGHT:
        hints.setColorScheme(Qt.ColorScheme.Light)
    elif choice is ColorScheme.DARK:
        hints.setColorScheme(Qt.ColorScheme.Dark)
    else:
        assert_never(choice)
    if _current is not None:
        _current.choose(choice)


def add_own_rules(app: QApplication, make: Callable[[], str]) -> bool:
    """Put the rules that `make` makes in the app's stylesheet, before the app's own, once.

    `make` runs again with each color scheme, in its palette and theme. Get False, and put
    nothing, when the app has no stylesheet: the caller sets the rules on its widget instead,
    as only that widget's children then take Qt's longer time to make a widget of a stylesheet.
    """
    owner: AppTheme | AppStylesheet | None = _current
    if owner is None:
        owner = app.findChild(AppStylesheet, options=Qt.FindChildOption.FindDirectChildrenOnly)
    if owner is None or not owner.has_stylesheet:
        return False
    if owner.rules.add(make):
        owner.set_stylesheet()
    return True


def _forget_theme() -> None:
    global _current  # noqa: PLW0603 (one app, one theme)
    _current = None


def theme_color(name: str, plain: str) -> str:
    """Get the theme's color `name`, such as ``"error"``, else `plain`, Qt's without a theme."""
    return plain if _current is None else _current.colors[name]


def theme_text_color(name: str, plain: str) -> str:
    """Get a role's text color on the base backgrounds, or its unthemed color."""
    return plain if _current is None else _current.text_colors[name]


def theme_fill(name: str) -> str:
    """Get stylesheet declarations for a role's background and its paired text color."""
    return "" if _current is None else _current.fill_styles[name]


def _fill_style(colors: dict[str, str], name: str) -> str:
    background = colors[name]
    return f"background-color: {background}; color: {_text_on(colors, name)};"


def _text_on(colors: dict[str, str], name: str) -> str:
    """Get the text color on the color `name`: its ``*_content``, if a reader can tell them."""
    background, text = colors[name], colors[f"{name}_content"]
    if contrast(background, text) < MIN_CONTRAST:
        # A default pair, or an oklch pair rounded to sRGB, may fall below the limit.
        text = max(("#000000", "#ffffff"), key=lambda color: contrast(background, color))
    return text


def _danger_style() -> str:
    declarations = theme_fill("error")
    return (
        f"QPushButton:enabled {{ {declarations} }}"
        if declarations
        else "QPushButton:enabled { color: red; }"
    )


def set_danger_style(widget: QWidget, *, is_danger: bool) -> None:
    """Show a danger button in the current theme's error colors."""
    set_theme_style(widget, _danger_style if is_danger else str)


def _readable_text(colors: dict[str, str], name: str) -> str:
    """Get a role's color for a text, if it reads on the window and the fields, else the text's.

    Not on base_300: Qt draws the borders with it, never under a text.
    """
    color = colors[name]
    return (
        color
        if all(
            contrast(color, colors[background]) >= MIN_CONTRAST
            for background in ("base_100", "base_200")
        )
        else colors["base_content"]
    )


def _distance(color: QColor, other: QColor) -> int:
    """Get how far two colors are, in the channel where they are farthest, out of 255."""
    return max(
        abs(color.red() - other.red()),
        abs(color.green() - other.green()),
        abs(color.blue() - other.blue()),
    )


def _shows_outlines(window: str) -> bool:
    """Tell whether Fusion's outlines, darker than the window, show on it."""
    color = QColor(window)
    return _distance(color, color.darker(_FUSION_OUTLINE)) >= _SHOWN_DISTANCE


def _window(colors: dict[str, str]) -> str:
    """Get the window's color: base_200, else nearer the text's until the fields stand out.

    Fusion draws its outlines darker than the window: on a window as dark as the default dark
    palette's, they don't show, and a field, a checkbox or a progress bar stands out by its
    fill alone, base_100, near black too. The window stops where the text, or a color of a
    text that reads on base_200, would no longer read on it, and stays base_200 where the
    fields are nearer the text: it would pass them.
    """
    fields, text = QColor(colors["base_100"]), QColor(colors["base_content"])
    if _shows_outlines(colors["base_200"]) or _distance(fields, text) < _distance(
        QColor(colors["base_200"]), text
    ):
        return colors["base_200"]
    texts = [
        colors[name]
        for name in ("base_content", "error", "warning", "success", "primary", "secondary")
        if contrast(colors[name], colors["base_200"]) >= MIN_CONTRAST
    ]
    nearer = (
        _mix(colors["base_content"], colors["base_200"], step / 100) for step in range(1, 101)
    )
    readable = [
        colors["base_200"],
        *takewhile(
            lambda color: all(contrast(each, color) >= MIN_CONTRAST for each in texts), nearer
        ),
    ]
    return next(
        (color for color in readable if _distance(QColor(color), fields) >= _FILL_DISTANCE),
        readable[-1],
    )


def _overs(colors: dict[str, str], window: str, alpha: float) -> Iterator[str]:
    """Get the text's color over the window, from `alpha` of it to all of it, fainter first."""
    alphas = (alpha + step / 100 for step in range(round(100 * (1 - alpha)) + 1))
    return (_mix(colors["base_content"], window, each) for each in alphas)


def _line(colors: dict[str, str], window: str, alpha: float) -> str:
    """Get a line on the window: the text's color over it, as faint as still stands out.

    The line takes at least `alpha` of the text's color.
    """
    return next(
        (
            line
            for line in _overs(colors, window, alpha)
            if _distance(QColor(line), QColor(window)) >= _SHOWN_DISTANCE
        ),
        colors["base_content"],
    )


def _pressed(colors: dict[str, str], window: str, hover: str) -> str:
    """Get a pressed button's color: the text's over the window, apart from it and `hover`."""
    return next(
        (
            pressed
            for pressed in _overs(colors, window, _PRESSED_ALPHA)
            if _distance(QColor(pressed), QColor(window)) >= _SHOWN_DISTANCE
            and _distance(QColor(pressed), QColor(hover)) >= _STATE_DISTANCE
        ),
        colors["base_content"],
    )


def _shade(colors: dict[str, str], window: str, alpha: float) -> str:
    """Get base_300 on the window, or a line from `alpha` where base_300 is too near it."""
    shade = colors["base_300"]
    if _distance(QColor(shade), QColor(window)) < _SHOWN_DISTANCE:
        return _line(colors, window, alpha)
    return shade


class _ThemeStyle(QObject):
    """Keep a widget's stylesheet in step with the theme for its lifetime."""

    def __init__(self, widget: QWidget, theme: AppTheme) -> None:
        super().__init__(widget)
        self.style: Callable[[], str] = str
        theme.changed.connect(self.refresh)

    @Slot()
    def refresh(self) -> None:
        widget = cast("QWidget", self.parent())
        widget.setStyleSheet(self.style())


def set_theme_style(widget: QWidget, style: Callable[[], str] = str) -> None:
    """Set a stylesheet that uses the current theme and update it when the theme changes."""
    if _current is None:
        widget.setStyleSheet(style())
        return
    binding = widget.findChild(_ThemeStyle, options=Qt.FindChildOption.FindDirectChildrenOnly)
    if binding is None:
        if style is str:
            widget.setStyleSheet("")
            return
        binding = _ThemeStyle(widget, _current)
    binding.style = style
    binding.refresh()


def _palette(colors: dict[str, str], window: str) -> QPalette:
    """Get Qt's palette of a theme's colors, its window in `window`."""

    def color(name: str, alpha: float = 1.0) -> QColor:
        value = QColor(colors[name])
        value.setAlphaF(alpha)
        return value

    role = QPalette.ColorRole
    # Qt makes the shades of the borders and the bevels from the button's and window's colors
    palette = QPalette(color("base_100"), QColor(window))
    for roles, name in (
        ((role.AlternateBase,), "base_200"),
        ((role.Base, role.Button, role.ToolTipBase, role.Light), "base_100"),
        ((role.WindowText, role.Text, role.ButtonText, role.ToolTipText), "base_content"),
        ((role.Highlight, role.Link, role.Accent), "primary"),
        ((role.HighlightedText,), "primary_content"),
        ((role.LinkVisited,), "secondary"),
    ):
        for each in roles:
            palette.setColor(each, color(name))
    # the switches' tracks, the drop areas' and the chips' borders, on the window: base_300,
    # unless it is too near the window to show
    palette.setColor(role.Mid, QColor(_shade(colors, window, _LINE_ALPHA)))
    palette.setColor(role.PlaceholderText, color("base_content", _FAINT_ALPHA))
    disabled = QPalette.ColorGroup.Disabled
    for each in (role.WindowText, role.Text, role.ButtonText):
        palette.setColor(disabled, each, color("base_content", _DISABLED_ALPHA))
    return palette


#: the size of a checkbox on the web, in pixels (1.5rem): a selector's corners are relative to it
_WEB_CHECKBOX = 24
#: the size of the web's rem, in pixels
_WEB_REM = 16
_DPI = 96
_POINTS_PER_INCH = 72
#: the size of a checkbox on Qt, in pixels; in a list or a table's row, smaller
_CHECKBOX = 16
_ITEM_CHECKBOX = 13
#: how much of the text's color a field's border takes
_LINE_ALPHA = 0.2
_PRESSED_ALPHA = 0.15

#: the stylesheet's images, as SVG of a color: Qt's stylesheet draws no arrow or check mark of
#: its own in a widget whose border it draws
_IMAGES = {
    "check": '<path d="M3.5 8.5l3 3 6-7"/>',
    "dash": '<path d="M4 8h8"/>',
    "down": '<path d="M4 6l4 4 4-4"/>',
    "up": '<path d="M4 10l4-4 4 4"/>',
}
_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" fill="none" stroke="{color}"'
    ' stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{path}</svg>'
)


def _font_pixels(font: QFont) -> float:
    """Get the size of `font` in pixels."""
    pixels = QFontInfo(font).pixelSize()
    # with no font file to measure, such as offscreen on Windows, Qt gives -1: take the size
    # that the font asks for, in points, at Qt's 96 dots per inch
    return pixels if pixels > 0 else font.pointSizeF() * _DPI / _POINTS_PER_INCH


def _pixels_of(shapes: dict[str, str], font_pixels: float) -> dict[str, int]:
    """Get the theme's lengths in pixels: a rem or an em is the app's font size."""
    pixels = {name: round(_pixels(value, font_pixels)) for name, value in shapes.items()}
    # a checkbox is smaller on Qt than on the web: its corners shrink with it
    selector = _pixels(shapes["radius_selector"], _WEB_REM) / _WEB_CHECKBOX * _CHECKBOX
    pixels["radius_selector"] = min(round(selector), _CHECKBOX // 2)
    return pixels


def _pixels(length: str, font_pixels: float) -> float:
    if length.endswith("px"):
        return float(length[:-2])
    if length.endswith(("rem", "em")):
        return float(length.rstrip("rem")) * font_pixels
    return 0.0  # "0", the one length without a unit


def _mix(color: str, background: str, alpha: float) -> str:
    """Get `color` at `alpha` over `background`, as ``#rrggbb``."""
    front, back = QColor(color), QColor(background)
    channels = (
        round(alpha * a + (1 - alpha) * b)
        for a, b in zip(
            (front.red(), front.green(), front.blue()), (back.red(), back.green(), back.blue())
        )
    )
    return "#" + "".join(f"{channel:02x}" for channel in channels)


def _write_images(colors: dict[str, str]) -> dict[str, str]:
    """Write the stylesheet's images in `colors`, and get their paths by name.

    In the process's scratch folder, which the next start removes once the process ends, even
    killed. A file's name holds its color: Qt keeps an image that it loaded by its path.
    """
    mark = _text_on(colors, "primary")
    paths = {}
    for name, path in _IMAGES.items():
        color = mark if name in ("check", "dash") else colors["base_content"]
        file = scratch_directory() / f"qt-{name}-{color[1:]}.svg"
        file.write_text(_SVG.format(color=color, path=path), encoding="utf-8")
        paths[name] = file.as_posix()
    return paths


def _shape_style(
    shapes: dict[str, int], colors: dict[str, str], window: str, images: dict[str, str]
) -> str:
    """Get the app's stylesheet of the theme's corners and borders, in `colors`."""
    border = f"{shapes['border']}px"
    # over the window where Fusion's outlines don't show: over base_100, near the window too,
    # a line would be as near it as the fields
    line = (
        _mix(colors["base_content"], colors["base_100"], _LINE_ALPHA)
        if _shows_outlines(window)
        else _line(colors, window, _LINE_ALPHA)
    )
    # base_300, unless it is too near the window, as a dark window that moved can be: then the
    # faintest shade that still shows
    hover = _shade(colors, window, 0)
    pressed = _pressed(colors, window, hover)
    return _STYLE.format(
        border=border,
        field=f"{shapes['radius_field']}px",
        box=f"{shapes['radius_box']}px",
        selector=f"{shapes['radius_selector']}px",
        checkbox=f"{_CHECKBOX - 2 * shapes['border']}px",
        item_checkbox=f"{_ITEM_CHECKBOX - 2 * shapes['border']}px",
        item_selector=f"{round(shapes['radius_selector'] * _ITEM_CHECKBOX / _CHECKBOX)}px",
        line=line,
        pressed=pressed,
        hover=hover,
        window=window,
        **colors,
        **{f"image_{name}": path for name, path in images.items()},
    )


_STYLE = """
QLineEdit, QAbstractSpinBox, QComboBox, QPlainTextEdit, QTextEdit {{
    border: {border} solid {line}; border-radius: {field}; background: {base_100};
}}
QLineEdit, QAbstractSpinBox, QComboBox {{ padding: 2px 6px; }}
QLineEdit:disabled, QAbstractSpinBox:disabled, QComboBox:disabled,
QPlainTextEdit:disabled, QTextEdit:disabled {{ background: {window}; }}
QComboBox::drop-down, QDateTimeEdit::drop-down {{
    subcontrol-origin: padding; subcontrol-position: center right; width: 20px; border: none;
}}
QComboBox::down-arrow, QDateTimeEdit::down-arrow, QAbstractSpinBox::down-arrow {{
    image: url("{image_down}"); width: 10px; height: 10px;
}}
QAbstractSpinBox::up-arrow {{ image: url("{image_up}"); width: 10px; height: 10px; }}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{
    subcontrol-origin: border; width: 18px; border: none;
}}
QAbstractSpinBox::up-button {{ subcontrol-position: top right; }}
QAbstractSpinBox::down-button {{ subcontrol-position: bottom right; }}
QPushButton {{
    border: {border} solid {line}; border-radius: {field}; background: {window};
    padding: 4px 14px;
}}
QPushButton:hover {{ background: {hover}; }}
QPushButton:pressed {{ background: {pressed}; }}
QLineEdit:focus, QAbstractSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus,
QTextEdit:focus, QPushButton:focus {{ border-color: {primary}; }}
QGroupBox {{
    border: {border} solid {line}; border-radius: {box}; margin-top: 1.4em; padding-top: 4px;
}}
QGroupBox::title {{ subcontrol-origin: margin; left: {box}; padding: 0 4px; }}
QCheckBox::indicator, QAbstractItemView::indicator {{
    width: {checkbox}; height: {checkbox}; border: {border} solid {line};
    border-radius: {selector}; background: {base_100};
}}
QAbstractItemView::indicator {{
    width: {item_checkbox}; height: {item_checkbox}; border-radius: {item_selector};
}}
QCheckBox::indicator:checked, QAbstractItemView::indicator:checked {{
    image: url("{image_check}"); background: {primary}; border-color: {primary};
}}
QCheckBox::indicator:indeterminate, QAbstractItemView::indicator:indeterminate {{
    image: url("{image_dash}"); background: {primary}; border-color: {primary};
}}
"""
