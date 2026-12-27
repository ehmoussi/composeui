"""A study: the heat sinks that it computes, and what is known of their temperatures.

This module knows no view. `worker.py` computes the points in a process of its own.
"""

from __future__ import annotations

import csv
import enum
import io
import itertools
import json
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

import attrs
import numpy as np

from thermal import HeatSink

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    import composeui as cui

WORKER = Path(__file__).with_name("worker.py")
LIMIT = 90.0  # °C
MOST_POINTS = 2000
#: the most values that a field takes: the fins' duplicates are dropped after they are made
MOST_VALUES = 10_000
#: seconds between two reports of a study that runs
REPORT_PERIOD = 1.0


@attrs.frozen
class Limits:
    """The values that a field accepts: over `low`, or from it, up to `high`."""

    low: float
    high: float
    is_low_accepted: bool = False

    def check(self, value: float | None) -> str | None:
        """Tell why `value` is refused, or None."""
        if value is not None:
            is_low = self.is_low_accepted and value == self.low
            if is_low or self.low < value <= self.high:
                return None
        start = "From" if self.is_low_accepted else "Over"
        return f"{start} {self.low:g}, up to {self.high:,g}"


POSITIVE = Limits(0, 10_000)
LIMITS = {
    "fin_count": Limits(1, 200, is_low_accepted=True),
    "air_temperature": Limits(-273.15, 10_000),
}
COUNT_LIMITS = Limits(2, MOST_VALUES, is_low_accepted=True)


def limits_of(name: str) -> Limits:
    """Get the limits of a field of `HeatSink`."""
    return LIMITS.get(name, POSITIVE)


class Input(enum.Enum):
    """An input that a study can vary: its value is its field of `HeatSink`."""

    FINS = "fin_count"
    FIN_THICKNESS = "fin_thickness"
    FIN_HEIGHT = "fin_height"
    AIR_SPEED = "air_speed"
    AIR_TEMPERATURE = "air_temperature"
    POWER = "power"


#: the name and the unit of each input
INPUT_NAMES = {
    Input.FINS: ("Fins", ""),
    Input.FIN_THICKNESS: ("Fin thickness", "mm"),
    Input.FIN_HEIGHT: ("Fin height", "mm"),
    Input.AIR_SPEED: ("Air speed", "m/s"),
    Input.AIR_TEMPERATURE: ("Air temperature", "°C"),
    Input.POWER: ("Power", "W"),
}


def label_of(varied: Input) -> str:
    """Get the label of an input, such as "Power (W)"."""
    name, unit = INPUT_NAMES[varied]
    return f"{name} ({unit})" if unit else name


def value_text(varied: Input, value: float) -> str:
    """Write a value of an input, such as "Fin thickness 0.5 mm"."""
    name, unit = INPUT_NAMES[varied]
    return f"{name} {value:g} {unit}".rstrip()


@attrs.frozen
class Variation:
    """What the user asks of an input that varies; a field left empty is None."""

    varied: Input
    low: float | None
    high: float | None
    count: int | None

    def values(self, place: str) -> tuple[float, ...]:
        """Get the values, or raise a `ValueError` that says what is wrong in the fields.

        `place` starts the fields' labels: "First" or "Second".
        """
        limits = limits_of(self.varied.value)
        for name, value in (("from", self.low), ("to", self.high)):
            if (problem := limits.check(value)) is not None:
                msg = f"{place} {name}: {problem}"
                raise ValueError(msg)
        if (problem := COUNT_LIMITS.check(self.count)) is not None:
            msg = f"{place} values: {problem}"
            raise ValueError(msg)
        assert self.low is not None
        assert self.high is not None
        assert self.count is not None
        if self.low >= self.high:
            msg = f'"{place} from" must be under "{place} to"'
            raise ValueError(msg)
        values = np.linspace(self.low, self.high, self.count)
        if self.varied is Input.FINS:
            values = np.unique(np.round(values))
        if len(values) < 2:
            msg = f"{place} input: the study needs 2 different numbers of fins or more"
            raise ValueError(msg)
        return tuple(values.tolist())


class PointState(enum.Enum):
    WAITING = "Waiting"
    DONE = "Done"
    FAILED = "Failed"


@attrs.frozen
class Outcome:
    """What the model gives for a point: its highest temperature, or an error."""

    highest: float | None
    error: str = ""


@attrs.frozen
class Point:
    """A row of the results."""

    number: int
    first: float
    second: float | None  # None in a study of one input
    highest: float | None = None
    state: PointState = PointState.WAITING
    error: str = ""


@attrs.frozen
class Study:
    """Every combination of the values of one or two inputs of `sink`."""

    sink: HeatSink
    inputs: tuple[Input, ...]
    axes: tuple[tuple[float, ...], ...]

    @classmethod
    def plan(cls, sink: HeatSink, first: Variation, second: Variation | None) -> Study:
        """Make the study that the user asks, or raise a `ValueError` that says why not."""
        if second is not None and second.varied is first.varied:
            msg = "The two inputs are the same"
            raise ValueError(msg)
        inputs, axes = [first.varied], [first.values("First")]
        if second is not None:
            inputs.append(second.varied)
            axes.append(second.values("Second"))
        study = cls(sink, tuple(inputs), tuple(axes))
        if study.total > MOST_POINTS:
            msg = f"The study has {study.total:,} points: {MOST_POINTS:,} at most"
            raise ValueError(msg)
        return study

    @property
    def total(self) -> int:
        """Get the number of points."""
        total = 1
        for axis in self.axes:
            total *= len(axis)
        return total

    def points(self, outcomes: Sequence[Outcome]) -> list[Point]:
        """Get every point, the first ones with their outcome."""
        points = []
        over = itertools.chain(outcomes, itertools.repeat(None))
        for number, (values, outcome) in enumerate(
            zip(itertools.product(*self.axes), over, strict=False), 1
        ):
            first, second = values if len(values) > 1 else (values[0], None)
            if outcome is None:
                points.append(Point(number, first, second))
            else:
                state = PointState.FAILED if outcome.highest is None else PointState.DONE
                points.append(Point(number, first, second, outcome.highest, state, outcome.error))
        return points

    def csv(self, outcomes: Sequence[Outcome]) -> bytes:
        """Write every point as a CSV file, in order."""
        text = io.StringIO(newline="")
        writer = csv.writer(text)
        names = [varied.value for varied in self.inputs]
        writer.writerow(["point", *names, "highest", "state", "error"])
        for point in self.points(outcomes):
            values = (point.first, point.second)[: len(names)]
            writer.writerow([point.number, *values, point.highest, point.state.value, point.error])
        return text.getvalue().encode()

    def to_json(self) -> str:
        """Write what the worker needs."""
        names = [varied.value for varied in self.inputs]
        return json.dumps({"sink": attrs.asdict(self.sink), "names": names, "axes": self.axes})


def sinks_of(content: str, over: int) -> Iterator[HeatSink]:
    """Get the heat sinks of the study that `Study.to_json` wrote, without the first `over`."""
    study: dict[str, Any] = json.loads(content)
    for values in itertools.islice(itertools.product(*study["axes"]), over, None):
        yield HeatSink(**(study["sink"] | dict(zip(study["names"], values, strict=True))))


def compute(job: cui.Job[None, list[Outcome]], study: Study, over: int) -> None:
    """Compute the points of `study` after the first `over`, and report them once a second.

    A process computes them, one after another. Canceling the job stops it.
    """
    outcomes: list[Outcome] = []
    errors: list[str] = []
    unfinished = ""  # a line whose end is still to come
    reported = 0.0

    def report() -> None:
        nonlocal outcomes, reported
        if outcomes:
            batch, outcomes, reported = outcomes, [], time.monotonic()
            job.report_progress(batch)

    def read(text: str) -> None:
        nonlocal unfinished
        *lines, unfinished = (unfinished + text).split("\n")
        outcomes.extend(Outcome(*json.loads(line)) for line in lines)
        if time.monotonic() - reported >= REPORT_PERIOD:
            report()

    command = [sys.executable, str(WORKER), study.to_json(), str(over)]
    try:
        code = job.run_program(command, on_output=read, on_errors=errors.append)
    finally:
        report()  # also the points computed since the last report of a study that is stopped
    if code != 0:
        msg = f"The computation stopped with the code {code}: {''.join(errors).strip()}"
        raise ChildProcessError(msg)
