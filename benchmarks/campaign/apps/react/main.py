"""The server of the campaign explorer: the runs, their curves, the decisions, and the page."""

from __future__ import annotations

import gzip
import hashlib
import os
from collections.abc import AsyncIterator
from dataclasses import dataclass
from enum import IntEnum
from pathlib import Path
from typing import Annotated

import numpy as np
from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Request, Response, WebSocket
from fastapi.middleware.gzip import GZipMiddleware
from pydantic import BaseModel

from campaign import INPUTS, RESULTS, TIMES, Campaign, load
from decisions import DecisionStore, Team

#: what a failed run has for a result. No value of the campaign is as high.
MISSING = 0xFFFF


class Size(IntEnum):
    """The number of runs of a campaign, which names it in the addresses."""

    SMALL = 5_000
    LARGE = 50_000


@dataclass
class Shared:
    """What all the pages share."""

    campaigns: dict[Size, Campaign]
    packed: dict[Size, PackedRuns]
    teams: dict[Size, Team]


@dataclass(frozen=True)
class PackedRuns:
    content: bytes
    etag: str


class Curve(BaseModel):
    """The warm-up of a run."""

    times: list[float]
    temperatures: list[float]


def pack_runs(campaign: Campaign) -> PackedRuns:
    """Pack the columns, one after another, in the order of the table.

    Each value is an integer of 16 bits, in units of the last decimal of its column: this is exact,
    and four times smaller than numbers of 64 bits.
    """
    decimals = [one[2] for one in INPUTS.values()] + list(RESULTS.values())
    columns = [
        np.where(np.isnan(values), MISSING, np.round(values * 10**places)).astype("<u2").tobytes()
        for values, places in zip(campaign.columns.values(), decimals, strict=True)
    ]
    content = gzip.compress(b"".join(columns), mtime=0)
    return PackedRuns(content, f'"{hashlib.sha256(content).hexdigest()[:16]}"')


async def load_shared() -> AsyncIterator[Shared]:
    """Load both campaigns when the server starts, and close the decisions when it stops."""
    with DecisionStore(Path(os.environ.get("DATA", "data")) / "decisions.sqlite") as store:
        campaigns = {size: load(f"{size:,} runs") for size in Size}
        yield Shared(
            campaigns=campaigns,
            packed={size: pack_runs(campaign) for size, campaign in campaigns.items()},
            teams={size: Team(store, size) for size in Size},
        )


SharedDep = Annotated[Shared, Depends(load_shared, scope="lifespan")]

api = APIRouter(prefix="/api/campaigns/{size}")


@api.get("/runs")
async def get_runs(
    size: Size, shared: SharedDep, if_none_match: Annotated[str | None, Header()] = None
) -> Response:
    """Give the inputs and the results of all the runs."""
    packed = shared.packed[size]
    headers = {"ETag": packed.etag, "Cache-Control": "no-cache"}
    if if_none_match == packed.etag:
        return Response(status_code=304, headers=headers)
    headers["Content-Encoding"] = "gzip"
    return Response(packed.content, media_type="application/octet-stream", headers=headers)


# not `async`: it stands for the read of a file, which FastAPI then does in a thread
@api.get("/curves/{run}")
def get_curve(size: Size, run: int, shared: SharedDep) -> Curve:
    """Give the warm-up of a run."""
    if not 1 <= run <= size:
        raise HTTPException(404, f"There is no run {run}")
    temperatures = shared.campaigns[size].curve(run)
    if np.isnan(temperatures[0]):
        raise HTTPException(404, f"The run {run} failed")
    return Curve(times=TIMES.round(1).tolist(), temperatures=temperatures.tolist())


@api.websocket("/decisions")
async def share_decisions(websocket: WebSocket, size: Size, page: str, shared: SharedDep) -> None:
    """Take the decisions of a page, and tell it those of everyone."""
    await shared.teams[size].serve(websocket, page)


async def keep_assets(request: Request, response: Response) -> None:
    """Let the browser keep the files that have a hash of their content in their name."""
    if request.url.path.startswith("/assets/"):
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"


page = APIRouter(dependencies=[Depends(keep_assets)])
page.frontend("/", directory=Path(__file__).parent / "frontend" / "dist")

app = FastAPI(title="Campaign explorer")
app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=6)
app.include_router(api)
app.include_router(page)
