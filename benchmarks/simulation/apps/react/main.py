"""The web server: the built page, and a WebSocket per page, which is its session."""

from __future__ import annotations

import asyncio
import multiprocessing
from concurrent.futures import ProcessPoolExecutor
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.gzip import GZipMiddleware
from pydantic import TypeAdapter, ValidationError

from compute import Result, compute_point
from study import ContinueRequest, Request, RunRequest, StopRequest, Study, explain

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

REQUEST: TypeAdapter[Request] = TypeAdapter(Request)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[dict[str, Any]]:
    """Keep a pool of processes: the model holds the GIL, so threads would slow each other."""
    # forked from a small server that has imported the model, not from this process, which has
    # threads: a worker starts at once and shares the memory of NumPy
    context = multiprocessing.get_context("forkserver")
    context.set_forkserver_preload(["compute"])
    with ProcessPoolExecutor(mp_context=context) as pool:
        # start it now, not in the first study
        await asyncio.get_running_loop().run_in_executor(pool, compute_point, {})
        yield {"pool": pool}


app = FastAPI(title="Heat sink study", lifespan=lifespan)
app.add_middleware(GZipMiddleware)


@app.websocket("/api/session")
async def follow_session(websocket: WebSocket) -> None:
    """Run the studies of a page, one at a time, until it closes."""
    await websocket.accept()
    study: Study | None = None
    running: asyncio.Task[None] | None = None

    async def send_progress(status: str, results: list[Result]) -> None:
        await websocket.send_json({"type": "progress", "status": status, "results": results})

    try:
        async with asyncio.TaskGroup() as tasks:
            async for text in websocket.iter_text():
                try:
                    request = REQUEST.validate_json(text)
                except ValidationError as error:
                    await websocket.send_json({"type": "refused", "message": explain(error)})
                    continue
                is_running = running is not None and not running.done()
                match request:
                    case RunRequest() if not is_running:
                        study = Study(request)
                        await websocket.send_json(
                            {"type": "started", "inputs": study.inputs, "axes": study.axes}
                        )
                        running = tasks.create_task(study.run(websocket.state.pool, send_progress))
                    case ContinueRequest() if study and not is_running:
                        await send_progress("Running", [])
                        running = tasks.create_task(study.run(websocket.state.pool, send_progress))
                    case StopRequest() if study:
                        study.stop()
            if running:
                running.cancel()
    except* WebSocketDisconnect:
        pass  # the page closed while an update left


app.frontend("/", directory="frontend/dist")
