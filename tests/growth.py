"""Measure how a piece of work's time grows with its size, the same on a fast or a slow machine.

A time alone depends on the machine and on the other tests that run beside it. A ratio of
two times measured one after the other does not: work that grows with its size takes about
4 times longer on 4 times the size, work that grows with its square about 16 times.
"""

from __future__ import annotations

import timeit
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

#: how many times each work is timed: the shortest time is the one the least disturbed
_REPEATS = 7


def shortest_time(work: Callable[[], object]) -> float:
    """Get the shortest of several times of `work`, in seconds."""
    return min(timeit.repeat(work, number=1, repeat=_REPEATS))


def growth(make_work: Callable[[int], Callable[[], object]], size: int) -> float:
    """Get how many times longer the work that `make_work` makes takes on 4 times `size`.

    `make_work` prepares the work of a size, untimed, and gives the function to time.
    """
    small = make_work(size)
    large = make_work(4 * size)
    return shortest_time(large) / shortest_time(small)
