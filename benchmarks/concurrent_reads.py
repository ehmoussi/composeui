"""Measure the web backend under concurrent SQLite reads, for each size of the thread pool.

A Uvicorn server runs in a process of its own, with a `shared` database of a million rows.
Each session shows a page of 25 rows of a project in a table. Its buttons turn the page,
change the project (which also counts the project's rows, failures and average), add a
review (a write), or wait for a slow service (`time.sleep`, as an external call would). The
client opens the sessions, warms each one with a page turn, then each session sends its
actions one after another, without a pause, from several processes. The server's pool of
threads, which runs every callback (AnyIO's default limiter), has a given number of tokens.

    uv run --extra web python benchmarks/concurrent_reads.py \
        --output benchmarks/results/concurrent-reads-<commit>.json
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import itertools
import json
import multiprocessing
import os
import platform
import re
import socket
import sqlite3
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from composeui.core.sqlitemodel import DatabaseModel, SqliteDatabase, SqliteTable, shared, table
from composeui.core.view import ButtonView, LabelView, MainView, TableView, child, define_view

if TYPE_CHECKING:
    from collections.abc import Iterator
    from multiprocessing.queues import Queue
    from multiprocessing.synchronize import Barrier

#: what a browser sends from the app's own page: else a post is refused as cross-origin
_HEADERS = {"Sec-Fetch-Site": "same-origin"}
#: a button's address in the page, in the order of the main view's buttons
_BUTTON_POST = re.compile(
    r"""hx-post="(/_composeui/widget/[^"]+)" hx-vals='\{"event": "click"\}'"""
)
#: the reviews of the session's browser, as its label shows them after a review
_REVIEWED = re.compile(r"Reviews by this browser: (\d+)")

ROWS = 1_000_000
PROJECTS = 100
PAGE_SIZE = 25
#: pages a session turns through before it starts its project again
PAGES = 40
#: seconds the slow service takes to answer
SERVICE_SECONDS = 0.05

PAGE, PROJECT, REVIEW, SERVICE = "page", "project", "review", "service"
#: by workload, the actions of a sequence; each session starts at its own place in it
WORKLOADS: dict[str, list[str]] = {
    # 60% page turns, 20% project changes, 20% reviews, as in issue #502
    "mixed": [PAGE, PAGE, PROJECT, PAGE, REVIEW, PAGE, PAGE, PROJECT, PAGE, REVIEW],
    # reads only
    "read": [PAGE, PAGE, PROJECT, PAGE, PAGE, PAGE, PAGE, PROJECT, PAGE, PAGE],
    # mostly writes, which take turns on the shared database
    "write": [REVIEW, REVIEW, PAGE, REVIEW, REVIEW, PROJECT, REVIEW, REVIEW, PAGE, REVIEW],
    # reads with callbacks that wait for a slow service, holding a thread
    "slow_io": [PAGE, SERVICE, PAGE, PROJECT, PAGE, SERVICE, PAGE, REVIEW, PAGE, SERVICE],
}
#: the order of the main view's buttons, as the page has them
BUTTONS = [PAGE, PROJECT, REVIEW, SERVICE]

ITEMS_SCHEMA = """
CREATE TABLE items (
    id INTEGER PRIMARY KEY,
    project INTEGER NOT NULL,
    name TEXT NOT NULL,
    status TEXT NOT NULL,
    value REAL NOT NULL,
    created TEXT NOT NULL
);
CREATE INDEX items_by_project ON items (project, id DESC);
"""
REVIEWS_SCHEMA = """
CREATE TABLE reviews (
    id INTEGER PRIMARY KEY,
    item_id INTEGER NOT NULL REFERENCES items (id),
    project INTEGER NOT NULL,
    author TEXT NOT NULL,
    note TEXT NOT NULL
);
CREATE INDEX reviews_by_author ON reviews (author);
"""


# -- The server's timings ------------------------------------------------------------------

#: by step, the seconds that each one took in the callbacks, from the last reset
_TIMES: dict[str, list[float]] = {}
_TIMES_LOCK = threading.Lock()


def _record(step: str, seconds: float) -> None:
    with _TIMES_LOCK:
        _TIMES.setdefault(step, []).append(seconds)


@contextlib.contextmanager
def _timed(step: str) -> Iterator[None]:
    start = time.perf_counter()
    try:
        yield
    finally:
        _record(step, time.perf_counter() - start)


# -- The app ------------------------------------------------------------------------------

#: how the callbacks read: "connection", taking turns with every session's queries, as
#: `SqliteTable.fetch` does, or "reading", on a connection of their own
_READS = os.environ.get("CONCURRENT_READS_MODE", "connection")
#: how a page's rows come back: "rows", a row per step of SQLite, each step handing Python's
#: lock to another thread, or "json", the page in one JSON text, in one step
_PAGE_QUERY = os.environ.get("CONCURRENT_READS_PAGE_QUERY", "rows")


class Items(SqliteTable):
    create = ITEMS_SCHEMA

    def _query(self, sql: str, parameters: tuple[Any, ...]) -> list[tuple[Any, ...]]:
        """Run `sql`; time the wait for its connection, its execute and its fetch apart."""
        opened = self.connection if _READS == "connection" else self.reading
        start = time.perf_counter()
        with opened() as db:
            _record("acquire", time.perf_counter() - start)
            with _timed("execute"):
                cursor = db.execute(sql, parameters)
            with _timed("fetchall"):
                rows: list[tuple[Any, ...]] = cursor.fetchall()
        return rows

    def page(self, project: int, page: int) -> list[tuple[Any, ...]]:
        if _PAGE_QUERY == "json":
            ((text,),) = self._query(
                "SELECT json_group_array(json_array(id, project, name, status, value, created))"
                " FROM (SELECT * FROM items WHERE project = ? ORDER BY id DESC LIMIT ? OFFSET ?)",
                (project, PAGE_SIZE, page * PAGE_SIZE),
            )
            return [tuple(row) for row in json.loads(text)]
        return self._query(
            "SELECT id, project, name, status, value, created FROM items"
            " WHERE project = ? ORDER BY id DESC LIMIT ? OFFSET ?",
            (project, PAGE_SIZE, page * PAGE_SIZE),
        )

    def summary(self, project: int) -> tuple[int, int, float]:
        ((count, failures, average),) = self._query(
            "SELECT COUNT(*), SUM(status = 'failed'), AVG(value) FROM items WHERE project = ?",
            (project,),
        )
        return count, failures, average


class Reviews(SqliteTable):
    create = REVIEWS_SCHEMA

    def add(self, item_id: int, project: int, author: str) -> int:
        """Add a review of `item_id`; get the reviews of `author`."""
        with self.connection() as db:
            db.execute(
                "INSERT INTO reviews (item_id, project, author, note) VALUES (?, ?, ?, ?)",
                (item_id, project, author, "checked"),
            )
            ((count,),) = db.execute(
                "SELECT COUNT(*) FROM reviews WHERE author = ?", (author,)
            ).fetchall()
        return int(count)


class Tracker(SqliteDatabase):
    items = table(Items)
    reviews = table(Reviews)


def _database_file() -> Path:
    return Path(os.environ["CONCURRENT_READS_DATABASE"])


class TrackerModel(DatabaseModel):
    tracker = shared(Tracker, location=_database_file)


HEADERS = ["Id", "Project", "Name", "Status", "Value", "Created"]


@define_view
class TrackerMainView(MainView):
    next_page: ButtonView = child(ButtonView, text="Next page")
    next_project: ButtonView = child(ButtonView, text="Next project")
    add_review: ButtonView = child(ButtonView, text="Add review")
    ask_service: ButtonView = child(ButtonView, text="Ask a service")
    summary: LabelView = child(LabelView)
    reviewed: LabelView = child(LabelView)
    items: TableView = child(TableView, headers=HEADERS)


#: each new session starts on the next project
_FIRST_PROJECTS = itertools.count()


def setup_model(main_view: TrackerMainView, model: TrackerModel) -> None:
    """Connect a session's buttons to its queries; it starts on a project of its own."""
    state = {"project": next(_FIRST_PROJECTS) % PROJECTS, "page": 0}
    items = model.tracker.items
    shown: list[int] = []

    def show_page() -> None:
        with _timed("page_callback"):
            rows = items.page(state["project"], state["page"])
            shown[:] = [row[0] for row in rows]
            main_view.items.rows = [[str(cell) for cell in row] for row in rows]

    def turn_page() -> None:
        state["page"] = (state["page"] + 1) % PAGES
        show_page()

    def change_project() -> None:
        with _timed("project_callback"):
            state["project"] = (state["project"] + 7) % PROJECTS
            state["page"] = 0
            count, failures, average = items.summary(state["project"])
            main_view.summary.text = f"{count} items, {failures} failed, average {average:.2f}"
            show_page()

    def add_review() -> None:
        with _timed("review_callback"):
            count = model.tracker.reviews.add(shown[0], state["project"], main_view.browser_id)
            main_view.reviewed.text = f"Reviews by this browser: {count}"

    def ask_service() -> None:
        with _timed("service_callback"):
            time.sleep(SERVICE_SECONDS)
            main_view.summary.text = "The service answered"

    main_view.next_page.clicked.connect(turn_page)
    main_view.next_project.clicked.connect(change_project)
    main_view.add_review.clicked.connect(add_review)
    main_view.ask_service.clicked.connect(ask_service)
    show_page()


# -- The server ---------------------------------------------------------------------------


def _with_bench_routes(app: Any) -> Any:
    """Add ``/bench/reset`` and ``/bench/stats``: the server's CPU and timings since a reset."""
    from starlette.responses import JSONResponse  # noqa: PLC0415

    started = {"cpu": time.process_time(), "wall": time.perf_counter()}

    async def asgi(scope: dict[str, Any], receive: Any, send: Any) -> None:
        path = scope.get("path", "")
        if scope["type"] != "http" or not path.startswith("/bench/"):
            await app(scope, receive, send)
            return
        if path == "/bench/reset":
            with _TIMES_LOCK:
                _TIMES.clear()
            started.update(cpu=time.process_time(), wall=time.perf_counter())
            body: dict[str, Any] = {}
        else:
            with _TIMES_LOCK:
                times = {step: list(values) for step, values in _TIMES.items()}
            body = {
                "cpu_s": time.process_time() - started["cpu"],
                "wall_s": time.perf_counter() - started["wall"],
                "times": times,
                # a free-threaded Python turns the GIL back on for a module that needs it
                "gil_enabled": getattr(sys, "_is_gil_enabled", lambda: True)(),
            }
        await JSONResponse(body)(scope, receive, send)

    return asgi


def serve(port: int, tokens: int, switch_interval: float | None) -> None:
    import anyio.to_thread  # noqa: PLC0415
    import uvicorn  # noqa: PLC0415

    from composeui.core.application import WebSettings  # noqa: PLC0415
    from composeui.webcore.webapplication import WebModelApplication  # noqa: PLC0415

    if switch_interval is not None:
        sys.setswitchinterval(switch_interval)
    settings = WebSettings(session_ttl=3600.0, max_sessions=10_000)
    app = WebModelApplication(
        build_main_view=TrackerMainView,
        build_model=TrackerModel,
        setup_model=setup_model,
        settings=settings,
    )
    config = uvicorn.Config(
        _with_bench_routes(app.create_starlette_app()),
        port=port,
        log_level="warning",
        loop="asyncio",
    )

    async def run() -> None:
        # the pool of every `run_in_threadpool`: the callbacks', and the rest
        anyio.to_thread.current_default_thread_limiter().total_tokens = tokens
        await uvicorn.Server(config).serve()

    asyncio.run(run())


# -- The database -------------------------------------------------------------------------


def build_database(path: Path) -> None:
    """Write the million items once; the runs share the file, their reviews emptied."""
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".partial")
    partial.unlink(missing_ok=True)
    db = sqlite3.connect(partial)
    db.executescript(ITEMS_SCHEMA + REVIEWS_SCHEMA)
    statuses = ["ok", "ok", "ok", "running", "failed"]
    rows = (
        (
            number,
            number % PROJECTS,
            f"item-{number}",
            statuses[(number * 7) % len(statuses)],
            (number * 37 % 10_000) / 10,
            f"2026-{1 + number % 12:02d}-{1 + number % 28:02d}",
        )
        for number in range(1, ROWS + 1)
    )
    with db:
        db.executemany("INSERT INTO items VALUES (?, ?, ?, ?, ?, ?)", rows)
    db.execute("PRAGMA user_version = 1")
    db.execute("PRAGMA journal_mode = WAL")
    db.close()
    partial.rename(path)


def _empty_reviews(path: Path) -> None:
    db = sqlite3.connect(path)
    with db:
        db.execute("DELETE FROM reviews")
    db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    db.close()


def _check_reviews(path: Path, expected: list[int]) -> dict[str, Any]:
    """Check that every review landed, once, by its author, on a row of its project."""
    db = sqlite3.connect(path)
    try:
        counts = sorted(
            count
            for (count,) in db.execute("SELECT COUNT(*) FROM reviews GROUP BY author").fetchall()
        )
        ((wrong_project,),) = db.execute(
            "SELECT COUNT(*) FROM reviews JOIN items ON items.id = reviews.item_id"
            " WHERE items.project != reviews.project"
        ).fetchall()
    finally:
        db.close()
    wanted = sorted(count for count in expected if count > 0)
    return {
        "reviews": sum(counts),
        "authors": len(counts),
        "per_author_as_sent": counts == wanted,
        "reviews_on_another_project": wrong_project,
    }


# -- The client ---------------------------------------------------------------------------


def _httpx() -> Any:
    # the dev group's: httpx2 replaces httpx from Python 3.11
    if sys.version_info >= (3, 11):
        import httpx2 as httpx  # noqa: PLC0415
    else:
        import httpx  # noqa: PLC0415
    return httpx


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


Opened = tuple[dict[str, str], dict[str, str]]


async def _open_sessions(url: str, count: int) -> list[Opened]:
    """Open `count` sessions, each with a browser of its own; get its cookies and buttons."""
    httpx = _httpx()
    opened: list[Opened] = []
    async with httpx.AsyncClient(base_url=url, headers=_HEADERS, timeout=120) as client:
        for _ in range(count):
            client.cookies.clear()
            response = await client.get("/")
            response.raise_for_status()
            posts = _BUTTON_POST.findall(response.text)
            assert len(posts) == len(BUTTONS), "not the main view's buttons"
            opened.append((dict(client.cookies), dict(zip(BUTTONS, posts))))
    return opened


def actions_of(workload: str, position: int, count: int) -> list[str]:
    """Get the actions of the session at `position`: the sequence, from its own place."""
    sequence = WORKLOADS[workload]
    return [sequence[(position + index) % len(sequence)] for index in range(count)]


Share = tuple[int, Opened]
#: by action, its latencies; then, by session, its seconds for all its actions; then the
#: reviews that the labels showed out of step with the session's own count
ClientResult = tuple[dict[str, list[float]], list[float], int]


async def _send_actions(
    url: str, share: list[Share], workload: str, count: int, ready: Barrier
) -> ClientResult:
    httpx = _httpx()
    latencies: dict[str, list[float]] = {}
    totals: list[float] = []
    out_of_step = 0
    clients = [
        (
            position,
            httpx.AsyncClient(base_url=url, headers=_HEADERS, cookies=cookies, timeout=120),
            posts,
        )
        for position, (cookies, posts) in share
    ]

    async def post(client: Any, address: str) -> str:
        response = await client.post(address, data={"event": "click"})
        response.raise_for_status()
        return str(response.text)

    # warm: each session's first callback, off the clock
    for _position, client, posts in clients:
        await post(client, posts[PAGE])
    await asyncio.get_running_loop().run_in_executor(None, ready.wait)

    async def session_loop(position: int, client: Any, posts: dict[str, str]) -> None:
        nonlocal out_of_step
        reviews = 0
        start = time.perf_counter()
        for action in actions_of(workload, position, count):
            sent = time.perf_counter()
            text = await post(client, posts[action])
            latencies.setdefault(action, []).append(time.perf_counter() - sent)
            if action == REVIEW:
                reviews += 1
                shown = _REVIEWED.search(text)
                if shown is None or int(shown.group(1)) != reviews:
                    out_of_step += 1
        totals.append(time.perf_counter() - start)
        await client.aclose()

    await asyncio.gather(*(session_loop(*client) for client in clients))
    return latencies, totals, out_of_step


def _client_process(  # noqa: PLR0913 (what multiprocessing passes the process)
    url: str,
    share: list[Share],
    workload: str,
    count: int,
    ready: Barrier,
    results: Queue[ClientResult | str],
) -> None:
    try:
        results.put(asyncio.run(_send_actions(url, share, workload, count, ready)))
    except BaseException as error:
        # the parent raises it, rather than wait for a result that never comes
        results.put(f"{type(error).__name__}: {error}")
        raise


def _percentile(values: list[float], share: float) -> float:
    ordered = sorted(values)
    return ordered[min(int(len(ordered) * share), len(ordered) - 1)]


def _summary_ms(values: list[float]) -> dict[str, float]:
    return {
        "count": len(values),
        "median_ms": statistics.median(values) * 1000,
        "p95_ms": _percentile(values, 0.95) * 1000,
        "total_ms": sum(values) * 1000,
    }


def measure(  # noqa: PLR0913 (each sets a part of the run)
    *,
    database: Path,
    workload: str,
    tokens: int,
    sessions: int,
    actions: int,
    processes: int,
    reads: str,
    page_query: str,
    switch_interval: float | None,
) -> dict[str, Any]:
    """Run one server and its sessions' actions; get what the clients and the server saw."""
    _empty_reviews(database)
    port = _free_port()
    command = [sys.executable, __file__, "--serve", str(port), "--tokens", str(tokens)]
    if switch_interval is not None:
        command += ["--switch-interval", str(switch_interval)]
    environment = {
        **os.environ,
        "CONCURRENT_READS_DATABASE": str(database),
        "CONCURRENT_READS_MODE": reads,
        "CONCURRENT_READS_PAGE_QUERY": page_query,
    }
    server = subprocess.Popen(command, env=environment)  # noqa: S603 (this file)
    try:
        _wait_ready(server, port)
        url = f"http://127.0.0.1:{port}"
        opened = asyncio.run(_open_sessions(url, sessions))
        positions = list(enumerate(opened))
        processes = min(processes, sessions)
        context = multiprocessing.get_context("spawn")
        # the clients' processes, and this one, which starts the server's clock
        # a client that fails breaks the barrier, rather than leave the others waiting
        ready = context.Barrier(processes + 1, timeout=120)
        results: Queue[ClientResult | str] = context.Queue()
        workers = [
            context.Process(
                target=_client_process,
                args=(url, positions[index::processes], workload, actions, ready, results),
            )
            for index in range(processes)
        ]
        for worker in workers:
            worker.start()
        httpx = _httpx()
        ready.wait()
        httpx.get(f"{url}/bench/reset").raise_for_status()
        # read before the joins: a process ends only once its result left the queue
        received = [results.get(timeout=3600) for _worker in workers]
        failures = [share for share in received if isinstance(share, str)]
        if failures:
            raise RuntimeError(failures[0])
        shares = [share for share in received if not isinstance(share, str)]
        stats = httpx.get(f"{url}/bench/stats").json()
        for worker in workers:
            worker.join()
    finally:
        server.terminate()
        server.wait()
    latencies: dict[str, list[float]] = {}
    totals: list[float] = []
    out_of_step = 0
    for share_latencies, share_totals, share_out_of_step in shares:
        for action, values in share_latencies.items():
            latencies.setdefault(action, []).extend(values)
        totals.extend(share_totals)
        out_of_step += share_out_of_step
    every = [value for values in latencies.values() for value in values]
    expected = [
        actions_of(workload, position, actions).count(REVIEW) for position in range(sessions)
    ]
    return {
        "requests_per_s": len(every) / stats["wall_s"],
        "server_cpu_ms_per_request": stats["cpu_s"] / len(every) * 1000,
        "median_ms": statistics.median(every) * 1000,
        "p95_ms": _percentile(every, 0.95) * 1000,
        "by_action": {action: _summary_ms(values) for action, values in latencies.items()},
        # each session's time for all its actions: the slowest against the fastest
        "session_seconds": {
            "min": min(totals),
            "median": statistics.median(totals),
            "max": max(totals),
        },
        "server_steps": {step: _summary_ms(values) for step, values in stats["times"].items()},
        "server_gil_enabled": stats["gil_enabled"],
        "checks": {**_check_reviews(database, expected), "labels_out_of_step": out_of_step},
    }


def _summarize(samples: list[dict[str, Any]]) -> dict[str, Any]:
    keys = ["requests_per_s", "server_cpu_ms_per_request", "median_ms", "p95_ms"]
    summary: dict[str, Any] = {key: statistics.mean(run[key] for run in samples) for key in keys}
    steps = {step for run in samples for step in run["server_steps"]}
    summary["server_step_median_ms"] = {
        step: statistics.mean(run["server_steps"][step]["median_ms"] for run in samples)
        for step in sorted(steps)
    }
    summary["server_step_p95_ms"] = {
        step: statistics.mean(run["server_steps"][step]["p95_ms"] for run in samples)
        for step in sorted(steps)
    }
    summary["slowest_over_fastest_session"] = statistics.mean(
        run["session_seconds"]["max"] / run["session_seconds"]["min"] for run in samples
    )
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--serve", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--tokens", type=int, nargs="*", default=[1, 4, 8, 40])
    parser.add_argument("--workloads", nargs="*", default=list(WORKLOADS), choices=list(WORKLOADS))
    parser.add_argument("--sessions", type=int, default=50)
    parser.add_argument("--actions", type=int, default=30, help="Actions of each session.")
    parser.add_argument(
        "--repeat", type=int, default=2, help="Runs of each, the tokens in turn each way."
    )
    parser.add_argument(
        "--client-processes", type=int, default=4, help="Processes that send the actions."
    )
    parser.add_argument(
        "--reads",
        choices=["connection", "reading"],
        default="connection",
        help="Read through connection() (taking turns) or reading() (a connection each).",
    )
    parser.add_argument(
        "--page-query",
        choices=["rows", "json"],
        default="rows",
        help="Read a page's rows one by one, or in one JSON text.",
    )
    parser.add_argument(
        "--switch-interval", type=float, help="The server's sys.setswitchinterval, in seconds."
    )
    parser.add_argument(
        "--database",
        type=Path,
        default=Path.home() / ".cache" / "composeui-bench" / "concurrent-reads.sqlite",
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.serve is not None:
        serve(args.serve, args.tokens[0], args.switch_interval)
        return
    build_database(args.database)
    runs: dict[str, list[dict[str, Any]]] = {}
    for workload in args.workloads:
        for repeat in range(args.repeat):
            # 1, 4, 8, 40, then 40, 8, 4, 1: a drift of the machine weighs on each the same
            order = args.tokens if repeat % 2 == 0 else list(reversed(args.tokens))
            for tokens in order:
                name = f"{workload}_{tokens}_tokens"
                print(f"Run {repeat + 1}: {name}", file=sys.stderr)  # noqa: T201
                runs.setdefault(name, []).append(
                    measure(
                        database=args.database,
                        workload=workload,
                        tokens=tokens,
                        sessions=args.sessions,
                        actions=args.actions,
                        processes=args.client_processes,
                        reads=args.reads,
                        page_query=args.page_query,
                        switch_interval=args.switch_interval,
                    )
                )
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
            "cpus": os.cpu_count(),
        },
        "method": {
            "rows": ROWS,
            "projects": PROJECTS,
            "sessions": args.sessions,
            "actions": args.actions,
            "repeat": args.repeat,
            "client_processes": args.client_processes,
            "reads": args.reads,
            "page_query": args.page_query,
            "switch_interval": args.switch_interval,
            "service_seconds": SERVICE_SECONDS,
            "workloads": {name: WORKLOADS[name] for name in args.workloads},
            "command": "uv run --extra web python benchmarks/concurrent_reads.py",
        },
        "summary": {name: _summarize(samples) for name, samples in runs.items()},
        "runs": runs,
    }
    text = json.dumps(results, indent=2)
    if args.output is None:
        print(text)  # noqa: T201
    else:
        args.output.write_text(text + "\n")


if __name__ == "__main__":
    main()
