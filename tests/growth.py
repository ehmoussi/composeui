"""Measure how a piece of work's time grows with its size, the same on a fast or a slow machine.

A time alone depends on the machine. A ratio of two times measured in turn depends much less:
work that grows with its size takes about 4 times longer on 4 times the size, work that grows
with its square about 16 times. The other tests that run beside it can still disturb it: see
`growth`.
"""

from __future__ import annotations

import statistics
import timeit
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

#: how many pairs of runs, a run of each size, give the ratio
_PAIRS = 7
#: the shortest timed run, in seconds: much longer than the time another program can hold the
#: processor. Runs of 0.05 s, beside bursts of work as long, gave up to 9.8 for work that grows
#: with its size.
_SHORTEST_RUN = 0.2


def growth(
    make_work: Callable[[int], Callable[[], object]], size: int, *, factor: int = 4
) -> float:
    """Get how many times longer the work that `make_work` makes takes on `factor` times `size`.

    `make_work` prepares the work of a size, untimed, and gives the function to time.
    """
    small = make_work(size)
    large = make_work(factor * size)
    # Each timed run calls its work as many times as makes it as long as the other size's, and
    # about `_SHORTEST_RUN` or more. Another worker interrupts a long run more often than a short
    # one: runs of 100 and 400 ms of work that grows with its size gave 6.5, not 4.
    # The shortest of 3 runs of each size: a disturbed one alone would make the timed runs too
    # short. A first large run of 58 ms, with 50 ms of wait for the processor, left runs of 24 ms.
    small_time = min(timeit.repeat(small, number=1, repeat=3))
    large_time = min(timeit.repeat(large, number=1, repeat=3))
    run = max(small_time, large_time, _SHORTEST_RUN)
    large_calls = max(1, round(run / large_time))
    # at most `factor` times as many: work that grows faster than its size fails anyway, and
    # matching its long runs only makes the failure slow
    small_calls = min(max(1, round(run / small_time)), factor * large_calls)
    # A pair is a run of each size, one after the other: other tests that keep the machine
    # busy for a while slow both. The median of the pairs' ratios leaves out a pair that a
    # moment of more or less load disturbed on one side only: the ratio of the shortest runs
    # of each size took such a moment, and measured up to 7.4 for work that grows with its size.
    ratios: list[float] = []
    for _ in range(_PAIRS):
        small_run = timeit.timeit(small, number=small_calls) / small_calls
        large_run = timeit.timeit(large, number=large_calls) / large_calls
        ratios.append(large_run / small_run)
    return statistics.median(ratios)
