# /// script
# requires-python = ">=3.12"
# dependencies = ["attrs", "numpy", "playwright==1.60.0"]
# ///
r"""Measure the apps of `apps/`, all in the same way, in headless Chromium.

Run each app's `setup.sh` first. For each app and each repeat, on a new server, in turn:

- **start:** from `run.sh` to the first answer, then a new browser until "Status: Ready" shows;
- **input:** from the change of "Fin height (mm)" to the new caption, at rest, then during a study;
- **run, stop:** from the click to "Status: Running" and to "Status: Stopped", past 10 points;
- **alone:** the length of the whole study of 304 points, the results shown, with the server's CPU
  time and the bytes that pass between the browser and the server;
- **ten:** the same with ten browsers, each with its study, and the input's time in one of them;
- **memory:** the proportional set size (PSS) of all the server's processes, with a page open, with
  ten pages, at the most while ten studies run, once they end, and a minute after the pages close.

The times are taken in the page, so that they leave Playwright out. The bytes are counted by a proxy
on the connection, compression included. The server, the studies and the browsers share the machine.
NumPy gets one thread per process for every app, as one of them sets it and the others do not.

    uv run measure.py --apps apps/composeui apps/streamlit --output results.json
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import os
import platform
import re
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from acceptance import LONG, SHORTER, AppPage, serve
from playwright.sync_api import Error, sync_playwright

if TYPE_CHECKING:
    from collections.abc import Iterator

    from playwright.sync_api import Browser

USERS = 10
#: the inputs timed at rest and during a study, and the studies started and stopped
INPUTS, STOPS = 20, 8
#: the points that show before "Stop", and those of the study `SHORTER`
STOPPED_AT, STOPPED_OF = 10, 147
TICKS = os.sysconf("SC_CLK_TCK")
MIB = 1024 * 1024
#: in the page: note the time of an event, then the time when a text shows. It looks for the text
#: each millisecond, in the shadow roots too, first where the last one was.
WATCH = """() => {
    if (window.benchmark) return;
    let last = null;
    const holds = (node, text) => node.isConnected && node.textContent.trim() === text
        && (node.checkVisibility?.() ?? true);
    const find = (text) => {
        if (last && holds(last, text)) return true;
        const roots = [document.body];
        while (roots.length) {
            const root = roots.pop();
            for (const node of root.querySelectorAll('*')) {
                if (node.shadowRoot) roots.push(node.shadowRoot);
                if (node.childElementCount < 4 && node.textContent.length < 200
                    && holds(node, text)) { last = node; return true; }
            }
        }
        return false;
    };
    window.benchmark = {start: 0, end: {}};
    window.benchmark.arm = (event, name, text) => {
        const state = window.benchmark;
        state.end[name] = null;
        const begin = () => {
            const start = performance.now();
            const look = () => {
                if (find(text)) state.end[name] = performance.now() - start;
                else setTimeout(look, 1);
            };
            look();
        };
        if (event) document.addEventListener(event, begin, {once: true, capture: true});
        else begin();
    };
}"""


class Proxy:
    """Pass the bytes between the browser and the server, and count them."""

    def __init__(self, port: int) -> None:
        self.server_port, self.port, self.count = port, 0, 0
        ready = threading.Event()
        self._loop = asyncio.new_event_loop()

        async def start() -> None:
            server = await asyncio.start_server(self._connect, "127.0.0.1", 0)
            self.port = server.sockets[0].getsockname()[1]
            ready.set()

        def run() -> None:
            self._loop.run_until_complete(start())
            self._loop.run_forever()

        threading.Thread(target=run, daemon=True).start()
        ready.wait()

    async def _connect(self, reader: Any, writer: Any) -> None:
        to_reader, to_writer = await asyncio.open_connection("localhost", self.server_port)
        await asyncio.gather(self._pass(reader, to_writer), self._pass(to_reader, writer))

    async def _pass(self, reader: Any, writer: Any) -> None:
        with contextlib.suppress(OSError):
            while data := await reader.read(65536):
                self.count += len(data)
                writer.write(data)
                await writer.drain()
        with contextlib.suppress(OSError, RuntimeError):
            writer.close()


# --- The server's processes ---------------------------------------------------------------------


def _processes(root: int) -> list[int]:
    """Get the server's processes: `root` and all that descend from it."""
    parents = {}
    for folder in Path("/proc").iterdir():
        if folder.name.isdigit():
            with contextlib.suppress(OSError):
                stat = (folder / "stat").read_text().rpartition(")")[2].split()
                parents[int(folder.name)] = int(stat[1])
    found = [root]
    for process in found:
        found += [child for child, parent in parents.items() if parent == process]
    return found


def memory(root: int) -> float:
    """Get the PSS of the server's processes, in MiB."""
    total = 0
    for process in _processes(root):
        with contextlib.suppress(OSError):
            for line in Path(f"/proc/{process}/smaps_rollup").read_text().splitlines():
                if line.startswith("Pss:"):
                    total += int(line.split()[1]) * 1024
    return total / MIB


def cpu(root: int) -> float:
    """Get the CPU time of the server's processes, in seconds, those that ended included."""
    total = 0
    for process in _processes(root):
        with contextlib.suppress(OSError):
            stat = Path(f"/proc/{process}/stat").read_text().rpartition(")")[2].split()
            total += sum(int(ticks) for ticks in stat[11:15])  # its own, then its ended children's
    return total / TICKS


def direct_bytes(root: int, port: int) -> int:
    """Count the bytes of the open connections that the page has with other ports than `port`.

    An app can give each session a port, which the proxy doesn't see.
    """
    own = {f"pid={process}," for process in _processes(root)}
    show = ["ss", "--tcp", "--numeric", "--no-header"]
    listening = subprocess.run(
        [*show, "--listening", "--processes"], capture_output=True, text=True, check=True
    ).stdout.splitlines()
    ports = {
        line.split()[3].rpartition(":")[2]
        for line in listening
        if any(process in line for process in own)
    } - {str(port)}
    if not ports:
        return 0
    lines = subprocess.run(
        [*show, "--info", "--oneline", "state", "established"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    return sum(
        int(count)
        for line in lines
        if line.split()[2].rpartition(":")[2] in ports  # the server's end of the connection
        for count in re.findall(r"bytes_(?:acked|received):(\d+)", line)
    )


# --- The page -----------------------------------------------------------------------------------


def open_page(browser: Browser, url: str) -> AppPage:
    context = browser.new_context(viewport={"width": 1440, "height": 900}, locale="en-US")
    app = AppPage(context, url)
    app.page.evaluate(WATCH)
    return app


def arm(app: AppPage, event: str | None, name: str, text: str) -> None:
    script = "([event, name, text]) => window.benchmark.arm(event, name, text)"
    app.page.evaluate(script, [event, name, text])


def read(app: AppPage, name: str, timeout: float = 30) -> float:
    """Wait for the time `name`, in milliseconds."""
    script = "name => window.benchmark.end[name]"
    app.page.wait_for_function(script, arg=name, timeout=timeout * 1000, polling=20)
    return float(app.page.evaluate(script, name))


def time_inputs(app: AppPage, count: int = INPUTS) -> list[float]:
    times = []
    control = app.field("Fin height (mm)")
    first = round(float(control.input_value())) % 40
    for number in range(count):
        height = 20 + (first + number + 1) % 40
        arm(app, "input", "input", f"12 fins, gap 4 mm, height {height} mm")
        control.fill(f"{height}")
        control.press("Enter")
        times.append(read(app, "input"))
        app.page.wait_for_timeout(200)
        control = app.field("Fin height (mm)")
    return times


def show_results(app: AppPage) -> None:
    """Show the chart, when it is in a tab."""
    for tab in app.page.get_by_role("tab", name="Results", exact=True).all():
        tab.click()


def start_study(app: AppPage) -> float:
    app.button("Run")
    arm(app, "click", "run", "Status: Running")
    app.click("Run")
    return read(app, "run")


def time_stops(app: AppPage) -> tuple[list[float], list[float]]:
    app.ask(SHORTER)
    runs, stops = [], []
    for _ in range(STOPS):
        runs.append(start_study(app))
        while not ((count := app.count()) and count[1] == STOPPED_OF and count[0] >= STOPPED_AT):
            time.sleep(0.02)
        arm(app, "click", "stop", "Status: Stopped")
        app.click("Stop")
        stops.append(read(app, "stop"))
        app.page.wait_for_timeout(300)
    return runs, stops


def time_study(apps: list[AppPage], root: int) -> dict[str, Any]:
    """Run the whole study in each page, a new one, the results shown."""
    before = cpu(root)
    for app in apps:
        arm(app, "click", "study", "Status: Finished")
        start_study(app)
        show_results(app)
    highest = 0.0
    waiting = True
    while waiting:
        highest = max(highest, memory(root))
        script = "() => window.benchmark.end.study === null"
        waiting = any(app.page.evaluate(script) for app in apps)
        time.sleep(0.5)
    times = [read(app, "study") / 1000 for app in apps]
    return {"study_s": times, "cpu_s": cpu(root) - before, "peak_mib": highest}


# --- The run ------------------------------------------------------------------------------------


def measure(folder: Path, browser: Browser, output: Path) -> dict[str, Any]:
    result: dict[str, Any] = {"load": os.getloadavg()[0]}
    begin = time.perf_counter()
    with serve(folder, output) as server:
        root = server.pid
        result["server_start_s"] = time.perf_counter() - begin
        begin = time.perf_counter()
        app = open_page(browser, server.url)
        result["first_page_s"] = time.perf_counter() - begin
        app.page.wait_for_timeout(2000)
        result["one_page_mib"] = memory(root)
        before = cpu(root)
        app.page.wait_for_timeout(10_000)
        result["idle_cpu_percent"] = (cpu(root) - before) * 10
        result["input_ms"] = time_inputs(app)
        start_study(app)
        result["input_during_ms"] = time_inputs(app)
        app.wait_for_status("Finished", LONG)
        result["run_ms"], result["stop_ms"] = time_stops(app)
        app.page.context.close()

    with serve(folder, output) as server:
        root = server.pid
        port = int(server.url.rpartition(":")[2])
        proxy = Proxy(port)

        def exchanged() -> int:
            return proxy.count + direct_bytes(root, port)

        app = open_page(browser, f"http://localhost:{proxy.port}")
        app.page.wait_for_timeout(2000)
        result["first_page_bytes"] = exchanged()
        before = exchanged()
        inputs = 5
        time_inputs(app, inputs)
        result["input_bytes"] = (exchanged() - before) / inputs
        before = exchanged()
        result["alone"] = time_study([app], root)
        app.page.wait_for_timeout(1500)
        result["alone"]["bytes"] = exchanged() - before
        app.page.context.close()

    with serve(folder, output) as server:
        root = server.pid
        apps = [open_page(browser, server.url) for _ in range(USERS)]
        apps[0].page.wait_for_timeout(2000)
        result["ten_pages_mib"] = memory(root)
        result["ten"] = time_study(apps, root)
        apps[0].page.wait_for_timeout(2000)
        result["ten_finished_mib"] = memory(root)
        for one in apps:
            start_study(one)
        apps[0].page.wait_for_timeout(3000)
        result["input_ten_ms"] = time_inputs(apps[0])
        for one in apps:
            with contextlib.suppress(Error):
                one.click("Stop")
        for one in apps:
            one.page.context.close()
        time.sleep(60)
        result["closed_mib"] = memory(root)
    return result


def summarize(runs: list[dict[str, Any]]) -> dict[str, float]:
    """Get the median of each measure over the runs, and the 95th centile of the times."""

    def flat(run: dict[str, Any], prefix: str = "") -> Iterator[tuple[str, list[float]]]:
        for name, value in run.items():
            if isinstance(value, dict):
                yield from flat(value, f"{prefix}{name}_")
            else:
                yield prefix + name, value if isinstance(value, list) else [value]

    values: dict[str, list[float]] = {}
    for run in runs:
        for name, found in flat(run):
            values.setdefault(name, []).extend(found)
    summary = {}
    for name, found in values.items():
        summary[name] = round(statistics.median(found), 2)
        if name.endswith("_ms"):
            summary[f"{name}_p95"] = round(sorted(found)[int(0.95 * (len(found) - 1))], 2)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", maxsplit=1)[0])
    parser.add_argument("--apps", type=Path, nargs="+", required=True, help="Their folders.")
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--output", type=Path, required=True, help="The JSON file of the results.")
    arguments = parser.parse_args()
    logs = arguments.output.with_suffix("")
    logs.mkdir(parents=True, exist_ok=True)
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    runs: dict[str, list[dict[str, Any]]] = {folder.name: [] for folder in arguments.apps}
    with sync_playwright() as playwright:
        for repeat in range(arguments.repeat):
            for folder in arguments.apps:
                browser = playwright.chromium.launch()
                print(f"Run {repeat + 1}: {folder.name}", file=sys.stderr, flush=True)  # noqa: T201 (the progress)
                runs[folder.name].append(measure(folder.resolve(), browser, logs.resolve()))
                chromium = browser.version
                browser.close()
                content = {
                    "environment": {
                        "platform": platform.platform(),
                        "cpus": os.cpu_count(),
                        "chromium": chromium,
                    },
                    "summary": {name: summarize(found) for name, found in runs.items() if found},
                    "runs": runs,
                }
                arguments.output.write_text(json.dumps(content, indent=1) + "\n")


if __name__ == "__main__":
    main()
