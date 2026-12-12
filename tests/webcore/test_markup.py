"""Tests of `Html`: a template that writes what `Markup.format` writes, each value escaped."""

from __future__ import annotations

import enum
from typing import Any, Union

from hypothesis import example, given
from hypothesis import strategies as st
from markupsafe import Markup
from typing_extensions import override

from composeui.webcore.markup import Html


class _Level(enum.IntEnum):
    LOW = 1


class _Mass:
    """A value whose format isn't its text: `format(value, "")` and `str(value)` differ."""

    @override
    def __format__(self, spec: str) -> str:
        return "<1 kg>" if spec == "" else f"<{spec}>"

    @override
    def __str__(self) -> str:
        return "<mass>"


class _Snippet:
    """A value that is HTML already, as `__html__` says."""

    def __html__(self) -> str:
        return "<b>bold</b>"


class _Badge:
    """A value that writes its own HTML for each format spec, as `__html_format__` says."""

    def __html__(self) -> str:
        return "<i>badge</i>"

    def __html_format__(self, spec: str) -> str:
        return f"<i>badge for {spec!r}</i>"


class _Tag(str):
    """A text that is HTML already, as `__html__` says: escaped as no other `str` is."""

    __slots__ = ()

    def __html__(self) -> str:
        return str(self)


# the pieces of a template: texts, braces kept as text, and fields of every form
_PIECES = [
    "",
    "<td>",
    'a="',
    "'",
    "&",
    "{{",
    "}}",
    "{}",
    "{0}",
    "{1}",
    "{a}",
    "{b}",
    # the forms that `Html` leaves to `Markup.format`
    "{:>4}",
    "{0!r}",
    "{a!s}",
    "{0.real}",
    "{a[0]}",
]
_VALUES = [
    "",
    "<script>",
    '"',
    "'",
    "&amp;",
    "x",
    Markup("<em>kept</em>"),
    Html("<em>made</em>"),
    _Tag("<u>tag</u>"),
    0,
    2.5,
    True,
    None,
    _Level.LOW,
    _Mass(),
    _Snippet(),
    _Badge(),
]

_Outcome = Union[tuple[str, type], type]


def _outcome(template: Markup, args: list[Any], kwargs: dict[str, Any]) -> _Outcome:
    """Get what `format` writes, and the type it gives, or the type of error it raises."""
    try:
        written = template.format(*args, **kwargs)
    except Exception as error:  # noqa: BLE001 (the same error from both is the rule)
        return type(error)
    return (str(written), type(written))


@given(
    pieces=st.lists(st.sampled_from(_PIECES), max_size=6),
    # a value for each field of the pieces: a missing one raises the same error from both
    args=st.lists(st.sampled_from(_VALUES), min_size=2, max_size=2),
    kwargs=st.fixed_dictionaries({"a": st.sampled_from(_VALUES), "b": st.sampled_from(_VALUES)}),
)
@example(pieces=["<td>", "{}", "}}"], args=["<script>", "x"], kwargs={"a": "", "b": ""})
# automatic and numbered fields mixed, which `Markup.format` refuses
@example(pieces=["{}", "{0}"], args=["x", "x"], kwargs={"a": "", "b": ""})
@example(pieces=["{a}"], args=["x", "x"], kwargs={"a": _Mass(), "b": ""})
@example(pieces=["{:>4}"], args=["<", "x"], kwargs={"a": "", "b": ""})
@example(pieces=["{b}"], args=["x", "x"], kwargs={"a": "", "b": _Badge()})
# HTML already: `Markup` itself has `__html_format__`, so only this value has `__html__` alone
@example(pieces=["{}"], args=[_Snippet(), "x"], kwargs={"a": "", "b": ""})
# found by their type: a subclass of `str` is not a text to escape when it is HTML already
@example(pieces=["{}"], args=[_Tag("<u>tag</u>"), "x"], kwargs={"a": "", "b": ""})
@example(pieces=["{}{a}"], args=[Html("<em>made</em>"), "x"], kwargs={"a": 0, "b": ""})
# a subclass of `int` writes as `format` writes it: an `IntEnum` as its number
@example(pieces=["{}"], args=[_Level.LOW, "x"], kwargs={"a": "", "b": ""})
def test_a_template_writes_what_markup_writes(
    pieces: list[str], args: list[Any], kwargs: dict[str, Any]
) -> None:
    template = "".join(pieces)
    written = _outcome(Html(template), args, kwargs)
    # the oracle: `Markup.format` itself, on a template of the drawn pieces
    expected = _outcome(Markup(template), args, kwargs)  # noqa: S704
    # `Html.format` gives an `Html`, as `Markup.format` gives the class it's called on
    if isinstance(expected, tuple):
        expected = (expected[0], Html)
    assert written == expected
