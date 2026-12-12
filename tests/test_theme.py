"""Tests of `Theme`'s checks, and of its colors as the backends read them."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

from composeui.core.chartcolors import SERIES_COLORS
from composeui.core.theme import (
    DEFAULT_DARK,
    DEFAULT_FONT,
    DEFAULT_LIGHT,
    DEFAULT_SHAPES,
    Palette,
    Theme,
    contrast,
    hex_color,
)

_APP_CSS = Path(__file__).parents[1] / "css" / "app.css"


@pytest.mark.parametrize(
    ("build", "field"),
    [
        (lambda: Palette(primary="red"), "primary"),
        (lambda: Palette(primary="#fff"), "primary"),
        (lambda: Palette(primary="#12345g"), "primary"),
        (lambda: Palette(base_100="oklch(50% 0.1)"), "base_100"),
        # what would end the rule, and write another into the page
        (lambda: Palette(primary="#123456;}body{display:none"), "primary"),
        (lambda: Theme(radius_box="1rem;}body{display:none"), "radius_box"),
        (lambda: Theme(border="thin"), "border"),
        (lambda: Theme(font="Inter;}body{display:none"), "font"),
        # an unclosed quote: the browser would drop the font without a word
        (lambda: Theme(font='"Inter, sans-serif'), "font"),
        (lambda: Theme(font="Inter,, sans-serif"), "font"),
    ],
)
def test_a_value_that_isn_t_a_color_a_length_or_a_font_is_refused(build: Any, field: str) -> None:
    with pytest.raises(ValueError, match=f"^{field} must be"):
        build()


@pytest.mark.parametrize(
    ("foreground", "background", "expected"),
    [
        # WebAIM's contrast checker gives these
        ("#000000", "#ffffff", 21.0),
        ("#767676", "#ffffff", 4.54),
        ("#777777", "#ffffff", 4.48),
        ("#0000ff", "#ffffff", 8.59),
        ("#ff0000", "#ffffff", 4.0),
        # the same colors in OKLCH (CSS Color 4's conversion)
        ("oklch(0% 0 0)", "oklch(100% 0 0)", 21.0),
        ("oklch(45.2% 0.313 264.05)", "#ffffff", 8.59),
        ("oklch(62.8% 0.2577 29.23)", "#ffffff", 4.0),
    ],
)
def test_the_contrast_of_two_colors_is_wcag_s(
    foreground: str, background: str, expected: float
) -> None:
    assert contrast(foreground, background) == pytest.approx(expected, abs=0.01)
    assert contrast(background, foreground) == pytest.approx(expected, abs=0.01)


@pytest.mark.parametrize(
    ("theme", "message"),
    [
        (
            lambda: Theme(light=Palette(primary="#777777", primary_content="#888888")),
            "light.primary_content on light.primary has a contrast of 1.26:1",
        ),
        (
            lambda: Theme(dark=Palette(error_content="#ffffff", error="#ff6666")),
            "dark.error_content on dark.error",
        ),
        # judged with ComposeUI's text on it: a dark text on a dark page
        (lambda: Theme(light=Palette(base_100="#222222")), "light.base_content on light.base_100"),
        (lambda: Theme(dark=Palette(base_content="#333333")), "dark.base_content on dark.base_100"),
    ],
)
def test_a_text_color_too_close_to_its_background_is_refused(theme: Any, message: str) -> None:
    with pytest.raises(ValueError, match=re.escape(message)):
        theme()


def test_composeui_s_own_pairs_are_not_judged(monkeypatch: pytest.MonkeyPatch) -> None:
    # a pair of ComposeUI's below 4.5:1 is not the app's to answer for
    monkeypatch.setitem(DEFAULT_LIGHT, "success", DEFAULT_LIGHT["success_content"])

    Theme(light=Palette(primary="#0b5cad", primary_content="#ffffff"))  # no ValueError


def test_each_text_of_composeui_s_palettes_reads_on_its_background() -> None:
    # each pair set, so each is judged: no ValueError
    Theme(light=Palette(**DEFAULT_LIGHT), dark=Palette(**DEFAULT_DARK))


def _theme_variables(name: str, pattern: str) -> dict[str, str]:
    """Get the variables of ComposeUI's theme `name` that `pattern` names, from its source."""
    block = re.search(
        r'@plugin "[^"]+daisyui-theme.mjs" \{\s*name: "' + name + r'";(.*?)\}',
        _APP_CSS.read_text(encoding="utf-8"),
        re.DOTALL,
    )
    assert block is not None
    return {
        variable.replace("-", "_"): value
        for variable, value in re.findall(f"--{pattern}: ([^;]+);", block[1])
    }


def _theme_colors(name: str) -> dict[str, str]:
    return _theme_variables(name, "color-([a-z0-9-]+)")


def test_the_colors_judged_in_place_of_composeui_s_are_its_stylesheet_s() -> None:
    assert _theme_colors("composeui") == DEFAULT_LIGHT
    assert _theme_colors("composeui-dark") == DEFAULT_DARK


def test_the_shapes_qt_takes_for_those_a_theme_leaves_out_are_the_stylesheet_s() -> None:
    for name in ("composeui", "composeui-dark"):
        assert _theme_variables(name, "(radius-[a-z]+|border)") == DEFAULT_SHAPES


def test_the_font_qt_takes_for_a_theme_without_one_is_the_stylesheet_s() -> None:
    match = re.search(r"--font-sans: ([^;]+);", _APP_CSS.read_text(encoding="utf-8"))
    assert match is not None
    assert match[1] == DEFAULT_FONT


def test_the_web_s_series_colors_are_the_other_backends_s() -> None:
    source = _APP_CSS.read_text(encoding="utf-8")

    def series(selector: str) -> tuple[str, ...]:
        block = re.search(re.escape(selector) + r" \{(.*?)\}", source, re.DOTALL)
        assert block is not None
        return tuple(re.findall(r"--cui-series-\d: (#[0-9a-f]{6});", block[1]))

    assert series(":root") == SERIES_COLORS[False]
    assert series('[data-theme="composeui-dark"]') == SERIES_COLORS[True]
    assert series(":root:not([data-theme])") == SERIES_COLORS[True]  # the browser's dark


@pytest.mark.parametrize(
    ("color", "hex_value"),
    [
        # CSS Color 4's oklch of sRGB's red, white and gray; a #rrggbb kept, in lower case
        ("oklch(62.8% 0.2577 29.23)", "#ff0000"),
        ("oklch(1 0 0)", "#ffffff"),
        ("oklch(59.987% 0 0)", "#808080"),  # in the middle of sRGB's gamma curve
        ("#1D4ED8", "#1d4ed8"),
    ],
)
def test_a_color_reaches_a_toolkit_that_reads_no_oklch_as_rrggbb(
    color: str, hex_value: str
) -> None:
    assert hex_color(color) == hex_value
