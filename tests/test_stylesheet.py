"""Tests of the web backend's built stylesheet, `static/app.css`, that need no browser."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

_STYLESHEET = Path(__file__).parents[1] / "src/composeui/webcore/static/app.css"

#: parts that the browser draws inside an element: a rule for one, after a `:has()`, restyles
#: the whole page also when it names the element
_INNER_PARTS = re.compile(r"::(?:placeholder|file-selector-button|details-content)")
_COMBINATORS = " >+~"
#: a class, an id, an attribute or a tag
_NAME = re.compile(r"[.#\[a-z]")


def _split(text: str, separators: str) -> list[str]:
    """Split `text` at each of `separators`, kept at the start of the part that follows it.

    One in parentheses, in brackets or in quotes, or escaped, is part of the text.
    """
    parts = [""]
    depth = 0
    for piece in re.findall(r'"[^"]*"|\\.|.', text, re.DOTALL):
        if piece in separators and not depth:
            parts.append("")
        depth += (piece in "([") - (piece in ")]")
        parts[-1] += piece
    return parts


def _selectors(text: str) -> list[str]:
    """Get each selector of a list, such as `.a, .b > .c`."""
    return [part.lstrip(", ") for part in _split(text, ",")]


def _arguments(compound: str, functions: str) -> list[str]:
    """Get the selectors in the parentheses of the pseudo-classes `functions` of `compound`."""
    return [
        selector
        for match in re.finditer(rf":(?:{functions})\(", compound)
        for selector in _selectors(_split(compound[match.end() :], ")")[0])
    ]


def _names_an_element(compound: str) -> bool:
    """Whether `compound` says a class, an id, an attribute or a tag of what it matches."""
    names, *pseudo_classes = _split(compound, ":")
    return bool(_NAME.search(names)) or any(
        all(_names_an_element(_compounds(choice)[-1]) for choice in _arguments(part, "is|where"))
        for part in pseudo_classes
        if part.startswith((":is(", ":where("))
    )


def _compounds(selector: str) -> list[str]:
    """Split `.a > .b:has(.c) d` into `.a`, `>.b:has(.c)` and ` d`."""
    tight = re.sub(r"\s*([>+~])\s*", r"\1", selector.strip())
    return _split(tight, _COMBINATORS)


def _restyles_the_page(selector: str) -> bool:
    """Whether Chromium restyles the whole page for `selector` at each element added or removed.

    Chromium keeps one list, for all the `:has()` rules of a page, of what to restyle, by name. A
    descendant after a `:has()` that has no name adds everything to it. Each form was counted in
    Chromium 148, beside a harmless `:has()` rule.
    """
    if ":has(" not in selector:
        return False
    if _INNER_PARTS.search(selector):
        return True
    compounds = _compounds(selector)
    first = next(index for index, compound in enumerate(compounds) if ":has(" in compound)
    has_descendant = any(compound[0] in " >" for compound in compounds[first + 1 :])
    if has_descendant and not _names_an_element(compounds[-1]):
        return True
    return any(
        _restyles_the_page(inside)
        for compound in compounds
        for inside in _arguments(compound, "is|where|not")
    )


@pytest.mark.parametrize(
    ("selector", "is_refused"),
    [
        (".toggle:has(:checked) > :nth-child(2)", True),
        (".grid:not(:has(> .wide, .tall)) > *", True),
        (".input:has(> input[disabled]) ::placeholder", True),
        (".input:has(> input[disabled]) input::placeholder", True),
        (".input:has(> input[disabled])::placeholder", True),
        (".menu:has(.open) :is(.item, :checked)", True),
        (":is(.menu:has(.open), .list) .item > *", True),
        (".item:is(.menu:has(.open) *)", True),
        (".grid:not(:has(> .wide, .tall)) > .cell", False),
        (".toggle:has(> input:checked)::before", False),
        (".menu:has(.open) .item:nth-child(2)", False),
        (".menu:has(.open) :is(.item, [data-row])", False),
        (".menu:has(> *) + *", False),
        (".menu > :has(.open)", False),
        (".menu > *", False),
    ],
)
def test_the_check_refuses_what_chromium_restyles_the_page_for(
    selector: str, *, is_refused: bool
) -> None:
    """Each form as counted in Chromium: a check that reads one wrong would pass any rule."""
    assert _restyles_the_page(selector) is is_refused


def test_no_rule_restyles_the_whole_page_at_each_element_added() -> None:
    """One such rule slows each change of every page, such as one that daisyUI's update brings.

    A filter that updates 4 charts and a table took the browser 280 ms rather than 90 ms, on a
    page of 1,900 elements. See `css/daisyui.mjs` to change a rule of daisyUI's.
    """
    css = re.sub(r"/\*.*?\*/", "", _STYLESHEET.read_text(encoding="utf-8"), flags=re.DOTALL)
    selectors = [
        selector
        for prelude in re.findall(r"[^{};]+(?=\{)", css)
        if not prelude.startswith("@")
        for selector in _selectors(prelude)
    ]

    assert any(":has(" in selector for selector in selectors)
    assert [selector for selector in selectors if _restyles_the_page(selector)] == []
