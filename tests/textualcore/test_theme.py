"""Tests of the app's `Theme` on Textual: its dark and light themes, and the widgets' colors."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from typing import TYPE_CHECKING

import pytest

pytest.importorskip("textual")

from textual.color import Color
from textual.widgets import Static

from composeui.core.theme import Palette, Theme
from composeui.core.view import LogType
from composeui.textualcore.theme import DARK_THEME, LIGHT_THEME, apply_theme
from examples.pipeform import PipeMainView
from tests.textualcore.support import _app_of, _widget

if TYPE_CHECKING:
    from pathlib import Path

_THEME = Theme(
    light=Palette(base_200="#eef2ff", error="#b91c1c"),
    dark=Palette(base_200="#111827", error="#fca5a5"),
)


@pytest.mark.asyncio
async def test_a_theme_starts_dark_and_colors_an_error_s_notification_in_each_palette() -> None:
    view = PipeMainView()
    app = _app_of(view)
    apply_theme(app, _THEME)

    async with app.run_test(size=(80, 24)) as pilot:
        view.notify("Can't save to a.pipe: the disk is full.", LogType.ERROR)
        await pilot.pause()
        bar = _widget(view.notification)
        message = bar.query_one(".-message", Static)

        assert app.theme == DARK_THEME
        assert _near(app.screen.styles.background, "#111827")
        assert _near(bar.styles.border_top[1], "#fca5a5")
        assert message.styles.color == Color.parse(app.theme_variables["text-error"])

        # as the user picks it in the command palette
        app.theme = LIGHT_THEME
        await pilot.pause()

        assert _near(app.screen.styles.background, "#eef2ff")
        assert _near(bar.styles.border_top[1], "#b91c1c")


def _near(color: Color, expected: str) -> bool:
    """Tell whether `color` is `expected`, but for Textual's rounding of a theme's colors."""
    other = Color.parse(expected)
    return max(abs(a - b) for a, b in zip(color.rgb, other.rgb)) <= 1


_THEMED_APP = textwrap.dedent(
    """
    from composeui.core.theme import Palette, Theme
    from composeui.core.view import MainView
    from composeui.textualcore.textualapplication import TextualApplication


    class ThemedApplication(TextualApplication):
        def render(self, backend):
            super().render(backend)
            app = self.main_view.renderer.app

            def report():
                with open("shown.txt", "w") as shown:
                    shown.write(f"{app.theme} {app.theme_variables['background']}")
                app.exit()

            app.mounted_callbacks.append(report)


    theme = Theme(dark=Palette(base_200="#111827"))
    ThemedApplication(build_main_view=MainView, theme=theme).run()
    """
)


def test_an_app_given_a_theme_starts_in_its_dark_theme(tmp_path: Path) -> None:
    script = tmp_path / "app.py"
    script.write_text(_THEMED_APP)
    # no terminal here
    env = {**os.environ, "TEXTUAL_DRIVER": "textual.drivers.headless_driver:HeadlessDriver"}

    subprocess.run(  # noqa: S603 (a command the test builds, no user input)
        [sys.executable, str(script)], cwd=tmp_path, env=env, timeout=60, check=True
    )

    name, background = (tmp_path / "shown.txt").read_text().split()
    assert name == DARK_THEME
    assert _near(Color.parse(background), "#111827")
