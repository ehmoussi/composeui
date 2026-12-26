"""Read JSON that the app didn't write itself: a page's post, or a study file."""

from __future__ import annotations

import itertools
import json
import operator
import re
from typing import Any

__all__: list[str] = []

#: the most lists and objects inside one another that `read_json` reads: about what Python 3.9 to
#: 3.11 read by default
MAX_NESTING = 900
#: a string without escapes, up to the text's end when nothing closes it
_STRING = re.compile(r'"[^"]*"?')
_BRACKETS = b"[{]}"
_NOT_BRACKETS = bytes(set(range(256)) - set(_BRACKETS))
#: 2 for a bracket that opens, 0 for one that closes
_STEPS = bytes.maketrans(_BRACKETS, b"\x02\x02\x00\x00")


def read_json(text: str | bytes) -> Any:
    """Read a JSON text that anyone may have written; raise `ValueError` for one it can't read.

    `json` reads each level of nesting in a C call inside the previous one. Thousands of levels
    raise a `RecursionError`. They can also overflow the thread's stack, which stops the whole
    process: on Python 3.12 and 3.13 in a thread with a stack of 1 MB, as in the Alpine images of
    Python, or on Python 3.9 to 3.11 once something raised the recursion limit. So the levels are
    counted first.
    """
    if isinstance(text, bytes):
        text = text.decode(json.detect_encoding(text), "surrogatepass")  # as `json.loads` does
    if text.count("[") + text.count("{") > MAX_NESTING and _nesting(text) > MAX_NESTING:
        msg = "the JSON is nested too deep"
        raise ValueError(msg)
    try:
        return json.loads(text)
    except RecursionError as error:  # called from deep in the app's own calls
        msg = "the JSON is nested too deep"
        raise ValueError(msg) from error


def _nesting(text: str) -> int:
    """Count the most lists and objects open at once in `text`, its strings left out."""
    # the escapes go first: a pattern that repeats a group for them keeps memory for each one,
    # 100 times the size of a text of short lines
    text = text.replace("\\\\", "").replace('\\"', "")
    brackets = _STRING.sub("", text).encode("utf-8", "surrogatepass")
    steps = brackets.translate(_STEPS, _NOT_BRACKETS)
    # in C: each bracket counts for its step less 1, so 1 or -1
    levels = map(operator.sub, itertools.accumulate(steps), itertools.count(1))
    return max(levels, default=0)
