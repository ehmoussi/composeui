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
#: a class, an id or an attribute
_MARK = re.compile(r"[.#\[]")
#: the tags of most of a page's elements, or of each of its fields: to name one is close to naming
#: nothing
_COMMON_TAG = re.compile(r"^(?:div|span|input|select|textarea|button)$")
#: a class, an id, an attribute or another tag
_NAME = re.compile(rf"{_MARK.pattern}|(?!{_COMMON_TAG.pattern})^[a-z]")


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


def _has(name: re.Pattern[str], compound: str) -> bool:
    """Whether `compound` says a `name` of each element that it matches."""
    names, *pseudo_classes = _split(compound.lstrip(_COMBINATORS), ":")
    return bool(name.search(names)) or any(
        all(_has(name, _compounds(choice)[-1]) for choice in _arguments(part, "is|where"))
        for part in pseudo_classes
        if part.startswith((":is(", ":where("))
    )


def _compounds(selector: str) -> list[str]:
    """Split `.a > .b:has(.c) d` into `.a`, `>.b:has(.c)` and ` d`."""
    tight = re.sub(r"\s*([>+~])\s*", r"\1", selector.strip())
    return _split(tight, _COMBINATORS)


def _restyles_more_than_changes(selector: str) -> bool:
    """Whether `selector` makes Chromium restyle what no change touched, at each element added.

    Chromium keeps a list, for all the `:has()` rules of a page, of what to restyle, by name. A
    descendant after a `:has()` that has no name adds the whole page to it. It keeps another
    list for the elements after one added. A rule such as `li + ::before` adds to it all that is
    in the parent, also when no `li` is added: Chromium looks for no tag there. Each form was
    counted in Chromium 148.
    """
    compounds = _compounds(selector)
    inside = [choice for compound in compounds for choice in _arguments(compound, "is|where|not")]
    return (
        _names_nothing_after_has(selector, compounds)
        or _names_nothing_after_a_sibling(compounds)
        or any(_restyles_more_than_changes(choice) for choice in inside)
    )


def _names_nothing_after_has(selector: str, compounds: list[str]) -> bool:
    if ":has(" not in selector:
        return False
    if _INNER_PARTS.search(selector):
        return True
    first = next(index for index, compound in enumerate(compounds) if ":has(" in compound)
    has_descendant = any(compound[0] in " >" for compound in compounds[first + 1 :])
    return has_descendant and not _has(_NAME, compounds[-1])


def _names_nothing_after_a_sibling(compounds: list[str]) -> bool:
    is_unmarked = False  # whether one of the siblings before has no class, no id, ...
    for index, compound in enumerate(compounds):
        is_sibling = compound[0] in "+~"
        is_unmarked = is_sibling and (is_unmarked or not _has(_MARK, compounds[index - 1]))
        # also before a named descendant, such as `* + * .item`: it restyles each `.item` around
        if is_unmarked and not _has(_NAME, compound):
            return True
    return False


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
        (".menu:has(.open) div", True),
        (".input:has(> input[disabled]) :is(input)", True),
        (".text > * + *", True),
        (".steps > li + ::before", True),
        (":hover ~ :not(.item)", True),
        (".item + b + *", True),
        (".list > div + div > .item", True),
        ("li + * .item", True),
        (".grid:not(:has(> .wide, .tall)) > .cell", False),
        (".toggle:has(> input:checked)::before", False),
        (".menu:has(.open) .item:nth-child(2)", False),
        (".menu:has(.open) :is(.item, [data-row])", False),
        (".menu:has(> *) + *", False),
        (".menu > :has(.open)", False),
        (".menu > *", False),
        (".item + *", False),
        (".steps > li + li::before", False),
        (".steps > li + :where(li)::before", False),
        (".text > :where(:not(:first-child))", False),
    ],
)
def test_the_check_refuses_what_makes_chromium_restyle_more_than_changes(
    selector: str, *, is_refused: bool
) -> None:
    """Each form as counted in Chromium: a check that reads one wrong would pass any rule."""
    assert _restyles_more_than_changes(selector) is is_refused


def test_no_rule_restyles_what_a_change_does_not_touch() -> None:
    """One such rule slows each change of every page, such as one of a new version of daisyUI.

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
    assert [selector for selector in selectors if _restyles_more_than_changes(selector)] == []
