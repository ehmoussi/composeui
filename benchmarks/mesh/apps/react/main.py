"""The server: the page, and the arrays that it draws, as raw numbers."""

from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import dataclass
from functools import cache, lru_cache
from pathlib import Path
from threading import Lock
from typing import TYPE_CHECKING, Annotated, Literal

import numpy as np
from fastapi import Depends, FastAPI, Query, Response
from fastapi.middleware.gzip import GZipMiddleware

from part import FIELDS, LAST_STEP, OUTER_RADIUS, SIZES, build
from surface import Surface, extract_surface

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from numpy.typing import NDArray

ARRAY = "application/octet-stream"

Size = Literal["Small", "Medium", "Large"]
Field = Literal["Von Mises stress (MPa)", "Axial stress (MPa)", "Displacement (mm)"]
Step = Annotated[int, Query(ge=0, le=LAST_STEP)]


@dataclass(frozen=True)
class Selection:
    """The hexahedra that a page shows, from its query parameters."""

    size: Size
    inner: bool = True
    outer: bool = True
    cut: Annotated[float | None, Query(ge=-OUTER_RADIUS, le=OUTER_RADIUS)] = None


Selected = Annotated[Selection, Depends()]


class ArrayResponse(Response):
    """Little-endian numbers. They never change: the browser keeps those that it has."""

    media_type = ARRAY

    def __init__(self, content: bytes) -> None:
        super().__init__(content, headers={"Cache-Control": "private, max-age=3600"})


get_part = cache(build)


@lru_cache(maxsize=LAST_STEP + 1)
def get_values(size: Size, field: Field, step: int) -> NDArray[np.float32]:
    return get_part(size).values(field, step)


@cache
def get_limits(size: Size, field: Field) -> tuple[float, float]:
    """Get what `Part.limits` gives, and leave the values of each step ready to encode."""
    steps = [get_values(size, field, step) for step in range(LAST_STEP + 1)]
    return float(min(step.min() for step in steps)), float(max(step.max() for step in steps))


_extracting = Lock()


def get_surface(selection: Selection) -> Surface:
    """Get a surface, made once also when several requests ask for it together."""
    with _extracting:
        return _extract(selection)


@lru_cache(maxsize=16)
def _extract(selection: Selection) -> Surface:
    groups = [group for group, is_on in enumerate((selection.inner, selection.outer)) if is_on]
    return extract_surface(get_part(selection.size), groups, selection.cut)


@lru_cache(maxsize=512)
def encode_values(selection: Selection, field: Field, step: int) -> bytes:
    values = get_surface(selection).pick(get_values(selection.size, field, step))
    return values.astype("<f4").tobytes()


@lru_cache(maxsize=128)
def encode_displacements(selection: Selection, step: int) -> bytes:
    moves = get_surface(selection).pick(get_part(selection.size).displacements(step))
    return moves.astype("<f4").tobytes()


@asynccontextmanager
async def prepare(_: FastAPI) -> AsyncIterator[None]:
    """Make what the pages open with, before the first one."""
    # the largest first: the last values stay in the cache of `get_values`
    for size in reversed(SIZES):
        for field in FIELDS:
            get_limits(size, field)
            for step in range(LAST_STEP + 1):
                encode_values(Selection(size), field, step)
    yield


app = FastAPI(lifespan=prepare)
# the arrays are left out: they would take longer to compress than to send
app.add_middleware(GZipMiddleware, exclude_content_types=(ARRAY, "font/woff2"))


@app.get("/api/limits")
def read_limits(size: Size) -> dict[Field, tuple[float, float]]:
    return {field: get_limits(size, field) for field in FIELDS}


@app.get("/api/surface")
def read_surface(selection: Selected) -> ArrayResponse:
    """Send three counts, then as many numbers: coordinates, triangles, ends of the outline."""
    surface = get_surface(selection)
    arrays = (surface.points, surface.triangles, surface.outline)
    counts = np.array([array.size for array in arrays], dtype="<u4")
    return ArrayResponse(b"".join(array.tobytes() for array in (counts, *arrays)))


@app.get("/api/edges")
def read_edges(selection: Selected) -> ArrayResponse:
    return ArrayResponse(get_surface(selection).edges.tobytes())


@app.get("/api/values")
def read_values(selection: Selected, field: Field, step: Step) -> ArrayResponse:
    return ArrayResponse(encode_values(selection, field, step))


@app.get("/api/displacements")
def read_displacements(selection: Selected, step: Step) -> ArrayResponse:
    return ArrayResponse(encode_displacements(selection, step))


app.frontend("/", directory=Path(__file__).parent / "web" / "dist")
