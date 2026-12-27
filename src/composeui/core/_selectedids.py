"""The ids of the rows selected in a large table, kept as ranges of its rows."""

from __future__ import annotations

import array
import contextlib
from bisect import bisect_left
from collections.abc import Iterable, Iterator, Sequence
from itertools import chain, compress
from typing import Any, NamedTuple, Optional, Union, overload

from typing_extensions import override

#: as many ids are searched in a set, small then; more take less memory another way
_IN_A_SET = 100_000
#: more parts, such as one for each click, are joined in one: a search reads each part
_MOST_PARTS = 64
#: the ids read at once from a part
_READ = 4_096


def compact_ids(ids: Iterable[Any]) -> Sequence[Any]:
    """Keep integer ids in an `array` (8 bytes each), any other ids in a list."""
    if isinstance(ids, array.array) and ids.typecode == "q":
        return ids  # e.g. `SqliteSource`'s, read into one: no copy
    if not isinstance(ids, Sequence):
        ids = list(ids)
    # not of a subclass of int, such as a bool, which would be lost; the first tells for most tables
    if len(ids) > 0 and type(ids[0]) is int and set(map(type, ids)) == {int}:
        with contextlib.suppress(OverflowError):
            return array.array("q", ids)
    return list(ids)


class _Part(NamedTuple):
    """The ids of `ids` from `start` to `stop` (excluded)."""

    #: a table's whole order, shared with it, or ids of the part's own; never changed
    ids: Sequence[Any]
    start: int
    stop: int

    def read(self) -> Iterator[Sequence[Any]]:
        """Get the ids, some at a time: a slice copies them."""
        for start in range(self.start, self.stop, _READ):
            yield self.ids[start : min(start + _READ, self.stop)]


class SelectedIds(Sequence[Any]):
    """The ids of a large table's selected rows, in the order they were selected.

    Read as a list, it never changes. It keeps where each range of rows starts and stops in the
    table's order, not each id: a million rows selected with Shift+click take a few bytes, and
    70 MB in a list and a set. A search of many ids (`in`) makes an index: 8 bytes
    for each integer id, a set for the others.
    `list(ids)` makes a list of them.
    """

    __slots__ = ("_apart", "_index", "_length", "_marked", "_parts", "_was_searched")

    def __init__(
        self,
        ids: Iterable[Any] = (),
        *,
        parts: Optional[Iterable[_Part]] = None,
        apart: Optional[tuple[Sequence[Any], SelectedIds]] = None,
        marked: Optional[tuple[Sequence[Any], bytes]] = None,
    ) -> None:
        """Keep `ids`, or those of `parts`, with what a selection made from another knows."""
        if parts is None:
            own = compact_ids(ids)
            # an array of the app's, which could change it: a copy
            parts = [_Part(own[:] if own is ids else own, 0, len(own))]
        self._parts = tuple(part for part in parts if part.start < part.stop)
        self._length = sum(part.stop - part.start for part in self._parts)
        #: the ids to search: sorted integers, or a set; None until `in` needs it
        self._index: Optional[Union[array.array[int], frozenset[Any]]] = None
        #: more ids than `_IN_A_SET` were searched once, without an index
        self._was_searched = False
        #: an order, and a byte for each of its rows: 1 for one selected
        # none for no id: they would keep an old order
        self._marked = marked if self._length > 0 else None
        #: an order, and the ids that no range of it holds
        self._apart = apart
        if len(self._parts) > _MOST_PARTS:
            self._keep_marks()
            self._join_parts()

    @classmethod
    def of(cls, ids: Iterable[Any]) -> SelectedIds:
        """Get `ids` themselves if they are `SelectedIds`, which never change, else keep them."""
        return ids if isinstance(ids, SelectedIds) else cls(ids)

    @override
    def __len__(self) -> int:
        return self._length

    @override
    def __iter__(self) -> Iterator[Any]:
        return chain.from_iterable(chain.from_iterable(part.read() for part in self._parts))

    @overload
    def __getitem__(self, index: int) -> Any: ...
    @overload
    def __getitem__(self, index: slice) -> list[Any]: ...
    @override
    def __getitem__(self, index: Union[int, slice]) -> Any:
        if isinstance(index, slice):
            positions = range(*index.indices(self._length))
            if len(positions) > _READ:
                return list(self)[index]
            return [self[position] for position in positions]
        position = index + self._length if index < 0 else index
        if position >= 0:
            for ids, start, stop in self._parts:
                if position < stop - start:
                    return ids[start + position]
                position -= stop - start
        msg = "selected id index out of range"
        raise IndexError(msg)

    @override
    def __contains__(self, row_id: object) -> bool:
        if self._index is None:
            if self._length <= _IN_A_SET:
                self._index = frozenset(self)
            elif not self._was_searched:
                # sorting them takes longer than one search, and pays from the next ones
                self._was_searched = True
                return any(row_id in ids for part in self._parts for ids in part.read())
            else:
                own = self._own_ids()
                is_integers = isinstance(own, array.array)
                self._index = array.array("q", sorted(own)) if is_integers else frozenset(own)
        if isinstance(self._index, frozenset):
            return row_id in self._index
        searched: Any = row_id
        try:
            place = bisect_left(self._index, searched)
        except TypeError:  # an id of another type
            return False
        return place < self._length and self._index[place] == row_id

    @override
    def __eq__(self, other: object) -> bool:
        if self is other:
            return True
        if not isinstance(other, (SelectedIds, list)):
            return NotImplemented
        return len(self) == len(other) and list(self) == list(other)

    __hash__ = None  # type: ignore[assignment]  # as a list, which it equals

    def __add__(self, other: Iterable[Any]) -> list[Any]:
        return [*self, *other]

    def __radd__(self, other: Iterable[Any]) -> list[Any]:
        return [*other, *self]

    @override
    def __repr__(self) -> str:
        return repr(list(self))

    def _own_ids(self) -> Sequence[Any]:
        """Get the ids in an array or a list, that of the only part if it's whole."""
        if len(self._parts) == 1 and len(self._parts[0].ids) == self._length:
            return self._parts[0].ids
        if len(self._parts) > 0 and all(isinstance(p.ids, array.array) for p in self._parts):
            own = array.array("q")
            for ids, start, stop in self._parts:
                own.extend(ids[start:stop])
            return own
        return compact_ids(self)

    def release_order(self, new: Sequence[Any]) -> None:
        """Keep the ids apart from the table's order, which `new` replaces, to free that one."""
        self._join_parts()
        if self._marked is not None and self._marked[0] is not new:
            self._marked = None

    def _keep_marks(self) -> None:
        """Mark the rows from what is known, before their ranges are lost: no pass over them."""
        if self._apart is None or self._length <= _IN_A_SET:
            return
        order, apart = self._apart
        marks = bytearray(len(order)) if len(apart) == 0 else apart.known_marks(order)
        if marks is None:
            return
        for ids, start, stop in self._parts:
            if ids is order:
                marks[start:stop] = b"\x01" * (stop - start)
        self._marked = (order, bytes(marks))

    def _join_parts(self) -> None:
        own = self._own_ids()
        # the index stays right: the ids are the same
        self._parts = (_Part(own, 0, len(own)),) if len(own) > 0 else ()
        self._apart = None

    def holds(self, order: Sequence[Any], position: int) -> bool:
        """Tell whether the row at `position` of `order` is selected, at once for a range."""
        is_apart = False
        for ids, start, stop in self._parts:
            if ids is not order:
                is_apart = True
            elif start <= position < stop:
                return True
        if not is_apart:
            return False
        apart = self._apart_from(order)
        if len(apart) <= _IN_A_SET:
            return order[position] in apart
        return apart.marks(order)[position] == 1

    def _apart_from(self, order: Sequence[Any]) -> SelectedIds:
        """Get those that no range of `order` holds: all of them, unless rows of it were added."""
        known = self._apart  # read once: a job may order the rows meanwhile, on its thread
        return self if known is None or known[0] is not order else known[1]

    def marks(self, order: Sequence[Any]) -> bytes:
        """Get a byte for each row of `order`: 1 for one selected."""
        known = self._marked  # read once, as in `_apart_from`
        if known is None or known[0] is not order:
            known = self._marked = (order, bytes(map(frozenset(self).__contains__, order)))
        return known[1]

    def known_marks(self, order: Sequence[Any]) -> Optional[bytearray]:
        """Get a copy of `marks`, to change; None if they aren't made yet."""
        known = self._marked
        return bytearray(known[1]) if known is not None and known[0] is order else None

    def with_rows(self, order: Sequence[Any], first: int, stop: int) -> SelectedIds:
        """Select the rows of `order` from `first` to `stop` (excluded) too, after the others.

        Itself if all are selected.
        """
        gaps = [(first, stop)]
        for start, end in sorted((p.start, p.stop) for p in self._parts if p.ids is order):
            low, high = gaps.pop()
            if end <= low or start >= high:
                gaps.append((low, high))
                continue
            if start > low:
                gaps.append((low, start))
            gaps.append((end, high))
        added = [_Part(order, low, high) for low, high in gaps if low < high]
        apart = self._apart_from(order)
        if len(apart) > 0:
            added = _without_ids(added, apart)
        if len(added) == 0:
            return self
        parts = list(self._parts)
        if len(parts) > 0 and parts[-1].ids is order and parts[-1].stop == added[0].start:
            added[0] = _Part(order, parts.pop().start, added[0].stop)
        parts += added
        # those apart stay the same, with their marks
        return SelectedIds(parts=parts, apart=(order, apart))

    def without_rows(self, order: Sequence[Any], first: int, stop: int) -> SelectedIds:
        """Deselect the rows of `order` from `first` to `stop` (excluded). Itself if none is."""
        kept: list[_Part] = []
        removed: Optional[SelectedIds] = None
        for part in self._parts:
            if part.ids is order:
                kept.append(_Part(order, part.start, min(part.stop, max(first, part.start))))
                kept.append(_Part(order, max(part.start, min(stop, part.stop)), part.stop))
            else:
                if removed is None:
                    removed = SelectedIds(parts=[_Part(order, first, stop)])
                kept.extend(_without_ids([part], removed))
        # those apart keep their marks too: the next paint makes no pass over the table
        marks = self._apart_from(order).known_marks(order)
        if marks is not None:
            marks[first:stop] = bytes(stop - first)
        marked = None if marks is None else (order, bytes(marks))
        apart = SelectedIds(parts=[part for part in kept if part.ids is not order], marked=marked)
        if len(apart) == sum(part.stop - part.start for part in kept):
            left = apart
        else:
            left = SelectedIds(parts=kept, apart=(order, apart))
        return self if len(left) == len(self) else left

    def among(self, order: Sequence[Any]) -> SelectedIds:
        """Get those that `order` has, in the same order. Itself if it has all."""
        if self._length == 0:
            return self
        if self._length <= _IN_A_SET:
            found = frozenset(self).intersection(order)
            if len(found) == self._length:
                return self
            return SelectedIds(row_id for row_id in self if row_id in found)
        marks = self.marks(order)  # kept, to show the rows
        count = marks.count(1)
        if count == self._length:
            return self
        shown = frozenset(compress(order, marks))
        kept = (row_id for row_id in self if row_id in shown)
        return SelectedIds(kept, marked=(order, marks))

    def in_order_of(self, order: Sequence[Any]) -> list[_Part]:
        """Get the parts of `order` or of ids apart that hold the ids it has, in its order."""
        if all(part.ids is order for part in self._parts):
            return sorted(self._parts, key=lambda part: part.start)
        selected = frozenset(self)
        own = compact_ids(row_id for row_id in order if row_id in selected)
        return [_Part(own, 0, len(own))]


def _without_ids(parts: Iterable[_Part], removed: SelectedIds) -> list[_Part]:
    """Cut the ids of `removed` out of `parts`."""
    # searched for each id of `parts`: a set, for as long as this takes
    ids = frozenset(removed)
    kept: list[_Part] = []
    for part in parts:
        start, read = part.start, part.start
        for some in part.read():
            cuts = ids.intersection(some)
            if len(cuts) > 0:
                for position, row_id in enumerate(some, read):
                    if row_id in cuts:
                        kept.append(_Part(part.ids, start, position))
                        start = position + 1
            read += len(some)
        kept.append(_Part(part.ids, start, part.stop))
    return [part for part in kept if part.start < part.stop]
