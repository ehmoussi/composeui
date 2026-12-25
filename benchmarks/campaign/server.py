"""The memory and the CPU time of an app's server, for `measure.py`.

It comes from the measures of the study (`benchmarks/simulation/measure.py`).
"""

from __future__ import annotations

import contextlib
import os
from pathlib import Path

TICKS = os.sysconf("SC_CLK_TCK")
MIB = 1024 * 1024


def get_processes(root: int) -> list[int]:
    """Get the server's processes: `root` and all that descend from it."""
    parents = {}
    for folder in Path("/proc").iterdir():
        if folder.name.isdigit():
            with contextlib.suppress(OSError):
                stat = (folder / "stat").read_text().rpartition(")")[2].split()
                parents[int(folder.name)] = int(stat[1])
    found = [root]
    for process in found:
        found += [child for child, parent in parents.items() if parent == process]
    return found


def memory(root: int) -> float:
    """Get the PSS of the server's processes, in MiB."""
    total = 0
    for process in get_processes(root):
        with contextlib.suppress(OSError):
            for line in Path(f"/proc/{process}/smaps_rollup").read_text().splitlines():
                if line.startswith("Pss:"):
                    total += int(line.split()[1]) * 1024
    return total / MIB


def cpu(root: int) -> float:
    """Get the CPU time of the server's processes, in seconds, those that ended included."""
    total = 0
    for process in get_processes(root):
        with contextlib.suppress(OSError):
            stat = Path(f"/proc/{process}/stat").read_text().rpartition(")")[2].split()
            total += sum(int(ticks) for ticks in stat[11:15])  # its own, then its ended children's
    return total / TICKS
