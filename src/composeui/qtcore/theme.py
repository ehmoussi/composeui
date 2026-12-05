"""The app's `Theme` on Qt: Fusion, a palette of the system's color scheme, and the font."""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from qtpy.QtCore import QObject, Qt, Slot
from qtpy.QtGui import QColor, QPalette

from composeui.core.theme import colors_of, font_families, hex_color

if TYPE_CHECKING:
    from qtpy.QtWidgets import QApplication

    from composeui.core.theme import Theme

#: how much of the text's color a placeholder or a disabled text keeps
_FAINT_ALPHA = 0.6
_DISABLED_ALPHA = 0.4


class AppTheme(QObject):
    """The theme of the app, a child of it: its palette follows the system's color scheme."""

    def __init__(self, app: QApplication, theme: Theme) -> None:
        super().__init__(app)
        self._app = app
        self._theme = theme
        #: each color of the palette in use, as ``#rrggbb``
        self.colors: dict[str, str] = {}
        # the native styles of Windows and macOS draw some widgets without the palette
        app.setStyle("Fusion")
        families = [] if theme.font is None else font_families(theme.font)
        if families:
            font = app.font()
            font.setFamilies(families)
            app.setFont(font)
        hints = app.styleHints()
        hints.colorSchemeChanged.connect(self.show_scheme)
        self.show_scheme(hints.colorScheme())

    @Slot(Qt.ColorScheme)
    def show_scheme(self, scheme: Qt.ColorScheme) -> None:
        """Take the palette of `scheme`: the dark one, else the light one."""
        colors = colors_of(self._theme, dark=scheme is Qt.ColorScheme.Dark)
        self.colors = {name: hex_color(color) for name, color in colors.items()}
        self._app.setPalette(_palette(self.colors))


#: the theme of the running app, if it has one
_current: Optional[AppTheme] = None


def apply_theme(app: QApplication, theme: Theme) -> AppTheme:
    """Show the app in `theme`, until the theme returned is deleted."""
    global _current  # noqa: PLW0603 (one app, one theme)
    app_theme = AppTheme(app, theme)
    _current = app_theme
    app_theme.destroyed.connect(_forget_theme)
    return app_theme


def _forget_theme() -> None:
    global _current  # noqa: PLW0603 (one app, one theme)
    _current = None


def theme_color(name: str, plain: str) -> str:
    """Get the theme's color `name`, such as ``"error"``, else `plain`, Qt's without a theme."""
    return plain if _current is None else _current.colors[name]


def _palette(colors: dict[str, str]) -> QPalette:
    """Get Qt's palette of a theme's colors."""

    def color(name: str, alpha: float = 1.0) -> QColor:
        value = QColor(colors[name])
        value.setAlphaF(alpha)
        return value

    role = QPalette.ColorRole
    # Qt makes the shades of the borders and the bevels from the button's and window's colors
    palette = QPalette(color("base_100"), color("base_200"))
    for roles, name in (
        ((role.AlternateBase,), "base_200"),
        ((role.Base, role.Button, role.ToolTipBase, role.Light), "base_100"),
        ((role.WindowText, role.Text, role.ButtonText, role.ToolTipText), "base_content"),
        ((role.Mid,), "base_300"),
        ((role.Highlight, role.Link, role.Accent), "primary"),
        ((role.HighlightedText,), "primary_content"),
        ((role.LinkVisited,), "secondary"),
    ):
        for each in roles:
            palette.setColor(each, color(name))
    palette.setColor(role.PlaceholderText, color("base_content", _FAINT_ALPHA))
    disabled = QPalette.ColorGroup.Disabled
    for each in (role.WindowText, role.Text, role.ButtonText):
        palette.setColor(disabled, each, color("base_content", _DISABLED_ALPHA))
    return palette
