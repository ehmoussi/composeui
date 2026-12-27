"""Pages that drag, point, and decide without a rest, for the load of `measure.py`, which starts it.

It says "ready" once its pages are open, works between the lines "start" and "stop" that it reads,
then writes what it did. A second program and a second browser: they must not hold `measure.py`.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import random
import sys
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING

from acceptance import LOAD, MASS, MIDDLE, SMALL, Explorer, Scale, T
from campaign import load
from film import Tools
from playwright.sync_api import sync_playwright
from relay import NETWORKS, Relay
from server import get_processes

if TYPE_CHECKING:
    from film import Point
    from playwright.sync_api import ElementHandle, Locator

#: the runs of these pages, that the measured page does not show
FINS = 17
RATE = 60
WIDTH, HEIGHT = 1440, 900


class Worker(threading.Thread):
    """The hand of a page: it follows its plan, whatever the page does."""

    def __init__(self, app: Explorer, port: int, number: int, scale: Scale) -> None:
        super().__init__(daemon=True)
        self.tools, self.rounds = Tools(app, port), 0
        (left, y), (right, _) = (one.evaluate(MIDDLE) for one in app.handles(T))
        self.slider = (left, right, y)
        box = app.chart(MASS).bounding_box()
        assert box is not None
        campaign, draw = load(SMALL), random.Random(number)  # noqa: S311 (the same at each run)
        masses, fins = campaign.columns["Mass (g)"], campaign.columns["Fins"]
        runs = [run for run in range(1, 5001) if fins[run - 1] >= FINS and masses[run - 1] > 0]
        self.marks: list[Point] = []
        for run in draw.sample(runs, 40):
            x, y = scale.place(campaign, MASS, run)
            self.marks.append((box["x"] + x, box["y"] + y))
        table = app.table()
        self.rows = [
            find_middle(table.evaluate_handle(ROW, (number + further) % 4).as_element())
            for further in range(4)  # a table can show no more than four rows
        ]
        self.buttons = [find_middle(app.look_for_button(name)) for name in ("Keep", "Reject")]
        self.late = draw.random() * 9
        self.stopped = threading.Event()

    def run(self) -> None:
        self.stopped.wait(self.late)  # the pages are not all at the same gesture
        while not self.stopped.is_set():
            self._drag()
            self._point()
            self._decide()
            self.rounds += 1

    def _drag(self) -> None:
        """Drag a handle down in 2 seconds, and back."""
        left, right, y = self.slider
        self.tools.move((right, y))
        self.tools.press((right, y))
        begin, moves = time.monotonic(), 2 * RATE
        for move in range(1, 2 * moves + 1):
            share = 1 - 0.9 * min(move, 2 * moves - move) / moves
            time.sleep(max(begin + move / RATE - time.monotonic(), 0))
            self.tools.move((left + (right - left) * share, y), held=True)
        self.tools.release((right + 20, y))
        self.stopped.wait(0.5)

    def _point(self) -> None:
        for number in range(5):
            self.tools.move(self.marks[(5 * self.rounds + number) % len(self.marks)])
            self.stopped.wait(0.5)
        self.tools.move((2, 2))

    def _decide(self) -> None:
        """Decide on four runs with the buttons: an app without the keys has the same work to do."""
        for row in self.rows:
            self.tools.click(row)
            self.stopped.wait(0.2)
            self.tools.click(self.buttons[self.rounds % 2])
            self.stopped.wait(0.2)


def find_middle(element: Locator | ElementHandle | None) -> Point:
    assert element is not None
    place = element.bounding_box()
    assert place is not None
    x, y = place["x"] + place["width"] / 2, place["y"] + place["height"] / 2
    assert 0 < x < WIDTH, f"{x} is out of the window"
    assert 0 < y < HEIGHT, f"{y} is out of the window"
    return x, y


#: the second cell of a row of the table, by its place among those that hold a run
ROW = r"""(table, place) => {
    const cells = [...table.querySelectorAll('[role=row], tr')].map(row => row.querySelectorAll(
        '[role=cell], [role=gridcell], [role=rowheader], td'));
    return cells.filter(row => row.length > 1 && /^\d+$/.test(row[0].innerText.trim()))[place][1];
}"""


#: nobody looks at these pages: they compute their charts and send their requests, but color no
#: pixel.
BLIND = """for (const [kind, names] of [
    [CanvasRenderingContext2D, ['fill', 'stroke', 'fillRect', 'strokeRect', 'fillText',
        'strokeText', 'drawImage', 'putImageData', 'clearRect']],
    [WebGLRenderingContext, ['drawArrays', 'drawElements', 'clear']],
    [WebGL2RenderingContext, ['drawArrays', 'drawElements', 'drawArraysInstanced',
        'drawElementsInstanced', 'clear']],
]) for (const name of names) kind.prototype[name] = () => {};"""


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", maxsplit=1)[0])
    parser.add_argument("port", type=int)
    parser.add_argument("pages", type=int)
    parser.add_argument("size")
    parser.add_argument("--known", type=Path, help="what `prepare` found")
    parser.add_argument("--tools-port", type=int)
    options = parser.parse_args()
    x, y = json.loads(options.known.read_text())[MASS]
    relays = [Relay(options.port, NETWORKS["Site"]) for _ in range(options.pages)]
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(args=[f"--remote-debugging-port={options.tools_port}"])
        session = browser.new_browser_cdp_session()
        processes = session.send("SystemInfo.getProcessInfo")["processInfo"]
        root = next(one["id"] for one in processes if one["type"] == "browser")
        # the server and the measured page go first, and keep processors of their own: fifty pages
        # that draw would take them all, which fifty users do not share
        for process in get_processes(root):
            for task in Path(f"/proc/{process}/task").iterdir():
                with contextlib.suppress(OSError):  # it has just ended
                    os.setpriority(os.PRIO_PROCESS, int(task.name), 15)
                    os.sched_setaffinity(int(task.name), range((os.cpu_count() or 4) * 5 // 8))
        workers = []
        for number, relay in enumerate(relays):
            context = browser.new_context(
                viewport={"width": WIDTH, "height": HEIGHT}, locale="en-US"
            )
            context.add_init_script(BLIND)
            app = Explorer(context, relay.url)
            app.wait_for_count(5000, timeout=LOAD)
            if options.size != SMALL:
                app.choose("Campaign", options.size)
            app.filter("Fins", low=FINS)
            app.leave_charts()
            app.pause(0.5)
            workers.append(Worker(app, options.tools_port, number, Scale(tuple(x), tuple(y))))
        print("ready", flush=True)  # noqa: T201 (read by `measure.py`)
        sys.stdin.readline()
        opened = sum(sum(relay.sent) for relay in relays)
        for worker in workers:
            worker.start()
        sys.stdin.readline()
        done = sum(sum(relay.sent) for relay in relays) - opened
        for worker in workers:
            worker.stopped.set()
        for worker in workers:
            worker.join()
        rounds = sum(worker.rounds for worker in workers)
        print(json.dumps({"rounds": rounds, "bytes": done}), flush=True)  # noqa: T201 (read by it)
        browser.close()


if __name__ == "__main__":
    main()
