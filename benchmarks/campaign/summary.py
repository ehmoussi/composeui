# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy"]
# ///
"""Print the median and the slowest twentieth of each number of a file of `measure.py`."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

#: numbers about the machine or the page, not times
OTHERS = {"load", "free_cpus", "server_cpus", "page_mib", "worked_s", "decided"}


def describe(times: list[float | None]) -> str:
    """Give the median, the slowest twentieth, and how many failed: a failure has no time."""
    done = [one for one in times if one is not None]
    failed = len(times) - len(done)
    text = f"{np.median(done):.0f} / {np.percentile(done, 95):.0f}" if done else "none"
    return text + (f" ({failed} of {len(times)} failed)" if failed else "")


def summarize(line: dict[str, Any]) -> list[str]:
    title = [str(line.get(name)) for name in ("part", "app", "size", "network", "users")]
    text = [" ".join(title)]
    for name, value in line.items():
        if name in {"drag", "drag_disturbed"}:
            for one in value:
                delays, changes = describe(one["delays_ms"]), f"{one['changes_per_s']:.0f}"
                late = f"the script late by {one['hand_late_ms']:.0f}"
                text.append(f"  {name}: {delays} ms, {changes} changes a second, {late}")
        elif name.endswith("_ms") and isinstance(value, list):
            text.append(f"  {name}: {describe(value)}")
        elif value not in ({}, [], None) and (
            name in OTHERS or name in {"failed", "errors"} or line["part"] == "floor"
        ):
            text.append(f"  {name}: {value}")
    return text


def main() -> None:
    for line in Path(sys.argv[1]).read_text().splitlines():
        print("\n".join(summarize(json.loads(line))))  # noqa: T201 (a script)


if __name__ == "__main__":
    main()
