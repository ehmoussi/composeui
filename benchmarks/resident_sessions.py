"""Measure the web backend's events per second while many idle sessions stay in memory.

A Uvicorn server runs in a process of its own, with a main view of one text input. The client
opens the resident sessions one after another, then a number of them send input events at once,
each one as soon as its previous answer comes, for a fixed time. They send from several
processes, so that the server, not the client, sets the pace: each process's CPU is recorded.
The other sessions stay idle: they cost each request only what the session store does with them.

    uv run --extra web python benchmarks/resident_sessions.py \
        --output benchmarks/results/resident-sessions-<commit>.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import multiprocessing
import platform
import re
import socket
import statistics
import subprocess
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING

from composeui.core.application import WebSettings
from composeui.core.view import InputView, MainView, child, define_view

if TYPE_CHECKING:
    from multiprocessing.queues import Queue
    from multiprocessing.synchronize import Barrier

#: the input's address in the page, where its events go
_INPUT_POST = re.compile(r'data-cui="input"[^>]*hx-post="([^"]+)"')
#: what a browser sends from the app's own page: else a post is refused as cross-origin
_HEADERS = {"Sec-Fetch-Site": "same-origin"}


@define_view
class OneInputMainView(MainView):
    text: InputView = child(InputView)


def serve(port: int, sessions: int) -> None:
    import uvicorn  # noqa: PLC0415

    from composeui.webcore.webapplication import WebApplication  # noqa: PLC0415

    # sessions that never expire during a run, and room for them all
    settings = WebSettings(session_ttl=3600.0, max_sessions=sessions + 100)
    app = WebApplication(build_main_view=OneInputMainView, settings=settings)
    uvicorn.run(app.create_starlette_app(), port=port, log_level="warning")


def _free_port() -> int:
    with socket.socket() as connection:
        connection.bind(("127.0.0.1", 0))
        port: int = connection.getsockname()[1]
        return port


def _wait_ready(process: subprocess.Popen[bytes], port: int) -> None:
    # TCP only: an HTTP probe would make a session
    deadline = time.monotonic() + 60
    while True:
        with socket.socket() as connection:
            connection.settimeout(1)
            if connection.connect_ex(("127.0.0.1", port)) == 0:
                return
        if process.poll() is not None or time.monotonic() > deadline:
            message = "Benchmark server did not start"
            raise RuntimeError(message)
        time.sleep(0.05)


async def _open_sessions(url: str, count: int) -> list[tuple[dict[str, str], str]]:
    """Open `count` sessions; get each one's cookies and its input's address."""
    # the dev group's: httpx2 replaces httpx from Python 3.11
    if sys.version_info >= (3, 11):
        import httpx2 as httpx  # noqa: PLC0415
    else:
        import httpx  # noqa: PLC0415

    opened: list[tuple[dict[str, str], str]] = []
    async with httpx.AsyncClient(base_url=url, headers=_HEADERS) as client:
        for _ in range(count):
            client.cookies.clear()
            response = await client.get("/")
            response.raise_for_status()
            match = _INPUT_POST.search(response.text)
            assert match is not None, "no input in the page"
            opened.append((dict(client.cookies), match.group(1)))
    return opened


async def _send_events(
    url: str, active: list[tuple[dict[str, str], str]], seconds: float, ready: Barrier
) -> tuple[list[float], float]:
    """Send input events from each active session at once, for `seconds`.

    Get their latencies, and the share of a CPU that this process took meanwhile.
    """
    # the dev group's: httpx2 replaces httpx from Python 3.11
    if sys.version_info >= (3, 11):
        import httpx2 as httpx  # noqa: PLC0415
    else:
        import httpx  # noqa: PLC0415

    latencies: list[float] = []
    limits = httpx.Limits(max_connections=len(active))
    # made before the clock starts: each one loads its SSL context, in milliseconds
    clients = [
        (
            httpx.AsyncClient(
                base_url=url, headers=_HEADERS, cookies=cookies, limits=limits, timeout=60
            ),
            post,
        )
        for cookies, post in active
    ]
    # every process starts at once: their sum is the server's load
    await asyncio.get_running_loop().run_in_executor(None, ready.wait)
    cpu = time.process_time()
    end = time.monotonic() + seconds

    async def client_loop(client: httpx.AsyncClient, post: str) -> None:
        async with client:
            number = 0
            while time.monotonic() < end:
                number += 1
                start = time.perf_counter()
                response = await client.post(post, data={"value": str(number), "event": "input"})
                response.raise_for_status()
                latencies.append(time.perf_counter() - start)

    await asyncio.gather(*(client_loop(client, post) for client, post in clients))
    return latencies, (time.process_time() - cpu) / seconds


def _client_process(
    url: str,
    active: list[tuple[dict[str, str], str]],
    seconds: float,
    ready: Barrier,
    results: Queue[tuple[list[float], float]],
) -> None:
    """Send the events of one share of the active sessions; put what `_send_events` got."""
    results.put(asyncio.run(_send_events(url, active, seconds, ready)))


def measure(sessions: int, clients: int, seconds: float, processes: int) -> dict[str, float]:
    """Run one server with `sessions` resident sessions, `clients` of them sending events.

    The clients send from `processes` processes, each with a share of them.
    """
    port = _free_port()
    server = subprocess.Popen(  # noqa: S603 (this file, with this interpreter)
        [sys.executable, __file__, "--serve", str(port), "--sessions", str(sessions)]
    )
    try:
        _wait_ready(server, port)
        url = f"http://127.0.0.1:{port}"
        opened = asyncio.run(_open_sessions(url, sessions))
        # the active sessions spread over the store, not only its first ones
        step = max(sessions // clients, 1)
        active = opened[::step][:clients]
        processes = min(processes, clients)
        # the same on every system: a forked process would copy this one's state
        context = multiprocessing.get_context("spawn")
        ready = context.Barrier(processes)
        results: Queue[tuple[list[float], float]] = context.Queue()
        workers = [
            context.Process(
                target=_client_process,
                args=(url, active[index::processes], seconds, ready, results),
            )
            for index in range(processes)
        ]
        for worker in workers:
            worker.start()
        # read before the joins: a process ends only once its result left the queue
        shares = [results.get() for _worker in workers]
        for worker in workers:
            worker.join()
    finally:
        server.terminate()
        server.wait()
    latencies = sorted(latency for share, _cpu in shares for latency in share)
    return {
        "events_per_s": len(latencies) / seconds,
        "median_ms": statistics.median(latencies) * 1000,
        "p95_ms": latencies[int(len(latencies) * 0.95)] * 1000,
        # near 100: that client process, not the server, set the pace
        "busiest_client_cpu_percent": max(cpu for _share, cpu in shares) * 100,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--serve", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--sessions", type=int, nargs="*", default=[0, 1000, 3000])
    parser.add_argument("--clients", type=int, nargs="*", default=[32, 128])
    parser.add_argument("--seconds", type=float, default=10.0)
    parser.add_argument("--repeat", type=int, default=3, help="Runs of each, on a new server.")
    parser.add_argument(
        "--client-processes", type=int, default=4, help="Processes that send the events."
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.serve is not None:
        serve(args.serve, args.sessions[0])
        return
    runs: dict[str, list[dict[str, float]]] = {}
    for wanted in args.sessions:
        for clients in args.clients:
            # each client has a session of its own
            sessions = max(wanted, clients)
            name = f"{sessions}_sessions_{clients}_clients"
            runs[name] = []
            for repeat in range(args.repeat):
                print(f"Run {repeat + 1}: {name}", file=sys.stderr)  # noqa: T201
                runs[name].append(measure(sessions, clients, args.seconds, args.client_processes))
    summary = {
        name: {key: statistics.median(run[key] for run in samples) for key in samples[0]}
        for name, samples in runs.items()
    }
    commit = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"],  # noqa: S607 (the repository's own git)
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    results = {
        "environment": {
            "commit": commit,
            "python": platform.python_version(),
            "machine": platform.machine(),
            "system": platform.platform(),
        },
        "method": {
            "app": "a main view of one text input",
            "seconds": args.seconds,
            "repeat": args.repeat,
            "client_processes": args.client_processes,
            "command": "uv run --extra web python benchmarks/resident_sessions.py",
        },
        "summary": summary,
        "runs": runs,
    }
    text = json.dumps(results, indent=2)
    if args.output is None:
        print(text)  # noqa: T201
    else:
        args.output.write_text(text + "\n")


if __name__ == "__main__":
    main()
