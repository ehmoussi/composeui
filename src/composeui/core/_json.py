"""Read JSON that the app didn't write itself, and write what a study holds."""

from __future__ import annotations

import hashlib
import itertools
import json
import operator
import re
import uuid
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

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


class UnsavableStateError(TypeError):
    """The error of a field whose value a study can't hold: its message names the field."""


def write_json(data: Any, *, outer: int = 0) -> str:
    """Write what a study holds as JSON; raise `UnsavableStateError` for a value it can't hold.

    A number of NumPy, such as the `int64` that `argmax` gives, is written as Python's, a set as a
    list (`list_of_set`), and an array of numbers as lists. The error leaves out the first `outer`
    names that lead to the value, which aren't fields.
    """
    texts, arrays = _write_apart(data, outer)
    pieces = [texts[0]]
    for array, text in zip(arrays, texts[1:]):
        pieces.extend(_array_pieces(array))
        pieces.append(text)
    return "".join(pieces)


def digest_json(data: Any) -> str:
    """Get a digest of what `write_json` writes of `data`.

    From the bytes of its arrays, not from their text, which takes 50 times longer to write.
    """
    texts, arrays = _write_apart(data, 0)
    digest = hashlib.blake2b(texts[0].encode(), digest_size=16)
    for array, text in zip(arrays, texts[1:]):
        digest.update(f"\0{array.dtype.str}{array.shape}\0".encode())
        digest.update(array.tobytes())
        digest.update(text.encode())
    return digest.hexdigest()


def _write_apart(data: Any, outer: int) -> tuple[list[str], list[Any]]:
    """Write `data` as JSON without its arrays of numbers: the texts around them, and the arrays."""
    mark = uuid.uuid4().hex  # which no text of the app holds
    arrays: list[Any] = []

    def savable(value: Any) -> Any:
        if is_number_array(value):
            arrays.append(value)
            return mark
        return _savable(value)

    try:
        try:
            text = json.dumps(data, default=savable)
        except (TypeError, ValueError, RecursionError):
            # a value that JSON can't hold, or a key of NumPy, which `default` never gets
            arrays.clear()
            text = json.dumps(_plain(data), default=savable)
    except _RefusedValueError as error:
        path = ".".join(reversed(error.names[: len(error.names) - outer]))
        msg = f"{path} can't be saved: {error}"
        raise UnsavableStateError(msg) from error
    except (ValueError, RecursionError) as error:  # it holds itself, or is nested too deep
        msg = f"the study can't be saved: {error}"
        raise UnsavableStateError(msg) from error
    return text.split(f'"{mark}"'), arrays


#: how many numbers `_array_pieces` writes at once. Python runs no other thread meanwhile: a
#: million at once froze the window for 450 ms during an autosave, 10,000 for 16 ms
_NUMBERS_AT_ONCE = 10_000


def _array_pieces(array: Any) -> Iterator[str]:
    """Write an array of numbers as JSON's lists, piece by piece."""
    row_size = array[0].size if len(array) > 0 else 0
    yield "["
    if row_size > _NUMBERS_AT_ONCE:
        for index, row in enumerate(array):
            if index > 0:
                yield ", "
            yield from _array_pieces(row)
    else:
        step = _NUMBERS_AT_ONCE // max(row_size, 1)
        for start in range(0, len(array), step):
            if start > 0:
                yield ", "
            yield json.dumps(array[start : start + step].tolist())[1:-1]
    yield "]"


class _RefusedValueError(TypeError):
    """JSON can't hold a value; `names` lead to it, the nearest first."""

    def __init__(self, value: object) -> None:
        super().__init__(f"{type(value).__name__} isn't a type of JSON")
        self.names: list[str] = []


def plain_number(value: Any) -> Any:
    """Get a number of NumPy as Python's; None for any other value."""
    kind = getattr(getattr(value, "dtype", None), "kind", None)
    # a truth value, an integer or a float: a date in nanoseconds would give an integer too
    if kind in ("b", "i", "u", "f") and value.ndim == 0:
        plain = value.item()
        if isinstance(plain, (int, float)):  # a `longdouble` gives itself
            return plain
    return None


def is_numpy_number_type(cls: Any) -> bool:
    """Tell whether `cls` is the type of NumPy's numbers or truth values, or of some of them."""
    names = {base.__name__ for base in getattr(cls, "__mro__", ()) if base.__module__ == "numpy"}
    return not names.isdisjoint(("integer", "floating", "bool_", "bool"))


def is_array_type(cls: Any) -> bool:
    """Tell whether `cls` is NumPy's array: not a class made from it, such as a masked array."""
    return getattr(cls, "__module__", "") == "numpy" and cls.__name__ == "ndarray"


def is_number_array(value: Any) -> bool:
    """Tell whether `value` is an array of the numbers that JSON holds, with a dimension."""
    if not is_array_type(type(value)) or value.ndim == 0:
        return False
    # not a `longdouble`: `tolist` leaves its numbers to NumPy, also on Windows, where it is
    # no longer than Python's float
    return value.dtype.kind in ("b", "i", "u", "f") and value.dtype.char != "g"


def list_of_set(items: Iterable[Any]) -> list[Any]:
    """Get the items of a set in an order that depends on them only.

    A set's own order changes from one run to the next: the study would seem to have changed.
    """
    return sorted(items, key=repr)


def _savable(value: Any) -> Any:
    """Get what JSON holds for `value`, which it can't hold as it is."""
    if isinstance(value, (set, frozenset)):
        return list_of_set(map(_plain, value))
    return _number_or_refuse(value)


def _number_or_refuse(value: Any) -> Any:
    number = plain_number(value)
    if number is None:
        raise _RefusedValueError(value)
    return number


def _plain(data: Any) -> Any:
    """Get `data` with Python's numbers for NumPy's, keys included."""
    if data is None or isinstance(data, (str, int, float)):
        return data
    name: object = ""
    try:
        if isinstance(data, dict):
            plain = {}
            for name, value in data.items():
                is_plain = name is None or isinstance(name, (str, int, float))
                plain[name if is_plain else _number_or_refuse(name)] = _plain(value)
            return plain
        if isinstance(data, (list, tuple, set, frozenset)):
            items: list[Any] = []
            for value in data:
                name = len(items)
                items.append(_plain(value))
            return list_of_set(items) if isinstance(data, (set, frozenset)) else items
        if is_number_array(data):
            return data  # `_write_apart` takes it apart
    except _RefusedValueError as error:
        error.names.append(str(name))
        raise
    return _number_or_refuse(data)
