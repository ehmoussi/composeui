"""Read JSON that the app didn't write itself, and write what a study holds."""

from __future__ import annotations

import array
import hashlib
import itertools
import json
import math
import operator
import re
import uuid
from typing import TYPE_CHECKING, Any, NamedTuple

from composeui.core._files import go_on

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator, Sequence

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
    """The error of a field whose value a study can't hold, or that Open would refuse.

    Its message names the field.
    """


def write_json(data: Any, *, outer: int = 0, check: Callable[[], None] = go_on) -> str:
    """Write what a study holds as JSON; raise `UnsavableStateError` for a value it can't hold.

    A number of NumPy, such as the `int64` that `argmax` gives, is written as Python's, a set as a
    list (`list_of_set`), and an array of numbers as lists. The error leaves out the first `outer`
    names that lead to the value, which aren't fields. `check` is called before each part of a
    large study: what it raises stops the write.
    """
    pieces: list[str] = []
    for piece in _write_apart(data, outer, check):
        if isinstance(piece, str):
            pieces.append(piece)
        else:
            for text in _array_pieces(piece):
                check()
                pieces.append(text)
    return "".join(pieces)


def digest_json(data: Any, *, check: Callable[[], None] = go_on) -> str:
    """Get a digest of what `write_json` writes of `data`.

    From the bytes of its arrays, and of its long lists of floats, not from their text, which takes
    50 times longer to write. `check` is called as by `write_json`.
    """
    digest = hashlib.blake2b(digest_size=16)
    for piece in _write_apart(data, 0, check, digests=True):
        if isinstance(piece, str):
            digest.update(piece.encode())
        elif isinstance(piece, array.array):
            digest.update(piece)
        else:
            digest.update(f"\0{piece.dtype.str}{piece.shape}\0".encode())
            digest.update(piece.tobytes())
    return digest.hexdigest()


def _write_apart(
    data: Any, outer: int, check: Callable[[], None], *, digests: bool = False
) -> list[Any]:
    """Write `data` as JSON without its arrays of numbers: the texts around them, and the arrays.

    With `digests`, each part of a long list that holds floats only is an `array.array`.
    """
    # which no text of the app holds. Made once: it is a call of the system, which lets go of
    # Python's lock for an instant. Made for each part, the window's thread never got the lock
    mark = uuid.uuid4().hex
    try:
        try:
            return _pieces(data, mark, check, digests=digests)
        except (TypeError, ValueError, RecursionError):
            # a value that JSON can't hold, or a key of NumPy, which `default` never gets
            return _pieces(_plain(data), mark, check, digests=digests)
    except _RefusedValueError as error:
        path = ".".join(reversed(error.names[: len(error.names) - outer]))
        msg = f"{path} can't be saved: {error}"
        raise UnsavableStateError(msg) from error
    except (ValueError, RecursionError) as error:  # it holds itself, or is nested too deep
        msg = f"the study can't be saved: {error}"
        raise UnsavableStateError(msg) from error


#: how many values `json.dumps` writes at once, those of the lists and objects inside included.
#: Python runs no other thread meanwhile: a million numbers at once froze the window for 450 ms
_VALUES_AT_ONCE = 5_000
_CONTAINERS = (dict, list, tuple)


class _Part(NamedTuple):
    """Some items of a list, or some pairs of an object, still to write."""

    items: Sequence[Any]
    is_object: bool
    #: the lists and the objects that hold them
    depth: int


def _pieces(
    data: Any, mark: str, check: Callable[[], None], *, digests: bool
) -> list[str | array.array[float] | Any]:
    """Get the texts and the arrays that make the JSON of `data`, in their order.

    `mark` stands for an array in the text of what holds it, until then.
    """
    pieces: list[Any] = []
    # a stack, not calls: a tree can be as deep as Python's calls
    left: list[_Part | str] = [_Part([data], is_object=False, depth=0)]
    while len(left) > 0:
        part = left.pop()
        if isinstance(part, str):
            pieces.append(part)
            continue
        check()
        items, is_object, depth = part
        values = [value for _, value in items] if is_object else items
        if _is_short(values):
            floats = _floats(items) if digests and not is_object else None
            if floats is None:
                pieces.extend(_dumped(dict(items) if is_object else items, mark))
            else:
                pieces.extend((f"\0{len(floats)}\0", floats))
        elif len(items) > 1:
            size = min(_VALUES_AT_ONCE, (len(items) + 1) // 2)
            for start in reversed(range(0, len(items), size)):
                left.extend((_Part(items[start : start + size], is_object, depth), ", "))
            left.pop()  # no comma before the first
        else:
            if depth > MAX_NESTING:  # or it holds itself
                msg = "it is nested too deep"
                raise RecursionError(msg)
            (value,) = values
            name = json.dumps({items[0][0]: 0})[1:-2] if is_object else ""
            if isinstance(value, dict):
                pieces.append(name + "{")
                left.extend(("}", _Part([*value.items()], is_object=True, depth=depth + 1)))
            else:
                pieces.append(name + "[")
                left.extend(("]", _Part(value, is_object=False, depth=depth + 1)))
    return pieces


def _is_short(values: Sequence[Any]) -> bool:
    """Tell whether `values`, with all that they hold, are few enough to write at once."""
    count = len(values)
    # in C for each level, as far as possible: a table has as many lists as rows
    while count <= _VALUES_AT_ONCE:
        kinds = {*map(type, values)}
        if kinds.isdisjoint(_CONTAINERS):
            return True
        held = values
        if not kinds.issubset(_CONTAINERS):
            held = [value for value in values if type(value) in _CONTAINERS]
        count += sum(map(len, held))
        if count <= _VALUES_AT_ONCE:
            lists = [value.values() if type(value) is dict else value for value in held]
            values = [*itertools.chain.from_iterable(lists)]
    return False


def _dumped(items: Any, mark: str) -> list[Any]:
    """Write a list or an object without its brackets: the texts, and the arrays between them."""
    arrays: list[Any] = []

    def savable(value: Any) -> Any:
        if is_number_array(value):
            arrays.append(value)
            return mark
        return _savable(value)

    first, *texts = json.dumps(items, default=savable)[1:-1].split(f'"{mark}"')
    return [first, *itertools.chain.from_iterable(zip(arrays, texts))]


def _floats(items: Sequence[Any]) -> array.array[float] | None:
    """Get the items as an array if they all are floats, NumPy's too; else None."""
    kinds = {*map(type, items)}
    if kinds != {float}:
        if not all(kind is float or is_numpy_number_type(kind) for kind in kinds):
            return None
        items = [value if type(value) is float else plain_number(value) for value in items]
        if {*map(type, items)} != {float}:
            return None
    # the text of each NaN is the same, not its bytes
    return None if math.isnan(sum(items)) else array.array("d", items)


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


def as_read(data: Any) -> Any:
    """Get `data` as `read_json` gives it from what `write_json` writes, without the text.

    Raises a `TypeError` for a value that `write_json` refuses.
    """
    if type(data) is list and _SCALARS.issuperset(map(type, data)):  # in C: it can hold a million
        return data.copy()
    if data is None or isinstance(data, (str, int, float)):
        return data
    if isinstance(data, dict):
        names: Iterable[str] = data
        if not {str}.issuperset(map(type, data)):
            # one by one: 1 and "1" are two keys of the text, whose last one is read
            held_names = json.loads(json.dumps([{key: 0} for key in _plain(dict.fromkeys(data))]))
            names = [key for held in held_names for key in held]
        return dict(zip(names, map(as_read, data.values())))
    if isinstance(data, (set, frozenset)):
        return list_of_set(map(as_read, data))
    if isinstance(data, (list, tuple)):
        return [as_read(value) for value in data]
    return data.tolist() if is_number_array(data) else _number_or_refuse(data)


_SCALARS = frozenset((str, int, float, bool, type(None)))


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
