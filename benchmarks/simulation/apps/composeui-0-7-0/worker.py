"""Compute the points of a study: `study.compute` runs this program in a process of its own.

It takes the study as JSON and the number of its points already over. It writes a line per
point: its highest temperature and its error, as JSON.
"""

from __future__ import annotations

import json
import sys

import thermal
from study import sinks_of


def main() -> None:
    content, over = sys.argv[1:]
    for sink in sinks_of(content, int(over)):
        try:
            line = json.dumps((thermal.solve(sink, refinement=2).highest, ""))
        except ValueError as error:
            line = json.dumps((None, str(error)))
        print(line, flush=True)


if __name__ == "__main__":
    main()
