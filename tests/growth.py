"""Measure how a piece of work's time grows with its size, the same on a fast or a slow machine.

A time alone depends on the machine and on the other tests that run beside it. A ratio of
two times measured in turn does not: work that grows with its size takes about 4 times longer
on 4 times the size, work that grows with its square about 16 times.
"""

from __future__ import annotations

import timeit
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

#: how many times each work is timed: the shortest time is the one the least disturbed
_REPEATS = 7


def growth(
    make_work: Callable[[int], Callable[[], object]], size: int, *, factor: int = 4
) -> float:
    """Get how many times longer the work that `make_work` makes takes on `factor` times `size`.

    `make_work` prepares the work of a size, untimed, and gives the function to time.
    """
    small = make_work(size)
    large = make_work(factor * size)
    # each size in turn: other tests that keep the machine busy for a while slow both sizes,
    # not all the times of one size
    small_times: list[float] = []
    large_times: list[float] = []
    for _ in range(_REPEATS):
        small_times.append(timeit.timeit(small, number=1))
        large_times.append(timeit.timeit(large, number=1))
    return min(large_times) / min(small_times)
