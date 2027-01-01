"""The app's `Theme` on Textual: a dark and a light theme of Textual, ComposeUI's by default."""

from __future__ import annotations

from typing import TYPE_CHECKING

from textual.color import Color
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
        # one surface, as on the web: thin frames set the fields and the boxes apart
        background=colors["base_100"],
        surface=colors["base_100"],
        panel=colors["base_300"],
        dark=dark,
        variables={
            # Textual has no info color: this one, and its muted one, as it makes the others
            "info": colors["info"],
            "info-muted": Color.parse(colors["info"])
            .blend(Color.parse(colors["base_100"]), 0.7)
            .hex,
            "footer-background": colors["base_100"],
            "footer-key-foreground": colors["base_content"],
            "footer-description-foreground": colors["secondary"],
            "scrollbar": colors["base_300"],
            "scrollbar-hover": colors["secondary"],
            "scrollbar-active": colors["secondary"],
            "scrollbar-background": colors["base_100"],
            "scrollbar-background-hover": colors["base_100"],
            "scrollbar-background-active": colors["base_100"],
            "scrollbar-corner-color": colors["base_100"],
        },
    )


def apply_theme(app: App[None], theme: Theme) -> None:
    """Give the app, before it runs, the themes of `theme`, the dark one in use."""
    app.register_theme(textual_theme(theme, dark=True))
    app.register_theme(textual_theme(theme, dark=False))
    app.theme = DARK_THEME
