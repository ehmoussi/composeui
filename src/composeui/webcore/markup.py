"""The web backend's HTML templates: `Html`, a `Markup` that reads each template once.

`Markup.format` reads its template again at each call, with `string.Formatter`, in Python:
for a table of 200 rows, more than half of its rendering. `Html.format` splits a template
once, then fills it as `Markup.format` does, each value escaped.
"""

from __future__ import annotations

import functools
import string
from typing import TYPE_CHECKING, Any, Optional, Union

from markupsafe import Markup, escape
from typing_extensions import Self, override

if TYPE_CHECKING:
    from collections.abc import Iterable

__all__ = ["Html"]

_FORMATTER = string.Formatter()
#: a template's text, then the field that follows it: its position or its name, or None
#: after the last text
_Part = tuple[str, Union[int, str, None]]


@functools.lru_cache(maxsize=4096)
def _parts(template: str) -> Optional[tuple[_Part, ...]]:
    """Split `template` into its texts and fields.

    None for a template that only `Markup.format` fills: with a field that has a format
    spec, a conversion, an attribute or an index, or that numbers some fields and not others,
    which `Markup.format` refuses.
    """
    parts: list[_Part] = []
    automatic = 0
    numbered = False
    for text, field, spec, conversion in _FORMATTER.parse(template):
        if field is None:
            parts.append((text, None))
        elif spec or conversion is not None or "." in field or "[" in field:
            return None
        elif field == "":
            parts.append((text, automatic))
            automatic += 1
        elif field.isdecimal():
            numbered = True
            parts.append((text, int(field)))
        else:
            parts.append((text, field))
    if numbered and automatic > 0:
        return None
    return tuple(parts)


def _escaped(value: Any) -> str:
    """Get `value` as `Markup.format` writes a field without a format spec."""
    # the values of nearly every field, each found by its type alone: through the two
    # `hasattr` and their calls, a `Markup` took 4 times as long, a number 3 times (#519)
    kind = type(value)
    if kind is str:
        # markupsafe's own replacements (`_native._escape_inner`, which its C version
        # matches): through `escape`, which makes a `Markup`, and `str`, which makes a text of
        # it again, a short value took twice as long
        text: str = value
        return (
            text.replace("&", "&amp;")
            .replace(">", "&gt;")
            .replace("<", "&lt;")
            .replace("'", "&#39;")
            .replace('"', "&#34;")
        )
    if kind is Markup or kind is Html or kind is int:
        return str(value)
    if hasattr(value, "__html_format__"):
        text = value.__html_format__("")
    elif hasattr(value, "__html__"):
        text = value.__html__()
    else:
        # not `str`: an `IntEnum` formats as its number
        text = format(value, "")
    return str(escape(text))


class Html(Markup):
    """A template of HTML: `format` fills it as `Markup.format` does, each value escaped.

    E.g. ``Html('<td class="{}">{}</td>').format(style, text)``. Its template is split at
    its first `format`, and kept for the next ones.
    """

    __slots__ = ()

    @override
    def format(self, *args: Any, **kwargs: Any) -> Self:
        parts = _parts(str(self))
        if parts is None:
            return super().format(*args, **kwargs)
        written: list[str] = []
        for text, field in parts:
            written.append(text)
            if isinstance(field, int):
                written.append(_escaped(args[field]))
            elif field is not None:
                written.append(_escaped(kwargs[field]))
        # not `Markup.__new__`, which looks for an `__html__` that a `str` never has
        return str.__new__(self.__class__, "".join(written))

    def format_each(self, values: Iterable[Any]) -> Self:
        """Fill a template of one field once for each of `values`, each value escaped.

        E.g. ``Html("<td>{}</td>").format_each(texts)``: what joining a `format` for each value
        writes, in one step. Raises `ValueError` for a template with another field, or none.
        """
        parts = _parts(str(self)) or ()
        # the text around the field can come in several parts: one more at each brace kept
        fields = [index for index, (_text, field) in enumerate(parts) if field is not None]
        if [parts[index][1] for index in fields] != [0]:
            message = f"Not a template of one field: {str(self)!r}"
            raise ValueError(message)
        before = "".join(text for text, _field in parts[: fields[0] + 1])
        after = "".join(text for text, _field in parts[fields[0] + 1 :])
        written = "".join([before + _escaped(value) + after for value in values])
        return str.__new__(self.__class__, written)  # as `format` does
