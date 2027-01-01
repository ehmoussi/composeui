"""Tests of the app's `Theme` on Textual: its dark and light themes, and the widgets' colors."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import textwrap
import threading
from typing import TYPE_CHECKING

import attrs
import pytest

pytest.importorskip("textual")

from textual.color import Color
from textual.geometry import Region
from textual.widgets import Static

from composeui.core.theme import DEFAULT_DARK, DEFAULT_LIGHT, Palette, Theme, contrast
from composeui.core.view import (
    ButtonVariant,
    ButtonView,
    ColorScheme,
    Frame,
    InputView,
    LogType,
    MainView,
    TableView,
    ThemeMenu,
    Tone,
    VerticalView,
    define_view,
)
from composeui.textualcore.theme import DARK_THEME, LIGHT_THEME, apply_theme
from composeui.textualcore.widgets.composetable import ComposeTable
from tests.frames import ToneColumn, TonedFramesMainView
from tests.pipeform import PipeMainView
from tests.textualcore.support import _app_of, _wait_until, _widget
from tests.themes import ThemeMenuMainView

if TYPE_CHECKING:
    from pathlib import Path

    from textual.theme import Theme as TextualTheme

_THEME = Theme(
    light=Palette(base_100="#eef2ff", error="#b91c1c"),
    dark=Palette(base_100="#111827", error="#fca5a5"),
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


@define_view
class _FieldAndButtonsMainView(MainView):
    name: InputView = attrs.Factory(InputView)
    run: ButtonView = attrs.field(factory=lambda: ButtonView(text="Run"))
    stop: ButtonView = attrs.field(
        factory=lambda: ButtonView(text="Stop", variant=ButtonVariant.SECONDARY)
    )


@pytest.mark.asyncio
async def test_an_app_without_a_theme_shows_its_frames_in_composeui_s_colors() -> None:
    view = _FieldAndButtonsMainView()
    app = _app_of(view)

    async with app.run_test(size=(40, 16)) as pilot:
        app.screen.set_focus(None)
        for theme, colors in ((DARK_THEME, DEFAULT_DARK), (LIGHT_THEME, DEFAULT_LIGHT)):
            app.theme = theme
            await pilot.pause()
            assert _near(app.screen.styles.background, colors["base_100"])
            faint = Color.parse(colors["base_content"]).with_alpha(0.25)
            for widget, color in (
                (_widget(view.name), faint),
                (_widget(view.stop), faint),
                (_widget(view.run), Color.parse(colors["primary"])),
            ):
                assert widget.styles.border_top == ("round", color)

        # a theme of Textual's own, which has no color for the frames: one still shows
        app.theme = "nord"
        await pilot.pause()
        foreground = Color.parse(app.theme_variables["foreground"])
        assert _widget(view.name).styles.border_top[1] == foreground.with_alpha(0.25)


@pytest.mark.asyncio
async def test_the_focused_button_doesn_t_look_as_the_main_one() -> None:
    view = _FieldAndButtonsMainView()
    app = _app_of(view)

    async with app.run_test(size=(40, 16)) as pilot:
        run, stop = _widget(view.run), _widget(view.stop)
        main_frame = run.styles.border_top
        stop.focus()
        await pilot.pause()

        assert [button.styles.text_style.reverse for button in (stop, run)] == [True, None]
        assert stop.styles.border_top != main_frame
        assert stop.styles.border_top[0] == "round"

        run.focus()  # the main one shows its focus too, in its frame
        await pilot.pause()
        assert [button.styles.text_style.reverse for button in (stop, run)] == [None, True]
        assert run.styles.border_top == main_frame


@define_view
class _FieldColumn(VerticalView):
    name: InputView = attrs.Factory(InputView)


@define_view
class _FieldInToneMainView(MainView):
    column: _FieldColumn = attrs.field(
        factory=lambda: _FieldColumn(frame=Frame(title="Name", tone=Tone.NEUTRAL))
    )


@pytest.mark.asyncio
async def test_a_field_s_frame_shows_on_a_frame_s_gray_background() -> None:
    view = _FieldInToneMainView()
    app = _app_of(view)

    async with app.run_test(size=(40, 12)):
        name = _widget(view.column.name)
        app.screen.set_focus(None)
        behind = _widget(view.column).background_colors[1]
        frame = behind + name.styles.border_top[1]
        assert contrast(frame.hex6.lower(), behind.hex6.lower()) > 1.5


@define_view
class _RoomsMainView(MainView):
    rooms: TableView = attrs.field(
        factory=lambda: TableView(headers=["Room"], rows=[["Studio"], ["Hall"]])
    )


@pytest.mark.parametrize("theme", [DARK_THEME, LIGHT_THEME])
@pytest.mark.asyncio
async def test_a_table_s_rows_take_two_backgrounds_in_turn(theme: str) -> None:
    view = _RoomsMainView()
    app = _app_of(view)

    async with app.run_test(size=(40, 12)) as pilot:
        app.theme = theme
        await pilot.pause()
        table = app.screen.query_one(ComposeTable)
        backgrounds = {
            next(segment.style.bgcolor for segment in strip if segment.style is not None)
            for strip in table.render_lines(Region(0, 1, table.size.width, 2))
        }
        assert len(backgrounds) == 2


@pytest.mark.asyncio
async def test_an_info_frame_takes_the_palette_s_info_color_else_the_theme_s_primary_one() -> None:
    view = TonedFramesMainView(toned=ToneColumn(frame=Frame(title="State", tone=Tone.INFO)))
    app = _app_of(view)
    apply_theme(app, Theme(dark=Palette(info="#7dd3fc")))

    async with app.run_test(size=(80, 24)) as pilot:
        frame = _widget(view.toned)
        assert _near(frame.styles.border_top[1], "#7dd3fc")

        app.theme = "nord"  # Textual's own themes have no info color
        await pilot.pause()
        assert frame.styles.border_top[1] == Color.parse(app.current_theme.primary)


@pytest.mark.asyncio
async def test_the_theme_menu_shows_its_scheme_and_follows_the_theme_the_user_picks() -> None:
    view = ThemeMenuMainView()
    menu = view.theme_menu
    app = _app_of(view)
    light, dark = LIGHT_THEME, DARK_THEME
    published: list[str] = []

    def record(shown: TextualTheme) -> None:
        published.append(shown.name)

    async with app.run_test(size=(80, 24)) as pilot:
        # after the menu's: Textual hands each subscriber the theme in turn
        app.theme_changed_signal.subscribe(app, record)
        assert app.theme == dark  # System: a terminal tells no scheme, Textual starts dark

        menu.scheme = ColorScheme.LIGHT
        assert app.theme == light
        menu.scheme = ColorScheme.SYSTEM
        await _wait_until(pilot, lambda: published == [light, dark])
        # the code's own theme: still System
        assert (menu.scheme, menu.system.is_checked) == (ColorScheme.SYSTEM, True)

        app.theme = light  # as the user picks it in the command palette
        await _wait_until(pilot, lambda: menu.scheme is ColorScheme.LIGHT)
        assert (menu.light.is_checked, menu.system.is_checked) == (True, False)
        app.theme = "nord"  # another dark theme
        await _wait_until(pilot, lambda: menu.scheme is ColorScheme.DARK)
        assert app.theme != dark  # the user's own, which the menu leaves


@pytest.mark.asyncio
async def test_a_scheme_set_on_another_thread_changes_the_theme_on_the_app_s() -> None:
    view = ThemeMenuMainView()
    app = _app_of(view)
    apply_theme(app, _THEME)
    threads: list[int] = []

    async with app.run_test(size=(80, 24)):
        app_thread = threading.get_ident()
        themed = asyncio.Event()

        # Textual calls a watcher on the thread that sets the theme
        def record(_name: str) -> None:
            threads.append(threading.get_ident())
            themed.set()

        app.watch(app, "theme", record, init=False)
        worker = threading.Thread(
            target=setattr, args=(view.theme_menu, "scheme", ColorScheme.LIGHT)
        )
        worker.start()
        # back as soon as the theme is set: before the loop hands the worker its answer, at its
        # next turn. A join on the loop would wait for the worker, which waits for the loop. No
        # `wait_for`: its own task would give the loop that turn first
        await themed.wait()
        await asyncio.to_thread(worker.join)
        assert app.theme == LIGHT_THEME

    assert threads == [app_thread]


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


    theme = Theme(dark=Palette(base_100="#111827"))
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


@define_view
class _DarkThemeMenu(ThemeMenu):
    """The app stays dark."""

    scheme: ColorScheme = attrs.field(
        default=ColorScheme.DARK, converter=lambda _scheme: ColorScheme.DARK
    )


@define_view
class _DarkMainView(MainView):
    theme_menu: _DarkThemeMenu = attrs.Factory(_DarkThemeMenu)


@pytest.mark.asyncio
async def test_the_terminal_shows_the_scheme_that_the_app_s_converter_keeps() -> None:
    view = _DarkMainView()
    app = _app_of(view)

    async with app.run_test() as pilot:
        # as the user picks it in the command palette
        app.theme = LIGHT_THEME
        await _wait_until(pilot, lambda: app.theme == DARK_THEME)
        assert view.theme_menu.scheme is ColorScheme.DARK
