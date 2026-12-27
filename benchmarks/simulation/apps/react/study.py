"""A study: what the page asks for, its checks, and the loop that computes its points."""

from __future__ import annotations

import asyncio
import itertools
from typing import TYPE_CHECKING, Annotated, Literal, Self

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from compute import Result, compute_point

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable
    from concurrent.futures import Executor

MOST_POINTS = 2_000
#: seconds between two updates of the page
UPDATE_PERIOD = 1.0

Positive = Annotated[float, Field(gt=0, le=10_000)]


class Message(BaseModel):
    """A part of what the page sends, whose numbers are texts as the user typed them."""

    model_config = ConfigDict(allow_inf_nan=False)


class HeatSinkForm(Message):
    """The form: the fields of `thermal.HeatSink`."""

    conductivity: Positive
    width: Positive
    depth: Positive
    base_thickness: Positive
    fin_count: Annotated[int, Field(ge=1, le=200)]
    fin_thickness: Positive
    fin_height: Positive
    source_width: Positive
    power: Positive
    air_speed: Positive
    air_temperature: Annotated[float, Field(gt=-273.15, le=10_000)]


class VariedInput(Message):
    """An input that varies, and its values."""

    input: Literal[
        "fin_count", "fin_thickness", "fin_height", "air_speed", "air_temperature", "power"
    ]
    start: float = Field(alias="from")
    stop: float = Field(alias="to")
    count: int = Field(alias="values", ge=2, le=100_000)

    @model_validator(mode="after")
    def check_values(self) -> Self:
        if self.start >= self.stop:
            raise ValueError('"from" must be under "to"')
        if self.input == "fin_count":
            is_accepted, accepted = self.start >= 1 and self.stop <= 200, "1 to 200"
        else:
            low = -273.15 if self.input == "air_temperature" else 0
            is_accepted = self.start > low and self.stop <= 10_000
            accepted = f"over {low:g}, up to 10,000"
        if not is_accepted:
            raise ValueError(f'"from" and "to" are out of the range of this input: {accepted}')
        if len(self.compute_values()) < 2:
            raise ValueError("there are fewer than 2 different values")
        return self

    def compute_values(self) -> list[float]:
        values = np.linspace(self.start, self.stop, self.count)
        if self.input == "fin_count":
            values = np.unique(np.round(values))
        return values.tolist()


class RunRequest(Message):
    action: Literal["run"]
    form: HeatSinkForm
    first: VariedInput
    second: VariedInput | None

    @model_validator(mode="after")
    def check_points(self) -> Self:
        points = len(self.first.compute_values())
        if self.second:
            if self.first.input == self.second.input:
                raise ValueError("The two inputs are the same: choose another one")
            points *= len(self.second.compute_values())
        if points > MOST_POINTS:
            raise ValueError(f"The study has {points:,} points: the most is {MOST_POINTS:,}")
        return self


class StopRequest(Message):
    action: Literal["stop"]


class ContinueRequest(Message):
    action: Literal["continue"]


Request = Annotated[RunRequest | StopRequest | ContinueRequest, Field(discriminator="action")]


def explain(error: ValidationError) -> str:
    """Get what the user reads for the first problem, such as "First from: ..."."""
    problem = error.errors(include_url=False)[0]
    message = problem["msg"].removeprefix("Value error, ")
    field = " ".join(str(part) for part in problem["loc"][1:])
    return f"{field.capitalize()}: {message}" if field else message


class Study:
    """The points of a study, in their order, and the results of the first ones."""

    def __init__(self, request: RunRequest) -> None:
        varied = [request.first, *([request.second] if request.second else [])]
        self.inputs = [one.input for one in varied]
        self.axes = [one.compute_values() for one in varied]
        form = request.form.model_dump()
        self.points = [
            form | dict(zip(self.inputs, values, strict=True))
            for values in itertools.product(*self.axes)
        ]
        self.results: list[Result] = []
        self._is_stopping = False

    @property
    def is_finished(self) -> bool:
        return len(self.results) == len(self.points)

    def stop(self) -> None:
        """Let the current point end, and compute no other."""
        self._is_stopping = True

    async def run(
        self, pool: Executor, send: Callable[[str, list[Result]], Awaitable[None]]
    ) -> None:
        """Compute the points left; `send` gets the status and the new results, once a second."""
        self._is_stopping = False
        loop = asyncio.get_running_loop()
        sent, next_update = len(self.results), loop.time() + UPDATE_PERIOD
        while not (self.is_finished or self._is_stopping):
            point = self.points[len(self.results)]
            self.results.append(await loop.run_in_executor(pool, compute_point, point))
            if loop.time() >= next_update and not self.is_finished:
                await send("Running", self.results[sent:])
                sent, next_update = len(self.results), loop.time() + UPDATE_PERIOD
        await send("Finished" if self.is_finished else "Stopped", self.results[sent:])
