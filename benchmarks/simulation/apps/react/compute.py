"""What the worker processes run: they import this module and the model, not the web server."""

from __future__ import annotations

from typing import TypedDict

import thermal


class Result(TypedDict):
    """The highest temperature of a point, in °C, or the model's error."""

    highest: float | None
    error: str


def compute_point(inputs: dict[str, float]) -> Result:
    """Compute a point, from the fields of its `HeatSink`."""
    try:
        solution = thermal.solve(thermal.HeatSink(**inputs), refinement=2)
    except ValueError as error:
        return {"highest": None, "error": str(error)}
    return {"highest": solution.highest, "error": ""}
