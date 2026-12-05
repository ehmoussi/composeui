"""The app's `Theme` on Textual: a dark and a light theme of Textual."""

from __future__ import annotations

from typing import TYPE_CHECKING

from textual.theme import Theme as TextualTheme

from composeui.core.theme import colors_of, hex_color

if TYPE_CHECKING:
    from textual.app import App

    from composeui.core.theme import Theme

#: the names of the app's themes in Textual's command palette
DARK_THEME = "app-dark"
LIGHT_THEME = "app-light"


def textual_theme(theme: Theme, *, dark: bool) -> TextualTheme:
    """Get Textual's theme of the app's dark or light palette."""
    colors = {name: hex_color(color) for name, color in colors_of(theme, dark=dark).items()}
    return TextualTheme(
        DARK_THEME if dark else LIGHT_THEME,
        primary=colors["primary"],
        secondary=colors["secondary"],
        accent=colors["accent"],
        warning=colors["warning"],
        error=colors["error"],
        success=colors["success"],
        foreground=colors["base_content"],
        background=colors["base_200"],
        surface=colors["base_100"],
        panel=colors["base_300"],
        dark=dark,
    )


def apply_theme(app: App[None], theme: Theme) -> None:
    """Give the app the themes of `theme`, the dark one in use."""
    app.register_theme(textual_theme(theme, dark=True))
    app.register_theme(textual_theme(theme, dark=False))
    app.theme = DARK_THEME
